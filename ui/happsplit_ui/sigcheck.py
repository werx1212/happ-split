"""Проверка подлинности обновлений. Без Qt и сторонних библиотек: импортирует и root-хелпер.

Релиз содержит SHA256SUMS.txt и его подпись SHA256SUMS.txt.sig (Ed25519, base64). Подписывает CI
ключом из секрета репозитория; открытый ключ ниже. Файл обновления годится, только если подпись
верна и его SHA-256 указан в подписанном списке.
"""
import base64
import hashlib
import re

# открытый ключ подписи релизов (закрытый — в секрете UPDATE_SIGNING_KEY репозитория)
PUBLIC_KEY = base64.b64decode("K+wtKnmeXKPSFRowwHKNaQAcDaHCdfDIvkPGnnwxMFQ=")
SUMS = "SHA256SUMS.txt"
SIG = SUMS + ".sig"


# ---------- Ed25519 (проверка подписи по RFC 8032) ----------

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _I % _P
    if (x * x - x2) % _P:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _add(a, b):
    A = (a[1] - a[0]) * (b[1] - b[0]) % _P
    B = (a[1] + a[0]) * (b[1] + b[0]) % _P
    C = 2 * a[3] * b[3] * _D % _P
    D = 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _mul(s, pt):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _add(q, pt)
        pt = _add(pt, pt)
        s >>= 1
    return q


def _eq(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _point(raw):
    if len(raw) != 32:
        return None
    y = int.from_bytes(raw, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def ed25519_verify(pub, msg, sig):
    if len(pub) != 32 or len(sig) != 64:
        return False
    a, r = _point(pub), _point(sig[:32])
    if a is None or r is None:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(sig[:32] + pub + msg).digest(), "little") % _L
    return _eq(_mul(s, _G), _add(r, _mul(h, a)))


# ---------- список сумм ----------

def verified_sums(sums_bytes, sig_text, key=None):
    """Подписанный SHA256SUMS.txt -> {имя файла: sha256}. ValueError, если подпись не сходится."""
    try:
        sig = base64.b64decode(sig_text.strip(), validate=True)
    except (ValueError, TypeError):
        raise ValueError("подпись повреждена") from None
    if not ed25519_verify(key or PUBLIC_KEY, sums_bytes, sig):
        raise ValueError("подпись не совпадает: файлы не от автора Happ Split")
    out = {}
    for line in sums_bytes.decode("utf-8", "replace").splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]?(\S.*)", line.strip())
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_file(path, name, sums):
    """Файл совпадает с подписанным списком, иначе ValueError."""
    want = sums.get(name)
    if not want:
        raise ValueError(f"{name} нет в подписанном списке")
    if sha256_file(path) != want:
        raise ValueError(f"{name}: контрольная сумма не совпадает")


def release_version(sums):
    """Версия релиза по имени пакета в подписанном списке (happsplit_1.4.0_all.deb), иначе по любому файлу."""
    for name in sums:
        m = re.fullmatch(r"happsplit_(\d+\.\d+\.\d+)_all\.deb", name)
        if m:
            return m.group(1)
    for name in sums:
        m = re.search(r"(\d+\.\d+\.\d+)", name)
        if m:
            return m.group(1)
    return None


# ---------- версии ----------

def parse_version(v):
    """«v1.3.0», «1.3.0-5-gabc» (git describe: на 5 коммитов новее), «0.0.0~dev12» -> кортеж для сравнения."""
    v = (v or "").strip().lstrip("vV")
    m = re.match(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-(\d+)-g[0-9a-f]+)?", v)
    if not m:
        return (0, 0, 0, 0)
    return tuple(int(x or 0) for x in m.groups())


def newer(candidate, current):
    """Есть ли смысл обновляться: сборка «1.3.0-5-g…» уже содержит 1.3.0."""
    return parse_version(candidate)[:3] > parse_version(current)[:3]
