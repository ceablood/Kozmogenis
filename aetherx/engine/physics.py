# -*- coding: utf-8 -*-
"""
FİZİK YARDIMCILARI
  RaycastVehicle  — çok tekerlekli araç süspansiyonu: her tekerlek için zemine ışın, yay-sönümleyici kuvveti,
                    sıkışma; gövdenin eğim/yatış açısı ve yük dağılımı. Sürüş modelinin (mars/rover.py) üstüne
                    görsel ve hissedilen gerçekçilik ekler: tümsekte teker iner-kalkar, gövde salınır.
  CharacterBody   — kapsül karakter: yükseklik alanı üstünde kayarak hareket, Mars yerçekimiyle zıplama,
                    eğim sınırı, adım yüksekliği.
  Ballistic       — balistik cisim (fırlatılan numune, dökülen taş): yerçekimi + zemine çarpınca sekme.
  heightfield_ray — yükseklik alanına ışın (kamera ve seçim için), ikili aramayla incelenir.
Mars sabiti: g = 3,71 m/s² (NASA). Hava direnci ince atmosferde ihmal edilebilir; yalnız toz parçacıklarında var.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32
G = 3.71


class Wheel:
    __slots__ = ("local", "rest", "k", "c", "travel", "comp", "vel", "contact", "load")

    def __init__(self, local, rest=0.42, k=38000.0, c=4200.0, travel=0.28):
        self.local = np.asarray(local, F32)
        self.rest, self.k, self.c, self.travel = rest, k, c, travel
        self.comp = 0.0
        self.vel = 0.0
        self.contact = True
        self.load = 0.0


class RaycastVehicle:
    """Gövde dikey hareketi + yalpa/yunuslama; yatay hareket dışarıdan (sürüş modeli) verilir."""

    def __init__(self, wheels, mass=3000.0, inertia=(4200.0, 3600.0)):
        self.wheels = [Wheel(w) for w in wheels]
        self.mass = mass
        self.Ix, self.Iz = inertia               # yunuslama (x ekseni) ve yatış (z ekseni) eylemsizliği
        self.y = 0.0
        self.vy = 0.0
        self.pitch = self.roll = 0.0
        self.wp = self.wr = 0.0                  # açısal hızlar

    def reset(self, ground_y):
        self.y = ground_y + self.wheels[0].rest
        self.vy = 0.0
        self.pitch = self.roll = self.wp = self.wr = 0.0

    def step(self, dt, x, z, heading, ground):
        """ground(x, z) -> yükseklik. Tekerlek başına sıkışma ve gövde durumu günceller."""
        ca, sa = math.cos(heading), math.sin(heading)
        fy = -self.mass * G
        tp = tr = 0.0
        for w in self.wheels:
            lx, lz = float(w.local[0]), float(w.local[2])
            # gövde eğimiyle tekerlek bağlantı noktasının yüksekliği
            mount_y = self.y + lz * math.sin(self.pitch) - lx * math.sin(self.roll)
            wx = x + lx * ca + lz * sa
            wz = z - lx * sa + lz * ca
            g = float(ground(wx, wz))
            dist = mount_y - g
            comp = w.rest - dist
            if comp > 0:
                comp = min(comp, w.travel)
                vel = (comp - w.comp) / max(dt, 1e-4)
                f = max(0.0, w.k * comp + w.c * vel)
                w.contact = True
            else:
                vel = 0.0
                f = 0.0
                comp = max(comp, -0.25)
                w.contact = False
            w.comp, w.vel, w.load = comp, vel, f
            fy += f
            tp += f * lz
            tr -= f * lx
        self.vy += fy / self.mass * dt
        self.vy *= math.exp(-0.5 * dt)
        self.y += self.vy * dt
        self.wp += (tp / self.Ix - self.wp * 3.0) * dt
        self.wr += (tr / self.Iz - self.wr * 3.0) * dt
        self.pitch = M.clamp(self.pitch + self.wp * dt, -0.6, 0.6)
        self.roll = M.clamp(self.roll + self.wr * dt, -0.6, 0.6)
        lowest = min(ground(x, z) + 0.15, self.y)
        if self.y < lowest:                      # aşırı sıkışmada gövde zemine girmez
            self.y = lowest
            self.vy = max(0.0, self.vy)

    def wheel_offsets(self):
        """Animasyon için tekerlek başına dikey kayma (sıkışma)."""
        return [w.comp for w in self.wheels]

    def grounded(self):
        return sum(w.contact for w in self.wheels) >= 3


class CharacterBody:
    def __init__(self, radius=0.35, height=1.8, step=0.35, max_slope_deg=38.0):
        self.r, self.h, self.step = radius, height, step
        self.max_slope = math.cos(math.radians(max_slope_deg))
        self.pos = M.vec3()
        self.vy = 0.0
        self.on_ground = True

    def move(self, dx, dz, dt, ground, normal=None, blocked=None):
        x, y, z = (float(v) for v in self.pos)
        nx, nz = x + dx, z + dz
        if blocked is not None and blocked(nx, nz):
            if not blocked(nx, z):
                nz = z
            elif not blocked(x, nz):
                nx = x
            else:
                nx, nz = x, z
        g_new = float(ground(nx, nz))
        if normal is not None:
            n = normal(nx, nz)
            if n[1] < self.max_slope and g_new > y + 0.05:                     # çok dik yokuş: çıkılmaz
                nx, nz, g_new = x, z, float(ground(x, z))
        if g_new - y > self.step and self.on_ground:                            # basamaktan yüksek engel
            nx, nz, g_new = x, z, float(ground(x, z))
        self.vy -= G * dt
        y += self.vy * dt
        if y <= g_new:
            y, self.vy, self.on_ground = g_new, 0.0, True
        else:
            self.on_ground = y - g_new < 0.05
        self.pos[:] = (nx, y, nz)

    def jump(self, v=2.2):
        if self.on_ground:
            self.vy = v
            self.on_ground = False
            return True
        return False


class Ballistic:
    def __init__(self, pos, vel, radius=0.1, restitution=0.35, friction=0.6):
        self.p = np.asarray(pos, F32).copy()
        self.v = np.asarray(vel, F32).copy()
        self.r, self.e, self.mu = radius, restitution, friction
        self.rest = False

    def step(self, dt, ground, normal):
        if self.rest:
            return
        self.v[1] -= G * dt
        self.p += self.v * dt
        g = float(ground(self.p[0], self.p[2])) + self.r
        if self.p[1] < g:
            self.p[1] = g
            n = np.asarray(normal(self.p[0], self.p[2]), F32)
            vn = float(np.dot(self.v, n))
            if vn < 0:
                vt = self.v - n * vn
                self.v = vt * (1 - self.mu * 0.3) - n * vn * self.e
            if float(np.linalg.norm(self.v)) < 0.08:
                self.rest = True


def heightfield_ray(origin, direction, ground, max_dist=300.0, step=0.5):
    """Işın ile yükseklik alanının ilk kesişimi (uzaklık) ya da None."""
    o = np.asarray(origin, F32)
    d = M.normalize(np.asarray(direction, F32))
    prev_t, prev_above = 0.0, o[1] - ground(o[0], o[2]) > 0
    t = step
    while t < max_dist:
        p = o + d * t
        above = p[1] - ground(p[0], p[2]) > 0
        if above != prev_above:
            lo, hi = prev_t, t
            for _ in range(16):
                mid = (lo + hi) / 2
                q = o + d * mid
                if (q[1] - ground(q[0], q[2]) > 0) == prev_above:
                    lo = mid
                else:
                    hi = mid
            return (lo + hi) / 2
        prev_t, prev_above = t, above
        t += step * (1 + t * 0.02)
    return None
