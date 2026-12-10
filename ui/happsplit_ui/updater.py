"""Автообновление: узнать о новом релизе на GitHub, скачать и проверить подпись. Без Qt.

Установку делает платформа (Backend.install_update): на Linux — root-хелпер, который проверяет
подпись ещё раз сам, на Windows — окно (оно уже от администратора), на macOS — замена .app.
"""
import json
import os
import shutil
import ssl
import tempfile
import time
import urllib.request

from . import sigcheck
from .version import VERSION

REPO = "werx1212/happ-split"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
CHECK_EVERY = 6 * 3600
UA = "HappSplit-Updater"


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())


def latest():
    """-> {version, tag, notes, url, assets: {имя: ссылка}} последнего релиза."""
    with _get(API) as r:
        d = json.load(r)
    return {
        "tag": d.get("tag_name", ""),
        "version": d.get("tag_name", "").lstrip("v"),
        "notes": d.get("body") or "",
        "url": d.get("html_url") or PAGE,
        "assets": {a["name"]: a["browser_download_url"] for a in d.get("assets", [])},
    }


def check(backend, current=VERSION):
    """-> сведения о релизе с полем asset (что качать этой сборке) или None, если обновлять нечего."""
    # запуск из исходников без версии (0.0.0) не беспокоим
    if sigcheck.parse_version(current)[:3] == (0, 0, 0) and "dev" not in current:
        return None
    if not getattr(backend, "can_update", False):
        return None
    rel = latest()
    if not sigcheck.newer(rel["version"], current):
        return None
    rel["asset"] = backend.update_asset(rel["version"], list(rel["assets"]))
    return rel


def download(rel, progress=None):
    """Скачать файл обновления, SHA256SUMS.txt и подпись во временную папку и проверить.
    -> (папка, путь к файлу). ValueError, если подпись или сумма не сходятся."""
    name = rel.get("asset")
    if not name:
        raise ValueError("для этой сборки в релизе нет файла")
    for need in (sigcheck.SUMS, sigcheck.SIG):
        if need not in rel["assets"]:
            raise ValueError("релиз не подписан (нет SHA256SUMS.txt.sig)")
    d = tempfile.mkdtemp(prefix="happsplit-update-")
    try:
        with _get(rel["assets"][sigcheck.SUMS]) as r:
            sums_b = r.read(1 << 20)
        with _get(rel["assets"][sigcheck.SIG]) as r:
            sig = r.read(4096).decode("ascii", "replace")
        sums = sigcheck.verified_sums(sums_b, sig)
        if sigcheck.release_version(sums) != rel["version"]:
            raise ValueError("подписанный список от другой версии")
        with open(os.path.join(d, sigcheck.SUMS), "wb") as f:
            f.write(sums_b)
        with open(os.path.join(d, sigcheck.SIG), "w") as f:
            f.write(sig)
        path = os.path.join(d, name)
        with _get(rel["assets"][name], timeout=60) as r, open(path, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total)
        sigcheck.check_file(path, name, sums)
        return d, path
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise


def due(prefs):
    """Пора ли проверять (раз в CHECK_EVERY), с учётом выключателя в настройках."""
    if not prefs.get("check_updates", True):
        return False
    return time.time() - float(prefs.get("update_checked", 0) or 0) >= CHECK_EVERY
