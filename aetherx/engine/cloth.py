# -*- coding: utf-8 -*-
"""
KUMAŞ BENZETİMİ VE KOLONİ BAYRAĞI
Konum tabanlı Verlet yöntemi: parçacık ızgarası, yapısal + kesme + bükülme kısıtları (Jakobsen 2001), sabit adım
(1/60 sn) ile alt adımlama; kısıtlar Jacobi biçiminde, parçacık başına ortalanarak çözülür (vektörel numpy). Kuvvetler:
  * Yerçekimi: Mars 3,71 m/s² (NASA).
  * Rüzgâr: her üçgende gerçek aerodinamik basınç, F = ½ · ρ · C_d · (v_rel · n̂)² · A · n̂.
    Mars atmosferinin yoğunluğu yüzeyde ≈ 0,020 kg/m³ (Dünya 1,225) — aynı hızdaki rüzgâr Mars'ta ~60 kat
    daha az iter. Ama yerçekimi de ~2,6 kat zayıf olduğundan bayrak kumaşı (≈ 0,15 kg/m²) 10 m/s rüzgârda
    yine hafifçe dalgalanır: q = ½·0,020·10² = 1,0 Pa, kumaşın ağırlığı 0,15·3,71 ≈ 0,56 Pa.
  * Apollo bayraklarında olduğu gibi üst kenarda yatay bir çubuk vardır (seyrek havada bayrak sarkmasın diye).
Bayrak dokusu Türk Bayrağı Kanunu (2893) ve Tüzüğü'ndeki ölçülerle üretilir (G = bayrağın eni):
  A = 0,5 G  (göndere yakın kenardan dış ay merkezine)     B = 0,5 G  (dış ay çapı)
  C = 0,0625 G (dış ve iç ay merkezleri arası)            D = 0,4 G  (iç ay çapı)
  E = 0,333 G (iç ay ile yıldız çemberi arası)            F = 0,25 G (yıldız çemberinin çapı)
  L = 1,5 G  (boy)                                          M = 0,033 G (gönder kılıfının genişliği)
  Renk: al (bayrak kırmızısı) — oyunda sRGB (227, 10, 23); yıldızın bir ucu ay'ın ortasına bakar.
"""
import math

import numpy as np

from . import glmath as M
from . import mesh as MS
from .texture import TexSet

F32 = np.float32
G_MARS = 3.71
RHO_MARS = 0.020
CD = 1.1


# ============================================================================ bayrak dokusu
def _star_mask(x, y, cx, cy, r_out, rot):
    """Beş köşeli yıldız (dolgu): kutupsal sınır; rot = ilk ucun açısı (radyan)."""
    r_in = r_out * math.sin(math.radians(18)) / math.sin(math.radians(126))   # düzgün yıldız: iç/dış ≈ 0,382
    dx, dy = x - cx, y - cy
    a = (np.arctan2(dy, dx) - rot) % (2 * math.pi / 5)
    a = np.abs(a - math.pi / 5)                       # uca göre açı: 0 = iç köşe, π/5 = uç
    # iki köşe arasındaki doğru parçası üzerinden kutupsal yarıçap
    t = a / (math.pi / 5)
    p_in = np.stack((r_in * np.cos(0 * t), np.zeros_like(t)), -1)
    ang = math.pi / 5
    # tam doğru: iç köşe (r_in, açı 0) — uç (r_out, açı π/5); ışın kesişimi
    ax, ay = r_in, 0.0
    bx, by = r_out * math.cos(ang), r_out * math.sin(ang)
    th = math.pi / 5 - a
    ux, uy = np.cos(th), np.sin(th)
    den = ux * (by - ay) - uy * (bx - ax)
    s = (ax * (by - ay) - ay * (bx - ax)) / np.where(np.abs(den) < 1e-9, 1e-9, den)
    del p_in
    return np.hypot(dx, dy) <= s


def turkish_flag(h=256, ss=3):
    """(h, 1,5h) RGB doku; ss×ss süper örnekleme (kenar yumuşatma). Gönder kılıfı (M) beyaz, sol kenarda."""
    G = 1.0
    w = int(h * 1.5)
    yy, xx = np.mgrid[0:h * ss, 0:w * ss].astype(F32)
    x = (xx + 0.5) / (h * ss)                         # G biriminde (0..1,5)
    y = (yy + 0.5) / (h * ss) - 0.5                   # ortada 0
    A, B, C, D, E, F, Mw = 0.5 * G, 0.5 * G, 0.0625 * G, 0.4 * G, G / 3, 0.25 * G, G / 30
    cx1 = Mw + A                                      # kanunda A, gönder kılıfından sonra ölçülür
    cx2 = cx1 + C
    outer = np.hypot(x - cx1, y) <= B / 2
    inner = np.hypot(x - cx2, y) <= D / 2
    crescent = outer & ~inner
    scx = cx2 + D / 2 + E + F / 2
    star = _star_mask(x, y, scx, 0.0, F / 2, math.pi)  # bir uç sola (ay'a) bakar
    white = crescent | star
    img = np.empty(x.shape + (3,), F32)
    img[:] = np.array((227, 10, 23), F32) / 255.0
    img[white] = 1.0
    img[x < Mw] = 0.93                                # gönder kılıfı
    img = img.reshape(h, ss, w, ss, 3).mean((1, 3))
    return img


def flag_texset(h=256):
    alb = turkish_flag(h)
    hh, ww = alb.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww].astype(F32)
    weave = 0.5 + 0.5 * np.sin(xx * 1.7) * np.sin(yy * 1.7)
    nrm = np.zeros((hh, ww, 3), F32) + np.array((0.5, 0.5, 1.0), F32)
    orm = np.stack((np.ones_like(weave), 0.75 + 0.1 * weave, np.zeros_like(weave)), -1)
    return TexSet(alb, nrm, orm, "flag")


# ============================================================================ kumaş
class Cloth:
    """nx × ny parçacıklı dikdörtgen kumaş; yerel düzlem x (boy) – y (en). pin: sabit parçacık indeksleri."""

    def __init__(self, width, height, nx=24, ny=16, density=0.15, pins=None):
        self.nx, self.ny = nx, ny
        xs = np.linspace(0.0, width, nx, dtype=F32)
        ys = np.linspace(0.0, -height, ny, dtype=F32)
        X, Y = np.meshgrid(xs, ys)
        self.rest = np.stack((X, Y, np.zeros_like(X)), -1).reshape(-1, 3)
        self.pos = self.rest.copy()
        self.prev = self.pos.copy()
        self.mass = density * width * height / (nx * ny)
        self.pinned = np.zeros(len(self.pos), bool)
        for i in (pins if pins is not None else range(0, nx * ny, nx)):
            self.pinned[i] = True
        self.anchor = self.rest.copy()
        cons = []

        def idx(i, j):
            return j * nx + i
        for j in range(ny):
            for i in range(nx):
                if i + 1 < nx:
                    cons.append((idx(i, j), idx(i + 1, j)))            # yapısal
                if j + 1 < ny:
                    cons.append((idx(i, j), idx(i, j + 1)))
                if i + 1 < nx and j + 1 < ny:                          # kesme
                    cons.append((idx(i, j), idx(i + 1, j + 1)))
                    cons.append((idx(i + 1, j), idx(i, j + 1)))
                if i + 2 < nx:                                         # bükülme
                    cons.append((idx(i, j), idx(i + 2, j)))
                if j + 2 < ny:
                    cons.append((idx(i, j), idx(i, j + 2)))
        c = np.array(cons, np.int32)
        self.ca, self.cb = c[:, 0], c[:, 1]
        n = len(self.pos)
        cnt = np.bincount(self.ca, minlength=n) + np.bincount(self.cb, minlength=n)
        self.inv_cnt = (1.0 / np.maximum(cnt, 1)).astype(F32)       # Jacobi ortalaması (aşırı düzeltme olmasın)
        self.rest_len = np.linalg.norm(self.rest[self.ca] - self.rest[self.cb], axis=1).astype(F32)
        # üçgenler (aerodinamik ve çizim)
        q = np.arange((ny - 1) * nx).reshape(ny - 1, nx)[:, :-1].reshape(-1)
        self.tris = np.stack((q, q + nx, q + 1, q + 1, q + nx, q + nx + 1), -1).reshape(-1, 3).astype(np.int32)
        self.uv = np.stack(((self.rest[:, 0] / width), (-self.rest[:, 1] / height)), -1).astype(F32)
        self.acc = 0.0
        self.iterations = 6
        self.damping = 0.985
        self.max_force = 0.0                       # son adımdaki en büyük rüzgâr kuvveti (N), ölçüm için
        self.turbulence = 0.10                     # rüzgâr hızının ~%10'u kadar rastgele çalkantı (yüzey katmanı)
        self.rng = np.random.default_rng(3)
        self._gust = np.zeros(3, F32)

    def set_transform(self, m):
        """Sabitlenmiş parçacıkların dünya konumlarını (gönder) günceller."""
        world = M.transform_points(m, self.rest)
        self.anchor = world
        if not hasattr(self, "_placed"):
            self.pos = world.astype(F32).copy()
            self.prev = self.pos.copy()
            self._placed = True

    def normals(self):
        p = self.pos
        t = self.tris
        fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
        vn = np.zeros_like(p)
        for k in range(3):
            for c in range(3):
                vn[:, c] += np.bincount(t[:, k], fn[:, c], len(p))
        return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9), fn

    def _forces(self, wind):
        npt = len(self.pos)
        f = np.zeros_like(self.pos)
        f[:, 1] -= self.mass * G_MARS
        _, fn = self.normals()
        area2 = np.linalg.norm(fn, axis=1)
        n = fn / np.maximum(area2[:, None], 1e-9)
        t = self.tris
        vel = (self.pos - self.prev)                                  # adım başına; hız için /dt dışarıda
        v_tri = (vel[t[:, 0]] + vel[t[:, 1]] + vel[t[:, 2]]) / 3.0 / self._dt
        rel = np.asarray(wind, F32)[None, :] - v_tri
        vn = np.einsum("ij,ij->i", rel, n)
        press = 0.5 * RHO_MARS * CD * vn * np.abs(vn)                 # Pa, işaretli
        force = n * (press * area2 * 0.5)[:, None] / 3.0
        for k in range(3):
            for c in range(3):
                f[:, c] += np.bincount(t[:, k], force[:, c], npt)
        self.max_force = float(np.max(np.abs(press * area2 * 0.5))) if len(press) else 0.0
        return f

    def step(self, dt, wind=(0.0, 0.0, 0.0)):
        if not np.all(np.isfinite(self.pos)):                # sayısal kaza: dinlenme durumuna dön
            self.pos = self.anchor.astype(F32).copy()
            self.prev = self.pos.copy()
        """Sabit 1/60 sn alt adımlarla ilerler (kare süresinden bağımsız kararlılık)."""
        self.acc = min(self.acc + dt, 0.1)
        h = 1.0 / 60.0
        self._dt = h
        n = 0
        while self.acc >= h:
            self.acc -= h
            n += 1
            w = np.asarray(wind, F32)
            sp = float(np.linalg.norm(w))
            # Ornstein-Uhlenbeck çalkantısı: yavaş değişen, ortalaması sıfır
            self._gust += (-self._gust * 0.8 * h + self.rng.normal(0, 1, 3).astype(F32) * sp * self.turbulence * math.sqrt(h) * 1.3)
            f = self._forces(w + self._gust)
            a = f / self.mass
            new = self.pos + (self.pos - self.prev) * self.damping + a * h * h
            self.prev = self.pos
            self.pos = new.astype(F32)
            for _ in range(self.iterations):
                self._satisfy()
        return n

    def _satisfy(self):
        p = self.pos
        d = p[self.cb] - p[self.ca]
        ln = np.linalg.norm(d, axis=1)
        diff = (ln - self.rest_len) / np.maximum(ln, 1e-9)
        corr = d * (0.5 * diff)[:, None]
        wa = np.where(self.pinned[self.ca], 0.0, 1.0)
        wb = np.where(self.pinned[self.cb], 0.0, 1.0)
        tot = np.maximum(wa + wb, 1e-9)
        ka = (2 * wa / tot)[:, None] * corr
        kb = (2 * wb / tot)[:, None] * corr
        n = len(p)
        delta = np.empty_like(p)
        for c in range(3):
            delta[:, c] = np.bincount(self.ca, ka[:, c], n) - np.bincount(self.cb, kb[:, c], n)
        p += delta * (self.inv_cnt * 1.8)[:, None]           # aşırı gevşetme (SOR) katsayısı 1,8 / komşu sayısı
        p[self.pinned] = self.anchor[self.pinned]

    def mesh_data(self):
        vn, _ = self.normals()
        return MS.MeshData(self.pos.copy(), self.tris.reshape(-1).astype(np.uint32), vn, self.uv)


class Flag:
    """Gönder + üst çubuk + kumaş; görünümün (ColonyView) sahnesine bağlanır. Kumaş köşeleri her kare GPU'ya yazılır."""

    def __init__(self, view, x, z, height=6.0, g=1.2):
        from .materials import Material
        from .scene import MeshRenderer, Node
        from . import texture as TX
        self.view = view
        y = view.terrain.height(x, z)
        self.base = np.array((x, y, z), F32)
        L = g * 1.5
        top = height - 0.15
        self.cloth = Cloth(L, g, 18, 12, pins=[j * 18 for j in range(12)] + list(range(1, 18)))  # gönder + üst çubuk
        self.mount = M.translate(x + 0.06, y + top, z)
        self.cloth.set_transform(self.mount)
        res, root = view.res, view.scene.root
        node = Node("bayrak_direk", (x, y, z))
        node.attach(MeshRenderer(res.mesh("flag_pole", lambda: MS.cylinder(0.05, height, 12)), view.L["aluminum"]))
        root.add(node)
        rod = Node("bayrak_cubuk", (x, y + top, z))
        rod.attach(MeshRenderer(res.mesh("flag_rod", lambda: MS.cylinder(0.018, L + 0.06, 8).transform(
            M.rotate_z(-math.pi / 2))), view.L["aluminum"]))             # gönderden +x yönüne
        root.add(rod)
        cap = Node("bayrak_tepe", (x, y + height, z))
        cap.attach(MeshRenderer(res.mesh("flag_cap", lambda: MS.icosphere(0.08, 1)), view.L["gold"]))
        root.add(cap)
        ts = flag_texset(256)
        self.tex = TX.GpuTexSet(view.ctx, ts, 4.0)
        mat = Material("Türk bayrağı", self.tex, (1, 1, 1), 0.8, 0.0, double_sided=True)
        self.gmesh = MS.GpuMesh(view.ctx, self.cloth.mesh_data(), "bayrak")
        self.gmesh.bounds = M.AABB(self.base - (1, 0, 3), self.base + (3, height + 1, 3))
        self.node = Node("bayrak", (0, 0, 0))
        self.node.attach(MeshRenderer(self.gmesh, mat, True))
        root.add(self.node)
        self.view_dist = 90.0

    def update(self, dt, wind, cam_pos):
        """Uzaktayken benzetim durur (görünmez fark; işlemci tasarrufu)."""
        if np.linalg.norm(np.asarray(cam_pos, F32) - self.base) > self.view_dist:
            return 0
        n = self.cloth.step(dt, wind)
        if n:
            self.gmesh.vbo.write(self.cloth.mesh_data().interleave(True).tobytes())
        return n

    def release(self):
        self.tex.release()
