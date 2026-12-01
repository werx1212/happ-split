"""Регистрация запускателя «только с VPN» через Image File Execution Options (IFEO).

Для каждой программы с галочкой создаётся фильтр по полному пути (UseFilter, Windows 10+):
HKLM\\...\\Image File Execution Options\\<имя.exe>\\HappSplit  FilterFullPath=<путь>, Debugger=<запускатель>.
Тогда при запуске именно этого файла Windows вместо него запускает HappSplit-Launch.exe,
а одноимённые программы в других папках не затрагиваются. Чужие ключи IFEO не трогаются.
"""
import ntpath

IFEO = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
SUB = "HappSplit"


def _winreg():
    import winreg
    return winreg


def _open(path, write=False):
    w = _winreg()
    access = (w.KEY_READ | w.KEY_WRITE) if write else w.KEY_READ
    return w.OpenKey(w.HKEY_LOCAL_MACHINE, path, 0, access | w.KEY_WOW64_64KEY)


def register(exe_path, launcher):
    w = _winreg()
    name = ntpath.basename(exe_path)
    base = f"{IFEO}\\{name}"
    k = w.CreateKeyEx(w.HKEY_LOCAL_MACHINE, base, 0, w.KEY_ALL_ACCESS | w.KEY_WOW64_64KEY)
    try:
        try:
            w.QueryValueEx(k, "UseFilter")
            ours_flag = False
        except FileNotFoundError:
            w.SetValueEx(k, "UseFilter", 0, w.REG_DWORD, 1)
            ours_flag = True
        sk = w.CreateKeyEx(k, SUB, 0, w.KEY_ALL_ACCESS | w.KEY_WOW64_64KEY)
        w.SetValueEx(sk, "FilterFullPath", 0, w.REG_SZ, exe_path)
        w.SetValueEx(sk, "Debugger", 0, w.REG_SZ, f'"{launcher}"')
        if ours_flag:
            w.SetValueEx(sk, "HappSplitSetUseFilter", 0, w.REG_DWORD, 1)
        w.CloseKey(sk)
    finally:
        w.CloseKey(k)


def unregister(exe_path):
    w = _winreg()
    name = ntpath.basename(exe_path)
    base = f"{IFEO}\\{name}"
    try:
        k = _open(base, write=True)
    except FileNotFoundError:
        return
    try:
        ours_flag = False
        try:
            sk = _open(f"{base}\\{SUB}")
            ours_flag = bool(w.QueryValueEx(sk, "HappSplitSetUseFilter")[0])
            w.CloseKey(sk)
        except FileNotFoundError:
            pass
        try:
            w.DeleteKeyEx(k, SUB, w.KEY_WOW64_64KEY, 0)
        except FileNotFoundError:
            pass
        # UseFilter снимаем, только если ставили сами и других фильтров не осталось
        if ours_flag and w.QueryInfoKey(k)[0] == 0:
            try:
                w.DeleteValue(k, "UseFilter")
            except FileNotFoundError:
                pass
        empty = w.QueryInfoKey(k)[0] == 0 and w.QueryInfoKey(k)[1] == 0
    finally:
        w.CloseKey(k)
    if empty:
        try:
            w.DeleteKeyEx(w.HKEY_LOCAL_MACHINE, base, w.KEY_WOW64_64KEY, 0)
        except OSError:
            pass


def sync(cfg, registered, launcher):
    """registered: пути, которые мы регистрировали раньше. -> новый список."""
    want = {a["path"] for a in cfg["apps"] if a.get("require_vpn")} if cfg["enabled"] else set()
    for p in sorted(set(registered) - want):
        unregister(p)
    for p in sorted(want):
        register(p, launcher)
    return sorted(want)
