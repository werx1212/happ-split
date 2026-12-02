package app.splitvpn.ui

import android.Manifest
import android.content.Intent
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.Bundle
import android.provider.Settings as AndroidSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Apps
import androidx.compose.material.icons.filled.BarChart
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.VpnKey
import androidx.compose.material.icons.filled.VpnKeyOff
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.graphics.drawable.toBitmap
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import app.splitvpn.BuildConfig
import app.splitvpn.data.HappRouting
import app.splitvpn.data.Presets
import app.splitvpn.data.Store
import app.splitvpn.watch.WatchService
import kotlinx.coroutines.async
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    companion object {
        const val ACTION_RESEND = "app.splitvpn.RESEND"
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == ACTION_RESEND) sendRouting(this)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (intent?.action == ACTION_RESEND) sendRouting(this)
        if (Store.current.watchVpn) runCatching { WatchService.start(this) }
        setContent {
            val s by Store.state.collectAsState()
            L.set(s.lang)
            SplitTheme(s.theme) { Root() }
        }
    }
}

private enum class Tab(val ru: String, val en: String, val icon: ImageVector) {
    Home("Главная", "Home", Icons.Filled.Home),
    Sites("Сайты", "Sites", Icons.Filled.Language),
    Apps("Приложения", "Apps", Icons.Filled.Apps),
    Traffic("Трафик", "Traffic", Icons.Filled.BarChart),
    Settings("Настройки", "Settings", Icons.Filled.Settings),
}

@Composable
private fun Root() {
    var tab by remember { mutableStateOf(Tab.Home) }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                Tab.entries.forEach { tb ->
                    NavigationBarItem(
                        selected = tab == tb, onClick = { tab = tb },
                        icon = { Icon(tb.icon, null) }, label = { Text(t(tb.ru, tb.en), fontSize = 11.sp) },
                    )
                }
            }
        },
    ) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (tab) {
                Tab.Home -> HomeScreen { tab = it }
                Tab.Sites -> SitesScreen()
                Tab.Apps -> AppsScreen()
                Tab.Traffic -> TrafficScreen()
                Tab.Settings -> SettingsScreen()
            }
        }
    }
}

// ---------- общие элементы ----------

@Composable
private fun Section(title: String, sub: String? = null, content: @Composable () -> Unit) {
    Card(
        Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
            sub?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp) }
            content()
        }
    }
}

@Composable
private fun ScreenColumn(title: String, content: @Composable () -> Unit) {
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Text(title, fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        item { Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { content() } }
    }
}

@Composable
private fun Muted(text: String, size: Int = 13) =
    Text(text, fontSize = size.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)

/** Следим за VPN, пока экран открыт. */
@Composable
private fun rememberVpnUp(): Boolean {
    val ctx = LocalContext.current
    var up by remember { mutableStateOf(WatchService.vpnActive(ctx)) }
    DisposableEffect(Unit) {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) { up = WatchService.vpnActive(ctx) }
            override fun onLost(network: Network) { up = WatchService.vpnActive(ctx) }
        }
        cm.registerNetworkCallback(
            NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_VPN)
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN).build(), cb,
        )
        onDispose { runCatching { cm.unregisterNetworkCallback(cb) } }
    }
    return up
}

// ---------- главная ----------

@Composable
private fun HomeScreen(go: (Tab) -> Unit) {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    val up = rememberVpnUp()
    var ip by remember { mutableStateOf<String?>(null) }
    var checking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val happ = remember { Actions.happPackage(ctx) }

    fun check() {
        checking = true
        scope.launch {
            ip = runCatching { Actions.checkIp().let { (a, c) -> "${flag(c)} ${countryName(c)} · $a" } }
                .getOrElse { t("не удалось проверить", "check failed") }
            checking = false
        }
    }
    LaunchedEffect(Unit) { if (s.lists.isNotEmpty()) Actions.refreshLists() }
    LaunchedEffect(up) {
        check()
        if (up && s.autoCheck && s.lastSent > 0) {
            val ok = Actions.bypassWorks()
            Store.update { it.copy(lastCheckOk = ok) }
            if (ok == false && s.autoResend) sendRouting(ctx)
        }
    }

    val color by animateColorAsState(if (up) Ok else Bad, label = "c")
    ScreenColumn("Happ Split") {
        Card(shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = color.copy(alpha = 0.14f))) {
            Row(Modifier.fillMaxWidth().padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(64.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
                    Icon(if (up) Icons.Filled.VpnKey else Icons.Filled.VpnKeyOff, null, tint = Color.White, modifier = Modifier.size(32.dp))
                }
                Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)) {
                    Text(if (up) t("VPN включён", "VPN is on") else t("VPN выключен", "VPN is off"),
                        fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                    Muted(ip ?: if (checking) t("Проверяю IP…", "Checking IP…") else "")
                }
            }
            Row(Modifier.padding(start = 18.dp, end = 18.dp, bottom = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { check() }, enabled = !checking) { Text(t("Проверить IP", "Check IP")) }
                if (happ != null) OutlinedButton(onClick = { Actions.openHapp(ctx) }) { Text(t("Открыть Happ", "Open Happ")) }
            }
        }
        if (happ == null) {
            Card(colors = CardDefaults.cardColors(containerColor = Warn.copy(alpha = 0.15f))) {
                Text(t("Happ не найден на телефоне. Happ Split настраивает именно его — установите Happ.",
                    "Happ is not installed. Happ Split configures Happ."), Modifier.padding(14.dp))
            }
        }
        if (s.lastCheckOk == false && up) {
            Card(colors = CardDefaults.cardColors(containerColor = Bad.copy(alpha = 0.15f))) {
                Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(t("Сайты напрямую сейчас не работают: профиль в Happ выключен или затёрт провайдером.",
                        "Direct sites are not active: the profile in Happ is off or was replaced."), Modifier.weight(1f), fontSize = 13.sp)
                    TextButton(onClick = { sendRouting(ctx) }) { Text(t("Отправить", "Send")) }
                }
            }
        }
        val (sites, ips) = HappRouting.rules(s)
        Section(
            t("Сайты напрямую", "Direct sites"),
            t("Правил: ", "Rules: ") + (sites.size + ips.size) +
                if (s.lastSent > 0) t(" · отправлено в Happ ", " · sent to Happ ") +
                    java.text.SimpleDateFormat("dd.MM HH:mm").format(s.lastSent) else t(" · ещё не отправлено в Happ", " · not sent yet"),
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { sendRouting(ctx) }) { Text(t("Отправить в Happ", "Send to Happ")) }
                OutlinedButton(onClick = { go(Tab.Sites) }) { Text(t("Изменить", "Edit")) }
            }
        }
        Section(
            t("Защита от утечек", "Leak protection"),
            if (s.watchVpn) t("Сообщу, если VPN отключится.", "I'll notify you if the VPN drops.")
            else t("Включите уведомление о падении VPN и kill switch в настройках.", "Turn on alerts and kill switch in Settings."),
        ) {
            OutlinedButton(onClick = { go(Tab.Settings) }) { Text(t("Настроить", "Set up")) }
        }
    }
}

internal fun sendRouting(ctx: android.content.Context) {
    val err = Actions.sendToHapp(ctx, Store.current)
    if (err == null) Store.update { it.copy(lastSent = System.currentTimeMillis()) }
    else android.widget.Toast.makeText(ctx, err, android.widget.Toast.LENGTH_LONG).show()
}

private fun countryName(code: String?): String = when (code?.uppercase()) {
    "RU" -> t("Россия", "Russia"); "DE" -> t("Германия", "Germany"); "NL" -> t("Нидерланды", "Netherlands")
    "FI" -> t("Финляндия", "Finland"); "SE" -> t("Швеция", "Sweden"); "PL" -> t("Польша", "Poland")
    "FR" -> t("Франция", "France"); "GB" -> t("Великобритания", "UK"); "US" -> t("США", "USA")
    "TR" -> t("Турция", "Türkiye"); "KZ" -> t("Казахстан", "Kazakhstan"); "LV" -> t("Латвия", "Latvia")
    "EE" -> t("Эстония", "Estonia"); "LT" -> t("Литва", "Lithuania"); "AM" -> t("Армения", "Armenia")
    else -> code ?: ""
}

// ---------- сайты ----------

@Composable
private fun SitesScreen() {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    var input by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    ScreenColumn(t("Сайты напрямую", "Direct sites")) {
        Muted(t("Эти сайты Happ будет открывать напрямую, мимо VPN. Нажмите «Отправить в Happ» — Happ добавит и включит профиль маршрутизации «${s.profileName}».",
            "Happ will open these sites directly. Tap “Send to Happ” — Happ adds and enables the routing profile."))
        var showQr by remember { mutableStateOf(false) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = { sendRouting(ctx) }, Modifier.weight(1f)) { Text(t("Отправить в Happ", "Send to Happ")) }
            OutlinedButton(onClick = { showQr = true }) { Text("QR") }
        }
        if (showQr) QrDialog { showQr = false }
        BypassCheck()
        SiteCheckSection()
        Section(t("Готовые наборы", "Presets")) {
            Presets.all.forEach { p ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(p.title, fontWeight = FontWeight.Medium)
                        Muted(p.desc, 12)
                    }
                    Switch(p.id in s.presets, { on -> Store.update { st -> st.copy(presets = if (on) st.presets + p.id else st.presets - p.id) } })
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(t("Все российские сайты напрямую", "All Russian sites direct"), fontWeight = FontWeight.Medium)
                    Muted(t("По базам geosite/geoip (категория RU). Самый широкий вариант.", "Using geosite/geoip RU lists."), 12)
                }
                Switch(s.ruAll, { on -> Store.update { it.copy(ruAll = on) } })
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(t("Блокировать рекламу и трекеры", "Block ads and trackers"), fontWeight = FontWeight.Medium)
                    Muted(t("Happ будет отбрасывать запросы к рекламным сетям (geosite:category-ads-all). Если какой-то сайт сломается — выключите.",
                        "Happ drops requests to ad networks. Turn off if a site breaks."), 12)
                }
                Switch(s.blockAds, { on -> Store.update { it.copy(blockAds = on) } })
            }
        }
        ListsSection()
        Section(t("Свои адреса", "Your addresses"), t("example.com — только этот сайт, *.example.com — со всеми поддоменами, 1.2.3.4 или 1.2.3.0/24 — IP.",
            "example.com, *.example.com with subdomains, or an IP / subnet.")) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(input, { input = it }, Modifier.weight(1f), singleLine = true, placeholder = { Text("*.example.com") })
                Spacer(Modifier.width(8.dp))
                Button(onClick = {
                    val v = cleanHost(input)
                    if (v == null) msg = t("Нужен домен, *.домен, IP или подсеть", "Need a domain, *.domain, IP or subnet")
                    else {
                        msg = null
                        Store.update { st -> if (v in st.directHosts) st else st.copy(directHosts = st.directHosts + v) }
                        input = ""
                    }
                }) { Text("+") }
            }
            msg?.let { Text(it, color = Bad, fontSize = 13.sp) }
            s.directHosts.forEach { h ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(h, Modifier.weight(1f))
                    IconButton(onClick = { Store.update { st -> st.copy(directHosts = st.directHosts - h) } }) {
                        Icon(Icons.Filled.Delete, t("Удалить", "Delete"))
                    }
                }
                HorizontalDivider()
            }
        }
        TextButton(onClick = {
            runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(HappRouting.OFF))) }
        }) { Text(t("Выключить маршрутизацию в Happ", "Turn off routing in Happ")) }
    }
}

/** Проверка доступности сайтов: ✅/❌ и каким маршрутом пойдёт по нашему профилю. */
@Composable
private fun SiteCheckSection() {
    val s by Store.state.collectAsState()
    val scope = rememberCoroutineScope()
    var results by remember { mutableStateOf<Map<String, Actions.SiteCheck>>(emptyMap()) }
    var busy by remember { mutableStateOf(false) }
    var newSite by remember { mutableStateOf("") }
    Section(t("Проверка сайтов", "Site check"),
        t("Открываются ли важные сайты сейчас и как они пойдут: напрямую или через VPN.",
            "Whether important sites open now and which route they take.")) {
        OutlinedButton(enabled = !busy, onClick = {
            busy = true
            scope.launch {
                results = emptyMap()
                val st = Store.current
                kotlinx.coroutines.coroutineScope {
                    st.checkSites.map { h -> async(kotlinx.coroutines.Dispatchers.IO) { Actions.checkSite(h, st) } }
                        .forEach { d -> val r = d.await(); results = results + (r.host to r) }
                }
                busy = false
            }
        }) { Text(if (busy) t("Проверяю…", "Checking…") else t("Проверить все", "Check all")) }
        s.checkSites.forEach { h ->
            val r = results[h]
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(when { r == null -> "·"; r.ok -> "✅"; else -> "❌" }, Modifier.width(28.dp))
                Column(Modifier.weight(1f)) {
                    Text(h)
                    if (r != null) Muted((if (r.direct) t("напрямую", "direct") else t("через VPN", "via VPN")) +
                        " · ${r.ms} мс" + if (r.note.isNotEmpty()) " · ${r.note}" else "", 11)
                }
                if (r != null && !r.ok && !r.direct) {
                    TextButton(onClick = {
                        Store.update { st -> if ("*.$h" in st.directHosts) st else st.copy(directHosts = st.directHosts + "*.$h") }
                    }) { Text(t("Напрямую", "Direct"), fontSize = 12.sp) }
                }
                IconButton(onClick = { Store.update { st -> st.copy(checkSites = st.checkSites - h) } }) {
                    Icon(Icons.Filled.Delete, t("Убрать", "Remove"))
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(newSite, { newSite = it }, Modifier.weight(1f), singleLine = true, placeholder = { Text("example.com") })
            Spacer(Modifier.width(8.dp))
            Button(onClick = {
                cleanHost(newSite)?.removePrefix("*.")?.let { v ->
                    Store.update { st -> if (v in st.checkSites) st else st.copy(checkSites = st.checkSites + v) }
                    newSite = ""
                }
            }) { Text("+") }
        }
        Muted(t("Если сайт не открывается через VPN — нажмите «Напрямую» и затем «Отправить в Happ».",
            "If a site fails via VPN, tap “Direct” and then “Send to Happ”."), 12)
    }
}

/** Подписка на списки сайтов по ссылке (обновляются раз в сутки). */
@Composable
private fun ListsSection() {
    val s by Store.state.collectAsState()
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("direct") }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }
    val kinds = listOf("direct" to t("Напрямую", "Direct"), "proxy" to t("Через VPN", "Via VPN"), "block" to t("Блокировать", "Block"))
    Section(t("Списки сайтов по ссылке", "Site lists by URL"),
        t("Подпишитесь на список, который ведут другие (по домену на строку): Happ Split будет обновлять его раз в сутки. После обновления нажмите «Отправить в Happ».",
            "Subscribe to a list (one domain per line); refreshed daily. Then tap “Send to Happ”.")) {
        s.lists.forEach { l ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(l.url.substringAfter("://").take(48), maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 13.sp)
                    Muted((kinds.toMap()[l.kind] ?: l.kind) + " · " + t("доменов: ", "domains: ") + l.domains.size +
                        (l.error?.let { " · ⚠ $it" } ?: ""), 11)
                }
                IconButton(onClick = { Store.update { st -> st.copy(lists = st.lists.filterNot { it.url == l.url }) } }) {
                    Icon(Icons.Filled.Delete, t("Удалить", "Delete"))
                }
            }
        }
        OutlinedTextField(url, { url = it }, Modifier.fillMaxWidth(), singleLine = true, placeholder = { Text("https://…/list.txt") })
        Choice(kinds, kind) { kind = it }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(enabled = !busy && url.startsWith("http"), onClick = {
                busy = true
                msg = null
                scope.launch {
                    runCatching { Actions.fetchList(url) }.onSuccess { d ->
                        if (d.isEmpty()) msg = t("В списке не нашлось доменов", "No domains found")
                        else {
                            Store.update { st -> st.copy(lists = st.lists.filterNot { it.url == url.trim() } +
                                app.splitvpn.data.RemoteList(url.trim(), kind, d, System.currentTimeMillis())) }
                            msg = t("Добавлено доменов: ", "Domains added: ") + d.size
                            url = ""
                        }
                    }.onFailure { msg = it.message }
                    busy = false
                }
            }) { Text(if (busy) t("Загружаю…", "Loading…") else t("Подписаться", "Subscribe")) }
            if (s.lists.isNotEmpty()) OutlinedButton(enabled = !busy, onClick = {
                busy = true
                scope.launch { Actions.refreshLists(force = true); busy = false }
            }) { Text(t("Обновить", "Refresh")) }
        }
        msg?.let { Muted(it, 12) }
    }
}

/** QR-код профиля: отсканировать в Happ на другом телефоне (или камерой — откроется Happ). */
@Composable
private fun QrDialog(close: () -> Unit) {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    val link = remember(s) { HappRouting.deepLink(s) }
    val bmp = remember(link) { runCatching { Actions.qr(link).asImageBitmap() }.getOrNull() }
    androidx.compose.material3.AlertDialog(
        onDismissRequest = close,
        title = { Text(t("Профиль «${s.profileName}»", "Profile “${s.profileName}”")) },
        text = {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (bmp != null) {
                    Image(bmp, null, Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(Color.White).padding(8.dp))
                } else {
                    Text(t("Слишком много адресов для QR-кода — используйте «Копировать ссылку».", "Too long for a QR code."), color = Bad)
                }
                Muted(t("Отсканируйте камерой другого телефона или в Happ — профиль добавится и включится.",
                    "Scan with another phone's camera or in Happ."), 12)
            }
        },
        confirmButton = { TextButton(onClick = close) { Text(t("Готово", "Done")) } },
        dismissButton = {
            TextButton(onClick = {
                val cm = ctx.getSystemService(android.content.ClipboardManager::class.java)
                cm.setPrimaryClip(android.content.ClipData.newPlainText("happ", link))
                android.widget.Toast.makeText(ctx, t("Ссылка скопирована", "Link copied"), android.widget.Toast.LENGTH_SHORT).show()
            }) { Text(t("Копировать ссылку", "Copy link")) }
        },
    )
}

/** Проверка: действует ли профиль в Happ (сайт из списка «напрямую» видит другой IP, чем остальные). */
@Composable
private fun BypassCheck() {
    val scope = rememberCoroutineScope()
    var result by remember { mutableStateOf<Pair<Boolean?, String>?>(null) }
    var busy by remember { mutableStateOf(false) }
    Section(t("Проверить обход", "Check bypass"),
        t("Сравню IP через VPN и через сайт из списка «напрямую». Если они разные — профиль в Happ работает.",
            "Compares the VPN IP with the IP seen by a direct-listed site.")) {
        OutlinedButton(enabled = !busy, onClick = {
            busy = true
            scope.launch {
                result = runCatching {
                    val (vpnIp, vpnCc) = Actions.checkIp()
                    val direct = Actions.probeDirectIp()
                    if (direct == vpnIp) false to t("Не работает: сайты из списка тоже идут через VPN ($vpnIp, ${flag(vpnCc)}). Нажмите «Отправить в Happ» и проверьте, что в Happ включён профиль «${Store.current.profileName}».",
                        "Not working: direct sites also go via VPN.")
                    else true to t("Работает: через VPN — ${flag(vpnCc)} $vpnIp, напрямую — $direct.", "Works: VPN $vpnIp, direct $direct.")
                }.getOrElse { null to t("Не удалось проверить: ", "Check failed: ") + it.message }
                busy = false
            }
        }) { Text(if (busy) t("Проверяю…", "Checking…") else t("Проверить", "Check")) }
        result?.let { (ok, text) -> Text(text, color = when (ok) { true -> Ok; false -> Bad; null -> Warn }, fontSize = 13.sp) }
    }
}

private fun cleanHost(raw: String): String? {
    val r = raw.trim()
    if (Regex("^\\d{1,3}(\\.\\d{1,3}){3}(/\\d{1,2})?$").matches(r)) return r
    var v = r.lowercase().removePrefix("https://").removePrefix("http://").substringBefore("/")
    if (v.isEmpty()) return null
    val star = v.startsWith("*.")
    v = v.removePrefix("*.").substringBefore(":")
    val ok = Regex("^(?!-)[a-z0-9-]{1,63}(?<!-)(\\.(?!-)[a-z0-9-]{1,63}(?<!-))+$").matches(v)
    return if (ok) (if (star) "*.$v" else v) else null
}

// ---------- приложения ----------

@Composable
private fun AppsScreen() {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    var apps by remember { mutableStateOf<List<AppEntry>?>(null) }
    var query by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { apps = Actions.listApps(ctx) }
    val hints = (apps ?: emptyList()).filter { it.pkg in Presets.directAppHints }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item { Text(t("Приложения", "Apps"), fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        item {
            Section(
                t("Как это работает", "How it works"),
                t("Маршрут по приложениям Android даёт настраивать только самому VPN-приложению. Отметьте здесь, что должно идти напрямую, — получите готовый список, а затем в Happ откройте раздельное туннелирование по приложениям и отметьте те же программы.",
                    "Only the VPN app itself can route per app. Tick apps here to get a list, then mark the same apps in Happ's per-app settings."),
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { Actions.openHapp(ctx) }) { Text(t("Открыть Happ", "Open Happ")) }
                    OutlinedButton(enabled = s.directApps.isNotEmpty(), onClick = {
                        val names = (apps ?: emptyList()).filter { it.pkg in s.directApps }.joinToString("\n") { it.label }
                        val cm = ctx.getSystemService(android.content.ClipboardManager::class.java)
                        cm.setPrimaryClip(android.content.ClipData.newPlainText("apps", names))
                        android.widget.Toast.makeText(ctx, t("Список скопирован", "List copied"), android.widget.Toast.LENGTH_SHORT).show()
                    }) { Text(t("Копировать список", "Copy list")) }
                }
            }
        }
        item { WorkProfileGuide() }
        if (hints.any { it.pkg !in s.directApps }) item {
            Card(colors = CardDefaults.cardColors(containerColor = Warn.copy(alpha = 0.15f))) {
                Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("💡 " + t("Банки, госуслуги и российские сервисы лучше пускать напрямую: ", "Banks are best direct: ") +
                        hints.filter { it.pkg !in s.directApps }.joinToString { it.label }, Modifier.weight(1f), fontSize = 13.sp)
                    TextButton(onClick = { Store.update { st -> st.copy(directApps = st.directApps + hints.map { it.pkg }) } }) {
                        Text(t("Отметить", "Tick"))
                    }
                }
            }
        }
        item {
            OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
                placeholder = { Text(t("Поиск приложения", "Search apps")) })
        }
        if (apps == null) item { Text(t("Загружаю список…", "Loading…")) }
        val list = (apps ?: emptyList()).filter { (!it.system || it.pkg in s.directApps) &&
            (query.isBlank() || it.label.contains(query, true) || it.pkg.contains(query, true)) }
            .sortedByDescending { it.pkg in s.directApps }
        items(list, key = { it.pkg }) { a ->
            val checked = a.pkg in s.directApps
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable {
                    Store.update { st -> st.copy(directApps = if (checked) st.directApps - a.pkg else st.directApps + a.pkg) }
                }.padding(vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val bmp = remember(a.pkg) { runCatching { a.icon?.toBitmap(96, 96)?.asImageBitmap() }.getOrNull() }
                if (bmp != null) Image(bmp, null, Modifier.size(36.dp)) else Spacer(Modifier.size(36.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(a.label, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Muted(if (checked) t("напрямую", "direct") else a.pkg, 11)
                }
                Checkbox(checked, null)
            }
        }
    }
}

/** Рабочий профиль: Госуслуги и банки там не видят VPN из основного профиля. */
@Composable
private fun WorkProfileGuide() {
    val ctx = LocalContext.current
    var open by remember { mutableStateOf(false) }
    val hasWork = remember {
        val um = ctx.getSystemService(android.os.UserManager::class.java)
        um.userProfiles.size > 1
    }
    fun installed(pkg: String) = runCatching { ctx.packageManager.getPackageInfo(pkg, 0) }.isSuccess
    val shelter = remember { listOf("net.typeblog.shelter", "com.oasisfeng.island", "com.oasisfeng.island.fdroid").firstOrNull { installed(it) } }

    fun store(pkg: String) {
        val market = Intent(Intent.ACTION_VIEW, android.net.Uri.parse("market://details?id=$pkg"))
        val web = Intent(Intent.ACTION_VIEW, android.net.Uri.parse(
            if (pkg == "net.typeblog.shelter") "https://f-droid.org/packages/net.typeblog.shelter/"
            else "https://play.google.com/store/apps/details?id=$pkg"))
        runCatching { ctx.startActivity(market) }.onFailure { runCatching { ctx.startActivity(web) } }
    }

    Section(
        t("Госуслуги и банки видят VPN?", "Banking apps detect the VPN?"),
        if (hasWork) t("Рабочий профиль уже есть ✓ Установите туда Госуслуги и банки — там VPN не будет.",
            "A work profile exists ✓ Install banking apps there — no VPN inside.")
        else t("Лучшее решение — рабочий профиль: VPN включается отдельно для каждого профиля, и приложения там его не видят. Root не нужен.",
            "Best fix: a work profile — the VPN is per profile, apps there don't see it."),
    ) {
        TextButton(onClick = { open = !open }) {
            Text(if (open) t("Скрыть инструкцию", "Hide steps") else t("Как настроить (5 минут)", "How to set up (5 min)"))
        }
        if (open) {
            val steps = listOf(
                t("Установите Shelter (бесплатно, открытый код) или Island — они создают рабочий профиль.",
                    "Install Shelter (free, open source) or Island — they create a work profile."),
                t("Откройте его и пройдите настройку: Android спросит разрешение создать рабочий профиль. Иконки рабочих приложений будут с портфелем 💼.",
                    "Open it and finish setup; Android asks to create a work profile. Work apps get a 💼 badge."),
                t("В Shelter: вкладка «Основной» → Госуслуги → «Клонировать в рабочий профиль». Так же для банков. Или установите их заново из Google Play во вкладке «Работа».",
                    "In Shelter: Main tab → Gosuslugi → “Clone to work profile”. Same for banks."),
                t("Открывайте Госуслуги и банки с портфелем 💼. Happ в рабочий профиль не ставьте — там должно быть без VPN.",
                    "Use the 💼 copies. Don't install Happ in the work profile."),
                t("Старые копии в основном профиле можно удалить, чтобы не путаться.",
                    "You can remove the old copies from the main profile."),
            )
            steps.forEachIndexed { i, st -> Text("${i + 1}. $st", fontSize = 13.sp) }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (shelter != null) {
                    Button(onClick = { ctx.packageManager.getLaunchIntentForPackage(shelter)?.let { ctx.startActivity(it) } }) {
                        Text(t("Открыть Shelter", "Open Shelter"))
                    }
                } else {
                    Button(onClick = { store("net.typeblog.shelter") }) { Text(t("Скачать Shelter", "Get Shelter")) }
                    OutlinedButton(onClick = { store("com.oasisfeng.island") }) { Text("Island") }
                }
            }
            Muted(t("Если в телефоне есть «Второе пространство» или «Двойные приложения» — они тоже подходят.",
                "Built-in “Second space” / “Dual apps” also work."), 12)
        }
    }
}

// ---------- трафик ----------

@Composable
private fun TrafficScreen() {
    val ctx = LocalContext.current
    var access by remember { mutableStateOf(Actions.hasUsageAccess(ctx)) }
    var period by remember { mutableIntStateOf(1) }
    var data by remember { mutableStateOf<List<AppTraffic>?>(null) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(lifecycle) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) access = Actions.hasUsageAccess(ctx) }
        lifecycle.addObserver(obs)
        onDispose { lifecycle.removeObserver(obs) }
    }
    LaunchedEffect(access, period) {
        if (access) {
            data = null
            val since = when (period) {
                0 -> java.util.Calendar.getInstance().apply {
                    set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
                }.timeInMillis
                1 -> System.currentTimeMillis() - 7 * 86400_000L
                else -> System.currentTimeMillis() - 30 * 86400_000L
            }
            data = runCatching { Actions.traffic(ctx, since) }.getOrDefault(emptyList())
        }
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item { Text(t("Трафик", "Traffic"), fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        if (!access) {
            item {
                Section(t("Нужно разрешение", "Permission needed"),
                    t("Чтобы показать трафик по приложениям, разрешите Happ Split «Доступ к статистике использования».",
                        "Allow “Usage access” to see traffic per app.")) {
                    Button(onClick = { ctx.startActivity(Intent(AndroidSettings.ACTION_USAGE_ACCESS_SETTINGS)) }) {
                        Text(t("Открыть настройки", "Open settings"))
                    }
                }
            }
        } else {
            item {
                Choice(listOf("0" to t("Сегодня", "Today"), "1" to t("7 дней", "7 days"), "2" to t("30 дней", "30 days")),
                    period.toString()) { period = it.toInt() }
            }
            item {
                val total = data?.sumOf { it.bytes } ?: 0
                Muted(t("Всего: ", "Total: ") + human(total) + t(" (Wi-Fi и мобильный)", " (Wi-Fi + mobile)"))
            }
            if (data == null) item { Text(t("Считаю…", "Counting…")) }
            val max = data?.maxOfOrNull { it.bytes }?.coerceAtLeast(1) ?: 1
            items(data ?: emptyList(), key = { it.pkg + it.label }) { a ->
                Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    val bmp = remember(a.pkg) { runCatching { a.icon?.toBitmap(96, 96)?.asImageBitmap() }.getOrNull() }
                    if (bmp != null) Image(bmp, null, Modifier.size(32.dp)) else Spacer(Modifier.size(32.dp))
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Row {
                            Text(a.label, Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(human(a.bytes), fontSize = 13.sp)
                        }
                        Box(Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp)).background(MaterialTheme.colorScheme.surfaceVariant)) {
                            Box(Modifier.fillMaxWidth(a.bytes.toFloat() / max).height(5.dp).clip(RoundedCornerShape(3.dp))
                                .background(MaterialTheme.colorScheme.primary))
                        }
                    }
                }
            }
        }
    }
}

// ---------- настройки ----------

@Composable
private fun SettingsScreen() {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    val notifPerm = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    ScreenColumn(t("Настройки", "Settings")) {
        Section(t("Уведомлять, если VPN отключился", "Alert when the VPN drops"),
            t("Happ Split будет следить за VPN в фоне (значок в шторке) и сразу сообщит, если трафик пошёл без VPN.",
                "Watches the VPN in the background and alerts you if it drops.")) {
            Switch(s.watchVpn, { on ->
                Store.update { it.copy(watchVpn = on) }
                if (on) {
                    if (Build.VERSION.SDK_INT >= 33) notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
                    WatchService.start(ctx)
                } else WatchService.stop(ctx)
            })
        }
        Section("Kill switch", t("Чтобы приложения вообще не выходили в интернет мимо VPN: в настройках Android откройте «VPN» → ⚙ у Happ → включите «Постоянный VPN» и «Блокировать соединения без VPN».",
            "In Android VPN settings open Happ and enable “Always-on VPN” and “Block connections without VPN”.")) {
            Button(onClick = { ctx.startActivity(Intent(AndroidSettings.ACTION_VPN_SETTINGS)) }) { Text(t("Открыть настройки VPN", "Open VPN settings")) }
        }
        Section(t("Следить за профилем в Happ", "Watch the Happ profile"),
            t("Провайдер может затереть профиль своим. Проверяю, работают ли сайты напрямую, при открытии приложения и после включения VPN.",
                "Checks that direct sites still work on launch and after the VPN turns on.")) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t("Проверять", "Check"), Modifier.weight(1f))
                Switch(s.autoCheck, { on -> Store.update { it.copy(autoCheck = on) } })
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(t("Отправлять заново сам", "Re-send automatically"))
                    Muted(t("При открытии приложения, если профиль не действует (откроется Happ).", "On launch, if not active (opens Happ)."), 12)
                }
                Switch(s.autoResend, { on -> Store.update { it.copy(autoResend = on) } }, enabled = s.autoCheck)
            }
        }
        Section(t("Профиль в Happ", "Happ profile"), t("Под этим именем профиль маршрутизации появится в Happ. Повторная отправка обновляет его.",
            "Routing profile name in Happ. Sending again updates it.")) {
            var name by remember { mutableStateOf(s.profileName) }
            OutlinedTextField(name, { name = it; if (it.isNotBlank()) Store.update { st -> st.copy(profileName = it.trim()) } },
                Modifier.fillMaxWidth(), singleLine = true)
        }
        Section(t("Оформление", "Appearance")) {
            Choice(listOf("system" to t("Как в системе", "System"), "light" to t("Светлая", "Light"), "dark" to t("Тёмная", "Dark")), s.theme) { v ->
                Store.update { it.copy(theme = v) }
            }
            Choice(listOf("system" to t("Язык системы", "System"), "ru" to "Русский", "en" to "English"), s.lang) { v ->
                Store.update { it.copy(lang = v) }
            }
        }
        Section(t("О приложении", "About")) {
            Text("Happ Split ${BuildConfig.VERSION_NAME}")
            Muted(t("Спутник для VPN-клиента Happ: сайты напрямую, проверка IP, слежение за VPN, трафик. Открытый код, GPL-3.0. Не связан с разработчиками Happ.",
                "Companion for the Happ VPN client. Open source, GPL-3.0. Not affiliated with Happ."), 12)
            TextButton(onClick = { ctx.startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://github.com/werx1212/happ-split"))) }) {
                Text("GitHub")
            }
        }
    }
}

@Composable
private fun Choice(items: List<Pair<String, String>>, current: String, onPick: (String) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        items.forEachIndexed { i, (k, label) ->
            SegmentedButton(current == k, { onPick(k) }, SegmentedButtonDefaults.itemShape(i, items.size)) {
                Text(label, fontSize = 12.sp, maxLines = 1)
            }
        }
    }
}
