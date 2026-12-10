#!/bin/bash
# Сборка пакета .rpm (Fedora и родственные). Запуск: ./build-rpm.sh [версия]   (root не нужен, нужен rpmbuild)
set -e
cd "$(dirname "$0")"
VER="${1:-1.0.0}"; VER="${VER#v}"
OUT="${OUT:-$PWD/dist}"
TOP="$(mktemp -d)"
STAGE="$TOP/stage"
PKG=rpm pkg/stage.sh "$STAGE" "$VER"
HOOKS="$(cat pkg/hooks.sh)"
# список файлов: каталоги только свои, конфиги в /etc — %config
FILES=$(cd "$STAGE" && find . \( -type f -o -type l \) | sed 's,^\.,,' | sort | while read -r f; do
    case "$f" in /etc/*) echo "%config(noreplace) \"$f\"" ;; *) echo "\"$f\"" ;; esac
done)
cat > "$TOP/happsplit.spec" <<SPEC
Name:           happsplit
Version:        $VER
Release:        1
Summary:        Split tunneling for the Happ VPN client
License:        GPL-3.0-only
URL:            https://github.com/werx1212/happ-split
BuildArch:      noarch
Requires:       python3, python3-gobject, gtk3, libnotify, nftables, iproute, polkit, systemd
Recommends:     python3-pyside6, libayatana-appindicator-gtk3, NetworkManager
%global __brp_mangle_shebangs %{nil}
%global __requires_exclude_from ^/usr/local/lib/happsplit/.*\$

%description
Happ Split works next to the Happ VPN client: per-application and per-site routing
(via VPN or direct), kill switch, DNS via VPN, tray icon.

%install
cp -a "$STAGE/." "%{buildroot}/"

%post
$HOOKS
hs_post

%preun
if [ \$1 -eq 0 ]; then
$HOOKS
hs_remove
fi

%postun
systemctl daemon-reload >/dev/null 2>&1 || true

%files
%dir /usr/local/lib/happsplit
%dir /usr/local/lib/happsplit/happsplit_ui
%dir /usr/share/doc/happsplit
%dir /usr/share/licenses/happsplit
$FILES
SPEC
rpmbuild -bb --quiet --define "_topdir $TOP/rpm" "$TOP/happsplit.spec"
mkdir -p "$OUT"
cp "$TOP"/rpm/RPMS/noarch/happsplit-*.rpm "$OUT/"
ls "$OUT"/happsplit-"$VER"-*.rpm
rm -rf "$TOP"
