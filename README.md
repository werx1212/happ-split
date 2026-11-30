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
DNS через VPN (по умолчанию включено): запросы systemd-resolved к роутеру/провайдеру
перенаправляются на 1.1.1.1 через туннель, чтобы провайдер не видел домены.
При загрузке happsplit-boot.service ставит kill switch ещё до поднятия сети.
Пароль спрашивает polkit (org.happsplit.helper), один раз на несколько минут.
Только IPv4.
