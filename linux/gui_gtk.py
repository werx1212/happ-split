#!/usr/bin/env python3
"""Happ Split — окно настройки раздельного туннелирования поверх Happ."""
import json
import os
import shutil
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import common  # noqa: E402
import helper  # noqa: E402  (проверка хостов)
from common import ROUTES  # noqa: E402

MODES = [("vpn", "Всё через VPN, кроме исключений"),
         ("direct", "Всё напрямую, кроме выбранного")]
OLD_CATS = helper.OLD_CATS

HELP = """Как это работает

Happ держит туннель (интерфейс happ-xray). Это окно решает, какое приложение идёт через него, а какое — напрямую через Wi-Fi.

Режим по умолчанию — для всех приложений, которых нет в списке, и для тех, у кого маршрут «По режиму».

Для каждого приложения:
  • Маршрут: По режиму / Напрямую / Через VPN.
  • Kill switch (галочка): если туннель Happ упал, приложение теряет интернет, а не уходит мимо VPN.
    Для маршрута «Напрямую» галочка не действует.
    Локальная сеть (192.168.x.x, 10.x.x.x и т.п.) остаётся доступна всегда.
  • Обычные программы оборачиваются (файл заменяется маленьким скриптом). Flatpak, Snap, AppImage
    и программы из домашней папки настраиваются через свой ярлык в меню — запускайте их из меню.
  • Если программа сама обновилась и затёрла обёртку, она восстанавливается автоматически.
  • Только с VPN (галочка): приложение не откроется, пока туннель Happ не включён, — появится
    уведомление. Заодно включаются маршрут «Через VPN» и kill switch: если VPN упадёт у уже
    открытого приложения, у него пропадёт интернет.
  • Flatpak-приложения под Happ Split запускаются без портала документов: файлы из домашней
    папки доступны как обычно, но перетаскивание файлов из других песочниц может не работать.

DNS через VPN (галочка вверху): системный DNS (systemd-resolved) спрашивает 1.1.1.1 через туннель,
а не роутер/провайдера. Так провайдер не видит, какие сайты открывают приложения «через VPN».
Минус: локальные имена роутера (*.lan, *.home) могут перестать разрешаться.

Хосты напрямую: трафик к этим IP/доменам от любого приложения всегда идёт мимо VPN
(важнее маршрута приложения и kill switch).
  • example.com — только этот домен; *.example.com — домен со всеми поддоменами.
  • IP доменов подхватываются в момент DNS-запроса и дополнительно переразрешаются каждые 2 минуты.
    Браузер со своим DNS-over-HTTPS может получать другие IP — тогда добавьте подсеть.

Уже открытые соединения сохраняют свой маршрут; новые идут по новым правилам.
После изменения маршрута приложения его нужно полностью закрыть и открыть снова.

Проверить: показывает внешний IP и страну для каждого маршрута (запрос к трассировке Cloudflare; сервисы вроде ipinfo.io Happ часто пускает напрямую).
Профили: сохраните набор настроек («Дом», «Работа») и переключайтесь здесь или из трея.
Только IPv4."""


def combo_store(pairs):
    s = Gtk.ListStore(str, str)
    for k, v in pairs:
        s.append([k, v])
    return s


def label_of(pairs, key):
    return dict(pairs).get(key, key)


def key_of(pairs, label):
    return {v: k for k, v in pairs}.get(label, label)


def desktop_apps():
    """(имя, ключ для конфига, что показать в колонке «Файл») из меню приложений."""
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
            res[key] = info.get_display_name()
    return sorted(((n, k, show_path(k)) for k, n in res.items()), key=lambda x: x[0].lower())


def show_path(key):
    return "ярлык " + key[len("desktop:"):] if key.startswith("desktop:") else key


class Win(Gtk.Window):
    def __init__(self):
        super().__init__(title="Happ Split")
        self.set_default_size(820, 560)
        self.set_icon_name("network-vpn")
        self.cfg = common.load_cfg()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10)
        self.add(box)

        # --- верхняя панель ---
        top = Gtk.Box(spacing=8)
        box.pack_start(top, False, False, 0)
        self.enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
        top.pack_start(Gtk.Label(label="Включено"), False, False, 0)
        top.pack_start(self.enabled, False, False, 0)
        top.pack_start(Gtk.Label(label="   Режим:"), False, False, 0)
        self.mode = Gtk.ComboBoxText()
        for k, v in MODES:
            self.mode.append(k, v)
        top.pack_start(self.mode, False, False, 0)
        self.dns_vpn = Gtk.CheckButton(label="DNS через VPN")
        self.dns_vpn.set_tooltip_text("Системный DNS идёт через туннель на 1.1.1.1, а не к провайдеру")
        top.pack_start(self.dns_vpn, False, False, 6)
        apply_btn = Gtk.Button(label="Применить")
        apply_btn.get_style_context().add_class("suggested-action")
        apply_btn.connect("clicked", self.on_apply)
        top.pack_end(apply_btn, False, False, 0)
        check_btn = Gtk.Button(label="Проверить")
        check_btn.set_tooltip_text("Внешний IP для каждого маршрута")
        check_btn.connect("clicked", self.on_check)
        top.pack_end(check_btn, False, False, 0)

        # --- профили ---
        prow = Gtk.Box(spacing=6)
        box.pack_start(prow, False, False, 0)
        prow.pack_start(Gtk.Label(label="Профиль:"), False, False, 0)
        self.profile = Gtk.ComboBoxText()
        prow.pack_start(self.profile, False, False, 0)
        for text, cb in (("Загрузить", self.on_profile_load), ("Сохранить как…", self.on_profile_save),
                         ("Удалить профиль", self.on_profile_delete)):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            prow.pack_start(b, False, False, 0)
        for text, cb in (("Импорт…", self.on_import), ("Экспорт…", self.on_export)):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            prow.pack_end(b, False, False, 0)
        self.fill_profiles()

        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        box.pack_start(self.status, False, False, 0)

        nb = self.nb = Gtk.Notebook()
        box.pack_start(nb, True, True, 0)
        nb.append_page(self.apps_page(), Gtk.Label(label="Приложения"))
        nb.append_page(self.hosts_page(), Gtk.Label(label="Хосты напрямую"))
        nb.append_page(self.procs_page(), Gtk.Label(label="Процессы"))
        nb.append_page(self.help_page(), Gtk.Label(label="Справка"))

        self.set_cfg(self.cfg)
        self.update_status()
        GLib.timeout_add_seconds(5, self.update_status)

    # --- заполнение из конфига ---
    def set_cfg(self, cfg):
        self.enabled.set_active(cfg.get("enabled", True))
        self.mode.set_active_id(cfg.get("mode", "vpn"))
        self.dns_vpn.set_active(cfg.get("dns_vpn", True))
        self.apps_store.clear()
        for a in cfg.get("apps", []):
            if "category" in a and "route" not in a:
                route, ks = OLD_CATS.get(a["category"], ("default", False))
            else:
                route, ks = a.get("route", "default"), bool(a.get("killswitch", False))
            self.add_row(a.get("name", ""), a["path"], route, ks, bool(a.get("require_vpn")))
        self.hosts_store.clear()
        for h in cfg.get("hosts", []):
            self.hosts_store.append([h])

    # --- вкладки ---
    # колонки: 0 имя, 1 ключ (путь или desktop:id), 2 маршрут (подпись), 3 kill switch, 4 галочка активна, 5 показ
    def add_row(self, name, path, route, ks, need=False):
        if need:
            route, ks = "vpn", True
        self.apps_store.append([name, path, label_of(ROUTES, route), ks and route != "direct",
                                route != "direct" and not need, show_path(path), need])

    def apps_page(self):
        # колонки: 0 имя, 1 ключ, 2 маршрут, 3 kill switch, 4 галочка KS активна, 5 показ, 6 только с VPN
        self.apps_store = Gtk.ListStore(str, str, str, bool, bool, str, bool)
        tv = self.apps_view = Gtk.TreeView(model=self.apps_store)
        for i, title in ((0, "Приложение"), (5, "Файл")):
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
        tn = Gtk.CellRendererToggle()
        tn.connect("toggled", self.on_need)
        col = Gtk.TreeViewColumn("Только с VPN", tn, active=6)
        tv.append_column(col)
        col.get_button().set_tooltip_text("Не запускать приложение, пока туннель Happ не включён "
                                          "(заодно маршрут «Через VPN» и kill switch)")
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
            "Трафик к этим хостам от любого приложения идёт мимо VPN. Например, ваш SSH-сервер. "
            "*.example.com — домен со всеми поддоменами.")), False, False, 0)
        page.pack_start(sw, True, True, 0)
        row = Gtk.Box(spacing=6)
        entry = Gtk.Entry(placeholder_text="1.2.3.4, 1.2.3.0/24, server.example.com или *.example.com",
                          hexpand=True)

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

    def procs_page(self):
        self.procs_store = Gtk.ListStore(int, str, str)
        tv = Gtk.TreeView(model=self.procs_store)
        for i, title in ((1, "Процесс"), (0, "PID"), (2, "Маршрут")):
            col = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i)
            col.set_resizable(True)
            col.set_sort_column_id(i)
            tv.append_column(col)
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.add(tv)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=6)
        page.pack_start(Gtk.Label(xalign=0, wrap=True, label=(
            "Запущенные процессы с особым маршрутом. Остальные идут по режиму. "
            "Если нужного приложения здесь нет — оно запущено до настройки: закройте и откройте его.")),
            False, False, 0)
        page.pack_start(sw, True, True, 0)
        return page

    def fill_procs(self):
        self.procs_store.clear()
        for pid, name, route in common.processes():
            self.procs_store.append([pid, name, route])

    def on_route(self, renderer, path, it):
        label = renderer.props.model[it][1]
        row = self.apps_store[path]
        row[2] = label
        direct = key_of(ROUTES, label) == "direct"
        if direct:
            row[6] = False  # «только с VPN» и «напрямую» несовместимы
        elif row[6]:
            row[2] = label_of(ROUTES, "vpn")
            return
        row[4] = not direct
        if direct:
            row[3] = False

    def on_need(self, renderer, path):
        row = self.apps_store[path]
        row[6] = not row[6]
        if row[6]:
            row[2], row[3] = label_of(ROUTES, "vpn"), True
        row[4] = not row[6]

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
    def error(self, text, secondary=None):
        self.message(text, secondary, Gtk.MessageType.ERROR)

    def message(self, text, secondary=None, kind=Gtk.MessageType.INFO):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=kind,
                              buttons=Gtk.ButtonsType.OK, text=text)
        if secondary:
            d.format_secondary_text(secondary)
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
        dlg.set_default_size(560, 500)
        store = Gtk.ListStore(str, str, str)
        for name, key, shown in desktop_apps():
            store.append([name, key, shown])
        tv = Gtk.TreeView(model=store)
        tv.append_column(Gtk.TreeViewColumn("Приложение", Gtk.CellRendererText(), text=0))
        tv.append_column(Gtk.TreeViewColumn("Файл", Gtk.CellRendererText(), text=2))
        tv.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        tv.connect("row-activated", lambda *_: dlg.response(Gtk.ResponseType.OK))
        sw = Gtk.ScrolledWindow(vexpand=True)
        sw.add(tv)
        dlg.get_content_area().pack_start(sw, True, True, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            model, paths = tv.get_selection().get_selected_rows()
            for p in paths:
                name, key = model[p][0], model[p][1]
                if not self.has_app(key):
                    self.add_row(name, key, "default", False)
        dlg.destroy()

    def add_file(self, *_):
        dlg = Gtk.FileChooserDialog(title="Исполняемый файл", transient_for=self,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Добавить", Gtk.ResponseType.OK)
        dlg.set_current_folder("/usr/bin")
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            if path.startswith(os.path.expanduser("~")) or path.lower().endswith(".appimage"):
                dlg.destroy()
                self.error("Файлы из домашней папки и AppImage добавляйте через «Добавить из меню…»",
                           "Для них маршрут задаётся через ярлык в меню, а не обёрткой файла.")
                return
            if not self.has_app(path):
                self.add_row(os.path.basename(path), path, "default", False)
        dlg.destroy()

    def collect(self):
        return {
            "enabled": self.enabled.get_active(),
            "mode": self.mode.get_active_id() or "vpn",
            "tun": self.cfg.get("tun", "happ-xray"),
            "dns_vpn": self.dns_vpn.get_active(),
            "apps": [{"name": r[0], "path": r[1], "route": key_of(ROUTES, r[2]), "killswitch": r[3],
                      "require_vpn": r[6]}
                     for r in self.apps_store],
            "hosts": [r[0] for r in self.hosts_store],
        }

    def on_apply(self, btn):
        cfg = self.collect()
        btn.set_sensitive(False)
        self.status.set_text("Применяю…")

        def work():
            res = common.apply_cfg(cfg)
            GLib.idle_add(done, *res)

        def done(ok, msg):
            btn.set_sensitive(True)
            self.message(msg, "Перезапустите приложения, у которых меняли маршрут." if ok and cfg["apps"] else None,
                         Gtk.MessageType.INFO if ok else Gtk.MessageType.ERROR)
            if ok:
                self.cfg = cfg
            self.update_status()

        threading.Thread(target=work, daemon=True).start()

    def on_check(self, btn):
        btn.set_sensitive(False)
        btn.set_label("Проверяю…")

        def work():
            GLib.idle_add(done, common.check_ip())

        def done(res):
            btn.set_sensitive(True)
            btn.set_label("Проверить")
            if not res:
                self.error("Проверка не удалась")
                return
            lines = []
            for r in res:
                if r.get("error"):
                    lines.append(f"{r['route']}:  {r['error']}")
                else:
                    place = ", ".join(x for x in (r.get("country"), r.get("city")) if x)
                    lines.append(f"{r['route']}:  {r.get('ip')}  {place}  {r.get('org') or ''}".rstrip())
            same = len({r.get("ip") for r in res[:2]}) == 1 and not res[0].get("error")
            self.message("Внешний IP по маршрутам", "\n".join(lines) + (
                "\n\n«Напрямую» и «Через VPN» дают один IP — туннель Happ не работает или обход не настроен."
                if same else ""))

        threading.Thread(target=work, daemon=True).start()

    # --- профили, импорт/экспорт ---
    def fill_profiles(self):
        self.profile.remove_all()
        for name in common.list_profiles():
            self.profile.append(name, name)

    def on_profile_load(self, *_):
        name = self.profile.get_active_id()
        if not name:
            return
        try:
            self.set_cfg(helper.validate(common.load_profile(name)))
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.error(f"Профиль не загружен: {e}")
            return
        self.status.set_text(f"Загружен профиль «{name}». Нажмите «Применить».")

    def on_profile_save(self, *_):
        dlg = Gtk.Dialog(title="Сохранить профиль", transient_for=self, modal=True)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Сохранить", Gtk.ResponseType.OK)
        entry = Gtk.Entry(placeholder_text="Например: Дом", activates_default=True,
                          text=self.profile.get_active_id() or "")
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.get_content_area().pack_start(entry, True, True, 6)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            name = entry.get_text().strip()
            try:
                common.save_profile(name, self.collect())
                self.fill_profiles()
                self.profile.set_active_id(name)
            except (OSError, ValueError) as e:
                self.error(str(e))
        dlg.destroy()

    def on_profile_delete(self, *_):
        name = self.profile.get_active_id()
        if name:
            try:
                common.delete_profile(name)
            except (OSError, ValueError) as e:
                self.error(str(e))
            self.fill_profiles()

    def on_export(self, *_):
        dlg = Gtk.FileChooserDialog(title="Экспорт настроек", transient_for=self,
                                    action=Gtk.FileChooserAction.SAVE, do_overwrite_confirmation=True)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Сохранить", Gtk.ResponseType.OK)
        dlg.set_current_name("happsplit.json")
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                with open(dlg.get_filename(), "w") as f:
                    json.dump(self.collect(), f, ensure_ascii=False, indent=2)
            except OSError as e:
                self.error(str(e))
        dlg.destroy()

    def on_import(self, *_):
        dlg = Gtk.FileChooserDialog(title="Импорт настроек", transient_for=self,
                                    action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Отмена", Gtk.ResponseType.CANCEL, "Открыть", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                with open(dlg.get_filename()) as f:
                    self.set_cfg(helper.validate(json.load(f)))
                self.status.set_text("Настройки импортированы. Нажмите «Применить».")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                self.error(f"Файл не подходит: {e}")
        dlg.destroy()

    # --- статус ---
    def update_status(self):
        """Опрос статуса в фоновом потоке, чтобы окно не подвисало."""
        if getattr(self, "_status_busy", False):
            return True
        self._status_busy = True

        def work():
            s = common.get_status()
            if not s:
                text = "Статус недоступен"
            else:
                parts = [f"Туннель Happ: {'есть' if s['tun_up'] else 'НЕТ'}",
                         f"Правила: {'работают' if s['rules_active'] else 'не активны'}",
                         f"Wi-Fi/сеть: {s['wan'] or 'не найдена'}"]
                if s.get("ks_blocked"):
                    parts.append(f"Kill switch заблокировал: {s['ks_blocked']}")
                if s.get("dyn_hosts"):
                    parts.append(f"IP из DNS напрямую: {s['dyn_hosts']}")
                if not s.get("daemon"):
                    parts.append("служба happsplitd не запущена")
                text = "   •   ".join(parts)
                if s.get("broken_wrappers"):
                    text += ("\nОбёртка слетела (приложение обновилось): " + ", ".join(s["broken_wrappers"])
                             + " — исправится само за 2 минуты или нажмите «Применить».")
            GLib.idle_add(show, text)

        def show(text):
            self.status.set_text(text)
            if self.nb.get_current_page() == 2:
                self.fill_procs()
            self._status_busy = False

        threading.Thread(target=work, daemon=True).start()
        return True


def main():
    w = Win()
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    w.nb.connect("switch-page", lambda nb, page, n: n == 2 and w.fill_procs())
    Gtk.main()


if __name__ == "__main__":
    main()
