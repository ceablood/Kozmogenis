# -*- coding: utf-8 -*-
"""
DURAĞAN TOPLU ÇİZİM (static batching)
Hareket etmeyen parçalar (yapılar, rampalar, tüneller) malzeme ve bölgeye (ızgara hücresi) göre tek mesh'te
birleştirilir: yüzlerce çizim çağrısı onlarcaya iner (sürücü yükü azalır). Hücre ayıklaması korunur: kamera
dışındaki bölgenin birleşik mesh'i çizilmez. Animasyonlu/değişen düğümler (pencere malzemesi gece değişir,
dönen çanak, roket, rover, astronotlar) toplu çizime alınmaz.
Kural: `tag == "static"` olan düğümler ya da `batch(root, predicate)` ile seçilenler.
"""
from collections import defaultdict

import numpy as np

from . import glmath as M
from . import mesh as MS
from .scene import MeshRenderer, Node

F32 = np.float32


def batch(scene, res, mesh_data_of, predicate, cell=48.0, tag=""):
    """predicate(node, comp) -> True ise birleştir. mesh_data_of(gpu_mesh) -> MeshData (yerel).
    tag: ağ önbelleği adını ayırır (aynı sahnede birden çok kez toplanırsa). Dönüş: (oluşturulan toplu düğüm
    sayısı, birleştirilen parça sayısı)."""
    groups = defaultdict(list)                       # (malzeme id, hücre) -> [(MeshData, dünya matrisi)]
    mats = {}
    removed = 0
    for node in list(scene.root.walk()):
        keep = []
        for comp in node.components:
            if isinstance(comp, MeshRenderer) and predicate(node, comp):
                data = mesh_data_of(comp.mesh)
                if data is None:
                    keep.append(comp)
                    continue
                w = node.world
                c = w[:3, 3]
                key = (id(comp.material), int(c[0] // cell), int(c[2] // cell), comp.shadow)
                groups[key].append((data, w))
                mats[key] = comp.material
                removed += 1
            else:
                keep.append(comp)
        node.components = keep
    made = 0
    for key, items in groups.items():
        parts = []
        for data, w in items:
            d = data.copy()
            if d.tan is None:
                d.compute_tangents()
            parts.append(d.transform(w))
        merged = MS.MeshData.merge(parts)
        name = f"batch{tag}_{key[0]}_{key[1]}_{key[2]}_{int(key[3])}"
        gm = res.mesh(name, lambda m=merged: m)
        n = scene.root.add(Node(name))
        n.attach(MeshRenderer(gm, mats[key], shadow=key[3]))
        made += 1
    return made, removed


class MeshDataCache:
    """Kaynak yöneticisi GpuMesh'leri tutar; toplu çizim için yerel MeshData'yı anahtardan yeniden üretir."""

    def __init__(self):
        self.by_mesh = {}

    def remember(self, gpu_mesh, builder):
        self.by_mesh[id(gpu_mesh)] = builder

    def __call__(self, gpu_mesh):
        b = self.by_mesh.get(id(gpu_mesh))
        return b() if b is not None else None
