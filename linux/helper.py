#!/usr/bin/env python3
"""happsplit helper — применяет правила раздельного туннелирования поверх Happ (TUN).

Команды:
  apply <config.json>   (root) сохранить конфиг, обновить обёртки приложений, применить правила
  refresh [--offline]   (root) заново применить правила, переразрешить домены, обновить шлюз
                        --offline: не разрешать домены (берётся кэш) — для запуска при загрузке
  off                   (root) снять все правила (обёртки приложений остаются)
  uninstall             (root) снять правила и убрать обёртки (перед удалением пакета)
  render [config.json]  показать, какие правила nft будут применены (без root, ничего не меняет)
  status                показать состояние в JSON
  check-host <хост>     проверить хост (для окна настройки)
  check                 внешний IP для каждого маршрута (без root, запрос к cloudflare.com/cdn-cgi/trace)
  myip                  (служебная) внешний IP текущего процесса в JSON
  network               текущая сеть (по роутеру) для автопрофилей, в JSON
  group-of <path>       (служебная) какая группа у приложения — для скрипта launch
  update <папка> <файл> (root) поставить скачанное окном обновление (подпись проверяется заново)
"""
import grp
import ipaddress
import json
import os
import pwd
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import urllib.request

# общая логика автопрофилей (happsplit_ui/autoprofile.py, без Qt): при установке лежит рядом,
# в исходниках — в ../ui
_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.join(_HERE, "..", "ui")):
    if os.path.isfile(os.path.join(_p, "happsplit_ui", "autoprofile.py")):
        if _p not in sys.path:
            sys.path.insert(0, _p)
        break
from happsplit_ui import autoprofile as AP  # noqa: E402

ETC = "/etc/happsplit"
CFG = ETC + "/config.json"
STATE = "/var/lib/happsplit"
LIB = "/usr/local/lib/happsplit"

MARK = "0x100"
RT_TABLE = "100"
RULE_PRIO = "100"

# (маршрут, kill switch) -> системная группа. Для «напрямую» kill switch не имеет смысла.
GROUPS = {("direct", False): "vpndirect", ("direct", True): "vpndirect",
          ("vpn", False): "vpnforce", ("vpn", True): "vpnonly",
          ("default", True): "vpnautoks"}
ALL_GROUPS = sorted(set(GROUPS.values()))
# Класс приложения теперь задаётся не группой (она ломала доступ к файлам через портал документов),
# а systemd-ячейкой (cgroup) пользователя: launch запускает программу в happsplit<класс>.slice.
SLICES = {"vpndirect": "happsplitdirect.slice", "vpnforce": "happsplitforce.slice",
          "vpnonly": "happsplitonly.slice", "vpnautoks": "happsplitautoks.slice"}
CGROOT = "/sys/fs/cgroup"
ROUTES = ("default", "direct", "vpn")
MODES = ("vpn", "direct")

PRIVATE = ("10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, "
           "172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4, 255.255.255.255")

# DNS: системный резолвер (systemd-resolved) по умолчанию спрашивает роутер/провайдера мимо VPN.
# С опцией dns_vpn его запросы перенаправляются на DNS_SERVER через туннель.
RESOLVER_USER = "systemd-resolve"
DNS_SERVER = "1.1.1.1"

PATH_RE = re.compile(r"^/[A-Za-z0-9._+@/-]+$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,15}$")
LABEL_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
# приложение из меню (Flatpak, Snap, AppImage): маршрут задаётся через ярлык, без обёртки файла
DESKTOP_RE = re.compile(r"^desktop:[A-Za-z0-9._-]{1,200}\.desktop$")
RUN = "/run/happsplit"
# то, что нельзя оборачивать — сломает систему или сам happsplit (launch вызывает id, sg, python3)
DENY = {"sh", "bash", "dash", "zsh", "fish", "ksh", "csh", "tcsh", "busybox",
        "sudo", "su", "pkexec", "sg", "newgrp", "id", "printf", "env", "login", "setpriv",
        "systemctl", "systemd-run", "dpkg", "dpkg-divert", "apt", "apt-get", "groupadd", "usermod",
        "nft", "ip", "iptables", "Happ", "happd", "xray", "sing-box", "nm-dispatcher",
        "flatpak", "snap", "bwrap"}
DENY_RE = re.compile(r"^(python|perl|ruby|php|lua|node|bash|sh)[0-9.]*$")
DENY_DIRS = ("/usr/sbin/", "/sbin/", "/etc/", "/boot/", "/usr/lib/systemd/", LIB + "/")

DEFAULT_CFG = {"enabled": True, "mode": "vpn", "tun": "happ-xray", "dns_vpn": True,
               "apps": [], "hosts": [], "vpn_hosts": []}

# старый формат: category -> (route, killswitch)
OLD_CATS = {"default": ("default", False), "direct": ("direct", False),
            "vpn": ("vpn", False), "ks": ("vpn", True)}


# ---------- утилиты ----------

def run(cmd, check=True):
    return subprocess.run(cmd, check=check, text=True, capture_output=True)


def die(msg):
    print("Ошибка: " + msg, file=sys.stderr)
    sys.exit(1)


def need_root():
    if os.geteuid() != 0:
        die("нужны права root (запустите через pkexec или sudo)")


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# ---------- проверка конфига ----------

def clean_host(v):
    """IPv4, подсеть IPv4, домен или *.домен (домен со всеми поддоменами)."""
    v = v.strip().lower()
    if v.startswith("*."):
        base = clean_host(v[2:])
        if re.match(r"^[0-9./]+$", base):
            raise ValueError(f"маска *. только для доменов: {v!r}")
        return "*." + base
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0] if not re.match(r"^[0-9./]+$", v) else v
    if re.match(r"^[0-9./]+$", v):
        try:
            net = ipaddress.ip_network(v, strict=False)
        except ValueError:
            raise ValueError(f"неверный IP/подсеть: {v!r}")
        return str(net)
    v = v.split(":")[0]
    labels = v.split(".")
    if len(v) > 253 or len(labels) < 2 or not all(LABEL_RE.match(x) for x in labels):
        raise ValueError(f"неверный хост: {v!r} (нужен IPv4, подсеть или домен)")
    return v


def clean_path(v):
    v = v.strip()
    if v.startswith("desktop:"):
        if not DESKTOP_RE.match(v):
            raise ValueError(f"недопустимый ярлык: {v!r}")
        return v
    if not PATH_RE.match(v) or "/../" in v or v.endswith("/.."):
        raise ValueError(f"недопустимый путь: {v!r}")
    if os.path.basename(v) in DENY or v.startswith(LIB):
        raise ValueError(f"это приложение нельзя оборачивать: {v}")
    return v


def is_our_wrapper(path):
    try:
        with open(path, "rb") as f:
            return b"happsplit wrapper" in f.read(200)
    except OSError:
        return False


def check_wrappable(path):
    """Строгая проверка перед новой обёрткой: смотрим на настоящий файл, а не только на имя."""
    real = os.path.realpath(path)
    for p in (path, real):
        name = os.path.basename(p)
        if name in DENY or DENY_RE.match(name):
            raise ValueError(f"это системная программа, её нельзя оборачивать: {path}")
        if p.startswith(DENY_DIRS):
            raise ValueError(f"файлы из {os.path.dirname(p)} оборачивать нельзя: {path}")
    try:
        st = os.stat(real)
    except OSError:
        raise ValueError(f"файл не найден: {path}")
    if not stat.S_ISREG(st.st_mode) or not st.st_mode & 0o111:
        raise ValueError(f"это не исполняемый файл: {path}")
    if st.st_mode & (stat.S_ISUID | stat.S_ISGID):
        raise ValueError(f"у файла есть setuid/setgid, его нельзя оборачивать: {path}")


def validate(cfg):
    out = dict(DEFAULT_CFG)
    out["enabled"] = bool(cfg.get("enabled", True))
    out["dns_vpn"] = bool(cfg.get("dns_vpn", True))
    out["mode"] = cfg.get("mode", "vpn")
    if out["mode"] not in MODES:
        raise ValueError("неверный режим")
    out["tun"] = cfg.get("tun", "happ-xray")
    if not IFACE_RE.match(out["tun"]):
        raise ValueError("неверное имя TUN-интерфейса")
    apps, seen = [], set()
    for a in cfg.get("apps", []):
        p = clean_path(a["path"])
        if "category" in a and "route" not in a:
            route, ks = OLD_CATS.get(a["category"], ("default", False))
        else:
            route, ks = a.get("route", "default"), bool(a.get("killswitch", False))
        if route not in ROUTES:
            raise ValueError(f"неверный маршрут у {p}")
        need = bool(a.get("require_vpn", False))
        if need:
            # «только с VPN» = через VPN + kill switch + не запускать без туннеля
            route, ks = "vpn", True
        if route == "direct":
            ks = False
        if p not in seen:
            seen.add(p)
            apps.append({"path": p, "name": str(a.get("name", os.path.basename(p)))[:100],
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
    auto = AP.clean(cfg.get("auto"), validate)
    if auto:
        out["auto"] = auto
    return out


# ---------- сеть ----------

def detect_wan(tun):
    """Физический интерфейс и шлюз (default-маршрут не через TUN)."""
    try:
        routes = json.loads(run(["ip", "-j", "-4", "route", "show", "default"]).stdout or "[]")
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None, None
    best = None
    for r in routes:
        if r.get("dev") != tun and r.get("gateway"):
            if best is None or r.get("metric", 0) < best.get("metric", 0):
                best = r
    return (best["dev"], best["gateway"]) if best else (None, None)


def current_network(tun):
    """Сеть по роутеру: {"key": "gw:<MAC шлюза>", "label": имя подключения, "iface"} или None."""
    wan, gw = detect_wan(tun)
    if not wan or not gw:
        return None
    mac = None
    for attempt in range(3):
        try:
            mac = AP.mac_from_ip_neigh(run(["ip", "-j", "neigh", "show", gw, "dev", wan], check=False).stdout)
        except OSError:
            return None
        if mac or attempt == 2:
            break
        try:  # шлюза нет в таблице соседей: пакет на него заставит систему спросить его MAC
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(b"", (gw, 9))
        except OSError:
            pass
        __import__("time").sleep(0.4)
    key = AP.net_key(mac)
    if not key:
        return None
    label = wan
    try:
        for line in run(["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"], check=False) \
                .stdout.splitlines():
            name, _, dev = line.rpartition(":")
            if dev == wan and name:
                label = name.replace("\\:", ":")
                break
    except OSError:
        pass
    return {"key": key, "label": label, "iface": wan}


AUTO_STATE = STATE + "/auto.json"


def auto_step(cfg):
    """Автопрофиль при смене сети. -> новый конфиг (переключить) или None."""
    if not cfg.get("auto") or not cfg["enabled"]:
        return None
    net = current_network(cfg["tun"])
    state, new = AP.decide(cfg, net, load_json(AUTO_STATE, {}))
    if state is not None:
        state["time"] = int(__import__("time").time())
        state["switched"] = new is not None
        save_json(AUTO_STATE, state)
    if new is not None:
        print(f"Сеть «{AP.describe(net)}»: включаю профиль «{state['profile']}».")
    return new


def resolve_hosts(hosts, offline=False, cache_name="resolved.json"):
    """Список хостов -> множество элементов nft (IP/подсети). Домены разрешаются в IPv4."""
    root = os.geteuid() == 0
    cache = load_json(STATE + "/" + cache_name, {}) if root else {}
    out, new_cache = set(), {}
    for h in hosts:
        if re.match(r"^[0-9./]+$", h):
            out.add(h)
            continue
        ips = set()
        if not offline:
            try:
                for ai in socket.getaddrinfo(h.removeprefix("*."), None, socket.AF_INET, socket.SOCK_STREAM):
                    ips.add(ai[4][0])
            except OSError:
                pass
        ips = sorted(ips) or cache.get(h, [])  # не разрешилось — берём прошлый результат
        new_cache[h] = ips
        out.update(ip + "/32" for ip in ips)
    if root and not offline:
        save_json(STATE + "/" + cache_name, new_cache)
    return out


def gid(name):
    try:
        return grp.getgrnam(name).gr_gid
    except KeyError:
        return None


def uid(name):
    try:
        return pwd.getpwnam(name).pw_uid
    except KeyError:
        return None


# ---------- ячейки (cgroup) приложений ----------

def cgroup_targets():
    """-> {(класс, уровень): {путь cgroup}}.

    Уровень 4 — наши ячейки user.slice/user-UID.slice/user@UID.service/happsplit*.slice (всё внутри них).
    Уровень 5 — ячейки Flatpak-приложений (app-flatpak-*.scope): flatpak сам переносит программу туда,
    поэтому их находим по метке HAPPSPLIT_CLASS в окружении процесса.
    """
    out = {}
    base = os.path.join(CGROOT, "user.slice")
    try:
        users = [d for d in os.listdir(base) if re.match(r"^user-\d+\.slice$", d)]
    except OSError:
        users = []
    for u in users:
        uid_ = u[5:-6]
        for cls, sl in SLICES.items():
            rel = f"user.slice/{u}/user@{uid_}.service/{sl}"
            if os.path.isdir(os.path.join(CGROOT, rel)):
                out.setdefault((cls, 4), set()).add(rel)
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        pids = []
    for pid in pids:
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                cg = f.read().strip().split("::", 1)[-1].lstrip("/")
        except OSError:
            continue
        parts = cg.split("/")
        if len(parts) < 5 or not parts[4].startswith("app-flatpak-") or not parts[4].endswith(".scope"):
            continue
        try:
            with open(f"/proc/{pid}/environ", "rb") as f:
                m = re.search(rb"(?:^|\0)HAPPSPLIT_CLASS=([a-z]+)", f.read())
        except OSError:
            continue
        if m and m.group(1).decode() in SLICES:
            out.setdefault((m.group(1).decode(), 5), set()).add("/".join(parts[:5]))
    return out


def cg_set(cls, level):
    return f"cg_{cls}_{level}"


_cg_known = set()
_cg_full = 0.0


def sync_cgroups(force=False):
    """Добавить найденные ячейки в наборы nft (обеих таблиц). Ошибки (ячейка уже исчезла) пропускаем."""
    global _cg_full
    import time as _t
    now = _t.time()
    if force or now - _cg_full > 30:
        _cg_known.clear()
        _cg_full = now
    added = 0
    for (cls, level), paths in cgroup_targets().items():
        for path in paths:
            key = (cls, level, path)
            if key in _cg_known:
                continue
            tables = [("ip", "happsplit")]
            if cls in ("vpnonly", "vpnautoks"):
                tables.append(("inet", "happsplit_ks"))
            ok = True
            for fam, tbl in tables:
                r = run(["nft", f'add element {fam} {tbl} {cg_set(cls, level)} {{ "{path}" }}'], check=False)
                ok = ok and r.returncode == 0
            if ok:
                _cg_known.add(key)
                added += 1
    return added


def _cg_sets(classes):
    L = []
    for cls in classes:
        for level in (4, 5):
            L += [f"  set {cg_set(cls, level)} {{", f"    typeof socket cgroupv2 level {level}", "  }"]
    return L


def _cg_match(cls):
    return [f"socket cgroupv2 level {lv} @{cg_set(cls, lv)}" for lv in (4, 5)]


# ---------- генерация правил ----------

def render(cfg, wan, hosts=(), vpn_hosts=()):
    g = {name: gid(name) for name in ALL_GROUPS}
    tun = cfg["tun"]
    res = uid(RESOLVER_USER) if cfg.get("dns_vpn") else None
    L = ["add table ip happsplit", "delete table ip happsplit",
         "add table inet happsplit_ks", "delete table inet happsplit_ks", "",
         "table ip happsplit {",
         "  set direct_hosts {",
         "    type ipv4_addr; flags interval; auto-merge;"]
    if hosts:
        L.append("    elements = { " + ", ".join(sorted(hosts)) + " }")
    L += ["  }"] + _cg_sets(SLICES) + [
          # IP доменов из «Хостов напрямую», пойманные в DNS-ответах (их добавляет happsplitd)
          "  set dyn_hosts {",
          "    type ipv4_addr; flags timeout;",
          "  }",
          # сайты «через VPN»: важнее правил программ, но слабее «напрямую»
          "  set vpn_hosts {",
          "    type ipv4_addr; flags interval; auto-merge;"]
    if vpn_hosts:
        L.append("    elements = { " + ", ".join(sorted(vpn_hosts)) + " }")
    L += ["  }",
          "  set dyn_vpn_hosts {",
          "    type ipv4_addr; flags timeout;",
          "  }",
          "  chain route_out {",
          "    type route hook output priority mangle; policy accept;",
          '    oif "lo" accept',
          # уже открытое соединение держит свой маршрут, даже если правила поменялись
          f"    ct state established,related ct mark and {MARK} == {MARK} meta mark set {MARK} accept",
          "    ct state established,related accept",
          f"    ip daddr {{ {PRIVATE} }} accept"]
    if res is not None:
        # DNS системного резолвера никогда не помечаем «напрямую» — он пойдёт в туннель
        L.append(f"    meta skuid {res} meta l4proto {{ tcp, udp }} th dport 53 accept")
    # хосты напрямую — важнее всего, для любых приложений
    L.append(f"    ip daddr @direct_hosts meta mark set {MARK} accept")
    L.append(f"    ip daddr @dyn_hosts meta mark set {MARK} accept")
    # сайты «через VPN» — в туннель для любых программ, даже «напрямую» и в режиме «всё напрямую»
    L.append("    ip daddr @vpn_hosts accept")
    L.append("    ip daddr @dyn_vpn_hosts accept")
    # приложения «Через VPN» (с kill switch и без) — никогда не в обход
    for cls in ("vpnforce", "vpnonly"):
        L += [f"    {m} accept" for m in _cg_match(cls)]
    vpn = [str(g[n]) for n in ("vpnforce", "vpnonly") if g[n] is not None]
    if vpn:  # программы, запущенные ещё старой версией (через группу)
        L.append(f"    meta skgid {{ {', '.join(vpn)} }} accept")
    # приложения «Напрямую»
    L += [f"    {m} meta mark set {MARK} accept" for m in _cg_match("vpndirect")]
    if g["vpndirect"] is not None:
        L.append(f"    meta skgid {g['vpndirect']} meta mark set {MARK} accept")
    # всё остальное (включая «По режиму») — по режиму
    if cfg["mode"] == "direct":
        L.append(f"    meta mark set {MARK}")
    L += ["  }",
          "  chain remember {",
          "    type filter hook postrouting priority mangle; policy accept;",
          f"    ct state new meta mark {MARK} ct mark set ct mark or {MARK}",
          "  }"]
    if res is not None:
        # запросы резолвера к роутеру/провайдеру -> DNS_SERVER (маршрут по умолчанию = туннель)
        L += ["  chain nat_out {",
              "    type nat hook output priority dstnat; policy accept;",
              f"    meta skuid {res} ip daddr != 127.0.0.0/8 meta l4proto {{ tcp, udp }} th dport 53 "
              f"dnat to {DNS_SERVER}",
              "  }"]
    if wan or res is not None:
        L += ["  chain nat_post {",
              "    type nat hook postrouting priority srcnat; policy accept;"]
        if wan:
            L.append(f'    meta mark {MARK} oifname "{wan}" masquerade')
        if res is not None:
            L.append(f'    meta skuid {res} oifname "{tun}" masquerade')
        L.append("  }")
    L.append("}")
    # kill switch: у приложений с галочкой блокируется всё, что не идёт в туннель
    # и не помечено «напрямую» (локальная сеть разрешена)
    L += ["", "table inet happsplit_ks {",
          "  counter ks_blocked {",
          "  }"] + _cg_sets(("vpnonly", "vpnautoks")) + [
          "  chain output {",
          "    type filter hook output priority filter; policy accept;"]
    ks = [str(g[n]) for n in ("vpnonly", "vpnautoks") if g[n] is not None]
    sels = [m for cls in ("vpnonly", "vpnautoks") for m in _cg_match(cls)]
    if ks:
        sels.append(f"meta skgid {{ {', '.join(ks)} }}")
    for sel in sels:
        L += [f'    {sel} oif "lo" accept',
              f'    {sel} oifname "{tun}" accept',
              f"    {sel} meta mark {MARK} accept",
              f"    {sel} ip daddr {{ {PRIVATE} }} accept",
              f'    {sel} limit rate 6/minute burst 3 packets log prefix "HAPPSPLIT-KS: "',
              f'    {sel} counter name "ks_blocked" drop']
    L += ["  }", "}", ""]
    return "\n".join(L)


# ---------- применение ----------

def rp_restore():
    saved = load_json(STATE + "/rp_filter.json", {})
    for iface, val in saved.items():
        if IFACE_RE.match(iface):
            try:
                with open(f"/proc/sys/net/ipv4/conf/{iface}/rp_filter", "w") as f:
                    f.write(str(val))
            except OSError:
                pass
    if saved:
        save_json(STATE + "/rp_filter.json", {})


def routing_off():
    while run(["ip", "rule", "del", "fwmark", MARK, "lookup", RT_TABLE], check=False).returncode == 0:
        pass
    run(["ip", "route", "flush", "table", RT_TABLE], check=False)


def our_rules():
    try:
        rules = json.loads(run(["ip", "-j", "-4", "rule"]).stdout or "[]")
    except (OSError, subprocess.CalledProcessError, ValueError):
        return []
    return [r for r in rules if r.get("fwmark") in (MARK, "256")]


def routing_on(wan, gw):
    """Без паузы: правило добавляем, только если его нет; маршрут меняем атомарно (replace)."""
    rules = our_rules()
    ok = (len(rules) == 1 and str(rules[0].get("table")) == RT_TABLE
          and str(rules[0].get("priority")) == RULE_PRIO)
    if not ok:
        while run(["ip", "rule", "del", "fwmark", MARK, "lookup", RT_TABLE], check=False).returncode == 0:
            pass
        run(["ip", "rule", "add", "fwmark", MARK, "lookup", RT_TABLE, "priority", RULE_PRIO])
    run(["ip", "route", "replace", "default", "via", gw, "dev", wan, "table", RT_TABLE])
    rp = f"/proc/sys/net/ipv4/conf/{wan}/rp_filter"
    try:
        with open(rp) as f:
            cur = f.read().strip()
        if cur == "1":
            saved = load_json(STATE + "/rp_filter.json", {})
            saved.setdefault(wan, cur)
            save_json(STATE + "/rp_filter.json", saved)
            with open(rp, "w") as f:
                f.write("2")
    except OSError:
        pass


def nft_apply(script):
    """Применить правила. Если они не изменились и таблицы на месте — ничего не трогаем."""
    last = STATE + "/applied.nft"
    try:
        with open(last) as f:
            same = f.read() == script
    except OSError:
        same = False
    if same and run(["nft", "list", "table", "ip", "happsplit"], check=False).returncode == 0 \
            and run(["nft", "list", "table", "inet", "happsplit_ks"], check=False).returncode == 0:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".nft", delete=False) as f:
        f.write(script)
        path = f.name
    try:
        r = run(["nft", "-f", path], check=False)
        if r.returncode != 0:
            die("nft отклонил правила:\n" + r.stderr)
    finally:
        os.unlink(path)
    os.makedirs(STATE, exist_ok=True)
    with open(last, "w") as f:
        f.write(script)


def rules_off():
    run(["nft", "delete", "table", "ip", "happsplit"], check=False)
    run(["nft", "delete", "table", "inet", "happsplit_ks"], check=False)
    try:
        os.unlink(STATE + "/applied.nft")
    except OSError:
        pass
    routing_off()
    rp_restore()


def refresh(offline=False):
    need_root()
    raw = load_json(CFG)
    if not raw:
        return
    try:
        cfg = validate(raw)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        # испорченный конфиг: оставляем действующие правила как есть
        die(f"конфиг {CFG} не прошёл проверку ({e}); правила не менялись")
    try:
        new = auto_step(cfg)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Автопрофиль: {e}", file=sys.stderr)
        new = None
    if new is not None:
        tmp = STATE + "/auto-config.json"
        save_json(tmp, new, mode=0o600)
        apply(tmp)  # обёртки программ профиля, сохранение и правила (сеть уже отмечена — без повтора)
        return
    for p in load_json(STATE + "/wrapped.json", []):
        if not is_our_wrapper(p) and os.path.lexists(p):
            try:
                wrap(p)
            except (OSError, subprocess.CalledProcessError, SystemExit):
                print(f"Не удалось восстановить обёртку: {p}", file=sys.stderr)
    if not cfg["enabled"]:
        rules_off()
        print("Правила выключены.")
        return
    wan, gw = detect_wan(cfg["tun"])
    nft_apply(render(cfg, wan, resolve_hosts(cfg["hosts"], offline),
                     resolve_hosts(cfg["vpn_hosts"], offline, "resolved_vpn.json")))
    sync_cgroups(force=True)
    if wan:
        routing_on(wan, gw)
        print(f"Правила применены. Обход VPN через {wan} ({gw}).")
    else:
        routing_off()
        print("Правила применены, но физический шлюз не найден — обход VPN пока не работает.")


# ---------- обёртки приложений ----------

# Настоящий файл программы отодвигается в <путь>.happsplit-real. На Debian/Ubuntu — через dpkg-divert
# (тогда обновление пакета программы кладёт новую версию сразу туда); в других системах (пакеты .rpm,
# AUR) — сами, с записью в DIVERTS: обёртку, затёртую обновлением, восстановит wrap() при обновлении правил.
DIVERTS = STATE + "/diverts.json"


def _dpkg():
    return shutil.which("dpkg-divert") is not None


def divert_truename(path):
    if _dpkg():
        return run(["dpkg-divert", "--truename", path]).stdout.strip()
    return load_json(DIVERTS, {}).get(path, path)


def divert_add(path, real):
    if _dpkg():
        run(["dpkg-divert", "--local", "--rename", "--divert", real, "--add", path])
        return
    d = load_json(DIVERTS, {})
    os.rename(path, real)
    d[path] = real
    save_json(DIVERTS, d)


def divert_remove(path):
    if _dpkg():
        run(["dpkg-divert", "--local", "--rename", "--remove", path], check=False)
        return
    d = load_json(DIVERTS, {})
    real = d.pop(path, None)
    if real and os.path.lexists(real) and not os.path.lexists(path):
        os.rename(real, path)
    save_json(DIVERTS, d)


def wrap(path):
    true = divert_truename(path)
    if true == path:
        if not os.path.isfile(path):
            die(f"файл не найден: {path}")
        real = path + ".happsplit-real"
        divert_add(path, real)
    else:
        real = true  # уже перенаправлен (например, нашей ручной обёрткой .real)
        if os.path.lexists(path) and not is_our_wrapper(path):
            # приложение обновилось само и затёрло обёртку: новая версия становится настоящим файлом
            os.replace(path, real)
            print(f"Обёртка восстановлена: {path}")
    want = f'#!/bin/sh\n# happsplit wrapper\nexec {LIB}/launch "{path}" "{real}" "$@"\n'
    try:
        with open(path) as f:
            if f.read() == want:
                return
    except OSError:
        pass
    with open(path, "w") as f:
        f.write(want)
    os.chmod(path, 0o755)


def unwrap(path):
    if is_our_wrapper(path):
        os.remove(path)
        divert_remove(path)


def uninstall():
    """Перед удалением пакета: снять правила и вернуть на место все обёрнутые программы."""
    need_root()
    rules_off()
    wrapped_file = STATE + "/wrapped.json"
    for p in load_json(wrapped_file, []):
        try:
            unwrap(p)
        except OSError as e:
            print(f"{p}: {e}", file=sys.stderr)
    save_json(wrapped_file, [])


def ensure_groups(username):
    for name in ALL_GROUPS:
        run(["groupadd", "-f", name])
        if username:
            run(["usermod", "-aG", name, username])


def apply(path):
    need_root()
    src = load_json(path)
    if src is None:
        die(f"не удалось прочитать {path}")
    wrapped_file = STATE + "/wrapped.json"
    wrapped = set(load_json(wrapped_file, []))
    try:
        cfg = validate(src)
        for a in cfg["apps"]:
            # уже обёрнутые не проверяем повторно (на месте файла лежит наша обёртка)
            if a["path"].startswith("desktop:"):
                continue
            if a["path"] not in wrapped and not is_our_wrapper(a["path"]):
                check_wrappable(a["path"])
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        die(str(e))

    uid_ = os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID")
    user = pwd.getpwuid(int(uid_)).pw_name if uid_ else None
    ensure_groups(user)

    want = {a["path"] for a in cfg["apps"] if not a["path"].startswith("desktop:")}
    for p in sorted(wrapped - want):
        unwrap(p)
    for p in sorted(want):
        wrap(p)
    save_json(wrapped_file, sorted(want))

    save_json(CFG, cfg)
    refresh()


# ---------- прочее ----------

def group_of(path):
    """Для launch: строки group=…, tun=…, require_vpn=0/1 (без eval, разбираются построчно)."""
    cfg = load_json(CFG, {})
    try:
        cfg = validate(cfg)
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    if not cfg["enabled"]:
        return
    for a in cfg["apps"]:
        if a["path"] == path:
            print("group=" + (GROUPS.get((a["route"], a["killswitch"])) or ""))
            print("tun=" + cfg["tun"])
            print("require_vpn=" + ("1" if a.get("require_vpn") else "0"))
            print("name=" + a["name"].replace("\n", " "))
            return


def tun_up(tun):
    """Туннель есть и поднят (интерфейс существует и не в состоянии down)."""
    try:
        with open(f"/sys/class/net/{tun}/operstate") as f:
            return f.read().strip() != "down"
    except OSError:
        return False


def status():
    cfg = load_json(CFG, DEFAULT_CFG)
    tun = cfg.get("tun", "happ-xray")
    try:
        rules = run(["ip", "rule"], check=False).stdout
    except OSError:
        rules = ""
    broken = [p for p in load_json(STATE + "/wrapped.json", []) if not is_our_wrapper(p)]
    stats = load_json(RUN + "/stats.json", {})
    print(json.dumps({
        "tun_up": tun_up(tun) if IFACE_RE.match(str(tun)) else False,
        "rules_active": f"fwmark {MARK}" in rules,
        "wan": detect_wan(tun)[0],
        "enabled": cfg.get("enabled", True),
        "mode": cfg.get("mode", "vpn"),
        "broken_wrappers": broken,
        "ks_blocked": stats.get("ks_blocked"),
        "dyn_hosts": stats.get("dyn_hosts"),
        "daemon": bool(stats) and abs(stats.get("time", 0) - __import__("time").time()) < 30,
        "auto": load_json(AUTO_STATE, None) if cfg.get("auto") else None,
    }, ensure_ascii=False))


# Сервисы «узнать свой IP» (ipinfo.io, ipify, ifconfig.me…) часто стоят в правилах маршрутизации
# Happ/xray как «напрямую» (список geosite ip-geo-detect), поэтому показывают домашний IP при любом
# маршруте. Трассировка Cloudflare в такие списки не входит и показывает реальный выход.
IP_CHECK_URLS = ("https://www.cloudflare.com/cdn-cgi/trace", "https://cloudflare-dns.com/cdn-cgi/trace",
                 "https://1.1.1.1/cdn-cgi/trace")


def myip():
    for url in IP_CHECK_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "happsplit-check"})
            with urllib.request.urlopen(req, timeout=8) as r:
                kv = dict(line.split("=", 1) for line in r.read().decode().splitlines() if "=" in line)
            if kv.get("ip"):
                print(json.dumps({"ip": kv["ip"], "country": kv.get("loc"), "city": None,
                                  "org": f"Cloudflare {kv.get('colo', '')}".strip()}, ensure_ascii=False))
                return
        except (OSError, ValueError):
            continue
    print(json.dumps({"error": "нет ответа"}))


CHECKS = [("Напрямую", "vpndirect"), ("Через VPN", "vpnforce"), ("По режиму", None)]


def check():
    """Внешний IP для каждого маршрута: запрос делается от имени нужной группы через sg."""
    me = os.path.abspath(__file__)
    primary = grp.getgrgid(pwd.getpwuid(os.getuid()).pw_gid).gr_name
    out = []
    for label, group in CHECKS:
        group = group or primary
        cmd = ["/usr/bin/python3", "-I", me, "myip"]
        if gid(group) != os.getgid():
            cmd = ["sg", group, "-c", f"/usr/bin/python3 -I {me} myip"]
        r = None
        try:
            r = subprocess.run(cmd, text=True, capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
            d = json.loads(r.stdout.strip().splitlines()[-1])
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            why = (r.stderr.strip().splitlines() or [""])[-1] if r else ""
            d = {"error": "не удалось" + (f": {why}" if why else " (примените настройки, чтобы создать группы)")}
        d["route"] = label
        out.append(d)
    print(json.dumps(out, ensure_ascii=False))


def main():
    a = sys.argv[1:]
    if not a:
        die(__doc__)
    cmd = a[0]
    if cmd == "apply" and len(a) == 2:
        apply(a[1])
    elif cmd == "refresh" and a[1:] in ([], ["--offline"]):
        refresh(offline=a[1:] == ["--offline"])
    elif cmd == "off":
        need_root()
        rules_off()
        print("Все правила сняты.")
    elif cmd == "uninstall":
        uninstall()
        print("Правила сняты, программы возвращены на место.")
    elif cmd == "render":
        cfg = validate(load_json(a[1] if len(a) > 1 else CFG, DEFAULT_CFG))
        wan, _ = detect_wan(cfg["tun"])
        print(render(cfg, wan or "WAN?", resolve_hosts(cfg["hosts"]), resolve_hosts(cfg["vpn_hosts"])))
    elif cmd == "status":
        status()
    elif cmd == "check-host" and len(a) == 2:
        try:
            print(clean_host(a[1]))
        except ValueError as e:
            die(str(e))
    elif cmd == "check":
        check()
    elif cmd == "myip":
        myip()
    elif cmd == "network":
        cfg = load_json(CFG, DEFAULT_CFG) or DEFAULT_CFG
        print(json.dumps(current_network(cfg.get("tun", "happ-xray") if IFACE_RE.match(str(cfg.get("tun"))) else
                                         "happ-xray"), ensure_ascii=False))
    elif cmd == "group-of" and len(a) == 2:
        group_of(a[1])
    elif cmd == "update" and len(a) == 3:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import selfupdate
        selfupdate.run(a[1], a[2])
    else:
        die(__doc__)


if __name__ == "__main__":
    main()
