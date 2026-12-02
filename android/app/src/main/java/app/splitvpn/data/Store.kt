package app.splitvpn.data

import android.content.Context
import app.splitvpn.App
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/** Список сайтов по ссылке (по строке на домен). kind: direct / proxy / block. */
@Serializable
data class RemoteList(
    val url: String,
    val kind: String = "direct",
    val domains: List<String> = emptyList(),
    val updated: Long = 0,
    val error: String? = null,
)

@Serializable
data class Settings(
    val directHosts: List<String> = emptyList(),
    val presets: Set<String> = setOf("banks"),
    val ruAll: Boolean = false,              // все российские сайты и IP напрямую (geosite/geoip)
    val profileName: String = "Happ Split",
    val directApps: Set<String> = emptySet(), // приложения, которые пользователь отметил «напрямую» в Happ
    val theme: String = "system",
    val lang: String = "system",
    val watchVpn: Boolean = false,            // уведомлять, если VPN упал
    val lastSent: Long = 0,
    val autoCheck: Boolean = true,            // проверять, действует ли профиль в Happ
    val autoResend: Boolean = false,          // если не действует — сразу отправить заново
    val lastCheckOk: Boolean? = null,
    val blockAds: Boolean = false,
    val lists: List<RemoteList> = emptyList(),
    val checkSites: List<String> = listOf(
        "gosuslugi.ru", "sberbank.ru", "ya.ru", "vk.com", "ozon.ru", "youtube.com", "instagram.com",
        "x.com", "chatgpt.com", "claude.ai", "discord.com", "telegram.org",
    ),
)

object Store {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private val prefs by lazy { App.application.getSharedPreferences("happsplit", Context.MODE_PRIVATE) }
    private val _state = MutableStateFlow(load())
    val state: StateFlow<Settings> = _state

    private fun load(): Settings = runCatching {
        App.application.getSharedPreferences("happsplit", Context.MODE_PRIVATE)
            .getString("settings", null)?.let { json.decodeFromString<Settings>(it) }
    }.getOrNull() ?: Settings()

    @Synchronized
    fun update(block: (Settings) -> Settings) {
        val next = block(_state.value)
        _state.value = next
        prefs.edit().putString("settings", json.encodeToString(next)).apply()
    }

    val current: Settings get() = _state.value
}
