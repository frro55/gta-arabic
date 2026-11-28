"""Load/save config.json next to the app (or the .exe)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"

REGION_NAMES = {"dialogue": "الحوار", "notification": "الإشعارات", "phone": "الجوال"}

DEFAULTS: dict = {
    "tv_ip": "",
    "tv_port": 8765,
    "window_title": "PS Remote Play",
    "remoteplay_path": r"C:\Program Files (x86)\Sony\PS Remote Play\RemotePlay.exe",
    "fps": 3,
    "live_tv_preview": False,
    "ocr": {"mode": "auto", "bright_min": 185},
    "translator": {"backend": "google", "gemini_key": "", "gemini_model": ""},
    # Per region:
    #   rect    = where the English text is read from (relative to the Remote Play picture)
    #   display = where/how the Arabic is drawn on the TV (relative rect + style)
    "regions": {
        "dialogue": {
            "enabled": True,
            "rect": [0.15, 0.78, 0.70, 0.16],
            "display": {"rect": [0.15, 0.78, 0.70, 0.16], "fontSize": 32, "color": "#FFFFFF",
                        "bgColor": "#000000", "bgOpacity": 0.6},
        },
        "notification": {
            "enabled": True,
            "rect": [0.62, 0.05, 0.35, 0.22],
            "display": {"rect": [0.62, 0.05, 0.35, 0.22], "fontSize": 24, "color": "#FFFFFF",
                        "bgColor": "#000000", "bgOpacity": 0.6},
        },
        "phone": {
            "enabled": True,
            "rect": [0.62, 0.30, 0.24, 0.55],
            "display": {"rect": [0.62, 0.30, 0.24, 0.55], "fontSize": 26, "color": "#FFFFFF",
                        "bgColor": "#000000", "bgOpacity": 0.85},
        },
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    try:
        cfg = _merge(DEFAULTS, json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        cfg = copy.deepcopy(DEFAULTS)
    cfg.pop("style", None)  # old global style (milestone 1)
    return cfg


def save(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def default_display(region: str) -> dict:
    return copy.deepcopy(DEFAULTS["regions"][region]["display"])


def update_message(cfg: dict, region: str, text: str) -> dict:
    d = cfg["regions"][region]["display"]
    return {
        "type": "update",
        "region": region,
        "text": text,
        "rect": d["rect"],
        "style": {k: d[k] for k in ("fontSize", "bgOpacity", "color", "bgColor")},
    }
