"""核心解析 / 去重 / 输出 / 消毒 单元测试（纯标准库 unittest）。"""
from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml

from vpn_grab import outputs
from vpn_grab.nodes import assign_names, dedupe_nodes, guess_cc
from vpn_grab.openvpn import ovpn_filename, sanitize_ovpn
from vpn_grab.parsers import (decode_subscription, dedupe_key, normalize_proxy, parse_clash_yaml,
                              parse_uri)


def b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


class ParserTests(unittest.TestCase):
    def test_vmess(self):
        payload = {"v": "2", "ps": "🇯🇵 Tokyo-01", "add": "1.2.3.4", "port": "443", "id": "11111111-2222-3333-4444-555555555555",
                   "aid": "0", "scy": "auto", "net": "ws", "type": "none", "host": "cdn.example.com",
                   "path": "/ws", "tls": "tls", "sni": "sni.example.com"}
        uri = "vmess://" + b64(json.dumps(payload))
        proxy, hint = parse_uri(uri)
        p = normalize_proxy(proxy)
        self.assertEqual(p["type"], "vmess")
        self.assertEqual(p["server"], "1.2.3.4")
        self.assertEqual(p["port"], 443)
        self.assertTrue(p["tls"])
        self.assertEqual(p["servername"], "sni.example.com")
        self.assertEqual(p["ws-opts"]["path"], "/ws")
        self.assertEqual(p["ws-opts"]["headers"]["Host"], "cdn.example.com")
        self.assertEqual(hint, "🇯🇵 Tokyo-01")
        self.assertNotIn("name", p)

    def test_vless_reality(self):
        uri = ("vless://aaaa-bbbb@example.org:443?type=tcp&security=reality&sni=www.apple.com&pbk=PUBKEY&sid=abcd"
               "&flow=xtls-rprx-vision&fp=chrome#US-LA")
        p = normalize_proxy(parse_uri(uri)[0])
        self.assertEqual(p["type"], "vless")
        self.assertTrue(p["tls"])
        self.assertEqual(p["servername"], "www.apple.com")
        self.assertEqual(p["reality-opts"], {"public-key": "PUBKEY", "short-id": "abcd"})
        self.assertEqual(p["flow"], "xtls-rprx-vision")
        self.assertEqual(p["network"], "tcp")

    def test_ss_legacy_and_plugin(self):
        uri = "ss://" + b64("aes-256-gcm:secret") + "@5.6.7.8:8388#SG-01"
        p = normalize_proxy(parse_uri(uri)[0])
        self.assertEqual((p["cipher"], p["password"], p["port"]), ("aes-256-gcm", "secret", 8388))
        uri2 = ("ss://" + b64("2022-blake3-aes-128-gcm:pw") + "@9.9.9.9:443?plugin="
                + "obfs-local%3Bobfs%3Dhttp%3Bobfs-host%3Dbing.com" + "#HK")
        p2 = normalize_proxy(parse_uri(uri2)[0])
        self.assertEqual(p2["plugin"], "obfs")
        self.assertEqual(p2["plugin-opts"], {"mode": "http", "host": "bing.com"})

    def test_trojan(self):
        uri = "trojan://pass%40word@t.example.com:443?sni=s.example.com&type=ws&path=%2Fws&host=h.example.com#JP"
        p = normalize_proxy(parse_uri(uri)[0])
        self.assertEqual(p["password"], "pass@word")
        self.assertEqual(p["sni"], "s.example.com")
        self.assertEqual(p["network"], "ws")
        self.assertEqual(p["ws-opts"]["path"], "/ws")
        self.assertEqual(p["ws-opts"]["headers"], {"Host": "h.example.com"})

    def test_hy2(self):
        uri = "hysteria2://mypw@h.example.com:8443?sni=s.example.com&insecure=1&obfs=salamander&obfs-password=abc#US"
        p = normalize_proxy(parse_uri(uri)[0])
        self.assertEqual(p["type"], "hysteria2")
        self.assertEqual(p["password"], "mypw")
        self.assertTrue(p["skip-cert-verify"])
        self.assertEqual(p["obfs-password"], "abc")

    def test_unsupported(self):
        with self.assertRaises(Exception):
            parse_uri("ssr://abcdef")
        with self.assertRaises(Exception):
            parse_uri("http://example.com")

    def test_decode_subscription(self):
        uris, note = decode_subscription("vless://a@b:443#x\n# comment\nvmess://xyz\n")
        self.assertEqual(note, "plain")
        self.assertEqual(len(uris), 2)
        text = base64.b64encode(("vless://a@b:443#x\n" * 3).encode()).decode()
        uris, note = decode_subscription(text)
        self.assertEqual(note, "base64")
        self.assertEqual(len(uris), 3)

    def test_clash_whitelist_rebuild(self):
        raw = {"name": "x", "type": "vless", "server": "a.com", "port": 443, "uuid": "u", "tls": True,
               "servername": "s.com", "network": "ws", "ws-opts": {"path": "/p", "headers": {"Host": "s.com"}, "evil": 1},
               "script": "drop table", "rules": ["MATCH,DIRECT"], "udp": "true"}
        p = normalize_proxy(raw)
        self.assertNotIn("script", p)
        self.assertNotIn("rules", p)
        self.assertEqual(p["udp"], True)
        self.assertEqual(p["ws-opts"], {"path": "/p", "headers": {"Host": "s.com"}})

    def test_parse_clash_yaml(self):
        doc = "proxies:\n  - {name: a, type: ss, server: 1.1.1.1, port: 1, cipher: aes-128-gcm, password: p}\n"
        raw = parse_clash_yaml(doc)
        self.assertEqual(len(raw), 1)
        self.assertEqual(normalize_proxy(raw[0])["type"], "ss")


class NodeTests(unittest.TestCase):
    def test_guess_cc(self):
        self.assertEqual(guess_cc("🇯🇵 Tokyo-01"), "JP")
        self.assertEqual(guess_cc("US-LA 01"), "US")
        self.assertEqual(guess_cc("Ukraine node"), "UA")
        self.assertEqual(guess_cc("香港 01"), "HK")
        self.assertIsNone(guess_cc("random-123"))

    def test_dedupe_keeps_uri_version(self):
        a = {"type": "vless", "server": "a.com", "port": 443, "uuid": "u", "network": "tcp"}
        b = dict(a)
        items = [{"proxy": a, "hint": "", "uri": None, "src": "s1"},
                 {"proxy": b, "hint": "JP", "uri": "vless://u@a.com:443", "src": "s2"}]
        out = dedupe_nodes(items)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["src"], "s2")
        self.assertEqual(dedupe_key(a), dedupe_key(b))

    def test_assign_names(self):
        items = [{"proxy": {"type": "vless", "server": "a.com", "port": 443}, "hint": "🇯🇵 Tokyo"},
                 {"proxy": {"type": "vless", "server": "b.com", "port": 443}, "hint": "日本 大阪"},
                 {"proxy": {"type": "trojan", "server": "1.2.3.4", "port": 443}, "hint": ""}]
        assign_names(items)
        self.assertEqual(items[0]["name"], "🇯🇵 JP-01")
        self.assertEqual(items[1]["name"], "🇯🇵 JP-02")
        self.assertEqual(items[2]["name"], "trojan-1.2.3.4:443")
        self.assertEqual(items[2]["region"], "其他")


class OutputTests(unittest.TestCase):
    def _alive(self):
        mk = lambda n, cc, lat: {"name": n, "cc": cc, "region": cc, "latency_ms": lat, "speed_mbps": 1.0,
                                 "uri": "vless://x@h:443#n",
                                 "proxy": {"type": "vless", "server": "h.com", "port": 443, "uuid": "u",
                                           "network": "tcp"}}
        return [mk("🇯🇵 JP-01", "JP", 80), mk("🇯🇵 JP-02", "JP", 90), mk("🇺🇸 US-01", "US", 100)]

    def test_clash_config(self):
        cfg = {"probe_url": "https://www.gstatic.com/generate_204"}
        doc = yaml.safe_load(outputs.dump_clash_yaml(self._alive(), cfg))
        names = [g["name"] for g in doc["proxy-groups"]]
        self.assertIn("🚀 手动选择", names)
        self.assertIn("⚡ 自动选择", names)
        self.assertIn("🇯🇵 日本", names)
        self.assertNotIn("🇺🇸 美国", names)  # 只有 1 个节点不成组
        manual = doc["proxy-groups"][0]
        self.assertEqual(manual["proxies"][0], "⚡ 自动选择")
        self.assertEqual(doc["rules"], ["MATCH,🚀 手动选择"])
        self.assertEqual(doc["proxies"][0]["name"], "🇯🇵 JP-01")
        auto = [g for g in doc["proxy-groups"] if g["name"] == "⚡ 自动选择"][0]
        self.assertEqual(auto["type"], "url-test")
        self.assertEqual(len(auto["proxies"]), 3)

    def test_uri_subscription(self):
        sub = outputs.uri_subscription(self._alive())
        decoded = base64.b64decode(sub).decode().strip().splitlines()
        self.assertEqual(len(decoded), 3)


class SanitizeTests(unittest.TestCase):
    SAMPLE = """client
dev tun
proto udp
remote 1.2.3.4 1194
resolv-retry infinite
nobind
persist-key
persist-tun
ca ca.crt
tls-auth ta.key 1
cipher AES-256-CBC
auth SHA1
redirect-gateway def1
route 10.0.0.0 255.0.0.0
script-security 2
up /tmp/evil.sh
down /tmp/evil.sh
plugin evil.so
auth-user-pass
<ca>
-----BEGIN CERTIFICATE-----
abc
-----END CERTIFICATE-----
</ca>
"""

    def test_output_sanitize_strips_exec_keeps_config(self):
        out = sanitize_ovpn(self.SAMPLE)
        self.assertNotIn("script-security", out)
        self.assertNotIn("/tmp/evil.sh", out)
        self.assertNotIn("plugin evil", out)
        self.assertIn("remote 1.2.3.4 1194", out)
        self.assertIn("redirect-gateway def1", out)  # 输出给用户客户端的保留
        self.assertIn("<ca>", out)

    def test_test_copy_strips_routes_and_auth(self):
        out = sanitize_ovpn(self.SAMPLE, for_test=True)
        self.assertNotIn("redirect-gateway", out)
        self.assertNotIn("route 10.", out)
        self.assertNotIn("auth-user-pass", out)
        self.assertIn("remote 1.2.3.4 1194", out)
        self.assertIn("proto udp", out)

    def test_ovpn_filename(self):
        self.assertEqual(ovpn_filename({"cc": "jp", "ip": "1.2.3.4"}), "JP_1.2.3.4.ovpn")
        self.assertEqual(ovpn_filename({"cc": None, "ip": "2001:db8::1"}), "XX_2001-db8--1.ovpn")


if __name__ == "__main__":
    unittest.main(verbosity=2)
