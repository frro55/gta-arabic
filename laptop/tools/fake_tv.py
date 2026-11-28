"""Fake TV for testing without the real TV: prints every message it receives.

Run:  python tools/fake_tv.py      then in the app use IP 127.0.0.1 (or press discover).
"""
import asyncio
import json
import socket
import threading

from websockets.asyncio.server import serve

WS_PORT = 8765
DISCOVERY_PORT = 8766


def discovery_responder() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", DISCOVERY_PORT))
    while True:
        data, addr = s.recvfrom(512)
        if data.startswith(b"GTA_AR_DISCOVER"):
            s.sendto(f"GTA_AR_TV|127.0.0.1|{WS_PORT}|FakeTV".encode(), addr)
            print("[discovery] replied to", addr, flush=True)


async def handler(ws) -> None:
    print("[ws] laptop connected", flush=True)
    async for raw in ws:
        msg = json.loads(raw)
        if msg.get("type") != "ping":
            print("[ws]", json.dumps(msg, ensure_ascii=False), flush=True)
    print("[ws] laptop disconnected", flush=True)


async def main() -> None:
    threading.Thread(target=discovery_responder, daemon=True).start()
    async with serve(handler, "0.0.0.0", WS_PORT):
        print(f"Fake TV listening on ws://0.0.0.0:{WS_PORT} (discovery udp {DISCOVERY_PORT})", flush=True)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
