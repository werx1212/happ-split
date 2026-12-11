"""Перевод интерфейса. Ключ — русская строка; для английского берётся перевод, если он есть."""
from PySide6.QtCore import QLocale

LANG = "ru"


def set_lang(pref):
    """pref: system / ru / en."""
    global LANG
    if pref in ("ru", "en"):
        LANG = pref
    else:
        LANG = "ru" if QLocale.system().language() in (QLocale.Russian, QLocale.Ukrainian, QLocale.Belarusian) \
            else "en"
    return LANG


def t(s, **kw):
    out = EN.get(s, s) if LANG == "en" else s
    return out.format(**kw) if kw else out


COUNTRIES_RU = {
    "RU": "Россия", "DE": "Германия", "NL": "Нидерланды", "FI": "Финляндия", "SE": "Швеция", "PL": "Польша",
    "FR": "Франция", "GB": "Великобритания", "US": "США", "CA": "Канада", "TR": "Турция", "KZ": "Казахстан",
    "AM": "Армения", "GE": "Грузия", "LV": "Латвия", "LT": "Литва", "EE": "Эстония", "UA": "Украина",
    "BY": "Беларусь", "CH": "Швейцария", "AT": "Австрия", "CZ": "Чехия", "ES": "Испания", "IT": "Италия",
    "JP": "Япония", "SG": "Сингапур", "HK": "Гонконг", "AE": "ОАЭ", "IL": "Израиль", "RS": "Сербия",
    "MD": "Молдова", "BG": "Болгария", "RO": "Румыния", "HU": "Венгрия", "NO": "Норвегия", "DK": "Дания",
    "IE": "Ирландия", "PT": "Португалия", "CY": "Кипр", "UZ": "Узбекистан", "KG": "Киргизия",
}
COUNTRIES_EN = {
    "RU": "Russia", "DE": "Germany", "NL": "Netherlands", "FI": "Finland", "SE": "Sweden", "PL": "Poland",
    "FR": "France", "GB": "United Kingdom", "US": "USA", "CA": "Canada", "TR": "Türkiye", "KZ": "Kazakhstan",
    "AM": "Armenia", "GE": "Georgia", "LV": "Latvia", "LT": "Lithuania", "EE": "Estonia", "UA": "Ukraine",
    "BY": "Belarus", "CH": "Switzerland", "AT": "Austria", "CZ": "Czechia", "ES": "Spain", "IT": "Italy",
    "JP": "Japan", "SG": "Singapore", "HK": "Hong Kong", "AE": "UAE", "IL": "Israel", "RS": "Serbia",
}


def flag(code):
    code = (code or "").upper()
    if len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code)


def country(code):
    """«🇩🇪 Германия» (или код, если страна неизвестна)."""
    code = (code or "").upper()
    if not code:
        return ""
    names = COUNTRIES_EN if LANG == "en" else COUNTRIES_RU
    return f"{flag(code)} {names.get(code, code)}".strip()


EN = {
    # шапка и состояние
    "Раздельное туннелирование для Happ": "Split tunneling for Happ",
    "Как пользоваться": "How to use",
    "Настройки": "Settings",
    "Проверяю…": "Checking…",
    "Проверить IP": "Check IP",
    "Показать внешний IP через VPN и напрямую": "Show external IP via VPN and direct",
    # маршрут активного окна в трее
    "Активное окно: {name} — {route}": "Active window: {name} — {route}",
    "Значок показывает маршрут окна": "Icon shows the window's route",
    "Точка на значке в трее зелёная, когда активное окно идёт через VPN, и серая, когда напрямую.":
        "The tray icon dot is green when the active window goes via the VPN and grey when it goes direct.",
    "Выключите, чтобы Happ Split перестал вмешиваться в сеть": "Turn off to stop Happ Split from changing the network",
    "Состояние неизвестно": "Status unknown",
    "Не удалось получить состояние. Возможно, Happ Split ещё не установлен.":
        "Could not get the status. Happ Split may not be installed yet.",
    "Happ Split выключен": "Happ Split is off",
    "Все программы идут так, как настроен Happ, без исключений.": "All apps follow Happ settings, no exceptions.",
    "VPN выключен": "VPN is off",
    "Туннель Happ не найден. Программы с kill switch остались без интернета, остальные идут напрямую.":
        "Happ tunnel not found. Apps with kill switch are offline, others go direct.",
    "VPN работает": "VPN is on",
    "Правила действуют": "Rules are active",
    "Правила не применены": "Rules are not applied",
    "обход через {wan}": "bypass via {wan}",
    "kill switch заблокировал попыток: {n}": "kill switch blocked: {n}",
    "Проверка не удалась": "Check failed",
    "IP одинаковые: туннель Happ не работает или обход не настроен":
        "Same IP: the Happ tunnel is not working or bypass is not set up",
    # режим
    "Остальные программы": "Other apps",
    "Всё через VPN": "All via VPN",
    "Всё напрямую": "All direct",
    "Исключения — ниже": "Exceptions below",
    "Через VPN — только выбранные": "Only selected apps use VPN",
    "Все программы идут через VPN. Ниже можно выбрать исключения, которым нужно напрямую.":
        "All apps use the VPN. Below you can pick exceptions that should go direct.",
    "Все программы идут напрямую, мимо VPN. Ниже выберите те, которым нужен VPN.":
        "All apps go direct, bypassing the VPN. Below, pick the ones that need the VPN.",
    "Нужна версия с драйвером (HappSplit-Full.exe)": "Requires the driver version (HappSplit-Full.exe)",
    # программы
    "Программы ({n})": "Apps ({n})",
    "Программы с особыми правилами": "Apps with custom rules",
    "+  Добавить программу": "+  Add app",
    "Из установленных…": "From installed…",
    "Выбрать файл…": "Choose file…",
    "Шаблоны…": "Presets…",
    "Готовые наборы: банки напрямую, игры напрямую, мессенджеры через VPN":
        "Ready-made sets: banks direct, games direct, messengers via VPN",
    "Поиск программы…": "Search apps…",
    "Компактно": "Compact",
    "Компактный список": "Compact list",
    "Пока ни одной программы": "No apps yet",
    "Нажмите «Добавить программу» или перетащите ярлык в окно и выберите, как ей выходить в интернет: через VPN "
    "или напрямую. Программы, которых нет в списке, идут по режиму выше. Быстрее всего начать с «Шаблонов».":
        "Click “Add app” or drop a shortcut into the window and choose how it reaches the internet: via VPN "
        "or direct. Apps not in the list follow the mode above. The quickest start is “Presets”.",
    "Как в режиме": "Follow mode",
    "Через VPN": "Via VPN",
    "Напрямую": "Direct",
    "Как эта программа выходит в интернет": "How this app reaches the internet",
    "Kill switch": "Kill switch",
    "Если VPN упадёт, у программы пропадёт интернет, а не пойдёт мимо VPN":
        "If the VPN drops, the app loses internet instead of leaking past the VPN",
    "Только с VPN": "VPN only",
    "Не запускать программу, пока VPN не включён": "Don't start the app until the VPN is on",
    "Убрать из списка": "Remove from list",
    "Откроется только при включённом VPN. Если VPN упадёт, интернет у программы пропадёт, "
    "и Happ Split спросит, закрыть ли её.":
        "Opens only when the VPN is on. If the VPN drops, the app loses internet and Happ Split asks "
        "whether to close it.",
    "Идёт напрямую, мимо VPN.": "Goes direct, bypassing the VPN.",
    "Идёт через VPN. Если VPN упадёт, интернет у программы пропадёт (не уйдёт мимо VPN).":
        "Uses the VPN. If the VPN drops, the app loses internet (no leak).",
    "Идёт через VPN. Если VPN упадёт, программа продолжит работать напрямую.":
        "Uses the VPN. If the VPN drops, the app keeps working directly.",
    "запущена · соединений: {n}": "running · connections: {n}",
    "не запущена": "not running",
    "Добавить программу": "Add app",
    "Поиск…": "Search…",
    "Добавить": "Add",
    "Отмена": "Cancel",
    "Выберите программу": "Choose an app",
    "Перетащите сюда ярлык или программу": "Drop a shortcut or an app here",
    # подсказки
    "Сделать так": "Apply",
    # сайты
    "ярлык ": "shortcut ",
    "example.com, *.example.com, 1.2.3.4 или 1.2.3.0/24": "example.com, *.example.com, 1.2.3.4 or 1.2.3.0/24",
    "Убрать выбранное": "Remove selected",
    # процессы и трафик
    "Запущенные": "Running",
    "Запущенные программы с особым маршрутом. Если нужной здесь нет, она открыта до настройки: закройте её "
    "полностью и откройте снова.":
        "Running apps with a custom route. If an app is missing, it was started before setup: quit it fully "
        "and start again.",
    "Трафик": "Traffic",
    "Трафик за последний час": "Traffic over the last hour",
    "через VPN": "via VPN",
    "напрямую": "direct",
    "Нет данных о трафике: служба Happ Split ещё не собрала их.": "No traffic data yet.",
    # низ
    "Применено ✓": "Applied ✓",
    "Применяю…": "Applying…",
    "Изменения применятся через секунду…": "Changes will apply in a second…",
    "Не применено: {msg}": "Not applied: {msg}",
    "Повторить": "Retry",
    "Вернуть как было": "Revert",
    "Применено ✓  Программы, у которых меняли маршрут, закройте и откройте снова.":
        "Applied ✓  Restart the apps whose route you changed.",
    # онбординг
    "Что делает Happ Split": "What Happ Split does",
    "Happ включает VPN для всего компьютера. Happ Split решает, какие программы и сайты идут через VPN, а какие "
    "— напрямую, через обычный интернет.":
        "Happ turns on the VPN for the whole computer. Happ Split decides which apps and sites use the VPN and "
        "which go direct through your normal internet.",
    "1. Выберите режим": "1. Pick a mode",
    "«Всё через VPN» — всё идёт через VPN, а вы добавляете исключения, которым нужно напрямую (например, банк "
    "или игра).\n\n«Всё напрямую» — наоборот: через VPN идут только выбранные программы.":
        "“All via VPN” — everything uses the VPN, and you add exceptions that go direct (e.g. a bank or a game)."
        "\n\n“All direct” — the opposite: only selected apps use the VPN.",
    "2. Добавьте программы": "2. Add apps",
    "Нажмите «Добавить программу» (или «Шаблоны») и выберите маршрут:\n• Через VPN или Напрямую;\n• Kill switch "
    "— если VPN упадёт, у программы пропадёт интернет, а не утечёт мимо VPN;\n• Только с VPN — программа вообще "
    "не откроется без включённого VPN.":
        "Click “Add app” (or “Presets”) and choose a route:\n• Via VPN or Direct;\n• Kill switch — if the VPN "
        "drops, the app loses internet instead of leaking;\n• VPN only — the app won't start without the VPN.",
    "3. Всё применяется само": "3. Changes apply automatically",
    "Изменения применяются сразу. Программы, у которых меняли настройки, закройте полностью и откройте снова."
    "\n\nКнопка «Проверить IP» покажет, через какую страну программы выходят в интернет.":
        "Changes apply right away. Quit and reopen the apps whose settings you changed.\n\n“Check IP” shows "
        "which country your apps reach the internet from.",
    "Назад": "Back",
    "Далее": "Next",
    "Понятно": "Got it",
    # настройки
    "Оформление": "Appearance",
    "Тема окна": "Window theme",
    "Как в системе": "System",
    "Светлая": "Light",
    "Тёмная": "Dark",
    "Язык": "Language",
    "Язык интерфейса": "Interface language",
    "DNS через VPN": "DNS via VPN",
    "Провайдер не видит, какие сайты вы открываете. Минус: локальные имена роутера (*.lan) могут не открываться.":
        "Your ISP can't see which sites you open. Downside: router names (*.lan) may stop resolving.",
    "Драйвер WinDivert": "WinDivert driver",
    "авто": "auto",
    "Порт SOCKS Happ": "Happ SOCKS port",
    "Куда отправлять трафик «через VPN». «авто» — Happ Split сам найдёт порт, который слушает Happ.":
        "Where “via VPN” traffic goes. “auto” lets Happ Split find the port Happ listens on.",
    "Нужен для маршрута «Напрямую» у программ и режима «Всё напрямую». Нагружает процессор при большом трафике.":
        "Needed for per-app “Direct” and the “All direct” mode. Uses CPU under heavy traffic.",
    "Запоминать пароль": "Remember password",
    "Не спрашивать пароль снова в течение 5 минут после ввода.":
        "Don't ask for the password again for 5 minutes.",
    "Профили": "Profiles",
    "Сохраните набор настроек, например «Дом» и «Работа», и переключайтесь между ними.":
        "Save sets of settings like “Home” and “Work” and switch between them.",
    "нет профилей": "no profiles",
    "Загрузить": "Load",
    "Сохранить как…": "Save as…",
    "Удалить": "Delete",
    "Файл настроек": "Settings file",
    "Экспорт…": "Export…",
    "Импорт…": "Import…",
    "Готово": "Done",
    "Сохранить профиль": "Save profile",
    "Название:": "Name:",
    "Удалить профиль «{name}»?": "Delete profile “{name}”?",
    "Профиль не загружен: {e}": "Profile not loaded: {e}",
    "Файл не подходит: {e}": "Unsupported file: {e}",
    "Программы, сайты и профили одним файлом — чтобы перенести на другой компьютер, в том числе с Linux на Windows "
    "или Mac.": "Apps, sites and profiles in one file — to move them to another computer, even from Linux to Windows "
                "or Mac.",
    "Настройки Happ Split (*{ext})": "Happ Split settings (*{ext})",
    "Настройки Happ Split (*{ext} *.json)": "Happ Split settings (*{ext} *.json)",
    "Настройки сохранены в файл:\n{path}\n\nПеренесите его на другой компьютер и нажмите там «Импорт…».":
        "Settings saved to:\n{path}\n\nCopy it to the other computer and press “Import…” there.",
    "Импорт настроек": "Import settings",
    "Файл с компьютера: {src}": "Exported on: {src}",
    "Программ: {n} из {total}": "Apps: {n} of {total}",
    "Сайтов напрямую: {n}, через VPN: {m}": "Sites direct: {n}, via VPN: {m}",
    "Файл с другой системы: программы найдены по названию среди установленных.":
        "The file is from another system: apps were matched by name among installed ones.",
    "Не найдены здесь: {names}": "Not found here: {names}",
    "Пропущены адреса: {names}": "Skipped addresses: {names}",
    "Заменить текущие настройки": "Replace current settings",
    "Добавить к текущим": "Add to current",
    "Профили из файла ({n})": "Profiles from the file ({n})",
    "Тема и язык окна": "Window theme and language",
    "Импортировать": "Import",
    # шаблоны
    "Шаблоны": "Presets",
    "Отметьте нужные наборы — программы и сайты добавятся в список. Потом их можно поменять.":
        "Tick the sets you want — apps and sites are added to the list. You can change them later.",
    "Добавить выбранное": "Add selected",
    "сайтов: {n}": "sites: {n}",
    "программ найдено: {names}": "apps found: {names}",
    "подходящих программ не найдено": "no matching apps installed",
    # трей
    "Открыть Happ Split": "Open Happ Split",
    "Включено": "Enabled",
    "Профиль": "Profile",
    "Выход": "Quit",
    "Туннель Happ упал": "Happ tunnel is down",
    "Приложения с kill switch остались без интернета, остальные идут напрямую.":
        "Apps with kill switch are offline, others go direct.",
    "Туннель Happ снова работает": "Happ tunnel is back",
    "Трафик идёт по настройкам Happ Split.": "Traffic follows Happ Split settings.",
    "Kill switch блокирует соединения": "Kill switch is blocking connections",
    "Заблокировано попыток: {n}.": "Blocked attempts: {n}.",
    "VPN выключился": "VPN turned off",
    "{names} работают только с VPN. Сейчас у них нет интернета.\n\nЗакрыть их?":
        "{names} work only with the VPN and are offline now.\n\nClose them?",
    "Закрыть": "Close",
    "Оставить открытыми": "Keep open",
    "Профиль «{name}» применён": "Profile “{name}” applied",
    "Включаю…": "Turning on…", "Выключаю…": "Turning off…",
    "Данные копятся с момента запуска службы Happ Split и хранятся только за последний час.":
        "Data is collected since the Happ Split service started and kept for the last hour only.",
    # сайты через VPN
    "Сайты и адреса с особым маршрутом — для любых программ, сильнее правил программ. «Напрямую» — мимо VPN "
    "(банки, ваш SSH-сервер). «Через VPN» — через VPN, даже если программа или режим идут напрямую: например, "
    "браузер напрямую, а нужные сайты через VPN. *.example.com — сайт вместе со всеми поддоменами.":
        "Sites and addresses with their own route, for any program and stronger than program rules. "
        "“Direct” bypasses the VPN (banks, your SSH server). “Via VPN” goes through the VPN even when the program "
        "or mode is direct: e.g. the browser direct but chosen sites via VPN. *.example.com includes all subdomains.",
    "Сайты и IP ({n})": "Sites & IPs ({n})", "напрямую": "direct", "через VPN": "via VPN",
    "Поменять маршрут": "Switch route", "Напрямую ⇄ Через VPN для выбранных": "Direct ⇄ Via VPN for selected",
    "Убрать": "Remove", "сайтов через VPN: {n}": "sites via VPN: {n}",
    "макс. ": "max ", "сейчас": "now", "−{m} мин": "−{m} min", "МБ/с": "MB/s", "КБ/с": "KB/s", "Б/с": "B/s",
    # обновления
    "Что нового": "What's new", "Обновить": "Update", "Скачать": "Download",
    "Проверять обновления": "Check for updates",
    "Раз в 6 часов. Перед установкой проверяется подпись автора.":
        "Every 6 hours. The author's signature is checked before installing.",
    "Ставить обновления сами": "Install updates automatically",
    "Не ждать нажатия «Обновить».": "Don't wait for the Update button.",
    "Пароль всё равно спросят.": "You will still be asked for the password.",
    "Проверить сейчас": "Check now", "Версия {v}": "Version {v}",
    "Проверяю обновления…": "Checking for updates…",
    "Скачиваю обновление… {p}%": "Downloading update… {p}%",
    "Устанавливаю обновление…": "Installing update…",
    "Доступна версия {v}": "Version {v} is available",
    "Установлена последняя версия": "You have the latest version",
    "Не удалось проверить обновления: {e}": "Could not check for updates: {e}",
    "Обновление не установлено: {e}": "Update not installed: {e}",
    "Обновить до {v}": "Update to {v}",
    "Откройте меню значка → «Обновить».": "Open the tray menu → Update.",
    # автопрофили по сети
    "Сеть «{net}»: включён профиль «{name}»": "Network “{net}”: profile “{name}” is on",
    "Профиль по сети": "Profile by network",
    "Happ Split сам включит профиль, когда компьютер подключится к выбранной сети. Сеть узнаётся по роутеру. "
    "Ваши правки в той же сети не перетираются.":
        "Happ Split switches to the profile when the computer joins the chosen network. The network is recognized "
        "by its router. Your edits on the same network are kept.",
    "Текущая сеть: определяю…": "Current network: detecting…",
    "Текущая сеть: {net}": "Current network: {net}",
    "Текущая сеть не определилась (нет роутера или нет связи).": "Could not detect the current network (no router or offline).",
    "В этой сети": "On this network",
    "Включать профиль в текущей сети": "Use the profile on the current network",
    "В остальных сетях": "On other networks",
    "Включать профиль в сетях, которых нет в списке": "Use the profile on networks not in the list",
    "роутер": "router",
    "сейчас": "now",
    "Остальные сети": "Other networks",
    "Пока нет правил": "No rules yet",
    "сначала сохраните профиль": "save a profile first",
    # проверка утечек и сайтов
    "Утечки": "Leaks",
    "Проверить утечки": "Check for leaks",
    "Проверить, не уходят ли DNS и IPv6 мимо VPN": "Check whether DNS and IPv6 bypass the VPN",
    "Проверка утечек": "Leak test",
    "Проверяет, не уходит ли что-то мимо VPN. Проверка идёт маршрутом остальных программ (по режиму).":
        "Checks whether anything bypasses the VPN. The test uses the route of other apps (the mode).",
    "Внешний IP": "External IP",
    "Всё в порядке": "OK",
    "Внимание": "Warning",
    "Утечка": "Leak",
    "Неизвестно": "Unknown",
    "Внешний IP узнать не удалось.": "Could not get the external IP.",
    "Подробная проверка DNS…": "Detailed DNS test…",
    "Узнать, какие DNS-серверы на самом деле видят ваши запросы. Обращается к стороннему сервису bash.ws "
    "(как dnsleaktest.com).":
        "Find out which DNS servers actually see your queries. Uses the third-party service bash.ws "
        "(like dnsleaktest.com).",
    "Проверить снова": "Check again",
    "Спрашиваю bash.ws…": "Asking bash.ws…",
    "Проверка не удалась: {e}": "Check failed: {e}",
    "IPv6 нет: по нему ничего не уходит.": "No IPv6: nothing leaks over it.",
    "IPv6 идёт мимо VPN: адрес {ip} виден из страны {country}.": "IPv6 bypasses the VPN: {ip} is seen from {country}.",
    "IPv6 идёт через VPN ({ip}).": "IPv6 goes via the VPN ({ip}).",
    "IPv6 работает ({ip}, страна {country}). Определить маршрут не удалось: страны VPN и провайдера совпадают "
    "или неизвестны.":
        "IPv6 works ({ip}, {country}). Could not tell the route: the VPN and ISP countries match or are unknown.",
    "На этой системе DNS-серверы не определить. Нажмите «Подробная проверка».":
        "Cannot find the DNS servers on this system. Click “Detailed DNS test”.",
    "Все запросы DNS перехватываются и идут через VPN на {server}.": "All DNS queries are intercepted and go via the VPN to {server}.",
    "DNS-серверы не найдены.": "No DNS servers found.",
    "Утечка DNS: запросы идут мимо VPN на {names}. Провайдер или роутер видят, какие сайты вы открываете.":
        "DNS leak: queries bypass the VPN to {names}. Your ISP or router sees which sites you open.",
    "Маршрут до DNS-серверов не определить: {names}.": "Cannot tell the route to the DNS servers: {names}.",
    "DNS идёт через VPN ({names}).": "DNS goes via the VPN ({names}).",
    "Проверка через bash.ws не удалась: {why}": "bash.ws test failed: {why}",
    "DNS-серверы не определились.": "DNS servers were not detected.",
    "Утечка DNS: имена сайтов разрешает {names}. Провайдер видит, какие сайты вы открываете.":
        "DNS leak: site names are resolved by {names}. Your ISP sees which sites you open.",
    "DNS-серверы: {names}.": "DNS servers: {names}.",
    " Настройка «DNS через VPN» выключена.": " The “DNS via VPN” setting is off.",
    "Проверить сайт": "Check a site",
    "Открывается ли сайт с этого компьютера и каким маршрутом он пойдёт по вашим правилам.":
        "Whether a site opens from this computer and which route it takes under your rules.",
    "например, youtube.com": "e.g. youtube.com",
    "Проверить": "Check",
    "Не похоже на адрес сайта: {v}": "Doesn't look like a site address: {v}",
    "{host}: проверяю…": "{host}: checking…",
    "✓ {host}: открывается, {ms} мс": "✓ {host}: opens, {ms} ms",
    "✕ {host}: не открывается ({why})": "✕ {host}: does not open ({why})",
    "{way}, правило «{rule}» в «Сайты и IP»": "{way}, rule “{rule}” in Sites & IPs",
    "{way} по режиму; программы со своим маршрутом — по нему": "{way} by mode; apps with their own route use it",
    "Адреса: {ips}": "Addresses: {ips}",
    "Сам Happ по своим правилам может пустить сайт напрямую (например, сайты вашей страны).":
        "Happ itself may send the site direct by its own rules (for example, sites of your country).",
    "Маршрут": "Route",
    "домен не найден (DNS)": "domain not found (DNS)",
    "нет ответа (тайм-аут)": "no response (timeout)",
    "нет ответа": "no response",
    "соединение сброшено (похоже на блокировку)": "connection reset (looks like blocking)",
    "соединение отклонено": "connection refused",
    "чужой сертификат (подмена или блокировка)": "wrong certificate (spoofing or blocking)",
    "ошибка TLS (похоже на блокировку)": "TLS error (looks like blocking)",
    "сеть недоступна": "network unreachable",
    "Запросы DNS уходят на публичный DNS в стране провайдера ({names}): возможно, мимо VPN. Провайдер видит, к "
    "какому DNS вы обращаетесь, но не что спрашиваете, если DNS шифрованный.":
        "DNS queries go to a public DNS in your ISP's country ({names}), possibly bypassing the VPN. Your ISP sees "
        "which DNS you use, but not what you ask if the DNS is encrypted.",
    "DNS-серверы ({names}) не из сети VPN. Если это ваш провайдер, это утечка: провайдер видит, какие сайты вы "
    "открываете.":
        "The DNS servers ({names}) are not in the VPN network. If this is your ISP, it is a leak: your ISP sees "
        "which sites you open.",
}
