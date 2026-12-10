"""Правила nft, маршрутизация, DNS через VPN и служба happsplitd в изолированном сетевом окружении.

Запуск: sudo python3 linux/tests/netns_rules.py  (или без sudo — через user namespace).
Сам перезапускается внутри `unshare -n`, поэтому сеть машины не трогает.
"""
import os
import socket
import struct
import subprocess as sp
import sys
import tempfile
import threading
import time

if os.environ.get("HAPPSPLIT_NETNS") != "1":
    os.environ["HAPPSPLIT_NETNS"] = "1"
    cmd = ["unshare", "-n"] if os.geteuid() == 0 else ["unshare", "-rn"]
    sys.exit(sp.call(cmd + [sys.executable, os.path.abspath(__file__)]))

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import happsplitd as d  # noqa: E402
import helper as h  # noqa: E402

tmp = tempfile.mkdtemp()
h.STATE, h.RUN, h.CFG = tmp + "/state", tmp + "/run", tmp + "/config.json"


def sh(c, check=True):
    r = sp.run(c, shell=True, text=True, capture_output=True)
    if check and r.returncode:
        raise RuntimeError(f"{c}: {r.stderr}")
    return r.stdout


for c in ["ip link set lo up", "ip addr add 127.0.0.53/8 dev lo",
          "ip link add wlan0 type dummy", "ip link set wlan0 up", "ip addr add 192.168.1.72/24 dev wlan0",
          "ip route add default via 192.168.1.254 dev wlan0 metric 600",
          "ip link add happ-xray type dummy", "ip link set happ-xray up", "ip addr add 172.19.0.1/30 dev happ-xray",
          "ip route add default dev happ-xray metric 1"]:
    sh(c)

h.uid = lambda name: os.geteuid()  # «резолвер» = этот процесс
cfg = h.validate({"mode": "direct", "dns_vpn": True, "hosts": ["*.example.com", "10.9.0.0/16"],
                  "vpn_hosts": ["*.youtube.com", "5.6.7.0/24"]})
h.save_json(h.CFG, cfg)
wan, gw = h.detect_wan("happ-xray")
assert (wan, gw) == ("wlan0", "192.168.1.254"), (wan, gw)
script = h.render(cfg, wan, h.resolve_hosts(cfg["hosts"], offline=True),
                  h.resolve_hosts(cfg["vpn_hosts"], offline=True, cache_name="resolved_vpn.json"))
h.nft_apply(script)
h.nft_apply(script)
h.routing_on(wan, gw)
h.routing_on(wan, gw)
assert sh("ip rule").count("fwmark 0x100") == 1

sh("nft add table inet t")
sh("nft add chain inet t p '{ type filter hook postrouting priority 300; }'")
for rule in ['oifname "happ-xray" ip daddr 1.1.1.1 udp dport 53 counter',
             'oifname "wlan0" ip daddr 8.8.8.8 udp dport 9 counter',
             'oifname "wlan0" ip daddr 93.184.1.1 udp dport 9 counter',
             'oifname "happ-xray" ip daddr 93.184.1.1 udp dport 9 counter',
             # сайты «через VPN» в режиме «всё напрямую» -> в туннель
             'oifname "happ-xray" ip daddr 5.6.7.8 udp dport 9 counter',
             'oifname "happ-xray" ip daddr 9.9.9.9 udp dport 9 counter',
             'oifname "wlan0" ip daddr 9.9.9.9 udp dport 9 counter']:
    sh(f"nft add rule inet t p {rule}")

threading.Thread(target=d.main, daemon=True).start()
time.sleep(1.5)


def send(ip, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(b"x", (ip, port))
    s.close()


def dns_response(qname, ip, ttl=60):
    q = b"".join(bytes([len(x)]) + x.encode() for x in qname.split(".")) + b"\0"
    return (struct.pack("!HHHHHH", 1, 0x8180, 1, 1, 0, 0) + q + struct.pack("!HH", 1, 1)
            + b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, ttl, 4) + socket.inet_aton(ip))


send("77.88.8.8", 53)          # DNS резолвера -> 1.1.1.1 через туннель
send("8.8.8.8", 9)             # режим «напрямую» -> wlan0
srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
srv.bind(("127.0.0.53", 53))
cl = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
cl.bind(("127.0.0.1", 5555))
srv.sendto(dns_response("www.example.com", "93.184.1.1"), ("127.0.0.1", 5555))
time.sleep(1.5)
assert "93.184.1.1" in sh("nft list set ip happsplit dyn_hosts"), "happsplitd не добавил IP"
srv.sendto(dns_response("m.youtube.com", "9.9.9.9"), ("127.0.0.1", 5555))
time.sleep(1.5)
assert "9.9.9.9" in sh("nft list set ip happsplit dyn_vpn_hosts"), "happsplitd не добавил IP сайта через VPN"
assert "9.9.9.9" not in sh("nft list set ip happsplit dyn_hosts")
send("5.6.7.8", 9)
send("9.9.9.9", 9)
send("93.184.1.1", 9)

out = sh("nft list chain inet t p")
print(out)


def count(rule_part):
    line = next(x for x in out.splitlines() if rule_part in x)
    return int(line.split("packets ")[1].split()[0])


assert count('"happ-xray" ip daddr 1.1.1.1') == 1, "DNS не ушёл в туннель"
assert count('"wlan0" ip daddr 8.8.8.8') == 1, "«напрямую» не ушло в wlan0"
assert count('"happ-xray" ip daddr 5.6.7.8') == 1, "подсеть «через VPN» не ушла в туннель"
assert count('"happ-xray" ip daddr 9.9.9.9') == 1, "поддомен «через VPN» не ушёл в туннель"
assert count('"wlan0" ip daddr 9.9.9.9') == 0
assert count('"wlan0" ip daddr 93.184.1.1') == 1, "поддомен «напрямую» не ушёл в wlan0"
time.sleep(5.5)
assert os.path.exists(h.RUN + "/stats.json")

h.rules_off()
assert "fwmark" not in sh("ip rule")
print("NETNS OK")
