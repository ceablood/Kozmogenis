# -*- coding: utf-8 -*-
"""
GPU motoru matematiği (numpy, float32). Kurallar:
  * Sağ el koordinatları: +X sağ, +Y yukarı, kamera -Z'ye bakar (OpenGL).
  * Matrisler satır-ana numpy dizileridir; GPU'ya giderken transpoze edilir (`to_gl`), çünkü GLSL sütun-ana bekler.
  * Noktalar sütun vektörüdür: p' = M @ p.
"""
import math

import numpy as np

F32 = np.float32
EPS = 1e-6


# ============================================================================ vektörler
def vec3(x=0.0, y=0.0, z=0.0):
    return np.array((x, y, z), F32)


def vec4(x=0.0, y=0.0, z=0.0, w=1.0):
    return np.array((x, y, z, w), F32)


def length(v):
    return float(np.sqrt(np.dot(v, v)))


def normalize(v):
    n = length(v)
    return (v / n).astype(F32) if n > EPS else np.zeros_like(v, dtype=F32)


def normalize_rows(a):
    n = np.linalg.norm(a, axis=-1, keepdims=True)
    return (a / np.maximum(n, EPS)).astype(F32)


def cross(a, b):
    return np.cross(a, b).astype(F32)


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def reflect(v, n):
    return v - 2.0 * np.dot(v, n) * n


def angle_between(a, b):
    a, b = normalize(a), normalize(b)
    return math.acos(clamp(float(np.dot(a, b)), -1.0, 1.0))


def wrap_angle(a):
    return (a + math.pi) % math.tau - math.pi


def damp(cur, target, rate, dt):
    """Kare hızından bağımsız üstel yaklaşma."""
    return target + (cur - target) * math.exp(-rate * dt)


# ============================================================================ matrisler
def identity():
    return np.eye(4, dtype=F32)


def translate(x, y=None, z=None):
    if y is None:
        x, y, z = x
    m = identity()
    m[0, 3], m[1, 3], m[2, 3] = x, y, z
    return m


def scale(x, y=None, z=None):
    if y is None:
        if np.isscalar(x):
            y = z = x
        else:
            x, y, z = x
    m = identity()
    m[0, 0], m[1, 1], m[2, 2] = x, y, z
    return m


def rotate_x(a):
    c, s = math.cos(a), math.sin(a)
    m = identity()
    m[1, 1], m[1, 2], m[2, 1], m[2, 2] = c, -s, s, c
    return m


def rotate_y(a):
    c, s = math.cos(a), math.sin(a)
    m = identity()
    m[0, 0], m[0, 2], m[2, 0], m[2, 2] = c, s, -s, c
    return m


def rotate_z(a):
    c, s = math.cos(a), math.sin(a)
    m = identity()
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = c, -s, s, c
    return m


def rotate_axis(axis, a):
    x, y, z = normalize(np.asarray(axis, F32))
    c, s = math.cos(a), math.sin(a)
    t = 1 - c
    m = identity()
    m[:3, :3] = ((t * x * x + c, t * x * y - s * z, t * x * z + s * y),
                 (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
                 (t * x * z - s * y, t * y * z + s * x, t * z * z + c))
    return m


def perspective(fovy_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fovy_deg) / 2)
    m = np.zeros((4, 4), F32)
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def ortho(left, right, bottom, top, near, far):
    m = identity()
    m[0, 0] = 2 / (right - left)
    m[1, 1] = 2 / (top - bottom)
    m[2, 2] = -2 / (far - near)
    m[0, 3] = -(right + left) / (right - left)
    m[1, 3] = -(top + bottom) / (top - bottom)
    m[2, 3] = -(far + near) / (far - near)
    return m


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, F32)
    f = normalize(np.asarray(target, F32) - eye)
    up = np.asarray(up, F32)
    if abs(float(np.dot(f, normalize(up)))) > 0.999:          # yukarıya paralel bakış
        up = np.array((0.0, 0.0, 1.0), F32)
    s = normalize(cross(f, up))
    u = cross(s, f)
    m = identity()
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[0, 3], m[1, 3], m[2, 3] = -np.dot(s, eye), -np.dot(u, eye), np.dot(f, eye)
    return m


def inverse(m):
    return np.linalg.inv(m).astype(F32)


def normal_matrix(model):
    """Normaller için ters-transpoze 3×3 (eşit olmayan ölçekte doğru)."""
    return np.linalg.inv(model[:3, :3]).T.astype(F32)


def to_gl(m):
    """GLSL'nin beklediği sütun-ana bayt dizisi."""
    return np.ascontiguousarray(m.T, dtype=F32).tobytes()


def transform_points(m, pts):
    """(N, 3) noktaları 4×4 matrisle dönüştürür (homojen bölme dahil)."""
    pts = np.asarray(pts, F32)
    h = np.concatenate((pts, np.ones((len(pts), 1), F32)), 1) @ m.T
    w = h[:, 3:4]
    return (h[:, :3] / np.where(np.abs(w) < EPS, 1.0, w)).astype(F32)


def transform_dirs(m, dirs):
    return (np.asarray(dirs, F32) @ m[:3, :3].T).astype(F32)


def compose(t=(0, 0, 0), r=None, s=(1, 1, 1)):
    """Öteleme · Dönme · Ölçek (TRS). r: dördey (x, y, z, w) ya da None."""
    m = scale(*s) if not np.isscalar(s) else scale(s)
    if r is not None:
        m = quat_to_mat(r) @ m
    return translate(*t) @ m


def decompose(m):
    t = m[:3, 3].copy()
    sx, sy, sz = (np.linalg.norm(m[:3, i]) for i in range(3))
    r = m[:3, :3] / np.array((sx, sy, sz), F32)
    q = mat_to_quat(r)
    return t, q, np.array((sx, sy, sz), F32)


# ============================================================================ dördeyler (x, y, z, w)
def quat(x=0.0, y=0.0, z=0.0, w=1.0):
    return np.array((x, y, z, w), F32)


def quat_axis(axis, a):
    ax = normalize(np.asarray(axis, F32))
    s = math.sin(a / 2)
    return np.array((ax[0] * s, ax[1] * s, ax[2] * s, math.cos(a / 2)), F32)


def quat_euler(yaw=0.0, pitch=0.0, roll=0.0):
    """Y (yaw) · X (pitch) · Z (roll) sırasıyla."""
    return quat_mul(quat_mul(quat_axis((0, 1, 0), yaw), quat_axis((1, 0, 0), pitch)), quat_axis((0, 0, 1), roll))


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array((aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz), F32)


def quat_conj(q):
    return np.array((-q[0], -q[1], -q[2], q[3]), F32)


def quat_rotate(q, v):
    qv = np.array((v[0], v[1], v[2], 0.0), F32)
    return quat_mul(quat_mul(q, qv), quat_conj(q))[:3]


def quat_normalize(q):
    n = float(np.linalg.norm(q))
    return (q / n).astype(F32) if n > EPS else quat()


def quat_slerp(a, b, t):
    d = float(np.dot(a, b))
    if d < 0:
        b, d = -b, -d
    if d > 0.9995:
        return quat_normalize(a + (b - a) * t)
    th = math.acos(clamp(d, -1, 1))
    s = math.sin(th)
    return ((math.sin((1 - t) * th) / s) * a + (math.sin(t * th) / s) * b).astype(F32)


def quat_to_mat(q):
    x, y, z, w = q
    m = identity()
    m[:3, :3] = ((1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
                 (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
                 (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)))
    return m


def mat_to_quat(r):
    tr = r[0, 0] + r[1, 1] + r[2, 2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2
        return quat_normalize(np.array(((r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s, 0.25 * s), F32))
    if r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2
        return quat_normalize(np.array((0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s, (r[2, 1] - r[1, 2]) / s), F32))
    if r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2
        return quat_normalize(np.array(((r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s, (r[0, 2] - r[2, 0]) / s), F32))
    s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2
    return quat_normalize(np.array(((r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s, (r[1, 0] - r[0, 1]) / s), F32))


# ============================================================================ sınır hacimleri
class AABB:
    __slots__ = ("lo", "hi")

    def __init__(self, lo, hi):
        self.lo = np.asarray(lo, F32)
        self.hi = np.asarray(hi, F32)

    @classmethod
    def from_points(cls, pts):
        pts = np.asarray(pts, F32).reshape(-1, 3)
        return cls(pts.min(0), pts.max(0))

    @classmethod
    def empty(cls):
        return cls((np.inf,) * 3, (-np.inf,) * 3)

    @property
    def center(self):
        return (self.lo + self.hi) * 0.5

    @property
    def size(self):
        return self.hi - self.lo

    @property
    def radius(self):
        return float(np.linalg.norm(self.hi - self.lo)) * 0.5

    def valid(self):
        return bool(np.all(self.hi >= self.lo))

    def merge(self, other):
        return AABB(np.minimum(self.lo, other.lo), np.maximum(self.hi, other.hi))

    def corners(self):
        lo, hi = self.lo, self.hi
        return np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], F32)

    def transformed(self, m):
        return AABB.from_points(transform_points(m, self.corners()))

    def contains(self, p):
        return bool(np.all(p >= self.lo) and np.all(p <= self.hi))

    def intersects(self, o):
        return bool(np.all(self.lo <= o.hi) and np.all(o.lo <= self.hi))

    def ray(self, origin, direction):
        """Işın kesişimi: giriş uzaklığı ya da None (slab yöntemi)."""
        inv = 1.0 / np.where(np.abs(direction) < EPS, EPS, direction)
        t1 = (self.lo - origin) * inv
        t2 = (self.hi - origin) * inv
        tmin = float(np.max(np.minimum(t1, t2)))
        tmax = float(np.min(np.maximum(t1, t2)))
        if tmax < max(tmin, 0.0):
            return None
        return tmin if tmin >= 0 else tmax

    def __repr__(self):
        return f"AABB({self.lo.tolist()}, {self.hi.tolist()})"


class Sphere:
    __slots__ = ("c", "r")

    def __init__(self, c, r):
        self.c = np.asarray(c, F32)
        self.r = float(r)

    def ray(self, origin, direction):
        oc = origin - self.c
        b = float(np.dot(oc, direction))
        c = float(np.dot(oc, oc)) - self.r * self.r
        disc = b * b - c
        if disc < 0:
            return None
        s = math.sqrt(disc)
        t = -b - s
        if t < 0:
            t = -b + s
        return t if t >= 0 else None


# ============================================================================ görüş konisi
class Frustum:
    """Görüntü-izdüşüm matrisinden 6 düzlem (Gribb-Hartmann). Düzlemler içe bakar."""

    def __init__(self, view_proj):
        m = view_proj
        p = np.array((m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]), F32)
        n = np.linalg.norm(p[:, :3], axis=1, keepdims=True)
        self.planes = (p / np.maximum(n, EPS)).astype(F32)

    def sphere(self, c, r):
        d = self.planes[:, :3] @ np.asarray(c, F32) + self.planes[:, 3]
        return bool(np.all(d > -r))

    def spheres(self, centers, radii):
        """Toplu test: (N, 3) merkez, (N,) yarıçap -> (N,) bool."""
        d = np.asarray(centers, F32) @ self.planes[:, :3].T + self.planes[:, 3]
        return np.all(d > -np.asarray(radii, F32)[:, None], axis=1)

    def aabb(self, box):
        for pl in self.planes:
            p = np.where(pl[:3] >= 0, box.hi, box.lo)           # en pozitif köşe
            if float(np.dot(pl[:3], p)) + pl[3] < 0:
                return False
        return True

    def corners(self, inv_view_proj):
        ndc = np.array([(x, y, z) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)], F32)
        return transform_points(inv_view_proj, ndc)


def frustum_slice_corners(inv_view, fovy_deg, aspect, near, far):
    """Kamera görüş konisinin [near, far] dilimindeki 8 köşesi (dünya uzayı) — kademeli gölgeler için."""
    th = math.tan(math.radians(fovy_deg) / 2)
    out = []
    for d in (near, far):
        h = th * d
        w = h * aspect
        for x, y in ((-w, -h), (w, -h), (w, h), (-w, h)):
            out.append((x, y, -d))
    return transform_points(inv_view, np.array(out, F32))


# ============================================================================ çeşitli
def ray_plane(origin, direction, n, d):
    """n·p + d = 0 düzlemiyle kesişim uzaklığı."""
    den = float(np.dot(n, direction))
    if abs(den) < EPS:
        return None
    t = -(float(np.dot(n, origin)) + d) / den
    return t if t >= 0 else None


def ray_triangle(origin, direction, a, b, c):
    """Möller–Trumbore: kesişim uzaklığı ya da None."""
    e1, e2 = b - a, c - a
    p = np.cross(direction, e2)
    det = float(np.dot(e1, p))
    if abs(det) < EPS:
        return None
    inv = 1.0 / det
    s = origin - a
    u = float(np.dot(s, p)) * inv
    if u < 0 or u > 1:
        return None
    q = np.cross(s, e1)
    v = float(np.dot(direction, q)) * inv
    if v < 0 or u + v > 1:
        return None
    t = float(np.dot(e2, q)) * inv
    return t if t > EPS else None


def halton(i, base):
    """Halton dizisi (TAA titreşimi, örnekleme çekirdekleri)."""
    f, r = 1.0, 0.0
    while i > 0:
        f /= base
        r += f * (i % base)
        i //= base
    return r


def hemisphere_kernel(n, seed=7):
    """SSAO için yarıküre örnek çekirdeği: merkeze yoğunlaşan dağılım."""
    rng = np.random.default_rng(seed)
    k = rng.normal(size=(n, 3)).astype(F32)
    k[:, 2] = np.abs(k[:, 2])
    k = normalize_rows(k)
    sc = np.linspace(0.1, 1.0, n, dtype=F32) ** 2
    return (k * (0.1 + 0.9 * sc)[:, None] * rng.uniform(0.2, 1.0, (n, 1)).astype(F32)).astype(F32)


def sun_direction(hour, lat_deg=18.0, season=0.0):
    """Saat (0–24) -> güneş yönü (dünya uzayı, güneşe doğru). Basitleştirilmiş: doğu +X, kuzey -Z."""
    ha = (hour - 12.0) / 12.0 * math.pi
    lat = math.radians(lat_deg)
    dec = math.radians(25.19 * season)                       # Mars eksen eğikliği ~25,19° (NASA)
    alt = math.asin(clamp(math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(ha), -1, 1))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(lat) - math.sin(lat) * math.cos(ha))
    return normalize(np.array((math.sin(az) * math.cos(alt), math.sin(alt), -math.cos(az) * math.cos(alt)), F32))
