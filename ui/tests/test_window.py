"""Окно на поддельном backend: заполнение, правки, «грязное» состояние, темы, диалоги."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["HOME"] = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["HOME"]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtWidgets import QApplication  # noqa: E402

from happsplit_ui import window  # noqa: E402
from happsplit_ui.backend import Backend  # noqa: E402

APP = QApplication.instance() or QApplication([])


class Fake(Backend):
    platform = "test"
    can_dns_vpn = True
    can_processes = True

    def __init__(self):
        self.applied = None

    def load_cfg(self):
        return {"enabled": True, "mode": "vpn", "apps": [{"name": "A", "path": "/a", "route": "direct"}],
                "hosts": ["1.2.3.4/32"]}

    def validate(self, cfg):
        out = {"enabled": cfg.get("enabled", True), "mode": cfg.get("mode", "vpn"), "dns_vpn": cfg.get("dns_vpn", True),
               "apps": [], "hosts": list(cfg.get("hosts", []))}
        for a in cfg.get("apps", []):
            a = dict({"route": "default", "killswitch": False, "require_vpn": False}, **a)
            if a["require_vpn"]:
                a["route"], a["killswitch"] = "vpn", True
            out["apps"].append(a)
        return out

    def clean_host(self, v):
        if " " in v:
            raise ValueError("плохой хост")
        return v.lower()

    def apply(self, cfg):
        self.applied = cfg
        return True, "ok"

    def status(self):
        return {"tun_up": True, "enabled": True, "warnings": ["тест"]}

    def check_ip(self):
        return [{"route": "VPN", "ip": "1.1.1.1", "country": "DE"}, {"route": "Напрямую", "ip": "2.2.2.2"}]


class WindowTest(unittest.TestCase):
    def setUp(self):
        self.be = Fake()
        window.Prefs.get = lambda self, k, d=None: {"onboarded": True}.get(k, d)
        self.w = window.MainWindow(self.be)

    def test_fill_and_dirty(self):
        w = self.w
        self.assertFalse(w.is_dirty())
        self.assertEqual(len(w.rows), 1)
        w.rows[0].need.switch.setChecked(True)
        a = w.cfg["apps"][0]
        self.assertEqual((a["route"], a["killswitch"], a["require_vpn"]), ("vpn", True, True))
        self.assertTrue(w.is_dirty() and w.apply_b.isEnabled())
        w.on_revert()
        self.assertFalse(w.is_dirty())

    def test_hosts_and_mode(self):
        w = self.w
        w.host_in.setText("Example.COM")
        w.add_host()
        self.assertIn("example.com", w.cfg["hosts"])
        w.on_mode("direct")
        self.assertEqual(w.cfg["mode"], "direct")
        w.add_app("B", "/b")
        self.assertEqual(w.cfg["apps"][-1]["route"], "vpn")

    def test_status_and_dialogs(self):
        w = self.w
        w.status_data = self.be.status()
        w.show_status()
        self.assertEqual(w.st_title.text(), "VPN работает")
        self.assertTrue(w.banner.isVisibleTo(w))
        o = window.Onboarding(w)
        for _ in range(len(window.STEPS) - 1):
            o.go(1)
        self.assertEqual(o.next.text(), "Понятно")
        window.Settings(w)
        for mode in ("light", "dark", "system"):
            window.theme.apply(APP, mode)


if __name__ == "__main__":
    unittest.main()
