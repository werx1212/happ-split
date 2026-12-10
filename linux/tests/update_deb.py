"""Проверка на CI (root): обновление ставится через helper.py update — сначала .deb, затем архив
с install.sh. Ключ подписи тестовый: подменяем открытый ключ только в этом процессе."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "/usr/local/lib/happsplit")
sys.path.insert(0, os.path.join(HERE, "..", "..", "ui", "tests"))
import testsign  # noqa: E402
import selfupdate  # noqa: E402  (установленный пакетом)
from happsplit_ui import sigcheck  # noqa: E402

folder = sys.argv[1]
sigcheck.PUBLIC_KEY = testsign.KP[2]
files = {n: open(os.path.join(folder, n), "rb").read() for n in os.listdir(folder)}
testsign.write(folder, testsign.release(files))


def version():
    return subprocess.run(["dpkg-query", "-W", "-f=${Version}", "happsplit"], capture_output=True, text=True).stdout


for name in sorted(files, key=lambda n: not n.endswith(".deb")):  # сначала пакет, потом архив
    try:
        selfupdate.run(folder, name)
    except SystemExit as e:
        sys.exit(f"{name}: код {e.code}")
    print(name, "->", selfupdate.installed_version(), "dpkg:", version())
assert selfupdate.installed_version() == "9.9.10", selfupdate.installed_version()
assert version() == "9.9.9"
try:
    selfupdate.run(folder, "happsplit_9.9.9_all.deb")  # откат на старую версию
    sys.exit("старая версия поставилась")
except SystemExit as e:
    assert e.code == 2, e.code
print("обновление через helper.py update: ок")
