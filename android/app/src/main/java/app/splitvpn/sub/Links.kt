package app.splitvpn.sub

import android.net.Uri
import android.util.Base64
import app.splitvpn.data.Server
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.putJsonObject
import java.security.MessageDigest

/** Ссылки серверов (vless/vmess/trojan/ss/hysteria2/tuic) -> outbound sing-box. */
object Links {
    class Unsupported(msg: String) : Exception(msg)

    fun parse(link: String): Server {
        val line = link.trim()
        val id = sha(line)
        return try {
            val (name, host, port, ob) = when {
                line.startsWith("vless://") -> vless(line)
                line.startsWith("vmess://") -> vmess(line)
                line.startsWith("trojan://") -> trojan(line)
                line.startsWith("ss://") -> shadowsocks(line)
                line.startsWith("hysteria2://") || line.startsWith("hy2://") -> hysteria2(line)
                line.startsWith("tuic://") -> tuic(line)
                else -> throw Unsupported("неизвестный тип ссылки")
            }
            Server(id, name, line, ob.toString(), null, host, port)
        } catch (e: Exception) {
            val u = runCatching { Uri.parse(line) }.getOrNull()
            Server(id, u?.fragment?.takeIf { it.isNotBlank() } ?: line.substringBefore("://"), line, null,
                e.message ?: "ошибка разбора", u?.host ?: "", u?.port ?: 0)
        }
    }

    private data class Parsed(val name: String, val host: String, val port: Int, val outbound: JsonObject)

    private fun sha(s: String) = MessageDigest.getInstance("SHA-1").digest(s.toByteArray())
        .joinToString("") { "%02x".format(it) }.take(16)

    private fun q(u: Uri, k: String) = u.getQueryParameter(k)?.takeIf { it.isNotEmpty() }

    private fun name(u: Uri, fallback: String) = u.fragment?.takeIf { it.isNotBlank() } ?: fallback

    private fun tls(u: Uri, security: String?, defaultSni: String): JsonObject? {
        if (security == null || security == "none") return null
        return buildJsonObject {
            put("enabled", true)
            put("server_name", q(u, "sni") ?: q(u, "peer") ?: defaultSni)
            if (q(u, "allowInsecure") == "1" || q(u, "insecure") == "1") put("insecure", true)
            q(u, "alpn")?.let { a -> putJsonArray("alpn") { a.split(",").forEach { add(JsonPrimitive(it)) } } }
            val fp = q(u, "fp")
            if (fp != null || security == "reality") {
                putJsonObject("utls") { put("enabled", true); put("fingerprint", fp ?: "chrome") }
            }
            if (security == "reality") {
                putJsonObject("reality") {
                    put("enabled", true)
                    put("public_key", q(u, "pbk") ?: throw Unsupported("reality без pbk"))
                    q(u, "sid")?.let { put("short_id", it) }
                }
            }
        }
    }

    private fun transport(type: String?, host: String?, path: String?, service: String?): JsonObject? = when (type) {
        null, "", "tcp", "raw" -> null
        "ws" -> buildJsonObject {
            put("type", "ws")
            put("path", path ?: "/")
            host?.let { putJsonObject("headers") { put("Host", it) } }
        }
        "grpc" -> buildJsonObject { put("type", "grpc"); put("service_name", service ?: path ?: "") }
        "http", "h2" -> buildJsonObject {
            put("type", "http")
            host?.let { h -> putJsonArray("host") { h.split(",").forEach { add(JsonPrimitive(it)) } } }
            path?.let { put("path", it) }
        }
        "httpupgrade" -> buildJsonObject {
            put("type", "httpupgrade"); path?.let { put("path", it) }; host?.let { put("host", it) }
        }
        "xhttp", "splithttp" -> throw Unsupported("транспорт XHTTP пока не поддерживается ядром sing-box")
        "kcp", "mkcp" -> throw Unsupported("транспорт mKCP не поддерживается ядром sing-box")
        else -> throw Unsupported("транспорт $type не поддерживается")
    }

    private fun base(type: String, u: Uri): JsonObject = buildJsonObject {
        put("type", type)
        put("tag", "proxy")
        put("server", u.host ?: throw Unsupported("нет адреса сервера"))
        put("server_port", u.port.takeIf { it > 0 } ?: 443)
    }

    // JsonObject + необязательные поля (null — пропустить). Через toMutableMap, чтобы не вызвать сам себя.
    private operator fun JsonObject.plus(extra: Map<String, JsonElement?>): JsonObject =
        JsonObject(toMutableMap().apply { extra.forEach { (k, v) -> if (v != null) put(k, v) } })

    private fun vless(line: String): Parsed {
        val u = Uri.parse(line)
        val security = q(u, "security")
        val ob = base("vless", u) + mapOf(
            "uuid" to JsonPrimitive(u.userInfo ?: throw Unsupported("нет UUID")),
            "flow" to q(u, "flow")?.let { JsonPrimitive(it) },
            "tls" to tls(u, security, u.host!!),
            "transport" to transport(q(u, "type"), q(u, "host"), q(u, "path"), q(u, "serviceName")),
        )
        return Parsed(name(u, u.host!!), u.host!!, u.port, ob)
    }

    private fun trojan(line: String): Parsed {
        val u = Uri.parse(line)
        val ob = base("trojan", u) + mapOf(
            "password" to JsonPrimitive(Uri.decode(u.userInfo ?: throw Unsupported("нет пароля"))),
            "tls" to tls(u, q(u, "security") ?: "tls", u.host!!),
            "transport" to transport(q(u, "type"), q(u, "host"), q(u, "path"), q(u, "serviceName")),
        )
        return Parsed(name(u, u.host!!), u.host!!, u.port, ob)
    }

    private fun hysteria2(line: String): Parsed {
        val u = Uri.parse(line.replaceFirst("hy2://", "hysteria2://"))
        val ob = base("hysteria2", u) + mapOf(
            "password" to JsonPrimitive(Uri.decode(u.userInfo ?: "")),
            "tls" to buildJsonObject {
                put("enabled", true)
                put("server_name", q(u, "sni") ?: u.host!!)
                if (q(u, "insecure") == "1") put("insecure", true)
            },
            "obfs" to q(u, "obfs")?.let { o ->
                buildJsonObject { put("type", o); put("password", q(u, "obfs-password") ?: "") }
            },
        )
        return Parsed(name(u, u.host!!), u.host!!, u.port, ob)
    }

    private fun tuic(line: String): Parsed {
        val u = Uri.parse(line)
        val (uuid, pass) = (u.userInfo ?: throw Unsupported("нет UUID")).split(":", limit = 2).let {
            it[0] to Uri.decode(it.getOrElse(1) { "" })
        }
        val ob = base("tuic", u) + mapOf(
            "uuid" to JsonPrimitive(uuid),
            "password" to JsonPrimitive(pass),
            "congestion_control" to q(u, "congestion_control")?.let { JsonPrimitive(it) },
            "tls" to buildJsonObject {
                put("enabled", true)
                put("server_name", q(u, "sni") ?: u.host!!)
                putJsonArray("alpn") { (q(u, "alpn") ?: "h3").split(",").forEach { add(JsonPrimitive(it)) } }
                if (q(u, "allow_insecure") == "1" || q(u, "insecure") == "1") put("insecure", true)
            },
        )
        return Parsed(name(u, u.host!!), u.host!!, u.port, ob)
    }

    private fun vmess(line: String): Parsed {
        val j = kotlinx.serialization.json.Json.parseToJsonElement(b64(line.removePrefix("vmess://"))).jsonObject
        fun s(k: String) = (j[k] as? JsonPrimitive)?.contentOrNull?.takeIf { it.isNotEmpty() }
        val host = s("add") ?: throw Unsupported("нет адреса")
        val port = s("port")?.toIntOrNull() ?: (j["port"] as? JsonPrimitive)?.intOrNull ?: 443
        val net = s("net")
        val tlsObj = if (s("tls") == "tls") buildJsonObject {
            put("enabled", true)
            put("server_name", s("sni") ?: s("host") ?: host)
            s("fp")?.let { putJsonObject("utls") { put("enabled", true); put("fingerprint", it) } }
            s("alpn")?.let { a -> putJsonArray("alpn") { a.split(",").forEach { add(JsonPrimitive(it)) } } }
        } else null
        val ob = buildJsonObject {
            put("type", "vmess"); put("tag", "proxy"); put("server", host); put("server_port", port)
            put("uuid", s("id") ?: throw Unsupported("нет id"))
            put("security", s("scy") ?: "auto")
            put("alter_id", s("aid")?.toIntOrNull() ?: 0)
        } + mapOf(
            "tls" to tlsObj,
            "transport" to transport(if (net == "tcp" && s("type") == "http") "http" else net, s("host"), s("path"), s("path")),
        )
        return Parsed(s("ps") ?: host, host, port, ob)
    }

    private fun shadowsocks(line: String): Parsed {
        var body = line.removePrefix("ss://")
        val name = body.substringAfter("#", "").let { Uri.decode(it) }
        body = body.substringBefore("#").substringBefore("?")
        val (userInfo, hostPort) = if ("@" in body) {
            body.substringBeforeLast("@") to body.substringAfterLast("@")
        } else {
            val dec = b64(body)
            dec.substringBeforeLast("@") to dec.substringAfterLast("@")
        }
        val creds = if (":" in userInfo && !userInfo.endsWith("=")) Uri.decode(userInfo) else b64(userInfo)
        val method = creds.substringBefore(":")
        val password = creds.substringAfter(":")
        val host = hostPort.substringBeforeLast(":").trim('[', ']')
        val port = hostPort.substringAfterLast(":").toIntOrNull() ?: throw Unsupported("нет порта")
        val ob = buildJsonObject {
            put("type", "shadowsocks"); put("tag", "proxy"); put("server", host); put("server_port", port)
            put("method", method); put("password", password)
        }
        return Parsed(name.ifBlank { host }, host, port, ob)
    }

    fun b64(s: String): String {
        val t = s.trim().replace('-', '+').replace('_', '/')
        val padded = t + "=".repeat((4 - t.length % 4) % 4)
        return String(Base64.decode(padded, Base64.DEFAULT))
    }

    @Suppress("unused")
    private fun JsonArray.strings() = map { it.jsonPrimitive.content }
}
