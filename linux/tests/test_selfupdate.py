"""Установка обновления от root: что проверяется до запуска install.sh / apt."""
import io
import os
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "ui", "tests"))
import selfupdate as U  # noqa: E402
import testsign  # noqa: E402
from happsplit_ui import sigcheck as S  # noqa: E402


def tgz(members):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.orig = (S.PUBLIC_KEY, U.installed_version)
        S.PUBLIC_KEY = testsign.KP[2]
        U.installed_version = lambda: "1.3.0-4-gabcdef0"
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        S.PUBLIC_KEY, U.installed_version = self.orig

    def put(self, files, **kw):
        testsign.write(self.dir, testsign.release(files, **kw))

    def test_ok(self):
        self.put({"happsplit-linux-1.4.0.tar.gz": tgz({"happsplit-linux-1.4.0/linux/install.sh": b"exit 0\n"})})
        work, path, ver = U.verify(self.dir, "happsplit-linux-1.4.0.tar.gz")
        self.assertEqual(ver, "1.4.0")
        self.assertTrue(path.startswith(work))

    def test_rejects(self):
        self.put({"happsplit_1.4.0_all.deb": b"deb", "happsplit_1.3.0_all.deb": b"old"})
        U.verify(self.dir, "happsplit_1.4.0_all.deb")
        for name in ("happsplit_1.3.0_all.deb", "../x.deb", "evil.sh"):
            with self.assertRaises(ValueError):
                U.verify(self.dir, name)  # старая версия, чужое имя
        with open(os.path.join(self.dir, "happsplit_1.4.0_all.deb"), "ab") as f:
            f.write(b"x")
        with self.assertRaises(ValueError):
            U.verify(self.dir, "happsplit_1.4.0_all.deb")  # подменённый файл
        self.put({"happsplit_1.5.0_all.deb": b"deb"}, kp=testsign.keypair(b"other"))
        with self.assertRaises(ValueError):
            U.verify(self.dir, "happsplit_1.5.0_all.deb")  # чужой ключ

    def test_symlink_refused(self):
        self.put({"happsplit_1.4.0_all.deb": b"deb"})
        p = os.path.join(self.dir, "happsplit_1.4.0_all.deb")
        os.rename(p, p + ".real")
        os.symlink(p + ".real", p)
        with self.assertRaises(ValueError):
            U.verify(self.dir, "happsplit_1.4.0_all.deb")

    def test_safe_extract(self):
        for bad in ({"../evil": b"x"}, {"/etc/evil": b"x"}, {"a/../../evil": b"x"}):
            p = os.path.join(self.dir, "a.tgz")
            with open(p, "wb") as f:
                f.write(tgz(bad))
            with self.assertRaises(ValueError):
                U._safe_extract(p, tempfile.mkdtemp())

    def test_version_stamp(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "happsplit_ui"))
        with open(os.path.join(d, "happsplit_ui", "version.py"), "w") as f:
            f.write('VERSION = "1.3.0-4-gabc"\n')
        lib, U.LIB = U.LIB, d
        try:
            self.assertEqual(self.orig[1](), "1.3.0-4-gabc")
        finally:
            U.LIB = lib


if __name__ == "__main__":
    unittest.main()
