package app.splitvpn.watch

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import app.splitvpn.R
import app.splitvpn.data.Store
import app.splitvpn.ui.MainActivity
import app.splitvpn.ui.t
import kotlinx.coroutines.launch

/** Следит, включён ли VPN (Happ), и присылает уведомление, если он отключился. */
class WatchService : Service() {
    companion object {
        private const val CH_STATUS = "watch"
        private const val CH_ALERT = "vpn_down"
        fun start(ctx: Context) = ContextCompat.startForegroundService(ctx, Intent(ctx, WatchService::class.java))
        fun stop(ctx: Context) = ctx.stopService(Intent(ctx, WatchService::class.java))

        fun vpnActive(ctx: Context): Boolean {
            val cm = ctx.getSystemService(ConnectivityManager::class.java)
            @Suppress("DEPRECATION")
            return cm.allNetworks.any { cm.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true }
        }
    }

    private lateinit var cm: ConnectivityManager
    private var wasUp: Boolean? = null
    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) = check()
        override fun onLost(network: Network) = check()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        cm = getSystemService(ConnectivityManager::class.java)
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH_STATUS, t("Слежение за VPN", "VPN watch"), NotificationManager.IMPORTANCE_MIN))
        nm.createNotificationChannel(NotificationChannel(CH_ALERT, t("VPN отключился", "VPN dropped"), NotificationManager.IMPORTANCE_HIGH))
        val n = NotificationCompat.Builder(this, CH_STATUS)
            .setSmallIcon(R.drawable.ic_stat)
            .setContentTitle(t("Happ Split следит за VPN", "Happ Split is watching the VPN"))
            .setContentText(t("Сообщу, если VPN отключится", "I'll notify you if the VPN drops"))
            .setOngoing(true).setShowWhen(false)
            .setContentIntent(openApp())
            .build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(1, n)
        cm.registerNetworkCallback(
            NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_VPN)
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN).build(),
            callback,
        )
        check()
    }

    override fun onDestroy() {
        runCatching { cm.unregisterNetworkCallback(callback) }
        super.onDestroy()
    }

    private fun openApp() = PendingIntent.getActivity(
        this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    private fun checkProfileLater() {
        kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch {
            kotlinx.coroutines.delay(5000)
            val ok = app.splitvpn.ui.Actions.bypassWorks()
            Store.update { it.copy(lastCheckOk = ok) }
            if (ok == false) notifyProfileOff(this@WatchService)
        }
    }

    private fun check() {
        val up = vpnActive(this)
        val nm = getSystemService(NotificationManager::class.java)
        if (wasUp == true && !up) {
            val happ = packageManager.getLaunchIntentForPackage("com.happproxy")
            val n: Notification = NotificationCompat.Builder(this, CH_ALERT)
                .setSmallIcon(R.drawable.ic_stat)
                .setContentTitle(t("VPN отключился", "VPN is off"))
                .setContentText(t("Трафик идёт без VPN. Нажмите, чтобы открыть Happ.", "Traffic is not protected. Tap to open Happ."))
                .setPriority(NotificationCompat.PRIORITY_HIGH).setAutoCancel(true)
                .setContentIntent(
                    if (happ != null) PendingIntent.getActivity(this, 1, happ, PendingIntent.FLAG_IMMUTABLE) else openApp(),
                )
                .build()
            nm.notify(2, n)
        } else if (up) {
            nm.cancel(2)
            if (wasUp == false && Store.current.autoCheck && Store.current.lastSent > 0) checkProfileLater()
        }
        wasUp = up
    }
}

/** Уведомление: профиль Happ Split в Happ не действует; нажатие отправляет его снова. */
fun notifyProfileOff(ctx: Context) {
    val nm = ctx.getSystemService(NotificationManager::class.java)
    nm.createNotificationChannel(NotificationChannel("profile", t("Профиль Happ", "Happ profile"), NotificationManager.IMPORTANCE_DEFAULT))
    val send = PendingIntent.getActivity(
        ctx, 3, Intent(ctx, MainActivity::class.java).setAction(MainActivity.ACTION_RESEND).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    val n = NotificationCompat.Builder(ctx, "profile")
        .setSmallIcon(R.drawable.ic_stat)
        .setContentTitle(t("Сайты напрямую не работают", "Direct sites are off"))
        .setContentText(t("Профиль Happ Split в Happ выключен или затёрт. Нажмите, чтобы отправить снова.",
            "The Happ Split profile is not active in Happ. Tap to send it again."))
        .setAutoCancel(true).setContentIntent(send).build()
    nm.notify(3, n)
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED && Store.current.watchVpn) WatchService.start(context)
    }
}
