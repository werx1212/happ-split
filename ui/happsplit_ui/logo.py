"""Логотип Happ Split: поток, который расходится на два пути (через VPN и напрямую)."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


# маршрут активного окна (значок трея): цвет фона и какая ветка яркая
FOCUS_BG = {None: ("#4f8dff", "#2a4fd6"), "vpn": ("#34c77b", "#178a52"), "direct": ("#ffa94d", "#d9731a")}


def paint(p, size, focus=None):
    s = size
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, s, s)
    top, bottom = FOCUS_BG.get(focus, FOCUS_BG[None])
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.23, s * 0.23)

    w = max(1.5, s * 0.085)
    pen = QPen(QColor("#ffffff"), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    base = QPointF(s * 0.5, s * 0.80)
    fork = QPointF(s * 0.5, s * 0.52)
    p.drawLine(base, fork)
    # левая ветка — через VPN (с «замком»-точкой), правая — напрямую
    left, right = QPainterPath(fork), QPainterPath(fork)
    left.cubicTo(QPointF(s * 0.5, s * 0.38), QPointF(s * 0.30, s * 0.38), QPointF(s * 0.28, s * 0.22))
    right.cubicTo(QPointF(s * 0.5, s * 0.38), QPointF(s * 0.70, s * 0.38), QPointF(s * 0.72, s * 0.22))
    dim = QPen(QColor(255, 255, 255, 110 if focus else 170), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    # активное окно идёт напрямую — яркая правая ветка, через VPN — левая
    p.setPen(dim if focus == "direct" else pen)
    p.drawPath(left)
    p.setPen(pen if focus == "direct" else dim)
    p.drawPath(right)
    p.setPen(Qt.NoPen)
    r = s * 0.085
    p.setBrush(QColor("#ffffff" if focus == "vpn" else "#7ef0b0") if focus != "direct" else QColor(255, 255, 255, 110))
    p.drawEllipse(QPointF(s * 0.28, s * 0.20), r * (1.25 if focus == "vpn" else 1), r * (1.25 if focus == "vpn" else 1))
    p.setBrush(QColor("#ffffff") if focus != "vpn" else QColor(255, 255, 255, 110))
    k = 1.25 if focus == "direct" else 0.8
    p.drawEllipse(QPointF(s * 0.72, s * 0.20), r * k, r * k)


def pixmap(size, focus=None):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint(p, size, focus)
    p.end()
    return pm


def icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(pixmap(s))
    return ic


def tray_pixmap(size, state, focus=None):
    """Значок трея: логотип с цветной точкой состояния (ok / bad / off).
    focus — маршрут активного окна ("vpn" / "direct"): зелёный или оранжевый фон."""
    pm = pixmap(size, focus)
    # с цветом маршрута точка не нужна: его показывают только при работающем VPN
    color = None if focus else {"ok": "#3ecf7a", "bad": "#ff5c5c", "off": "#9aa0a6"}.get(state)
    if color:
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        d = size * 0.42
        p.setPen(QPen(QColor("#ffffff"), max(1.0, size * 0.06)))
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(size - d - 1, size - d - 1, d, d))
        p.end()
    return pm


if __name__ == "__main__":  # экспорт файлов значков: python -m happsplit_ui.logo <папка>
    import os
    import sys

    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication(sys.argv)
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for s in (16, 24, 32, 48, 64, 128, 256):
        pixmap(s).save(os.path.join(out, f"happsplit-{s}.png"))
    pixmap(256).save(os.path.join(out, "happsplit.ico"))
