"""English OCR with the Windows built-in engine (Windows.Media.Ocr) + OpenCV preprocessing."""
from __future__ import annotations

import asyncio
import re

import cv2
import numpy as np
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine


def _finish(bw: np.ndarray) -> np.ndarray:
    return cv2.copyMakeBorder(bw, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


def _scale_for(crop: np.ndarray) -> float:
    """Upscale small captures more: Windows OCR is happiest with ~40-60 px tall letters."""
    return float(np.clip(300.0 / max(1, crop.shape[0]), 2.0, 4.0))


def preprocess_bright(crop_bgr: np.ndarray, vmin: int = 185) -> np.ndarray:
    """GTA subtitles are white text with a dark outline, often over a busy scene.
    Soft mask (keeps anti-aliased edges, unlike a hard threshold): bright + unsaturated -> dark ink."""
    s = _scale_for(crop_bgr)
    big = cv2.resize(crop_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    hsv = cv2.cvtColor(big, cv2.COLOR_BGR2HSV).astype(np.float32)
    sat, val = hsv[:, :, 1], hsv[:, :, 2]
    lo = float(vmin) - 40.0
    ink = np.clip((val - lo) / max(1.0, 255.0 - lo), 0, 1) * np.clip((110.0 - sat) / 50.0, 0, 1)
    gray = (255 - ink * 255).astype(np.uint8)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    return _finish(gray)


def preprocess_otsu(crop_bgr: np.ndarray) -> np.ndarray:
    """Fallback: text on a solid box (subtitle background on)."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    s = _scale_for(crop_bgr)
    gray = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if bw.mean() < 127:
        bw = 255 - bw
    return _finish(bw)


# kept for older imports
preprocess = preprocess_otsu


def thumb_signature(crop_bgr: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (96, 24), interpolation=cv2.INTER_AREA).astype(np.int16)


def changed(a: np.ndarray | None, b: np.ndarray, threshold: float = 3.0) -> bool:
    if a is None or a.shape != b.shape:
        return True
    return float(np.abs(a - b).mean()) > threshold


_WORD = re.compile(r"[A-Za-z]{2,}")


_CLEAN_TOKEN = re.compile(r"^[\"'(]*[A-Za-z]+(?:['’-][A-Za-z]+)*[.,!?;:\"')…]*$")
_VOWEL = re.compile(r"[aeiouyAEIOUY]")


def text_score(text: str) -> float:
    """How much this looks like real English (0..1). Junk like '&l-b-i Xu_ u :ælS-il»' scores ~0."""
    if not text:
        return 0.0
    if any(ord(c) > 127 and c not in "’…—–" for c in text):
        return 0.0  # OCR junk (æ, ö, », Arabic…) - English subtitles are plain ASCII
    tokens = text.split()
    letters = [c for c in text if c.isalpha()]
    if len(tokens) >= 2 and letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        return 0.0  # ALL-CAPS = game HUD / button prompts (e.g. "GOODBYE ⓧ TAUNT ⓨ LOCAL"), not dialogue
    good = [t for t in tokens if _CLEAN_TOKEN.match(t) and (_VOWEL.search(t) or len(t) <= 2)]
    real = [t for t in good if len(t.strip(".,!?;:\"'()…")) >= 2]
    if len(real) < 2 and not (len(tokens) == 1 and len(real) == 1 and len(real[0]) >= 3):
        return 0.0
    return len(good) / len(tokens)


_KEEP_SINGLE = {"I", "a", "A", "&"}
_QUESTION_WORDS = re.compile(
    r"\b(can|could|do|does|did|is|are|was|were|will|would|should|have|has|what|why|how|who|where|when|you|right|huh|ok|okay)\b",
    re.I)


def clean(text: str) -> str:
    """Fix typical OCR slips on game subtitles."""
    text = " ".join(text.split()).replace("|", "I").strip(" -_~")
    # single non-letter specks anywhere ("@", "©", "•") are controller icons
    tokens = [t for t in text.split() if not (len(t) == 1 and not t.isalnum() and t not in _KEEP_SINGLE)]
    # a lone '0'/'O'/'o'/'D'/'2' after the last word is a misread '?'
    if len(tokens) >= 2 and tokens[-1] in {"0", "O", "o", "D", "2", "?"} and _QUESTION_WORDS.search(text):
        tokens = tokens[:-1]
        tokens[-1] = tokens[-1].rstrip(".,") + "?"
    # drop stray 1-char symbols at the edges (button icons, specks)
    while tokens and len(tokens[0]) == 1 and tokens[0] not in _KEEP_SINGLE:
        tokens = tokens[1:]
    while tokens and len(tokens[-1]) == 1 and tokens[-1] not in _KEEP_SINGLE:
        tokens = tokens[:-1]
    out = " ".join(tokens)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)  # "word ." -> "word."
    out = re.sub(r"([.!?])\s+([a-z])", lambda m: m.group(1) + " " + m.group(2).upper(), out)  # sentence case
    return out


class WinOcr:
    """Not thread-safe: create and use one instance per worker thread."""

    def __init__(self, lang: str = "en-US"):
        self.engine = OcrEngine.try_create_from_language(Language(lang))
        if self.engine is None:
            raise RuntimeError(f"Windows OCR language {lang} is not installed")
        self._loop = asyncio.new_event_loop()
        self._last_win = "bright"

    def read_lines(self, gray: np.ndarray) -> list[str]:
        bgra = np.ascontiguousarray(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGRA))
        h, w = bgra.shape[:2]
        bmp = SoftwareBitmap.create_copy_from_buffer(
            memoryview(bgra.tobytes()), BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED
        )
        result = self._loop.run_until_complete(self.engine.recognize_async(bmp))
        return [ln.text.strip() for ln in result.lines if ln.text.strip()]

    def read(self, crop_bgr: np.ndarray, mode: str = "auto", bright_min: int = 185) -> str:
        """Best of (bright-text mask, Otsu). Lines joined with spaces."""
        if crop_bgr.size == 0:
            return ""
        bright = ("bright", lambda c: preprocess_bright(c, bright_min))
        box = ("box", preprocess_otsu)
        preps = {"bright": [bright], "box": [box]}.get(mode, [bright, box])
        # try the method that won last time first -> usually 1 OCR pass instead of 2
        preps.sort(key=lambda p: 0 if p[0] == self._last_win else 1)
        best, best_score, winner = "", 0.0, None
        for name, prep in preps:
            t = clean(" ".join(self.read_lines(prep(crop_bgr))))
            s = text_score(t)
            if s > best_score:
                best, best_score, winner = t, s, name
            if s > 0.8:
                break
        if winner and best_score >= 0.7:
            self._last_win = winner
        return best if best_score >= 0.7 else ""
