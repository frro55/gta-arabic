"""Background worker: capture Remote Play ~3x/sec, OCR regions, translate stable text, send to TV."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from typing import Callable

import numpy as np

import config
import textfix
from capture import WindowCapturer, crop_rel
from ocr import WinOcr, changed, preprocess_bright, preprocess_otsu, thumb_signature
from translator import Translator

ACTIVE_REGIONS = ["dialogue", "notification", "phone"]
CLEAR_AFTER = 1.0
JUNK_GRACE = 2.5  # seconds of junk-only reads before we treat the region as empty  # seconds of empty region before clearing the TV


def similar(a: str, b: str, th: float = 0.88) -> bool:
    if not a or not b:
        return a == b
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= th


class _RegionState:
    def __init__(self):
        self.sig: np.ndarray | None = None
        self.prev = ""          # last OCR read
        self.stable = 0         # consecutive similar reads
        self.sent = ""          # last English text sent to TV
        self.empty_since: float | None = None
        self.junk_since: float | None = None


class OcrWorker:
    def __init__(
        self,
        cfg: dict,
        on_status: Callable[[str], None],
        on_text: Callable[[str, str, np.ndarray, np.ndarray], None],
        hwnd_provider: Callable[[], int | None] | None = None,
        send: Callable[[dict], None] | None = None,
        on_translation: Callable[[str, str, str], None] | None = None,
    ):
        self.cfg = cfg
        self.on_status = on_status
        self.on_text = on_text  # (region, english, crop) - every OCR result
        self.hwnd_provider = hwnd_provider
        self.send = send or (lambda m: None)
        self.sending = True  # False = preview only (read but don't translate/send) - used by setup steps
        self.on_translation = on_translation or (lambda r, en, ar: None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pools = {r: (ThreadPoolExecutor(max_workers=1), ThreadPoolExecutor(max_workers=1))
                       for r in ("dialogue", "notification", "phone")}
        self._tlock = threading.Lock()
        self._gen: dict[str, int] = {}
        self._done: dict[str, int] = {}
        self._translator: Translator | None = None
        self._translator_sig = ""

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        textfix.warm()  # load the dictionary now, not on the first subtitle
        threading.Thread(target=self._get_translator, daemon=True).start()  # open the connection now too
        self._thread = threading.Thread(target=self._run, name="ocr", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # --- translation (off the capture thread) ---
    def _get_translator(self) -> Translator:
        sig = repr(self.cfg.get("translator"))
        with self._tlock:
            if self._translator is None or sig != self._translator_sig:
                self._translator = Translator(self.cfg)
                self._translator_sig = sig
                threading.Thread(target=self._translator.warm, daemon=True).start()
            return self._translator

    def _submit(self, region: str, en: str) -> None:
        """Two-stage: instant Google line, then the AI line replaces it on the TV."""
        with self._tlock:
            self._gen[region] = self._gen.get(region, 0) + 1
            gen = self._gen[region]
        tr = self._get_translator()
        hit = tr.cached(en)
        if hit:  # repeated line -> instant, best quality
            self._deliver(region, en, hit, gen, final=True)
            return
        final_pool, quick_pool = self._pools[region]
        if tr.is_ai:
            quick_pool.submit(self._job, region, en, gen, False)
        final_pool.submit(self._job, region, en, gen, True)

    def _cancel(self, region: str) -> None:
        with self._tlock:
            self._gen[region] = self._gen.get(region, 0) + 1

    def _job(self, region: str, en: str, gen: int, final: bool) -> None:
        with self._tlock:
            if gen != self._gen.get(region):
                return  # the subtitle already changed while this waited - skip the network call
        tr = self._get_translator()
        try:
            ar = tr.translate(en)[0] if final else tr.quick(en)
        except Exception as e:  # noqa: BLE001
            if final:
                self.on_status(f"🟡 الترجمة فشلت: {type(e).__name__}")
            return
        if final and tr.last_error:
            self.on_status("🟡 Gemini ما رد — استخدمت Google مؤقتاً")
        self._deliver(region, en, ar, gen, final)

    def _deliver(self, region: str, en: str, ar: str, gen: int, final: bool) -> None:
        with self._tlock:
            if gen != self._gen.get(region) or not ar:
                return  # subtitle already changed/cleared
            if not final and self._done.get(region) == gen:
                return  # the AI line already arrived first
            if final:
                self._done[region] = gen
        self.send(config.update_message(self.cfg, region, ar))
        if final:
            self.on_translation(region, en, ar)

    def _run(self) -> None:
        ocr = WinOcr()
        cap = WindowCapturer(self.cfg.get("window_title", "PS Remote Play"), self.hwnd_provider)
        states = {r: _RegionState() for r in ("dialogue", "notification", "phone")}
        interval = 1.0 / max(0.5, float(self.cfg.get("fps", 3)))
        last_status = ""

        def status(s: str) -> None:
            nonlocal last_status
            if s != last_status:
                last_status = s
                self.on_status(s)

        while not self._stop.is_set():
            t0 = time.time()
            if cap.mode == "none" and not cap.start():
                status("🔴 " + cap.error)
                self._stop.wait(2.0)
                continue
            if self.hwnd_provider and cap.mode != "none":
                want = self.hwnd_provider()
                if want and want != cap.src_hwnd:
                    cap.stop()
                    continue
            frame = cap.latest()
            if frame is None:
                status("🟡 " + (cap.error or "بانتظار صورة Remote Play …"))
                if not cap.window_alive():
                    cap.stop()
                self._stop.wait(1.0)
                continue
            h, w = frame.shape[:2]
            status(f"🟢 تقرأ الشاشة ({w}×{h})")
            now = time.time()
            for region in ACTIVE_REGIONS:
                rcfg = self.cfg["regions"][region]
                st = states[region]
                if not rcfg.get("enabled", True):
                    continue
                crop = crop_rel(frame, rcfg["rect"])
                if crop.size == 0:
                    continue
                sig = thumb_signature(crop)
                if changed(st.sig, sig):
                    st.sig = sig
                    try:
                        text = ocr.read(crop, self.cfg["ocr"]["mode"], self.cfg["ocr"]["bright_min"])
                    except Exception as e:  # noqa: BLE001
                        status(f"🔴 OCR error: {e}")
                        continue
                    o = self.cfg["ocr"]
                    proc = preprocess_otsu(crop) if o["mode"] == "box" else preprocess_bright(crop, o["bright_min"])
                    if text and textfix.is_junk(text):
                        # HUD/menu label or a bad OCR read: never translate it, and DON'T wipe the
                        # subtitle already on the TV - just ignore this read (a few seconds of only
                        # junk means the subtitle is really gone).
                        self.on_text(region, "", crop, proc)
                        st.junk_since = st.junk_since or now
                        if now - st.junk_since < JUNK_GRACE:
                            continue
                        text = ""
                    else:
                        st.junk_since = None
                        self.on_text(region, text, crop, proc)
                    st.stable = st.stable + 1 if similar(text, st.prev) else 1
                    st.prev = text
                else:
                    text = st.prev  # same picture -> same text
                    st.stable += 1

                if not text:
                    st.empty_since = st.empty_since or now
                    if st.sent and now - st.empty_since >= CLEAR_AFTER:
                        self._cancel(region)
                        if self.sending:
                            self.send({"type": "clear", "region": region})
                        st.sent = ""
                    continue
                st.empty_since = None
                # a finished sentence ("...!", "...?", "...") is sent after ONE read; otherwise wait for 2
                ready = st.stable >= 2 or (st.stable >= 1 and text.rstrip('"\')').endswith((".", "!", "?", "…")))
                if ready and not similar(text, st.sent):
                    st.sent = text
                    if self.sending:
                        self._submit(region, text)
                    else:
                        st.sent = ""  # preview: nothing sent
            self._stop.wait(max(0.0, interval - (time.time() - t0)))
        cap.stop()
        if self.sending:
            for region in ACTIVE_REGIONS:
                self.send({"type": "clear", "region": region})
        try:
            self.on_status("⏹️ متوقف")
        except RuntimeError:
            pass  # window already closed
