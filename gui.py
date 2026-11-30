#!/usr/bin/env python3
"""Happ Split — окно настройки раздельного туннелирования поверх Happ."""
import json
import os
import shutil
import subprocess
import threading

import gi

import helper  # лежит рядом: проверка хостов
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

LIB = "/usr/local/lib/happsplit"
HELPER = LIB + "/helper.py"
PKEXEC_HELPER = LIB + "/happsplit-helper"
USER_CFG = os.path.expanduser("~/.config/happsplit/config.json")
SYS_CFG = "/etc/happsplit/config.json"

MODES = [("vpn", "Всё через VPN, кроме исключений"),
         ("direct", "Всё напрямую, кроме выбранного")]
ROUTES = [("default", "По режиму"), ("direct", "Напрямую"), ("vpn", "Через VPN")]
OLD_CATS = {"default": ("default", False), "direct": ("direct", False),
            "vpn": ("vpn", False), "ks": ("vpn", True)}

HELP = """Как это работает

Happ держит туннель (интерфейс happ-xray). Это окно решает, какое приложение идёт через него, а какое — напрямую через Wi-Fi.

Режим по умолчанию — для всех приложений, которых нет в списке, и для тех, у кого маршрут «По режиму».

Для каждого приложения:
  • Маршрут: По режиму / Напрямую / Через VPN.
  • Kill switch (галочка): если туннель Happ упал, приложение теряет интернет, а не уходит мимо VPN.
    Для маршрута «Напрямую» галочка не действует.
    Локальная сеть (192.168.x.x, 10.x.x.x и т.п.) остаётся доступна всегда.

DNS через VPN (галочка вверху): системный DNS (systemd-resolved) спрашивает 1.1.1.1 через туннель,
а не роутер/провайдера. Так провайдер не видит, какие сайты открывают приложения «через VPN».
Минус: локальные имена роутера (*.lan, *.home) могут перестать разрешаться.

Хосты напрямую: трафик к этим IP/доменам от любого приложения всегда идёт мимо VPN
(важнее маршрута приложения и kill switch). Домены переразрешаются каждые 2 минуты.

После изменения приложение нужно полностью закрыть и открыть снова.
Нажимайте «Применить», чтобы изменения вступили в силу. Только IPv4."""


def combo_store(pairs):
    s = Gtk.ListStore(str, str)
    for k, v in pairs:
        s.append([k, v])
    return s


def label_of(pairs, key):
    return dict(pairs).get(key, key)


def key_of(pairs, label):
    return {v: k for k, v in pairs}.get(label, label)


def load_cfg():
    # действующие настройки — в /etc; ~/.config — только запасной вариант
    for p in (SYS_CFG, USER_CFG):
        try:
            with open(p) as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return {"enabled": True, "mode": "vpn", "tun": "happ-xray", "dns_vpn": True, "apps": [], "hosts": []}


def desktop_apps():
    """(имя, путь к исполняемому файлу) из меню приложений."""
    res = {}
    for info in Gio.AppInfo.get_all():
        if not info.should_show():
            continue
        exe = info.get_executable()
        if not exe:
            continue
        path = exe if exe.startswith("/") else shutil.which(exe)
        if path and path not in res:
            res[path] = info.get_display_name()
    return sorted(((n, p) for p, n in res.items()), key=lambda x: x[0].lower())


class Win(Gtk.Window):
    def __init__(self):
        super().__init__(title="Happ Split")
        self.set_default_size(760, 520)
        self.cfg = load_cfg()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
        self.add(box)

        # --- верхняя панель ---
        top = Gtk.Box(spacing=8)
        box.pack_start(top, False, False, 0)
        self.enabled = Gtk.Switch(active=self.cfg.get("enabled", True), valign=Gtk.Align.CENTER)
        top.pack_start(Gtk.Label(label="Включено"), False, False, 0)
        top.pack_start(self.enabled, False, False, 0)
        top.pack_start(Gtk.Label(label="   Режим:"), False, False, 0)
        self.mode = Gtk.ComboBoxText()
        for k, v in MODES:
            self.mode.append(k, v)
        self.mode.set_active_id(self.cfg.get("mode", "vpn"))
        top.pack_start(self.mode, False, False, 0)
        self.dns_vpn = Gtk.CheckButton(label="DNS через VPN", active=self.cfg.get("dns_vpn", True))
        self.dns_vpn.set_tooltip_text("Системный DNS идёт через туннель на 1.1.1.1, а не к провайдеру")
        top.pack_start(self.dns_vpn, False, False, 6)
        apply_btn = Gtk.Button(label="Применить")
        apply_btn.get_style_context().add_class("suggested-action")
        apply_btn.connect("clicked", self.on_apply)
        top.pack_end(apply_btn, False, False, 0)

        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)

        nb = Gtk.Notebook()
        box.pack_start(nb, True, True, 0)
        nb.append_page(self.apps_page(), Gtk.Label(label="Приложения"))
        nb.append_page(self.hosts_page(), Gtk.Label(label="Хосты напрямую"))
        nb.append_page(self.help_page(), Gtk.Label(label="Справка"))
        for h in self.cfg.get("hosts", []):
            self.hosts_store.append([h])

        for a in self.cfg.get("apps", []):
            if "category" in a and "route" not in a:
                route, ks = OLD_CATS.get(a["category"], ("default", False))
            else:
                route, ks = a.get("route", "default"), bool(a.get("killswitch", False))
            self.add_row(a.get("name", ""), a["path"], route, ks)

        self.update_status()
        GLib.timeout_add_seconds(5, self.update_status)

    # --- вкладки ---
    # колонки: 0 имя, 1 путь, 2 маршрут (подпись), 3 kill switch, 4 галочка активна
    def add_row(self, name, path, route, ks):
        self.apps_store.append([name, path, label_of(ROUTES, route), ks and route != "direct", route != "direct"])

    def apps_page(self):
        self.apps_store = Gtk.ListStore(str, str, str, bool, bool)
        tv = self.apps_view = Gtk.TreeView(model=self.apps_store)
        for i, title in ((0, "Приложение"), (1, "Файл")):
            col = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i)
            col.set_resizable(True)
            col.set_expand(True)
            tv.append_column(col)
        rc = Gtk.CellRendererCombo(model=combo_store(ROUTES), text_column=1, editable=True, has_entry=False)
        rc.connect("changed", self.on_route)
        tv.append_column(Gtk.TreeViewColumn("Маршрут", rc, text=2))
        tg = Gtk.CellRendererToggle()
        tg.connect("toggled", self.on_ks)
        tv.append_column(Gtk.TreeViewColumn("Kill switch", tg, active=3, activatable=4, sensitive=4))
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.add(tv)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=6)
        page.pack_start(sw, True, True, 0)
        row = Gtk.Box(spacing=6)
        for text, cb in (("Добавить из меню…", self.add_from_menu), ("Добавить файл…", self.add_file),
                         ("Удалить", lambda *_: self.remove_selected(self.apps_view))):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            row.pack_start(b, False, False, 0)
        page.pack_start(row, False, False, 0)
        return page

    def hosts_page(self):
        self.hosts_store = Gtk.ListStore(str)
        tv = Gtk.TreeView(model=self.hosts_store)
        tv.append_column(Gtk.TreeViewColumn("IP, подсеть или домен", Gtk.CellRendererText(), text=0))
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.add(tv)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=6)
        page.pack_start(Gtk.Label(xalign=0, wrap=True, label=(
            "Трафик к этим хостам от любого приложения идёт мимо VPN. "
            "Например, ваш SSH-сервер.")), False, False, 0)
        page.pack_start(sw, True, True, 0)
        row = Gtk.Box(spacing=6)
        entry = Gtk.Entry(placeholder_text="1.2.3.4, 1.2.3.0/24 или server.example.com", hexpand=True)

        def add(*_):
            v = entry.get_text().strip()
            if not v:
                return
            try:
                v = helper.clean_host(v)
            except ValueError as e:
                self.error(str(e))
                return
            if not any(r[0] == v for r in self.hosts_store):
                self.hosts_store.append([v])
            entry.set_text("")
        entry.connect("activate", add)
        add_btn = Gtk.Button(label="Добавить")
        add_btn.connect("clicked", add)
        del_btn = Gtk.Button(label="Удалить")
        del_btn.connect("clicked", lambda *_: self.remove_selected(tv))
        row.pack_start(entry, True, True, 0)
        row.pack_start(add_btn, False, False, 0)
        row.pack_start(del_btn, False, False, 0)
        page.pack_start(row, False, False, 0)
        return page

    def on_route(self, renderer, path, it):
        label = renderer.props.model[it][1]
        row = self.apps_store[path]
        row[2] = label
        direct = key_of(ROUTES, label) == "direct"
        row[4] = not direct
        if direct:
            row[3] = False

    def on_ks(self, renderer, path):
        row = self.apps_store[path]
        if row[4]:
            row[3] = not row[3]

    def help_page(self):
        tv = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD, left_margin=10, top_margin=10)
        tv.get_buffer().set_text(HELP)
        sw = Gtk.ScrolledWindow()
        sw.add(tv)
        return sw

    # --- действия ---
    def error(self, text):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.ERROR,
                              buttons=Gtk.ButtonsType.OK, text=text)
        d.run()
        d.destroy()

    def remove_selected(self, tv):
        model, it = tv.get_selection().get_selected()
        if it:
            model.remove(it)

    def has_app(self, path):
        return any(r[1] == path for r in self.apps_store)

    def add_from_menu(self, *_):
        dlg = Gtk.Dialog(title="Приложения из меню", transient_for=self, modal=True)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Добавить", Gtk.ResponseType.OK)
        dlg.set_default_size(480, 500)
        store = Gtk.ListStore(str, str)
        for name, path in desktop_apps():
            store.append([name, path])
        tv = Gtk.TreeView(model=store)
        tv.append_column(Gtk.TreeViewColumn("Приложение", Gtk.CellRendererText(), text=0))
        tv.append_column(Gtk.TreeViewColumn("Файл", Gtk.CellRendererText(), text=1))
        tv.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        tv.connect("row-activated", lambda *_: dlg.response(Gtk.ResponseType.OK))
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.add(tv)
        dlg.get_content_area().pack_start(sw, True, True, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            model, paths = tv.get_selection().get_selected_rows()
            for p in paths:
                name, path = model[p][0], model[p][1]
                if not self.has_app(path):
                    self.add_row(name, path, "default", False)
        dlg.destroy()

    def add_file(self, *_):
        dlg = Gtk.FileChooserDialog(title="Исполняемый файл", transient_for=self,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Добавить", Gtk.ResponseType.OK)
        dlg.set_current_folder("/usr/bin")
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            if not self.has_app(path):
                self.add_row(os.path.basename(path), path, "default", False)
        dlg.destroy()

    def collect(self):
        return {
            "enabled": self.enabled.get_active(),
            "mode": self.mode.get_active_id() or "vpn",
            "tun": self.cfg.get("tun", "happ-xray"),
            "dns_vpn": self.dns_vpn.get_active(),
            "apps": [{"name": r[0], "path": r[1], "route": key_of(ROUTES, r[2]), "killswitch": r[3]}
                     for r in self.apps_store],
            "hosts": [r[0] for r in self.hosts_store],
        }

    def on_apply(self, btn):
        cfg = self.collect()
        os.makedirs(os.path.dirname(USER_CFG), exist_ok=True)
        with open(USER_CFG, "w") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        btn.set_sensitive(False)
        self.status.set_text("Применяю…")

        def work():
            r = subprocess.run(["pkexec", PKEXEC_HELPER, "apply", USER_CFG],
                               text=True, capture_output=True)
            GLib.idle_add(done, r)

        def done(r):
            btn.set_sensitive(True)
            ok = r.returncode == 0
            msg = (r.stdout if ok else r.stderr).strip() or ("Готово." if ok else "Отменено.")
            d = Gtk.MessageDialog(transient_for=self, modal=True,
                                  message_type=Gtk.MessageType.INFO if ok else Gtk.MessageType.ERROR,
                                  buttons=Gtk.ButtonsType.OK, text=msg)
            if ok and cfg["apps"]:
                d.format_secondary_text("Перезапустите приложения, у которых меняли маршрут.")
            d.run()
            d.destroy()
            self.update_status()

        threading.Thread(target=work, daemon=True).start()

    def update_status(self):
        """Опрос статуса в фоновом потоке, чтобы окно не подвисало."""
        if getattr(self, "_status_busy", False):
            return True
        self._status_busy = True

        def work():
            try:
                s = json.loads(subprocess.run(["/usr/bin/python3", "-I", HELPER, "status"],
                                              text=True, capture_output=True, timeout=10).stdout)
                text = (f"Туннель Happ: {'есть' if s['tun_up'] else 'НЕТ'}   •   "
                        f"Правила: {'работают' if s['rules_active'] else 'не активны'}   •   "
                        f"Wi-Fi/сеть: {s['wan'] or 'не найдена'}")
            except (ValueError, KeyError, OSError, subprocess.SubprocessError):
                text = "Статус недоступен"
            GLib.idle_add(show, text)

        def show(text):
            self.status.set_text(text)
            self._status_busy = False

        threading.Thread(target=work, daemon=True).start()
        return True


def main():
    w = Win()
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
