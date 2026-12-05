# -*- coding: utf-8 -*-
"""
SİNEMATİK KAMERA VE FOTOĞRAF KİPİ
  * CameraPath: Catmull-Rom eğrisi üzerinde konum + bakış noktası anahtar kareleri, yumuşak hızlanma/yavaşlama
    (ease-in-out), toplam süre. Mars'a ilk girişte koloni üzerinden 22 sn'lik tanıtım uçuşu (atlanabilir).
  * PhotoMode: oyun durur (oyun saati akmaz), serbest kamera (WASD + Q/E yükseklik, fare ile bakış),
    görüş açısı, pozlama, alan derinliği (odak + diyafram), günün saati kaydırıcı, arayüz gizleme,
    PNG kaydı (~/.aetherx/fotograflar/). Gerçek bir Mars gezgini kamerası gibi isteğe bağlı "Mastcam" kırpması.
"""
import math
import os
import time

import numpy as np

from . import glmath as M

F32 = np.float32


def catmull_rom(p0, p1, p2, p3, t):
    t2, t3 = t * t, t * t * t
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)


def ease_in_out(t):
    return t * t * (3 - 2 * t)


class CameraPath:
    def __init__(self, keys, duration):
        """keys: [((x, y, z) konum, (x, y, z) bakış)] — en az 2."""
        self.pos = [np.asarray(k[0], F32) for k in keys]
        self.look = [np.asarray(k[1], F32) for k in keys]
        self.duration = duration
        self.t = 0.0
        self.done = False

    def _sample(self, pts, u):
        n = len(pts) - 1
        x = min(n - 1e-6, max(0.0, u * n))
        i = int(x)
        f = x - i
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[min(n, i + 1)]
        p3 = pts[min(n, i + 2)]
        return catmull_rom(p0, p1, p2, p3, f)

    def update(self, dt):
        self.t += dt
        if self.t >= self.duration:
            self.done = True
        u = ease_in_out(min(1.0, self.t / self.duration))
        return self._sample(self.pos, u), self._sample(self.look, u)

    def skip(self):
        self.t = self.duration
        self.done = True


def colony_flyover(world):
    """Kolonnin üzerinden geçen tanıtım uçuşu: rampa -> kubbeler -> enerji -> hangar -> oyuncunun yanı."""
    pad = world.structure("pad")
    keys = [
        ((80.0, 38.0, -110.0), (0.0, 4.0, -40.0)),
        ((30.0, 22.0, -70.0), (pad["x"], 8.0, pad["z"])),
        ((-30.0, 16.0, -30.0), (-18.0, 3.0, 0.0)),
        ((-40.0, 12.0, 25.0), (0.0, 2.0, 0.0)),
        ((20.0, 9.0, 32.0), (28.0, 2.0, 9.0)),
        ((12.0, 5.0, 20.0), (0.0, 1.5, 8.0)),
    ]
    return CameraPath(keys, 22.0)


class PhotoMode:
    def __init__(self):
        self.active = False
        self.pos = M.vec3()
        self.yaw = 0.0
        self.pitch = 0.0
        self.fov = 55.0
        self.exposure = 0.0                    # EV kaydırma
        self.focus = 12.0
        self.aperture = 0.0                    # 0: alan derinliği kapalı
        self.hide_ui = True
        self.hour = None                       # None: oyun saati
        self.mastcam = False
        self.saved = []

    def enter(self, cam):
        self.active = True
        self.pos = np.asarray(cam.pos, F32).copy()
        f = cam.forward
        self.yaw = math.atan2(f[0], -f[2])
        self.pitch = math.asin(max(-1.0, min(1.0, float(f[1]))))
        self.fov = cam.fov

    def exit(self):
        self.active = False
        self.hour = None

    def look(self, dx, dy):
        self.yaw += dx * 0.004
        self.pitch = max(-1.45, min(1.45, self.pitch - dy * 0.004))

    def forward(self):
        return np.array((math.sin(self.yaw) * math.cos(self.pitch), math.sin(self.pitch),
                         -math.cos(self.yaw) * math.cos(self.pitch)), F32)

    def move(self, fwd, right, up, dt, fast=False, ground=None):
        sp = (14.0 if fast else 4.0) * dt
        f = self.forward()
        r = M.normalize(np.cross(f, (0, 1, 0)))
        self.pos = self.pos + f * fwd * sp + r * right * sp + np.array((0, up * sp, 0), F32)
        if ground is not None:
            self.pos[1] = max(self.pos[1], ground(float(self.pos[0]), float(self.pos[2])) + 0.3)

    def apply(self, cam):
        cam.pos = self.pos.copy()
        cam.target = self.pos + self.forward() * 10.0
        cam.fov = self.fov

    def save(self, pixels_rgb, size, folder):
        """(h, w, 3) uint8 piksel dizisini PNG olarak kaydeder; yol döner."""
        import pygame
        os.makedirs(folder, exist_ok=True)
        name = time.strftime("mars_%Y%m%d_%H%M%S.png")
        path = os.path.join(folder, name)
        surf = pygame.surfarray.make_surface(np.ascontiguousarray(pixels_rgb.swapaxes(0, 1)))
        pygame.image.save(surf, path)
        self.saved.append(path)
        return path
