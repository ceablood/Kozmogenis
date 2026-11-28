# -*- coding: utf-8 -*-
"""
YAYA OYUNCU (EVA kıyafetli astronot)
  * Hareket kameraya göredir: W/S ileri-geri, A/D sol-sağ (ya da dokunmatik çubuk); SHIFT koşar.
  * SPACE: zıplama. Mars yerçekimi 3,71 m/s² — aynı sıçrama hızıyla Dünya'dakinin ~2,6 katı yükseğe çıkılır.
  * Çarpışma: dünya ızgarası (yapılar, büyük kayalar). Engelde eksen eksen kayarak ilerler (duvara yapışmaz).
  * Eğim: dik yamaçlarda (≥ ~35°) yavaşlar.
"""
import math

from . import world as Wd

WALK, RUN = 2.4, 5.0
JUMP_V = 2.2          # m/s kalkış hızı -> Mars'ta tepe ≈ v²/2g = 0,65 m (Dünya'da 0,25 m)
RADIUS = 0.35


class Player:
    def __init__(self, world, x=0.0, z=6.0, heading=0.0):
        self.w = world
        self.x, self.z = x, z
        self.y = world.h(x, z)
        self.vy = 0.0
        self.heading = heading
        self.speed = 0.0
        self.state = "idle"
        self.phase = 0.0
        self.on_ground = True
        self.hidden = False            # rover içindeyken görünmez

    def blocked(self, x, z):
        w = self.w
        return (w.is_blocked(x + RADIUS, z) or w.is_blocked(x - RADIUS, z) or
                w.is_blocked(x, z + RADIUS) or w.is_blocked(x, z - RADIUS))

    def move(self, fwd, right, run, cam_fwd, dt):
        """fwd/right: -1..1 girdi; cam_fwd: kameranın yatay ileri yönü (fx, fz)."""
        fx, fz = cam_fwd
        rx, rz = -fz, fx
        dx, dz = fx * fwd + rx * right, fz * fwd + rz * right
        m = math.hypot(dx, dz)
        if m > 1e-3:
            dx, dz = dx / max(1.0, m), dz / max(1.0, m)
            spd = (RUN if run else WALK) * min(1.0, m)
            n = self.w.normal(self.x, self.z)
            if n[1] < 0.82:                         # dik yamaç
                spd *= 0.45
            nx, nz = self.x + dx * spd * dt, self.z + dz * spd * dt
            if not self.blocked(nx, nz):
                self.x, self.z = nx, nz
            elif not self.blocked(nx, self.z):
                self.x = nx
            elif not self.blocked(self.x, nz):
                self.z = nz
            want = math.atan2(dx, dz)
            d = (want - self.heading + math.pi) % math.tau - math.pi
            self.heading += d * min(1.0, dt * 12)
            self.speed = spd
            self.phase += dt * spd * 0.55
            self.state = "walk"
        else:
            self.speed = 0.0
            self.state = "idle"
        self.x = max(-Wd.HALF + 1, min(Wd.HALF - 1, self.x))
        self.z = max(-Wd.HALF + 1, min(Wd.HALF - 1, self.z))
        g = self.w.h(self.x, self.z)
        self.vy -= Wd.GRAV * dt
        self.y += self.vy * dt
        if self.y <= g:
            self.y, self.vy, self.on_ground = g, 0.0, True
        else:
            self.on_ground = self.y - g < 0.05

    def jump(self):
        if self.on_ground:
            self.vy = JUMP_V
            self.on_ground = False
            return True
        return False

    def to_dict(self):
        return {"x": round(self.x, 2), "z": round(self.z, 2), "heading": round(self.heading, 3)}
