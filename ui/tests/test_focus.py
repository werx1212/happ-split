"""Маршрут активного окна для значка трея: разбор вывода команд, маршрут, значок."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HOME", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from happsplit_ui import focus as F  # noqa: E402

CFG = {"mode": "vpn", "apps": [
    {"name": "Steam", "path": "/usr/games/steam", "route": "direct"},
    {"name": "Telegram", "path": r"C:\Apps\Telegram.exe", "route": "vpn"},
    {"name": "Safari", "path": "/Applications/Safari.app", "route": "direct"},
    {"name": "Мост", "path": "/usr/bin/bridge", "route": "default"}]}


class FocusTest(unittest.TestCase):
    def test_route(self):
        self.assertEqual(F.route_for(CFG, "/usr/games/steam")[0], "direct")
        self.assertEqual(F.route_for(CFG, "/usr/bin/firefox"), ("vpn", None))  # не в списке — по режиму
        self.assertEqual(F.route_for(dict(CFG, mode="direct"), "/usr/bin/bridge")[0], "direct")
        self.assertEqual(F.route_for(CFG, r"c:\apps\TELEGRAM.EXE", windows=True)[1]["name"], "Telegram")
        self.assertEqual(F.route_for(CFG, "/Applications/Safari.app")[0], "direct")
        self.assertEqual(F.route_for(CFG, "/Applications/Safari.app/Contents/MacOS/Safari")[0], "direct")
        # Linux: ячейка systemd важнее (видна и у дочерних процессов)
        self.assertEqual(F.route_for(CFG, None, "direct"), ("direct", None))
        self.assertEqual(F.route_for(dict(CFG, mode="direct"), None, None)[0], "direct")
        self.assertEqual(F.route_for(CFG, "/usr/games/steam", False)[0], "direct")

    def test_parse(self):
        cg = "0::/user.slice/user-1000.slice/user@1000.service/happsplitdirect.slice/app.scope\n"
        self.assertEqual(F.slice_of(cg), "direct")
        self.assertIsNone(F.slice_of("0::/user.slice/happsplitautoks.slice/x.scope"))
        self.assertIs(F.slice_of("0::/user.slice/user-1000.slice/session-2.scope"), False)
        self.assertEqual(F.xprop_window("_NET_ACTIVE_WINDOW: window id # 0x3a00007"), "0x3a00007")
        self.assertIsNone(F.xprop_window("_NET_ACTIVE_WINDOW: window id # 0x0"))
        self.assertEqual(F.xprop_pid("_NET_WM_PID = 4242"), 4242)
        tree = {"nodes": [{"nodes": [{"pid": 7, "focused": False}, {"pid": 9, "focused": True}]}]}
        self.assertEqual(F.sway_focused_pid(tree), 9)
        self.assertEqual(F.lsappinfo_path('"LSBundlePath"="/Applications/Safari.app"'), "/Applications/Safari.app")
        self.assertEqual(F.display_name(r"C:\Apps\Game.exe"), "Game")
        self.assertEqual(F.display_name("/Applications/Safari.app/"), "Safari")

    def test_tray_icon(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from unittest import mock

        from happsplit_ui import logo, tray, update_ui
        self.addCleanup(setattr, update_ui, "_CTRL", update_ui._CTRL)  # общий контроллер обновлений — не наш
        for f in (None, "vpn", "direct"):
            self.assertFalse(logo.tray_pixmap(32, "ok", f).isNull())
        self.assertNotEqual(logo.tray_pixmap(32, "ok", "vpn").toImage(), logo.tray_pixmap(32, "ok", "direct").toImage())
        self.assertEqual(logo.tray_pixmap(32, "ok", "vpn").toImage(), logo.tray_pixmap(32, "ok").toImage())
        self.assertTrue(tray.focus_wanted({}, {"enabled": True, "tun_up": True}))
        self.assertFalse(tray.focus_wanted({"tray_focus": False}, {"enabled": True, "tun_up": True}))
        self.assertFalse(tray.focus_wanted({}, {"enabled": True, "tun_up": False}))

        sys.path.insert(0, os.path.dirname(__file__))
        from test_window import Fake
        be = Fake()
        be.can_focus_route = True
        be.focused_app = lambda cfg: {"route": "direct", "name": "Steam"}
        with mock.patch.object(tray.Prefs, "get", lambda self, k, d=None: {"lang": "ru"}.get(k, d)):
            tr = tray.Tray(be)
            tr.show({"tun_up": True, "enabled": True})
            tr.poll_focus()
            import time
            from PySide6.QtCore import QCoreApplication
            end = time.time() + 3
            while time.time() < end and tr.focus is None:
                QCoreApplication.processEvents()
                time.sleep(0.02)
            self.assertEqual(tr.focus["route"], "direct")
            self.assertIn("Активное окно: Steam — напрямую", tr.icon.toolTip())
            tr.show({"tun_up": False, "enabled": True})  # VPN упал — цвет маршрута не показываем
            self.assertNotIn("Активное окно", tr.icon.toolTip())
            tr.focus_timer.stop()
            tr.timer.stop()


if __name__ == "__main__":
    unittest.main()
