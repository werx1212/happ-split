"""Связка нового окна (ui/happsplit_ui) с Linux-частью Happ Split."""
import os
import shutil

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


class LinuxBackend(Backend):
    platform = "linux"
    can_direct_apps = True
    can_dns_vpn = True
    can_profiles = True
    can_processes = True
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
        return common.apply_cfg(cfg)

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

    def check_ip(self):
        return common.check_ip() or []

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
        return "ярлык " + key[len("desktop:"):] if key.startswith("desktop:") else key

    def file_to_key(self, path):
        if path.startswith(os.path.expanduser("~")) or path.lower().endswith(".appimage"):
            raise ValueError("Программы из домашней папки и AppImage добавляйте через «Из установленных…»: "
                             "для них маршрут задаётся через ярлык в меню.")
        helper.clean_path(path)
        return path

    def processes(self):
        return common.processes()

    # профили — общие с треем
    def list_profiles(self):
        return common.list_profiles()

    def save_profile(self, name, cfg):
        common.save_profile(name, cfg)

    def load_profile(self, name):
        return common.load_profile(name)

    def delete_profile(self, name):
        common.delete_profile(name)
