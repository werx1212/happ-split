#!/usr/bin/env python3
"""Happ Split — окно настройки. Новый интерфейс на Qt; если PySide6 нет — прежнее окно на GTK."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, "..", "ui")):  # установлено рядом / запуск из исходников
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

try:
    from happsplit_ui import window
    from qt_backend import LinuxBackend
except ImportError as e:
    print(f"Новый интерфейс недоступен ({e}), открываю прежний. "
          "Установите: sudo apt install python3-pyside6.qtwidgets", file=sys.stderr)
    import gui_gtk
    gui_gtk.main()
else:
    sys.exit(window.run(LinuxBackend()))
