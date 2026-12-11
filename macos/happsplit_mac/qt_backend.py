"""Связка окна (ui/happsplit_ui) с macOS-частью Happ Split: всё через root-хелпер."""
import os
import subprocess
import sys

from happsplit_ui.backend import Backend

from . import config as C
from . import helperd as H

APP_DIRS = ("/Applications", "/Applications/Utilities", "/System/Applications",
            "/System/Applications/Utilities", os.path.expanduser("~/Applications"))
LOCAL_CFG = os.path.expanduser("~/Library/Application Support/HappSplit/config.json")


def resources():
    """Папка с хелпером, sing-box и install-helper.sh: внутри .app или рядом с исходниками."""
    if getattr(sys, "frozen", False):
        return sys._MEIPASS  # noqa: SLF001
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build", "resources")


def install_helper():
    """Поставить или обновить хелпер. macOS сама спросит пароль администратора."""
    res = resources()
    script = os.path.join(res, "install-helper.sh")
    if not os.path.isfile(script):
        raise OSError("нет install-helper.sh — соберите приложение (build-app.sh)")
    osa = ['on run argv',
           'do shell script "/bin/bash " & quoted form of (item 1 of argv) & " " & quoted form of (item 2 of argv) '
           'with prompt "Happ Split устанавливает службу для маршрутизации трафика." with administrator privileges',
           'end run']
    cmd = ["osascript"]
    for line in osa:
        cmd += ["-e", line]
    r = subprocess.run(cmd + [script, res], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if "-128" in err:
            raise OSError("установка отменена")
        raise OSError(err or "установка хелпера не удалась")


def bundle_of(path):
    """/Applications/X.app/Contents/MacOS/x -> /Applications/X.app (внешний пакет)."""
    parts = path.rstrip("/").split("/")
    for i, p in enumerate(parts):
        if p.lower().endswith(".app"):
            return "/".join(parts[:i + 1])
    return path


class MacBackend(Backend):
    platform = "macos"
    can_direct_apps = True
    can_dns_vpn = True
    can_profiles = True
    can_socks_port = True
    can_focus_route = True
    can_auto_profiles = True
    exe_filter = "Программы (*.app);;Все файлы (*)"

    can_update = getattr(sys, "frozen", False)  # обновляется собранное .app, не исходники

    def __init__(self):
        self._apps = None
        self._icons = None
        self._updated_bundle = None

    # --- обновления ---
    def update_asset(self, version, names):
        from . import selfupdate
        name = selfupdate.asset_name(version)
        return name if name in names else None

    def install_update(self, folder, path, rel):
        from . import selfupdate
        try:
            self._updated_bundle = selfupdate.install(folder, path)
        except (OSError, subprocess.SubprocessError) as e:
            return False, str(e)
        return True, ""

    def restart(self):
        from . import selfupdate
        selfupdate.restart(self._updated_bundle or selfupdate.current_bundle())

    def _call(self, cmd, **kw):
        r = H.call(cmd, **kw)
        if not r.get("ok"):
            raise OSError(r.get("msg") or "хелпер вернул ошибку")
        return r

    # --- конфиг ---
    def load_cfg(self):
        try:
            return self._call("get_cfg", timeout=5)["cfg"]
        except (OSError, ValueError):
            return C.load_cfg(LOCAL_CFG)

    def validate(self, cfg):
        return C.validate(cfg)

    def clean_host(self, value):
        return C.clean_host(value)

    def apply(self, cfg):
        cfg = C.validate(cfg)
        try:
            C.save_json(LOCAL_CFG, cfg)
        except OSError:
            pass
        try:
            self._call("ping", timeout=5)
        except (OSError, ValueError):
            try:
                install_helper()
            except (OSError, subprocess.SubprocessError) as e:
                return False, f"Хелпер не установлен: {e}"
        try:
            r = self._call("apply", cfg=cfg, timeout=60)
        except (OSError, ValueError) as e:
            return False, str(e)
        return True, r.get("msg", "Готово.")

    def status(self):
        try:
            return self._call("status", timeout=10)["status"]
        except (OSError, ValueError):
            return None

    def focused_app(self, cfg):
        """Программа на переднем плане через lsappinfo (без разрешений «Универсального доступа»)."""
        from happsplit_ui import focus as F
        try:
            asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
            if not asn:
                return None
            info = subprocess.run(["lsappinfo", "info", "-only", "bundlepath", asn], capture_output=True, text=True,
                                  timeout=2).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        path = F.lsappinfo_path(info)
        if not path or bundle_of(sys.executable) == path:
            return None
        route, app = F.route_for(cfg, path)
        return {"route": route, "name": F.display_name(path, app)}
    def current_network(self):
        try:
            return self._call("network", timeout=20).get("network")
        except (OSError, ValueError):
            return None

    def check_ip(self):
        try:
            return self._call("check_ip", timeout=60)["result"]
        except (OSError, ValueError) as e:
            return [{"route": "Через VPN", "error": str(e)}]

    def dns_paths(self, cfg):
        """sing-box перехватывает все запросы DNS (hijack-dns) и шлёт их на 1.1.1.1: через Happ, если
        включено «DNS через VPN», иначе напрямую. Без sing-box — системные серверы, мимо Happ."""
        import re
        st = self.status() or {}
        cfg = C.validate(cfg)
        if st.get("enabled") and st.get("rules_active"):
            if cfg.get("dns_vpn", True) and st.get("tun_up"):
                return {"servers": [], "redirect": "1.1.1.1"}
            return {"servers": [{"ip": "1.1.1.1", "iface": "sing-box", "tunnel": False}], "redirect": None}
        try:
            out = subprocess.run(["scutil", "--dns"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        ips = list(dict.fromkeys(re.findall(r"nameserver\[\d+\]\s*:\s*(\S+)", out)))
        return {"servers": [{"ip": ip, "iface": "", "tunnel": False} for ip in ips], "redirect": None}

    def traffic(self):
        try:
            return [tuple(x) for x in self._call("traffic", timeout=5)["traffic"]]
        except (OSError, ValueError):
            return []

    def activity(self, cfg):
        paths = [a["path"] for a in cfg.get("apps", [])]
        if not paths:
            return {}
        try:
            return self._call("activity", paths=paths, timeout=10)["activity"]
        except (OSError, ValueError):
            return {}

    # --- программы ---
    def _scan(self):
        if self._apps is not None:
            return self._apps
        res = {}
        for d in APP_DIRS:
            try:
                names = sorted(os.listdir(d))
            except OSError:
                continue
            for n in names:
                if not n.endswith(".app"):
                    continue
                path = os.path.join(d, n)
                try:
                    key = C.clean_app(path)
                except ValueError:
                    continue
                res.setdefault(key, n[:-4])
        self._apps = res
        return res

    def _icon(self, path):
        from PySide6.QtCore import QFileInfo
        from PySide6.QtWidgets import QFileIconProvider
        if self._icons is None:
            self._icons = QFileIconProvider()
        if not os.path.exists(path):
            return None
        icon = self._icons.icon(QFileInfo(path))
        return None if icon.isNull() else icon

    def menu_apps(self):
        return sorted(((n, k, self._icon(k), k) for k, n in self._scan().items()), key=lambda x: x[0].lower())

    def app_icon(self, key):
        return self._icon(key)

    def file_to_key(self, path):
        return C.clean_app(bundle_of(path))

    def drop_to_app(self, path):
        key = self.file_to_key(path)
        return C.app_name(key), key
