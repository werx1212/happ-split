#!/bin/bash
# Удаление Happ Split. Запуск: sudo ./uninstall.sh
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
systemctl disable --now happsplit.timer happsplit-boot.service 2>/dev/null
python3 -I /usr/local/lib/happsplit/helper.py off
for p in $(python3 -c 'import json;print(" ".join(json.load(open("/var/lib/happsplit/wrapped.json"))))' 2>/dev/null); do
    if grep -q "happsplit wrapper" "$p" 2>/dev/null; then
        rm -f "$p" && dpkg-divert --local --rename --remove "$p" && echo "Восстановлен: $p"
    fi
done
rm -rf /usr/local/lib/happsplit /etc/happsplit /var/lib/happsplit
rm -f /usr/share/applications/happsplit.desktop /usr/share/polkit-1/actions/org.happsplit.helper.policy \
      /etc/systemd/system/happsplit.{service,timer} /etc/systemd/system/happsplit-boot.service
systemctl daemon-reload
echo "Happ Split удалён. Группы vpndirect/vpnforce/vpnonly/vpnautoks оставлены."
