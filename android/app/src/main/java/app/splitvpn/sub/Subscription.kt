package app.splitvpn.sub

import app.splitvpn.data.Server
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import java.net.HttpURLConnection
import java.net.URL

data class SubInfo(
    val title: String?,
    val usedBytes: Long?,
    val totalBytes: Long?,
    val expire: Long?,      // unix-время окончания
    val servers: List<Server>,
)

object Subscription {
    private val PROXY_TYPES = setOf("vless", "vmess", "trojan", "shadowsocks", "hysteria2", "tuic", "hysteria", "anytls")

    fun validateUrl(url: String) {
        val u = url.trim()
        if (u.startsWith("happ://crypt")) {
            throw IllegalArgumentException(
                "Это зашифрованная ссылка Happ (happ://crypt…). Её умеет открывать только Happ. " +
                    "Попросите у провайдера обычную ссылку https://…",
            )
        }
        if (!u.startsWith("https://") && !u.startsWith("http://")) {
            throw IllegalArgumentException("Нужна ссылка на подписку, начинающаяся с https://")
        }
    }

    fun fetch(url: String): SubInfo {
        validateUrl(url)
        val c = URL(url.trim()).openConnection() as HttpURLConnection
        c.connectTimeout = 15000
        c.readTimeout = 20000
        c.setRequestProperty("User-Agent", "SplitVPN/${app.splitvpn.BuildConfig.VERSION_NAME} (sing-box)")
        c.setRequestProperty("Accept", "*/*")
        val code = c.responseCode
        if (code !in 200..299) throw IllegalStateException("Сервер подписки ответил ошибкой $code")
        val body = c.inputStream.bufferedReader().readText()
        val title = c.getHeaderField("profile-title")?.let { t ->
            if (t.startsWith("base64:")) runCatching { Links.b64(t.removePrefix("base64:")) }.getOrNull() else t
        }
        var used: Long? = null
        var total: Long? = null
        var expire: Long? = null
        c.getHeaderField("subscription-userinfo")?.split(";")?.forEach { part ->
            val (k, v) = part.trim().split("=", limit = 2).let { it[0] to it.getOrElse(1) { "" } }
            when (k) {
                "upload", "download" -> used = (used ?: 0) + (v.toLongOrNull() ?: 0)
                "total" -> total = v.toLongOrNull()?.takeIf { it > 0 }
                "expire" -> expire = v.toLongOrNull()?.takeIf { it > 0 }
            }
        }
        val servers = parseBody(body)
        if (isPlaceholder(servers)) {
            throw IllegalStateException(
                "Провайдер не отдаёт серверы приложению Split VPN (вместо них пришла заглушка «" +
                    servers.firstOrNull()?.name + "»). Попросите у провайдера ссылку для других клиентов " +
                    "(sing-box, v2rayNG и т.п.) или разрешить Split VPN.",
            )
        }
        return SubInfo(title, used, total, expire, servers)
    }

    /** Заглушка вместо серверов: «App not supported», «обновите приложение», адрес 0.0.0.0 и т.п. */
    fun isPlaceholder(servers: List<Server>): Boolean {
        if (servers.isEmpty()) return true
        val bad = Regex("not supported|unsupported|не поддерж|обновите|update (the )?app", RegexOption.IGNORE_CASE)
        return servers.all { s ->
            bad.containsMatchIn(s.name) || s.host in setOf("0.0.0.0", "127.0.0.1", "localhost") || s.port == 1
        }
    }

    fun parseBody(body: String): List<Server> {
        val text = body.trim()
        if (text.startsWith("{")) return fromSingBox(text)
        val lines = if ("://" in text) text else runCatching { Links.b64(text) }.getOrDefault(text)
        val servers = lines.lines().map { it.trim() }.filter { "://" in it }.map { Links.parse(it) }
        if (servers.isEmpty()) throw IllegalStateException("В подписке не найдено ни одного сервера")
        return servers.distinctBy { it.id }
    }

    private fun fromSingBox(text: String): List<Server> {
        val root = Json.parseToJsonElement(text).jsonObject
        val obs = root["outbounds"]?.jsonArray ?: throw IllegalStateException("В подписке нет серверов")
        return obs.mapNotNull { el ->
            val o = el.jsonObject
            val type = (o["type"] as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
            if (type !in PROXY_TYPES) return@mapNotNull null
            val tag = (o["tag"] as? JsonPrimitive)?.contentOrNull ?: type
            val fixed = JsonObject(o + ("tag" to JsonPrimitive("proxy")))
            Server(
                id = tag.hashCode().toString(16), name = tag, link = "", outbound = fixed.toString(),
                host = (o["server"] as? JsonPrimitive)?.contentOrNull ?: "",
                port = (o["server_port"] as? JsonPrimitive)?.contentOrNull?.toIntOrNull() ?: 0,
            )
        }
    }
}
