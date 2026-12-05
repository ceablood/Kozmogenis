# -*- coding: utf-8 -*-
"""
TERS KİNEMATİK (IK) — AYAK YERLEŞTİRME
Sorun: yürüme döngüsü düz zemin için yazılmıştır. Eğimli yamaçta veya taşlı zeminde bir ayak havada kalır,
diğeri zemine gömülür. Çözüm (oyun motorlarındaki klasik "foot IK" düzeni):
  1. Animasyon pozundan her ayak bileğinin (ankle) yerel konumu ileri kinematikle bulunur.
  2. Bileğin altındaki zemin yüksekliği örneklenir (arazi height(x, z)); düz zemine göre fark Δᵢ.
  3. Leğen kemiği (kök) min(Δ_sol, Δ_sağ) kadar alçaltılır (yükseltilmez: bacak uzayamaz) — alt ayak yetişsin.
  4. Her bacak için hedef bilek = animasyon bileği + (Δᵢ − leğen). İki kemikli analitik çözüm (kosinüs teoremi)
     kalça ve diz açısını verir; diz bükülme yönü animasyondakiyle aynı tutulur.
  5. Bot, zeminin ileri yöndeki eğimine döndürülür (taban yüzeye otursun).
Geçişler: leğen ve Δ değerleri kritik sönümlü yayla yumuşatılır (tek karelik sıçrama olmaz).
Model: bacaklar yalnız x ekseni etrafında döner (sagital düzlem) — models.astronaut'un eklem yapısı böyle.
Uzunluklar animation.PIVOT'tan: uyluk 0,42 m, baldır 0,44 m (yetişkin ortalamasına yakın).
Sınır: yan eğim (roll) için bacak açıklığı değişmez; yalnız yükseklik farkı kapatılır.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32


def two_bone(l1, l2, dy, dz, eps=1e-4):
    """Kalçadan bileğe (dy, dz) hedefi için (kalça açısı, diz açısı). Diz açısı ≤ 0 (animation ile aynı yön).
    İleri kinematik (rotate_x kuralı): K = H + l1·(−cos a, −sin a); A = K + l2·(−cos(a+k), −sin(a+k))."""
    D = math.hypot(dy, dz)
    D = min(max(D, abs(l1 - l2) + eps), l1 + l2 - eps)
    phi = math.atan2(-dz, -dy)                       # hedefin düşeyden açısı (rotate_x kuralında)
    ca = (l1 * l1 + D * D - l2 * l2) / (2 * l1 * D)
    cb = (l1 * l1 + l2 * l2 - D * D) / (2 * l1 * l2)
    alpha = math.acos(max(-1.0, min(1.0, ca)))       # uyluk ile hedef doğrultusu arası
    beta = math.acos(max(-1.0, min(1.0, cb)))        # diz iç açısı
    knee = -(math.pi - beta)
    hip = phi + alpha                                # diz < 0 iken uyluk hedefin "önüne" açılır
    return hip, knee


def fk_ankle(hip_pivot, l1, l2, hip, knee):
    """İleri kinematik: bilek (y, z) yerel konumu."""
    hy, hz = hip_pivot
    ky = hy - l1 * math.cos(hip)
    kz = hz - l1 * math.sin(hip)
    return ky - l2 * math.cos(hip + knee), kz - l2 * math.sin(hip + knee)


class Spring:
    """Kritik sönümlü yay (hedefe aşmadan yaklaşır). w: doğal frekans (1/sn)."""
    __slots__ = ("x", "v", "w")

    def __init__(self, x=0.0, w=14.0):
        self.x, self.v, self.w = x, 0.0, w

    def step(self, target, dt):
        w = self.w
        dt = min(dt, 0.1)
        # yarı kapalı Euler: kararlı ve aşmasız (ωΔt < 2 için)
        a = w * w * (target - self.x) - 2.0 * w * self.v
        self.v += a * dt
        self.x += self.v * dt
        return self.x


class FootIK:
    """Bir AstronautAnimator'a eklenir. ground(x, z) → dünya yüksekliği. Animasyon açıları uygulandıktan sonra
    düzeltilmiş açıları üretir; düğümlere yazımı animator yapar."""

    LEGS = (("uleg_l", "lleg_l", "boot_l"), ("uleg_r", "lleg_r", "boot_r"))
    MAX_DROP = 0.28           # leğen en çok bu kadar alçalır (m) — daha fazlası diz çökmesi gibi görünür
    MAX_REACH = 0.35          # tek ayağın en çok yükselme/alçalma telafisi
    SOLE = 0.06               # bilek pivotunun taban üstündeki yüksekliği (PIVOT boot y)

    def __init__(self, pivots, ground):
        self.ground = ground
        self.piv = pivots
        hl = pivots["uleg_l"]
        kl = pivots["lleg_l"]
        al = pivots["boot_l"]
        self.l1 = float(hl[1] - kl[1])
        self.l2 = float(kl[1] - al[1])
        self.pelvis = Spring(0.0, 12.0)
        self.offs = [Spring(0.0, 16.0), Spring(0.0, 16.0)]
        self.tilt = [Spring(0.0, 10.0), Spring(0.0, 10.0)]
        self.enabled = True
        self.weight = 1.0              # 0..1 (koşuda/havada azaltılabilir)
        self.last = {}

    def _slope_pitch(self, x, z, fx, fz):
        """Zeminin ileri doğrultudaki eğim açısı (radyan; yokuş yukarı pozitif)."""
        h = 0.25
        a = float(self.ground(x - fx * h, z - fz * h))
        b = float(self.ground(x + fx * h, z + fz * h))
        return math.atan2(b - a, 2 * h)

    def solve(self, root, angles, dt):
        """angles: animasyonun eklem açıları (değiştirilmiş kopya döner). Kökün y kayması: (açılar, leğen)."""
        if not self.enabled or self.ground is None:
            return angles, 0.0
        out = dict(angles)
        W = root.world
        base_y = float(W[1, 3])
        fwd = W[:3, 2]                               # yerel +z dünyada
        fl = math.hypot(fwd[0], fwd[2]) or 1.0
        fx, fz = fwd[0] / fl, fwd[2] / fl
        deltas, ankles = [], []
        for side, (ul, ll, bt) in enumerate(self.LEGS):
            hp = self.piv[ul]
            ay, az = fk_ankle((hp[1], hp[2]), self.l1, self.l2, angles.get(ul, 0.0), angles.get(ll, 0.0))
            p = W @ np.array((hp[0], ay, az, 1.0), F32)
            g = float(self.ground(p[0], p[2]))
            d = (g - base_y)                         # bu ayağın altındaki zeminin köke göre yüksekliği
            deltas.append(max(-self.MAX_REACH, min(self.MAX_REACH, d)))
            ankles.append((ay, az, p))
        drop = max(-self.MAX_DROP, min(0.0, min(deltas)))
        pel = self.pelvis.step(drop * self.weight, dt)
        info = {"pelvis": pel, "legs": []}
        for side, (ul, ll, bt) in enumerate(self.LEGS):
            hp = self.piv[ul]
            ay, az, p = ankles[side]
            off = self.offs[side].step((deltas[side] - pel) * self.weight, dt)
            # hedef bilek kök yerelinde: leğen alçaldığı için kalça da pel kadar aşağıda — fark (off) eklenir
            ty = ay + off
            hip, knee = two_bone(self.l1, self.l2, ty - hp[1], az - hp[2])
            out[ul], out[ll] = hip, knee
            pitch = self.tilt[side].step(self._slope_pitch(p[0], p[2], fx, fz) * self.weight, dt)
            # bot dönüşü zincirde uyluk+diz açısını taşır: tabanı yere paralel yapmak için onu geri al
            out[bt] = -pitch - (hip + knee)
            info["legs"].append({"delta": deltas[side], "off": off, "hip": hip, "knee": knee, "pitch": pitch})
        self.last = info
        return out, pel

    def reset(self):
        self.pelvis = Spring(0.0, self.pelvis.w)
        for s in self.offs + self.tilt:
            s.x = s.v = 0.0


def ankle_world(root, pivots, l1, l2, hip, knee, side="l"):
    """Test ve hata ayıklama: verilen açılarla bileğin dünya konumu."""
    hp = pivots["uleg_" + side]
    ay, az = fk_ankle((hp[1], hp[2]), l1, l2, hip, knee)
    return (root.world @ np.array((hp[0], ay, az, 1.0), F32))[:3]


def look_rotation(fwd, up=(0.0, 1.0, 0.0)):
    """Yardımcı: ileri ve yukarı vektörden dönüşüm matrisi (kafa/bakış IK'sı için)."""
    f = np.asarray(fwd, F32)
    f = f / max(float(np.linalg.norm(f)), 1e-6)
    r = np.cross(np.asarray(up, F32), f)
    rl = float(np.linalg.norm(r))
    r = r / rl if rl > 1e-6 else np.array((1.0, 0.0, 0.0), F32)
    u = np.cross(f, r)
    m = M.identity()
    m[:3, 0], m[:3, 1], m[:3, 2] = r, u, f
    return m


class HeadLook:
    """Baş/vizör hedefe döner (konuşan kolonist oyuncuya bakar). Yalnız yaw ve pitch; sınırlı açı (±70°, ±35°)."""

    def __init__(self, pivot=(0.0, 1.62, 0.0)):
        self.pivot = np.asarray(pivot, F32)
        self.yaw = Spring(0.0, 8.0)
        self.pitch = Spring(0.0, 8.0)
        self.target = None

    def update(self, root, dt):
        if self.target is None:
            return self.yaw.step(0.0, dt), self.pitch.step(0.0, dt)
        W = root.world
        inv = M.inverse(W)
        t = inv @ np.array((*self.target, 1.0), F32)
        d = t[:3] - self.pivot
        yaw = math.atan2(d[0], d[2])
        pitch = math.atan2(d[1], math.hypot(d[0], d[2]))
        yaw = max(-1.22, min(1.22, yaw))
        pitch = max(-0.6, min(0.6, pitch))
        return self.yaw.step(yaw, dt), self.pitch.step(pitch, dt)
