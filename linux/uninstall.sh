#!/bin/bash
# Удаление Happ Split. Запуск: sudo ./uninstall.sh
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
systemctl disable --now happsplit.timer happsplit-boot.service happsplitd.service 2>/dev/null
pkill -f /usr/local/lib/happsplit/tray.py 2>/dev/null
python3 -I /usr/local/lib/happsplit/helper.py off
for p in $(python3 -c 'import json;print(" ".join(json.load(open("/var/lib/happsplit/wrapped.json"))))' 2>/dev/null); do
    if grep -q "happsplit wrapper" "$p" 2>/dev/null; then
        rm -f "$p" && dpkg-divert --local --rename --remove "$p" && echo "Восстановлен: $p"
    fi
done
# ярлыки Flatpak/AppImage, изменённые Happ Split, возвращаем как были (у всех пользователей)
for f in /home/*/.local/share/applications/*.desktop /root/.local/share/applications/*.desktop; do
    grep -q '^X-Happsplit=' "$f" 2>/dev/null || continue
    if grep -q '^X-Happsplit=copy' "$f"; then rm -f "$f"
    else sed -i -e '/^X-Happsplit=/d' -e '/^Exec=/d' -e 's/^X-Happsplit-Exec=/Exec=/' "$f"; fi
    echo "Ярлык восстановлен: $f"
done
rm -f /usr/share/icons/hicolor/*/apps/happsplit.png
systemctl --global disable happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1
rm -f /etc/systemd/user/happsplit{direct,force,only,autoks}.slice
rm -rf /usr/local/lib/happsplit /etc/happsplit /var/lib/happsplit
rm -f /usr/share/applications/happsplit.desktop /usr/share/polkit-1/actions/org.happsplit.helper.policy \
      /etc/systemd/system/happsplit.{service,timer} /etc/systemd/system/happsplit-boot.service \
      /etc/systemd/system/happsplitd.service /etc/xdg/autostart/happsplit-tray.desktop \
      /etc/NetworkManager/dispatcher.d/90-happsplit
systemctl daemon-reload
echo "Happ Split удалён. Группы vpndirect/vpnforce/vpnonly/vpnautoks оставлены."
