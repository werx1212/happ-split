"""Главное окно Happ Split (общее для Linux и Windows)."""
import copy
import json
import os
import threading

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QScrollArea,
                               QTabWidget, QVBoxLayout, QWidget, QInputDialog)

from . import theme
from . import widgets as W
from .backend import Prefs

ROUTE_ITEMS = [("default", "Как в режиме"), ("vpn", "Через VPN"), ("direct", "Напрямую")]
MODE_TEXT = {
    "vpn": "Все программы идут через VPN. Ниже можно выбрать исключения, которым нужно напрямую.",
    "direct": "Все программы идут напрямую, мимо VPN. Ниже выберите те, которым нужен VPN.",
}


class Bridge(QObject):
    """Передаёт результат из фонового потока в окно."""
    sig = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.sig.connect(self.handle)

    @Slot(object, object)
    def handle(self, cb, result):
        cb(result)


BRIDGE = None


def run_async(fn, cb):
    def work():
        try:
            res = fn()
        except Exception as e:  # noqa: BLE001
            res = e
        BRIDGE.sig.emit(cb, res)
    threading.Thread(target=work, daemon=True).start()


def effective(app, mode):
    return mode if app["route"] == "default" else app["route"]


def explain(app, mode):
    if app.get("require_vpn"):
        return ("Откроется только при включённом VPN. Если VPN упадёт, интернет у программы пропадёт, "
                "и Happ Split спросит, закрыть ли её.")
    eff = effective(app, mode)
    if eff == "direct":
        return "Идёт напрямую, мимо VPN."
    if app.get("killswitch"):
        return "Идёт через VPN. Если VPN упадёт, интернет у программы пропадёт (не уйдёт мимо VPN)."
    return "Идёт через VPN. Если VPN упадёт, программа продолжит работать напрямую."


# ---------- карточка приложения ----------

class AppRow(QFrame):
    def __init__(self, win, app):
        super().__init__()
        self.win, self.app = win, app
        self.setProperty("card", "true")
        be = win.backend
        icon = be.app_icon(app["path"]) or W.avatar(app.get("name") or "?")

        ico = QLabel()
        ico.setPixmap(icon.pixmap(36, 36))
        ico.setFixedSize(40, 40)
        name = W.label(app.get("name") or os.path.basename(app["path"]), "h2")
        where = W.label(be.describe_key(app["path"]), "faint")
        where.setToolTip(app["path"])
        self.note = W.label("", "muted", wrap=True)

        self.route = QComboBox()
        for key, text in ROUTE_ITEMS:
            self.route.addItem(text, key)
        if not be.can_direct_apps:
            item = self.route.model().item(2)
            item.setEnabled(False)
            item.setToolTip("Нужна версия с драйвером (HappSplit-Full.exe)")
        self.route.setToolTip("Как эта программа выходит в интернет")
        self.ks = W.Labeled("Kill switch", "Если VPN упадёт, у программы пропадёт интернет, "
                                           "а не пойдёт мимо VPN")
        self.need = W.Labeled("Только с VPN", "Не запускать программу, пока VPN не включён")
        remove = W.button("✕", "icon", "Убрать из списка")
        remove.setFixedSize(28, 28)
        remove.clicked.connect(lambda: win.remove_app(self.app))

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(ico)
        top.addWidget(W.vbox(name, where, spacing=0), 1)
        top.addWidget(self.route)
        top.addWidget(remove, 0, Qt.AlignTop)
        opts = QHBoxLayout()
        opts.setSpacing(18)
        opts.addSpacing(50)
        opts.addWidget(self.ks)
        opts.addWidget(self.need)
        opts.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        lay.addLayout(top)
        lay.addLayout(opts)
        note_row = QHBoxLayout()
        note_row.addSpacing(50)
        note_row.addWidget(self.note, 1)
        lay.addLayout(note_row)

        self.refresh()
        self.route.currentIndexChanged.connect(self.on_route)
        self.ks.switch.toggled.connect(self.on_ks)
        self.need.switch.toggled.connect(self.on_need)

    def refresh(self):
        a = self.app
        for w in (self.route, self.ks.switch, self.need.switch):
            w.blockSignals(True)
        self.route.setCurrentIndex([k for k, _ in ROUTE_ITEMS].index(a["route"]))
        self.ks.switch.setChecked(bool(a.get("killswitch")))
        self.need.switch.setChecked(bool(a.get("require_vpn")))
        eff = effective(a, self.win.mode())
        self.ks.switch.setEnabled(eff == "vpn" and not a.get("require_vpn"))
        self.need.switch.setEnabled(a["route"] != "direct")
        self.route.setEnabled(not a.get("require_vpn"))
        for w in (self.route, self.ks.switch, self.need.switch):
            w.blockSignals(False)
        self.note.setText(explain(a, self.win.mode()))

    def on_route(self, _i):
        self.app["route"] = self.route.currentData()
        if self.app["route"] == "direct":
            self.app["killswitch"] = False
        self.win.changed()
        self.refresh()

    def on_ks(self, on):
        self.app["killswitch"] = on
        self.win.changed()
        self.refresh()

    def on_need(self, on):
        self.app["require_vpn"] = on
        if on:
            self.app["route"], self.app["killswitch"] = "vpn", True
        self.win.changed()
        self.refresh()


# ---------- главное окно ----------

class MainWindow(QWidget):
    def __init__(self, backend):
        super().__init__()
        global BRIDGE
        BRIDGE = BRIDGE or Bridge()
        self.backend = backend
        self.prefs = Prefs()
        self.setObjectName("root")
        self.setWindowTitle("Happ Split")
        self.setWindowIcon(QIcon.fromTheme("network-vpn", W.avatar("H")))
        self.resize(760, 780)
        self.setMinimumWidth(620)
        self.apply_theme()

        self.cfg = self.load()
        self.saved = copy.deepcopy(self.cfg)
        self.status_data = None
        self.ip_result = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)
        root.addWidget(self.header())
        root.addWidget(self.status_card())
        self.banner = W.card("banner")
        self.banner_text = W.label("", wrap=True)
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.addWidget(self.banner_text)
        self.banner.hide()
        root.addWidget(self.banner)
        root.addWidget(self.mode_card())
        self.tabs = QTabWidget()
        self.tabs.addTab(self.apps_page(), "")
        self.tabs.addTab(self.hosts_page(), "")
        if backend.can_processes:
            self.tabs.addTab(self.procs_page(), "Запущенные")
            self.tabs.currentChanged.connect(lambda i: i == 2 and self.fill_procs())
        root.addWidget(self.tabs, 1)
        root.addWidget(self.footer())

        self.fill_all()
        self.poll()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        if not self.prefs.get("onboarded"):
            QTimer.singleShot(300, self.show_onboarding)

    # --- оформление ---
    def apply_theme(self):
        W.COLORS.clear()
        W.COLORS.update(theme.apply(QApplication.instance(), self.prefs.get("theme", "system")))
        for w in self.findChildren(QWidget):
            w.update()

    def load(self):
        try:
            return self.backend.validate(self.backend.load_cfg())
        except Exception:  # noqa: BLE001
            return self.backend.validate({})

    # --- шапка ---
    def header(self):
        title = W.label("Happ Split", "title")
        sub = W.label("Раздельное туннелирование для Happ", "muted")
        help_b = W.button("?", "icon", "Как пользоваться")
        help_b.setFixedSize(32, 32)
        help_b.clicked.connect(self.show_onboarding)
        set_b = W.button("⚙", "icon", "Настройки")
        set_b.setFixedSize(32, 32)
        set_b.clicked.connect(self.show_settings)
        return W.hbox(W.vbox(title, sub, spacing=0), None, help_b, set_b)

    def status_card(self):
        self.st_card = W.card("status-off")
        self.st_dot = W.Dot()
        self.st_title = W.label("Проверяю…", "title")
        self.st_sub = W.label("", "muted", wrap=True)
        self.st_ip = W.label("", "muted", wrap=True)
        self.st_ip.setTextFormat(Qt.RichText)
        self.enabled = W.Switch()
        self.enabled.setToolTip("Выключите, чтобы Happ Split перестал вмешиваться в сеть")
        self.enabled.toggled.connect(self.on_enabled)
        self.check_b = W.button("Проверить IP", None, "Показать внешний IP через VPN и напрямую")
        self.check_b.clicked.connect(self.on_check)
        right = W.vbox(W.hbox(W.label("Happ Split", "muted"), self.enabled, spacing=6), self.check_b,
                       spacing=8)
        lay = QHBoxLayout(self.st_card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        lay.addWidget(self.st_dot, 0, Qt.AlignTop)
        lay.addWidget(W.vbox(self.st_title, self.st_sub, self.st_ip, spacing=2), 1)
        lay.addWidget(right, 0, Qt.AlignTop)
        return self.st_card

    def mode_card(self):
        c = W.card()
        self.mode_seg = W.Segmented([("vpn", "Всё через VPN", "Исключения — ниже"),
                                     ("direct", "Всё напрямую", "Через VPN — только выбранные")])
        self.mode_seg.changed.connect(self.on_mode)
        if not self.backend.can_direct_apps:
            self.mode_seg.set_enabled_key("direct", False, "Нужна версия с драйвером (HappSplit-Full.exe)")
        self.mode_text = W.label("", "muted", wrap=True)
        lay = QVBoxLayout(c)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)
        lay.addWidget(W.hbox(W.label("Остальные программы", "h2"), None, self.mode_seg))
        lay.addWidget(self.mode_text)
        return c

    # --- приложения ---
    def apps_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        add = W.button("+  Добавить программу", "primary")
        menu = QMenu(add)
        menu.addAction("Из установленных…", self.add_from_menu)
        menu.addAction("Выбрать файл…", self.add_file)
        add.setMenu(menu)
        lay.addWidget(W.hbox(W.label("Программы с особыми правилами", "muted"), None, add))
        self.apps_box = QVBoxLayout()
        self.apps_box.setSpacing(8)
        self.apps_box.setContentsMargins(0, 0, 4, 0)
        inner = QWidget()
        inner.setLayout(self.apps_box)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(inner)
        sc.setFrameShape(QFrame.NoFrame)
        lay.addWidget(sc, 1)
        self.apps_empty = W.card()
        el = QVBoxLayout(self.apps_empty)
        el.setContentsMargins(20, 22, 20, 22)
        el.addWidget(W.label("Пока ни одной программы", "h2"), 0, Qt.AlignHCenter)
        el.addWidget(W.label("Нажмите «Добавить программу» и выберите, как ей выходить в интернет: через VPN "
                             "или напрямую. Программы, которых нет в списке, идут по режиму выше.",
                             "muted", wrap=True))
        return page

    def fill_apps(self):
        while self.apps_box.count():
            it = self.apps_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        self.rows = []
        if not self.cfg["apps"]:
            self.apps_box.addWidget(self.apps_empty)
            self.apps_empty.show()
        for a in self.cfg["apps"]:
            r = AppRow(self, a)
            self.rows.append(r)
            self.apps_box.addWidget(r)
        self.apps_box.addStretch(1)
        self.tabs.setTabText(0, f"Программы ({len(self.cfg['apps'])})")

    def add_app(self, name, key):
        if any(a["path"] == key for a in self.cfg["apps"]):
            return
        route = "vpn" if self.mode() == "direct" else ("direct" if self.backend.can_direct_apps else "vpn")
        self.cfg["apps"].append({"name": name, "path": key, "route": route, "killswitch": False,
                                 "require_vpn": False})
        self.fill_apps()
        self.changed()

    def remove_app(self, app):
        self.cfg["apps"] = [a for a in self.cfg["apps"] if a is not app]
        self.fill_apps()
        self.changed()

    def add_from_menu(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Добавить программу")
        dlg.resize(460, 560)
        search = QLineEdit()
        search.setPlaceholderText("Поиск…")
        lst = QListWidget()
        lst.setIconSize(QSize(24, 24))
        lst.setSelectionMode(QListWidget.ExtendedSelection)
        for name, key, icon, shown in self.backend.menu_apps():
            it = QListWidgetItem(icon or W.avatar(name), name)
            it.setData(Qt.UserRole, key)
            it.setToolTip(shown)
            lst.addItem(it)
        search.textChanged.connect(lambda t: [lst.item(i).setHidden(t.lower() not in lst.item(i).text().lower())
                                              for i in range(lst.count())])
        ok = W.button("Добавить", "primary")
        cancel = W.button("Отмена")
        ok.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        lst.itemDoubleClicked.connect(lambda *_: dlg.accept())
        lay = QVBoxLayout(dlg)
        lay.addWidget(search)
        lay.addWidget(lst, 1)
        lay.addWidget(W.hbox(None, cancel, ok))
        if dlg.exec():
            for it in lst.selectedItems():
                self.add_app(it.text(), it.data(Qt.UserRole))

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите программу", "", self.backend.exe_filter)
        if not path:
            return
        try:
            key = self.backend.file_to_key(path)
        except ValueError as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        self.add_app(os.path.splitext(os.path.basename(path))[0], key)

    # --- сайты и IP ---
    def hosts_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(W.label("Адреса, к которым любая программа ходит напрямую, мимо VPN. Например, ваш "
                              "SSH-сервер или сайт, который не открывается через VPN. "
                              "*.example.com — сайт вместе со всеми поддоменами.", "muted", wrap=True))
        self.host_in = QLineEdit()
        self.host_in.setPlaceholderText("example.com, *.example.com, 1.2.3.4 или 1.2.3.0/24")
        self.host_in.returnPressed.connect(self.add_host)
        add = W.button("Добавить", "primary")
        add.clicked.connect(self.add_host)
        row = QHBoxLayout()
        row.addWidget(self.host_in, 1)
        row.addWidget(add)
        lay.addLayout(row)
        self.hosts_list = QListWidget()
        lay.addWidget(self.hosts_list, 1)
        rm = W.button("Убрать выбранное")
        rm.clicked.connect(self.remove_host)
        lay.addWidget(W.hbox(None, rm))
        return page

    def fill_hosts(self):
        self.hosts_list.clear()
        for h in self.cfg["hosts"]:
            self.hosts_list.addItem(h)
        self.tabs.setTabText(1, f"Сайты и IP напрямую ({len(self.cfg['hosts'])})")

    def add_host(self):
        v = self.host_in.text().strip()
        if not v:
            return
        try:
            v = self.backend.clean_host(v)
        except ValueError as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        if v not in self.cfg["hosts"]:
            self.cfg["hosts"].append(v)
            self.fill_hosts()
            self.changed()
        self.host_in.clear()

    def remove_host(self):
        for it in self.hosts_list.selectedItems():
            self.cfg["hosts"].remove(it.text())
        self.fill_hosts()
        self.changed()

    # --- процессы ---
    def procs_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.addWidget(W.label("Запущенные программы с особым маршрутом. Если нужной здесь нет, она открыта "
                              "до настройки: закройте её полностью и откройте снова.", "muted", wrap=True))
        self.procs = QListWidget()
        lay.addWidget(self.procs, 1)
        return page

    def fill_procs(self):
        self.procs.clear()
        for pid, name, route in self.backend.processes():
            self.procs.addItem(f"{name}   ·   {route}   ·   PID {pid}")

    # --- низ ---
    def footer(self):
        self.dirty_lbl = W.label("", "muted")
        self.apply_b = W.button("Применить", "primary")
        self.apply_b.clicked.connect(self.on_apply)
        self.revert_b = W.button("Отменить изменения", "flat")
        self.revert_b.clicked.connect(self.on_revert)
        return W.hbox(self.dirty_lbl, None, self.revert_b, self.apply_b)

    # --- состояние ---
    def mode(self):
        return self.cfg.get("mode", "vpn")

    def fill_all(self):
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.cfg.get("enabled", True))
        self.enabled.blockSignals(False)
        self.mode_seg.set(self.mode())
        self.mode_text.setText(MODE_TEXT[self.mode()])
        self.fill_apps()
        self.fill_hosts()
        self.changed(mark=False)

    def is_dirty(self):
        return json.dumps(self.cfg, sort_keys=True) != json.dumps(self.saved, sort_keys=True)

    def changed(self, mark=True):
        dirty = self.is_dirty()
        self.apply_b.setEnabled(dirty)
        self.revert_b.setVisible(dirty)
        self.dirty_lbl.setText("Есть изменения — нажмите «Применить»" if dirty else "Все изменения применены")
        self.update_banner()

    def on_enabled(self, on):
        self.cfg["enabled"] = on
        self.changed()

    def on_mode(self, key):
        self.cfg["mode"] = key
        self.mode_text.setText(MODE_TEXT[key])
        for r in getattr(self, "rows", []):
            r.refresh()
        self.changed()

    def on_revert(self):
        self.cfg = copy.deepcopy(self.saved)
        self.fill_all()

    def on_apply(self):
        try:
            cfg = self.backend.validate(self.cfg)
        except (ValueError, KeyError, TypeError) as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        if self.backend.can_driver and self.backend.needs_driver(cfg) and not cfg.get("driver"):
            cfg["driver"] = True
            self.cfg["driver"] = True
        self.apply_b.setEnabled(False)
        self.apply_b.setText("Применяю…")

        def done(res):
            self.apply_b.setText("Применить")
            if isinstance(res, Exception):
                ok, msg = False, str(res)
            else:
                ok, msg = res
            if ok:
                self.saved = copy.deepcopy(self.cfg)
                restart = any(a.get("route") for a in cfg["apps"])
                QMessageBox.information(self, "Готово", msg + ("\n\nПрограммы, у которых вы меняли настройки, "
                                                               "закройте полностью и откройте снова."
                                                               if restart else ""))
            else:
                QMessageBox.warning(self, "Не удалось применить", msg)
            self.changed()
            self.poll()

        run_async(lambda: self.backend.apply(cfg), done)

    def on_check(self):
        self.check_b.setEnabled(False)
        self.check_b.setText("Проверяю…")

        def done(res):
            self.check_b.setEnabled(True)
            self.check_b.setText("Проверить IP")
            if isinstance(res, Exception) or not res:
                self.st_ip.setText("Проверка не удалась")
                return
            parts = []
            for r in res:
                if r.get("error"):
                    parts.append(f"{r['route']}: <i>{r['error']}</i>")
                else:
                    parts.append(f"{r['route']}: <b>{r.get('country') or ''}</b> {r.get('ip')}")
            text = "<br>".join(parts)
            ips = [r.get("ip") for r in res if r.get("ip")]
            if len(ips) >= 2 and len(set(ips[:2])) == 1:
                text += (f"<br><span style='color:{W.COLORS['bad']}'>IP одинаковые: туннель Happ не работает "
                         "или обход не настроен</span>")
            self.st_ip.setText(text)

        run_async(self.backend.check_ip, done)

    def poll(self):
        def done(s):
            if isinstance(s, Exception):
                s = None
            self.status_data = s
            self.show_status()
        run_async(self.backend.status, done)

    def show_status(self):
        s = self.status_data
        if not s:
            kind, color, title, sub = "status-off", W.COLORS["faint"], "Состояние неизвестно", \
                "Не удалось получить состояние. Возможно, Happ Split ещё не установлен."
        elif not s.get("enabled", True):
            kind, color, title, sub = "status-off", W.COLORS["faint"], "Happ Split выключен", \
                "Все программы идут так, как настроен Happ, без исключений."
        elif not s.get("tun_up"):
            kind, color, title, sub = "status-bad", W.COLORS["bad"], "VPN выключен", \
                "Туннель Happ не найден. Программы с kill switch остались без интернета, остальные идут напрямую."
        else:
            kind, color, title = "status-ok", W.COLORS["ok"], "VPN работает"
            sub = ("Правила действуют" if s.get("rules_active", True) else "Правила не применены")
            if s.get("wan"):
                sub += f" · обход через {s['wan']}"
            if s.get("ks_blocked"):
                sub += f" · kill switch заблокировал попыток: {s['ks_blocked']}"
        self.st_card.setProperty("card", kind)
        W.restyle(self.st_card)
        self.st_dot.set_color(color)
        self.st_title.setText(title)
        self.st_sub.setText(sub)
        self.update_banner()

    def update_banner(self):
        warns = list((self.status_data or {}).get("warnings", []))
        if self.backend.can_driver is False and self.backend.needs_driver(self.cfg) and \
                self.backend.platform == "windows":
            warns.append("Маршрут «Напрямую» для программ работает только в версии с драйвером (HappSplit-Full.exe).")
        self.banner_text.setText("\n".join(warns))
        self.banner.setVisible(bool(warns))

    # --- диалоги ---
    def show_onboarding(self):
        Onboarding(self).exec()
        self.prefs.set("onboarded", True)

    def show_settings(self):
        Settings(self).exec()


# ---------- первое знакомство ----------

STEPS = [
    ("Что делает Happ Split",
     "Happ включает VPN для всего компьютера. Happ Split решает, какие программы и сайты идут через VPN, "
     "а какие — напрямую, через обычный интернет."),
    ("1. Выберите режим",
     "«Всё через VPN» — всё идёт через VPN, а вы добавляете исключения, которым нужно напрямую "
     "(например, банк или игра).\n\n«Всё напрямую» — наоборот: через VPN идут только выбранные программы."),
    ("2. Добавьте программы",
     "Нажмите «Добавить программу» и выберите маршрут:\n• Через VPN или Напрямую;\n"
     "• Kill switch — если VPN упадёт, у программы пропадёт интернет, а не утечёт мимо VPN;\n"
     "• Только с VPN — программа вообще не откроется без включённого VPN."),
    ("3. Нажмите «Применить»",
     "После этого полностью закройте и снова откройте программы, у которых меняли настройки.\n\n"
     "Кнопка «Проверить IP» покажет, через какую страну программы выходят в интернет."),
]


class Onboarding(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Как пользоваться")
        self.setMinimumSize(480, 300)
        self.i = 0
        self.title = W.label("", "title")
        self.text = W.label("", wrap=True)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.dots = W.label("", "faint")
        self.back = W.button("Назад")
        self.next = W.button("Далее", "primary")
        self.back.clicked.connect(lambda: self.go(-1))
        self.next.clicked.connect(lambda: self.go(1))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        lay.addWidget(self.title)
        lay.addWidget(self.text, 1)
        lay.addWidget(W.hbox(self.dots, None, self.back, self.next))
        self.go(0)

    def go(self, d):
        if self.i + d >= len(STEPS):
            self.accept()
            return
        self.i = max(0, self.i + d)
        t, x = STEPS[self.i]
        self.title.setText(t)
        self.text.setText(x)
        self.dots.setText("  ".join("●" if k == self.i else "○" for k in range(len(STEPS))))
        self.back.setVisible(self.i > 0)
        self.next.setText("Понятно" if self.i == len(STEPS) - 1 else "Далее")


# ---------- настройки ----------

class Settings(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        be = win.backend
        self.setWindowTitle("Настройки")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(14)

        self.theme = QComboBox()
        for k, t in (("system", "Как в системе"), ("light", "Светлая"), ("dark", "Тёмная")):
            self.theme.addItem(t, k)
        self.theme.setCurrentIndex(["system", "light", "dark"].index(win.prefs.get("theme", "system")))
        self.theme.currentIndexChanged.connect(self.on_theme)
        lay.addWidget(self.row("Оформление", "Тема окна", self.theme))

        if be.can_dns_vpn:
            self.dns = W.Switch(win.cfg.get("dns_vpn", True))
            self.dns.toggled.connect(lambda on: self.set_cfg("dns_vpn", on))
            lay.addWidget(self.row("DNS через VPN", "Провайдер не видит, какие сайты вы открываете. Минус: "
                                   "локальные имена роутера (*.lan) могут не открываться.", self.dns))
        if be.can_driver:
            self.drv = W.Switch(win.cfg.get("driver", False))
            self.drv.toggled.connect(lambda on: self.set_cfg("driver", on))
            lay.addWidget(self.row("Драйвер WinDivert", "Нужен для маршрута «Напрямую» у программ и режима "
                                   "«Всё напрямую». Нагружает процессор при большом трафике.", self.drv))

        lay.addWidget(W.label("Профили", "h2"))
        lay.addWidget(W.label("Сохраните набор настроек, например «Дом» и «Работа», и переключайтесь между ними.",
                              "muted", wrap=True))
        self.prof = QComboBox()
        self.prof.setMinimumWidth(130)
        self.prof.setPlaceholderText("нет профилей")
        self.fill_profiles()
        load = W.button("Загрузить")
        save = W.button("Сохранить как…")
        delete = W.button("Удалить", "flat")
        load.clicked.connect(self.on_load)
        save.clicked.connect(self.on_save)
        delete.clicked.connect(self.on_delete)
        lay.addWidget(W.hbox(self.prof, load, save, delete, None))

        lay.addWidget(W.label("Файл настроек", "h2"))
        exp = W.button("Экспорт…")
        imp = W.button("Импорт…")
        exp.clicked.connect(self.on_export)
        imp.clicked.connect(self.on_import)
        lay.addWidget(W.hbox(exp, imp, None))
        close = W.button("Готово", "primary")
        close.clicked.connect(self.accept)
        lay.addStretch(1)
        lay.addWidget(W.hbox(None, close))

    def row(self, title, text, control):
        return W.hbox(W.vbox(W.label(title, "h2"), W.label(text, "muted", wrap=True), spacing=2), control,
                      spacing=16)

    def set_cfg(self, key, value):
        self.win.cfg[key] = value
        self.win.changed()

    def on_theme(self):
        self.win.prefs.set("theme", self.theme.currentData())
        self.win.apply_theme()
        self.win.show_status()

    def fill_profiles(self):
        self.prof.clear()
        for n in self.win.backend.list_profiles():
            self.prof.addItem(n)

    def on_load(self):
        name = self.prof.currentText()
        if not name:
            return
        try:
            self.win.cfg = self.win.backend.validate(self.win.backend.load_profile(name))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Happ Split", f"Профиль не загружен: {e}")
            return
        self.win.fill_all()

    def on_save(self):
        name, ok = QInputDialog.getText(self, "Сохранить профиль", "Название:", text=self.prof.currentText())
        if ok and name.strip():
            try:
                self.win.backend.save_profile(name.strip(), self.win.cfg)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Happ Split", str(e))
            self.fill_profiles()
            self.prof.setCurrentText(name.strip())

    def on_delete(self):
        name = self.prof.currentText()
        if name and QMessageBox.question(self, "Happ Split", f"Удалить профиль «{name}»?") == QMessageBox.Yes:
            try:
                self.win.backend.delete_profile(name)
            except OSError as e:
                QMessageBox.warning(self, "Happ Split", str(e))
            self.fill_profiles()

    def on_export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт настроек", "happsplit.json", "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.win.cfg, f, ensure_ascii=False, indent=2)

    def on_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Импорт настроек", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                self.win.cfg = self.win.backend.validate(json.load(f))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Happ Split", f"Файл не подходит: {e}")
            return
        self.win.fill_all()


def run(backend, argv=None):
    import sys
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Happ Split")
    app.setDesktopFileName("happsplit")
    w = MainWindow(backend)
    w.show()
    return app.exec()
