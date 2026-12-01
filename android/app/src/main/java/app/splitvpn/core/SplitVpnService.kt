// VPN-сервис Split VPN. Работа с туннелем (openTun) основана на sing-box-for-android (SagerNet, GPL-3.0).
package app.splitvpn.core

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager.NameNotFoundException
import android.content.pm.ServiceInfo
import android.net.IpPrefix
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import app.splitvpn.App
import app.splitvpn.R
import app.splitvpn.data.Store
import app.splitvpn.ui.MainActivity
import io.nekohasekai.libbox.CommandServer
import io.nekohasekai.libbox.CommandServerHandler
import io.nekohasekai.libbox.Libbox
import io.nekohasekai.libbox.OverrideOptions
import io.nekohasekai.libbox.RoutePrefix
import io.nekohasekai.libbox.SystemProxyStatus
import io.nekohasekai.libbox.TunOptions
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.net.InetAddress

class SplitVpnService : VpnService(), PlatformInterfaceWrapper, CommandServerHandler {
    companion object {
        private const val TAG = "SplitVpn"
        private const val CHANNEL = "vpn"
        private const val NOTIFY_ID = 1
        const val ACTION_STOP = "app.splitvpn.STOP"

        fun start(ctx: Context) {
            VpnState.error.value = null
            ContextCompat.startForegroundService(ctx, Intent(ctx, SplitVpnService::class.java))
        }

        fun stop(ctx: Context) {
            ctx.startService(Intent(ctx, SplitVpnService::class.java).setAction(ACTION_STOP))
        }
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var commandServer: CommandServer? = null
    private var pfd: ParcelFileDescriptor? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopVpn()
            return START_NOT_STICKY
        }
        if (VpnState.status.value != Status.Stopped) return START_NOT_STICKY
        VpnState.status.value = Status.Starting
        showNotification(getString(R.string.status_starting))
        scope.launch { startVpn() }
        return START_NOT_STICKY
    }

    private fun startVpn() {
        try {
            App.application.setupLibbox()
            val settings = Store.current
            val config = ConfigBuilder.build(settings)
            Libbox.checkConfig(config)
            val server = CommandServer(this, this)
            server.start()
            commandServer = server
            kotlinx.coroutines.runBlocking { DefaultNetworkMonitor.start() }
            val own = packageName
            server.startOrReloadService(
                config,
                OverrideOptions().apply {
                    if (settings.apps.isNotEmpty() || settings.appMode == "include") {
                        if (settings.appMode == "include") {
                            includePackage = PlatformInterfaceWrapper.StringArray((settings.apps + own).iterator())
                        } else {
                            excludePackage = PlatformInterfaceWrapper.StringArray((settings.apps - own).iterator())
                        }
                    }
                },
            )
            VpnState.status.value = Status.Started
            VpnState.since.value = System.currentTimeMillis()
            val name = settings.servers.firstOrNull { it.id == settings.selected }?.name ?: ""
            showNotification(getString(R.string.status_connected) + if (name.isNotEmpty()) " · $name" else "")
        } catch (e: Exception) {
            Log.e(TAG, "start", e)
            VpnState.error.value = e.message ?: e.toString()
            stopVpn()
        }
    }

    private fun stopVpn() {
        if (VpnState.status.value == Status.Stopped && commandServer == null) {
            stopSelf()
            return
        }
        VpnState.status.value = Status.Stopping
        scope.launch {
            runCatching { pfd?.close() }
            pfd = null
            runCatching { DefaultNetworkMonitor.stop() }
            commandServer?.let { s ->
                runCatching { s.closeService() }
                runCatching { s.close() }
            }
            commandServer = null
            VpnState.status.value = Status.Stopped
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    override fun onRevoke() = stopVpn()

    override fun onDestroy() {
        super.onDestroy()
        if (VpnState.status.value != Status.Stopped) stopVpn()
    }

    // --- уведомление ---
    private fun showNotification(text: String) {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, getString(R.string.app_name), NotificationManager.IMPORTANCE_LOW))
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), flags)
        val stop = PendingIntent.getService(this, 1, Intent(this, SplitVpnService::class.java).setAction(ACTION_STOP), flags)
        val n: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(text)
            .setOngoing(true)
            .setShowWhen(false)
            .setContentIntent(open)
            .addAction(0, getString(R.string.disconnect), stop)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFY_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE.takeIf {
                Build.VERSION.SDK_INT >= 34
            } ?: 0)
        } else {
            startForeground(NOTIFY_ID, n)
        }
    }

    // --- PlatformInterface ---
    override fun autoDetectInterfaceControl(fd: Int) {
        protect(fd)
    }

    override fun openTun(options: TunOptions): Int {
        if (prepare(this) != null) error("android: missing vpn permission")
        val builder = Builder().setSession(getString(R.string.app_name)).setMtu(options.mtu)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) builder.setMetered(false)

        val inet4 = options.inet4Address
        while (inet4.hasNext()) inet4.next().let { builder.addAddress(it.address(), it.prefix()) }
        val inet6 = options.inet6Address
        while (inet6.hasNext()) inet6.next().let { builder.addAddress(it.address(), it.prefix()) }

        if (options.autoRoute) {
            if (options.dnsMode.value != Libbox.DNSModeDisabled) {
                val dns = options.dnsServerAddress
                while (dns.hasNext()) builder.addDnsServer(dns.next())
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                val r4 = options.inet4RouteAddress
                if (r4.hasNext()) while (r4.hasNext()) builder.addRoute(r4.next().toIpPrefix())
                else if (options.inet4Address.hasNext()) builder.addRoute("0.0.0.0", 0)
                val r6 = options.inet6RouteAddress
                if (r6.hasNext()) while (r6.hasNext()) builder.addRoute(r6.next().toIpPrefix())
                else if (options.inet6Address.hasNext()) builder.addRoute("::", 0)
                val x4 = options.inet4RouteExcludeAddress
                while (x4.hasNext()) builder.excludeRoute(x4.next().toIpPrefix())
                val x6 = options.inet6RouteExcludeAddress
                while (x6.hasNext()) builder.excludeRoute(x6.next().toIpPrefix())
            } else {
                val r4 = options.inet4RouteRange
                while (r4.hasNext()) r4.next().let { builder.addRoute(it.address(), it.prefix()) }
                val r6 = options.inet6RouteRange
                while (r6.hasNext()) r6.next().let { builder.addRoute(it.address(), it.prefix()) }
            }
            val inc = options.includePackage
            while (inc.hasNext()) {
                val p = inc.next()
                try { builder.addAllowedApplication(p) } catch (e: NameNotFoundException) { Log.w(TAG, "нет приложения $p") }
            }
            val exc = options.excludePackage
            while (exc.hasNext()) {
                val p = exc.next()
                try { builder.addDisallowedApplication(p) } catch (e: NameNotFoundException) { Log.w(TAG, "нет приложения $p") }
            }
        }
        val fd = builder.establish() ?: error("android: VPN не разрешён или отозван")
        pfd = fd
        return fd.fd
    }

    override fun sendNotification(notification: io.nekohasekai.libbox.Notification) {}
    override fun cancelNotification(identifier: String, typeID: Int) {}

    // --- CommandServerHandler ---
    override fun serviceStop() = stopVpn()
    override fun serviceReload() {}
    override fun getSystemProxyStatus(): SystemProxyStatus = SystemProxyStatus()
    override fun setSystemProxyEnabled(isEnabled: Boolean) {}
    override fun triggerNativeCrash() {}
    override fun writeDebugMessage(message: String?) { Log.d("sing-box", message ?: "") }
    override fun connectSSHAgent(): Int = -1

    private fun RoutePrefix.toIpPrefix() = IpPrefix(InetAddress.getByName(address()), prefix())
}
