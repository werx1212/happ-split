"""Конфиг sing-box (TUN) из проверенного конфига Happ Split.

Схема: sing-box поднимает utun и забирает весь трафик. Для каждого соединения он узнаёт
процесс и решает: в SOCKS-порт Happ («vpn»), мимо него через Wi-Fi/Ethernet («direct»)
или отбросить (kill switch при выключенном Happ).
"""
import re

TUN_ADDRESS = ["172.19.0.1/30", "fdfe:dcba:9876::1/126"]
DNS_SERVER = "1.1.1.1"
# Happ не должен попасть в собственный туннель — иначе петля
HAPP_REGEX = [r"^/Applications/Happ\.app/", r"^/Users/[^/]+/Applications/Happ\.app/"]
HAPP_NAMES = ["Happ"]
SELF_REGEX = [r"^/Library/PrivilegedHelperTools/org\.happsplit\.helper$",
              r"^/Library/Application Support/HappSplit/bin/"]

_RE2_SPECIAL = re.compile(r"([\\.+*?()|\[\]{}^$])")


def re2_escape(s):
    """Экранирование для регулярок Go (RE2)."""
    return _RE2_SPECIAL.sub(r"\\\1", s)


def app_match(path):
    """Пакет .app — все процессы внутри него (помощники браузеров и т.п.), иначе — один файл."""
    if path.lower().endswith(".app"):
        return {"process_path_regex": ["^" + re2_escape(path) + "/"]}
    return {"process_path": [path]}


def host_match(hosts):
    """-> список условий (domain / domain_suffix / ip_cidr) для хостов «напрямую»."""
    dom, suf, ips = [], [], []
    for h in hosts:
        if h.startswith("*."):
            suf.append(h[2:])  # domain_suffix без точки: сам домен и все поддомены
        elif re.match(r"^[0-9a-f:./]+$", h) and ("/" in h):
            ips.append(h)
        else:
            dom.append(h)
    out = []
    if dom:
        out.append({"domain": dom})
    if suf:
        out.append({"domain_suffix": suf})
    if ips:
        out.append({"ip_cidr": ips})
    return out


def app_outbound(app, mode, happ_up):
    """-> "vpn" | "direct" | "reject" для программы."""
    route = mode if app["route"] == "default" else app["route"]
    if route == "direct":
        return "direct"
    if happ_up:
        return "vpn"
    return "reject" if app["killswitch"] else "direct"


def _rule(match, outbound):
    r = dict(match)
    if outbound == "reject":
        r["action"] = "reject"
    else:
        r["action"] = "route"
        r["outbound"] = outbound
    return r


def build(cfg, happ_up, socks_port=None, clash_port=9095, secret="", log_path=None):
    """cfg — результат config.validate(). happ_up — отвечает ли SOCKS-порт Happ.
    socks_port — найденный порт (если в конфиге 0 = «авто»)."""
    mode = cfg["mode"]
    rules = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"process_path_regex": HAPP_REGEX + SELF_REGEX, "action": "route", "outbound": "direct"},
        {"process_name": HAPP_NAMES, "action": "route", "outbound": "direct"},
        {"ip_is_private": True, "action": "route", "outbound": "direct"},
    ]
    for m in host_match(cfg["hosts"]):
        rules.append(_rule(m, "direct"))
    # сайты «через VPN» важнее правил программ; без Happ — как обычно (по программе и режиму)
    if happ_up:
        for m in host_match(cfg.get("vpn_hosts", [])):
            rules.append(_rule(m, "vpn"))
    # программы: сначала с kill switch (их правило строже), потом остальные
    for app in sorted(cfg["apps"], key=lambda a: not a["killswitch"]):
        rules.append(_rule(app_match(app["path"]), app_outbound(app, mode, happ_up)))

    final = "vpn" if (mode == "vpn" and happ_up) else "direct"
    use_vpn_dns = cfg.get("dns_vpn", True) and happ_up
    dns_rules = [dict(m, action="route", server="dns-direct") for m in host_match(cfg["hosts"]) if "ip_cidr" not in m]
    if happ_up:
        dns_rules += [dict(m, action="route", server="dns-vpn")
                      for m in host_match(cfg.get("vpn_hosts", [])) if "ip_cidr" not in m]
    for app in cfg["apps"]:
        if app_outbound(app, mode, happ_up) == "direct":
            dns_rules.append(dict(app_match(app["path"]), action="route", server="dns-direct"))

    log = {"level": "warn", "timestamp": True}
    if log_path:
        log["output"] = log_path
    out = {
        "log": log,
        "dns": {
            "servers": [
                {"type": "tcp", "tag": "dns-vpn", "server": DNS_SERVER, "detour": "vpn"},
                {"type": "udp", "tag": "dns-direct", "server": DNS_SERVER},
            ],
            "rules": dns_rules,
            "final": "dns-vpn" if use_vpn_dns else "dns-direct",
        },
        "inbounds": [{
            "type": "tun", "tag": "tun-in",
            "address": TUN_ADDRESS, "auto_route": True, "strict_route": True,
        }],
        "outbounds": [
            {"type": "direct", "tag": "direct"},
            {"type": "socks", "tag": "vpn", "server": cfg["socks_host"], "server_port": socks_port or cfg["socks_port"] or 10808,
             "version": "5"},
        ],
        "route": {
            "rules": rules,
            "final": final,
            "find_process": True,
            "auto_detect_interface": True,
            "default_domain_resolver": "dns-direct",
        },
        "experimental": {"clash_api": {"external_controller": f"127.0.0.1:{clash_port}", "secret": secret}},
    }
    return out
