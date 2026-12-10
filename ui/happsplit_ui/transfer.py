"""Перенос настроек между компьютерами одним файлом (.happsplit).

Файл — JSON: {"format": "happsplit-settings", "version": 1, "platform": "linux", "config": {...},
"profiles": {"Дом": {...}}, "prefs": {"theme": ..., "lang": ...}}. Старый экспорт (просто конфиг) тоже читается.

Сайты переносятся везде. Программы с той же системы — как есть; с другой системы пути не подходят,
поэтому программа ищется среди установленных по имени. Чего нет — попадает в отчёт.
"""
import datetime
import json
import ntpath
import posixpath
import re

FORMAT = "happsplit-settings"
VERSION = 1
EXT = ".happsplit"
PREF_KEYS = ("theme", "lang")
# то, что имеет смысл только на своей системе
PLATFORM_KEYS = {"linux": ("tun", "dns_vpn"), "windows": ("tun", "driver"),
                 "macos": ("dns_vpn", "socks_host", "socks_port")}
MAX_SIZE = 4 * 1024 * 1024


def build(cfg, profiles, prefs, platform, app_version="0.0.0"):
    return {"format": FORMAT, "version": VERSION, "platform": platform, "app_version": app_version,
            "exported": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "config": cfg, "profiles": profiles or {},
            "prefs": {k: prefs[k] for k in PREF_KEYS if k in prefs}}


def dump(bundle):
    return json.dumps(bundle, ensure_ascii=False, indent=2)


def parse(text, platform):
    """Текст файла -> {platform, config, profiles, prefs}. Без «platform» считаем, что файл с этой системы."""
    if len(text) > MAX_SIZE:
        raise ValueError("файл слишком большой")
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError("это не файл настроек Happ Split")
    if not isinstance(data, dict):
        raise ValueError("это не файл настроек Happ Split")
    if data.get("format") == FORMAT:
        if not isinstance(data.get("version"), int) or data["version"] > VERSION:
            raise ValueError("файл из более новой версии Happ Split — обновите программу")
        cfg, profiles, prefs = data.get("config"), data.get("profiles") or {}, data.get("prefs") or {}
        src = data.get("platform") or platform
    elif "apps" in data or "hosts" in data or "mode" in data:  # старый экспорт: один конфиг
        cfg, profiles, prefs, src = data, {}, {}, platform
    else:
        raise ValueError("это не файл настроек Happ Split")
    if not isinstance(cfg, dict) or not isinstance(profiles, dict) or not isinstance(prefs, dict):
        raise ValueError("файл повреждён")
    profiles = {str(k): v for k, v in profiles.items() if isinstance(v, dict)}
    prefs = {k: prefs[k] for k in PREF_KEYS if isinstance(prefs.get(k), str)}
    return {"platform": str(src), "config": cfg, "profiles": profiles, "prefs": prefs,
            "exported": str(data.get("exported", "")) if data.get("format") == FORMAT else ""}


def _norm(s):
    s = str(s).lower()
    for ext in (".exe", ".app", ".desktop", ".appimage"):
        if s.endswith(ext):
            s = s[:-len(ext)]
    return re.sub(r"[^0-9a-zа-яё]", "", s)


def _base(key):
    key = str(key)
    if key.startswith("desktop:"):
        parts = [p for p in re.sub(r"\.desktop$", "", key[len("desktop:"):]).split(".") if p]
        # org.mozilla.firefox -> firefox, org.telegram.desktop -> telegram
        while len(parts) > 1 and parts[-1].lower() in ("desktop", "app", "client", "stable"):
            parts.pop()
        return parts[-1] if parts else ""
    return ntpath.basename(posixpath.basename(key))


def find_app(app, installed):
    """Программа из файла с другой системы -> (имя, ключ) среди установленных или None."""
    names = {n for n in (_norm(app.get("name", "")), _norm(_base(app.get("path", "")))) if len(n) >= 3}
    if not names:
        return None
    best = None
    for item in installed:
        name, key = item[0], item[1]
        cand = {_norm(name), _norm(_base(key))}
        if names & cand:
            return name, key
        if best is None and any(len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a))
                                for a in names for b in cand):
            best = (name, key)
    return best


def adapt(cfg, src_platform, backend, installed):
    """Конфиг из файла -> (конфиг для этой системы, отчёт).

    отчёт: {"same": bool, "apps": найдено, "missing": [имена], "bad_hosts": [строки], "apps_total": всего}.
    """
    same = src_platform == backend.platform
    out = {"enabled": bool(cfg.get("enabled", True)), "mode": cfg.get("mode", "vpn"),
           "apps": [], "hosts": [], "vpn_hosts": []}
    if same:
        for k in PLATFORM_KEYS.get(backend.platform, ()):
            if k in cfg:
                out[k] = cfg[k]
    report = {"same": same, "apps": 0, "missing": [], "bad_hosts": [], "apps_total": 0}
    for field in ("hosts", "vpn_hosts"):
        if field == "vpn_hosts" and not backend.can_vpn_hosts:
            report["bad_hosts"] += [str(h) for h in cfg.get(field) or []]
            continue
        for h in cfg.get(field) or []:
            try:
                h = backend.clean_host(h)
            except (ValueError, TypeError):
                report["bad_hosts"].append(str(h))
                continue
            if h not in out[field]:
                out[field].append(h)
    seen = set()
    for a in cfg.get("apps") or []:
        if not isinstance(a, dict) or not a.get("path"):
            continue
        report["apps_total"] += 1
        rule = {k: a[k] for k in ("route", "killswitch", "require_vpn") if k in a}
        name = str(a.get("name") or _base(a["path"]))
        if same:
            hit = (name, a["path"])
        else:
            hit = find_app(a, installed)
        if hit:
            try:  # путь годится для этой системы?
                backend.validate({"apps": [dict(rule, name=hit[0], path=hit[1])]})
            except (ValueError, KeyError, TypeError):
                hit = None
        if not hit:
            report["missing"].append(name)
            continue
        if hit[1].lower() in seen:
            continue
        seen.add(hit[1].lower())
        out["apps"].append(dict(rule, name=hit[0], path=hit[1]))
        report["apps"] += 1
    report["hosts"], report["vpn_hosts"] = len(out["hosts"]), len(out["vpn_hosts"])
    return out, report


def merge(current, incoming, replace):
    """replace=True — взять настройки из файла целиком; иначе добавить к текущим (текущие правила важнее)."""
    if replace:
        return dict(incoming)
    out = dict(current)
    out["apps"] = list(current.get("apps", []))
    have = {a["path"].lower() for a in out["apps"]}
    for a in incoming["apps"]:
        if a["path"].lower() not in have:
            out["apps"].append(a)
            have.add(a["path"].lower())
    for field in ("hosts", "vpn_hosts"):
        out[field] = list(current.get(field, []))
        for h in incoming.get(field, []):
            if h not in out[field]:
                out[field].append(h)
    return out


def profile_name(name, existing):
    """Имя для профиля из файла, не затирающее свой с тем же именем."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(name)).strip().lstrip(".")[:60] or "Профиль"
    if name not in existing:
        return name
    i = 2
    while f"{name} ({i})" in existing:
        i += 1
    return f"{name} ({i})"
