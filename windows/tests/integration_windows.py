"""Проверка на настоящей Windows (CI, от администратора): правила брандмауэра и маршруты
действительно создаются и снимаются. Туннеля на раннере нет — kill switch блокирует на всех интерфейсах."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from happsplit_win import config as C  # noqa: E402
from happsplit_win import system as S  # noqa: E402

tmp = tempfile.mkdtemp()
C.CFG, C.STATE, C.STATUS = (os.path.join(tmp, n) for n in ("config.json", "state.json", "status.json"))
notepad = os.path.join(os.environ["SystemRoot"], "System32", "notepad.exe")
cfg = C.validate({"apps": [{"path": notepad, "route": "vpn", "killswitch": True}],
                  "hosts": ["203.0.113.7", "198.51.100.0/24"]})

net = S.get_network(cfg)
print("network:", json.dumps(net, ensure_ascii=False))
assert net["phys"], "физический интерфейс не найден"

st = S.sync(cfg)
print("status:", st)
rules = S.ps_json("Get-NetFirewallRule -Group 'HappSplit' | Select-Object DisplayName, Action, Direction | "
                  "ConvertTo-Json -Compress")
print("rules:", rules)
assert len(rules) == 1 and rules[0]["DisplayName"].startswith("HappSplit KS")
app = S.ps_json("Get-NetFirewallRule -Group 'HappSplit' | Get-NetFirewallApplicationFilter | "
                "Select-Object Program | ConvertTo-Json -Compress")
assert app[0]["Program"].lower() == notepad.lower(), app
routes = S.ps_json("Get-NetRoute -DestinationPrefix '203.0.113.7/32','198.51.100.0/24' -ErrorAction SilentlyContinue | "
                   "Select-Object DestinationPrefix, NextHop | ConvertTo-Json -Compress")
print("routes:", routes)
assert {r["DestinationPrefix"] for r in routes} == {"203.0.113.7/32", "198.51.100.0/24"}

# повторный sync ничего не меняет, смена конфига заменяет правила без дублей
S.sync(cfg)
cfg2 = C.validate(dict(cfg, hosts=["203.0.113.7"]))
S.sync(cfg2)
assert len(S.ps_json("Get-NetFirewallRule -Group 'HappSplit' | Select-Object Name | ConvertTo-Json -Compress")) == 1
assert not S.ps_json("Get-NetRoute -DestinationPrefix '198.51.100.0/24' -ErrorAction SilentlyContinue | "
                     "Select-Object DestinationPrefix | ConvertTo-Json -Compress")

S.off()
assert not S.ps_json("Get-NetFirewallRule -Group 'HappSplit' -ErrorAction SilentlyContinue | "
                     "Select-Object Name | ConvertTo-Json -Compress")
assert not S.ps_json("Get-NetRoute -DestinationPrefix '203.0.113.7/32' -ErrorAction SilentlyContinue | "
                     "Select-Object DestinationPrefix | ConvertTo-Json -Compress")

# драйвер: открыть и закрыть хэндл WinDivert
try:
    import pydivert
    with pydivert.WinDivert("false"):
        pass
    print("WinDivert: OK")
except Exception as e:  # noqa: BLE001
    print("WinDivert недоступен:", e)
    if os.environ.get("REQUIRE_WINDIVERT"):
        raise
print("INTEGRATION OK")
subprocess.run(["cmd", "/c", "exit 0"])
