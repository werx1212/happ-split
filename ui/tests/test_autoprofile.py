"""Автопрофили: ключ сети, проверка правил, решение о переключении, разбор вывода команд, окно."""
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HOME", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from happsplit_ui import autoprofile as AP  # noqa: E402

HOME = "gw:aa:bb:cc:00:11:22"
WORK = "gw:10:20:30:40:50:60"


def validate(cfg):
    out = {"enabled": cfg.get("enabled", True), "mode": cfg.get("mode", "vpn"), "apps": list(cfg.get("apps", [])),
           "hosts": list(cfg.get("hosts", [])), "vpn_hosts": list(cfg.get("vpn_hosts", []))}
    if out["mode"] not in ("vpn", "direct"):
        raise ValueError("режим")
    auto = AP.clean(cfg.get("auto"), validate)
    if auto:
        out["auto"] = auto
    return out


DIRECT = validate({"mode": "direct", "hosts": ["bank.ru"]})
VPN = validate({"mode": "vpn"})


class LogicTest(unittest.TestCase):
    def test_key(self):
        self.assertEqual(AP.net_key("AA-BB-CC-00-11-22"), HOME)
        self.assertEqual(AP.net_key("aa:bb:cc:0:11:22"), HOME)  # macOS arp без ведущих нулей
        for bad in (None, "", "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "aa:bb", "zz:bb:cc:dd:ee:ff"):
            self.assertIsNone(AP.net_key(bad))

    def test_clean(self):
        self.assertEqual(AP.clean(None, validate), {})
        auto = AP.clean({"rules": [{"net": HOME, "label": "Дом", "profile": "Дом", "cfg": dict(DIRECT, auto={"x": 1})},
                                   {"net": HOME, "profile": "Дубль", "cfg": VPN}],
                         "other": {"profile": "Работа", "cfg": VPN}}, validate)
        self.assertEqual([r["profile"] for r in auto["rules"]], ["Дом"])
        self.assertNotIn("auto", auto["rules"][0]["cfg"])  # копия профиля без вложенных правил
        self.assertEqual(auto["other"]["profile"], "Работа")
        for bad in ({"rules": [{"net": "gw:x", "profile": "a", "cfg": {}}]},
                    {"rules": [{"net": HOME, "profile": "", "cfg": {}}]},
                    {"rules": [{"net": HOME, "profile": "a", "cfg": {"mode": "bad"}}]}, "x"):
            with self.assertRaises(ValueError):
                AP.clean(bad, validate)

    def test_decide(self):
        cfg = validate(AP.bind(AP.bind(VPN, {"key": HOME, "label": "Дом"}, "Дом", DIRECT), None, "Работа", VPN))
        home = {"key": HOME, "label": "Дом"}
        # пришли домой: включается профиль «Дом», правила сохраняются
        state, new = AP.decide(cfg, home, {"net": WORK})
        self.assertEqual(state["profile"], "Дом")
        self.assertEqual((new["mode"], new["hosts"]), ("direct", ["bank.ru"]))
        self.assertEqual(new["auto"], cfg["auto"])
        # та же сеть — ничего (ручные правки не перетираем)
        self.assertEqual(AP.decide(new, home, state), (None, None))
        # сеть пропала — ничего
        self.assertEqual(AP.decide(new, None, state), (None, None))
        # другая сеть — «остальные сети»
        state2, new2 = AP.decide(new, {"key": WORK, "label": "Кафе"}, state)
        self.assertEqual((state2["profile"], new2["mode"]), ("Работа", "vpn"))
        # профиль уже такой — только запоминаем сеть
        state3, new3 = AP.decide(new2, {"key": "gw:01:02:03:04:05:06"}, state2)
        self.assertEqual((state3["net"], new3), ("gw:01:02:03:04:05:06", None))
        # без «остальных сетей» в незнакомой сети ничего не меняется
        only_home = AP.unbind(cfg, AP.OTHER)
        state4, new4 = AP.decide(only_home, {"key": WORK}, {"net": HOME})
        self.assertEqual((state4["profile"], new4), (None, None))
        # нет правил — ничего
        self.assertEqual(AP.decide(VPN, home, {}), (None, None))

    def test_profile_changes(self):
        cfg = AP.bind(VPN, {"key": HOME, "label": "Дом"}, "Дом", DIRECT)
        cfg2, changed = AP.profile_saved(cfg, "Дом", VPN)
        self.assertTrue(changed)
        self.assertEqual(cfg2["auto"]["rules"][0]["cfg"]["mode"], "vpn")
        self.assertEqual(cfg["auto"]["rules"][0]["cfg"]["mode"], "direct")  # исходный не тронут
        self.assertFalse(AP.profile_saved(cfg2, "Другой", DIRECT)[1])
        cfg3, changed = AP.profile_deleted(cfg2, "Дом")
        self.assertTrue(changed)
        self.assertNotIn("auto", cfg3)

    def test_parse(self):
        neigh = json.dumps([{"dst": "192.168.1.1", "dev": "wlan0", "lladdr": "aa:bb:cc:00:11:22",
                             "state": ["REACHABLE"]}])
        self.assertEqual(AP.net_key(AP.mac_from_ip_neigh(neigh)), HOME)
        self.assertIsNone(AP.mac_from_ip_neigh(json.dumps([{"dst": "192.168.1.1", "state": ["FAILED"]}])))
        self.assertIsNone(AP.mac_from_ip_neigh("garbage"))
        arp = "? (192.168.1.1) at aa:bb:cc:0:11:22 on en0 ifscope [ethernet]"
        self.assertEqual(AP.net_key(AP.mac_from_arp(arp)), HOME)
        self.assertIsNone(AP.mac_from_arp("? (192.168.1.1) at (incomplete) on en0"))
        self.assertEqual(AP.ssid_from_summary("  InterfaceType : WiFi\n  SSID : Home Net\n"), "Home Net")
        self.assertIsNone(AP.ssid_from_summary("  SSID : <redacted>\n"))


class SettingsTest(unittest.TestCase):
    def test_settings_bind(self):
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtWidgets import QApplication
        from happsplit_ui import window
        from happsplit_ui.backend import Backend
        QApplication.instance() or QApplication([])

        class Fake(Backend):
            platform = "test"
            can_auto_profiles = True
            profiles = {"Дом": DIRECT, "Работа": VPN}

            def load_cfg(self):
                return VPN

            def validate(self, cfg):
                return validate(cfg)

            def apply(self, cfg):
                return True, "ok"

            def status(self):
                return {"tun_up": True, "enabled": True}

            def check_ip(self):
                return []

            def current_network(self):
                return {"key": HOME, "label": "Дом Wi-Fi"}

            def list_profiles(self):
                return sorted(self.profiles)

            def load_profile(self, name):
                return self.profiles[name]

            def save_profile(self, name, cfg):
                self.profiles[name] = cfg

        from unittest import mock
        p1 = mock.patch.object(window.Prefs, "get", lambda self, k, d=None: {"onboarded": True, "lang": "ru"}.get(k, d))
        p2 = mock.patch.object(window.Prefs, "set", lambda self, k, v: None)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        from happsplit_ui import update_ui
        self.addCleanup(setattr, update_ui, "_CTRL", update_ui._CTRL)  # общий контроллер обновлений — не наш
        window.i18n.set_lang("ru")
        w = window.MainWindow(Fake())
        w.apply_timer.stop()
        st = window.Settings(w)
        import time
        end = time.time() + 5
        while time.time() < end and st.net is None:
            QCoreApplication.processEvents()
            time.sleep(0.02)
        self.assertIn("Дом Wi-Fi", st.net_lbl.text())
        st.auto_prof.setCurrentText("Дом")
        st.on_bind(here=True)
        self.assertEqual(w.cfg["mode"], "direct")  # профиль сети включён сразу
        self.assertEqual(w.cfg["auto"]["rules"][0]["net"], HOME)
        st.auto_prof.setCurrentText("Работа")
        st.on_bind(here=False)
        self.assertEqual(w.cfg["auto"]["other"]["profile"], "Работа")
        self.assertIn("сейчас", st.auto_list.item(0).text())
        # загрузка профиля вручную не стирает правила
        st.prof.setCurrentText("Работа")
        st.on_load()
        self.assertEqual((w.cfg["mode"], w.cfg["auto"]["other"]["profile"]), ("vpn", "Работа"))
        # профиль сохраняется без правил
        with mock.patch.object(window.QInputDialog, "getText", return_value=("Дом", True)):
            st.on_save()
        self.assertNotIn("auto", w.backend.profiles["Дом"])
        self.assertEqual(w.cfg["auto"]["rules"][0]["cfg"]["mode"], "vpn")  # копия в правиле обновилась
        st.auto_list.setCurrentRow(1)
        st.on_unbind()
        self.assertNotIn("other", w.cfg["auto"])
        # служба переключила профиль: окно подхватывает
        prev = {"auto": {"time": 1}}
        cur = {"auto": {"time": 2, "switched": True, "profile": "Дом", "label": "Дом Wi-Fi"}}
        self.assertIsNone(window.auto_switched(None, cur))
        self.assertEqual(window.auto_switched(prev, cur)["profile"], "Дом")
        self.assertIsNone(window.auto_switched(cur, cur))
        w.apply_timer.stop()
        w.saved = w.cfg
        w.adopt_auto(cur["auto"])
        self.assertIn("профиль «Дом»", w.foot_lbl.text())


if __name__ == "__main__":
    unittest.main()
