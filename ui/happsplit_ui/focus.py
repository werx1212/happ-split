"""Маршрут активного окна для значка в трее. Без Qt.

Окно спрашивает у ОС, какой программе принадлежит активное окно (backend.focused_app), и по
настройкам Happ Split решает, идёт она через VPN или напрямую.
"""
import ntpath
import posixpath

# ячейки systemd на Linux (их ставит launch): по ним маршрут виден точно, даже у дочерних процессов
SLICE_ROUTE = {"happsplitdirect.slice": "direct", "happsplitforce.slice": "vpn", "happsplitonly.slice": "vpn",
               "happsplitautoks.slice": None}  # None — по режиму


def find_app(cfg, path, windows=False):
    """Программа из списка, к которой относится файл path (или пакет .app на macOS). -> запись или None."""
    if not path:
        return None
    norm = path.lower() if windows else path
    for a in cfg.get("apps", []):
        key = a["path"].lower() if windows else a["path"]
        if norm == key or (key.lower().endswith(".app") and norm.startswith(key + "/")):
            return a
    return None


def route_for(cfg, path=None, slice_route=False, windows=False):
    """-> (маршрут "vpn" | "direct", программа из списка или None).

    slice_route — маршрут по ячейке systemd (Linux): "vpn" / "direct" / None (по режиму) / False (не в ячейке)."""
    mode = cfg.get("mode", "vpn")
    app = find_app(cfg, path, windows)
    if slice_route is not False:
        return slice_route or mode, app
    if app is None:
        return mode, None
    return (mode if app.get("route", "default") == "default" else app["route"]), app


def display_name(path, app=None, comm=None):
    if app and app.get("name"):
        return app["name"]
    if comm:
        return comm
    if not path:
        return "?"
    base = (ntpath if "\\" in path else posixpath).basename(path.rstrip("/"))
    for ext in (".exe", ".app"):
        if base.lower().endswith(ext):
            return base[:-len(ext)]
    return base


def slice_of(cgroup_text):
    """Содержимое /proc/<pid>/cgroup -> маршрут ячейки ("vpn" / "direct" / None) или False."""
    for line in (cgroup_text or "").splitlines():
        for part in line.rsplit(":", 1)[-1].split("/"):
            if part in SLICE_ROUTE:
                return SLICE_ROUTE[part]
    return False


def xprop_window(text):
    """«_NET_ACTIVE_WINDOW: window id # 0x3a00007» -> id или None (0x0 — окна нет)."""
    import re
    m = re.search(r"#\s*(0x[0-9a-fA-F]+)", text or "")
    return m.group(1) if m and int(m.group(1), 16) else None


def xprop_pid(text):
    import re
    m = re.search(r"=\s*(\d+)", text or "")
    return int(m.group(1)) if m else None


def sway_focused_pid(tree):
    """Дерево из «swaymsg -t get_tree» (dict) -> pid окна в фокусе или None."""
    stack = [tree]
    while stack:
        n = stack.pop()
        if n.get("focused") and n.get("pid"):
            return n["pid"]
        stack += n.get("nodes", []) + n.get("floating_nodes", [])
    return None


def lsappinfo_path(text):
    """«"LSBundlePath"="/Applications/Safari.app"» -> путь или None."""
    import re
    m = re.search(r'"LSBundlePath"\s*=\s*"([^"]+)"', text or "")
    return m.group(1) if m else None
