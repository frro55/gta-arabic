package com.gtaarabic.overlay

import android.content.Context
import android.net.wifi.WifiManager
import android.os.Build
import android.util.Log
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress

/**
 * Answers UDP broadcasts "GTA_AR_DISCOVER" on port 8766 with
 * "GTA_AR_TV|<ip>|<wsPort>|<deviceName>" so the laptop can find the TV automatically.
 */
class DiscoveryResponder(private val context: Context) {
    @Volatile private var running = false
    private var socket: DatagramSocket? = null
    private var thread: Thread? = null
    private var lock: WifiManager.MulticastLock? = null

    fun start() {
        if (running) return
        running = true
        try {
            val wifi = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
            lock = wifi?.createMulticastLock("gta-ar-discovery")?.apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (e: Exception) {
            Log.w(TAG, "multicast lock failed", e)
        }
        thread = Thread({ loop() }, "discovery").apply { isDaemon = true; start() }
    }

    private fun loop() {
        while (running) {
            try {
                val s = DatagramSocket(null).apply {
                    reuseAddress = true
                    broadcast = true
                    bind(InetSocketAddress(AppState.DISCOVERY_PORT))
                }
                socket = s
                val buf = ByteArray(512)
                while (running) {
                    val packet = DatagramPacket(buf, buf.size)
                    s.receive(packet)
                    val msg = String(packet.data, 0, packet.length, Charsets.UTF_8).trim()
                    if (msg.startsWith("GTA_AR_DISCOVER")) {
                        val reply = "GTA_AR_TV|${AppState.localIp()}|${AppState.WS_PORT}|${Build.MODEL}"
                        val bytes = reply.toByteArray(Charsets.UTF_8)
                        s.send(DatagramPacket(bytes, bytes.size, packet.address, packet.port))
                    }
                }
            } catch (e: Exception) {
                if (running) {
                    Log.w(TAG, "discovery socket error, retrying", e)
                    try { Thread.sleep(2000) } catch (_: InterruptedException) { }
                }
            } finally {
                try { socket?.close() } catch (_: Exception) { }
            }
        }
    }

    fun stop() {
        running = false
        try { socket?.close() } catch (_: Exception) { }
        try { lock?.release() } catch (_: Exception) { }
        thread?.interrupt()
    }

    companion object {
        private const val TAG = "Discovery"
    }
}
