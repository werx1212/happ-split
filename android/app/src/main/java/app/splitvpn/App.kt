package app.splitvpn

import android.app.Application
import android.app.NotificationManager
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.wifi.WifiManager
import android.os.Build
import androidx.core.content.getSystemService
import io.nekohasekai.libbox.Libbox
import io.nekohasekai.libbox.SetupOptions
import java.io.File

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        application = this
        connectivity = getSystemService()!!
        pm = super.getPackageManager()
        notification = getSystemService()!!
        wifiManager = getSystemService()!!
    }

    @Volatile
    private var setupDone = false

    @Synchronized
    fun setupLibbox() {
        if (setupDone) return
        val work = getExternalFilesDir(null) ?: filesDir
        work.mkdirs()
        Libbox.setup(
            SetupOptions().also {
                it.basePath = filesDir.path
                it.workingPath = work.path
                it.tempPath = cacheDir.path
                // https://github.com/golang/go/issues/68760
                it.fixAndroidStack = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                it.logMaxLines = 2000
                it.debug = BuildConfig.DEBUG
                it.appVersion = BuildConfig.VERSION_CODE.toString()
                it.appMarketingVersion = BuildConfig.VERSION_NAME
            },
        )
        setupDone = true
    }

    companion object {
        lateinit var application: App
        lateinit var connectivity: ConnectivityManager
        lateinit var pm: PackageManager
        lateinit var notification: NotificationManager
        lateinit var wifiManager: WifiManager

        val configFile: File get() = File(application.filesDir, "config.json")
    }
}
