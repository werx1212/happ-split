"""Связка нового окна (ui/happsplit_ui) с Windows-частью Happ Split."""
import http.client

import os
import sys
import time

from happsplit_ui.backend import Backend

from . import config as C
from . import system as S

try:  # сборка Lite идёт без драйвера WinDivert
    import pydivert  # noqa: F401
    HAS_DRIVER = True
except ImportError:
    HAS_DRIVER = False

IP_CHECK_HOSTS = ("www.cloudflare.com", "cloudflare-dns.com")


def trace(source_ip=None):
    """Внешний IP через трассировку Cloudflare (её Happ не пускает напрямую, в отличие от ipinfo.io)."""
    err = None
    for host in IP_CHECK_HOSTS:
        try:
            conn = http.client.HTTPSConnection(host, timeout=8, source_address=(source_ip, 0) if source_ip else None)
            conn.request("GET", "/cdn-cgi/trace", headers={"User-Agent": "happsplit-check"})
            kv = dict(x.split("=", 1) for x in conn.getresponse().read().decode().splitlines() if "=" in x)
            if kv.get("ip"):
                return {"ip": kv["ip"], "country": kv.get("loc")}
        except (OSError, ValueError) as e:
            err = e
    return {"error": f"не удалось ({err})"}


class WindowsBackend(Backend):
    platform = "windows"
    can_direct_apps = HAS_DRIVER
    can_driver = HAS_DRIVER
    can_vpn_hosts = HAS_DRIVER  # без драйвера напрямую ничего не идёт — «через VPN» и так всё
    can_profiles = True
    can_focus_route = True
    can_auto_profiles = True
    exe_filter = "Программы (*.exe)"

    # из исходников обновлять нечего; сборку из winget (рядом лежит метка packaged) обновляет winget
    can_update = getattr(sys, "frozen", False) and \
        not os.path.exists(os.path.join(os.path.dirname(sys.executable), "packaged"))

    def update_asset(self, version, names):
        name = "HappSplit-Full.exe" if HAS_DRIVER else "HappSplit-Lite.exe"
        return name if name in names else None

    def install_update(self, folder, path, rel):
        from . import selfupdate
        selfupdate.install(folder, path)
        return True, ""

    def restart(self):
        from . import selfupdate
        selfupdate.restart()

    def __init__(self):
        self._menu = None
        self._icons = None

    def load_cfg(self):
        return C.load_cfg()

    def validate(self, cfg):
        return C.validate(cfg)

    def clean_host(self, value):
        return C.clean_host(value)

    def needs_driver(self, cfg):
        return C.needs_driver(cfg)

    def apply(self, cfg):
        if C.needs_driver(cfg) and not HAS_DRIVER:
            return False, ("Маршрут «Напрямую» для программ и режим «Всё напрямую» есть только в версии "
                           "HappSplit-Full.exe (с драйвером WinDivert).")
        C.save_json(C.CFG, cfg)
        st = S.sync(cfg)
        exe = sys.executable if getattr(sys, "frozen", False) else None
        if exe and not S.task_installed():
            S.install_task(exe)
        if exe and not S.tray_task_installed():
            S.install_tray_task(exe)
        return True, (f"Готово. Kill switch: {st['ks_rules']} прогр., адресов напрямую: {st['routes']}."
                      + ("" if exe else "\nФоновая задача не установлена (запуск не из .exe)."))

    def status(self):
        st = C.load_json(C.STATUS, {})
        if not st:
            return None
        warns = []
        if time.time() - st.get("time", 0) > 60:
            warns.append("Фоновая задача HappSplit давно не обновляла состояние — нажмите «Применить».")
        phys = st.get("phys") or {}
        return {"tun_up": st.get("tun_up"), "enabled": st.get("enabled", True), "rules_active": True,
                "wan": phys.get("alias"), "ks_blocked": None, "warnings": warns, "auto": st.get("auto")}

    def current_network(self):
        return S.current_network((C.load_json(C.STATUS, {}) or {}).get("phys"))

    def check_ip(self):
        st = C.load_json(C.STATUS, {})
        phys_ip = (st.get("phys") or {}).get("ip")
        vpn = dict(trace(), route="Обычный маршрут (VPN)")
        direct = dict(trace(phys_ip) if phys_ip else {"error": "сеть не найдена"}, route="Напрямую")
        return [vpn, direct]

    def focused_app(self, cfg):
        from happsplit_ui import focus as F
        path = S.foreground_exe()
        if not path:
            return None
        route, app = F.route_for(cfg, path, windows=True)
        return {"route": route, "name": F.display_name(path, app)}
    def dns_paths(self, cfg):
        from . import plan as P
        st = C.load_json(C.STATUS, {})
        rows = S.ps_json("Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up' | "
                         "ForEach-Object { Get-DnsClientServerAddress -InterfaceIndex $_.ifIndex "
                         "-ErrorAction SilentlyContinue } | Where-Object { $_.ServerAddresses } | "
                         "Select-Object InterfaceAlias, ServerAddresses | ConvertTo-Json -Compress")
        return P.dns_paths(rows, st.get("tun"), C.validate(cfg), bool(st.get("tun_up")))

    # --- программы из меню «Пуск» ---
    def _scan(self):
        if self._menu is not None:
            return self._menu
        script = (
            "$sh = New-Object -ComObject WScript.Shell; "
            "$dirs = @([Environment]::GetFolderPath('CommonStartMenu'), [Environment]::GetFolderPath('StartMenu')); "
            "$dirs | ForEach-Object { Get-ChildItem -Path $_ -Recurse -Filter *.lnk -ErrorAction SilentlyContinue } | "
            "ForEach-Object { $t = $sh.CreateShortcut($_.FullName).TargetPath; "
            "if ($t -and $t.ToLower().EndsWith('.exe')) { [pscustomobject]@{name=$_.BaseName; path=$t} } } | "
            "ConvertTo-Json -Compress")
        try:
            items = S.ps_json(script)
        except Exception:  # noqa: BLE001
            items = []
        res = {}
        for it in items:
            try:
                key = C.clean_exe(it["path"])
            except (ValueError, KeyError):
                continue
            if os.path.isfile(key) and key.lower() not in {k.lower() for k in res}:
                res[key] = it["name"]
        self._menu = res
        return res

    def _icon(self, path):
        from PySide6.QtCore import QFileInfo
        from PySide6.QtWidgets import QFileIconProvider
        if self._icons is None:
            self._icons = QFileIconProvider()
        if not os.path.isfile(path):
            return None
        icon = self._icons.icon(QFileInfo(path))
        return None if icon.isNull() else icon

    def menu_apps(self):
        return sorted(((n, k, self._icon(k), k) for k, n in self._scan().items()), key=lambda x: x[0].lower())

    def app_icon(self, key):
        return self._icon(key)

    def file_to_key(self, path):
        return C.clean_exe(path)

    def drop_to_app(self, path):
        """.exe или ярлык .lnk (берём программу, на которую он указывает)."""
        name = os.path.splitext(os.path.basename(path))[0]
        if path.lower().endswith(".lnk"):
            out = S.ps("(New-Object -ComObject WScript.Shell).CreateShortcut(" +
                       "'" + path.replace("'", "''") + "').TargetPath").strip()
            if not out.lower().endswith(".exe"):
                raise ValueError("Ярлык указывает не на программу (.exe)")
            path = out
        return name, C.clean_exe(path)

    def activity(self, cfg):
        """Запущены ли программы из списка и сколько у них TCP-соединений."""
        keys = {a["path"].lower(): a["path"] for a in cfg.get("apps", [])}
        if not keys:
            return {}
        rows = S.ps_json(
            "$c = Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue | "
            "Group-Object OwningProcess -AsHashTable -AsString; "
            "Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path } | ForEach-Object { "
            "[pscustomobject]@{path=$_.Path; conns=@($c[[string]$_.Id]).Where({$_}).Count} } | ConvertTo-Json -Compress")
        out = {k: {"running": False, "conns": 0} for k in keys.values()}
        for r in rows:
            k = keys.get(str(r.get("path", "")).lower())
            if k:
                out[k]["running"] = True
                out[k]["conns"] += int(r.get("conns") or 0)
        return out

    def traffic(self):
        return [tuple(x) for x in (C.load_json(C.TRAFFIC, []) or [])]


