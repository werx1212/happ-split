"""Установка обновления от root (helper.py update <папка> <файл>).

Папку готовит окно от имени пользователя, поэтому здесь ничему из неё не верим: файлы копируются
в свою папку root, подпись SHA256SUMS.txt и сумма файла проверяются заново, версия должна быть
новее установленной (старый подписанный релиз подсунуть нельзя).
"""
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, "..", "ui")):
    if os.path.isdir(os.path.join(p, "happsplit_ui")) and p not in sys.path:
        sys.path.insert(0, p)

from happsplit_ui import sigcheck  # noqa: E402

LIB = "/usr/local/lib/happsplit"
MAX_SIZE = 64 << 20
NAME_RE = re.compile(r"happsplit_(\d+\.\d+\.\d+)_all\.deb|happsplit-linux-(\d+\.\d+\.\d+)\.tar\.gz")


def installed_version():
    try:
        with open(os.path.join(LIB, "happsplit_ui", "version.py"), encoding="utf-8") as f:
            m = re.search(r'VERSION\s*=\s*"([^"]+)"', f.read())
        return m.group(1) if m else "0.0.0"
    except OSError:
        return "0.0.0"


def _copy_in(src_dir, name, dst_dir):
    src = os.path.join(src_dir, name)
    st = os.lstat(src)
    if not os.path.isfile(src) or os.path.islink(src) or st.st_size > MAX_SIZE:
        raise ValueError(f"{name}: не обычный файл или слишком большой")
    dst = os.path.join(dst_dir, name)
    with open(src, "rb") as a, open(dst, "wb") as b:
        shutil.copyfileobj(a, b)
    return dst


def _safe_extract(tgz, dst):
    with tarfile.open(tgz, "r:gz") as tar:
        for m in tar.getmembers():
            parts = m.name.split("/")
            if m.name.startswith("/") or ".." in parts or not (m.isfile() or m.isdir()):
                raise ValueError(f"подозрительный путь в архиве: {m.name}")
        tar.extractall(dst)  # noqa: S202 — пути проверены выше, ссылок нет


def verify(folder, name):
    """-> (рабочая папка root, путь к файлу, версия). ValueError при любой несостыковке."""
    m = NAME_RE.fullmatch(name)
    if not m:
        raise ValueError(f"неожиданное имя файла: {name}")
    version = m.group(1) or m.group(2)
    work = tempfile.mkdtemp(prefix="happsplit-update-")
    os.chmod(work, 0o700)
    try:
        sums_p = _copy_in(folder, sigcheck.SUMS, work)
        sig_p = _copy_in(folder, sigcheck.SIG, work)
        path = _copy_in(folder, name, work)
        with open(sums_p, "rb") as f:
            sums_b = f.read()
        with open(sig_p, encoding="ascii", errors="replace") as f:
            sums = sigcheck.verified_sums(sums_b, f.read())
        sigcheck.check_file(path, name, sums)
        if not sigcheck.newer(version, installed_version()):
            raise ValueError(f"версия {version} не новее установленной {installed_version()}")
        return work, path, version
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def install(path, work):
    if path.endswith(".deb"):
        apt = shutil.which("apt-get")
        cmd = [apt, "install", "-y", "--no-install-recommends", path] if apt else ["dpkg", "-i", path]
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    else:
        src = os.path.join(work, "src")
        os.mkdir(src)
        _safe_extract(path, src)
        tops = os.listdir(src)
        if len(tops) != 1 or not os.path.isfile(os.path.join(src, tops[0], "linux", "install.sh")):
            raise ValueError("в архиве нет linux/install.sh")
        r = subprocess.run(["bash", os.path.join(src, tops[0], "linux", "install.sh")],
                           capture_output=True, text=True)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        raise RuntimeError("установка не удалась: " + " ".join(tail))


def run(folder, name):
    if os.geteuid() != 0:
        print("Ошибка: нужны права root", file=sys.stderr)
        sys.exit(1)
    if os.path.exists(os.path.join(LIB, "packaged")):
        print("Ошибка: Happ Split установлен пакетом дистрибутива — обновите его через менеджер пакетов",
              file=sys.stderr)
        sys.exit(2)
    try:
        work, path, version = verify(folder, name)
    except (ValueError, OSError) as e:
        print(f"Ошибка: обновление отклонено: {e}", file=sys.stderr)
        sys.exit(2)
    try:
        install(path, work)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"Обновлено до {version}.")
