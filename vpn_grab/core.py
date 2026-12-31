"""mihomo 内核管理 + 真实延迟/吞吐测速。"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import queue
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

from . import config as C
from .fetch import Fetcher

_UA = "vpn-grab/1.0"


class CoreError(Exception):
    pass


def core_binary() -> Path:
    return C.bin_dir() / "mihomo"


def _tail(text: str, n: int = 600) -> str:
    text = text or ""
    return text[-n:]


CORE_ASSET_SIZE = 22903729


def _curl_fetch_asset(url, dest: Path, proxy, per_attempt_timeout=60, max_stalls=2, overall_timeout=600):
    """用系统 curl 断点续传下载到 dest；到预期大小返回 True。"""
    import shutil as _shutil
    curl = _shutil.which("curl") or "/usr/bin/curl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    stalls = 0
    while time.time() - t0 < overall_timeout:
        before = dest.stat().st_size if dest.exists() else 0
        if before == CORE_ASSET_SIZE:
            return True
        if before > CORE_ASSET_SIZE:
            try:
                dest.unlink()
            except Exception:
                pass
            return False
        args = [curl, "-sS", "-L", "-C", "-", "-m", str(per_attempt_timeout), "-o", str(dest)]
        if proxy:
            args += ["-x", proxy]
        args.append(url)
        try:
            subprocess.run(args, capture_output=True, timeout=per_attempt_timeout + 15)
        except Exception:
            pass
        after = dest.stat().st_size if dest.exists() else 0
        if after == CORE_ASSET_SIZE:
            return True
        if after > before:
            stalls = 0
        else:
            stalls += 1
            if stalls >= max_stalls:
                return False
        time.sleep(0.5)
    return dest.exists() and dest.stat().st_size == CORE_ASSET_SIZE


def ensure_core(cfg: dict, log=print, update: bool = False) -> Path:
    b = core_binary()
    if b.exists() and os.access(b, os.X_OK) and not update:
        return b
    ver = cfg["core_version"]
    expected = cfg["core_sha256"]
    C.ensure_dirs()
    asset = C.cache_dir() / ("mihomo-darwin-arm64-%s.gz" % ver)

    def _valid():
        if not asset.exists() or asset.stat().st_size != CORE_ASSET_SIZE:
            return False
        return hashlib.sha256(asset.read_bytes()).hexdigest() == expected

    if update and asset.exists() and not _valid():
        try:
            asset.unlink()
        except Exception:
            pass
    if update and b.exists():
        try:
            b.unlink()
        except Exception:
            pass
    if not _valid():
        official = ("https://github.com/MetaCubeX/mihomo/releases/download/%s/"
                    "mihomo-darwin-arm64-%s.gz" % (ver, ver))
        mirrors = ["https://gh-proxy.com/" + official, "https://ghproxy.net/" + official]
        from .fetch import discover_proxies
        proxies = discover_proxies(None)
        log("下载 mihomo %s（%.1f MB，sha256 校验，断点续传）…" % (ver, CORE_ASSET_SIZE / 1e6))
        methods = []
        for p in proxies[:2]:
            methods.append((official, p, 70, 420))
        for m in mirrors:
            methods.append((m, None, 50, 300))
        methods.append((official, None, 40, 200))
        done = False
        for _round in range(2):
            for url, proxy, per, overall in methods:
                if _valid():
                    done = True
                    break
                log("  下载通道 %s%s …" % (url.split("/")[2], (" via " + proxy) if proxy else ""))
                _curl_fetch_asset(url, asset, proxy, per, 2, overall)
                if _valid():
                    done = True
                    break
            if done:
                break
        if not _valid():
            raise CoreError("下载 mihomo 失败：所有下载通道均未完成或 sha256 校验失败")
    raw = gzip.decompress(asset.read_bytes())
    tmp = b.with_suffix(".tmp")
    tmp.write_bytes(raw)
    os.chmod(tmp, 0o755)
    os.replace(tmp, b)
    try:
        out = subprocess.run([str(b), "-v"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception as exc:
        raise CoreError("运行 mihomo -v 失败: %s" % exc)
    log("mihomo 已安装: %s" % (out.splitlines()[0] if out else "mihomo 已安装"))
    return b


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def build_runtime(nodes, cfg):
    """nodes: [{name, proxy}]。返回 (runtime dict, mixed_port, controller_port, [throughput_ports])。"""
    names = [it["name"] for it in nodes]
    proxies = []
    for it in nodes:
        p = dict(it["proxy"])
        p["name"] = it["name"]
        proxies.append(p)
    tp = max(1, min(int(cfg["throughput_concurrency"]), len(names)))
    tp_ports = [_free_port() for _ in range(tp)]
    groups = [{"name": "TEST%d" % i, "type": "select", "proxies": list(names)} for i in range(tp)]
    listeners = [{"name": "tp-in-%d" % i, "type": "http", "port": tp_ports[i], "listen": "127.0.0.1",
                  "proxy": "TEST%d" % i} for i in range(tp)]
    mixed_port = _free_port()
    ctl_port = _free_port()
    runtime = {
        "mixed-port": mixed_port,
        "bind-address": "127.0.0.1",
        "allow-lan": False,
        "mode": "rule",
        "log-level": "warning",
        "external-controller": "127.0.0.1:%d" % ctl_port,
        "proxies": proxies,
        "proxy-groups": groups,
        "listeners": listeners,
        "rules": ["MATCH,TEST0"],
    }
    return runtime, mixed_port, ctl_port, tp_ports


class MihomoProcess:
    def __init__(self, binary: Path, config_path: Path, run_dir: Path, ctl_port: int, log_path: Path):
        self.binary = binary
        self.config_path = config_path
        self.run_dir = run_dir
        self.api = "http://127.0.0.1:%d" % ctl_port
        self.log_path = log_path
        self.proc = None
        self._logf = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def start(self):
        self._logf = open(self.log_path, "ab")
        self.proc = subprocess.Popen([str(self.binary), "-d", str(self.run_dir), "-f", str(self.config_path)],
                                     stdout=self._logf, stderr=self._logf, cwd=str(self.run_dir))
        deadline = time.time() + 25
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise CoreError("mihomo 启动即退出: " + _tail(self._read_log()))
            try:
                with self._opener.open(self.api + "/version", timeout=1) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.2)
        self.stop()
        raise CoreError("mihomo 控制端口未就绪: " + _tail(self._read_log()))

    def _read_log(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return ""

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        if self._logf is not None:
            try:
                self._logf.close()
            except Exception:
                pass
            self._logf = None

    def _req(self, method, path, body=None, timeout=10):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.api + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with self._opener.open(req, timeout=timeout) as r:
            raw = r.read()
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def delay(self, name, url, timeout_ms):
        q = urllib.parse.urlencode({"url": url, "timeout": int(timeout_ms)})
        path = "/proxies/" + urllib.parse.quote(name, safe="") + "/delay?" + q
        r = self._req("GET", path, timeout=max(3, timeout_ms / 1000.0 + 3))
        d = int(r.get("delay") or 0)
        if d <= 0:
            raise CoreError("no delay")
        return d

    def select(self, group, name):
        path = "/proxies/" + urllib.parse.quote(group, safe="")
        self._req("PUT", path, {"name": name}, timeout=10)


def validate_and_start(binary, nodes, cfg, workdir: Path, log=print):
    """校验配置（mihomo -t），若某代理不合法则剔除重试；返回 (proc, mixed_port, tp_ports, kept_nodes)。"""
    workdir.mkdir(parents=True, exist_ok=True)
    kept = list(nodes)
    if not kept:
        raise CoreError("没有可测速的节点")
    for _attempt in range(40):
        runtime, mixed_port, ctl_port, tp_ports = build_runtime(kept, cfg)
        cfg_path = workdir / "runtime.yaml"
        cfg_path.write_text(yaml.safe_dump(runtime, allow_unicode=True, sort_keys=False, width=4096),
                            encoding="utf-8")
        try:
            r = subprocess.run([str(binary), "-t", "-d", str(workdir), "-f", str(cfg_path)],
                               capture_output=True, text=True, timeout=40)
            err = ((r.stderr or "") + "\n" + (r.stdout or "")).strip()
            ok = (r.returncode == 0)
        except Exception as exc:
            ok = False
            err = "validate exception: %s" % exc
        if ok:
            proc = MihomoProcess(binary, cfg_path, workdir, ctl_port, C.logs_dir() / "mihomo.log")
            proc.start()
            return proc, mixed_port, tp_ports, kept
        dropped = False
        m = re.search(r"proxy\s+(\d+)\b", err)
        if m:
            idx = int(m.group(1))
            if 0 <= idx < len(kept):
                log("剔除 mihomo 不接受的代理 #%d: %s" % (idx, kept[idx]["name"]))
                kept.pop(idx)
                dropped = True
        if not dropped:
            for i, it in enumerate(kept):
                if it["name"] in err:
                    log("剔除 mihomo 不接受的代理: %s" % it["name"])
                    kept.pop(i)
                    dropped = True
                    break
        if not dropped:
            raise CoreError("mihomo 配置校验失败: " + _tail(err, 800))
        if not kept:
            raise CoreError("所有代理均被 mihomo 拒绝")
    raise CoreError("mihomo 配置校验失败次数过多")


def test_latency(proc: MihomoProcess, names, cfg, progress=None):
    """每个节点测 latency_attempts 次取最低；失败为 None。"""
    attempts = max(1, int(cfg["latency_attempts"]))
    timeout_ms = int(cfg["latency_timeout_ms"])
    url = cfg["probe_url"]
    results = {}
    total = len(names)
    done = 0

    def work(name):
        best = None
        for _ in range(attempts):
            try:
                d = proc.delay(name, url, timeout_ms)
                best = d if best is None else min(best, d)
            except Exception:
                pass
        return name, best

    with ThreadPoolExecutor(max_workers=max(1, int(cfg["latency_concurrency"]))) as ex:
        futs = [ex.submit(work, n) for n in names]
        for fut in as_completed(futs):
            name, best = fut.result()
            results[name] = best
            done += 1
            if progress:
                progress(done, total)
    return results


def _download_through(port, url, max_bytes, max_seconds):
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": "http://127.0.0.1:%d" % port,
                                     "https": "http://127.0.0.1:%d" % port}))
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept-Encoding": "identity"})
    start = time.monotonic()
    deadline = start + max_seconds
    total = 0
    resp = opener.open(req, timeout=max_seconds)
    try:
        sock = None
        try:
            sock = resp.fp.raw._sock
        except Exception:
            sock = None
        while total < max_bytes:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if sock is not None:
                try:
                    sock.settimeout(max(0.2, remaining))
                except Exception:
                    pass
            try:
                chunk = resp.read(min(65536, max_bytes - total))
            except socket.timeout:
                break
            except Exception:
                break
            if not chunk:
                break
            total += len(chunk)
    finally:
        try:
            resp.close()
        except Exception:
            pass
    elapsed = time.monotonic() - start
    return total, elapsed


def _measure_throughput(port, cfg):
    """按 speed_url → speed_url_fallbacks 依次尝试，返回 (MB/s, 实际使用的 URL)。"""
    urls = [cfg.get("speed_url")] + list(cfg.get("speed_url_fallbacks") or [])
    seen, ordered = set(), []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            ordered.append(u)
    maxb = int(cfg["throughput_bytes"])
    secs = float(cfg["throughput_seconds"])
    for url in ordered:
        try:
            got, elapsed = _download_through(port, url, maxb, secs)
        except Exception:
            continue
        if got >= max(50000, int(maxb * 0.02)) and elapsed > 0:
            return round(got / elapsed / 1e6, 3), url
    return 0.0, None


def test_throughput(proc: MihomoProcess, names, tp_ports, cfg, progress=None):
    """并发 throughput_concurrency 路，每路一个 select 组 + 一个独立 http 入口端口。返回 {name: MB/s}。"""
    results = {}
    q = queue.Queue()
    for n in names:
        q.put(n)
    total = len(names)
    done = 0
    lock = threading.Lock()

    def worker(i):
        port = tp_ports[i % len(tp_ports)]
        group = "TEST%d" % (i % len(tp_ports))
        while True:
            try:
                name = q.get_nowait()
            except queue.Empty:
                return
            speed = 0.0
            try:
                proc.select(group, name)
                speed, _url = _measure_throughput(port, cfg)
            except Exception:
                speed = 0.0
            results[name] = speed
            with lock:
                nonlocal done
                done += 1
                if progress:
                    progress(done, total)

    nworkers = max(1, min(len(tp_ports), total))
    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(nworkers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def stop_quietly(proc):
    try:
        proc.stop()
    except Exception:
        pass
