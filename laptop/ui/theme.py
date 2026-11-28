"""'GTA Neon' design system: dark gaming UI with a Vice-City sunset gradient (pink -> violet -> blue)."""
from __future__ import annotations

NEON = {
    "bg": "#0A0A12",          # window
    "panel": "#0F0F1A",       # side panels
    "card": "#161624",        # cards
    "card2": "#1E1E30",       # raised / hover
    "field": "#0C0C16",
    "sep": "#26263A",
    "label": "#F4F4FA",
    "secondary": "#A1A1B8",
    "tertiary": "#5E5E78",
    "accent": "#FF3CAC",      # neon pink
    "accent2": "#8B5CF6",     # violet
    "accent3": "#2B86C5",     # blue
    "accent_hover": "#FF5DBB",
    "green": "#22D3A6",
    "orange": "#FBBF24",
    "red": "#F43F5E",
    "hover": "#22223A",
    "seg_bg": "#0C0C16",
    "seg_on": "#2A2A44",
    "nav_hover": "rgba(255,255,255,0.05)",
}
GRAD = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF3CAC, stop:0.55 #8B5CF6, stop:1 #2B86C5)"
GRAD_HOVER = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FF5DBB, stop:0.55 #9D74FF, stop:1 #3B9AE0)"


def tokens() -> dict:
    return NEON


def stylesheet(t: dict) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 14px; color: {t['label']}; }}
#Window, #Page {{ background: {t['bg']}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px 0; }}
QScrollBar::handle:vertical {{ background: {t['sep']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}

#Sidebar {{ background: {t['panel']}; border-left: 1px solid {t['sep']}; }}
#Panel {{ background: {t['panel']}; }}
#PanelBox {{ background: {t['panel']}; border-right: 1px solid {t['sep']}; }}
#AppName {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 20px; font-weight: 800; }}
#AppTag {{ color: {t['secondary']}; font-size: 12px; }}
#Logo {{ background: {GRAD}; border-radius: 12px; color: white; font-size: 20px; font-weight: 900; }}
#SideHeader {{ color: {t['tertiary']}; font-size: 11px; font-weight: 700; padding: 12px 8px 6px 8px; }}

#StepNum {{ color: {t['accent']}; font-size: 12px; font-weight: 800; }}
#Title {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 28px; font-weight: 800; }}
#Subtitle {{ color: {t['secondary']}; font-size: 13px; }}
#SectionHeader {{ color: {t['tertiary']}; font-size: 11px; font-weight: 800; padding: 6px 4px 0 4px; }}
#Secondary {{ color: {t['secondary']}; font-size: 12px; }}
#BigValue {{ font-size: 16px; font-weight: 700; }}
#LiveLine {{ font-size: 22px; font-weight: 800; padding: 6px; }}
#Hint {{ background: rgba(139,92,246,0.10); border: 1px solid rgba(139,92,246,0.35); border-radius: 12px;
         padding: 12px 14px; color: #D9CCFF; font-size: 12px; }}

#Card {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 16px; }}
#Card QLabel {{ background: transparent; }}
#Separator {{ background: {t['sep']}; border: none; }}
#Pill {{ background: {t['card']}; border: 1px solid {t['sep']}; border-radius: 14px; }}
#Pill QLabel {{ font-size: 12px; color: {t['secondary']}; background: transparent; }}
#Footer {{ background: {t['panel']}; border-top: 1px solid {t['sep']}; }}
#StreamFrame {{ background: {GRAD}; border-radius: 18px; }}

QPushButton {{ background: {t['card2']}; border: 1px solid {t['sep']}; border-radius: 10px;
              padding: 8px 16px; font-weight: 600; }}
QPushButton:hover {{ background: {t['hover']}; border-color: #3A3A58; }}
QPushButton:pressed {{ background: {t['card']}; }}
QPushButton:disabled {{ color: {t['tertiary']}; background: {t['card']}; }}
QPushButton#Primary {{ background: {GRAD}; color: white; border: none; font-weight: 700; padding: 10px 22px; }}
QPushButton#Primary:hover {{ background: {GRAD_HOVER}; }}
QPushButton#Primary:disabled {{ background: {t['card2']}; color: {t['tertiary']}; }}
QPushButton#Huge {{ background: {GRAD}; color: white; border: none; font-size: 18px; font-weight: 800;
                   padding: 16px; border-radius: 14px; }}
QPushButton#Huge:hover {{ background: {GRAD_HOVER}; }}
QPushButton#HugeStop {{ background: {t['card2']}; color: {t['red']}; border: 1px solid {t['red']};
                       font-size: 18px; font-weight: 800; padding: 16px; border-radius: 14px; }}
QPushButton#Destructive {{ color: {t['red']}; background: transparent; border: 1px solid rgba(244,63,94,0.4); }}
QPushButton#Ghost {{ background: transparent; border: 1px solid {t['sep']}; }}

#Segmented {{ background: {t['seg_bg']}; border: 1px solid {t['sep']}; border-radius: 10px; }}
#Segment {{ background: transparent; border: none; border-radius: 8px; padding: 6px 14px; font-size: 13px;
           color: {t['secondary']}; }}
#Segment:checked {{ background: {t['seg_on']}; color: white; font-weight: 700; }}

QLineEdit, QTextEdit, QPlainTextEdit {{ background: {t['field']}; border: 1px solid {t['sep']};
              border-radius: 10px; padding: 8px 12px; selection-background-color: {t['accent2']}; }}
QLineEdit:focus, QTextEdit:focus {{ border: 1px solid {t['accent']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {t['sep']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {GRAD}; border-radius: 2px; }}
QSlider::add-page:horizontal {{ background: {t['sep']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -7px 0; border-radius: 9px;
              background: white; border: 2px solid {t['accent']}; }}
QToolTip {{ background: {t['card2']}; color: {t['label']}; border: 1px solid {t['sep']}; padding: 6px; }}
QLabel a {{ color: {t['accent']}; }}
"""
