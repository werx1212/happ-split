#!/usr/bin/env python3
"""Happ Split — значок в трее. Новый на Qt (общий с Windows); если PySide6 нет — прежний на GTK."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, "..", "ui")):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

try:
    from happsplit_ui import tray
    from qt_backend import LinuxBackend
except ImportError:
    import tray_gtk
    tray_gtk.main()
else:
    sys.exit(tray.run(LinuxBackend()))
