package app.splitvpn.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import java.util.Locale

// Те же цвета, что у Happ Split на компьютере
val Ok = Color(0xFF3ECF7A)
val Bad = Color(0xFFFF6B6B)
val Warn = Color(0xFFF0B54A)

private val Dark = darkColorScheme(
    primary = Color(0xFF5B8CFF), onPrimary = Color(0xFF0D1117),
    background = Color(0xFF15171C), surface = Color(0xFF1F2229), surfaceVariant = Color(0xFF272B33),
    onBackground = Color(0xFFECEEF2), onSurface = Color(0xFFECEEF2), onSurfaceVariant = Color(0xFFA3A9B4),
    outline = Color(0xFF333842), secondaryContainer = Color(0xFF22304D), onSecondaryContainer = Color(0xFFECEEF2),
)
private val Light = lightColorScheme(
    primary = Color(0xFF2F6FED), onPrimary = Color.White,
    background = Color(0xFFF4F5F7), surface = Color.White, surfaceVariant = Color(0xFFEEF0F3),
    onBackground = Color(0xFF16181D), onSurface = Color(0xFF16181D), onSurfaceVariant = Color(0xFF5F6672),
    outline = Color(0xFFDFE2E7), secondaryContainer = Color(0xFFE3ECFD), onSecondaryContainer = Color(0xFF16181D),
)

@Composable
fun SplitTheme(theme: String, content: @Composable () -> Unit) {
    val dark = when (theme) { "dark" -> true; "light" -> false; else -> isSystemInDarkTheme() }
    MaterialTheme(colorScheme = if (dark) Dark else Light, content = content)
}

/** Перевод: русский или английский по настройке/системе. */
object L {
    var lang = "ru"
    fun set(pref: String) {
        lang = when (pref) {
            "ru", "en" -> pref
            else -> if (Locale.getDefault().language in setOf("ru", "uk", "be")) "ru" else "en"
        }
    }
}

fun t(ru: String, en: String) = if (L.lang == "en") en else ru

fun flag(code: String?): String {
    val c = code?.uppercase() ?: return ""
    if (c.length != 2 || !c.all { it in 'A'..'Z' }) return ""
    return String(Character.toChars(0x1F1E6 + (c[0] - 'A'))) + String(Character.toChars(0x1F1E6 + (c[1] - 'A')))
}
