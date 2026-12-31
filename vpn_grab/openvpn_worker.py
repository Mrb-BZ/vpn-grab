#!/usr/bin/env python3
"""以 root 运行（由 osascript 管理员授权启动）：建立 OpenVPN 隧道 → 仅探测流量走隧道 → 测延迟与吞吐。

安全要点：
- 配置副本已在父进程消毒（剥离重定向/路由/脚本/凭据交互指令），这里再追加 --route-nopull。
- 探测用 curl --interface utunN 绑定隧道接口，不修改系统默认路由。
- 结束后杀掉 openvpn 进程组。
仅用标准库；由 /usr/bin/python3 执行。
"""
from __future__ import annotations

import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def iface_names():
    try:
        r = subprocess.run(["/sbin/ifconfig", "-l"], capture_output=True, text=True, timeout=5)
        return r.stdout.split()
    except Exception:
        return []


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def curl(args, timeout_ms):
    try:
        r = subprocess.run(["/usr/bin/curl"] + args, capture_output=True, text=True,
                           timeout=max(5, timeout_ms / 1000.0 + 5))
        return (r.stdout or "").strip()
    except Exception:
        return ""


def run_job(job, ctx):
    timeout = float(job.get("timeout", 20))
    fd, logpath = tempfile.mkstemp(prefix="vpn-grab-ovpn-", suffix=".log")
    os.close(fd)
    before = set(iface_names())
    cmd = [ctx["openvpn"], "--config", job["config"], "--route-nopull",
           "--auth-user-pass", ctx["auth"], "--verb", "3"]
    out_f = open(logpath, "wb")
    try:
        p = subprocess.Popen(cmd, stdout=out_f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             start_new_session=True)
    except Exception as exc:
        out_f.close()
        try:
            os.unlink(logpath)
        except Exception:
            pass
        return {"id": job["id"], "ok": False, "error": "spawn openvpn: %s" % exc}
    iface = None
    ok = False
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if p.poll() is not None:
                break
            txt = read_text(logpath)
            if "Initialization Sequence Completed" in txt:
                ok = True
                break
            time.sleep(0.3)
        txt = read_text(logpath)
        if not ok:
            tail = txt[-300:].replace("\n", " | ")
            return {"id": job["id"], "ok": False, "error": "handshake 超时或失败", "log_tail": tail}
        m = re.search(r"(utun\d+)", txt)
        if m:
            iface = m.group(1)
        else:
            new = sorted(set(iface_names()) - before)
            if new:
                iface = new[0]
        if not iface:
            return {"id": job["id"], "ok": False, "error": "隧道已建立但未识别 utun 接口"}
        # 延迟：2 次取低；要求 HTTP 204
        best = None
        for _ in range(2):
            out = curl(["--interface", iface, "-s", "-o", "/dev/null",
                        "-w", "%{http_code} %{time_total}", "--max-time", "5", ctx["probe_url"]], 5000)
            parts = out.split()
            if len(parts) == 2 and parts[0] == "204":
                try:
                    ms = int(float(parts[1]) * 1000)
                except Exception:
                    continue
                best = ms if best is None else min(best, ms)
        if best is None:
            return {"id": job["id"], "ok": False, "iface": iface, "error": "隧道已建立但探测 URL 失败"}
        # 吞吐：5MB 或 8s 先到为准；依次尝试 speed_urls（Cloudflare 可能对代理 IP 返回 403）
        speed = 0.0
        for surl in (ctx.get("speed_urls") or [ctx["speed_url"]]):
            out = curl(["--interface", iface, "-s", "-o", "/dev/null",
                        "-w", "%{http_code} %{size_download} %{speed_download}", "--max-time",
                        str(ctx["throughput_seconds"]), surl], int(ctx["throughput_seconds"] * 1000) + 3000)
            parts = out.split()
            if len(parts) == 3:
                try:
                    code = parts[0]
                    total = int(float(parts[1]))
                    bps = float(parts[2])
                    if code == "200" and total >= 50000:
                        speed = round(bps / 1e6, 3) if bps > 0 else round(total / float(ctx["throughput_seconds"]) / 1e6, 3)
                        break
                except Exception:
                    continue
        return {"id": job["id"], "ok": True, "iface": iface, "latency_ms": best, "speed_mbps": speed}
    finally:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except Exception:
            try:
                p.terminate()
            except Exception:
                pass
        time.sleep(0.3)
        try:
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception:
            pass
        try:
            p.wait(timeout=3)
        except Exception:
            pass
        try:
            out_f.close()
        except Exception:
            pass
        try:
            os.unlink(logpath)
        except Exception:
            pass


def main():
    if len(sys.argv) < 2:
        print("usage: openvpn_worker.py jobs.json", file=sys.stderr)
        return 2
    ctx = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    results = {}
    lock = threading.Lock()
    q = queue.Queue()
    for j in ctx.get("jobs", []):
        q.put(j)

    def worker():
        while True:
            try:
                job = q.get_nowait()
            except queue.Empty:
                return
            try:
                r = run_job(job, ctx)
            except Exception as exc:
                r = {"id": job.get("id"), "ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
            with lock:
                results[job["id"]] = r

    threads = [threading.Thread(target=worker, daemon=True)
               for _ in range(max(1, int(ctx.get("workers", 4))))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    Path(ctx["results"]).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
