package app.splitvpn.data

import android.content.Context
import app.splitvpn.App
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

@Serializable
data class Server(
    val id: String,
    val name: String,
    val link: String,
    val outbound: String? = null,   // JSON outbound sing-box; null — не поддерживается
    val error: String? = null,      // почему не поддерживается
    val host: String = "",
    val port: Int = 0,
    val ping: Int? = null,          // мс, -1 — недоступен
)

@Serializable
data class Settings(
    val subUrl: String = "",
    val subUpdated: Long = 0,
    val servers: List<Server> = emptyList(),
    val selected: String? = null,
    // apps: "exclude" — всё через VPN, кроме выбранных; "include" — через VPN только выбранные
    val appMode: String = "exclude",
    val apps: Set<String> = emptySet(),
    val directHosts: List<String> = emptyList(),
    val presets: Set<String> = emptySet(),
    val theme: String = "system",
    val lang: String = "system",
    val autoUpdateHours: Int = 12,
)

object Store {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private val prefs by lazy { App.application.getSharedPreferences("splitvpn", Context.MODE_PRIVATE) }
    private val _state = MutableStateFlow(load())
    val state: StateFlow<Settings> = _state

    private fun load(): Settings = runCatching {
        App.application.getSharedPreferences("splitvpn", Context.MODE_PRIVATE)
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
