"""Happ Split для Windows — точка входа.

  HappSplit.exe              окно настройки
  HappSplit.exe --tray       значок в трее (запускается при входе в систему)
  HappSplit.exe --service    фоновая служба (запускается задачей планировщика от SYSTEM)
  HappSplit.exe --apply      применить сохранённый конфиг один раз
  HappSplit.exe --off        снять все правила
  HappSplit.exe --uninstall  снять правила и удалить фоновую задачу
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ui"))

from happsplit_win import config as C
from happsplit_win import system as S


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg != "--service":
        from happsplit_win import selfupdate
        selfupdate.cleanup_old()
    if arg == "--service":
        S.service_loop()
    elif arg == "--apply":
        print(S.sync(C.load_cfg()))
    elif arg == "--off":
        S.off()
    elif arg == "--tray":
        from happsplit_ui import tray
        from happsplit_win.qt_backend import WindowsBackend
        sys.exit(tray.run(WindowsBackend()))
    elif arg == "--uninstall":
        S.remove_task()
        S.off()
        import shutil
        shutil.rmtree(C.PROGRAM_DIR, ignore_errors=True)
    else:
        try:
            from happsplit_ui import window
            from happsplit_win.qt_backend import WindowsBackend
        except ImportError:  # без PySide6 — прежнее окно на tkinter
            from happsplit_win import gui
            gui.main()
        else:
            sys.exit(window.run_with_tray(WindowsBackend()))


if __name__ == "__main__":
    main()
