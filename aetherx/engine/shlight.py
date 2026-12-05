# -*- coding: utf-8 -*-
"""
KÜRESEL HARMONİK (SH9) ORTAM IŞIĞI — yöne bağlı yaygın gökyüzü ışığı
Önceki ortam ışığı iki renkli yarıküre karışımıydı (gök rengi yukarıda, zemin rengi aşağıda): batıya bakan duvar ile
doğuya bakan duvar gün batımında aynı ışığı alıyordu. Şimdi gökyüzü sondasının (envprobe) altı yüzü 2. derece
küresel harmoniklere (9 katsayı × RGB) izdüşürülür ve Lambert çekirdeğiyle evriştirilir:
    E(n) = Σ Â_l · L_lm · Y_lm(n),  Â₀ = π, Â₁ = 2π/3, Â₂ = π/4
(Ramamoorthi & Hanrahan 2001, "An Efficient Representation for Irradiance Environment Maps"). SH9 yaygın ışığı
ortalama %1'in altında hatayla temsil eder (makaledeki ölçüm), gölgelendiricide 9 vektör çarpımıdır.
Alt yarıküre: sonda yalnız gökyüzünü çizer; zemine bakan yönler için ışınım, regolitten seken ışıkla değiştirilir:
L_zemin = ρ/π · (güneş·max(sinh, 0) + gökyüzü yaygın ışığı), ρ ≈ 0,25 (Mars toz albedosu, Viking/MER ~0,2–0,3).
Seviye: motorun mevcut ışık kalibrasyonu korunur — SH'nin "yukarı" değeri ortam rengi u_sky_up'ın parlaklığına
ölçeklenir; SH yönü ve rengi taşır (gün batımı tarafı sıcak ve parlak, karşı taraf soğuk ve sönük).
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32
GROUND_ALBEDO = 0.25

# Y_lm sabitleri (gerçek SH, l ≤ 2)
C0 = 0.282095
C1 = 0.488603
C2 = 1.092548
C3 = 0.315392
C4 = 0.546274
A_HAT = np.array((math.pi, 2 * math.pi / 3, 2 * math.pi / 3, 2 * math.pi / 3,
                  math.pi / 4, math.pi / 4, math.pi / 4, math.pi / 4, math.pi / 4), np.float64)


def sh_basis(d):
    """d: (N, 3) birim yön → (N, 9)."""
    x, y, z = d[:, 0], d[:, 1], d[:, 2]
    return np.stack((np.full_like(x, C0), C1 * y, C1 * z, C1 * x, C2 * x * y, C2 * y * z, C3 * (3 * z * z - 1),
                     C2 * x * z, C4 * (x * x - y * y)), axis=1)


def face_dirs_weights(vp, n):
    """Küp yüzünün texel yönleri (GL satır sırası: satır 0 altta) ve katı açı ağırlıkları."""
    g = (np.arange(n, dtype=np.float64) + 0.5) / n * 2 - 1
    X, Y = np.meshgrid(g, g)
    ndc = np.stack((X.ravel(), Y.ravel(), np.ones(n * n), np.ones(n * n)), axis=1)
    inv = np.linalg.inv(np.asarray(vp, np.float64))
    w = ndc @ inv.T
    d = w[:, :3] / w[:, 3:4]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    dw = 4.0 / (n * n) / (1.0 + X.ravel() ** 2 + Y.ravel() ** 2) ** 1.5      # texel katı açısı
    return d, dw


def project(faces, dirs, weights):
    """faces: 6 × (N·N, 3) ışınım; dirs/weights: aynı düzen. Döndürür: (9, 3) L_lm."""
    L = np.zeros((9, 3), np.float64)
    tot = 0.0
    for f, d, w in zip(faces, dirs, weights):
        B = sh_basis(d)
        L += (B * w[:, None]).T @ f
        tot += w.sum()
    return L * (4 * math.pi / tot)                                 # sayısal katı açı toplamını 4π'ye eşitle


def irradiance(L, d):
    """Evriştirilmiş SH'den ışınım E(n) (N, 3)."""
    return (sh_basis(np.atleast_2d(d)) * A_HAT) @ L


def ground_bounce(dirs, rad, sun_dir, sun_col, sky_irr):
    """Zemine bakan (y < 0) yönlerde gökyüzü yerine regolitten seken ışık."""
    below = dirs[:, 1] < 0.0
    if not below.any():
        return rad
    e = np.asarray(sun_col, np.float64) * max(0.0, float(sun_dir[1])) + np.asarray(sky_irr, np.float64)
    lg = GROUND_ALBEDO / math.pi * e
    out = rad.copy()
    out[below] = lg
    return out


def _lum(c):
    return float(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2])


class SHLight:
    """EnvProbe güncellemesinde beslenir; gölgelendiriciye u_sh[9] (vec3) verir."""

    def __init__(self):
        self.L = np.zeros((9, 3), np.float64)
        self.coeffs = np.zeros((9, 3), F32)     # Â_l ile çarpılmış, kalibre edilmiş (gölgelendiriciye)
        self.shape = np.zeros((9, 3), F32)
        self.valid = False
        self.enabled = True
        self._cache = {}

    def dirs(self, vp_list, n):
        key = (n, len(vp_list))
        if key not in self._cache:
            self._cache[key] = [face_dirs_weights(vp, n) for vp in vp_list]
        return self._cache[key]

    def update(self, faces, vp_list, n, env):
        dw = self.dirs(vp_list, n)
        dirs = [d for d, _w in dw]
        weights = [w for _d, w in dw]
        # 1. geçiş: yalnız gökyüzü (üst yarıküre) → gökten gelen yatay ışınım
        sky_only = [np.where((d[:, 1] >= 0.0)[:, None], f, 0.0) for f, d in zip(faces, dirs)]
        Ls = project(sky_only, dirs, weights)
        sky_irr = irradiance(Ls, np.array(((0.0, 1.0, 0.0),)))[0]
        # 2. geçiş: alt yarıküre seken ışıkla
        faces2 = [ground_bounce(d, f, env.sun_dir, env.sun_color, sky_irr) for f, d in zip(faces, dirs)]
        self.L = project(faces2, dirs, weights)
        E = self.L * A_HAT[:, None]
        up = irradiance(self.L, np.array(((0.0, 1.0, 0.0),)))[0]
        # yalnız biçim saklanır (yukarı parlaklığı 1); seviye her karede güncel u_sky_up'tan — sonda saniyede en çok
        # bir kez güncellendiği için seviyeyi dondurmak gece/gündüz geçişinde yanlış parlaklık verirdi
        self.shape = (E / max(_lum(up), 1e-6)).astype(F32)
        self.coeffs = self.shape * _lum(env.sky_up)
        self.valid = True
        return self

    def bind(self, prog, sky_up=None):
        on = self.enabled and self.valid
        prog.set("u_sh_on", 1.0 if on else 0.0)
        if on:
            if sky_up is not None:
                self.coeffs = (self.shape * _lum(sky_up)).astype(F32)
            prog.set("u_sh", self.coeffs)

    def eval(self, n):
        """İşlemcide (test/hata ayıklama): kalibre edilmiş ışınım."""
        return (sh_basis(np.atleast_2d(np.asarray(n, np.float64))) @ self.coeffs.astype(np.float64))


GLSL = r"""
uniform vec3 u_sh[9];
uniform float u_sh_on;
vec3 sh_irradiance(vec3 n) {
    return max(vec3(0.0),
          0.282095 * u_sh[0]
        + 0.488603 * (n.y * u_sh[1] + n.z * u_sh[2] + n.x * u_sh[3])
        + 1.092548 * (n.x * n.y * u_sh[4] + n.y * n.z * u_sh[5] + n.x * n.z * u_sh[7])
        + 0.315392 * (3.0 * n.z * n.z - 1.0) * u_sh[6]
        + 0.546274 * (n.x * n.x - n.y * n.y) * u_sh[8]);
}
"""


def look_vp(fwd, up):
    view = M.look_at((0, 0, 0), fwd, up)
    proj = M.perspective(90.0, 1.0, 0.1, 10.0)
    return proj @ view
