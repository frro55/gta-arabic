package com.gtaarabic.overlay

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

/** Starts the overlay service when the TV boots (or the app gets updated). */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        try {
            OverlayService.start(context)
        } catch (e: Exception) {
            Log.e("BootReceiver", "could not start service", e)
        }
    }
}
