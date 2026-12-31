"""OpenVPN：代装 Homebrew + openvpn（管理员授权）、消毒 .ovpn、授权运行验证 worker。"""
from __future__ import annotations

import getpass
import json
import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from . import config as C

OPENVPN_CANDIDATES = ["/opt/homebrew/sbin/openvpn", "/opt/homebrew/bin/openvpn",
                      "/usr/local/sbin/openvpn", "/usr/local/bin/openvpn"]

# 可执行/落盘类指令：输出与测试都剥离
EXEC_DIRECTIVES = {
    "script-security", "up", "down", "up-restart", "route-up", "route-pre-down", "ipchange",
    "plugin", "tls-verify", "iproute", "client-connect", "client-disconnect", "learn-address",
    "auth-user-pass-verify", "writepid", "log", "log-append", "status", "management",
    "management-client-user", "management-client-group", "daemon", "system", "chroot",
}
# 仅测试副本额外剥离：路由类（不接管默认路由）+ 凭据交互（命令行提供 vpn/vpn）
TEST_STRIP = {
    "redirect-gateway", "route", "route-ipv6", "route-gateway", "route-metric", "dhcp-option",
    "block-outside-dns", "pull-filter", "auth-user-pass", "cd", "user", "group",
}


class OpenVPNError(Exception):
    pass


def find_openvpn():
    for c in OPENVPN_CANDIDATES:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    w = shutil.which("openvpn")
    return w


def sanitize_ovpn(text: str, for_test: bool = False) -> str:
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            out.append(line)
            continue
        name = s.split()[0].lstrip("-").lower()
        if name in EXEC_DIRECTIVES:
            continue
        if for_test and name in TEST_STRIP:
            continue
        out.append(line)
    return "\n".join(out).rstrip() + "\n"


def ovpn_filename(item: dict, used=None) -> str:
    cc = (item.get("cc") or "XX").upper()
    ip = str(item.get("ip") or "unknown").replace(":", "-")
    base = "%s_%s" % (cc, ip)
    name = base + ".ovpn"
    if used is not None:
        n = 2
        while name in used:
            name = "%s_%d.ovpn" % (base, n)
            n += 1
        used.add(name)
    return name


def run_admin(command: str, timeout: int = 3600) -> subprocess.CompletedProcess:
    """用系统授权对话框（with administrator privileges）执行一条 shell 命令。"""
    esc = command.replace("\\", "\\\\").replace('"', '\\"')
    script = 'do shell script "%s" with administrator privileges' % esc
    try:
        r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        raise OpenVPNError("管理员授权超时（%ss）" % timeout)
    if r.returncode != 0:
        raise OpenVPNError("管理员授权被取消或执行失败: %s" % ((r.stderr or "").strip()[-300:],))
    return r


def _brew_env(proxy):
    env = os.environ.copy()
    env["NONINTERACTIVE"] = "1"
    env["HOMEBREW_NO_AUTO_UPDATE"] = "1"
    env["HOMEBREW_NO_ANALYTICS"] = "1"
    env["HOMEBREW_NO_ENV_HINTS"] = "1"
    env["HOMEBREW_NO_INSTALL_CLEANUP"] = "1"
    if proxy:
        env["http_proxy"] = proxy
        env["https_proxy"] = proxy
        env["HTTP_PROXY"] = proxy
        env["HTTPS_PROXY"] = proxy
    return env


def ensure_openvpn_installed(cfg: dict, proxy: str = None, log=print) -> str:
    """没有 openvpn 时就地安装：管理员授权建 /opt/homebrew → 官方脚本装 Homebrew → brew install openvpn。"""
    found = find_openvpn()
    if found:
        return found
    brew = "/opt/homebrew/bin/brew"
    env = _brew_env(proxy)
    if not os.path.exists(brew):
        log("弹出系统授权框：创建 /opt/homebrew（Homebrew 前缀目录）")
        user = getpass.getuser()
        mk = ("/bin/mkdir -p /opt/homebrew && /usr/sbin/chown -R %s:admin /opt/homebrew && "
              "/bin/chmod -R g+rwX /opt/homebrew" % shlex.quote(user))
        run_admin(mk, timeout=120)
        log("安装 Homebrew（官方脚本，需几分钟）…")
        cmd = "/usr/bin/curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh | /bin/bash"
        r = subprocess.run(["/bin/bash", "-c", cmd], env=env, capture_output=True, text=True, timeout=1800)
        if r.returncode != 0 or not os.path.exists(brew):
            raise OpenVPNError("Homebrew 安装失败: %s" % ((r.stderr or r.stdout or "")[-500:],))
    if not find_openvpn():
        log("brew install openvpn（含 lz4/lzo/openssl@4/pkcs11-helper）…")
        r = subprocess.run([brew, "install", "openvpn"], env=env, capture_output=True, text=True,
                           timeout=1800)
        if r.returncode != 0:
            raise OpenVPNError("brew install openvpn 失败: %s" % ((r.stderr or r.stdout or "")[-500:],))
    found = find_openvpn()
    if not found:
        raise OpenVPNError("openvpn 安装后仍未找到可执行文件")
    return found


def verify_ovpn(items, cfg, log=print, progress=None):
    """items: [{ovpn, ip, cc, port, ...}]。以一次管理员授权运行 root worker 批量验证。
    返回与 items 等长的结果列表 [{ok, latency_ms, speed_mbps, error}]。"""
    binary = find_openvpn()
    if not binary:
        raise OpenVPNError("openvpn 未安装")
    work = C.run_dir() / ("openvpn-" + time.strftime("%Y%m%d-%H%M%S"))
    work.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i, it in enumerate(items):
        test_cfg = sanitize_ovpn(it["ovpn"], for_test=True)
        p = work / ("test-%03d.ovpn" % i)
        p.write_text(test_cfg, encoding="utf-8")
        jobs.append({"id": "%03d" % i, "config": str(p), "ip": it.get("ip", ""),
                     "timeout": int(cfg.get("openvpn_timeout_s", 20))})
    auth = work / "auth.txt"
    auth.write_text("vpn\nvpn\n", encoding="utf-8")
    results_path = work / "results.json"
    ctx = {
        "openvpn": binary, "jobs": jobs, "auth": str(auth),
        "probe_url": cfg["probe_url"], "speed_url": cfg["speed_url"],
        "speed_urls": [cfg["speed_url"]] + list(cfg.get("speed_url_fallbacks") or []),
        "throughput_seconds": float(cfg["throughput_seconds"]),
        "throughput_bytes": int(cfg["throughput_bytes"]),
        "workers": int(cfg.get("openvpn_workers", 4)),
        "results": str(results_path),
    }
    jobs_path = work / "jobs.json"
    jobs_path.write_text(json.dumps(ctx, ensure_ascii=False, indent=2), encoding="utf-8")
    worker = Path(__file__).with_name("openvpn_worker.py")
    worker_log = C.logs_dir() / "openvpn-worker.log"
    cmd = " ".join(shlex.quote(x) for x in ["/usr/bin/python3", str(worker), str(jobs_path)]) + \
        " >> " + shlex.quote(str(worker_log)) + " 2>&1"
    log("弹出系统授权框：以管理员权限运行 OpenVPN 验证（%d 个配置）…" % len(jobs))
    run_admin(cmd, timeout=3600 + 30 * len(jobs))
    if not results_path.exists():
        raise OpenVPNError("OpenVPN 验证器未产出结果，见日志 %s" % worker_log)
    raw = json.loads(results_path.read_text(encoding="utf-8"))
    out = []
    for job in jobs:
        r = raw.get(job["id"]) or {"ok": False, "error": "no result"}
        out.append(r)
        if progress:
            progress(len(out), len(jobs))
    return out
