"""Хелпер Happ Split (root, запускает launchd как org.happsplit.helper).

Держит sing-box в TUN-режиме, следит за Happ (жив ли его SOCKS-порт и какой он) и
перезапускает sing-box, когда Happ включился или выключился. Окно общается с хелпером через
сокет /var/run/happsplit.sock строками JSON; команды принимаются только от root и
администраторов этого Mac.

  org.happsplit.helper serve    служба (так запускает launchd)
  org.happsplit.helper off      выключить правила (через службу)
  org.happsplit.helper status   состояние
"""
import grp
import http.client
import json
import os
import pwd
import re
import secrets
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time

from . import config as C
from . import singbox as B

CHECK_EVERY = 3        # с. проверка Happ и sing-box
AUTO_EVERY = 10        # с. проверка сети для автопрофилей
TRAFFIC_EVERY = 10     # с. точка графика
HISTORY = 3600         # с. сколько хранить график
CLASH_PORT = 9095
SOL_LOCAL, LOCAL_PEERCRED = 0, 0x001
ADMIN_GID = 80
IP_CHECK_HOSTS = ("www.cloudflare.com", "cloudflare-dns.com")


def log(msg):
    sys.stderr.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    sys.stderr.flush()


def run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------- поиск Happ ----------

def socks_ok(host, port, timeout=1.5):
    """Отвечает ли на порту SOCKS5 (приветствие без пароля)."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.sendall(b"\x05\x01\x00")
            return s.recv(2) == b"\x05\x00"
    except OSError:
        return False


def parse_lsof(text):
    """Вывод `lsof -nP -iTCP -sTCP:LISTEN -Fpcn` -> [(pid, команда, порт)]."""
    out, pid, cmd = [], None, ""
    for line in text.splitlines():
        if not line:
            continue
        tag, val = line[0], line[1:]
        if tag == "p":
            pid, cmd = int(val), ""
        elif tag == "c":
            cmd = val
        elif tag == "n" and pid is not None:
            m = re.search(r"^(\*|127\.0\.0\.1|\[::1\]|\[::\]|0\.0\.0\.0|localhost):(\d+)$", val)
            if m:
                out.append((pid, cmd, int(m.group(2))))
    return out


def proc_path(pid):
    return run(["ps", "-o", "comm=", "-p", str(pid)]).strip()


def is_happ(path, cmd):
    return "/Happ.app/" in path or cmd.lower() == "happ"


def happ_ports():
    """Порты, которые слушает Happ (или его ядро внутри Happ.app)."""
    ports = []
    for pid, cmd, port in parse_lsof(run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpcn"])):
        if port not in ports and is_happ(proc_path(pid), cmd):
            ports.append(port)
    return sorted(ports)


def find_socks(cfg):
    """-> порт SOCKS Happ или None. Ручной порт из настроек главнее автоопределения."""
    host = cfg["socks_host"]
    if cfg["socks_port"]:
        return cfg["socks_port"] if socks_ok(host, cfg["socks_port"]) else None
    candidates = happ_ports()
    # сначала привычные порты xray-клиентов
    candidates.sort(key=lambda p: (p not in (10808, 10809, 2080, 1080, 7890), p))
    for port in candidates:
        if socks_ok(host, port):
            return port
    return None


# ---------- проверка IP ----------

def _socks_connect(proxy, host, port, timeout=8):
    s = socket.create_connection(proxy, timeout=timeout)
    s.sendall(b"\x05\x01\x00")
    if s.recv(2) != b"\x05\x00":
        s.close()
        raise OSError("SOCKS не принял подключение")
    h = host.encode()
    s.sendall(b"\x05\x01\x00\x03" + bytes([len(h)]) + h + struct.pack(">H", port))
    rep = s.recv(4)
    if len(rep) < 4 or rep[1] != 0:
        s.close()
        raise OSError("SOCKS отказал в соединении")
    rest = {1: 6, 4: 18}.get(rep[3])
    if rest is None:
        rest = s.recv(1)[0] + 2
    s.recv(rest)
    return s


def trace(proxy=None):
    """Внешний IP через трассировку Cloudflare (её Happ не пускает напрямую, в отличие от ipinfo.io)."""
    err = None
    ctx = ssl.create_default_context()
    for host in IP_CHECK_HOSTS:
        try:
            raw = _socks_connect(proxy, host, 443) if proxy else socket.create_connection((host, 443), timeout=8)
            with ctx.wrap_socket(raw, server_hostname=host) as s:
                s.sendall(f"GET /cdn-cgi/trace HTTP/1.0\r\nHost: {host}\r\nUser-Agent: happsplit-check\r\n\r\n".encode())
                data = b""
                while len(data) < 65536:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            body = data.split(b"\r\n\r\n", 1)[-1].decode(errors="replace")
            kv = dict(x.split("=", 1) for x in body.splitlines() if "=" in x)
            if kv.get("ip"):
                return {"ip": kv["ip"], "country": kv.get("loc")}
        except (OSError, ValueError, IndexError) as e:
            err = e
    return {"error": f"не удалось ({err})"}


# ---------- система ----------

def primary_interface():
    out = _scutil("show State:/Network/Global/IPv4")
    m = re.search(r"PrimaryInterface\s*:\s*(\S+)", out)
    return m.group(1) if m else None


def current_network():
    """Сеть по роутеру: {"key": "gw:<MAC шлюза>", "label": имя Wi-Fi или интерфейс} или None."""
    out = _scutil("show State:/Network/Global/IPv4")
    iface = re.search(r"PrimaryInterface\s*:\s*(\S+)", out)
    router = re.search(r"Router\s*:\s*([0-9.]+)", out)
    if not iface or not router:
        return None
    iface, gw = iface.group(1), router.group(1)
    mac = C.AP.mac_from_arp(run(["arp", "-n", gw], timeout=5))
    if not mac:  # шлюза нет в кэше ARP: пакет на него заставит систему спросить его MAC
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.sendto(b"", (gw, 9))
        except OSError:
            pass
        time.sleep(0.4)
        mac = C.AP.mac_from_arp(run(["arp", "-n", gw], timeout=5))
    key = C.AP.net_key(mac)
    if not key:
        return None
    label = C.AP.ssid_from_summary(run(["ipconfig", "getsummary", iface], timeout=5))
    if not label:
        m = re.search(r"Current Wi-Fi Network:\s*(.+)", run(["networksetup", "-getairportnetwork", iface], timeout=5))
        label = m.group(1).strip() if m else iface
    return {"key": key, "label": label}


def _scutil(cmd):
    try:
        return subprocess.run(["scutil"], input=cmd + "\n", capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def system_proxy_ports():
    """Порты, на которые указывает системный прокси (если Happ включил «системный прокси»)."""
    out = run(["scutil", "--proxy"], timeout=5)
    ports = []
    for kind in ("HTTP", "HTTPS", "SOCKS"):
        if re.search(rf"\b{kind}Enable\s*:\s*1", out):
            m = re.search(rf"\b{kind}Port\s*:\s*(\d+)", out)
            if m:
                ports.append(int(m.group(1)))
    return ports


def peer_allowed(conn):
    """Root или администратор Mac (тот, кто и так может получить root)."""
    try:
        raw = conn.getsockopt(SOL_LOCAL, LOCAL_PEERCRED, 76)
        uid = struct.unpack_from("=II", raw)[1]
    except OSError:
        return False
    if uid == 0:
        return True
    try:
        pw = pwd.getpwuid(uid)
    except KeyError:
        return False
    if pw.pw_gid == ADMIN_GID:
        return True
    try:
        if pw.pw_name in grp.getgrgid(ADMIN_GID).gr_mem:
            return True
    except KeyError:
        pass
    return "is a member" in run(["dseditgroup", "-o", "checkmember", "-m", pw.pw_name, "admin"])


# ---------- служба ----------

class Helper:
    def __init__(self, singbox=C.SINGBOX, data=C.DATA):
        self.singbox_bin = singbox
        self.data = data
        self.lock = threading.RLock()
        self.cfg = C.load_cfg(os.path.join(data, "config.json"))
        self.proc = None
        self.running_key = None   # (happ_up, порт, конфиг) — с чем запущен sing-box
        self.happ_port = None
        self.secret = secrets.token_hex(16)
        self.last_error = ""
        self.history = []         # [(время, vpn байт/с, direct байт/с)]
        self.conn_seen = {}       # id соединения -> (вверх+вниз)
        self.acc = {"vpn": 0, "direct": 0}
        self.acc_since = time.time()
        self.conns = []           # последние соединения из clash API
        self.stop = threading.Event()
        self.auto_checked = 0

    # --- sing-box ---
    def _start(self, happ_up, port):
        self._stop_singbox()
        cfg_path = os.path.join(self.data, "sing-box.json")
        conf = B.build(self.cfg, happ_up, socks_port=port, clash_port=CLASH_PORT, secret=self.secret)
        C.save_json(cfg_path, conf, mode=0o600)
        work = os.path.join(self.data, "work")
        os.makedirs(work, exist_ok=True)
        errlog = open(os.path.join(self.data, "sing-box.log"), "ab")
        self.proc = subprocess.Popen([self.singbox_bin, "run", "-c", cfg_path, "-D", work],
                                     stdout=errlog, stderr=errlog, stdin=subprocess.DEVNULL)
        errlog.close()
        self.running_key = (happ_up, port, json.dumps(self.cfg, sort_keys=True))
        self.conn_seen = {}
        log(f"sing-box запущен (Happ {'есть, порт %s' % port if happ_up else 'не найден'})")

    def _stop_singbox(self):
        p, self.proc = self.proc, None
        self.running_key = None
        if p and p.poll() is None:
            p.terminate()  # sing-box сам убирает маршруты и utun
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(3)

    def _last_singbox_error(self):
        try:
            with open(os.path.join(self.data, "sing-box.log"), "rb") as f:
                f.seek(max(0, os.path.getsize(f.name) - 2000))
                lines = [x for x in f.read().decode(errors="replace").splitlines() if x.strip()]
            return lines[-1][-300:] if lines else ""
        except OSError:
            return ""

    def tick(self):
        """Привести sing-box в соответствие с конфигом и состоянием Happ."""
        with self.lock:
            if not self.cfg["enabled"]:
                if self.proc:
                    self._stop_singbox()
                    log("правила выключены")
                return
            port = find_socks(self.cfg)
            self.happ_port = port
            key = (port is not None, port, json.dumps(self.cfg, sort_keys=True))
            if self.proc and self.proc.poll() is not None:
                self.last_error = self._last_singbox_error()
                log(f"sing-box завершился (код {self.proc.returncode}): {self.last_error}")
                self.proc = None
                self.running_key = None
            if key != self.running_key:
                self._start(port is not None, port)

    # --- статистика через clash API sing-box ---
    def _clash(self, path):
        c = http.client.HTTPConnection("127.0.0.1", CLASH_PORT, timeout=3)
        try:
            c.request("GET", path, headers={"Authorization": "Bearer " + self.secret})
            r = c.getresponse()
            return json.loads(r.read() or b"{}") if r.status == 200 else {}
        finally:
            c.close()

    def poll_traffic(self):
        if not self.proc:
            return
        try:
            data = self._clash("/connections")
        except (OSError, ValueError):
            return
        conns = data.get("connections") or []
        seen = {}
        for c in conns:
            total = int(c.get("upload") or 0) + int(c.get("download") or 0)
            prev = self.conn_seen.get(c.get("id"), 0)
            seen[c.get("id")] = total
            chain = (c.get("chains") or ["direct"])[0]
            if chain in self.acc:
                self.acc[chain] += max(0, total - prev)
        self.conn_seen = seen
        self.conns = [{"path": (c.get("metadata") or {}).get("processPath", ""),
                       "chain": (c.get("chains") or [""])[0]} for c in conns]
        now = time.time()
        if now - self.acc_since >= TRAFFIC_EVERY:
            dt = now - self.acc_since
            self.history.append((int(now), self.acc["vpn"] / dt, self.acc["direct"] / dt))
            self.history = [h for h in self.history if h[0] > now - HISTORY]
            self.acc = {"vpn": 0, "direct": 0}
            self.acc_since = now

    def auto_step(self):
        """Автопрофиль при смене сети (раз в AUTO_EVERY с)."""
        if not self.cfg.get("auto") or not self.cfg["enabled"] or time.time() - self.auto_checked < AUTO_EVERY:
            return
        self.auto_checked = time.time()
        net = current_network()
        path = os.path.join(self.data, "auto.json")
        with self.lock:
            state, new = C.AP.decide(self.cfg, net, C.load_json(path, {}) or {})
            if state is not None:
                state.update(time=int(time.time()), switched=new is not None)
                C.save_json(path, state)
            if new is not None:
                self.cfg = C.validate(new)
                C.save_json(os.path.join(self.data, "config.json"), self.cfg)
                log(f"сеть «{C.AP.describe(net)}»: профиль «{state['profile']}»")

    def loop(self):
        while not self.stop.is_set():
            try:
                self.auto_step()
            except Exception as e:  # noqa: BLE001
                log(f"автопрофиль: {e!r}")
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 — служба не должна падать
                self.last_error = str(e)
                log(f"ошибка: {e!r}")
            for _ in range(CHECK_EVERY):
                if self.stop.wait(1):
                    break
                self.poll_traffic()

    # --- команды ---
    def status(self):
        warns = []
        port = self.happ_port
        if self.cfg["enabled"] and port is None:
            warns.append("Не нашёл SOCKS-порт Happ. Включите в Happ режим прокси (не TUN) или укажите порт "
                         "в настройках Happ Split.")
        if port and port in system_proxy_ports():
            warns.append("В macOS включён системный прокси Happ: браузеры идут в него мимо правил Happ Split. "
                         "Выключите в Happ «системный прокси», оставив только локальный порт.")
        if self.cfg["enabled"] and not self.proc and self.last_error:
            warns.append("sing-box не запустился: " + self.last_error)
        return {"enabled": self.cfg["enabled"], "tun_up": port is not None,
                "rules_active": bool(self.proc and self.proc.poll() is None),
                "socks_port": port, "wan": primary_interface(), "ks_blocked": None, "warnings": warns,
                "auto": C.load_json(os.path.join(self.data, "auto.json"), None) if self.cfg.get("auto") else None}

    def activity(self, paths):
        out = {p: {"running": False, "conns": 0} for p in paths}
        procs = run(["ps", "-axo", "comm="]).splitlines()
        for p in paths:
            pref = p + "/" if p.lower().endswith(".app") else None
            out[p]["running"] = any((x.startswith(pref) if pref else x == p) for x in procs)
            out[p]["conns"] = sum(1 for c in self.conns if (c["path"].startswith(pref) if pref else c["path"] == p))
        return out

    def handle(self, req):
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"ok": True, "version": 1}
        if cmd == "get_cfg":
            return {"ok": True, "cfg": self.cfg}
        if cmd == "apply":
            cfg = C.validate(req.get("cfg") or {})
            with self.lock:
                C.save_json(os.path.join(self.data, "config.json"), cfg)
                self.cfg = cfg
                self.last_error = ""
            self.tick()
            st = self.status()
            if cfg["enabled"] and not st["rules_active"]:
                return {"ok": False, "msg": "sing-box не запустился: " + (self._last_singbox_error() or "?")}
            return {"ok": True, "msg": "Готово." + ("" if st["tun_up"] or not cfg["enabled"]
                                                    else " Happ не найден: всё идёт напрямую, kill switch блокирует.")}
        if cmd == "off":
            with self.lock:
                self.cfg = dict(self.cfg, enabled=False)
                C.save_json(os.path.join(self.data, "config.json"), self.cfg)
                self._stop_singbox()
            return {"ok": True, "msg": "Правила выключены."}
        if cmd == "status":
            return {"ok": True, "status": self.status()}
        if cmd == "network":
            return {"ok": True, "network": current_network()}
        if cmd == "traffic":
            return {"ok": True, "traffic": self.history}
        if cmd == "activity":
            return {"ok": True, "activity": self.activity([str(p) for p in req.get("paths", [])][:500])}
        if cmd == "check_ip":
            port = self.happ_port
            vpn = trace(("127.0.0.1" if self.cfg["socks_host"] == "0.0.0.0" else self.cfg["socks_host"], port)) \
                if port else {"error": "Happ не найден"}
            return {"ok": True, "result": [dict(vpn, route="Через VPN"), dict(trace(), route="Напрямую")]}
        return {"ok": False, "msg": "неизвестная команда"}

    def serve_conn(self, conn):
        with conn:
            conn.settimeout(30)
            if not peer_allowed(conn):
                conn.sendall(json.dumps({"ok": False, "msg": "Happ Split управляют только администраторы этого Mac"},
                                        ensure_ascii=False).encode() + b"\n")
                return
            buf = b""
            while b"\n" not in buf and len(buf) < 1_000_000:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            try:
                resp = self.handle(json.loads(buf.decode() or "{}"))
            except (ValueError, KeyError, TypeError) as e:
                resp = {"ok": False, "msg": str(e)}
            except Exception as e:  # noqa: BLE001
                log(f"ошибка команды: {e!r}")
                resp = {"ok": False, "msg": f"ошибка хелпера: {e}"}
            conn.sendall(json.dumps(resp, ensure_ascii=False).encode() + b"\n")

    def serve(self, sock_path=C.SOCKET):
        try:
            os.unlink(sock_path)
        except FileNotFoundError:
            pass
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(sock_path)
        os.chmod(sock_path, 0o666)  # права проверяет peer_allowed
        srv.listen(8)

        def bye(*_):
            self.stop.set()
            with self.lock:
                self._stop_singbox()
            os._exit(0)
        signal.signal(signal.SIGTERM, bye)
        signal.signal(signal.SIGINT, bye)
        threading.Thread(target=self.loop, daemon=True).start()
        log("хелпер запущен")
        while True:
            conn, _ = srv.accept()
            threading.Thread(target=self.serve_conn, args=(conn,), daemon=True).start()


def call(cmd, sock_path=C.SOCKET, timeout=40, **kw):
    """Клиент: отправить команду хелперу. -> ответ (dict). OSError, если хелпер не запущен."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(sock_path)
        s.sendall(json.dumps(dict(kw, cmd=cmd), ensure_ascii=False).encode() + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    finally:
        s.close()
    return json.loads(buf.decode() or "{}")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    arg = argv[0] if argv else "status"
    if arg == "serve":
        if os.geteuid() != 0:
            sys.exit("хелпер должен работать от root")
        os.makedirs(C.DATA, exist_ok=True)
        os.chmod(C.DATA, 0o755)
        Helper().serve()
    elif arg in ("off", "status"):
        try:
            print(json.dumps(call(arg), ensure_ascii=False, indent=2))
        except OSError as e:
            sys.exit(f"хелпер не отвечает: {e}")
    else:
        sys.exit(__doc__)
