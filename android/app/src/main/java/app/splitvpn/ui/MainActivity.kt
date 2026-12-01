package app.splitvpn.ui

import android.Manifest
import android.content.ClipboardManager
import android.content.Intent
import android.net.VpnService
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
import androidx.compose.material.icons.filled.Dns
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.PowerSettingsNew
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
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
import app.splitvpn.BuildConfig
import app.splitvpn.core.SplitVpnService
import app.splitvpn.core.Status
import app.splitvpn.core.VpnState
import app.splitvpn.data.Presets
import app.splitvpn.data.Server
import app.splitvpn.data.Store
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val s by Store.state.collectAsState()
            L.set(s.lang)
            SplitTheme(s.theme) { Root() }
        }
    }
}

private enum class Tab(val ru: String, val en: String, val icon: ImageVector) {
    Home("Главная", "Home", Icons.Filled.Home),
    Servers("Серверы", "Servers", Icons.Filled.Dns),
    Apps("Приложения", "Apps", Icons.Filled.Apps),
    Sites("Сайты", "Sites", Icons.Filled.Language),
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
                Tab.Home -> HomeScreen { tab = Tab.Servers }
                Tab.Servers -> ServersScreen()
                Tab.Apps -> AppsScreen()
                Tab.Sites -> SitesScreen()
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
    LazyColumn(
        Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item { Text(title, fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        item { Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { content() } }
    }
}

private fun human(bytes: Long): String {
    val gb = bytes / 1024.0 / 1024 / 1024
    return if (gb >= 1) "%.1f ГБ".format(gb) else "%.0f МБ".format(bytes / 1024.0 / 1024)
}

// ---------- главная ----------

@Composable
private fun HomeScreen(openServers: () -> Unit) {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    val status by VpnState.status.collectAsState()
    val err by VpnState.error.collectAsState()
    val scope = rememberCoroutineScope()
    var ip by remember { mutableStateOf<String?>(null) }
    var showAdd by remember { mutableStateOf(false) }

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (it.resultCode == android.app.Activity.RESULT_OK) SplitVpnService.start(ctx)
    }
    val notifPerm = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33) notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
        // подписка старше N часов — обновим сами
        if (s.subUrl.isNotEmpty() && System.currentTimeMillis() - s.subUpdated > s.autoUpdateHours * 3600_000L) {
            runCatching { Actions.updateSubscription(s.subUrl) }
        }
    }
    LaunchedEffect(status) {
        ip = null
        if (status == Status.Started || status == Status.Stopped) {
            delay(if (status == Status.Started) 1500 else 300)
            ip = runCatching { Actions.checkIp().let { (a, c) -> "${flag(c)} $c · $a" } }
                .getOrElse { t("не удалось проверить", "check failed") }
        }
    }

    val on = status == Status.Started
    val color by animateColorAsState(
        when (status) {
            Status.Started -> Ok
            Status.Starting, Status.Stopping -> Warn
            Status.Stopped -> MaterialTheme.colorScheme.outline
        }, label = "c",
    )

    ScreenColumn("Split VPN") {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.height(12.dp))
            Box(
                Modifier.size(180.dp).clip(CircleShape).background(color.copy(alpha = 0.18f))
                    .clickable(enabled = status == Status.Started || status == Status.Stopped) {
                        if (on) {
                            SplitVpnService.stop(ctx)
                        } else if (s.servers.none { it.outbound != null }) {
                            showAdd = true
                        } else {
                            val intent = VpnService.prepare(ctx)
                            if (intent != null) permission.launch(intent) else SplitVpnService.start(ctx)
                        }
                    },
                contentAlignment = Alignment.Center,
            ) {
                Box(Modifier.size(128.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
                    Icon(Icons.Filled.PowerSettingsNew, null, Modifier.size(56.dp), tint = Color.White)
                }
            }
            Spacer(Modifier.height(16.dp))
            Text(
                when (status) {
                    Status.Started -> t("Подключено", "Connected")
                    Status.Starting -> t("Подключаюсь…", "Connecting…")
                    Status.Stopping -> t("Отключаюсь…", "Disconnecting…")
                    Status.Stopped -> t("Отключено", "Disconnected")
                }, fontSize = 22.sp, fontWeight = FontWeight.SemiBold,
            )
            ip?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        err?.let {
            Card(colors = CardDefaults.cardColors(containerColor = Bad.copy(alpha = 0.15f))) {
                Text(t("Ошибка: ", "Error: ") + it, Modifier.padding(14.dp), color = Bad)
            }
        }
        val cur = s.servers.firstOrNull { it.id == s.selected }
        Section(t("Сервер", "Server")) {
            if (cur == null) {
                Text(t("Подписка не добавлена", "No subscription yet"), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(onClick = { showAdd = true }) { Text(t("Добавить подписку", "Add subscription")) }
            } else {
                Row(Modifier.fillMaxWidth().clickable { openServers() }, verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(cur.name, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(t("нажмите, чтобы сменить", "tap to change"), fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    PingText(cur.ping)
                }
            }
            Actions.meta?.let { m ->
                val parts = buildList {
                    if (m.used != null) add(t("израсходовано ", "used ") + human(m.used) + (m.total?.let { " / " + human(it) } ?: ""))
                    if (m.expire != null) add(t("до ", "until ") + java.text.SimpleDateFormat("dd.MM.yyyy").format(m.expire * 1000))
                }
                if (parts.isNotEmpty()) Text(parts.joinToString(" · "), fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Section(t("Раздельное туннелирование", "Split tunneling")) {
            val appsText = if (s.appMode == "include") t("Через VPN только выбранные приложения: ", "Only selected apps use VPN: ")
            else t("Мимо VPN приложений: ", "Apps bypassing VPN: ")
            Text(appsText + s.apps.size, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(
                t("Сайтов напрямую: ", "Direct sites: ") +
                    (s.directHosts.size + s.presets.sumOf { Presets.hostsOf(it).size }),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (on) Text(t("Изменения вступят в силу после переподключения.", "Changes apply after reconnecting."),
                fontSize = 12.sp, color = Warn)
        }
    }
    if (showAdd) AddSubDialog { showAdd = false }
    @Suppress("UNUSED_VARIABLE") val unused = scope
}

@Composable
private fun PingText(ping: Int?) {
    when {
        ping == null -> Text("—", color = MaterialTheme.colorScheme.onSurfaceVariant)
        ping < 0 -> Text(t("нет ответа", "timeout"), color = Bad, fontSize = 13.sp)
        else -> Text("$ping ms", color = if (ping < 150) Ok else if (ping < 400) Warn else Bad, fontSize = 13.sp)
    }
}

@Composable
private fun AddSubDialog(close: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var url by remember { mutableStateOf(Store.current.subUrl) }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }
    AlertDialog(
        onDismissRequest = { if (!busy) close() },
        title = { Text(t("Подписка или серверы", "Subscription or servers")) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(t("Вставьте ссылку на подписку (https://…). Обычно её дают в боте или личном кабинете провайдера.",
                    "Paste your subscription link (https://…)."), fontSize = 13.sp)
                OutlinedTextField(url, { url = it }, Modifier.fillMaxWidth(), maxLines = 4,
                    placeholder = { Text("https://…  /  vless://…") })
                TextButton(onClick = {
                    val cm = ctx.getSystemService(ClipboardManager::class.java)
                    cm.primaryClip?.getItemAt(0)?.coerceToText(ctx)?.toString()?.let { url = it.trim() }
                }) { Text(t("Вставить из буфера", "Paste from clipboard")) }
                Text(t("Можно вставить и сами серверы: ссылки vless://, vmess://, trojan://, ss:// — по одной или списком.",
                    "You can also paste server links (vless://, vmess://, trojan://, ss://)."), fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                msg?.let { Text(it, color = Bad, fontSize = 13.sp) }
            }
        },
        confirmButton = {
            Button(enabled = !busy && url.isNotBlank(), onClick = {
                busy = true
                msg = null
                scope.launch {
                    val text = url.trim()
                    val isLinks = Regex("^(vless|vmess|trojan|ss|hysteria2|hy2|tuic)://", RegexOption.MULTILINE).containsMatchIn(text)
                    runCatching {
                        if (isLinks) kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { Actions.importLinks(text) }
                        else Actions.updateSubscription(text)
                    }
                        .onSuccess { close(); runCatching { Actions.pingAll() } }
                        .onFailure { msg = it.message }
                    busy = false
                }
            }) { Text(if (busy) t("Загружаю…", "Loading…") else t("Сохранить", "Save")) }
        },
        dismissButton = { TextButton(onClick = close, enabled = !busy) { Text(t("Отмена", "Cancel")) } },
    )
}

// ---------- серверы ----------

@Composable
private fun ServersScreen() {
    val s by Store.state.collectAsState()
    val status by VpnState.status.collectAsState()
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var showAdd by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var msg by remember { mutableStateOf<String?>(null) }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t("Серверы", "Servers"), fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                IconButton(enabled = !busy && s.subUrl.isNotEmpty(), onClick = {
                    busy = true
                    scope.launch {
                        msg = runCatching { Actions.updateSubscription(s.subUrl); Actions.pingAll(); null }
                            .getOrElse { it.message }
                        busy = false
                    }
                }) { Icon(Icons.Filled.Refresh, t("Обновить", "Refresh")) }
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { showAdd = true }) { Text(t("Добавить…", "Add…")) }
                OutlinedButton(enabled = !busy && status == Status.Stopped, onClick = {
                    busy = true
                    scope.launch { Actions.pingAll(); busy = false }
                }) { Text(t("Пинг", "Ping")) }
                OutlinedButton(enabled = s.servers.any { (it.ping ?: -1) >= 0 }, onClick = {
                    val best = s.servers.filter { it.outbound != null && (it.ping ?: -1) >= 0 }.minByOrNull { it.ping!! }
                    best?.let { b -> select(ctx, b) }
                }) { Text(t("Лучший", "Best")) }
            }
        }
        if (status != Status.Stopped) item {
            Text(t("Пинг измеряется при отключённом VPN.", "Ping is measured while disconnected."),
                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        msg?.let { item { Text(it, color = Bad) } }
        if (s.servers.isEmpty()) item {
            Text(t("Добавьте подписку — серверы появятся здесь.", "Add a subscription to see servers."),
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        items(s.servers, key = { it.id }) { srv ->
            ServerRow(srv, srv.id == s.selected) { select(ctx, srv) }
        }
    }
    if (showAdd) AddSubDialog { showAdd = false }
}

private fun select(ctx: android.content.Context, srv: Server) {
    if (srv.outbound == null) return
    Store.update { it.copy(selected = srv.id) }
    if (VpnState.status.value == Status.Started) {
        // переподключаемся на новый сервер
        SplitVpnService.stop(ctx)
        kotlinx.coroutines.MainScope().launch {
            repeat(40) { if (VpnState.status.value == Status.Stopped) return@repeat; delay(100) }
            SplitVpnService.start(ctx)
        }
    }
}

@Composable
private fun ServerRow(s: Server, selected: Boolean, onClick: () -> Unit) {
    Card(
        Modifier.fillMaxWidth().clickable(enabled = s.outbound != null, onClick = onClick),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(
            containerColor = if (selected) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surface,
        ),
    ) {
        Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(s.name, fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal, maxLines = 1,
                    overflow = TextOverflow.Ellipsis)
                val type = s.link.substringBefore("://").ifEmpty { "sing-box" }
                Text(s.error ?: type, fontSize = 12.sp,
                    color = if (s.error != null) Bad else MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2)
            }
            Spacer(Modifier.width(8.dp))
            if (s.outbound != null) PingText(s.ping)
        }
    }
}

// ---------- приложения ----------

@Composable
private fun AppsScreen() {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    var apps by remember { mutableStateOf<List<AppEntry>?>(null) }
    var query by remember { mutableStateOf("") }
    var showSystem by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { apps = Actions.listApps(ctx) }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item { Text(t("Приложения", "Apps"), fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        item {
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                SegmentedButton(s.appMode == "exclude", { Store.update { it.copy(appMode = "exclude") } },
                    SegmentedButtonDefaults.itemShape(0, 2)) { Text(t("Всё через VPN", "All via VPN"), fontSize = 13.sp) }
                SegmentedButton(s.appMode == "include", { Store.update { it.copy(appMode = "include") } },
                    SegmentedButtonDefaults.itemShape(1, 2)) { Text(t("Только выбранные", "Only selected"), fontSize = 13.sp) }
            }
        }
        item {
            Text(
                if (s.appMode == "exclude") t("Отмеченные приложения идут напрямую, мимо VPN. Например, банки и госуслуги.",
                    "Ticked apps bypass the VPN, e.g. banking apps.")
                else t("Через VPN идут только отмеченные приложения, остальные — напрямую.",
                    "Only ticked apps use the VPN, the rest go direct."),
                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        item {
            OutlinedTextField(query, { query = it }, Modifier.fillMaxWidth(), singleLine = true,
                placeholder = { Text(t("Поиск приложения", "Search apps")) })
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(t("Показывать системные", "Show system apps"), Modifier.weight(1f))
                Switch(showSystem, { showSystem = it })
            }
        }
        if (s.appMode == "exclude") item {
            val hints = (apps ?: emptyList()).filter { it.pkg in Presets.directAppHints && it.pkg !in s.apps }
            if (hints.isNotEmpty()) {
                Card(colors = CardDefaults.cardColors(containerColor = Warn.copy(alpha = 0.15f))) {
                    Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("💡 " + t("Банки и российские сервисы лучше пускать напрямую: ", "Banks are best direct: ") +
                            hints.joinToString { it.label }, Modifier.weight(1f), fontSize = 13.sp)
                        TextButton(onClick = { Store.update { st -> st.copy(apps = st.apps + hints.map { it.pkg }) } }) {
                            Text(t("Отметить", "Tick"))
                        }
                    }
                }
            }
        }
        val list = (apps ?: emptyList()).filter { (showSystem || !it.system || it.pkg in s.apps) &&
            (query.isBlank() || it.label.contains(query, true) || it.pkg.contains(query, true)) }
            .sortedByDescending { it.pkg in s.apps }
        if (apps == null) item { Text(t("Загружаю список…", "Loading…")) }
        items(list, key = { it.pkg }) { a ->
            val checked = a.pkg in s.apps
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable {
                    Store.update { st -> st.copy(apps = if (checked) st.apps - a.pkg else st.apps + a.pkg) }
                }.padding(vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val bmp = remember(a.pkg) { runCatching { a.icon?.toBitmap(96, 96)?.asImageBitmap() }.getOrNull() }
                if (bmp != null) Image(bmp, null, Modifier.size(36.dp)) else Spacer(Modifier.size(36.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(a.label, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(a.pkg, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                }
                Checkbox(checked, null)
            }
        }
    }
}

// ---------- сайты ----------

@Composable
private fun SitesScreen() {
    val s by Store.state.collectAsState()
    var input by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    ScreenColumn(t("Сайты напрямую", "Direct sites")) {
        Text(t("Эти сайты и адреса открываются напрямую, мимо VPN, из любого приложения. *.example.com — сайт со всеми поддоменами.",
            "These sites are always reached directly. *.example.com includes subdomains."),
            fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Section(t("Готовые наборы", "Presets")) {
            Presets.all.forEach { p ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(p.title, fontWeight = FontWeight.Medium)
                        Text(p.desc, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Switch(p.id in s.presets, { on ->
                        Store.update { st -> st.copy(presets = if (on) st.presets + p.id else st.presets - p.id) }
                    })
                }
            }
        }
        Section(t("Свои адреса", "Your addresses")) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(input, { input = it }, Modifier.weight(1f), singleLine = true,
                    placeholder = { Text("example.com, *.example.com, 1.2.3.4") })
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
    }
}

private fun cleanHost(raw: String): String? {
    var v = raw.trim().lowercase().removePrefix("https://").removePrefix("http://").substringBefore("/")
    if (v.isEmpty()) return null
    if (Regex("^\\d{1,3}(\\.\\d{1,3}){3}(/\\d{1,2})?$").matches(v)) return v
    val star = v.startsWith("*.")
    v = v.removePrefix("*.").substringBefore(":")
    val ok = Regex("^(?!-)[a-z0-9-]{1,63}(?<!-)(\\.(?!-)[a-z0-9-]{1,63}(?<!-))+$").matches(v)
    return if (ok) (if (star) "*.$v" else v) else null
}

// ---------- настройки ----------

@Composable
private fun SettingsScreen() {
    val ctx = LocalContext.current
    val s by Store.state.collectAsState()
    ScreenColumn(t("Настройки", "Settings")) {
        Section(t("Оформление", "Appearance")) {
            Choice(listOf("system" to t("Как в системе", "System"), "light" to t("Светлая", "Light"), "dark" to t("Тёмная", "Dark")),
                s.theme) { v -> Store.update { it.copy(theme = v) } }
            Choice(listOf("system" to t("Язык системы", "System language"), "ru" to "Русский", "en" to "English"),
                s.lang) { v -> Store.update { it.copy(lang = v) } }
        }
        Section(
            "Kill switch",
            t("Чтобы приложения не выходили в интернет мимо VPN, когда он отключён, включите в настройках Android " +
                "«Постоянный VPN» и «Блокировать соединения без VPN» для Split VPN.",
                "Enable “Always-on VPN” and “Block connections without VPN” for Split VPN in Android settings."),
        ) {
            Button(onClick = { ctx.startActivity(Intent(AndroidSettings.ACTION_VPN_SETTINGS)) }) {
                Text(t("Открыть настройки VPN", "Open VPN settings"))
            }
        }
        Section(t("Подписка", "Subscription")) {
            Text(t("Обновлять при запуске, если старше: ", "Update on launch if older than: ") + "${s.autoUpdateHours} ч")
            Choice(listOf("1" to "1 ч", "6" to "6 ч", "12" to "12 ч", "24" to "24 ч"), s.autoUpdateHours.toString()) { v ->
                Store.update { it.copy(autoUpdateHours = v.toInt()) }
            }
        }
        Section(t("О приложении", "About")) {
            Text("Split VPN ${BuildConfig.VERSION_NAME} · sing-box ${runCatching { io.nekohasekai.libbox.Libbox.version() }.getOrDefault("?")}")
            Text(t("Открытый код, GPL-3.0. Ядро — sing-box (SagerNet). Часть VPN-сервиса основана на sing-box-for-android.",
                "Open source, GPL-3.0. Core: sing-box (SagerNet)."), fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            TextButton(onClick = {
                ctx.startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://github.com/werx1212/happ-split")))
            }) { Text("GitHub") }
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
