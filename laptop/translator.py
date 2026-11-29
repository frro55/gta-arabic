"""English -> Arabic translation with a SQLite cache. Pluggable backends:
  google (free, literal) | gemini (free API key, natural + context) | deepl (key) | claude (key, paid).
AI backends fall back to Google automatically on any error (rate limit, no internet...)."""
from __future__ import annotations

import http.client
import json
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

import textfix
from config import BASE_DIR

UA = {"User-Agent": "Mozilla/5.0"}

SYSTEM_PROMPT = (
    "You translate English video-game subtitles from Grand Theft Auto into natural, casual Arabic "
    "as a Saudi gamer would say it (light Gulf colloquial, never stiff formal MSA). "
    "Translate the meaning and tone, not word by word: slang, jokes, insults and idioms should sound natural. "
    "Keep character names and place names as they are (written in Arabic letters is fine, e.g. Franklin -> فرانكلين). "
    "Keep it short like a subtitle. Fix obvious OCR typos silently. "
    "Reply with the Arabic translation of the NEW line only - no quotes, no notes."
)


class _Pool:
    """Keep-alive HTTPS connections per host: skips the TLS handshake (saves ~300-800 ms per call)."""

    def __init__(self):
        self._conns: dict[str, http.client.HTTPSConnection] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def request(self, method: str, url: str, body: bytes | None, headers: dict, timeout: float) -> tuple[int, bytes]:
        u = urllib.parse.urlsplit(url)
        host, path = u.netloc, u.path + ("?" + u.query if u.query else "")
        with self._guard:
            lock = self._locks.setdefault(host, threading.Lock())
        with lock:
            for attempt in (1, 2):
                conn = self._conns.get(host)
                if conn is None:
                    conn = self._conns[host] = http.client.HTTPSConnection(host, timeout=timeout)
                try:
                    conn.timeout = timeout
                    conn.request(method, path, body=body, headers=headers)
                    r = conn.getresponse()
                    return r.status, r.read()
                except (http.client.HTTPException, OSError):
                    conn.close()
                    self._conns.pop(host, None)
                    if attempt == 2:
                        raise
        raise RuntimeError("unreachable")

    def warm(self, url: str) -> None:
        """Open the connection in advance so the first subtitle is fast too."""
        try:
            self.request("HEAD", url, None, UA, 5)
        except Exception:  # noqa: BLE001
            pass


POOL = _Pool()


class HttpError(Exception):
    def __init__(self, code: int, body: bytes):
        super().__init__(f"HTTP {code}: {body[:200]!r}")
        self.code = code


def _http_json(url: str, body: dict | None = None, headers: dict | None = None, timeout: float = 10):
    data = json.dumps(body).encode() if body is not None else None
    h = {"content-type": "application/json", **UA, **(headers or {})}
    status, raw = POOL.request("POST" if data is not None else "GET", url, data, h, timeout)
    if status >= 400:
        raise HttpError(status, raw)
    return json.loads(raw.decode("utf-8"))


class GoogleFree:
    name = "google"

    def translate(self, text: str, context: list[str]) -> str:  # noqa: ARG002
        url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=ar&dt=t&q="
               + urllib.parse.quote(text))
        status, raw = POOL.request("GET", url, None, UA, 8)
        if status >= 400:
            raise HttpError(status, raw)
        data = json.loads(raw.decode("utf-8"))
        return "".join(part[0] for part in data[0] if part and part[0]).strip()


class Gemini:
    name = "gemini"
    BASE = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, key: str, model: str = ""):
        self.key = key
        self.model = model or self.pick_model(key)

    @classmethod
    def pick_model(cls, key: str) -> str:
        """Newest 'flash' model the key can use (free tier friendly)."""
        try:
            data = _http_json(f"{cls.BASE}/models?key={urllib.parse.quote(key)}&pageSize=200")
            names = [m["name"].split("/")[-1] for m in data.get("models", [])
                     if "generateContent" in m.get("supportedGenerationMethods", [])]
            flash = [n for n in names if "flash" in n and "lite" not in n and "image" not in n
                     and "tts" not in n and "live" not in n and "exp" not in n and "preview" not in n]
            flash = flash or [n for n in names if "flash" in n]
            if flash:
                return sorted(flash, reverse=True)[0]
        except Exception:  # noqa: BLE001
            pass
        return "gemini-2.5-flash"

    def translate(self, text: str, context: list[str]) -> str:
        prompt = ""
        if context:
            prompt += "Previous lines (for context only):\n" + "\n".join(f"- {c}" for c in context) + "\n\n"
        prompt += f"NEW line:\n{text}"
        body = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 300,
                                 "thinkingConfig": {"thinkingBudget": 0}},
        }
        url = f"{self.BASE}/models/{self.model}:generateContent?key={urllib.parse.quote(self.key)}"
        try:
            data = _http_json(url, body, timeout=12)
        except HttpError as e:
            if e.code == 400:  # model may not accept thinkingConfig -> retry without it
                body["generationConfig"].pop("thinkingConfig", None)
                data = _http_json(url, body, timeout=12)
            else:
                raise
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip().strip('"«»')


class DeepLFree:
    name = "deepl"

    def __init__(self, key: str):
        self.key = key

    def translate(self, text: str, context: list[str]) -> str:
        body = urllib.parse.urlencode({"text": text, "source_lang": "EN", "target_lang": "AR",
                                       "context": " ".join(context)}).encode()
        status, raw = POOL.request("POST", "https://api-free.deepl.com/v2/translate", body, {
            **UA, "Authorization": f"DeepL-Auth-Key {self.key}",
            "content-type": "application/x-www-form-urlencoded"}, 10)
        if status >= 400:
            raise HttpError(status, raw)
        return json.loads(raw.decode("utf-8"))["translations"][0]["text"].strip()


class ClaudeApi:
    name = "claude"

    def __init__(self, key: str, model: str = "claude-haiku-5-5"):
        self.key = key
        self.model = model

    def translate(self, text: str, context: list[str]) -> str:
        prompt = ("Previous lines:\n" + "\n".join(context) + "\n\n" if context else "") + f"NEW line:\n{text}"
        data = _http_json("https://api.anthropic.com/v1/messages", {
            "model": self.model, "max_tokens": 300, "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}],
        }, headers={"x-api-key": self.key, "anthropic-version": "2023-06-01"}, timeout=20)
        return data["content"][0]["text"].strip()


def make_backend(cfg: dict):
    t = cfg.get("translator", {})
    kind = t.get("backend", "google")
    if kind == "gemini" and t.get("gemini_key"):
        return Gemini(t["gemini_key"], t.get("gemini_model", ""))
    if kind == "deepl" and t.get("deepl_key"):
        return DeepLFree(t["deepl_key"])
    if kind == "claude" and t.get("claude_key"):
        return ClaudeApi(t["claude_key"])
    return GoogleFree()


class Translator:
    """Thread-safe, cached (per backend), keeps a short dialogue history for context."""

    def __init__(self, cfg: dict):
        self.backend = make_backend(cfg)
        self.fallback = GoogleFree()
        self.last_error = ""
        self.history: deque[str] = deque(maxlen=4)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(BASE_DIR / "cache.sqlite3"), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS tr4 (backend TEXT, src TEXT, ar TEXT, PRIMARY KEY(backend, src))")
        self._db.commit()

    @staticmethod
    def _key(text: str) -> str:
        return " ".join(text.lower().split())

    def _get(self, backend: str, k: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT ar FROM tr4 WHERE backend=? AND src=?", (backend, k)).fetchone()
        return row[0] if row else None

    def _put(self, backend: str, k: str, ar: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO tr4 VALUES (?,?,?)", (backend, k, ar))
            self._db.commit()

    @property
    def is_ai(self) -> bool:
        return self.backend.name != "google"

    def cached(self, text: str) -> str | None:
        return self._get(self.backend.name, self._key(text))

    def quick(self, text: str) -> str:
        """Fast literal Google translation (~150 ms), shown while the AI one is on its way."""
        fixed = textfix.override(text)
        if fixed:
            return fixed
        k = self._key(text)
        hit = self._get("google", k)
        if hit:
            return hit
        ar = self.fallback.translate(textfix.prepare(text), [])
        if ar:
            self._put("google", k, ar)
        return ar

    def warm(self) -> None:
        textfix.warm()
        POOL.warm("https://translate.googleapis.com/")
        if self.backend.name == "gemini":
            POOL.warm(Gemini.BASE + "/")

    def translate(self, text: str) -> tuple[str, bool]:
        """Returns (arabic, from_cache)."""
        fixed = textfix.override(text)
        if fixed:
            self.history.append(text)
            return fixed, True
        k = self._key(text)
        hit = self._get(self.backend.name, k)
        if hit:
            self.history.append(text)
            return hit, True
        context = list(self.history)
        src = textfix.prepare(text)
        try:
            ar = self.backend.translate(src, context)
            self.last_error = ""
            if ar:
                self._put(self.backend.name, k, ar)
        except Exception as e:  # noqa: BLE001
            if self.backend.name == "google":
                raise
            self.last_error = f"{self.backend.name}: {e}"
            ar = self._get("google", k) or self.fallback.translate(src, context)  # not cached as AI result
        self.history.append(text)
        return ar, False
