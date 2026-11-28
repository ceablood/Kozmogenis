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
        back = np.array((math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)), F32)
        # kamera çarpışması: oyuncu ile kamera arasında yapı varsa kamera yaklaşır (duvarın/kubbenin içine girmez)
        d = self.dist
        n = max(2, int(d / 0.4))
        for k in range(1, n + 1):
            q = T + back * (d * k / n)
            if q[1] < 7.0 and world.is_blocked(float(q[0]), float(q[2])):
                d = max(1.2, d * (k - 1) / n - 0.4)
                break
        self.eff_dist = d
        eye = T + back * d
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
        sun_col = np.array((1.0, 0.9 - 0.12 * warm, 0.8 - 0.2 * warm), F32) * (0.8 * day)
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
    def draw(self, surf, rect, hour, dynamic=(), shadow_casters=(), lights_on=True, ao_dyn=()):
        """ao_dyn: [(x, z, yarıçap)] — hareketli nesnelerin (oyuncu, NPC, rover) temas gölgesi."""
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
        self._night_sky(v, eye, f, r, u, fpx, cx, cy, day, hour)
        self._ridges(v, f, r, u, fpx, cx, cy, day, fog_col)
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
        qname = i18n.PREFS.get("quality", "high")
        if qname != "low":                                       # piksel başı zemin ayrıntısı (ground.py)
            from . import ground as GD
            gy = self.world.h(self.cam.tx, self.cam.tz)
            GD.shared().apply(v, eye, f, r, u, fpx, gy, sun, day, qname)
        dyn = [p for p in dynamic if p is not None]
        if shadows:
            cast = day > 0.08 and sun[1] > 0.1
            self._shadows(v, ([p for p in objs] + list(shadow_casters) + dyn) if cast else [], sun, eye, f, r, u, fpx, cx, cy,
                          day, ao_dyn, cast)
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
        self._post(v, w, h, sun, eye, f, r, u, fpx, cx, cy, day)
        if (w, h) != rect.size:
            pygame.transform.smoothscale(v, rect.size, surf.subsurface(rect))
        else:
            surf.blit(v, rect.topleft)
        self.stats = {"chunks": n_ch, "faces": (len(tp["P"]) if tp else 0) + (len(op["P"]) if op else 0), "scale": scale}
        self.last = (eye, f, r, u, fpx * rect.w / w, rect.w / 2 + rect.x, rect.h / 2 + rect.y)

    # ------------------------------------------------------------ son işlem
    def _post(self, v, w, h, sun, eye, f, r, u, fpx, cx, cy, day):
        """Sinematik son işlem: vinyet (kenarlarda yumuşak kararma) + güneş merceğe bakınca parlama ve hâle."""
        if i18n.PREFS.get("quality", "high") == "low":
            return
        vg = getattr(self, "_vig", None)
        if vg is None or vg.get_size() != (w, h):
            yy, xx = np.mgrid[0:h, 0:w].astype(F32)
            d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 * 0.8 + ((yy - h / 2) / (h / 2)) ** 2 * 1.0)
            k = np.clip(1.0 - 0.38 * np.clip(d - 0.55, 0, None) ** 1.6, 0.55, 1.0)
            a = (k.T * 255).astype(np.uint8)
            vg = self._vig = pygame.surfarray.make_surface(np.repeat(a[:, :, None], 3, 2))
        v.blit(vg, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        if sun[1] > 0 and day > 0.1:
            p = self._dir_to_screen(sun, f, r, u, fpx, cx, cy)
            if p is not None:
                x, y = p
                on = -0.2 * w < x < 1.2 * w and -0.2 * h < y < 1.2 * h
                if on:
                    k = max(0.0, 1.0 - math.hypot(x - cx, y - cy) / (0.9 * w))
                    draw_glow(v, (int(x), int(y)), int(h * 0.35), (255, 214, 170), 0.35 * k * day)
                    for t, rad, col in ((0.55, 0.05, (120, 160, 255)), (1.25, 0.03, (255, 190, 120)), (1.7, 0.07, (160, 255, 200))):
                        draw_glow(v, (int(cx - (x - cx) * t), int(cy - (y - cy) * t)), int(h * rad), col, 0.18 * k * day)

    # ------------------------------------------------------------ gökyüzü ayrıntıları
    def _dir_to_screen(self, d, f, r, u, fpx, cx, cy):
        z = float(d @ f)
        if z <= 0.02:
            return None
        return cx + fpx * float(d @ r) / z, cy - fpx * float(d @ u) / z

    def _night_sky(self, v, eye, f, r, u, fpx, cx, cy, day, hour):
        """Gece: yıldızlar + Mars'ın iki gerçek uydusu. Phobos ~7 sa 39 dk'da bir dolanır ve batıdan doğar;
        Deimos ~30 sa 18 dk (NASA). Gökyüzündeki konumları bu periyotlarla döner (yükseklikler sadeleştirilmiş)."""
        k = max(0.0, 1.0 - day * 2.2)
        if k <= 0.02:
            return
        if not hasattr(self, "_stars"):
            rng = np.random.default_rng(11)
            d = rng.normal(size=(420, 3)).astype(F32)
            d[:, 1] = np.abs(d[:, 1]) + 0.05
            self._stars = (d / np.linalg.norm(d, axis=1, keepdims=True), rng.uniform(0.35, 1.0, 420))
        D, B = self._stars
        z = D @ f
        ok = z > 0.05
        sx = cx + fpx * (D @ r)[ok] / z[ok]
        sy = cy - fpx * (D @ u)[ok] / z[ok]
        w, h = v.get_size()
        for x, y, b in zip(sx.tolist(), sy.tolist(), B[ok].tolist()):
            if 0 <= x < w and 0 <= y < h:
                c = int(255 * b * k)
                v.set_at((int(x), int(y)), (c, c, min(255, c + 20)))
        for name, period, size, el in (("phobos", 7.65, 0.012, 0.55), ("deimos", 30.3, 0.006, 0.8)):
            a = -(hour / period) * math.tau                      # batıdan doğuya ters yönde (Phobos batıdan doğar)
            d = np.array((math.cos(a), el * abs(math.sin(a)) + 0.08, math.sin(a)), F32)
            d /= np.linalg.norm(d)
            p = self._dir_to_screen(d, f, r, u, fpx, cx, cy)
            if p and 0 <= p[0] < w and 0 <= p[1] < h:
                rad = max(2, int(h * size))
                draw_glow(v, (int(p[0]), int(p[1])), rad * 3, (200, 190, 170), 0.35 * k)
                pygame.draw.circle(v, (int(170 * k + 20), int(150 * k + 20), int(130 * k + 20)), (int(p[0]), int(p[1])), rad)

    def _ridges(self, v, f, r, u, fpx, cx, cy, day, fog_col):
        """Uzak dağ siluetleri (krater kenarları): ufukta, kamera dönüşüyle doğru kayan iki katman."""
        w, h = v.get_size()
        if not hasattr(self, "_ridge"):
            rng = np.random.default_rng(5)
            a = np.linspace(0, math.tau, 361)
            layers = []
            for amp, nfreq in ((0.035, 7), (0.022, 13)):
                e = np.zeros_like(a)
                for _ in range(nfreq):
                    e += rng.uniform(0.2, 1.0) * np.sin(a * rng.integers(1, 12) + rng.uniform(0, math.tau))
                e = (e - e.min()) / (e.max() - e.min())
                layers.append(amp * (0.3 + e))
            self._ridge = (a, layers)
        a, layers = self._ridge
        sky_c = np.array(fog_col, F32)
        for li, el in enumerate(layers):
            col = sky_c * (0.78 - 0.1 * li) + np.array((70, 40, 30), F32) * (0.2 + 0.1 * li) * (0.4 + 0.6 * day)
            D = np.stack((np.cos(a), el, np.sin(a)), -1).astype(F32)
            z = D @ f
            ok = z > 0.05
            if ok.sum() < 3:
                continue
            xs = cx + fpx * (D @ r)[ok] / z[ok]
            ys = cy - fpx * (D @ u)[ok] / z[ok]
            order = np.argsort(xs)
            xs, ys = xs[order], ys[order]
            pts = [(float(xs[0]), float(h))] + list(zip(xs.tolist(), ys.tolist())) + [(float(xs[-1]), float(h))]
            pygame.draw.polygon(v, tuple(int(c) for c in np.clip(col, 0, 255)), pts)

    def _draw_pass(self, v, pk, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects):
        if pk is None:
            return
        self.shade(self, v, pk, eye, f, r, u, fpx, cx, cy, sun, sun_col, sky, gnd, day, fog_col, objects=objects,
                   fog=self._fog)

    def _shadows(self, v, packs, sun, eye, f, r, u, fpx, cx, cy, day, ao_dyn=(), cast=True):
        """Gölge maskesi (yarım çözünürlük, büyütülünce yumuşak kenar), çarpımsal karartma:
          * Güneş gölgeleri: güneşe bakan, yerden yükselen yüzlerin güneş yönünde zemine izdüşümü. Güneş alçaldıkça
            gölge uzar ve açılır (dağınık gökyüzü ışığı payı artar — Mars'ta tozlu hava gölgeyi yumuşatır).
          * Temas gölgesi (ortam kapatma, AO): yapıların tabanı ve hareketli nesnelerin altı, gece de görünür.
        Uzak gölgeler daha yumuşak: maske iki kademede (yakın/uzak) çizilmez, bulanıklık büyütmeden gelir."""
        hs = 0.5
        w, h = v.get_size()
        hw, hh = max(2, int(w * hs)), max(2, int(h * hs))
        m = getattr(self, "_mask_h", None)
        if m is None or m.get_size() != (hw, hh):
            m = self._mask_h = pygame.Surface((hw, hh))
        m.fill((255, 255, 255))
        poly = pygame.draw.polygon
        fh, cxh, cyh = fpx * hs, cx * hs, cy * hs
        # 1) temas gölgeleri (önce, açık ton; güneş gölgesi üstüne biner). Bütün halkalar tek seferde: bir yükseklik +
        #    bir izdüşüm çağrısı (her halka için ayrı çağrı ~5 ms tutuyordu)
        ao_k = int(255 * (1 - (0.36 + 0.1 * (1 - day))))
        rings = []
        for s in self.world.structures:
            if s["key"] != "pad" and math.hypot(s["x"] - eye[0], s["z"] - eye[2]) <= 70:
                rings.append((s["x"], s["z"], s["w"] * 0.56 + 0.7, s["d"] * 0.56 + 0.7, (ao_k, ao_k, min(255, ao_k + 10))))
        for x, z, rad in ao_dyn:
            if math.hypot(x - eye[0], z - eye[2]) <= 45:
                rings.append((x, z, rad, rad, (ao_k - 20, ao_k - 20, ao_k - 10)))
        if rings:
            n_ = 14
            a = np.linspace(0, math.tau, n_, endpoint=False)
            R = np.array([q[:4] for q in rings], F32)
            X = (R[:, 0:1] + np.cos(a)[None, :] * R[:, 2:3]).ravel()
            Z = (R[:, 1:2] + np.sin(a)[None, :] * R[:, 3:4]).ravel()
            G = np.stack((X, self.world.height(X, Z) + 0.04, Z), -1).astype(F32)
            _x, _y, zz, sx, sy = self.project(G, eye, f, r, u, fh, cxh, cyh)
            zz, sx, sy = zz.reshape(-1, n_), sx.reshape(-1, n_), sy.reshape(-1, n_)
            pts = np.stack((sx, sy), -1).tolist()
            ok = (zz.min(1) > 0.3).tolist()
            for k_, q in enumerate(rings):
                if ok[k_]:
                    poly(m, q[4], pts[k_])
        # 2) güneş gölgeleri
        pk = concat_packs([p for p in packs if p is not None]) if cast else None
        if pk is not None:
            P, n, cnt = pk["P"], pk["n"], pk["cnt"]
            cen = pk["cen"]
            lit = (n @ sun) > 0.02
            d = np.hypot(cen[:, 0] - eye[0], cen[:, 2] - eye[2])
            lit &= d < 55
            lit &= (P[:, :, 1].max(1) - self.world.height(cen[:, 0], cen[:, 2])) > 0.35     # yerden yükselen yüzler
            P, cnt = P[lit], cnt[lit]
            if len(P):
                flat = P.reshape(-1, 3)
                g = self.world.height(flat[:, 0], flat[:, 2])
                t = (flat[:, 1] - g) / max(0.06, float(sun[1]))
                G = flat - sun[None, :] * t[:, None]
                G[:, 1] = self.world.height(G[:, 0], G[:, 2]) + 0.03
                _x, _y, z, sx, sy = self.project(G, eye, f, r, u, fh, cxh, cyh)
                z, sx, sy = z.reshape(-1, 4), sx.reshape(-1, 4), sy.reshape(-1, 4)
                ok = z.min(1) > 0.3
                elev = min(1.0, float(sun[1]) * 2.2 + 0.25)              # alçak güneş: daha açık gölge
                dark = 0.52 * day * elev
                k = int(255 * (1 - dark))
                col = (k, k, min(255, k + 24))                             # gölgede gökyüzü ışığı: hafif soğuk ton
                PT = np.stack((sx, sy), -1)[ok].tolist()
                C = cnt[ok].tolist()
                for j in range(len(PT)):
                    poly(m, col, PT[j][:C[j]], 0)
        pygame.transform.smoothscale(m, (w, h), self.mask)
        v.blit(self.mask, (0, 0), special_flags=pygame.BLEND_MULT)
