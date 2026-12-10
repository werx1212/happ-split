"""Обновления: подпись Ed25519, проверка файлов, выбор версии, плашка в окне."""
import base64
import hashlib
import io
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HOME", tempfile.mkdtemp())
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from happsplit_ui import sigcheck, updater  # noqa: E402
from happsplit_ui import sigcheck as S  # noqa: E402


def keypair(seed):
    """Ключ для тестов (подпись по RFC 8032, через внутренности sigcheck)."""
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:], _enc(S._mul(a, S._G))


def _enc(pt):
    zi = pow(pt[2], S._P - 2, S._P)
    x, y = pt[0] * zi % S._P, pt[1] * zi % S._P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def sign(kp, msg):
    a, prefix, pub = kp
    r = int.from_bytes(hashlib.sha512(prefix + msg).digest(), "little") % S._L
    R = _enc(S._mul(r, S._G))
    h = int.from_bytes(hashlib.sha512(R + pub + msg).digest(), "little") % S._L
    return R + ((r + h * a) % S._L).to_bytes(32, "little")


KP = keypair(b"test")


def release(files, version="9.9.9", kp=KP, tamper=None):
    """Папка с файлами релиза и подписанным списком сумм."""
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    sig = base64.b64encode(sign(kp, sums)).decode()
    blobs = dict(files, **{S.SUMS: sums, S.SIG: sig.encode()})
    if tamper:
        blobs[tamper] = blobs[tamper] + b"x"
    return blobs


class SigTest(unittest.TestCase):
    def setUp(self):
        self.orig = S.PUBLIC_KEY
        S.PUBLIC_KEY = KP[2]

    def tearDown(self):
        S.PUBLIC_KEY = self.orig

    def test_rfc8032_vector(self):
        pub = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39"
                            "701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertTrue(S.ed25519_verify(pub, b"", sig))
        self.assertFalse(S.ed25519_verify(pub, b"x", sig))

    def test_sums(self):
        b = release({"happsplit_9.9.9_all.deb": b"deb"})
        sums = S.verified_sums(b[S.SUMS], b[S.SIG].decode())
        self.assertIn("happsplit_9.9.9_all.deb", sums)
        self.assertEqual(S.release_version(sums), "9.9.9")
        with self.assertRaises(ValueError):
            S.verified_sums(b[S.SUMS] + b"\n", b[S.SIG].decode())
        other = release({"a": b"1"}, kp=keypair(b"other"))
        with self.assertRaises(ValueError):
            S.verified_sums(other[S.SUMS], other[S.SIG].decode())

    def test_versions(self):
        self.assertTrue(S.newer("1.4.0", "1.3.0"))
        self.assertTrue(S.newer("v1.3.1", "1.3.0-5-gabc1234"))
        self.assertFalse(S.newer("1.3.0", "1.3.0-5-gabc1234"))
        self.assertFalse(S.newer("1.3.0", "1.10.0"))
        self.assertTrue(S.newer("1.3.0", "0.0.0~dev7"))

    def test_real_key_loads(self):
        self.assertIsNotNone(S._point(self.orig))


class FakeResp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.orig = (S.PUBLIC_KEY, updater._get)
        S.PUBLIC_KEY = KP[2]

    def tearDown(self):
        S.PUBLIC_KEY, updater._get = self.orig

    def serve(self, blobs):
        updater._get = lambda url, timeout=20: FakeResp(blobs[url.rsplit("/", 1)[1]])
        return {"version": "9.9.9", "asset": "HappSplit-Lite.exe",
                "assets": {n: "https://x/" + n for n in blobs}}

    def test_ok(self):
        rel = self.serve(release({"HappSplit-Lite.exe": b"MZ new", "happsplit_9.9.9_all.deb": b"d"}))
        folder, path = updater.download(rel)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"MZ new")
        self.assertTrue(os.path.isfile(os.path.join(folder, S.SIG)))

    def test_tampered_file(self):
        rel = self.serve(release({"HappSplit-Lite.exe": b"MZ new", "happsplit_9.9.9_all.deb": b"d"}, tamper="HappSplit-Lite.exe"))
        with self.assertRaises(ValueError):
            updater.download(rel)

    def test_unsigned(self):
        blobs = release({"HappSplit-Lite.exe": b"MZ", "happsplit_9.9.9_all.deb": b"d"})
        del blobs[S.SIG]
        with self.assertRaises(ValueError):
            updater.download(self.serve(blobs))

    def test_old_release_replayed(self):
        """Подписанный список от 1.0.0 под видом 9.9.9 не принимается."""
        rel = self.serve(release({"HappSplit-Lite.exe": b"MZ", "happsplit_1.0.0_all.deb": b"x"}))
        with self.assertRaises(ValueError):
            updater.download(rel)


if __name__ == "__main__":
    unittest.main()


class BannerTest(unittest.TestCase):
    def test_banner_and_settings(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from happsplit_ui import update_ui, window
        sys.path.insert(0, os.path.dirname(__file__))
        from test_window import Fake
        store = {"onboarded": True, "lang": "ru"}
        window.Prefs.get = lambda self, k, d=None: store.get(k, d)
        window.Prefs.set = lambda self, k, v: store.__setitem__(k, v)
        window.i18n.set_lang("ru")
        be = Fake()
        be.can_update = True
        w = window.MainWindow(be)
        self.assertTrue(w.upd_card.isHidden())
        w.upd.release = {"version": "9.9.9", "asset": "x", "url": "https://x"}
        w.upd.changed.emit()
        self.assertFalse(w.upd_card.isHidden())
        self.assertIn("9.9.9", w.upd_text.text())
        s = window.Settings(w)
        self.assertIn("9.9.9", s.upd_state.text())
        s.upd_auto.setChecked(True)
        self.assertTrue(store["auto_update"])
        w.close()
        update_ui._CTRL = None
