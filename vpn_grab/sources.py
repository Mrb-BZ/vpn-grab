"""13 个公开来源适配器。每个源返回统一的 items（代理节点与/或 OpenVPN 配置）。"""
from __future__ import annotations

import base64
import csv
import html as html_mod
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Optional
from urllib.parse import urljoin, urlsplit

from .config import SOURCE_DEFAULTS
from .fetch import FetchError, Fetcher
from .parsers import (Unsupported, decode_subscription, normalize_proxy, parse_clash_yaml,
                      parse_uri, proxy_name)

UA_SCHEMES = r"(?:vmess|vless|trojan|ss|ssr|hysteria2|hy2|hysteria|tuic)"
URI_RE = re.compile(UA_SCHEMES + r"://[^\s\"'<>\\]+")


@dataclass
class Source:
    id: str
    label: str
    kind: str                  # sub | clash | mixed | vpngate | freeclashnode | web
    urls: list = field(default_factory=list)
    default_on: bool = False


_RIP = "https://raw.githubusercontent.com"

SOURCES = {
    "vpngate": Source("vpngate", "VPNGate OpenVPN", "vpngate", ["https://www.vpngate.net/api/iphone/"], True),
    "freeclashnode": Source("freeclashnode", "FreeClashNode 网页", "freeclashnode",
                            ["https://www.freeclashnode.com/"], True),
    "ripaojiedian": Source("ripaojiedian", "ripaojiedian/freenode", "sub",
                           [_RIP + "/ripaojiedian/freenode/main/sub"], True),
    "pawdroid": Source("pawdroid", "Pawdroid/Free-servers", "sub",
                       [_RIP + "/Pawdroid/Free-servers/main/sub"], True),
    "mfuu": Source("mfuu", "mfuu/FreeProxies", "mixed",
                   [("sub", _RIP + "/mfuu/FreeProxies/master/sub"),
                    ("yaml", _RIP + "/mfuu/FreeProxies/master/sub.yaml")], True),
    "mahdibland": Source("mahdibland", "mahdibland/V2RayAggregator", "sub",
                         [_RIP + "/mahdibland/V2RayAggregator/master/Eternity"], True),
    "freefq": Source("freefq", "freefq/free（停更兜底）", "sub",
                     [_RIP + "/freefq/free/master/v2"], False),
    "ermaozi": Source("ermaozi", "ermaozi/get_subscribe", "sub",
                      [_RIP + "/ermaozi/get_subscribe/main/subscribe/v2ray.txt"], False),
    "v2rayfree": Source("v2rayfree", "free-nodes/v2rayfree", "sub",
                        [_RIP + "/free-nodes/v2rayfree/main/sub"], False),
    "nodefree": Source("nodefree", "nodefree.org", "web", ["https://nodefree.org/"], False),
    "v2rayshare": Source("v2rayshare", "v2rayshare.com", "web", ["https://v2rayshare.com/"], False),
    "youneedawiki": Source("youneedawiki", "youneedawiki.com", "web",
                           ["https://www.youneedawiki.com/"], False),
    "merlinblog": Source("merlinblog", "merlinblog.xyz", "web", ["https://merlinblog.xyz/"], False),
}

SOURCE_ORDER = [sid for sid, _label, _on in SOURCE_DEFAULTS]


def _parse_uri_list(uris, sid):
    nodes, skipped = [], Counter()
    for u in uris:
        try:
            proxy, hint = parse_uri(u)
            proxy = normalize_proxy(proxy)
        except Unsupported as exc:
            skipped[str(exc).split(" ")[0] or "unsupported"] += 1
            continue
        except Exception:
            skipped["parse-error"] += 1
            continue
        nodes.append({"proxy": proxy, "hint": hint, "uri": u, "src": sid})
    return nodes, skipped


def _parse_clash_text(text, sid):
    nodes, skipped = [], Counter()
    try:
        raws = parse_clash_yaml(text)
    except Exception as exc:
        skipped["yaml:" + type(exc).__name__] += 1
        return nodes, skipped
    for raw in raws:
        try:
            hint = proxy_name(raw)
            proxy = normalize_proxy(raw)
        except Unsupported:
            skipped["unsupported"] += 1
            continue
        except Exception:
            skipped["parse-error"] += 1
            continue
        nodes.append({"proxy": proxy, "hint": hint, "uri": None, "src": sid})
    return nodes, skipped


def _result(src, nodes=None, ovpn=None, error=None, note="", skipped=None):
    return {"id": src.id, "label": src.label, "ok": error is None, "error": error, "note": note,
            "nodes": nodes or [], "ovpn": ovpn or [], "skipped": dict(skipped or {})}


# ---------------------------------------------------------------- sub / clash

def _fetch_sub_like(src, fetcher, specs):
    """specs: [(kind, url)] ; kind in sub|clash"""
    all_nodes, skipped_all = [], Counter()
    notes = []
    ok_any = False
    errors = []
    for kind, url in specs:
        try:
            text = fetcher.get_text(url)
        except FetchError as exc:
            errors.append("%s: %s" % (url.split("/")[-1], exc))
            continue
        ok_any = True
        if kind == "sub":
            uris, note = decode_subscription(text)
            notes.append("%s=%s/%d" % (url.split("/")[-1], note, len(uris)))
            n, sk = _parse_uri_list(uris, src.id)
        else:
            n, sk = _parse_clash_text(text, src.id)
            notes.append("%s=%d" % (url.split("/")[-1], len(n)))
        all_nodes.extend(n)
        skipped_all.update(sk)
    if not ok_any:
        return _result(src, error="; ".join(errors) or "fetch failed")
    note = "; ".join(notes)
    if errors:
        note += " | 部分子源失败: " + "; ".join(errors)
    return _result(src, nodes=all_nodes, note=note, skipped=skipped_all)


# ---------------------------------------------------------------- VPNGate

def _fetch_vpngate(src, fetcher):
    text = fetcher.get_text(src.urls[0])
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("*") or s.startswith("#"):
            continue
        rows.append(s)
    ovpn_items = []
    skipped = Counter()
    for row in rows:
        try:
            fields = next(csv.reader([row]))
        except Exception:
            skipped["csv"] += 1
            continue
        if len(fields) < 15:
            skipped["columns"] += 1
            continue
        (hostname, ip, score, ping, speed, country_long, country_short, num_sessions,
         uptime, total_users, total_traffic, log_type, operator, message, cfg_b64) = fields[:15]
        try:
            cfg = base64.b64decode(re.sub(r"\s+", "", cfg_b64) + "=" * (-len(cfg_b64) % 4)).decode(
                "utf-8", "replace")
        except Exception:
            skipped["ovpn-config"] += 1
            continue
        if "remote " not in cfg:
            skipped["ovpn-config"] += 1
            continue
        m = re.search(r"(?mi)^\s*remote\s+\S+\s+(\d+)", cfg)
        port = int(m.group(1)) if m else 1194
        try:
            sc, pg, sp = int(float(score or 0)), int(float(ping or 0)), int(float(speed or 0))
        except Exception:
            sc = pg = sp = 0
        cc = (country_short or "").strip().upper()[:2]
        ovpn_items.append({
            "cc": cc or None, "country": (country_long or "").strip(),
            "ip": ip.strip(), "hostname": hostname.strip(), "port": port,
            "ovpn": cfg, "score": sc, "ping": pg, "speed": sp,
        })
    note = "rows=%d ovpn=%d" % (len(rows), len(ovpn_items))
    return _result(src, ovpn=ovpn_items, note=note, skipped=skipped,
                   error=None if ovpn_items else "no ovpn configs")


# ---------------------------------------------------------------- FreeClashNode

_DATE_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")
_UPLOAD_RE = re.compile(r"https?://node\.freeclashnode\.com/uploads/[^\"'\s<>]+?\.(?:txt|yaml)")


def _fetch_freeclashnode(src, fetcher):
    home = fetcher.get_text(src.urls[0])
    links = set(re.findall(r'href="([^"#]+\.htm)"', home))
    dated = {}
    for link in links:
        m = _DATE_RE.search(link)
        if m and "/free-node/" in link:
            dated.setdefault(m.group(1), []).append(urljoin(src.urls[0], link))
    if not dated:
        return _result(src, error="首页未找到带日期的文章链接")
    today = date.today().isoformat()
    candidates = [d for d in dated if d <= today]
    used_date = max(candidates) if candidates else max(dated)
    note_fallback = "" if used_date == today else "回退到 %s" % used_date
    uploads, skipped = [], Counter()
    errors = []
    for article in dated[used_date][:4]:
        try:
            art = fetcher.get_text(article)
        except FetchError as exc:
            errors.append("article: %s" % exc)
            continue
        for u in _UPLOAD_RE.findall(art):
            if u not in uploads:
                uploads.append(u)
    if not uploads:
        return _result(src, error="文章页未找到订阅链接 %s" % ("; ".join(errors) or ""))
    # 主订阅包：文件名以 0- 开头的 .txt + .yaml（其余编号是备用/其它客户端包，量大且重复）
    primary = [u for u in uploads if u.rsplit("/", 1)[-1].startswith("0-")]
    if primary:
        uploads = primary
    nodes, ok_any = [], False
    for u in uploads[:16]:
        try:
            text = fetcher.get_text(u)
        except FetchError as exc:
            errors.append("%s: %s" % (u.rsplit("/", 1)[-1], exc))
            continue
        ok_any = True
        if u.lower().endswith(".txt"):
            uris, _note = decode_subscription(text)
            n, sk = _parse_uri_list(uris, src.id)
        else:
            n, sk = _parse_clash_text(text, src.id)
        nodes.extend(n)
        skipped.update(sk)
    if not ok_any:
        return _result(src, error="; ".join(errors) or "订阅拉取失败")
    note = "date=%s files=%d nodes=%d %s" % (used_date, len(uploads), len(nodes), note_fallback)
    return _result(src, nodes=nodes, note=note.strip(), skipped=skipped)


# ---------------------------------------------------------------- 宽泛适配的网页站

def _web_share(src, fetcher):
    home_url = src.urls[0]
    home = fetcher.get_text(home_url)
    text = html_mod.unescape(home)
    today = date.today()
    variants = {today.isoformat(), today.strftime("%Y%m%d"), today.strftime("%Y/%m/%d")}
    found_uris = URI_RE.findall(text)
    links = []
    for href in re.findall(r'href="([^"]+)"', home):
        if href.startswith(("javascript:", "mailto:", "#")):
            continue
        u = urljoin(home_url, html_mod.unescape(href))
        low = u.lower()
        if low.endswith((".txt", ".yaml", ".yml", ".sub")) and ("node" in low or "sub" in low or "upload" in low):
            links.append(u)
        elif any(v in u for v in variants) and low.endswith((".htm", ".html")):
            links.append(u)
    links = list(dict.fromkeys(links))[:10]
    nodes, skipped, errors = [], Counter(), []
    n0, sk0 = _parse_uri_list(found_uris, src.id)
    nodes.extend(n0)
    skipped.update(sk0)
    for link in links:
        try:
            body = fetcher.get_text(link)
        except FetchError as exc:
            errors.append("%s: %s" % (link.rsplit("/", 1)[-1], exc))
            continue
        b = html_mod.unescape(body)
        if link.lower().endswith((".txt", ".sub")):
            uris, _ = decode_subscription(b)
            n, sk = _parse_uri_list(uris, src.id)
            nodes.extend(n)
            skipped.update(sk)
        elif link.lower().endswith((".yaml", ".yml")):
            n, sk = _parse_clash_text(b, src.id)
            nodes.extend(n)
            skipped.update(sk)
        else:
            n, sk = _parse_uri_list(URI_RE.findall(b), src.id)
            nodes.extend(n)
            skipped.update(sk)
            for sub in re.findall(r'https?://[^"\'\s<>]+?\.(?:txt|yaml|sub)', b)[:6]:
                try:
                    sb = fetcher.get_text(sub)
                except FetchError:
                    continue
                if sub.lower().endswith((".txt", ".sub")):
                    uris, _ = decode_subscription(sb)
                    n2, sk2 = _parse_uri_list(uris, src.id)
                else:
                    n2, sk2 = _parse_clash_text(sb, src.id)
                nodes.extend(n2)
                skipped.update(sk2)
    if not nodes and errors:
        return _result(src, error="; ".join(errors[:3]))
    if not nodes and not errors:
        return _result(src, error="页面结构未识别，未提取到节点")
    return _result(src, nodes=nodes, note="links=%d nodes=%d" % (len(links), len(nodes)), skipped=skipped)


# ---------------------------------------------------------------- dispatch

def fetch_source(sid: str, fetcher: Fetcher) -> dict:
    src = SOURCES[sid]
    try:
        if src.kind == "vpngate":
            return _fetch_vpngate(src, fetcher)
        if src.kind == "freeclashnode":
            return _fetch_freeclashnode(src, fetcher)
        if src.kind == "web":
            return _web_share(src, fetcher)
        if src.kind == "mixed":
            return _fetch_sub_like(src, fetcher, src.urls)
        if src.kind == "sub":
            return _fetch_sub_like(src, fetcher, [("sub", u) for u in src.urls])
        if src.kind == "clash":
            return _fetch_sub_like(src, fetcher, [("clash", u) for u in src.urls])
        return _result(src, error="unknown kind " + src.kind)
    except FetchError as exc:
        return _result(src, error=str(exc))
    except Exception as exc:  # 适配器解析异常不应拖垮整体
        return _result(src, error="%s: %s" % (type(exc).__name__, exc))
