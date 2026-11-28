# -*- coding: utf-8 -*-
"""
MARS 3B ÇİZİCİ (numpy + pygame, yazılımla)
Kare başına iş akışı:
  1) Kamera tabanı (üçüncü şahıs: hedef + yaw + eğim + uzaklık).
  2) Parça seçimi: 8×8 arazi parçasından görüş mesafesi içinde ve görüş konisinde olanlar (ekran dışı ayıklama).
  3) LOD: yakın parça 2,5 m, orta 5 m, uzak 12,5 m ızgara; küçük kayalar yalnız yakın mesafede çizilir.
  4) Arazi geçişi -> gölge geçişi (güneş yönünde zemine izdüşüm, çarpımsal karartma) -> nesne geçişi
     (kayalar, yapılar, roket, kişiler, rover; uzaktan yakına sıralı).
  5) Mars gökyüzü: gündüz bulanık "karamela" rengi, gün batımında güneş çevresinde mavimsi hale (gerçek gözlem:
     NASA rover görüntüleri); toz sisi uzaklığa göre.
Kalite kademesine göre iç çözünürlük, görüş mesafesi ve gölgeler ayarlanır (AYARLAR > GÖRÜNTÜ / PERFORMANS).
"""
import math

import numpy as np
import pygame

from .. import i18n
from ..colony3d import Colony3D, concat_packs, pack_faces
from ..fx import draw_glow
from . import world as Wd

F32 = np.float32

QUALITY = {   # iç çözünürlük ölçeği, görüş mesafesi (m), küçük kaya mesafesi, gölge
    "low": (0.5, 70.0, 28.0, False), "medium": (0.62, 90.0, 38.0, True),
    "high": (0.75, 115.0, 48.0, True), "ultra": (1.0, 140.0, 60.0, True),
}


def _norm(v):
    return v / max(1e-9, float(np.linalg.norm(v)))


def transform_pack(loc, x, y, z, heading):
    """Yerel koordinatlı paketi döndür + ötele (rover, roket, kişiler)."""
    ca, sa = math.cos(heading), math.sin(heading)
    R = np.array(((ca, 0, -sa), (0, 1, 0), (sa, 0, ca)), F32)
    t = np.array((x, y, z), F32)
    out = dict(loc)
    out["P"] = loc["P"] @ R + t
    out["inner"] = loc["inner"] @ R + t
    out["cen"] = loc["cen"] @ R + t
    out["n"] = loc["n"] @ R
    return out


class Camera:
    def __init__(self):
        self.tx = self.ty = self.tz = 0.0
        self.yaw, self.pitch, self.dist = 0.0, 22.0, 9.0
        self.g_yaw, self.g_pitch, self.g_dist = 0.0, 22.0, 9.0

    def orbit(self, dx, dy):
        self.g_yaw += dx * 0.006
        self.g_pitch = max(6.0, min(70.0, self.g_pitch + dy * 0.2))

    def zoom(self, steps, lo=4.0, hi=28.0):
        self.g_dist = max(lo, min(hi, self.g_dist * (0.88 ** steps)))

    def follow(self, x, y, z, dt, k=10.0):
        a = 1 - math.exp(-k * dt)
        self.tx += (x - self.tx) * a
        self.ty += (y - self.ty) * a
        self.tz += (z - self.tz) * a
        b = 1 - math.exp(-9 * dt)
        self.yaw += (self.g_yaw - self.yaw) * b
        self.pitch += (self.g_pitch - self.pitch) * b
        self.dist += (self.g_dist - self.dist) * b

    def snap(self, x, y, z):
        self.tx, self.ty, self.tz = x, y, z
        self.yaw, self.pitch, self.dist = self.g_yaw, self.g_pitch, self.g_dist

    def basis(self, world):
        p, y = math.radians(self.pitch), self.yaw
        T = np.array((self.tx, self.ty + 1.4, self.tz), F32)
        eye = T + np.array((math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)), F32) * self.dist
        gy = world.h(float(eye[0]), float(eye[2])) + 0.6          # kamera zeminin altına girmez
        if eye[1] < gy:
            eye[1] = gy
        f = _norm(T - eye)
        r = _norm(np.cross(f, np.array((0, 1, 0), F32)))
        u = np.cross(r, f)
        return eye, f, r, u

    def forward_xz(self):
        """Oyuncunun 'ileri' yönü (kameranın baktığı yatay yön)."""
        return -math.sin(self.yaw), -math.cos(self.yaw)


class Renderer:
    def __init__(self, world):
        self.world = world
        self.cam = Camera()
        self._sky = {}
        self.view = None
        self.shade = Colony3D.shade_and_draw           # aynı ışık/ton eşleme hattı (koloni görünümüyle tutarlı)
        self.stats = {}
        self.fog_far = 115.0
        n = Wd.NCH
        xs = -Wd.HALF + (np.arange(n) + 0.5) * Wd.CHUNK
        X, Z = np.meshgrid(xs, xs, indexing="ij")
        self._centers = np.stack((X, world.height(X, Z), Z), -1).astype(F32)     # parça merkezleri (bir kez)

    # Colony3D.shade_and_draw'un beklediği yardımcılar
    def project(self, P, eye, f, r, u, fpx, cx, cy):
        rel = P - eye
        x, y, z = rel @ r, rel @ u, rel @ f
        zz = np.maximum(z, 1e-3)
        return x, y, z, cx + fpx * x / zz, cy - fpx * y / zz

    def heights_at(self, x, z):
        return self.world.height(x, z)

    # ------------------------------------------------------------ ışık
    @staticmethod
    def lighting(hour):
        ang = (hour - 6) / 12 * math.pi
        elev = math.sin(ang)
        day = max(0.0, min(1.0, elev * 3 + 0.15))
        sun = _norm(np.array((math.cos(ang) * 0.8, max(0.06, elev), 0.35), F32))
        warm = max(0.0, 1 - abs(elev) * 2.5)
        sun_col = np.array((1.0, 0.9 - 0.12 * warm, 0.8 - 0.2 * warm), F32) * (0.92 * day)
        night = np.array((0.07, 0.08, 0.14), F32)
        sky = np.array((0.56, 0.44, 0.36), F32) * (0.28 + 0.4 * day) + night * (1 - day)
        gnd = np.array((0.42, 0.22, 0.12), F32) * (0.25 + 0.35 * day) + night * 0.5 * (1 - day)
        return sun, sun_col, sky, gnd, day, warm

    def sky_surface(self, w, h, day, warm):
        key = (w, h, round(day, 2), round(warm, 2))
        s = self._sky.get(key)
        if s is None:
            if len(self._sky) > 12:
                self._sky.clear()
            top = np.array((96, 62, 46)) * day + np.array((8, 8, 18)) * (1 - day)
            hor = np.array((214, 168, 126)) * day + np.array((30, 22, 30)) * (1 - day)
            blue = np.array((120, 150, 190))
            col = np.zeros((h, 3))
            t = np.linspace(0, 1, h)[:, None] ** 0.8
            col[:] = top * (1 - t) + hor * t
            if warm > 0.05:                                         # Mars gün batımı: mavimsi hale
                col = col * (1 - 0.35 * warm * t) + blue * (0.35 * warm * t)
            arr = np.repeat(col[None, :, :], w, axis=0).astype(np.uint8)
            s = pygame.surfarray.make_surface(arr)
            self._sky[key] = s
        return s

    # ------------------------------------------------------------ çizim
    def draw(self, surf, rect, hour, dynamic=(), shadow_casters=(), lights_on=True):
        q = QUALITY.get(i18n.PREFS.get("quality", "high"), QUALITY["high"])
        scale, view_d, rock_d, shadows = q
        w, h = max(64, int(rect.w * scale)), max(36, int(rect.h * scale))
        if self.view is None or self.view.get_size() != (w, h):
            self.view = pygame.Surface((w, h))
            self.mask = pygame.Surface((w, h))
        v = self.view
        sun, sun_col, sky, gnd, day, warm = self.lighting(hour)
        eye, f, r, u = self.cam.basis(self.world)
        fpx = h * 1.15
        cx, cy = w / 2, h / 2
        v.blit(self.sky_surface(w, h, day, warm), (0, 0))
        # güneş diski (Mars'tan küçük görünür: Dünya'dakinin ~%66'sı)
        if sun[1] > 0:
            sp = eye + sun * 500
            _x, _y, z, sx, sy = self.project(sp[None, :], eye, f, r, u, fpx, cx, cy)
            if z[0] > 0:
                draw_glow(v, (int(sx[0]), int(sy[0])), int(h * 0.09), (255, 236, 200), 0.5)
                pygame.draw.circle(v, (255, 248, 230), (int(sx[0]), int(sy[0])), max(2, int(h * 0.012)))
        fog_col = tuple(int(c) for c in (np.array((200, 150, 110)) * (0.35 + 0.65 * day)))
        # ufuk altı zemin dolgusu: kameranın hemen altındaki (yakın düzlemde kırpılan) arazinin yerini tutar
        dh = np.array((f[0], 0.0, f[2]), F32)
        if float(np.linalg.norm(dh)) > 1e-3:
            dh /= np.linalg.norm(dh)
            hy = cy - fpx * float(dh @ u) / max(1e-3, float(dh @ f))
            if hy < h:
                g = np.array(Wd.SAND, F32) * (0.3 + 0.55 * day) * 0.85 + np.array(fog_col, F32) * 0.15
                pygame.draw.rect(v, tuple(int(c) for c in g), (0, max(0, int(hy) + 1), w, h))
        # --- parça seçimi
        tan_h = (w / 2) / fpx
        terr, rocks_s, objs = [], [], []
        n_ch = 0
        for i in range(Wd.NCH):
            for j in range(Wd.NCH):
                rel = self._centers[i, j] - eye
                dist = float(np.hypot(rel[0], rel[2]))
                rad = Wd.CHUNK * 0.75
                if dist - rad > view_d:
                    continue
                zc, xc = float(rel @ f), float(rel @ r)
                if zc < -rad or abs(xc) > zc * tan_h + rad * 1.4:
                    continue                                       # görüş konisi dışında
                n_ch += 1
                lod = 0 if dist < 45 else (1 if dist < 85 else 2)
                terr.append(self.world.chunk_pack(i, j, lod))
                small, big = self.world.objects_pack(i, j)
                if small is not None and dist - rad < rock_d:
                    rocks_s.append(small)
                if big is not None:
                    objs.append(big)
        # sis mesafesi: Colony3D sabitleri yerine görüş mesafesine göre (uzaktaki parçalar sise karışır)
        self._fog = (view_d * 0.35, view_d * 0.75)
        tp = concat_packs(terr)
        self._draw_pass(v, tp, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects=False)
        dyn = [p for p in dynamic if p is not None]
        if shadows and day > 0.08 and sun[1] > 0.1:
            self._shadows(v, [p for p in objs] + list(shadow_casters) + dyn, sun, eye, f, r, u, fpx, cx, cy, day)
        op = concat_packs(objs + rocks_s + dyn)
        self._draw_pass(v, op, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects=True)
        if lights_on and day < 0.6:                               # gece ışıkları
            L = self.world.lights
            if L:
                P = np.array(L, F32)
                _x, _y, z, sx, sy = self.project(P, eye, f, r, u, fpx, cx, cy)
                for k in range(len(L)):
                    if 0.5 < z[k] < view_d:
                        draw_glow(v, (int(sx[k]), int(sy[k])), int(fpx * 1.6 / z[k]) + 3, (255, 200, 140), 0.7 * (1 - day))
        if (w, h) != rect.size:
            pygame.transform.smoothscale(v, rect.size, surf.subsurface(rect))
        else:
            surf.blit(v, rect.topleft)
        self.stats = {"chunks": n_ch, "faces": (len(tp["P"]) if tp else 0) + (len(op["P"]) if op else 0), "scale": scale}
        self.last = (eye, f, r, u, fpx * rect.w / w, rect.w / 2 + rect.x, rect.h / 2 + rect.y)

    def _draw_pass(self, v, pk, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects):
        if pk is None:
            return
        self.shade(self, v, pk, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects=objects,
                   fog=self._fog)

    def _shadows(self, v, packs, sun, eye, f, r, u, fpx, cx, cy, day):
        pk = concat_packs([p for p in packs if p is not None])
        if pk is None:
            return
        P, n, cnt = pk["P"], pk["n"], pk["cnt"]
        lit = (n @ sun) > 0.02
        cen = pk["cen"]
        d = np.hypot(cen[:, 0] - eye[0], cen[:, 2] - eye[2])
        lit &= d < 60                                           # gölgeler yakında (performans)
        P, cnt = P[lit], cnt[lit]
        if not len(P):
            return
        flat = P.reshape(-1, 3)
        g = self.world.height(flat[:, 0], flat[:, 2])
        t = (flat[:, 1] - g) / max(0.06, float(sun[1]))
        G = flat - sun[None, :] * t[:, None]
        G[:, 1] = self.world.height(G[:, 0], G[:, 2]) + 0.03
        _x, _y, z, sx, sy = self.project(G, eye, f, r, u, fpx, cx, cy)
        z, sx, sy = z.reshape(-1, 4), sx.reshape(-1, 4), sy.reshape(-1, 4)
        ok = z.min(1) > 0.3
        m = self.mask
        m.fill((255, 255, 255))
        k = int(255 * (1 - 0.5 * day))
        col = (k, k, min(255, k + 20))
        PT = np.stack((sx, sy), -1)[ok].tolist()
        C = cnt[ok].tolist()
        poly = pygame.draw.polygon
        for j in range(len(PT)):
            poly(m, col, PT[j][:C[j]])
        v.blit(m, (0, 0), special_flags=pygame.BLEND_MULT)
