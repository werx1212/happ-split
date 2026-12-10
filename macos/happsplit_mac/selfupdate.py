"""Обновление «Happ Split.app» без подписи Apple.

Образ .dmg скачивает сама программа (не браузер), поэтому на нём нет карантина и Gatekeeper не
ругается. Подлинность проверяется своей подписью (sigcheck). Заменить приложение в «Программах» и
переставить root-хелпер может только администратор, поэтому всё делает один короткий скрипт от
root (macOS один раз спросит пароль). Скрипт сверяет SHA-256 образа ещё раз, уже скопировав его
в свою папку, чтобы файл нельзя было подменить между проверкой и установкой.
"""
import os
import platform
import subprocess
import sys

from happsplit_ui import sigcheck

APP_NAME = "Happ Split.app"

# $1 — образ, $2 — его SHA-256, $3 — куда ставить .app
SCRIPT = r'''
set -euo pipefail
DMG="$1"; SUM="$2"; DEST="$3"
WORK=$(mktemp -d /private/tmp/happsplit-update.XXXXXX)
MNT="$WORK/mnt"
trap 'hdiutil detach -quiet "$MNT" 2>/dev/null || true; rm -rf "$WORK"' EXIT
cp "$DMG" "$WORK/u.dmg"
[ "$(shasum -a 256 "$WORK/u.dmg" | awk '{print $1}')" = "$SUM" ] || { echo "сумма образа не совпала" >&2; exit 3; }
mkdir "$MNT"
hdiutil attach -quiet -nobrowse -readonly -noautoopen -mountpoint "$MNT" "$WORK/u.dmg"
[ -d "$MNT/Happ Split.app" ] || { echo "в образе нет Happ Split.app" >&2; exit 4; }
ditto "$MNT/Happ Split.app" "$DEST.new"
xattr -dr com.apple.quarantine "$DEST.new" 2>/dev/null || true
rm -rf "$DEST.old"
[ -d "$DEST" ] && mv "$DEST" "$DEST.old"
mv "$DEST.new" "$DEST"
rm -rf "$DEST.old"
RES="$DEST/Contents/Resources"
[ -d "$DEST/Contents/Frameworks" ] && [ -f "$DEST/Contents/Frameworks/install-helper.sh" ] && RES="$DEST/Contents/Frameworks"
if [ -f /Library/PrivilegedHelperTools/org.happsplit.helper ] && [ -f "$RES/install-helper.sh" ]; then
    /bin/bash "$RES/install-helper.sh" "$RES"
fi
'''


def arch():
    return "arm64" if platform.machine() == "arm64" else "amd64"


def asset_name(version):
    return f"HappSplit-{version}-macos-{arch()}.dmg"


def current_bundle():
    """Папка .app, из которой запущена программа (или /Applications/Happ Split.app)."""
    if getattr(sys, "frozen", False):
        parts = os.path.realpath(sys.executable).split("/")
        for i, p in enumerate(parts):
            if p.endswith(".app"):
                return "/".join(parts[:i + 1])
    return "/Applications/" + APP_NAME


def install(folder, path):
    with open(os.path.join(folder, sigcheck.SUMS), "rb") as f:
        sums_b = f.read()
    with open(os.path.join(folder, sigcheck.SIG), encoding="ascii", errors="replace") as f:
        sums = sigcheck.verified_sums(sums_b, f.read())
    name = os.path.basename(path)
    sigcheck.check_file(path, name, sums)
    dest = current_bundle()
    if "/AppTranslocation/" in dest or dest.startswith("/Volumes/"):
        dest = "/Applications/" + APP_NAME  # запущено прямо из образа или «на карантине» — ставим в Программы
    osa = ['on run argv',
           'do shell script "/bin/bash -c " & quoted form of (item 1 of argv) & " happsplit-update " & '
           'quoted form of (item 2 of argv) & " " & quoted form of (item 3 of argv) & " " & '
           'quoted form of (item 4 of argv) with prompt "Happ Split устанавливает обновление." '
           'with administrator privileges',
           'end run']
    cmd = ["osascript"]
    for line in osa:
        cmd += ["-e", line]
    r = subprocess.run(cmd + [SCRIPT, path, sums[name], dest], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if "-128" in err:
            raise OSError("установка отменена")
        raise OSError(err or "установка не удалась")
    return dest


def restart(bundle):
    # open -n: новый экземпляр, даже пока этот ещё закрывается
    subprocess.Popen(["/usr/bin/open", "-n", bundle], start_new_session=True)
