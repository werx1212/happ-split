"""Главное окно Happ Split (общее для Linux и Windows)."""
import copy
import json
import os
import threading

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QScrollArea, QSpinBox,
                               QRadioButton, QTabWidget, QVBoxLayout, QWidget, QCheckBox)

from . import autoprofile, i18n, logo, netcheck, presets, theme, transfer, update_ui
from . import widgets as W
from .backend import Prefs
from .i18n import t

try:
    from .version import VERSION
except ImportError:
    VERSION = "0.0.0"

ROUTE_KEYS = ["default", "vpn", "direct"]
ROUTE_TEXT = {"default": "Как в режиме", "vpn": "Через VPN", "direct": "Напрямую"}
MODE_TEXT = {
    "vpn": "Все программы идут через VPN. Ниже можно выбрать исключения, которым нужно напрямую.",
    "direct": "Все программы идут напрямую, мимо VPN. Ниже выберите те, которым нужен VPN.",
}
APPLY_DELAY_MS = 1200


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
    global BRIDGE
    BRIDGE = BRIDGE or Bridge()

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
        return t("Откроется только при включённом VPN. Если VPN упадёт, интернет у программы пропадёт, "
                 "и Happ Split спросит, закрыть ли её.")
    eff = effective(app, mode)
    if eff == "direct":
        return t("Идёт напрямую, мимо VPN.")
    if app.get("killswitch"):
        return t("Идёт через VPN. Если VPN упадёт, интернет у программы пропадёт (не уйдёт мимо VPN).")
    return t("Идёт через VPN. Если VPN упадёт, программа продолжит работать напрямую.")


def auto_switched(prev, cur):
    """Служба сама включила профиль после прошлого опроса? -> состояние автопрофиля или None."""
    a = (cur or {}).get("auto") or {}
    if prev is None or not a.get("switched") or not a.get("profile"):
        return None
    if ((prev.get("auto") or {}).get("time")) == a.get("time"):
        return None
    return a


def auto_note(a):
    return t("Сеть «{net}»: включён профиль «{name}»", net=a.get("label") or "?", name=a.get("profile"))


# ---------- карточка программы ----------

class AppRow(QFrame):
    def __init__(self, win, app, animate=False):
        super().__init__()
        self.win, self.app = win, app
        self.setProperty("card", "true")
        be = win.backend
        compact = win.prefs.get("compact", False)
        icon = be.app_icon(app["path"]) or W.avatar(app.get("name") or "?")
        isz = 24 if compact else 36

        ico = QLabel()
        ico.setPixmap(icon.pixmap(isz, isz))
        ico.setFixedSize(isz + 4, isz + 4)
        name = W.label(app.get("name") or os.path.basename(app["path"]), "h2")
        where = W.label(be.describe_key(app["path"]), "faint")
        where.setToolTip(app["path"])
        self.activity = W.label("", "faint")
        self.note = W.label("", "muted", wrap=True)
        self.hint = W.label("", "pill-warn", wrap=True)
        self.hint_btn = W.button(t("Сделать так"), "flat")
        self.hint_btn.clicked.connect(self.apply_hint)

        self.route = QComboBox()
        for key in ROUTE_KEYS:
            self.route.addItem(t(ROUTE_TEXT[key]), key)
        if not be.can_direct_apps:
            item = self.route.model().item(2)
            item.setEnabled(False)
            item.setToolTip(t("Нужна версия с драйвером (HappSplit-Full.exe)"))
        self.route.setToolTip(t("Как эта программа выходит в интернет"))
        self.ks = W.Labeled(t("Kill switch"), t("Если VPN упадёт, у программы пропадёт интернет, а не пойдёт мимо VPN"))
        self.need = W.Labeled(t("Только с VPN"), t("Не запускать программу, пока VPN не включён"))
        remove = W.button("✕", "icon", t("Убрать из списка"))
        remove.setFixedSize(28, 28)
        remove.clicked.connect(lambda: win.remove_app(self.app))

        lay = QVBoxLayout(self)
        lay.setSpacing(4 if compact else 6)
        if compact:
            lay.setContentsMargins(10, 6, 10, 6)
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(ico)
            row.addWidget(W.vbox(name, self.activity, spacing=0), 1)
            row.addWidget(self.ks)
            row.addWidget(self.need)
            row.addWidget(self.route)
            row.addWidget(remove)
            lay.addLayout(row)
            self.note.hide()
            where.hide()
        else:
            lay.setContentsMargins(12, 10, 12, 10)
            top = QHBoxLayout()
            top.setSpacing(10)
            top.addWidget(ico)
            top.addWidget(W.vbox(name, where, self.activity, spacing=0), 1)
            top.addWidget(self.route, 0, Qt.AlignTop)
            top.addWidget(remove, 0, Qt.AlignTop)
            opts = QHBoxLayout()
            opts.setSpacing(18)
            opts.addSpacing(50)
            opts.addWidget(self.ks)
            opts.addWidget(self.need)
            opts.addStretch(1)
            lay.addLayout(top)
            lay.addLayout(opts)
            for w in (self.note,):
                r = QHBoxLayout()
                r.addSpacing(50)
                r.addWidget(w, 1)
                lay.addLayout(r)
        hint_row = QHBoxLayout()
        hint_row.addSpacing(0 if compact else 50)
        hint_row.addWidget(self.hint, 1)
        hint_row.addWidget(self.hint_btn)
        lay.addLayout(hint_row)

        self.refresh()
        self.route.currentIndexChanged.connect(self.on_route)
        self.ks.switch.toggled.connect(self.on_ks)
        self.need.switch.toggled.connect(self.on_need)
        if animate:
            W.fade_in(self)

    def suggestion(self):
        h = presets.hint_for(self.app.get("name", ""), self.app["path"])
        if not h or self.app.get("hint_dismissed"):
            return None
        route, txt = h
        if route == "direct" and not self.win.backend.can_direct_apps:
            return None
        cur = effective(self.app, self.win.mode())
        if cur == route and (route == "direct" or self.app.get("killswitch")):
            return None
        return route, presets.text(txt, i18n.LANG)

    def refresh(self):
        a = self.app
        for w in (self.route, self.ks.switch, self.need.switch):
            w.blockSignals(True)
        self.route.setCurrentIndex(ROUTE_KEYS.index(a["route"]))
        self.ks.switch.setChecked(bool(a.get("killswitch")))
        self.need.switch.setChecked(bool(a.get("require_vpn")))
        eff = effective(a, self.win.mode())
        self.ks.switch.setEnabled(eff == "vpn" and not a.get("require_vpn"))
        self.need.switch.setEnabled(a["route"] != "direct")
        self.route.setEnabled(not a.get("require_vpn"))
        for w in (self.route, self.ks.switch, self.need.switch):
            w.blockSignals(False)
        self.note.setText(explain(a, self.win.mode()))
        sug = self.suggestion()
        self.hint.setVisible(bool(sug))
        self.hint_btn.setVisible(bool(sug))
        if sug:
            self.hint.setText("💡 " + sug[1])
        self.setToolTip(explain(a, self.win.mode()) if self.win.prefs.get("compact", False) else "")

    def set_activity(self, info):
        if not info:
            self.activity.setText("")
        elif info.get("running"):
            self.activity.setText("● " + t("запущена · соединений: {n}", n=info.get("conns", 0)))
        else:
            self.activity.setText(t("не запущена"))

    def apply_hint(self):
        sug = self.suggestion()
        if sug:
            route = sug[0]
            self.app["route"] = route
            if route == "vpn":
                self.app["killswitch"] = True
            if route == "direct":
                self.app["killswitch"] = False
                self.app["require_vpn"] = False
        self.win.changed()
        self.refresh()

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
        self.backend = backend
        self.prefs = Prefs()
        i18n.set_lang(self.prefs.get("lang", "system"))
        backend.remember_password = bool(self.prefs.get("remember_password", False))
        self.setObjectName("root")
        self.setWindowTitle("Happ Split")
        self.setWindowIcon(logo.icon())
        self.resize(780, 820)
        self.setMinimumWidth(640)
        self.setAcceptDrops(True)
        self.apply_theme()

        self.cfg = self.load()
        self.saved = copy.deepcopy(self.cfg)
        self.status_data = None
        self.prev_status = None
        self.applying = False
        self.pending = False
        self.last_error = None
        self.rows = []

        self.apply_timer = QTimer(self)
        self.apply_timer.setSingleShot(True)
        self.apply_timer.timeout.connect(self.do_apply)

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
        root.addWidget(self.update_card())
        root.addWidget(self.mode_card())
        self.tabs = QTabWidget()
        self.tabs.addTab(self.apps_page(), "")
        self.tabs.addTab(self.hosts_page(), "")
        self.tabs.addTab(self.traffic_page(), t("Трафик"))
        if backend.can_processes:
            self.tabs.addTab(self.procs_page(), t("Запущенные"))
        self.tabs.currentChanged.connect(self.on_tab)
        root.addWidget(self.tabs, 1)
        root.addWidget(self.footer())

        self.fill_all()
        self.poll()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        if not self.prefs.get("onboarded"):
            QTimer.singleShot(300, self.show_onboarding)
        QTimer.singleShot(1200, self.on_check)  # проверка IP сразу при открытии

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

    # --- шапка и состояние ---
    def header(self):
        mark = QLabel()
        mark.setPixmap(logo.pixmap(36))
        title = W.label("Happ Split", "title")
        sub = W.label(t("Раздельное туннелирование для Happ"), "muted")
        help_b = W.button("?", "icon", t("Как пользоваться"))
        help_b.setFixedSize(32, 32)
        help_b.clicked.connect(self.show_onboarding)
        set_b = W.button("⚙", "icon", t("Настройки"))
        set_b.setFixedSize(32, 32)
        set_b.clicked.connect(self.show_settings)
        return W.hbox(mark, W.vbox(title, sub, spacing=0), None, help_b, set_b, spacing=10)

    def status_card(self):
        self.st_card = W.card("status-off")
        self.st_dot = W.PulseDot()
        self.st_dot.set_pulsing(True)
        self.st_title = W.label(t("Проверяю…"), "title")
        self.st_sub = W.label("", "muted", wrap=True)
        self.st_ip = W.label("", "muted", wrap=True)
        self.st_ip.setTextFormat(Qt.RichText)
        self.enabled = W.Switch()
        self.enabled.setToolTip(t("Выключите, чтобы Happ Split перестал вмешиваться в сеть"))
        self.enabled.toggled.connect(self.on_enabled)
        self.check_b = W.button(t("Проверить IP"), None, t("Показать внешний IP через VPN и напрямую"))
        self.check_b.clicked.connect(self.on_check)
        self.leaks_b = W.button(t("Утечки"), None, t("Проверить, не уходят ли DNS и IPv6 мимо VPN"))
        self.leaks_b.clicked.connect(self.show_leaks)
        right = W.vbox(W.hbox(W.label("Happ Split", "muted"), self.enabled, spacing=6),
                       W.hbox(self.check_b, self.leaks_b, spacing=6), spacing=8)
        lay = QHBoxLayout(self.st_card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        lay.addWidget(self.st_dot, 0, Qt.AlignTop)
        lay.addWidget(W.vbox(self.st_title, self.st_sub, self.st_ip, spacing=2), 1)
        lay.addWidget(right, 0, Qt.AlignTop)
        return self.st_card

    def update_card(self):
        """Плашка «Доступна версия …» с кнопкой «Обновить»."""
        self.upd = update_ui.controller(self.backend)
        self.upd_card = W.card()
        self.upd_text = W.label("", wrap=True)
        self.upd_notes = W.button(t("Что нового"), "flat")
        self.upd_notes.clicked.connect(self.upd.open_page)
        self.upd_btn = W.button(t("Обновить"), "primary")
        self.upd_btn.clicked.connect(self.upd.install)
        lay = QHBoxLayout(self.upd_card)
        lay.setContentsMargins(14, 8, 10, 8)
        lay.addWidget(self.upd_text, 1)
        lay.addWidget(self.upd_notes)
        lay.addWidget(self.upd_btn)
        self.upd.changed.connect(self.show_update)
        self.show_update()
        return self.upd_card

    def show_update(self):
        u = self.upd
        busy = u.busy in ("download", "install")
        self.upd_card.setVisible(bool(u.release) or busy or (bool(u.error) and u.release is not None))
        self.upd_text.setText(u.summary())
        self.upd_btn.setEnabled(not busy)
        self.upd_btn.setText(t("Обновить") if (u.release or {}).get("asset") else t("Скачать"))

    def mode_card(self):
        c = W.card()
        self.mode_seg = W.Segmented([("vpn", t("Всё через VPN"), t("Исключения — ниже")),
                                     ("direct", t("Всё напрямую"), t("Через VPN — только выбранные"))])
        self.mode_seg.changed.connect(self.on_mode)
        if not self.backend.can_direct_apps:
            self.mode_seg.set_enabled_key("direct", False, t("Нужна версия с драйвером (HappSplit-Full.exe)"))
        self.mode_text = W.label("", "muted", wrap=True)
        lay = QVBoxLayout(c)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)
        lay.addWidget(W.hbox(W.label(t("Остальные программы"), "h2"), None, self.mode_seg))
        lay.addWidget(self.mode_text)
        return c

    # --- программы ---
    def apps_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        add = W.button(t("+  Добавить программу"), "primary")
        menu = QMenu(add)
        menu.addAction(t("Из установленных…"), self.add_from_menu)
        menu.addAction(t("Выбрать файл…"), self.add_file)
        menu.addSeparator()
        menu.addAction(t("Шаблоны…"), self.show_presets)
        add.setMenu(menu)
        presets_b = W.button(t("Шаблоны…"), None, t("Готовые наборы: банки напрямую, игры напрямую, мессенджеры через VPN"))
        presets_b.clicked.connect(self.show_presets)
        self.compact_b = W.button(t("Компактно"), None, t("Компактный список"))
        self.compact_b.setCheckable(True)
        self.compact_b.setChecked(bool(self.prefs.get("compact", False)))
        self.compact_b.toggled.connect(self.on_compact)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("Поиск программы…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_apps)
        lay.addWidget(W.hbox(W.label(t("Программы с особыми правилами"), "muted"), None, self.compact_b,
                             presets_b, add))
        lay.addWidget(self.search)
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
        el.addWidget(W.label(t("Пока ни одной программы"), "h2"), 0, Qt.AlignHCenter)
        el.addWidget(W.label(t("Нажмите «Добавить программу» или перетащите ярлык в окно и выберите, как ей выходить "
                               "в интернет: через VPN или напрямую. Программы, которых нет в списке, идут по режиму "
                               "выше. Быстрее всего начать с «Шаблонов»."), "muted", wrap=True))
        return page

    def fill_apps(self, animate_key=None):
        while self.apps_box.count():
            it = self.apps_box.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        self.rows = []
        if not self.cfg["apps"]:
            self.apps_box.addWidget(self.apps_empty)
            self.apps_empty.show()
        for a in self.cfg["apps"]:
            r = AppRow(self, a, animate=(a["path"] == animate_key))
            self.rows.append(r)
            self.apps_box.addWidget(r)
        self.apps_box.addStretch(1)
        self.tabs.setTabText(0, t("Программы ({n})", n=len(self.cfg["apps"])))
        self.search.setVisible(len(self.cfg["apps"]) > 5 or bool(self.search.text()))
        self.filter_apps(self.search.text())
        self.show_activity(getattr(self, "activity", None))

    def filter_apps(self, text):
        text = (text or "").lower()
        for r in self.rows:
            r.setVisible(not text or text in (r.app.get("name") or "").lower() or text in r.app["path"].lower())

    def on_compact(self, on):
        self.prefs.set("compact", on)
        self.fill_apps()

    def add_app(self, name, key, route=None, killswitch=None, refill=True):
        if any(a["path"] == key for a in self.cfg["apps"]):
            return False
        if route is None:
            route = "vpn" if self.mode() == "direct" else ("direct" if self.backend.can_direct_apps else "vpn")
        if route == "direct" and not self.backend.can_direct_apps:
            route = "vpn"
        self.cfg["apps"].append({"name": name, "path": key, "route": route,
                                 "killswitch": bool(killswitch) and route == "vpn", "require_vpn": False})
        if refill:
            self.fill_apps(animate_key=key)
            self.changed()
        return True

    def remove_app(self, app):
        self.cfg["apps"] = [a for a in self.cfg["apps"] if a is not app]
        self.fill_apps()
        self.changed()

    def add_from_menu(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(t("Добавить программу"))
        dlg.resize(460, 560)
        search = QLineEdit()
        search.setPlaceholderText(t("Поиск…"))
        lst = QListWidget()
        lst.setIconSize(QSize(24, 24))
        lst.setSelectionMode(QListWidget.ExtendedSelection)
        for name, key, icon, shown in self.backend.menu_apps():
            it = QListWidgetItem(icon or W.avatar(name), name)
            it.setData(Qt.UserRole, key)
            it.setToolTip(shown)
            lst.addItem(it)
        search.textChanged.connect(lambda s: [lst.item(i).setHidden(s.lower() not in lst.item(i).text().lower())
                                              for i in range(lst.count())])
        ok = W.button(t("Добавить"), "primary")
        cancel = W.button(t("Отмена"))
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
        path, _ = QFileDialog.getOpenFileName(self, t("Выберите программу"), "", self.backend.exe_filter)
        if path:
            self.add_path(path)

    def add_path(self, path):
        try:
            name, key = self.backend.drop_to_app(path)
        except ValueError as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        self.add_app(name, key)

    # перетаскивание ярлыков и программ
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.add_path(url.toLocalFile())
        self.tabs.setCurrentIndex(0)

    # --- шаблоны ---
    def show_presets(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(t("Шаблоны"))
        dlg.setMinimumWidth(560)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(W.label(t("Отметьте нужные наборы — программы и сайты добавятся в список. Потом их можно "
                                "поменять."), "muted", wrap=True))
        installed = self.backend.menu_apps()
        boxes = []
        for p in presets.PRESETS:
            found = presets.match_apps(p, installed)
            vpn_hosts = p.get("vpn_hosts", []) if self.backend.can_vpn_hosts else []
            if p["apps"] and not found and not p["hosts"]:
                details = t("подходящих программ не найдено")
            else:
                parts = []
                if p["hosts"]:
                    parts.append(t("сайтов: {n}", n=len(p["hosts"])))
                if vpn_hosts:
                    parts.append(t("сайтов через VPN: {n}", n=len(vpn_hosts)))
                if found:
                    parts.append(t("программ найдено: {names}", names=", ".join(sorted({f[0] for f in found}))))
                elif p["apps"]:
                    parts.append(t("подходящих программ не найдено"))
                details = " · ".join(parts)
            needs_direct = any(r["route"] == "direct" for r in p["apps"])
            cb = QCheckBox(presets.text(p["title"], i18n.LANG))
            cb.setStyleSheet("font-weight: 600;")
            usable = bool(p["hosts"]) or bool(vpn_hosts) or bool(found)
            if (needs_direct and not self.backend.can_direct_apps and not p["hosts"]) or \
                    (p.get("vpn_hosts") and not self.backend.can_vpn_hosts):
                usable = False
                details = t("Нужна версия с драйвером (HappSplit-Full.exe)")
            cb.setEnabled(usable)
            c = W.card()
            cl = QVBoxLayout(c)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.setSpacing(2)
            cl.addWidget(cb)
            cl.addWidget(W.label(presets.text(p["desc"], i18n.LANG), "muted", wrap=True))
            cl.addWidget(W.label(details, "faint", wrap=True))
            lay.addWidget(c)
            boxes.append((cb, p, found, vpn_hosts))
        ok = W.button(t("Добавить выбранное"), "primary")
        cancel = W.button(t("Отмена"))
        ok.clicked.connect(dlg.accept)
        cancel.clicked.connect(dlg.reject)
        lay.addWidget(W.hbox(None, cancel, ok))
        if not dlg.exec():
            return
        added_key = None
        for cb, p, found, vpn_hosts in boxes:
            if not cb.isChecked():
                continue
            for h in p["hosts"]:
                if h not in self.cfg["hosts"]:
                    self.cfg["hosts"].append(h)
            for h in vpn_hosts:
                if h not in self.cfg["hosts"] and h not in self.cfg.setdefault("vpn_hosts", []):
                    self.cfg["vpn_hosts"].append(h)
            for name, key, rule in found:
                if self.add_app(name, key, rule["route"], rule.get("killswitch"), refill=False):
                    added_key = key
        self.fill_apps(animate_key=added_key)
        self.fill_hosts()
        self.changed()

    # --- сайты и IP ---
    def hosts_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(W.label(t("Сайты и адреса с особым маршрутом — для любых программ, сильнее правил программ. "
                                "«Напрямую» — мимо VPN (банки, ваш SSH-сервер). «Через VPN» — через VPN, даже если "
                                "программа или режим идут напрямую: например, браузер напрямую, а нужные сайты через "
                                "VPN. *.example.com — сайт вместе со всеми поддоменами."), "muted", wrap=True))
        self.host_in = QLineEdit()
        self.host_in.setPlaceholderText(t("example.com, *.example.com, 1.2.3.4 или 1.2.3.0/24"))
        self.host_in.returnPressed.connect(self.add_host)
        self.host_route = QComboBox()
        self.host_route.addItem(t("Напрямую"), "hosts")
        self.host_route.addItem(t("Через VPN"), "vpn_hosts")
        if not self.backend.can_vpn_hosts:
            self.host_route.model().item(1).setEnabled(False)
            self.host_route.setItemData(1, t("Нужна версия с драйвером (HappSplit-Full.exe)"), Qt.ToolTipRole)
        add = W.button(t("Добавить"), "primary")
        add.clicked.connect(self.add_host)
        row = QHBoxLayout()
        row.addWidget(self.host_in, 1)
        row.addWidget(self.host_route)
        row.addWidget(add)
        lay.addLayout(row)
        self.hosts_list = QListWidget()
        self.hosts_list.setSelectionMode(QListWidget.ExtendedSelection)
        self.hosts_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.hosts_list.customContextMenuRequested.connect(self.host_menu)
        lay.addWidget(self.hosts_list, 1)
        self.host_switch = W.button(t("Поменять маршрут"), None, t("Напрямую ⇄ Через VPN для выбранных"))
        self.host_switch.clicked.connect(self.switch_hosts)
        self.host_switch.setVisible(self.backend.can_vpn_hosts)
        rm = W.button(t("Убрать выбранное"))
        rm.clicked.connect(self.remove_host)
        lay.addWidget(W.hbox(None, self.host_switch, rm))

        lay.addWidget(W.label(t("Проверить сайт"), "h2"))
        lay.addWidget(W.label(t("Открывается ли сайт с этого компьютера и каким маршрутом он пойдёт по вашим правилам."),
                              "muted", wrap=True))
        self.site_in = QLineEdit()
        self.site_in.setPlaceholderText(t("например, youtube.com"))
        self.site_in.returnPressed.connect(self.on_site_check)
        self.site_b = W.button(t("Проверить"))
        self.site_b.clicked.connect(self.on_site_check)
        row2 = QHBoxLayout()
        row2.addWidget(self.site_in, 1)
        row2.addWidget(self.site_b)
        lay.addLayout(row2)
        self.site_results = QListWidget()
        self.site_results.setWordWrap(True)
        self.site_results.setMaximumHeight(120)
        self.site_results.hide()
        lay.addWidget(self.site_results)
        return page

    HOST_LISTS = (("hosts", "напрямую"), ("vpn_hosts", "через VPN"))

    def fill_hosts(self):
        self.hosts_list.clear()
        for key, word in self.HOST_LISTS:
            for h in self.cfg.get(key, []):
                it = QListWidgetItem(f"{h}   ·   {t(word)}")
                it.setData(Qt.UserRole, (key, h))
                if key == "vpn_hosts":
                    it.setForeground(QColor(W.COLORS.get("accent", "#2f6fed")))
                self.hosts_list.addItem(it)
        n = len(self.cfg["hosts"]) + len(self.cfg.get("vpn_hosts", []))
        self.tabs.setTabText(1, t("Сайты и IP ({n})", n=n))

    def add_host(self):
        v = self.host_in.text().strip()
        if not v:
            return
        try:
            v = self.backend.clean_host(v)
        except ValueError as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        key = self.host_route.currentData() or "hosts"
        other = "vpn_hosts" if key == "hosts" else "hosts"
        lst = self.cfg.setdefault(key, [])
        if v in self.cfg.get(other, []):
            self.cfg[other].remove(v)  # был в другом списке — переносим
        if v not in lst:
            lst.append(v)
        self.fill_hosts()
        self.changed()
        self.host_in.clear()

    def selected_hosts(self):
        return [it.data(Qt.UserRole) for it in self.hosts_list.selectedItems()]

    def remove_host(self):
        for key, h in self.selected_hosts():
            if h in self.cfg.get(key, []):
                self.cfg[key].remove(h)
        self.fill_hosts()
        self.changed()

    def switch_hosts(self):
        for key, h in self.selected_hosts():
            other = "vpn_hosts" if key == "hosts" else "hosts"
            if h in self.cfg.get(key, []):
                self.cfg[key].remove(h)
                self.cfg.setdefault(other, []).append(h)
        self.fill_hosts()
        self.changed()

    def host_menu(self, pos):
        if not self.hosts_list.selectedItems():
            return
        m = QMenu(self)
        if self.backend.can_vpn_hosts:
            m.addAction(t("Поменять маршрут"), self.switch_hosts)
        m.addAction(t("Проверить сайт"), self.check_selected_hosts)
        m.addAction(t("Убрать"), self.remove_host)
        m.exec(self.hosts_list.viewport().mapToGlobal(pos))

    def check_selected_hosts(self):
        for _key, h in self.selected_hosts()[:5]:
            if "/" not in h:  # подсеть не проверить
                self.check_site(h.removeprefix("*."))

    def on_site_check(self):
        v = self.site_in.text().strip()
        if v:
            self.check_site(v)

    def check_site(self, value):
        """Открывается ли сайт и каким маршрутом пойдёт (как на Android)."""
        try:
            host = netcheck.clean_site(value)
        except ValueError:
            QMessageBox.warning(self, "Happ Split", t("Не похоже на адрес сайта: {v}", v=value))
            return
        cfg = copy.deepcopy(self.cfg)
        it = QListWidgetItem(t("{host}: проверяю…", host=host))
        self.site_results.insertItem(0, it)
        while self.site_results.count() > 10:
            self.site_results.takeItem(self.site_results.count() - 1)
        self.site_results.show()
        self.site_in.clear()

        def done(res):
            if isinstance(res, Exception):
                res = {"host": host, "ok": False, "error": str(res), "ips": [], "ms": None}
            route, why, rule = netcheck.site_route(cfg, host, res.get("ips") or [])
            text, tip = site_text(res, route, why, rule, self.backend.can_direct_apps)
            try:
                it.setText(text)
                it.setToolTip(tip)
                it.setForeground(QColor(W.COLORS.get("ok" if res.get("ok") else "bad", "#888")))
            except RuntimeError:  # окно закрыто
                pass
        run_async(lambda: netcheck.probe_site(host), done)

    # --- трафик и процессы ---
    def traffic_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.addWidget(W.label(t("Трафик за последний час"), "h2"))
        c = W.card()
        cl = QVBoxLayout(c)
        cl.setContentsMargins(8, 8, 8, 8)
        self.chart = W.TrafficChart((t("через VPN"), t("напрямую")))
        cl.addWidget(self.chart)
        lay.addWidget(c, 1)
        self.traffic_note = W.label(t("Данные копятся с момента запуска службы Happ Split и хранятся только "
                                      "за последний час."), "faint", wrap=True)
        lay.addWidget(self.traffic_note)
        return page

    def fill_traffic(self):
        def done(points):
            if isinstance(points, Exception):
                points = []
            self.chart.set_points(points)
            self.traffic_note.setText(t("Данные копятся с момента запуска службы Happ Split и хранятся только "
                                        "за последний час.") if points else
                                      t("Нет данных о трафике: служба Happ Split ещё не собрала их."))
        run_async(self.backend.traffic, done)

    def procs_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.addWidget(W.label(t("Запущенные программы с особым маршрутом. Если нужной здесь нет, она открыта до "
                                "настройки: закройте её полностью и откройте снова."), "muted", wrap=True))
        self.procs = QListWidget()
        lay.addWidget(self.procs, 1)
        return page

    def fill_procs(self):
        self.procs.clear()
        for pid, name, route in self.backend.processes():
            self.procs.addItem(f"{name}   ·   {route}   ·   PID {pid}")

    def on_tab(self, i):
        w = self.tabs.widget(i)
        if w is getattr(self, "procs", None) or (self.backend.can_processes and i == 3):
            self.fill_procs()
        elif i == 2:
            self.fill_traffic()

    # --- низ: применение ---
    def footer(self):
        self.foot_lbl = W.label("", "muted")
        self.retry_b = W.button(t("Повторить"), "flat")
        self.retry_b.clicked.connect(self.do_apply)
        self.revert_b = W.button(t("Вернуть как было"), "flat")
        self.revert_b.clicked.connect(self.on_revert)
        return W.hbox(self.foot_lbl, None, self.revert_b, self.retry_b)

    def mode(self):
        return self.cfg.get("mode", "vpn")

    def fill_all(self):
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.cfg.get("enabled", True))
        self.enabled.blockSignals(False)
        self.mode_seg.set(self.mode())
        self.mode_text.setText(t(MODE_TEXT[self.mode()]))
        self.fill_apps()
        self.fill_hosts()
        self.show_footer()

    def is_dirty(self):
        return json.dumps(self.cfg, sort_keys=True) != json.dumps(self.saved, sort_keys=True)

    def changed(self):
        """Любая правка: применяем сами через небольшую паузу (несколько правок подряд — одно применение)."""
        self.last_error = None
        if self.is_dirty():
            self.apply_timer.start(APPLY_DELAY_MS)
        else:
            self.apply_timer.stop()
        self.show_footer()
        self.update_banner()

    def show_footer(self, text=None):
        err = self.last_error is not None
        self.retry_b.setVisible(err)
        self.revert_b.setVisible(err)
        if text is None:
            if self.applying:
                text = t("Применяю…")
            elif err:
                text = t("Не применено: {msg}", msg=self.last_error)
            elif self.is_dirty():
                text = t("Изменения применятся через секунду…")
            else:
                text = t("Применено ✓")
        self.foot_lbl.setText(text)

    def do_apply(self):
        if self.applying:
            self.pending = True
            return
        try:
            cfg = self.backend.validate(self.cfg)
        except (ValueError, KeyError, TypeError) as e:
            self.last_error = str(e)
            self.show_footer()
            return
        if self.backend.can_driver and self.backend.needs_driver(cfg) and not cfg.get("driver"):
            cfg["driver"] = True
            self.cfg["driver"] = True
        routes_changed = [a["route"] for a in cfg["apps"]] != [a.get("route") for a in self.saved.get("apps", [])]
        self.applying = True
        self.show_footer()
        snapshot = copy.deepcopy(self.cfg)

        def done(res):
            self.applying = False
            ok, msg = (False, str(res)) if isinstance(res, Exception) else res
            if ok:
                self.saved = snapshot
                self.last_error = None
                self.show_footer(t("Применено ✓  Программы, у которых меняли маршрут, закройте и откройте снова.")
                                 if routes_changed and cfg["apps"] else None)
            else:
                self.last_error = (msg or "").splitlines()[-1] if msg else "?"
                self.show_footer()
            if self.pending or (ok and self.is_dirty()):
                self.pending = False
                self.apply_timer.start(300)
            self.poll()

        run_async(lambda: self.backend.apply(cfg), done)

    def on_enabled(self, on):
        self.cfg["enabled"] = on
        self.changed()

    def on_mode(self, key):
        self.cfg["mode"] = key
        self.mode_text.setText(t(MODE_TEXT[key]))
        for r in self.rows:
            r.refresh()
        self.changed()

    def on_revert(self):
        self.cfg = copy.deepcopy(self.saved)
        self.last_error = None
        self.apply_timer.stop()
        self.fill_all()

    # --- проверка IP и опрос ---
    def on_check(self):
        self.check_b.setEnabled(False)
        self.check_b.setText(t("Проверяю…"))

        def done(res):
            self.check_b.setEnabled(True)
            self.check_b.setText(t("Проверить IP"))
            if isinstance(res, Exception) or not res:
                self.st_ip.setText(t("Проверка не удалась"))
                return
            parts = []
            for r in res:
                if r.get("error"):
                    parts.append(f"{r['route']}: <i>{r['error']}</i>")
                else:
                    parts.append(f"{r['route']}: <b>{i18n.country(r.get('country'))}</b> "
                                 f"<span style='color:{W.COLORS['faint']}'>{r.get('ip')}</span>")
            text = "<br>".join(parts)
            ips = [r.get("ip") for r in res if r.get("ip")]
            if len(ips) >= 2 and len(set(ips[:2])) == 1:
                text += (f"<br><span style='color:{W.COLORS['bad']}'>"
                         f"{t('IP одинаковые: туннель Happ не работает или обход не настроен')}</span>")
            self.st_ip.setText(text)

        run_async(self.backend.check_ip, done)

    def poll(self):
        def done(s):
            self.status_data = None if isinstance(s, Exception) else s
            self.show_status()
        run_async(self.backend.status, done)

        def act(a):
            self.activity = None if isinstance(a, Exception) else a
            self.show_activity(self.activity)
        run_async(lambda: self.backend.activity(self.cfg), act)
        if self.tabs.currentIndex() == 2:
            self.fill_traffic()

    def show_activity(self, act):
        for r in self.rows:
            r.set_activity((act or {}).get(r.app["path"]) if act is not None else None)

    def adopt_auto(self, a):
        """Служба переключила профиль при смене сети: показать новые настройки."""
        old, new = self.saved, self.load()
        try:
            self.backend.after_auto_switch(old, new)
        except Exception:  # noqa: BLE001
            pass
        if not self.is_dirty() and not self.applying:
            self.cfg = new
            self.saved = copy.deepcopy(new)
            self.fill_all()
        self.show_footer(auto_note(a))

    def show_status(self):
        s = self.status_data
        a = auto_switched(self.prev_status, s)
        if s:
            self.prev_status = s
        if a:
            self.adopt_auto(a)
        self.st_dot.set_pulsing(False)
        if not s:
            kind, color, title, sub = "status-off", W.COLORS["faint"], t("Состояние неизвестно"), \
                t("Не удалось получить состояние. Возможно, Happ Split ещё не установлен.")
        elif bool(s.get("enabled", True)) != bool(self.cfg.get("enabled", True)) and \
                (self.applying or self.apply_timer.isActive()):
            # переключатель уже нажат, а применение ещё идёт — не пугаем «выключен»
            kind, color = "status-off", W.COLORS["faint"]
            title = t("Включаю…") if self.cfg.get("enabled", True) else t("Выключаю…")
            sub = t("Применяю…")
            self.st_dot.set_pulsing(True)
        elif not s.get("enabled", True):
            kind, color, title, sub = "status-off", W.COLORS["faint"], t("Happ Split выключен"), \
                t("Все программы идут так, как настроен Happ, без исключений.")
        elif not s.get("tun_up"):
            kind, color, title, sub = "status-bad", W.COLORS["bad"], t("VPN выключен"), \
                t("Туннель Happ не найден. Программы с kill switch остались без интернета, остальные идут напрямую.")
        else:
            kind, color, title = "status-ok", W.COLORS["ok"], t("VPN работает")
            sub = t("Правила действуют") if s.get("rules_active", True) else t("Правила не применены")
            if s.get("wan"):
                sub += " · " + t("обход через {wan}", wan=s["wan"])
            if s.get("ks_blocked"):
                sub += " · " + t("kill switch заблокировал попыток: {n}", n=s["ks_blocked"])
        self.st_card.setProperty("card", kind)
        W.restyle(self.st_card)
        self.st_dot.set_color(color)
        self.st_title.setText(title)
        self.st_sub.setText(sub)
        self.update_banner()

    def update_banner(self):
        warns = list((self.status_data or {}).get("warnings", []))
        self.banner_text.setText("\n".join(warns))
        self.banner.setVisible(bool(warns))

    # --- диалоги ---
    def show_onboarding(self):
        Onboarding(self).exec()
        self.prefs.set("onboarded", True)

    def show_settings(self):
        Settings(self).exec()

    def show_leaks(self):
        LeakDialog(self).exec()

    def closeEvent(self, e):
        if self.apply_timer.isActive():  # не потерять последние правки
            self.apply_timer.stop()
            self.do_apply()
        super().closeEvent(e)


def site_text(res, route, why, rule, can_direct=True):
    """Строка результата проверки сайта и подсказка к ней."""
    host = res["host"]
    if res.get("ok"):
        head = t("✓ {host}: открывается, {ms} мс", host=host, ms=res.get("ms") or 0)
    else:
        head = t("✕ {host}: не открывается ({why})", host=host, why=t(res.get("error") or "нет ответа"))
    way = t("через VPN") if route == "vpn" else t("напрямую")
    if why == "host":
        where = t("{way}, правило «{rule}» в «Сайты и IP»", way=way, rule=rule)
    elif why == "vpn_host":
        where = t("{way}, правило «{rule}» в «Сайты и IP»", way=way, rule=rule)
    else:
        where = t("{way} по режиму; программы со своим маршрутом — по нему", way=way)
    tip = t("Адреса: {ips}", ips=", ".join(res.get("ips") or []) or "—")
    if route == "vpn":
        tip += "\n" + t("Сам Happ по своим правилам может пустить сайт напрямую (например, сайты вашей страны).")
    return f"{head}\n{t('Маршрут')}: {where}", tip


LEVEL_ROLE = {netcheck.OK: "pill-ok", netcheck.WARN: "pill-warn", netcheck.LEAK: "pill-bad", netcheck.UNKNOWN: "pill"}
LEVEL_TEXT = {netcheck.OK: "Всё в порядке", netcheck.WARN: "Внимание", netcheck.LEAK: "Утечка",
              netcheck.UNKNOWN: "Неизвестно"}


def ip_verdict(ips):
    """Итог «Проверить IP» для окна утечек -> (уровень, текст)."""
    ok = [r for r in ips if r.get("ip")]
    if not ok:
        return netcheck.UNKNOWN, t("Внешний IP узнать не удалось.")
    parts = [f"{t(r['route'])}: {r['ip']} {i18n.country(r.get('country'))}".strip() for r in ok]
    vpn = [r for r in ok if netcheck.route_kind(r.get("route")) == "vpn"]
    direct = [r for r in ok if netcheck.route_kind(r.get("route")) == "direct"]
    if vpn and direct and vpn[0]["ip"] == direct[0]["ip"]:
        return netcheck.LEAK, t("IP одинаковые: туннель Happ не работает или обход не настроен") + "\n" + \
            "\n".join(parts)
    return netcheck.OK, "\n".join(parts)


class LeakDialog(QDialog):
    """Проверка утечек одной кнопкой: IP, DNS, IPv6."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.report = None
        self.setWindowTitle(t("Проверка утечек"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        lay.addWidget(W.label(t("Проверяет, не уходит ли что-то мимо VPN. Проверка идёт маршрутом остальных "
                                "программ (по режиму)."), "muted", wrap=True))
        self.rows = {}
        for key, title in (("ip", "Внешний IP"), ("dns", "DNS"), ("ipv6", "IPv6")):
            pill = W.label(t("Проверяю…"), "pill")
            text = W.label("", wrap=True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            c = W.card()
            cl = QVBoxLayout(c)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.addWidget(W.hbox(W.label(t(title), "h2"), None, pill))
            cl.addWidget(text)
            lay.addWidget(c)
            self.rows[key] = (pill, text)
        self.ext_b = W.button(t("Подробная проверка DNS…"), None,
                              t("Узнать, какие DNS-серверы на самом деле видят ваши запросы. Обращается к стороннему "
                                "сервису bash.ws (как dnsleaktest.com)."))
        self.ext_b.clicked.connect(self.on_external)
        self.ext_text = W.label("", wrap=True)
        self.ext_text.hide()
        lay.addWidget(self.ext_text)
        self.again = W.button(t("Проверить снова"))
        self.again.clicked.connect(self.start)
        close = W.button(t("Готово"), "primary")
        close.clicked.connect(self.accept)
        lay.addWidget(W.hbox(self.ext_b, None, self.again, close))
        self.start()

    def set_row(self, key, level, text):
        pill, lbl = self.rows[key]
        pill.setText(t(LEVEL_TEXT[level]))
        pill.setProperty("role", LEVEL_ROLE[level])
        W.restyle(pill)
        lbl.setText(text)
        lbl.setMinimumHeight(lbl.heightForWidth(max(lbl.width(), 440)))
        self.adjustSize()

    def start(self):
        self.again.setEnabled(False)
        self.ext_b.setEnabled(False)
        for key in self.rows:
            pill, lbl = self.rows[key]
            pill.setText(t("Проверяю…"))
            pill.setProperty("role", "pill")
            W.restyle(pill)
            lbl.setText("")
        be, cfg = self.win.backend, copy.deepcopy(self.win.cfg)
        run_async(lambda: netcheck.leak_report(be.check_ip, lambda: be.dns_paths(cfg)), self.show_report)

    def show_report(self, rep):
        try:
            self.again.setEnabled(True)
            self.ext_b.setEnabled(True)
        except RuntimeError:  # окно уже закрыто
            return
        if isinstance(rep, Exception):
            for key in self.rows:
                self.set_row(key, netcheck.UNKNOWN, t("Проверка не удалась: {e}", e=rep))
            return
        self.report = rep
        self.set_row("ip", *ip_verdict(rep["ip"]))
        for key in ("dns", "ipv6"):
            lvl, txt, kw = rep[key]
            if "country" in kw:
                kw = dict(kw, country=i18n.country(kw["country"]) or "?")
            self.set_row(key, lvl, t(txt, **kw) if kw else t(txt))

    def on_external(self):
        self.ext_b.setEnabled(False)
        self.ext_text.setText(t("Спрашиваю bash.ws…"))
        self.ext_text.show()
        ips = (self.report or {}).get("ip") or []
        mode = self.win.mode()

        def done(res):
            try:
                self.ext_b.setEnabled(True)
            except RuntimeError:
                return
            lvl, txt, kw = res if not isinstance(res, Exception) else (netcheck.UNKNOWN, str(res), {})
            self.ext_text.setText(f"bash.ws · {t(LEVEL_TEXT[lvl])}: " + (t(txt, **kw) if kw else t(txt)))
        run_async(lambda: netcheck.external_dns_report(ips, mode), done)


# ---------- первое знакомство ----------

STEPS = [
    ("Что делает Happ Split",
     "Happ включает VPN для всего компьютера. Happ Split решает, какие программы и сайты идут через VPN, а какие "
     "— напрямую, через обычный интернет."),
    ("1. Выберите режим",
     "«Всё через VPN» — всё идёт через VPN, а вы добавляете исключения, которым нужно напрямую (например, банк "
     "или игра).\n\n«Всё напрямую» — наоборот: через VPN идут только выбранные программы."),
    ("2. Добавьте программы",
     "Нажмите «Добавить программу» (или «Шаблоны») и выберите маршрут:\n• Через VPN или Напрямую;\n• Kill switch "
     "— если VPN упадёт, у программы пропадёт интернет, а не утечёт мимо VPN;\n• Только с VPN — программа вообще "
     "не откроется без включённого VPN."),
    ("3. Всё применяется само",
     "Изменения применяются сразу. Программы, у которых меняли настройки, закройте полностью и откройте снова."
     "\n\nКнопка «Проверить IP» покажет, через какую страну программы выходят в интернет."),
]


class Onboarding(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(t("Как пользоваться"))
        self.setMinimumSize(500, 320)
        self.i = 0
        pic = QLabel()
        pic.setPixmap(logo.pixmap(56))
        self.title = W.label("", "title")
        self.text = W.label("", wrap=True)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.dots = W.label("", "faint")
        self.back = W.button(t("Назад"))
        self.next = W.button(t("Далее"), "primary")
        self.back.clicked.connect(lambda: self.go(-1))
        self.next.clicked.connect(lambda: self.go(1))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        lay.addWidget(W.hbox(pic, self.title, None, spacing=12))
        lay.addWidget(self.text, 1)
        lay.addWidget(W.hbox(self.dots, None, self.back, self.next))
        self.go(0)

    def go(self, d):
        if self.i + d >= len(STEPS):
            self.accept()
            return
        self.i = max(0, self.i + d)
        title, text = STEPS[self.i]
        self.title.setText(t(title))
        self.text.setText(t(text))
        self.dots.setText("  ".join("●" if k == self.i else "○" for k in range(len(STEPS))))
        self.back.setVisible(self.i > 0)
        self.next.setText(t("Понятно") if self.i == len(STEPS) - 1 else t("Далее"))
        W.fade_in(self.text, 160)


# ---------- настройки ----------

class Settings(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        be = win.backend
        self.setWindowTitle(t("Настройки"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(14)

        self.theme = QComboBox()
        for k, text in (("system", "Как в системе"), ("light", "Светлая"), ("dark", "Тёмная")):
            self.theme.addItem(t(text), k)
        self.theme.setCurrentIndex(["system", "light", "dark"].index(win.prefs.get("theme", "system")))
        self.theme.currentIndexChanged.connect(self.on_theme)
        lay.addWidget(self.row(t("Оформление"), t("Тема окна"), self.theme))

        self.lang = QComboBox()
        for k, text in (("system", t("Как в системе")), ("ru", "Русский"), ("en", "English")):
            self.lang.addItem(text, k)
        self.lang.setCurrentIndex(["system", "ru", "en"].index(win.prefs.get("lang", "system")))
        self.lang.currentIndexChanged.connect(self.on_lang)
        lay.addWidget(self.row(t("Язык"), t("Язык интерфейса"), self.lang))

        if be.can_focus_route:
            self.focus_sw = W.Switch(bool(win.prefs.get("tray_focus", True)))
            self.focus_sw.toggled.connect(lambda on: self.set_pref("tray_focus", on))
            lay.addWidget(self.row(t("Значок показывает маршрут окна"),
                                   t("Точка на значке в трее зелёная, когда активное окно идёт через VPN, и серая, "
                                     "когда напрямую."), self.focus_sw))
        if be.can_remember_password:
            self.remember = W.Switch(bool(win.prefs.get("remember_password", False)))
            self.remember.toggled.connect(self.on_remember)
            lay.addWidget(self.row(t("Запоминать пароль"), t("Не спрашивать пароль снова в течение 5 минут после ввода."),
                                   self.remember))
        if be.can_dns_vpn:
            self.dns = W.Switch(win.cfg.get("dns_vpn", True))
            self.dns.toggled.connect(lambda on: self.set_cfg("dns_vpn", on))
            lay.addWidget(self.row(t("DNS через VPN"), t("Провайдер не видит, какие сайты вы открываете. Минус: "
                                                         "локальные имена роутера (*.lan) могут не открываться."),
                                   self.dns))
        if be.can_socks_port:
            self.socks = QSpinBox()
            self.socks.setRange(0, 65535)
            self.socks.setSpecialValueText(t("авто"))
            self.socks.setValue(int(win.cfg.get("socks_port", 0) or 0))
            self.socks.valueChanged.connect(lambda v: self.set_cfg("socks_port", v))
            lay.addWidget(self.row(t("Порт SOCKS Happ"), t("Куда отправлять трафик «через VPN». «авто» — Happ Split "
                                                           "сам найдёт порт, который слушает Happ."), self.socks))
        if be.can_driver:
            self.drv = W.Switch(win.cfg.get("driver", False))
            self.drv.toggled.connect(lambda on: self.set_cfg("driver", on))
            lay.addWidget(self.row(t("Драйвер WinDivert"), t("Нужен для маршрута «Напрямую» у программ и режима «Всё "
                                                             "напрямую». Нагружает процессор при большом трафике."),
                                   self.drv))

        if win.upd.enabled:
            self.upd_check = W.Switch(bool(win.prefs.get("check_updates", True)))
            self.upd_check.toggled.connect(lambda on: self.set_pref("check_updates", on))
            lay.addWidget(self.row(t("Проверять обновления"),
                                   t("Раз в 6 часов. Перед установкой проверяется подпись автора."), self.upd_check))
            self.upd_auto = W.Switch(bool(win.prefs.get("auto_update", False)))
            self.upd_auto.toggled.connect(lambda on: self.set_pref("auto_update", on))
            lay.addWidget(self.row(t("Ставить обновления сами"),
                                   t("Не ждать нажатия «Обновить».") + (" " + t("Пароль всё равно спросят.")
                                                                         if be.can_remember_password else ""), self.upd_auto))
            self.upd_state = W.label("", "muted", wrap=True)
            now = W.button(t("Проверить сейчас"))
            now.clicked.connect(lambda: win.upd.check(manual=True))
            lay.addWidget(W.hbox(W.label(t("Версия {v}", v=update_ui.current_version()), "h2"), self.upd_state,
                                 None, now))
            win.upd.changed.connect(self.show_update)
            self.show_update()

        lay.addWidget(W.label(t("Профили"), "h2"))
        lay.addWidget(W.label(t("Сохраните набор настроек, например «Дом» и «Работа», и переключайтесь между ними."),
                              "muted", wrap=True))
        self.prof = QComboBox()
        self.prof.setMinimumWidth(130)
        self.prof.setPlaceholderText(t("нет профилей"))
        self.fill_profiles()
        load = W.button(t("Загрузить"))
        save = W.button(t("Сохранить как…"))
        delete = W.button(t("Удалить"), "flat")
        load.clicked.connect(self.on_load)
        save.clicked.connect(self.on_save)
        delete.clicked.connect(self.on_delete)
        lay.addWidget(W.hbox(self.prof, load, save, delete, None))
        if be.can_auto_profiles:
            self.auto_section(lay)

        lay.addWidget(W.label(t("Файл настроек"), "h2"))
        lay.addWidget(W.label(t("Программы, сайты и профили одним файлом — чтобы перенести на другой компьютер, "
                                "в том числе с Linux на Windows или Mac."), "muted", wrap=True))
        exp = W.button(t("Экспорт…"))
        imp = W.button(t("Импорт…"))
        exp.clicked.connect(self.on_export)
        imp.clicked.connect(self.on_import)
        lay.addWidget(W.hbox(exp, imp, None))
        close = W.button(t("Готово"), "primary")
        close.clicked.connect(self.accept)
        lay.addStretch(1)
        lay.addWidget(W.hbox(None, close))

    # --- автопрофили ---
    def auto_section(self, lay):
        lay.addWidget(W.label(t("Профиль по сети"), "h2"))
        about = W.label(t("Happ Split сам включит профиль, когда компьютер подключится к выбранной сети. "
                          "Сеть узнаётся по роутеру. Ваши правки в той же сети не перетираются."), "muted", wrap=True)
        about.setMinimumHeight(about.fontMetrics().lineSpacing() * 3 + 4)
        lay.addWidget(about)
        self.net = None
        self.net_lbl = W.label(t("Текущая сеть: определяю…"), wrap=True)
        lay.addWidget(self.net_lbl)
        self.auto_list = QListWidget()
        self.auto_list.setFixedHeight(64)
        lay.addWidget(self.auto_list)
        self.auto_prof = QComboBox()
        self.auto_prof.setMinimumWidth(130)
        self.bind_here = W.button(t("В этой сети"), None, t("Включать профиль в текущей сети"))
        self.bind_here.clicked.connect(lambda: self.on_bind(here=True))
        self.bind_other = W.button(t("В остальных сетях"), None, t("Включать профиль в сетях, которых нет в списке"))
        self.bind_other.clicked.connect(lambda: self.on_bind(here=False))
        unbind = W.button(t("Убрать"), "flat")
        unbind.clicked.connect(self.on_unbind)
        lay.addWidget(W.hbox(self.auto_prof, self.bind_here, self.bind_other, unbind, None))
        self.fill_auto()

        def got(net):
            try:
                self.net = None if isinstance(net, Exception) else net
                self.net_lbl.setText(t("Текущая сеть: {net}", net=self.net_text(self.net)) if self.net else
                                     t("Текущая сеть не определилась (нет роутера или нет связи)."))
                self.fill_auto()
            except RuntimeError:  # окно настроек уже закрыто
                pass
        run_async(self.win.backend.current_network, got)

    @staticmethod
    def net_text(net):
        key = (net.get("key") or net.get("net") or "")[3:]
        return f"«{net['label']}» ({t('роутер')} {key})" if net.get("label") else f"{t('роутер')} {key}"

    def fill_auto(self):
        auto = self.win.cfg.get("auto") or {}
        self.auto_list.clear()
        for r in auto.get("rules", []):
            here = self.net and self.net.get("key") == r["net"]
            it = QListWidgetItem(f"{self.net_text(r)} → {r['profile']}" + ("   ·   " + t("сейчас") if here else ""))
            it.setData(Qt.UserRole, r["net"])
            self.auto_list.addItem(it)
        if auto.get("other"):
            it = QListWidgetItem(f"{t('Остальные сети')} → {auto['other']['profile']}")
            it.setData(Qt.UserRole, autoprofile.OTHER)
            self.auto_list.addItem(it)
        if not self.auto_list.count():
            it = QListWidgetItem(t("Пока нет правил"))
            it.setFlags(Qt.NoItemFlags)
            self.auto_list.addItem(it)
        cur = self.auto_prof.currentText()
        self.auto_prof.clear()
        names = self.win.backend.list_profiles()
        self.auto_prof.addItems(names)
        if cur in names:
            self.auto_prof.setCurrentText(cur)
        has = bool(names)
        self.auto_prof.setPlaceholderText(t("сначала сохраните профиль") if not has else "")
        self.bind_here.setEnabled(has and bool(self.net))
        self.bind_other.setEnabled(has)

    def on_bind(self, here):
        name = self.auto_prof.currentText()
        if not name or (here and not self.net):
            return
        be = self.win.backend
        try:
            prof = be.validate(autoprofile.strip(be.load_profile(name)))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Happ Split", t("Профиль не загружен: {e}", e=e))
            return
        cfg = autoprofile.bind(self.win.cfg, self.net if here else None, name, prof)
        if here:
            # в этой сети профиль нужен уже сейчас
            cfg = dict(prof, auto=cfg["auto"])
            self.win.cfg = be.validate(cfg)
            self.win.fill_all()
        else:
            self.win.cfg = be.validate(cfg)
        self.win.changed()
        self.fill_auto()

    def on_unbind(self):
        it = self.auto_list.currentItem()
        key = it.data(Qt.UserRole) if it else None
        if not key:
            return
        self.win.cfg = self.win.backend.validate(autoprofile.unbind(self.win.cfg, key))
        self.win.changed()
        self.fill_auto()

    def row(self, title, text, control):
        return W.hbox(W.vbox(W.label(title, "h2"), W.label(text, "muted", wrap=True), spacing=2), control, spacing=16)

    def set_pref(self, key, value):
        self.win.prefs.set(key, value)

    def show_update(self):
        try:
            self.upd_state.setText("· " + self.win.upd.summary())
        except RuntimeError:  # окно настроек уже закрыто
            pass

    def set_cfg(self, key, value):
        self.win.cfg[key] = value
        self.win.changed()

    def on_theme(self):
        self.win.prefs.set("theme", self.theme.currentData())
        self.win.apply_theme()
        self.win.show_status()

    def on_lang(self):
        self.win.prefs.set("lang", self.lang.currentData())
        QMessageBox.information(self, "Happ Split", "Язык сменится после перезапуска окна.\n"
                                                    "The language will change after reopening the window.")

    def on_remember(self, on):
        self.win.prefs.set("remember_password", on)
        self.win.backend.remember_password = on

    def fill_profiles(self):
        self.prof.clear()
        for n in self.win.backend.list_profiles():
            self.prof.addItem(n)

    def on_load(self):
        name = self.prof.currentText()
        if not name:
            return
        try:
            cfg = autoprofile.strip(self.win.backend.load_profile(name))
            if self.win.cfg.get("auto"):
                cfg["auto"] = self.win.cfg["auto"]  # правила автопрофилей не часть профиля
            self.win.cfg = self.win.backend.validate(cfg)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Happ Split", t("Профиль не загружен: {e}", e=e))
            return
        self.win.fill_all()
        self.win.changed()

    def on_save(self):
        name, ok = QInputDialog.getText(self, t("Сохранить профиль"), t("Название:"), text=self.prof.currentText())
        if ok and name.strip():
            try:
                snap = autoprofile.strip(self.win.cfg)
                self.win.backend.save_profile(name.strip(), snap)
                self.win.cfg, changed = autoprofile.profile_saved(self.win.cfg, name.strip(), snap)
                if changed:
                    self.win.changed()
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Happ Split", str(e))
            self.fill_profiles()
            if hasattr(self, "auto_list"):
                self.fill_auto()
            self.prof.setCurrentText(name.strip())

    def on_delete(self):
        name = self.prof.currentText()
        if name and QMessageBox.question(self, "Happ Split", t("Удалить профиль «{name}»?", name=name)) \
                == QMessageBox.Yes:
            try:
                self.win.backend.delete_profile(name)
            except OSError as e:
                QMessageBox.warning(self, "Happ Split", str(e))
            self.win.cfg, changed = autoprofile.profile_deleted(self.win.cfg, name)
            if changed:
                self.win.changed()
            self.fill_profiles()
            if hasattr(self, "auto_list"):
                self.fill_auto()

    def on_export(self):
        path, _ = QFileDialog.getSaveFileName(self, t("Экспорт…"), "happsplit" + transfer.EXT,
                                              t("Настройки Happ Split (*{ext})", ext=transfer.EXT))
        if not path:
            return
        if not path.endswith(transfer.EXT):
            path += transfer.EXT
        be = self.win.backend
        profiles = {}
        for name in be.list_profiles():
            try:
                profiles[name] = be.load_profile(name)
            except (OSError, ValueError):
                pass
        bundle = transfer.build(autoprofile.strip(self.win.cfg), profiles, self.win.prefs.data, be.platform, VERSION)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(transfer.dump(bundle))
        except OSError as e:
            QMessageBox.warning(self, "Happ Split", str(e))
            return
        QMessageBox.information(self, "Happ Split", t("Настройки сохранены в файл:\n{path}\n\nПеренесите его на другой "
                                                      "компьютер и нажмите там «Импорт…».", path=path))

    def on_import(self):
        path, _ = QFileDialog.getOpenFileName(self, t("Импорт…"), "",
                                              t("Настройки Happ Split (*{ext} *.json)", ext=transfer.EXT))
        if path:
            self.import_file(path)

    def import_file(self, path, ask=True):
        """ask=False — без вопросов (для тестов): заменить настройки и взять профили."""
        be = self.win.backend
        try:
            with open(path, encoding="utf-8") as f:
                bundle = transfer.parse(f.read(), be.platform)
            installed = be.menu_apps() if bundle["platform"] != be.platform else []
            cfg, report = transfer.adapt(bundle["config"], bundle["platform"], be, installed)
            be.validate(cfg)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Happ Split", t("Файл не подходит: {e}", e=e))
            return None
        dlg = ImportDialog(self, bundle, report)
        if ask and not dlg.exec():
            return None
        merged = transfer.merge(autoprofile.strip(self.win.cfg), cfg, dlg.replace.isChecked())
        if self.win.cfg.get("auto"):
            merged["auto"] = self.win.cfg["auto"]  # правила сетей этого компьютера остаются
        self.win.cfg = be.validate(merged)
        if dlg.profiles.isChecked():
            have = set(be.list_profiles())
            for name, pcfg in bundle["profiles"].items():
                try:
                    pc, _ = transfer.adapt(pcfg, bundle["platform"], be, installed)
                    new = transfer.profile_name(name, have)
                    be.save_profile(new, be.validate(pc))
                    have.add(new)
                except Exception:  # noqa: BLE001 — профиль, который не подошёл, пропускаем
                    pass
            self.fill_profiles()
        if dlg.look.isChecked():
            for k, v in bundle["prefs"].items():
                self.win.prefs.set(k, v)
            self.win.apply_theme()
        self.win.fill_all()
        self.win.changed()
        return report


class ImportDialog(QDialog):
    """Что в файле и как его взять."""
    PLATFORM = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}

    def __init__(self, parent, bundle, report):
        super().__init__(parent)
        self.setWindowTitle(t("Импорт настроек"))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        src = self.PLATFORM.get(bundle["platform"], bundle["platform"])
        lines = [t("Файл с компьютера: {src}", src=src)]
        if report["apps_total"]:
            lines.append(t("Программ: {n} из {total}", n=report["apps"], total=report["apps_total"]))
        lines.append(t("Сайтов напрямую: {n}, через VPN: {m}", n=report["hosts"], m=report["vpn_hosts"]))
        lay.addWidget(W.label("\n".join(lines), wrap=True))
        if not report["same"] and report["apps_total"]:
            lay.addWidget(W.label(t("Файл с другой системы: программы найдены по названию среди установленных."),
                                  "muted", wrap=True))
        if report["missing"]:
            lay.addWidget(W.label(t("Не найдены здесь: {names}", names=", ".join(report["missing"][:15]) +
                                    ("…" if len(report["missing"]) > 15 else "")), "faint", wrap=True))
        if report["bad_hosts"]:
            lay.addWidget(W.label(t("Пропущены адреса: {names}", names=", ".join(report["bad_hosts"][:10])),
                                  "faint", wrap=True))
        self.replace = QRadioButton(t("Заменить текущие настройки"))
        add = QRadioButton(t("Добавить к текущим"))
        self.replace.setChecked(True)
        lay.addWidget(self.replace)
        lay.addWidget(add)
        n = len(bundle["profiles"])
        self.profiles = QCheckBox(t("Профили из файла ({n})", n=n))
        self.profiles.setChecked(n > 0)
        self.profiles.setVisible(n > 0)
        lay.addWidget(self.profiles)
        self.look = QCheckBox(t("Тема и язык окна"))
        self.look.setChecked(False)
        self.look.setVisible(bool(bundle["prefs"]))
        lay.addWidget(self.look)
        ok = W.button(t("Импортировать"), "primary")
        cancel = W.button(t("Отмена"))
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        lay.addWidget(W.hbox(None, cancel, ok))


def make_app(argv=None):
    import sys
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("Happ Split")
    app.setDesktopFileName("happsplit")
    app.setWindowIcon(logo.icon())
    return app


def run(backend, argv=None):
    """Открыть окно. Если Happ Split уже запущен (трей или окно), показываем его окно."""
    from . import single
    app = make_app(argv)
    if single.signal_existing("show"):
        return 0
    w = MainWindow(backend)
    single.listen(lambda _msg: (w.showNormal(), w.raise_(), w.activateWindow()))
    w.show()
    return app.exec()


def run_with_tray(backend, argv=None):
    """Окно + значок в трее в одном процессе (закрытие окна оставляет трей)."""
    from . import tray
    return tray.run(backend, argv, show_window=True)
