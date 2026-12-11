"""Связка нового окна (ui/happsplit_ui) с Linux-частью Happ Split."""
import json
import os
import re
import shutil
import signal
import subprocess

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402

import common  # noqa: E402
import helper  # noqa: E402
from happsplit_ui.backend import Backend  # noqa: E402


def _qicon(gicon):
    if gicon is None:
        return None
    if isinstance(gicon, Gio.ThemedIcon):
        for name in gicon.get_names():
            icon = QIcon.fromTheme(name)
            if not icon.isNull():
                return icon
    elif isinstance(gicon, Gio.FileIcon):
        path = gicon.get_file().get_path()
        if path and os.path.exists(path):
            return QIcon(path)
    return None


def _out(cmd, timeout=2):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _focused_pid():
    from happsplit_ui import focus as F
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            return int(json.loads(_out(["hyprctl", "activewindow", "-j"]) or "{}").get("pid") or 0) or None
        except (ValueError, TypeError):
            return None
    if os.environ.get("SWAYSOCK"):
        try:
            return F.sway_focused_pid(json.loads(_out(["swaymsg", "-t", "get_tree"]) or "{}"))
        except ValueError:
            return None
    if not os.environ.get("DISPLAY"):
        return None
    wid = F.xprop_window(_out(["xprop", "-root", "-notype", "_NET_ACTIVE_WINDOW"]))
    return F.xprop_pid(_out(["xprop", "-id", wid, "-notype", "_NET_WM_PID"])) if wid else None
def _route_dev(ip):
    """Через какой интерфейс система отправит пакет на адрес (без меток Happ Split)."""
    try:
        r = subprocess.run(["ip", "-j", "-6" if ":" in ip else "-4", "route", "get", ip],
                           capture_output=True, text=True, timeout=5)
        return (json.loads(r.stdout or "[]") or [{}])[0].get("dev")
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        return None


class LinuxBackend(Backend):
    platform = "linux"
    can_direct_apps = True
    can_dns_vpn = True
    can_profiles = True
    can_processes = True
    can_remember_password = True
    can_focus_route = True
    can_auto_profiles = True
    exe_filter = "Все файлы (*)"

    def __init__(self):
        self._apps = None  # ключ -> (имя, значок)

    # --- конфиг ---
    def load_cfg(self):
        return common.load_cfg()

    def validate(self, cfg):
        return helper.validate(cfg)

    def clean_host(self, value):
        return helper.clean_host(value)

    def apply(self, cfg):
        return common.apply_cfg(cfg, remember=self.remember_password)

    # --- состояние ---
    def status(self):
        s = common.get_status()
        if not s:
            return None
        warns = []
        if s.get("broken_wrappers"):
            warns.append("Программа обновилась и затёрла настройку запуска: " + ", ".join(s["broken_wrappers"])
                         + ". Исправится само в течение 2 минут или нажмите «Применить».")
        if s.get("enabled") and not s.get("daemon"):
            warns.append("Фоновая служба happsplitd не запущена — поддомены (*.example.com) работают с задержкой.")
        s["warnings"] = warns
        return s

    def focused_app(self, cfg):
        """Окно в фокусе: Hyprland, sway или X11 (и программы XWayland). В GNOME и KDE на Wayland окна
        Wayland не узнать — тогда None."""
        from happsplit_ui import focus as F
        pid = _focused_pid()
        if not pid or pid == os.getpid():
            return None
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                sl = F.slice_of(f.read())
        except OSError:
            return None
        try:
            with open(f"/proc/{pid}/environ", "rb") as f:
                m = re.search(rb"(?:^|\0)HAPPSPLIT_APP=([^\0]*)", f.read())
            key = m.group(1).decode(errors="replace") if m else None
        except OSError:
            key = None
        try:
            with open(f"/proc/{pid}/comm") as f:
                comm = f.read().strip()
        except OSError:
            comm = None
        route, app = F.route_for(cfg, key, sl)
        return {"route": route, "name": F.display_name(key, app, comm)}
    def after_auto_switch(self, old_cfg, new_cfg):
        common.sync_desktop_entries(old_cfg, new_cfg)  # ярлыки Flatpak, Snap и AppImage

    def current_network(self):
        try:
            return json.loads(common.run_helper("network", timeout=15).stdout or "null")
        except (ValueError, OSError, subprocess.SubprocessError):
            return None

    def check_ip(self):
        return common.check_ip() or []

    def dns_paths(self, cfg):
        from happsplit_ui import netcheck as N
        st = common.get_status() or {}
        cfg = helper.validate(cfg)
        on = bool(st.get("enabled") and st.get("rules_active") and st.get("tun_up"))
        try:
            with open("/etc/resolv.conf") as f:
                conf = N.parse_resolv_conf(f.read())
        except OSError:
            conf = []
        stub = bool(conf) and all(a.startswith("127.0.0.5") for a in conf)  # systemd-resolved
        if on and stub and cfg["dns_vpn"]:
            # запросы systemd-resolved правило nft переправляет на DNS_SERVER через туннель
            return {"servers": [], "redirect": helper.DNS_SERVER}
        servers = []
        if stub:
            try:
                r = subprocess.run(["resolvectl", "dns"], capture_output=True, text=True, timeout=5)
                servers = N.parse_resolvectl(r.stdout)
            except (OSError, subprocess.SubprocessError):
                return None
        else:
            servers = [("", a) for a in conf]
        out = []
        for iface, ip in servers:
            if N.is_private(ip) or (st.get("enabled") and cfg["mode"] == "direct"):
                tunnel = False  # роутер и «всё напрямую» — мимо туннеля
            else:
                dev = _route_dev(ip) if st.get("tun_up") else ""
                tunnel = None if dev is None else dev == cfg["tun"]
            out.append({"ip": ip, "iface": iface, "tunnel": tunnel})
        return {"servers": out, "redirect": None}

    # --- обновления ---
    # пакет .rpm или из AUR обновляет менеджер пакетов (dnf, pacman), а не сама программа
    can_update = not os.path.exists(common.LIB + "/packaged")

    def update_asset(self, version, names):
        """Стоит пакет .deb — обновляем пакетом, иначе архивом (как ставили install.sh)."""
        try:
            r = subprocess.run(["dpkg-query", "-W", "-f=${Status}", "happsplit"], capture_output=True, text=True)
        except OSError:  # нет dpkg — не Debian
            r = None
        deb = r is not None and r.returncode == 0 and "installed" in r.stdout and " not-installed" not in r.stdout
        name = f"happsplit_{version}_all.deb" if deb else f"happsplit-linux-{version}.tar.gz"
        return name if name in names else None

    def install_update(self, folder, path, rel):
        r = subprocess.run(["pkexec", common.PKEXEC_HELPER, "update", folder, os.path.basename(path)],
                           capture_output=True, text=True)
        if r.returncode in (126, 127):
            return False, "Пароль не введён"
        out = (r.stdout + r.stderr).strip().splitlines()
        return r.returncode == 0, out[-1] if out else ""

    # --- программы ---
    def _scan(self):
        if self._apps is not None:
            return self._apps
        res = {}
        for info in Gio.AppInfo.get_all():
            if not info.should_show():
                continue
            exe = info.get_executable()
            if not exe:
                continue
            did = info.get_id() if isinstance(info, Gio.DesktopAppInfo) else None
            path = exe if exe.startswith("/") else shutil.which(exe)
            if common.needs_desktop_entry(path or exe, did):
                key = "desktop:" + did
            elif path:
                key = path
            else:
                continue
            if key not in res:
                res[key] = (info.get_display_name(), info.get_icon())
        self._apps = res
        return res

    def menu_apps(self):
        out = []
        for key, (name, gicon) in self._scan().items():
            out.append((name, key, _qicon(gicon), self.describe_key(key)))
        return sorted(out, key=lambda x: x[0].lower())

    def app_icon(self, key):
        if key.startswith("desktop:"):
            try:
                info = Gio.DesktopAppInfo.new(key[len("desktop:"):])
            except TypeError:
                info = None
            if info:
                return _qicon(info.get_icon())
        hit = self._scan().get(key)
        return _qicon(hit[1]) if hit else None

    def describe_key(self, key):
        from happsplit_ui.i18n import t
        return t("ярлык ") + key[len("desktop:"):] if key.startswith("desktop:") else key

    def file_to_key(self, path):
        if path.startswith(os.path.expanduser("~")) or path.lower().endswith(".appimage"):
            raise ValueError("Программы из домашней папки и AppImage добавляйте через «Из установленных…»: "
                             "для них маршрут задаётся через ярлык в меню.")
        helper.clean_path(path)
        return path

    def processes(self):
        return common.processes()

    def drop_to_app(self, path):
        if path.endswith(".desktop"):
            did = os.path.basename(path)
            name = did[:-8]
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    for line in f:
                        if line.startswith("Name="):
                            name = line[5:].strip()
                            break
            except OSError:
                pass
            if common._find_desktop(did):
                return name, "desktop:" + did
            raise ValueError("Этот ярлык не из меню приложений. Добавьте программу через «Из установленных…».")
        return os.path.basename(path), self.file_to_key(path)

    def activity(self, cfg):
        """Какие программы из списка запущены и сколько у них TCP-соединений.

        launch помечает запущенные через него процессы переменной HAPPSPLIT_APP=<ключ>."""
        keys = {a["path"] for a in cfg.get("apps", [])}
        est = set()
        for fn in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                with open(fn) as f:
                    next(f)
                    for line in f:
                        parts = line.split()
                        if parts[3] == "01":  # ESTABLISHED
                            est.add(parts[9])
            except (OSError, StopIteration, IndexError):
                pass
        out = {k: {"running": False, "conns": 0} for k in keys}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/environ", "rb") as f:
                    m = re.search(rb"(?:^|\0)HAPPSPLIT_APP=([^\0]*)", f.read())
            except OSError:
                continue
            if not m:
                continue
            key = m.group(1).decode(errors="replace")
            if key not in out:
                continue
            out[key]["running"] = True
            try:
                for fd in os.listdir(f"/proc/{pid}/fd"):
                    try:
                        link = os.readlink(f"/proc/{pid}/fd/{fd}")
                    except OSError:
                        continue
                    if link.startswith("socket:[") and link[8:-1] in est:
                        out[key]["conns"] += 1
            except OSError:
                pass
        return out

    def traffic(self):
        try:
            with open(helper.RUN + "/traffic.json") as f:
                return [tuple(x) for x in json.load(f)]
        except (OSError, ValueError):
            return []

    def require_vpn_running(self, cfg):
        return common.require_vpn_running(cfg)

    def close_processes(self, running):
        for _name, pids in running.values():
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass

    # профили — общие с треем
    def list_profiles(self):
        return common.list_profiles()

    def save_profile(self, name, cfg):
        common.save_profile(name, cfg)

    def load_profile(self, name):
        return common.load_profile(name)

    def delete_profile(self, name):
        common.delete_profile(name)
