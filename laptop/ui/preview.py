"""16:9 TV preview. Shows each region's Arabic box as the TV will draw it.
Drag a box to move it; drag its corner handle to resize it."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QTextOption
from PySide6.QtWidgets import QSizePolicy, QWidget

from ui.theme import tokens

SAMPLES = {
    "dialogue": "فرانكلين: وش قاعد تسوي يا رجل؟ يلا نطلع من هنا!",
    "notification": "توجّه إلى العلامة الصفراء على الخريطة.",
    "phone": "رسالة من لامار:\nتعال البيت، عندي لك شغلة. لا تتأخر.",
}
TV_HEIGHT_DP = 540.0  # Android TV logical height; fontSize is in sp on the TV
HANDLE = 12


class TvPreview(QWidget):
    rectChanged = Signal(str, list)  # region, [x,y,w,h]
    regionSelected = Signal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.selected = "dialogue"
        self.setMinimumSize(480, 270)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMouseTracking(True)
        self._drag: tuple[str, str, QPointF, list] | None = None  # (region, mode, start, rect0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return int(w * 9 / 16)

    # --- geometry helpers ---
    def _screen(self) -> QRectF:
        w, h = self.width(), self.height()
        sw = min(w, h * 16 / 9)
        sh = sw * 9 / 16
        return QRectF((w - sw) / 2, (h - sh) / 2, sw, sh)

    def _display(self, region: str) -> dict:
        return self.cfg["regions"][region]["display"]

    def _box(self, region: str) -> QRectF:
        """Where the TV draws this region's box (mirrors OverlayController.position)."""
        s = self._screen()
        d = self._display(region)
        x, y, w, h = d["rect"]
        area = QRectF(s.x() + x * s.width(), s.y() + y * s.height(), w * s.width(), h * s.height())
        if region == "phone":
            return area
        font = self._font(region)
        pad_h, pad_v = 18 * self._scale(), 8 * self._scale()
        fm = QFontMetricsF(font)
        text_r = fm.boundingRect(QRectF(0, 0, area.width() - 2 * pad_h, 10000),
                                 Qt.TextWordWrap | Qt.AlignCenter, SAMPLES[region])
        bw = min(area.width(), text_r.width() + 2 * pad_h)
        bh = text_r.height() + 2 * pad_v
        if region == "dialogue":  # bottom-anchored, centered, grows upward
            return QRectF(area.center().x() - bw / 2, area.bottom() - bh, bw, bh)
        return QRectF(area.right() - bw, area.top(), bw, bh)  # top-right anchored

    def _scale(self) -> float:
        return self._screen().height() / TV_HEIGHT_DP

    def _font(self, region: str) -> QFont:
        f = QFont("Segoe UI")
        f.setBold(True)
        f.setPixelSize(max(6, int(self._display(region)["fontSize"] * self._scale())))
        return f

    def _area(self, region: str) -> QRectF:
        s = self._screen()
        x, y, w, h = self._display(region)["rect"]
        return QRectF(s.x() + x * s.width(), s.y() + y * s.height(), w * s.width(), h * s.height())

    # --- painting ---
    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        s = self._screen()
        if getattr(self, "transparent", False):
            self._paint_boxes(p, t)
            return

        # fake "game" frame: sunset sky + city silhouettes
        path = QPainterPath()
        path.addRoundedRect(s, 14, 14)
        p.setClipPath(path)
        g = QLinearGradient(s.topLeft(), s.bottomLeft())
        g.setColorAt(0, QColor("#1d2b4a"))
        g.setColorAt(0.55, QColor("#c86b4a"))
        g.setColorAt(1, QColor("#2a1f2b"))
        p.fillRect(s, g)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 15, 25, 220))
        import random
        rnd = random.Random(7)
        x = s.left()
        while x < s.right():
            bw = s.width() * rnd.uniform(0.04, 0.09)
            bh = s.height() * rnd.uniform(0.18, 0.5)
            p.drawRect(QRectF(x, s.bottom() - bh, bw, bh))
            x += bw * rnd.uniform(0.9, 1.3)
        p.setClipping(False)
        self._paint_boxes(p, t)

    def _paint_boxes(self, p: QPainter, t: dict) -> None:
        for region in ("notification", "phone", "dialogue"):
            rc = self.cfg["regions"][region]
            if not rc.get("enabled", True):
                continue
            self._paint_region(p, region)

        # selection chrome
        if self.cfg["regions"][self.selected].get("enabled", True):
            a = self._area(self.selected)
            p.setPen(QPen(QColor(t["accent"]), 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(a, 6, 6)
            h = self._handle_rect(self.selected)
            p.setPen(QPen(Qt.white, 2))
            p.setBrush(QColor(t["accent"]))
            p.drawEllipse(h)

    def _paint_region(self, p: QPainter, region: str) -> None:
        d = self._display(region)
        box = self._box(region)
        bg = QColor(d.get("bgColor", "#000000"))
        bg.setAlphaF(max(0.0, min(1.0, float(d["bgOpacity"]))))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        r = 14 * self._scale()
        p.drawRoundedRect(box, r, r)
        font = self._font(region)
        if region == "phone":
            # auto-fit like the TV
            size = font.pixelSize()
            pad = 18 * self._scale()
            while size > 6:
                font.setPixelSize(size)
                br = QFontMetricsF(font).boundingRect(QRectF(0, 0, box.width() - 2 * pad, 10000),
                                                      Qt.TextWordWrap | Qt.AlignCenter, SAMPLES[region])
                if br.height() <= box.height() - 16 * self._scale():
                    break
                size -= 1
        p.setFont(font)
        opt = QTextOption(Qt.AlignCenter)
        opt.setWrapMode(QTextOption.WordWrap)
        opt.setTextDirection(Qt.RightToLeft)
        inner = box.adjusted(18 * self._scale(), 8 * self._scale(), -18 * self._scale(), -8 * self._scale())
        p.setPen(QColor(0, 0, 0, 160))
        p.drawText(inner.translated(0, 1.5), SAMPLES[region], opt)
        p.setPen(QColor(d["color"]))
        p.drawText(inner, SAMPLES[region], opt)

    def _handle_rect(self, region: str) -> QRectF:
        a = self._area(region)
        return QRectF(a.left() - HANDLE / 2, a.bottom() - HANDLE / 2, HANDLE, HANDLE)

    # --- interaction ---
    def _hit(self, pos: QPointF) -> tuple[str, str] | None:
        if self._handle_rect(self.selected).adjusted(-4, -4, 4, 4).contains(pos):
            return self.selected, "resize"
        order = [self.selected] + [r for r in ("dialogue", "phone", "notification") if r != self.selected]
        for region in order:
            if not self.cfg["regions"][region].get("enabled", True):
                continue
            if self._area(region).contains(pos) or self._box(region).contains(pos):
                return region, "move"
        return None

    def mousePressEvent(self, e) -> None:  # noqa: N802
        hit = self._hit(e.position())
        if not hit:
            return
        region, mode = hit
        if region != self.selected:
            self.selected = region
            self.regionSelected.emit(region)
        self._drag = (region, mode, e.position(), list(self._display(region)["rect"]))
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._drag:
            hit = self._hit(e.position())
            cursor = Qt.ArrowCursor
            if hit:
                cursor = Qt.SizeBDiagCursor if hit[1] == "resize" else Qt.OpenHandCursor
            self.setCursor(cursor)
            return
        region, mode, start, r0 = self._drag
        s = self._screen()
        dx = (e.position().x() - start.x()) / s.width()
        dy = (e.position().y() - start.y()) / s.height()
        x, y, w, h = r0
        if mode == "move":
            x = min(max(0.0, x + dx), 1 - w)
            y = min(max(0.0, y + dy), 1 - h)
        else:  # resize from bottom-left handle (RTL-friendly): right/top edges stay
            right = x + w
            x = min(max(0.0, x + dx), right - 0.06)
            w = right - x
            h = min(max(0.05, h + dy), 1 - y)
        rect = [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]
        self._display(region)["rect"] = rect
        self.rectChanged.emit(region, rect)
        self.update()

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self._drag = None

    def select(self, region: str) -> None:
        self.selected = region
        self.update()
