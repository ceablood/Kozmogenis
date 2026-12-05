# -*- coding: utf-8 -*-
"""
İÇ MEKÂNLAR (GPU kipi)
Yapıların içi ayrı sahnelerdir; kapıdan girilince dış sahne yerine çizilir. Her iç mekân:
  * mimari: zemin, duvar/kubbe (içe bakan yüzler), tavan, kapı
  * eşyalar: ranza, mutfak, masa-sandalye, dolap, ekran (ışıyan), laboratuvar tezgâhı, eldivenli kutu, mikroskop,
    numune rafı, kontrol konsolları, büyük ekran, bitki sıraları, yetiştirme ışıkları, rover bölmesi, alet rafı
  * nokta ışıklar (iç aydınlatma; gece-gündüz ortam rengiyle değişmez — yapay ışık)
  * çarpışma dikdörtgenleri (oyuncu eşyaların içinden geçmez), sınır dairesi/kutusu
  * etkileşim noktaları: (ad, konum, eylem anahtarı, açıklama)
Ölçüler gerçeğe yakın: ranza 2,0 × 0,9 m, tezgâh yüksekliği 0,9 m, kapı 1,0 × 2,0 m.
Kubbeli yaşam alanının iç yarıçapı, dış modeldeki yarıçapla aynıdır (tutarlılık).
"""
import math

import numpy as np

from . import glmath as M
from . import mesh as MS
from .models import Model, T, _window_frame
from .scene import MeshRenderer, Node, PointLight, Scene

F32 = np.float32


def _inward(d):
    """Mesh'i içe çevir (sarım ve normaller ters): içeriden görülen duvar ve kubbeler için."""
    t = d.idx.reshape(-1, 3)
    return MS.MeshData(d.pos, t[:, ::-1].reshape(-1), -d.nrm, d.uv, d.col)


class Interior:
    def __init__(self, kind, name):
        self.kind = kind
        self.name = name
        self.model = Model(name)
        self.colliders = []          # (x0, z0, x1, z1)
        self.bound = None            # ("circle", r) | ("rect", hw, hd)
        self.spawn = (0.0, 0.0, 0.0)  # x, z, bakış
        self.exit = (0.0, 0.0)
        self.points = []             # (anahtar, x, z, yarıçap, ad, açıklama)
        self.beds = []               # (x, y, z, yön) — gece kolonist yerleri
        self.lights = []

    def add(self, *a, **kw):
        self.model.add(*a, **kw)
        return self

    def box(self, key, w, h, d, mat, x, y, z, ry=0.0, collide=True, name=None):
        self.model.add(key, lambda: MS.rounded_box(w, h, d, min(0.04, min(w, h, d) / 4), 2), mat, T(x, y + h / 2, z, ry=ry), name=name)
        if collide:
            c, s = abs(math.cos(ry)), abs(math.sin(ry))
            hw, hd = (w * c + d * s) / 2, (w * s + d * c) / 2
            self.colliders.append((x - hw, z - hd, x + hw, z + hd))

    def point(self, key, x, z, r, name, desc):
        self.points.append((key, x, z, r, name, desc))

    def light(self, x, y, z, col=(1.0, 0.86, 0.7), inten=5.0, rad=8.0):
        self.model.light((x, y, z), col, inten, rad)
        self.lights.append((x, y, z))

    # ------------------------------------------------------------ çarpışma
    def blocked(self, x, z, r=0.3):
        if self.bound[0] == "circle":
            if math.hypot(x, z) > self.bound[1] - r:
                return True
        else:
            if abs(x) > self.bound[1] - r or abs(z) > self.bound[2] - r:
                return True
        for x0, z0, x1, z1 in self.colliders:
            if x0 - r < x < x1 + r and z0 - r < z < z1 + r:
                return True
        return False

    def nearest_point(self, x, z):
        best, bd = None, 9.0
        for p in self.points:
            d = math.hypot(x - p[1], z - p[2])
            if d < p[3] and d < bd:
                best, bd = p, d
        return best


# ============================================================================ yaşam alanı (kubbe)
def habitat_interior(r=5.0):
    it = Interior("hab", "Yaşam alanı")
    it.bound = ("circle", r - 0.15)
    it.add("in_floor", lambda: MS.cylinder(r, 0.05, 64), "rover_frame", T(0, -0.05))
    it.add("in_wall", lambda: _inward(MS.cylinder(r, 1.15, 64, False)), "hab", T(0, 0.0))
    it.add("in_dome", lambda: _inward(MS.dome(r, 64, 20)), "hab", T(0, 1.15))
    it.add("in_ring", lambda: _inward(MS.cylinder(r - 0.02, 0.15, 64, False)), "hab_trim", T(0, 1.1))
    # kapı (hava kilidi iç kapısı): -z yönünde
    it.add("in_door", lambda: MS.rounded_box(1.1, 2.0, 0.1, 0.04, 2), "hab_trim", T(0, 1.0, -r + 0.06))
    it.add("in_doorf", lambda: _window_frame(1.1, 2.0, 0.12, 0.08), "steel", T(0, 1.0, -r + 0.08))
    it.spawn = (0.0, -r + 1.0, 0.0)
    it.exit = (0.0, -r + 0.6)
    it.point("exit", 0.0, -r + 0.7, 1.0, "Hava kilidi", "Dışarı çık")
    # ranzalar (doğu yarısı): 3 ranza, üst-alt
    for k in range(3):
        a = math.radians(30 + k * 40)
        x, z = math.cos(a) * (r - 1.3), math.sin(a) * (r - 1.3)
        ry = -a + math.pi / 2
        it.box("bunk_frame", 0.95, 0.05, 2.0, "steel", x, 0.4, z, ry, collide=True)
        it.box("bunk_mat", 0.85, 0.15, 1.9, "suit", x, 0.45, z, ry, collide=False)
        it.box("bunk_top", 0.95, 0.05, 2.0, "steel", x, 1.45, z, ry, collide=False)
        it.box("bunk_mat2", 0.85, 0.15, 1.9, "suit_orange", x, 1.5, z, ry, collide=False)
        for sx in (-0.45, 0.45):
            for sz in (-0.95, 0.95):
                px = x + math.cos(ry) * sx + math.sin(ry) * sz
                pz = z - math.sin(ry) * sx + math.cos(ry) * sz
                it.add("bunk_post", lambda: MS.cylinder(0.03, 1.55, 6), "steel", T(px, 0, pz))
        it.beds.append((x, 0.62, z, ry))
        it.beds.append((x, 1.67, z, ry))
    it.point("bed", math.cos(math.radians(70)) * (r - 2.2), math.sin(math.radians(70)) * (r - 2.2), 1.4, "Ranza",
             "Dinlen (gece ise sabaha kadar uyu, oksijen dolar)")
    # mutfak (batı)
    kx, kz = -r + 1.0, 0.4
    it.box("kitchen", 0.7, 0.9, 2.6, "aluminum", kx, 0.0, kz)
    it.box("kitchen_top", 0.75, 0.05, 2.65, "rover", kx, 0.9, kz, collide=False)
    it.box("fridge", 0.7, 1.9, 0.7, "hab", kx, 0.0, kz - 1.75)
    it.box("microwave", 0.4, 0.28, 0.35, "rover_frame", kx, 0.95, kz + 0.6, collide=False)
    it.point("kitchen", kx + 0.9, kz, 1.2, "Mutfak", "Yemek ye (moral)")
    # masa ve sandalyeler (orta)
    it.add("table", lambda: MS.cylinder(0.8, 0.05, 32), "rover", T(-1.0, 0.75, 1.0))
    it.add("table_leg", lambda: MS.cylinder(0.06, 0.75, 8), "steel", T(-1.0, 0.0, 1.0))
    it.colliders.append((-1.85, 0.15, -0.15, 1.85))
    for k in range(4):
        a = k * math.pi / 2 + 0.4
        cx, cz = -1.0 + math.cos(a) * 1.15, 1.0 + math.sin(a) * 1.15
        it.box("chair", 0.45, 0.45, 0.45, "hab_trim", cx, 0.0, cz, collide=False)
        it.box("chair_back", 0.45, 0.5, 0.06, "hab_trim", cx + math.cos(a) * 0.22, 0.45, cz + math.sin(a) * 0.22, -a + math.pi / 2,
               collide=False)
    # dolaplar ve ekran (kuzey)
    for k in range(4):
        it.box("locker", 0.55, 1.9, 0.5, "steel", -1.2 + k * 0.6, 0.0, r - 1.1)
    it.add("screen", lambda: MS.box(1.4, 0.8, 0.04), "screen", T(1.5, 1.4, r - 0.75, ry=math.pi))
    it.point("screen", 1.5, r - 1.5, 1.2, "Bilgi ekranı", "Koloni durumu")
    for k in range(5):                                             # bitki rafı
        it.add(f"plant{k % 3}", lambda k=k: MS.leafy_plant(k % 3, 8, 0.22, 0.18), "leaf",
               T(2.6 + (k % 2) * 0.3, 0.9 + (k // 2) * 0.35 - 0.05, 1.0 + k * 0.25), shadow=False)
    it.box("shelf", 0.6, 1.8, 1.6, "rover_frame", 2.75, 0.0, 1.5)
    it.light(0, r * 0.8, 0, (1.0, 0.9, 0.78), 7.0, r * 2.2)
    it.light(-1.0, 2.0, 1.0, (1.0, 0.82, 0.62), 3.0, 4.0)
    it.light(kx + 0.3, 2.0, kz, (0.85, 0.95, 1.0), 2.5, 3.5)
    return it


# ============================================================================ laboratuvar
def lab_interior(w=11.0, d=8.0):
    it = Interior("lab", "Araştırma laboratuvarı")
    hw, hd = w / 2 - 0.3, d / 2 - 0.3
    it.bound = ("rect", hw, hd)
    _room(it, w, d, 3.0)
    it.spawn = (1.5, hd - 0.8, math.pi)
    it.exit = (1.5, hd - 0.3)
    it.point("exit", 1.5, hd - 0.5, 1.0, "Kapı", "Dışarı çık")
    for k in range(3):                                             # tezgâhlar
        x = -hw + 1.6 + k * 3.2
        it.box("bench", 2.4, 0.9, 0.9, "aluminum", x, 0.0, -0.8)
        it.box("bench_top", 2.5, 0.05, 1.0, "rover", x, 0.9, -0.8, collide=False)
        it.add("monitor", lambda: MS.box(0.6, 0.38, 0.04), "screen_amber" if k == 1 else "screen", T(x - 0.6, 1.25, -1.15))
        it.add("scope", lambda: MS.MeshData.merge([MS.cylinder(0.12, 0.08, 12), MS.cylinder(0.03, 0.35, 8).translated(0, 0.08, 0),
                                                   MS.cylinder(0.05, 0.25, 10).transform(M.rotate_x(0.5)).transform(M.translate(0, 0.38, 0))]),
               "steel", T(x + 0.5, 0.95, -0.8))
    it.box("glovebox", 1.6, 0.9, 0.8, "steel", hw - 1.0, 0.9, hd - 1.4, collide=False)
    it.box("glovebox_base", 1.6, 0.9, 0.8, "rover_frame", hw - 1.0, 0.0, hd - 1.4)
    it.add("glovebox_glass", lambda: MS.box(1.5, 0.6, 0.02), "glass", T(hw - 1.0, 1.4, hd - 1.82), shadow=False)
    for k in range(4):                                             # numune rafı
        it.box("rack", 1.0, 0.04, 0.5, "steel", -hw + 0.6, 0.5 + k * 0.45, hd - 0.5, collide=False)
        for j in range(4):
            it.add("vial", lambda: MS.cylinder(0.04, 0.16, 8), "accent_cyan", T(-hw + 0.25 + j * 0.22, 0.54 + k * 0.45, hd - 0.5))
    it.colliders.append((-hw, hd - 0.8, -hw + 1.2, hd))
    it.point("bench", -hw + 1.6, 0.2, 1.4, "Spektrometre tezgâhı", "Numuneleri analiz et")
    it.point("glovebox", hw - 1.0, hd - 2.3, 1.2, "Eldivenli kutu", "Steril numune incelemesi")
    for x in (-3.0, 0.0, 3.0):
        it.light(x, 2.7, 0.0, (0.85, 0.95, 1.0), 4.5, 6.0)
    return it


def _room(it, w, d, h, floor_mat="rover_frame", wall_mat="hab"):
    # zemin ayrı malzemedir; duvar kutusunun tabanı zeminin 2 cm altında kalır (aynı düzlemde z-çakışması olmasın),
    # kutunun üst yüzü tavandır
    it.add("rm_floor", lambda: MS.box(w, 0.05, d), floor_mat, T(0, -0.025))
    it.add("rm_walls", lambda: _inward(MS.box(w, h + 0.02, d).translated(0, h / 2 - 0.01, 0)), wall_mat, T(0, 0))


# ============================================================================ kontrol merkezi
def control_interior(w=12.0, d=9.0):
    it = Interior("control", "Kontrol merkezi")
    hw, hd = w / 2 - 0.3, d / 2 - 0.3
    it.bound = ("rect", hw, hd)
    _room(it, w, d, 3.2)
    it.spawn = (0.0, -hd + 0.8, 0.0)
    it.exit = (0.0, -hd + 0.3)
    it.point("exit", 0.0, -hd + 0.5, 1.0, "Kapı", "Dışarı çık")
    it.add("wall_screen", lambda: MS.box(6.0, 2.0, 0.05), "screen", T(0, 1.7, hd - 0.05, ry=math.pi))
    for k in range(5):                                             # yarım daire konsollar
        a = math.radians(-60 + k * 30)
        x, z = math.sin(a) * 3.4, hd - 1.2 - math.cos(a) * 3.4 + 0.6
        it.box("console", 1.4, 0.8, 0.7, "rover_frame", x, 0.0, z, -a)
        it.add("console_screen", lambda: MS.box(1.2, 0.5, 0.03), "screen_amber" if k % 2 else "screen", T(x, 1.1, z, ry=-a, rx=-0.35))
        it.box("chair", 0.5, 0.45, 0.5, "hab_trim", x - math.sin(a) * 0.9, 0.0, z - math.cos(a) * 0.9 + 0.0, collide=False)
    it.point("console", 0.0, 0.6, 1.6, "Görev konsolu", "Görevler ve NOVA")
    it.point("screen", 0.0, hd - 1.6, 1.4, "Canlı veri ekranı", "NASA / TÜBİTAK / TÜİK verileri")
    for x in (-3.5, 0.0, 3.5):
        it.light(x, 3.0, 0.0, (0.8, 0.9, 1.0), 4.0, 6.5)
    return it


# ============================================================================ sera
def greenhouse_interior(w=12.0, d=7.0):
    it = Interior("greenhouse", "Sera")
    hw, hd = w / 2 - 0.3, d / 2 - 0.3
    it.bound = ("rect", hw, hd)
    it.add("gh_floor", lambda: MS.box(w, 0.05, d), "rover_frame", T(0, -0.025))
    it.add("gh_roof", lambda: _inward(MS.box(w, 3.02, d).translated(0, 1.49, 0)), "glass", T(0, 0), shadow=False)
    it.spawn = (0.0, -hd + 0.6, 0.0)
    it.exit = (0.0, -hd + 0.2)
    it.point("exit", 0.0, -hd + 0.4, 1.0, "Kapı", "Dışarı çık")
    for k in range(3):
        z = -hd + 1.6 + k * 1.9
        it.box("gh_bed", w - 2.0, 0.6, 0.9, "hab_trim", 0.3, 0.0, z)
        it.add("gh_soil", lambda: MS.box(w - 2.2, 0.04, 0.8), "soil", T(0.3, 0.6, z), shadow=False)
        for j in range(16):
            v = (j * 7 + k * 3) % 4
            it.add(f"gh_plant{v}", lambda v=v: MS.leafy_plant(10 + v, 11, 0.32, 0.27), "leaf",
                   T(-hw + 1.6 + j * 0.62, 0.62, z + (0.15 if j % 2 else -0.15), ry=j * 1.3))
        it.add("gh_lamp", lambda: MS.box(w - 2.0, 0.05, 0.2), "accent_cyan", T(0.3, 2.2, z), shadow=False)
        it.light(0.3, 2.1, z, (0.8, 0.45, 1.0), 4.0, 5.0)
    it.point("plants", 0.0, -hd + 1.1, 1.6, "Hidroponik yataklar", "Hasat et (taze besin)")
    return it


# ============================================================================ hangar
def hangar_interior(w=13.0, d=10.0):
    it = Interior("hangar", "Araç hangarı")
    hw, hd = w / 2 - 0.3, d / 2 - 0.3
    it.bound = ("rect", hw, hd)
    _room(it, w, d, 5.0, "pad", "aluminum")
    it.spawn = (0.0, -hd + 0.8, 0.0)
    it.exit = (0.0, -hd + 0.3)
    it.point("exit", 0.0, -hd + 0.5, 1.2, "Kapı", "Dışarı çık")
    it.add("bay_line", lambda: MS.box(4.0, 0.01, 6.0), "yellow", T(0, 0.01, 0.6))
    it.add("bay_inner", lambda: MS.box(3.8, 0.012, 5.8), "rover_frame", T(0, 0.012, 0.6))
    for k in range(3):
        it.box("toolrack", 1.6, 2.0, 0.4, "steel", -hw + 1.0, 0.0, -2.0 + k * 2.0, math.pi / 2)
    it.box("workbench", 2.4, 0.9, 0.9, "aluminum", hw - 0.8, 0.0, 1.0, math.pi / 2)
    it.box("charger", 0.6, 1.6, 0.4, "steel", 2.6, 0.0, hd - 0.5)
    it.point("bench", hw - 1.8, 1.0, 1.4, "Tamir tezgâhı", "Rover hasarını onar")
    for x in (-3.0, 3.0):
        it.light(x, 4.6, 0.0, (1.0, 0.92, 0.8), 7.0, 9.0)
    return it


BUILDERS = {"hab_a": lambda s: habitat_interior(min(s["w"], s["d"]) / 2),
            "hab_b": lambda s: habitat_interior(min(s["w"], s["d"]) / 2),
            "hab_c": lambda s: habitat_interior(min(s["w"], s["d"]) / 2),
            "lab": lambda s: lab_interior(s["w"], s["d"]),
            "control": lambda s: control_interior(s["w"], s["d"]),
            "greenhouse": lambda s: greenhouse_interior(s["w"], s["d"]),
            "hangar": lambda s: hangar_interior(s["w"], s["d"])}


class InteriorScene:
    """Bir iç mekânın GPU sahnesi + iç ortam ışığı. Kişiler (oyuncu, uyuyan kolonistler) eklenir."""

    def __init__(self, view, key, struct):
        from . import models as MD
        self.view = view
        self.key = key
        self.it = BUILDERS[key](struct)
        self.scene = Scene()
        MD.instantiate(self.it.model, view.res, view.L, self.scene.root)
        self.player = MD.instantiate(MD.astronaut("suit_orange"), view.res, view.L, self.scene.root)
        self.sleepers = [MD.instantiate(MD.astronaut("hab"), view.res, view.L, self.scene.root) for _ in self.it.beds]
        for n in self.sleepers:
            n.visible = False

    def place_sleepers(self, n):
        """Gece bu yaşam alanında dinlenen kolonist sayısı kadar ranzaya yatırır."""
        for k, node in enumerate(self.sleepers):
            if k < n:
                x, y, z, ry = self.it.beds[k]
                node.visible = True
                node.set_pos(x, y, z)
                node.set_rot(M.quat_mul(M.quat_axis((0, 1, 0), ry), M.quat_axis((1, 0, 0), -math.pi / 2)))
            else:
                node.visible = False

    # ------------------------------------------------------------ kamera
    def orbit_camera(self, cam, t):
        """Yavaş dolaşan iç kamera: göz hizasında (1,65 m), odanın ortasına bakar; sınırların içinde kalır."""
        b = self.it.bound
        rad = (b[1] * 0.62) if b[0] == "circle" else min(b[1], b[2]) * 0.7
        a = t * 0.09
        x, z = math.cos(a) * rad, math.sin(a) * rad
        for _ in range(8):                         # eşyanın içine düşmesin
            if not self.it.blocked(x, z, 0.25):
                break
            x, z = x * 0.85, z * 0.85
        cam.pos = np.array((x, 1.65, z), F32)
        cam.target = np.array((-x * 0.3, 1.05, -z * 0.3), F32)
        cam.fov = 70.0
        cam.near = 0.05


INDOOR_LIGHT = {"hab": {"ambient_up": (0.09, 0.085, 0.08), "ambient_down": (0.04, 0.035, 0.03), "exposure": 1.25},
                "lab": {"ambient_up": (0.09, 0.1, 0.11), "ambient_down": (0.04, 0.045, 0.05), "exposure": 1.2},
                "control": {"ambient_up": (0.05, 0.06, 0.08), "ambient_down": (0.02, 0.025, 0.03), "exposure": 1.35},
                "greenhouse": {"ambient_up": (0.1, 0.07, 0.12), "ambient_down": (0.04, 0.05, 0.03), "exposure": 1.2},
                "hangar": {"ambient_up": (0.08, 0.075, 0.07), "ambient_down": (0.04, 0.035, 0.03), "exposure": 1.2}}
