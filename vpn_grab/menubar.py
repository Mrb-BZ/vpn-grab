"""原生菜单栏 App（rumps + pyobjc）。极简菜单：勾选即设置。"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

import rumps

from . import config as C
from . import outputs

PHASE_LABEL = {"fetch": "抓取源", "latency": "延迟测速", "throughput": "吞吐测速",
               "openvpn-install": "安装 OpenVPN", "openvpn": "OpenVPN 验证"}


def _project_app() -> str:
    p = os.environ.get("VPN_GRAB_APP_PATH")
    if p:
        return p
    return str(Path(__file__).resolve().parent.parent / "vpn-grab.app")


class VPNGrabApp(rumps.App):
    def __init__(self):
        super().__init__("vpn-grab", title="VPN", quit_button=None)
        self.cfg = C.load_config()
        self._lock = threading.Lock()
        self._ui = {"phase": "idle", "done": 0, "total": 0, "alive": None, "error": None,
                    "running": False, "report": None}
        self._next_run = None

        self.status_item = rumps.MenuItem(self._initial_status())
        self.start_item = rumps.MenuItem("🚀 立即抓取", callback=self.on_start)

        self.sources_menu = rumps.MenuItem("来源")
        self._source_items = {}
        for sid, label, _on in C.SOURCE_DEFAULTS:
            item = rumps.MenuItem(label, callback=lambda sender, sid=sid: self.on_toggle_source(sender, sid))
            item.state = 1 if self.cfg["sources"].get(sid) else 0
            self._source_items[sid] = item
            self.sources_menu.add(item)

        self.formats_menu = rumps.MenuItem("格式")
        self._format_items = {}
        for key, label in (("clash", "Clash YAML"), ("uri", "base64 URI 订阅"), ("ovpn", "OpenVPN .ovpn")):
            item = rumps.MenuItem(label, callback=lambda sender, key=key: self.on_toggle_format(sender, key))
            item.state = 1 if self.cfg["formats"].get(key, True) else 0
            self._format_items[key] = item
            self.formats_menu.add(item)

        self.schedule_menu = rumps.MenuItem("定时")
        self._schedule_items = {}
        for minutes, label in ((0, "关闭"), (30, "每 30 分钟"), (60, "每 60 分钟")):
            item = rumps.MenuItem(label, callback=lambda sender, m=minutes: self.on_schedule(sender, m))
            item.state = 1 if int(self.cfg.get("schedule_minutes", 0) or 0) == minutes else 0
            self._schedule_items[minutes] = item
            self.schedule_menu.add(item)

        self.login_item = rumps.MenuItem("登录时启动", callback=self.on_login_item)
        self.login_item.state = 1 if self.cfg.get("login_item_enabled") else 0
        self.open_item = rumps.MenuItem("打开输出文件夹", callback=self.on_open_folder)
        self.quit_item = rumps.MenuItem("退出", callback=self.on_quit)

        self.menu = [self.status_item, None, self.start_item, self.sources_menu, self.formats_menu,
                     self.schedule_menu, None, self.login_item, self.open_item, None, self.quit_item]
        self._timer = rumps.Timer(self._tick, 0.3)
        self._timer.start()

    # ------------------------------------------------------------ helpers
    def _initial_status(self):
        prev = outputs.read_previous_report()
        if not prev:
            return "状态：尚未抓取"
        st = prev.get("stats", {}) or {}
        return "最近：存活 %s 个节点 · %s" % (st.get("alive", "?"), (prev.get("generated_at") or "")[:16].replace("T", " "))

    def _launch_run(self):
        with self._lock:
            if self._ui["running"]:
                return
            self._ui.update({"running": True, "phase": "fetch", "done": 0, "total": 0, "alive": None,
                             "error": None, "report": None})
        threading.Thread(target=self._run_pipeline, daemon=True).start()

    def _run_pipeline(self):
        def progress(phase, done, total):
            with self._lock:
                self._ui.update({"phase": phase, "done": done, "total": total})

        try:
            from .pipeline import run_once
            cfg = C.load_config()
            report = run_once(cfg, scheduled=False, do_openvpn=True, log=lambda m: None, progress=progress)
            with self._lock:
                self._ui.update({"running": False, "phase": "done", "alive": report["stats"]["alive"],
                                 "report": report})
        except Exception as exc:
            with self._lock:
                self._ui.update({"running": False, "phase": "error", "error": "%s: %s" % (type(exc).__name__, exc)})

    # ------------------------------------------------------------ callbacks
    def on_start(self, _sender):
        self._next_run = None
        self._launch_run()

    def on_toggle_source(self, sender, sid):
        new = 0 if sender.state else 1
        sender.state = new
        self.cfg = C.load_config()
        self.cfg["sources"][sid] = bool(new)
        C.save_config(self.cfg)

    def on_toggle_format(self, sender, key):
        new = 0 if sender.state else 1
        sender.state = new
        self.cfg = C.load_config()
        self.cfg["formats"][key] = bool(new)
        C.save_config(self.cfg)

    def on_schedule(self, _sender, minutes):
        self.cfg = C.load_config()
        self.cfg["schedule_minutes"] = int(minutes)
        C.save_config(self.cfg)
        for m, item in self._schedule_items.items():
            item.state = 1 if m == minutes else 0
        self._next_run = None

    def on_login_item(self, sender):
        app = _project_app()
        if sender.state:
            script = ('tell application "System Events" to delete every login item whose path is "%s"'
                      % app.replace('"', '\\"'))
            want = False
        else:
            script = ('tell application "System Events" to make login item at end with properties '
                      '{path:"%s", hidden:false}' % app.replace('"', '\\"'))
            want = True
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=20)
            ok = (r.returncode == 0)
            err = (r.stderr or "").strip()
        except Exception as exc:
            ok, err = False, str(exc)
        if ok:
            sender.state = 1 if want else 0
            self.cfg = C.load_config()
            self.cfg["login_item_enabled"] = want
            C.save_config(self.cfg)
        else:
            rumps.notification("vpn-grab", "登录项设置失败", err[:180] or "请检查系统设置")

    def on_open_folder(self, _sender):
        C.ensure_dirs()
        subprocess.Popen(["/usr/bin/open", str(C.dist_dir())])

    def on_quit(self, _sender):
        rumps.quit_application()

    # ------------------------------------------------------------ UI tick
    def _tick(self, _timer):
        with self._lock:
            st = dict(self._ui)
        running = st.get("running")
        phase = st.get("phase")
        if running:
            if phase == "openvpn-install":
                self.title = "VPN 安装…"
            elif phase in PHASE_LABEL and st.get("total"):
                self.title = "VPN %d/%d" % (st.get("done") or 0, st.get("total") or 0)
            else:
                self.title = "VPN …"
        elif phase == "done":
            alive = st.get("alive") or 0
            report = st.get("report") or {}
            stats = report.get("stats", {}) or {}
            ovpn = report.get("openvpn", {}) or {}
            self.title = "VPN ✓%d" % alive
            self.status_item.title = "最近：存活 %d · 失败 %d · OpenVPN %d · %s" % (
                alive, stats.get("dead", 0), len(ovpn.get("verified", [])), time.strftime("%H:%M"))
            try:
                rumps.notification("vpn-grab", "抓取完成",
                                   "存活 %d · 失败 %d · OpenVPN %d · 耗时 %.0fs" % (
                                       alive, stats.get("dead", 0), len(ovpn.get("verified", [])),
                                       report.get("duration_s", 0)))
            except Exception:
                pass
            with self._lock:
                self._ui["phase"] = "idle"
                self._ui["running"] = False
            phase = "idle"
            running = False
        elif phase == "error":
            err = st.get("error") or ""
            self.title = "VPN ⚠"
            self.status_item.title = "上次失败：%s" % err[:60]
            try:
                rumps.notification("vpn-grab", "抓取失败", err[:180])
            except Exception:
                pass
            with self._lock:
                self._ui["phase"] = "idle"
                self._ui["error"] = None
                self._ui["running"] = False
            phase = "idle"
            running = False

        # 菜单定时（前台循环内嵌）
        minutes = int(self.cfg.get("schedule_minutes", 0) or 0)
        if minutes and not running and phase == "idle":
            now = time.time()
            if self._next_run is None:
                self._next_run = now + minutes * 60
            elif now >= self._next_run:
                self._next_run = now + minutes * 60
                self._launch_run()


def main():
    # 以 accessory 身份运行：不占 Dock、不接管顶部应用菜单，只在菜单栏挂 VPN 按钮
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    app = VPNGrabApp()
    app.run()


if __name__ == "__main__":
    main()
