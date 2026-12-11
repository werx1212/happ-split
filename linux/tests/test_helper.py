import os
import shlex
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import helper as h  # noqa: E402


class HelperTest(unittest.TestCase):
    def test_wrap_without_dpkg(self):
        """Fedora/Arch: нет dpkg-divert — файл отодвигается сам, обновление программы не ломает обёртку."""
        import tempfile
        from unittest import mock
        d = tempfile.mkdtemp()
        app = os.path.join(d, "app")
        with open(app, "w") as f:
            f.write("v1")
        with mock.patch.object(h.shutil, "which", return_value=None), \
                mock.patch.object(h, "DIVERTS", os.path.join(d, "diverts.json")), \
                mock.patch.object(h, "STATE", d):
            h.wrap(app)
            self.assertTrue(h.is_our_wrapper(app))
            with open(app + ".happsplit-real") as f:
                self.assertEqual(f.read(), "v1")
            h.wrap(app)  # повторно — ничего не меняется
            with open(app, "w") as f:  # менеджер пакетов поставил новую версию поверх обёртки
                f.write("v2")
            h.wrap(app)
            self.assertTrue(h.is_our_wrapper(app))
            with open(app + ".happsplit-real") as f:
                self.assertEqual(f.read(), "v2")
            h.save_json(os.path.join(d, "wrapped.json"), [app])
            with mock.patch.object(h, "need_root"), mock.patch.object(h, "rules_off"):
                h.uninstall()
            with open(app) as f:
                self.assertEqual(f.read(), "v2")
            self.assertFalse(os.path.exists(app + ".happsplit-real"))
            self.assertEqual(h.load_json(os.path.join(d, "wrapped.json")), [])

    def test_hosts(self):
        self.assertEqual(h.clean_host("1.2.3.4"), "1.2.3.4/32")
        self.assertEqual(h.clean_host("*.Example.com"), "*.example.com")
        for bad in ("*.1.2.3.4", "localhost", "300.1.1.1"):
            with self.assertRaises(ValueError):
                h.clean_host(bad)

    def test_paths(self):
        self.assertEqual(h.clean_path("desktop:org.telegram.desktop.desktop"), "desktop:org.telegram.desktop.desktop")
        for bad in ("desktop:../x.desktop", "/usr/bin/../bin/sh", "relative", "/usr/bin/sudo"):
            with self.assertRaises(ValueError):
                h.clean_path(bad)
        for bad in ("/usr/bin/id", "/usr/bin/python3", "/usr/sbin/nft", "/etc/passwd"):
            with self.assertRaises(ValueError):
                h.check_wrappable(bad)

    def test_render(self):
        cfg = h.validate({"mode": "direct", "dns_vpn": True, "hosts": ["1.2.3.4"],
                          "apps": [{"path": "/usr/bin/firefox", "route": "vpn", "killswitch": True}]})
        s = h.render(cfg, "wlan0", {"1.2.3.4/32"})
        self.assertIn("elements = { 1.2.3.4/32 }", s)
        self.assertIn("ct state established,related ct mark and 0x100 == 0x100", s)
        self.assertIn("set dyn_hosts", s)
        self.assertIn('counter name "ks_blocked" drop', s) if h.gid("vpnonly") is not None else None
        self.assertTrue(s.rstrip().endswith("}"))

    def test_launch_quoting_shape(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "launch")) as f:
            self.assertNotIn("printf '%q", f.read())

    def run_launch(self, info, *argv, user_systemd=True):
        """launch с подменённым helper (выдаёт info), systemd-run и sg (печатают, что запустили бы)."""
        import subprocess
        import tempfile
        src = open(os.path.join(os.path.dirname(__file__), "..", "launch")).read()
        src = src.replace('/usr/bin/python3 -I /usr/local/lib/happsplit/helper.py group-of "$orig"',
                          "printf '%s' " + shlex.quote(info))
        src = src.replace("systemctl --user show-environment >/dev/null 2>&1", "true" if user_systemd else "false")
        src = src.replace('exec systemd-run --user --scope --quiet --collect --slice="$slice" -- "$real" "${args[@]}"',
                          'echo "scope $slice class=$HAPPSPLIT_CLASS: $real ${args[*]}"; exit')
        src = src.replace('exec sg "$grp" -c "$cmd"', 'echo "$cmd"; exit')
        src = src.replace('exec "$real" "${args[@]}"', 'echo "direct: $real ${args[*]}"')
        src = src.replace("/usr/bin/python3 -I /usr/local/lib/happsplit/notice.py", "true")
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
            f.write(src)
        r = subprocess.run(["bash", f.name, *argv], capture_output=True, text=True)
        os.unlink(f.name)
        return r.returncode, r.stdout.strip()

    def test_launch_scope(self):
        """Программа с классом запускается в своей ячейке systemd, группа не меняется (файлы через портал работают)."""
        rc, out = self.run_launch("group=vpnonly\ntun=lo\nrequire_vpn=0\n",
                                  "desktop:x", "/usr/bin/flatpak", "run", "org.x.App")
        self.assertEqual(out, "scope happsplitonly.slice class=vpnonly: /usr/bin/flatpak run org.x.App")
        # без пользовательского systemd — запасной путь через группу (POSIX-кавычки для dash)
        rc, out = self.run_launch("group=vpnforce\ntun=lo\nrequire_vpn=0\n", "/usr/bin/x", "/usr/bin/x.real", "a'b",
                                  user_systemd=False)
        self.assertEqual(out, "exec '/usr/bin/x.real' 'a'\\''b'")

    def test_launch_require_vpn(self):
        # туннеля нет — приложение не запускается
        rc, out = self.run_launch("group=vpnonly\ntun=nosuchtun0\nrequire_vpn=1\n", "/usr/bin/x", "/usr/bin/x.real")
        self.assertEqual((rc, out), (1, ""))
        # туннель есть (lo всегда поднят) — запускается в ячейке
        rc, out = self.run_launch("group=vpnforce\ntun=lo\nrequire_vpn=1\n", "/usr/bin/x", "/usr/bin/x.real")
        self.assertEqual((rc, out), (0, "scope happsplitforce.slice class=vpnforce: /usr/bin/x.real"))
        # приложения нет в настройках — запускается как обычно
        rc, out = self.run_launch("", "/usr/bin/x", "/usr/bin/x.real", "a")
        self.assertEqual(out, "direct: /usr/bin/x.real a")

    def test_render_cgroup(self):
        cfg = h.validate({"mode": "direct", "apps": []})
        s = h.render(cfg, "wlan0", set())
        self.assertIn("set cg_vpnonly_4 {", s)
        self.assertIn("socket cgroupv2 level 4 @cg_vpndirect_4 meta mark set 0x100 accept", s)
        self.assertIn('socket cgroupv2 level 5 @cg_vpnautoks_5 counter name "ks_blocked" drop', s)

    def test_vpn_hosts(self):
        cfg = h.validate({"mode": "direct", "hosts": ["1.2.3.4"], "vpn_hosts": ["*.YouTube.com", "1.2.3.4", "5.6.7.0/24"]})
        self.assertEqual(cfg["vpn_hosts"], ["*.youtube.com", "5.6.7.0/24"])  # 1.2.3.4 уже «напрямую»
        s = h.render(cfg, "wlan0", {"1.2.3.4/32"}, {"5.6.7.0/24"})
        self.assertIn("elements = { 5.6.7.0/24 }", s)
        lines = [x.strip() for x in s.splitlines()]
        vpn = lines.index("ip daddr @vpn_hosts accept")
        self.assertLess(lines.index("ip daddr @dyn_hosts meta mark set 0x100 accept"), vpn)  # «напрямую» важнее
        self.assertLess(vpn, lines.index("socket cgroupv2 level 4 @cg_vpndirect_4 meta mark set 0x100 accept"))
        self.assertLess(vpn, lines.index("meta mark set 0x100"))  # и важнее режима «всё напрямую»

    def test_require_vpn_config(self):
        cfg = h.validate({"apps": [{"path": "/usr/bin/x", "route": "direct", "require_vpn": True}]})
        a = cfg["apps"][0]
        self.assertEqual((a["route"], a["killswitch"], a["require_vpn"]), ("vpn", True, True))

class AutoProfileTest(unittest.TestCase):
    """Автопрофили: служба (refresh от root) при смене сети включает профиль сети."""
    HOME = "gw:aa:bb:cc:00:11:22"

    def cfg(self):
        home = {"mode": "direct", "hosts": ["bank.ru"]}
        return h.validate({"mode": "vpn", "auto": {"rules": [{"net": self.HOME, "label": "Дом", "profile": "Дом",
                                                              "cfg": home}]}})

    def test_validate(self):
        cfg = self.cfg()
        self.assertEqual(cfg["auto"]["rules"][0]["cfg"]["hosts"], ["bank.ru"])
        self.assertEqual(cfg["auto"]["rules"][0]["cfg"]["tun"], "happ-xray")  # копия профиля проверена
        self.assertNotIn("auto", h.validate({}))
        with self.assertRaises(ValueError):
            h.validate({"auto": {"rules": [{"net": self.HOME, "profile": "x", "cfg": {"hosts": ["bad host"]}}]}})

    def test_refresh_switches_once(self):
        import tempfile
        from unittest import mock
        d = tempfile.mkdtemp()
        cfg_path = os.path.join(d, "config.json")
        h.save_json(cfg_path, self.cfg())
        net = {"key": self.HOME, "label": "Дом", "iface": "wlan0"}
        applied = []
        with mock.patch.object(h, "CFG", cfg_path), mock.patch.object(h, "STATE", d), \
                mock.patch.object(h, "AUTO_STATE", os.path.join(d, "auto.json")), \
                mock.patch.object(h, "need_root"), mock.patch.object(h, "current_network", return_value=net), \
                mock.patch.object(h, "apply", side_effect=lambda p: applied.append(h.load_json(p))):
            h.refresh()
            self.assertEqual(len(applied), 1)
            self.assertEqual((applied[0]["mode"], applied[0]["auto"]), ("direct", self.cfg()["auto"]))
            st = h.load_json(os.path.join(d, "auto.json"))
            self.assertEqual((st["net"], st["profile"], st["switched"]), (self.HOME, "Дом", True))
            # та же сеть: правки пользователя не перетираются (правила применяются как есть)
            with mock.patch.object(h, "nft_apply") as nft, mock.patch.object(h, "detect_wan", return_value=(None, None)), \
                    mock.patch.object(h, "sync_cgroups"), mock.patch.object(h, "routing_off"), \
                    mock.patch.object(h, "resolve_hosts", return_value=[]):
                h.refresh(offline=True)
            self.assertEqual(len(applied), 1)
            nft.assert_called_once()


if __name__ == "__main__":
    unittest.main()
