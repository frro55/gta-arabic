package com.gtaarabic.overlay

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/** Launcher screen on the TV: IP/port, status, overlay permission and a test button. */
class MainActivity : Activity() {

    private lateinit var ipText: TextView
    private lateinit var statusText: TextView
    private lateinit var permText: TextView
    private lateinit var permButton: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildUi())
        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(arrayOf("android.permission.POST_NOTIFICATIONS"), 1)
        }
    }

    override fun onResume() {
        super.onResume()
        try { OverlayService.start(this) } catch (_: Exception) { }
        AppState.listener = { runOnUiThread { refresh() } }
        refresh()
    }

    override fun onPause() {
        AppState.listener = null
        super.onPause()
    }

    private fun refresh() {
        ipText.text = "IP: ${AppState.localIp()}    المنفذ: ${AppState.WS_PORT}"
        val server = if (AppState.serverRunning) "الخادم شغّال ✅" else "الخادم متوقف ❌"
        val clients = if (AppState.clients > 0) "اللابتوب متصل ✅" else "بانتظار اتصال اللابتوب…"
        val err = AppState.lastError?.let { "\nآخر خطأ: $it" } ?: ""
        statusText.text = "$server\n$clients$err"
        val granted = Settings.canDrawOverlays(this)
        permText.text = if (granted) "صلاحية الظهور فوق التطبيقات: مفعّلة ✅"
        else "صلاحية الظهور فوق التطبيقات: غير مفعّلة ❌"
        permButton.visibility = if (granted) View.GONE else View.VISIBLE
    }

    private fun requestOverlayPermission() {
        val withPkg = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName"))
        try {
            startActivity(withPkg)
            return
        } catch (_: ActivityNotFoundException) { }
        try {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION))
            return
        } catch (_: ActivityNotFoundException) { }
        statusText.text = "جهازك يخفي شاشة الصلاحية. شغّل من اللابتوب:\n" +
            "adb shell appops set $packageName SYSTEM_ALERT_WINDOW allow"
    }

    private fun runTest() {
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "فعّل الصلاحية أولاً", Toast.LENGTH_LONG).show()
            return
        }
        OverlayService.start(this, OverlayService.ACTION_TEST)
        Toast.makeText(this, "النص التجريبي بيظهر ٨ ثواني", Toast.LENGTH_SHORT).show()
    }

    // ---- UI (built in code, no XML) ----

    private fun buildUi(): View {
        val pad = dp(48)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setBackgroundColor(Color.parseColor("#0F1B2D"))
            setPadding(pad, pad, pad, pad)
            gravity = Gravity.CENTER_HORIZONTAL
        }
        root.addView(label("ترجمة GTA الحيّة", 34f, bold = true))
        ipText = label("", 28f, bold = true).apply { setTextColor(Color.parseColor("#4ADE80")) }
        root.addView(ipText)
        statusText = label("", 20f)
        root.addView(statusText)
        permText = label("", 20f)
        root.addView(permText)

        permButton = button("منح صلاحية الظهور فوق التطبيقات") { requestOverlayPermission() }
        root.addView(permButton)
        val testButton = button("اختبار النص العربي") { runTest() }
        root.addView(testButton)
        root.addView(button("إعادة تشغيل الخدمة") {
            OverlayService.start(this, OverlayService.ACTION_RESTART)
        })
        root.addView(label("اكتب هذا الـ IP في برنامج اللابتوب، أو اضغط \"بحث تلقائي\" هناك.", 16f).apply {
            setTextColor(Color.parseColor("#94A3B8"))
        })
        testButton.post { (if (permButton.visibility == View.VISIBLE) permButton else testButton).requestFocus() }
        return root
    }

    private fun label(text: String, sp: Float, bold: Boolean = false) = TextView(this).apply {
        this.text = text
        setTextColor(Color.WHITE)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        gravity = Gravity.CENTER
        if (bold) typeface = Typeface.DEFAULT_BOLD
        setPadding(0, dp(6), 0, dp(6))
    }

    private fun button(text: String, onClick: () -> Unit) = Button(this).apply {
        this.text = text
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
        isFocusable = true
        setOnClickListener { onClick() }
        layoutParams = LinearLayout.LayoutParams(dp(520), LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(10)
        }
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}
