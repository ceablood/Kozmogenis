# -*- coding: utf-8 -*-
"""
KOZMOGENİS SES YÖNETİCİSİ (kategori + konum katmanı; ses üretimi audio.py'de)
Kategoriler ve ayarlardaki düzey anahtarı:
  ambient (amb) · vehicle (vehicle) · npc (npc) · interaction (sfx) · alert (alert) · music (music) · ui (ui) · voice (voice)
Kurallar:
  * Konumlu sesler dinleyiciye (oyuncu/kamera) göre kısılır ve sağ-sol kanala dağıtılır; MAX_DIST'ten uzakta hiç
    çalınmaz (gereksiz kaynak açılmaz).
  * Aynı anahtar (ör. "npc3.work") bekleme süresi dolmadan tekrar çalmaz; kategori başına eşzamanlı ses sınırı vardır.
  * Döngüler (rover motoru, roket) her karede "istenir"; istenmeyen döngü yumuşakça kapanır ve kanalı bırakılır.
  * Oyun mantığına bağlı değildir: olay yolundaki olayları dinler (rover.crash, mission.completed, …).
Gerçek bilgi: Mars'ın ince atmosferinde ses daha zayıf ve kısa menzilli yayılır; ses hızı ~240 m/s'dir
(NASA Perseverance mikrofon kayıtları). Bu yüzden dış mekânda uzaklıkla kısılma Dünya'dakinden daha güçlü ayarlanmıştır.
"""
import math
import time

from .core import events, log
from .engine.acoustics import Propagation, RetardedSource, spreading_gain

CATS = {"ambient": "amb", "vehicle": "vehicle", "npc": "npc", "interaction": "sfx", "alert": "alert", "music": "music",
        "ui": "ui", "voice": "voice"}
LIMIT = {"npc": 3, "interaction": 4, "alert": 2, "vehicle": 3, "ambient": 2}
MAX_DIST = 40.0
REF_DIST = 6.0


class SoundSystem:
    def __init__(self, audio):
        self.audio = audio
        self.listener = (0.0, 0.0, 0.0)          # x, z, yaw (kameranın baktığı yön açısı)
        self.last = {}
        self.active = {}                          # kategori -> [kanal]
        self.loops = {}                           # anahtar -> {"ch", "want", "vol", "pos", "cat"}
        self.stats = {"played": 0, "skipped_far": 0, "skipped_repeat": 0, "skipped_limit": 0}
        self._subs = []
        self.prop = Propagation()                 # ses ~240 m/s: uzak olaylar gecikmeyle duyulur (engine/acoustics.py)
        self.rocket_src = RetardedSource()
        self.pad = None                            # (x, z) — kalkış sesinin gecikmesi için
        self.bind()

    # ------------------------------------------------------------ düzeyler
    def level(self, cat):
        from . import settings as SET
        a = SET.get("audio")
        if not a.get("enabled", True):
            return 0.0
        return float(a.get(CATS.get(cat, "sfx"), 0.8)) * float(a.get("master", 1.0))

    def set_listener(self, x, z, yaw):
        self.listener = (x, z, yaw)

    def spatial(self, pos):
        """(kazanç, sol, sağ) ya da uzaksa None."""
        if pos is None:
            return 1.0, 1.0, 1.0
        lx, lz, yaw = self.listener
        dx, dz = pos[0] - lx, pos[1] - lz
        d = math.hypot(dx, dz)
        if d > MAX_DIST:
            return None
        g = 1.0 / (1.0 + (d / REF_DIST) ** 2)
        # kameranın sağ vektörü: forward = (-sin yaw, -cos yaw) -> right = (cos yaw, -sin yaw)·(-1)
        rx, rz = -math.cos(yaw), math.sin(yaw)
        pan = 0.0 if d < 0.5 else max(-1.0, min(1.0, (dx * rx + dz * rz) / d))
        return g, min(1.0, 1.0 - pan * 0.7), min(1.0, 1.0 + pan * 0.7)

    # ------------------------------------------------------------ tek seferlik
    def play(self, cat, name, pos=None, vol=1.0, key=None, cooldown=0.25, from_pos=None):
        """from_pos: sesin çıktığı yer (x, z) — verilirse ses, uzaklık / ses hızı kadar sonra çalar."""
        if from_pos is not None:
            lx, lz, _ = self.listener
            d = math.hypot(from_pos[0] - lx, from_pos[1] - lz)
            self.prop.schedule(d, lambda: self.play(cat, name, pos, vol, key, cooldown))
            return None
        au = self.audio
        if not (au.ok and au.enabled):
            return None
        now = time.monotonic()
        k = key or f"{cat}.{name}"
        if now - self.last.get(k, -99) < cooldown:
            self.stats["skipped_repeat"] += 1
            return None
        sp = self.spatial(pos)
        if sp is None:
            self.stats["skipped_far"] += 1
            return None
        chs = [c for c in self.active.get(cat, []) if c.get_busy()]
        if len(chs) >= LIMIT.get(cat, 6):
            self.stats["skipped_limit"] += 1
            return None
        s = au._get(name)
        if not s:
            return None
        ch = s.play()
        if not ch:
            return None
        g, l, r = sp
        v = max(0.0, min(1.0, vol * g * self.level(cat)))
        ch.set_volume(v * l, v * r)
        chs.append(ch)
        self.active[cat] = chs
        self.last[k] = now
        self.stats["played"] += 1
        return ch

    # ------------------------------------------------------------ döngüler
    def loop(self, key, cat, name, pos=None, vol=1.0):
        """Her karede çağrılır; çağrılmayan döngü update() içinde kapanır."""
        L = self.loops.get(key)
        if L is None:
            au = self.audio
            if not (au.ok and au.enabled):
                return
            s = au._get(name)
            if not s:
                return
            ch = s.play(loops=-1, fade_ms=300)
            if not ch:
                return
            L = self.loops[key] = {"ch": ch, "cat": cat}
        L.update(want=True, vol=vol, pos=pos)

    def update(self, dt):
        self.prop.update(dt)
        for key, L in list(self.loops.items()):
            ch = L["ch"]
            sp = self.spatial(L.get("pos")) if L.get("want") else None
            if sp is None:
                ch.fadeout(400)
                del self.loops[key]
                continue
            g, l, r = sp
            v = max(0.0, min(1.0, L["vol"] * g * self.level(L["cat"])))
            ch.set_volume(v * l, v * r)
            L["want"] = False

    def rocket(self, t, alt, vol=0.9):
        """Uçan roketin döngüsü: dinleyici, roketin t_e anındaki sesini duyar (gecikmeli zaman, acoustics.py)."""
        if self.pad is None:
            return self.loop("rocket", "vehicle", "engine", None, vol)
        self.rocket_src.record(t, (self.pad[0], alt, self.pad[1]))
        lx, lz, _ = self.listener
        h = self.rocket_src.heard(t, (lx, 0.0, lz))
        if h is None:
            return None                              # kalkış sesi henüz ulaşmadı
        _te, r = h
        return self.loop("rocket", "vehicle", "engine", None, vol * max(0.15, spreading_gain(r, 150.0)))

    def stop_all(self):
        for L in self.loops.values():
            L["ch"].fadeout(300)
        self.loops.clear()

    # ------------------------------------------------------------ olaylar
    def bind(self):
        def on(name, fn):
            self._subs.append((name, events.on(name, fn)))
        on("rover.crash", lambda ev: self.play("vehicle", "hit", None, min(1.0, ev.get("speed", 3) / 6)))
        on("rover.entered", lambda ev: self.play("vehicle", "clunk", None, 0.8))
        on("rover.exited", lambda ev: self.play("vehicle", "clunk", None, 0.6))
        on("rover.battery_empty", lambda ev: self.play("alert", "alarm", None, 0.8, cooldown=6))
        on("mars.sample", lambda ev: self.play("interaction", "pickup", None, 0.8))
        on("mars.analyzed", lambda ev: self.play("interaction", "coin", None, 0.8))
        on("mission.accepted", lambda ev: self.play("interaction", "ping", None, 0.7))
        on("mission.completed", lambda ev: self.play("interaction", "levelup", None, 0.9))
        on("rocket.countdown", lambda ev: self.play("alert", "beep", None, 0.8))
        on("rocket.liftoff", lambda ev: self.play("vehicle", "launch", None, 1.0, from_pos=self.pad))
        on("rocket.failed", lambda ev: self.play("alert", "fail", None, 0.9))
        on("rocket.launched", lambda ev: self.play("interaction", "success", None, 0.9))
        on("mars.rescued", lambda ev: self.play("alert", "alarm", None, 0.9))

    def close(self):
        for n, fn in self._subs:
            events.off(n, fn)
        self._subs = []
        self.stop_all()


SOUND = None


def get(audio=None):
    global SOUND
    if SOUND is None and audio is not None:
        try:
            SOUND = SoundSystem(audio)
        except Exception as ex:
            log.error("sound", f"ses yöneticisi kurulamadı: {ex}", ex)
    return SOUND
