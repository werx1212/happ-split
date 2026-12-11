"""Окно на поддельном backend: заполнение, правки, «грязное» состояние, темы, диалоги."""
import json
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
    can_socks_port = True

    def __init__(self):
        self.applied = None

    def load_cfg(self):
        return {"enabled": True, "mode": "vpn", "apps": [{"name": "A", "path": "/a", "route": "direct"}],
                "hosts": ["1.2.3.4/32"]}

    def validate(self, cfg):
        out = {"enabled": cfg.get("enabled", True), "mode": cfg.get("mode", "vpn"), "dns_vpn": cfg.get("dns_vpn", True),
               "apps": [], "hosts": list(cfg.get("hosts", [])), "vpn_hosts": list(cfg.get("vpn_hosts", []))}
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
        window.Prefs.get = lambda self, k, d=None: {"onboarded": True, "lang": "ru"}.get(k, d)
        window.Prefs.set = lambda self, k, v: None
        window.i18n.set_lang("ru")
        self.w = window.MainWindow(self.be)
        self.w.apply_timer.stop()

    def wait_apply(self):
        """Дождаться автоприменения (таймер + фоновый поток)."""
        import time
        from PySide6.QtCore import QCoreApplication
        end = time.time() + 5
        while time.time() < end and (self.w.apply_timer.isActive() or self.w.applying or self.w.is_dirty()):
            QCoreApplication.processEvents()
            time.sleep(0.02)

    def test_auto_apply(self):
        w = self.w
        w.rows[0].need.switch.setChecked(True)
        a = w.cfg["apps"][0]
        self.assertEqual((a["route"], a["killswitch"], a["require_vpn"]), ("vpn", True, True))
        self.assertTrue(w.apply_timer.isActive())
        self.wait_apply()
        self.assertFalse(w.is_dirty())
        self.assertTrue(self.be.applied["apps"][0]["require_vpn"])
        self.assertTrue(w.foot_lbl.text().startswith("Применено"))

    def test_vpn_hosts(self):
        w = self.w
        w.host_route.setCurrentIndex(1)
        w.host_in.setText("youtube.com")
        w.add_host()
        self.assertEqual(w.cfg["vpn_hosts"], ["youtube.com"])
        w.host_route.setCurrentIndex(0)
        w.host_in.setText("youtube.com")
        w.add_host()  # тот же сайт «напрямую» — переносится, а не дублируется
        self.assertEqual((w.cfg["hosts"][-1], w.cfg["vpn_hosts"]), ("youtube.com", []))
        w.hosts_list.item(w.hosts_list.count() - 1).setSelected(True)
        w.switch_hosts()
        self.assertEqual(w.cfg["vpn_hosts"], ["youtube.com"])
        self.assertIn("(2)", w.tabs.tabText(1))
        w.hosts_list.clearSelection()
        w.hosts_list.item(1).setSelected(True)
        w.remove_host()
        self.assertEqual(w.cfg["vpn_hosts"], [])

    def test_hosts_mode_search_compact(self):
        w = self.w
        w.host_in.setText("Example.COM")
        w.add_host()
        self.assertIn("example.com", w.cfg["hosts"])
        w.on_mode("direct")
        w.add_app("Steam", "/usr/games/steam")
        self.assertEqual(w.cfg["apps"][-1]["route"], "vpn")
        row = w.rows[-1]
        self.assertTrue(row.hint.isVisibleTo(row))  # подсказка: игры лучше напрямую
        row.apply_hint()
        self.assertEqual(w.cfg["apps"][-1]["route"], "direct")
        for i in range(5):
            w.add_app(f"App{i}", f"/x{i}")
        self.assertTrue(w.search.isVisibleTo(w))
        w.search.setText("steam")
        self.assertEqual([r.isVisibleTo(w) for r in w.rows].count(True), 1)
        w.compact_b.setChecked(True)
        self.assertEqual(len(w.rows), len(w.cfg["apps"]))

    def test_presets_match(self):
        from happsplit_ui import presets
        inst = [("Steam", "/usr/games/steam"), ("AyuGram Desktop", "desktop:com.ayugram.desktop.desktop"),
                ("Firefox", "/usr/bin/firefox")]
        games = next(p for p in presets.PRESETS if p["id"] == "games")
        msg = next(p for p in presets.PRESETS if p["id"] == "messengers")
        self.assertEqual([f[0] for f in presets.match_apps(games, inst)], ["Steam"])
        self.assertEqual([f[0] for f in presets.match_apps(msg, inst)], ["AyuGram Desktop"])

    def test_status_dialogs_lang(self):
        w = self.w
        w.status_data = self.be.status()
        w.show_status()
        self.assertEqual(w.st_title.text(), "VPN работает")
        self.assertTrue(w.banner.isVisibleTo(w))
        o = window.Onboarding(w)
        for _ in range(len(window.STEPS) - 1):
            o.go(1)
        self.assertEqual(o.next.text(), "Понятно")
        st = window.Settings(w)
        st.socks.setValue(1080)
        self.assertEqual(w.cfg["socks_port"], 1080)
        for mode in ("light", "dark", "system"):
            window.theme.apply(APP, mode)
        window.Prefs.get = lambda self, k, d=None: {"onboarded": True, "lang": "en"}.get(k, d)
        w2 = window.MainWindow(self.be)
        w2.apply_timer.stop()
        w2.status_data = self.be.status()
        w2.show_status()
        self.assertEqual(w2.st_title.text(), "VPN is on")
        self.assertEqual(window.i18n.country("DE"), "🇩🇪 Germany")
        window.i18n.set_lang("ru")
        self.assertEqual(window.i18n.country("DE"), "🇩🇪 Германия")
        w.chart.set_points([(0, 100, 50), (60, 2000, 10)])
        w.chart.grab()

    def pump(self, cond, sec=5):
        import time
        from PySide6.QtCore import QCoreApplication
        end = time.time() + sec
        while time.time() < end and not cond():
            QCoreApplication.processEvents()
            time.sleep(0.02)

    def test_site_check(self):
        from unittest import mock
        w = self.w
        w.cfg["vpn_hosts"] = ["*.example.com"]
        res = {"host": "www.example.com", "ok": True, "ms": 120, "code": 200, "ips": ["9.9.9.9"], "error": None}
        with mock.patch.object(window.netcheck, "probe_site", lambda h: dict(res, host=h)):
            w.site_in.setText("https://WWW.Example.com/path")
            w.on_site_check()
            self.pump(lambda: "проверяю" not in w.site_results.item(0).text())
        text = w.site_results.item(0).text()
        self.assertIn("www.example.com: открывается, 120 мс", text)
        self.assertIn("через VPN, правило «*.example.com»", text)
        self.assertEqual(w.site_in.text(), "")

    def test_leak_dialog(self):
        from unittest import mock
        self.be.dns_paths = lambda cfg: {"servers": [{"ip": "192.168.1.1", "iface": "wlan0", "tunnel": False}]}
        with mock.patch.object(window.netcheck, "ipv6_check", lambda get: {"has": False}):
            d = window.LeakDialog(self.w)
            self.pump(lambda: d.report is not None)
        self.assertEqual(d.rows["dns"][0].text(), "Утечка")
        self.assertIn("192.168.1.1 (wlan0)", d.rows["dns"][1].text())
        self.assertEqual(d.rows["ipv6"][0].text(), "Всё в порядке")
        self.assertEqual(d.rows["ip"][0].text(), "Всё в порядке")
        d.reject()

    def test_switch_stays_in_place(self):
        """Анимация переключателя не должна двигать сам виджет (свойство pos у QWidget)."""
        import time
        from PySide6.QtCore import QCoreApplication
        sw = self.w.enabled
        before = sw.pos()
        sw.toggle()
        end = time.time() + 0.5
        while time.time() < end:
            QCoreApplication.processEvents()
        self.assertEqual(sw.pos(), before)

    def test_export_import(self):
        from unittest import mock
        from happsplit_ui import transfer
        w = self.w
        w.cfg["vpn_hosts"] = ["youtube.com"]
        self.be.save_profile("Дом", {"mode": "direct", "apps": [], "hosts": ["a.ru"]})
        path = os.path.join(os.environ["HOME"], "out")
        st = window.Settings(w)
        with mock.patch.object(window.QFileDialog, "getSaveFileName", return_value=(path, "")), \
                mock.patch.object(window.QMessageBox, "information"):
            st.on_export()
        with open(path + transfer.EXT, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual((data["platform"], list(data["profiles"])), ("test", ["Дом"]))
        w.cfg = self.be.validate({})
        w.fill_all()
        rep = st.import_file(path + transfer.EXT, ask=False)
        self.assertEqual(rep["apps"], 1)
        self.assertEqual((w.cfg["apps"][0]["path"], w.cfg["vpn_hosts"]), ("/a", ["youtube.com"]))
        self.assertIn("Дом (2)", self.be.list_profiles())  # свой профиль не затёрт
        self.assertTrue(w.is_dirty())

    def test_tray(self):
        from happsplit_ui import tray
        tr = tray.Tray(self.be)
        tr.show({"tun_up": True, "enabled": True, "ks_blocked": 1})
        tr.show({"tun_up": False, "enabled": True, "ks_blocked": 3})
        self.assertIn("VPN", tr.status_act.text())

if __name__ == "__main__":
    unittest.main()
