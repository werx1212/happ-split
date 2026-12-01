"""Элементы интерфейса: переключатель, сегменты, карточки."""
from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

COLORS = {}  # текущая палитра (заполняет окно при смене темы)


def label(text="", role=None, wrap=False):
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def button(text, kind=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def card(kind="true"):
    f = QFrame()
    f.setProperty("card", kind)
    return f


def restyle(w):
    w.style().unpolish(w)
    w.style().polish(w)


class Switch(QAbstractButton):
    """Переключатель в стиле мобильных приложений."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(120)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        return QSize(40, 22)

    def checkStateSet(self):
        # setChecked без сигналов (при заполнении окна) — сразу в нужное положение, без анимации
        super().checkStateSet()
        if self._anim.state() != QPropertyAnimation.Running:
            self._pos = 1.0 if self.isChecked() else 0.0
            self.update()

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_pos(self):
        return self._pos

    def set_pos(self, v):
        self._pos = v
        self.update()

    pos = Property(float, get_pos, set_pos)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        off = QColor(COLORS.get("faint", "#999"))
        on = QColor(COLORS.get("accent", "#2f6fed"))
        track = QColor(off.red() + (on.red() - off.red()) * self._pos,
                       off.green() + (on.green() - off.green()) * self._pos,
                       off.blue() + (on.blue() - off.blue()) * self._pos)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.left() + 2 + (r.width() - d - 4) * self._pos
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))


class Segmented(QWidget):
    """Кнопки-сегменты, выбрана одна. changed(ключ)."""
    changed = Signal(str)

    def __init__(self, items, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for i, (key, text, tip) in enumerate(items):
            b = QPushButton(text)
            b.setProperty("seg", "true")
            b.setProperty("segpos", "first" if i == 0 else "last" if i == len(items) - 1 else "mid")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            if tip:
                b.setToolTip(tip)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))

    def set(self, key):
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def get(self):
        return next((k for k, b in self.buttons.items() if b.isChecked()), None)

    def set_enabled_key(self, key, enabled, tip=None):
        b = self.buttons.get(key)
        if b:
            b.setEnabled(enabled)
            if tip:
                b.setToolTip(tip)


def avatar(name, size=36):
    """Значок-заглушка: первая буква на цветном круге."""
    palette = ["#5b8cff", "#3ecf7a", "#f0b54a", "#ff6b6b", "#a78bfa", "#2dd4bf", "#f472b6"]
    color = QColor(palette[sum(map(ord, name or "?")) % len(palette)])
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(0, 0, size, size, size * 0.28, size * 0.28)
    p.setPen(QColor("#ffffff"))
    f = QFont()
    f.setPixelSize(int(size * 0.45))
    f.setBold(True)
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, (name or "?").strip()[:1].upper())
    p.end()
    return QIcon(pm)


class Labeled(QWidget):
    """Переключатель с подписью справа."""

    def __init__(self, text, tip, checked=False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.switch = Switch(checked)
        self.text = label(text, "muted")
        lay.addWidget(self.switch)
        lay.addWidget(self.text)
        self.setToolTip(tip)
        self.switch.setToolTip(tip)

    def mousePressEvent(self, e):
        if self.switch.isEnabled():
            self.switch.toggle()


class Dot(QWidget):
    """Крупный индикатор состояния."""

    def __init__(self, size=46):
        super().__init__()
        self.setFixedSize(size, size)
        self.color = QColor("#999")

    def set_color(self, c):
        self.color = QColor(c)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        halo = QColor(self.color)
        halo.setAlpha(60)
        p.setBrush(halo)
        p.drawEllipse(self.rect())
        p.setBrush(self.color)
        m = self.width() * 0.25
        p.drawEllipse(QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m))


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {COLORS.get('border', '#ddd')};")
    f.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return f


def vbox(*widgets, spacing=6, margins=(0, 0, 0, 0)):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        else:
            lay.addWidget(x)
    return w


def hbox(*widgets, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        else:
            lay.addWidget(x)
    return w
