# -*- coding: utf-8 -*-
"""
ANİMASYON
Hiyerarşik poz: model parçaları (models.astronaut) ada göre bulunur; her karede eklem açılarından yerel
dönüşümleri yeniden kurulur. Eklemler (pivot) gerçek insan ölçülerine yakın: omuz, dirsek, kalça, diz.
Döngüler:
  idle   — nefes alma (gövde ve sırt çantası hafif yükselip alçalır), kafa küçük salınım
  walk   — yürüme: bacaklar ters fazda, dizler adım ortasında bükülür, kollar karşı salınım. Mars'ta düşük
           yerçekiminde (3,71 m/s²) Apollo astronotları ay yüzeyinde "sekme" yürüyüşü yapmıştı; burada adım
           sıklığı biraz düşük ve yaylanma biraz fazla tutulur
  run    — koşu (sekme): daha uzun havada kalma, kollar önde
  work   — çalışma: kollar önde, ellerde tekrar eden hareket (alet kullanımı)
  dig    — kazma: gövde öne eğilir, kollar yukarıdan aşağı
  scan   — tablet/tarayıcı: bir kol önde sabit, baş hafif eğik
  talk   — konuşma: el hareketleri, baş başını sallama
Geçişler ağırlıklı karışımla (0,25 sn) yumuşatılır.
Ayak IK'sı (ik.FootIK) ve baş yönelimi (ik.HeadLook) isteğe bağlıdır: animator.ik / animator.look atanırsa
poz uygulanmadan önce bacak açıları zemine göre düzeltilir, kask/vizör hedefe döner.
Rover: tekerlek dönüşü (hız / yarıçap), süspansiyon yüksekliği tekerlek başına (physics.py'den), gövde eğimi.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32

# eklem pivotları (astronot yereli, models.astronaut ile tutarlı)
PIVOT = {
    "uarm_l": (-0.33, 1.47, 0.0), "uarm_r": (0.33, 1.47, 0.0),
    "larm_l": (-0.33, 1.15, 0.0), "larm_r": (0.33, 1.15, 0.0),
    "glove_l": (-0.33, 0.86, 0.0), "glove_r": (0.33, 0.86, 0.0),
    "uleg_l": (-0.13, 0.92, 0.0), "uleg_r": (0.13, 0.92, 0.0),
    "lleg_l": (-0.13, 0.5, 0.0), "lleg_r": (0.13, 0.5, 0.0),
    "boot_l": (-0.13, 0.06, 0.04), "boot_r": (0.13, 0.06, 0.04),
}
UPPER = {"larm_l": "uarm_l", "larm_r": "uarm_r", "glove_l": "larm_l", "glove_r": "larm_r",
         "lleg_l": "uleg_l", "lleg_r": "uleg_r", "boot_l": "lleg_l", "boot_r": "lleg_r"}
HEAD = ("helmet", "visor")
BODY = ("torso", "pack", "pack_light", "head_ring", "helmet", "visor", "stripe")


def pose_walk(ph, speed=1.0, run=False):
    """Yürüme/koşu eklem açıları (radyan, x ekseni etrafında; pozitif = öne)."""
    s = math.sin(ph)
    c = math.cos(ph)
    amp = 0.5 if not run else 0.75
    knee = lambda x: max(0.0, x) * (0.9 if not run else 1.3)
    a = {
        "uleg_l": s * amp, "uleg_r": -s * amp,
        "lleg_l": -knee(-c) - 0.05, "lleg_r": -knee(c) - 0.05,
        "uarm_l": -s * amp * 0.7, "uarm_r": s * amp * 0.7,
        "larm_l": 0.25 + max(0, -s) * 0.3, "larm_r": 0.25 + max(0, s) * 0.3,
        "boot_l": 0.0, "boot_r": 0.0,
    }
    bob = abs(math.sin(ph)) * (0.035 if not run else 0.12)          # düşük yerçekiminde yaylanma
    lean = 0.05 if not run else 0.16
    return a, bob, lean


def pose_idle(t):
    b = math.sin(t * 1.7)
    a = {k: 0.0 for k in PIVOT}
    a.update(uarm_l=0.05 + b * 0.02, uarm_r=0.05 - b * 0.02, larm_l=0.12, larm_r=0.12)
    return a, 0.006 * (b * 0.5 + 0.5), 0.0


def pose_work(t, kind="work"):
    a = {k: 0.0 for k in PIVOT}
    if kind == "dig":
        k = (math.sin(t * 4.5) + 1) / 2
        a.update(uarm_l=1.9 - 1.4 * k, uarm_r=1.9 - 1.4 * k, larm_l=0.4, larm_r=0.4, uleg_l=0.25, uleg_r=-0.05,
                 lleg_l=-0.35)
        return a, 0.0, 0.35 * k
    if kind == "scan":
        a.update(uarm_l=1.15, larm_l=0.6 + math.sin(t * 2) * 0.05, uarm_r=0.1, larm_r=0.2)
        return a, 0.0, 0.08
    if kind == "talk":
        a.update(uarm_r=0.6 + math.sin(t * 3) * 0.35, larm_r=0.9, uarm_l=0.1, larm_l=0.2)
        return a, 0.0, 0.0
    # genel çalışma: iki kol önde, ellerde ritmik hareket
    w = math.sin(t * 7)
    a.update(uarm_l=0.9, uarm_r=1.0 + w * 0.25, larm_l=0.7, larm_r=0.8 - w * 0.3)
    return a, 0.0, 0.15


class AstronautAnimator:
    """Bir astronot düğümünün parçalarını sürer. state: idle | walk | run | work | dig | scan | talk."""

    def __init__(self, root):
        self.root = root
        self.parts = {c.name: c for c in root.children}
        self.base = {n: (node.pos.copy(), node.rot.copy()) for n, node in self.parts.items()}
        self.state = "idle"
        self.prev = None
        self.blend = 1.0
        self.phase = 0.0
        self.t = 0.0
        self._last = None
        self.ik = None            # ik.FootIK (eğimli zemin için ayak yerleştirme)
        self.look = None          # ik.HeadLook (konuşurken hedefe bakma)
        self._head = (0.0, 0.0)

    def set_state(self, s):
        if s != self.state:
            self.prev = (self.state, self._last)
            self.state = s
            self.blend = 0.0

    def _target(self, speed):
        s = self.state
        if s in ("walk", "run"):
            return pose_walk(self.phase, speed, s == "run")
        if s == "idle":
            return pose_idle(self.t)
        return pose_work(self.t, s)

    def update(self, dt, speed=0.0):
        self.t += dt
        if self.state in ("walk", "run"):
            cadence = 1.0 + speed * (0.55 if self.state == "walk" else 0.42)    # adım/sn ~ hız
            self.phase += dt * cadence * math.pi
        self.blend = min(1.0, self.blend + dt / 0.25)
        a, bob, lean = self._target(speed)
        if self.blend < 1.0 and self._last is not None:
            pa, pb, pl = self._last
            k = self.blend
            a = {n: pa.get(n, 0.0) * (1 - k) + v * k for n, v in a.items()}
            bob = pb * (1 - k) + bob * k
            lean = pl * (1 - k) + lean * k
        self._last = (a, bob, lean)
        if self.ik is not None:
            self.ik.weight = 0.35 if self.state == "run" else 1.0     # koşuda (sekme) ayaklar çoğunlukla havada
            a, pel = self.ik.solve(self.root, a, dt)
            if pel:
                self.root.pos[1] += pel
                self.root.mark()
        if self.look is not None:
            self._head = self.look.update(self.root, dt)
        self.apply(a, bob, lean)

    def apply(self, angles, bob, lean):
        """Açılardan parça dönüşümleri: üst eklem açısı alt parçalara (dirsek, diz) zincirle aktarılır."""
        chain = {}
        for name in ("uarm_l", "uarm_r", "uleg_l", "uleg_r", "larm_l", "larm_r", "lleg_l", "lleg_r",
                     "glove_l", "glove_r", "boot_l", "boot_r"):
            node = self.parts.get(name)
            if node is None:
                continue
            piv = np.asarray(PIVOT[name], F32)
            m = M.translate(*piv) @ M.rotate_x(angles.get(name, 0.0)) @ M.translate(*(-piv))
            up = UPPER.get(name)
            if up is not None and up in chain:
                m = chain[up] @ m
            chain[name] = m
            p0, q0 = self.base[name]
            local = m @ M.translate(*p0)
            node.pos[:] = local[:3, 3]
            node.rot[:] = M.mat_to_quat(m[:3, :3])
            node.mark()
        body = M.translate(0, bob, 0) @ M.translate(0, 0.9, 0) @ M.rotate_x(lean) @ M.translate(0, -0.9, 0)
        hy, hp = self._head
        head = None
        if abs(hy) > 1e-4 or abs(hp) > 1e-4:          # boyun pivotu (kask halkası hizası) etrafında yaw + pitch
            head = M.translate(0, 1.55, 0) @ M.rotate_y(hy) @ M.rotate_x(-hp) @ M.translate(0, -1.55, 0)
        for name in BODY:
            node = self.parts.get(name)
            if node is None:
                continue
            p0, q0 = self.base[name]
            m = body if head is None or name not in HEAD else body @ head
            local = m @ M.translate(*p0)
            node.pos[:] = local[:3, 3]
            node.rot[:] = M.mat_to_quat(m[:3, :3])
            node.mark()


class RoverAnimator:
    """Tekerlek dönüşü ve süspansiyon. wheel_heights: 6 tekerleğin yerel dikey kayması (m)."""

    WHEELS = 6

    def __init__(self, root, radius=0.48):
        self.root = root
        self.r = radius
        self.parts = {c.name: c for c in root.children}
        self.base = {n: node.pos.copy() for n, node in self.parts.items()}
        self.spin = 0.0

    def update(self, dt, speed, steer=0.0, wheel_heights=None):
        self.spin += speed * dt / self.r
        for i in range(self.WHEELS):
            front = i >= 4
            yaw = steer * 0.6 if front else (-steer * 0.3 if i < 2 else 0.0)     # ön ve arka aks döner (çok tekerlekli yönlendirme)
            dh = float(wheel_heights[i]) if wheel_heights is not None else 0.0
            for nm in (f"teker{i}", f"jant{i}"):
                node = self.parts.get(nm)
                if node is None:
                    continue
                b = self.base[nm]
                node.pos[:] = (b[0], b[1] + dh, b[2])
                sign = 1.0 if b[0] > 0 else -1.0
                q = M.quat_mul(M.quat_axis((0, 1, 0), yaw + (0 if sign > 0 else math.pi) * (nm.startswith("jant"))),
                               M.quat_axis((1, 0, 0), self.spin))
                node.rot[:] = q
                node.mark()
