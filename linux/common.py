"""Общий код окна настройки и трея Happ Split (работает от имени пользователя)."""
import grp
import json
import os
import re
import shlex
import subprocess

import helper

LIB = "/usr/local/lib/happsplit"
HELPER = LIB + "/helper.py"
PKEXEC_HELPER = LIB + "/happsplit-helper"
PKEXEC_HELPER_KEEP = LIB + "/happsplit-helper-keep"  # polkit помнит пароль ~5 минут
CONF_DIR = os.path.expanduser("~/.config/happsplit")
USER_CFG = CONF_DIR + "/config.json"
PROFILES = CONF_DIR + "/profiles"
SYS_CFG = helper.CFG
APPS_DIR = os.path.expanduser("~/.local/share/applications")

ROUTES = [("default", "По режиму"), ("direct", "Напрямую"), ("vpn", "Через VPN")]
GROUP_LABEL = {"vpndirect": "Напрямую", "vpnforce": "Через VPN", "vpnonly": "Через VPN + kill switch",
               "vpnautoks": "По режиму + kill switch"}


def load_cfg():
    """Действующие настройки — в /etc; ~/.config — только запасной вариант."""
    for p in (SYS_CFG, USER_CFG):
        try:
            with open(p) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return dict(helper.DEFAULT_CFG)


def run_helper(*args, timeout=30):
    r = subprocess.run(["/usr/bin/python3", "-I", HELPER, *args], text=True,
                       capture_output=True, timeout=timeout)
    return r


def get_status():
    try:
        return json.loads(run_helper("status", timeout=10).stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def check_ip():
    try:
        return json.loads(run_helper("check", timeout=90).stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def apply_cfg(cfg, remember=False):
    """Применить через pkexec (блокирует). -> (ok, текст)."""
    old = load_cfg()
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(USER_CFG, "w") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    r = subprocess.run(["pkexec", PKEXEC_HELPER_KEEP if remember else PKEXEC_HELPER, "apply", USER_CFG], text=True, capture_output=True)
    ok = r.returncode == 0
    msg = (r.stdout if ok else r.stderr).strip() or ("Готово." if ok else "Отменено.")
    if ok:
        problems = sync_desktop_entries(old, cfg)
        if problems:
            msg += "\n\n" + "\n".join(problems)
    return ok, msg


# ---------- ярлыки (Flatpak, Snap, AppImage) ----------

def _desktop_ids(cfg):
    return {a["path"][len("desktop:"):] for a in cfg.get("apps", []) if a.get("path", "").startswith("desktop:")}


def sync_desktop_entries(old, new):
    problems = []
    want, had = _desktop_ids(new), _desktop_ids(old)
    for did in sorted(want):
        try:
            override_desktop(did, True)
        except (OSError, ValueError) as e:
            problems.append(f"Ярлык {did}: {e}")
    for did in sorted(had - want):
        try:
            override_desktop(did, False)
        except (OSError, ValueError) as e:
            problems.append(f"Ярлык {did}: {e}")
    return problems


def _find_desktop(did):
    dirs = [APPS_DIR] + [os.path.join(d, "applications") for d in
                         os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
    dirs += ["/var/lib/flatpak/exports/share/applications",
             os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
             "/var/lib/snapd/desktop/applications"]
    for d in dirs:
        p = os.path.join(d, did)
        if os.path.isfile(p):
            return p
    return None


def override_desktop(did, enable):
    """Ярлык запускает приложение через launch с ключом desktop:<id> (нужная группа берётся из конфига).

    Ярлык из системы копируется в ~/.local/share/applications (пользовательский важнее системного);
    ярлык, который уже лежит там (AppImage), меняется на месте с сохранением исходной строки Exec.
    """
    if not re.match(r"^[A-Za-z0-9._-]{1,200}\.desktop$", did):
        raise ValueError("недопустимое имя ярлыка")
    src = _find_desktop(did)
    user_path = os.path.join(APPS_DIR, did)
    if enable:
        if src is None:
            raise ValueError("ярлык не найден")
        with open(src) as f:
            lines = f.read().splitlines()
        if any(line.startswith("X-Happsplit=") for line in lines):
            return  # уже наш
        copy = os.path.realpath(src) != os.path.realpath(user_path)
        out, prefix = [], f"{LIB}/launch desktop:{did} "
        for line in lines:
            if line.startswith("Exec="):
                out.append("X-Happsplit-Exec=" + line[5:])
                out.append("Exec=" + prefix + line[5:])
            elif line.startswith("TryExec="):
                continue
            elif line.startswith("DBusActivatable="):
                out.append("DBusActivatable=false")  # иначе запуск идёт мимо Exec
            else:
                out.append(line)
            if line.strip() == "[Desktop Entry]":
                out.append("X-Happsplit=" + ("copy" if copy else "inplace"))
        os.makedirs(APPS_DIR, exist_ok=True)
        tmp = user_path + ".happsplit-tmp"
        with open(tmp, "w") as f:
            f.write("\n".join(out) + "\n")
        os.replace(tmp, user_path)
    else:
        try:
            with open(user_path) as f:
                lines = f.read().splitlines()
        except OSError:
            return
        kind = next((line.split("=", 1)[1] for line in lines if line.startswith("X-Happsplit=")), None)
        if kind == "copy":
            os.remove(user_path)
        elif kind == "inplace":
            out = []
            for line in lines:
                if line.startswith("X-Happsplit=") or line.startswith("Exec="):
                    continue
                if line.startswith("X-Happsplit-Exec="):
                    out.append("Exec=" + line[len("X-Happsplit-Exec="):])
                else:
                    out.append(line)
            with open(user_path, "w") as f:
                f.write("\n".join(out) + "\n")


def needs_desktop_entry(exe, did):
    """Flatpak/Snap/AppImage и файлы в домашней папке — через ярлык, а не обёртку файла."""
    if not did:
        return False
    base = os.path.basename(exe or "")
    return (base in ("flatpak", "snap") or (exe or "").startswith((os.path.expanduser("~"), "/snap/", "/var/lib/flatpak"))
            or base.lower().endswith(".appimage"))


# ---------- профили ----------

def list_profiles():
    try:
        return sorted(f[:-5] for f in os.listdir(PROFILES) if f.endswith(".json"))
    except OSError:
        return []


def profile_path(name):
    if not re.match(r"^[\w .-]{1,50}$", name) or name.startswith("."):
        raise ValueError("Имя профиля: буквы, цифры, пробел, точка, дефис")
    return os.path.join(PROFILES, name + ".json")


def save_profile(name, cfg):
    os.makedirs(PROFILES, exist_ok=True)
    with open(profile_path(name), "w") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def load_profile(name):
    with open(profile_path(name)) as f:
        return json.load(f)


def delete_profile(name):
    os.remove(profile_path(name))


# ---------- процессы ----------

def processes():
    """Запущенные программы с особым маршрутом. -> [(pid, имя, маршрут)].

    Узнаём по ячейке systemd (happsplit*.slice), по метке HAPPSPLIT_CLASS (Flatpak) или по группе
    (программы, запущенные прежней версией)."""
    slice_cls = {v: k for k, v in helper.SLICES.items()}
    gids = {}
    for name in GROUP_LABEL:
        try:
            gids[grp.getgrnam(name).gr_gid] = name
        except KeyError:
            pass
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                cg = f.read()
            cls = next((c for sl, c in slice_cls.items() if "/" + sl + "/" in cg), None)
            if cls is None:
                with open(f"/proc/{pid}/environ", "rb") as f:
                    m = re.search(rb"(?:^|\0)HAPPSPLIT_CLASS=([a-z]+)", f.read())
                cls = m.group(1).decode() if m else None
            if cls is None:
                with open(f"/proc/{pid}/status") as f:
                    g = re.search(r"^Gid:\s+(\d+)", f.read(), re.M)
                cls = gids.get(int(g.group(1))) if g else None
            if cls not in GROUP_LABEL:
                continue
            try:
                name = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
            except OSError:
                with open(f"/proc/{pid}/comm") as f:
                    name = f.read().strip()
            out.append((int(pid), name, GROUP_LABEL[cls]))
        except (OSError, AttributeError):
            continue
    return sorted(out, key=lambda x: (x[2], x[1].lower(), x[0]))


def require_vpn_running(cfg):
    """Запущенные приложения «только с VPN». -> {ключ приложения: (имя, [pid])}.

    launch помечает такие процессы переменной окружения HAPPSPLIT_APP; её наследуют дочерние процессы.
    """
    apps = {a["path"]: a.get("name") or a["path"] for a in cfg.get("apps", []) if a.get("require_vpn")}
    out = {}
    if not apps:
        return out
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/environ", "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            continue
        for item in env:
            if item.startswith(b"HAPPSPLIT_APP="):
                key = item[len(b"HAPPSPLIT_APP="):].decode(errors="replace")
                if key in apps:
                    out.setdefault(key, (apps[key], []))[1].append(int(pid))
                break
    return out


def shell_join(args):
    return " ".join(shlex.quote(a) for a in args)
