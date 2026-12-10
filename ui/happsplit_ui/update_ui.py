"""Обновления в окне и трее: проверка по расписанию, скачивание, установка, перезапуск.

Один контроллер на процесс (окно и трей живут вместе), состояние раздаётся сигналом changed.
"""
import shutil
import threading
import time
import webbrowser

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import single, updater
from .backend import Prefs
from .i18n import t
from .version import VERSION

_CTRL = None


def controller(backend):
    global _CTRL
    if _CTRL is None:
        _CTRL = UpdateController(backend)
    return _CTRL


class UpdateController(QObject):
    changed = Signal()            # сменилось состояние (release / busy / error / progress)
    _done = Signal(object, object)
    _step = Signal(str, float)    # из потока: этап и доля скачанного

    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.prefs = Prefs()
        self.release = None       # найденный новый релиз (dict из updater.check)
        self.busy = None          # None / "check" / "download" / "install"
        self.progress = 0.0
        self.error = None
        self.notified = None      # о какой версии уже сказали в трее
        self.on_found = []        # колбэки (rel) при первой находке версии
        self._done.connect(lambda cb, res: cb(res))
        self._step.connect(self._on_step)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.maybe_check)
        self.timer.start(30 * 60 * 1000)
        QTimer.singleShot(15000, self.maybe_check)

    def _on_step(self, busy, progress):
        self.busy, self.progress = busy, progress
        self.changed.emit()

    @property
    def enabled(self):
        return getattr(self.backend, "can_update", False)

    def _run(self, fn, cb):
        def work():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                res = e
            self._done.emit(cb, res)
        threading.Thread(target=work, daemon=True).start()

    # --- проверка ---
    def maybe_check(self):
        self.prefs = Prefs()  # настройки могли поменять в окне
        if self.enabled and not self.busy and updater.due(self.prefs):
            self.check()

    def check(self, manual=False):
        if self.busy:
            return
        self.busy, self.error = "check", None
        self.changed.emit()

        def done(res):
            self.busy = None
            self.prefs.set("update_checked", time.time())
            if isinstance(res, Exception):
                self.error = t("Не удалось проверить обновления: {e}", e=res) if manual else None
            else:
                self.release = res
                if res and self.notified != res["version"]:
                    self.notified = res["version"]
                    for cb in self.on_found:
                        cb(res)
                    if self.prefs.get("auto_update", False) and res.get("asset"):
                        QTimer.singleShot(0, self.install)
            self.changed.emit()
        self._run(lambda: updater.check(self.backend), done)

    def open_page(self):
        webbrowser.open((self.release or {}).get("url") or updater.PAGE)

    # --- установка ---
    def install(self):
        rel = self.release
        if self.busy or not rel:
            return
        if not rel.get("asset"):
            self.open_page()  # сборка, которую не обновить сама (например, без файла в релизе)
            return
        self.busy, self.error, self.progress = "download", None, 0.0
        self.changed.emit()

        last = [0.0]

        def prog(x):
            if x - last[0] >= 0.02 or x >= 1:
                last[0] = x
                self._step.emit("download", x)

        def work():
            folder, path = updater.download(rel, prog)
            try:
                self._step.emit("install", 1.0)
                return self.backend.install_update(folder, path, rel)
            finally:
                shutil.rmtree(folder, ignore_errors=True)

        def done(res):
            self.busy = None
            if isinstance(res, Exception):
                ok, msg = False, str(res)
            else:
                ok, msg = res
            if ok:
                self.restart()
                return
            self.error = t("Обновление не установлено: {e}", e=msg)
            self.changed.emit()
        self._run(work, done)

    def restart(self):
        single.stop()
        self.backend.restart()
        QApplication.quit()

    # --- текст для окна ---
    def summary(self):
        if self.busy == "check":
            return t("Проверяю обновления…")
        if self.busy == "download":
            return t("Скачиваю обновление… {p}%", p=int(self.progress * 100))
        if self.busy == "install":
            return t("Устанавливаю обновление…")
        if self.error:
            return self.error
        if self.release:
            return t("Доступна версия {v}", v=self.release["version"])
        return t("Установлена последняя версия")


def current_version():
    return VERSION
