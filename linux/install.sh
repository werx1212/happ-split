#!/bin/bash
# Установка Happ Split. Запуск: sudo ./install.sh
set -e
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
cd "$(dirname "$0")"
for c in nft ip pkexec sg python3; do
    command -v "$c" >/dev/null || { echo "Не найдено: $c"; exit 1; }
done
python3 -c 'import gi; gi.require_version("Gtk", "3.0"); gi.require_version("Notify", "0.7"); from gi.repository import Gtk, Notify' 2>/dev/null \
    || { echo "Нужны: sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-notify-0.7 (Fedora: python3-gobject gtk3 libnotify)"; exit 1; }
python3 -c 'from PySide6.QtWidgets import QApplication; from PySide6.QtNetwork import QLocalServer' 2>/dev/null \
    || echo "Для нового окна и трея поставьте: sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork (без них откроется прежнее окно)"
python3 -c 'import gi; gi.require_version("AyatanaAppIndicator3", "0.1")' 2>/dev/null \
    || echo "Совет: для значка в трее GNOME/KDE поставьте gir1.2-ayatanaappindicator3-0.1"
install -d -m 755 /usr/local/lib/happsplit /etc/happsplit /var/lib/happsplit
install -m 755 helper.py launch gui.py tray.py tray_gtk.py notice.py happsplitd.py happsplit-helper happsplit-helper-keep /usr/local/lib/happsplit/
install -m 644 common.py qt_backend.py gui_gtk.py selfupdate.py /usr/local/lib/happsplit/
install -d -m 755 /usr/local/lib/happsplit/happsplit_ui
install -m 644 ../ui/happsplit_ui/*.py /usr/local/lib/happsplit/happsplit_ui/
# версия: в архиве релиза уже вписана; при установке из git-папки берём git describe (v1.3.0-5-gabc)
if grep -q 'VERSION = "0.0.0"' ../ui/happsplit_ui/version.py && command -v git >/dev/null; then
    V=$(git -c safe.directory='*' -C .. describe --tags 2>/dev/null | sed 's/^v//')
    [ -n "$V" ] && printf 'VERSION = "%s"\n' "$V" > /usr/local/lib/happsplit/happsplit_ui/version.py
fi
install -m 644 happsplit.desktop /usr/share/applications/
for s in 16 24 32 48 64 128 256; do
    install -D -m 644 "icons/happsplit-$s.png" "/usr/share/icons/hicolor/${s}x${s}/apps/happsplit.png"
done
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
install -m 644 org.happsplit.helper.policy /usr/share/polkit-1/actions/
install -m 644 happsplit-tray.desktop /etc/xdg/autostart/
# ячейки systemd для программ с особым маршрутом (по ним правила узнают трафик программы)
install -d -m 755 /etc/systemd/user
install -m 644 happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice /etc/systemd/user/
systemctl --global enable happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1 || true
for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
    systemctl --user -M "$u@" daemon-reload >/dev/null 2>&1 || true
    systemctl --user -M "$u@" start happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1 || true
done
install -m 644 happsplit.service happsplit.timer happsplit-boot.service happsplitd.service /etc/systemd/system/
if [ -d /etc/NetworkManager/dispatcher.d ]; then
    install -m 755 90-happsplit /etc/NetworkManager/dispatcher.d/
fi
systemctl daemon-reload
systemctl enable happsplit-boot.service
systemctl enable --now happsplit.timer
systemctl enable happsplitd.service
systemctl restart happsplitd.service
# применить сразу (с новыми правилами), если конфиг уже есть
[ -f /etc/happsplit/config.json ] && python3 -I /usr/local/lib/happsplit/helper.py refresh || true
# старое ручное правило kill switch больше не нужно — его заменяет happsplit
nft delete table inet appks 2>/dev/null && echo "Удалено старое правило appks." || true
echo "Готово. Откройте «Happ Split» в меню приложений. Значок в трее появится после повторного входа"
echo "(или запустите сейчас: python3 /usr/local/lib/happsplit/tray.py &)."
