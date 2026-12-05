# -*- coding: utf-8 -*-
"""
GPU ARAZİSİ
Yükseklik haritası: 1024 m × 1024 m, 1 m çözünürlük (1024² R32F doku).
  * Oyun alanı (merkez ±120 m) dünya nesnesinin height(X, Z) işleviyle birebir aynıdır (koloni: colonyview.Site).
  * Dışarısı yalnız görseldir: alan kenarından uzaklaştıkça yükselen uzak tepe ve krater kenarları (fbm + sırt
    gürültüsü); ufukta gerçek 3B dağlar görünür, eski çizicideki düz siluet bandının yerini alır.
Geometri: tek bir 32×32 kareli parça (patch) + eteği; her LOD için ayrı indis seti. Parçalar 32 m'lik ızgarada,
kameraya uzaklığa göre LOD 0..3 (1 m, 2 m, 4 m, 8 m köşe aralığı) seçilir; uzak bölgede 128 m'lik parçalar.
Bütün parçalar tek örnekli çizim çağrısıyla çizilir (LOD başına bir çağrı).
Maske dokusu (r yol, g krater tabanı, b lastik izi, a toz şeytanı izi) oyun sırasında güncellenebilir (rover izleri: paint_track).
"""
import math

import numpy as np

from . import glmath as M
from . import texture as TX
from .shaders import terrain as TS

F32 = np.float32
EXTENT = 1024.0
RES = 1024
PATCH = 32                    # parça kenarı (köşe sayısı - 1)
CHUNK = 32.0                  # en ayrıntılı parça boyutu (m)


def far_field(X, Z, world_h):
    """Oyun alanı dışındaki görsel arazi: merkezden uzaklaştıkça yükselen tepeler."""
    half = 100.0
    d = np.maximum(np.abs(X), np.abs(Z))
    k = np.clip((d - half + 10) / 60.0, 0, 1)
    rng = np.random.default_rng(42)
    acc = np.zeros_like(X)
    amp, freq = 1.0, 1 / 180.0
    for _ in range(6):
        ph = rng.uniform(0, 1000, 2)
        n = np.sin(X * freq * 6.283 + ph[0]) * np.cos(Z * freq * 5.11 + ph[1])
        n += 0.5 * np.sin((X * 0.71 + Z * 0.7) * freq * 8.1 + ph[1])
        ridge = np.clip(1 - np.abs(n), 0, 1) ** 1.6
        acc += (ridge * 0.6 + np.clip(n * 0.4 + 0.5, 0, 1) * 0.4) * amp   # sırt + yumuşak tepe (doğal silüet)
        amp *= 0.5
        freq *= 2.1
    rise = np.clip((d - half) / 380.0, 0, 1) ** 1.3
    mountains = acc * (5.0 + 42.0 * rise) + rise * 18.0
    # büyük uzak kraterler (görsel)
    for cx, cz, r, dep in ((-320, 260, 140, 28), (380, -220, 110, 22), (60, 420, 90, 18)):
        dd = np.sqrt((X - cx) ** 2 + (Z - cz) ** 2) / r
        mountains += -dep * np.clip(1 - dd * dd, 0, 1) + dep * 0.55 * np.exp(-((dd - 1.0) / 0.18) ** 2)
    return world_h * (1 - k) + (world_h * 0.3 + mountains) * k


def build_heightmap(world):
    xs = -EXTENT / 2 + (np.arange(RES, dtype=F32) + 0.5) * EXTENT / RES
    X, Z = np.meshgrid(xs, xs, indexing="xy")
    H = np.zeros_like(X)
    inner = (np.abs(X) < 120) & (np.abs(Z) < 120)
    H[inner] = world.height(X[inner], Z[inner])
    outer = ~inner
    base = np.zeros(outer.sum(), F32)
    H[outer] = base
    out = far_field(X, Z, H).astype(F32)
    if not np.all(np.isfinite(out)):                     # güvenlik: NaN/sonsuz yükseklik GPU'ya gitmez
        out = np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
    return out


def build_mask(world):
    """Maske: r yol, g krater tabanı. Dünya nesnesi isteğe bağlı olarak `on_road(x, z)` ve `craters`
    [(cx, cz, r, derinlik)] sağlar; yoksa boş kalır (koloni görünümü)."""
    xs = -EXTENT / 2 + (np.arange(RES, dtype=F32) + 0.5) * EXTENT / RES
    X, Z = np.meshgrid(xs, xs, indexing="xy")
    m = np.zeros((RES, RES, 4), np.uint8)
    on_road = getattr(world, "on_road", None)
    if on_road is not None:
        road = np.vectorize(on_road)(X[384:640, 384:640], Z[384:640, 384:640])
        m[384:640, 384:640, 0] = (road * 255).astype(np.uint8)
    g = np.zeros((RES, RES), F32)
    for cx, cz, r, dep in getattr(world, "craters", ()):
        dd = np.sqrt((X - cx) ** 2 + (Z - cz) ** 2) / r
        g = np.maximum(g, np.clip(1 - dd * 1.15, 0, 1))
    m[..., 1] = (g * 255).astype(np.uint8)
    return m


def patch_mesh():
    """Birim parça: (PATCH+1)² köşe + 4 kenarda etek köşeleri. y=1 etek bayrağı."""
    n = PATCH
    g = np.linspace(0, 1, n + 1, dtype=F32)
    X, Z = np.meshgrid(g, g, indexing="xy")
    pos = np.stack((X, np.zeros_like(X), Z), -1).reshape(-1, 3)
    # etek: kenar köşelerinin kopyası (y=1)
    edges = []
    for k in range(n + 1):
        edges += [(g[k], 0.0), (1.0, g[k]), (g[n - k], 1.0), (0.0, g[n - k])]
    skirt = np.array([(x, 1.0, z) for x, z in edges], F32)
    allpos = np.concatenate((pos, skirt))
    return allpos


def patch_indices(step):
    """LOD adımı (1, 2, 4, 8) için indisler; etek üçgenleri dahil."""
    n = PATCH
    idx = []
    for j in range(0, n, step):
        for i in range(0, n, step):
            a = j * (n + 1) + i
            b = a + step
            c = a + step * (n + 1)
            d = c + step
            idx += [a, c, b, b, c, d]
    base = (n + 1) * (n + 1)

    def vid(x, z):
        return z * (n + 1) + x
    # etek: kenar boyunca (adım step), dış kenar köşesi ile etek köşesi arasında
    sides = [[vid(k, 0) for k in range(n + 1)], [vid(n, k) for k in range(n + 1)],
             [vid(n - k, n) for k in range(n + 1)], [vid(0, n - k) for k in range(n + 1)]]
    for s, ring in enumerate(sides):
        for k in range(0, n, step):
            top0, top1 = ring[k], ring[k + step]
            sk0 = base + (k * 4 + s)
            sk1 = base + ((k + step) * 4 + s)
            idx += [top0, sk0, top1, top1, sk0, sk1]
    return np.array(idx, np.uint32)


class Terrain:
    LODS = (1, 2, 4, 8)

    def __init__(self, ctx, res, world, quality="high"):
        import moderngl
        self.ctx, self.res, self.world = ctx, res, world
        self.quality = quality
        from . import cache
        H = cache.heightmap(world, build_heightmap)
        self.H = H = np.array(H, F32)              # yazılabilir kopya (refresh_region)
        self.hm_tex = ctx.texture((RES, RES), 1, H.tobytes(), dtype="f4")
        self.hm_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.hm_tex.repeat_x = self.hm_tex.repeat_y = False
        self.mask_np = build_mask(world)
        self.mask = ctx.texture((RES, RES), 4, self.mask_np.tobytes())
        self.mask.build_mipmaps()
        self.mask.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.hm = (-EXTENT / 2, -EXTENT / 2, EXTENT, 1.0 / EXTENT)
        self.prog = res.program("terrain", TS.VS, TS.FS)
        self.sprog = res.program("terrain_shadow", TS.SHADOW_VS, TS.SHADOW_FS)
        pos = patch_mesh()
        self.vbo = ctx.buffer(pos.astype(F32).tobytes())
        self.ibos = {s: ctx.buffer(patch_indices(s).tobytes()) for s in self.LODS}
        self.counts = {s: len(patch_indices(s)) for s in self.LODS}
        self.inst = ctx.buffer(reserve=4 * 4 * 8192)
        self.vaos = {}
        n = {"low": 256, "medium": 256, "high": 512, "ultra": 1024}.get(quality, 512)
        self.t_reg = res.texset("regolith", n=n)
        self.t_bas = res.texset("basalt", n=n)
        self.detail = 0.0 if quality == "low" else 1.0
        self.frost = 0.0
        self.tint = (1.0, 1.0, 1.0, 0.0)       # gezegen zemini (sky.PROFILES): Mars dokuları başka gezegene uyarlanır
        self.track_dirty = False
        from .tracks import TrackDetail
        self.tracks = TrackDetail(ctx) if quality != "low" else None    # oyuncu çevresinde 3 cm ayrıntılı izler
        self.stats = {}

    def height(self, x, z):
        """Görsel yükseklik (oyun alanında World.height ile aynı)."""
        u = (np.asarray(x) + EXTENT / 2) / EXTENT * RES - 0.5
        v = (np.asarray(z) + EXTENT / 2) / EXTENT * RES - 0.5
        i = np.clip(u.astype(int), 0, RES - 2)
        j = np.clip(v.astype(int), 0, RES - 2)
        fu, fv = np.clip(u - i, 0, 1), np.clip(v - j, 0, 1)
        H = self.H
        return (H[j, i] * (1 - fu) * (1 - fv) + H[j, i + 1] * fu * (1 - fv) + H[j + 1, i] * (1 - fu) * fv
                + H[j + 1, i + 1] * fu * fv)

    # ------------------------------------------------------------ parça seçimi
    def patches(self, cam_pos, frustum=None, max_dist=600.0):
        """Kameraya yakın bölge ince parçalar, uzak bölge kaba parçalar. LOD -> (N, 4) örnek dizisi."""
        out = {s: [] for s in self.LODS}
        cx, cz = float(cam_pos[0]), float(cam_pos[2])
        half = EXTENT / 2
        for size, lo, hi in ((CHUNK, 0.0, 160.0), (CHUNK * 4, 160.0, max_dist)):
            n = int(EXTENT / size)
            for j in range(n):
                z0 = -half + j * size
                for i in range(n):
                    x0 = -half + i * size
                    mx, mz = x0 + size / 2, z0 + size / 2
                    d = math.hypot(mx - cx, mz - cz)
                    # iç halka: yalnız [lo, hi) bandı; dış halkada ince bölgeyle çakışan büyük parçalar atlanır
                    if size > CHUNK:
                        if abs(mx - cx) < 160 - size / 2 and abs(mz - cz) < 160 - size / 2:
                            continue
                    elif not (abs(mx - cx) < 160 and abs(mz - cz) < 160):
                        continue
                    if d - size * 0.75 > max_dist:
                        continue
                    if frustum is not None:
                        hy = float(self.H[min(RES - 1, int((mz + half) / EXTENT * RES)), min(RES - 1, int((mx + half) / EXTENT * RES))])
                        if not frustum.sphere((mx, hy, mz), size * 0.75 + 40):
                            continue
                    if size == CHUNK:
                        step = 1 if d < 40 else 2 if d < 80 else 4
                    else:
                        step = 2 if d < 260 else 4 if d < 480 else 8
                    out[step].append((x0, z0, size, float(step)))
        return {s: np.array(v, F32) for s, v in out.items() if v}

    def _vao(self, prog, step):
        key = (id(prog.prog), step)
        v = self.vaos.get(key)
        if v is None:
            v = self.vaos[key] = self.ctx.vertex_array(prog.prog, [(self.vbo, "3f", "in_pos"), (self.inst, "4f/i", "in_ipar")],
                                                      self.ibos[step])
        return v

    def _bind_common(self, prog):
        self.hm_tex.use(10)
        prog.set("u_height", 10)
        prog.set("u_hm", self.hm)

    def draw_opaque(self, r):
        p = self.prog
        r.prepare_program(p, getattr(r, "lights", []))     # yapı lambaları ve fenerler zemini de aydınlatır
        self._bind_common(p)
        self.mask.use(11)
        p.set("u_mask", 11)
        for k, t in enumerate((self.t_reg.albedo, self.t_reg.normal, self.t_reg.orm, self.t_bas.albedo, self.t_bas.normal,
                               self.t_bas.orm)):
            t.use(12 + k)
        for k, name in enumerate(("u_a0", "u_n0", "u_o0", "u_a1", "u_n1", "u_o1")):
            p.set(name, 12 + k)
        p.set("u_detail", self.detail)
        p.set("u_tint", tuple(float(x) for x in self.tint))
        fr = self.frost if isinstance(self.frost, tuple) else (float(self.frost), float(self.frost))
        p.set("u_frost", (float(fr[0]), float(fr[1])))
        if self.tracks is not None and self.tracks.tex is not None:
            self.tracks.tex.use(8)                       # 16 birimli GPU sınırı içinde (7 gölge, 9 ortam)
            p.set("u_tracks", 8)
            p.set("u_tr", self.tracks.uniform())
        else:
            p.set("u_tr", (0.0, 0.0, 1.0, 0.0))
        vp = r._frame["u_view_proj"]
        sets = self.patches(r.cam.pos, M.Frustum(vp), r.view_dist + 300)
        tot = 0
        for step, arr in sets.items():
            self.inst.write(arr.tobytes())
            self._vao(p, step).render(instances=len(arr))
            tot += len(arr)
        self.stats = {"patches": tot}

    def draw_shadow(self, r, light_vp, frustum):
        p = self.sprog
        self._bind_common(p)
        p.set("u_light_vp", light_vp)
        sets = self.patches(r.cam.pos, None, r.shadows.max_dist + 40)
        for step, arr in sets.items():
            if step > 2:
                continue                                   # uzak parçalar gölge haritasına girmez
            self.inst.write(arr.tobytes())
            self._vao(p, step).render(instances=len(arr))

    # ------------------------------------------------------------ izler
    def refresh_region(self, height_fn, lo, hi):
        """[lo, hi]² (m) penceresindeki yükseklikleri yeniden hesapla ve yalnız o bölgeyi GPU'ya yaz (koloni temelleri)."""
        i0 = max(0, int((lo + EXTENT / 2) / EXTENT * RES))
        i1 = min(RES, int(math.ceil((hi + EXTENT / 2) / EXTENT * RES)))
        xs = -EXTENT / 2 + (np.arange(i0, i1, dtype=F32) + 0.5) * EXTENT / RES
        X, Z = np.meshgrid(xs, xs, indexing="xy")
        sub = np.nan_to_num(np.asarray(height_fn(X, Z), F32))
        self.H[i0:i1, i0:i1] = sub
        self.hm_tex.write(np.ascontiguousarray(sub).tobytes(), viewport=(i0, i0, i1 - i0, i1 - i0))

    def paint_track(self, x, z, radius=0.45, k=0.5):
        """Lastik izi: maskenin mavi kanalına yazar (toplu yükleme: flush)."""
        u = int((x + EXTENT / 2) / EXTENT * RES)
        v = int((z + EXTENT / 2) / EXTENT * RES)
        r = max(1, int(radius))
        if 0 <= u < RES and 0 <= v < RES:
            sl = self.mask_np[max(0, v - r):v + r + 1, max(0, u - r):u + r + 1, 2]
            np.maximum(sl, int(255 * k), out=sl)
            self.track_dirty = True

    def paint_devil(self, x, z, radius=4.0, k=0.3):
        """Toz şeytanı izi (HiRISE'ın gördüğü koyu şeritler): maskenin alfa kanalı, yumuşak disk."""
        u = (x + EXTENT / 2) / EXTENT * RES
        v = (z + EXTENT / 2) / EXTENT * RES
        rc = max(1.0, radius * RES / EXTENT)
        i0, i1 = int(max(0, u - rc - 1)), int(min(RES, u + rc + 2))
        j0, j1 = int(max(0, v - rc - 1)), int(min(RES, v + rc + 2))
        if i0 >= i1 or j0 >= j1:
            return
        jj, ii = np.mgrid[j0:j1, i0:i1]
        d = np.sqrt((ii + 0.5 - u) ** 2 + (jj + 0.5 - v) ** 2) / rc
        add = (np.clip(1.0 - d, 0.0, 1.0) ** 0.7 * 255 * k * 0.1).astype(np.int16)
        sl = self.mask_np[j0:j1, i0:i1, 3]
        sl[:] = np.minimum(255, sl.astype(np.int16) + add).astype(np.uint8)
        self.track_dirty = True

    def flush(self):
        if self.tracks is not None:
            self.tracks.flush()
        if self.track_dirty:
            self.mask.write(self.mask_np.tobytes())
            self.mask.build_mipmaps()
            self.track_dirty = False

    def release(self):
        for v in self.vaos.values():
            v.release()
        for b in [self.vbo, self.inst, *self.ibos.values(), self.hm_tex, self.mask]:
            b.release()
        if self.tracks is not None:
            self.tracks.release()
