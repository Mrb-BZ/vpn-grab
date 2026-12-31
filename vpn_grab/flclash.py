"""把最新生成的 Clash 配置推送到 FlClash：
- 写入 FlClash 自己的 profiles/<id>.yaml（type=file 的本地配置）
- 在 FlClash 的 database.sqlite 里插入/更新唯一的托管配置（固定 id + 前缀 label），删除旧的托管版本
- 把偏好设置里的 currentProfileId 切到该配置
- 若 FlClash 正在运行：先让它正常退出，改完再重新打开（否则它内存里的旧配置不会刷新）

只动 vpn-grab 自己创建的配置（id=PROFILE_ID 或 label 以 "vpn-grab" 开头），不碰用户其它订阅。
任何一步失败都会从备份恢复并重新打开 FlClash。
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import time
from pathlib import Path

from . import config as C

PROFILE_ID = 816000000000000001
LABEL = "vpn-grab 自动更新"
APP_PATH = "/Applications/FlClash.app"
APP_PROC = "FlClash.app/Contents/MacOS/FlClash"
DOMAIN = "com.follow.clash"


class FlClashError(Exception):
    pass


def data_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "com.follow.clash"


def db_path() -> Path:
    return data_dir() / "database.sqlite"


def is_installed() -> bool:
    return db_path().exists() or Path(APP_PATH).exists()


def _pgrep(pattern: str):
    r = subprocess.run(["/usr/bin/pgrep", "-f", pattern], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def is_running() -> bool:
    return bool(_pgrep(APP_PROC))


def _port_open(port=7890) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def _quit_app(log):
    if not _pgrep(APP_PROC):
        return False
    try:
        subprocess.run(["/usr/bin/osascript", "-e", 'tell application "FlClash" to quit'],
                       capture_output=True, timeout=10)
    except Exception:
        pass
    for _ in range(24):
        if not _pgrep(APP_PROC):
            return True
        time.sleep(0.5)
    for pid in _pgrep(APP_PROC):
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
    for _ in range(16):
        if not _pgrep(APP_PROC):
            return True
        time.sleep(0.5)
    for pid in _pgrep(APP_PROC):
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass
    time.sleep(1)
    if _pgrep(APP_PROC):
        raise FlClashError("无法退出 FlClash")
    return True


def _launch_app(log):
    subprocess.run(["/usr/bin/open", "-a", "FlClash"], capture_output=True, timeout=15)
    deadline = time.time() + 25
    while time.time() < deadline:
        if _pgrep(APP_PROC) and _port_open(7890):
            time.sleep(0.5)
            return True
        if _pgrep(APP_PROC) and time.time() > deadline - 12:
            # 进程在但核心端口没起来：可能配置无效，让上层判定失败
            pass
        time.sleep(0.4)
    if _pgrep(APP_PROC):
        raise FlClashError("FlClash 已启动但核心端口 7890 未就绪（配置可能未被接受）")
    raise FlClashError("FlClash 重新启动失败")


def _read_prefs() -> dict:
    r = subprocess.run(["/usr/bin/defaults", "read", DOMAIN, "flutter.config"],
                       capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        raise FlClashError("读取 FlClash 偏好设置失败: " + (r.stderr or "").strip()[:120])
    return json.loads(r.stdout)


def _write_prefs(obj: dict):
    s = json.dumps(obj, ensure_ascii=True, separators=(",", ":"))
    r = subprocess.run(["/usr/bin/defaults", "write", DOMAIN, "flutter.config", "-string", s],
                       capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        raise FlClashError("写入 FlClash 偏好设置失败: " + (r.stderr or "").strip()[:120])


def backup_dir() -> Path:
    return C.data_dir() / "backups" / "flclash"


def _backup(prefs: dict):
    b = backup_dir()
    if b.exists():
        shutil.rmtree(b)
    b.mkdir(parents=True)
    d = data_dir()
    for name in ("database.sqlite", "database.sqlite-wal", "database.sqlite-shm"):
        p = d / name
        if p.exists():
            shutil.copy2(p, b / name)
    shutil.copytree(d / "profiles", b / "profiles")
    (b / "flutter_config.json").write_text(json.dumps(prefs, ensure_ascii=False), encoding="utf-8")


def _restore(log):
    b = backup_dir()
    d = data_dir()
    if not (b / "database.sqlite").exists():
        raise FlClashError("没有可用的 FlClash 备份")
    for name in ("database.sqlite", "database.sqlite-wal", "database.sqlite-shm"):
        src, dst = b / name, d / name
        if src.exists():
            shutil.copy2(src, dst)
        elif dst.exists():
            dst.unlink()
    if (d / "profiles").exists():
        shutil.rmtree(d / "profiles")
    shutil.copytree(b / "profiles", d / "profiles")
    prefs = json.loads((b / "flutter_config.json").read_text(encoding="utf-8"))
    _write_prefs(prefs)


def push(yaml_text: str, cfg=None, log=print) -> dict:
    """把 yaml_text 推成 FlClash 当前配置。返回 {ok, profile_id, label, restarted, replaced, error?}。"""
    res = {"ok": False, "profile_id": PROFILE_ID, "label": LABEL, "restarted": False}
    if not is_installed():
        res["error"] = "未安装 FlClash"
        log("跳过推送到 FlClash：未安装 FlClash")
        return res
    db = db_path()
    if not db.exists():
        res["error"] = "未找到 FlClash 数据库"
        log("跳过推送到 FlClash：未找到 FlClash 数据库")
        return res
    C.ensure_dirs()
    was_running = is_running()
    res["was_running"] = was_running
    prefs = None
    backup_made = False
    replaced = []
    try:
        if was_running:
            log("FlClash 正在运行：先让它退出，改完配置后重新打开…")
            _quit_app(log)
        time.sleep(0.8)  # 等 WAL 落盘/文件句柄释放
        prefs = _read_prefs()
        _backup(prefs)
        backup_made = True

        d = data_dir()
        ypath = d / "profiles" / ("%d.yaml" % PROFILE_ID)
        tmp = ypath.with_suffix(".yaml.tmp")
        tmp.write_text(yaml_text, encoding="utf-8")
        os.replace(tmp, ypath)

        conn = sqlite3.connect(str(db), timeout=20, isolation_level=None)
        try:
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT id,label FROM profiles").fetchall()
            managed = [int(r[0]) for r in old
                       if int(r[0]) == PROFILE_ID or str(r[1] or "").startswith("vpn-grab")]
            for mid in managed:
                conn.execute("DELETE FROM profiles WHERE id=?", (mid,))
            now = int(time.time())
            conn.execute(
                'INSERT INTO profiles (id,type,label,current_group_name,url,age_secret_key,last_update_date,'
                'extend_type,script_id,match_target,exit_targets,auto_update_duration_millis,subscription_info,'
                'auto_update,trust_inbounds,selected_map,unfold_set,"order",overrides) '
                'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (PROFILE_ID, "file", LABEL, None, "", "", now, "standard", None, None, "{}",
                 86400000, None, 0, 0, "{}", "[]", 0, None))
            conn.execute("COMMIT")
        finally:
            conn.close()
        res["updated_at"] = now
        for mid in managed:
            replaced.append(mid)
            if mid == PROFILE_ID:
                continue
            try:
                (d / "profiles" / ("%d.yaml" % mid)).unlink()
            except FileNotFoundError:
                pass
            shutil.rmtree(d / "profiles" / "providers" / str(mid), ignore_errors=True)
        res["replaced"] = replaced

        prefs["currentProfileId"] = PROFILE_ID
        _write_prefs(prefs)

        if was_running:
            _launch_app(log)
            res["restarted"] = True
            time.sleep(1.6)
            p2 = _read_prefs()
            if int(p2.get("currentProfileId") or 0) != PROFILE_ID:
                raise FlClashError("FlClash 启动后没有采用新配置（currentProfileId=%r）" % p2.get("currentProfileId"))
            if not _port_open(7890):
                raise FlClashError("FlClash 核心端口 7890 未恢复")
        res["ok"] = True
        log("已推送到 FlClash：「%s」已设为当前配置，旧托管版本已删除/替换" % LABEL)
        if was_running:
            log("FlClash 已重启并加载新配置")
        return res
    except Exception as exc:
        res["error"] = "%s: %s" % (type(exc).__name__, exc)
        log("推送到 FlClash 失败：%s" % res["error"])
        if backup_made:
            try:
                _restore(log)
                log("已从备份恢复 FlClash 配置")
            except Exception as rexc:
                log("恢复 FlClash 备份失败: %s" % rexc)
        try:
            if was_running and not is_running():
                _launch_app(log)
        except Exception as lexc:
            log("重新打开 FlClash 失败: %s" % lexc)
        return res
