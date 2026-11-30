# Happ Split — раздельное туннелирование поверх Happ (Linux)

Установка:   sudo ./install.sh
Запуск:      меню приложений → «Happ Split»
Удаление:    sudo ./uninstall.sh
Снять правила вручную (если пропал интернет):
             sudo python3 /usr/local/lib/happsplit/helper.py off
Посмотреть правила без применения:
             python3 /usr/local/lib/happsplit/helper.py render

Как работает: Happ держит TUN (happ-xray). Трафик «напрямую» помечается
в nftables (mark 0x100) и через отдельную таблицу маршрутизации 100
уходит в Wi-Fi. Приложения запускаются через обёртку (dpkg-divert) с группой
vpndirect / vpnforce / vpnonly / vpnautoks. Kill switch — группы vpnonly (VPN) и vpnautoks (по режиму).
Таймер systemd каждые 2 минуты переприменяет правила и обновляет шлюз (смена Wi-Fi).
Вкладка «Хосты напрямую»: IP/подсети/домены, к которым любое приложение ходит мимо VPN.
Только IPv4.
