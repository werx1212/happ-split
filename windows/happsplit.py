"""Happ Split для Windows — точка входа.

  HappSplit.exe              окно настройки
  HappSplit.exe --service    фоновая служба (запускается задачей планировщика от SYSTEM)
  HappSplit.exe --apply      применить сохранённый конфиг один раз
  HappSplit.exe --off        снять все правила
  HappSplit.exe --uninstall  снять правила и удалить фоновую задачу
"""
import sys

from happsplit_win import config as C
from happsplit_win import system as S


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--service":
        S.service_loop()
    elif arg == "--apply":
        print(S.sync(C.load_cfg()))
    elif arg == "--off":
        S.off()
    elif arg == "--uninstall":
        S.remove_task()
        S.off()
        import shutil
        shutil.rmtree(C.PROGRAM_DIR, ignore_errors=True)
    else:
        from happsplit_win import gui
        gui.main()


if __name__ == "__main__":
    main()
