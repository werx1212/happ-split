"""Значок в трее (Linux и Windows): состояние, быстрые действия, уведомления. Окно открывается в том же процессе."""
import copy
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QMenu, QMessageBox, QSystemTrayIcon

from . import autoprofile, i18n, logo, single, update_ui
from .backend import Prefs
from .i18n import t
from .window import MainWindow, auto_note, auto_switched, make_app, run_async


FOCUS_EVERY_MS = 1500


def focus_wanted(prefs, status):
    """Показывать ли маршрут активного окна: включено в настройках и VPN работает с правилами."""
    s = status or {}
    return bool(prefs.get("tray_focus", True)) and bool(s.get("enabled", True)) and bool(s.get("tun_up"))


class Tray:
    def __init__(self, backend):
        self.backend = backend
        self.prefs = Prefs()
        i18n.set_lang(self.prefs.get("lang", "system"))
        backend.remember_password = bool(self.prefs.get("remember_password", False))
        self.window = None
        self.state = None
        self.blocked_seen = None
        self.last_block_note = 0
        self.busy = False
        self.focus = None          # маршрут активного окна: {"route", "name"} или None
        self.focus_busy = False
        self.focus_cfg = None
        self.known_cfg = None

        self.icon = QSystemTrayIcon(QIcon(logo.tray_pixmap(64, "off")))
        self.icon.setToolTip("Happ Split")
        self.menu = QMenu()
        self.status_act = self.menu.addAction("Happ Split")
        self.status_act.setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction(t("Открыть Happ Split"), self.open_window)
        self.enabled_act = QAction(t("Включено"), self.menu, checkable=True)
        self.enabled_act.triggered.connect(lambda on: self.change(enabled=on))
        self.menu.addAction(self.enabled_act)
        grp = QActionGroup(self.menu)
        self.mode_acts = {}
        for key, text in (("vpn", "Всё через VPN"), ("direct", "Всё напрямую")):
            a = QAction(t(text), self.menu, checkable=True)
            a.setActionGroup(grp)
            a.triggered.connect(lambda _=False, k=key: self.change(mode=k))
            if key == "direct" and not backend.can_direct_apps:
                a.setEnabled(False)
            self.menu.addAction(a)
            self.mode_acts[key] = a
        self.prof_menu = self.menu.addMenu(t("Профиль"))
        self.menu.aboutToShow.connect(self.fill_profiles)
        self.menu.addAction(t("Проверить IP"), self.check_ip)
        self.menu.addAction(t("Проверить утечки"), self.check_leaks)
        self.upd = update_ui.controller(backend)
        self.upd_act = self.menu.addAction("", self.upd.install)
        self.upd_act.setVisible(False)
        self.upd.changed.connect(self.show_update)
        self.upd.on_found.append(lambda rel: self.notify(t("Доступна версия {v}", v=rel["version"]),
                                                         t("Откройте меню значка → «Обновить».")))
        self.menu.addSeparator()
        self.menu.addAction(t("Выход"), self.quit)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(lambda r: r == QSystemTrayIcon.Trigger and self.open_window())
        self.icon.show()

        self.timer = QTimer()
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)
        self.focus_timer = QTimer()
        self.focus_timer.timeout.connect(self.poll_focus)
        if backend.can_focus_route:
            self.focus_timer.start(FOCUS_EVERY_MS)
        self.poll()

    # --- меню ---
    def fill_profiles(self):
        self.prof_menu.clear()
        names = self.backend.list_profiles()
        for n in names:
            self.prof_menu.addAction(n, lambda n=n: self.apply_profile(n))
        if not names:
            a = self.prof_menu.addAction(t("нет профилей"))
            a.setEnabled(False)

    def open_window(self):
        if self.window is None:
            self.window = MainWindow(self.backend)
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def check_leaks(self):
        self.open_window()
        self.window.show_leaks()

    def quit(self):
        self.icon.hide()
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    def show_update(self):
        u = self.upd
        self.upd_act.setVisible(bool(u.release))
        self.upd_act.setEnabled(not u.busy)
        if u.release:
            self.upd_act.setText(u.summary() if u.busy else t("Обновить до {v}", v=u.release["version"]))
        if u.error and u.release:
            self.notify("Happ Split", u.error, True)

    def notify(self, title, text, bad=False):
        self.icon.showMessage(title, text, QSystemTrayIcon.Warning if bad else QSystemTrayIcon.Information, 8000)

    # --- действия ---
    def current_cfg(self):
        return self.backend.validate(self.backend.load_cfg())

    def change(self, **kw):
        cfg = self.current_cfg()
        cfg.update(kw)
        self.apply(cfg, t("Применено ✓"))

    def apply_profile(self, name):
        try:
            cfg = autoprofile.strip(self.backend.load_profile(name))
            auto = self.current_cfg().get("auto")
            if auto:
                cfg["auto"] = auto  # правила автопрофилей не часть профиля
            cfg = self.backend.validate(cfg)
        except Exception as e:  # noqa: BLE001
            self.notify("Happ Split", t("Профиль не загружен: {e}", e=e), True)
            return
        self.apply(cfg, t("Профиль «{name}» применён", name=name))

    def apply(self, cfg, title):
        if self.busy:
            return
        self.busy = True

        def done(res):
            self.busy = False
            ok, msg = (False, str(res)) if isinstance(res, Exception) else res
            self.notify(title if ok else "Happ Split", "" if ok else msg, not ok)
            if self.window is not None and ok:
                self.window.cfg = copy.deepcopy(cfg)
                self.window.saved = copy.deepcopy(cfg)
                self.window.fill_all()
            self.poll()
        run_async(lambda: self.backend.apply(copy.deepcopy(cfg)), done)

    def check_ip(self):
        def done(res):
            if isinstance(res, Exception) or not res:
                self.notify("Happ Split", t("Проверка не удалась"), True)
                return
            lines = [f"{r['route']}: {i18n.country(r.get('country')) or ''} {r.get('ip') or r.get('error', '')}"
                     for r in res]
            self.notify(t("Проверить IP"), "\n".join(lines))
        run_async(self.backend.check_ip, done)

    # --- опрос ---
    def poll(self):
        run_async(self.backend.status, self.show)

    def show(self, s):
        if isinstance(s, Exception) or not s:
            self.icon.setIcon(QIcon(logo.tray_pixmap(64, "off")))
            self.status_act.setText(t("Состояние неизвестно"))
            return
        tun = s.get("tun_up")
        if not s.get("enabled", True):
            state, text = "off", t("Happ Split выключен")
        elif not tun:
            state, text = "bad", t("VPN выключен")
        else:
            state, text = "ok", t("VPN работает")
        if s.get("ks_blocked"):
            text += " · " + t("kill switch заблокировал попыток: {n}", n=s["ks_blocked"])
        self.base_state, self.base_text = state, text
        self.status_act.setText(text)
        self.prefs = Prefs()  # настройку значка могли поменять в окне
        old_cfg = self.known_cfg
        try:
            cfg = self.current_cfg()
            self.focus_cfg = self.known_cfg = cfg
            self.enabled_act.setChecked(cfg.get("enabled", True))
            if cfg.get("mode") in self.mode_acts:
                self.mode_acts[cfg["mode"]].setChecked(True)
        except Exception:  # noqa: BLE001
            pass

        prev, self.state = self.state, s
        self.draw_icon()
        a = auto_switched(prev, s)
        if a:
            self.notify("Happ Split", auto_note(a))
            if self.window is None:  # окно, если открыто, само подхватит новый профиль
                try:
                    self.backend.after_auto_switch(old_cfg or {}, self.known_cfg or {})
                except Exception:  # noqa: BLE001
                    pass
        if prev is not None and s.get("enabled", True):
            if prev.get("tun_up") and not tun:
                self.notify(t("Туннель Happ упал"), t("Приложения с kill switch остались без интернета, остальные "
                                                      "идут напрямую."), True)
                self.ask_close()
            elif not prev.get("tun_up") and tun:
                self.notify(t("Туннель Happ снова работает"), t("Трафик идёт по настройкам Happ Split."))
        blocked = s.get("ks_blocked")
        if blocked is not None:
            if self.blocked_seen is not None and blocked > self.blocked_seen and time.time() - self.last_block_note > 300:
                self.notify(t("Kill switch блокирует соединения"), t("Заблокировано попыток: {n}.",
                                                                     n=blocked - self.blocked_seen), True)
                self.last_block_note = time.time()
            self.blocked_seen = blocked

    # --- маршрут активного окна ---
    def draw_icon(self):
        state, text = getattr(self, "base_state", "off"), getattr(self, "base_text", "Happ Split")
        f = self.focus if focus_wanted(self.prefs, self.state) else None
        route = f["route"] if f else None
        self.icon.setIcon(QIcon(logo.tray_pixmap(64, state, route)))
        tip = "Happ Split — " + text
        if f:
            tip += "\n" + t("Активное окно: {name} — {route}", name=f["name"],
                             route=t("через VPN") if route == "vpn" else t("напрямую"))
        self.icon.setToolTip(tip)

    def poll_focus(self):
        if self.focus_busy or not focus_wanted(self.prefs, self.state) or self.focus_cfg is None:
            if self.focus is not None and not focus_wanted(self.prefs, self.state):
                self.focus = None
                self.draw_icon()
            return
        self.focus_busy = True
        cfg = self.focus_cfg

        def done(res):
            self.focus_busy = False
            if isinstance(res, Exception):
                res = None
            if res is None:
                return  # своё окно, рабочий стол или не узнать — оставляем как было
            if res != self.focus:
                self.focus = res
                self.draw_icon()
        run_async(lambda: self.backend.focused_app(cfg), done)

    def ask_close(self):
        """VPN упал: программы «только с VPN» уже без интернета — спросить, закрыть ли их (Linux).

        На Windows этот вопрос задаёт сам запускатель HappSplit-Launch.exe."""
        running = self.backend.require_vpn_running(self.current_cfg()) if hasattr(
            self.backend, "require_vpn_running") else {}
        if not running:
            return
        names = ", ".join(f"«{name}»" for name, _ in running.values())
        box = QMessageBox(QMessageBox.Warning, t("VPN выключился"),
                          t("{names} работают только с VPN. Сейчас у них нет интернета.\n\nЗакрыть их?", names=names))
        close = box.addButton(t("Закрыть"), QMessageBox.AcceptRole)
        box.addButton(t("Оставить открытыми"), QMessageBox.RejectRole)
        box.setWindowIcon(logo.icon())
        box.exec()
        if box.clickedButton() is close:
            self.backend.close_processes(running)


def run(backend, argv=None, show_window=False):
    app = make_app(argv)
    if single.signal_existing("show"):
        return 0
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        # трея нет (некоторые окружения) — просто окно
        w = MainWindow(backend)
        w.show()
        app.setQuitOnLastWindowClosed(True)
        return app.exec()
    tray = Tray(backend)
    single.listen(lambda _m: tray.open_window())
    if show_window:
        tray.open_window()
    return app.exec()
