"""GTA Arabic - laptop app.
Step-by-step setup (1 TV, 2 Remote Play, 3 where the English text is, 4 subtitle look, 5 translator) + Play.
Layout (RTL): steps sidebar | live Remote Play (always visible, the reader reads it directly) | step panel."""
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
from ui.hotkey import GlobalHotkey
from ui.overlay import StreamOverlay
from ui.preview import SAMPLES
from ui.theme import stylesheet, tokens
from ui.widgets import (
    Card, LabeledSlider, Segmented, StatusDot, Swatches, Switch, row, section_header,
)

TEXT_COLORS = ["#FFFFFF", "#FFE066", "#7CFFB2", "#7FD8FF", "#FFB3C7"]
BG_COLORS = ["#000000", "#1C1C1E", "#0B1F3A", "#2B0B3A", "#3A2A0B"]
NUMS = "١٢٣٤٥"
STEPS = [  # key, title, subtitle
    ("tv", "التلفزيون", "وصّل البرنامج بتطبيق «ترجمة GTA» على التلفزيون."),
    ("rp", "Remote Play", "شغّل Remote Play واتصل بالبلايستيشن — الصورة تطلع في النص."),
    ("read", "مكان النص الإنجليزي", "حط المربع الأزرق فوق ترجمة اللعبة الإنجليزية بالضبط."),
    ("look", "شكل الترجمة", "اختار وين يطلع العربي على التلفزيون، وحجمه ولونه."),
    ("tr", "المترجم", "اختار المترجم اللي يحوّل الكلام للعربي."),
    ("play", "العب", "كل شي جاهز — ابدأ الترجمة واستمتع."),
]
PLAY = 5


def to_pixmap(img: np.ndarray) -> QPixmap:
    img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB if img.ndim == 2 else cv2.COLOR_BGR2RGB)
    img = np.ascontiguousarray(img)
    h, w = img.shape[:2]
    return QPixmap.fromImage(QImage(img.data, w, h, 3 * w, QImage.Format_RGB888).copy())


def hbox(*widgets, stretch_end: bool = True, spacing: int = 8) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for x in widgets:
        if x is None:
            lay.addStretch(1)
        else:
            lay.addWidget(x)
    if stretch_end:
        lay.addStretch(1)
    return w


def label(text: str, obj: str = "", wrap: bool = True) -> QLabel:
    lbl = QLabel(text)
    if obj:
        lbl.setObjectName(obj)
    lbl.setWordWrap(wrap)
    return lbl


def button(text: str, kind: str = "", slot=None) -> QPushButton:
    """kind: 'Primary' (blue, main action) | '' (secondary) | 'Destructive' (red text)."""
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


class Pill(QWidget):
    """Small status capsule: ● name: state."""

    def __init__(self, name: str):
        super().__init__()
        self.setObjectName("Pill")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(6)
        self.dot = StatusDot()
        self.text = QLabel(name)
        self.name = name
        lay.addWidget(self.dot)
        lay.addWidget(self.text)

    def set(self, state: str, value: str) -> None:
        self.dot.set_state(state)
        self.text.setText(f"{self.name}: {value}")


class Bridge(QObject):
    tv_status = Signal(bool, str)
    discovered = Signal(list)
    ocr_status = Signal(str)
    ocr_text = Signal(str, str, object, object)
    translated = Signal(str, str, str)
    tr_test = Signal(str)


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Window")
        self.cfg = config.load()
        self.cfg.setdefault("setup", {})
        self.bridge = Bridge()
        self.client = TvClient(on_status=lambda ok, t: self.bridge.tv_status.emit(ok, t))
        self._save_timer = QTimer(self, singleShot=True, interval=400, timeout=lambda: config.save(self.cfg))
        self._live_timer = QTimer(self, singleShot=True, interval=120, timeout=self._push_live_preview)
        self.region = "dialogue"
        self._segments: list[Segmented] = []
        self._preview_reader = False

        self.setWindowTitle("ترجمة GTA")
        self.resize(1500, 880)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_center(), 1)
        self.panel = QStackedWidget()
        self.panel.setObjectName("Panel")
        self.panel.setAttribute(Qt.WA_StyledBackground, True)
        self.panel.setFixedWidth(430)
        builders = [self._step_tv, self._step_rp, self._step_read, self._step_look, self._step_tr, self._step_play]
        for i, build in enumerate(builders):
            self.panel.addWidget(self._step_page(i, build()))
        root.addWidget(self.panel)

        # overlay above the stream (read boxes / Arabic boxes)
        self.overlay = StreamOverlay(self.cfg, self, self.rp_host.native)
        self.overlay.rectChanged.connect(lambda r, rect: self._changed())
        self.overlay.regionSelected.connect(self._select_region)

        # reader
        self.worker = OcrWorker(
            self.cfg,
            on_status=self.bridge.ocr_status.emit,
            on_text=lambda r, t, c, p: self.bridge.ocr_text.emit(r, t, c, p),
            hwnd_provider=self.rp_host.capture_hwnd,
            send=self.client.send,
            on_translation=lambda r, en, ar: self.bridge.translated.emit(r, en, ar),
        )
        self.bridge.tv_status.connect(self._on_tv_status)
        self.bridge.discovered.connect(self._on_discovered)
        self.bridge.ocr_text.connect(self._on_ocr_text)
        self.bridge.translated.connect(self._on_translated)
        self.bridge.tr_test.connect(lambda s: self.tr_result.setText(s))

        self.hotkey = GlobalHotkey()
        self.hotkey.triggered.connect(self._toggle_translation)
        self._refresh = QTimer(self, interval=500, timeout=self._refresh_status)
        self._refresh.start()

        self._load_region_controls()
        self._update_step_buttons()
        self.go(PLAY if self.cfg.get("setup_done") else 0)
        if self.cfg["tv_ip"]:
            self._connect()
        QTimer.singleShot(600, self.rp_host.launch)  # open Remote Play automatically

    # ================= layout =================
    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        self.side = side
        side.setObjectName("Sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 22, 12, 16)
        sl.setSpacing(2)
        sl.addWidget(label("ترجمة GTA", "AppName"))
        sl.addWidget(label("ترجمة عربية مباشرة على التلفزيون", "AppTag"))
        sl.addSpacing(14)
        self.nav = QButtonGroup(self)
        sl.addWidget(label("الإعداد", "SideHeader"))
        for i, (_k, title, _s) in enumerate(STEPS):
            if i == PLAY:
                sl.addSpacing(10)
                sl.addWidget(label("اللعب", "SideHeader"))
            b = QPushButton(title)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addStretch(1)
        return side

    def _build_center(self) -> QWidget:
        col = QWidget()
        col.setObjectName("Page")
        cl = QVBoxLayout(col)
        cl.setContentsMargins(20, 16, 20, 14)
        cl.setSpacing(10)
        self.p_tv, self.p_rp, self.p_read, self.p_tr = (
            Pill("التلفزيون"), Pill("Remote Play"), Pill("الترجمة"), Pill("المترجم"))
        self.focus_exit = button("↙ رجوع للإعدادات", "", lambda: self._set_focus(False))
        self.focus_exit.hide()
        cl.addWidget(hbox(self.p_tv, self.p_rp, self.p_read, self.p_tr, None, self.focus_exit, stretch_end=False))
        # the stream (persistent: never re-parented, never hidden)
        self.rp_host = RemotePlayHost(self.cfg)
        top = self.rp_host.layout().itemAt(0).layout()
        for i in range(top.count()):
            w = top.itemAt(i).widget()
            if w:
                w.hide()  # the step panel owns these controls now
        self.rp_host.ocr_line.hide()
        cl.addWidget(self.rp_host, 1)
        self.live_line = label("", "LiveLine")
        self.live_line.setAlignment(Qt.AlignCenter)
        cl.addWidget(self.live_line)
        return col

    def _step_page(self, i: int, content: QWidget) -> QWidget:
        _key, title, sub = STEPS[i]
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        body = QWidget()
        body.setObjectName("Panel")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 24, 22, 16)
        bl.setSpacing(8)
        bl.addWidget(label("جاهز" if i == PLAY else f"الخطوة {NUMS[i]} من ٥", "StepNum"))
        bl.addWidget(label(title, "Title"))
        bl.addWidget(label(sub, "Subtitle"))
        bl.addSpacing(8)
        bl.addWidget(content)
        bl.addStretch(1)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(body)
        pl.addWidget(sa, 1)
        # footer: Back (secondary) ... Next (primary) - identical on every step
        footer = QWidget()
        footer.setObjectName("Footer")
        footer.setAttribute(Qt.WA_StyledBackground, True)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(22, 12, 22, 12)
        back = button("السابق", "", lambda: self.go(i - 1))
        back.setVisible(i > 0)
        fl.addWidget(back)
        fl.addStretch(1)
        if i < PLAY:
            fl.addWidget(button("خلصت — ابدأ اللعب" if i == PLAY - 1 else "التالي", "Primary", lambda: self._next(i)))
        pl.addWidget(footer)
        return page

    # ================= steps =================
    def _column(self) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        return w, lay

    def _step_tv(self) -> QWidget:
        w, lay = self._column()
        lay.addWidget(label("ما ثبّت تطبيق التلفزيون؟ افتح Downloader على التلفزيون واكتب الرقم 4215950، "
                            "وبعد التثبيت افتح التطبيق وفعّل «الظهور فوق التطبيقات».", "Hint"))
        self.ip_edit = QLineEdit(self.cfg["tv_ip"])
        self.ip_edit.setPlaceholderText("192.168.1.50")
        self.ip_edit.setLayoutDirection(Qt.LeftToRight)
        self.discover_btn = button("بحث تلقائي", "", self._discover)
        self.tv_dot = StatusDot()
        self.tv_status = label("غير متصل")
        conn = Card()
        conn.add_widget(self._captioned("عنوان التلفزيون (يطلع في تطبيق التلفزيون)", self.ip_edit))
        conn.add_widget(hbox(button("اتصال", "Primary", self._connect), self.discover_btn))
        conn.add_row(row("الحالة", hbox(self.tv_dot, self.tv_status, stretch_end=False)))
        lay.addWidget(section_header("الاتصال"))
        lay.addWidget(conn)
        test = Card()
        test.add_widget(label("أرسل نص تجريبي وتأكد إنه يطلع فوق صورة البلايستيشن على التلفزيون.", "Secondary"))
        test.add_widget(hbox(button("إرسال نص تجريبي", "Primary", self._send_all), button("مسح", "", self._clear_tv)))
        lay.addWidget(section_header("تجربة"))
        lay.addWidget(test)
        return w

    def _step_rp(self) -> QWidget:
        w, lay = self._column()
        self.rp_dot = StatusDot()
        self.rp_text = label("—")
        self.rp_btn = button("تشغيل Remote Play", "Primary", self.rp_host.launch)
        card = Card()
        card.add_row(row("الحالة", hbox(self.rp_dot, self.rp_text, stretch_end=False)))
        card.add_widget(self.rp_btn)
        lay.addWidget(card)
        lay.addWidget(label("١. البرنامج يشغّل Remote Play لحاله — انتظر ثواني لين تطلع الصورة في النص.\n"
                            "٢. سجّل دخول بحساب PlayStation من داخل الصورة.\n"
                            "٣. اختار جهازك وانتظر لين تطلع شاشة البلايستيشن.\n"
                            "٤. شغّل GTA.", "Hint"))
        return w

    def _step_read(self) -> QWidget:
        w, lay = self._column()
        lay.addWidget(self._region_segment())
        self.crop_lbl = QLabel("—")
        self.proc_lbl = QLabel("—")
        for lbl in (self.crop_lbl, self.proc_lbl):
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setMinimumHeight(56)
        self.read_text = label("خلّ اللعبة تطلع حوار…", "BigValue")
        self.read_text.setLayoutDirection(Qt.LeftToRight)
        seen = Card()
        seen.add_widget(self._captioned("اللي داخل المربع", self.crop_lbl))
        seen.add_widget(self._captioned("النص المقروء", self.read_text))
        lay.addWidget(section_header("اللي يشوفه البرنامج (مباشر)"))
        lay.addWidget(seen)
        self.r_enabled = Switch()
        self.r_enabled.toggled.connect(lambda v: self._set_region_key("enabled", v))
        self.mode = Segmented([("auto", "تلقائي"), ("bright", "نص أبيض"), ("box", "على خلفية")])
        self.mode.set_current(self.cfg["ocr"]["mode"])
        self.mode.changed.connect(lambda m: self._set_ocr("mode", m))
        self.bright = LabeledSlider(120, 245, self.cfg["ocr"]["bright_min"])
        self.bright.slider.setMinimumWidth(110)
        self.bright.valueChanged.connect(lambda v: self._set_ocr("bright_min", int(v)))
        settings = Card()
        settings.add_row(row("قراءة هذي المنطقة", self.r_enabled))
        settings.add_row(row("نوع الترجمة في اللعبة", self.mode))
        settings.add_row(row("الحساسية", self.bright, "ارفعها إذا يقرأ أشياء من الخلفية، ونزّلها إذا ما يلقط النص"))
        settings.add_widget(self._captioned("بعد التنظيف (أسود = نص)", self.proc_lbl))
        lay.addWidget(section_header("الإعدادات"))
        lay.addWidget(settings)
        return w

    def _step_look(self) -> QWidget:
        w, lay = self._column()
        lay.addWidget(self._region_segment())
        lay.addWidget(label("العربي مرسوم فوق اللعبة مثل ما بيطلع على التلفزيون — اسحبه لمكانه، "
                            "والنقطة الزرقاء لتغيير حجمه.", "Hint"))
        self.c_enabled = Switch()
        self.c_enabled.toggled.connect(lambda v: self._set_region_key("enabled", v))
        self.c_font = LabeledSlider(14, 72, 32)
        self.c_font.slider.setMinimumWidth(110)
        self.c_font.valueChanged.connect(lambda v: self._set_display("fontSize", int(v)))
        self.c_color = Swatches(TEXT_COLORS)
        self.c_color.changed.connect(lambda c: self._set_display("color", c))
        self.c_bg = Swatches(BG_COLORS)
        self.c_bg.changed.connect(lambda c: self._set_display("bgColor", c))
        self.c_opacity = LabeledSlider(0, 100, 60, fmt="{:.0f}٪")
        self.c_opacity.slider.setMinimumWidth(110)
        self.c_opacity.valueChanged.connect(lambda v: self._set_display("bgOpacity", round(v / 100, 2)))
        look = Card()
        look.add_row(row("إظهار", self.c_enabled))
        look.add_row(row("حجم الخط", self.c_font))
        look.add_row(row("لون النص", self.c_color))
        look.add_row(row("لون الخلفية", self.c_bg))
        look.add_row(row("شفافية الخلفية", self.c_opacity, "٠٪ = بدون خلفية"))
        lay.addWidget(section_header("الشكل"))
        lay.addWidget(look)
        self.c_live = Switch(self.cfg.get("live_tv_preview", False))
        self.c_live.toggled.connect(self._on_live_toggled)
        more = Card()
        more.add_row(row("معاينة على التلفزيون", self.c_live, "أي تعديل يطلع على التلفزيون فوراً"))
        more.add_row(row("المكان", button("نفس مكان الإنجليزي", "", self._copy_read_to_display)))
        more.add_row(row("هذي المنطقة", button("استرجاع الافتراضي", "Destructive", self._reset_region)))
        lay.addWidget(section_header("خيارات"))
        lay.addWidget(more)
        return w

    def _step_tr(self) -> QWidget:
        w, lay = self._column()
        tcfg = self.cfg["translator"]
        self.tr_backend = Segmented([("gemini", "Gemini — ذكي"), ("google", "Google — حرفي")])
        self.tr_backend.set_current(tcfg.get("backend", "google"))
        self.tr_backend.changed.connect(self._set_backend)
        self.tr_key = QLineEdit(tcfg.get("gemini_key", ""))
        self.tr_key.setEchoMode(QLineEdit.Password)
        self.tr_key.setLayoutDirection(Qt.LeftToRight)
        self.tr_key.setPlaceholderText("الصق مفتاح Gemini هنا")
        self.tr_key.editingFinished.connect(self._set_gemini_key)
        link = label('<a href="https://aistudio.google.com/apikey">خذ مفتاح مجاني من Google AI Studio</a>', "Secondary")
        link.setOpenExternalLinks(True)
        self.tr_result = label("")
        card = Card()
        card.add_widget(self.tr_backend)
        card.add_widget(self._captioned("مفتاح Gemini (مجاني)", self.tr_key))
        card.add_widget(link, margins=(16, 0, 16, 8))
        card.add_widget(hbox(button("جرّب المترجم", "Primary", self._test_translator)))
        card.add_widget(self.tr_result)
        lay.addWidget(card)
        lay.addWidget(label("Gemini يفهم العامية وسياق الحوار. Google يطلع فوراً بس ترجمته حرفية — "
                            "ومع Gemini البرنامج يعرض Google أول ثم يبدّله بترجمة Gemini.", "Hint"))
        return w

    def _step_play(self) -> QWidget:
        w, lay = self._column()
        self.start_btn = button("ابدأ الترجمة", "Primary", self._toggle_translation)
        self.start_btn.setMinimumHeight(52)
        lay.addWidget(self.start_btn)
        lay.addWidget(label("تقدر تشغّل وتوقف الترجمة بزر F8 من الكيبورد حتى لو البرنامج ورا.", "Secondary"))
        self.focus_sw = Switch()
        self.focus_sw.toggled.connect(self._set_focus)
        opts = Card()
        opts.add_row(row("تكبير اللعبة", self.focus_sw, "يخفي اللوحات — صورة أكبر = قراءة أدق"))
        lay.addWidget(section_header("خيارات"))
        lay.addWidget(opts)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(330)
        self.log.setPlaceholderText("الترجمات بتطلع هنا أول بأول…")
        log_card = Card()
        log_card.add_widget(self.log, margins=(10, 10, 10, 10))
        lay.addWidget(section_header("آخر الترجمات"))
        lay.addWidget(log_card)
        return w

    def _captioned(self, caption: str, w: QWidget) -> QWidget:
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(4)
        bl.addWidget(label(caption, "Secondary"))
        bl.addWidget(w)
        return box

    def _region_segment(self) -> Segmented:
        seg = Segmented([(k, v) for k, v in REGION_NAMES.items()])
        seg.changed.connect(self._select_region)
        self._segments.append(seg)
        return seg

    # ================= navigation =================
    def go(self, i: int) -> None:
        i = max(0, min(PLAY, i))
        self.panel.setCurrentIndex(i)
        self.nav.button(i).setChecked(True)
        self.overlay.set_mode({2: "read", 3: "display"}.get(i, "none"))
        # step 3 needs the reader running (preview only - nothing sent to the TV)
        if i == 2 and not self.worker.running:
            self.worker.sending = False
            self._preview_reader = True
            self.worker.start()
        elif i != 2 and self._preview_reader:
            self.worker.stop()
            self._preview_reader = False

    def _next(self, i: int) -> None:
        self.cfg["setup"][STEPS[i][0]] = True
        if i == PLAY - 1:
            self.cfg["setup_done"] = True
        self._save_timer.start()
        self._update_step_buttons()
        self.go(i + 1)

    def _update_step_buttons(self) -> None:
        for i, (key, title, _s) in enumerate(STEPS):
            b = self.nav.button(i)
            if i == PLAY:
                b.setText("▶   العب")
            else:
                mark = "✓" if self.cfg["setup"].get(key) else NUMS[i]
                b.setText(f"{mark}   {title}")

    def _set_focus(self, on: bool) -> None:
        """Hide panels: bigger stream = sharper reading."""
        self.side.setVisible(not on)
        self.panel.setVisible(not on)
        self.focus_exit.setVisible(on)
        if self.focus_sw.isChecked() != on:
            self.focus_sw.blockSignals(True)
            self.focus_sw.setChecked(on)
            self.focus_sw._set(1.0 if on else 0.0)
            self.focus_sw.blockSignals(False)
        self.overlay.set_mode("none" if on else {2: "read", 3: "display"}.get(self.panel.currentIndex(), "none"))
        QTimer.singleShot(60, self.rp_host.native.fit)

    # ================= status =================
    def _refresh_status(self) -> None:
        st = self.rp_host.state()
        rp = {"on": ("ok", "شغّال"), "starting": ("warn", "يجهز…"), "off": ("err", "مقفل")}[st]
        self.p_rp.set(*rp)
        self.rp_dot.set_state(rp[0])
        self.rp_text.setText({"on": "شغّال داخل البرنامج ✅", "starting": "يجهز… انتظر ثواني",
                              "off": "مقفل — اضغط تشغيل"}[st])
        self.rp_btn.setEnabled(st == "off")
        tv_ok = self.client.connected
        self.p_tv.set("ok" if tv_ok else "err", "متصل" if tv_ok else "غير متصل")
        translating = self.worker.running and self.worker.sending
        self.p_read.set("ok" if translating else "off", "شغّالة" if translating else "متوقفة")
        t = self.cfg["translator"]
        self.p_tr.set("ok", "Gemini" if t.get("backend") == "gemini" and t.get("gemini_key") else "Google")
        self.start_btn.setText("إيقاف الترجمة" if translating else "ابدأ الترجمة")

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

    # ================= translator =================
    def _set_backend(self, b: str) -> None:
        self.cfg["translator"]["backend"] = b
        if b == "gemini":
            self._set_gemini_key()
        self._save_timer.start()

    def _set_gemini_key(self) -> None:
        key = self.tr_key.text().strip()
        if key != self.cfg["translator"].get("gemini_key"):
            self.cfg["translator"]["gemini_key"] = key
            self.cfg["translator"]["gemini_model"] = ""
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
                self.bridge.tr_test.emit(f"✅ ({b.name}) {b.translate(sample, [])}")
            except Exception as e:  # noqa: BLE001
                self.bridge.tr_test.emit(f"❌ ما زبط: {e}")
        threading.Thread(target=work, daemon=True).start()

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
        self.tv_dot.set_state(state)
        self.tv_status.setText({"ok": "متصل ✅", "warn": "جاري الاتصال…",
                                "err": "غير متصل — تأكد إن تطبيق التلفزيون مفتوح"}[state])

    def _send_all(self) -> None:
        for region in REGION_NAMES:
            if self.cfg["regions"][region].get("enabled", True):
                self.client.send(update_message(self.cfg, region, SAMPLES[region]))

    def _clear_tv(self) -> None:
        for region in REGION_NAMES:
            self.client.send({"type": "clear", "region": region})

    # ================= reader =================
    def _toggle_translation(self) -> None:
        if self.worker.running and self.worker.sending:
            self.worker.stop()
            self.live_line.setText("")
            return
        self.worker.sending = True
        if self.worker.running:  # was the step-3 preview -> becomes real translating
            self._preview_reader = False
        else:
            self.worker.start()
        if self.panel.currentIndex() != PLAY:
            self.go(PLAY)

    def _on_ocr_text(self, region: str, text: str, crop: np.ndarray, proc: np.ndarray) -> None:
        if region != self.region:
            return
        w = max(220, self.crop_lbl.width())
        self.crop_lbl.setPixmap(to_pixmap(crop).scaled(w, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.proc_lbl.setPixmap(to_pixmap(proc).scaled(w, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.read_text.setText(text or "ما فيه نص (أو مو واضح)")

    def _on_translated(self, region: str, en: str, ar: str) -> None:
        self.log.append(f"<div dir='ltr' style='color:gray'>{en}</div><div dir='rtl'><b>{ar}</b></div><br>")
        self.live_line.setText(ar)

    # ================= window =================
    def moveEvent(self, e) -> None:  # noqa: N802
        super().moveEvent(e)
        self.overlay.sync()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        QTimer.singleShot(0, self.overlay.sync)

    def changeEvent(self, e) -> None:  # noqa: N802
        # A minimized window is not drawn, so nothing could be read: while translating,
        # send the window behind the others instead of minimizing it.
        if e.type() == QEvent.WindowStateChange and self.isMinimized() and self.worker.running:
            QTimer.singleShot(0, self._send_to_back)
        super().changeEvent(e)

    def _send_to_back(self) -> None:
        self.showNormal()
        ctypes.windll.user32.SetWindowPos(int(self.winId()), 1, 0, 0, 0, 0, 0x13)

    def closeEvent(self, e) -> None:  # noqa: N802
        config.save(self.cfg)
        self.hotkey.stop()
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
