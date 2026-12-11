"""Проверки сети без интернета: маршрут сайта, утечки DNS и IPv6, разбор настроек DNS."""
import json
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from happsplit_ui import i18n  # noqa: E402
from happsplit_ui import netcheck as N  # noqa: E402

CC = {"direct": "RU", "vpn": "NL"}


class SiteTest(unittest.TestCase):
    def test_clean_site(self):
        self.assertEqual(N.clean_site("https://WWW.Example.com:8443/a?b"), "www.example.com")
        self.assertEqual(N.clean_site("example.com."), "example.com")
        self.assertEqual(N.clean_site("[2606:4700::1]:443"), "2606:4700::1")
        self.assertEqual(N.clean_site("1.2.3.4"), "1.2.3.4")
        for bad in ("", "localhost", "a..b", "-x.com", "пример"):
            with self.assertRaises(ValueError):
                N.clean_site(bad)

    def test_route(self):
        cfg = {"mode": "vpn", "hosts": ["*.bank.ru", "5.6.7.0/24", "exact.com"], "vpn_hosts": ["*.youtube.com",
                                                                                              "bank.ru"]}
        self.assertEqual(N.site_route(cfg, "online.bank.ru"), ("direct", "host", "*.bank.ru"))
        self.assertEqual(N.site_route(cfg, "bank.ru")[:2], ("direct", "host"))  # «напрямую» сильнее
        self.assertEqual(N.site_route(cfg, "x.org", ["5.6.7.8"]), ("direct", "host", "5.6.7.0/24"))
        self.assertEqual(N.site_route(cfg, "5.6.7.9")[0], "direct")
        self.assertEqual(N.site_route(cfg, "www.exact.com"), ("vpn", "mode", None))
        self.assertEqual(N.site_route(cfg, "m.youtube.com"), ("vpn", "vpn_host", "*.youtube.com"))
        cfg["mode"] = "direct"
        self.assertEqual(N.site_route(cfg, "m.youtube.com")[0], "vpn")
        self.assertEqual(N.site_route(cfg, "other.org"), ("direct", "mode", None))

    def test_probe(self):
        ok = N.probe_site("a.com", lookup=lambda h: ["1.1.1.1"], connect=lambda h, t: 301)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["ips"], ["1.1.1.1"])
        bad = N.probe_site("a.com", lookup=lambda h: ["1.1.1.1"], connect=lambda h, t: 503)
        self.assertEqual((bad["ok"], bad["error"]), (False, "HTTP 503"))

        def reset(h, t):
            raise ConnectionResetError(104, "reset")
        self.assertIn("сброшено", N.probe_site("a.com", lookup=lambda h: [], connect=reset)["error"])

        def nx(h):
            raise socket.gaierror(-2, "Name or service not known")
        self.assertEqual(N.probe_site("a.com", lookup=nx)["error"], "домен не найден (DNS)")


def fake_get(routes):
    def get(host, path="/", timeout=10, **kw):
        r = routes.get((host, path.split("?")[0]))
        if isinstance(r, Exception):
            raise r
        if r is None:
            raise OSError(101, "Network is unreachable")
        return r
    return get


class LeakTest(unittest.TestCase):
    def test_countries(self):
        ips = [{"route": "Напрямую", "ip": "2.2.2.2", "country": "ru"},
               {"route": "Обычный маршрут (VPN)", "ip": "1.1.1.1", "country": "NL"},
               {"route": "По режиму", "ip": "1.1.1.1", "country": "NL"}]
        self.assertEqual(N.countries(ips), CC)

    def test_ipv6(self):
        none = N.ipv6_check(fake_get({}))
        self.assertFalse(none["has"])
        self.assertEqual(N.ipv6_verdict(none, CC)[0], N.OK)
        body = "ip=2a02:6b8::1\nloc=RU\n"
        v6 = N.ipv6_check(fake_get({("2606:4700:4700::1111", "/cdn-cgi/trace"): (200, body)}))
        self.assertEqual((v6["has"], v6["country"]), (True, "RU"))
        self.assertEqual(N.ipv6_verdict(v6, CC)[0], N.LEAK)
        self.assertEqual(N.ipv6_verdict(dict(v6, country="NL"), CC)[0], N.OK)
        self.assertEqual(N.ipv6_verdict(v6, {"vpn": "RU", "direct": "RU"})[0], N.WARN)

    def test_dns_servers(self):
        ident = "abcdef0123456789"
        asked = []
        entries = [{"ip": "1.1.1.1", "country": "nl", "asn": "AS9009 M247", "type": "ip"},
                   {"ip": "195.1.1.1", "country": "RU", "asn": "AS12389 Rostelecom", "type": "dns"},
                   {"type": "conclusion", "ip": "DNS may be leaking"}]
        get = fake_get({("bash.ws", "/id"): (200, ident + "\n"),
                        ("bash.ws", f"/dnsleak/test/{ident}"): (200, json.dumps(entries))})
        N.time.sleep, sleep = (lambda s: None), N.time.sleep
        try:
            dns = N.dns_servers(get, lambda name: asked.append(name) or [])
        finally:
            N.time.sleep = sleep
        self.assertEqual(len(asked), N.DNS_NAMES)
        self.assertTrue(all(a.endswith(f".{ident}.bash.ws") for a in asked))
        self.assertEqual(dns["servers"], [{"ip": "195.1.1.1", "country": "RU", "country_name": "",
                                           "asn": 12389, "org": "Rostelecom"}])
        self.assertEqual(N.dns_verdict(dns, CC)[0], N.LEAK)
        through = {"servers": [{"ip": "9.9.9.9", "country": "NL", "asn": 9009, "org": "M247"}], "seen": []}
        self.assertEqual(N.dns_verdict(through, CC)[0], N.OK)
        public_home = {"servers": [{"ip": "1.0.0.1", "country": "RU", "asn": 13335, "org": "Cloudflare"}]}
        self.assertEqual(N.dns_verdict(public_home, CC)[0], N.WARN)
        same = {"servers": [{"ip": "5.5.5.5", "country": "RU", "asn": 12389, "org": "ISP"}],
                "seen": [{"asn": 9009}]}
        self.assertEqual(N.dns_verdict(same, {"vpn": "RU", "direct": "RU"})[0], N.WARN)
        self.assertEqual(N.dns_verdict({"servers": []}, CC)[0], N.UNKNOWN)
        with self.assertRaises(OSError):
            N.dns_servers(fake_get({("bash.ws", "/id"): (200, "<html>")}), lambda n: [])

    def test_local_dns(self):
        self.assertEqual(N.local_dns_verdict(None)[0], N.UNKNOWN)
        self.assertEqual(N.local_dns_verdict({"redirect": "1.1.1.1"})[0], N.OK)
        leak = N.local_dns_verdict({"servers": [{"ip": "192.168.1.1", "iface": "wlan0", "tunnel": False},
                                                {"ip": "10.10.0.1", "iface": "happ-xray", "tunnel": True}]})
        self.assertEqual(leak[0], N.LEAK)
        self.assertIn("192.168.1.1 (wlan0)", leak[2]["names"])
        self.assertEqual(N.local_dns_verdict({"servers": [{"ip": "8.8.8.8", "tunnel": True}]})[0], N.OK)
        self.assertEqual(N.local_dns_verdict({"servers": [{"ip": "8.8.8.8", "tunnel": None}]})[0], N.UNKNOWN)

    def test_report(self):
        orig = N.ipv6_check
        N.ipv6_check = lambda get: {"has": False}
        try:
            rep = N.leak_report(lambda: [{"route": "Через VPN", "ip": "1.1.1.1", "country": "NL"}],
                                lambda: {"redirect": "1.1.1.1"})
        finally:
            N.ipv6_check = orig
        self.assertEqual((rep["dns"][0], rep["ipv6"][0], rep["countries"]), (N.OK, N.OK, {"vpn": "NL"}))

    def test_parse(self):
        out = "Global: 1.1.1.1#cloudflare-dns.com\nLink 2 (wlp3s0): 192.168.1.1 fe80::1%3\nLink 5 (happ-xray):\n"
        self.assertEqual(N.parse_resolvectl(out), [("", "1.1.1.1"), ("wlp3s0", "192.168.1.1"), ("wlp3s0", "fe80::1")])
        self.assertEqual(N.parse_resolv_conf("# x\nnameserver 127.0.0.53\nsearch lan\n"), ["127.0.0.53"])
        self.assertTrue(N.is_private("192.168.0.1"))
        self.assertFalse(N.is_private("8.8.8.8"))

    def test_texts_translated(self):
        """Каждая фраза проверок есть в английском переводе."""
        import ast
        import inspect
        src = inspect.getsource(N)
        texts = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
                for el in node.value.elts:
                    if isinstance(el, ast.Constant) and isinstance(el.value, str) and len(el.value) > 12:
                        texts.add(el.value)
        texts |= {N._why(e) for e in (None, socket.timeout(), ConnectionResetError(), ConnectionRefusedError(),
                                     socket.gaierror(), OSError(101, "x"))}
        missing = [x for x in texts if x not in i18n.EN]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
