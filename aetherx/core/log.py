# -*- coding: utf-8 -*-
"""Hata ve olay günlüğü. Bellekte son 400 kayıt; masaüstünde ~/.aetherx/gunluk.txt (en çok ~256 KB, sonra döner)."""
import sys
import time
import traceback
from collections import deque

from ..config import SAVE_DIR

WEB = sys.platform == "emscripten"
LOG_FILE = SAVE_DIR / "gunluk.txt"
MAX_BYTES = 256 * 1024
RING = deque(maxlen=400)
COUNTS = {"info": 0, "warn": 0, "error": 0}


def _write(line):
    if WEB:
        return
    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > MAX_BYTES:
            LOG_FILE.replace(LOG_FILE.with_suffix(".eski.txt"))
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def log(level, module, msg, exc=None):
    rec = {"t": time.time(), "level": level, "module": module, "msg": str(msg)[:500]}
    if exc is not None:
        rec["trace"] = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-1500:]
    RING.append(rec)
    COUNTS[level] = COUNTS.get(level, 0) + 1
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{level.upper()}] {module}: {rec['msg']}"
    if rec.get("trace"):
        line += "\n" + rec["trace"]
    _write(line)
    return rec


def info(module, msg):
    return log("info", module, msg)


def warn(module, msg, exc=None):
    return log("warn", module, msg, exc)


def error(module, msg, exc=None):
    return log("error", module, msg, exc)


def recent(level=None, n=20):
    out = [r for r in RING if level is None or r["level"] == level]
    return out[-n:]
