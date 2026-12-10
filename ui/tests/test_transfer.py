"""Перенос настроек между компьютерами: формат файла, программы с другой системы, слияние."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from happsplit_ui import transfer  # noqa: E402


class Be:
    def __init__(self, platform, vpn_hosts=True):
        self.platform = platform
        self.can_vpn_hosts = vpn_hosts

    def clean_host(self, h):
        h = str(h).strip().lower()
        if " " in h or "." not in h:
            raise ValueError("плохой хост")
        return h

    def validate(self, cfg):
        for a in cfg.get("apps", []):
            p = a["path"]
            ok = p.lower().endswith(".exe") and p[1:3] == ":\\" if self.platform == "windows" else \
                p.startswith("/") or p.startswith("desktop:")
            if not ok:
                raise ValueError(f"путь не для этой системы: {p}")
        return cfg


LINUX_CFG = {"enabled": True, "mode": "direct", "tun": "happ-xray", "dns_vpn": False,
             "apps": [{"name": "Telegram", "path": "desktop:org.telegram.desktop.desktop", "route": "vpn",
                       "killswitch": True},
                      {"name": "Firefox", "path": "/usr/bin/firefox", "route": "vpn"},
                      {"name": "Steam", "path": "/usr/games/steam", "route": "direct"}],
             "hosts": ["*.sberbank.ru", "bad host"], "vpn_hosts": ["youtube.com"]}
WIN_INSTALLED = [("Telegram Desktop", r"C:\Users\u\AppData\Roaming\Telegram Desktop\Telegram.exe"),
                 ("Mozilla Firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
                 ("Notepad++", r"C:\Program Files\Notepad++\notepad++.exe")]


class TransferTest(unittest.TestCase):
    def roundtrip(self, cfg, platform="linux", profiles=None):
        b = transfer.build(cfg, profiles or {}, {"theme": "dark", "onboarded": True}, platform, "1.4.0")
        return transfer.parse(transfer.dump(b), "windows")

    def test_format(self):
        p = self.roundtrip(LINUX_CFG, profiles={"Дом": {"mode": "vpn"}, "bad": 5})
        self.assertEqual(p["platform"], "linux")
        self.assertEqual(p["prefs"], {"theme": "dark"})  # только тема и язык
        self.assertEqual(list(p["profiles"]), ["Дом"])
        self.assertEqual(p["config"]["vpn_hosts"], ["youtube.com"])

    def test_old_export_and_garbage(self):
        p = transfer.parse(json.dumps({"apps": [], "hosts": ["a.ru"]}), "macos")
        self.assertEqual((p["platform"], p["config"]["hosts"]), ("macos", ["a.ru"]))
        for bad in ("не json", "[]", '{"x": 1}', json.dumps({"format": transfer.FORMAT, "version": 99})):
            with self.assertRaises(ValueError):
                transfer.parse(bad, "linux")

    def test_cross_platform(self):
        cfg, rep = transfer.adapt(LINUX_CFG, "linux", Be("windows"), WIN_INSTALLED)
        self.assertFalse(rep["same"])
        self.assertEqual({a["name"]: a["route"] for a in cfg["apps"]},
                         {"Telegram Desktop": "vpn", "Mozilla Firefox": "vpn"})
        self.assertTrue(cfg["apps"][0]["killswitch"])
        self.assertEqual(rep["missing"], ["Steam"])
        self.assertEqual(rep["bad_hosts"], ["bad host"])
        self.assertNotIn("tun", cfg)  # имя туннеля Linux на Windows не нужно
        self.assertNotIn("dns_vpn", cfg)
        self.assertEqual(cfg["mode"], "direct")

    def test_same_platform(self):
        cfg, rep = transfer.adapt(LINUX_CFG, "linux", Be("linux"), [])
        self.assertEqual(len(cfg["apps"]), 3)
        self.assertEqual((cfg["tun"], cfg["dns_vpn"]), ("happ-xray", False))
        self.assertEqual(rep["missing"], [])

    def test_windows_lite_no_vpn_hosts(self):
        cfg, rep = transfer.adapt(LINUX_CFG, "linux", Be("windows", vpn_hosts=False), WIN_INSTALLED)
        self.assertEqual(cfg["vpn_hosts"], [])
        self.assertIn("youtube.com", rep["bad_hosts"])

    def test_merge(self):
        cur = {"mode": "vpn", "driver": True, "apps": [{"name": "A", "path": "/a", "route": "direct"}],
               "hosts": ["x.ru"], "vpn_hosts": []}
        inc = {"mode": "direct", "apps": [{"name": "A2", "path": "/A", "route": "vpn"},
                                          {"name": "B", "path": "/b"}], "hosts": ["x.ru", "y.ru"], "vpn_hosts": ["z.com"]}
        m = transfer.merge(cur, inc, replace=False)
        self.assertEqual((m["mode"], m["driver"]), ("vpn", True))
        self.assertEqual([a["name"] for a in m["apps"]], ["A", "B"])  # своё правило важнее
        self.assertEqual((m["hosts"], m["vpn_hosts"]), (["x.ru", "y.ru"], ["z.com"]))
        self.assertEqual(transfer.merge(cur, inc, replace=True)["mode"], "direct")

    def test_find_app_and_names(self):
        self.assertEqual(transfer.find_app({"name": "Firefox", "path": "/usr/bin/firefox"},
                                           [("Firefox", "/Applications/Firefox.app")])[1], "/Applications/Firefox.app")
        self.assertIsNone(transfer.find_app({"name": "ab", "path": "/x/ab"}, [("Abc", "/abc")]))
        self.assertEqual(transfer.find_app({"name": "x", "path": r"C:\a\Discord.exe"},
                                           [("Discord", "desktop:com.discordapp.Discord.desktop")])[0], "Discord")
        self.assertEqual(transfer.profile_name("Дом", {"Дом", "Дом (2)"}), "Дом (3)")
        self.assertEqual(transfer.profile_name("../evil", set()), "_evil")


if __name__ == "__main__":
    unittest.main()
