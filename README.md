# Happ Split

Раздельное туннелирование поверх VPN-клиента Happ в TUN-режиме:
какие приложения и адреса идут через VPN, а какие — напрямую, плюс kill switch для отдельных приложений.

| Система | Что умеет | Папка |
|---|---|---|
| Linux (Debian, Ubuntu, Kali и др.) | маршрут по приложениям, kill switch, хосты и поддомены напрямую, DNS через VPN, трей | [linux/](linux/README.md) |
| Windows 10/11 | kill switch, хосты напрямую; с драйвером WinDivert — маршрут по приложениям | [windows/](windows/README.md) |

Готовые сборки — на странице [Releases](https://github.com/werx1212/happ-split/releases):
`.deb` для Debian/Ubuntu/Kali, архив для любого Linux, `HappSplit-Lite.exe` и `HappSplit-Full.exe`
для Windows ([чем отличаются](windows/README.md#какую-версию-выбрать)).

Happ Split не заменяет Happ и не меняет его настройки: он работает рядом с уже поднятым туннелем.

Учтите: в правилах маршрутизации самого Happ сервисы «узнать свой IP» (ipinfo.io, ipify и т.п.)
часто идут напрямую, поэтому они показывают домашний IP даже через VPN. Встроенная проверка
Happ Split использует трассировку Cloudflare, которая показывает реальный выход.

## Лицензия

[GPL-3.0](LICENSE). Режим с драйвером использует WinDivert (LGPL-3.0 / GPL-2.0).
