"""总流水线：抓取 → 解析去重 → mihomo 延迟/吞吐 → OpenVPN → 输出/归档。"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from . import config as C
from . import openvpn as ov
from . import outputs
from .core import CoreError, ensure_core, stop_quietly, test_latency, test_throughput, validate_and_start
from .fetch import Fetcher
from .nodes import assign_names, dedupe_nodes
from .sources import SOURCE_ORDER, fetch_source


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_once(cfg=None, *, scheduled=False, do_openvpn=True, do_flclash=True, log=print, progress=None, proxy=None) -> dict:
    t0 = time.time()
    cfg = cfg or C.load_config()
    C.ensure_dirs()

    def prog(phase, done=0, total=0):
        if progress:
            try:
                progress(phase, done, total)
            except Exception:
                pass

    enabled = [sid for sid in SOURCE_ORDER if cfg["sources"].get(sid, False)]
    fetcher = Fetcher(proxy=proxy, direct_timeout=cfg["fetch_direct_timeout"],
                      proxy_timeout=cfg["fetch_proxy_timeout"], retries=cfg["fetch_retries"])
    log("抓取 %d 个源（直连优先；代理候选：%s）" % (len(enabled), ", ".join(fetcher.proxies) or "无"))
    prog("fetch", 0, max(1, len(enabled)))
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(enabled)))) as ex:
        futs = {ex.submit(fetch_source, sid, fetcher): sid for sid in enabled}
        for fut in as_completed(futs):
            sid = futs[fut]
            try:
                r = fut.result()
            except Exception as exc:
                r = {"id": sid, "label": sid, "ok": False, "error": str(exc), "nodes": [], "ovpn": [],
                     "skipped": {}, "note": ""}
            results[sid] = r
            prog("fetch", len(results), len(enabled))
            log("  [%s] %s 节点=%d ovpn=%d %s" % (
                "OK" if r.get("ok") else "FAIL", r.get("label", sid), len(r.get("nodes", [])),
                len(r.get("ovpn", [])), r.get("note") or r.get("error") or ""))

    items, ovpn_items = [], []
    for sid in SOURCE_ORDER:
        r = results.get(sid)
        if not r:
            continue
        items.extend(r.get("nodes", []))
        ovpn_items.extend(r.get("ovpn", []))

    parsed = len(items)
    unique = dedupe_nodes(items)
    assign_names(unique)
    log("解析 %d 条 → 去重后 %d 个节点；VPNGate 配置 %d 份" % (parsed, len(unique), len(ovpn_items)))

    alive_nodes = []
    dead = 0
    tested = 0
    if unique:
        binary = ensure_core(cfg, log)
        workdir = C.run_dir() / "mihomo"
        proc, _mixed, tp_ports, kept = validate_and_start(binary, unique, cfg, workdir, log)
        tested = len(kept)
        try:
            prog("latency", 0, tested)
            log("延迟测速 %d 个节点（并发 %d，%sms×%d 取低）…" % (
                tested, cfg["latency_concurrency"], cfg["latency_timeout_ms"], cfg["latency_attempts"]))
            lat = test_latency(proc, [n["name"] for n in kept], cfg,
                               progress=lambda d, t: prog("latency", d, t))
            for it in kept:
                it["latency_ms"] = lat.get(it["name"])
            alive = [it for it in kept if it.get("latency_ms")]
            dead = tested - len(alive)
            log("延迟通过 %d / %d；开始吞吐测速（%d 并发，5MB/8s 先到为准）…" % (
                len(alive), tested, cfg["throughput_concurrency"]))
            if alive:
                prog("throughput", 0, len(alive))
                tp = test_throughput(proc, [n["name"] for n in alive], tp_ports, cfg,
                                     progress=lambda d, t: prog("throughput", d, t))
                for it in alive:
                    it["speed_mbps"] = tp.get(it["name"], 0.0)
        finally:
            stop_quietly(proc)
        alive.sort(key=lambda it: (it["latency_ms"] or 10 ** 9, -(it.get("speed_mbps") or 0)))
        alive_nodes = alive
        log("存活节点 %d 个" % len(alive_nodes))

    # ---------------- OpenVPN ----------------
    ovpn_block = {"performed": False, "installed": bool(ov.find_openvpn()), "candidates": len(ovpn_items),
                  "verified": [], "failed": 0, "skipped_reason": None}
    want_ovpn = bool(cfg["formats"].get("ovpn", True) and cfg["sources"].get("vpngate")
                     and cfg.get("openvpn_verify", True) and ovpn_items)
    if not want_ovpn:
        ovpn_block["skipped_reason"] = "格式/来源未启用或无候选"
    elif scheduled:
        ovpn_block["skipped_reason"] = "scheduled"
    elif not do_openvpn:
        ovpn_block["skipped_reason"] = "flag"
    else:
        try:
            if not ov.find_openvpn():
                log("未找到 openvpn：首次启用需管理员授权安装 Homebrew + openvpn…")
                prog("openvpn-install", 0, 0)
                ov.ensure_openvpn_installed(
                    cfg, proxy=fetcher.sticky or (fetcher.proxies[0] if fetcher.proxies else None), log=log)
            ovpn_block["installed"] = True
            prog("openvpn", 0, len(ovpn_items))
            res = ov.verify_ovpn(ovpn_items, cfg, log=log, progress=lambda d, t: prog("openvpn", d, t))
            verified, failed, used = [], 0, set()
            for it, r in zip(ovpn_items, res):
                if r.get("ok"):
                    verified.append({
                        "name": "%s %s" % (it.get("cc") or "XX", it.get("ip")),
                        "file": ov.ovpn_filename(it, used),
                        "verified_at": _now(),
                        "latency_ms": r.get("latency_ms"),
                        "speed_mbps": r.get("speed_mbps"),
                        "cc": it.get("cc"),
                        "ip": it.get("ip"),
                        "_content": ov.sanitize_ovpn(it["ovpn"]),
                    })
                else:
                    failed += 1
            ovpn_block["performed"] = True
            ovpn_block["failed"] = failed
            outputs.clean_ovpn_dir()
            outputs.write_ovpn_files([{"file": v["file"], "content": v.pop("_content")} for v in verified])
            ovpn_block["verified"] = verified
            log("OpenVPN 握手+探测通过 %d / %d" % (len(verified), len(ovpn_items)))
        except Exception as exc:
            log("OpenVPN 验证未完成: %s" % exc)
            ovpn_block["performed"] = False
            ovpn_block["error"] = str(exc)
            ovpn_block["skipped_reason"] = "error"
    if not ovpn_block["performed"] and ovpn_block["skipped_reason"] in ("scheduled", "flag", "error"):
        prev = outputs.carry_previous_ovpn()
        if prev:
            ovpn_block["verified"] = prev
            ovpn_block["carried_over"] = True
            ovpn_block["note"] = "保留上次人工验证通过的 .ovpn（见 verified_at）"

    # ---------------- 输出 ----------------
    dist = C.dist_dir()
    yaml_path = dist / "vpn-grab.yaml"
    txt_path = dist / "vpn-grab.txt"
    outputs_block = {"clash": None, "uri": None, "ovpn_dir": str(outputs.ovpn_dir()),
                     "ovpn_files": len(ovpn_block["verified"])}
    if alive_nodes and cfg["formats"].get("clash", True):
        yaml_path.write_text(outputs.dump_clash_yaml(alive_nodes, cfg), encoding="utf-8")
        outputs_block["clash"] = str(yaml_path)
    elif yaml_path.exists():
        yaml_path.unlink()
    if alive_nodes and cfg["formats"].get("uri", True):
        sub = outputs.uri_subscription(alive_nodes)
        if sub:
            txt_path.write_text(sub + "\n", encoding="utf-8")
            outputs_block["uri"] = str(txt_path)
        elif txt_path.exists():
            txt_path.unlink()
    elif txt_path.exists():
        txt_path.unlink()

    # ---------------- 推送到 FlClash ----------------
    flclash_block = {"ok": False, "skipped": True, "reason": None}
    if alive_nodes and cfg["formats"].get("clash", True) and outputs_block.get("clash"):
        if not cfg.get("flclash_push", True):
            flclash_block["reason"] = "config: flclash_push=false"
        elif not do_flclash:
            flclash_block["reason"] = "--no-flclash"
        else:
            prog("flclash", 0, 0)
            try:
                from . import flclash as fl
                flclash_block = fl.push(yaml_path.read_text(encoding="utf-8"), cfg, log=log)
                flclash_block["skipped"] = False
            except Exception as exc:
                flclash_block = {"ok": False, "skipped": False, "error": "%s: %s" % (type(exc).__name__, exc)}
                log("推送到 FlClash 异常: %s" % flclash_block["error"])
        if flclash_block.get("skipped") and flclash_block.get("reason"):
            log("跳过推送到 FlClash：%s" % flclash_block["reason"])
    else:
        flclash_block["reason"] = "无存活节点或未生成 Clash 配置"

    now = _now()
    duration = round(time.time() - t0, 1)
    report = {
        "app": "vpn-grab", "version": C.VERSION, "generated_at": now, "duration_s": duration,
        "scheduled": bool(scheduled),
        "sources": [{
            "id": sid, "label": results[sid].get("label", sid), "ok": bool(results[sid].get("ok")),
            "note": results[sid].get("note", ""), "error": results[sid].get("error"),
            "nodes": len(results[sid].get("nodes", [])), "ovpn": len(results[sid].get("ovpn", [])),
            "skipped": results[sid].get("skipped", {}),
        } for sid in SOURCE_ORDER if sid in results],
        "stats": {"parsed": parsed, "unique": len(unique), "tested": tested,
                  "alive": len(alive_nodes), "dead": dead, "ovpn_candidates": len(ovpn_items)},
        "nodes": [{
            "name": it["name"], "type": it["proxy"].get("type"), "server": it["proxy"].get("server"),
            "port": it["proxy"].get("port"), "region": it.get("region"), "cc": it.get("cc"),
            "latency_ms": it.get("latency_ms"), "speed_mbps": it.get("speed_mbps"),
        } for it in alive_nodes],
        "openvpn": ovpn_block,
        "outputs": outputs_block,
        "flclash": flclash_block,
    }
    outputs.write_report(report)
    try:
        outputs.archive_dist()
        outputs.prune_archive(int(cfg["archive_keep"]))
    except Exception as exc:
        log("归档失败: %s" % exc)
    prog("done", 1, 1)
    log("完成：存活 %d · 失败 %d · OpenVPN 通过 %d · FlClash %s · 耗时 %.0fs" % (
        len(alive_nodes), dead, len(ovpn_block["verified"]),
        "已推送" if flclash_block.get("ok") else ("跳过" if flclash_block.get("skipped") else "推送失败"),
        duration))
    log("输出目录：%s" % dist)
    return report
