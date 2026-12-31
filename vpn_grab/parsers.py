"""URI / base64 订阅 / Clash YAML 解析与白名单标准化。"""
from __future__ import annotations

import base64
import json
import re
from urllib.parse import parse_qs, unquote, urlsplit

import yaml


class Unsupported(Exception):
    """协议或字段不被支持。"""


SUPPORTED_SCHEMES = ("vmess", "vless", "trojan", "ss", "hysteria2", "hy2")

# ---------------------------------------------------------------- base64

def b64d(s: str) -> bytes:
    s = re.sub(r"\s+", "", s or "")
    s += "=" * (-len(s) % 4)
    try:
        return base64.urlsafe_b64decode(s)
    except Exception:
        return base64.b64decode(s)


def decode_subscription(text: str):
    """返回 (uris, note)。自动判断明文 URI 列表或 base64。"""
    t = (text or "").lstrip("\ufeff").strip()
    if not t:
        return [], "empty"
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    uri_like = [l for l in lines if "://" in l and not l.startswith("#")]
    if uri_like:
        return uri_like, "plain"
    try:
        dec = b64d(t).decode("utf-8", "replace")
    except Exception as exc:
        return [], "not-base64: %s" % exc
    uris = [l.strip() for l in dec.splitlines() if "://" in l and not l.strip().startswith("#")]
    return uris, "base64" if uris else "decoded-empty"


# ---------------------------------------------------------------- helpers

def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "tls", "reality", "on")


def _split_hostport(hp: str):
    hp = hp.strip().strip("/")
    u = urlsplit("//" + hp)
    host = u.hostname
    port = u.port
    if not host or not port:
        raise Unsupported("bad host:port %r" % hp)
    return host, int(port)


def _qs(uri: str):
    """小写 key -> 首个值"""
    q = parse_qs(urlsplit(uri).query, keep_blank_values=True)
    return {k.lower(): (v[0] if v else "") for k, v in q.items()}


def _alpn(v):
    if not v:
        return None
    if isinstance(v, list):
        return [str(x) for x in v if x]
    return [x.strip() for x in str(v).split(",") if x.strip()]


# ---------------------------------------------------------------- vmess

def _parse_vmess(uri: str):
    body = uri[len("vmess://"):].split("#", 1)[0]
    try:
        data = json.loads(b64d(body).decode("utf-8", "replace"))
    except Exception as exc:
        raise Unsupported("vmess payload: %s" % exc)
    if not isinstance(data, dict):
        raise Unsupported("vmess payload not object")
    server = str(data.get("add") or "").strip()
    try:
        port = int(data.get("port") or 0)
        aid = int(data.get("aid") or 0)
    except Exception:
        raise Unsupported("vmess port/aid")
    uid = str(data.get("id") or "").strip()
    if not server or not (0 < port < 65536) or not uid:
        raise Unsupported("vmess missing add/port/id")
    net = str(data.get("net") or "tcp").strip().lower()
    if net not in ("tcp", "ws", "grpc", "h2", "http"):
        raise Unsupported("vmess net " + net)
    p = {
        "type": "vmess", "server": server, "port": port, "uuid": uid,
        "alterId": aid, "cipher": str(data.get("scy") or "auto"), "udp": True,
        "network": net,
    }
    host = str(data.get("host") or "").strip()
    path = str(data.get("path") or "").strip()
    sni = str(data.get("sni") or "").strip() or host
    if _truthy(data.get("tls")):
        p["tls"] = True
        if sni:
            p["servername"] = sni
        if data.get("alpn"):
            al = _alpn(data.get("alpn"))
            if al:
                p["alpn"] = al
        if str(data.get("fp") or "").strip():
            p["client-fingerprint"] = str(data.get("fp")).strip()
    if net == "ws":
        ws = {"path": path or "/"}
        if host:
            ws["headers"] = {"Host": host}
        p["ws-opts"] = ws
    elif net == "grpc":
        p["grpc-opts"] = {"grpc-service-name": path or host or "grpc"}
    elif net == "h2":
        p["h2-opts"] = {"host": [host] if host else [], "path": path or "/"}
    elif net == "http":
        ho = {"method": "GET", "path": [path or "/"]}
        if host:
            ho["headers"] = {"Host": [host]}
        p["http-opts"] = ho
    return p, str(data.get("ps") or "").strip()


# ---------------------------------------------------------------- vless

def _parse_vless(uri: str):
    u = urlsplit(uri)
    uid = unquote(u.username or "")
    server = u.hostname
    try:
        port = int(u.port or 0)
    except Exception:
        port = 0
    if not uid or not server or not (0 < port < 65536):
        raise Unsupported("vless missing uuid/server/port")
    _q = _qs(uri)
    g = lambda k, d="": _q.get(k, d)
    typ = (g("type") or "tcp").strip().lower()
    sec = (g("security") or "none").strip().lower()
    if typ not in ("tcp", "ws", "grpc", "h2", "http"):
        raise Unsupported("vless type " + typ)
    p = {"type": "vless", "server": server, "port": port, "uuid": uid, "udp": True, "network": typ}
    sni = g("sni") or g("peer") or g("servername") or ""
    if sec in ("tls", "reality"):
        p["tls"] = True
        if sni:
            p["servername"] = sni
        if sec == "reality":
            pbk = g("pbk")
            if not pbk:
                raise Unsupported("vless reality missing pbk")
            p["reality-opts"] = {"public-key": pbk, "short-id": g("sid") or ""}
            p["client-fingerprint"] = g("fp") or "chrome"
        elif g("fp"):
            p["client-fingerprint"] = g("fp")
        al = _alpn(g("alpn"))
        if al:
            p["alpn"] = al
        if g("allowinsecure").lower() in ("1", "true") or g("insecure").lower() in ("1", "true"):
            p["skip-cert-verify"] = True
    if g("flow"):
        p["flow"] = g("flow")
    if typ == "ws":
        ws = {"path": unquote(g("path") or "/") or "/"}
        host = g("host")
        if host:
            ws["headers"] = {"Host": host}
        p["ws-opts"] = ws
    elif typ == "grpc":
        p["grpc-opts"] = {"grpc-service-name": g("servicename") or g("path") or "grpc"}
    elif typ == "h2":
        host = g("host")
        p["h2-opts"] = {"host": [host] if host else [], "path": unquote(g("path") or "/") or "/"}
    elif typ == "http":
        ho = {"method": "GET", "path": [unquote(g("path") or "/") or "/"]}
        host = g("host")
        if host:
            ho["headers"] = {"Host": [host]}
        p["http-opts"] = ho
    return p, unquote(u.fragment or "").strip()


# ---------------------------------------------------------------- trojan

def _parse_trojan(uri: str):
    u = urlsplit(uri)
    pwd = unquote(u.username or "")
    if not pwd:
        # trojan://password@host 也允许 password 为空？不允许
        raise Unsupported("trojan missing password")
    server = u.hostname
    try:
        port = int(u.port or 0)
    except Exception:
        port = 0
    if not server or not (0 < port < 65536):
        raise Unsupported("trojan missing server/port")
    _q = _qs(uri)
    g = lambda k, d="": _q.get(k, d)
    p = {"type": "trojan", "server": server, "port": port, "password": pwd, "udp": True}
    sni = g("sni") or g("peer") or ""
    if sni:
        p["sni"] = sni
    if g("allowinsecure").lower() in ("1", "true") or g("insecure").lower() in ("1", "true"):
        p["skip-cert-verify"] = True
    if g("fp"):
        p["client-fingerprint"] = g("fp")
    al = _alpn(g("alpn"))
    if al:
        p["alpn"] = al
    typ = (g("type") or "tcp").strip().lower()
    if typ in ("ws", "grpc"):
        p["network"] = typ
        if typ == "ws":
            ws = {"path": unquote(g("path") or "/") or "/"}
            host = g("host")
            if host:
                ws["headers"] = {"Host": host}
            p["ws-opts"] = ws
        else:
            p["grpc-opts"] = {"grpc-service-name": g("servicename") or g("path") or "grpc"}
    return p, unquote(u.fragment or "").strip()


# ---------------------------------------------------------------- ss

def _parse_ss_plugin(plugin: str):
    parts = [x for x in plugin.split(";") if x != ""]
    if not parts:
        return None, None
    pname = parts[0]
    opts = {}
    for x in parts[1:]:
        if "=" in x:
            k, v = x.split("=", 1)
            opts[k] = v
        else:
            opts[x] = True
    if pname in ("obfs-local", "simple-obfs"):
        po = {"mode": str(opts.get("obfs") or "http")}
        if opts.get("obfs-host"):
            po["host"] = str(opts["obfs-host"])
        return "obfs", po
    if pname == "v2ray-plugin":
        po = {"mode": str(opts.get("mode") or "websocket")}
        if "tls" in opts:
            po["tls"] = True
        for k in ("host", "path"):
            if opts.get(k):
                po[k] = str(opts[k])
        return "v2ray-plugin", po
    raise Unsupported("ss plugin " + pname)


def _parse_ss(uri: str):
    rest = uri[len("ss://"):]
    name = ""
    if "#" in rest:
        rest, frag = rest.split("#", 1)
        name = unquote(frag).strip()
    query = ""
    if "?" in rest:
        rest, query = rest.split("?", 1)
    main = rest.strip().rstrip("/")
    if "@" in main:
        userinfo, hostport = main.rsplit("@", 1)
        ui = unquote(userinfo)
        if ":" in ui:
            mp = ui
        else:
            try:
                mp = b64d(ui).decode("utf-8", "replace")
            except Exception as exc:
                raise Unsupported("ss userinfo: %s" % exc)
        hp = hostport
    else:
        try:
            dec = b64d(main).decode("utf-8", "replace")
        except Exception as exc:
            raise Unsupported("ss payload: %s" % exc)
        if "@" not in dec or ":" not in dec:
            raise Unsupported("ss payload shape")
        left, hp = dec.rsplit("@", 1)
        mp = left
    if ":" not in mp:
        raise Unsupported("ss method:password")
    method, pwd = mp.split(":", 1)
    method = method.strip().lower()
    if not method:
        raise Unsupported("ss method empty")
    host, port = _split_hostport(hp)
    p = {"type": "ss", "server": host, "port": port, "cipher": method, "password": pwd, "udp": True}
    if query:
        q = {k.lower(): v[0] for k, v in parse_qs(query, keep_blank_values=True).items()}
        if q.get("plugin"):
            plugin, po = _parse_ss_plugin(unquote(q["plugin"]))
            if plugin:
                p["plugin"] = plugin
                p["plugin-opts"] = po
    return p, name


# ---------------------------------------------------------------- hysteria2

def _parse_hy2(uri: str):
    u = urlsplit(uri)
    pwd = unquote(u.username or "")
    if not pwd:
        pwd = unquote(u.password or "")
    server = u.hostname
    try:
        port = int(u.port or 443)
    except Exception:
        port = 443
    if not server:
        raise Unsupported("hy2 missing server")
    if not pwd:
        raise Unsupported("hy2 missing password")
    _q = _qs(uri)
    g = lambda k, d="": _q.get(k, d)
    p = {"type": "hysteria2", "server": server, "port": port, "password": pwd}
    sni = g("sni") or g("peer") or ""
    if sni:
        p["sni"] = sni
    if g("insecure").lower() in ("1", "true") or g("allowinsecure").lower() in ("1", "true"):
        p["skip-cert-verify"] = True
    if g("obfs"):
        p["obfs"] = g("obfs")
        p["obfs-password"] = g("obfs-password") or g("obfs_password") or ""
    al = _alpn(g("alpn"))
    if al:
        p["alpn"] = al
    for k in ("up", "down"):
        if g(k):
            try:
                p[k] = int(re.sub(r"[^0-9]", "", g(k)) or "0") or g(k)
            except Exception:
                p[k] = g(k)
    return p, unquote(u.fragment or "").strip()


# ---------------------------------------------------------------- dispatch

def parse_uri(uri: str):
    """返回 (clash 代理 dict（不含 name）, 名称提示)。失败抛 Unsupported。"""
    uri = uri.strip()
    scheme = uri.split("://", 1)[0].lower() if "://" in uri else ""
    if scheme == "vmess":
        return _parse_vmess(uri)
    if scheme == "vless":
        return _parse_vless(uri)
    if scheme == "trojan":
        return _parse_trojan(uri)
    if scheme == "ss":
        return _parse_ss(uri)
    if scheme in ("hysteria2", "hy2"):
        return _parse_hy2(uri)
    raise Unsupported("scheme " + (scheme or "?"))


# ---------------------------------------------------------------- clash yaml

TYPE_FIELDS = {
    "ss": ["cipher", "password", "plugin", "plugin-opts", "udp", "udp-over-tcp"],
    "ssr": ["cipher", "password", "protocol", "protocol-param", "obfs", "obfs-param", "udp"],
    "vmess": ["uuid", "alterId", "cipher", "udp", "tls", "skip-cert-verify", "servername", "network",
              "ws-opts", "h2-opts", "http-opts", "grpc-opts", "alpn", "client-fingerprint", "packet-encoding"],
    "vless": ["uuid", "flow", "udp", "tls", "skip-cert-verify", "servername", "network", "ws-opts",
              "h2-opts", "http-opts", "grpc-opts", "reality-opts", "client-fingerprint",
              "packet-encoding", "alpn"],
    "trojan": ["password", "udp", "sni", "skip-cert-verify", "alpn", "client-fingerprint",
               "network", "ws-opts", "grpc-opts"],
    "hysteria2": ["password", "obfs", "obfs-password", "sni", "skip-cert-verify", "alpn", "up", "down",
                  "fingerprint", "ca-str", "udp"],
    "hysteria": ["auth-str", "auth", "up", "down", "sni", "skip-cert-verify", "protocol", "obfs",
                 "alpn", "ports", "fast-open"],
    "tuic": ["uuid", "password", "sni", "alpn", "congestion-controller", "udp-relay-mode", "reduce-rtt",
             "skip-cert-verify", "disable-sni", "heartbeat-interval", "request-timeout", "udp", "ca-str"],
    "wireguard": ["private-key", "public-key", "preshared-key", "mtu", "udp", "reserved", "ip", "ipv6",
                  "dns", "allowed-ips", "persistent-keepalive"],
}

NESTED = {
    "ws-opts": {"path", "headers", "v2ray-http-upgrade", "max-early-data", "early-data-header-name"},
    "grpc-opts": {"grpc-service-name"},
    "reality-opts": {"public-key", "short-id"},
    "h2-opts": {"host", "path"},
    "http-opts": {"method", "path", "headers"},
    "plugin-opts": None,  # 全部保留（仅标量）
}

_BOOL_FIELDS = {"udp", "tls", "skip-cert-verify", "udp-over-tcp", "fast-open", "reduce-rtt", "disable-sni"}


def _clean_nested(key, val):
    allowed = NESTED.get(key)
    if not isinstance(val, dict):
        return None
    out = {}
    for k, v in val.items():
        if allowed is not None and k not in allowed:
            continue
        if k == "headers":
            if isinstance(v, dict):
                out[k] = {str(a): str(b) for a, b in v.items()}
            continue
        if isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v):
            out[k] = list(v)
    return out


def normalize_proxy(raw: dict) -> dict:
    """按类型白名单重建 Clash 代理 dict（保留原 name，调用方稍后重命名）。"""
    if not isinstance(raw, dict):
        raise Unsupported("proxy not object")
    typ = str(raw.get("type") or "").strip().lower()
    if typ not in TYPE_FIELDS:
        raise Unsupported("type " + (typ or "?"))
    server = str(raw.get("server") or "").strip()
    try:
        port = int(raw.get("port") or 0)
    except Exception:
        port = 0
    if not server or not (0 < port < 65536):
        raise Unsupported("bad server/port")
    out = {"type": typ, "server": server, "port": port}
    for field in TYPE_FIELDS[typ]:
        if field not in raw:
            continue
        v = raw[field]
        if field in NESTED:
            cv = _clean_nested(field, v)
            if cv is not None and cv != {}:
                out[field] = cv
        elif field in _BOOL_FIELDS:
            out[field] = _truthy(v)
        elif field in ("alpn",):
            al = _alpn(v)
            if al:
                out[field] = al
        elif field in ("alterId",):
            try:
                out[field] = int(v)
            except Exception:
                pass
        elif field in ("up", "down") and typ == "hysteria2":
            out[field] = v
        elif isinstance(v, (str, int, float, bool)) or v is None:
            if v is not None:
                out[field] = v
    # 基本必需字段检查
    need = {
        "ss": ("cipher", "password"), "vmess": ("uuid",), "vless": ("uuid",), "trojan": ("password",),
        "hysteria2": ("password",), "hysteria": (), "tuic": ("uuid", "password"), "ssr": ("cipher", "password"),
        "wireguard": (),
    }[typ]
    for f in need:
        if not out.get(f):
            raise Unsupported("%s missing %s" % (typ, f))
    if typ == "vmess":
        out.setdefault("cipher", "auto")
        out.setdefault("alterId", 0)
    return out


def parse_clash_yaml(text: str):
    """返回 proxies 原始 list；解析失败抛异常。"""
    doc = yaml.safe_load(text)
    if isinstance(doc, dict) and isinstance(doc.get("proxies"), list):
        return doc["proxies"]
    raise ValueError("no proxies list")


def proxy_name(raw: dict) -> str:
    return str(raw.get("name") or "") if isinstance(raw, dict) else ""


# ---------------------------------------------------------------- dedupe key

def dedupe_key(p: dict) -> str:
    """语义唯一键：协议+服务器+端口+凭据+传输参数。"""
    typ = p.get("type", "")
    cred = ""
    for k in ("uuid", "password", "auth-str", "auth", "private-key"):
        if p.get(k):
            cred = str(p[k])
            break
    if typ == "ss":
        cred = "%s|%s" % (p.get("cipher", ""), p.get("password", ""))
    sni = p.get("sni") or p.get("servername") or ""
    net = p.get("network") or ("tcp" if typ != "hysteria2" else "udp")
    ws = p.get("ws-opts") or {}
    wpath = ws.get("path") if isinstance(ws, dict) else ""
    grpc = (p.get("grpc-opts") or {}).get("grpc-service-name", "") if isinstance(p.get("grpc-opts"), dict) else ""
    ro = p.get("reality-opts") or {}
    rpk = ro.get("public-key", "") if isinstance(ro, dict) else ""
    parts = [typ, str(p.get("server", "")).lower(), str(p.get("port", "")), cred, str(net), str(sni),
             str(wpath or ""), str(grpc or ""), str(rpk), str(p.get("flow") or ""), str(p.get("plugin") or "")]
    return "|".join(parts)
