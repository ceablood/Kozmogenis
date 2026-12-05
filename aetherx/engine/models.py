# -*- coding: utf-8 -*-
"""
AYRINTILI PROSEDÜREL MODELLER
Her model parça listesidir: Part(anahtar, üretici, malzeme adı, yerel matris). `instantiate` parçaları
kaynak yöneticisinde bir kez üretir (aynı anahtar tekrar kullanılır) ve sahne düğümüne bağlar.
Ölçüler gerçeğe yakındır (metre). Mars dünyasındaki yapıların ayak izleri mars/world.py ile aynıdır.
Modeller:
  yaşam kubbesi (taban halkası, kubbe, hava kilidi, kapı çerçevesi, pencereler, merdiven, anten, ışıklar)
  kontrol merkezi (iki kat, gözlem kubbesi, pencere şeridi, çanak anten, işaret direği)
  laboratuvar (beşgen çatılı gövde, numune kapağı, çatı cihazları)
  enerji merkezi (güneş dizileri — örnekli, fisyon reaktörü + radyatör kanatları, kablo kanalları)
  araç hangarı (kemer çatı, sürgülü kapı, şarj direği)
  depolar (konteynerler, sandıklar)
  sera (çerçeve + cam çatı, bitki sıraları, yetiştirme ışıkları)
  iletişim kulesi (kafes kule, parabolik çanak, işaret ışığı)
  roket rampası (beton disk, işaretler, servis kulesi, alev kanalı)
  roket (döndürme yüzeyi gövde ve burun, kanatçıklar, motor çanları, iniş bacakları)
  rover (şasi, kabin, camlar, 6 tekerlek + jant, süspansiyon kolları, panel, kamera direği, farlar)
  astronot (animasyon için ayrı parçalar: gövde, sırt çantası, kask + altın vizör, kollar, bacaklar)
  kayalar (gürültüyle bozulmuş ikosferler, 6 çeşit, örnekli)
"""
import math

import numpy as np

from . import glmath as M
from . import mesh as MS
from .scene import MeshRenderer, Node, PointLight

F32 = np.float32


class Part:
    __slots__ = ("key", "build", "mat", "m", "shadow", "name")

    def __init__(self, key, build, mat, m=None, shadow=True, name=None):
        self.key, self.build, self.mat = key, build, mat
        self.m = M.identity() if m is None else m
        self.shadow = shadow
        self.name = name or key


class Model:
    def __init__(self, name, parts=None, lights=None):
        self.name = name
        self.parts = parts or []
        self.lights = lights or []          # (yerel konum, renk, şiddet, yarıçap, titreme)

    def add(self, key, build, mat, m=None, shadow=True, name=None):
        self.parts.append(Part(key, build, mat, m, shadow, name))
        return self

    def light(self, pos, color=(1.0, 0.78, 0.55), intensity=5.0, radius=9.0, flicker=0.0):
        self.lights.append((pos, color, intensity, radius, flicker))
        return self


def instantiate(model, res, mats, parent=None, pos=(0, 0, 0), yaw=0.0, scale=1.0, prefix=""):
    """Modeli sahne düğümü olarak kurar. Parçalar ayrı düğümlerdir (animasyon için ada göre bulunur).
    prefix: aynı yapıcı farklı ölçülerle kullanılırsa ağ önbelleği anahtarlarını ayırır."""
    root = Node(model.name, pos, M.quat_axis((0, 1, 0), yaw), (scale, scale, scale))
    for p in model.parts:
        mesh = res.mesh(prefix + p.key, p.build)
        t, q, s = M.decompose(p.m)
        n = Node(p.name, t, q, s)
        n.attach(MeshRenderer(mesh, mats[p.mat], p.shadow))
        root.add(n)
    for lp, col, inten, rad, fl in model.lights:
        ln = Node("ışık", lp)
        ln.attach(PointLight(col, inten, rad, fl))
        root.add(ln)
    if parent is not None:
        parent.add(root)
    return root


def T(x=0.0, y=0.0, z=0.0, ry=0.0, rx=0.0, rz=0.0, s=None):
    m = M.translate(x, y, z) @ M.rotate_y(ry) @ M.rotate_x(rx) @ M.rotate_z(rz)
    if s is not None:
        m = m @ (M.scale(s) if np.isscalar(s) else M.scale(*s))
    return m


# ============================================================================ ortak parçalar
def _ring(r, h, w, seg=48):
    """Kalın halka (taban bileziği): dış silindir + üst yüzey."""
    outer = MS.cylinder(r + w, h, seg, False)
    top = MS.lathe([(r + w, h), (r, h)], seg)
    return MS.MeshData.merge([outer, top])


def _window_frame(w, h, d=0.08, t=0.07):
    parts = [MS.box(w + 2 * t, t, d).translated(0, h / 2 + t / 2, 0), MS.box(w + 2 * t, t, d).translated(0, -h / 2 - t / 2, 0),
             MS.box(t, h, d).translated(w / 2 + t / 2, 0, 0), MS.box(t, h, d).translated(-w / 2 - t / 2, 0, 0)]
    return MS.MeshData.merge(parts)


def _ladder(h, w=0.5, rungs=None):
    rungs = rungs or max(3, int(h / 0.3))
    parts = [MS.cylinder(0.025, h, 6).translated(-w / 2, 0, 0), MS.cylinder(0.025, h, 6).translated(w / 2, 0, 0)]
    for k in range(rungs):
        parts.append(MS.cylinder(0.018, w, 6).transform(M.rotate_z(math.pi / 2)).transform(M.translate(w / 2, (k + 0.5) * h / rungs, 0)))
    return MS.MeshData.merge(parts)


def _lattice(h, w, levels=None, r=0.04):
    """Kafes kule: dört dikme + çapraz bağlar."""
    levels = levels or max(2, int(h / 1.5))
    c = [(-w / 2, -w / 2), (w / 2, -w / 2), (w / 2, w / 2), (-w / 2, w / 2)]
    parts = [MS.cylinder(r, h, 6).translated(x, 0, z) for x, z in c]
    for k in range(levels + 1):
        y = k * h / levels
        for i in range(4):
            (x0, z0), (x1, z1) = c[i], c[(i + 1) % 4]
            parts.append(MS.tube([(x0, y, z0), (x1, y, z1)], r * 0.7, 5))
            if k < levels:
                y1 = (k + 1) * h / levels
                parts.append(MS.tube([(x0, y, z0), (x1, y1, z1)], r * 0.55, 5))
    return MS.MeshData.merge(parts)


def _dish(r=1.2, depth=0.35, seg=32):
    """Parabolik çanak (iki yüzlü: iç ve dış ayrı)."""
    prof = [(r * k / 8, depth * (k / 8) ** 2) for k in range(9)]
    inner = MS.lathe(prof, seg)
    outer = MS.lathe([(p[0], p[1] - 0.03) for p in prof][::-1], seg)
    return MS.MeshData.merge([inner, outer])


# ============================================================================ yapılar
def habitat(r=5.0, key="hab"):
    m = Model("yaşam alanı")
    k = f"{key}_{r:.1f}"
    m.add(k + "_base", lambda: MS.cylinder(r + 0.35, 0.45, 64), "pad", T(0, -0.25))
    m.add(k + "_wall", lambda: MS.cylinder(r, 1.15, 64, False).compute_tangents(), "hab", T(0, 0.2))
    m.add(k + "_ring", lambda: _ring(r, 0.16, 0.12, 64), "hab_trim", T(0, 1.3))
    m.add(k + "_dome", lambda: MS.dome(r, 64, 22).compute_tangents(), "hab", T(0, 1.34))
    m.add(k + "_cap", lambda: MS.cylinder(0.9, 0.25, 24), "hab_trim", T(0, 1.34 + r - 0.12))
    # pencere halkası: kubbenin alt kuşağında 8 pencere
    for i in range(8):
        a = i / 8 * math.tau
        el = 0.38
        px, py, pz = math.cos(a) * math.cos(el) * r, 1.34 + math.sin(el) * r, math.sin(a) * math.cos(el) * r
        rot = T(px, py, pz, ry=-a + math.pi / 2, rx=-el)
        m.add(k + "_win", lambda: MS.rounded_box(1.1, 0.6, 0.12, 0.05, 2), "window", rot, name="pencere")
        m.add(k + "_winf", lambda: _window_frame(1.1, 0.6), "hab_trim", rot)
    # hava kilidi
    m.add("airlock", lambda: MS.rounded_box(2.6, 2.6, 2.4, 0.18, 3).compute_tangents(), "hab", T(0, 1.3, -r - 0.9))
    m.add("airlock_door", lambda: MS.rounded_box(1.1, 2.0, 0.12, 0.05, 2), "hab_trim", T(0, 1.05, -r - 2.12))
    m.add("airlock_frame", lambda: _window_frame(1.15, 2.05, 0.14, 0.1), "steel", T(0, 1.05, -r - 2.13))
    m.add("airlock_port", lambda: MS.cylinder(0.18, 0.06, 20), "window", T(0, 1.6, -r - 2.2, rx=math.pi / 2))
    m.add("airlock_lamp", lambda: MS.box(0.4, 0.1, 0.1), "lamp", T(0, 2.4, -r - 2.15), shadow=False)
    m.add("ladder", lambda: _ladder(1.34 + r * 0.6), "steel", T(r * 0.72, 0, r * 0.72, ry=math.pi / 4))
    m.add("antenna", lambda: MS.cylinder(0.04, 2.2, 6), "steel", T(1.2, 1.34 + r * 0.92, 0.6))
    m.add("beacon", lambda: MS.uv_sphere(0.08, 10, 6), "beacon", T(1.2, 1.34 + r * 0.92 + 2.25, 0.6), shadow=False, name="isaret")
    m.light((0, 2.6, -r - 2.6), (1.0, 0.8, 0.6), 4.0, 8.0)
    return m


def control_center(w=12.0, d=9.0):
    m = Model("kontrol merkezi")
    m.add("cc_base", lambda: MS.box(w + 0.8, 0.4, d + 0.8, 0.5), "pad", T(0, -0.15))
    m.add("cc_body", lambda: MS.rounded_box(w, 3.4, d, 0.25, 3).compute_tangents(), "hab", T(0, 1.75))
    m.add("cc_band", lambda: MS.box(w + 0.05, 0.25, d + 0.05), "hab_trim", T(0, 3.3))
    m.add("cc_upper", lambda: MS.rounded_box(w * 0.6, 1.6, d * 0.6, 0.2, 3), "hab", T(0, 4.25))
    m.add("cc_obs", lambda: MS.dome(2.1, 48, 16), "glass", T(0, 5.05), shadow=False)
    m.add("cc_obs_ring", lambda: _ring(2.1, 0.12, 0.1, 48), "steel", T(0, 4.98))
    for i in range(6):                                        # pencere şeridi (ön ve arka)
        x = -w / 2 + 1.3 + i * (w - 2.6) / 5
        for z, ry in ((-d / 2 - 0.02, 0.0), (d / 2 + 0.02, math.pi)):
            m.add("cc_win", lambda: MS.box(1.3, 0.9, 0.06), "window", T(x, 2.1, z, ry=ry), name="pencere")
            m.add("cc_winf", lambda: _window_frame(1.3, 0.9), "hab_trim", T(x, 2.1, z, ry=ry))
    m.add("cc_door", lambda: MS.rounded_box(1.6, 2.3, 0.14, 0.05, 2), "hab_trim", T(0, 1.15, -d / 2 - 0.05))
    m.add("cc_mast", lambda: MS.cylinder(0.07, 5.0, 8), "steel", T(w / 2 - 1.2, 3.4, d / 2 - 1.2))
    m.add("cc_dish", lambda: _dish(1.0, 0.3), "aluminum", T(-w / 2 + 1.8, 3.6, d / 2 - 1.8, rx=-0.7))
    m.add("cc_dish_arm", lambda: MS.cylinder(0.06, 0.6, 8), "steel", T(-w / 2 + 1.8, 3.45, d / 2 - 1.8))
    m.add("cc_beacon", lambda: MS.uv_sphere(0.1, 10, 6), "beacon", T(w / 2 - 1.2, 8.5, d / 2 - 1.2), shadow=False, name="isaret")
    for x in (-3.5, 0.0, 3.5):                               # çatı cihazları
        m.add("cc_unit", lambda: MS.rounded_box(1.2, 0.6, 0.9, 0.08, 2), "aluminum", T(x, 3.75, -d / 2 + 1.0))
    m.light((0, 2.8, -d / 2 - 1.0), (0.85, 0.9, 1.0), 5.0, 10.0)
    return m


def laboratory(w=11.0, d=8.0):
    m = Model("laboratuvar")
    m.add("lab_base", lambda: MS.box(w + 0.8, 0.4, d + 0.8, 0.5), "pad", T(0, -0.15))
    m.add("lab_body", lambda: _lab_body(w, d), "hab", T(0, 0.05))
    m.add("lab_roof", lambda: _gable_roof(w + 0.3, d + 0.3, 1.45), "hab_trim", T(0, 3.05))
    for i in range(4):
        x = -w / 2 + 1.6 + i * (w - 3.2) / 3
        m.add("lab_win", lambda: MS.box(1.4, 0.8, 0.06), "window", T(x, 2.0, d / 2 + 0.03, ry=math.pi), name="pencere")
        m.add("lab_winf", lambda: _window_frame(1.4, 0.8), "hab_trim", T(x, 2.0, d / 2 + 0.03, ry=math.pi))
    m.add("lab_hatch", lambda: MS.rounded_box(2.4, 1.6, 0.6, 0.12, 2), "steel", T(-w / 2 + 2.0, 1.0, d / 2 + 0.3))
    m.add("lab_hatch_light", lambda: MS.box(1.6, 0.12, 0.08), "accent_cyan", T(-w / 2 + 2.0, 1.9, d / 2 + 0.62), shadow=False)
    m.add("lab_door", lambda: MS.rounded_box(1.4, 2.2, 0.12, 0.05, 2), "hab_trim", T(1.5, 1.1, d / 2 + 0.04))
    m.add("lab_tank", lambda: MS.capsule(0.55, 2.2, 16, 5), "aluminum", T(w / 2 - 1.5, 4.0, 0, rz=math.pi / 2))
    m.add("lab_vent", lambda: MS.cylinder(0.35, 0.8, 16), "steel", T(-2.0, 4.2, 0))
    m.light((1.5, 2.6, d / 2 + 0.8), (0.7, 0.95, 1.0), 4.0, 8.0)
    return m


def _lab_body(w, d):
    return MS.rounded_box(w, 3.0, d, 0.2, 3).translated(0, 1.5, 0).compute_tangents()


def _gable_roof(w, d, rise):
    """Beşgen kesitli üçgen çatı (X boyunca)."""
    x0, x1 = -w / 2, w / 2
    z0, z1 = -d / 2, d / 2
    pos = [(x0, 0, z0), (x1, 0, z0), (x1, rise, 0), (x0, rise, 0), (x1, 0, z1), (x0, 0, z1), (x0, rise, 0), (x1, rise, 0),
           (x0, 0, z0), (x0, rise, 0), (x0, 0, z1), (x1, 0, z1), (x1, rise, 0), (x1, 0, z0)]
    idx = [0, 2, 1, 0, 3, 2, 4, 6, 5, 4, 7, 6, 8, 10, 9, 11, 13, 12]
    return MS.MeshData(pos, idx).flat()


def energy_center(w=16.0, d=14.0):
    m = Model("enerji merkezi")
    # güneş dizileri: çerçeve + panel, 4×3
    for a in range(4):
        for b in range(3):
            px, pz = -w / 2 + 2.2 + a * 3.7, -d / 2 + 2.6 + b * 4.3
            m.add("sol_post", lambda: MS.cylinder(0.07, 1.1, 8), "steel", T(px, 0, pz))
            m.add("sol_panel", lambda: MS.box(3.2, 0.06, 2.1, 0.5), "solar", T(px, 1.25, pz, rx=-0.42), name="izleyici_panel")
            m.add("sol_frame", lambda: _window_frame(3.2, 2.1, 0.06, 0.05), "aluminum", T(px, 1.25, pz, rx=-0.42 - math.pi / 2),
                  name="izleyici_cerceve")
    rx, rz = w / 2 - 2.2, 0.0
    m.add("reac_base", lambda: MS.cylinder(2.3, 0.4, 40), "pad", T(rx, -0.1, rz))
    m.add("reac_body", lambda: MS.cylinder(1.6, 3.0, 40).compute_tangents(), "aluminum", T(rx, 0.3, rz))
    m.add("reac_top", lambda: MS.dome(1.6, 40, 12), "hab", T(rx, 3.3, rz))
    m.add("reac_band", lambda: _ring(1.6, 0.2, 0.06, 40), "yellow", T(rx, 2.2, rz))
    for i in range(8):                                        # radyatör kanatları
        a = i / 8 * math.tau
        m.add("reac_fin", lambda: MS.box(1.5, 2.4, 0.05), "steel", T(rx + math.cos(a) * 2.1, 1.6, rz + math.sin(a) * 2.1, ry=-a))
    m.add("cable_run", lambda: MS.box(w - 4, 0.15, 0.4), "rubber", T(-1.0, 0.05, d / 2 - 0.6))
    m.light((rx, 3.8, rz + 2.0), (1.0, 0.9, 0.6), 3.0, 7.0)
    return m


def hangar(w=13.0, d=10.0, h=6.0):
    m = Model("araç hangarı")
    m.add("hg_base", lambda: MS.box(w + 1, 0.4, d + 1, 0.5), "pad", T(0, -0.15))
    m.add("hg_arch", lambda: _arch(w, d, h), "aluminum", T(0, 0.05))
    m.add("hg_back", lambda: _arch_end(w, h), "hab", T(0, 0.05, d / 2 - 0.01))
    ow, dh = min(7.4, w * 0.57), min(4.3, h * 0.72)           # kapı açıklığı (13 m hangarda 7,4 × 4,3 m)
    m.add("hg_front_l", lambda: _arch_end(w, h, open_w=ow, open_h=dh + 0.1), "hab", T(0, 0.05, -d / 2 + 0.01, ry=math.pi))
    m.add("hg_door", lambda: MS.box(ow - 0.2, dh, 0.12, 0.5), "yellow", T(0, dh / 2 + 0.05, -d / 2 - 0.05), name="hangar_kapisi")
    for x in (-ow / 2 - 0.1, ow / 2 + 0.1):
        m.add("hg_rail", lambda: MS.box(0.2, dh + 0.3, 0.2), "steel", T(x, (dh + 0.3) / 2, -d / 2 - 0.12))
    m.add("hg_charger", lambda: MS.rounded_box(0.6, 1.6, 0.4, 0.08, 2), "steel", T(w / 2 - 0.2, 0.85, -d / 2 - 1.5))
    m.add("hg_charger_light", lambda: MS.box(0.3, 0.1, 0.05), "accent_cyan", T(w / 2 - 0.2, 1.45, -d / 2 - 1.72), shadow=False)
    for x in (-2.5, 2.5):
        m.add("hg_lamp", lambda: MS.box(0.6, 0.12, 0.25), "lamp", T(x, 4.65, -d / 2 - 0.2), shadow=False)
    m.light((0, 4.4, -d / 2 - 1.5), (1.0, 0.85, 0.65), 7.0, 12.0)
    return m


def _arch(w, d, h, seg=24):
    """Yarım silindir kemer çatı (Z boyunca), kalınlıkla."""
    r = w / 2
    pts = []
    for k in range(seg + 1):
        a = math.pi * k / seg
        pts.append((math.cos(a) * r, h - r + math.sin(a) * r if h > r else math.sin(a) * h))
    pos, idx, uv = [], [], []
    for z in (-d / 2, d / 2):
        for x, y in pts:
            pos.append((x, y, z))
    n = seg + 1
    for k in range(seg):
        a, b = k, k + 1
        c, e = n + k, n + k + 1
        idx += [a, c, b, b, c, e]
    walls = []
    for sgn in (-1, 1):
        walls.append(MS.box(0.15, h - r if h > r else 0.01, d).translated(sgn * r, (h - r) / 2, 0))
    md = MS.MeshData(pos, idx)
    uvs = np.array([(p[2], math.atan2(p[1], p[0]) * r) for p in pos], F32)
    md.uv = uvs
    return MS.MeshData.merge([md] + walls)


def _arch_end(w, h, seg=24, open_w=0.0, open_h=4.4):
    r = w / 2
    pts = [(math.cos(math.pi * k / seg) * r, max(0.0, h - r) + math.sin(math.pi * k / seg) * r) for k in range(seg + 1)]
    poly = [(r, 0.0)] + pts + [(-r, 0.0)]
    pos = [(x, y, 0.0) for x, y in poly]
    idx = []
    c = len(pos)
    pos.append((0, (h - r) / 2 if h > r else h / 3, 0))
    for k in range(len(poly) - 1):
        x0, y0 = poly[k]
        x1, y1 = poly[k + 1]
        if open_w and max(abs(x0), abs(x1)) < open_w / 2 and max(y0, y1) < open_h:
            continue
        idx += [c, k, k + 1]
    md = MS.MeshData(pos, idx, [(0, 0, -1)] * len(pos), [(p[0], p[1]) for p in pos])
    return md


def depot(w=10.0, d=8.0):
    m = Model("depolar")
    m.add("dp_base", lambda: MS.box(w + 0.8, 0.3, d + 0.8, 0.5), "pad", T(0, -0.1))
    mats = ["container_orange", "container_blue", "container_orange", "aluminum"]
    for q in range(4):
        x, z = -w / 2 + 2.6 + (q % 2) * 4.8, -d / 2 + 2.1 + (q // 2) * 3.9
        m.add("cont", lambda: _container(), mats[q], T(x, 0.05, z))
    for q in range(5):
        m.add("crate", lambda: MS.rounded_box(1.0, 0.8, 0.8, 0.06, 2), "steel", T(w / 2 - 0.9, 0.45 + (q % 2) * 0.85, -2 + q * 0.9))
    return m


def _container(l=4.0, h=2.4, w=2.4):
    body = MS.box(l, h, w, 0.5).translated(0, h / 2, 0)
    ribs = [MS.box(0.06, h * 0.92, w + 0.04).translated(-l / 2 + 0.3 + k * (l - 0.6) / 9, h / 2, 0) for k in range(10)]
    frame = [MS.box(l + 0.05, 0.12, 0.12).translated(0, y, z) for y in (0.06, h - 0.06) for z in (-w / 2, w / 2)]
    return MS.MeshData.merge([body] + ribs + frame)


def greenhouse(w=12.0, d=7.0):
    m = Model("sera")
    m.add("gh_base", lambda: MS.box(w + 0.6, 0.6, d + 0.6, 0.5), "hab", T(0, 0.15))
    m.add("gh_glass", lambda: _gable_roof(w, d, 2.8), "glass", T(0, 0.45), shadow=False)
    for k in range(7):
        x = -w / 2 + k * w / 6
        m.add("gh_rib", lambda: _gable_rib(d, 2.8), "aluminum", T(x, 0.45))
    for k in range(4):
        z = -d / 2 + 1.2 + k * (d - 2.4) / 3
        m.add("gh_bed", lambda: MS.box(w - 1.5, 0.4, 0.8), "hab_trim", T(0, 0.65, z))
        m.add("gh_plants", lambda: _plant_row(w - 1.8), "plant", T(0, 0.85, z))
        m.add("gh_growlight", lambda: MS.box(w - 1.8, 0.05, 0.12), "accent_cyan", T(0, 2.3, z), shadow=False)
    m.light((0, 2.0, 0), (0.75, 0.4, 1.0), 4.0, 8.0)
    return m


def _gable_rib(d, rise, t=0.06):
    return MS.MeshData.merge([MS.tube([(0, 0, -d / 2), (0, rise, 0), (0, 0, d / 2)], t, 6)])


def _plant_row(L, n=None):
    n = n or int(L / 0.35)
    parts = []
    rng = np.random.default_rng(int(L * 10))
    for k in range(n):
        h = rng.uniform(0.2, 0.45)
        parts.append(MS.icosphere(0.16, 1).transform(M.scale(1, h / 0.3, 1)).transform(M.translate(-L / 2 + k * L / n, h / 2, 0)))
    return MS.MeshData.merge(parts)


def comms_tower(h=14.0):
    m = Model("iletişim kulesi")
    m.add("ct_base", lambda: MS.cylinder(1.3, 0.5, 24), "pad", T(0, -0.1))
    m.add("ct_lattice", lambda: _lattice(h - 2.0, 1.2, 8, 0.05), "steel", T(0, 0.4))
    m.add("ct_cabin", lambda: MS.rounded_box(1.2, 1.0, 1.2, 0.08, 2), "hab", T(0, 0.9))
    m.add("ct_dish", lambda: _dish(1.6, 0.45, 40).transform(M.rotate_x(-1.0)).transform(M.translate(0, 0, 0.4)), "aluminum",
          T(0, h - 1.0, 0), name="canak")
    m.add("ct_feed", lambda: MS.cylinder(0.04, 1.2, 6).transform(M.rotate_x(-1.0)).transform(M.translate(0, 0.4, 0.9)), "steel",
          T(0, h - 1.0, 0), name="canak_besleme")
    m.add("ct_mast", lambda: MS.cylinder(0.05, 2.4, 6), "steel", T(0, h - 1.6))
    m.add("ct_beacon", lambda: MS.uv_sphere(0.12, 10, 6), "beacon", T(0, h + 0.85), shadow=False, name="isaret")
    m.light((0, h + 0.85, 0), (1.0, 0.25, 0.15), 6.0, 10.0, flicker=0.6)
    return m


def launch_pad(r=9.0):
    m = Model("roket rampası")
    m.add("lp_disc", lambda: MS.cylinder(r, 0.45, 72).compute_tangents(), "pad", T(0, -0.1))
    m.add("lp_trench", lambda: MS.box(3.0, 0.1, r * 1.6), "rocket_black", T(0, 0.36, 0))
    for i in range(12):
        a = i / 12 * math.tau
        m.add("lp_mark", lambda: MS.box(1.2, 0.04, 0.35), "yellow", T(math.cos(a) * (r - 0.9), 0.37, math.sin(a) * (r - 0.9), ry=-a))
    m.add("lp_tower", lambda: _lattice(17.0, 1.6, 10, 0.07), "rocket_red", T(r - 2.4, 0.35, 0))
    m.add("lp_arm", lambda: MS.box(2.6, 0.3, 0.6), "steel", T(r - 3.6, 13.5, 0))
    m.add("lp_beacon", lambda: MS.uv_sphere(0.14, 10, 6), "beacon", T(r - 2.4, 17.6, 0), shadow=False, name="isaret")
    for a in (0.6, 2.2, 3.8, 5.4):
        m.add("lp_lamp", lambda: MS.cylinder(0.06, 4.0, 8), "steel", T(math.cos(a) * (r + 0.8), 0, math.sin(a) * (r + 0.8)))
        m.add("lp_lamp_h", lambda: MS.box(0.5, 0.25, 0.25), "lamp", T(math.cos(a) * (r + 0.8), 4.0, math.sin(a) * (r + 0.8)), shadow=False)
    m.light((r - 2.4, 17.6, 0), (1.0, 0.25, 0.15), 6.0, 12.0, flicker=0.6)
    m.light((0, 6.0, 0), (1.0, 0.9, 0.75), 6.0, 16.0)
    return m


# ============================================================================ roket
def rocket():
    """~15 m roket: gövde (döndürme yüzeyi), ogiv burun, ara bant, 4 kanatçık, 3 motor çanı, 4 iniş bacağı."""
    m = Model("roket")
    R = 1.25
    body = [(0.0, 0.0), (R * 0.92, 0.0), (R, 0.4), (R, 10.0)]
    nose = [(R, 10.0)] + [(R * math.cos(t * math.pi / 2) ** 0.7, 10.0 + 4.0 * math.sin(t * math.pi / 2)) for t in np.linspace(0.08, 1, 12)]
    nose[-1] = (0.0, 14.0)
    m.add("rk_body", lambda: MS.lathe(body, 48).compute_tangents(), "rocket_white", T(0, 1.6))
    m.add("rk_nose", lambda: MS.lathe(nose, 48).compute_tangents(), "rocket_red", T(0, 1.6))
    m.add("rk_band", lambda: _ring(R, 0.5, 0.02, 48), "rocket_black", T(0, 1.6 + 3.2))
    m.add("rk_band2", lambda: _ring(R, 0.25, 0.02, 48), "rocket_black", T(0, 1.6 + 9.6))
    for i in range(3):                                        # pencereler
        a = i / 3 * math.tau + 0.3
        m.add("rk_win", lambda: MS.cylinder(0.22, 0.06, 20), "window", T(math.cos(a) * (R + 0.01), 1.6 + 8.4, math.sin(a) * (R + 0.01),
                                                                          ry=-a, rz=math.pi / 2), name="pencere")
    for i in range(4):                                        # kanatçıklar
        a = i / 4 * math.tau + math.pi / 4
        fin = [(0.0, 0.0), (1.4, -0.6), (1.4, 0.4), (0.0, 2.6)]
        m.add("rk_fin", lambda: MS.extrude([(p[0], p[1]) for p in fin], 0.08).transform(M.rotate_x(-math.pi / 2)).transform(M.translate(0, 0, -0.04)),
              "rocket_red", T(math.cos(a) * R * 0.98, 1.6 + 0.4, math.sin(a) * R * 0.98, ry=-a))
        lx, lz = math.cos(a) * (R + 0.9), math.sin(a) * (R + 0.9)       # iniş bacağı
        m.add("rk_leg", lambda: MS.tube([(0, 0, 0), (0, 2.4, 0)], 0.07, 8), "steel", T(lx * 0.75, 0.2, lz * 0.75, rx=0.0) @ M.rotate_axis((-math.sin(a), 0, math.cos(a)), -0.35))
        m.add("rk_foot", lambda: MS.cylinder(0.32, 0.1, 16), "steel", T(lx, 0.0, lz))
    for i in range(3):                                        # motor çanları
        a = i / 3 * math.tau
        bell = [(0.18, 0.0), (0.22, -0.2), (0.38, -0.7), (0.5, -1.2)]
        m.add("rk_bell", lambda: MS.lathe(bell, 24), "steel", T(math.cos(a) * 0.55, 1.6, math.sin(a) * 0.55))
    m.add("rk_bell_c", lambda: MS.lathe([(0.2, 0.0), (0.26, -0.25), (0.45, -0.8), (0.58, -1.35)], 24), "steel", T(0, 1.6, 0))
    return m


# ============================================================================ rover
def rover():
    """Basınçlı mürettebat roverı (~5 m). Tekerlekler ayrı parçalar: animation ile döner."""
    m = Model("rover")
    m.add("rv_chassis", lambda: MS.rounded_box(2.3, 0.35, 4.2, 0.08, 2), "rover_frame", T(0, 0.85))
    m.add("rv_cabin", lambda: MS.rounded_box(2.2, 1.45, 2.8, 0.35, 4).compute_tangents(), "rover", T(0, 1.75, -0.25))
    m.add("rv_nose", lambda: MS.rounded_box(2.1, 0.9, 1.1, 0.3, 3), "rover", T(0, 1.4, 1.55))
    m.add("rv_glass", lambda: MS.rounded_box(1.9, 0.75, 0.1, 0.05, 2), "glass", T(0, 2.0, 1.17, rx=-0.45), shadow=False)
    for sx in (-1.11, 1.11):
        m.add("rv_side_win", lambda: MS.box(0.05, 0.5, 1.2), "glass", T(sx, 2.0, 0.0), shadow=False)
    m.add("rv_port", lambda: MS.rounded_box(1.2, 1.2, 0.2, 0.1, 2), "rover_frame", T(0, 1.75, -1.75))       # kıyafet kapısı
    m.add("rv_solar", lambda: MS.box(1.9, 0.05, 1.6, 0.6), "solar", T(0, 2.55, -0.6))
    m.add("rv_mast", lambda: MS.cylinder(0.05, 1.0, 8), "steel", T(0.75, 2.5, 1.0))
    m.add("rv_cam", lambda: MS.rounded_box(0.35, 0.18, 0.22, 0.04, 2), "rover_frame", T(0.75, 3.55, 1.05))
    m.add("rv_cam_lens", lambda: MS.cylinder(0.05, 0.05, 12), "glass", T(0.75, 3.55, 1.17, rx=math.pi / 2), shadow=False)
    for sx in (-0.7, 0.7):
        m.add("rv_head", lambda: MS.box(0.35, 0.12, 0.08), "lamp", T(sx, 1.35, 2.12), shadow=False)
    m.add("rv_bumper", lambda: MS.box(2.1, 0.15, 0.2), "rubber", T(0, 1.0, 2.15))
    for i, (wx, wz) in enumerate([(-1.25, -1.45), (1.25, -1.45), (-1.25, 0.0), (1.25, 0.0), (-1.25, 1.45), (1.25, 1.45)]):
        m.add("rv_tire", lambda: _tire(), "rubber", T(wx, 0.48, wz), name=f"teker{i}")
        m.add("rv_rim", lambda: _rim(), "aluminum", T(wx + (0.21 if wx > 0 else -0.21), 0.48, wz, ry=0 if wx > 0 else math.pi), name=f"jant{i}")
        m.add("rv_arm", lambda: MS.tube([(0, 0, 0), (0.55, 0.32, 0)], 0.06, 6), "rover_frame",
              T(wx * 0.56, 0.55, wz, ry=0 if wx > 0 else math.pi))
    m.light((0, 1.35, 2.8), (1.0, 0.95, 0.85), 8.0, 18.0)
    return m


def _tire(r=0.48, w=0.38, seg=36):
    """Diş desenli lastik (x ekseni boyunca)."""
    prof = []
    for k in range(9):
        t = k / 8
        x = -w / 2 + w * t
        rr = r - 0.04 * (abs(t - 0.5) * 2) ** 3
        prof.append((rr, x))
    tire = MS.lathe([(0.32, -w / 2)] + prof + [(0.32, w / 2)], seg)
    tread = []
    for k in range(seg):
        a = k / seg * math.tau
        tread.append(MS.box(w * 0.85, 0.045, 0.06).transform(M.translate(0, r + 0.01, 0)).transform(M.rotate_x(a)))   # diş
    md = MS.MeshData.merge([tire.transform(M.rotate_z(-math.pi / 2))] + tread)
    return md


def _rim(r=0.3):
    disc = MS.cylinder(r, 0.04, 24).transform(M.rotate_z(math.pi / 2))
    hub = MS.cylinder(0.09, 0.1, 12).transform(M.rotate_z(math.pi / 2))
    spokes = [MS.box(0.03, r * 1.8, 0.05).transform(M.rotate_x(k * math.pi / 5)) for k in range(5)]
    return MS.MeshData.merge([disc, hub] + [s.translated(0.04, 0, 0) for s in spokes])


# ============================================================================ astronot
ASTRO_PARTS = ("torso", "pack", "helmet", "visor", "head_ring", "uarm_l", "larm_l", "uarm_r", "larm_r", "uleg_l", "lleg_l",
               "uleg_r", "lleg_r", "boot_l", "boot_r", "glove_l", "glove_r", "stripe")


def astronaut(accent="suit_orange"):
    """1,8 m EVA kıyafetli astronot; parçaların pivotu eklem noktasındadır (animation.py döndürür)."""
    m = Model("astronot")
    m.add("as_torso", lambda: MS.rounded_box(0.5, 0.62, 0.32, 0.12, 3), "suit", T(0, 1.22), name="torso")
    m.add("as_pack", lambda: MS.rounded_box(0.46, 0.66, 0.22, 0.08, 3), "aluminum", T(0, 1.24, -0.27), name="pack")
    m.add("as_pack_light", lambda: MS.box(0.3, 0.05, 0.02), "accent_cyan", T(0, 1.1, -0.385), name="pack_light", shadow=False)
    m.add("as_ring", lambda: MS.torus(0.15, 0.035, 24, 8), "steel", T(0, 1.55), name="head_ring")
    m.add("as_helmet", lambda: MS.uv_sphere(0.17, 32, 16), "suit", T(0, 1.73), name="helmet")
    m.add("as_visor", lambda: _visor(0.176), "gold", T(0, 1.73), name="visor")
    m.add("as_stripe", lambda: MS.box(0.52, 0.06, 0.34), accent, T(0, 1.35), name="stripe")
    for side, sx in (("l", -1), ("r", 1)):
        m.add("as_uarm", lambda: MS.capsule(0.075, 0.34, 12, 4).transform(M.rotate_x(math.pi)), "suit",
              T(sx * 0.33, 1.47), name=f"uarm_{side}")
        m.add("as_larm", lambda: MS.capsule(0.065, 0.32, 12, 4).transform(M.rotate_x(math.pi)), "suit",
              T(sx * 0.33, 1.15), name=f"larm_{side}")
        m.add("as_glove", lambda: MS.rounded_box(0.1, 0.12, 0.08, 0.035, 2), "rubber", T(sx * 0.33, 0.86), name=f"glove_{side}")
        m.add("as_uleg", lambda: MS.capsule(0.095, 0.46, 12, 4).transform(M.rotate_x(math.pi)), "suit",
              T(sx * 0.13, 0.92), name=f"uleg_{side}")
        m.add("as_lleg", lambda: MS.capsule(0.085, 0.44, 12, 4).transform(M.rotate_x(math.pi)), "suit",
              T(sx * 0.13, 0.5), name=f"lleg_{side}")
        m.add("as_boot", lambda: MS.rounded_box(0.15, 0.12, 0.28, 0.05, 2), "rubber", T(sx * 0.13, 0.06, 0.04), name=f"boot_{side}")
    return m


def _visor(r):
    """Kaskın ön yarısında küresel kuşak (altın kaplama)."""
    s = MS.uv_sphere(r, 32, 16)
    keep = (s.pos[:, 2] > r * 0.15) & (s.pos[:, 1] > -r * 0.45) & (s.pos[:, 1] < r * 0.55)
    t = s.idx.reshape(-1, 3)
    ok = keep[t].all(1)
    return MS.MeshData(s.pos, t[ok].reshape(-1), s.nrm, s.uv)


# ============================================================================ kayalar
def rock_variants(n=6, seed=11):
    """Düzensiz kaya mesh'leri: gürültüyle bozulmuş, alttan düzleştirilmiş, keskin kenarlı."""
    out = []
    for k in range(n):
        def build(k=k):
            d = MS.icosphere(1.0, 2)
            d.pos[:, 1] *= 0.62
            d = d.displace(0.32, 1.3 + 0.2 * k, seed + k * 13, 4)
            d.pos[:, 1] = np.maximum(d.pos[:, 1], -0.25)
            return d.flat()
        out.append((f"rock{k}", build))
    return out


# ============================================================================ koloni yapıları
# Koloni görünümü (colonyview.py) için ek yapılar. Ölçüler metre; ayak izi = hücre × colonyview.S.
# Gerçek dayanaklar: güneş panelleri ve fisyon reaktörü NASA Fission Surface Power (40 kWe, radyatör kanatlı);
# buz sondajı NASA/Honeybee TRIDENT matkabı ve PRIME-1 benzeri; regolit kalkanı (kum torbası seti) ESA/NASA
# Ay üssü önerilerindeki regolit örtüsü. Biçimler temsilidir [VARSAYIM: oran ve ayrıntı oyun ölçeğinde].
def solar_field(w=8.0, d=8.0):
    m = Model("güneş tarlası")
    m.add("sf_base", lambda: MS.box(w, 0.12, d, 0.5), "pad", T(0, -0.04))
    nx, nz = max(1, int(w / 3.6)), max(1, int(d / 2.9))
    for a in range(nx):
        for b in range(nz):
            px, pz = -w / 2 + (a + 0.5) * w / nx, -d / 2 + (b + 0.5) * d / nz
            m.add("sol_post", lambda: MS.cylinder(0.07, 1.1, 8), "steel", T(px, 0, pz))
            m.add("sol_panel", lambda: MS.box(3.2, 0.06, 2.1, 0.5), "solar", T(px, 1.25, pz, rx=-0.42), name="izleyici_panel")
            m.add("sol_frame", lambda: _window_frame(3.2, 2.1, 0.06, 0.05), "aluminum", T(px, 1.25, pz, rx=-0.42 - math.pi / 2),
                  name="izleyici_cerceve")
    m.add("sf_inv", lambda: MS.rounded_box(0.9, 0.9, 0.6, 0.06, 2), "aluminum", T(w / 2 - 0.6, 0.45, d / 2 - 0.4))
    m.add("sf_led", lambda: MS.box(0.3, 0.06, 0.04), "accent_cyan", T(w / 2 - 0.6, 0.8, d / 2 - 0.08), shadow=False)
    return m


def reactor(w=8.0, d=8.0):
    m = Model("fisyon reaktörü")
    m.add("rx_pad", lambda: MS.cylinder(min(w, d) / 2 - 0.3, 0.3, 40), "pad", T(0, -0.1))
    m.add("reac_body", lambda: MS.cylinder(1.6, 3.0, 40).compute_tangents(), "aluminum", T(0, 0.3, 0))
    m.add("reac_top", lambda: MS.dome(1.6, 40, 12), "hab", T(0, 3.3, 0))
    m.add("reac_band", lambda: _ring(1.6, 0.2, 0.06, 40), "yellow", T(0, 2.2, 0))
    for i in range(8):                                        # radyatör kanatları (atık ısıyı uzaya yayar)
        a = i / 8 * math.tau
        m.add("reac_fin", lambda: MS.box(1.5, 2.4, 0.05), "steel", T(math.cos(a) * 2.1, 1.6, math.sin(a) * 2.1, ry=-a))
    for i in range(10):                                       # güvenlik çiti
        a = i / 10 * math.tau
        m.add("rx_fence", lambda: MS.cylinder(0.05, 1.2, 6), "yellow", T(math.cos(a) * (min(w, d) / 2 - 0.5), 0.1,
                                                                        math.sin(a) * (min(w, d) / 2 - 0.5)))
    m.add("rx_lamp", lambda: MS.uv_sphere(0.1, 10, 6), "beacon", T(0, 4.95, 0), shadow=False, name="isaret")
    m.light((0, 3.8, 2.2), (1.0, 0.9, 0.6), 3.0, 7.0)
    return m


def battery_bank(w=8.0, d=4.0):
    m = Model("batarya deposu")
    m.add("bt_base", lambda: MS.box(w, 0.25, d, 0.5), "pad", T(0, -0.08))
    n = max(2, int(w / 1.6))
    for i in range(n):
        x = -w / 2 + (i + 0.5) * w / n
        m.add("bt_cell", lambda: MS.rounded_box(1.2, 1.6, d * 0.6, 0.08, 2), "aluminum", T(x, 0.9, 0))
        m.add("bt_strip", lambda: MS.box(0.9, 0.08, 0.04), "accent_cyan", T(x, 1.4, -d * 0.3 - 0.02), shadow=False)
    m.add("bt_cable", lambda: MS.box(w - 0.6, 0.12, 0.3), "rubber", T(0, 0.08, d / 2 - 0.4))
    return m


def oxygen_plant(w=8.0, d=8.0):
    m = Model("oksijen tesisi")
    m.add("ox_base", lambda: MS.box(w, 0.3, d, 0.5), "pad", T(0, -0.1))
    m.add("ox_body", lambda: MS.rounded_box(w * 0.5, 2.6, d * 0.45, 0.2, 3).compute_tangents(), "hab", T(-w * 0.18, 1.3, -d * 0.15))
    m.add("ox_vent", lambda: MS.cylinder(0.3, 1.0, 16), "steel", T(-w * 0.28, 2.6, -d * 0.2))
    for i in range(3):                                        # O₂ tankları (dikey kapsül)
        x = w * 0.18 + (i - 1) * 1.2
        m.add("ox_tank", lambda: MS.capsule(0.45, 2.2, 16, 5), "aluminum", T(x, 1.55, d * 0.22))
        m.add("ox_band", lambda: _ring(0.46, 0.12, 0.03, 24), "accent_cyan", T(x, 1.6, d * 0.22))
    m.add("ox_pipe", lambda: MS.tube([(-1.2, 0.0, 0.0), (0.0, 0.6, 0.0), (2.2, 0.6, 0.0)], 0.08, 8), "steel",
          T(-w * 0.05, 1.0, d * 0.05))
    m.add("ox_win", lambda: MS.box(1.2, 0.6, 0.06), "window", T(-w * 0.18, 1.7, -d * 0.15 + d * 0.225 + 0.03), name="pencere")
    m.light((-w * 0.18, 2.4, d * 0.2), (0.7, 0.95, 1.0), 3.0, 7.0)
    return m


def ice_drill(w=8.0, d=8.0):
    m = Model("buz sondajı")
    m.add("id_base", lambda: MS.box(w * 0.8, 0.3, d * 0.8, 0.5), "pad", T(0, -0.1))
    m.add("id_tower", lambda: _lattice(7.0, 1.4), "steel", T(0, 0.2, 0))
    m.add("id_pipe", lambda: MS.cylinder(0.12, 7.6, 12), "aluminum", T(0, -0.6, 0), name="matkap")
    m.add("id_head", lambda: MS.rounded_box(1.0, 0.6, 1.0, 0.08, 2), "yellow", T(0, 6.8, 0))
    m.add("id_house", lambda: MS.rounded_box(2.6, 1.8, 2.0, 0.12, 2).compute_tangents(), "yellow", T(-w * 0.25, 0.95, d * 0.22))
    m.add("id_tank", lambda: MS.capsule(0.55, 2.0, 16, 5), "aluminum", T(w * 0.28, 0.7, d * 0.2, rz=math.pi / 2))
    m.add("id_lamp", lambda: MS.uv_sphere(0.08, 10, 6), "beacon", T(0, 7.25, 0), shadow=False, name="isaret")
    return m


def regolith_berm(w=12.0, d=4.0):
    """Kum torbası seti: üç sıra, yukarı doğru daralır."""
    m = Model("regolit kalkanı")
    for row, (n, y) in enumerate(((int(w / 1.1), 0.3), (int(w / 1.1) - 1, 0.85), (int(w / 1.1) - 2, 1.35))):
        for i in range(n):
            x = -w / 2 + (i + 0.5 + row * 0.5) * w / int(w / 1.1)
            m.add(f"bm_bag{row}", lambda r=row: MS.rounded_box(1.05, 0.55, d * (0.7 - r * 0.15), 0.2, 3),
                  "rock_red" if (i + row) % 3 else "rock",
                  T(x, y, 0, ry=0.04 * ((i * 7 + row) % 3 - 1)), name=f"torba{row}")
    return m


def _colony_hab(fw, fd, key):
    return habitat(round(min(fw, fd) / 2 * 0.62, 1), key)


# koloni bina anahtarı (data.COLONY_BUILDINGS) -> yapıcı(w, d). Ölçüler ayak izinin dönmemiş hâli.
COLONY_MODELS = {
    "house": lambda w, d: _colony_hab(w, d, "house"),
    "gym": lambda w, d: _colony_hab(w, d, "gym"),
    "mine": lambda w, d: hangar(w * 0.92, d * 0.86, 4.2),
    "hut": lambda w, d: laboratory(w * 0.86, d * 0.7),
    "hospital": lambda w, d: laboratory(w * 0.88, d * 0.7),
    "school": lambda w, d: control_center(w * 0.86, d * 0.72),
    "park": lambda w, d: greenhouse(w * 0.9, d * 0.8),
    "greenhouse": lambda w, d: greenhouse(w * 0.9, d * 0.8),
    "solar": lambda w, d: solar_field(w * 0.92, d * 0.92),
    "battery": lambda w, d: battery_bank(w * 0.9, d * 0.8),
    "oxygen": lambda w, d: oxygen_plant(w * 0.92, d * 0.92),
    "icedrill": lambda w, d: ice_drill(w, d),
    "reactor": lambda w, d: reactor(w, d),
    "shield": lambda w, d: regolith_berm(w * 0.95, d * 0.9),
}
