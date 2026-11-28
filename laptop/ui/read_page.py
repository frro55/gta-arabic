"""'Text reading' page: live game picture, draggable read boxes, and what the OCR sees/reads."""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np
from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from capture import WindowCapturer, crop_rel
from config import REGION_NAMES
from ocr import WinOcr, preprocess_bright, preprocess_otsu
from ui.preview import TvPreview
from ui.theme import tokens
from ui.widgets import Card, LabeledSlider, Segmented, row, section_header, title_block


def to_pixmap(img: np.ndarray) -> QPixmap:
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    else:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    return QPixmap.fromImage(QImage(img.data, w, h, 3 * w, QImage.Format_RGB888).copy())


class ReadCanvas(TvPreview):
    """Same drag/resize behaviour as the TV preview, but edits the READ rect over the live frame."""

    def __init__(self, cfg: dict, parent=None):
        super().__init__(cfg, parent)
        self.frame: QPixmap | None = None

    def _display(self, region: str) -> dict:
        return self.cfg["regions"][region]  # has "rect" = read area

    def _box(self, region: str) -> QRectF:
        return self._area(region)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self._screen()
        path = QPainterPath()
        path.addRoundedRect(s, 12, 12)
        p.setClipPath(path)
        if self.frame is not None:
            p.drawPixmap(s.toRect(), self.frame)
        else:
            p.fillRect(s, QColor("#111"))
            p.setPen(QColor("#aaa"))
            p.drawText(s, Qt.AlignCenter, "شغّل Remote Play عشان تطلع صورة اللعبة هنا")
        p.setClipping(False)
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        for region, name in REGION_NAMES.items():
            if not self.cfg["regions"][region].get("enabled", True):
                continue
            a = self._area(region)
            sel = region == self.selected
            col = QColor(t["accent"]) if sel else QColor(255, 255, 255, 170)
            p.setPen(QPen(col, 2 if sel else 1.2, Qt.SolidLine if sel else Qt.DashLine))
            fill = QColor(t["accent"])
            fill.setAlpha(40 if sel else 0)
            p.setBrush(fill)
            p.drawRoundedRect(a, 4, 4)
            label = QRectF(a.right() - 90, a.top() - 20, 90, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(label, 4, 4)
            p.setPen(Qt.white if sel else Qt.black)
            p.drawText(label, Qt.AlignCenter, name)
        h = self._handle_rect(self.selected)
        p.setPen(QPen(Qt.white, 2))
        p.setBrush(QColor(t["accent"]))
        p.drawEllipse(h)


class _Bridge(QObject):
    result = Signal(object, object, object, str)  # frame, crop, processed, text


class ReadPage(QWidget):
    """Owns a light background tester that runs only while the page is visible."""

    changed = Signal()

    def __init__(self, cfg: dict, hwnd_provider, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.cfg = cfg
        self.hwnd_provider = hwnd_provider
        self.bridge = _Bridge()
        self.bridge.result.connect(self._on_result)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 20)
        lay.setSpacing(10)
        lay.addWidget(title_block("قراءة النص", "حدّد وين يطلع النص الإنجليزي في اللعبة — البرنامج يقرأ من داخل المربع بس."))

        self.seg = Segmented([(k, v) for k, v in REGION_NAMES.items()])
        self.seg.changed.connect(self._select)
        seg_row = QHBoxLayout()
        seg_row.addWidget(self.seg)
        seg_row.addStretch(1)
        lay.addLayout(seg_row)

        body = QHBoxLayout()
        body.setSpacing(16)
        # live canvas
        left = QVBoxLayout()
        canvas_card = Card()
        self.canvas = ReadCanvas(cfg)
        self.canvas.rectChanged.connect(lambda r, rect: self.changed.emit())
        self.canvas.regionSelected.connect(self.seg.set_current)
        canvas_card.add_widget(self.canvas, margins=(10, 10, 10, 10))
        left.addWidget(canvas_card, 1)
        hint = QLabel("اسحب المربع فوق مكان الترجمة الإنجليزية بالضبط، واسحب النقطة الزرقاء لتكبيره أو تصغيره.")
        hint.setObjectName("Secondary")
        hint.setWordWrap(True)
        left.addWidget(hint)
        body.addLayout(left, 3)

        # inspector
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(section_header("اللي يشوفه البرنامج"))
        insp = Card()
        self.crop_lbl = QLabel("—")
        self.crop_lbl.setAlignment(Qt.AlignCenter)
        self.crop_lbl.setMinimumHeight(70)
        self.proc_lbl = QLabel("—")
        self.proc_lbl.setAlignment(Qt.AlignCenter)
        self.proc_lbl.setMinimumHeight(70)
        self.text_lbl = QLabel("—")
        self.text_lbl.setWordWrap(True)
        self.text_lbl.setLayoutDirection(Qt.LeftToRight)
        self.text_lbl.setObjectName("BigValue")
        insp.add_widget(self._captioned("المنطقة من اللعبة", self.crop_lbl))
        insp.add_widget(self._captioned("بعد التنظيف (أسود = نص)", self.proc_lbl))
        insp.add_widget(self._captioned("النص المقروء", self.text_lbl))
        right.addWidget(insp)

        right.addWidget(section_header("إعدادات القراءة"))
        self.mode = Segmented([("auto", "تلقائي"), ("bright", "نص أبيض"), ("box", "نص على خلفية")])
        self.mode.set_current(cfg["ocr"]["mode"])
        self.mode.changed.connect(lambda m: self._set_ocr("mode", m))
        self.bright = LabeledSlider(120, 245, cfg["ocr"]["bright_min"])
        self.bright.valueChanged.connect(lambda v: self._set_ocr("bright_min", int(v)))
        self.fps = LabeledSlider(1, 6, cfg.get("fps", 3), fmt="{:.0f}/ث")
        self.fps.valueChanged.connect(self._set_fps)
        copy_btn = QPushButton("خلّ الترجمة تطلع بنفس المكان")
        copy_btn.clicked.connect(self._copy_to_display)
        settings = Card()
        settings.add_row(row("طريقة القراءة", self.mode))
        settings.add_row(row("حساسية النص الأبيض", self.bright, "ارفعها إذا يقرأ أشياء من الخلفية، ونزّلها إذا ما يلقط النص"))
        settings.add_row(row("سرعة القراءة", self.fps))
        settings.add_row(row("مكان الترجمة على التلفزيون", copy_btn))
        right.addWidget(settings)
        right.addStretch(1)
        body.addLayout(right, 2)
        lay.addLayout(body, 1)

    def _captioned(self, caption: str, w: QWidget) -> QWidget:
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        c = QLabel(caption)
        c.setObjectName("Secondary")
        bl.addWidget(c)
        bl.addWidget(w)
        return box

    # --- settings ---
    def _select(self, region: str) -> None:
        self.canvas.select(region)

    def _set_ocr(self, key: str, value) -> None:
        self.cfg["ocr"][key] = value
        self.changed.emit()

    def _set_fps(self, v: float) -> None:
        self.cfg["fps"] = int(v)
        self.changed.emit()

    def _copy_to_display(self) -> None:
        r = self.canvas.selected
        self.cfg["regions"][r]["display"]["rect"] = list(self.cfg["regions"][r]["rect"])
        self.changed.emit()

    # --- live tester ---
    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self._stop.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def hideEvent(self, e) -> None:  # noqa: N802
        super().hideEvent(e)
        self._stop.set()

    def _loop(self) -> None:
        ocr = WinOcr()
        cap = WindowCapturer(self.cfg.get("window_title", "PS Remote Play"), self.hwnd_provider)
        while not self._stop.is_set():
            if cap.mode == "none" or cap.src_hwnd != self.hwnd_provider():
                cap.stop()
                if not self.hwnd_provider() or not cap.start():
                    self._stop.wait(1.0)
                    continue
            frame = cap.latest()
            if frame is not None:
                region = self.canvas.selected
                crop = crop_rel(frame, self.cfg["regions"][region]["rect"])
                if crop.size:
                    o = self.cfg["ocr"]
                    proc = preprocess_otsu(crop) if o["mode"] == "box" else preprocess_bright(crop, o["bright_min"])
                    text = ocr.read(crop, o["mode"], o["bright_min"])
                    small = cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
                    self.bridge.result.emit(small, crop, proc, text)
            self._stop.wait(0.7)
        cap.stop()

    def _on_result(self, frame, crop, proc, text: str) -> None:
        self.canvas.frame = to_pixmap(frame)
        self.canvas.update()
        w = max(200, self.crop_lbl.width())
        self.crop_lbl.setPixmap(to_pixmap(crop).scaled(w, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.proc_lbl.setPixmap(to_pixmap(proc).scaled(w, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.text_lbl.setText(text or "ما فيه نص (أو النص مو واضح)")
        _ = time  # keep import for future timing info
