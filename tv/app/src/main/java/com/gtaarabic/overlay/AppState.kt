package com.gtaarabic.overlay

import java.net.Inet4Address
import java.net.NetworkInterface

/** Shared, tiny status holder so the launcher screen can show what the service is doing. */
object AppState {
    const val WS_PORT = 8765
    const val DISCOVERY_PORT = 8766

    @Volatile var serverRunning = false
    @Volatile var clients = 0
    @Volatile var lastError: String? = null
    @Volatile var lastText: String? = null
    @Volatile var listener: (() -> Unit)? = null

    fun changed() {
        listener?.invoke()
    }

    /** Best-effort local IPv4 of the TV on the home network. */
    fun localIp(): String {
        return try {
            val candidates = NetworkInterface.getNetworkInterfaces().toList()
                .filter { it.isUp && !it.isLoopback && !it.isVirtual }
                .flatMap { nif -> nif.inetAddresses.toList().map { nif.name to it } }
                .filter { (_, addr) -> addr is Inet4Address && addr.isSiteLocalAddress }
            val preferred = candidates.firstOrNull { (name, _) ->
                name.startsWith("wlan") || name.startsWith("eth")
            } ?: candidates.firstOrNull()
            preferred?.second?.hostAddress ?: "?"
        } catch (e: Exception) {
            "?"
        }
    }
}
