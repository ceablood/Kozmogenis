# -*- coding: utf-8 -*-
"""
CANLI SAHNE ÖĞELERİ
  * Güneş izleyici paneller: tek eksenli izleyici (gerçek güneş tarlalarındaki gibi) panelleri güneşin yüksekliğine
    göre eğer; gece yatay "saklama" konumuna döner.
  * İletişim çanağı: Dünya'yı izler gibi yavaşça yön değiştirir (gerçekte Dünya, Mars göğünde güneşe yakın bir
    "akşam/sabah yıldızı"dır; burada sadeleştirilmiş yavaş tarama).
  * Hangar kapısı: rover ya da oyuncu 9 m'ye yaklaşınca yukarı kayar, uzaklaşınca iner.
  * İşaret ışıkları: 1,2 sn aralıkla yanıp söner (ışıma çarpanı: MeshRenderer.params[3]).
  * Keşif dronu: rampadan kalkar, koloni çevresinde rotayı izler (5–12 m irtifa, ~5 m/s), iner, şarj olur.
    Kalkış ve inişte toz kaldırır. Ingenuity 2021–2024'te Mars'ta 72 uçuş yaptı (NASA/JPL).
"""
import math
import random

import numpy as np

from . import glmath as M
from .scene import MeshRenderer

F32 = np.float32


def _named(root, *names):
    out = []
    for n in root.walk():
        if n.name in names:
            out.append(n)
    return out


class Props:
    def __init__(self, view):
        self.v = view
        root = view.scene.root
        self.trackers = [(n, n.pos.copy()) for n in _named(root, "izleyici_panel", "izleyici_cerceve")]
        self.dishes = _named(root, "canak", "canak_besleme")
        self.doors = [(n, n.pos.copy()) for n in _named(root, "hangar_kapisi")]
        self.beacons = []
        for n in _named(root, "isaret"):
            for c in n.components:
                if isinstance(c, MeshRenderer):
                    self.beacons.append(c)
        self.t = 0.0
        self.door_open = 0.0
        self.drone = Drone(view)

    def update(self, dt, env, focus_positions):
        self.t += dt
        # güneş izleyici: panel normali güneşe dönük eğim (yükseklik açısı); gece yatay
        elev = math.asin(max(-1.0, min(1.0, float(env.sun_dir[1]))))
        tilt = -(math.pi / 2 - max(0.15, elev)) if env.day > 0.05 else 0.0
        az = math.atan2(float(env.sun_dir[0]), float(env.sun_dir[2]))
        for node, base in self.trackers:
            extra = -math.pi / 2 if node.name == "izleyici_cerceve" else 0.0
            q = M.quat_mul(M.quat_axis((0, 1, 0), az), M.quat_axis((1, 0, 0), tilt * 0.8 + extra))
            node.rot[:] = q
            node.mark()
        for node in self.dishes:
            node.rot[:] = M.quat_axis((0, 1, 0), math.sin(self.t * 0.05) * 1.2 + 0.4)
            node.mark()
        # hangar kapısı
        want = 0.0
        for node, base in self.doors:
            wp = node.parent.world_pos if node.parent is not None else node.world_pos
            for p in focus_positions:
                if math.hypot(p[0] - float(wp[0]), p[2] - float(wp[2])) < 12.0:
                    want = 1.0
            self.door_open += (want - self.door_open) * min(1.0, dt * 1.2)
            node.pos[:] = (base[0], base[1] + self.door_open * 4.0, base[2])
            node.mark()
        on = (self.t % 1.2) < 0.35
        for c in self.beacons:
            c.params = (1.0, 1.0, 1.0, 1.0 if on else 0.08)
        self.drone.update(dt)


class Drone:
    """Basit uçuş otomatı: bekle -> kalk -> rota -> in -> şarj."""

    def __init__(self, view):
        from . import models as MD
        self.v = view
        w = view.world
        pad = w.structure("pad")
        self.home = np.array((pad["x"] + 5.0, 0.0, pad["z"] + 5.0), F32)
        self.home[1] = w.h(float(self.home[0]), float(self.home[2])) + 0.36
        self.node = MD.instantiate(MD.drone(), view.res, view.L, view.scene.root, tuple(self.home))
        self.rotors = [n for n in self.node.children if n.name in ("rotor_ust", "rotor_alt")]
        self.pos = self.home.copy()
        self.vel = np.zeros(3, F32)
        self.state = "charge"
        self.timer = 12.0
        self.route = []
        self.spin = 0.0
        self.rpm = 0.0
        self.rng = random.Random(4)
        self.flights = 0

    def _plan(self):
        w = self.v.world
        pts = []
        for s in self.rng.sample(w.structures, 4) + self.rng.sample(w.zones, 1):
            x, z = s["x"], s["z"]
            pts.append(np.array((x + self.rng.uniform(-6, 6), w.h(x, z) + self.rng.uniform(6, 12), z + self.rng.uniform(-6, 6)), F32))
        pts.append(self.home + np.array((0, 6, 0), F32))
        self.route = pts

    def update(self, dt):
        p = self.v.particles
        target_rpm = 0.0
        if self.state == "charge":
            self.timer -= dt
            if self.timer <= 0:
                self.state = "takeoff"
                self._plan()
        elif self.state == "takeoff":
            target_rpm = 1.0
            self.pos[1] += 1.6 * dt
            if self.pos[1] > self.home[1] + 5:
                self.state = "cruise"
        elif self.state == "cruise":
            target_rpm = 1.0
            if not self.route:
                self.state = "land"
            else:
                tgt = self.route[0]
                d = tgt - self.pos
                dist = float(np.linalg.norm(d))
                if dist < 1.0:
                    self.route.pop(0)
                else:
                    want = d / dist * min(5.0, dist)
                    self.vel += (want - self.vel) * min(1.0, dt * 1.5)
                    self.pos += self.vel * dt
                    ground = self.v.world.h(float(self.pos[0]), float(self.pos[2]))
                    self.pos[1] = max(self.pos[1], ground + 3.0)
        elif self.state == "land":
            target_rpm = 0.8
            d = self.home - self.pos
            d[1] = 0.0
            self.pos += d * min(1.0, dt * 0.8)
            self.pos[1] = max(self.home[1], self.pos[1] - 1.2 * dt)
            if self.pos[1] <= self.home[1] + 0.01 and float(np.linalg.norm(d)) < 0.2:
                self.state, self.timer = "charge", self.rng.uniform(25, 60)
                self.flights += 1
        self.rpm += (target_rpm - self.rpm) * min(1.0, dt * 2.0)
        self.spin += self.rpm * 40.0 * dt                  # ~2.400 dev/dk; görüntüde bulanık algılanacak hız
        for i, n in enumerate(self.rotors):
            n.rot[:] = M.quat_axis((0, 1, 0), self.spin * (1 if i else -1))       # eş eksenli: zıt yönler
            n.mark()
        tilt = M.quat_mul(M.quat_axis((1, 0, 0), float(self.vel[2]) * 0.04), M.quat_axis((0, 0, 1), -float(self.vel[0]) * 0.04))
        self.node.set_pos(*self.pos)
        self.node.set_rot(tilt)
        alt = float(self.pos[1]) - self.v.world.h(float(self.pos[0]), float(self.pos[2]))
        if self.rpm > 0.3 and alt < 3.0 and p is not None and self.rng.random() < 0.6:
            g = self.pos.copy()
            g[1] -= alt - 0.1
            ang = self.rng.uniform(0, math.tau)
            vel = np.array((math.cos(ang) * 3, 0.4, math.sin(ang) * 3), F32)
            p.dust.emit(1, g, vel, 1.6, 0.15, 1.2, (0.72, 0.5, 0.33, 0.3), 4, drag=1.0, grav=0.05, rng=p.rng)
