# Happ Split

Split tunneling for the Happ VPN client in TUN mode: choose which apps and
sites go through the VPN and which go direct, plus a per-app kill switch.

| System | Features | Folder |
|---|---|---|
| Linux (Debian, Ubuntu, Kali…) | per-app routing, kill switch, “VPN only” apps, direct hosts and subdomains, DNS via VPN, tray | [linux/](linux/README.md) |
| Windows 10/11 | kill switch, “VPN only” apps, direct hosts; with the WinDivert driver — per-app routing | [windows/](windows/README.md) |
| macOS 12+ | per-app routing, kill switch, direct hosts, DNS via VPN (Happ in proxy mode; not signed by Apple — see [limitations](macos/README.md#ограничения)) | [macos/](macos/README.md) |
| Android 8+ | companion for Happ: direct sites in one tap (or QR), bypass and site checks, ad blocking, VPN-drop alerts, per-app traffic | [android/](android/README.md) |

Downloads are on the [Releases](https://github.com/werx1212/happ-split/releases) page: a `.deb` for
Debian/Ubuntu/Kali, an `.rpm` for Fedora, an archive for any Linux, `HappSplit-Lite.exe` and `HappSplit-Full.exe`
for Windows, `.dmg` for Mac. Or with a package manager:

```
yay -S happsplit                                # Arch (AUR); updates via pacman
sudo dnf install ./happsplit-*.noarch.rpm       # Fedora, file from Releases
winget install werx1212.HappSplit               # Windows, driver build (or werx1212.HappSplit.Lite)
brew install --cask werx1212/tap/happ-split     # macOS
```

## The window

The same Qt window on Linux and Windows:

- **Status card** — “VPN is on / off”, a master switch and **Check IP** with country flags
  (via Cloudflare trace — Happ often routes “what is my IP” sites directly).
- **Tray icon shows the active window's route**: green dot when it goes via the VPN, grey dot when direct; the whole icon is grey when the VPN is off. Linux: X11,
  Hyprland, sway and XWayland apps (needs `xprop`); native Wayland windows in GNOME and KDE are not detected.
- **Leaks** — one button checks whether DNS and IPv6 bypass the VPN. DNS is checked without third-party
  services (system settings and routes); an optional *Detailed DNS test* asks bash.ws.
- **Check a site** (Sites & IPs tab) — whether a site opens and which route it takes under your rules.
- **Mode** for all other apps: *All via VPN* or *All direct*.
- **App cards** with an icon, route (*Follow mode / Via VPN / Direct*), **Kill switch** and **VPN only**
  toggles, a plain-language note about what happens if the VPN drops, live activity (running, connections)
  and hints (“games are better direct — lower ping”).
- **Presets**: banks & government sites direct, Russian services direct, games direct, messengers via VPN,
  torrents direct.
- **Sites and IPs direct or via VPN** (`example.com`, `*.example.com`, `1.2.3.4`, `1.2.3.0/24`). “Via VPN” beats
  program rules: e.g. the browser direct but chosen sites via VPN (preset “Foreign services via VPN”).
- **Profile by network** (Settings): one profile at home, another on other networks. The network is recognized by
  its router (gateway MAC); the Happ Split service switches profiles itself, with no password and no open window.
  It switches only when the network changes, so your edits on the same network are kept.
- **Traffic** chart for the last hour: via VPN vs direct.
- Changes apply automatically. On Linux the password is asked every time unless
  *Settings → Remember password* is on (5 minutes).
- Search, compact list, drag-and-drop of shortcuts and `.exe`/`.desktop` files, light/dark/system theme,
  Russian and English, profiles, tray icon with notifications.
- **Updates**: every 6 hours the app checks the latest GitHub release and offers *Update*; it downloads its
  own file (.deb/archive, .exe or .dmg), checks the author's Ed25519 signature (`SHA256SUMS.txt.sig`) and
  installs it after asking for the admin password. On macOS the updated app is not quarantined by Gatekeeper.
- **Move settings in one file** (*Settings → Export/Import*, `.happsplit`): apps, sites and profiles. Works between
  Linux, Windows and macOS — apps are matched by name among installed ones.

## License

[GPL-3.0](LICENSE). The driver build uses WinDivert (LGPL-3.0 / GPL-2.0).
