"""GTA Arabic - laptop app.
Layout (RTL): sidebar | Remote Play stream (always visible - the reader reads it directly) | inspector panel."""
from __future__ import annotations

import ctypes
import sys
import threading

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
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
from ui.overlay import StreamOverlay
from ui.preview import SAMPLES
from ui.theme import stylesheet, tokens
from ui.widgets import (
    Card, LabeledSlider, Segmented, StatusDot, Swatches, Switch, row, section_header, title_block,
)

TEXT_COLORS = ["#FFFFFF", "#FFE066", "#7CFFB2", "#7FD8FF", "#FFB3C7"]
BG_COLORS = ["#000000", "#1C1C1E", "#0B1F3A", "#2B0B3A", "#3A2A0B"]
SECTIONS = [("●   الحالة", "status"), ("⌕   قراءة النص", "read"), ("Aa   مظهر الترجمة", "look"), ("▭   التلفزيون", "tv")]


def to_pixmap(img: np.ndarray) -> QPixmap:
    img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB if img.ndim == 2 else cv2.COLOR_BGR2RGB)
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    return QPixmap.fromImage(QImage(img.data, w, h, 3 * w, QImage.Format_RGB888).copy())


class Bridge(QObject):
    tv_status = Signal(bool, str)
    discovered = Signal(list)
    ocr_status = Signal(str)
    ocr_text = Signal(str, str, object, object)
    translated = Signal(str, str, str)
    tr_test = Signal(str)


def inspector_page(*widgets) -> QWidget:
    body = QWidget()
    body.setObjectName("Page")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(20, 24, 20, 24)
    lay.setSpacing(8)
    for w in widgets:
        if w is None:
            lay.addSpacing(8)
        else:
            lay.addWidget(w)
    lay.addStretch(1)
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setWidget(body)
    return sa


def hbox(*widgets, stretch_end: bool = True) -> QWidget:
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        l.addWidget(x)
    if stretch_end:
        l.addStretch(1)
    return w


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Window")
        self.cfg = config.load()
        self.bridge = Bridge()
        self.client = TvClient(on_status=lambda ok, t: self.bridge.tv_status.emit(ok, t))
        self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=lambda: config.save(self.cfg))
        self._live_timer = QTimer(self, singleShot=True, interval=120, timeout=self._push_live_preview)
        self.region = "dialogue"

        self.setWindowTitle("ترجمة GTA")
        self.resize(1500, 860)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- sidebar ----
        side = QWidget()
        self.side = side
        side.setObjectName("Sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(200)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 20, 12, 16)
        sl.setSpacing(2)
        name = QLabel("ترجمة GTA")
        name.setObjectName("AppName")
        tag = QLabel("ترجمة عربية مباشرة على التلفزيون")
        tag.setObjectName("AppTag")
        tag.setWordWrap(True)
        sl.addWidget(name)
        sl.addWidget(tag)
        sl.addSpacing(18)
        self.nav = QButtonGroup(self)
        for i, (label, _key) in enumerate(SECTIONS):
            b = QPushButton(label)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self._show_section(i))
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addStretch(1)
        root.addWidget(side)

        # ---- stream column (always visible) ----
        stream_col = QWidget()
        stream_col.setObjectName("Page")
        sc = QVBoxLayout(stream_col)
        sc.setContentsMargins(20, 20, 20, 16)
        sc.setSpacing(10)
        self.rp_host = RemotePlayHost(self.cfg)
        self.start_btn = QPushButton("ابدأ الترجمة")
        self.start_btn.setObjectName("Primary")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.clicked.connect(self._toggle_ocr)
        self.focus_btn = QPushButton("⛶ تكبير اللعبة")
        self.focus_btn.setCheckable(True)
        self.focus_btn.setToolTip("يخفي اللوحات ويكبّر صورة اللعبة — القراءة تصير أدق")
        self.focus_btn.toggled.connect(self._toggle_focus)
        self.rp_host.layout().itemAt(0).layout().addWidget(self.focus_btn)
        self.rp_host.layout().itemAt(0).layout().addWidget(self.start_btn)
        sc.addWidget(self.rp_host, 1)
        self.live_line = QLabel("")
        self.live_line.setObjectName("BigValue")
        self.live_line.setWordWrap(True)
        sc.addWidget(self.live_line)
        root.addWidget(stream_col, 1)

        # ---- inspector ----
        self.inspector = QStackedWidget()
        self.inspector.setFixedWidth(420)
        self.inspector.setObjectName("Sidebar")
        self.inspector.addWidget(self._status_section())
        self.inspector.addWidget(self._read_section())
        self.inspector.addWidget(self._look_section())
        self.inspector.addWidget(self._tv_section())
        root.addWidget(self.inspector)

        # ---- overlay on top of the stream ----
        self.overlay = StreamOverlay(self.cfg, self, self.rp_host.native)
        self.overlay.rectChanged.connect(self._on_overlay_rect)
        self.overlay.regionSelected.connect(self._select_region)

        # ---- wiring ----
        self.bridge.tv_status.connect(self._on_tv_status)
        self.bridge.discovered.connect(self._on_discovered)
        self.bridge.ocr_status.connect(self._on_ocr_status)
        self.bridge.ocr_text.connect(self._on_ocr_text)
        self.bridge.translated.connect(self._on_translated)
        self.worker = OcrWorker(
            self.cfg,
            on_status=self.bridge.ocr_status.emit,
            on_text=lambda r, t, c, p: self.bridge.ocr_text.emit(r, t, c, p),
            hwnd_provider=self.rp_host.capture_hwnd,
            send=self.client.send,
            on_translation=lambda r, en, ar: self.bridge.translated.emit(r, en, ar),
        )
        self._show_section(0)
        self._load_region_controls()
        if self.cfg["tv_ip"]:
            self._connect()
        QTimer.singleShot(600, self.rp_host.launch)  # embed Remote Play automatically

    # ================= sections =================
    def _status_section(self) -> QWidget:
        self.st_tv_dot, self.st_tv = StatusDot(), QLabel("غير متصل")
        self.st_ocr_dot, self.st_ocr = StatusDot(), QLabel("متوقفة")
        status = Card()
        for label, dot, txt in (("التلفزيون", self.st_tv_dot, self.st_tv), ("القراءة", self.st_ocr_dot, self.st_ocr)):
            txt.setWordWrap(True)
            status.add_row(row(label, hbox(dot, txt, stretch_end=False)))
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(360)
        self.log.setPlaceholderText("الترجمات بتطلع هنا أول بأول…")
        log_card = Card()
        log_card.add_widget(self.log, margins=(10, 10, 10, 10))
        tcfg = self.cfg["translator"]
        self.tr_backend = Segmented([("gemini", "Gemini (ذكي)"), ("google", "Google (حرفي)")])
        self.tr_backend.set_current(tcfg.get("backend", "google"))
        self.tr_backend.changed.connect(self._set_backend)
        self.tr_key = QLineEdit(tcfg.get("gemini_key", ""))
        self.tr_key.setEchoMode(QLineEdit.Password)
        self.tr_key.setLayoutDirection(Qt.LeftToRight)
        self.tr_key.setPlaceholderText("الصق مفتاح Gemini هنا")
        self.tr_key.editingFinished.connect(self._set_gemini_key)
        get_key = QLabel('<a href="https://aistudio.google.com/apikey">خذ مفتاح مجاني من Google AI Studio</a>')
        get_key.setOpenExternalLinks(True)
        get_key.setObjectName("Secondary")
        test_btn = QPushButton("جرّب المترجم")
        test_btn.clicked.connect(self._test_translator)
        self.tr_result = QLabel("")
        self.tr_result.setWordWrap(True)
        tr_card = Card()
        tr_card.add_row(row("المترجم", self.tr_backend))
        tr_card.add_widget(self.tr_key)
        tr_card.add_widget(get_key, margins=(16, 0, 16, 8))
        tr_card.add_widget(hbox(test_btn, self.tr_result))
        self.bridge.tr_test.connect(self.tr_result.setText)
        return inspector_page(
            title_block("الحالة", "شغّل اللعبة واضغط «ابدأ الترجمة»."),
            status, None, section_header("المترجم"), tr_card,
            None, section_header("آخر الترجمات"), log_card,
        )

    def _set_backend(self, b: str) -> None:
        self.cfg["translator"]["backend"] = b
        if b == "gemini":
            self._set_gemini_key()
        self._save_timer.start()

    def _set_gemini_key(self) -> None:
        key = self.tr_key.text().strip()
        if key != self.cfg["translator"].get("gemini_key"):
            self.cfg["translator"]["gemini_key"] = key
            self.cfg["translator"]["gemini_model"] = ""  # pick again for the new key
        self._save_timer.start()

    def _test_translator(self) -> None:
        self._set_gemini_key()
        self.tr_result.setText("جاري الترجمة…")
        sample = "Can't get enough, can you? Come on, homie, let's roll!"

        def work():
            from translator import make_backend
            try:
                b = make_backend(self.cfg)
                if b.name == "gemini" and not self.cfg["translator"].get("gemini_model"):
                    self.cfg["translator"]["gemini_model"] = b.model
                ar = b.translate(sample, [])
                self.bridge.tr_test.emit(f"✅ ({b.name}) {ar}")
            except Exception as e:  # noqa: BLE001
                self.bridge.tr_test.emit(f"❌ ما زبط: {e}")
        threading.Thread(target=work, daemon=True).start()

    def _region_segment(self) -> Segmented:
        seg = Segmented([(k, v) for k, v in REGION_NAMES.items()])
        seg.changed.connect(self._select_region)
        self._segments.append(seg)
        return seg

    def _read_section(self) -> QWidget:
        self._segments: list[Segmented] = []
        self.r_enabled = Switch()
        self.r_enabled.toggled.connect(lambda v: self._set_region_key("enabled", v))
        self.crop_lbl = QLabel("—")
        self.proc_lbl = QLabel("—")
        for l in (self.crop_lbl, self.proc_lbl):
            l.setAlignment(Qt.AlignCenter)
            l.setMinimumHeight(56)
        self.read_text = QLabel("اضغط «ابدأ الترجمة» عشان يبدأ القارئ")
        self.read_text.setWordWrap(True)
        self.read_text.setLayoutDirection(Qt.LeftToRight)
        self.read_text.setObjectName("BigValue")
        seen = Card()
        seen.add_widget(self._captioned("المنطقة من اللعبة", self.crop_lbl))
        seen.add_widget(self._captioned("بعد التنظيف (أسود = نص)", self.proc_lbl))
        seen.add_widget(self._captioned("النص المقروء", self.read_text))

        self.mode = Segmented([("auto", "تلقائي"), ("bright", "نص أبيض"), ("box", "على خلفية")])
        self.mode.set_current(self.cfg["ocr"]["mode"])
        self.mode.changed.connect(lambda m: self._set_ocr("mode", m))
        self.bright = LabeledSlider(120, 245, self.cfg["ocr"]["bright_min"])
        self.bright.slider.setMinimumWidth(120)
        self.bright.valueChanged.connect(lambda v: self._set_ocr("bright_min", int(v)))
        self.fps = LabeledSlider(1, 8, self.cfg.get("fps", 5), fmt="{:.0f}/ث")
        self.fps.slider.setMinimumWidth(120)
        self.fps.valueChanged.connect(lambda v: self._set_cfg("fps", int(v)))
        copy_btn = QPushButton("نفس المكان على التلفزيون")
        copy_btn.clicked.connect(self._copy_read_to_display)
        settings = Card()
        settings.add_row(row("قراءة هذي المنطقة", self.r_enabled))
        settings.add_row(row("طريقة القراءة", self.mode))
        settings.add_row(row("حساسية النص الأبيض", self.bright, "ارفعها إذا يقرأ من الخلفية، نزّلها إذا ما يلقط النص"))
        settings.add_row(row("سرعة القراءة", self.fps))
        settings.add_row(row("مكان العربي", copy_btn))
        return inspector_page(
            title_block("قراءة النص", "المربع الأزرق فوق اللعبة هو مكان القراءة — اسحبه فوق الترجمة الإنجليزية."),
            self._region_segment(), None,
            section_header("اللي يشوفه القارئ"), seen, None,
            section_header("الإعدادات"), settings,
        )

    def _look_section(self) -> QWidget:
        self.c_enabled = Switch()
        self.c_enabled.toggled.connect(lambda v: self._set_region_key("enabled", v))
        self.c_font = LabeledSlider(14, 72, 32)
        self.c_font.slider.setMinimumWidth(120)
        self.c_font.valueChanged.connect(lambda v: self._set_display("fontSize", int(v)))
        self.c_color = Swatches(TEXT_COLORS)
        self.c_color.changed.connect(lambda c: self._set_display("color", c))
        self.c_bg = Swatches(BG_COLORS)
        self.c_bg.changed.connect(lambda c: self._set_display("bgColor", c))
        self.c_opacity = LabeledSlider(0, 100, 60, fmt="{:.0f}٪")
        self.c_opacity.slider.setMinimumWidth(120)
        self.c_opacity.valueChanged.connect(lambda v: self._set_display("bgOpacity", round(v / 100, 2)))
        text_card = Card()
        text_card.add_row(row("إظهار", self.c_enabled))
        text_card.add_row(row("حجم الخط", self.c_font))
        text_card.add_row(row("لون النص", self.c_color))
        bg_card = Card()
        bg_card.add_row(row("لون الخلفية", self.c_bg))
        bg_card.add_row(row("شفافية الخلفية", self.c_opacity, "٠٪ = بدون خلفية"))
        self.c_live = Switch(self.cfg.get("live_tv_preview", False))
        self.c_live.toggled.connect(self._on_live_toggled)
        reset_btn = QPushButton("استرجاع الافتراضي")
        reset_btn.setObjectName("Destructive")
        reset_btn.clicked.connect(self._reset_region)
        tv_card = Card()
        tv_card.add_row(row("معاينة على التلفزيون", self.c_live, "أي تعديل يطلع على التلفزيون فوراً"))
        tv_card.add_row(row("هذي المنطقة", reset_btn))
        return inspector_page(
            title_block("مظهر الترجمة", "العربي ينرسم فوق اللعبة مثل التلفزيون — اسحبه لمكانه، والنقطة الزرقاء للحجم."),
            self._region_segment(), None,
            section_header("النص"), text_card,
            section_header("الخلفية"), bg_card,
            section_header("التلفزيون"), tv_card,
        )

    def _tv_section(self) -> QWidget:
        self.ip_edit = QLineEdit(self.cfg["tv_ip"])
        self.ip_edit.setPlaceholderText("192.168.1.50")
        self.ip_edit.setLayoutDirection(Qt.LeftToRight)
        self.discover_btn = QPushButton("بحث تلقائي")
        self.discover_btn.clicked.connect(self._discover)
        connect_btn = QPushButton("اتصال")
        connect_btn.setObjectName("Primary")
        connect_btn.clicked.connect(self._connect)
        self.tv_dot = StatusDot()
        self.tv_status = QLabel("غير متصل")
        self.tv_status.setWordWrap(True)
        conn = Card()
        conn.add_widget(self.ip_edit)
        conn.add_widget(hbox(self.discover_btn, connect_btn))
        conn.add_row(row("الحالة", hbox(self.tv_dot, self.tv_status, stretch_end=False)))
        self.text_edit = QTextEdit("مرحبا! هذا اختبار للترجمة العربية فوق شاشة البلايستيشن.")
        self.text_edit.setFixedHeight(80)
        send = QPushButton("إرسال للحوار")
        send.setObjectName("Primary")
        send.clicked.connect(lambda: self.client.send(update_message(self.cfg, "dialogue", self.text_edit.toPlainText().strip())))
        all_btn = QPushButton("تجربة الثلاث")
        all_btn.clicked.connect(self._send_all)
        clear = QPushButton("مسح")
        clear.clicked.connect(self._clear_tv)
        test = Card()
        test.add_widget(self.text_edit)
        test.add_widget(hbox(send, all_btn, clear))
        return inspector_page(
            title_block("التلفزيون", "عنوان التلفزيون يطلع في تطبيق التلفزيون."),
            section_header("الاتصال"), conn, None,
            section_header("نص تجريبي"), test,
        )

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

    def _show_section(self, i: int) -> None:
        self.inspector.setCurrentIndex(i)
        self.nav.button(i).setChecked(True)
        self.overlay.set_mode({1: "read", 2: "display"}.get(i, "none"))

    # ================= region editing =================
    def _select_region(self, region: str) -> None:
        self.region = region
        for s in self._segments:
            s.set_current(region)
        self.overlay.select(region)
        self._load_region_controls()

    def _load_region_controls(self) -> None:
        rc = self.cfg["regions"][self.region]
        d = rc["display"]
        on = rc.get("enabled", True)
        for sw in (self.r_enabled, self.c_enabled):
            sw.blockSignals(True)
            sw.setChecked(on)
            sw._set(1.0 if on else 0.0)
            sw.blockSignals(False)
        self.c_font.set_value(d["fontSize"])
        self.c_color.set_value(d["color"])
        self.c_bg.set_value(d.get("bgColor", "#000000"))
        self.c_opacity.set_value(d["bgOpacity"] * 100)

    def _on_overlay_rect(self, region: str, rect: list) -> None:
        self._changed()

    def _set_region_key(self, key: str, value) -> None:
        self.cfg["regions"][self.region][key] = value
        if key == "enabled":
            self._load_region_controls()
            if not value:
                self.client.send({"type": "clear", "region": self.region})
        self._changed()

    def _set_display(self, key: str, value) -> None:
        self.cfg["regions"][self.region]["display"][key] = value
        self._changed()

    def _set_ocr(self, key: str, value) -> None:
        self.cfg["ocr"][key] = value
        self._changed()

    def _set_cfg(self, key: str, value) -> None:
        self.cfg[key] = value
        self._changed()

    def _copy_read_to_display(self) -> None:
        r = self.cfg["regions"][self.region]
        r["display"]["rect"] = list(r["rect"])
        self._changed()

    def _reset_region(self) -> None:
        self.cfg["regions"][self.region]["display"] = config.default_display(self.region)
        self.cfg["regions"][self.region]["enabled"] = True
        self._load_region_controls()
        self._changed()

    def _changed(self) -> None:
        self.overlay.refresh()
        self._save_timer.start()
        if self.c_live.isChecked():
            self._live_timer.start()

    def _on_live_toggled(self, on: bool) -> None:
        self.cfg["live_tv_preview"] = on
        self._save_timer.start()
        if on:
            self._live_timer.start()
        else:
            self._clear_tv()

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
        self.ip_edit.setText(tvs[0]["ip"])
        self.cfg["tv_port"] = tvs[0]["port"]
        self._connect()

    def _on_tv_status(self, ok: bool, text: str) -> None:
        state = "ok" if ok else ("warn" if "جاري" in text else "err")
        for dot in (self.tv_dot, self.st_tv_dot):
            dot.set_state(state)
        self.tv_status.setText(text)
        self.st_tv.setText("متصل" if ok else ("جاري الاتصال…" if state == "warn" else "غير متصل"))

    def _send_all(self) -> None:
        for region in REGION_NAMES:
            self.client.send(update_message(self.cfg, region, SAMPLES[region]))

    def _clear_tv(self) -> None:
        for region in REGION_NAMES:
            self.client.send({"type": "clear", "region": region})

    # ================= reader =================
    def _toggle_ocr(self) -> None:
        if self.worker.running:
            self.worker.stop()
            self.start_btn.setText("ابدأ الترجمة")
        else:
            self.worker.start()
            self.start_btn.setText("إيقاف الترجمة")

    def _on_ocr_status(self, s: str) -> None:
        state = "ok" if s.startswith("🟢") else "warn" if s.startswith("🟡") else "err" if s.startswith("🔴") else "off"
        self.st_ocr_dot.set_state(state)
        self.st_ocr.setText(s[1:].strip() if state != "off" else "متوقفة")

    def _on_ocr_text(self, region: str, text: str, crop: np.ndarray, proc: np.ndarray) -> None:
        if region != self.region:
            return
        w = max(220, self.crop_lbl.width())
        self.crop_lbl.setPixmap(to_pixmap(crop).scaled(w, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.proc_lbl.setPixmap(to_pixmap(proc).scaled(w, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.read_text.setText(text or "ما فيه نص (أو النص مو واضح)")

    def _on_translated(self, region: str, en: str, ar: str) -> None:
        self.log.append(f"<div dir='ltr' style='color:gray'>{en}</div><div dir='rtl'><b>{ar}</b></div><br>")
        self.live_line.setText(ar)

    def _toggle_focus(self, on: bool) -> None:
        """Bigger stream = sharper text for the reader."""
        self.side.setVisible(not on)
        self.inspector.setVisible(not on)
        self.focus_btn.setText("↙ رجّع اللوحات" if on else "⛶ تكبير اللعبة")
        if on:
            self.overlay.set_mode("none")
        else:
            self._show_section(self.inspector.currentIndex())
        QTimer.singleShot(50, self.rp_host.native.fit)

    # ================= window =================
    def moveEvent(self, e) -> None:  # noqa: N802
        super().moveEvent(e)
        self.overlay.sync()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        QTimer.singleShot(0, self.overlay.sync)

    def changeEvent(self, e) -> None:  # noqa: N802
        # A minimized window is not drawn, so nothing could be read. While translating,
        # send the window behind the others instead of minimizing it.
        if e.type() == QEvent.WindowStateChange and self.isMinimized() and self.worker.running:
            QTimer.singleShot(0, self._send_to_back)
        super().changeEvent(e)

    def _send_to_back(self) -> None:
        self.showNormal()
        ctypes.windll.user32.SetWindowPos(int(self.winId()), 1, 0, 0, 0, 0, 0x13)

    def closeEvent(self, e) -> None:  # noqa: N802
        config.save(self.cfg)
        self.worker.stop()
        self.client.close()
        self.overlay.close()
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
