#!/bin/bash
# Ставит root-хелпер Happ Split. Запускается от root (окно вызывает его через osascript
# «with administrator privileges», из терминала: sudo ./install-helper.sh <папка с файлами>).
# В папке должны лежать: org.happsplit.helper, sing-box, org.happsplit.helper.plist.
set -euo pipefail
SRC="${1:-$(cd "$(dirname "$0")" && pwd)}"
LABEL=org.happsplit.helper
HELPER=/Library/PrivilegedHelperTools/$LABEL
DATA="/Library/Application Support/HappSplit"
PLIST=/Library/LaunchDaemons/$LABEL.plist

[ "$(id -u)" = 0 ] || { echo "нужен root: sudo $0" >&2; exit 1; }
for f in "$LABEL" sing-box "$LABEL.plist"; do
    [ -f "$SRC/$f" ] || { echo "нет файла $SRC/$f" >&2; exit 1; }
done

# старая служба — остановить (sing-box уберёт маршруты)
launchctl bootout system/$LABEL 2>/dev/null || true

install -d -m 755 -o root -g wheel /Library/PrivilegedHelperTools "$DATA" "$DATA/bin" /Library/Logs/HappSplit
install -m 755 -o root -g wheel "$SRC/$LABEL" "$HELPER"
install -m 755 -o root -g wheel "$SRC/sing-box" "$DATA/bin/sing-box"
install -m 644 -o root -g wheel "$SRC/$LABEL.plist" "$PLIST"
# скопированные из скачанного .app файлы несут карантин — у служб его быть не должно
xattr -c "$HELPER" "$DATA/bin/sing-box" "$PLIST" 2>/dev/null || true
# без подписи Apple: подпись «ad-hoc», иначе Apple Silicon не запустит бинарник
codesign --force -s - "$HELPER" 2>/dev/null || true
codesign --force -s - "$DATA/bin/sing-box" 2>/dev/null || true

launchctl bootstrap system "$PLIST"
launchctl enable system/$LABEL 2>/dev/null || true
for _ in $(seq 1 20); do
    [ -S /var/run/happsplit.sock ] && { echo "Хелпер Happ Split установлен."; exit 0; }
    sleep 0.5
done
echo "Хелпер установлен, но не ответил. Журнал: /Library/Logs/HappSplit/helper.log" >&2
exit 1
