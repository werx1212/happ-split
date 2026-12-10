#!/usr/bin/env python3
"""happsplitd — фоновая служба Happ Split (root).

1. Слушает DNS-ответы (UDP, порт 53) и, если спрашивали домен из «Хостов напрямую»
   (или из «Сайтов через VPN»), сразу добавляет его IP в nft-набор dyn_hosts (dyn_vpn_hosts)
   на время TTL. Так работают поддомены
   (*.example.com) и сервисы, у которых IP часто меняются.
   Браузеры со своим DNS-over-HTTPS эти ответы не показывают — для них остаётся
   обычное переразрешение раз в 2 минуты.
2. Раз в 5 секунд пишет статистику в /run/happsplit/stats.json для окна и трея.
"""
import ctypes
import json
import os
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper as h  # noqa: E402

ETH_P_IP = 0x0800
PACKET_OUTGOING = 4
SO_ATTACH_FILTER = 26
MIN_TTL, MAX_TTL = 300, 86400

# классический BPF: пропускать только UDP с исходным портом 53 (пакет начинается с IP-заголовка)
BPF = [
    (0x30, 0, 0, 9),        # ldb [9]          протокол
    (0x15, 0, 6, 17),       # jeq #17          UDP? иначе drop
    (0x28, 0, 0, 6),        # ldh [6]          флаги/смещение фрагмента
    (0x45, 4, 0, 0x1fff),   # jset #0x1fff     фрагмент -> drop
    (0xb1, 0, 0, 0),        # ldxb 4*([0]&0xf) длина IP-заголовка
    (0x48, 0, 0, 0),        # ldh [x+0]        исходный порт
    (0x15, 0, 1, 53),       # jeq #53
    (0x06, 0, 0, 0x40000),  # ret: принять
    (0x06, 0, 0, 0),        # ret: отбросить
]


def attach_bpf(sock):
    prog = b"".join(struct.pack("HBBI", *ins) for ins in BPF)
    buf = ctypes.create_string_buffer(prog)
    fprog = struct.pack("HL", len(BPF), ctypes.addressof(buf))
    sock.setsockopt(socket.SOL_SOCKET, SO_ATTACH_FILTER, fprog)
    return buf  # держим ссылку, пока жив сокет


def read_name(buf, off, depth=0):
    """Имя из DNS-сообщения (со сжатием). -> (имя, смещение после имени)."""
    labels, end = [], None
    for _ in range(128):
        if off >= len(buf):
            raise ValueError("обрезано")
        n = buf[off]
        if n == 0:
            off += 1
            break
        if n & 0xC0 == 0xC0:
            if off + 1 >= len(buf) or depth > 10:
                raise ValueError("плохой указатель")
            ptr = ((n & 0x3F) << 8) | buf[off + 1]
            if end is None:
                end = off + 2
            off = ptr
            depth += 1
            continue
        if n & 0xC0:
            raise ValueError("плохая метка")
        labels.append(buf[off + 1:off + 1 + n].decode("ascii", "replace").lower())
        off += 1 + n
    else:
        raise ValueError("слишком длинное имя")
    return ".".join(labels), (end if end is not None else off)


def parse_dns(msg):
    """-> (имя из вопроса, [(ip, ttl), ...]) или None."""
    if len(msg) < 12:
        return None
    _id, flags, qd, an, _ns, _ar = struct.unpack("!HHHHHH", msg[:12])
    if not flags & 0x8000 or flags & 0x000F or qd != 1 or an == 0:
        return None  # не ответ, ошибка или нет записей
    qname, off = read_name(msg, 12)
    off += 4
    out = []
    for _ in range(min(an, 64)):
        _name, off = read_name(msg, off)
        if off + 10 > len(msg):
            break
        rtype, rclass, ttl, rdlen = struct.unpack("!HHIH", msg[off:off + 10])
        off += 10
        if rtype == 1 and rclass == 1 and rdlen == 4 and off + 4 <= len(msg):
            out.append((socket.inet_ntoa(msg[off:off + 4]), ttl))
        off += rdlen
    return qname, out


def udp_payload(pkt):
    if len(pkt) < 20 or pkt[0] >> 4 != 4:
        return None
    ihl = (pkt[0] & 0x0F) * 4
    if pkt[9] != 17 or len(pkt) < ihl + 8:
        return None
    sport = struct.unpack("!H", pkt[ihl:ihl + 2])[0]
    return pkt[ihl + 8:] if sport == 53 else None


class Matcher:
    def __init__(self):
        self.mtime = None
        self.exact, self.suffix, self.enabled = set(), set(), False
        self.vpn_exact, self.vpn_suffix = set(), set()
        self.tun = "happ-xray"

    def reload(self):
        try:
            mtime = os.stat(h.CFG).st_mtime
        except OSError:
            mtime = 0
        if mtime == self.mtime:
            return
        self.mtime = mtime
        try:
            cfg = h.validate(h.load_json(h.CFG, h.DEFAULT_CFG))
        except (ValueError, KeyError, TypeError, AttributeError):
            return
        self.enabled = cfg["enabled"]
        self.tun = cfg["tun"]
        self.exact, self.suffix = self._split(cfg["hosts"])
        self.vpn_exact, self.vpn_suffix = self._split(cfg.get("vpn_hosts", []))

    @staticmethod
    def _split(hosts):
        return ({x for x in hosts if not x.startswith("*.") and not x[0].isdigit()},
                {x[2:] for x in hosts if x.startswith("*.")})

    @staticmethod
    def _hit(name, exact, suffix):
        if name in exact or name in suffix:
            return True
        parts = name.split(".")
        return any(".".join(parts[i:]) in suffix for i in range(1, len(parts) - 1))

    def match(self, name):
        """-> набор nft для IP этого имени (dyn_hosts / dyn_vpn_hosts) или None. «Напрямую» важнее."""
        if not self.enabled:
            return None
        if self._hit(name, self.exact, self.suffix):
            return "dyn_hosts"
        if self._hit(name, self.vpn_exact, self.vpn_suffix):
            return "dyn_vpn_hosts"
        return None


def nft_add(items, set_name="dyn_hosts"):
    elems = ", ".join(f"{ip} timeout {ttl}s" for ip, ttl in items)
    subprocess.run(["nft", f"add element ip happsplit {set_name} {{ " + elems + " }"],
                   capture_output=True, text=True)


def ks_counter():
    r = subprocess.run(["nft", "-j", "list", "counter", "inet", "happsplit_ks", "ks_blocked"],
                       capture_output=True, text=True)
    try:
        for item in json.loads(r.stdout)["nftables"]:
            if "counter" in item:
                return item["counter"]["packets"]
    except (ValueError, KeyError, TypeError):
        pass
    return None


class Traffic:
    """Скорость через туннель и через физический интерфейс за последний час (точка раз в 5 с)."""
    KEEP = 3600

    def __init__(self):
        self.prev = None
        self.points = []
        self.wan = None
        self.wan_checked = 0

    @staticmethod
    def _bytes(iface):
        total = 0
        for k in ("rx_bytes", "tx_bytes"):
            try:
                with open(f"/sys/class/net/{iface}/statistics/{k}") as f:
                    total += int(f.read())
            except (OSError, ValueError):
                return None
        return total

    def sample(self, tun):
        now = time.time()
        if now - self.wan_checked > 60:
            self.wan = h.detect_wan(tun)[0]
            self.wan_checked = now
        cur = (now, self._bytes(tun), self._bytes(self.wan) if self.wan else None)
        if self.prev:
            dt = max(0.5, now - self.prev[0])
            vpn = (cur[1] - self.prev[1]) / dt if cur[1] is not None and self.prev[1] is not None else 0
            wan = (cur[2] - self.prev[2]) / dt if cur[2] is not None and self.prev[2] is not None else 0
            vpn = max(0.0, vpn)
            # через wlan0 идёт и сам туннель (зашифрованный VPN-трафик) — вычитаем его
            direct = max(0.0, wan - vpn * 1.05)
            self.points.append((round(now, 1), round(vpn), round(direct)))
            self.points = [p for p in self.points if now - p[0] <= self.KEEP]
        self.prev = cur
        tmp = h.RUN + "/traffic.json.tmp"
        with open(tmp, "w") as f:
            json.dump(self.points, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, h.RUN + "/traffic.json")


def write_stats(seen):
    now = time.time()
    data = {"time": now, "ks_blocked": ks_counter(),
            "dyn_hosts": sum(1 for exp in seen.values() if exp > now)}
    os.makedirs(h.RUN, mode=0o755, exist_ok=True)
    tmp = h.RUN + "/stats.json.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, h.RUN + "/stats.json")


def main():
    h.need_root()
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(ETH_P_IP))
    keep = attach_bpf(sock)  # noqa: F841
    sock.settimeout(1.0)
    m = Matcher()
    traffic = Traffic()
    seen = {}  # ip -> когда истекает в nft
    last_stats = 0
    last_cg = 0
    while True:
        now = time.time()
        if now - last_cg >= 1:
            # новые ячейки приложений (запуск программы, Flatpak) — в наборы nft за секунду
            last_cg = now
            try:
                h.sync_cgroups()
            except Exception:  # noqa: BLE001 — служба не должна падать
                pass
        if now - last_stats >= 5:
            m.reload()
            write_stats(seen)
            try:
                traffic.sample(m.tun)
            except OSError:
                pass
            seen = {ip: exp for ip, exp in seen.items() if exp > now}
            last_stats = now
        try:
            pkt, addr = sock.recvfrom(65535)
        except socket.timeout:
            continue
        if addr[2] == PACKET_OUTGOING:
            continue  # на lo каждый пакет виден дважды
        payload = udp_payload(pkt)
        if payload is None:
            continue
        try:
            res = parse_dns(payload)
        except (ValueError, struct.error):
            continue
        target = m.match(res[0]) if res and res[1] else None
        if not target:
            continue
        items = []
        for ip, ttl in res[1]:
            ttl = max(MIN_TTL, min(ttl, MAX_TTL))
            if seen.get((target, ip), 0) < now + 60:  # не дёргаем nft на каждый одинаковый ответ
                seen[(target, ip)] = now + ttl
                items.append((ip, ttl))
        if items:
            nft_add(items, target)


if __name__ == "__main__":
    main()
