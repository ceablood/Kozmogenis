# -*- coding: utf-8 -*-
"""
GEOMETRİ
MeshData (işlemci tarafı) — köşe dizileri ve üçgen indisleri:
  pos (N,3) · nrm (N,3) · uv (N,2) · tan (N,4: xyz + el yönü) · col (N,3, köşe rengi / malzeme maskesi)
İlkeller: kutu (yuvarlatılmış kenar seçeneği), UV küre, ikosfer, silindir, koni, kapsül, simit, düzlem ızgara,
kubbe, boru (yol boyunca), döndürme yüzeyi (lathe), çokgen çıkarma (extrude).
İşlemler: birleştirme, dönüşüm, düzgün/keskin normaller, teğetler (MikkTSpace yaklaşımı), kaynak (weld),
gürültüyle yer değiştirme, düz gölgelendirme için köşe ayırma, sınır kutusu.
GpuMesh — VBO/IBO ve program başına VAO; örnekleme (instancing) için ikinci tampon.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32
U32 = np.uint32


class MeshData:
    __slots__ = ("pos", "nrm", "uv", "tan", "col", "idx")

    def __init__(self, pos, idx, nrm=None, uv=None, col=None, tan=None):
        self.pos = np.asarray(pos, F32).reshape(-1, 3)
        self.idx = np.asarray(idx, U32).reshape(-1)
        n = len(self.pos)
        self.nrm = np.zeros((n, 3), F32) if nrm is None else np.asarray(nrm, F32).reshape(-1, 3)
        self.uv = np.zeros((n, 2), F32) if uv is None else np.asarray(uv, F32).reshape(-1, 2)
        self.col = np.ones((n, 3), F32) if col is None else np.broadcast_to(np.asarray(col, F32), (n, 3)).copy()
        self.tan = None if tan is None else np.asarray(tan, F32).reshape(-1, 4)
        if nrm is None:
            self.smooth_normals()

    # ------------------------------------------------------------ bilgiler
    @property
    def n_verts(self):
        return len(self.pos)

    @property
    def n_tris(self):
        return len(self.idx) // 3

    def bounds(self):
        return M.AABB.from_points(self.pos)

    def copy(self):
        return MeshData(self.pos.copy(), self.idx.copy(), self.nrm.copy(), self.uv.copy(), self.col.copy(),
                        None if self.tan is None else self.tan.copy())

    # ------------------------------------------------------------ normaller ve teğetler
    def face_normals(self):
        t = self.idx.reshape(-1, 3)
        a, b, c = self.pos[t[:, 0]], self.pos[t[:, 1]], self.pos[t[:, 2]]
        return np.cross(b - a, c - a)

    def smooth_normals(self):
        """Alan ağırlıklı köşe normalleri."""
        fn = self.face_normals()
        n = np.zeros_like(self.pos)
        t = self.idx.reshape(-1, 3)
        for k in range(3):
            np.add.at(n, t[:, k], fn)
        self.nrm = M.normalize_rows(n)
        return self

    def flat(self):
        """Her üçgene ayrı köşe: keskin kenarlı (alçak çokgen kaya, metal paneller)."""
        t = self.idx
        out = MeshData(self.pos[t], np.arange(len(t), dtype=U32), None, self.uv[t], self.col[t])
        fn = M.normalize_rows(out.face_normals())
        out.nrm = np.repeat(fn, 3, axis=0)
        return out

    def compute_tangents(self):
        """UV türevlerinden teğet + el yönü (normal haritaları için)."""
        t = self.idx.reshape(-1, 3)
        p0, p1, p2 = self.pos[t[:, 0]], self.pos[t[:, 1]], self.pos[t[:, 2]]
        w0, w1, w2 = self.uv[t[:, 0]], self.uv[t[:, 1]], self.uv[t[:, 2]]
        e1, e2 = p1 - p0, p2 - p0
        d1, d2 = w1 - w0, w2 - w0
        r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        r = np.where(np.abs(r) < 1e-12, 1.0, 1.0 / np.where(np.abs(r) < 1e-12, 1.0, r))
        sdir = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r[:, None]
        tdir = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r[:, None]
        T = np.zeros_like(self.pos)
        B = np.zeros_like(self.pos)
        for k in range(3):
            np.add.at(T, t[:, k], sdir)
            np.add.at(B, t[:, k], tdir)
        N = self.nrm
        T = T - N * np.sum(N * T, axis=1, keepdims=True)
        T = M.normalize_rows(T)
        bad = np.linalg.norm(T, axis=1) < 0.5                       # UV'siz bölgeler: rastgele dik vektör
        if bad.any():
            alt = np.cross(N[bad], np.array((0, 1, 0), F32))
            alt[np.linalg.norm(alt, axis=1) < 1e-3] = (1, 0, 0)
            T[bad] = M.normalize_rows(alt)
        w = np.where(np.sum(np.cross(N, T) * B, axis=1) < 0, -1.0, 1.0).astype(F32)
        self.tan = np.concatenate((T, w[:, None]), 1).astype(F32)
        return self

    # ------------------------------------------------------------ dönüşüm ve birleştirme
    def transform(self, m):
        self.pos = M.transform_points(m, self.pos)
        nm = M.normal_matrix(m)
        self.nrm = M.normalize_rows(self.nrm @ nm.T)
        if self.tan is not None:
            self.tan[:, :3] = M.normalize_rows(self.tan[:, :3] @ m[:3, :3].T)
        return self

    def translated(self, x, y, z):
        return self.copy().transform(M.translate(x, y, z))

    def paint(self, col):
        self.col[:] = np.asarray(col, F32)
        return self

    def scale_uv(self, su, sv=None):
        self.uv *= np.array((su, su if sv is None else sv), F32)
        return self

    @staticmethod
    def merge(parts):
        parts = [p for p in parts if p is not None and p.n_verts]
        if not parts:
            return MeshData(np.zeros((0, 3)), np.zeros(0))
        off = 0
        idx = []
        for p in parts:
            idx.append(p.idx + off)
            off += p.n_verts
        has_tan = all(p.tan is not None for p in parts)
        return MeshData(np.concatenate([p.pos for p in parts]), np.concatenate(idx),
                        np.concatenate([p.nrm for p in parts]), np.concatenate([p.uv for p in parts]),
                        np.concatenate([p.col for p in parts]),
                        np.concatenate([p.tan for p in parts]) if has_tan else None)

    def weld(self, eps=1e-4):
        """Aynı konumdaki köşeleri birleştirir (düzgün normal için)."""
        key = np.round(self.pos / eps).astype(np.int64)
        _u, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        inv = inv.reshape(-1)
        out = MeshData(self.pos[first], inv[self.idx].astype(U32), None, self.uv[first], self.col[first])
        return out

    def displace(self, amp, freq=1.0, seed=0, octaves=3):
        """Normal boyunca 3B değer gürültüsü (kayaların düzensiz yüzeyi)."""
        n = fbm3_np(self.pos * freq + seed * 7.31, octaves)
        self.pos = self.pos + self.nrm * (n[:, None] * amp)
        return self.smooth_normals()

    def interleave(self, with_tan=True):
        cols = [self.pos, self.nrm, self.uv, self.col]
        if with_tan:
            if self.tan is None:
                self.compute_tangents()
            cols.append(self.tan)
        return np.ascontiguousarray(np.concatenate(cols, 1), dtype=F32)


# ============================================================================ gürültü (işlemci)
def _hash3(ix, iy, iz):
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791)
    h = (h ^ (h >> 13)) * 1274126177
    return ((h ^ (h >> 16)) & 0xFFFF).astype(F32) / 65535.0


def vnoise3_np(p):
    p = np.asarray(p, np.float64)
    i = np.floor(p).astype(np.int64)
    f = p - i
    u = f * f * (3 - 2 * f)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = ((u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) * (u[:, 2] if dz else 1 - u[:, 2]))
                out = out + w * _hash3(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz)
    return (out * 2 - 1).astype(F32)


def fbm3_np(p, octaves=3):
    s, a = np.zeros(len(p), F32), 0.5
    q = np.asarray(p, F32)
    for _ in range(octaves):
        s += a * vnoise3_np(q)
        q = q * 2.03 + 11.7
        a *= 0.5
    return s


# ============================================================================ ilkeller
def box(w=1.0, h=1.0, d=1.0, uv_scale=1.0):
    """Merkezli kutu; her yüz ayrı (keskin kenar), UV metre başına uv_scale."""
    x, y, z = w / 2, h / 2, d / 2
    faces = [((1, 0, 0), ((x, -y, z), (x, -y, -z), (x, y, -z), (x, y, z)), (d, h)),
             ((-1, 0, 0), ((-x, -y, -z), (-x, -y, z), (-x, y, z), (-x, y, -z)), (d, h)),
             ((0, 1, 0), ((-x, y, z), (x, y, z), (x, y, -z), (-x, y, -z)), (w, d)),
             ((0, -1, 0), ((-x, -y, -z), (x, -y, -z), (x, -y, z), (-x, -y, z)), (w, d)),
             ((0, 0, 1), ((-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)), (w, h)),
             ((0, 0, -1), ((x, -y, -z), (-x, -y, -z), (-x, y, -z), (x, y, -z)), (w, h))]
    pos, nrm, uv, idx = [], [], [], []
    for k, (n, quad, (su, sv)) in enumerate(faces):
        pos += quad
        nrm += [n] * 4
        uv += [(0, 0), (su * uv_scale, 0), (su * uv_scale, sv * uv_scale), (0, sv * uv_scale)]
        b = k * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return MeshData(pos, idx, nrm, uv)


def rounded_box(w, h, d, r=0.08, seg=3):
    """Kenarları yuvarlatılmış kutu: küçük bir küreyi köşelere dağıtıp kutuya uydurur (gerçekçi panel kenarları)."""
    s = uv_sphere(r, seg * 4, seg * 2)
    p = s.pos.copy()
    sx, sy, sz = w / 2 - r, h / 2 - r, d / 2 - r
    p[:, 0] += np.where(p[:, 0] >= 0, sx, -sx)
    p[:, 1] += np.where(p[:, 1] >= 0, sy, -sy)
    p[:, 2] += np.where(p[:, 2] >= 0, sz, -sz)
    out = MeshData(p, s.idx, s.nrm.copy(), None)
    # kutu izdüşümlü UV
    an = np.abs(out.nrm)
    u = np.where(an[:, 0] > an[:, 1], np.where(an[:, 0] > an[:, 2], p[:, 2], p[:, 0]), np.where(an[:, 1] > an[:, 2], p[:, 0], p[:, 0]))
    v = np.where(an[:, 1] > np.maximum(an[:, 0], an[:, 2]), p[:, 2], p[:, 1])
    out.uv = np.stack((u, v), 1).astype(F32)
    return out


def uv_sphere(r=1.0, seg=24, rings=12, top=1.0):
    """top<1: üst kesit (kubbe için 0.5 = yarıküre)."""
    pos, nrm, uv = [], [], []
    rr = max(2, int(rings * top))
    for i in range(rr + 1):
        th = math.pi * (1 - top) + math.pi * top * (1 - i / rr) if top < 1 else math.pi * i / rings
        if top < 1:
            th = math.pi / 2 * (1 - i / rr) if top == 0.5 else math.pi * (1 - top * i / rr) - math.pi * (1 - top)
        for j in range(seg + 1):
            ph = math.tau * j / seg
            n = (math.sin(th) * math.cos(ph), math.cos(th), math.sin(th) * math.sin(ph))
            nrm.append(n)
            pos.append((n[0] * r, n[1] * r, n[2] * r))
            uv.append((j / seg, i / rr))
    idx = []
    for i in range(rr):
        for j in range(seg):
            a = i * (seg + 1) + j
            b = a + seg + 1
            idx += [a, a + 1, b, b, a + 1, b + 1]                    # saat yönünün tersi (dışa bakan)
    return MeshData(pos, idx, nrm, uv)


def dome(r=1.0, seg=32, rings=12):
    """Yarıküre (y >= 0), ekvatordan tepeye."""
    pos, nrm, uv = [], [], []
    for i in range(rings + 1):
        el = (math.pi / 2) * i / rings
        for j in range(seg + 1):
            az = math.tau * j / seg
            n = (math.cos(el) * math.cos(az), math.sin(el), math.cos(el) * math.sin(az))
            nrm.append(n)
            pos.append((n[0] * r, n[1] * r, n[2] * r))
            uv.append((j / seg * r * math.tau / 2, el * r))
    idx = []
    for i in range(rings):
        for j in range(seg):
            a = i * (seg + 1) + j
            b = a + seg + 1
            idx += [a, b, a + 1, b, b + 1, a + 1]                    # saat yönünün tersi (dışa bakan)
    return MeshData(pos, idx, nrm, uv)


def icosphere(r=1.0, subdiv=2):
    t = (1 + math.sqrt(5)) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    verts = [M.normalize(np.array(p, F32)) for p in v]
    cache = {}

    def mid(a, b):
        k = (min(a, b), max(a, b))
        if k not in cache:
            verts.append(M.normalize((verts[a] + verts[b]) * 0.5))
            cache[k] = len(verts) - 1
        return cache[k]
    for _ in range(subdiv):
        nf = []
        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    P = np.array(verts, F32)
    uv = np.stack((np.arctan2(P[:, 2], P[:, 0]) / math.tau + 0.5, np.arccos(np.clip(P[:, 1], -1, 1)) / math.pi), 1)
    return MeshData(P * r, np.array(f, U32), P.copy(), uv)


def cylinder(r=0.5, h=1.0, seg=24, caps=True, r_top=None):
    """Taban y=0, tepe y=h. r_top verilirse kesik koni."""
    rt = r if r_top is None else r_top
    pos, nrm, uv, idx = [], [], [], []
    slope = (r - rt) / max(h, 1e-6)
    for j in range(seg + 1):
        a = math.tau * j / seg
        c, s = math.cos(a), math.sin(a)
        n = M.normalize(np.array((c, slope, s), F32))
        pos += [(c * r, 0, s * r), (c * rt, h, s * rt)]
        nrm += [n, n]
        u = j / seg * math.tau * r
        uv += [(u, 0), (u, h)]
    for j in range(seg):
        a = j * 2
        idx += [a, a + 1, a + 2, a + 2, a + 1, a + 3]
    md = MeshData(pos, idx, nrm, uv)
    parts = [md]
    if caps:
        for y, rad, up in ((0.0, r, -1.0), (h, rt, 1.0)):
            if rad <= 1e-5:
                continue
            p = [(0, y, 0)] + [(math.cos(math.tau * j / seg) * rad, y, math.sin(math.tau * j / seg) * rad) for j in range(seg)]
            ii = []
            for j in range(seg):
                a, b = 1 + j, 1 + (j + 1) % seg
                ii += [0, b, a] if up > 0 else [0, a, b]
            u = [(q[0], q[2]) for q in p]
            parts.append(MeshData(p, ii, [(0, up, 0)] * len(p), u))
    return MeshData.merge(parts)


def cone(r=0.5, h=1.0, seg=24):
    return cylinder(r, h, seg, True, 0.0)


def capsule(r=0.2, h=1.0, seg=16, rings=6):
    """Dikey kapsül (taban y=0); insan uzuvları için."""
    body = cylinder(r, max(1e-3, h - 2 * r), seg, False).translated(0, r, 0)
    top = dome(r, seg, rings).translated(0, h - r, 0)
    bot = dome(r, seg, rings).transform(M.rotate_x(math.pi)).transform(M.translate(0, r, 0))
    return MeshData.merge([body, top, bot])


def torus(R=1.0, r=0.2, seg=32, sides=12):
    pos, nrm, uv, idx = [], [], [], []
    for i in range(seg + 1):
        a = math.tau * i / seg
        ca, sa = math.cos(a), math.sin(a)
        for j in range(sides + 1):
            b = math.tau * j / sides
            cb, sb = math.cos(b), math.sin(b)
            n = (ca * cb, sb, sa * cb)
            pos.append(((R + r * cb) * ca, r * sb, (R + r * cb) * sa))
            nrm.append(n)
            uv.append((i / seg * R * math.tau, j / sides * r * math.tau))
    for i in range(seg):
        for j in range(sides):
            a = i * (sides + 1) + j
            b = a + sides + 1
            idx += [a, a + 1, b, b, a + 1, b + 1]                    # dışa bakan
    return MeshData(pos, idx, nrm, uv)


def grid(w, d, nx, nz, height_fn=None):
    """XZ düzlemi ızgara (merkezli). height_fn(x, z) -> y (numpy dizileri)."""
    xs = np.linspace(-w / 2, w / 2, nx + 1, dtype=F32)
    zs = np.linspace(-d / 2, d / 2, nz + 1, dtype=F32)
    X, Z = np.meshgrid(xs, zs, indexing="xy")
    Y = height_fn(X, Z).astype(F32) if height_fn else np.zeros_like(X)
    pos = np.stack((X, Y, Z), -1).reshape(-1, 3)
    uv = np.stack((X, Z), -1).reshape(-1, 2)
    idx = grid_indices(nx, nz)
    return MeshData(pos, idx, None, uv)


def grid_indices(nx, nz):
    i = np.arange(nz)[:, None] * (nx + 1) + np.arange(nx)[None, :]
    a, b, c, d = i, i + 1, i + nx + 1, i + nx + 2
    return np.stack((a, c, b, b, c, d), -1).reshape(-1).astype(U32)


def lathe(profile, seg=32):
    """Döndürme yüzeyi: profile [(yarıçap, y)] -> Y ekseni etrafında."""
    prof = np.asarray(profile, F32)
    n = len(prof)
    pos, uv = [], []
    acc = np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))))
    for j in range(seg + 1):
        a = math.tau * j / seg
        c, s = math.cos(a), math.sin(a)
        for k in range(n):
            r, y = prof[k]
            pos.append((c * r, y, s * r))
            uv.append((j / seg * math.tau * max(prof[:, 0].max(), 1e-3), acc[k]))
    idx = []
    for j in range(seg):
        for k in range(n - 1):
            a = j * n + k
            b = a + n
            idx += [a, a + 1, b, b, a + 1, b + 1]
    md = MeshData(pos, idx, None, uv)
    return md.weld(1e-5) if prof[0, 0] < 1e-4 or prof[-1, 0] < 1e-4 else md


def tube(path, r=0.3, seg=12, closed=False):
    """Yol boyunca boru (paralel taşıma çerçevesi: bükümsüz)."""
    P = np.asarray(path, F32)
    n = len(P)
    T = np.gradient(P, axis=0)
    T = M.normalize_rows(T)
    up = np.array((0, 1, 0), F32) if abs(T[0][1]) < 0.9 else np.array((1, 0, 0), F32)
    Nn = M.normalize(np.cross(T[0], up))
    frames = []
    for i in range(n):
        if i:
            b = np.cross(T[i - 1], T[i])
            if np.linalg.norm(b) > 1e-6:
                ang = math.acos(M.clamp(float(np.dot(T[i - 1], T[i])), -1, 1))
                Nn = (M.rotate_axis(b, ang)[:3, :3] @ Nn).astype(F32)
        B = np.cross(T[i], Nn)
        frames.append((Nn.copy(), B))
    pos, nrm, uv, idx = [], [], [], []
    L = np.concatenate(([0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))))
    for i in range(n):
        Nf, Bf = frames[i]
        for j in range(seg + 1):
            a = math.tau * j / seg
            d = Nf * math.cos(a) + Bf * math.sin(a)
            pos.append(P[i] + d * r)
            nrm.append(d)
            uv.append((j / seg * math.tau * r, L[i]))
    for i in range(n - 1):
        for j in range(seg):
            a = i * (seg + 1) + j
            b = a + seg + 1
            idx += [a, a + 1, b, a + 1, b + 1, b]                    # dışa bakan
    return MeshData(pos, idx, nrm, uv)


def extrude(poly, h, cap=True):
    """XZ çokgenini (saat yönünün tersi) Y boyunca yükseltir. Konveks kapak (yelpaze üçgenleme)."""
    P = np.asarray(poly, F32)
    n = len(P)
    parts = []
    for k in range(n):
        a, b = P[k], P[(k + 1) % n]
        e = b - a
        nrm = M.normalize(np.array((e[1], 0, -e[0]), F32))
        L = float(np.linalg.norm(e))
        q = [(a[0], 0, a[1]), (b[0], 0, b[1]), (b[0], h, b[1]), (a[0], h, a[1])]
        parts.append(MeshData(q, [0, 2, 1, 0, 3, 2], [nrm] * 4, [(0, 0), (L, 0), (L, h), (0, h)]))
    if cap:
        top = [(p[0], h, p[1]) for p in P]
        ii = []
        for k in range(1, n - 1):
            ii += [0, k + 1, k]
        parts.append(MeshData(top, ii, [(0, 1, 0)] * n, P))
    return MeshData.merge(parts)


# ============================================================================ GPU tarafı
VERTEX_FMT = "3f 3f 2f 3f 4f"
VERTEX_ATTRS = ("in_pos", "in_nrm", "in_uv", "in_col", "in_tan")


class GpuMesh:
    """Bir MeshData'nın ekran kartındaki kopyası. VAO'lar programa göre tembel kurulur."""

    def __init__(self, ctx, data, name=""):
        self.ctx = ctx
        self.name = name
        self.n_idx = len(data.idx)
        self.n_verts = data.n_verts
        self.bounds = data.bounds() if data.n_verts else M.AABB((0, 0, 0), (0, 0, 0))
        self.vbo = ctx.buffer(data.interleave(True).tobytes())
        self.ibo = ctx.buffer(data.idx.astype(U32).tobytes())
        self.vaos = {}
        self.inst = None
        self.inst_count = 0
        self.inst_cap = 0

    def set_instances(self, mats, colors=None):
        """Örnekleme verisi: (N, 4, 4) model matrisleri (+ isteğe bağlı (N, 4) renk/parametre)."""
        n = len(mats)
        data = np.empty((n, 20), F32)
        data[:, :16] = np.transpose(np.asarray(mats, F32), (0, 2, 1)).reshape(n, 16)
        data[:, 16:] = 1.0 if colors is None else np.asarray(colors, F32).reshape(n, 4)
        raw = data.tobytes()
        if self.inst is None or n > self.inst_cap:
            if self.inst is not None:
                self.inst.release()
            self.inst_cap = max(n, 16)
            self.inst = self.ctx.buffer(reserve=self.inst_cap * 80)
            for k in [k for k in self.vaos if k[1]]:
                self.vaos.pop(k).release()
        self.inst.write(raw)
        self.inst_count = n

    def vao(self, program, instanced=False):
        key = (id(program.prog), instanced)
        v = self.vaos.get(key)
        if v is None:
            mem = program.members
            fmt, attrs = [], []
            for f, a in zip(VERTEX_FMT.split(), VERTEX_ATTRS):
                if a in mem:
                    fmt.append(f)
                    attrs.append(a)
                else:
                    fmt.append(f"{int(f[:-1]) * 4}x")                # programın kullanmadığı alan: atla
            content = [(self.vbo, " ".join(fmt), *attrs)]
            if instanced and self.inst is not None:
                ifmt, iattrs = [], []
                for f, a in (("16f", "in_model"), ("4f", "in_ipar")):
                    if a in mem:
                        ifmt.append(f)
                        iattrs.append(a)
                    else:
                        ifmt.append(f"{int(f[:-1]) * 4}x")
                content.append((self.inst, " ".join(ifmt) + "/i", *iattrs))
            v = self.vaos[key] = self.ctx.vertex_array(program.prog, content, self.ibo)
        return v

    def draw(self, program, instanced=False, mode=None):
        import moderngl
        v = self.vao(program, instanced)
        if instanced:
            if self.inst_count:
                v.render(mode or moderngl.TRIANGLES, instances=self.inst_count)
        else:
            v.render(mode or moderngl.TRIANGLES)

    def release(self):
        for v in self.vaos.values():
            v.release()
        self.vaos.clear()
        for b in (self.vbo, self.ibo, self.inst):
            if b is not None:
                b.release()


# ============================================================================ bitkiler
def leaf_blade(length=0.3, width=0.09, bend=0.35, segs=5):
    """Tek yaprak: uzunluk boyunca daralan ve aşağı kıvrılan şerit (UV: u enine 0..1, v boyuna 0..1).
    Yaprak +z yönüne uzanır, tabanı orijindedir; kıvrım y'de parabol (bend × v²)."""
    pos, uv = [], []
    for i in range(segs + 1):
        v = i / segs
        w = width * math.sin(math.pi * min(0.98, 0.12 + v * 0.88))     # taban dar, orta geniş, uç sivri
        z = length * v
        y = length * (0.35 * v - bend * v * v)
        for u in (0.0, 1.0):
            pos.append(((u - 0.5) * w, y, z))
            uv.append((u, v))
    idx = []
    for i in range(segs):
        a = i * 2
        idx += [a, a + 2, a + 1, a + 1, a + 2, a + 3]
    return MeshData(np.array(pos, F32), np.array(idx, U32), None, np.array(uv, F32))


def leafy_plant(seed=0, n_leaves=9, height=0.35, leaf_len=0.26):
    """Hidroponik bitki (marul/fasulye benzeri): ince gövde + altın açı (137,5°) ile dizilmiş yapraklar.
    Yukarıdaki yapraklar kısa ve dik, alttakiler uzun ve sarkık (gerçek bitkilerin yaprak dizilişi)."""
    rng = np.random.default_rng(seed)
    parts = [cylinder(0.012, height, 6, False).paint((0.35, 0.55, 0.22))]
    golden = math.radians(137.5)
    for i in range(n_leaves):
        t = i / max(1, n_leaves - 1)
        y = height * (0.15 + 0.85 * t)
        L = leaf_len * (1.15 - 0.55 * t) * rng.uniform(0.85, 1.1)
        b = leaf_blade(L, L * 0.38, 0.25 + 0.4 * (1 - t), 5)
        ang = i * golden + rng.uniform(-0.2, 0.2)
        tilt = -0.25 - 0.6 * t                                   # üsttekiler daha dik
        m = M.translate(0, y, 0) @ M.rotate_y(ang) @ M.rotate_x(tilt)
        parts.append(b.transform(m))
    return MeshData.merge(parts)
