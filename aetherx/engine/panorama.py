# -*- coding: utf-8 -*-
"""
360° PANORAMA VE HDR YAKALAMA
  * capture_hdr(view): son karenin doğrusal ışınımı (son işlemden ÖNCE, ton eşlemesiz) → Radiance .hdr (RGBE).
    Başka araçlarda (Blender, Photoshop, HDR görüntüleyiciler) pozlama sonradan ayarlanabilir.
  * capture_panorama(view, size): kamera konumundan 6 küp yüzü (90° görüş, kare) çizilir, eşdikdörtgen
    (equirectangular, 2:1) izdüşüme yeniden örneklenir. Çıktılar: .hdr (doğrusal) + .png (ACES ton eşlemeli, sRGB).
    Eşdikdörtgen biçim 360° görüntüleyicilerde ve gökyüzü haritası (IBL) olarak doğrudan kullanılabilir.
Biçim: Radiance RGBE — her piksel 4 bayt: ortak üs E, mantisler R,G,B (Greg Ward, 1991). Başlık
"#?RADIANCE / FORMAT=32-bit_rle_rgbe / -Y H +X W"; satırlar düz (RLE'siz) yazılır — standart okuyucular kabul eder.
Zamansal etkiler (TAA, hareket bulanıklığı, göz uyumu, ışık parlaması) yakalama süresince kapatılır: her yüz
bağımsız ve aynı pozlamayla çizilsin, yüz sınırlarında dikiş olmasın.
"""
import math
import os
import time

import numpy as np

from . import glmath as M

F32 = np.float32

# küp yüzleri: (ileri, yukarı) — OpenGL küp haritası kuralı
FACES = (((1, 0, 0), (0, -1, 0)), ((-1, 0, 0), (0, -1, 0)), ((0, 1, 0), (0, 0, 1)),
         ((0, -1, 0), (0, 0, -1)), ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, -1, 0)))


# ------------------------------------------------------------ RGBE
def float_to_rgbe(rgb):
    """(H, W, 3) doğrusal float → (H, W, 4) uint8 RGBE."""
    rgb = np.nan_to_num(np.maximum(np.asarray(rgb, np.float32), 0.0), nan=0.0, posinf=65504.0)
    v = rgb.max(axis=-1)
    out = np.zeros(rgb.shape[:-1] + (4,), np.uint8)
    ok = v > 1e-32
    m, e = np.frexp(v[ok])                       # v = m·2^e, m ∈ [0,5, 1)
    scale = m * 256.0 / v[ok]
    out[ok, :3] = np.clip(rgb[ok] * scale[:, None], 0, 255).astype(np.uint8)
    out[ok, 3] = (e + 128).astype(np.uint8)
    return out


def rgbe_to_float(rgbe):
    rgbe = np.asarray(rgbe, np.uint8)
    e = rgbe[..., 3].astype(np.int32)
    f = np.where(e > 0, np.ldexp(1.0, e - (128 + 8)), 0.0).astype(np.float32)
    return (rgbe[..., :3].astype(np.float32) + 0.5) * f[..., None] * (e[..., None] > 0)


def write_hdr(path, rgb):
    h, w = rgb.shape[:2]
    head = f"#?RADIANCE\n# Kozmogenis GPU motoru\nFORMAT=32-bit_rle_rgbe\nEXPOSURE=1.0\n\n-Y {h} +X {w}\n"
    with open(path, "wb") as f:
        f.write(head.encode("ascii"))
        f.write(float_to_rgbe(rgb).tobytes())
    return path


def read_hdr(path):
    """Yalnız bu modülün yazdığı düz (RLE'siz) dosyalar için okuyucu (doğrulama/test)."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"#?RADIANCE"):
        raise ValueError("Radiance başlığı yok")
    i = data.index(b"\n\n") + 2
    j = data.index(b"\n", i)
    parts = data[i:j].decode("ascii").split()
    h, w = int(parts[1]), int(parts[3])
    px = np.frombuffer(data[j + 1:j + 1 + w * h * 4], np.uint8).reshape(h, w, 4)
    return rgbe_to_float(px)


# ------------------------------------------------------------ ton eşleme (önizleme PNG'si)
def aces(x):
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)


def to_srgb8(lin):
    lin = np.clip(lin, 0.0, 1.0)
    s = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return (s * 255 + 0.5).astype(np.uint8)


# ------------------------------------------------------------ küp → eşdikdörtgen
def equirect_dirs(w, h):
    """Her eşdikdörtgen piksel için dünya yönü. u: boylam (−π..π, −Z merkez = kuzey), v: enlem (+π/2 üstte)."""
    u = (np.arange(w, dtype=np.float32) + 0.5) / w
    v = (np.arange(h, dtype=np.float32) + 0.5) / h
    lon = (u - 0.5) * 2 * math.pi
    lat = (0.5 - v) * math.pi
    lon, lat = np.meshgrid(lon, lat)
    cl = np.cos(lat)
    return np.stack((np.sin(lon) * cl, np.sin(lat), -np.cos(lon) * cl), axis=-1)


def sample_cube(faces, dirs):
    """faces: 6 × (N, N, 3) float (görüntü satırı 0 = üst). dirs: (..., 3). En yakın + çift doğrusal örnekleme."""
    n = faces[0].shape[0]
    d = dirs.reshape(-1, 3)
    ax = np.abs(d)
    major = ax.argmax(axis=1)
    out = np.zeros((d.shape[0], 3), np.float32)
    for i, (fwd, up) in enumerate(FACES):
        a = i // 2
        sgn = 1.0 if i % 2 == 0 else -1.0
        sel = (major == a) & (np.sign(d[:, a]) == sgn)
        if not sel.any():
            continue
        f = np.asarray(fwd, np.float32)
        u_ = np.asarray(up, np.float32)
        r = np.cross(f, u_)                                  # bakış uzayında +x (sağ) = ileri × yukarı
        dd = d[sel]
        z = dd @ f
        x = (dd @ r) / z
        y = (dd @ u_) / z
        # yüz görüntüsü: x −1..1 soldan sağa, y +1 üstte (görüntü satırı 0)
        px = (x * 0.5 + 0.5) * n - 0.5
        py = (0.5 - y * 0.5) * n - 0.5
        x0 = np.clip(np.floor(px).astype(int), 0, n - 1)
        y0 = np.clip(np.floor(py).astype(int), 0, n - 1)
        x1 = np.clip(x0 + 1, 0, n - 1)
        y1 = np.clip(y0 + 1, 0, n - 1)
        fx = np.clip(px - x0, 0, 1)[:, None]
        fy = np.clip(py - y0, 0, 1)[:, None]
        img = faces[i]
        out[sel] = ((img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy)
                    + (img[y1, x0] * (1 - fx) + img[y1, x1] * fx) * fy)
    return out.reshape(dirs.shape[:-1] + (3,))


# ------------------------------------------------------------ yakalama
class _Temporal:
    """Zamansal etkileri geçici kapatır; çıkışta eski durumu geri yükler."""

    def __init__(self, r):
        self.r = r

    def __enter__(self):
        p = self.r.post
        self.saved = [(o, o.enabled) for o in (p.taa, p.mblur, p.autoexp, p.flare)]
        self.scale = self.r.render_scale
        self.aperture = p.dof_aperture
        for o, _e in self.saved:
            o.enabled = False
        self.r.render_scale = 1.0
        p.dof_aperture = 0.0
        return self

    def __exit__(self, *exc):
        for o, e in self.saved:
            o.enabled = e
        self.r.render_scale = self.scale
        self.r.post.dof_aperture = self.aperture
        return False


def read_hdr_target(r):
    """Çizicinin HDR hedefi → (H, W, 3) float32, satır 0 üstte."""
    w, h = r.hdr.size
    a = np.frombuffer(r.hdr.read(), np.float16).reshape(h, w, 4)[::-1, :, :3].astype(np.float32)
    return np.ascontiguousarray(a)


def capture_hdr(view, folder):
    """Son karenin doğrusal ışınımını .hdr olarak kaydeder (çizicinin son boyutunda)."""
    r = view.r
    if r.hdr is None:
        return None
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, time.strftime("kozmogenis_%Y%m%d_%H%M%S.hdr"))
    return write_hdr(path, read_hdr_target(r))


def render_faces(view, face_size):
    """Kamera konumundan 6 küp yüzü HDR olarak çizer. Döndürür: 6 × (N, N, 3) float."""
    from .camera import Camera
    r = view.r
    ctx = view.ctx
    out_tex = ctx.texture((face_size, face_size), 4)
    out_fb = ctx.framebuffer(color_attachments=[out_tex])
    cam0 = view.cam
    faces = []
    try:
        with _Temporal(r):
            for fwd, up in FACES:
                c = Camera(fov=90.0, near=cam0.near, far=cam0.far)
                c.pos = np.asarray(cam0.pos, F32).copy()
                c.target = c.pos + np.asarray(fwd, F32)
                c.up = M.vec3(*up)                          # yüz görüntüsünde üst = up, sağ = ileri × up
                r.render(view.scene, c, out_fb, (face_size, face_size))
                faces.append(read_hdr_target(r))
    finally:
        out_fb.release()
        out_tex.release()
        r.cam = cam0
    return faces


def capture_panorama(view, folder, width=2048, face_size=None, ev=0.0):
    """Eşdikdörtgen 360° panorama: (hdr_yolu, png_yolu, süre)."""
    t0 = time.perf_counter()
    w = int(width) // 2 * 2
    h = w // 2
    n = int(face_size or max(64, min(2048, w // 4)))
    faces = render_faces(view, n)
    pano = sample_cube(faces, equirect_dirs(w, h))
    os.makedirs(folder, exist_ok=True)
    stem = os.path.join(folder, time.strftime("kozmogenis_360_%Y%m%d_%H%M%S"))
    hdr_path = write_hdr(stem + ".hdr", pano)
    expo = float(view.r.env.exposure) * (2.0 ** (float(getattr(view.r, "exposure_ev", 0.0)) + ev))
    png = to_srgb8(aces(pano * expo))
    png_path = stem + ".png"
    try:
        import pygame
        surf = pygame.image.frombuffer(np.ascontiguousarray(png).tobytes(), (w, h), "RGB")
        pygame.image.save(surf, png_path)
    except Exception:
        png_path = None
    return hdr_path, png_path, time.perf_counter() - t0
