"""Подпись релиза для тестов (тестовым ключом, по RFC 8032). Нужна тестам ui/, linux/, windows/."""
import base64
import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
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


def write(folder, blobs):
    for name, data in blobs.items():
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
