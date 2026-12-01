package app.splitvpn.ui

import android.content.Context
import android.content.pm.ApplicationInfo
import android.graphics.drawable.Drawable
import app.splitvpn.data.Store
import app.splitvpn.sub.Subscription
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL

data class SubMeta(val title: String?, val used: Long?, val total: Long?, val expire: Long?)

data class AppEntry(val pkg: String, val label: String, val system: Boolean, val icon: Drawable?)

object Actions {
    var meta: SubMeta? = null

    /** Загрузить подписку, сохранить серверы. Возвращает число серверов. */
    suspend fun updateSubscription(url: String): Int = withContext(Dispatchers.IO) {
        val info = Subscription.fetch(url)
        meta = SubMeta(info.title, info.usedBytes, info.totalBytes, info.expire)
        Store.update { s ->
            val keep = s.selected?.takeIf { id -> info.servers.any { it.id == id && it.outbound != null } }
            s.copy(
                subUrl = url.trim(), subUpdated = System.currentTimeMillis(),
                servers = s.servers.filter { it.id.startsWith("m") } + info.servers,
                selected = keep ?: info.servers.firstOrNull { it.outbound != null }?.id,
            )
        }
        info.servers.size
    }

    /** Серверы, вставленные вручную: ссылки vless://, vmess://… (по одной на строку) или base64-список. */
    fun importLinks(text: String): Int {
        val servers = Subscription.parseBody(text)
        if (Subscription.isPlaceholder(servers)) throw IllegalStateException("В тексте нет настоящих серверов")
        Store.update { s ->
            val manual = (s.servers.filter { it.link.isNotEmpty() && it.id.startsWith("m") } + servers.map { it.copy(id = "m" + it.id) })
                .distinctBy { it.id }
            val others = s.servers.filterNot { it.id.startsWith("m") }
            val all = manual + others
            s.copy(servers = all, selected = s.selected?.takeIf { id -> all.any { it.id == id && it.outbound != null } }
                ?: all.firstOrNull { it.outbound != null }?.id)
        }
        return servers.count { it.outbound != null }
    }

    /** TCP-пинг до серверов (время установки соединения). */
    suspend fun pingAll() = coroutineScope {
        val servers = Store.current.servers
        val res = servers.map { s ->
            async(Dispatchers.IO) {
                s.id to runCatching {
                    val t0 = System.nanoTime()
                    Socket().use { it.connect(InetSocketAddress(s.host, s.port), 3000) }
                    ((System.nanoTime() - t0) / 1_000_000).toInt()
                }.getOrDefault(-1)
            }
        }.awaitAll().toMap()
        Store.update { st -> st.copy(servers = st.servers.map { it.copy(ping = res[it.id] ?: it.ping) }) }
    }

    /** Внешний IP и страна через трассировку Cloudflare (её не пускают напрямую правила провайдеров). */
    suspend fun checkIp(): Pair<String, String?> = withContext(Dispatchers.IO) {
        val c = URL("https://www.cloudflare.com/cdn-cgi/trace").openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        c.readTimeout = 8000
        val kv = c.inputStream.bufferedReader().readLines().mapNotNull { l ->
            l.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] }
        }.toMap()
        (kv["ip"] ?: "?") to kv["loc"]
    }

    suspend fun listApps(ctx: Context): List<AppEntry> = withContext(Dispatchers.IO) {
        val pm = ctx.packageManager
        pm.getInstalledApplications(0)
            .filter { it.packageName != ctx.packageName }
            .map {
                AppEntry(
                    it.packageName, pm.getApplicationLabel(it).toString(),
                    (it.flags and ApplicationInfo.FLAG_SYSTEM) != 0 && pm.getLaunchIntentForPackage(it.packageName) == null,
                    runCatching { pm.getApplicationIcon(it) }.getOrNull(),
                )
            }
            .sortedBy { it.label.lowercase() }
    }
}
