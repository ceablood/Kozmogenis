# -*- coding: utf-8 -*-
"""
Olay yolu. Modüller birbirini doğrudan çağırmaz; olay yayınlar ve abone olur:
  events.on("mission.completed", fn)   events.emit("mission.completed", id="m1")
Bir abone hata verirse günlüğe yazılır, öteki aboneler yine çalışır, oyun çökmez.
Olaylar sıraya alınıp kare sonunda dağıtılabilir (emit_later) — arka plan iş parçacıklarından güvenli yayın için.
"""
import threading
from collections import deque

from . import log


class Events:
    def __init__(self):
        self.subs = {}
        self.queue = deque()
        self.lock = threading.Lock()
        self.history = deque(maxlen=200)

    def on(self, name, fn):
        self.subs.setdefault(name, []).append(fn)
        return fn

    def off(self, name, fn):
        if fn in self.subs.get(name, []):
            self.subs[name].remove(fn)

    def emit(self, name, **data):
        ev = dict(data, name=name)
        self.history.append(ev)
        for fn in list(self.subs.get(name, ())) + list(self.subs.get("*", ())):
            try:
                fn(ev)
            except Exception as ex:                 # bir abonenin hatası ötekileri durdurmaz
                log.error("events", f"'{name}' abonesi hata verdi: {ex}", ex)
        return ev

    def emit_later(self, name, **data):
        """İş parçacığından güvenli: olay ana döngüde (pump) dağıtılır."""
        with self.lock:
            self.queue.append((name, data))

    def pump(self, limit=64):
        n = 0
        while self.queue and n < limit:
            with self.lock:
                name, data = self.queue.popleft()
            self.emit(name, **data)
            n += 1
        return n


EVENTS = Events()
on, off, emit, emit_later, pump = EVENTS.on, EVENTS.off, EVENTS.emit, EVENTS.emit_later, EVENTS.pump
