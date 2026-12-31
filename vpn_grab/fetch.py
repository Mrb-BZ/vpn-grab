"""HTTP 拉取层：直连优先 → 环境变量代理 → scutil --proxy → 常见端口探活；带重试退避。

用系统 curl 作为 HTTP 客户端：本机 FlClash 本地代理在 Python urllib 的 TLS-over-CONNECT 下会间歇
"EOF occurred in violation of protocol"，而 curl 经同一代理稳定可用；curl 同时负责 gzip 解压。
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import time

CURL = shutil.which("curl") or "/usr/bin/curl"


class FetchError(Exception):
    pass


def _short(text: str) -> str:
    return " ".join((text or "").split())[:100]


def discover_proxies(explicit=None):
    """按 环境变量 → scutil --proxy → 常见本地端口探活 顺序给出候选 HTTP 代理。"""
    cands = []

    def add(p):
        if not p:
            return
        p = str(p).strip()
        if "://" not in p:
            p = "http://" + p
        if not p.lower().startswith("http://"):
            return  # 只处理 http 代理
        p = p.rstrip("/")
        if p not in cands:
            cands.append(p)

    add(explicit)
    for k in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        add(os.environ.get(k))
    try:
        out = subprocess.run(["/usr/sbin/scutil", "--proxy"], capture_output=True, text=True, timeout=5).stdout
        if re.search(r"HTTPEnable\s*:\s*1", out):
            h = re.search(r"HTTPProxy\s*:\s*(\S+)", out)
            p = re.search(r"HTTPPort\s*:\s*(\d+)", out)
            if h and p:
                add("http://%s:%s" % (h.group(1), p.group(1)))
        if re.search(r"HTTPSEnable\s*:\s*1", out):
            h = re.search(r"HTTPSProxy\s*:\s*(\S+)", out)
            p = re.search(r"HTTPSPort\s*:\s*(\d+)", out)
            if h and p:
                add("http://%s:%s" % (h.group(1), p.group(1)))
    except Exception:
        pass
    for port in (7890, 7891, 1087, 1080):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                add("http://127.0.0.1:%d" % port)
        except OSError:
            pass
    return cands


class Fetcher:
    def __init__(self, proxy=None, direct_timeout=6, proxy_timeout=8, retries=2):
        self.direct_timeout = direct_timeout
        self.proxy_timeout = proxy_timeout
        self.retries = retries
        self.proxies = discover_proxies(proxy)
        self.sticky = None
        self.stats = {"direct_ok": 0, "proxy_ok": 0, "fail": 0}

    def _curl_get(self, url, proxy, timeout):
        args = [CURL, "-sS", "-f", "-L", "--compressed", "-m", str(timeout),
                "--connect-timeout", str(min(timeout, 6))]
        if proxy:
            args += ["-x", proxy]
        args.append(url)
        try:
            r = subprocess.run(args, capture_output=True, timeout=timeout + 5)
        except subprocess.TimeoutExpired:
            raise FetchError("timeout")
        if r.returncode != 0:
            raise FetchError("curl rc=%d %s" % (r.returncode, _short(r.stderr.decode("utf-8", "replace"))))
        return r.stdout

    def get(self, url: str, decompress: bool = True) -> bytes:
        """拉取字节。直连 6s 失败 → 代理（退避重试）。失败抛 FetchError。"""
        errors = []
        try:
            data = self._curl_get(url, None, self.direct_timeout)
            self.stats["direct_ok"] += 1
            return data
        except Exception as exc:
            errors.append("direct: %s" % _short(str(exc)))
        proxies = list(self.proxies)
        if self.sticky and self.sticky in proxies:
            proxies.remove(self.sticky)
            proxies.insert(0, self.sticky)
        for proxy in proxies:
            for attempt in range(self.retries + 1):
                try:
                    data = self._curl_get(url, proxy, self.proxy_timeout)
                    self.sticky = proxy
                    self.stats["proxy_ok"] += 1
                    return data
                except Exception as exc:
                    errors.append("%s#%d: %s" % (proxy, attempt + 1, _short(str(exc))))
                    if attempt < self.retries:
                        time.sleep(1.0 * (attempt + 1))
        self.stats["fail"] += 1
        raise FetchError("; ".join(errors[-4:]) or "no egress")

    def get_text(self, url: str) -> str:
        return self.get(url).decode("utf-8", "replace")
