"""Режим с драйвером WinDivert (экспериментальный): маршрут «напрямую» для отдельных приложений.

Как работает. Windows отправляет весь трафик в туннель Happ (маршрут по умолчанию). Для нового
соединения, которое ушло в туннель, по локальному порту находим процесс (таблицы TCP/UDP с PID).
Если процесс должен идти напрямую, подменяем адрес источника на адрес физического интерфейса —
Windows (strong host) отправит такой пакет через Wi-Fi/Ethernet. Ответы на физическом интерфейсе
возвращаем обратно: адрес назначения меняем на адрес туннеля и вбрасываем как входящие на туннеле.
Так приложение ничего не замечает.
"""
import ctypes
import ctypes.wintypes as wt
import ipaddress
import logging
import ntpath
import socket
import struct
import threading
import time

from . import config as C
from . import plan as P

log = logging.getLogger("happsplit")

AF_INET = 2
TCP_TABLE_OWNER_PID_ALL = 5
UDP_TABLE_OWNER_PID = 1
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
FLOW_IDLE = {"tcp": 600, "udp": 120}
PRIVATE = [ipaddress.ip_network(n) for n in P.PRIVATE4]


def _is_private(ip):
    a = ipaddress.ip_address(ip)
    return any(a in n for n in PRIVATE)


class Owners:
    """Локальный порт -> путь к программе (по таблицам TCP/UDP Windows)."""

    def __init__(self):
        self.iphlp = ctypes.WinDLL("iphlpapi")
        self.k32 = ctypes.WinDLL("kernel32")
        self.ports = {}   # (proto, port) -> pid
        self.paths = {}   # pid -> (path, когда)

    def _table(self, proto):
        fn = self.iphlp.GetExtendedTcpTable if proto == "tcp" else self.iphlp.GetExtendedUdpTable
        cls = TCP_TABLE_OWNER_PID_ALL if proto == "tcp" else UDP_TABLE_OWNER_PID
        size = wt.DWORD(0)
        fn(None, ctypes.byref(size), False, AF_INET, cls, 0)
        buf = ctypes.create_string_buffer(size.value + 4096)
        size = wt.DWORD(len(buf))
        if fn(buf, ctypes.byref(size), False, AF_INET, cls, 0) != 0:
            return {}
        n = struct.unpack_from("<I", buf, 0)[0]
        row, out = (24, {}) if proto == "tcp" else (12, {})
        for i in range(n):
            off = 4 + i * row
            if proto == "tcp":
                _st, _la, lport, _ra, _rp, pid = struct.unpack_from("<IIIIII", buf, off)
            else:
                _la, lport, pid = struct.unpack_from("<III", buf, off)
            out[socket.ntohs(lport & 0xFFFF)] = pid
        return out

    def path_of(self, proto, port):
        pid = self.ports.get((proto, port))
        if pid is None:
            for p, pid_ in self._table(proto).items():
                self.ports[(proto, p)] = pid_
            pid = self.ports.get((proto, port))
        if not pid:
            return None
        cached = self.paths.get(pid)
        if cached and time.time() - cached[1] < 30:
            return cached[0]
        path = None
        h = self.k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if h:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(len(buf))
            if self.k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                path = buf.value
            self.k32.CloseHandle(h)
        self.paths[pid] = (path, time.time())
        return path

    def forget(self, proto, port):
        self.ports.pop((proto, port), None)


class Router:
    def __init__(self):
        self.lock = threading.Lock()
        self.flows = {}   # (proto, порт источника, удалённый ip, удалённый порт) -> [напрямую?, время]
        self.nat = {}     # (proto, порт, удалённый ip, удалённый порт) -> адрес туннеля
        self.handles = []
        self.threads = []
        self.cfg = None
        self.net = None
        self.owners = None
        self.last_expire = 0
        self.vpn_nets = []

    def load_vpn_nets(self):
        """Адреса сайтов «через VPN» (их разрешает фоновая служба в sync)."""
        nets = []
        for n in C.load_json(C.STATE, {}).get("vpn_nets", []):
            try:
                nets.append(ipaddress.ip_network(n, strict=False))
            except ValueError:
                pass
        self.vpn_nets = nets

    def in_vpn_hosts(self, ip):
        a = ipaddress.ip_address(ip)
        return any(a in n for n in self.vpn_nets)

    # --- управление ---
    def start(self, cfg):
        import pydivert  # noqa: F401 — проверяем, что драйвер доступен
        from . import system as S
        self.owners = Owners()
        self.cfg, self.net = cfg, S.get_network(cfg)
        self.load_vpn_nets()
        self._open()

    def update(self, cfg):
        from . import system as S
        net = S.get_network(cfg)
        changed = (net["tun"], net["phys"]) != (self.net["tun"], self.net["phys"])
        self.cfg = cfg
        self.load_vpn_nets()
        if changed:
            self.stop()
            self.net = net
            self._open()

    def stop(self):
        for h in self.handles:
            try:
                h.close()
            except Exception:  # noqa: BLE001
                pass
        self.handles, self.threads = [], []
        with self.lock:
            self.flows.clear()
            self.nat.clear()

    def _open(self):
        import pydivert
        tun, phys = self.net["tun"], self.net["phys"]
        if tun is None or not phys or not phys.get("ip"):
            log.info("драйвер: нет туннеля или физической сети, жду")
            return
        self.tun_ip = self._iface_ip(tun)
        self.phys_ip = phys["ip"]
        out_f = f"outbound and ip and (tcp or udp) and ifIdx == {int(tun)}"
        in_f = f"inbound and ip and (tcp or udp) and ifIdx == {int(phys['ifindex'])} and ip.DstAddr == {self.phys_ip}"
        for flt, fn in ((out_f, self._outbound), (in_f, self._inbound)):
            h = pydivert.WinDivert(flt)
            h.open()
            t = threading.Thread(target=fn, args=(h,), daemon=True)
            t.start()
            self.handles.append(h)
            self.threads.append(t)
        log.info("драйвер: туннель %s (%s), напрямую через %s (%s)", tun, self.tun_ip, phys["alias"], self.phys_ip)

    def _iface_ip(self, ifindex):
        from . import system as S
        ips = S.ps_json(f"Get-NetIPAddress -InterfaceIndex {int(ifindex)} -AddressFamily IPv4 "
                        "-ErrorAction SilentlyContinue | Select-Object IPAddress | ConvertTo-Json -Compress")
        return ips[0]["IPAddress"] if ips else None

    # --- решение ---
    def wants_direct(self, path):
        if not path:
            return self.cfg["mode"] == "direct"
        low = path.lower()
        if ntpath.basename(low) in C.DENY:
            return False
        for a in self.cfg["apps"]:
            if a["path"].lower() == low:
                return P.effective_route(self.cfg, a) == "direct"
        return self.cfg["mode"] == "direct"

    # --- пакеты ---
    def _outbound(self, h):
        while True:
            try:
                pkt = h.recv()
            except Exception:  # noqa: BLE001 — хэндл закрыт
                return
            try:
                self._handle_out(h, pkt)
            except Exception as e:  # noqa: BLE001
                log.warning("драйвер (исх.): %s", e)
                h.send(pkt)

    def _handle_out(self, h, pkt):
        proto = "tcp" if pkt.tcp else "udp"
        if _is_private(pkt.dst_addr) or pkt.src_addr != self.tun_ip:
            h.send(pkt)
            return
        key = (proto, pkt.src_port, pkt.dst_addr, pkt.dst_port)
        now = time.time()
        with self.lock:
            flow = self.flows.get(key)
        if flow is None:
            new = (proto == "udp") or (pkt.tcp.syn and not pkt.tcp.ack)
            if not new:
                h.send(pkt)  # соединение открыто до запуска — не трогаем
                return
            self.owners.forget(proto, pkt.src_port)
            direct = self.wants_direct(self.owners.path_of(proto, pkt.src_port)) and \
                not self.in_vpn_hosts(pkt.dst_addr)
            flow = [direct, now]
            with self.lock:
                self.flows[key] = flow
                if direct:
                    self.nat[(proto, pkt.src_port, pkt.dst_addr, pkt.dst_port)] = self.tun_ip
        flow[1] = now
        if flow[0]:
            pkt.src_addr = self.phys_ip
            pkt.interface = (int(self.net["phys"]["ifindex"]), 0)
        if proto == "tcp" and (pkt.tcp.fin or pkt.tcp.rst):
            flow[1] = now - FLOW_IDLE["tcp"] + 30  # дать ответам дойти и забыть
        h.send(pkt, recalculate_checksum=True)
        if now - self.last_expire > 60:
            self.last_expire = now
            self._expire(now)

    def _inbound(self, h):
        while True:
            try:
                pkt = h.recv()
            except Exception:  # noqa: BLE001
                return
            try:
                proto = "tcp" if pkt.tcp else "udp"
                with self.lock:
                    tun_ip = self.nat.get((proto, pkt.dst_port, pkt.src_addr, pkt.src_port))
                if tun_ip:
                    pkt.dst_addr = tun_ip
                    pkt.interface = (int(self.net["tun"]), 0)
                h.send(pkt, recalculate_checksum=True)
            except Exception as e:  # noqa: BLE001
                log.warning("драйвер (вх.): %s", e)

    def _expire(self, now):
        with self.lock:
            for key, (_direct, t) in list(self.flows.items()):
                if now - t > FLOW_IDLE[key[0]]:
                    self.flows.pop(key, None)
                    self.nat.pop(key, None)
