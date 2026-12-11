"""Конфиг Happ Split для Windows: чтение, проверка, сохранение."""
import ipaddress
import json
import ntpath
import os
import re
import tempfile

try:
    from happsplit_ui import autoprofile as AP
except ImportError:  # из исходников: общий код окна лежит в ../../ui
    import sys as _sys
    _sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ui"))
    try:
        from happsplit_ui import autoprofile as AP
    except ImportError:  # сборка без общего кода (не должно быть): автопрофили просто не работают
        AP = None

DATA = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "HappSplit")
CFG = os.path.join(DATA, "config.json")
STATE = os.path.join(DATA, "state.json")
STATUS = os.path.join(DATA, "status.json")
AUTO_STATE = os.path.join(DATA, "auto.json")
TRAFFIC = os.path.join(DATA, "traffic.json")
LOG = os.path.join(DATA, "happsplit.log")
# запускатель «только с VPN» лежит там, куда пишет только администратор: на него указывает реестр IFEO
PROGRAM_DIR = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "HappSplit")
LAUNCHER = os.path.join(PROGRAM_DIR, "HappSplit-Launch.exe")

ROUTES = ("default", "direct", "vpn")
MODES = ("vpn", "direct")
DEFAULT_CFG = {"enabled": True, "mode": "vpn", "driver": False, "tun": "", "apps": [], "hosts": [], "vpn_hosts": []}

LABEL_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
# C:\...\app.exe или \\server\share\app.exe; без кавычек и управляющих символов
EXE_RE = re.compile(r'^(?:[A-Za-z]:\\|\\\\)[^"<>|?*\x00-\x1f]+\.exe$', re.I)
ALIAS_RE = re.compile(r"^[^\"'`$\x00-\x1f]{0,128}$")
# то, что нельзя ограничивать kill switch'ем или пускать мимо VPN — сломает систему или сам Happ
DENY = {"svchost.exe", "lsass.exe", "services.exe", "wininit.exe", "winlogon.exe", "csrss.exe",
        "smss.exe", "system", "explorer.exe", "happ.exe", "xray.exe", "sing-box.exe", "happsplit.exe"}


def clean_host(v):
    """IPv4, подсеть IPv4, домен или *.домен."""
    v = str(v).strip().lower()
    if v.startswith("*."):
        base = clean_host(v[2:])
        if re.match(r"^[0-9./]+$", base):
            raise ValueError(f"маска *. только для доменов: {v!r}")
        return "*." + base
    if re.match(r"^[0-9./]+$", v):
        try:
            return str(ipaddress.ip_network(v, strict=False))
        except ValueError:
            raise ValueError(f"неверный IP/подсеть: {v!r}")
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split(":")[0]
    labels = v.split(".")
    if len(v) > 253 or len(labels) < 2 or not all(LABEL_RE.match(x) for x in labels):
        raise ValueError(f"неверный хост: {v!r} (нужен IPv4, подсеть или домен)")
    return v


def clean_exe(v):
    v = str(v).strip().replace("/", "\\")
    if not EXE_RE.match(v) or "\\..\\" in v:
        raise ValueError(f"нужен полный путь к .exe: {v!r}")
    if ntpath.basename(v).lower() in DENY:
        raise ValueError(f"это системная программа или сам VPN, её нельзя настраивать: {v}")
    return v


def validate(cfg):
    out = dict(DEFAULT_CFG)
    out["enabled"] = bool(cfg.get("enabled", True))
    out["driver"] = bool(cfg.get("driver", False))
    out["mode"] = cfg.get("mode", "vpn")
    if out["mode"] not in MODES:
        raise ValueError("неверный режим")
    out["tun"] = str(cfg.get("tun", "") or "")
    if not ALIAS_RE.match(out["tun"]):
        raise ValueError("неверное имя интерфейса туннеля")
    apps, seen = [], set()
    for a in cfg.get("apps", []):
        p = clean_exe(a["path"])
        route = a.get("route", "default")
        if route not in ROUTES:
            raise ValueError(f"неверный маршрут у {p}")
        need = bool(a.get("require_vpn", False))
        if need:  # «только с VPN» = через VPN + kill switch + не запускать без туннеля
            route = "vpn"
        ks = (bool(a.get("killswitch", False)) or need) and route != "direct"
        if p.lower() not in seen:
            seen.add(p.lower())
            apps.append({"path": p, "name": str(a.get("name") or ntpath.basename(p))[:100],
                         "route": route, "killswitch": ks, "require_vpn": need})
    out["apps"] = apps
    hosts = []
    for h in cfg.get("hosts", []):
        h = clean_host(h)
        if h not in hosts:
            hosts.append(h)
    out["hosts"] = hosts
    # сайты «через VPN» — для любых программ, даже идущих напрямую (адрес в обоих списках — напрямую)
    vpn_hosts = []
    for h in cfg.get("vpn_hosts", []):
        h = clean_host(h)
        if h not in vpn_hosts and h not in hosts:
            vpn_hosts.append(h)
    out["vpn_hosts"] = vpn_hosts
    auto = AP.clean(cfg.get("auto"), validate) if AP else None
    if auto:
        out["auto"] = auto
    return out


def needs_driver(cfg):
    """Что без драйвера не сделать: маршрут «напрямую» для приложения и режим «всё напрямую»."""
    return cfg["mode"] == "direct" or any(a["route"] == "direct" for a in cfg["apps"])


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_cfg():
    try:
        return validate(load_json(CFG, DEFAULT_CFG))
    except (ValueError, KeyError, TypeError, AttributeError):
        return dict(DEFAULT_CFG)
