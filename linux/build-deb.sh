#!/bin/bash
# Сборка пакета .deb. Запуск: ./build-deb.sh [версия]   (root не нужен)
set -e
cd "$(dirname "$0")"
VER="${1:-1.0.0}"; VER="${VER#v}"
OUT="${OUT:-$PWD/dist}"
ROOT="$(mktemp -d)/happsplit_${VER}_all"
install -d "$ROOT/DEBIAN"
pkg/stage.sh "$ROOT" "$VER"
# в .deb лицензия лежит по правилам Debian
install -D -m 644 ../LICENSE "$ROOT/usr/share/doc/happsplit/copyright"
rm -rf "$ROOT/usr/share/licenses"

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

{ echo '#!/bin/sh'; cat pkg/hooks.sh; echo '[ "$1" = configure ] && hs_post'; echo 'exit 0'; } > "$ROOT/DEBIAN/postinst"
{ echo '#!/bin/sh'; cat pkg/hooks.sh; echo '[ "$1" = remove ] && hs_remove'; echo 'exit 0'; } > "$ROOT/DEBIAN/prerm"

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
