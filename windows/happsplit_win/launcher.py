"""HappSplit-Launch.exe — запускатель приложений «только с VPN» (обычные права, без окна).

Windows запускает его вместо программы (IFEO): «HappSplit-Launch.exe "C:\\путь\\app.exe" аргументы».
- Туннеля Happ нет — окно «Нельзя открыть без VPN», программа не запускается.
- Туннель есть — запускаем программу (в обход IFEO) и следим за ней: если VPN выключится,
  спрашиваем, закрыть ли её. Интернет у неё к этому моменту уже отрезан kill switch'ем.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import time

from . import config as C

DEBUG_ONLY_THIS_PROCESS = 0x00000002
CREATE_UNICODE_ENVIRONMENT = 0x00000400
MB_OK, MB_YESNO, MB_ICONERROR, MB_ICONWARNING, MB_TOPMOST, IDYES = 0, 4, 0x10, 0x30, 0x40000, 6
STATUS_FRESH = 30
CHECK_EVERY = 5


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD),
                ("dwThreadId", wt.DWORD)]


def no_ui():
    return os.environ.get("HAPPSPLIT_NO_UI") == "1"  # для автотестов


def log(text):
    path = os.environ.get("HAPPSPLIT_NO_UI_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text.replace("\n", " ") + "\n")


def message(text, title="Happ Split", flags=MB_OK | MB_ICONERROR):
    if no_ui():
        log(f"{title}: {text}")
        return IDYES if flags & MB_YESNO else MB_OK
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags | MB_TOPMOST)


def target_command_line():
    """Исходная командная строка программы: всё после пути к самому запускателю."""
    raw = ctypes.windll.kernel32.GetCommandLineW
    raw.restype = wt.LPCWSTR
    line = raw().lstrip()
    if line.startswith('"'):
        end = line.find('"', 1)
        rest = line[end + 1:] if end != -1 else ""
    else:
        parts = line.split(None, 1)
        rest = parts[1] if len(parts) > 1 else ""
    return rest.lstrip()


def first_arg(cmdline):
    argc = ctypes.c_int()
    fn = ctypes.windll.shell32.CommandLineToArgvW
    fn.restype = ctypes.POINTER(wt.LPWSTR)
    argv = fn(cmdline, ctypes.byref(argc))
    try:
        return argv[0] if argc.value else ""
    finally:
        ctypes.windll.kernel32.LocalFree(argv)


def start_bypassing_ifeo(cmdline):
    """Запустить программу так, чтобы Windows не перенаправила её снова на нас.

    Процесс, созданный под отладчиком (DEBUG_ONLY_THIS_PROCESS), IFEO не перехватывает;
    сразу отсоединяемся, и программа работает как обычно. -> (pid, дескриптор процесса).
    """
    k32 = ctypes.windll.kernel32
    # защита от зацикливания: если обход IFEO не сработал, следующий запускатель увидит эту метку
    os.environ["HAPPSPLIT_LAUNCHED"] = first_arg(cmdline).lower()
    si = STARTUPINFO()
    si.cb = ctypes.sizeof(si)
    pi = PROCESS_INFORMATION()
    buf = ctypes.create_unicode_buffer(cmdline)
    ok = k32.CreateProcessW(None, buf, None, None, False, DEBUG_ONLY_THIS_PROCESS | CREATE_UNICODE_ENVIRONMENT,
                            None, None, ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        raise OSError(ctypes.get_last_error() or k32.GetLastError(), "CreateProcess не удался")
    k32.DebugSetProcessKillOnExit(False)
    k32.DebugActiveProcessStop(pi.dwProcessId)
    k32.CloseHandle(pi.hThread)
    log(f"запущено: {first_arg(cmdline)}")
    return pi.dwProcessId, pi.hProcess


def tunnel_up(cfg):
    st = C.load_json(C.STATUS, {})
    if st and time.time() - st.get("time", 0) < STATUS_FRESH:
        return bool(st.get("tun_up"))
    # фоновая задача не обновляла статус — спрашиваем Windows сами
    from . import system as S
    try:
        return S.get_network(cfg)["tun"] is not None
    except Exception:  # noqa: BLE001
        return False


def find_app(cfg, path):
    low = path.lower()
    return next((a for a in cfg["apps"] if a["path"].lower() == low), None)


def wait_and_watch(cfg, app, pid, hproc):
    k32 = ctypes.windll.kernel32
    was_up = True
    while k32.WaitForSingleObject(hproc, CHECK_EVERY * 1000) != 0:  # 0 = процесс завершился
        up = tunnel_up(cfg)
        if was_up and not up:
            r = message(f"VPN выключился.\n\n«{app['name']}» работает только с VPN, сейчас у неё нет интернета.\n\n"
                        "Закрыть приложение?", flags=MB_YESNO | MB_ICONWARNING)
            if r == IDYES:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                               creationflags=0x08000000)
                break
        was_up = up
    k32.CloseHandle(hproc)


def main():
    cmdline = target_command_line()
    if not cmdline:
        message("HappSplit-Launch.exe запускается Windows автоматически для приложений «только с VPN».",
                flags=MB_OK | MB_ICONWARNING)
        return 2
    path = first_arg(cmdline)
    if os.environ.get("HAPPSPLIT_LAUNCHED") == path.lower():
        message(f"Не удалось запустить {path}: Windows снова передала запуск в Happ Split.\n"
                "Снимите «Только с VPN» у этого приложения и сообщите о проблеме.")
        return 3
    cfg = C.load_cfg()
    app = find_app(cfg, path) if cfg["enabled"] else None
    if app is None or not app.get("require_vpn"):
        start_bypassing_ifeo(cmdline)  # не наше приложение или функция выключена — просто запускаем
        return 0
    if not tunnel_up(cfg):
        message(f"Нельзя открыть «{app['name']}» без VPN.\n\n"
                "Сначала включите VPN в Happ, затем откройте приложение снова.\n\n"
                "В Happ Split для этого приложения включено «Только с VPN». "
                "Изменить это можно в настройках Happ Split.")
        return 1
    pid, hproc = start_bypassing_ifeo(cmdline)
    wait_and_watch(cfg, app, pid, hproc)
    return 0

