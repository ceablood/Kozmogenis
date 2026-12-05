# -*- coding: utf-8 -*-
"""
SAHNE AĞACI
Node: konum / dönme (dördey) / ölçek, çocuklar, kirli bayrağıyla önbelleklenen dünya matrisi.
Bileşenler:
  MeshRenderer      — mesh + malzeme, gölge atar mı, LOD listesi [(uzaklık, mesh)], görünürlük
  InstancedRenderer — aynı mesh'in çok kopyası (kayalar, çakıllar, paneller): tek çizim çağrısı
  PointLight        — nokta ışık (pencere, fener, roket alevi): renk, yarıçap, titreme
Sahne her karede:
  1) dünya matrislerini günceller (yalnız değişen dallar),
  2) görüş konisi + uzaklık ayıklaması yapar, LOD seçer,
  3) çizim listelerini malzemeye göre sıralar (durum değişimi az), saydamları uzaktan yakına sıralar,
  4) kameraya en yakın MAX_LIGHTS nokta ışığı seçer.
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32
MAX_LIGHTS = 16


class Node:
    __slots__ = ("name", "pos", "rot", "scl", "children", "parent", "_world", "_dirty", "components", "visible", "tag")

    def __init__(self, name="", pos=(0, 0, 0), rot=None, scl=(1, 1, 1)):
        self.name = name
        self.pos = np.asarray(pos, F32).copy()
        self.rot = M.quat() if rot is None else np.asarray(rot, F32).copy()
        self.scl = np.asarray(scl if not np.isscalar(scl) else (scl, scl, scl), F32).copy()
        self.children = []
        self.parent = None
        self._world = M.identity()
        self._dirty = True
        self.components = []
        self.visible = True
        self.tag = None

    # ------------------------------------------------------------ ağaç
    def add(self, child):
        if child.parent is not None:
            child.parent.children.remove(child)
        child.parent = self
        self.children.append(child)
        child.mark()
        return child

    def remove(self, child):
        if child in self.children:
            self.children.remove(child)
            child.parent = None

    def attach(self, comp):
        comp.node = self
        self.components.append(comp)
        return comp

    def find(self, name):
        if self.name == name:
            return self
        for c in self.children:
            r = c.find(name)
            if r is not None:
                return r
        return None

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    # ------------------------------------------------------------ dönüşüm
    def mark(self):
        self._dirty = True
        for c in self.children:
            c.mark()

    def set_pos(self, x, y=None, z=None):
        self.pos[:] = (x, y, z) if y is not None else x
        self.mark()

    def set_rot(self, q):
        self.rot[:] = q
        self.mark()

    def set_yaw(self, a):
        self.rot[:] = M.quat_axis((0, 1, 0), a)
        self.mark()

    def set_scale(self, s):
        self.scl[:] = (s, s, s) if np.isscalar(s) else s
        self.mark()

    @property
    def local(self):
        return M.translate(*self.pos) @ M.quat_to_mat(self.rot) @ M.scale(*self.scl)

    @property
    def world(self):
        if self._dirty:
            loc = self.local
            self._world = loc if self.parent is None else self.parent.world @ loc
            self._dirty = False
        return self._world

    @property
    def world_pos(self):
        return self.world[:3, 3]


class MeshRenderer:
    def __init__(self, mesh, material, shadow=True, lods=None, max_dist=1e9):
        self.mesh = mesh
        self.material = material
        self.shadow = shadow
        self.lods = sorted(lods or [], key=lambda x: x[0])    # [(uzaklık, mesh)]: uzaklık aşılınca bu mesh
        self.max_dist = max_dist
        self.node = None
        self.params = (1.0, 1.0, 1.0, 1.0)                     # malzeme başına renk/parametre çarpanı

    def pick(self, dist):
        m = self.mesh
        for d, alt in self.lods:
            if dist > d:
                m = alt
        return m

    def sphere(self):
        b = self.mesh.bounds
        w = self.node.world
        c = M.transform_points(w, [b.center])[0]
        s = float(np.max(np.linalg.norm(w[:3, :3], axis=0)))
        return c, b.radius * s


class InstancedRenderer:
    """Aynı mesh'in birçok kopyası; ayıklama bütün grup için (sınır küresi) ya da parça parça yapılır."""

    def __init__(self, mesh, material, mats, params=None, shadow=True, max_dist=1e9, cell=40.0, lods=None):
        self.mesh = mesh
        self.lods = sorted(lods or [], key=lambda x: x[0])     # [(uzaklık, mesh)] hücre merkezine göre
        self.material = material
        self.shadow = shadow
        self.max_dist = max_dist
        self.node = None
        mats = np.asarray(mats, F32)
        self.params = np.ones((len(mats), 4), F32) if params is None else np.asarray(params, F32)
        # örnekleri ızgara hücrelerine böl: kamera uzağındaki/arkasındaki hücreler gönderilmez
        pos = mats[:, :3, 3]
        keys = np.floor(pos[:, [0, 2]] / cell).astype(np.int32)
        self.cells = []
        r0 = mesh.bounds.radius * float(np.max(np.linalg.norm(mats[:, :3, :3], axis=1))) if len(mats) else 0
        for k in np.unique(keys, axis=0) if len(mats) else []:
            sel = np.all(keys == k, axis=1)
            p = pos[sel]
            c = p.mean(0)
            r = float(np.max(np.linalg.norm(p - c, axis=1))) + r0
            self.cells.append((c, r, mats[sel], self.params[sel]))
        self._last = None

    def visible(self, frustum, cam_pos, max_dist=None):
        """[(mesh, matrisler, parametreler)] — LOD'a göre gruplanmış görünür örnekler."""
        md = self.max_dist if max_dist is None else min(self.max_dist, max_dist)
        groups = {}
        for c, r, m, p in self.cells:
            d = float(np.linalg.norm(c - cam_pos))
            if d - r > md:
                continue
            if frustum is not None and not frustum.sphere(c, r):
                continue
            mesh = self.mesh
            for ld, alt in self.lods:
                if d - r * 0.5 > ld:
                    mesh = alt
            g = groups.setdefault(id(mesh), (mesh, [], []))
            g[1].append(m)
            g[2].append(p)
        return [(mesh, np.concatenate(ms), np.concatenate(ps)) for mesh, ms, ps in groups.values()]


class PointLight:
    def __init__(self, color=(1.0, 0.8, 0.6), intensity=6.0, radius=8.0, flicker=0.0):
        self.color = np.asarray(color, F32)
        self.intensity = intensity
        self.radius = radius
        self.flicker = flicker
        self.node = None
        self.enabled = True

    def value(self, t):
        k = self.intensity
        if self.flicker:
            k *= 1.0 + self.flicker * (math.sin(t * 23.0 + id(self) % 97) * 0.5 + math.sin(t * 7.3) * 0.5)
        return self.color * k


class DrawItem:
    __slots__ = ("mesh", "material", "model", "params", "dist", "shadow", "instanced")

    def __init__(self, mesh, material, model, params, dist, shadow, instanced=False):
        self.mesh, self.material, self.model, self.params = mesh, material, model, params
        self.dist, self.shadow, self.instanced = dist, shadow, instanced


class Scene:
    def __init__(self):
        self.root = Node("kök")
        self.stats = {"nodes": 0, "drawn": 0, "culled": 0, "instances": 0, "lights": 0}

    def add(self, node):
        return self.root.add(node)

    def collect(self, frustum, cam_pos, max_dist=1e9, t=0.0, shadow_pass=False, shadow_frustum=None):
        """Görünür çizim öğeleri, örnekli gruplar ve ışıklar."""
        opaque, transparent, inst = [], [], []
        lights = []
        n = drawn = culled = ninst = 0
        stack = [self.root]
        while stack:
            node = stack.pop()
            if not node.visible:
                continue
            n += 1
            stack.extend(node.children)
            for comp in node.components:
                if isinstance(comp, MeshRenderer):
                    if shadow_pass and not comp.shadow:
                        continue
                    c, r = comp.sphere()
                    dist = float(np.linalg.norm(c - cam_pos))
                    if dist - r > min(max_dist, comp.max_dist):
                        culled += 1
                        continue
                    fr = shadow_frustum if shadow_pass else frustum
                    if fr is not None and not fr.sphere(c, r):
                        culled += 1
                        continue
                    item = DrawItem(comp.pick(dist), comp.material, node.world, comp.params, dist, comp.shadow)
                    (transparent if comp.material.transparent else opaque).append(item)
                    drawn += 1
                elif isinstance(comp, InstancedRenderer):
                    if shadow_pass and not comp.shadow:
                        continue
                    for mesh, mats, pars in comp.visible(shadow_frustum if shadow_pass else frustum, cam_pos, max_dist):
                        inst.append((comp, mesh, mats, pars))
                        ninst += len(mats)
                elif isinstance(comp, PointLight) and comp.enabled and not shadow_pass:
                    p = node.world_pos
                    d = float(np.linalg.norm(p - cam_pos))
                    if d - comp.radius < max_dist:
                        lights.append((d, p.copy(), comp.value(t), comp.radius))
        opaque.sort(key=lambda it: (id(it.material), it.dist))           # malzemeye göre: az durum değişimi
        transparent.sort(key=lambda it: -it.dist)                        # saydamlar uzaktan yakına
        lights.sort(key=lambda L: L[0])
        lights = lights[:MAX_LIGHTS]
        if not shadow_pass:
            self.stats = {"nodes": n, "drawn": drawn, "culled": culled, "instances": ninst, "lights": len(lights)}
        return opaque, transparent, inst, lights
