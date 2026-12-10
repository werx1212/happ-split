"""Замена собственного .exe новой версией (окно уже запущено от администратора).

Работающий .exe нельзя перезаписать, но можно переименовать: текущий становится .old, на его место
кладётся новый. Задачи планировщика указывают на тот же путь, поэтому фоновую службу достаточно
перезапустить. .old удаляется при следующем запуске.
"""
import os
import shutil
import subprocess
import sys

from happsplit_ui import sigcheck

CREATE_NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def current_exe():
    return sys.executable if getattr(sys, "frozen", False) else None


def cleanup_old():
    exe = current_exe()
    if exe and os.path.exists(exe + ".old"):
        try:
            os.remove(exe + ".old")
        except OSError:
            pass  # старая служба ещё не закрылась — удалим в следующий раз


def install(folder, path):
    exe = current_exe()
    if not exe:
        raise RuntimeError("обновление ставится только в собранной версии (.exe)")
    with open(os.path.join(folder, sigcheck.SUMS), "rb") as f:
        sums_b = f.read()
    with open(os.path.join(folder, sigcheck.SIG), encoding="ascii", errors="replace") as f:
        sums = sigcheck.verified_sums(sums_b, f.read())
    sigcheck.check_file(path, os.path.basename(path), sums)  # ещё раз, прямо перед заменой
    new = exe + ".new"
    shutil.copyfile(path, new)
    old = exe + ".old"
    if os.path.exists(old):
        try:
            os.remove(old)
        except OSError:
            os.replace(old, old + str(os.getpid()))
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)  # вернуть как было
        raise
    from . import system as S
    for args in (["/End", "/TN", S.TASK], ["/Run", "/TN", S.TASK]):
        subprocess.run(["schtasks"] + args, capture_output=True, creationflags=CREATE_NO_WINDOW)


def restart():
    exe = current_exe()
    if exe:
        subprocess.Popen([exe] + sys.argv[1:], creationflags=DETACHED, close_fds=True)
