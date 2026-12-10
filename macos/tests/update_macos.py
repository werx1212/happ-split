"""Проверка на настоящем Mac (CI, sudo без пароля): скрипт обновления ставит .app из собранного образа
и отказывается, если сумма образа не та. В программе тот же скрипт запускается через osascript."""
import glob
import hashlib
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "ui"))
from happsplit_mac import selfupdate as U  # noqa: E402

dmg = sorted(glob.glob(os.path.join(os.path.dirname(__file__), "..", "dist", "*.dmg")))[-1]
with open(dmg, "rb") as f:
    good = hashlib.sha256(f.read()).hexdigest()
dest = os.path.join(tempfile.mkdtemp(), U.APP_NAME)
os.makedirs(os.path.join(dest, "Contents"))  # «старая» версия


def run(sum_):
    return subprocess.run(["sudo", "/bin/bash", "-c", U.SCRIPT, "happsplit-update", dmg, sum_, dest],
                          capture_output=True, text=True)


r = run("0" * 64)
assert r.returncode == 3, r
assert not os.path.exists(os.path.join(dest, "Contents", "Info.plist")), "поставилось с чужой суммой"
r = run(good)
assert r.returncode == 0, r
assert os.path.isfile(os.path.join(dest, "Contents", "Info.plist")), "приложение не встало"
assert not os.path.exists(dest + ".old") and not os.path.exists(dest + ".new")
print("скрипт обновления macOS: ок", U.asset_name("9.9.9"))
