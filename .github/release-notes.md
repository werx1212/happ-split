## Что скачать

| Система | Файл | Что это |
|---|---|---|
| Debian, Ubuntu, Kali, Mint | `happsplit_*_all.deb` | пакет: `sudo apt install ./happsplit_*_all.deb` |
| Любой Linux | `happsplit-linux-*.tar.gz` | исходники: распакуйте, `cd linux && sudo ./install.sh` |
| Windows 10/11 | `HappSplit-Lite.exe` | без драйвера: kill switch и хосты напрямую |
| Windows 10/11 | `HappSplit-Full.exe` | с драйвером WinDivert: плюс маршрут «напрямую» для приложений |
| macOS (Apple Silicon) | `HappSplit-*-macos-arm64.dmg` | без подписи Apple: первый запуск — правый клик → «Открыть» |
| macOS (Intel) | `HappSplit-*-macos-amd64.dmg` | то же, если сборка для Intel прошла |
| Android 8+ | `HappSplit-Android-*.apk` | спутник для Happ: сайты напрямую одной кнопкой, проверка IP, уведомление при падении VPN, трафик по приложениям |

Чем отличаются версии для Windows и почему на них может ругаться антивирус — в
[windows/README.md](https://github.com/werx1212/happ-split/blob/main/windows/README.md).
Проверить файлы: `SHA256SUMS.txt`; его подпись `SHA256SUMS.txt.sig` (Ed25519) проверяет встроенное автообновление.
