# -*- coding: utf-8 -*-
"""
KAMERA
Perspektif kamera + iki denetleyici:
  * OrbitController: hedef etrafında yörünge (üçüncü şahıs takip): yaw/pitch/uzaklık, yumuşak sönüm, çarpışma
    sorgusu (kamera ile hedef arasında engel varsa yaklaşır), zemin altına inmeme.
  * ChaseController: araç takibi (hıza göre uzaklık ve FOV, yön gecikmesi), kokpit modu.
Kamera titreşimi (sarsıntı) perlin benzeri düşük frekanslı gürültüyle; sarsıntı ayarına bağlıdır.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32


class Camera:
    def __init__(self, fov=55.0, near=0.1, far=1200.0):
        self.fov, self.near, self.far = fov, near, far
        self.pos = M.vec3(0, 2, 6)
        self.target = M.vec3(0, 1, 0)
        self.up = M.vec3(0, 1, 0)
        self.aspect = 16 / 9
        self.shake = 0.0
        self.t = 0.0
        self.jitter = (0.0, 0.0)            # TAA alt piksel titreşimi (piksel/çözünürlük)

    @property
    def view(self):
        eye, tgt = self.pos, self.target
        if self.shake > 1e-3:
            k = self.shake
            off = np.array((math.sin(self.t * 37.1) + 0.5 * math.sin(self.t * 91.7),
                            math.sin(self.t * 43.3 + 1.0), math.sin(self.t * 29.9 + 2.0)), F32) * 0.06 * k
            eye, tgt = eye + off, tgt + off * 0.4
        return M.look_at(eye, tgt, self.up)

    @property
    def proj(self):
        p = M.perspective(self.fov, self.aspect, self.near, self.far)
        if self.jitter != (0.0, 0.0):
            p = p.copy()
            p[0, 2] += self.jitter[0]
            p[1, 2] += self.jitter[1]
        return p

    def matrices(self):
        v, p = self.view, self.proj
        vp = p @ v
        return v, p, vp, M.inverse(vp)

    @property
    def forward(self):
        return M.normalize(self.target - self.pos)

    @property
    def right(self):
        return M.normalize(M.cross(self.forward, self.up))

    def update(self, dt):
        self.t += dt
        self.shake = max(0.0, self.shake - dt * 1.6)

    def add_shake(self, k):
        self.shake = min(1.5, self.shake + k)

    def ray(self, sx, sy, w, h):
        """Ekran pikselinden dünya ışını (seçim, etkileşim)."""
        x = 2.0 * sx / w - 1.0
        y = 1.0 - 2.0 * sy / h
        inv = M.inverse(self.proj @ self.view)
        a = M.transform_points(inv, [(x, y, -1.0)])[0]
        b = M.transform_points(inv, [(x, y, 1.0)])[0]
        return a, M.normalize(b - a)

    def project(self, p, w, h):
        """Dünya noktası -> ekran (x, y, derinlik) ya da None (kameranın arkası)."""
        v = self.proj @ self.view @ np.array((p[0], p[1], p[2], 1.0), F32)
        if v[3] <= 1e-4:
            return None
        n = v[:3] / v[3]
        return (n[0] * 0.5 + 0.5) * w, (1 - (n[1] * 0.5 + 0.5)) * h, n[2]


class OrbitController:
    def __init__(self, cam, yaw=0.0, pitch=0.35, dist=9.0):
        self.cam = cam
        self.yaw = self.g_yaw = yaw
        self.pitch = self.g_pitch = pitch
        self.dist = self.g_dist = dist
        self.min_pitch, self.max_pitch = -0.15, 1.35
        self.min_dist, self.max_dist = 1.6, 40.0
        self.target = M.vec3(0, 0, 0)
        self.height = 1.5                   # hedefin üstünde bakış noktası
        self.eff_dist = dist

    def orbit(self, dx, dy):
        self.g_yaw += dx * 0.006
        self.g_pitch = M.clamp(self.g_pitch + dy * 0.004, self.min_pitch, self.max_pitch)

    def zoom(self, steps):
        self.g_dist = M.clamp(self.g_dist * (0.88 ** steps), self.min_dist, self.max_dist)

    def update(self, target, dt, ground=None, blocked=None):
        """ground(x, z) -> zemin yüksekliği; blocked(x, z, y) -> engel var mı."""
        self.target = M.lerp(self.target, np.asarray(target, F32), 1 - math.exp(-12 * dt))
        self.yaw = M.damp(self.yaw, self.g_yaw, 10, dt)
        self.pitch = M.damp(self.pitch, self.g_pitch, 10, dt)
        self.dist = M.damp(self.dist, self.g_dist, 8, dt)
        look = self.target + M.vec3(0, self.height, 0)
        back = M.vec3(math.cos(self.pitch) * math.sin(self.yaw), math.sin(self.pitch), math.cos(self.pitch) * math.cos(self.yaw))
        d = self.dist
        if blocked is not None:
            n = max(2, int(d / 0.35))
            for k in range(1, n + 1):
                q = look + back * (d * k / n)
                if blocked(float(q[0]), float(q[2]), float(q[1])):
                    d = max(1.0, d * (k - 1) / n - 0.3)
                    break
        self.eff_dist = d
        eye = look + back * d
        if ground is not None:
            gy = ground(float(eye[0]), float(eye[2])) + 0.35
            if eye[1] < gy:
                eye[1] = gy
        self.cam.pos, self.cam.target = eye, look

    def forward_xz(self):
        """Oyuncu için 'ileri' (kameranın baktığı yatay yön)."""
        return -math.sin(self.yaw), -math.cos(self.yaw)


class ChaseController:
    """Araç takibi: hız arttıkça kamera geri çekilir ve görüş açısı genişler; dönüşte gecikmeli izler."""

    def __init__(self, cam):
        self.cam = cam
        self.yaw = 0.0
        self.dist = 9.0
        self.mode = "chase"                  # chase | cockpit
        self.base_fov = cam.fov

    def update(self, pos, heading, speed, dt, pitch_body=0.0, ground=None):
        self.yaw = M.damp(self.yaw, heading, 4.0, dt) if abs(M.wrap_angle(heading - self.yaw)) < 2.5 else heading
        sp = abs(speed)
        if self.mode == "cockpit":
            fwd = M.vec3(math.sin(heading), 0, math.cos(heading))
            eye = np.asarray(pos, F32) + fwd * 1.4 + M.vec3(0, 2.15, 0)
            self.cam.pos = eye
            self.cam.target = eye + fwd * 10 + M.vec3(0, -0.8 + pitch_body * 6, 0)
            self.cam.fov = M.damp(self.cam.fov, self.base_fov + 8, 6, dt)
            return
        self.dist = M.damp(self.dist, 8.5 + sp * 0.35, 3, dt)
        fwd = M.vec3(math.sin(self.yaw), 0, math.cos(self.yaw))
        eye = np.asarray(pos, F32) - fwd * self.dist + M.vec3(0, 3.0 + sp * 0.08, 0)
        if ground is not None:
            eye[1] = max(eye[1], ground(float(eye[0]), float(eye[2])) + 0.6)
        self.cam.pos = eye
        self.cam.target = np.asarray(pos, F32) + M.vec3(0, 1.4, 0) + fwd * 2.0
        self.cam.fov = M.damp(self.cam.fov, self.base_fov + min(12.0, sp * 1.2), 3, dt)
