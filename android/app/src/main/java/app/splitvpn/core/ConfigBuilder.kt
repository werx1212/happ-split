package app.splitvpn.core

import app.splitvpn.data.Presets
import app.splitvpn.data.Settings
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject

/** Конфиг sing-box: туннель, выбранный сервер, «сайты напрямую», DNS через VPN. */
object ConfigBuilder {
    fun build(s: Settings): String {
        val server = s.servers.firstOrNull { it.id == s.selected && it.outbound != null }
            ?: s.servers.firstOrNull { it.outbound != null }
            ?: throw IllegalStateException("Нет подходящего сервера. Добавьте подписку.")
        val proxy = Json.parseToJsonElement(server.outbound!!).jsonObject
        val hosts = (s.directHosts + s.presets.flatMap { Presets.hostsOf(it) }).distinct()
        val ips = hosts.filter { it.first().isDigit() }
        val suffix = hosts.filter { it.startsWith("*.") }.map { it.removePrefix("*.") }
        val exact = hosts.filter { !it.first().isDigit() && !it.startsWith("*.") }

        fun directRule() = buildJsonObject {
            if (exact.isNotEmpty()) putJsonArray("domain") { exact.forEach { add(JsonPrimitive(it)) } }
            if (suffix.isNotEmpty()) putJsonArray("domain_suffix") { suffix.forEach { add(JsonPrimitive(it)) } }
        }

        val cfg = buildJsonObject {
            putJsonObject("log") { put("level", "warn") }
            putJsonObject("dns") {
                putJsonArray("servers") {
                    add(buildJsonObject {
                        put("type", "https"); put("tag", "remote"); put("server", "1.1.1.1"); put("detour", "proxy")
                    })
                    add(buildJsonObject { put("type", "local"); put("tag", "local") })
                }
                putJsonArray("rules") {
                    if (exact.isNotEmpty() || suffix.isNotEmpty()) {
                        add(JsonObject(directRule() + ("server" to JsonPrimitive("local"))))
                    }
                }
                put("final", "remote")
                put("strategy", "ipv4_only")
            }
            putJsonArray("inbounds") {
                add(buildJsonObject {
                    put("type", "tun"); put("tag", "tun-in")
                    putJsonArray("address") { add(JsonPrimitive("172.19.0.1/30")) }
                    put("mtu", 9000)
                    put("auto_route", true)
                    put("strict_route", true)
                    put("stack", "mixed")
                })
            }
            putJsonArray("outbounds") {
                add(proxy)
                add(buildJsonObject { put("type", "direct"); put("tag", "direct") })
            }
            putJsonObject("route") {
                putJsonArray("rules") {
                    add(buildJsonObject { put("action", "sniff") })
                    add(buildJsonObject { put("protocol", "dns"); put("action", "hijack-dns") })
                    add(buildJsonObject { put("ip_is_private", true); put("outbound", "direct") })
                    if (exact.isNotEmpty() || suffix.isNotEmpty()) {
                        add(JsonObject(directRule() + ("outbound" to JsonPrimitive("direct"))))
                    }
                    if (ips.isNotEmpty()) {
                        add(buildJsonObject {
                            putJsonArray("ip_cidr") { ips.forEach { add(JsonPrimitive(if ("/" in it) it else "$it/32")) } }
                            put("outbound", "direct")
                        })
                    }
                }
                put("final", "proxy")
                put("auto_detect_interface", true)
                putJsonObject("default_domain_resolver") { put("server", "local") }
            }
        }
        return cfg.toString()
    }
}
