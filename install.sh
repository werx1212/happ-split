#!/bin/bash
# Установка Happ Split. Запуск: sudo ./install.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
cd "$(dirname "$0")"
for c in nft ip pkexec sg dpkg-divert python3; do
    command -v "$c" >/dev/null || { echo "Не найдено: $c"; exit 1; }
done
python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null \
    || { echo "Нужны python3-gi и gir1.2-gtk-3.0: sudo apt install python3-gi gir1.2-gtk-3.0"; exit 1; }
install -d -m 755 /usr/local/lib/happsplit /etc/happsplit /var/lib/happsplit
install -m 755 helper.py launch gui.py happsplit-helper /usr/local/lib/happsplit/
install -m 644 happsplit.desktop /usr/share/applications/
install -m 644 org.happsplit.helper.policy /usr/share/polkit-1/actions/
install -m 644 happsplit.service happsplit.timer happsplit-boot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable happsplit-boot.service
systemctl enable --now happsplit.timer
# применить сразу (с новыми правилами), если конфиг уже есть
[ -f /etc/happsplit/config.json ] && python3 -I /usr/local/lib/happsplit/helper.py refresh || true
# старое ручное правило kill switch больше не нужно — его заменяет happsplit
nft delete table inet appks 2>/dev/null && echo "Удалено старое правило appks." || true
echo "Готово. Откройте «Happ Split» в меню приложений."
