#!/usr/bin/env python3
"""Манифесты для менеджеров пакетов из готового релиза.

    python3 packaging/make_manifests.py 1.4.0 dist out

dist — файлы релиза (нужен SHA256SUMS.txt), out — куда положить:
    aur/PKGBUILD, aur/.SRCINFO, aur/happsplit.install       — Arch User Repository (пакет happsplit)
    homebrew/Casks/happ-split.rb                             — свой tap werx1212/homebrew-tap
    winget/manifests/w/werx1212/HappSplit[/Lite]/<версия>/*.yaml — microsoft/winget-pkgs (Full и Lite)
Ничего никуда не отправляет: это делают отдельные шаги CI, и только если заданы их секреты.
"""
import json
import os
import re
import sys

REPO = "werx1212/happ-split"
URL = f"https://github.com/{REPO}"
DL = URL + "/releases/download/v{ver}/{name}"
MAINTAINER = "werx1212 <61749374+werx1212@users.noreply.github.com>"
DESC_EN = "Split tunneling for the Happ VPN client: per-app and per-site routing, kill switch, tray icon"
# пакет winget -> (файл релиза, команда, что это)
WINGET = {
    # в winget идёт сборка папкой в .zip (её антивирусы трогают реже, чем один .exe; обновляет её winget)
    "werx1212.HappSplit": ("HappSplit-Full-win64.zip", "happsplit",
                           "Full build with the WinDivert driver: per-app direct routing, kill switch, sites."),
    "werx1212.HappSplit.Lite": ("HappSplit-Lite-win64.zip", "happsplit-lite",
                                "Lite build without a driver: kill switch and direct sites only."),
}
WINGET_SCHEMA = "1.9.0"
HERE = os.path.dirname(os.path.abspath(__file__))

# зависимости в Arch (как Depends/Recommends у .deb)
ARCH_DEPENDS = ["python", "python-gobject", "gtk3", "libnotify", "nftables", "iproute2", "polkit", "systemd"]
ARCH_OPTDEPENDS = ["pyside6: new window and tray (otherwise the old GTK window opens)",
                   "libayatana-appindicator: tray icon on GNOME/KDE",
                   "networkmanager: re-apply rules when the network changes"]


def sums(dist):
    out = {}
    with open(os.path.join(dist, "SHA256SUMS.txt"), encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^([0-9a-f]{64})\s+\*?(.+)$", line.strip())
            if m:
                out[m.group(2)] = m.group(1)
    return out


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(path, mode)


# ---------- AUR ----------

def pkgbuild(ver, sha):
    q = lambda xs: " ".join(f"'{x}'" for x in xs)  # noqa: E731
    return f"""# Maintainer: {MAINTAINER}
# Собирается из CI проекта: {URL}/blob/main/packaging/make_manifests.py
pkgname=happsplit
pkgver={ver}
pkgrel=1
pkgdesc="{DESC_EN}"
arch=('any')
url="{URL}"
license=('GPL-3.0-only')
depends=({q(ARCH_DEPENDS)})
optdepends=({q(ARCH_OPTDEPENDS)})
install=happsplit.install
source=("happsplit-linux-$pkgver.tar.gz::{URL}/releases/download/v$pkgver/happsplit-linux-$pkgver.tar.gz")
sha256sums=('{sha}')

package() {{
  cd "happsplit-linux-$pkgver"
  PKG=pacman linux/pkg/stage.sh "$pkgdir" "$pkgver"
}}
"""


def srcinfo(ver, sha):
    lines = ["pkgbase = happsplit", f"\tpkgdesc = {DESC_EN}", f"\tpkgver = {ver}", "\tpkgrel = 1",
             f"\turl = {URL}", "\tinstall = happsplit.install", "\tarch = any", "\tlicense = GPL-3.0-only"]
    lines += [f"\tdepends = {d}" for d in ARCH_DEPENDS]
    lines += [f"\toptdepends = {d}" for d in ARCH_OPTDEPENDS]
    lines += [f"\tsource = happsplit-linux-{ver}.tar.gz::{URL}/releases/download/v{ver}/happsplit-linux-{ver}.tar.gz",
              f"\tsha256sums = {sha}", "", "pkgname = happsplit", ""]
    return "\n".join(lines)


def arch_install():
    with open(os.path.join(HERE, "..", "linux", "pkg", "hooks.sh"), encoding="utf-8") as f:
        hooks = f.read()
    return hooks + """
post_install() { hs_post; }
post_upgrade() { hs_post; }
pre_remove() { hs_remove; }
post_remove() { systemctl daemon-reload >/dev/null 2>&1 || true; }
"""


# ---------- Homebrew ----------

def cask(ver, arm_sha, intel_sha):
    if arm_sha and intel_sha:
        arch = '  arch arm: "arm64", intel: "amd64"\n'
        sha = f'  sha256 arm:   "{arm_sha}",\n         intel: "{intel_sha}"\n'
        url_arch, dep = "#{arch}", ""
    else:  # собрался только один вариант
        one = "arm64" if arm_sha else "amd64"
        arch, sha = "", f'  sha256 "{arm_sha or intel_sha}"\n'
        url_arch = one
        dep = f'  depends_on arch: :{"arm64" if arm_sha else "x86_64"}\n'
    return f'''cask "happ-split" do
{arch}  version "{ver}"
{sha}
  url "{URL}/releases/download/v#{{version}}/HappSplit-#{{version}}-macos-{url_arch}.dmg"
  name "Happ Split"
  desc "Split tunneling for the Happ VPN client"
  homepage "{URL}"

  # программа обновляется сама (с проверкой подписи релиза)
  auto_updates true
{dep}
  app "Happ Split.app"

  # приложение подписано ad-hoc (без аккаунта Apple Developer): без этого macOS не даст его открыть
  postflight do
    system_command "/usr/bin/xattr", args: ["-dr", "com.apple.quarantine", "#{{appdir}}/Happ Split.app"]
  end

  uninstall launchctl: "org.happsplit.helper",
            quit:      "org.happsplit.app",
            delete:    [
              "/Library/LaunchDaemons/org.happsplit.helper.plist",
              "/Library/PrivilegedHelperTools/org.happsplit.helper",
              "/Library/Application Support/HappSplit",
              "/Library/Logs/HappSplit",
            ]

  zap trash: [
    "~/.config/happsplit",
    "~/Library/Application Support/HappSplit",
  ]
end
'''


# ---------- winget ----------

def winget(pid, ver, sha, date):
    zipname, command, build = WINGET[pid]
    folder = zipname[:-len("-win64.zip")]
    head = f"PackageIdentifier: {pid}\nPackageVersion: {ver}\n"
    schema = "# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}." + WINGET_SCHEMA + ".schema.json\n"
    version = (schema.format(kind="version") + head +
               f"DefaultLocale: en-US\nManifestType: version\nManifestVersion: {WINGET_SCHEMA}\n")
    installer = (schema.format(kind="installer") + head +
                 f"""InstallerType: zip
NestedInstallerType: portable
NestedInstallerFiles:
- RelativeFilePath: {folder}\\{folder}.exe
  PortableCommandAlias: {command}
ReleaseDate: {date}
Installers:
- Architecture: x64
  InstallerUrl: {DL.format(ver=ver, name=zipname)}
  InstallerSha256: {sha.upper()}
ManifestType: installer
ManifestVersion: {WINGET_SCHEMA}
""")
    locale = (schema.format(kind="defaultLocale") + head +
              f"""PackageLocale: en-US
Publisher: werx1212
PublisherUrl: https://github.com/werx1212
PublisherSupportUrl: {URL}/issues
PackageName: Happ Split{' Lite' if pid.endswith('.Lite') else ''}
PackageUrl: {URL}
License: GPL-3.0
LicenseUrl: {URL}/blob/main/LICENSE
ShortDescription: {json.dumps(DESC_EN)}
Description: |-
  Happ Split works next to the Happ VPN client and decides which programs and sites go through the VPN
  and which go direct. Kill switch for chosen programs, presets, traffic chart, tray icon.
  {build}
  Run it as administrator: it manages Windows Firewall rules and routes.
Moniker: {command}
Tags:
- vpn
- split-tunneling
- firewall
- happ
ReleaseNotesUrl: {URL}/releases/tag/v{ver}
ManifestType: defaultLocale
ManifestVersion: {WINGET_SCHEMA}
""")
    return {f"{pid}.yaml": version, f"{pid}.installer.yaml": installer, f"{pid}.locale.en-US.yaml": locale}


def main(ver, dist, out, date=None):
    import datetime
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        raise SystemExit(f"нужна версия релиза вида 1.4.0, а не {ver!r}")
    s = sums(dist)
    date = date or datetime.date.today().isoformat()
    made = []
    tgz = f"happsplit-linux-{ver}.tar.gz"
    if tgz in s:
        write(os.path.join(out, "aur", "PKGBUILD"), pkgbuild(ver, s[tgz]))
        write(os.path.join(out, "aur", ".SRCINFO"), srcinfo(ver, s[tgz]))
        write(os.path.join(out, "aur", "happsplit.install"), arch_install())
        made.append("aur")
    arm, intel = s.get(f"HappSplit-{ver}-macos-arm64.dmg"), s.get(f"HappSplit-{ver}-macos-amd64.dmg")
    if arm or intel:
        write(os.path.join(out, "homebrew", "Casks", "happ-split.rb"), cask(ver, arm, intel))
        made.append("homebrew")
    for pid, (exe, _, _) in WINGET.items():
        if exe in s:
            d = os.path.join(out, "winget", "manifests", "w", *pid.split("."), ver)
            for name, text in winget(pid, ver, s[exe], date).items():
                write(os.path.join(d, name), text)
            made.append(pid)
    return made


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print("готово:", ", ".join(main(*sys.argv[1:])) or "ничего (нет нужных файлов)")
