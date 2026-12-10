#!/bin/bash
# Удаляет Happ Split с Mac: службу, sing-box, настройки, само приложение.
#   sudo ./uninstall.sh          всё, кроме ваших настроек окна (~/Library/Application Support/HappSplit)
#   sudo ./uninstall.sh --all    и их тоже
set -uo pipefail
LABEL=org.happsplit.helper
if [ "$(id -u)" != 0 ]; then
    echo "Нужен пароль администратора."
    exec sudo "$0" "$@"
fi

# служба при остановке гасит sing-box, а он убирает utun и маршруты
launchctl bootout system/$LABEL 2>/dev/null
sleep 1
pkill -f "/Library/Application Support/HappSplit/bin/sing-box" 2>/dev/null

rm -f /Library/LaunchDaemons/$LABEL.plist /Library/PrivilegedHelperTools/$LABEL /var/run/happsplit.sock
rm -rf "/Library/Application Support/HappSplit" /Library/Logs/HappSplit
rm -rf "/Applications/Happ Split.app"

if [ "${1:-}" = "--all" ] && [ -n "${SUDO_USER:-}" ]; then
    HOME_DIR=$(dscl . -read "/Users/$SUDO_USER" NFSHomeDirectory | awk '{print $2}')
    rm -rf "$HOME_DIR/Library/Application Support/HappSplit" "$HOME_DIR/.config/happsplit"
fi
echo "Happ Split удалён."
