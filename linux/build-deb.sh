#!/bin/bash
# Сборка пакета .deb. Запуск: ./build-deb.sh [версия]   (root не нужен)
set -e
cd "$(dirname "$0")"
VER="${1:-1.0.0}"; VER="${VER#v}"
OUT="${OUT:-$PWD/dist}"
ROOT="$(mktemp -d)/happsplit_${VER}_all"
L="$ROOT/usr/local/lib/happsplit"
install -d "$L" "$ROOT/DEBIAN" "$ROOT/usr/lib/systemd/system" "$ROOT/usr/share/applications" \
    "$ROOT/usr/share/polkit-1/actions" "$ROOT/etc/xdg/autostart" "$ROOT/etc/NetworkManager/dispatcher.d" \
    "$ROOT/usr/share/doc/happsplit"
install -m 755 helper.py launch gui.py tray.py tray_gtk.py notice.py happsplitd.py happsplit-helper happsplit-helper-keep "$L/"
install -m 644 common.py qt_backend.py gui_gtk.py selfupdate.py "$L/"
install -d "$L/happsplit_ui"
install -m 644 ../ui/happsplit_ui/*.py "$L/happsplit_ui/"
printf 'VERSION = "%s"\n' "$VER" > "$L/happsplit_ui/version.py"
install -m 644 happsplit.service happsplit.timer happsplit-boot.service happsplitd.service "$ROOT/usr/lib/systemd/system/"
install -d "$ROOT/usr/lib/systemd/user"
install -m 644 happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice "$ROOT/usr/lib/systemd/user/"
install -m 644 happsplit.desktop "$ROOT/usr/share/applications/"
for s in 16 24 32 48 64 128 256; do
    install -D -m 644 "icons/happsplit-$s.png" "$ROOT/usr/share/icons/hicolor/${s}x${s}/apps/happsplit.png"
done
install -m 644 org.happsplit.helper.policy "$ROOT/usr/share/polkit-1/actions/"
install -m 644 happsplit-tray.desktop "$ROOT/etc/xdg/autostart/"
install -m 755 90-happsplit "$ROOT/etc/NetworkManager/dispatcher.d/"
install -m 644 README.md "$ROOT/usr/share/doc/happsplit/"
install -m 644 ../LICENSE "$ROOT/usr/share/doc/happsplit/copyright"

cat > "$ROOT/DEBIAN/control" <<CTRL
Package: happsplit
Version: $VER
Architecture: all
Maintainer: werx1212 <61749374+werx1212@users.noreply.github.com>
Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-notify-0.7, nftables, iproute2, pkexec | policykit-1
Recommends: python3-pyside6.qtwidgets, python3-pyside6.qtnetwork, gir1.2-ayatanaappindicator3-0.1, network-manager
Section: net
Priority: optional
Homepage: https://github.com/werx1212/happ-split
Description: Раздельное туннелирование поверх VPN-клиента Happ
 Маршрут по приложениям (через VPN / напрямую), kill switch, хосты и поддомены
 напрямую, DNS через VPN, значок в трее. Работает рядом с TUN-режимом Happ.
CTRL

cat > "$ROOT/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if [ "$1" = configure ]; then
    install -d -m 755 /etc/happsplit /var/lib/happsplit
    systemctl daemon-reload || true
    systemctl enable happsplit-boot.service happsplitd.service happsplit.timer >/dev/null 2>&1 || true
    systemctl restart happsplitd.service happsplit.timer >/dev/null 2>&1 || true
    if [ -f /etc/happsplit/config.json ]; then
        python3 -I /usr/local/lib/happsplit/helper.py refresh || true
    fi
    nft delete table inet appks 2>/dev/null || true
    systemctl --global enable happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1 || true
    for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
        systemctl --user -M "$u@" daemon-reload >/dev/null 2>&1 || true
        systemctl --user -M "$u@" start happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1 || true
    done
fi
SH

cat > "$ROOT/DEBIAN/prerm" <<'SH'
#!/bin/sh
# При удалении снимаем правила и возвращаем обёрнутые программы и ярлыки (иначе они не запустятся).
if [ "$1" = remove ]; then
    systemctl disable --now happsplit.timer happsplit-boot.service happsplitd.service >/dev/null 2>&1 || true
    systemctl --global disable happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice >/dev/null 2>&1 || true
    pkill -f /usr/local/lib/happsplit/tray.py 2>/dev/null || true
    python3 -I /usr/local/lib/happsplit/helper.py off || true
    for p in $(python3 -c 'import json;print(" ".join(json.load(open("/var/lib/happsplit/wrapped.json"))))' 2>/dev/null); do
        if grep -q "happsplit wrapper" "$p" 2>/dev/null; then
            rm -f "$p" && dpkg-divert --local --rename --remove "$p" >/dev/null || true
        fi
    done
    echo '[]' > /var/lib/happsplit/wrapped.json 2>/dev/null || true
    for f in /home/*/.local/share/applications/*.desktop /root/.local/share/applications/*.desktop; do
        grep -q '^X-Happsplit=' "$f" 2>/dev/null || continue
        if grep -q '^X-Happsplit=copy' "$f"; then rm -f "$f"
        else sed -i -e '/^X-Happsplit=/d' -e '/^Exec=/d' -e 's/^X-Happsplit-Exec=/Exec=/' "$f"; fi
    done
fi
exit 0
SH

cat > "$ROOT/DEBIAN/postrm" <<'SH'
#!/bin/sh
if [ "$1" = purge ]; then
    rm -rf /etc/happsplit /var/lib/happsplit
fi
systemctl daemon-reload >/dev/null 2>&1 || true
exit 0
SH
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm" "$ROOT/DEBIAN/postrm"
mkdir -p "$OUT"
dpkg-deb --root-owner-group --build "$ROOT" "$OUT/happsplit_${VER}_all.deb" >/dev/null
echo "$OUT/happsplit_${VER}_all.deb"
