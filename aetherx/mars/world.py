# -*- coding: utf-8 -*-
"""
MARS DÜNYASI — 200 m × 200 m keşif alanı, ortada koloni.
Arazi analitik bir yükseklik fonksiyonudur (kum tepeleri + kraterler + yapı temellerinde düzleştirme); her yerde aynı
sonucu verdiği için çizim, çarpışma, NPC'ler ve rover aynı yüzeyi kullanır.
Ölçek: 1 birim = 1 metre. Mars yerçekimi 3,71 m/s² (NASA) — rover ve zıplama bunu kullanır.
Yapıların yerleri ve keşif bölgeleri OYUN TASARIMIDIR (gerçek bir Mars bölgesinin haritası değildir).
"""
import math
import random

import numpy as np

from ..colony3d import Mesh, pack_faces, concat_packs, _v

F32 = np.float32
SIZE = 200.0
HALF = SIZE / 2
CHUNK = 25.0
NCH = int(SIZE / CHUNK)                  # 8 × 8 parça
LOD_STEP = (2.5, 5.0, 12.5)              # parça başına ızgara aralığı (yakın, orta, uzak)
GRAV = 3.71

SAND = (164, 108, 76)
SAND2 = (136, 88, 62)
DARK = (98, 64, 48)
WALL = (204, 198, 188)
TRIM = (72, 80, 96)
STEEL = (150, 156, 166)
GLASS = (70, 110, 150)

# ad, tür, merkez (x, z), ayak izi (g, d), yükseklik, açıklama
STRUCTURES = [
    ("control", "Kontrol Merkezi", (0.0, -6.0), (12.0, 9.0), 5.0, "Koloninin beyni: görevler, NASA ve TÜBİTAK veri ekranları."),
    ("hab_a", "Yaşam Alanı A", (-19.0, -5.0), (10.0, 10.0), 5.0, "Basınçlı yaşam kubbesi: yatakhane ve mutfak."),
    ("hab_b", "Yaşam Alanı B", (-17.0, 9.0), (9.0, 9.0), 4.5, "Basınçlı yaşam kubbesi: revir ve dinlenme alanı."),
    ("hab_c", "Yaşam Alanı C", (-30.0, 3.0), (8.0, 8.0), 4.0, "Basınçlı yaşam kubbesi: spor salonu."),
    ("lab", "Araştırma Laboratuvarı", (15.0, -11.0), (11.0, 8.0), 4.5, "Numune analizi: kaya, buz ve toz örnekleri."),
    ("energy", "Enerji Merkezi", (28.0, 9.0), (16.0, 14.0), 3.0, "Güneş paneli tarlası ve küçük fisyon reaktörü."),
    ("hangar", "Araç Hangarı", (-4.0, 19.0), (13.0, 10.0), 6.0, "Rover garajı ve şarj istasyonu."),
    ("depot", "Depolar", (15.0, 16.0), (10.0, 8.0), 3.0, "Malzeme, yedek parça ve numune depoları."),
    ("greenhouse", "Sera", (-31.0, -17.0), (12.0, 7.0), 3.5, "Hidroponik sera: koloninin taze besini."),
    ("comms", "İletişim Kulesi", (7.0, -21.0), (4.0, 4.0), 14.0, "Dünya ile bağlantı: gecikme Dünya-Mars uzaklığına göre 3–22 dk."),
    ("pad", "Roket Alanı", (0.0, -48.0), (18.0, 18.0), 1.0, "Fırlatma ve iniş rampası."),
]

# keşif bölgeleri: ad, (x, z), yarıçap, açıklama, numune türü
ZONES = [
    ("crater", "Büyük Krater", (58.0, 42.0), 18.0, "Çarpma krateri: tabanında katmanlı kayaçlar.", "kayaç"),
    ("ice", "Buz Yatağı", (-58.0, -52.0), 10.0, "Gölgeli yamaçta yüzeye yakın su buzu (oyun senaryosu).", "buz"),
    ("outcrop", "Kaya Mostrası", (55.0, -58.0), 12.0, "Rüzgârın aşındırdığı tortul katmanlar.", "tortul kayaç"),
    ("dunes", "Kum Tepeleri", (-60.0, 52.0), 16.0, "Bazaltik koyu kum tepeleri.", "kum"),
    ("meteor", "Göktaşı Alanı", (70.0, -6.0), 6.0, "Demir-nikel göktaşı parçaları.", "göktaşı"),
]

CRATERS = [(58.0, 42.0, 18.0, 4.5), (-70.0, -10.0, 9.0, 2.2), (30.0, -70.0, 7.0, 1.6), (-35.0, 70.0, 6.0, 1.2),
           (80.0, 75.0, 5.0, 1.0), (-82.0, -78.0, 8.0, 1.8)]


def on_road(x, z):
    """Sıkıştırılmış yollar: hangar önünden doğu-batı, yaşam alanları ile kontrol merkezi arasından rampaya kuzey-güney."""
    return ((abs(x + 10.0) < 2.6 and -46.0 < z < 13.0) or (abs(z - 9.5) < 2.4 and -12.0 < x < 19.0)
            or (abs(z + 45.0) < 2.6 and -12.0 < x < 2.0))


def _rect(s):
    (cx, cz), (w, d) = s[2], s[3]
    return cx - w / 2, cz - d / 2, cx + w / 2, cz + d / 2


TUNNELS = [("hab_a", "hab_b"), ("hab_a", "hab_c")]      # basınçlı bağlantı tünelleri (C'nin kapısı açık kalsın diye B-C yok)


def tube_mesh(m, x0, z0, x1, z1, y, r=0.85, col=(196, 192, 184), seg=8):
    """İki nokta arasında yatay sekizgen tünel + halka destekleri."""
    dx, dz = x1 - x0, z1 - z0
    L = math.hypot(dx, dz)
    if L < 0.1:
        return
    ux, uz = dx / L, dz / L
    px, pz = -uz, ux
    c = _v((x0 + x1) / 2, y, (z0 + z1) / 2)
    ring = [(math.cos(math.tau * q / seg) * r, math.sin(math.tau * q / seg) * r) for q in range(seg)]
    for q in range(seg):
        (a0, b0), (a1, b1) = ring[q], ring[(q + 1) % seg]
        if b0 < -0.6 * r and b1 < -0.6 * r:
            continue                                         # alt yüz zemine gömülü
        P = [_v(x0 + px * a0, y + b0, z0 + pz * a0), _v(x0 + px * a1, y + b1, z0 + pz * a1),
             _v(x1 + px * a1, y + b1, z1 + pz * a1), _v(x1 + px * a0, y + b0, z1 + pz * a0)]
        m.quad(P, col, c)
    n = max(1, int(L / 3))
    for k in range(1, n):                                    # destek halkaları
        t = k / n
        cx, cz = x0 + dx * t, z0 + dz * t
        for q in range(seg):
            (a0, b0), (a1, b1) = ring[q], ring[(q + 1) % seg]
            if b0 < -0.6 * r and b1 < -0.6 * r:
                continue
            w = 0.12
            P = [_v(cx - ux * w + px * a0 * 1.08, y + b0 * 1.08, cz - uz * w + pz * a0 * 1.08),
                 _v(cx - ux * w + px * a1 * 1.08, y + b1 * 1.08, cz - uz * w + pz * a1 * 1.08),
                 _v(cx + ux * w + px * a1 * 1.08, y + b1 * 1.08, cz + uz * w + pz * a1 * 1.08),
                 _v(cx + ux * w + px * a0 * 1.08, y + b0 * 1.08, cz + uz * w + pz * a0 * 1.08)]
            m.quad(P, (150, 154, 162), _v(cx, y, cz))


class World:
    def __init__(self, seed=4207):
        self.seed = seed
        self.rng = random.Random(seed)
        self.structures = [dict(key=s[0], name=s[1], x=s[2][0], z=s[2][1], w=s[3][0], d=s[3][1], h=s[4], desc=s[5])
                           for s in STRUCTURES]
        self.zones = [dict(key=z[0], name=z[1], x=z[2][0], z=z[2][1], r=z[3], desc=z[4], sample=z[5]) for z in ZONES]
        self.rocks = []
        self._make_rocks()
        self.grid_res = 1.0
        self.gn = int(SIZE / self.grid_res)
        self.blocked = np.zeros((self.gn, self.gn), bool)
        self._make_grid()
        self.chunks = {}                       # (i, j, lod) -> paket (tembel kurulur)
        self.static = {}                       # (i, j) -> nesne paketi (kayalar + yapılar)
        self.lights = []                       # gece ışıkları (x, y, z)

    # ------------------------------------------------------------ yükseklik
    def height(self, x, z):
        """Skaler ya da numpy dizisi kabul eder."""
        x = np.asarray(x, F32)
        z = np.asarray(z, F32)
        h = (0.55 * np.sin(x * 0.045 + 1.3) * np.cos(z * 0.038 - 0.7) + 0.35 * np.sin(x * 0.11 + z * 0.07)
             + 0.18 * np.sin(x * 0.23 - z * 0.19) + 0.9 * np.sin(z * 0.021 + 2.0))
        for cx, cz, r, dep in CRATERS:
            d = np.sqrt((x - cx) ** 2 + (z - cz) ** 2) / r
            h = h - dep * np.clip(1 - d * d, 0, 1) + dep * 0.35 * np.exp(-((d - 1.0) / 0.22) ** 2)
        # koloni zemini: yapıların altı ve yollar düzleşir
        flat = np.exp(-((x / 46.0) ** 2 + ((z + 8) / 40.0) ** 2) ** 2)
        pad = np.exp(-((x / 14.0) ** 2 + ((z + 48) / 14.0) ** 2) ** 2)
        k = np.clip(flat + pad, 0, 1)
        return (h * (1 - k) + 0.0 * k).astype(F32)

    def h(self, x, z):
        return float(self.height(x, z))

    def normal(self, x, z):
        e = 0.5
        hx = self.h(x + e, z) - self.h(x - e, z)
        hz = self.h(x, z + e) - self.h(x, z - e)
        n = np.array((-hx, 2 * e, -hz), F32)
        return n / np.linalg.norm(n)

    # ------------------------------------------------------------ kayalar ve ızgara
    def _make_rocks(self):
        r = self.rng
        for _ in range(520):
            x, z = r.uniform(-HALF + 3, HALF - 3), r.uniform(-HALF + 3, HALF - 3)
            if abs(x) < 40 and -30 < z < 28 or (abs(x) < 12 and -60 < z < -36):
                continue                                  # koloni ve rampa temiz
            if on_road(x, z) or on_road(x + 1.5, z) or on_road(x - 1.5, z) or on_road(x, z + 1.5) or on_road(x, z - 1.5):
                continue                                  # yol
            s = r.uniform(0.25, 0.9) if r.random() < 0.85 else r.uniform(1.0, 2.4)
            self.rocks.append((x, z, s, r.uniform(0, math.tau), r.random()))
        for zn in self.zones:                             # bölgelerde ek kaya ve numune parçaları
            for _ in range(14):
                a, d = r.uniform(0, math.tau), r.uniform(0, zn["r"] * 0.8)
                self.rocks.append((zn["x"] + math.cos(a) * d, zn["z"] + math.sin(a) * d, r.uniform(0.3, 1.1),
                                   r.uniform(0, math.tau), r.random()))

    def _cell(self, x, z):
        return int((x + HALF) / self.grid_res), int((z + HALF) / self.grid_res)

    def _make_grid(self):
        for s in self.structures:
            if s["key"] == "pad":
                continue                                  # rampa üstünde yürünür
            x0, z0, x1, z1 = _rect((0, 0, (s["x"], s["z"]), (s["w"], s["d"])))
            i0, j0 = self._cell(x0, z0)
            i1, j1 = self._cell(x1, z1)
            self.blocked[max(0, i0):min(self.gn, i1 + 1), max(0, j0):min(self.gn, j1 + 1)] = True
        for x, z, s, _a, _t in self.rocks:
            if s >= 0.7:
                i, j = self._cell(x, z)
                rr = int(math.ceil(s * 0.8))
                self.blocked[max(0, i - rr + 1):min(self.gn, i + rr), max(0, j - rr + 1):min(self.gn, j + rr)] = True
        for a, b in TUNNELS:                               # tüneller yürünemez
            sa, sb = self.structure(a), self.structure(b)
            for k in range(41):
                t = k / 40
                x, z = sa["x"] + (sb["x"] - sa["x"]) * t, sa["z"] + (sb["z"] - sa["z"]) * t
                i, j = self._cell(x, z)
                self.blocked[max(0, i - 1):i + 2, max(0, j - 1):j + 2] = True
        for s in self.structures:                          # kapı önleri her zaman açık
            dx, dz = self.door(s)
            i, j = self._cell(dx, dz)
            self.blocked[max(0, i - 1):i + 2, max(0, j - 1):j + 2] = False
        b = self.blocked                                   # dünya sınırı
        b[0, :] = b[-1, :] = b[:, 0] = b[:, -1] = True

    def is_blocked(self, x, z):
        i, j = self._cell(x, z)
        if not (0 <= i < self.gn and 0 <= j < self.gn):
            return True
        return bool(self.blocked[i, j])

    def door(self, s):
        """Yapının giriş noktası: koloni merkezine bakan yüzün önü."""
        cx, cz = s["x"], s["z"]
        if s["key"] == "pad":
            return cx, cz + s["d"] / 2 + 1.5
        if s["key"] == "lab":                                 # batı yüzü Kontrol Merkezi'ne çok yakın: kuzeyden girilir
            return cx, cz + s["d"] / 2 + 1.2
        if abs(cx) > abs(cz + 4):
            return cx - math.copysign(s["w"] / 2 + 1.2, cx), cz
        return cx, cz - math.copysign(s["d"] / 2 + 1.2, cz + 4)

    def structure(self, key):
        return next((s for s in self.structures if s["key"] == key), None)

    # ------------------------------------------------------------ arazi parçaları (LOD)
    def chunk_pack(self, i, j, lod):
        key = (i, j, lod)
        pk = self.chunks.get(key)
        if pk is None:
            pk = self._build_chunk(i, j, LOD_STEP[lod])
            self.chunks[key] = pk
        return pk

    def _build_chunk(self, i, j, step):
        x0, z0 = -HALF + i * CHUNK, -HALF + j * CHUNK
        n = int(round(CHUNK / step))
        xs = x0 + np.arange(n + 1, dtype=F32) * step
        zs = z0 + np.arange(n + 1, dtype=F32) * step
        X, Z = np.meshgrid(xs, zs, indexing="ij")
        Y = self.height(X, Z)
        faces = []
        r = random.Random(i * 97 + j * 13 + int(step * 10))
        for a in range(n):
            for b in range(n):
                p = [_v(X[a, b], Y[a, b], Z[a, b]), _v(X[a + 1, b], Y[a + 1, b], Z[a + 1, b]),
                     _v(X[a + 1, b + 1], Y[a + 1, b + 1], Z[a + 1, b + 1]), _v(X[a, b + 1], Y[a, b + 1], Z[a, b + 1])]
                cx, cz = float(X[a, b] + step / 2), float(Z[a, b] + step / 2)
                hy = float(Y[a:a + 2, b:b + 2].mean())
                t = 0.5 + 0.5 * math.sin(cx * 0.31 + cz * 0.17) * math.cos(cz * 0.23)
                t = min(1.0, max(0.0, t * 0.85 + r.random() * 0.12))
                col = [SAND[k] * (1 - t) + SAND2[k] * t for k in range(3)]
                slope = abs(float(Y[a + 1, b] - Y[a, b])) + abs(float(Y[a, b + 1] - Y[a, b]))
                if slope / step > 0.45:                       # dik yamaç: açığa çıkmış koyu ana kaya
                    k = min(1.0, (slope / step - 0.45) * 1.6)
                    col = [col[c] * (1 - k * 0.6) + (92, 70, 62)[c] * k * 0.6 for c in range(3)]
                if hy < -1.0:                                # krater tabanı ve çukurlar koyu
                    k = min(1.0, (-1.0 - hy) / 3.0)
                    col = [col[c] * (1 - k) + DARK[c] * k for c in range(3)]
                if on_road(cx, cz):                          # sıkıştırılmış yol
                    col = [c * 0.82 for c in col]
                faces.append((p, tuple(int(c) for c in col), _v(cx, hy - 5, cz), False, 0.0))
        return pack_faces(faces)

    # ------------------------------------------------------------ nesneler (kaya + yapı) parça başına
    def objects_pack(self, i, j):
        key = (i, j)
        if key not in self.static:
            self.static[key] = self._build_objects(i, j)
        return self.static[key]

    def _in_chunk(self, x, z, i, j):
        return int((x + HALF) // CHUNK) == i and int((z + HALF) // CHUNK) == j

    def _build_objects(self, i, j):
        small, big = Mesh(), Mesh()
        for x, z, s, a, t in self.rocks:
            if self._in_chunk(x, z, i, j):
                rock_mesh(small if s < 0.7 else big, x, self.h(x, z), z, s, a, t)
        for st in self.structures:
            if self._in_chunk(st["x"], st["z"], i, j):
                structure_mesh(big, st, self.h(st["x"], st["z"]), self.lights)
        for a, b in TUNNELS:
            sa, sb = self.structure(a), self.structure(b)
            mx, mz = (sa["x"] + sb["x"]) / 2, (sa["z"] + sb["z"]) / 2
            if self._in_chunk(mx, mz, i, j):
                ra, rb = min(sa["w"], sa["d"]) / 2, min(sb["w"], sb["d"]) / 2
                dx, dz = sb["x"] - sa["x"], sb["z"] - sa["z"]
                L = math.hypot(dx, dz)
                tube_mesh(big, sa["x"] + dx / L * (ra - 0.3), sa["z"] + dz / L * (ra - 0.3),
                          sb["x"] - dx / L * (rb - 0.3), sb["z"] - dz / L * (rb - 0.3), self.h(mx, mz) + 0.95)
        return pack_faces(small.faces), pack_faces(big.faces)


# =========================================================================== modeller
def rock_mesh(m, x, y, z, s, a, t):
    """Alçak çokgen kaya: düzensiz sekizgen tabanlı, eğik tepeli."""
    col = (int(120 + 40 * t), int(70 + 22 * t), int(48 + 14 * t))
    k = 7
    base, top = [], []
    for q in range(k):
        b = a + math.tau * q / k
        rr = s * (0.75 + 0.35 * math.sin(q * 2.3 + t * 9))
        base.append(_v(x + math.cos(b) * rr, y - 0.08, z + math.sin(b) * rr))
        top.append(_v(x + math.cos(b) * rr * 0.6, y + s * (0.55 + 0.25 * math.sin(q * 1.7 + t * 5)), z + math.sin(b) * rr * 0.6))
    c = _v(x, y + s * 0.3, z)
    for q in range(k):
        q2 = (q + 1) % k
        m.quad([base[q], base[q2], top[q2], top[q]], col, c)
    peak = _v(x + s * 0.1, y + s * 0.95, z - s * 0.08)
    for q in range(k):
        m.quad([top[q], top[(q + 1) % k], peak], (min(255, col[0] + 14), col[1] + 6, col[2] + 4), c)


def structure_mesh(m, s, y, lights):
    k = s["key"]
    cx, cz, w, d, h = s["x"], s["z"], s["w"], s["d"], s["h"]
    m.box(cx, cz, y - 0.3, w + 0.8, d + 0.8, 0.45, (120, 116, 112), side_col=(96, 92, 90))    # temel plaka
    y0 = y + 0.15
    if k.startswith("hab"):
        r = min(w, d) / 2
        m.cyl(cx, cz, y0, r, 1.0, WALL, seg=22, cap=False)
        m.cyl(cx, cz, y0 + 0.95, r + 0.06, 0.12, (150, 154, 162), seg=22, cap=False)          # kubbe bileziği
        m.dome(cx, cz, y0 + 1.0, r, (222, 216, 206), seg=22, rings=7, window_ring=2)
        m.box(cx, cz - r - 0.6, y0, 2.2, 1.6, 2.4, (200, 196, 190))        # hava kilidi
        m.panel([_v(cx - 0.6, y0 + 0.2, cz - r - 1.41), _v(cx + 0.6, y0 + 0.2, cz - r - 1.41),
                 _v(cx + 0.6, y0 + 2.0, cz - r - 1.41), _v(cx - 0.6, y0 + 2.0, cz - r - 1.41)], (60, 70, 86), emit=0.4)
        lights.append((cx, y0 + r + 1.2, cz))
    elif k == "control":
        m.box(cx, cz, y0, w, d, 3.2, WALL, side_col=(214, 208, 198))
        m.box(cx, cz, y0 + 3.2, w * 0.6, d * 0.6, 1.4, (200, 204, 210))
        m.dome(cx, cz, y0 + 4.6, 2.2, GLASS, seg=12, rings=3, window_ring=0)
        for q in range(5):                                    # şerit pencereler
            x = cx - w / 2 + 1.4 + q * (w - 2.8) / 4
            m.panel([_v(x - 0.7, y0 + 1.4, cz - d / 2 - 0.02), _v(x + 0.7, y0 + 1.4, cz - d / 2 - 0.02),
                     _v(x + 0.7, y0 + 2.5, cz - d / 2 - 0.02), _v(x - 0.7, y0 + 2.5, cz - d / 2 - 0.02)], (90, 150, 200), emit=0.8)
        m.cyl(cx + w / 2 - 1.2, cz + d / 2 - 1.2, y0 + 3.2, 0.12, 4.0, STEEL, seg=5)
        lights.append((cx, y0 + 6.5, cz))
    elif k == "lab":
        m.box(cx, cz, y0, w, d, 3.0, WALL, side_col=(222, 216, 204))
        m.gable(cx, cz, y0 + 3.0, w, d, 1.2, (190, 190, 196))
        m.cyl(cx + w / 2 - 2, cz, y0 + 4.0, 0.9, 0.6, STEEL, seg=8)
        m.box(cx - w / 2 + 2, cz - d / 2 - 0.4, y0, 2.5, 0.6, 2.2, (110, 200, 220))       # numune giriş kapağı
        for q in range(3):
            x = cx - 2.5 + q * 2.5
            m.panel([_v(x - 0.8, y0 + 1.2, cz - d / 2 - 0.02), _v(x + 0.8, y0 + 1.2, cz - d / 2 - 0.02),
                     _v(x + 0.8, y0 + 2.3, cz - d / 2 - 0.02), _v(x - 0.8, y0 + 2.3, cz - d / 2 - 0.02)], (120, 220, 230), emit=0.7)
        lights.append((cx, y0 + 4.5, cz))
    elif k == "energy":
        for a in range(4):                                    # güneş paneli sıraları (eğik)
            for b in range(3):
                px, pz = cx - w / 2 + 2 + a * 3.6, cz - d / 2 + 2.5 + b * 4.2
                m.cyl(px, pz, y0, 0.08, 1.0, STEEL, seg=4, cap=False)
                m.panel([_v(px - 1.5, y0 + 0.8, pz - 1.0), _v(px + 1.5, y0 + 0.8, pz - 1.0),
                         _v(px + 1.5, y0 + 1.6, pz + 1.0), _v(px - 1.5, y0 + 1.6, pz + 1.0)], (34, 52, 110), emit=0.05)
        m.cyl(cx + w / 2 - 2.2, cz, y0, 1.8, 3.0, (210, 210, 214), seg=12)
        m.dome(cx + w / 2 - 2.2, cz, y0 + 3.0, 1.8, (230, 220, 120), seg=12, rings=3)
        lights.append((cx + w / 2 - 2.2, y0 + 5, cz))
    elif k == "hangar":
        m.box(cx, cz, y0, w, d, 4.4, (196, 198, 204), side_col=(176, 178, 186))
        m.gable(cx, cz, y0 + 4.4, w, d, 1.6, (150, 154, 164), along_x=True)
        m.panel([_v(cx - 3.5, y0, cz - d / 2 - 0.03), _v(cx + 3.5, y0, cz - d / 2 - 0.03),
                 _v(cx + 3.5, y0 + 3.6, cz - d / 2 - 0.03), _v(cx - 3.5, y0 + 3.6, cz - d / 2 - 0.03)], (230, 170, 40))
        lights.append((cx, y0 + 4.0, cz - d / 2 - 1))
    elif k == "depot":
        cols = [(200, 110, 50), (60, 120, 170), (210, 200, 70), (150, 150, 160)]
        for q in range(4):
            m.box(cx - w / 2 + 1.5 + (q % 2) * 4.2, cz - d / 2 + 2 + (q // 2) * 4, y0, 3.6, 2.4, 2.4, cols[q])
        m.box(cx + w / 2 - 1.2, cz, y0, 2.0, 2.0, 1.2, (120, 124, 130))
    elif k == "greenhouse":
        m.box(cx, cz, y0, w, d, 0.6, WALL)
        m.gable(cx, cz, y0 + 0.6, w, d, 2.6, (120, 200, 150), along_x=True)
        for q in range(4):
            m.box(cx - w / 2 + 1.8 + q * 2.8, cz, y0 + 0.6, 1.6, d - 2, 0.5, (70, 150, 70))
        lights.append((cx, y0 + 2.5, cz))
    elif k == "comms":
        m.cyl(cx, cz, y0, 0.9, 1.2, STEEL, seg=8)
        for q in range(4):                                     # kafes kule
            a = q * math.pi / 2 + math.pi / 4
            m.cyl(cx + math.cos(a) * 0.8, cz + math.sin(a) * 0.8, y0 + 1.2, 0.08, h - 3, (190, 196, 204), seg=4, cap=False)
        m.cone(cx, cz, y0 + h - 2, 1.6, 0.8, (230, 230, 236), seg=10)                     # çanak
        m.cyl(cx, cz, y0 + h - 1.6, 0.08, 1.6, (255, 80, 60), seg=4)
        lights.append((cx, y0 + h, cz))
    elif k == "pad":
        r = w / 2
        m.cyl(cx, cz, y0, r, 0.35, (96, 98, 104), seg=18)
        for q in range(8):                                     # sarı işaret halkası
            a = q * math.tau / 8
            m.panel([_v(cx + math.cos(a) * (r - 1.2), y0 + 0.37, cz + math.sin(a) * (r - 1.2)),
                     _v(cx + math.cos(a + 0.25) * (r - 1.2), y0 + 0.37, cz + math.sin(a + 0.25) * (r - 1.2)),
                     _v(cx + math.cos(a + 0.25) * (r - 0.4), y0 + 0.37, cz + math.sin(a + 0.25) * (r - 0.4)),
                     _v(cx + math.cos(a) * (r - 0.4), y0 + 0.37, cz + math.sin(a) * (r - 0.4))], (230, 190, 40))
        m.box(cx + r - 2.0, cz, y0 + 0.35, 1.4, 1.4, 16.0, (160, 70, 50), side_col=(140, 60, 44))   # servis kulesi
        lights.append((cx + r - 2, y0 + 16.5, cz))


def rocket_mesh(x, y, z, stage=1.0):
    """Rampadaki roket (gövde + burun + kanatçıklar). stage: 1 dolu, 0 yakıtsız (renk farkı yok, yalnız işaret)."""
    m = Mesh()
    m.cyl(x, z, y, 1.2, 11.0, (236, 236, 240), seg=12)
    m.cyl(x, z, y + 3.0, 1.22, 0.6, (40, 46, 60), seg=12, cap=False)
    m.cone(x, z, y + 11.0, 1.2, 3.4, (220, 70, 50), seg=12)
    for q in range(4):
        a = q * math.pi / 2
        bx, bz = x + math.cos(a) * 1.2, z + math.sin(a) * 1.2
        ox, oz = math.cos(a) * 1.4, math.sin(a) * 1.4
        m.panel([_v(bx, y, bz), _v(bx + ox, y - 0.2, bz + oz), _v(bx + ox * 0.6, y + 2.2, bz + oz * 0.6), _v(bx, y + 3.0, bz)],
                (200, 60, 46))
    return m


def concat(packs):
    return concat_packs([p for p in packs if p is not None])
