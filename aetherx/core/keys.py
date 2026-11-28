# -*- coding: utf-8 -*-
"""
API anahtarları. Hiçbir anahtar oyun dosyalarında ya da depoda bulunmaz.
Sıra: ortam değişkeni (AETHERX_KEY_<AD>) -> oyuncunun cihazındaki ~/.aetherx/anahtarlar.json.
Dosya yalnız sahibinin okuyabileceği izinle (0600) yazılır. Günlüğe ve ekrana anahtarın kendisi değil yalnız
son 4 karakteri yazılır (mask).
"""
import json
import os
import sys

from ..config import SAVE_DIR

KEY_FILE = SAVE_DIR / "anahtarlar.json"
WEB = sys.platform == "emscripten"


def _load():
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def get(name):
    v = os.environ.get("AETHERX_KEY_" + name.upper())
    if v:
        return v.strip()
    v = _load().get(name)
    return v.strip() if isinstance(v, str) and v.strip() else None


def put(name, value):
    d = _load()
    if value:
        d[name] = value.strip()
    else:
        d.pop(name, None)
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = KEY_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    tmp.replace(KEY_FILE)


def mask(value):
    if not value:
        return ""
    return "•" * 6 + value[-4:]
