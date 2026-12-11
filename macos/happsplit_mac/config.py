"""Конфиг Happ Split для macOS: пути, проверка, чтение и запись.

Проверка здесь — граница доверия: хелпер работает от root и строит конфиг sing-box только
из того, что прошло validate(). Сырой конфиг sing-box от окна он не принимает.
"""
import ipaddress
import json
import os
import posixpath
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

# куда ставит install-helper.sh (только root может туда писать)
DATA = "/Library/Application Support/HappSplit"
CFG = os.path.join(DATA, "config.json")
STATUS = os.path.join(DATA, "status.json")
TRAFFIC = os.path.join(DATA, "traffic.json")
SINGBOX_CFG = os.path.join(DATA, "sing-box.json")
LOG = "/Library/Logs/HappSplit/helper.log"
SINGBOX = os.path.join(DATA, "bin", "sing-box")
HELPER = "/Library/PrivilegedHelperTools/org.happsplit.helper"
PLIST = "/Library/LaunchDaemons/org.happsplit.helper.plist"
LABEL = "org.happsplit.helper"
SOCKET = "/var/run/happsplit.sock"

ROUTES = ("default", "direct", "vpn")
MODES = ("vpn", "direct")
DEFAULT_CFG = {"enabled": True, "mode": "vpn", "dns_vpn": True, "socks_host": "127.0.0.1", "socks_port": 0,
               "apps": [], "hosts": [], "vpn_hosts": []}

LABEL_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
# абсолютный путь без управляющих символов, кавычек и «..»
PATH_RE = re.compile(r"^/[^\x00-\x1f\"\\]{1,1000}$")
# то, что нельзя пускать через VPN или под kill switch: сам Happ (петля), системный DNS, хелпер
DENY_NAMES = {"happ.app", "sing-box", "mdnsresponder", "org.happsplit.helper", "happsplit.app", "launchd",
              "configd", "kernel_task"}


def clean_host(v):
    """IPv4/IPv6, подсеть, домен или *.домен."""
    v = str(v).strip().lower()
    if v.startswith("*."):
        base = v[2:] if LABEL_RE.match(v[2:]) else clean_host(v[2:])  # *.ru — вся зона
        if _is_ip(base):
            raise ValueError(f"маска *. только для доменов: {v!r}")
        return "*." + base
    if _is_ip(v):
        try:
            return str(ipaddress.ip_network(v, strict=False))
        except ValueError:
            raise ValueError(f"неверный IP/подсеть: {v!r}")
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split(":")[0]
    labels = v.split(".")
    if len(v) > 253 or len(labels) < 2 or not all(LABEL_RE.match(x) for x in labels):
        raise ValueError(f"неверный хост: {v!r} (нужен IP, подсеть или домен)")
    return v


def _is_ip(v):
    return bool(re.match(r"^[0-9./]+$", v)) or (":" in v and bool(re.match(r"^[0-9a-f:./]+$", v)))


def clean_app(v):
    """Программа = путь к пакету .app (правило ловит все его процессы) или к исполняемому файлу."""
    v = str(v).strip()
    if v.endswith("/") and len(v) > 1:
        v = v.rstrip("/")
    if not PATH_RE.match(v) or "/../" in v + "/" or "/./" in v + "/":
        raise ValueError(f"нужен полный путь к программе: {v!r}")
    v = posixpath.normpath(v)
    if posixpath.basename(v).lower() in DENY_NAMES:
        raise ValueError(f"это сам VPN или системная служба, её нельзя настраивать: {v}")
    return v


def app_name(path):
    base = posixpath.basename(path)
    return base[:-4] if base.lower().endswith(".app") else base


def validate(cfg):
    if not isinstance(cfg, dict):
        raise ValueError("конфиг должен быть объектом")
    out = dict(DEFAULT_CFG)
    out["enabled"] = bool(cfg.get("enabled", True))
    out["dns_vpn"] = bool(cfg.get("dns_vpn", True))
    out["mode"] = cfg.get("mode", "vpn")
    if out["mode"] not in MODES:
        raise ValueError("неверный режим")
    host = str(cfg.get("socks_host", DEFAULT_CFG["socks_host"])).strip()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"адрес SOCKS Happ должен быть IP: {host!r}")
    if not ip.is_loopback and not ip.is_private:
        raise ValueError("SOCKS Happ должен быть на этом компьютере или в локальной сети")
    out["socks_host"] = str(ip)
    try:
        port = int(cfg.get("socks_port", DEFAULT_CFG["socks_port"]))
    except (TypeError, ValueError):
        raise ValueError("неверный порт SOCKS")
    if not 0 <= port <= 65535:  # 0 — найти порт Happ автоматически
        raise ValueError("неверный порт SOCKS")
    out["socks_port"] = port
    apps, seen = [], set()
    for a in cfg.get("apps", []):
        p = clean_app(a["path"])
        route = a.get("route", "default")
        if route not in ROUTES:
            raise ValueError(f"неверный маршрут у {p}")
        need = bool(a.get("require_vpn", False))
        if need:  # на macOS «только с VPN» = через VPN + kill switch (запуск не перехватываем)
            route = "vpn"
        ks = (bool(a.get("killswitch", False)) or need) and route != "direct"
        if p.lower() not in seen:
            seen.add(p.lower())
            apps.append({"path": p, "name": str(a.get("name") or app_name(p))[:100],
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


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def load_cfg(path=CFG):
    try:
        return validate(load_json(path, DEFAULT_CFG))
    except (ValueError, KeyError, TypeError, AttributeError):
        return dict(DEFAULT_CFG)
