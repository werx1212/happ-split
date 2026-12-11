import ipaddress
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from happsplit_win import config as C  # noqa: E402
from happsplit_win import plan as P  # noqa: E402

APP = r"C:\Program Files\Telegram Desktop\Telegram.exe"


def cfg(**kw):
    base = {"apps": [{"path": APP, "route": "vpn", "killswitch": True}], "hosts": ["1.2.3.4"]}
    base.update(kw)
    return C.validate(base)


class ConfigTest(unittest.TestCase):
    def test_hosts(self):
        self.assertEqual(C.clean_host("1.2.3.4"), "1.2.3.4/32")
        self.assertEqual(C.clean_host("https://Example.com/x"), "example.com")
        self.assertEqual(C.clean_host("*.example.com"), "*.example.com")
        for bad in ("*.1.2.3.4", "localhost", "a..b", "300.1.1.1"):
            with self.assertRaises(ValueError):
                C.clean_host(bad)

    def test_exe(self):
        self.assertEqual(C.clean_exe("C:/Apps/x.exe"), r"C:\Apps\x.exe")
        for bad in (r"C:\Windows\explorer.exe", "x.exe", r'C:\a"b.exe', r"C:\a\..\b.exe", r"C:\a\b.bat"):
            with self.assertRaises(ValueError):
                C.clean_exe(bad)

    def test_require_vpn(self):
        c = cfg(apps=[{"path": APP, "route": "direct", "killswitch": False, "require_vpn": True}])
        a = c["apps"][0]
        self.assertEqual((a["route"], a["killswitch"], a["require_vpn"]), ("vpn", True, True))
        self.assertFalse(C.needs_driver(c))

    def test_direct_drops_ks_and_needs_driver(self):
        c = cfg(apps=[{"path": APP, "route": "direct", "killswitch": True}])
        self.assertFalse(c["apps"][0]["killswitch"])
        self.assertTrue(C.needs_driver(c))
        self.assertFalse(C.needs_driver(cfg()))

    def test_vpn_hosts(self):
        c = cfg(vpn_hosts=["*.YouTube.com", "1.2.3.4", "1.2.3.4"])
        self.assertEqual(c["vpn_hosts"], ["*.youtube.com"])  # 1.2.3.4 уже «напрямую»
        from unittest import mock
        from happsplit_win import divert
        r = divert.Router()
        with mock.patch.object(C, "load_json", return_value={"vpn_nets": ["5.6.7.0/24", "bad"]}):
            r.load_vpn_nets()
        self.assertTrue(r.in_vpn_hosts("5.6.7.8"))
        self.assertFalse(r.in_vpn_hosts("8.8.8.8"))


class PlanTest(unittest.TestCase):
    def test_complement(self):
        rest = [ipaddress.ip_network(x) for x in P.complement(["10.0.0.0/8", "1.2.3.4/32"])]
        total = sum(n.num_addresses for n in rest)
        self.assertEqual(total, 2 ** 32 - 2 ** 24 - 1)
        self.assertFalse(any(ipaddress.ip_address("10.1.1.1") in n for n in rest))
        self.assertFalse(any(ipaddress.ip_address("1.2.3.4") in n for n in rest))
        self.assertTrue(any(ipaddress.ip_address("8.8.8.8") in n for n in rest))
        six = P.complement(P.PRIVATE6, 6)
        self.assertFalse(any(ipaddress.ip_address("fe80::1") in ipaddress.ip_network(n) for n in six))

    def test_ks_rules(self):
        r = P.ks_rules(cfg(), ["Wi-Fi", "Ethernet"], {"1.2.3.4/32"})
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["program"], APP)
        self.assertNotIn("1.2.3.4/32", r[0]["remote"])
        # «по режиму» + режим «напрямую» = не VPN -> kill switch не нужен
        c = cfg(mode="direct", apps=[{"path": APP, "route": "default", "killswitch": True}])
        self.assertEqual(P.ks_rules(c, ["Wi-Fi"], set()), [])
        self.assertEqual(P.ks_rules(cfg(enabled=False), ["Wi-Fi"], set()), [])

    def test_firewall_script_quoting(self):
        c = cfg(apps=[{"path": r"C:\O'Brien\app.exe", "route": "vpn", "killswitch": True}])
        script, gen = P.ps_sync_firewall(P.ks_rules(c, ["Wi-Fi"], set()))
        self.assertIn(r"'C:\O''Brien\app.exe'", script)
        self.assertIn(f"-ne '{gen}'", script)
        # сначала новые правила, потом удаление старых
        self.assertLess(script.index("New-NetFirewallRule"), script.index("Remove-NetFirewallRule"))

    def test_routes_diff(self):
        want = P.wanted_routes(cfg(), {"1.2.3.4/32", "5.6.7.0/24"}, {"ifindex": 7, "gateway": "192.168.1.1"})
        self.assertEqual(want["5.6.7.0/24"], (7, "192.168.1.1"))
        self.assertEqual(P.ps_sync_routes(want, want), "")
        s = P.ps_sync_routes({"9.9.9.9/32": (7, "192.168.1.1"), "1.2.3.4/32": (7, "192.168.1.1")}, want)
        self.assertIn("Remove-NetRoute -DestinationPrefix '9.9.9.9/32'", s)
        self.assertIn("New-NetRoute -DestinationPrefix '5.6.7.0/24'", s)
        self.assertNotIn("'1.2.3.4/32'", s)

    def test_pick_network(self):
        routes = [
            {"ifIndex": 12, "InterfaceAlias": "happ-xray", "NextHop": "0.0.0.0", "DestinationPrefix": "0.0.0.0/0", "metric": 6},
            {"ifIndex": 5, "InterfaceAlias": "Wi-Fi", "NextHop": "192.168.1.1", "DestinationPrefix": "0.0.0.0/0", "metric": 55},
        ]
        adapters = [{"ifIndex": 12, "Name": "happ-xray", "InterfaceDescription": "Wintun Userspace Tunnel"},
                    {"ifIndex": 5, "Name": "Wi-Fi", "InterfaceDescription": "Intel Wi-Fi 6"}]
        n = P.pick_network(routes, adapters)
        self.assertEqual(n["tun"], 12)
        self.assertEqual(n["phys"]["gateway"], "192.168.1.1")
        n = P.pick_network(routes[1:], adapters)
        self.assertIsNone(n["tun"])


class AutoProfileTest(unittest.TestCase):
    HOME = "gw:aa:bb:cc:00:11:22"

    def test_service_switch(self):
        import tempfile
        from unittest import mock
        from happsplit_win import system as S
        d = tempfile.mkdtemp()
        base = cfg(auto={"rules": [{"net": self.HOME, "label": "Дом", "profile": "Дом",
                                    "cfg": {"mode": "vpn", "hosts": ["bank.ru"]}}]})
        self.assertEqual(base["auto"]["rules"][0]["cfg"]["hosts"], ["bank.ru"])
        phys = {"ifindex": 5, "gateway": "192.168.1.1", "alias": "Wi-Fi"}
        with mock.patch.object(C, "CFG", os.path.join(d, "config.json")), \
                mock.patch.object(C, "AUTO_STATE", os.path.join(d, "auto.json")), \
                mock.patch.object(S, "current_network", return_value={"key": self.HOME, "label": "Дом"}) as cn:
            last, switched = S.auto_step(base, phys, None)
            self.assertTrue(switched)
            saved = C.load_json(C.CFG)
            self.assertEqual((saved["hosts"], saved["apps"], saved["auto"]), (["bank.ru"], [], base["auto"]))
            # та же сеть в течение минуты — PowerShell не зовём
            self.assertEqual(S.auto_step(C.validate(saved), phys, last), (last, False))
            self.assertEqual(cn.call_count, 1)
            # через минуту спросили снова, сеть та же — не переключаем
            last2, switched = S.auto_step(C.validate(saved), phys, (5, "192.168.1.1", 0))
            self.assertFalse(switched)
            self.assertEqual(C.load_json(C.AUTO_STATE)["profile"], "Дом")


class DnsPathsTest(unittest.TestCase):
    def test_paths(self):
        rows = [{"InterfaceAlias": "Wi-Fi", "ServerAddresses": ["192.168.1.1", "fec0:0:0:ffff::1"]},
                {"InterfaceAlias": "happ-tun", "ServerAddresses": "10.10.0.1"},
                {"InterfaceAlias": "Loopback Pseudo-Interface 1", "ServerAddresses": ["127.0.0.1"]}]
        out = P.dns_paths(rows, "happ-tun", cfg(), True)["servers"]
        self.assertEqual([(s["ip"], s["tunnel"]) for s in out], [("192.168.1.1", False), ("10.10.0.1", True)])
        out = P.dns_paths(rows, "happ-tun", cfg(mode="direct"), True)["servers"]
        self.assertFalse(any(s["tunnel"] for s in out))
        out = P.dns_paths(rows, "happ-tun", cfg(), False)["servers"]
        self.assertFalse(any(s["tunnel"] for s in out))


if __name__ == "__main__":
    unittest.main()
