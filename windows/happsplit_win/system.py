"""Работа с Windows: PowerShell, разрешение доменов, синхронизация правил."""
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import time

from . import config as C
from . import plan as P
from .config import AP

CREATE_NO_WINDOW = 0x08000000
log = logging.getLogger("happsplit")


def ps(script, timeout=60):
    """Выполнить скрипт. Ошибки с -ErrorAction SilentlyContinue не считаются сбоем (exit 0 в конце);
    при $ErrorActionPreference='Stop' первая ошибка прерывает скрипт с кодом 1."""
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n" + script + "\nexit 0"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"PowerShell завершился с кодом {r.returncode}")
    return r.stdout


def ps_json(script):
    out = ps(script).strip()
    if not out:
        return []
    data = json.loads(out)
    return data if isinstance(data, list) else [data]


def foreground_exe():
    """Путь к программе активного окна или None (своё окно, рабочий стол, защищённый процесс)."""
    import ctypes
    from ctypes import wintypes as wt
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value or pid.value == os.getpid():
        return None
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if not kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return None
        return buf.value
    finally:
        kernel32.CloseHandle(h)


def get_network(cfg):
    routes = ps_json(
        "Get-NetRoute -AddressFamily IPv4 -ErrorAction SilentlyContinue | "
        "Where-Object { $_.DestinationPrefix -in '0.0.0.0/0','0.0.0.0/1','128.0.0.0/1' } | "
        "ForEach-Object { $i = Get-NetIPInterface -InterfaceIndex $_.ifIndex -AddressFamily IPv4 "
        "-ErrorAction SilentlyContinue; [pscustomobject]@{ifIndex=$_.ifIndex; InterfaceAlias=$_.InterfaceAlias; "
        "NextHop=$_.NextHop; DestinationPrefix=$_.DestinationPrefix; metric=$_.RouteMetric + $i.InterfaceMetric} } | "
        "ConvertTo-Json -Compress")
    adapters = ps_json("Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | "
                       "Select-Object ifIndex, Name, InterfaceDescription, Status | ConvertTo-Json -Compress")
    ifaces = ps_json("Get-NetIPInterface -ErrorAction SilentlyContinue | "
                     "Select-Object -Unique InterfaceAlias, ifIndex | ConvertTo-Json -Compress")
    net = P.pick_network(routes, adapters, cfg.get("tun", ""))
    # интерфейсы, где kill switch блокирует: все, кроме туннеля и loopback
    net["block_ifaces"] = sorted({i["InterfaceAlias"] for i in ifaces
                                  if i["ifIndex"] != net["tun"] and not re.match(r"(?i)loopback", i["InterfaceAlias"])})
    net["adapters"] = [a.get("Name") for a in adapters if a.get("Name")]
    if net["phys"]:
        ips = ps_json(f"Get-NetIPAddress -InterfaceIndex {int(net['phys']['ifindex'])} -AddressFamily IPv4 "
                      "-ErrorAction SilentlyContinue | Select-Object IPAddress | ConvertTo-Json -Compress")
        net["phys"]["ip"] = ips[0]["IPAddress"] if ips else None
    return net


def current_network(phys):
    """Сеть по роутеру: {"key": "gw:<MAC шлюза>", "label": имя сети Windows} или None.
    phys — физический интерфейс из get_network ({ifindex, gateway})."""
    if not phys or not phys.get("gateway"):
        return None
    idx, gw = int(phys["ifindex"]), str(phys["gateway"])
    if not re.match(r"^[0-9.]+$", gw):
        return None
    rows = ps_json(
        f"$n = Get-NetNeighbor -InterfaceIndex {idx} -IPAddress '{gw}' -ErrorAction SilentlyContinue; "
        f"if (-not $n -or $n.State -in 'Unreachable','Incomplete') {{ "
        f"Test-Connection -ComputerName '{gw}' -Count 1 -Quiet -ErrorAction SilentlyContinue | Out-Null; "
        f"$n = Get-NetNeighbor -InterfaceIndex {idx} -IPAddress '{gw}' -ErrorAction SilentlyContinue }}; "
        f"$p = Get-NetConnectionProfile -InterfaceIndex {idx} -ErrorAction SilentlyContinue | Select-Object -First 1; "
        "[pscustomobject]@{mac=$n.LinkLayerAddress; name=$p.Name} | ConvertTo-Json -Compress")
    row = rows[0] if rows else {}
    key = AP.net_key(row.get("mac"))
    if not key:
        return None
    return {"key": key, "label": str(row.get("name") or phys.get("alias") or "")}


def auto_step(cfg, phys, last):
    """Автопрофиль при смене сети. last — (ifindex, шлюз, время) прошлой проверки.
    -> (новое last, переключён ли конфиг)."""
    if not cfg.get("auto") or not cfg["enabled"]:
        return last, False
    where = (phys or {}).get("ifindex"), (phys or {}).get("gateway")
    if last and last[:2] == where and time.time() - last[2] < 60:
        return last, False  # та же сеть: PowerShell раз в минуту, а не каждые 10 с
    net = current_network(phys)
    state, new = AP.decide(cfg, net, C.load_json(C.AUTO_STATE, {}))
    if state is not None:
        state.update(time=int(time.time()), switched=new is not None)
        C.save_json(C.AUTO_STATE, state)
    if new is not None:
        log.info("сеть «%s»: профиль «%s»", AP.describe(net), state["profile"])
        C.save_json(C.CFG, C.validate(new))
    return (where[0], where[1], time.time()), new is not None


def resolve_hosts(hosts, cache):
    """-> (множество сетей, новый кэш). Домен не разрешился — берём прошлый результат."""
    out, new = set(), {}
    for h in hosts:
        if re.match(r"^[0-9./]+$", h):
            out.add(h)
            continue
        ips = set()
        try:
            for ai in socket.getaddrinfo(h.removeprefix("*."), None, socket.AF_INET, socket.SOCK_STREAM):
                ips.add(ai[4][0])
        except OSError:
            pass
        ips = sorted(ips) or cache.get(h, [])
        new[h] = ips
        out.update(ip + "/32" for ip in ips)
    return out, new


def sync(cfg, resolve=True):
    """Привести систему к конфигу. Возвращает статус для окна."""
    state = C.load_json(C.STATE, {})
    net = get_network(cfg)
    if resolve or "resolved" not in state:
        nets, state["resolved"] = resolve_hosts(cfg["hosts"], state.get("resolved", {}))
    else:
        nets, _ = resolve_hosts([h for h in cfg["hosts"] if re.match(r"^[0-9./]+$", h)], {})
        for ips in state["resolved"].values():
            nets.update(ip + "/32" for ip in ips)

    # сайты «через VPN»: маршрут по умолчанию и так туннель, их адреса нужны драйверу, чтобы не уводить
    # такие соединения напрямую у программ «напрямую»
    if resolve or "vpn_resolved" not in state:
        vpn_nets, state["vpn_resolved"] = resolve_hosts(cfg.get("vpn_hosts", []), state.get("vpn_resolved", {}))
    else:
        vpn_nets, _ = resolve_hosts([h for h in cfg.get("vpn_hosts", []) if re.match(r"^[0-9./]+$", h)], {})
        for ips in state["vpn_resolved"].values():
            vpn_nets.update(ip + "/32" for ip in ips)
    state["vpn_nets"] = sorted(vpn_nets)

    # маршруты «хостов напрямую»
    want = P.wanted_routes(cfg, nets, net["phys"])
    have = {k: tuple(v) for k, v in state.get("routes", {}).items()}
    script = P.ps_sync_routes(have, want)
    if script:
        ps(script)
    state["routes"] = {k: list(v) for k, v in want.items()}

    # kill switch
    rules = P.ks_rules(cfg, net["block_ifaces"], nets)
    script, gen = P.ps_sync_firewall(rules)
    if gen != state.get("fw_gen"):
        ps(script)
        state["fw_gen"] = gen
    # «только с VPN»: запускатель и фильтры IFEO
    if any(a.get("require_vpn") for a in cfg["apps"]) or state.get("ifeo"):
        if any(a.get("require_vpn") for a in cfg["apps"]):
            ensure_launcher()
        from . import ifeo
        state["ifeo"] = ifeo.sync(cfg, state.get("ifeo", []), C.LAUNCHER)
    C.save_json(C.STATE, state)

    status = {"time": time.time(), "tun_up": net["tun"] is not None, "tun": net["tun_alias"],
              "phys": net["phys"], "ks_rules": len(rules), "routes": len(want),
              "enabled": cfg["enabled"], "adapters": net["adapters"],
              "auto": C.load_json(C.AUTO_STATE, None) if cfg.get("auto") else None}
    C.save_json(C.STATUS, status)
    return status


def off():
    state = C.load_json(C.STATE, {})
    script = P.ps_sync_routes({k: tuple(v) for k, v in state.get("routes", {}).items()}, {})
    if script:
        ps(script)
    ps(P.ps_remove_firewall())
    if state.get("ifeo"):
        from . import ifeo
        for p in state["ifeo"]:
            ifeo.unregister(p)
    C.save_json(C.STATE, {"resolved": state.get("resolved", {})})


def bundled_launcher():
    """HappSplit-Launch.exe, вложенный в основной .exe при сборке."""
    base = getattr(sys, "_MEIPASS", None)
    p = os.path.join(base, "HappSplit-Launch.exe") if base else None
    return p if p and os.path.isfile(p) else None


def ensure_launcher():
    """Положить запускатель в Program Files (туда пишет только администратор)."""
    src = bundled_launcher()
    if src is None:
        if os.path.isfile(C.LAUNCHER):
            return
        raise RuntimeError("Не найден HappSplit-Launch.exe — «Только с VPN» работает только в собранной версии")
    if os.path.isfile(C.LAUNCHER) and _same(src, C.LAUNCHER):
        return
    os.makedirs(C.PROGRAM_DIR, exist_ok=True)
    tmp = C.LAUNCHER + ".new"
    shutil.copyfile(src, tmp)
    try:
        os.replace(tmp, C.LAUNCHER)
    except PermissionError:
        # запускатель сейчас работает (следит за приложением) — заменим при следующем применении
        os.remove(tmp)


def _same(a, b):
    import filecmp
    return filecmp.cmp(a, b, shallow=False)


TASK = "HappSplit"
TRAY_TASK = "HappSplit Tray"


def install_tray_task(exe):
    """Значок в трее при входе пользователя — сразу с правами администратора, без окна UAC."""
    import getpass
    subprocess.run(["schtasks", "/Create", "/TN", TRAY_TASK, "/TR", f'"{exe}" --tray', "/SC", "ONLOGON",
                    "/RU", getpass.getuser(), "/RL", "HIGHEST", "/IT", "/F"], capture_output=True,
                   creationflags=CREATE_NO_WINDOW)


def tray_task_installed():
    return subprocess.run(["schtasks", "/Query", "/TN", TRAY_TASK], capture_output=True,
                          creationflags=CREATE_NO_WINDOW).returncode == 0


def install_task(exe):
    """Фоновая задача при загрузке от SYSTEM: держит маршруты и правила в актуальном состоянии."""
    subprocess.run(["schtasks", "/Create", "/TN", TASK, "/TR", f'"{exe}" --service', "/SC", "ONSTART",
                    "/RU", "SYSTEM", "/RL", "HIGHEST", "/F"], capture_output=True, check=True,
                   creationflags=CREATE_NO_WINDOW)
    subprocess.run(["schtasks", "/Run", "/TN", TASK], capture_output=True, creationflags=CREATE_NO_WINDOW)


def task_installed():
    return subprocess.run(["schtasks", "/Query", "/TN", TASK], capture_output=True,
                          creationflags=CREATE_NO_WINDOW).returncode == 0


def remove_task():
    subprocess.run(["schtasks", "/Delete", "/TN", TRAY_TASK, "/F"], capture_output=True, creationflags=CREATE_NO_WINDOW)
    subprocess.run(["schtasks", "/End", "/TN", TASK], capture_output=True, creationflags=CREATE_NO_WINDOW)
    subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, creationflags=CREATE_NO_WINDOW)


def service_loop():
    """Каждые 10 с проверяет сеть, каждые 2 мин переразрешает домены."""
    logging.basicConfig(filename=C.LOG, level=logging.INFO, format="%(asctime)s %(message)s")
    last_resolve, last_mtime, driver, last_net = 0, None, None, None
    traffic = Traffic()
    while True:
        try:
            cfg = C.load_cfg()
            try:
                last_net, switched = auto_step(cfg, (C.load_json(C.STATUS, {}) or {}).get("phys"), last_net)
            except Exception as e:  # noqa: BLE001
                log.warning("автопрофиль: %s", e)
                switched = False
            if switched:
                cfg = C.load_cfg()
            now = time.time()
            try:
                mtime = os.path.getmtime(C.CFG)
            except OSError:
                mtime = None
            resolve = now - last_resolve > 120 or mtime != last_mtime
            sync(cfg, resolve)
            if resolve:
                last_resolve, last_mtime = now, mtime
            driver = _driver_step(cfg, driver)
            traffic.sample()
        except Exception as e:  # noqa: BLE001 — служба не должна падать
            log.warning("ошибка: %s", e)
        time.sleep(10)


class Traffic:
    """Скорость через туннель и напрямую за последний час (точка раз в 10 с) -> %ProgramData%\\HappSplit\\traffic.json."""
    KEEP = 3600

    def __init__(self):
        self.prev = None
        self.points = []

    def sample(self):
        st = C.load_json(C.STATUS, {})
        names = [n for n in (st.get("tun"), (st.get("phys") or {}).get("alias")) if n]
        if not names:
            return
        rows = ps_json("Get-NetAdapterStatistics -Name " + ",".join(P.ps_quote(n) for n in names) +
                       " -ErrorAction SilentlyContinue | Select-Object Name, ReceivedBytes, SentBytes | "
                       "ConvertTo-Json -Compress")
        by = {r["Name"]: int(r["ReceivedBytes"]) + int(r["SentBytes"]) for r in rows}
        now = time.time()
        cur = (now, by.get(st.get("tun")), by.get((st.get("phys") or {}).get("alias")))
        if self.prev:
            dt = max(1.0, now - self.prev[0])
            vpn = (cur[1] - self.prev[1]) / dt if None not in (cur[1], self.prev[1]) else 0
            wan = (cur[2] - self.prev[2]) / dt if None not in (cur[2], self.prev[2]) else 0
            vpn = max(0.0, vpn)
            direct = max(0.0, wan - vpn * 1.05)  # через Wi-Fi идёт и сам туннель
            self.points.append((round(now, 1), round(vpn), round(direct)))
            self.points = [p for p in self.points if now - p[0] <= self.KEEP]
            C.save_json(C.TRAFFIC, self.points)
        self.prev = cur


def _driver_step(cfg, driver):
    """Режим с драйвером WinDivert: запускается и останавливается по конфигу."""
    want = cfg["enabled"] and cfg["driver"] and C.needs_driver(cfg)
    if want:
        try:
            import pydivert  # noqa: F401
        except ImportError:
            log.warning("драйвер нужен по настройкам, но это сборка Lite без WinDivert")
            want = False
    if want and driver is None:
        from . import divert
        driver = divert.Router()
        driver.start(cfg)
    elif want:
        driver.update(cfg)
    elif driver is not None:
        driver.stop()
        driver = None
    return driver
