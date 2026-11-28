package com.gtaarabic.overlay

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log
import org.json.JSONObject

/**
 * Foreground service: WebSocket server (8765) + UDP discovery (8766) + overlay window.
 * Runs in the background while the PlayStation HDMI input is on screen.
 */
class OverlayService : Service() {

    private val main = Handler(Looper.getMainLooper())
    private lateinit var overlay: OverlayController
    private var server: TranslationServer? = null
    private var discovery: DiscoveryResponder? = null
    private val testClear = Runnable { overlay.clear("all") }

    override fun onCreate() {
        super.onCreate()
        goForeground()
        overlay = OverlayController(this)
        startServer()
        discovery = DiscoveryResponder(this).also { it.start() }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        goForeground()
        when (intent?.action) {
            ACTION_TEST -> {
                main.removeCallbacks(testClear)
                overlay.showTest()
                main.postDelayed(testClear, 8000)
            }
            ACTION_RESTART -> {
                stopServer()
                startServer()
            }
        }
        return START_STICKY
    }

    private fun startServer() {
        try {
            val s = TranslationServer(
                AppState.WS_PORT,
                onText = { msg -> main.post { handle(msg) } },
                onBindError = { main.postDelayed({ stopServer(); startServer() }, 3000) },
            )
            s.start()
            server = s
        } catch (e: Exception) {
            Log.e(TAG, "server start failed", e)
            AppState.lastError = e.message
            AppState.changed()
        }
    }

    private fun stopServer() {
        try { server?.stop(500) } catch (_: Exception) { }
        server = null
        AppState.serverRunning = false
        AppState.clients = 0
        AppState.changed()
    }

    /** Protocol: {"type":"update"|"clear"|"ping", ...} */
    private fun handle(raw: String) {
        val o = try { JSONObject(raw) } catch (e: Exception) { return }
        when (o.optString("type")) {
            "update" -> {
                val region = o.optString("region", "dialogue")
                val text = o.optString("text", "")
                val arr = o.optJSONArray("rect")
                val rect = if (arr != null && arr.length() == 4) {
                    FloatArray(4) { i -> arr.optDouble(i, 0.0).toFloat().coerceIn(0f, 1f) }
                } else null
                overlay.update(region, text, rect, OverlayStyle.from(o.optJSONObject("style")))
            }
            "clear" -> overlay.clear(o.optString("region", "all"))
            "ping" -> { /* keep-alive, nothing to do */ }
        }
    }

    private fun goForeground() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, "ترجمة GTA", NotificationManager.IMPORTANCE_LOW)
            )
        }
        val notification = Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_launcher)
            .setContentTitle("ترجمة GTA تعمل")
            .setContentText("${AppState.localIp()}:${AppState.WS_PORT}")
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIF_ID, notification)
        }
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        stopServer()
        discovery?.stop()
        overlay.destroy()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        private const val TAG = "OverlayService"
        private const val CHANNEL = "overlay"
        private const val NOTIF_ID = 1
        const val ACTION_TEST = "com.gtaarabic.overlay.TEST"
        const val ACTION_RESTART = "com.gtaarabic.overlay.RESTART"

        fun start(ctx: Context, action: String? = null) {
            val i = Intent(ctx, OverlayService::class.java)
            if (action != null) i.action = action
            ctx.startForegroundService(i)
        }
    }
}
