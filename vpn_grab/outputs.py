"""输出：Clash YAML、base64 URI 订阅、报告与归档。"""
from __future__ import annotations

import base64
import json
import os
import shutil
import time

import yaml

from .config import archive_dir, dist_dir, ovpn_dir
from .nodes import flag, region_label

MANUAL_GROUP = "🚀 手动选择"
AUTO_GROUP = "⚡ 自动选择"


def build_clash_config(alive_nodes, cfg):
    """alive_nodes: 已含 name / proxy / cc 的节点，按期望顺序排列。"""
    proxies = []
    for it in alive_nodes:
        p = dict(it["proxy"])
        p["name"] = it["name"]
        proxies.append(p)
    names = [it["name"] for it in alive_nodes]

    # 按地区分组（同 cc ≥2 才单列）
    by_cc = {}
    for it in alive_nodes:
        if it.get("cc"):
            by_cc.setdefault(it["cc"], []).append(it["name"])
    region_groups = []
    for cc, members in sorted(by_cc.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(members) >= 2:
            region_groups.append({
                "name": region_label(cc),
                "type": "url-test",
                "url": cfg["probe_url"],
                "interval": 300,
                "tolerance": 50,
                "proxies": members,
            })
    region_names = [g["name"] for g in region_groups]

    auto = {
        "name": AUTO_GROUP,
        "type": "url-test",
        "url": cfg["probe_url"],
        "interval": 300,
        "tolerance": 50,
        "proxies": names,
    }
    manual = {
        "name": MANUAL_GROUP,
        "type": "select",
        "proxies": [AUTO_GROUP] + region_names + names,
    }
    config = {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "info",
        "proxies": proxies,
        "proxy-groups": [manual, auto] + region_groups,
        "rules": ["MATCH," + MANUAL_GROUP],
    }
    return config


def dump_clash_yaml(alive_nodes, cfg) -> str:
    config = build_clash_config(alive_nodes, cfg)
    return yaml.safe_dump(config, allow_unicode=True, sort_keys=False, default_flow_style=False, width=4096)


def uri_subscription(alive_nodes):
    uris = [it["uri"] for it in alive_nodes if it.get("uri")]
    if not uris:
        return None
    return base64.b64encode(("\n".join(uris) + "\n").encode("utf-8")).decode("ascii")


def read_previous_report():
    p = dist_dir() / "report.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def carry_previous_ovpn():
    """定时/跳过 OpenVPN 时：保留上次通过验证的 .ovpn 与报告条目。"""
    prev = read_previous_report() or {}
    block = prev.get("openvpn") or {}
    verified = [v for v in (block.get("verified") or []) if v.get("verified_at")]
    out = ovpn_dir()
    out.mkdir(parents=True, exist_ok=True)
    for entry in verified:
        fname = entry.get("file") or ""
        src = out / fname
        if not fname or not src.exists():
            entry["file_missing"] = True
    return verified


def clean_ovpn_dir():
    out = ovpn_dir()
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.ovpn"):
        try:
            f.unlink()
        except Exception:
            pass


def write_ovpn_files(verified):
    """verified: [{file, content}] ；覆盖写入 dist/ovpn。返回写入的文件名列表。"""
    out = ovpn_dir()
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for v in verified:
        f = out / v["file"]
        f.write_text(v["content"], encoding="utf-8")
        written.append(v["file"])
    return written


def prune_archive(keep: int):
    root = archive_dir()
    if not root.exists():
        return
    dirs = sorted([d for d in root.iterdir() if d.is_dir()], key=lambda d: d.name, reverse=True)
    for d in dirs[keep:]:
        shutil.rmtree(d, ignore_errors=True)


def archive_dist():
    """把 dist/ 复制到 archive/<时间戳>/，保留最近 keep 份。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = archive_dir() / stamp
    n = 1
    while dest.exists():
        dest = archive_dir() / ("%s-%d" % (stamp, n))
        n += 1
    shutil.copytree(dist_dir(), dest)
    return dest


def write_report(report: dict):
    p = dist_dir() / "report.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)
