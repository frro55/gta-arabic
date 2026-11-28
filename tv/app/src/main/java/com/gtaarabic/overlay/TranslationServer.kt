package com.gtaarabic.overlay

import android.util.Log
import org.java_websocket.WebSocket
import org.java_websocket.handshake.ClientHandshake
import org.java_websocket.server.WebSocketServer
import java.net.InetSocketAddress

/** WebSocket server on port 8765. Every text frame is a JSON message from the laptop. */
class TranslationServer(
    port: Int,
    private val onText: (String) -> Unit,
    private val onBindError: () -> Unit,
) : WebSocketServer(InetSocketAddress(port)) {

    init {
        isReuseAddr = true
        connectionLostTimeout = 30
    }

    override fun onStart() {
        AppState.serverRunning = true
        AppState.lastError = null
        AppState.changed()
    }

    override fun onOpen(conn: WebSocket, handshake: ClientHandshake) {
        AppState.clients = connections.size
        AppState.changed()
    }

    override fun onClose(conn: WebSocket, code: Int, reason: String?, remote: Boolean) {
        AppState.clients = connections.count { it != conn && it.isOpen }
        AppState.changed()
    }

    override fun onMessage(conn: WebSocket, message: String) {
        onText(message)
    }

    override fun onError(conn: WebSocket?, ex: Exception) {
        Log.e(TAG, "ws error", ex)
        if (conn == null) {
            // Server-level error (e.g. port busy). Ask the service to retry.
            AppState.serverRunning = false
            AppState.lastError = ex.message ?: ex.javaClass.simpleName
            AppState.changed()
            onBindError()
        }
    }

    companion object {
        private const val TAG = "TranslationServer"
    }
}
