#!/bin/bash
# Установка Happ Split. Запуск: sudo ./install.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
cd "$(dirname "$0")"
for c in nft ip pkexec sg dpkg-divert python3; do
    command -v "$c" >/dev/null || { echo "Не найдено: $c"; exit 1; }
done
install -d -m 755 /usr/local/lib/happsplit /etc/happsplit /var/lib/happsplit
install -m 755 helper.py launch gui.py /usr/local/lib/happsplit/
install -m 644 happsplit.desktop /usr/share/applications/
install -m 644 happsplit.service happsplit.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now happsplit.timer
# старое ручное правило kill switch больше не нужно — его заменяет happsplit
nft delete table inet appks 2>/dev/null && echo "Удалено старое правило appks." || true
echo "Готово. Откройте «Happ Split» в меню приложений."
