"""Темы оформления: светлая, тёмная и «как в системе»."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

LIGHT = {
    "bg": "#f4f5f7", "surface": "#ffffff", "surface2": "#eef0f3", "border": "#dfe2e7",
    "text": "#16181d", "muted": "#5f6672", "faint": "#8a909b",
    "accent": "#2f6fed", "accent_text": "#ffffff", "accent_soft": "#e3ecfd",
    "ok": "#1f9d55", "ok_soft": "#e2f5ea", "bad": "#d64545", "bad_soft": "#fbe6e6",
    "warn": "#b7791f", "warn_soft": "#fbf1dc",
}
DARK = {
    "bg": "#15171c", "surface": "#1f2229", "surface2": "#272b33", "border": "#333842",
    "text": "#eceef2", "muted": "#a3a9b4", "faint": "#7b818c",
    "accent": "#5b8cff", "accent_text": "#0d1117", "accent_soft": "#22304d",
    "ok": "#3ecf7a", "ok_soft": "#173325", "bad": "#ff6b6b", "bad_soft": "#3a1d20",
    "warn": "#f0b54a", "warn_soft": "#3a2d14",
}


def system_is_dark():
    hints = QGuiApplication.styleHints()
    try:
        scheme = hints.colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except AttributeError:
        pass
    return QGuiApplication.palette().color(QPalette.Window).lightness() < 128


def colors(mode):
    """mode: system / light / dark."""
    if mode == "dark" or (mode == "system" and system_is_dark()):
        return DARK
    return LIGHT


def stylesheet(c):
    return f"""
    * {{ font-size: 10pt; }}
    QWidget#root {{ background: {c['bg']}; }}
    QWidget {{ color: {c['text']}; }}
    QLabel {{ background: transparent; }}
    QLabel[role="title"] {{ font-size: 15pt; font-weight: 600; }}
    QLabel[role="h2"] {{ font-size: 11.5pt; font-weight: 600; }}
    QLabel[role="muted"] {{ color: {c['muted']}; }}
    QLabel[role="faint"] {{ color: {c['faint']}; font-size: 9pt; }}
    QLabel[role="pill"] {{ background: {c['surface2']}; color: {c['muted']}; border-radius: 9px;
                           padding: 2px 8px; font-size: 9pt; }}
    QLabel[role="pill-ok"] {{ background: {c['ok_soft']}; color: {c['ok']}; border-radius: 9px;
                              padding: 2px 8px; font-size: 9pt; font-weight: 600; }}
    QLabel[role="pill-bad"] {{ background: {c['bad_soft']}; color: {c['bad']}; border-radius: 9px;
                               padding: 2px 8px; font-size: 9pt; font-weight: 600; }}
    QLabel[role="pill-warn"] {{ background: {c['warn_soft']}; color: {c['warn']}; border-radius: 9px;
                                padding: 2px 8px; font-size: 9pt; }}
    QFrame[card="true"] {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QFrame[card="status-ok"] {{ background: {c['ok_soft']}; border: 1px solid {c['ok']}; border-radius: 14px; }}
    QFrame[card="status-bad"] {{ background: {c['bad_soft']}; border: 1px solid {c['bad']}; border-radius: 14px; }}
    QFrame[card="status-off"] {{ background: {c['surface2']}; border: 1px solid {c['border']}; border-radius: 14px; }}
    QFrame[card="banner"] {{ background: {c['warn_soft']}; border: 1px solid {c['warn']}; border-radius: 10px; }}
    QPushButton {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px;
                   padding: 6px 14px; }}
    QPushButton:hover {{ border-color: {c['accent']}; }}
    QPushButton:disabled {{ color: {c['faint']}; }}
    QPushButton[kind="primary"] {{ background: {c['accent']}; color: {c['accent_text']}; border: none;
                                   font-weight: 600; padding: 8px 20px; }}
    QPushButton[kind="primary"]:disabled {{ background: {c['surface2']}; color: {c['faint']}; }}
    QPushButton[kind="flat"] {{ background: transparent; border: none; color: {c['accent']}; padding: 4px 8px; }}
    QPushButton[kind="flat"]:hover {{ text-decoration: underline; }}
    QPushButton[kind="icon"] {{ background: transparent; border: none; padding: 4px; border-radius: 6px; }}
    QPushButton[kind="icon"]:hover {{ background: {c['surface2']}; }}
    QPushButton[seg="true"] {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 0;
                               padding: 7px 14px; }}
    QPushButton[seg="true"]:checked {{ background: {c['accent']}; color: {c['accent_text']};
                                       border-color: {c['accent']}; font-weight: 600; }}
    QPushButton[seg="left"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
    QPushButton[segpos="first"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
    QPushButton[segpos="last"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
    QComboBox, QLineEdit {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px;
                            padding: 5px 8px; }}
    QComboBox {{ padding-right: 26px; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 24px;
                            border: none; background: transparent; }}
    QComboBox::down-arrow {{ image: url("{c['_chevron']}"); width: 12px; height: 12px; }}
    QComboBox::down-arrow:disabled {{ image: url("{c['_chevron_off']}"); }}
    QPushButton::menu-indicator {{ image: url("{c['_chevron_on_accent']}"); subcontrol-position: right center;
                                   subcontrol-origin: padding; right: 8px; width: 12px; height: 12px; }}
    QPushButton[kind="primary"] {{ padding-right: 28px; }}
    QComboBox:focus, QLineEdit:focus {{ border-color: {c['accent']}; }}
    QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['border']};
                                   selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QListWidget {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 4px; }}
    QListWidget::item {{ padding: 6px; border-radius: 6px; }}
    QListWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px; }}
    QDialog {{ background: {c['bg']}; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; border: 1.5px solid {c['faint']}; border-radius: 4px;
                            background: {c['surface']}; }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
    QCheckBox::indicator:disabled {{ border-color: {c['border']}; background: {c['surface2']}; }}
    QTabBar::tab {{ background: transparent; padding: 8px 16px; border: none; color: {c['muted']}; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; font-weight: 600; }}
    QTabWidget::pane {{ border: none; }}
    """


def chevron(color, out):
    """Аккуратная стрелка вниз (PNG), цвет под тему."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainter, QPainterPath, QPen, QPixmap
    pm = QPixmap(48, 48)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    line = QPainterPath(QPointF(12, 18))
    line.lineTo(24, 30)
    line.lineTo(36, 18)
    p.drawPath(line)
    p.end()
    pm.save(out, "PNG")
    return out.replace("\\", "/")


def apply(app, mode):
    import os
    import tempfile
    c = dict(colors(mode))
    d = os.path.join(tempfile.gettempdir(), f"happsplit-ui-{os.getuid() if hasattr(os, 'getuid') else 'u'}")
    os.makedirs(d, exist_ok=True)
    tag = "dark" if c is DARK or c["bg"] == DARK["bg"] else "light"
    c["_chevron"] = chevron(c["muted"], os.path.join(d, f"chev-{tag}.png"))
    c["_chevron_off"] = chevron(c["border"], os.path.join(d, f"chev-off-{tag}.png"))
    c["_chevron_on_accent"] = chevron(c["accent_text"], os.path.join(d, f"chev-acc-{tag}.png"))
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["bg"]))
    pal.setColor(QPalette.Base, QColor(c["surface"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["surface"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(c["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor(c["accent_text"]))
    pal.setColor(QPalette.ToolTipBase, QColor(c["surface"]))
    pal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["faint"]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(c))
    return c
