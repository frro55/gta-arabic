"""Apple-like design tokens + Qt stylesheet (light & dark)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

LIGHT = {
    "bg": "#F5F5F7", "sidebar": "#ECECEF", "card": "#FFFFFF", "field": "#FFFFFF",
    "sep": "#E3E3E8", "label": "#1D1D1F", "secondary": "#6E6E73", "tertiary": "#AEAEB2",
    "accent": "#007AFF", "accent_hover": "#0A6CDF", "green": "#34C759", "orange": "#FF9500",
    "red": "#FF3B30", "hover": "#F0F0F3", "seg_bg": "#E8E8ED", "seg_on": "#FFFFFF",
    "nav_hover": "rgba(0,0,0,0.05)",
}
DARK = {
    "bg": "#1C1C1E", "sidebar": "#242426", "card": "#2C2C2E", "field": "#1C1C1E",
    "sep": "#3A3A3C", "label": "#F5F5F7", "secondary": "#98989D", "tertiary": "#636366",
    "accent": "#0A84FF", "accent_hover": "#3395FF", "green": "#30D158", "orange": "#FF9F0A",
    "red": "#FF453A", "hover": "#3A3A3C", "seg_bg": "#1C1C1E", "seg_on": "#48484A",
    "nav_hover": "rgba(255,255,255,0.06)",
}


def tokens() -> dict:
    try:
        dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:  # noqa: BLE001
        dark = False
    return DARK if dark else LIGHT


def stylesheet(t: dict) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 14px; color: {t['label']}; }}
#Window, #Page {{ background: {t['bg']}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
#Sidebar {{ background: {t['sidebar']}; border-left: 1px solid {t['sep']}; }}
#AppName {{ font-size: 15px; font-weight: 600; }}
#AppTag {{ color: {t['secondary']}; font-size: 12px; }}
#NavButton {{ text-align: right; padding: 8px 12px; border: none; border-radius: 8px;
             background: transparent; font-size: 14px; }}
#NavButton:hover {{ background: {t['nav_hover']}; }}
#NavButton:checked {{ background: {t['accent']}; color: white; font-weight: 600; }}
#Title {{ font-size: 26px; font-weight: 700; }}
#Subtitle {{ color: {t['secondary']}; font-size: 13px; }}
#SectionHeader {{ color: {t['secondary']}; font-size: 12px; font-weight: 600; padding: 0 4px; }}
#Card {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 12px; }}
#Card QLabel {{ background: transparent; }}
#Separator {{ background: {t['sep']}; border: none; }}
#Secondary {{ color: {t['secondary']}; font-size: 12px; }}
#BigValue {{ font-size: 17px; font-weight: 600; }}
#Mono {{ font-family: "Cascadia Mono", "Consolas"; font-size: 13px; }}
QPushButton {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 7px;
              padding: 6px 14px; }}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:disabled {{ color: {t['tertiary']}; }}
QPushButton#Primary {{ background: {t['accent']}; color: white; border: none; font-weight: 600;
                      padding: 9px 22px; border-radius: 8px; }}
QPushButton#Primary:hover {{ background: {t['accent_hover']}; }}
QPushButton#Destructive {{ color: {t['red']}; }}
#Segmented {{ background: {t['seg_bg']}; border-radius: 8px; }}
#Segment {{ background: transparent; border: none; border-radius: 6px; padding: 5px 16px; font-size: 13px; }}
#Segment:checked {{ background: {t['seg_on']}; font-weight: 600; border: 1px solid {t['sep']}; }}
QLineEdit, QTextEdit, QPlainTextEdit {{ background: {t['field']}; border: 1px solid {t['sep']};
              border-radius: 7px; padding: 6px 10px; selection-background-color: {t['accent']}; }}
QLineEdit:focus, QTextEdit:focus {{ border: 1px solid {t['accent']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {t['sep']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
QSlider::add-page:horizontal {{ background: {t['sep']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 20px; height: 20px; margin: -8px 0; border-radius: 10px;
              background: white; border: 1px solid rgba(0,0,0,0.18); }}
#SideHeader {{ color: {t['secondary']}; font-size: 11px; font-weight: 700; padding: 10px 12px 4px 12px; }}
#StepNum {{ color: {t['accent']}; font-size: 12px; font-weight: 700; }}
#Pill {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 12px; padding: 4px 12px;
         font-size: 12px; }}
#Footer {{ background: {t['sidebar']}; border-top: 1px solid {t['sep']}; }}
#Panel {{ background: {t['sidebar']}; border-right: 1px solid {t['sep']}; }}
#Hint {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 10px; padding: 10px 12px;
         color: {t['secondary']}; font-size: 12px; }}
#Huge {{ font-size: 18px; padding: 14px 28px; border-radius: 10px; }}
#LiveLine {{ font-size: 20px; font-weight: 600; }}
QToolTip {{ background: {t['card']}; color: {t['label']}; border: 1px solid {t['sep']}; padding: 4px; }}
"""
