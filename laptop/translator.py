"""English -> Arabic translation with a SQLite cache. Pluggable backends:
  google (default, free) | deepl (free API key) | claude (API key)."""
from __future__ import annotations

import json
import sqlite3
import threading
import urllib.parse
import urllib.request

from config import BASE_DIR

UA = {"User-Agent": "Mozilla/5.0"}


class GoogleFree:
    name = "google"

    def translate(self, text: str) -> str:
        url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ar&dt=t&q="
               + urllib.parse.quote(text))
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        return "".join(part[0] for part in data[0] if part and part[0]).strip()


class DeepLFree:
    name = "deepl"

    def __init__(self, key: str):
        self.key = key

    def translate(self, text: str) -> str:
        body = urllib.parse.urlencode({"text": text, "source_lang": "EN", "target_lang": "AR"}).encode()
        req = urllib.request.Request("https://api-free.deepl.com/v2/translate", data=body,
                                     headers={"Authorization": f"DeepL-Auth-Key {self.key}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))["translations"][0]["text"].strip()


class ClaudeApi:
    name = "claude"

    def __init__(self, key: str, model: str = "claude-haiku-5-5"):
        self.key = key
        self.model = model

    def translate(self, text: str) -> str:
        body = json.dumps({
            "model": self.model,
            "max_tokens": 400,
            "system": "Translate GTA game subtitles from English to natural Saudi-friendly Arabic. "
                      "Keep character names as-is. Reply with the translation only.",
            "messages": [{"role": "user", "content": text}],
        }).encode()
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
            "x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))["content"][0]["text"].strip()


def make_backend(cfg: dict):
    t = cfg.get("translator", {})
    kind = t.get("backend", "google")
    if kind == "deepl" and t.get("deepl_key"):
        return DeepLFree(t["deepl_key"])
    if kind == "claude" and t.get("claude_key"):
        return ClaudeApi(t["claude_key"])
    return GoogleFree()


class Translator:
    """Thread-safe cached translator."""

    def __init__(self, cfg: dict):
        self.backend = make_backend(cfg)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(BASE_DIR / "cache.sqlite3"), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS tr (src TEXT PRIMARY KEY, ar TEXT)")
        self._db.commit()

    @staticmethod
    def _key(text: str) -> str:
        return " ".join(text.lower().split())

    def translate(self, text: str) -> tuple[str, bool]:
        """Returns (arabic, from_cache)."""
        k = self._key(text)
        with self._lock:
            row = self._db.execute("SELECT ar FROM tr WHERE src=?", (k,)).fetchone()
        if row:
            return row[0], True
        ar = self.backend.translate(text)
        if ar:
            with self._lock:
                self._db.execute("INSERT OR REPLACE INTO tr VALUES (?,?)", (k, ar))
                self._db.commit()
        return ar, False
