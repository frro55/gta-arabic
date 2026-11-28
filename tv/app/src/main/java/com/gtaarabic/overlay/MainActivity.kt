package com.gtaarabic.overlay

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/**
 * TV home screen - "GTA Neon" design: dark night background, Vice-City sunset gradient,
 * big readable address card, status chips, and D-pad friendly buttons that glow + grow on focus.
 */
class MainActivity : Activity() {

    private val pink = Color.parseColor("#FF3CAC")
    private val violet = Color.parseColor("#8B5CF6")
    private val blue = Color.parseColor("#2B86C5")
    private val card = Color.parseColor("#161624")
    private val border = Color.parseColor("#26263A")
    private val secondary = Color.parseColor("#A1A1B8")
    private val green = Color.parseColor("#22D3A6")
    private val red = Color.parseColor("#F43F5E")
    private val amber = Color.parseColor("#FBBF24")

    private lateinit var font: Typeface
    private lateinit var fontBold: Typeface
    private lateinit var ipText: TextView
    private lateinit var chipServer: TextView
    private lateinit var chipLaptop: TextView
    private lateinit var chipPerm: TextView
    private lateinit var errText: TextView
    private lateinit var permButton: Button
    private lateinit var testButton: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        loadFonts()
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

    // ---------------- state ----------------
    private fun refresh() {
        ipText.text = AppState.localIp()
        setChip(chipServer, "الخادم", if (AppState.serverRunning) "شغّال" else "متوقف",
            if (AppState.serverRunning) green else red)
        setChip(chipLaptop, "اللابتوب", if (AppState.clients > 0) "متصل" else "بانتظاره",
            if (AppState.clients > 0) green else amber)
        val granted = Settings.canDrawOverlays(this)
        setChip(chipPerm, "الصلاحية", if (granted) "مفعّلة" else "غير مفعّلة", if (granted) green else red)
        permButton.visibility = if (granted) View.GONE else View.VISIBLE
        val err = AppState.lastError
        errText.visibility = if (err.isNullOrBlank()) View.GONE else View.VISIBLE
        errText.text = err ?: ""
    }

    private fun requestOverlayPermission() {
        try {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
            return
        } catch (_: ActivityNotFoundException) { }
        try {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION))
            return
        } catch (_: ActivityNotFoundException) { }
        errText.visibility = View.VISIBLE
        errText.text = "جهازك يخفي شاشة الصلاحية. من اللابتوب شغّل:\n" +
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

    // ---------------- UI ----------------
    private fun buildUi(): View {
        val root = FrameLayout(this)
        root.background = GradientDrawable(
            GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.parseColor("#0A0A12"), Color.parseColor("#120B24"), Color.parseColor("#1B0F2E")),
        )
        // soft neon glow blobs
        root.addView(glow(pink, 0.18f), FrameLayout.LayoutParams(dp(520), dp(520)).apply {
            gravity = Gravity.TOP or Gravity.END; topMargin = -dp(200); marginEnd = -dp(160)
        })
        root.addView(glow(blue, 0.14f), FrameLayout.LayoutParams(dp(480), dp(480)).apply {
            gravity = Gravity.BOTTOM or Gravity.START; bottomMargin = -dp(220); marginStart = -dp(140)
        })

        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(56), dp(36), dp(56), dp(28))
        }
        root.addView(col, FrameLayout.LayoutParams(-1, -1))

        // header: logo + name
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val logo = TextView(this).apply {
            text = "ع"
            typeface = fontBold
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 30f)
            gravity = Gravity.CENTER
            background = gradient(dp(18).toFloat())
        }
        header.addView(logo, LinearLayout.LayoutParams(dp(64), dp(64)))
        val names = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), 0, dp(16), 0)
        }
        names.addView(text("ترجمة GTA", 32f, Color.WHITE, bold = true))
        names.addView(text("ترجمة عربية مباشرة فوق البلايستيشن", 15f, secondary))
        header.addView(names)
        col.addView(header)
        col.addView(space(26))

        // address card
        val addr = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(32), dp(22), dp(32), dp(22))
            background = cardBg()
        }
        addr.addView(text("اكتب هذا العنوان في برنامج اللابتوب", 15f, secondary).apply { gravity = Gravity.CENTER })
        ipText = text("", 46f, Color.WHITE, bold = true).apply {
            gravity = Gravity.CENTER
            letterSpacing = 0.04f
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            textDirection = View.TEXT_DIRECTION_LTR
            paint.shader = android.graphics.LinearGradient(
                0f, 0f, dp(420).toFloat(), 0f, intArrayOf(pink, violet, blue), null,
                android.graphics.Shader.TileMode.CLAMP,
            )
        }
        addr.addView(ipText)
        addr.addView(text("أو اضغط «بحث تلقائي» في البرنامج  •  المنفذ ${AppState.WS_PORT}", 13f, secondary)
            .apply { gravity = Gravity.CENTER })
        col.addView(addr, LinearLayout.LayoutParams(dp(620), -2))
        col.addView(space(18))

        // status chips
        val chips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        chipServer = chip(); chipLaptop = chip(); chipPerm = chip()
        for (c in listOf(chipServer, chipLaptop, chipPerm)) {
            chips.addView(c, LinearLayout.LayoutParams(-2, -2).apply { marginStart = dp(6); marginEnd = dp(6) })
        }
        col.addView(chips)
        col.addView(space(22))

        // actions
        permButton = action("منح صلاحية الظهور فوق التطبيقات", primary = true) { requestOverlayPermission() }
        testButton = action("اختبار النص العربي", primary = true) { runTest() }
        val restart = action("إعادة تشغيل الخدمة", primary = false) {
            OverlayService.start(this, OverlayService.ACTION_RESTART)
            Toast.makeText(this, "تمت إعادة التشغيل", Toast.LENGTH_SHORT).show()
        }
        val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        for (b in listOf(permButton, testButton, restart)) {
            actions.addView(b, LinearLayout.LayoutParams(-2, dp(56)).apply { marginStart = dp(8); marginEnd = dp(8) })
        }
        col.addView(actions)
        col.addView(space(16))

        errText = text("", 13f, red).apply {
            gravity = Gravity.CENTER
            visibility = View.GONE
        }
        col.addView(errText)
        col.addView(View(this), LinearLayout.LayoutParams(1, 0, 1f))
        col.addView(text("التطبيق يشتغل بالخلفية — ارجع لمدخل البلايستيشن والترجمة بتطلع فوق اللعبة.", 13f,
            Color.parseColor("#5E5E78")).apply { gravity = Gravity.CENTER })

        testButton.post { (if (permButton.visibility == View.VISIBLE) permButton else testButton).requestFocus() }
        return root
    }

    // ---------------- building blocks ----------------
    private fun text(s: String, sp: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = s
        setTextColor(color)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        typeface = if (bold) fontBold else font
        includeFontPadding = true
    }

    private fun space(h: Int) = View(this).apply { layoutParams = LinearLayout.LayoutParams(1, dp(h)) }

    private fun gradient(radius: Float) = GradientDrawable(
        GradientDrawable.Orientation.TL_BR, intArrayOf(pink, violet, blue),
    ).apply { cornerRadius = radius }

    private fun cardBg() = GradientDrawable().apply {
        setColor(Color.argb(215, Color.red(card), Color.green(card), Color.blue(card)))
        cornerRadius = dp(22).toFloat()
        setStroke(dp(1), border)
    }

    private fun glow(color: Int, alpha: Float) = View(this).apply {
        background = GradientDrawable().apply {
            shape = GradientDrawable.OVAL
            gradientType = GradientDrawable.RADIAL_GRADIENT
            gradientRadius = dp(260).toFloat()
            colors = intArrayOf(Color.argb((alpha * 255).toInt(), Color.red(color), Color.green(color),
                Color.blue(color)), Color.TRANSPARENT)
        }
    }

    private fun chip() = TextView(this).apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
        typeface = font
        setTextColor(Color.WHITE)
        setPadding(dp(16), dp(8), dp(16), dp(8))
        background = GradientDrawable().apply {
            setColor(card)
            cornerRadius = dp(20).toFloat()
            setStroke(dp(1), border)
        }
    }

    private fun setChip(v: TextView, name: String, value: String, color: Int) {
        val dot = "●"
        val s = android.text.SpannableString("$dot  $name: $value")
        s.setSpan(android.text.style.ForegroundColorSpan(color), 0, 1, 0)
        v.text = s
    }

    /** Button with a clear TV focus state: gradient + glow ring + slight zoom. */
    private fun action(label: String, primary: Boolean, onClick: () -> Unit) = Button(this).apply {
        text = label
        isAllCaps = false
        typeface = fontBold
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
        setTextColor(Color.WHITE)
        setPadding(dp(26), 0, dp(26), 0)
        stateListAnimator = null
        val normal = GradientDrawable().apply {
            cornerRadius = dp(16).toFloat()
            if (primary) {
                orientation = GradientDrawable.Orientation.LEFT_RIGHT
                colors = intArrayOf(Color.argb(150, 255, 60, 172), Color.argb(150, 139, 92, 246))
            } else {
                setColor(Color.parseColor("#1E1E30"))
            }
            setStroke(dp(1), border)
        }
        val focused = GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(pink, violet, blue)).apply {
            cornerRadius = dp(16).toFloat()
            setStroke(dp(3), Color.WHITE)
        }
        background = StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_focused), focused)
            addState(intArrayOf(android.R.attr.state_pressed), focused)
            addState(intArrayOf(), normal)
        }
        isFocusable = true
        setOnFocusChangeListener { v, has ->
            v.animate().scaleX(if (has) 1.08f else 1f).scaleY(if (has) 1.08f else 1f).setDuration(140).start()
            v.elevation = if (has) dp(10).toFloat() else 0f
        }
        setOnClickListener { onClick() }
    }

    private fun loadFonts() {
        val base = try { Typeface.createFromAsset(assets, "fonts/Cairo.ttf") } catch (e: Exception) { null }
        if (base == null) {
            font = Typeface.create("sans-serif", Typeface.NORMAL)
            fontBold = Typeface.create("sans-serif", Typeface.BOLD)
            return
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            font = Typeface.create(base, 500, false)
            fontBold = Typeface.create(base, 800, false)
        } else {
            font = base
            fontBold = Typeface.create(base, Typeface.BOLD)
        }
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()
}
