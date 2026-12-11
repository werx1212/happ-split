"""Манифесты пакетов из SHA256SUMS.txt релиза."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import make_manifests as m  # noqa: E402

A, B, C, D = "a" * 64, "b" * 64, "c" * 64, "d" * 64


class ManifestTest(unittest.TestCase):
    def make(self, names):
        dist, out = tempfile.mkdtemp(), tempfile.mkdtemp()
        with open(os.path.join(dist, "SHA256SUMS.txt"), "w") as f:
            f.writelines(f"{s}  {n}\n" for n, s in names.items())
        return m.main("1.4.0", dist, out, date="2026-12-10"), out

    def read(self, out, *p):
        with open(os.path.join(out, *p), encoding="utf-8") as f:
            return f.read()

    def test_all(self):
        made, out = self.make({"happsplit-linux-1.4.0.tar.gz": A, "HappSplit-1.4.0-macos-arm64.dmg": B,
                               "HappSplit-1.4.0-macos-amd64.dmg": C, "HappSplit-Full-win64.zip": D,
                               "HappSplit-Lite-win64.zip": A})
        self.assertEqual(made, ["aur", "homebrew", "werx1212.HappSplit", "werx1212.HappSplit.Lite"])
        pk = self.read(out, "aur", "PKGBUILD")
        self.assertIn("pkgver=1.4.0", pk)
        self.assertIn(f"sha256sums=('{A}')", pk)
        self.assertIn("post_install() { hs_post; }", self.read(out, "aur", "happsplit.install"))
        rb = self.read(out, "homebrew", "Casks", "happ-split.rb")
        self.assertIn(f'sha256 arm:   "{B}",\n         intel: "{C}"', rb)
        self.assertIn("macos-#{arch}.dmg", rb)
        self.assertNotIn("depends_on arch", rb)
        inst = self.read(out, "winget", "manifests", "w", "werx1212", "HappSplit", "1.4.0",
                         "werx1212.HappSplit.installer.yaml")
        self.assertIn("InstallerSha256: " + D.upper(), inst)
        self.assertIn("/releases/download/v1.4.0/HappSplit-Full-win64.zip", inst)
        self.assertIn("RelativeFilePath: HappSplit-Full\\HappSplit-Full.exe", inst)
        lite = self.read(out, "winget", "manifests", "w", "werx1212", "HappSplit", "Lite", "1.4.0",
                         "werx1212.HappSplit.Lite.locale.en-US.yaml")
        self.assertIn("PackageName: Happ Split Lite", lite)
        self.assertIn("Moniker: happsplit-lite", lite)
        import yaml  # все манифесты winget — правильный YAML (двоеточие в описании ломало его)
        for root, _, files in os.walk(os.path.join(out, "winget")):
            for f in files:
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    self.assertIsInstance(yaml.safe_load(fh), dict)

    def test_partial_and_bad_version(self):
        made, out = self.make({"HappSplit-1.4.0-macos-arm64.dmg": B})
        self.assertEqual(made, ["homebrew"])
        self.assertIn("depends_on arch: :arm64", self.read(out, "homebrew", "Casks", "happ-split.rb"))
        with self.assertRaises(SystemExit):
            m.main("0.0.0~dev5", tempfile.mkdtemp(), tempfile.mkdtemp())


if __name__ == "__main__":
    unittest.main()
