# -*- coding: utf-8 -*-
"""
Modül kaydı ve hata yalıtımı. Her oyun modülü (API, bulut, görevler, NPC'ler, rover…) buraya kaydolur:
  modules.register("api", api_manager)       # nesnenin update(dt) yöntemi her karede korumalı çağrılır
Bir modül hata verirse günlüğe yazılır; art arda MAX_FAILS hata verirse kapatılır ve durum ekranında
"devre dışı" görünür. Oyunun kalanı çalışmaya devam eder.
"""
import time

from . import log

MAX_FAILS = 5


class Module:
    def __init__(self, name, obj):
        self.name, self.obj = name, obj
        self.fails = 0
        self.enabled = True
        self.last_error = ""
        self.ms = 0.0            # son update süresi (performans)


REG = {}


def register(name, obj):
    REG[name] = Module(name, obj)
    log.info("modules", f"{name} kaydedildi")
    return obj


def get(name):
    m = REG.get(name)
    return m.obj if m and m.enabled else None


def safe(name, fn, *a, default=None, **kw):
    """Herhangi bir modül çağrısını korur: hata -> günlük + varsayılan değer."""
    m = REG.get(name)
    if m is not None and not m.enabled:
        return default
    try:
        r = fn(*a, **kw)
        if m is not None:
            m.fails = 0
        return r
    except Exception as ex:
        log.error(name, f"{getattr(fn, '__name__', 'çağrı')}: {ex}", ex)
        if m is not None:
            m.fails += 1
            m.last_error = str(ex)[:200]
            if m.fails >= MAX_FAILS:
                m.enabled = False
                log.error(name, f"art arda {MAX_FAILS} hata: modül devre dışı bırakıldı")
        return default


def update_all(dt):
    for m in list(REG.values()):
        up = getattr(m.obj, "update", None)
        if m.enabled and up is not None:
            t0 = time.perf_counter()
            safe(m.name, up, dt)
            m.ms = (time.perf_counter() - t0) * 1000.0


def status():
    return [(m.name, m.enabled, m.fails, m.last_error, m.ms) for m in REG.values()]


def reset():
    REG.clear()
