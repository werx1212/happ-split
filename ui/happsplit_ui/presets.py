"""Шаблоны в один клик и подсказки при добавлении программ."""
import re

PRESETS = [
    {
        "id": "banks",
        "title": {"ru": "Банки и госуслуги напрямую", "en": "Banks & government sites direct"},
        "desc": {"ru": "Многие российские банки и госсайты не открываются или блокируют вход через VPN.",
                 "en": "Many Russian banks and government sites block VPN connections."},
        "hosts": ["*.gosuslugi.ru", "*.nalog.gov.ru", "*.mos.ru", "*.sberbank.ru", "*.sber.ru", "*.tbank.ru",
                  "*.tinkoff.ru", "*.vtb.ru", "*.alfabank.ru", "*.raiffeisen.ru", "*.gazprombank.ru",
                  "*.pochtabank.ru", "*.sovcombank.ru", "*.nspk.ru", "*.cbr.ru"],
        "apps": [],
    },
    {
        "id": "ru_services",
        "title": {"ru": "Российские сервисы напрямую", "en": "Russian services direct"},
        "desc": {"ru": "Яндекс, VK, маркетплейсы и стриминги работают быстрее и без капчи напрямую.",
                 "en": "Yandex, VK, marketplaces and streaming work faster without captchas when direct."},
        "hosts": ["*.yandex.ru", "*.yandex.net", "*.ya.ru", "*.yastatic.net", "*.vk.com", "*.vk.ru",
                  "*.userapi.com", "*.mail.ru", "*.ok.ru", "*.ozon.ru", "*.wildberries.ru", "*.wb.ru",
                  "*.avito.ru", "*.kinopoisk.ru", "*.rutube.ru", "*.dzen.ru", "*.2gis.ru", "*.hh.ru"],
        "apps": [{"match": r"yandex|яндекс|vk ?messenger|vkplay", "route": "direct"}],
    },
    {
        "id": "foreign_vpn",
        "title": {"ru": "Зарубежные сервисы через VPN", "en": "Foreign services via VPN"},
        "desc": {"ru": "YouTube, ChatGPT, Instagram, X и другие — через VPN, даже если браузер или режим идут "
                       "напрямую. Удобно с режимом «Всё напрямую».",
                 "en": "YouTube, ChatGPT, Instagram, X and others via VPN even when the browser or mode is direct. "
                       "Handy with “Everything direct”."},
        "hosts": [],
        "vpn_hosts": ["*.youtube.com", "*.googlevideo.com", "*.ytimg.com", "*.youtu.be", "*.ggpht.com",
                      "*.openai.com", "*.chatgpt.com", "*.oaistatic.com", "*.oaiusercontent.com",
                      "*.claude.ai", "*.anthropic.com", "*.instagram.com", "*.cdninstagram.com",
                      "*.facebook.com", "*.fbcdn.net", "*.x.com", "*.twitter.com", "*.twimg.com",
                      "*.discord.com", "*.discord.gg", "*.discordapp.com", "*.discordapp.net",
                      "*.linkedin.com", "*.medium.com", "*.soundcloud.com"],
        "apps": [],
    },
    {
        "id": "games",
        "title": {"ru": "Игры напрямую", "en": "Games direct"},
        "desc": {"ru": "Напрямую меньше пинг, и античиты не ругаются на VPN.",
                 "en": "Lower ping, and anti-cheats don't complain about the VPN."},
        "hosts": [],
        "apps": [{"match": r"steam|lutris|heroic|minecraft|sober|roblox|epic games|battle\.net|riot|"
                           r"ubisoft|ea app|origin|gog|itch|prism ?launcher|bottles|faceit|wargaming|lesta",
                  "route": "direct"}],
    },
    {
        "id": "messengers",
        "title": {"ru": "Мессенджеры через VPN", "en": "Messengers via VPN"},
        "desc": {"ru": "Telegram, Discord, WhatsApp и другие — через VPN с kill switch: если VPN упадёт, "
                       "переписка не уйдёт мимо него.",
                 "en": "Telegram, Discord, WhatsApp and others via VPN with kill switch."},
        "hosts": [],
        "apps": [{"match": r"telegram|ayugram|kotatogram|64gram|discord|vesktop|whatsapp|signal|element|"
                           r"slack|zoom|skype|viber", "route": "vpn", "killswitch": True}],
    },
    {
        "id": "torrents",
        "title": {"ru": "Торренты напрямую", "en": "Torrents direct"},
        "desc": {"ru": "Многие VPN запрещают или режут торренты — пустите их напрямую.",
                 "en": "Many VPNs forbid or throttle torrents — send them direct."},
        "hosts": [],
        "apps": [{"match": r"qbittorrent|transmission|deluge|ktorrent|fragments|utorrent|bittorrent|tixati|"
                           r"motrix|aria2", "route": "direct"}],
    },
]

HINTS = [
    (r"steam|lutris|heroic|minecraft|sober|roblox|epic games|battle\.net|riot|faceit|wargaming|lesta",
     "direct", {"ru": "Игры обычно лучше пускать напрямую — так меньше пинг.",
                "en": "Games usually work better direct — lower ping."}),
    (r"qbittorrent|transmission|deluge|ktorrent|fragments|utorrent|bittorrent|tixati|motrix",
     "direct", {"ru": "Торренты лучше напрямую: многие VPN их запрещают или режут скорость.",
                "en": "Torrents are better direct: many VPNs forbid or throttle them."}),
    (r"telegram|ayugram|kotatogram|discord|vesktop|whatsapp|signal|element",
     "vpn", {"ru": "Мессенджеры удобно держать через VPN с kill switch.",
             "en": "Messengers are best via VPN with kill switch."}),
    (r"sber|сбер|tinkoff|t-?bank|vtb|втб|alfa|альфа|госуслуг|gosuslugi",
     "direct", {"ru": "Банковские программы часто не работают через VPN — лучше напрямую.",
                "en": "Banking apps often fail via VPN — better direct."}),
    (r"yandex|яндекс|vk ?messenger",
     "direct", {"ru": "Сервисы Яндекса и VK быстрее напрямую.", "en": "Yandex and VK are faster direct."}),
]


def text(d, lang):
    return d.get(lang) or d.get("ru")


def match_apps(preset, installed):
    """installed: [(имя, ключ, ...)] -> [(имя, ключ, правило)]."""
    out = []
    for rule in preset["apps"]:
        rx = re.compile(rule["match"], re.I)
        for item in installed:
            name, key = item[0], item[1]
            if rx.search(name) or rx.search(key.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]):
                out.append((name, key, rule))
    return out


def hint_for(name, key=""):
    """-> (рекомендуемый маршрут, текст по языкам) или None."""
    hay = f"{name} {key}"
    for rx, route, txt in HINTS:
        if re.search(rx, hay, re.I):
            return route, txt
    return None
