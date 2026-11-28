"""Connection to the TV app: UDP discovery + WebSocket client with auto-reconnect."""
from __future__ import annotations

import json
import queue
import socket
import threading
import time
from typing import Callable

from websockets.sync.client import connect

WS_PORT = 8765
DISCOVERY_PORT = 8766


def _broadcast_addresses() -> list[str]:
    addrs = {"255.255.255.255"}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addrs.add(".".join(ip.split(".")[:3] + ["255"]))  # assume /24 home network
    except OSError:
        pass
    return sorted(addrs)


def discover(timeout: float = 2.0) -> list[dict]:
    """Broadcast 'GTA_AR_DISCOVER' and collect TV replies: [{ip, port, name}]."""
    found: dict[str, dict] = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", 0))
        s.settimeout(0.3)
        for addr in _broadcast_addresses():
            try:
                s.sendto(b"GTA_AR_DISCOVER", (addr, DISCOVERY_PORT))
            except OSError:
                pass
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, src = s.recvfrom(512)
            except socket.timeout:
                continue
            parts = data.decode("utf-8", "replace").strip().split("|")
            if len(parts) >= 3 and parts[0] == "GTA_AR_TV":
                ip = parts[1] if parts[1] not in ("", "?") else src[0]
                found[ip] = {"ip": ip, "port": int(parts[2]), "name": parts[3] if len(parts) > 3 else ""}
    finally:
        s.close()
    return list(found.values())


class TvClient:
    """Background WebSocket client. send() never blocks; messages queue while reconnecting."""

    def __init__(self, on_status: Callable[[bool, str], None] | None = None):
        self._q: queue.Queue[dict] = queue.Queue(maxsize=100)
        self._target: tuple[str, int] | None = None
        self._stop = threading.Event()
        self._retarget = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.on_status = on_status

    def set_target(self, ip: str, port: int = WS_PORT) -> None:
        ip = ip.strip()
        self._target = (ip, port) if ip else None
        self._retarget.set()
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="tv-client", daemon=True)
            self._thread.start()

    def send(self, msg: dict) -> None:
        while True:
            try:
                self._q.put_nowait(msg)
                return
            except queue.Full:
                try:
                    self._q.get_nowait()  # drop oldest
                except queue.Empty:
                    pass

    def close(self) -> None:
        self._stop.set()
        self._retarget.set()

    def _status(self, ok: bool, text: str) -> None:
        self.connected = ok
        if self.on_status:
            try:
                self.on_status(ok, text)
            except Exception:
                pass

    def _run(self) -> None:
        pending: dict | None = None
        while not self._stop.is_set():
            target = self._target
            self._retarget.clear()
            if not target:
                self._status(False, "ما فيه IP")
                self._retarget.wait(1.0)
                continue
            url = f"ws://{target[0]}:{target[1]}"
            try:
                self._status(False, f"جاري الاتصال بـ {url} …")
                with connect(url, open_timeout=3, close_timeout=1, ping_interval=10, ping_timeout=10) as ws:
                    self._status(True, f"متصل بالتلفزيون {target[0]}")
                    last_ping = time.time()
                    while not self._stop.is_set() and not self._retarget.is_set():
                        if pending is None:
                            try:
                                pending = self._q.get(timeout=0.3)
                            except queue.Empty:
                                if time.time() - last_ping > 5:
                                    ws.send('{"type":"ping"}')
                                    last_ping = time.time()
                                continue
                        ws.send(json.dumps(pending, ensure_ascii=False))
                        pending = None
            except Exception as e:  # noqa: BLE001 - any network error -> retry
                self._status(False, f"غير متصل ({type(e).__name__}) — بنعيد المحاولة")
                self._retarget.wait(2.0)
        self._status(False, "متوقف")
