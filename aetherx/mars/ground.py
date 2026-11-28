# -*- coding: utf-8 -*-
"""
ZEMİN AYRINTISI (piksel başı)
Çokgen arazinin üstüne, kameradan izdüşen döşenebilir bir ayrıntı dokusu çarpılır: ince kum dalgacıkları, çakıllar,
toz lekeleri ve küçük kabartmaların güneşe göre ışık-gölgesi. Böylece zemin düz renkli karolar yerine dokulu görünür.
  * Doku: 512×512, 12 m'lik döşeme (≈2,3 cm/piksel). Çok ölçekli değer gürültüsü + çakıl noktaları + yükseklik
    alanından türetilen normallerle güneş gölgelemesi. Güneş 3°'den fazla dönünce gölgeleme yeniden hesaplanır.
  * İzdüşüm: her piksel için kamera ışını, oyuncunun altındaki yerel zemin düzlemiyle kesiştirilir (koloni düz olduğu
    için hata çok küçük; tepelerde ayrıntı dokusu hafifçe kayar ama ince desen olduğundan fark edilmez).
  * Uzaklıkla sönme: 18 m'den sonra azalır, 55 m'de biter (uzakta titreşen desen / hare olmaz).
  * Çözünürlük kalite kademesine göre: ultra 1/2, yüksek 1/2,5, orta 1/3,2; düşükte kapalı.
"""
import math

import numpy as np
import pygame

F32 = np.float32
TILE_M = 12.0
N = 512
SCALE = {"ultra": 2.2, "high": 2.8, "medium": 3.4}


def _value_noise(n, cells, rng):
    g = rng.random((cells + 1, cells + 1)).astype(F32)
    g[-1, :] = g[0, :]
    g[:, -1] = g[:, 0]                                     # döşenebilir
    x = np.linspace(0, cells, n, endpoint=False, dtype=F32)
    i = x.astype(np.int32)
    t = x - i
    t = t * t * (3 - 2 * t)
    a = g[i][:, i] * (1 - t)[None, :] + g[i][:, i + 1] * t[None, :]
    b = g[i + 1][:, i] * (1 - t)[None, :] + g[i + 1][:, i + 1] * t[None, :]
    return a * (1 - t)[:, None] + b * t[:, None]


class GroundDetail:
    def __init__(self, seed=3):
        rng = np.random.default_rng(seed)
        hgt = np.zeros((N, N), F32)
        alb = np.zeros((N, N), F32)
        for cells, amp in ((4, 1.0), (8, 0.55), (16, 0.3), (32, 0.18), (64, 0.1), (128, 0.06)):
            hgt += _value_noise(N, cells, rng) * amp
        for cells, amp in ((3, 1.0), (7, 0.6), (19, 0.35), (61, 0.2)):
            alb += _value_noise(N, cells, rng) * amp
        alb = (alb - alb.min()) / (alb.max() - alb.min())
        # rüzgâr dalgacıkları (kum ripple): yönlü sinüs, gürültüyle bükülmüş
        yy, xx = np.mgrid[0:N, 0:N].astype(F32)
        warp = _value_noise(N, 6, rng) * 14
        ripple = np.sin((xx * 0.9 + yy * 0.42 + warp * 2.2) * (math.tau / 21)) * 0.05     # rüzgâr dalgacığı: düz, hafif bükük
        hgt += ripple
        # çakıllar: küçük tümsekler + koyu/açık renk
        self.peb = np.zeros((N, N), F32)
        for _ in range(900):
            cx, cy = rng.integers(0, N, 2)
            rr = rng.uniform(1.5, 5.5)
            y0, y1, x0, x1 = int(cy - rr - 1), int(cy + rr + 2), int(cx - rr - 1), int(cx + rr + 2)
            ys = np.arange(y0, y1) % N
            xs = np.arange(x0, x1) % N
            gy, gx = np.meshgrid(np.arange(y0, y1) - cy, np.arange(x0, x1) - cx, indexing="ij")
            d = np.clip(1 - (gx * gx + gy * gy) / (rr * rr), 0, 1)
            hgt[np.ix_(ys, xs)] += d * rr * 0.12
            self.peb[np.ix_(ys, xs)] = np.maximum(self.peb[np.ix_(ys, xs)], d * rng.uniform(-1, 1))
        self.hgt = hgt
        self.alb = alb
        gx = (np.roll(hgt, -1, 1) - np.roll(hgt, 1, 1))
        gy = (np.roll(hgt, -1, 0) - np.roll(hgt, 1, 0))
        n = np.stack((-gx * 2.2, np.ones_like(gx), -gy * 2.2), -1)
        self.n = (n / np.linalg.norm(n, axis=-1, keepdims=True)).astype(F32)
        self.sun = None
        self.tex = None
        self._grid = {}

    def bake(self, sun):
        """Güneş yönüne göre doku (uint8, 3 kanal). Ortalama ~0,93: çarpımsal karışım yalnız koyulaştırır."""
        s = np.array((sun[0], max(0.15, sun[1]), sun[2]), F32)
        s /= np.linalg.norm(s)
        lam = np.clip(self.n @ s, 0, 1)
        flat = max(0.15, float(s[1]))
        shade = np.clip(0.55 + 0.45 * lam / flat, 0.3, 1.25)              # düz yüzey = ~1
        a = 0.95 + (self.alb - 0.5) * 0.22 + self.peb * 0.16
        v = np.clip(a * shade, 0.25, 1.0)
        self.tex = (v * 255).astype(np.uint8).ravel()                     # tek kanal; renk paletten (hafif sıcak)
        self.sun = sun.copy()

    def grid(self, w, h, fpx):
        k = (w, h, round(fpx, 1))
        g = self._grid.get(k)
        if g is None:
            xs = ((np.arange(w) + 0.5) - w / 2) / fpx
            ys = -((np.arange(h) + 0.5) - h / 2) / fpx
            DX, DY = np.meshgrid(xs.astype(F32), ys.astype(F32), indexing="ij")
            L = np.sqrt(DX * DX + DY * DY + 1).astype(F32)                 # |DX·r + DY·u + f| (dik birim taban)
            s8 = pygame.Surface((w, h), 0, 8)
            s8.set_palette([(i, int(i * 0.985), int(i * 0.955)) for i in range(256)])
            g = self._grid[k] = (DX, DY, L, s8, pygame.Surface((w, h)))
            if len(self._grid) > 6:
                self._grid.pop(next(iter(self._grid)))
        return g

    def apply(self, view, eye, f, r, u, fpx_view, ground_y, sun, day, quality):
        sc = SCALE.get(quality)
        if sc is None or day < 0.03:
            return
        if self.sun is None or float(np.dot(self.sun, sun)) < 0.9986:      # ~3°
            self.bake(sun)
            self._key = None
        vw, vh = view.get_size()
        w, h = max(32, int(vw / sc)), max(18, int(vh / sc))
        DX, DY, L, s8, s24 = self.grid(w, h, fpx_view / sc)
        key = (w, h, tuple(np.round(np.concatenate((eye, f, u)), 3).tolist()), round(ground_y, 2), round(day, 2))
        if key != getattr(self, "_key", None):                             # kamera durunca yeniden hesaplanmaz
            dy = DX * r[1] + DY * u[1] + f[1]
            hcam = float(eye[1]) - ground_y
            t = hcam / np.maximum(-dy, 1e-3)
            t[dy >= -1e-3] = 1e6
            wx = (DX * r[0] + DY * u[0] + f[0]) * t + eye[0]
            wz = (DX * r[2] + DY * u[2] + f[2]) * t + eye[2]
            k = N / TILE_M
            idx = ((wz * k).astype(np.int32) & (N - 1)) * N + ((wx * k).astype(np.int32) & (N - 1))
            dark = (255 - self.tex[idx]).astype(F32)
            wgt = np.clip((55.0 - t * L) * (1 / 37.0), 0.0, 1.0) * (0.55 + 0.45 * day)
            pygame.surfarray.blit_array(s8, (255.0 - dark * wgt).astype(np.uint8))
            s24.blit(s8, (0, 0))
            self._big = pygame.transform.smoothscale(s24, (vw, vh))
            self._key = key
        view.blit(self._big, (0, 0), special_flags=pygame.BLEND_RGB_MULT)


_SHARED = None


def shared():
    """Doku bir kez üretilir (~1 sn) ve bütün oturum boyunca paylaşılır."""
    global _SHARED
    if _SHARED is None:
        _SHARED = GroundDetail()
    return _SHARED
