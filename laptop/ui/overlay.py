"""Transparent window that sits exactly on top of the Remote Play stream.
mode "read":    shows the read boxes (where English is read) - drag/resize them on the real game.
mode "display": shows the Arabic boxes as the TV will draw them - drag/resize on the real game.
Only the boxes catch the mouse (window mask); everything else clicks through to Remote Play.
It is a separate window, so it never appears in what the reader captures."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget

from config import REGION_NAMES
from ui.preview import TvPreview
from ui.theme import tokens


class _ReadBoxes(TvPreview):
    """Edits regions[r]['rect'] (read area)."""

    def _display(self, region: str) -> dict:
        return self.cfg["regions"][region]

    def _box(self, region: str) -> QRectF:
        return self._area(region)

    def _paint_boxes(self, p: QPainter, t: dict) -> None:
        f = QFont("Segoe UI")
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        for region, name in REGION_NAMES.items():
            if not self.cfg["regions"][region].get("enabled", True):
                continue
            a = self._area(region)
            sel = region == self.selected
            col = QColor(t["accent"]) if sel else QColor(255, 255, 255, 200)
            p.setPen(QPen(col, 2.5 if sel else 1.5, Qt.SolidLine if sel else Qt.DashLine))
            fill = QColor(t["accent"])
            fill.setAlpha(35 if sel else 0)
            p.setBrush(fill)
            p.drawRoundedRect(a, 4, 4)
            label = QRectF(a.right() - 92, a.top() - 22, 92, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(label, 5, 5)
            p.setPen(Qt.white if sel else Qt.black)
            p.drawText(label, Qt.AlignCenter, "قراءة: " + name)
        if self.cfg["regions"][self.selected].get("enabled", True):
            h = self._handle_rect(self.selected)
            p.setPen(QPen(Qt.white, 2))
            p.setBrush(QColor(t["accent"]))
            p.drawEllipse(h)


class StreamOverlay(QWidget):
    rectChanged = Signal(str, list)
    regionSelected = Signal(str)

    def __init__(self, cfg: dict, owner: QWidget, target: QWidget):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.target = target  # the widget that holds the stream
        self.mode = "none"
        self.read = _ReadBoxes(cfg, self)
        self.disp = TvPreview(cfg, self)
        for c in (self.read, self.disp):
            c.transparent = True
            c.setMinimumSize(0, 0)
            c.setAttribute(Qt.WA_TranslucentBackground, True)
            c.rectChanged.connect(self._changed)
            c.regionSelected.connect(self.regionSelected.emit)
            c.hide()
        self._follow = QTimer(self, interval=250, timeout=self.sync)
        self._follow.start()

    # --- public ---
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.read.setVisible(mode == "read")
        self.disp.setVisible(mode == "display")
        self.sync()

    def select(self, region: str) -> None:
        self.read.select(region)
        self.disp.select(region)
        self._remask()

    def refresh(self) -> None:
        self.read.update()
        self.disp.update()
        self._remask()

    # --- internals ---
    def _changed(self, region: str, rect: list) -> None:
        self._remask()
        self.rectChanged.emit(region, rect)

    def _canvas(self):
        return self.read if self.mode == "read" else self.disp if self.mode == "display" else None

    def sync(self) -> None:
        """Follow the stream widget's on-screen position."""
        owner = self.parentWidget()
        show = (self.mode != "none" and self.target.isVisible() and owner is not None
                and owner.isVisible() and not owner.isMinimized())
        if not show:
            self.hide()
            return
        tl = self.target.mapToGlobal(QPoint(0, 0))
        geo = QRect(tl, self.target.size())
        if self.geometry() != geo:
            self.setGeometry(geo)
            for c in (self.read, self.disp):
                c.setGeometry(0, 0, geo.width(), geo.height())
            self._remask()
        if not self.isVisible():
            self.show()

    def _remask(self) -> None:
        c = self._canvas()
        if c is None:
            return
        region = QRegion()
        for r in REGION_NAMES:
            if not c.cfg["regions"][r].get("enabled", True):
                continue
            box = c._area(r).united(c._box(r)).adjusted(-14, -26, 14, 14).toAlignedRect()
            region = region.united(QRegion(box))
        if region.isEmpty():
            region = QRegion(0, 0, 1, 1)
        self.setMask(region)
        c.update()
