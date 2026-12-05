# -*- coding: utf-8 -*-
"""
KAMERA YOLU KAYDEDİCİ — anahtar kare kaydı, sabit hızlı oynatma, kare dizisi dışa aktarımı (video için)
Kullanım (konsol):
    rec key            şu anki kamerayı anahtar kare olarak ekle (konum, bakış, görüş açısı, günün saati)
    rec play [sn]      yolu oynat (süre verilmezse 4 m/sn ortalama hızla)
    rec save ad / rec load ad    ~/.aetherx/kamera_yollari/ad.json
    rec export [fps] [sn]        her kareyi sabit zaman adımıyla çizip PNG dizisi yazar (ffmpeg ile videoya
                                 çevrilebilir: ffmpeg -framerate 30 -i kare_%05d.png yol.mp4)
    rec clear
Eğri: MERKEZCİL Catmull–Rom (α = 0,5; Yuksel, Schaefer & Keyser 2011) — düzgün (α = 0) sürüme göre anahtar kareler
düzensiz aralıklıyken ilmek ve sivri uç oluşturmaz. Hız: yay uzunluğuna göre yeniden parametreleme (200 örneklik
tablo) → kamera yol boyunca sabit hızda gider; uçlarda yumuşak hızlanma (smoothstep). Görüş açısı ve günün saati
anahtar kareler arasında aynı parametreyle aradeğerlenir (saat 24'ü sararak).
Dışa aktarım gerçek zamandan bağımsızdır: kare başına sabit dt, zamansal etkiler (TAA/bulanıklık) doğal çalışır.
"""
import json
import math
import os

import numpy as np

F32 = np.float32


def _knots(pts, alpha=0.5):
    t = [0.0]
    for a, b in zip(pts[:-1], pts[1:]):
        t.append(t[-1] + max(float(np.linalg.norm(b - a)) ** alpha, 1e-4))
    return t


def centripetal(p0, p1, p2, p3, u, alpha=0.5):
    """p1–p2 arası nokta, u ∈ [0, 1] (Barry–Goldman piramit biçimi)."""
    t0 = 0.0
    t1 = t0 + max(float(np.linalg.norm(p1 - p0)) ** alpha, 1e-4)
    t2 = t1 + max(float(np.linalg.norm(p2 - p1)) ** alpha, 1e-4)
    t3 = t2 + max(float(np.linalg.norm(p3 - p2)) ** alpha, 1e-4)
    t = t1 + (t2 - t1) * u
    a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
    a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
    a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
    b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
    b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
    return (t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2


class Key:
    __slots__ = ("pos", "look", "fov", "hour")

    def __init__(self, pos, look, fov=58.0, hour=None):
        self.pos = np.asarray(pos, np.float64)
        self.look = np.asarray(look, np.float64)
        self.fov = float(fov)
        self.hour = None if hour is None else float(hour)

    def to_json(self):
        return {"pos": [float(x) for x in self.pos], "look": [float(x) for x in self.look], "fov": self.fov,
                "hour": self.hour}

    @classmethod
    def from_json(cls, d):
        return cls(d["pos"], d["look"], d.get("fov", 58.0), d.get("hour"))


class Spline:
    """Anahtar kareler boyunca merkezcil Catmull–Rom; s ∈ [0, uzunluk] yay uzunluğu ile örneklenir."""

    def __init__(self, keys, samples=200):
        if len(keys) < 2:
            raise ValueError("en az 2 anahtar kare gerekir")
        self.keys = keys
        P = [k.pos for k in keys]
        self.P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]        # uç noktalar yansıtılarak uzatılır
        Lk = [k.look for k in keys]
        self.Lk = [Lk[0] * 2 - Lk[1]] + Lk + [Lk[-1] * 2 - Lk[-2]]
        n = len(keys) - 1
        us = np.linspace(0.0, float(n), samples)
        pts = np.array([self._raw(self.P, u) for u in us])
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        self.table_u = us
        self.table_s = np.concatenate(([0.0], np.cumsum(seg)))
        self.length = float(self.table_s[-1])

    @staticmethod
    def _raw(pts, u):
        n = len(pts) - 3
        i = min(int(u), n - 1)
        f = u - i
        return centripetal(pts[i], pts[i + 1], pts[i + 2], pts[i + 3], f)

    def u_at(self, s):
        return float(np.interp(s, self.table_s, self.table_u))

    def sample(self, s):
        u = self.u_at(s)
        i = min(int(u), len(self.keys) - 2)
        f = u - i
        k0, k1 = self.keys[i], self.keys[i + 1]
        fov = k0.fov + (k1.fov - k0.fov) * f
        hour = None
        if k0.hour is not None and k1.hour is not None:
            d = ((k1.hour - k0.hour + 12.0) % 24.0) - 12.0             # kısa yoldan sar (23 → 1)
            hour = (k0.hour + d * f) % 24.0
        return self._raw(self.P, u), self._raw(self.Lk, u), fov, hour


class Recorder:
    def __init__(self, folder=None):
        self.keys = []
        self.folder = folder
        self.spline = None
        self.playing = False
        self.t = 0.0
        self.duration = 0.0

    def add(self, cam, hour=None):
        self.keys.append(Key(cam.pos, cam.target, cam.fov, hour))
        self.spline = None
        return len(self.keys)

    def clear(self):
        self.keys = []
        self.spline = None
        self.playing = False

    def build(self):
        self.spline = Spline(self.keys)
        return self.spline

    def play(self, duration=None, speed=4.0):
        sp = self.build()
        self.duration = float(duration) if duration else max(2.0, sp.length / speed)
        self.t = 0.0
        self.playing = True
        return self.duration

    def at(self, t):
        """t sn'deki (konum, bakış, fov, saat) — uçlarda yumuşak hızlanma."""
        sp = self.spline or self.build()
        u = min(1.0, max(0.0, t / max(self.duration, 1e-6)))
        u = u * u * (3.0 - 2.0 * u)
        return sp.sample(u * sp.length)

    def update(self, dt, cam):
        """Oynatma sürerken kamerayı sürer; bitince False."""
        if not self.playing:
            return False
        self.t += dt
        pos, look, fov, hour = self.at(self.t)
        cam.pos = pos.astype(F32)
        cam.target = look.astype(F32)
        cam.fov = fov
        self.hour = hour
        if self.t >= self.duration:
            self.playing = False
        return True

    # ------------------------------------------------------------ dosya
    def _path(self, name):
        safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_") or "yol"
        return os.path.join(self.folder or ".", safe + ".json")

    def save(self, name):
        os.makedirs(self.folder or ".", exist_ok=True)
        p = self._path(name)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "keys": [k.to_json() for k in self.keys]}, f, ensure_ascii=False, indent=1)
        return p

    def load(self, name):
        with open(self._path(name), encoding="utf-8") as f:
            d = json.load(f)
        self.keys = [Key.from_json(k) for k in d.get("keys", [])]
        self.spline = None
        return len(self.keys)

    # ------------------------------------------------------------ dışa aktarım
    def export_frames(self, view, folder, fps=30, duration=None, size=(1280, 720)):
        """Yolu sabit zaman adımıyla çizip PNG dizisi yazar. Döndürür: kare sayısı."""
        import pygame
        self.play(duration)
        ctx = view.ctx
        tex = ctx.texture(size, 4)
        fb = ctx.framebuffer(color_attachments=[tex])
        os.makedirs(folder, exist_ok=True)
        n = int(math.ceil(self.duration * fps)) + 1
        dt = 1.0 / fps
        saved_hour = view.hour_override
        try:
            for i in range(n):
                pos, look, fov, hour = self.at(i * dt)
                if hour is not None:
                    view.hour_override = hour
                view.sync(dt)
                view.cam.pos, view.cam.target, view.cam.fov = pos.astype(F32), look.astype(F32), fov
                view.r.render(view.scene, view.cam, fb, size)
                img = np.frombuffer(tex.read(components=3), np.uint8).reshape(size[1], size[0], 3)[::-1]
                surf = pygame.image.frombuffer(np.ascontiguousarray(img).tobytes(), size, "RGB")
                pygame.image.save(surf, os.path.join(folder, f"kare_{i:05d}.png"))
        finally:
            view.hour_override = saved_hour
            fb.release()
            tex.release()
            self.playing = False
        return n
