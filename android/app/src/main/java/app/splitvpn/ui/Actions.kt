package app.splitvpn.ui

import android.app.AppOpsManager
import android.app.usage.NetworkStats
import android.app.usage.NetworkStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.graphics.drawable.Drawable
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Process
import app.splitvpn.data.HappRouting
import app.splitvpn.data.Settings
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL

data class AppEntry(val pkg: String, val label: String, val system: Boolean, val icon: Drawable?)
data class AppTraffic(val pkg: String, val label: String, val icon: Drawable?, val bytes: Long)

object Actions {
    /** Пакет Happ на телефоне (ищем по известным именам и по названию). */
    fun happPackage(ctx: Context): String? {
        val pm = ctx.packageManager
        listOf("com.happproxy", "su.happ.proxy", "com.happ.proxy").firstOrNull {
            runCatching { pm.getPackageInfo(it, 0) }.isSuccess
        }?.let { return it }
        return pm.getInstalledApplications(0).firstOrNull {
            pm.getApplicationLabel(it).toString().trim().equals("Happ", true)
        }?.packageName
    }

    /** Отправить профиль маршрутизации в Happ. -> null если ок, иначе текст ошибки. */
    fun sendToHapp(ctx: Context, s: Settings): String? = try {
        ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(HappRouting.deepLink(s))).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        null
    } catch (e: Exception) {
        t("Happ не открылся: ", "Couldn't open Happ: ") + (e.message ?: "")
    }

    fun openHapp(ctx: Context) {
        happPackage(ctx)?.let { p -> ctx.packageManager.getLaunchIntentForPackage(p)?.let { ctx.startActivity(it) } }
    }

    /** Внешний IP и страна через трассировку Cloudflare. */
    suspend fun checkIp(): Pair<String, String?> = withContext(Dispatchers.IO) {
        val c = URL("https://www.cloudflare.com/cdn-cgi/trace").openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        c.readTimeout = 8000
        val kv = c.inputStream.bufferedReader().readLines().mapNotNull { l ->
            l.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] }
        }.toMap()
        (kv["ip"] ?: "?") to kv["loc"]
    }

    /** IP, который видит проверочный сайт из «сайтов напрямую». */
    suspend fun probeDirectIp(): String = withContext(Dispatchers.IO) {
        val c = URL(HappRouting.PROBE_URL).openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        c.readTimeout = 8000
        c.setRequestProperty("User-Agent", "curl/8")
        c.inputStream.bufferedReader().readText().trim()
    }

    /** true — профиль в Happ действует, false — нет, null — не удалось проверить (или VPN выключен). */
    suspend fun bypassWorks(): Boolean? = runCatching {
        val vpnIp = checkIp().first
        val direct = probeDirectIp()
        direct != vpnIp
    }.getOrNull()

    /** QR-код ссылки на профиль. */
    fun qr(text: String, size: Int = 900): android.graphics.Bitmap {
        val m = com.google.zxing.qrcode.QRCodeWriter().encode(
            text, com.google.zxing.BarcodeFormat.QR_CODE, size, size,
            mapOf(com.google.zxing.EncodeHintType.MARGIN to 1, com.google.zxing.EncodeHintType.ERROR_CORRECTION to
                com.google.zxing.qrcode.decoder.ErrorCorrectionLevel.L),
        )
        val bmp = android.graphics.Bitmap.createBitmap(m.width, m.height, android.graphics.Bitmap.Config.RGB_565)
        for (x in 0 until m.width) for (y in 0 until m.height) bmp.setPixel(x, y, if (m[x, y]) 0xFF000000.toInt() else -1)
        return bmp
    }

    suspend fun listApps(ctx: Context): List<AppEntry> = withContext(Dispatchers.IO) {
        val pm = ctx.packageManager
        pm.getInstalledApplications(0).filter { it.packageName != ctx.packageName }.map {
            AppEntry(
                it.packageName, pm.getApplicationLabel(it).toString(),
                (it.flags and ApplicationInfo.FLAG_SYSTEM) != 0 && pm.getLaunchIntentForPackage(it.packageName) == null,
                runCatching { pm.getApplicationIcon(it) }.getOrNull(),
            )
        }.sortedBy { it.label.lowercase() }
    }

    fun hasUsageAccess(ctx: Context): Boolean {
        val ops = ctx.getSystemService(AppOpsManager::class.java)
        @Suppress("DEPRECATION")
        val mode = ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), ctx.packageName)
        return mode == AppOpsManager.MODE_ALLOWED
    }

    /** Трафик по приложениям (Wi-Fi + мобильный) за период. */
    suspend fun traffic(ctx: Context, sinceMs: Long): List<AppTraffic> = withContext(Dispatchers.IO) {
        val nsm = ctx.getSystemService(NetworkStatsManager::class.java)
        val byUid = HashMap<Int, Long>()
        for (type in listOf(ConnectivityManager.TYPE_WIFI, ConnectivityManager.TYPE_MOBILE)) {
            val stats = runCatching { nsm.querySummary(type, null, sinceMs, System.currentTimeMillis()) }.getOrNull() ?: continue
            val b = NetworkStats.Bucket()
            while (stats.hasNextBucket()) {
                stats.getNextBucket(b)
                byUid[b.uid] = (byUid[b.uid] ?: 0) + b.rxBytes + b.txBytes
            }
            stats.close()
        }
        val pm = ctx.packageManager
        byUid.filter { it.value > 0 }.mapNotNull { (uid, bytes) ->
            val pkg = pm.getPackagesForUid(uid)?.firstOrNull()
            val info = pkg?.let { runCatching { pm.getApplicationInfo(it, 0) }.getOrNull() }
            val label = info?.let { pm.getApplicationLabel(it).toString() } ?: when (uid) {
                0, 1000 -> t("Система", "System")
                -4 -> t("Удалённые приложения", "Removed apps")
                -5 -> t("Точка доступа", "Hotspot")
                else -> "uid $uid"
            }
            AppTraffic(pkg ?: "uid:$uid", label, info?.let { runCatching { pm.getApplicationIcon(it) }.getOrNull() }, bytes)
        }.groupBy { it.label }.map { (_, v) -> v.first().copy(bytes = v.sumOf { it.bytes }) }
            .sortedByDescending { it.bytes }
    }
}

fun human(bytes: Long): String {
    val kb = bytes / 1024.0
    return when {
        kb >= 1024 * 1024 -> "%.2f ГБ".format(kb / 1024 / 1024)
        kb >= 1024 -> "%.1f МБ".format(kb / 1024)
        else -> "%.0f КБ".format(kb)
    }.let { if (L.lang == "en") it.replace("ГБ", "GB").replace("МБ", "MB").replace("КБ", "KB") else it }
}
