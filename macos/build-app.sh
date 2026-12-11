#!/bin/bash
# Сборка «Happ Split.app» и образа .dmg на Mac. Без аккаунта Apple Developer: подпись ad-hoc.
#   ./build-app.sh [версия]
# Нужно: python3 (3.10+), интернет (pip и sing-box с GitHub). Архитектура — как у этого Mac.
set -euo pipefail
cd "$(dirname "$0")"
VER="${1:-0.0.0}"
SINGBOX_VER=1.14.8
# bash 3.2 на macOS — без ассоциативных массивов
case "$(uname -m)" in
    arm64) ARCH=arm64; SHA=89026ec3dc441b8d0c78f2ca80c7d01629e89b389324eec21d1273902ce564f6 ;;
    x86_64) ARCH=amd64; SHA=9b17083faf6a9641653f2ad40e21397061cff2268b2d6937b36406f37d26dad7 ;;
    *) echo "неизвестная архитектура $(uname -m)" >&2; exit 1 ;;
esac

BUILD=$PWD/build
RES=$BUILD/resources
rm -rf "$BUILD" dist
mkdir -p "$RES"

PY=${PYTHON:-python3}
if [ -z "${NO_VENV:-}" ]; then
    "$PY" -m venv "$BUILD/venv"
    PY=$BUILD/venv/bin/python
    "$PY" -m pip install -q pyinstaller PySide6-Essentials
fi

# sing-box: закреплённая версия и контрольная сумма
TGZ=$BUILD/sing-box.tgz
curl -fsSL -o "$TGZ" \
    "https://github.com/SagerNet/sing-box/releases/download/v$SINGBOX_VER/sing-box-$SINGBOX_VER-darwin-$ARCH.tar.gz"
echo "$SHA  $TGZ" | shasum -a 256 -c -
tar -xzf "$TGZ" -C "$BUILD"
cp "$BUILD/sing-box-$SINGBOX_VER-darwin-$ARCH/sing-box" "$RES/sing-box"

# root-хелпер — отдельный бинарник без Qt
"$PY" -m PyInstaller --noconfirm --onefile --name org.happsplit.helper \
    --distpath "$BUILD/helper" --workpath "$BUILD/work-helper" --specpath "$BUILD" --paths ../ui --paths . \
    --exclude-module PySide6 --exclude-module shiboken6 --exclude-module tkinter helper_main.py
cp "$BUILD/helper/org.happsplit.helper" "$RES/"
cp org.happsplit.helper.plist install-helper.sh "$RES/"

# значок из PNG Linux-версии
ICONSET=$BUILD/HappSplit.iconset
mkdir -p "$ICONSET"
for s in 16 32 128 256; do
    sips -z $s $s ../linux/icons/happsplit-256.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    d=$((s * 2))
    sips -z $d $d ../linux/icons/happsplit-256.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$BUILD/HappSplit.icns"

ADD=()
for f in org.happsplit.helper sing-box org.happsplit.helper.plist install-helper.sh; do
    ADD+=(--add-data "$RES/$f:.")
done
"$PY" -m PyInstaller --noconfirm --windowed --name "Happ Split" \
    --osx-bundle-identifier org.happsplit.app --icon "$BUILD/HappSplit.icns" \
    --distpath dist --workpath "$BUILD/work-app" --specpath "$BUILD" \
    --paths ../ui --paths . --exclude-module tkinter "${ADD[@]}" happsplit.py

APP="dist/Happ Split.app"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VER" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Add :NSHumanReadableCopyright string GPL-3.0" "$APP/Contents/Info.plist" || true
chmod +x "$APP/Contents/Resources/install-helper.sh" 2>/dev/null || true
codesign --force --deep -s - "$APP"
codesign --verify --deep "$APP"

# образ: приложение, ярлык «Программы», удаление и README
DMG=$BUILD/dmg
mkdir -p "$DMG"
cp -R "$APP" "$DMG/"
ln -s /Applications "$DMG/Applications"
cp uninstall.sh "$DMG/Удалить Happ Split.command"
chmod +x "$DMG/Удалить Happ Split.command"
cp README.md "$DMG/README.md"
hdiutil create -volname "Happ Split" -srcfolder "$DMG" -ov -format UDZO "dist/HappSplit-$VER-macos-$ARCH.dmg"
echo "Готово: dist/HappSplit-$VER-macos-$ARCH.dmg"
