"""«Только с VPN» на настоящей Windows (CI, от администратора).

Нужен собранный dist/HappSplit-Launch.exe. Проверяем на PING.EXE:
туннеля нет — запуск блокируется; туннель есть — программа запускается в обход IFEO;
программа не из списка — запускается как обычно; после снятия фильтра IFEO чист.
"""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from happsplit_win import config as C  # noqa: E402
from happsplit_win import ifeo  # noqa: E402

launcher = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "dist", "HappSplit-Launch.exe"))
assert os.path.isfile(launcher), launcher
ping = os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE")
log = os.path.join(tempfile.mkdtemp(), "launch.log")
env = dict(os.environ, HAPPSPLIT_NO_UI="1", HAPPSPLIT_NO_UI_LOG=log)


def run_ping():
    open(log, "w").close()
    r = subprocess.run([ping, "-n", "1", "127.0.0.1"], env=env, capture_output=True, timeout=60)
    time.sleep(0.5)
    return r.returncode, open(log, encoding="utf-8").read()


def status(up):
    C.save_json(C.STATUS, {"time": time.time(), "tun_up": up})


C.save_json(C.CFG, C.validate({"apps": [{"path": ping, "require_vpn": True, "name": "Ping"}]}))
ifeo.register(ping, launcher)
try:
    status(False)
    rc, out = run_ping()
    print("без VPN:", rc, out)
    assert rc == 1 and "Нельзя открыть «Ping» без VPN" in out

    status(True)
    rc, out = run_ping()
    print("с VPN:", rc, out)
    assert rc == 0 and "запущено" in out, out

    C.save_json(C.CFG, C.validate({"apps": []}))
    rc, out = run_ping()
    print("не из списка:", rc, out)
    assert rc == 0 and "запущено" in out, out
finally:
    ifeo.unregister(ping)
    for p in (C.CFG, C.STATUS):
        try:
            os.remove(p)
        except OSError:
            pass

import winreg  # noqa: E402
try:
    winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ifeo.IFEO + r"\PING.EXE\HappSplit")
    raise AssertionError("фильтр IFEO не удалён")
except FileNotFoundError:
    pass
rc = subprocess.run([ping, "-n", "1", "127.0.0.1"], capture_output=True, timeout=30).returncode
assert rc == 0
print("LAUNCHER OK")
