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


def preprocess_bright(crop_bgr: np.ndarray) -> np.ndarray:
    """GTA subtitles are white text with a dark outline, often over a busy scene:
    keep only near-white pixels -> black text on white."""
    big = cv2.resize(crop_bgr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    hsv = cv2.cvtColor(big, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 0, 185), (180, 60, 255))  # bright & unsaturated
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
    return _finish(255 - mask)


def preprocess_otsu(crop_bgr: np.ndarray) -> np.ndarray:
    """Fallback: text on a solid box (subtitle background on)."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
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


def text_score(text: str) -> float:
    """How much this looks like real English (0..1-ish)."""
    if not text:
        return 0.0
    letters = sum(c.isalpha() for c in text)
    words = _WORD.findall(text)
    return (letters / max(1, len(text.replace(" ", "")))) * min(1.0, len(words) / 2)


def clean(text: str) -> str:
    text = " ".join(text.split())
    return text.replace("|", "I").strip(" -_~")


class WinOcr:
    """Not thread-safe: create and use one instance per worker thread."""

    def __init__(self, lang: str = "en-US"):
        self.engine = OcrEngine.try_create_from_language(Language(lang))
        if self.engine is None:
            raise RuntimeError(f"Windows OCR language {lang} is not installed")
        self._loop = asyncio.new_event_loop()

    def read_lines(self, gray: np.ndarray) -> list[str]:
        bgra = np.ascontiguousarray(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGRA))
        h, w = bgra.shape[:2]
        bmp = SoftwareBitmap.create_copy_from_buffer(
            memoryview(bgra.tobytes()), BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.PREMULTIPLIED
        )
        result = self._loop.run_until_complete(self.engine.recognize_async(bmp))
        return [ln.text.strip() for ln in result.lines if ln.text.strip()]

    def read(self, crop_bgr: np.ndarray) -> str:
        """Best of (bright-text mask, Otsu). Lines joined with spaces."""
        if crop_bgr.size == 0:
            return ""
        best, best_score = "", 0.0
        for prep in (preprocess_bright, preprocess_otsu):
            t = clean(" ".join(self.read_lines(prep(crop_bgr))))
            s = text_score(t)
            if s > best_score:
                best, best_score = t, s
            if s > 0.8:
                break
        return best if best_score >= 0.35 else ""
