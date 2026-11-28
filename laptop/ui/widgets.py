"""Small Apple-style building blocks: cards, rows, switch, segmented control, swatches, status dot."""
from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from ui.theme import tokens


def title_block(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("Title")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("Subtitle")
        s.setWordWrap(True)
        lay.addWidget(s)
    return w


def section_header(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("SectionHeader")
    return lbl


class Card(QFrame):
    """Inset-grouped container. add_row() inserts hairline separators automatically."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self._rows = 0

    def add_row(self, w: QWidget) -> QWidget:
        if self._rows:
            sep = QFrame()
            sep.setObjectName("Separator")
            sep.setFixedHeight(1)
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(16, 0, 16, 0)
            hl.addWidget(sep)
            self.lay.addWidget(holder)
        self.lay.addWidget(w)
        self._rows += 1
        return w

    def add_widget(self, w: QWidget, margins=(16, 12, 16, 12)) -> QWidget:
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(*margins)
        hl.addWidget(w)
        return self.add_row(holder)


def row(label: str, control: QWidget | None = None, detail: str = "") -> QWidget:
    w = QWidget()
    w.setMinimumHeight(48)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(16, 8, 16, 8)
    lay.setSpacing(12)
    texts = QVBoxLayout()
    texts.setSpacing(0)
    lbl = QLabel(label)
    texts.addWidget(lbl)
    if detail:
        d = QLabel(detail)
        d.setObjectName("Secondary")
        d.setWordWrap(True)
        texts.addWidget(d)
    lay.addLayout(texts, 1)
    if control is not None:
        lay.addWidget(control, 0, Qt.AlignVCenter)
    return w


class Switch(QAbstractButton):
    """iOS/macOS style toggle."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(42, 26)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, 40, 24)
        off = QColor(t["sep"])
        on = QColor(t["accent"])
        c = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos),
        )
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r, 12, 12)
        pos = self._pos if self.layoutDirection() == Qt.LeftToRight else 1 - self._pos
        x = 3 + pos * 16
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QRectF(x, 4, 20, 20))
        p.setBrush(Qt.white)
        p.drawEllipse(QRectF(x, 3, 20, 20))


class Segmented(QWidget):
    changed = Signal(str)

    def __init__(self, items: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("Segmented")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self._keys: dict[QAbstractButton, str] = {}
        for i, (key, label) in enumerate(items):
            b = QPushButton(label)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b)
            self._keys[b] = key
            lay.addWidget(b)
            if i == 0:
                b.setChecked(True)
        self.group.buttonClicked.connect(lambda b: self.changed.emit(self._keys[b]))

    def current(self) -> str:
        b = self.group.checkedButton()
        return self._keys[b] if b else ""

    def set_current(self, key: str) -> None:
        for b, k in self._keys.items():
            if k == key:
                b.setChecked(True)


class Swatches(QWidget):
    """Row of round color buttons."""

    changed = Signal(str)

    def __init__(self, colors: list[str], parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._value = colors[0]
        self._buttons: list[_Swatch] = []
        for c in colors:
            b = _Swatch(c)
            b.clicked.connect(lambda _=False, c=c: self.set_value(c, emit=True))
            self._buttons.append(b)
            lay.addWidget(b)
        self.set_value(colors[0])

    def value(self) -> str:
        return self._value

    def set_value(self, c: str, emit: bool = False) -> None:
        self._value = c
        for b in self._buttons:
            b.selected = b.color.lower() == c.lower()
            b.update()
        if emit:
            self.changed.emit(c)


class _Swatch(QAbstractButton):
    def __init__(self, color: str):
        super().__init__()
        self.color = color
        self.selected = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color)

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.selected:
            p.setPen(QPen(QColor(t["accent"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(1, 1, 24, 24))
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.2))
        p.setBrush(QColor(self.color))
        p.drawEllipse(QRectF(5, 5, 16, 16))


class StatusDot(QWidget):
    def __init__(self, state: str = "off", parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self.state = state

    def set_state(self, state: str) -> None:
        self.state = state
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        color = {"ok": t["green"], "warn": t["orange"], "err": t["red"]}.get(self.state, t["tertiary"])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(0, 0, 10, 10))


class LabeledSlider(QWidget):
    """Slider + live value label. value() is in real units (scale applied)."""

    valueChanged = Signal(float)

    def __init__(self, lo: float, hi: float, value: float, scale: float = 1.0, fmt: str = "{:.0f}", parent=None):
        super().__init__(parent)
        self.scale = scale
        self.fmt = fmt
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(lo * scale), int(hi * scale))
        self.slider.setMinimumWidth(180)
        self.value_lbl = QLabel()
        self.value_lbl.setObjectName("Secondary")
        self.value_lbl.setMinimumWidth(44)
        self.value_lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.value_lbl)
        self.slider.valueChanged.connect(self._changed)
        self.set_value(value)

    def _changed(self, v: int) -> None:
        self.value_lbl.setText(self.fmt.format(v / self.scale))
        self.valueChanged.emit(v / self.scale)

    def value(self) -> float:
        return self.slider.value() / self.scale

    def set_value(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(v * self.scale)))
        self.slider.blockSignals(False)
        self.value_lbl.setText(self.fmt.format(v))


class StepItem(QAbstractButton):
    """Sidebar step: numbered circle (gradient when current, green check when done) + title + caption."""

    def __init__(self, num: str, title: str, caption: str, parent=None):
        super().__init__(parent)
        self.num, self.title, self.caption = num, title, caption
        self.done = False
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(58)
        self._hover = False

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, 58)

    def enterEvent(self, e) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, e) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.isChecked() or self._hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["card2"] if self.isChecked() else "#15152200"))
            if self._hover and not self.isChecked():
                p.setBrush(QColor(255, 255, 255, 12))
            p.drawRoundedRect(r, 12, 12)
        rtl = self.layoutDirection() == Qt.RightToLeft
        d = 30
        cx = r.right() - 14 - d if rtl else r.left() + 14
        circle = QRectF(cx, r.center().y() - d / 2, d, d)
        if self.isChecked():
            g = QLinearGradient(circle.topLeft(), circle.bottomRight())
            g.setColorAt(0, QColor(t["accent"]))
            g.setColorAt(1, QColor(t["accent2"]))
            p.setBrush(g)
            p.setPen(Qt.NoPen)
        elif self.done:
            p.setBrush(QColor(34, 211, 166, 40))
            p.setPen(QPen(QColor(t["green"]), 1.5))
        else:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(t["sep"]).lighter(140), 1.5))
        p.drawEllipse(circle)
        f = QFont("Segoe UI")
        f.setBold(True)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor("white") if self.isChecked() else QColor(t["green"]) if self.done else QColor(t["secondary"]))
        p.drawText(circle, Qt.AlignCenter, "✓" if (self.done and not self.isChecked()) else self.num)
        # texts
        tx = QRectF(r.left() + 12, r.top() + 9, r.width() - d - 40, 20) if rtl else \
            QRectF(circle.right() + 12, r.top() + 9, r.width() - d - 40, 20)
        f.setPixelSize(14)
        p.setFont(f)
        p.setPen(QColor(t["label"]) if (self.isChecked() or self.done) else QColor(t["secondary"]))
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignVCenter
        p.drawText(tx, align, self.title)
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(t["tertiary"]))
        p.drawText(tx.translated(0, 19), align, self.caption)
