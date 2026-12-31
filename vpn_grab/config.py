"""vpn-grab 配置、路径与默认值。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

APP_NAME = "vpn-grab"
VERSION = "1.0.0"

# (id, 菜单显示名, 默认是否勾选) —— 顺序即菜单顺序
SOURCE_DEFAULTS = [
    ("vpngate", "VPNGate OpenVPN", True),
    ("freeclashnode", "FreeClashNode 网页", True),
    ("ripaojiedian", "ripaojiedian/freenode", True),
    ("pawdroid", "Pawdroid/Free-servers", True),
    ("mfuu", "mfuu/FreeProxies", True),
    ("mahdibland", "mahdibland/V2RayAggregator", True),
    ("freefq", "freefq/free（停更兜底）", False),
    ("ermaozi", "ermaozi/get_subscribe", False),
    ("v2rayfree", "free-nodes/v2rayfree", False),
    ("nodefree", "nodefree.org", False),
    ("v2rayshare", "v2rayshare.com", False),
    ("youneedawiki", "youneedawiki.com", False),
    ("merlinblog", "merlinblog.xyz", False),
]

DEFAULT_CONFIG = {
    "sources": {sid: on for sid, _label, on in SOURCE_DEFAULTS},
    "formats": {"clash": True, "uri": True, "ovpn": True},
    "flclash_push": True,
    "openvpn_verify": True,
    "schedule_minutes": 0,
    "latency_concurrency": 16,
    "throughput_concurrency": 4,
    "fetch_direct_timeout": 6,
    "fetch_proxy_timeout": 8,
    "fetch_retries": 2,
    "latency_timeout_ms": 5000,
    "latency_attempts": 2,
    "throughput_seconds": 8,
    "throughput_bytes": 5000000,
    "probe_url": "https://www.gstatic.com/generate_204",
    "speed_url": "https://speed.cloudflare.com/__down?bytes=5000000",
    "speed_url_fallbacks": ["https://download.thinkbroadband.com/5MB.zip"],
    "archive_keep": 10,
    "core_version": "v1.19.36",
    "core_sha256": "49ef7ee8877093f645c1c3b233af7846411591fca2c02c95e9626ae558536acb",
    "default_interval": "30m",
    "openvpn_workers": 4,
    "openvpn_timeout_s": 20,
    "login_item_enabled": False,
}


def data_dir() -> Path:
    return Path(os.environ.get("VPN_GRAB_HOME", str(Path.home() / ".vpn-grab")))


def venv_python() -> Path:
    return data_dir() / "venv" / "bin" / "python"


def bin_dir() -> Path:
    return data_dir() / "bin"


def logs_dir() -> Path:
    return data_dir() / "logs"


def run_dir() -> Path:
    return data_dir() / "run"


def cache_dir() -> Path:
    return data_dir() / "cache"


def dist_dir() -> Path:
    return data_dir() / "dist"


def ovpn_dir() -> Path:
    return dist_dir() / "ovpn"


def archive_dir() -> Path:
    return data_dir() / "archive"


def config_path() -> Path:
    return data_dir() / "config.json"


def agent_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.vpngrab.agent.plist"


def ensure_dirs() -> None:
    for d in (data_dir(), bin_dir(), logs_dir(), run_dir(), cache_dir(), dist_dir(), ovpn_dir(), archive_dir()):
        d.mkdir(parents=True, exist_ok=True)


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    ensure_dirs()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    p = config_path()
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
            cfg = _merge(cfg, saved if isinstance(saved, dict) else {})
        except Exception:
            # 配置损坏：留档后用默认值
            try:
                p.replace(p.with_suffix(".json.bad"))
            except Exception:
                pass
    # 保证 sources 包含所有默认源键
    for sid, _label, on in SOURCE_DEFAULTS:
        cfg["sources"].setdefault(sid, on)
    if not p.exists():
        save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    ensure_dirs()
    p = config_path()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def parse_duration(text: str) -> int:
    """'30m' / '1h' / '90s' / '1800' -> 秒"""
    t = str(text).strip().lower()
    try:
        if t.endswith("ms"):
            return max(1, int(t[:-2]) // 1000)
        if t.endswith("s"):
            return int(t[:-1])
        if t.endswith("m"):
            return int(t[:-1]) * 60
        if t.endswith("h"):
            return int(t[:-1]) * 3600
        return int(t)
    except Exception:
        raise ValueError("无法解析间隔: %r" % (text,))
