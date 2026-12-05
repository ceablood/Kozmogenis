# -*- coding: utf-8 -*-
"""
PROSEDÜREL DOKULAR
Bütün dokular oyunda üretilir (dosya yok, lisans sorunu yok, pygbag paketi büyümez). İşlemcide numpy ile:
  * döşenebilir değer gürültüsü / fbm, Voronoi (çakıl, çatlak), kum dalgacığı
  * yükseklikten normal haritası (Sobel), pürüzlülük ve ortam kapatma (AO) kanalları
Malzeme dokuları üçlü olarak üretilir: albedo (sRGB), normal (doğrusal), ORM (AO, pürüzlülük, metal).
GPU'ya yüklerken mipmap + anizotropik süzme (destekleniyorsa) açılır.
Üretim ~0,1–0,6 sn / doku; sonuçlar ResourceManager'da paylaşılır ve isteğe bağlı olarak diske önbelleklenir.
"""
import math

import numpy as np

F32 = np.float32


# ============================================================================ gürültü
def tile_noise(n, cells, rng):
    """Döşenebilir 2B değer gürültüsü (n×n), [0, 1]."""
    g = rng.random((cells, cells)).astype(F32)
    x = np.arange(n, dtype=F32) * cells / n
    i0 = x.astype(np.int32) % cells
    i1 = (i0 + 1) % cells
    t = x - np.floor(x)
    t = t * t * (3 - 2 * t)
    a = g[i0][:, i0] * (1 - t)[None, :] + g[i0][:, i1] * t[None, :]
    b = g[i1][:, i0] * (1 - t)[None, :] + g[i1][:, i1] * t[None, :]
    return a * (1 - t)[:, None] + b * t[:, None]


def tile_fbm(n, base_cells, octaves, rng, gain=0.5):
    s = np.zeros((n, n), F32)
    a, tot = 1.0, 0.0
    c = base_cells
    for _ in range(octaves):
        s += a * tile_noise(n, max(1, c), rng)
        tot += a
        a *= gain
        c *= 2
        if c > n:
            break
    return s / tot


def tile_voronoi(n, cells, rng):
    """Döşenebilir Voronoi: (F1, F2) uzaklıkları [0, ~1] (hücre birimi)."""
    pts = rng.random((cells, cells, 2)).astype(F32)
    y, x = np.mgrid[0:n, 0:n].astype(F32) * cells / n
    ix, iy = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    d1 = np.full((n, n), 9.0, F32)
    d2 = np.full((n, n), 9.0, F32)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cx, cy = ix + ox, iy + oy
            p = pts[cy % cells, cx % cells]
            dx = cx + p[..., 0] - x
            dy = cy + p[..., 1] - y
            d = np.sqrt(dx * dx + dy * dy)
            m = d < d1
            d2 = np.where(m, d1, np.minimum(d2, d))
            d1 = np.where(m, d, d1)
    return d1, d2


def normal_from_height(h, strength=2.0):
    """Döşenebilir yükseklik -> teğet uzayı normal haritası (0..1 kodlu RGB)."""
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    n = np.stack((-gx * strength * h.shape[0] / 64, -gy * strength * h.shape[0] / 64, np.ones_like(h)), -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def blur(a, k=1):
    for _ in range(k):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0) + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5.0
    return a


def to_u8(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


# ============================================================================ malzeme dokuları
class TexSet:
    """albedo (n,n,3) sRGB, normal (n,n,3), orm (n,n,3: AO, pürüzlülük, metal) — hepsi 0..1 float."""

    def __init__(self, albedo, normal, orm, name):
        self.albedo, self.normal, self.orm, self.name = albedo, normal, orm, name


def regolith(n=512, seed=1):
    """Mars yüzey tozu ve ince kum: dalgacıklar, çakıllar, renk lekeleri (oksitlenmiş demir tonları)."""
    rng = np.random.default_rng(seed)
    base = tile_fbm(n, 4, 6, rng)
    spots = tile_fbm(n, 8, 4, rng)
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    warp = tile_fbm(n, 3, 3, rng) * 2.2
    ripple = 0.5 + 0.5 * np.sin((x * 9 + y * 4 + warp) * math.tau)          # döşenebilir: tam sayı frekans
    d1, d2 = tile_voronoi(n, 28, rng)
    pebble = np.clip(1.0 - d1 * 2.6, 0, 1) ** 1.5 * (tile_noise(n, 28, rng) > 0.55)
    h = base * 0.55 + ripple * 0.12 * (1 - spots) + pebble * 0.45
    c1 = np.array((0.66, 0.38, 0.22), F32)                                   # pas kırmızısı
    c2 = np.array((0.50, 0.30, 0.19), F32)                                   # koyu toz
    c3 = np.array((0.74, 0.52, 0.34), F32)                                   # açık toz
    t = np.clip(base * 1.4 - 0.2, 0, 1)[..., None]
    alb = c2 * (1 - t) + c1 * t
    alb = alb * (1 - spots[..., None] * 0.25) + c3 * spots[..., None] * 0.25
    alb = alb * (1 - pebble[..., None] * 0.5) + np.array((0.30, 0.22, 0.18), F32) * pebble[..., None] * 0.5
    alb *= (0.9 + 0.2 * tile_noise(n, 64, rng))[..., None]
    ao = np.clip(1.0 - (blur(h, 3) - h) * 3.0, 0.5, 1.0)
    rough = np.clip(0.88 + 0.08 * spots - 0.18 * pebble, 0, 1)
    orm = np.stack((ao, rough, np.zeros_like(h)), -1)
    return TexSet(alb, normal_from_height(h, 3.0), orm, "regolith")


def basalt(n=512, seed=2):
    """Bazalt kaya: çatlaklar (Voronoi kenarları), katmanlanma, koyu gri-kahve."""
    rng = np.random.default_rng(seed)
    f = tile_fbm(n, 4, 6, rng)
    d1, d2 = tile_voronoi(n, 10, rng)
    crack = np.clip((d2 - d1) * 6.0, 0, 1)
    y = np.mgrid[0:n, 0:n][0].astype(F32) / n
    layers = 0.5 + 0.5 * np.sin((y * 12 + f * 1.5) * math.tau)
    h = f * 0.6 + crack * 0.3 + layers * 0.1
    col = np.array((0.30, 0.22, 0.18), F32) * (0.75 + 0.5 * f[..., None])
    col = col * (0.6 + 0.4 * crack[..., None]) + np.array((0.45, 0.28, 0.18), F32) * (layers[..., None] * 0.15)
    rough = np.clip(0.78 + 0.15 * (1 - crack), 0, 1)
    ao = np.clip(0.55 + 0.45 * crack, 0, 1)
    return TexSet(col, normal_from_height(h, 4.0), np.stack((ao, rough, np.zeros_like(h)), -1), "basalt")


def panel_metal(n=256, seed=3, tint=(0.82, 0.83, 0.85), panels=4, rough=0.38, metal=0.85):
    """Fırçalanmış alüminyum paneller: derz çizgileri, perçinler, hafif toz."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    gx = np.abs(((x * panels) % 1.0) - 0.5)
    gy = np.abs(((y * panels) % 1.0) - 0.5)
    seam = np.clip((0.5 - np.maximum(gx, gy)) * n / panels * 0.6, 0, 1)
    rx = ((x * panels * 8) % 1.0) - 0.5
    ry = ((y * panels) % 1.0)
    rivet = ((np.sqrt(rx * rx * 4 + ((ry - 0.06) ** 2) * 900) < 0.25) | (np.sqrt(rx * rx * 4 + ((ry - 0.94) ** 2) * 900) < 0.25))
    brush = tile_noise(n, 64, rng)[:, :] * 0.5 + np.repeat(rng.random((n, 1)).astype(F32), n, 1) * 0.5
    dust = tile_fbm(n, 4, 4, rng)
    h = seam * 0.6 + rivet * 0.3 + brush * 0.02
    alb = np.array(tint, F32) * (0.92 + 0.08 * brush[..., None])
    dmask = np.clip(dust * 1.5 - 0.55, 0, 1)[..., None] * (y[..., None] * 0.6 + 0.4)
    alb = alb * (1 - dmask * 0.6) + np.array((0.62, 0.42, 0.28), F32) * dmask * 0.6
    r = np.clip(rough + brush * 0.1 + dmask[..., 0] * 0.45, 0, 1)
    m = np.clip(metal - dmask[..., 0] * 0.7, 0, 1)
    ao = np.clip(0.6 + 0.4 * seam, 0, 1)
    return TexSet(alb, normal_from_height(h, 2.5), np.stack((ao, r, m), -1), "panel")


def painted(n=256, seed=4, color=(0.9, 0.9, 0.88), panels=3):
    """Boyalı kompozit: yaşam modülleri; ince derzler, kenarlarda toz birikimi."""
    t = panel_metal(n, seed, color, panels, rough=0.55, metal=0.0)
    t.orm[..., 2] = 0.0
    t.name = "painted"
    return t


def solar_cell(n=256, seed=5):
    """Güneş paneli: koyu mavi hücreler, gümüş baralar, cam yüzey (düşük pürüzlülük)."""
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    cells = 8
    cx = (x * cells) % 1.0
    cy = (y * cells) % 1.0
    gap = (np.minimum(cx, 1 - cx) < 0.03) | (np.minimum(cy, 1 - cy) < 0.03)
    bus = np.abs(((x * cells * 3) % 1.0) - 0.5) < 0.04
    alb = np.where(gap[..., None], np.array((0.8, 0.8, 0.82), F32), np.array((0.04, 0.07, 0.18), F32))
    alb = np.where((bus & ~gap)[..., None], np.array((0.55, 0.56, 0.6), F32), alb)
    h = gap.astype(F32) * 0.4
    rough = np.where(gap, 0.4, 0.12)
    metal = np.where(gap | bus, 0.9, 0.2)
    return TexSet(alb, normal_from_height(h, 1.5), np.stack((np.ones_like(h), rough, metal), -1), "solar")


def fabric(n=256, seed=6, color=(0.92, 0.92, 0.9)):
    """EVA kıyafeti kumaşı (ortho-fabric dokuması): ince örgü, dikiş, kirlenme."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    weave = 0.5 + 0.25 * np.sin(x * n * 0.75) * np.sin(y * n * 0.75)
    dirt = np.clip(tile_fbm(n, 4, 4, rng) * 1.6 - 0.7, 0, 1)
    alb = np.array(color, F32) * (0.92 + 0.08 * weave[..., None])
    alb = alb * (1 - dirt[..., None] * 0.35) + np.array((0.6, 0.4, 0.28), F32) * dirt[..., None] * 0.35
    rough = np.clip(0.75 + 0.15 * weave, 0, 1)
    return TexSet(alb, normal_from_height(weave * 0.4, 1.2), np.stack((np.ones_like(weave), rough, np.zeros_like(weave)), -1), "fabric")


def screen_ui(n=256, seed=7, hue=(0.25, 0.85, 1.0)):
    """Kontrol/laboratuvar ekranı: koyu zemin, ızgara, iki çizgi grafiği (telemetri), çubuk grafik ve metin satırları.
    Albedo ışıma için de kullanılır (Material.emit_tex): ekran kendi ışığını verir."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    hue = np.array(hue, F32)
    alb = np.zeros((n, n, 3), F32) + np.array((0.02, 0.035, 0.06), F32)
    grid = ((x * 16) % 1.0 < 0.04) | ((y * 12) % 1.0 < 0.05)
    alb[grid & (x > 0.04) & (x < 0.62) & (y > 0.08) & (y < 0.6)] += hue * 0.12
    # çizgi grafikleri (sol üst bölme)
    for k, amp in ((0, 0.12), (1, 0.08)):
        ph = rng.uniform(0, 6.28)
        xs = np.linspace(0.04, 0.62, n)
        ys = 0.34 + k * 0.12 + amp * np.sin(xs * rng.uniform(9, 16) + ph) + 0.03 * np.sin(xs * 47 + ph * 2)
        col = hue if k == 0 else np.array((1.0, 0.6, 0.2), F32)
        for xi, yi in zip(xs, ys):
            i, j = int(yi * n), int(xi * n)
            alb[max(0, i - 1):i + 2, j] = col
    # çubuk grafik (sağ üst)
    for b in range(6):
        h = rng.uniform(0.12, 0.45)
        x0 = 0.68 + b * 0.05
        alb[(x > x0) & (x < x0 + 0.035) & (y > 0.6 - h) & (y < 0.6)] = hue * (0.6 + 0.4 * b / 5)
    # metin satırları (alt): kısa parlak çizgi kümeleri
    for row in range(5):
        yy = 0.68 + row * 0.06
        xx = 0.04
        while xx < 0.93:
            wlen = rng.uniform(0.03, 0.11)
            alb[(x > xx) & (x < min(0.95, xx + wlen)) & (y > yy) & (y < yy + 0.022)] = (0.75, 0.82, 0.88) if row else hue
            xx += wlen + 0.02
    # çerçeve ve hafif tarama çizgileri
    edge = (x < 0.015) | (x > 0.985) | (y < 0.02) | (y > 0.98)
    alb[edge] = (0.15, 0.16, 0.18)
    alb *= (0.92 + 0.08 * ((y * n) % 2 < 1))[..., None]
    flat = np.zeros((n, n, 3), F32) + np.array((0.5, 0.5, 1.0), F32)
    orm = np.stack((np.ones((n, n), F32), np.full((n, n), 0.25, F32), np.zeros((n, n), F32)), -1)
    return TexSet(np.clip(alb, 0, 1), flat, orm, "screen")


def leaf(n=128, seed=8):
    """Yaprak: orta damar + yan damarlar, kenara doğru koyulaşan yeşil (bitki örtüsünde döşenmez, tek yaprak UV'si)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:n, 0:n].astype(F32) / n
    u = np.abs(x - 0.5) * 2
    vein = np.exp(-(u * 40) ** 2) + 0.5 * np.exp(-(((y - u * 0.5) * 18) % 1.0 - 0.5) ** 2 * 60) * (u < 0.85)
    base = np.array((0.16, 0.46, 0.14), F32) * (1.0 - 0.35 * u)[..., None]
    alb = base + vein[..., None] * np.array((0.18, 0.2, 0.08), F32)
    alb *= (0.9 + 0.2 * tile_noise(n, 16, rng))[..., None]
    h = vein * 0.4
    orm = np.stack((np.ones_like(h), 0.55 - vein * 0.15, np.zeros_like(h)), -1)
    return TexSet(np.clip(alb, 0, 1), normal_from_height(h, 1.5), np.clip(orm, 0, 1), "leaf")


# ============================================================================ GPU'ya yükleme
def upload(ctx, img, srgb=False, mip=True, aniso=8.0, repeat=True):
    """(h, w, c) float [0..1] ya da uint8 -> moderngl.Texture. sRGB verisi doğrusala çevrilir (gölgelendirici
    doğrusal ışıkla çalışır)."""
    import moderngl
    a = np.asarray(img)
    if a.dtype != np.uint8:
        if srgb:
            a = np.clip(a, 0, 1) ** 2.2
            t = ctx.texture((a.shape[1], a.shape[0]), a.shape[2] if a.ndim == 3 else 1,
                            np.ascontiguousarray(a.astype(np.float16)).tobytes(), dtype="f2")
        else:
            a = to_u8(a)
            t = ctx.texture((a.shape[1], a.shape[0]), a.shape[2] if a.ndim == 3 else 1, np.ascontiguousarray(a).tobytes())
    else:
        t = ctx.texture((a.shape[1], a.shape[0]), a.shape[2] if a.ndim == 3 else 1, np.ascontiguousarray(a).tobytes())
    t.repeat_x = t.repeat_y = repeat
    if mip:
        t.build_mipmaps()
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        try:
            t.anisotropy = aniso
        except Exception:
            pass
    else:
        t.filter = (moderngl.LINEAR, moderngl.LINEAR)
    return t


class GpuTexSet:
    def __init__(self, ctx, ts, aniso=8.0):
        self.name = ts.name
        self.albedo = upload(ctx, ts.albedo, srgb=True, aniso=aniso)
        self.normal = upload(ctx, ts.normal, aniso=aniso)
        self.orm = upload(ctx, ts.orm, aniso=aniso)

    def bind(self, base=0):
        self.albedo.use(base)
        self.normal.use(base + 1)
        self.orm.use(base + 2)

    def release(self):
        for t in (self.albedo, self.normal, self.orm):
            t.release()


def solid(ctx, rgb=(1, 1, 1), comps=3):
    a = np.array([[list(rgb)[:comps]]], F32)
    return upload(ctx, a, mip=False)


GENERATORS = {"regolith": regolith, "basalt": basalt, "panel": panel_metal, "painted": painted, "solar": solar_cell,
              "fabric": fabric, "screen": screen_ui, "leaf": leaf}
