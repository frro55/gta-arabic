"""Load/save config.json next to the app (or the .exe)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULTS: dict = {
    "tv_ip": "",
    "tv_port": 8765,
    "window_title": "chiaki-ng",
    "chiaki_path": r"C:\Program Files\chiaki-ng\chiaki.exe",
    "fps": 3,
    "style": {"fontSize": 32, "bgOpacity": 0.6, "color": "#FFFFFF"},
    # Relative (0..1) rects [x, y, w, h] of the Remote Play window / TV screen.
    "regions": {
        "dialogue": {"enabled": True, "rect": [0.15, 0.78, 0.70, 0.16]},
        "notification": {"enabled": True, "rect": [0.62, 0.05, 0.35, 0.22]},
        "phone": {"enabled": True, "rect": [0.62, 0.30, 0.24, 0.55]},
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
        return _merge(DEFAULTS, json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return copy.deepcopy(DEFAULTS)


def save(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
