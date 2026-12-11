"""Автопрофили: при смене сети включается профиль, привязанный к этой сети. Без Qt.

Сеть узнаётся по роутеру: MAC-адрес шлюза по умолчанию (не туннеля). Он одинаков для Wi-Fi и кабеля
одного роутера, виден на всех ОС без особых прав (имя Wi-Fi на macOS без доступа к геопозиции скрыто).
Имя сети (SSID или имя подключения) хранится только для показа.

В конфиге: cfg["auto"] = {"rules": [{net, label, profile, cfg}], "other": {profile, cfg} или нет}.
В правиле лежит копия профиля: переключает служба от root, а профили лежат в папке пользователя.
Профиль включается только при смене сети, поэтому ручные правки в той же сети не перетираются.
"""
import json
import re

MAX_RULES = 30
NET_RE = re.compile(r"^gw:[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")
OTHER = "*"


def net_key(mac):
    """MAC шлюза в любом виде (aa-bb-…, a:b:c:…) -> «gw:aa:bb:cc:dd:ee:ff» или None."""
    parts = re.split(r"[:-]", str(mac or "").strip().lower())
    if len(parts) != 6 or not all(re.fullmatch(r"[0-9a-f]{1,2}", p) for p in parts):
        return None
    parts = [p.zfill(2) for p in parts]
    if parts in (["00"] * 6, ["ff"] * 6):
        return None
    return "gw:" + ":".join(parts)


def strip(cfg):
    """Конфиг без автопрофилей (так хранится профиль)."""
    return {k: v for k, v in (cfg or {}).items() if k != "auto"}


def clean(auto, validate):
    """Проверить блок автопрофилей. validate — проверка конфига этой ОС (для копий профилей).
    -> {} (нет правил) или {"rules": [...], "other": ... }."""
    if not auto:
        return {}
    if not isinstance(auto, dict):
        raise ValueError("неверные автопрофили")

    def prof(r):
        name = str(r.get("profile") or "").strip()[:100]
        if not name:
            raise ValueError("у автопрофиля нет имени профиля")
        return name, validate(strip(r.get("cfg") or {}))
    rules, seen = [], set()
    for r in (auto.get("rules") or [])[:MAX_RULES]:
        net = str(r.get("net") or "")
        if not NET_RE.match(net):
            raise ValueError(f"неверная сеть в автопрофиле: {net!r}")
        if net in seen:
            continue
        seen.add(net)
        name, c = prof(r)
        rules.append({"net": net, "label": str(r.get("label") or "")[:100], "profile": name, "cfg": c})
    out = {"rules": rules} if rules else {}
    if auto.get("other"):
        name, c = prof(auto["other"])
        out["other"] = {"profile": name, "cfg": c}
    return out


def same(a, b):
    return json.dumps(strip(a), sort_keys=True) == json.dumps(strip(b), sort_keys=True)


def target(auto, net):
    """Какое правило для сети. -> правило или None."""
    if not auto or not net:
        return None
    for r in auto.get("rules", []):
        if r["net"] == net:
            return r
    return auto.get("other")


def decide(cfg, net, state):
    """Решить, что делать при опросе сети.

    cfg — действующий конфиг (с блоком auto), net — {"key", "label"} или None (сети нет),
    state — что было в прошлый раз ({"net": ключ, ...}).
    -> (новое состояние или None — не менять, новый конфиг или None — не переключать)."""
    auto = (cfg or {}).get("auto") or {}
    if not auto or not net or not net.get("key"):
        return None, None  # нет правил или сеть пропала (переподключение) — ничего не трогаем
    if (state or {}).get("net") == net["key"]:
        return None, None  # та же сеть: ручные правки не перетираем
    rule = target(auto, net["key"])
    new_state = {"net": net["key"], "label": net.get("label") or "", "profile": rule["profile"] if rule else None}
    if not rule or same(rule["cfg"], cfg):
        return new_state, None
    new = dict(strip(rule["cfg"]))
    new["auto"] = auto
    return new_state, new


def bind(cfg, net, profile, profile_cfg):
    """Привязать профиль к сети (net: {"key", "label"} или None — «остальные сети»). -> новый cfg."""
    auto = dict((cfg or {}).get("auto") or {})
    snap = strip(profile_cfg)
    if net is None:
        auto["other"] = {"profile": profile, "cfg": snap}
    else:
        rules = [r for r in auto.get("rules", []) if r["net"] != net["key"]]
        rules.append({"net": net["key"], "label": net.get("label") or "", "profile": profile, "cfg": snap})
        auto["rules"] = rules
    return dict(cfg, auto=auto)


def unbind(cfg, net_key):
    """Убрать правило сети (OTHER — правило «остальные сети»)."""
    auto = dict((cfg or {}).get("auto") or {})
    if net_key == OTHER:
        auto.pop("other", None)
    else:
        auto["rules"] = [r for r in auto.get("rules", []) if r["net"] != net_key]
    if not auto.get("rules"):
        auto.pop("rules", None)
    return dict(cfg, auto=auto) if auto else strip(cfg)


def profile_saved(cfg, name, profile_cfg):
    """Профиль пересохранили: обновить его копии в правилах. -> (cfg, изменилось ли)."""
    auto = (cfg or {}).get("auto")
    if not auto:
        return cfg, False
    snap = strip(profile_cfg)
    changed = False
    auto = json.loads(json.dumps(auto))
    for r in auto.get("rules", []) + ([auto["other"]] if auto.get("other") else []):
        if r["profile"] == name and not same(r["cfg"], snap):
            r["cfg"] = snap
            changed = True
    return dict(cfg, auto=auto), changed


def profile_deleted(cfg, name):
    """Профиль удалили: убрать его правила. -> (cfg, изменилось ли)."""
    auto = (cfg or {}).get("auto")
    if not auto:
        return cfg, False
    out = cfg
    for r in auto.get("rules", []):
        if r["profile"] == name:
            out = unbind(out, r["net"])
    if (auto.get("other") or {}).get("profile") == name:
        out = unbind(out, OTHER)
    return out, out is not cfg


# ---------- разбор вывода системных команд ----------

def mac_from_ip_neigh(text):
    """Вывод «ip -j neigh show <шлюз>» -> MAC или None."""
    try:
        for n in json.loads(text or "[]"):
            if n.get("lladdr") and "FAILED" not in (n.get("state") or []):
                return n["lladdr"]
    except (ValueError, AttributeError, TypeError):
        pass
    return None


def mac_from_arp(text):
    """Вывод arp (macOS «? (192.168.1.1) at a:b:c:d:e:f on en0», Linux /proc/net/arp) -> MAC или None."""
    m = re.search(r"\b([0-9a-fA-F]{1,2}(?::[0-9a-fA-F]{1,2}){5})\b", text or "")
    return m.group(1) if m else None


def ssid_from_summary(text):
    """macOS «ipconfig getsummary en0» -> имя Wi-Fi или None (скрытое системой — тоже None)."""
    m = re.search(r"^\s*SSID\s*:\s*(.+?)\s*$", text or "", re.M)
    if not m or m.group(1).startswith("<"):
        return None
    return m.group(1)


def describe(net):
    """Подпись сети для окна: имя или «роутер aa:bb:…»."""
    if not net:
        return ""
    if net.get("label"):
        return net["label"]
    return "роутер " + net.get("key", "")[3:]
