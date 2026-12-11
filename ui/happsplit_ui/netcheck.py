"""Проверки сети без Qt: утечки DNS и IPv6, открывается ли сайт и каким маршрутом пойдёт.

Все функции блокирующие: окно зовёт их из фонового потока. Сеть доступна через параметры
get / resolve, чтобы логику можно было проверить тестами без интернета.

Проверки идут из процесса окна, то есть маршрутом «остальных программ» (по режиму).
"""
import http.client
import ipaddress
import json
import re
import secrets
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor

# Сеть публичных DNS (Cloudflare, Google, Quad9 и PCH, OpenDNS): такой сервер ничего не говорит
# о провайдере пользователя.
PUBLIC_DNS_ASNS = {13335, 15169, 19281, 42, 36692}
# Cloudflare отвечает по IPv6-адресу и показывает адрес и страну, с которых пришёл запрос
IPV6_TRACE = ("2606:4700:4700::1111", "2606:4700:4700::1001")
LEAK_HOST = "bash.ws"
DNS_NAMES = 6

OK, WARN, LEAK, UNKNOWN = "ok", "warn", "leak", "unknown"


# ---------- сеть ----------

def http_get(host, path="/", timeout=10, https=True, headers=None):
    """-> (код, тело). host может быть адресом IPv6 без скобок."""
    cls = http.client.HTTPSConnection if https else http.client.HTTPConnection
    kw = {"context": ssl.create_default_context()} if https else {}
    conn = cls(host, timeout=timeout, **kw)
    try:
        conn.request("GET", path, headers=dict({"User-Agent": "happsplit-check"}, **(headers or {})))
        r = conn.getresponse()
        return r.status, r.read(1_000_000).decode("utf-8", "replace")
    finally:
        conn.close()


def resolve(name, timeout=None):
    """Системный резолвер (как у всех программ). -> [IP]."""
    return sorted({ai[4][0] for ai in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)})


def route_kind(label):
    """Строка маршрута из check_ip (у каждой ОС свои подписи) -> "direct" | "vpn" | None."""
    s = (label or "").lower()
    if "напрямую" in s or "direct" in s:
        return "direct"
    if "vpn" in s:
        return "vpn"
    return None


def countries(ip_results):
    """Из результата check_ip: {"direct": страна, "vpn": страна} (что удалось узнать)."""
    out = {}
    for r in ip_results or []:
        kind = route_kind(r.get("route"))
        if kind and r.get("country") and kind not in out:
            out[kind] = r["country"].upper()
    return out


# ---------- IPv6 ----------

def ipv6_check(get=http_get):
    """Есть ли у этого компьютера выход в интернет по IPv6 и откуда он виден.
    -> {"has": bool, "ip", "country"} или {"has": False, "error"}."""
    err = None
    for addr in IPV6_TRACE:
        try:
            code, body = get(addr, "/cdn-cgi/trace", timeout=6)
        except (OSError, ssl.SSLError, http.client.HTTPException) as e:
            err = e
            continue
        kv = dict(x.split("=", 1) for x in body.splitlines() if "=" in x)
        if code == 200 and kv.get("ip"):
            return {"has": ":" in kv["ip"], "ip": kv["ip"], "country": (kv.get("loc") or "").upper()}
    return {"has": False, "error": _why(err)}


def ipv6_verdict(v6, cc):
    """-> (уровень, текст)."""
    if not v6.get("has"):
        return OK, "IPv6 нет: по нему ничего не уходит."
    where = v6.get("country") or "?"
    if cc.get("vpn") and cc.get("direct") and cc["vpn"] != cc["direct"]:
        if where == cc["direct"]:
            return LEAK, "IPv6 идёт мимо VPN: адрес {ip} виден из страны {country}."
        if where == cc["vpn"]:
            return OK, "IPv6 идёт через VPN ({ip})."
    return WARN, "IPv6 работает ({ip}, страна {country}). Определить маршрут не удалось: страны VPN и провайдера совпадают или неизвестны."


# ---------- DNS ----------

def dns_servers(get=http_get, lookup=resolve, names=DNS_NAMES):
    """Какие DNS-серверы на самом деле разрешают имена для этого компьютера.

    Как dnsleaktest.com: спрашиваем системный резолвер о новых именах *.id.bash.ws (их нет ни в одном
    кэше), и bash.ws показывает, с каких адресов к нему пришли за ними.
    -> {"servers": [{ip, country, asn, org}], "seen": [...]}  (seen — адрес этого компьютера для bash.ws)."""
    code, ident = get(LEAK_HOST, "/id", timeout=12)
    ident = ident.strip()
    if code != 200 or not re.fullmatch(r"[0-9a-f]{8,64}", ident):
        raise OSError(f"{LEAK_HOST} не дал номер проверки")
    salt = secrets.token_hex(3)

    def one(i):
        try:
            lookup(f"{salt}{i}.{ident}.{LEAK_HOST}")
        except OSError:
            pass  # имени и нет: важно только, что резолвер за ним сходил
    with ThreadPoolExecutor(names) as ex:
        list(ex.map(one, range(1, names + 1)))
    time.sleep(1)
    code, body = get(LEAK_HOST, f"/dnsleak/test/{ident}?json", timeout=15)
    if code != 200:
        raise OSError(f"{LEAK_HOST}: HTTP {code}")
    entries = json.loads(body or "[]")

    def geo(e):
        m = re.match(r"^AS(\d+)\s*(.*)$", str(e.get("asn") or ""))
        return {"ip": str(e.get("ip") or ""), "country": str(e.get("country") or "").upper(),
                "country_name": str(e.get("country_name") or ""),
                "asn": int(m.group(1)) if m else 0, "org": (m.group(2) if m else "") or str(e.get("org") or "")}
    return {"servers": [geo(e) for e in entries if isinstance(e, dict) and e.get("type") == "dns"],
            "seen": [geo(e) for e in entries if isinstance(e, dict) and e.get("type") == "ip"]}


def dns_verdict(dns, cc, mode="vpn"):
    """-> (уровень, текст). cc — страны из check_ip, mode — режим окна (откуда виден «seen»)."""
    servers = dns.get("servers") or []
    if not servers:
        return UNKNOWN, "DNS-серверы не определились."
    own = [s for s in servers if s["asn"] not in PUBLIC_DNS_ASNS]
    home, vpn = cc.get("direct"), cc.get("vpn")
    if home and vpn and home != vpn:
        bad = [s for s in servers if s["country"] == home]
        if bad and all(s["asn"] in PUBLIC_DNS_ASNS for s in bad):
            return WARN, ("Запросы DNS уходят на публичный DNS в стране провайдера ({names}): возможно, мимо VPN. "
                          "Провайдер видит, к какому DNS вы обращаетесь, но не что спрашиваете, если DNS шифрованный.")
        if bad:
            return LEAK, "Утечка DNS: имена сайтов разрешает {names}. Провайдер видит, какие сайты вы открываете."
        return OK, "DNS идёт через VPN ({names})."
    # страны совпадают или неизвестны: сравниваем сеть DNS-сервера с сетью выхода через VPN
    seen = {s["asn"] for s in dns.get("seen") or []}
    if mode == "vpn" and seen and own and any(s["asn"] not in seen for s in own):
        return WARN, ("DNS-серверы ({names}) не из сети VPN. Если это ваш провайдер, это утечка: "
                      "провайдер видит, какие сайты вы открываете.")
    return OK if not own or mode == "vpn" else UNKNOWN, "DNS-серверы: {names}."


def names_of(servers, limit=4):
    out = []
    for s in servers[:limit]:
        org = s.get("org") or s.get("ip")
        out.append(f"{org} ({s['country']})" if s.get("country") else org)
    if len(servers) > limit:
        out.append("…")
    return ", ".join(out)


def local_dns_verdict(paths):
    """Проверка DNS без сторонних сервисов: куда система шлёт запросы и каким путём.
    paths — от backend.dns_paths(): {"servers": [{ip, iface, tunnel}], "redirect": адрес или None}.
    -> (уровень, текст, подстановки)."""
    if not paths:
        return UNKNOWN, "На этой системе DNS-серверы не определить. Нажмите «Подробная проверка».", {}
    if paths.get("redirect"):
        return OK, "Все запросы DNS перехватываются и идут через VPN на {server}.", {"server": paths["redirect"]}
    servers = paths.get("servers") or []
    if not servers:
        return UNKNOWN, "DNS-серверы не найдены.", {}
    bad = [s for s in servers if s.get("tunnel") is False]
    unknown = [s for s in servers if s.get("tunnel") is None]

    def names(lst):
        return ", ".join(f"{s['ip']} ({s['iface']})" if s.get("iface") else s["ip"] for s in lst[:4]) + \
            ("…" if len(lst) > 4 else "")
    if bad:
        return LEAK, ("Утечка DNS: запросы идут мимо VPN на {names}. Провайдер или роутер видят, какие сайты вы "
                      "открываете."), {"names": names(bad)}
    if unknown:
        return UNKNOWN, "Маршрут до DNS-серверов не определить: {names}.", {"names": names(unknown)}
    return OK, "DNS идёт через VPN ({names}).", {"names": names(servers)}


def leak_report(check_ip, dns_paths=None, get=http_get):
    """IP по маршрутам, DNS (без сторонних сервисов), IPv6. Проверки идут параллельно.
    -> {"ip": [...], "countries": {...}, "dns": (уровень, текст, подстановки), "ipv6": (...)}"""
    with ThreadPoolExecutor(3) as ex:
        f_ip = ex.submit(check_ip)
        f_dns = ex.submit(dns_paths) if dns_paths else None
        f_v6 = ex.submit(ipv6_check, get)
        try:
            ips = f_ip.result() or []
        except Exception:  # noqa: BLE001
            ips = []
        try:
            paths = f_dns.result() if f_dns else None
        except Exception:  # noqa: BLE001
            paths = None
        v6 = f_v6.result()
    cc = countries(ips)
    lvl, txt = ipv6_verdict(v6, cc)
    return {"ip": ips, "countries": cc, "dns": local_dns_verdict(paths),
            "ipv6": (lvl, txt, {"ip": v6.get("ip", ""), "country": v6.get("country", "")})}


def external_dns_report(ip_results, mode="vpn", get=http_get, lookup=resolve):
    """Подробная проверка DNS через bash.ws (только по отдельной кнопке): какие серверы на самом деле
    разрешают имена. -> (уровень, текст, подстановки)."""
    try:
        dns = dns_servers(get, lookup)
    except Exception as e:  # noqa: BLE001
        return UNKNOWN, "Проверка через bash.ws не удалась: {why}", {"why": _why(e)}
    lvl, txt = dns_verdict(dns, countries(ip_results), mode)
    return lvl, txt, {"names": names_of(dns.get("servers") or [])}


# ---------- разбор системных настроек DNS ----------

def parse_resolvectl(text):
    """Вывод «resolvectl dns» -> [(интерфейс или "", адрес)]."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^\s*(Global|Link \d+ \(([^)]+)\)):\s*(.*)$", line)
        if not m:
            continue
        for a in m.group(3).split():
            a = a.split("%")[0].split("#")[0]
            try:
                ipaddress.ip_address(a)
            except ValueError:
                continue
            out.append((m.group(2) or "", a))
    return out


def parse_resolv_conf(text):
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver":
            out.append(parts[1].split("%")[0])
    return out


def is_private(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private or a.is_link_local or a.is_loopback


# ---------- сайты ----------

def clean_site(value):
    """«https://www.example.com:443/path» -> «www.example.com». ValueError, если это не сайт."""
    v = str(value).strip().lower()
    v = re.sub(r"^[a-z][a-z0-9+.-]*://", "", v).split("/")[0].split("?")[0].split("#")[0]
    if v.startswith("[") and "]" in v:
        v = v[1:v.index("]")]
    elif v.count(":") == 1:
        v = v.split(":")[0]
    v = v.rstrip(".")
    try:
        return str(ipaddress.ip_address(v))
    except ValueError:
        pass
    labels = v.split(".")
    if len(v) > 253 or len(labels) < 2 or not all(re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)", x) for x in labels):
        raise ValueError(f"не похоже на адрес сайта: {value!r}")
    return v


def _match(entry, host, ips):
    """Совпадает ли строка списка «Сайты и IP» с сайтом. ips — его адреса."""
    if entry.startswith("*."):
        base = entry[2:]
        return host == base or host.endswith("." + base)
    try:
        net = ipaddress.ip_network(entry, strict=False)
    except ValueError:
        return host == entry
    for ip in ips:
        try:
            if ipaddress.ip_address(ip) in net:
                return True
        except ValueError:
            pass
    return False


def site_route(cfg, host, ips=()):
    """Каким маршрутом пойдёт сайт по правилам Happ Split.
    -> (маршрут, причина, правило): маршрут "direct" | "vpn"; причина "host" | "vpn_host" | "mode"."""
    ips = list(ips)
    if host not in ips:
        try:
            ipaddress.ip_address(host)
            ips.append(host)
        except ValueError:
            pass
    for h in cfg.get("hosts", []):
        if _match(h, host, ips):
            return "direct", "host", h
    for h in cfg.get("vpn_hosts", []):
        if _match(h, host, ips):
            return "vpn", "vpn_host", h
    return cfg.get("mode", "vpn"), "mode", None


def probe_site(host, timeout=7, lookup=resolve, connect=None):
    """Открывается ли https://host/ отсюда. -> {ok, ms, code, ips, error}."""
    out = {"host": host, "ok": False, "ms": None, "code": None, "ips": [], "error": None}
    t0 = time.monotonic()
    try:
        out["ips"] = lookup(host)
    except OSError as e:
        out["error"] = "домен не найден (DNS)" if isinstance(e, socket.gaierror) else _why(e)
        out["ms"] = int((time.monotonic() - t0) * 1000)
        return out
    try:
        code = (connect or _head)(host, timeout)
        out["code"] = code
        out["ok"] = 100 <= code < 500
        if not out["ok"]:
            out["error"] = f"HTTP {code}"
    except (OSError, ssl.SSLError, http.client.HTTPException) as e:
        out["error"] = _why(e)
    out["ms"] = int((time.monotonic() - t0) * 1000)
    return out


def _head(host, timeout):
    conn = http.client.HTTPSConnection(host, timeout=timeout, context=ssl.create_default_context())
    try:
        conn.request("HEAD", "/", headers={"User-Agent": "Mozilla/5.0 HappSplit"})
        return conn.getresponse().status
    finally:
        conn.close()


def _why(e):
    """Понятная причина ошибки сети."""
    if e is None:
        return "нет ответа"
    if isinstance(e, socket.gaierror):
        return "домен не найден (DNS)"
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "нет ответа (тайм-аут)"
    if isinstance(e, ConnectionResetError):
        return "соединение сброшено (похоже на блокировку)"
    if isinstance(e, ConnectionRefusedError):
        return "соединение отклонено"
    if isinstance(e, ssl.SSLCertVerificationError):
        return "чужой сертификат (подмена или блокировка)"
    if isinstance(e, ssl.SSLError):
        return "ошибка TLS (похоже на блокировку)"
    if isinstance(e, OSError) and e.errno in (101, 113, 10051, 10065):  # сеть или узел недоступны
        return "сеть недоступна"
    return str(e) or e.__class__.__name__
