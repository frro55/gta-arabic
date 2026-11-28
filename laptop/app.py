"""GTA Arabic - laptop app (milestone 1: connect to TV + send test text)."""
from __future__ import annotations

import sys
import threading

import cv2
import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

import config
from pipeline import OcrWorker
from remoteplay_host import RemotePlayHost
from tv_client import TvClient, discover

REGIONS = [("dialogue", "الحوار (تحت)"), ("notification", "الإشعارات (فوق يمين)"), ("phone", "الجوال")]
SAMPLE = "مرحبا! هذا اختبار للترجمة العربية فوق شاشة البلايستيشن."


class Bridge(QObject):
    status = Signal(bool, str)
    discovered = Signal(list)
    ocr_status = Signal(str)
    ocr_text = Signal(str, str, object)


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = config.load()
        self.bridge = Bridge()
        self.bridge.status.connect(self._on_status)
        self.bridge.discovered.connect(self._on_discovered)
        self.client = TvClient(on_status=lambda ok, t: self.bridge.status.emit(ok, t))

        self.setWindowTitle("ترجمة GTA — اللابتوب")
        self.resize(1280, 820)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)

        # Tab 1: Remote Play embedded inside the app
        self.rp_host = RemotePlayHost(self.cfg)
        self.tabs.addTab(self.rp_host, "🎮 Remote Play")

        # Tab 2: translation settings / tools
        settings_page = QWidget()
        self.tabs.addTab(settings_page, "⚙️ الترجمة والتلفزيون")
        lay = QVBoxLayout(settings_page)

        # --- TV connection ---
        tv_box = QGroupBox("التلفزيون")
        tv_lay = QVBoxLayout(tv_box)
        row = QHBoxLayout()
        self.ip_edit = QLineEdit(self.cfg["tv_ip"])
        self.ip_edit.setPlaceholderText("مثال: 192.168.1.50")
        self.ip_edit.setLayoutDirection(Qt.LeftToRight)
        row.addWidget(QLabel("IP:"))
        row.addWidget(self.ip_edit, 1)
        self.discover_btn = QPushButton("بحث تلقائي")
        self.discover_btn.clicked.connect(self._discover)
        row.addWidget(self.discover_btn)
        connect_btn = QPushButton("اتصال")
        connect_btn.clicked.connect(self._connect)
        row.addWidget(connect_btn)
        tv_lay.addLayout(row)
        self.status_lbl = QLabel("غير متصل")
        tv_lay.addWidget(self.status_lbl)
        lay.addWidget(tv_box)

        # --- Test text ---
        test_box = QGroupBox("نص تجريبي")
        t_lay = QVBoxLayout(test_box)
        self.region_cb = QComboBox()
        for key, label in REGIONS:
            self.region_cb.addItem(label, key)
        t_lay.addWidget(self.region_cb)
        self.text_edit = QTextEdit(SAMPLE)
        self.text_edit.setFixedHeight(90)
        t_lay.addWidget(self.text_edit)
        btns = QHBoxLayout()
        send_btn = QPushButton("إرسال نص تجريبي")
        send_btn.clicked.connect(self._send_test)
        clear_btn = QPushButton("مسح")
        clear_btn.clicked.connect(self._clear)
        all_btn = QPushButton("تجربة الثلاث مناطق")
        all_btn.clicked.connect(self._send_all)
        btns.addWidget(send_btn)
        btns.addWidget(all_btn)
        btns.addWidget(clear_btn)
        t_lay.addLayout(btns)
        lay.addWidget(test_box)

        # --- Screen reading (OCR) ---
        ocr_box = QGroupBox("قراءة شاشة Remote Play")
        o_lay = QVBoxLayout(ocr_box)
        o_row = QHBoxLayout()
        self.ocr_btn = QPushButton("▶ ابدأ القراءة")
        self.ocr_btn.clicked.connect(self._toggle_ocr)
        o_row.addWidget(self.ocr_btn)
        self.ocr_status_lbl = QLabel("⏹️ متوقف")
        o_row.addWidget(self.ocr_status_lbl, 1)
        o_lay.addLayout(o_row)
        o_lay.addWidget(QLabel("منطقة الحوار (اللي يشوفه البرنامج):"))
        self.crop_lbl = QLabel()
        self.crop_lbl.setMinimumHeight(70)
        self.crop_lbl.setAlignment(Qt.AlignCenter)
        self.crop_lbl.setStyleSheet("background:#111;")
        o_lay.addWidget(self.crop_lbl)
        o_lay.addWidget(QLabel("النص الإنجليزي المقروء:"))
        self.ocr_out = QTextEdit()
        self.ocr_out.setReadOnly(True)
        self.ocr_out.setLayoutDirection(Qt.LeftToRight)
        self.ocr_out.setFixedHeight(110)
        o_lay.addWidget(self.ocr_out)
        lay.addWidget(ocr_box)

        self.bridge.ocr_status.connect(self.ocr_status_lbl.setText)
        self.bridge.ocr_text.connect(self._on_ocr_text)
        self.worker = OcrWorker(
            self.cfg,
            on_status=self.bridge.ocr_status.emit,
            on_text=lambda r, t, c: self.bridge.ocr_text.emit(r, t, c),
            hwnd_provider=self.rp_host.source_hwnd,
        )

        if self.cfg["tv_ip"]:
            self._connect()

    # --- actions ---
    def _connect(self) -> None:
        ip = self.ip_edit.text().strip()
        self.cfg["tv_ip"] = ip
        config.save(self.cfg)
        self.client.set_target(ip, int(self.cfg["tv_port"]))

    def _discover(self) -> None:
        self.discover_btn.setEnabled(False)
        self.status_lbl.setText("أدوّر على التلفزيون …")
        threading.Thread(target=lambda: self.bridge.discovered.emit(discover()), daemon=True).start()

    def _on_discovered(self, tvs: list) -> None:
        self.discover_btn.setEnabled(True)
        if not tvs:
            self.status_lbl.setText("ما لقيت التلفزيون. تأكد التطبيق مفتوح وعلى نفس الشبكة، أو اكتب الـ IP يدوي.")
            return
        tv = tvs[0]
        self.ip_edit.setText(tv["ip"])
        self.cfg["tv_port"] = tv["port"]
        self._connect()

    def _on_status(self, ok: bool, text: str) -> None:
        self.status_lbl.setText(("🟢 " if ok else "🔴 ") + text)

    def _update_msg(self, region: str, text: str) -> dict:
        return {
            "type": "update",
            "region": region,
            "text": text,
            "rect": self.cfg["regions"][region]["rect"],
            "style": self.cfg["style"],
        }

    def _send_test(self) -> None:
        region = self.region_cb.currentData()
        self.client.send(self._update_msg(region, self.text_edit.toPlainText().strip()))

    def _send_all(self) -> None:
        self.client.send(self._update_msg("dialogue", "فرانكلين: وش قاعد تسوي يا رجل؟ يلا نطلع من هنا!"))
        self.client.send(self._update_msg("notification", "توجّه إلى العلامة الصفراء على الخريطة."))
        self.client.send(self._update_msg("phone", "رسالة من لامار:\nتعال البيت، عندي لك شغلة. لا تتأخر."))

    def _clear(self) -> None:
        for key, _ in REGIONS:
            self.client.send({"type": "clear", "region": key})

    def _toggle_ocr(self) -> None:
        if self.worker.running:
            self.worker.stop()
            self.ocr_btn.setText("▶ ابدأ القراءة")
        else:
            self.worker.start()
            self.ocr_btn.setText("⏹ وقّف القراءة")

    def _on_ocr_text(self, region: str, text: str, crop: np.ndarray) -> None:
        rgb = np.ascontiguousarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
        h, w = rgb.shape[:2]
        img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.crop_lbl.setPixmap(
            QPixmap.fromImage(img).scaled(self.crop_lbl.width(), 90, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        if text:
            self.rp_host.ocr_line.setText("📝 " + text)
            self.ocr_out.append(text)
            self.ocr_out.verticalScrollBar().setValue(self.ocr_out.verticalScrollBar().maximum())

    def closeEvent(self, e) -> None:  # noqa: N802
        self.worker.stop()
        self.client.close()
        self.rp_host.shutdown()
        super().closeEvent(e)


def main() -> None:
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
