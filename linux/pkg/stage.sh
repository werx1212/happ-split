#!/bin/bash
# Раскладка файлов Happ Split в дерево пакета: общая для .deb, .rpm и AUR.
#   linux/pkg/stage.sh <корень> <версия>
# PKG=rpm|pacman — пакет ставит менеджер пакетов дистрибутива: программа не обновляет себя сама
# (обновления приходят через dnf / pacman), см. linux/qt_backend.py.
set -e
ROOT="$1"; VER="${2#v}"
[ -n "$ROOT" ] && [ -n "$VER" ] || { echo "нужно: stage.sh <корень> <версия>" >&2; exit 2; }
cd "$(dirname "$0")/.."
L="$ROOT/usr/local/lib/happsplit"
install -d "$L/happsplit_ui" "$ROOT/usr/lib/systemd/system" "$ROOT/usr/lib/systemd/user" \
    "$ROOT/usr/share/applications" "$ROOT/usr/share/polkit-1/actions" "$ROOT/etc/xdg/autostart" \
    "$ROOT/etc/NetworkManager/dispatcher.d" "$ROOT/usr/share/doc/happsplit" "$ROOT/usr/share/licenses/happsplit"
install -m 755 helper.py launch gui.py tray.py tray_gtk.py notice.py happsplitd.py happsplit-helper happsplit-helper-keep "$L/"
install -m 644 common.py qt_backend.py gui_gtk.py selfupdate.py "$L/"
install -m 644 ../ui/happsplit_ui/*.py "$L/happsplit_ui/"
printf '"""Версия сборки. CI и установщик перезаписывают эту строку."""\nVERSION = "%s"\n' "$VER" \
    > "$L/happsplit_ui/version.py"
if [ -n "${PKG:-}" ]; then
    printf '%s\n' "$PKG" > "$L/packaged"
fi
install -m 644 happsplit.service happsplit.timer happsplit-boot.service happsplitd.service "$ROOT/usr/lib/systemd/system/"
install -m 644 happsplitdirect.slice happsplitforce.slice happsplitonly.slice happsplitautoks.slice "$ROOT/usr/lib/systemd/user/"
install -m 644 happsplit.desktop "$ROOT/usr/share/applications/"
for s in 16 24 32 48 64 128 256; do
    install -D -m 644 "icons/happsplit-$s.png" "$ROOT/usr/share/icons/hicolor/${s}x${s}/apps/happsplit.png"
done
install -m 644 org.happsplit.helper.policy "$ROOT/usr/share/polkit-1/actions/"
install -m 644 happsplit-tray.desktop "$ROOT/etc/xdg/autostart/"
install -m 755 90-happsplit "$ROOT/etc/NetworkManager/dispatcher.d/"
install -m 644 README.md "$ROOT/usr/share/doc/happsplit/"
install -m 644 ../LICENSE "$ROOT/usr/share/licenses/happsplit/LICENSE"
