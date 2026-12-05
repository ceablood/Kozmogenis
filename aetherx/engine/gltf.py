# -*- coding: utf-8 -*-
"""
glTF 2.0 DIŞA AKTARIM (.glb) — sahnenin geometrisini ve PBR malzeme çarpanlarını başka araçlara taşımak için
Biçim: Khronos glTF 2.0 ikili kapsayıcı (GLB): 12 baytlık başlık + JSON yığını + BIN yığını (4 bayt hizalı).
İçerik:
  * Her MeshRenderer bileşeni bir düğüm + mesh (aynı GpuMesh tekrar kullanılırsa mesh paylaşılır).
  * Örnekli gruplar (kayalar…) her örnek için ayrı düğüm (aynı mesh'e başvurur).
  * Köşe öznitelikleri: POSITION, NORMAL, TEXCOORD_0, TANGENT (vec4), COLOR_0; indeksler UNSIGNED_INT.
  * Veriler ekran kartındaki tampondan geri okunur (CPU kopyası tutulmuyor) — biçim mesh.VERTEX_FMT ile aynı.
  * Malzeme: pbrMetallicRoughness (baseColorFactor = ton, metallicFactor, roughnessFactor), emissiveFactor,
    doubleSided, alfa (BLEND). Prosedürel dokular dışa aktarılmaz (yalnız çarpanlar) — dürüst sınır.
  * Dünya matrisi düğüme "matrix" olarak yazılır (sütun öncelikli); arazi dışa aktarılmaz (ısı haritası ayrı).
Doğrulama: testte dosya yeniden ayrıştırılır; erişimci sayıları, min/max ve bayt uzunlukları denetlenir.
"""
import json
import struct

import numpy as np

from .scene import InstancedRenderer, MeshRenderer

F32 = np.float32
GLB_MAGIC = 0x46546C67      # "glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
FLOAT, UINT = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
STRIDE = 15                  # 3 konum + 3 normal + 2 uv + 3 renk + 4 teğet


def _pad4(b, fill=b"\x00"):
    return b + fill * ((4 - len(b) % 4) % 4)


class GltfWriter:
    def __init__(self):
        self.bin = bytearray()
        self.doc = {"asset": {"version": "2.0", "generator": "Kozmogenis GPU motoru"}, "scene": 0,
                    "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
                    "bufferViews": [], "buffers": []}
        self._mesh_ids = {}
        self._mat_ids = {}

    # ------------------------------------------------------------ düşük düzey
    def _view(self, data, target=None):
        off = len(self.bin)
        self.bin += _pad4(bytes(data))
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.doc["bufferViews"].append(bv)
        return len(self.doc["bufferViews"]) - 1

    def _accessor(self, arr, comp_type, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        view = self._view(arr.tobytes(), target)
        acc = {"bufferView": view, "componentType": comp_type, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            acc["min"] = [float(x) for x in arr.min(0)]
            acc["max"] = [float(x) for x in arr.max(0)]
        self.doc["accessors"].append(acc)
        return len(self.doc["accessors"]) - 1

    # ------------------------------------------------------------ malzeme ve mesh
    def material(self, m):
        key = id(m)
        if key in self._mat_ids:
            return self._mat_ids[key]
        tint = np.asarray(getattr(m, "tint", (1, 1, 1)), F32)
        alpha = float(getattr(m, "alpha", 1.0))
        e = np.asarray(getattr(m, "emissive", (0, 0, 0)), F32)
        k = float(max(1.0, e.max())) if e.size else 1.0
        mat = {"name": str(getattr(m, "name", "malzeme")),
               "pbrMetallicRoughness": {"baseColorFactor": [float(tint[0]), float(tint[1]), float(tint[2]), alpha],
                                        "metallicFactor": float(np.clip(getattr(m, "metal", 0.0), 0, 1)),
                                        "roughnessFactor": float(np.clip(getattr(m, "rough", 0.6), 0, 1))},
               "doubleSided": bool(getattr(m, "double_sided", False))}
        if e.size and e.max() > 0:
            mat["emissiveFactor"] = [float(x / k) for x in e[:3]]
            if k > 1.0:                                     # HDR ışıma: KHR_materials_emissive_strength
                mat["extensions"] = {"KHR_materials_emissive_strength": {"emissiveStrength": k}}
                self.doc.setdefault("extensionsUsed", [])
                if "KHR_materials_emissive_strength" not in self.doc["extensionsUsed"]:
                    self.doc["extensionsUsed"].append("KHR_materials_emissive_strength")
        if getattr(m, "transparent", False) or alpha < 0.999:
            mat["alphaMode"] = "BLEND"
        self.doc["materials"].append(mat)
        self._mat_ids[key] = len(self.doc["materials"]) - 1
        return self._mat_ids[key]

    def mesh(self, gm, material):
        key = (id(gm), id(material))
        if key in self._mesh_ids:
            return self._mesh_ids[key]
        v = np.frombuffer(gm.vbo.read(), F32)
        nv = gm.n_verts
        v = v[:nv * STRIDE].reshape(nv, STRIDE)
        idx = np.frombuffer(gm.ibo.read(), np.uint32)[:gm.n_idx]
        nrm = v[:, 3:6]
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = np.where(ln > 1e-6, nrm / np.maximum(ln, 1e-6), np.array((0.0, 1.0, 0.0), F32)).astype(F32)
        tan = v[:, 11:15].copy()
        tl = np.linalg.norm(tan[:, :3], axis=1, keepdims=True)
        tan[:, :3] = np.where(tl > 1e-6, tan[:, :3] / np.maximum(tl, 1e-6), np.array((1.0, 0.0, 0.0), F32))
        tan[:, 3] = np.where(tan[:, 3] < 0, -1.0, 1.0)
        attrs = {"POSITION": self._accessor(v[:, 0:3].astype(F32), FLOAT, "VEC3", ARRAY_BUFFER, minmax=True),
                 "NORMAL": self._accessor(nrm, FLOAT, "VEC3", ARRAY_BUFFER),
                 "TEXCOORD_0": self._accessor(v[:, 6:8].astype(F32), FLOAT, "VEC2", ARRAY_BUFFER),
                 "COLOR_0": self._accessor(np.clip(v[:, 8:11], 0, 1).astype(F32), FLOAT, "VEC3", ARRAY_BUFFER),
                 "TANGENT": self._accessor(tan.astype(F32), FLOAT, "VEC4", ARRAY_BUFFER)}
        ind = self._accessor(idx.astype(np.uint32).reshape(-1, 1), UINT, "SCALAR", ELEMENT_ARRAY_BUFFER)
        self.doc["meshes"].append({"name": gm.name or f"mesh{len(self.doc['meshes'])}",
                                   "primitives": [{"attributes": attrs, "indices": ind,
                                                   "material": self.material(material)}]})
        self._mesh_ids[key] = len(self.doc["meshes"]) - 1
        return self._mesh_ids[key]

    def node(self, name, matrix, mesh_id):
        m = np.asarray(matrix, F32)
        self.doc["nodes"].append({"name": str(name), "mesh": mesh_id,
                                  "matrix": [float(x) for x in m.T.reshape(-1)]})   # glTF: sütun öncelikli
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]) - 1)

    # ------------------------------------------------------------ çıktı
    def to_bytes(self):
        self.doc["buffers"] = [{"byteLength": len(self.bin)}]
        js = _pad4(json.dumps(self.doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
        bn = _pad4(bytes(self.bin))
        total = 12 + 8 + len(js) + 8 + len(bn)
        out = struct.pack("<III", GLB_MAGIC, 2, total)
        out += struct.pack("<II", len(js), CHUNK_JSON) + js
        out += struct.pack("<II", len(bn), CHUNK_BIN) + bn
        return out


def export_scene(scene, path, max_instances=4000, center=None, radius=None):
    """Sahneyi .glb olarak yazar. center/radius verilirse yalnız o küre içindeki nesneler. Döndürür: özet sözlük."""
    w = GltfWriter()
    c = None if center is None else np.asarray(center, F32)
    n_nodes = n_inst = 0
    stack = [scene.root]
    while stack:
        node = stack.pop()
        if not node.visible:
            continue
        stack.extend(node.children)
        for comp in node.components:
            if isinstance(comp, MeshRenderer):
                if c is not None and radius is not None:
                    sc, sr = comp.sphere()
                    if float(np.linalg.norm(sc - c)) - sr > radius:
                        continue
                mid = w.mesh(comp.mesh, comp.material)
                w.node(node.name or "düğüm", node.world, mid)
                n_nodes += 1
            elif isinstance(comp, InstancedRenderer):
                mid = None
                for _cc, _r, mats, _p in comp.cells:
                    for m in mats:
                        if n_inst >= max_instances:
                            break
                        if c is not None and radius is not None and float(np.linalg.norm(m[:3, 3] - c)) > radius:
                            continue
                        if mid is None:
                            mid = w.mesh(comp.mesh, comp.material)
                        w.node(f"{node.name or 'örnek'}_{n_inst}", m, mid)
                        n_inst += 1
    data = w.to_bytes()
    with open(path, "wb") as f:
        f.write(data)
    return {"path": path, "bytes": len(data), "nodes": n_nodes, "instances": n_inst, "meshes": len(w.doc["meshes"]),
            "materials": len(w.doc["materials"])}


def read_glb(path):
    """Basit GLB okuyucu (doğrulama için): (json sözlüğü, bin baytları)."""
    with open(path, "rb") as f:
        data = f.read()
    magic, ver, total = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC or ver != 2 or total != len(data):
        raise ValueError("geçersiz GLB başlığı")
    jl, jt = struct.unpack_from("<II", data, 12)
    if jt != CHUNK_JSON:
        raise ValueError("JSON yığını yok")
    doc = json.loads(data[20:20 + jl].decode("utf-8"))
    off = 20 + jl
    bl, bt = struct.unpack_from("<II", data, off)
    if bt != CHUNK_BIN:
        raise ValueError("BIN yığını yok")
    return doc, data[off + 8:off + 8 + bl]
