#!/usr/bin/env python3
"""vpn-grab 命令行入口。不带参数 = 跑一次；--menubar 启动菜单栏 App。"""
from __future__ import annotations

import argparse
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

from . import config as C

PHASE_LABEL = {
    "fetch": "抓取源", "latency": "延迟测速", "throughput": "吞吐测速",
    "openvpn-install": "安装 OpenVPN", "openvpn": "OpenVPN 验证", "flclash": "推送 FlClash", "done": "完成",
}


def _log(msg):
    print("[vpn-grab %s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def _progress_printer():
    state = {"phase": None, "last": 0.0}

    def cb(phase, done, total):
        now = time.time()
        if phase != state["phase"] or now - state["last"] > 1.0 or (total and done == total):
            state["phase"] = phase
            state["last"] = now
            label = PHASE_LABEL.get(phase, phase)
            if total:
                print("  %s %d/%d" % (label, done, total), flush=True)
            else:
                print("  %s" % label, flush=True)

    return cb


def _project_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def install_agent(interval_seconds: int, cfg: dict | None = None):
    plist_path = C.agent_plist_path()
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    C.ensure_dirs()
    payload = {
        "Label": "com.vpngrab.agent",
        "ProgramArguments": [str(C.venv_python()), "-m", "vpn_grab.cli", "--once", "--scheduled"],
        "EnvironmentVariables": {"PYTHONPATH": str(_project_dir()), "VPN_GRAB_HOME": str(C.data_dir())},
        "WorkingDirectory": str(_project_dir()),
        "StartInterval": int(interval_seconds),
        "RunAtLoad": False,
        "StandardOutPath": str(C.logs_dir() / "launchd.out.log"),
        "StandardErrorPath": str(C.logs_dir() / "launchd.err.log"),
        "ProcessType": "Background",
    }
    with open(plist_path, "wb") as f:
        plistlib.dump(payload, f)
    uid = os.getuid()
    domain = "gui/%d" % uid
    subprocess.run(["launchctl", "bootout", domain, str(plist_path)], capture_output=True, text=True)
    r = subprocess.run(["launchctl", "bootstrap", domain, str(plist_path)], capture_output=True, text=True)
    if r.returncode != 0:
        subprocess.run(["launchctl", "load", "-w", str(plist_path)], capture_output=True, text=True)
    return plist_path


def uninstall_agent():
    plist_path = C.agent_plist_path()
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", "gui/%d" % uid, str(plist_path)], capture_output=True, text=True)
    try:
        plist_path.unlink()
    except FileNotFoundError:
        pass
    return plist_path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="vpn-grab", description="一键抓取免费代理节点 + VPNGate 配置，真实测速后输出订阅")
    p.add_argument("--menubar", action="store_true", help="启动原生菜单栏 App")
    p.add_argument("--once", action="store_true", help="跑一次（默认）")
    p.add_argument("--every", metavar="DUR", help="前台循环，如 30m / 1h；定时触发会跳过 OpenVPN 验证并保留上次通过的 .ovpn")
    p.add_argument("--scheduled", action="store_true", help="定时/后台模式：跳过需要授权框的 OpenVPN 验证")
    p.add_argument("--no-openvpn", action="store_true", help="本次跳过 OpenVPN 验证")
    p.add_argument("--no-flclash", action="store_true", help="本次不推送到 FlClash（不重启 FlClash）")
    p.add_argument("--proxy", help="指定 HTTP 代理，如 http://127.0.0.1:7890")
    p.add_argument("--sources", help="逗号分隔的来源 ID，覆盖配置（如 ripaojiedian,pawdroid）")
    p.add_argument("--formats", help="逗号分隔的输出格式，覆盖配置（clash,uri,ovpn）")
    p.add_argument("--update-core", action="store_true", help="重新下载并校验 mihomo 内核")
    p.add_argument("--install-agent", action="store_true", help="安装 launchd 定时任务")
    p.add_argument("--uninstall-agent", action="store_true", help="卸载 launchd 定时任务")
    p.add_argument("--version", action="store_true")
    args = p.parse_args(argv)

    if args.version:
        print("%s %s" % (C.APP_NAME, C.VERSION))
        return 0
    cfg = C.load_config()
    if args.sources:
        chosen = {s.strip() for s in args.sources.split(",") if s.strip()}
        unknown = chosen - set(cfg["sources"])
        if unknown:
            print("未知来源: %s" % ", ".join(sorted(unknown)), file=sys.stderr)
            return 2
        for sid in cfg["sources"]:
            cfg["sources"][sid] = sid in chosen
    if args.formats:
        chosen = {s.strip().lower() for s in args.formats.split(",") if s.strip()}
        unknown = chosen - set(cfg["formats"])
        if unknown:
            print("未知格式: %s" % ", ".join(sorted(unknown)), file=sys.stderr)
            return 2
        for k in cfg["formats"]:
            cfg["formats"][k] = k in chosen

    if args.menubar:
        from .menubar import main as menubar_main
        menubar_main()
        return 0
    if args.update_core:
        from .core import ensure_core
        try:
            ensure_core(cfg, _log, update=True)
            return 0
        except Exception as exc:
            _log("内核更新失败: %s" % exc)
            return 1
    if args.install_agent:
        secs = C.parse_duration(args.every or cfg.get("default_interval", "30m"))
        path = install_agent(secs)
        print("已安装 launchd 定时任务（每 %d 秒）：%s" % (secs, path))
        print("定时运行会跳过 OpenVPN 验证并保留上次人工验证通过的 .ovpn。卸载：vpn-grab --uninstall-agent")
        return 0
    if args.uninstall_agent:
        path = uninstall_agent()
        print("已卸载 launchd 定时任务：%s" % path)
        return 0

    from .pipeline import run_once
    if not any(cfg["sources"].values()):
        _log("没有勾选任何来源")
        return 2

    def do_run(scheduled):
        return run_once(cfg, scheduled=scheduled, do_openvpn=not args.no_openvpn,
                        do_flclash=not args.no_flclash, log=_log,
                        progress=_progress_printer(), proxy=args.proxy)

    if args.every:
        try:
            interval = C.parse_duration(args.every)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        _log("前台循环模式：每 %d 秒抓取一次（Ctrl-C 退出）" % interval)
        while True:
            try:
                report = do_run(True)
            except KeyboardInterrupt:
                return 130
            except Exception as exc:
                _log("运行失败: %s" % exc)
                report = None
            try:
                time.sleep(interval)
            except KeyboardInterrupt:
                return 130
    try:
        report = do_run(bool(args.scheduled))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        _log("运行失败: %s" % exc)
        return 1
    if report and report.get("sources") and not any(s.get("ok") for s in report["sources"]) \
            and report.get("stats", {}).get("unique", 0) == 0:
        _log("所有来源均失败，非零退出")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
