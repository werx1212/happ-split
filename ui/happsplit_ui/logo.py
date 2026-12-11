"""Логотип Happ Split: поток, который расходится на два пути (через VPN и напрямую)."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


def paint(p, size, grey=False):
    s = size
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, s, s)
    g.setColorAt(0, QColor("#a7adb4" if grey else "#4f8dff"))
    g.setColorAt(1, QColor("#6b7178" if grey else "#2a4fd6"))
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
    p.drawPath(left)
    pen2 = QPen(QColor(255, 255, 255, 170), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen2)
    p.drawPath(right)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#e8eaed" if grey else "#7ef0b0"))
    r = s * 0.085
    p.drawEllipse(QPointF(s * 0.28, s * 0.20), r, r)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(s * 0.72, s * 0.20), r * 0.8, r * 0.8)


def pixmap(size, grey=False):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint(p, size, grey)
    p.end()
    return pm


def icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(pixmap(s))
    return ic


def tray_pixmap(size, state, focus=None):
    """Значок трея.

    VPN работает (ok) — синий: точка зелёная, а если активное окно идёт напрямую (focus="direct") — серая.
    VPN выключен (bad) — серый значок с красной точкой. Happ Split выключен (off) — серый без точки."""
    pm = pixmap(size, grey=state in ("bad", "off"))
    if state == "ok":
        color = "#9aa0a6" if focus == "direct" else "#3ecf7a"
    else:
        color = {"bad": "#ff5c5c"}.get(state)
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
