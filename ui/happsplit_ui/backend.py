"""Что окну нужно от системы. Реализации: linux/qt_backend.py, windows/happsplit_win/qt_backend.py,
macos/happsplit_mac/qt_backend.py."""
import json
import os


class Backend:
    platform = "?"
    # что умеет эта сборка
    can_direct_apps = True      # маршрут «Напрямую» для отдельных приложений
    can_vpn_hosts = True        # сайты «Через VPN» (сильнее программ «напрямую»)
    can_dns_vpn = False         # галочка «DNS через VPN»
    can_driver = False          # галочка «Драйвер» (Windows Full)
    can_socks_port = False      # поле «Порт SOCKS Happ» (macOS)
    can_profiles = False
    can_processes = False
    can_remember_password = False  # пароль спрашивает polkit (Linux); на Windows окно уже от администратора
    remember_password = False
    can_update = False          # умеет ставить обновления сама (см. updater.py)
    can_focus_route = False     # значок трея показывает маршрут активного окна (см. focus.py)
    can_auto_profiles = False   # автопрофили по сети (переключает служба, см. autoprofile.py)
    exe_filter = "Программы (*)"

    def load_cfg(self):
        raise NotImplementedError

    def validate(self, cfg):
        raise NotImplementedError

    def clean_host(self, value):
        raise NotImplementedError

    def apply(self, cfg):
        """Блокирующий вызов (из потока). -> (ok, текст)."""
        raise NotImplementedError

    def status(self):
        """-> {tun_up, enabled, rules_active, wan, ks_blocked, warnings: [..]} или None."""
        raise NotImplementedError

    def check_ip(self):
        """-> [{route, ip, country, error}] (блокирующий)."""
        raise NotImplementedError

    def focused_app(self, cfg):
        """Активное окно (блокирующий, быстрый). -> {"route": "vpn" | "direct", "name"} или None (не узнать)."""
    def current_network(self):
        """Текущая сеть для автопрофилей (блокирующий). -> {"key", "label"} или None."""
        return None

    def after_auto_switch(self, old_cfg, new_cfg):
        """Служба сама включила другой профиль: доделать то, что делается от имени пользователя."""

    def dns_paths(self, cfg):
        """Куда система шлёт запросы DNS и идут ли они через туннель (блокирующий, без сторонних сервисов).
        -> {"servers": [{ip, iface, tunnel: True/False/None}], "redirect": адрес или None} или None."""
        return None

    def menu_apps(self):
        """-> [(имя, ключ для конфига, значок QIcon или None, подпись)]."""
        return []

    def file_to_key(self, path):
        """Файл, выбранный пользователем -> ключ приложения (или ValueError)."""
        return path

    def app_icon(self, key):
        return None

    def describe_key(self, key):
        return key

    def needs_driver(self, cfg):
        return False

    def drop_to_app(self, path):
        """Файл, перетащенный в окно или выбранный в диалоге -> (имя, ключ) или ValueError."""
        key = self.file_to_key(path)
        return os.path.splitext(os.path.basename(path))[0], key

    def activity(self, cfg):
        """-> {ключ программы: {"running": bool, "conns": int}} (блокирующий)."""
        return {}

    def traffic(self):
        """-> [(время, байт/с через VPN, байт/с напрямую)] за последний час."""
        return []

    def processes(self):
        return []

    # обновления
    def update_asset(self, version, names):
        """Какой файл релиза нужен этой сборке (имя из names) или None."""
        return None

    def install_update(self, folder, path, rel):
        """Поставить скачанный и проверенный файл (блокирующий). -> (ok, текст).
        После успеха окно вызывает restart()."""
        raise NotImplementedError

    def restart(self):
        """Запустить обновлённую программу заново (текущий процесс окно затем закроет)."""
        import subprocess
        import sys
        subprocess.Popen([sys.executable] + sys.argv, start_new_session=True)

    # профили — по умолчанию в папке настроек окна
    def list_profiles(self):
        d = os.path.join(prefs_dir(), "profiles")
        try:
            return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
        except OSError:
            return []

    def save_profile(self, name, cfg):
        if not name or "/" in name or "\\" in name or name.startswith("."):
            raise ValueError("Недопустимое имя профиля")
        d = os.path.join(prefs_dir(), "profiles")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)

    def load_profile(self, name):
        with open(os.path.join(prefs_dir(), "profiles", name + ".json"), encoding="utf-8") as f:
            return json.load(f)

    def delete_profile(self, name):
        os.remove(os.path.join(prefs_dir(), "profiles", name + ".json"))


def prefs_dir():
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "HappSplit")
    return os.path.expanduser("~/.config/happsplit")


class Prefs:
    """Настройки самого окна (тема, первое знакомство) — у каждого пользователя свои."""

    def __init__(self):
        self.path = os.path.join(prefs_dir(), "ui.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
