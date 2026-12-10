"""Замена собственного .exe: подпись проверяется, старый файл уходит в .old, при сбое всё возвращается."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "ui", "tests"))
import testsign  # noqa: E402
from happsplit_ui import sigcheck as S  # noqa: E402
from happsplit_win import selfupdate as U  # noqa: E402


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.orig = S.PUBLIC_KEY
        S.PUBLIC_KEY = testsign.KP[2]
        self.dir = tempfile.mkdtemp()
        self.exe = os.path.join(tempfile.mkdtemp(), "HappSplit-Lite.exe")
        with open(self.exe, "wb") as f:
            f.write(b"MZ old")

    def tearDown(self):
        S.PUBLIC_KEY = self.orig

    def run_install(self, blobs):
        testsign.write(self.dir, blobs)
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", self.exe), \
                mock.patch.object(U.subprocess, "run") as run:
            U.install(self.dir, os.path.join(self.dir, "HappSplit-Lite.exe"))
        return run

    def test_replace(self):
        run = self.run_install(testsign.release({"HappSplit-Lite.exe": b"MZ new", "happsplit_9.9.9_all.deb": b"d"}))
        with open(self.exe, "rb") as f:
            self.assertEqual(f.read(), b"MZ new")
        with open(self.exe + ".old", "rb") as f:
            self.assertEqual(f.read(), b"MZ old")
        self.assertEqual(run.call_count, 2)  # служба перезапущена
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", self.exe):
            U.cleanup_old()
        self.assertFalse(os.path.exists(self.exe + ".old"))

    def test_tampered(self):
        with self.assertRaises(ValueError):
            self.run_install(testsign.release({"HappSplit-Lite.exe": b"MZ new"}, tamper="HappSplit-Lite.exe"))
        with open(self.exe, "rb") as f:
            self.assertEqual(f.read(), b"MZ old")

    def test_not_frozen(self):
        testsign.write(self.dir, testsign.release({"HappSplit-Lite.exe": b"MZ"}))
        with self.assertRaises(RuntimeError):
            U.install(self.dir, os.path.join(self.dir, "HappSplit-Lite.exe"))


if __name__ == "__main__":
    unittest.main()
