"""Маршрут по ячейке systemd (cgroup): программа в happsplitdirect.slice идёт мимо туннеля.

Запуск (нужен пользовательский systemd, root не нужен):
    systemd-run --user --scope --quiet --slice=happsplitdirect.slice -- unshare -rn python3 linux/tests/netns_cgroup.py
"""
import os
import socket
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import helper as h  # noqa: E402

with open("/proc/self/cgroup") as f:
    assert "/happsplitdirect.slice/" in f.read(), "запустите внутри happsplitdirect.slice (см. docstring)"

tmp = tempfile.mkdtemp()
h.STATE = tmp


def sh(c):
    r = sp.run(c, shell=True, text=True, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"{c}: {r.stderr}")
    return r.stdout


for c in ["ip link set lo up", "ip link add wlan0 type dummy", "ip link set wlan0 up",
          "ip addr add 192.168.1.72/24 dev wlan0", "ip route add default via 192.168.1.254 dev wlan0 metric 600",
          "ip link add happ-xray type dummy", "ip link set happ-xray up", "ip addr add 172.19.0.1/30 dev happ-xray",
          "ip route add default dev happ-xray metric 1"]:
    sh(c)

cfg = h.validate({"mode": "vpn", "dns_vpn": False, "apps": []})
h.nft_apply(h.render(cfg, "wlan0", set()))
h.routing_on("wlan0", "192.168.1.254")
assert h.sync_cgroups(force=True) >= 1, "ячейка не попала в наборы nft"
assert "happsplitdirect.slice" in sh("nft list set ip happsplit cg_vpndirect_4")

sh("nft add table inet t")
sh("nft add chain inet t p '{ type filter hook postrouting priority 300; }'")
sh('nft add rule inet t p oifname "wlan0" ip daddr 8.8.8.8 counter')
sh('nft add rule inet t p oifname "happ-xray" ip daddr 8.8.8.8 counter')
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(b"x", ("8.8.8.8", 9))
s.close()
out = sh("nft list chain inet t p")
print(out)
wlan = int(next(x for x in out.splitlines() if '"wlan0"' in x).split("packets ")[1].split()[0])
assert wlan == 1, "трафик программы из ячейки «напрямую» не ушёл в wlan0"
print("CGROUP OK")
