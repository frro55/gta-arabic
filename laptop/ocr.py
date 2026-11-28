"""English OCR with the Windows built-in engine (Windows.Media.Ocr) + OpenCV preprocessing."""
from __future__ import annotations

import asyncio

import cv2
import numpy as np
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine


def preprocess(crop_bgr: np.ndarray) -> np.ndarray:
    """Upscale 2x, grayscale, boost contrast, binarize -> dark text on white (uint8 gray)."""
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # GTA subtitles are light text on a dark box: make text dark on light.
    if bw.mean() < 127:
        bw = 255 - bw
    # small white border helps the engine with text touching the edge
    return cv2.copyMakeBorder(bw, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


def thumb_signature(crop_bgr: np.ndarray) -> np.ndarray:
    """Tiny grayscale thumbnail used to detect whether the region changed."""
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (96, 24), interpolation=cv2.INTER_AREA).astype(np.int16)


def changed(a: np.ndarray | None, b: np.ndarray, threshold: float = 3.0) -> bool:
    if a is None or a.shape != b.shape:
        return True
    return float(np.abs(a - b).mean()) > threshold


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
        """Whole-region text, lines joined with spaces (subtitles wrap over lines)."""
        if crop_bgr.size == 0:
            return ""
        return " ".join(self.read_lines(preprocess(crop_bgr)))
