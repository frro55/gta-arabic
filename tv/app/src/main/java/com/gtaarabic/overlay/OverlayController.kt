package com.gtaarabic.overlay

import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.provider.Settings
import android.util.DisplayMetrics
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import org.json.JSONObject

data class OverlayStyle(val fontSize: Float, val bgOpacity: Float, val color: Int, val bgColor: Int = Color.BLACK) {
    companion object {
        fun from(o: JSONObject?): OverlayStyle {
            val size = o?.optDouble("fontSize", 32.0)?.toFloat() ?: 32f
            val opacity = (o?.optDouble("bgOpacity", 0.6)?.toFloat() ?: 0.6f).coerceIn(0f, 1f)
            val color = try {
                Color.parseColor(o?.optString("color", "#FFFFFF") ?: "#FFFFFF")
            } catch (e: Exception) {
                Color.WHITE
            }
            val bg = try {
                Color.parseColor(o?.optString("bgColor", "#000000") ?: "#000000")
            } catch (e: Exception) {
                Color.BLACK
            }
            return OverlayStyle(size.coerceIn(8f, 120f), opacity, color, bg)
        }
    }
}

/**
 * Full-screen, transparent, non-touchable overlay window.
 * Each region ("dialogue", "notification", "phone") gets its own box placed using a
 * relative rect [x, y, w, h] (0..1 of the screen).
 */
class OverlayController(private val ctx: Context) {

    private val wm = ctx.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private var root: FrameLayout? = null
    private val regions = HashMap<String, RegionView>()
    private val typeface: Typeface = loadTypeface()

    private class RegionView(
        val name: String,
        val box: FrameLayout,
        val text: TextView,
        var rect: FloatArray,
        var style: OverlayStyle,
    )

    private fun attach(): Boolean {
        if (root != null) return true
        if (!Settings.canDrawOverlays(ctx)) {
            AppState.lastError = "صلاحية الظهور فوق التطبيقات غير مفعلة"
            AppState.changed()
            return false
        }
        val r = FrameLayout(ctx)
        r.layoutDirection = View.LAYOUT_DIRECTION_LTR // we position with absolute margins
        r.clipChildren = false
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        )
        lp.gravity = Gravity.TOP or Gravity.START
        return try {
            wm.addView(r, lp)
            r.addOnLayoutChangeListener { _, l, t, rr, b, ol, ot, orr, ob ->
                if (rr - l != orr - ol || b - t != ob - ot) regions.values.forEach { position(it) }
            }
            root = r
            true
        } catch (e: Exception) {
            Log.e(TAG, "addView failed", e)
            AppState.lastError = "فشل إظهار الطبقة: ${e.message}"
            AppState.changed()
            false
        }
    }

    fun update(region: String, text: String, rect: FloatArray?, style: OverlayStyle) {
        if (text.isBlank()) {
            clear(region)
            return
        }
        if (!attach()) return
        val rv = regions.getOrPut(region) { createRegion(region) }
        if (rect != null) rv.rect = rect
        rv.style = style
        applyStyle(rv)
        rv.text.text = text
        position(rv)
        show(rv)
        AppState.lastText = text
        AppState.changed()
    }

    fun clear(region: String) {
        if (region == "all" || region.isEmpty()) {
            regions.values.forEach { hide(it) }
        } else {
            regions[region]?.let { hide(it) }
        }
    }

    fun showTest() {
        val style = OverlayStyle(32f, 0.6f, Color.WHITE)
        update("dialogue", "فرانكلين: يا رجل، وش قاعد تسوي؟ لازم نطلع من هنا الحين!", null, style)
        update("notification", "اضغط ⬅ لفتح الخريطة. توجّه إلى العلامة الصفراء.", null, style.copy(fontSize = 24f))
        update(
            "phone",
            "رسالة من لامار:\nتعال عندي البيت، عندي شغلة لك. لا تتأخر يا صاحبي.",
            null,
            style.copy(fontSize = 26f, bgOpacity = 0.85f),
        )
    }

    fun destroy() {
        root?.let {
            try { wm.removeView(it) } catch (_: Exception) { }
        }
        root = null
        regions.clear()
    }

    // ---- internals ----

    private fun createRegion(name: String): RegionView {
        val box = FrameLayout(ctx)
        box.clipChildren = false
        box.layoutDirection = View.LAYOUT_DIRECTION_LTR
        val tv = TextView(ctx)
        tv.typeface = typeface
        tv.textDirection = View.TEXT_DIRECTION_RTL
        tv.textAlignment = View.TEXT_ALIGNMENT_GRAVITY
        tv.gravity = Gravity.CENTER
        tv.setShadowLayer(4f, 0f, 2f, Color.BLACK)
        tv.setLineSpacing(0f, 1.1f)
        val padH = dp(18)
        val padV = dp(8)
        tv.setPadding(padH, padV, padH, padV)

        val tvLp = if (name == "phone") {
            FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        } else {
            FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                gravity = if (name == "notification") Gravity.TOP or Gravity.RIGHT
                else Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
            }
        }
        box.addView(tv, tvLp)
        box.alpha = 0f
        box.visibility = View.GONE
        root!!.addView(
            box,
            FrameLayout.LayoutParams(1, 1).apply { gravity = Gravity.TOP or Gravity.LEFT },
        )
        return RegionView(name, box, tv, defaultRect(name), OverlayStyle(32f, 0.6f, Color.WHITE))
    }

    private fun applyStyle(rv: RegionView) {
        val s = rv.style
        rv.text.setTextColor(s.color)
        rv.text.background = GradientDrawable().apply {
            cornerRadius = dp(16).toFloat()
            if (s.bgOpacity > 0.05f) setStroke(dp(1), Color.argb(36, 255, 255, 255))
            setColor(Color.argb((s.bgOpacity * 255).toInt(), Color.red(s.bgColor), Color.green(s.bgColor), Color.blue(s.bgColor)))
        }
        if (rv.name == "phone") {
            val max = s.fontSize.toInt().coerceAtLeast(11)
            rv.text.setAutoSizeTextTypeUniformWithConfiguration(10, max, 1, TypedValue.COMPLEX_UNIT_SP)
        } else {
            rv.text.setAutoSizeTextTypeWithDefaults(TextView.AUTO_SIZE_TEXT_TYPE_NONE)
            rv.text.setTextSize(TypedValue.COMPLEX_UNIT_SP, s.fontSize)
        }
    }

    /** Places the box over the same spot as the English text. */
    private fun position(rv: RegionView) {
        val (sw, sh) = screenSize()
        val x = (rv.rect[0] * sw).toInt()
        val y = (rv.rect[1] * sh).toInt()
        val w = (rv.rect[2] * sw).toInt().coerceAtLeast(dp(80))
        val h = (rv.rect[3] * sh).toInt().coerceAtLeast(dp(40))
        val lp = rv.box.layoutParams as FrameLayout.LayoutParams
        lp.width = w
        when (rv.name) {
            "phone" -> {
                // Exact panel; text auto-fits inside it.
                lp.height = h
                lp.gravity = Gravity.TOP or Gravity.LEFT
                lp.leftMargin = x
                lp.topMargin = y
                lp.bottomMargin = 0
            }
            "dialogue" -> {
                // Anchor to the bottom of the subtitle area; longer Arabic grows upward.
                lp.height = ViewGroup.LayoutParams.WRAP_CONTENT
                lp.gravity = Gravity.BOTTOM or Gravity.LEFT
                lp.leftMargin = x
                lp.topMargin = 0
                lp.bottomMargin = (sh - (y + h)).coerceAtLeast(0)
            }
            else -> {
                // Anchor to the top of the area; grows downward.
                lp.height = ViewGroup.LayoutParams.WRAP_CONTENT
                lp.gravity = Gravity.TOP or Gravity.LEFT
                lp.leftMargin = x
                lp.topMargin = y
                lp.bottomMargin = 0
            }
        }
        if (rv.name != "phone") rv.text.maxWidth = w
        rv.box.layoutParams = lp
    }

    private fun show(rv: RegionView) {
        rv.box.animate().cancel()
        if (rv.box.visibility != View.VISIBLE) {
            rv.box.alpha = 0f
            rv.box.visibility = View.VISIBLE
        }
        rv.box.animate().alpha(1f).setDuration(180).start()
    }

    private fun hide(rv: RegionView) {
        if (rv.box.visibility != View.VISIBLE) return
        rv.box.animate().cancel()
        rv.box.animate().alpha(0f).setDuration(250).withEndAction {
            rv.box.visibility = View.GONE
        }.start()
    }

    private fun screenSize(): Pair<Int, Int> {
        val r = root
        if (r != null && r.width > 0 && r.height > 0) return r.width to r.height
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = wm.maximumWindowMetrics.bounds
            b.width() to b.height()
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            dm.widthPixels to dm.heightPixels
        }
    }

    private fun defaultRect(name: String): FloatArray = when (name) {
        "notification" -> floatArrayOf(0.62f, 0.05f, 0.35f, 0.22f)
        "phone" -> floatArrayOf(0.62f, 0.30f, 0.24f, 0.55f)
        else -> floatArrayOf(0.15f, 0.78f, 0.70f, 0.16f)
    }

    private fun dp(v: Int): Int = (v * ctx.resources.displayMetrics.density).toInt()

    private fun loadTypeface(): Typeface {
        val base = try {
            Typeface.createFromAsset(ctx.assets, "fonts/Cairo.ttf")
        } catch (e: Exception) {
            null
        }
        if (base == null) return Typeface.create("sans-serif", Typeface.BOLD)
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            Typeface.create(base, 800, false)
        } else {
            Typeface.create(base, Typeface.BOLD)
        }
    }

    companion object {
        private const val TAG = "Overlay"
    }
}
