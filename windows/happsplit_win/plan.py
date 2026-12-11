"""Чистая логика (без вызовов системы): что должно быть применено. Покрыта тестами."""
import hashlib
import ipaddress
import json
import re

FW_GROUP = "HappSplit"
PRIVATE4 = ["10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
            "192.168.0.0/16", "224.0.0.0/4", "255.255.255.255/32"]
PRIVATE6 = ["::1/128", "fe80::/10", "fc00::/7", "ff00::/8"]


def ps_quote(s):
    """Строка PowerShell в одинарных кавычках."""
    return "'" + str(s).replace("'", "''") + "'"


def complement(allowed, version=4):
    """Все адреса, кроме перечисленных сетей, как список CIDR."""
    nets = [ipaddress.ip_network("0.0.0.0/0" if version == 4 else "::/0")]
    for a in sorted({ipaddress.ip_network(x, strict=False) for x in allowed if
                     ipaddress.ip_network(x, strict=False).version == version}):
        nxt = []
        for n in nets:
            if a.subnet_of(n):
                nxt.extend(n.address_exclude(a))
            elif n.subnet_of(a):
                continue
            else:
                nxt.append(n)
        nets = nxt
    return [str(n) for n in ipaddress.collapse_addresses(nets)]


def effective_route(cfg, app):
    """Маршрут приложения с учётом режима: vpn / direct."""
    return cfg["mode"] if app["route"] == "default" else app["route"]


def ks_rules(cfg, block_ifaces, direct_ips):
    """Правила брандмауэра для kill switch.

    Для приложения с галочкой блокируется исходящий трафик на всех интерфейсах, кроме туннеля,
    к любым адресам, кроме локальной сети и «хостов напрямую». Блокирующие правила Windows
    важнее разрешающих, поэтому исключения заданы диапазонами адресов, а не allow-правилами.
    """
    if not cfg["enabled"] or not block_ifaces:
        return []
    remote4 = complement(PRIVATE4 + sorted(direct_ips), 4)
    remote6 = complement(PRIVATE6, 6)
    out = []
    for a in cfg["apps"]:
        if a["killswitch"] and effective_route(cfg, a) == "vpn":
            out.append({"name": f"{FW_GROUP} KS: {a['name']}", "program": a["path"],
                        "ifaces": sorted(block_ifaces), "remote": remote4 + remote6})
    return out


def rules_hash(rules):
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]


def ps_sync_firewall(rules):
    """Скрипт: создать новое поколение правил, затем удалить старое (без момента «без защиты»)."""
    gen = rules_hash(rules)
    lines = ["$ErrorActionPreference = 'Stop'"]
    for r in rules:
        lines.append(
            "New-NetFirewallRule -DisplayName {n} -Group {g} -Description {d} -Direction Outbound "
            "-Action Block -Program {p} -InterfaceAlias {i} -RemoteAddress {ra} -Profile Any | Out-Null".format(
                n=ps_quote(r["name"]), g=ps_quote(FW_GROUP), d=ps_quote(gen), p=ps_quote(r["program"]),
                i=",".join(ps_quote(x) for x in r["ifaces"]), ra=",".join(ps_quote(x) for x in r["remote"])))
    lines.append(f"Get-NetFirewallRule -Group {ps_quote(FW_GROUP)} -ErrorAction SilentlyContinue | "
                 f"Where-Object {{ $_.Description -ne {ps_quote(gen)} }} | Remove-NetFirewallRule")
    return "\n".join(lines), gen


def ps_remove_firewall():
    return (f"Get-NetFirewallRule -Group {ps_quote(FW_GROUP)} -ErrorAction SilentlyContinue | "
            "Remove-NetFirewallRule")


def wanted_routes(cfg, direct_nets, phys):
    """Маршруты «хостов напрямую» через физический шлюз. -> {сеть: (ifIndex, шлюз)}."""
    if not cfg["enabled"] or not phys or not phys.get("gateway"):
        return {}
    return {n: (phys["ifindex"], phys["gateway"]) for n in sorted(direct_nets)
            if ipaddress.ip_network(n).version == 4}


def ps_sync_routes(have, want):
    """have/want: {сеть: [ifIndex, шлюз]}. Только разница, чтобы не было пауз."""
    lines = []
    for net, (idx, gw) in sorted(have.items()):
        if tuple(want.get(net, ())) != (idx, gw):
            lines.append(f"Remove-NetRoute -DestinationPrefix {ps_quote(net)} -InterfaceIndex {int(idx)} "
                         f"-NextHop {ps_quote(gw)} -Confirm:$false -ErrorAction SilentlyContinue")
    for net, (idx, gw) in sorted(want.items()):
        if tuple(have.get(net, ())) != (idx, gw):
            lines.append(f"New-NetRoute -DestinationPrefix {ps_quote(net)} -InterfaceIndex {int(idx)} "
                         f"-NextHop {ps_quote(gw)} -RouteMetric 1 -PolicyStore ActiveStore "
                         f"-ErrorAction SilentlyContinue | Out-Null")
    return "\n".join(lines)


def pick_network(routes, adapters, tun_alias=""):
    """Найти туннель и физический интерфейс по таблице маршрутов.

    routes: [{ifIndex, InterfaceAlias, NextHop, DestinationPrefix, metric}] — маршруты 0.0.0.0/0, /1
    adapters: [{ifIndex, Name, InterfaceDescription}]
    """
    desc = {a["ifIndex"]: (a.get("InterfaceDescription") or "") + " " + (a.get("Name") or "") for a in adapters}
    tun = None
    if tun_alias:
        tun = next((r["ifIndex"] for r in routes if r["InterfaceAlias"] == tun_alias), None)
        if tun is None:
            tun = next((a["ifIndex"] for a in adapters if a.get("Name") == tun_alias), None)
    if tun is None:
        for r in sorted(routes, key=lambda r: r["metric"]):
            d = desc.get(r["ifIndex"], "").lower()
            on_link = r["NextHop"] in ("0.0.0.0", "")
            if on_link and any(k in d for k in ("wintun", "happ", "xray", "sing", "tun")):
                tun = r["ifIndex"]
                break
    phys = None
    for r in sorted(routes, key=lambda r: r["metric"]):
        if r["ifIndex"] != tun and r["NextHop"] not in ("0.0.0.0", "") and r["DestinationPrefix"] == "0.0.0.0/0":
            phys = {"ifindex": r["ifIndex"], "alias": r["InterfaceAlias"], "gateway": r["NextHop"]}
            break
    tun_name = next((a.get("Name") for a in adapters if a["ifIndex"] == tun), None)
    return {"tun": tun, "tun_alias": tun_name, "phys": phys}


def dns_paths(rows, tun_alias, cfg, tun_up):
    """Куда Windows шлёт запросы DNS. rows: [{InterfaceAlias, ServerAddresses}] из Get-DnsClientServerAddress.

    Windows спрашивает DNS-серверы всех подключённых адаптеров (smart multi-homed name resolution),
    поэтому сервер на Wi-Fi или Ethernet — утечка, даже если у туннеля свой DNS. В режиме «Всё напрямую»
    (драйвер) и запросы к DNS туннеля уходят мимо VPN.
    -> {"servers": [{ip, iface, tunnel}], "redirect": None}"""
    direct_all = cfg.get("enabled") and cfg.get("mode") == "direct"
    out, seen = [], set()
    for r in rows:
        alias = r.get("InterfaceAlias") or ""
        if re.match(r"(?i)loopback", alias):
            continue
        addrs = r.get("ServerAddresses") or []
        if isinstance(addrs, str):
            addrs = [addrs]
        for ip in addrs:
            ip = str(ip).split("%")[0]
            if not ip or (alias, ip) in seen or ip.startswith("fec0:0:0:ffff::"):  # заглушки site-local IPv6
                continue
            seen.add((alias, ip))
            on_tun = bool(tun_up and tun_alias and alias == tun_alias)
            out.append({"ip": ip, "iface": alias, "tunnel": on_tun and not direct_all})
    return {"servers": out, "redirect": None}
