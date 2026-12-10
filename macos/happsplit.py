"""Happ Split для macOS — точка входа окна.

  Happ Split.app              окно и значок в строке меню
  happsplit.py --tray         только значок в строке меню
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ui"))


def main():
    from happsplit_mac.qt_backend import MacBackend
    if "--tray" in sys.argv[1:]:
        from happsplit_ui import tray
        sys.exit(tray.run(MacBackend()))
    from happsplit_ui import window
    sys.exit(window.run_with_tray(MacBackend()))


if __name__ == "__main__":
    main()
