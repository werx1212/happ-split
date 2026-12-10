package app.splitvpn.data

import android.util.Base64
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/**
 * Профиль маршрутизации для Happ (https://www.happ.su/main/dev-docs/routing).
 * Передаётся ссылкой happ://routing/onadd/{base64(JSON)} — Happ добавляет и включает профиль;
 * профиль с тем же именем перезаписывается.
 */
object HappRouting {
    /** Наши адреса -> правила Xray: *.x.com -> domain:x.com (с поддоменами), x.com -> full:x.com. */
    fun rules(s: Settings): Pair<List<String>, List<String>> {
        val hosts = (s.directHosts + s.presets.flatMap { Presets.hostsOf(it) }).distinct()
        val sites = hosts.filter { !it.first().isDigit() }.map {
            if (it.startsWith("*.")) "domain:" + it.removePrefix("*.") else "full:$it"
        }.toMutableList()
        val ips = hosts.filter { it.first().isDigit() }.map { if ("/" in it) it else "$it/32" }.toMutableList()
        if (s.ruAll) {
            sites += listOf("geosite:category-ru")
            ips += listOf("geoip:ru")
        }
        sites += s.lists.filter { it.kind == "direct" }.flatMap { it.domains }.map { toRule(it) }
        sites += PROBE_RULE
        ips += listOf("geoip:private")
        return sites.distinct() to ips.distinct()
    }

    fun proxySites(s: Settings) = s.lists.filter { it.kind == "proxy" }.flatMap { it.domains }.map { toRule(it) }.distinct()

    fun blockSites(s: Settings) = (s.lists.filter { it.kind == "block" }.flatMap { it.domains }.map { toRule(it) } +
        if (s.blockAds) listOf("geosite:category-ads-all") else emptyList()).distinct()

    /** Строка из списка -> правило Xray: уже готовые domain:/full:/geosite:/regexp: оставляем как есть. */
    fun toRule(line: String): String {
        val v = line.trim()
        return when {
            Regex("^(domain|full|geosite|regexp|keyword):").containsMatchIn(v) -> v
            v.startsWith("*.") -> "domain:" + v.removePrefix("*.")
            v.startsWith(".") -> "domain:" + v.removePrefix(".")
            else -> "domain:$v"
        }
    }

    fun profileJson(s: Settings): String {
        val (sites, ips) = rules(s)
        return buildJsonObject {
            put("Name", s.profileName)
            put("GlobalProxy", "true")
            put("RemoteDNSType", "DoH")
            put("RemoteDNSDomain", "https://cloudflare-dns.com/dns-query")
            put("RemoteDNSIP", "1.1.1.1")
            put("DomesticDNSType", "DoU")
            put("DomesticDNSDomain", "")
            put("DomesticDNSIP", "77.88.8.8")
            // geoip/geosite не задаём — Happ возьмёт свои (иначе профиль может не включиться, пока файлы не скачаются)
            put("LastUpdated", (System.currentTimeMillis() / 1000).toString())
            putJsonObject("DnsHosts") {}
            putJsonArray("DirectSites") { sites.forEach { add(JsonPrimitive(it)) } }
            putJsonArray("DirectIp") { ips.forEach { add(JsonPrimitive(it)) } }
            putJsonArray("ProxySites") { proxySites(s).forEach { add(JsonPrimitive(it)) } }
            putJsonArray("ProxyIp") {}
            putJsonArray("BlockSites") { blockSites(s).forEach { add(JsonPrimitive(it)) } }
            putJsonArray("BlockIp") {}
            put("DomainStrategy", "IPIfNonMatch")
            put("FakeDNS", "false")
        }.toString()
    }

    fun deepLink(s: Settings): String =
        "happ://routing/onadd/" + Base64.encodeToString(profileJson(s).toByteArray(), Base64.NO_WRAP)

    const val OFF = "happ://routing/off"

    /**
     * Проверочный адрес: всегда идёт напрямую по нашему профилю. Если через него виден российский IP,
     * а через Cloudflare — IP VPN, значит профиль в Happ действует.
     */
    const val PROBE_URL = "https://ifconfig.me/ip"
    const val PROBE_RULE = "full:ifconfig.me"
}
