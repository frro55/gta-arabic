"""GTA Arabic - laptop app (milestone 1: connect to TV + send test text)."""
from __future__ import annotations

import sys
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

import config
from tv_client import TvClient, discover

REGIONS = [("dialogue", "الحوار (تحت)"), ("notification", "الإشعارات (فوق يمين)"), ("phone", "الجوال")]
SAMPLE = "مرحبا! هذا اختبار للترجمة العربية فوق شاشة البلايستيشن."


class Bridge(QObject):
    status = Signal(bool, str)
    discovered = Signal(list)


class MainWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = config.load()
        self.bridge = Bridge()
        self.bridge.status.connect(self._on_status)
        self.bridge.discovered.connect(self._on_discovered)
        self.client = TvClient(on_status=lambda ok, t: self.bridge.status.emit(ok, t))

        self.setWindowTitle("ترجمة GTA — اللابتوب")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)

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

    def closeEvent(self, e) -> None:  # noqa: N802
        self.client.close()
        super().closeEvent(e)


def main() -> None:
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
