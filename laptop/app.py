"""GTA Arabic - laptop app. Apple-style shell: sidebar + pages (RTL)."""
from __future__ import annotations

import sys
import threading

import cv2
import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QStackedWidget, QTextEdit, QVBoxLayout, QWidget,
)

import config
from config import REGION_NAMES, update_message
from pipeline import OcrWorker
from remoteplay_host import RemotePlayHost
from tv_client import TvClient, discover
from ui.preview import SAMPLES, TvPreview
from ui.theme import stylesheet, tokens
from ui.widgets import (
    Card, LabeledSlider, Segmented, StatusDot, Swatches, Switch, row, section_header, title_block,
)

TEXT_COLORS = ["#FFFFFF", "#FFE066", "#7CFFB2", "#7FD8FF", "#FFB3C7"]
BG_COLORS = ["#000000", "#1C1C1E", "#0B1F3A", "#2B0B3A", "#3A2A0B"]


class Bridge(QObject):
    status = Signal(bool, str)
    discovered = Signal(list)
    ocr_status = Signal(str)
    ocr_text = Signal(str, str, object)
    translated = Signal(str, str, str)


def page(*widgets: QWidget, scroll: bool = True) -> QWidget:
    body = QWidget()
    body.setObjectName("Page")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(32, 28, 32, 28)
    lay.setSpacing(10)
    for w in widgets:
        if w is None:
            lay.addSpacing(10)
        else:
            lay.addWidget(w)
    lay.addStretch(1)
    if not scroll:
        return body
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(body)
    return sa


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Window")
        self.cfg = config.load()
        self.bridge = Bridge()
        self.client = TvClient(on_status=lambda ok, t: self.bridge.status.emit(ok, t))
        self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=lambda: config.save(self.cfg))
        self._live_timer = QTimer(self, singleShot=True, interval=120, timeout=self._push_live_preview)

        self.setWindowTitle("ترجمة GTA")
        self.resize(1280, 840)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- sidebar ----
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 20, 12, 16)
        sl.setSpacing(2)
        name = QLabel("ترجمة GTA")
        name.setObjectName("AppName")
        tag = QLabel("ترجمة عربية مباشرة على التلفزيون")
        tag.setObjectName("AppTag")
        sl.addWidget(name)
        sl.addWidget(tag)
        sl.addSpacing(18)
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        pages = [
            ("⌂   الرئيسية", self._home_page()),
            ("▶   Remote Play", self._remoteplay_page()),
            ("⌕   قراءة النص", self._read_page()),
            ("Aa   مظهر الترجمة", self._appearance_page()),
            ("▭   التلفزيون", self._tv_page()),
        ]
        for i, (label, pg) in enumerate(pages):
            b = QPushButton(label)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            self.nav.addButton(b)
            sl.addWidget(b)
            self.stack.addWidget(pg)
            if i == 0:
                b.setChecked(True)
        self.stack.currentChanged.connect(lambda i: self.rp_host.dock(i == 1))
        self.stack.currentChanged.connect(lambda i: self.nav.buttons()[i].setChecked(True))
        sl.addStretch(1)
        root.addWidget(side)
        root.addWidget(self.stack, 1)

        # ---- wiring ----
        self.bridge.status.connect(self._on_tv_status)
        self.bridge.discovered.connect(self._on_discovered)
        self.bridge.ocr_status.connect(self._on_ocr_status)
        self.bridge.ocr_text.connect(self._on_ocr_text)
        self.worker = OcrWorker(
            self.cfg,
            on_status=self.bridge.ocr_status.emit,
            on_text=lambda r, t, c: self.bridge.ocr_text.emit(r, t, c),
            hwnd_provider=self.rp_host.capture_hwnd,
            send=self.client.send,
            on_translation=lambda r, en, ar: self.bridge.translated.emit(r, en, ar),
        )
        self.bridge.translated.connect(self._on_translated)
        self._load_region_controls("dialogue")
        if self.cfg["tv_ip"]:
            self._connect()

    # ================= pages =================
    def _home_page(self) -> QWidget:
        # status cards
        cards = QWidget()
        cl = QHBoxLayout(cards)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(12)
        self.home_tv_dot, self.home_tv_text = StatusDot(), QLabel("غير متصل")
        self.home_ocr_dot, self.home_ocr_text = StatusDot(), QLabel("متوقفة")
        for title, dot, txt in (("التلفزيون", self.home_tv_dot, self.home_tv_text),
                                ("قراءة الشاشة", self.home_ocr_dot, self.home_ocr_text)):
            c = Card()
            inner = QWidget()
            il = QVBoxLayout(inner)
            il.setContentsMargins(18, 16, 18, 16)
            il.setSpacing(6)
            head = QLabel(title)
            head.setObjectName("Secondary")
            il.addWidget(head)
            line = QHBoxLayout()
            line.addWidget(dot)
            txt.setObjectName("BigValue")
            txt.setWordWrap(True)
            line.addWidget(txt, 1)
            il.addLayout(line)
            c.lay.addWidget(inner)
            cl.addWidget(c, 1)

        self.start_btn = QPushButton("ابدأ الترجمة")
        self.start_btn.setObjectName("Primary")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._toggle_ocr)
        start_row = QWidget()
        srl = QHBoxLayout(start_row)
        srl.setContentsMargins(0, 6, 0, 6)
        srl.addWidget(self.start_btn)
        hint = QLabel("شغّل Remote Play أول، وبعدها اضغط ابدأ.")
        hint.setObjectName("Secondary")
        srl.addWidget(hint)
        srl.addStretch(1)

        live = Card()
        self.crop_lbl = QLabel("ما فيه نص للحين")
        self.crop_lbl.setObjectName("Secondary")
        self.crop_lbl.setAlignment(Qt.AlignCenter)
        self.crop_lbl.setMinimumHeight(80)
        live.add_widget(self.crop_lbl)
        self.ocr_out = QTextEdit()
        self.ocr_out.setReadOnly(True)
        self.ocr_out.setLayoutDirection(Qt.LeftToRight)
        self.ocr_out.setObjectName("Mono")
        self.ocr_out.setMinimumHeight(160)
        self.ocr_out.setPlaceholderText("النصوص الإنجليزية اللي ينقراها البرنامج بتطلع هنا…")
        live.add_widget(self.ocr_out)

        return page(
            title_block("الرئيسية", "حالة النظام وآخر نص انقرى من الشاشة."),
            cards, start_row,
            section_header("آخر قراءة — منطقة الحوار"), live,
        )

    def _remoteplay_page(self) -> QWidget:
        self.rp_host = RemotePlayHost(self.cfg)
        body = QWidget()
        body.setObjectName("Page")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(32, 28, 32, 20)
        lay.addWidget(title_block("Remote Play", "شاشة البلايستيشن داخل البرنامج — منها ينقرى النص."))
        lay.addWidget(self.rp_host, 1)
        return body

    def _read_page(self) -> QWidget:
        from ui.read_page import ReadPage
        self.read_page = ReadPage(self.cfg, self.rp_host.capture_hwnd)
        self.read_page.changed.connect(lambda: (self._save_timer.start(), self.preview.update() if hasattr(self, "preview") else None))
        return self.read_page

    def _appearance_page(self) -> QWidget:
        self.seg = Segmented([(k, v) for k, v in REGION_NAMES.items()])
        self.seg.changed.connect(self._on_region_selected)
        self.preview = TvPreview(self.cfg)
        self.preview.rectChanged.connect(self._on_preview_rect)
        self.preview.regionSelected.connect(self._on_preview_selected)
        prev_card = Card()
        prev_card.add_widget(self.preview, margins=(12, 12, 12, 12))
        hint = QLabel("اسحب المربع لتغيير مكانه، واسحب النقطة الزرقاء لتغيير حجمه.")
        hint.setObjectName("Secondary")

        # controls
        self.c_enabled = Switch()
        self.c_enabled.toggled.connect(lambda v: self._set_region("enabled", v))
        self.c_font = LabeledSlider(14, 72, 32)
        self.c_font.valueChanged.connect(lambda v: self._set_display("fontSize", int(v)))
        self.c_color = Swatches(TEXT_COLORS)
        self.c_color.changed.connect(lambda c: self._set_display("color", c))
        self.c_bg = Swatches(BG_COLORS)
        self.c_bg.changed.connect(lambda c: self._set_display("bgColor", c))
        self.c_opacity = LabeledSlider(0, 100, 60, fmt="{:.0f}٪")
        self.c_opacity.valueChanged.connect(lambda v: self._set_display("bgOpacity", round(v / 100, 2)))
        self.c_x = LabeledSlider(0, 100, 0, fmt="{:.0f}٪")
        self.c_y = LabeledSlider(0, 100, 0, fmt="{:.0f}٪")
        self.c_w = LabeledSlider(6, 100, 50, fmt="{:.0f}٪")
        self.c_h = LabeledSlider(5, 100, 20, fmt="{:.0f}٪")
        for i, s in enumerate((self.c_x, self.c_y, self.c_w, self.c_h)):
            s.valueChanged.connect(lambda v, i=i: self._set_rect_part(i, v / 100))

        text_card = Card()
        text_card.add_row(row("إظهار هذي المنطقة", self.c_enabled))
        text_card.add_row(row("حجم الخط", self.c_font))
        text_card.add_row(row("لون النص", self.c_color))

        bg_card = Card()
        bg_card.add_row(row("لون الخلفية", self.c_bg))
        bg_card.add_row(row("شفافية الخلفية", self.c_opacity, "٠٪ = بدون خلفية، ١٠٠٪ = خلفية كاملة"))

        pos_card = Card()
        pos_card.add_row(row("المكان — أفقي", self.c_x))
        pos_card.add_row(row("المكان — رأسي", self.c_y))
        pos_card.add_row(row("العرض", self.c_w))
        pos_card.add_row(row("الارتفاع", self.c_h))

        self.c_live = Switch(self.cfg.get("live_tv_preview", False))
        self.c_live.toggled.connect(self._on_live_toggled)
        reset_btn = QPushButton("استرجاع الافتراضي")
        reset_btn.setObjectName("Destructive")
        reset_btn.clicked.connect(self._reset_region)
        live_card = Card()
        live_card.add_row(row("معاينة مباشرة على التلفزيون", self.c_live, "أي تعديل يطلع على التلفزيون فوراً"))
        live_card.add_row(row("إعدادات هذي المنطقة", reset_btn))

        seg_row = QWidget()
        sr = QHBoxLayout(seg_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.addWidget(self.seg)
        sr.addStretch(1)

        return page(
            title_block("مظهر الترجمة", "تحكّم بمكان الترجمة وحجمها وخلفيتها على التلفزيون."),
            seg_row, prev_card, hint, None,
            section_header("النص"), text_card,
            section_header("الخلفية"), bg_card,
            section_header("المكان والحجم"), pos_card,
            section_header("التلفزيون"), live_card,
        )

    def _tv_page(self) -> QWidget:
        self.ip_edit = QLineEdit(self.cfg["tv_ip"])
        self.ip_edit.setPlaceholderText("192.168.1.50")
        self.ip_edit.setLayoutDirection(Qt.LeftToRight)
        self.ip_edit.setFixedWidth(200)
        self.discover_btn = QPushButton("بحث تلقائي")
        self.discover_btn.clicked.connect(self._discover)
        connect_btn = QPushButton("اتصال")
        connect_btn.setObjectName("Primary")
        connect_btn.clicked.connect(self._connect)
        ip_ctrl = QWidget()
        il = QHBoxLayout(ip_ctrl)
        il.setContentsMargins(0, 0, 0, 0)
        il.addWidget(self.ip_edit)
        il.addWidget(self.discover_btn)
        il.addWidget(connect_btn)
        self.tv_dot = StatusDot()
        self.tv_status = QLabel("غير متصل")
        st = QWidget()
        stl = QHBoxLayout(st)
        stl.setContentsMargins(0, 0, 0, 0)
        stl.addWidget(self.tv_dot)
        stl.addWidget(self.tv_status)
        conn = Card()
        conn.add_row(row("عنوان التلفزيون", ip_ctrl, "يطلع في تطبيق التلفزيون، أو اضغط بحث تلقائي"))
        conn.add_row(row("الحالة", st))

        self.test_region = Segmented([(k, v) for k, v in REGION_NAMES.items()])
        self.text_edit = QTextEdit("مرحبا! هذا اختبار للترجمة العربية فوق شاشة البلايستيشن.")
        self.text_edit.setFixedHeight(80)
        send = QPushButton("إرسال")
        send.setObjectName("Primary")
        send.clicked.connect(self._send_test)
        all_btn = QPushButton("تجربة الثلاث مناطق")
        all_btn.clicked.connect(self._send_all)
        clear = QPushButton("مسح الشاشة")
        clear.clicked.connect(self._clear)
        btns = QWidget()
        bl = QHBoxLayout(btns)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(send)
        bl.addWidget(all_btn)
        bl.addStretch(1)
        bl.addWidget(clear)
        test = Card()
        test.add_row(row("المنطقة", self.test_region))
        test.add_widget(self.text_edit)
        test.add_widget(btns)

        return page(
            title_block("التلفزيون", "الاتصال بتطبيق التلفزيون وإرسال نص تجريبي."),
            section_header("الاتصال"), conn,
            section_header("نص تجريبي"), test,
        )

    # ================= appearance logic =================
    def _region(self) -> str:
        return self.seg.current()

    def _load_region_controls(self, region: str) -> None:
        rc = self.cfg["regions"][region]
        d = rc["display"]
        self.c_enabled.blockSignals(True)
        self.c_enabled.setChecked(rc.get("enabled", True))
        self.c_enabled._set(1.0 if rc.get("enabled", True) else 0.0)
        self.c_enabled.blockSignals(False)
        self.c_font.set_value(d["fontSize"])
        self.c_color.set_value(d["color"])
        self.c_bg.set_value(d.get("bgColor", "#000000"))
        self.c_opacity.set_value(d["bgOpacity"] * 100)
        self._sync_rect_sliders(d["rect"])

    def _sync_rect_sliders(self, rect: list) -> None:
        for s, v in zip((self.c_x, self.c_y, self.c_w, self.c_h), rect):
            s.set_value(v * 100)

    def _on_region_selected(self, region: str) -> None:
        self.preview.select(region)
        self._load_region_controls(region)
        self._changed()

    def _on_preview_selected(self, region: str) -> None:
        self.seg.set_current(region)
        self._load_region_controls(region)

    def _on_preview_rect(self, region: str, rect: list) -> None:
        self._sync_rect_sliders(rect)
        self._changed()

    def _set_region(self, key: str, value) -> None:
        self.cfg["regions"][self._region()][key] = value
        if key == "enabled" and not value:
            self.client.send({"type": "clear", "region": self._region()})
        self._changed()

    def _set_display(self, key: str, value) -> None:
        self.cfg["regions"][self._region()]["display"][key] = value
        self._changed()

    def _set_rect_part(self, i: int, v: float) -> None:
        r = list(self.cfg["regions"][self._region()]["display"]["rect"])
        r[i] = round(v, 4)
        r[0] = min(r[0], 1 - r[2])
        r[1] = min(r[1], 1 - r[3])
        self.cfg["regions"][self._region()]["display"]["rect"] = r
        self._changed()

    def _reset_region(self) -> None:
        region = self._region()
        self.cfg["regions"][region]["display"] = config.default_display(region)
        self.cfg["regions"][region]["enabled"] = True
        self._load_region_controls(region)
        self._changed()

    def _changed(self) -> None:
        self.preview.update()
        self._save_timer.start()
        if self.c_live.isChecked():
            self._live_timer.start()

    def _on_live_toggled(self, on: bool) -> None:
        self.cfg["live_tv_preview"] = on
        self._save_timer.start()
        if on:
            self._live_timer.start()
        else:
            self._clear()

    def _push_live_preview(self) -> None:
        for region in REGION_NAMES:
            if self.cfg["regions"][region].get("enabled", True):
                self.client.send(update_message(self.cfg, region, SAMPLES[region]))
            else:
                self.client.send({"type": "clear", "region": region})

    # ================= TV =================
    def _connect(self) -> None:
        ip = self.ip_edit.text().strip()
        self.cfg["tv_ip"] = ip
        config.save(self.cfg)
        self.client.set_target(ip, int(self.cfg["tv_port"]))

    def _discover(self) -> None:
        self.discover_btn.setEnabled(False)
        self.tv_status.setText("أدوّر على التلفزيون…")
        threading.Thread(target=lambda: self.bridge.discovered.emit(discover()), daemon=True).start()

    def _on_discovered(self, tvs: list) -> None:
        self.discover_btn.setEnabled(True)
        if not tvs:
            self.tv_status.setText("ما لقيته — تأكد إن التطبيق مفتوح وعلى نفس الشبكة")
            self.tv_dot.set_state("err")
            return
        tv = tvs[0]
        self.ip_edit.setText(tv["ip"])
        self.cfg["tv_port"] = tv["port"]
        self._connect()

    def _on_tv_status(self, ok: bool, text: str) -> None:
        state = "ok" if ok else ("warn" if "جاري" in text else "err")
        for dot in (self.tv_dot, self.home_tv_dot):
            dot.set_state(state)
        self.tv_status.setText(text)
        self.home_tv_text.setText("متصل" if ok else ("جاري الاتصال…" if state == "warn" else "غير متصل"))

    def _send_test(self) -> None:
        region = self.test_region.current()
        self.client.send(update_message(self.cfg, region, self.text_edit.toPlainText().strip()))

    def _send_all(self) -> None:
        for region in REGION_NAMES:
            self.client.send(update_message(self.cfg, region, SAMPLES[region]))

    def _clear(self) -> None:
        for region in REGION_NAMES:
            self.client.send({"type": "clear", "region": region})

    # ================= OCR =================
    def _toggle_ocr(self) -> None:
        if self.worker.running:
            self.worker.stop()
            self.start_btn.setText("ابدأ الترجمة")
        else:
            self.worker.start()
            self.start_btn.setText("إيقاف")
            # Reading needs the Remote Play picture on screen: show that page.
            self.stack.setCurrentIndex(1)
            self.nav.buttons()[1].setChecked(True)

    def _on_ocr_status(self, s: str) -> None:
        state = "ok" if s.startswith("🟢") else "warn" if s.startswith("🟡") else "err" if s.startswith("🔴") else "off"
        self.home_ocr_dot.set_state(state)
        self.home_ocr_text.setText(s[1:].strip() if state != "off" else "متوقفة")

    def _on_ocr_text(self, region: str, text: str, crop: np.ndarray) -> None:
        rgb = np.ascontiguousarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        h, w = rgb.shape[:2]
        img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.crop_lbl.setPixmap(
            QPixmap.fromImage(img).scaled(max(200, self.crop_lbl.width()), 100, Qt.KeepAspectRatio,
                                          Qt.SmoothTransformation)
        )
        if text:
            self.rp_host.ocr_line.setText("📝 " + text)

    def _on_translated(self, region: str, en: str, ar: str) -> None:
        self.ocr_out.append(f"{en}\n→ {ar}\n")
        self.rp_host.ocr_line.setText(f"📝 {en}   →   {ar}")

    def changeEvent(self, e) -> None:  # noqa: N802
        # A minimized window is not drawn, so nothing could be read. While translating,
        # send the window behind the others instead of minimizing it.
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.WindowStateChange and self.isMinimized() and self.worker.running:
            QTimer.singleShot(0, self._send_to_back)
        super().changeEvent(e)

    def _send_to_back(self) -> None:
        import ctypes
        self.showNormal()
        ctypes.windll.user32.SetWindowPos(int(self.winId()), 1, 0, 0, 0, 0, 0x13)  # HWND_BOTTOM, no move/size/activate

    def closeEvent(self, e) -> None:  # noqa: N802
        config.save(self.cfg)
        self.worker.stop()
        self.client.close()
        self.rp_host.shutdown()
        super().closeEvent(e)


def main() -> None:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setLayoutDirection(Qt.RightToLeft)
    app.setStyleSheet(stylesheet(tokens()))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
