"""Логика macOS-версии: проверка конфига, правила sing-box, поиск порта Happ, команды хелпера.

Запускается на любой ОС. Если задан SINGBOX=/путь/к/sing-box, конфиги ещё и проверяются
самим sing-box (`sing-box check`).
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "ui"))

from happsplit_mac import config as C  # noqa: E402
from happsplit_mac import helperd as H  # noqa: E402
from happsplit_mac import singbox as B  # noqa: E402

CFG = {"mode": "vpn", "hosts": ["*.ru", "sber.ru", "10.0.0.0/8", "2a00::/16", "*.example.com"],
       "vpn_hosts": ["*.youtube.com", "chatgpt.com", "sber.ru", "1.2.3.0/24"],
       "apps": [{"path": "/Applications/Telegram.app", "route": "direct"},
                {"path": "/Applications/Google Chrome.app/", "route": "vpn", "killswitch": True},
                {"path": "/usr/local/bin/curl"},
                {"path": "/Applications/Bank.app", "require_vpn": True}]}


def rules_for(conf, key, value):
    return [r for r in conf["route"]["rules"] if value in (r.get(key) or [])]


class ConfigTest(unittest.TestCase):
    def test_validate(self):
        c = C.validate(CFG)
        self.assertEqual(c["socks_port"], 0)
        paths = [a["path"] for a in c["apps"]]
        self.assertIn("/Applications/Google Chrome.app", paths)  # слэш в конце убран
        bank = [a for a in c["apps"] if a["name"] == "Bank"][0]
        self.assertEqual((bank["route"], bank["killswitch"]), ("vpn", True))
        tg = [a for a in c["apps"] if a["name"] == "Telegram"][0]
        self.assertFalse(tg["killswitch"])

    def test_bad_values(self):
        for bad in ({"mode": "x"}, {"socks_port": 70000}, {"socks_host": "8.8.8.8"}, {"socks_host": "evil.com"},
                    {"apps": [{"path": "relative/app"}]}, {"apps": [{"path": "/a/../b"}]},
                    {"apps": [{"path": "/Applications/Happ.app"}]}, {"hosts": ["bad host"]},
                    {"apps": [{"path": "/x\ny"}]}):
            with self.assertRaises((ValueError, KeyError), msg=bad):
                C.validate(bad)

    def test_hosts(self):
        self.assertEqual(C.clean_host("https://Sber.ru/path"), "sber.ru")
        self.assertEqual(C.clean_host("*.ru"), "*.ru")
        self.assertEqual(C.clean_host("10.1.2.3"), "10.1.2.3/32")
        self.assertEqual(C.clean_host("2a00::/16"), "2a00::/16")
        with self.assertRaises(ValueError):
            C.clean_host("*.10.0.0.0/8")


class SingboxTest(unittest.TestCase):
    def setUp(self):
        self.cfg = C.validate(CFG)

    def test_happ_up(self):
        conf = B.build(self.cfg, True, socks_port=10808)
        self.assertEqual(conf["route"]["final"], "vpn")
        self.assertEqual(conf["outbounds"][1]["server_port"], 10808)
        tg = rules_for(conf, "process_path_regex", r"^/Applications/Telegram\.app/")
        self.assertEqual(tg[0]["outbound"], "direct")
        chrome = rules_for(conf, "process_path_regex", r"^/Applications/Google Chrome\.app/")
        self.assertEqual(chrome[0]["outbound"], "vpn")
        self.assertEqual(rules_for(conf, "process_path", "/usr/local/bin/curl")[0]["outbound"], "vpn")
        self.assertEqual(conf["dns"]["final"], "dns-vpn")
        # Happ сам идёт мимо туннеля, и это правило раньше правил программ
        happ = [i for i, r in enumerate(conf["route"]["rules"]) if B.HAPP_REGEX[0] in r.get("process_path_regex", [])]
        tg_i = conf["route"]["rules"].index(tg[0])
        self.assertTrue(happ and happ[0] < tg_i)

    def test_happ_down(self):
        conf = B.build(self.cfg, False)
        self.assertEqual(conf["route"]["final"], "direct")
        chrome = rules_for(conf, "process_path_regex", r"^/Applications/Google Chrome\.app/")[0]
        self.assertEqual(chrome["action"], "reject")  # kill switch
        self.assertEqual(rules_for(conf, "process_path", "/usr/local/bin/curl")[0]["outbound"], "direct")
        self.assertEqual(conf["dns"]["final"], "dns-direct")

    def test_direct_mode(self):
        cfg = dict(self.cfg, mode="direct")
        conf = B.build(cfg, True, socks_port=1080)
        self.assertEqual(conf["route"]["final"], "direct")
        self.assertEqual(rules_for(conf, "process_path", "/usr/local/bin/curl")[0]["outbound"], "direct")
        chrome = rules_for(conf, "process_path_regex", r"^/Applications/Google Chrome\.app/")[0]
        self.assertEqual(chrome["outbound"], "vpn")

    def test_hosts(self):
        conf = B.build(self.cfg, True, socks_port=1)
        r = conf["route"]["rules"]
        self.assertIn({"domain_suffix": ["ru", "example.com"], "action": "route", "outbound": "direct"}, r)
        self.assertIn({"domain": ["sber.ru"], "action": "route", "outbound": "direct"}, r)
        self.assertIn({"ip_cidr": ["10.0.0.0/8", "2a00::/16"], "action": "route", "outbound": "direct"}, r)

    def test_vpn_hosts(self):
        self.assertEqual(self.cfg["vpn_hosts"], ["*.youtube.com", "chatgpt.com", "1.2.3.0/24"])  # sber.ru — напрямую
        cfg = dict(self.cfg, mode="direct")
        r = B.build(cfg, True, socks_port=1)["route"]["rules"]
        yt = r.index({"domain_suffix": ["youtube.com"], "action": "route", "outbound": "vpn"})
        self.assertIn({"ip_cidr": ["1.2.3.0/24"], "action": "route", "outbound": "vpn"}, r)
        tg = r.index(rules_for({"route": {"rules": r}}, "process_path_regex", r"^/Applications/Telegram\.app/")[0])
        self.assertLess(yt, tg)  # сайт через VPN важнее программы «напрямую»
        dns = B.build(cfg, True, socks_port=1)["dns"]["rules"]
        self.assertIn({"domain": ["chatgpt.com"], "action": "route", "server": "dns-vpn"}, dns)
        down = B.build(cfg, False)["route"]["rules"]
        self.assertFalse([x for x in down if x.get("outbound") == "vpn"])  # без Happ не в отказ

    def test_re2_escape(self):
        self.assertEqual(B.re2_escape("/A (1).app"), r"/A \(1\)\.app")

    @unittest.skipUnless(os.environ.get("SINGBOX"), "нет SINGBOX=путь к sing-box")
    def test_singbox_check(self):
        for up in (True, False):
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                json.dump(B.build(self.cfg, up, socks_port=10808, secret="s"), f)
            r = subprocess.run([os.environ["SINGBOX"], "check", "-c", f.name], capture_output=True, text=True)
            os.unlink(f.name)
            self.assertEqual(r.returncode, 0, r.stderr)


class FakeSocks:
    """Минимальный SOCKS5: отвечает на приветствие."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            with c:
                if c.recv(3) == b"\x05\x01\x00":
                    c.sendall(b"\x05\x00")

    def close(self):
        self.srv.close()


class HappDetectTest(unittest.TestCase):
    LSOF = "p501\ncHapp\nn127.0.0.1:10808\nn127.0.0.1:10809\np502\ncxray\nn*:2080\np600\ncnode\nn[::1]:3000\n"

    def test_parse_lsof(self):
        self.assertEqual(H.parse_lsof(self.LSOF), [(501, "Happ", 10808), (501, "Happ", 10809), (502, "xray", 2080),
                                                   (600, "node", 3000)])

    def test_happ_ports(self):
        paths = {501: "/Applications/Happ.app/Contents/MacOS/Happ",
                 502: "/Applications/Happ.app/Contents/Resources/xray", 600: "/usr/local/bin/node"}
        with mock.patch.object(H, "run", return_value=self.LSOF), \
                mock.patch.object(H, "proc_path", side_effect=lambda pid: paths[pid]):
            self.assertEqual(H.happ_ports(), [2080, 10808, 10809])

    def test_find_socks(self):
        fake = FakeSocks()
        try:
            cfg = C.validate({})
            with mock.patch.object(H, "happ_ports", return_value=[1, fake.port]):
                self.assertEqual(H.find_socks(cfg), fake.port)  # порт 1 не SOCKS — пропущен
            self.assertEqual(H.find_socks(dict(cfg, socks_port=fake.port)), fake.port)
            with mock.patch.object(H, "happ_ports", return_value=[]):
                self.assertIsNone(H.find_socks(cfg))
        finally:
            fake.close()


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.fake = os.path.join(self.dir, "sing-box")
        with open(self.fake, "w") as f:
            f.write("#!/bin/sh\nexec sleep 60\n")
        os.chmod(self.fake, 0o755)
        self.h = H.Helper(singbox=self.fake, data=self.dir)

    def tearDown(self):
        self.h._stop_singbox()

    def test_apply_restart_off(self):
        with mock.patch.object(H, "find_socks", return_value=10808):
            r = self.h.handle({"cmd": "apply", "cfg": CFG})
            self.assertTrue(r["ok"], r)
            pid = self.h.proc.pid
            written = C.load_json(os.path.join(self.dir, "sing-box.json"))
            self.assertEqual(written["route"]["final"], "vpn")
            self.assertEqual(os.stat(os.path.join(self.dir, "sing-box.json")).st_mode & 0o777, 0o600)
            self.h.tick()
            self.assertEqual(self.h.proc.pid, pid)  # ничего не изменилось — без перезапуска
        with mock.patch.object(H, "find_socks", return_value=None):
            self.h.tick()  # Happ выключили — перезапуск с прямым маршрутом
            self.assertNotEqual(self.h.proc.pid, pid)
            self.assertEqual(C.load_json(os.path.join(self.dir, "sing-box.json"))["route"]["final"], "direct")
            r = self.h.handle({"cmd": "off"})
            self.assertTrue(r["ok"])
            self.assertIsNone(self.h.proc)
            self.assertFalse(C.load_json(os.path.join(self.dir, "config.json"))["enabled"])

    def test_rejects_bad_cfg(self):
        with self.assertRaises(ValueError):
            self.h.handle({"cmd": "apply", "cfg": {"apps": [{"path": "/x/../etc"}]}})
        self.assertIsNone(self.h.proc)

    def test_status_warnings(self):
        self.h.happ_port = 10808
        with mock.patch.object(H, "system_proxy_ports", return_value=[10808]), \
                mock.patch.object(H, "primary_interface", return_value="en0"):
            st = self.h.status()
        self.assertTrue(st["tun_up"])
        self.assertEqual(st["wan"], "en0")
        self.assertTrue(any("системный прокси" in w for w in st["warnings"]))

    def test_auto_profile(self):
        home = "gw:aa:bb:cc:00:11:22"
        cfg = C.validate(dict(CFG, auto={"rules": [{"net": home, "label": "Дом", "profile": "Дом",
                                                     "cfg": {"mode": "direct", "socks_port": 1080}}]}))
        self.assertEqual(cfg["auto"]["rules"][0]["cfg"]["socks_port"], 1080)
        self.h.cfg = cfg
        net = {"key": home, "label": "Дом"}
        with mock.patch.object(H, "current_network", return_value=net) as cn, \
                mock.patch.object(H, "find_socks", return_value=None), \
                mock.patch.object(H, "system_proxy_ports", return_value=[]), \
                mock.patch.object(H, "primary_interface", return_value="en0"):
            self.h.auto_step()
            self.assertEqual((self.h.cfg["mode"], self.h.cfg["auto"]), ("direct", cfg["auto"]))
            self.assertEqual(C.load_json(os.path.join(self.dir, "config.json"))["mode"], "direct")
            self.assertEqual(self.h.status()["auto"]["profile"], "Дом")
            self.h.cfg = dict(self.h.cfg, mode="vpn")  # правка пользователя в той же сети
            self.h.auto_checked = 0
            self.h.auto_step()
            self.assertEqual(self.h.cfg["mode"], "vpn")
            self.assertEqual(cn.call_count, 2)
            self.assertEqual(self.h.handle({"cmd": "network"})["network"], net)

    def test_current_network(self):
        scutil = "<dictionary> {\n  PrimaryInterface : en0\n  Router : 192.168.1.1\n}"
        outs = {"arp": "? (192.168.1.1) at aa:bb:cc:0:11:22 on en0 ifscope [ethernet]",
                "ipconfig": "  SSID : <redacted>\n", "networksetup": "Current Wi-Fi Network: Home\n"}
        with mock.patch.object(H, "_scutil", return_value=scutil), \
                mock.patch.object(H, "run", side_effect=lambda cmd, timeout=10: outs[cmd[0]]):
            self.assertEqual(H.current_network(), {"key": "gw:aa:bb:cc:00:11:22", "label": "Home"})


class BackendTest(unittest.TestCase):
    def test_file_to_key(self):
        from happsplit_mac import qt_backend as Q
        be = Q.MacBackend()
        self.assertEqual(be.file_to_key("/Applications/Slack.app/Contents/MacOS/Slack"), "/Applications/Slack.app")
        self.assertEqual(be.drop_to_app("/Applications/Slack.app/"), ("Slack", "/Applications/Slack.app"))
        self.assertEqual(be.file_to_key("/opt/homebrew/bin/wget"), "/opt/homebrew/bin/wget")
        with self.assertRaises(ValueError):
            be.file_to_key("/Applications/Happ.app/Contents/MacOS/Happ")

    def test_no_helper(self):
        from happsplit_mac import qt_backend as Q
        be = Q.MacBackend()
        with mock.patch.object(H, "call", side_effect=FileNotFoundError):
            self.assertIsNone(be.status())
            self.assertEqual(be.traffic(), [])
            with mock.patch.object(Q, "install_helper", side_effect=OSError("установка отменена")), \
                    mock.patch.object(Q, "LOCAL_CFG", os.path.join(tempfile.mkdtemp(), "c.json")):
                ok, msg = be.apply({"mode": "vpn"})
        self.assertFalse(ok)
        self.assertIn("отменена", msg)


if __name__ == "__main__":
    unittest.main()
