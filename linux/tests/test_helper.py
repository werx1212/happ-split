import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import helper as h  # noqa: E402


class HelperTest(unittest.TestCase):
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

    def test_launch_flatpak(self):
        """Под другой группой flatpak запускается без портала документов (иначе bwrap падает)."""
        import subprocess
        import tempfile
        src = open(os.path.join(os.path.dirname(__file__), "..", "launch")).read()
        src = src.replace('/usr/bin/python3 -I /usr/local/lib/happsplit/helper.py group-of "$orig"', "echo vpnforce")
        src = src.replace('exec sg "$grp" -c "$cmd"', 'echo "$cmd"; exit')
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as f:
            f.write(src)
        out = subprocess.run(["bash", f.name, "desktop:x", "/usr/bin/flatpak", "run", "org.x.App", "a'b"],
                             capture_output=True, text=True).stdout.strip()
        os.unlink(f.name)
        self.assertEqual(out, "exec '/usr/bin/flatpak' 'run' '--no-documents-portal' 'org.x.App' 'a'\\''b'")


if __name__ == "__main__":
    unittest.main()
