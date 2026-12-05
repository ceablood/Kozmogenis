# -*- coding: utf-8 -*-
"""
KAYNAK YÖNETİCİSİ
GPU kaynakları (mesh, doku takımı, program) ada göre bir kez üretilir ve paylaşılır. Her kaynağın bir
"kullanan" sayacı vardır; sahne değişince `collect()` kullanılmayanları serbest bırakır (ekran kartı belleği
sızdırmaz). Toplam bellek tahmini profil ekranında gösterilir.
"""
from ..core import log
from . import mesh as MS
from . import texture as TX
from .program import ProgramCache


class Resource:
    __slots__ = ("obj", "refs", "bytes", "kind")

    def __init__(self, obj, kind, nbytes):
        self.obj, self.kind, self.bytes, self.refs = obj, kind, nbytes, 0


class Resources:
    def __init__(self, ctx, aniso=8.0):
        self.ctx = ctx
        self.aniso = aniso
        self.items = {}
        self.programs = ProgramCache(ctx)
        self.white = TX.solid(ctx, (1, 1, 1))
        self.flat_normal = TX.solid(ctx, (0.5, 0.5, 1.0))
        self.default_orm = TX.solid(ctx, (1.0, 0.6, 0.0))
        self.builders = {}                     # id(GpuMesh) -> üretici (toplu çizim ve LOD için yerel veri)

    # ------------------------------------------------------------ genel
    def _get(self, key, kind, make):
        r = self.items.get(key)
        if r is None:
            obj, nbytes = make()
            r = self.items[key] = Resource(obj, kind, nbytes)
        r.refs += 1
        return r.obj

    def mesh(self, key, builder):
        """builder() -> MeshData. Aynı anahtar ikinci kez üretilmez."""
        def make():
            data = builder()
            g = MS.GpuMesh(self.ctx, data, key)
            self.builders[id(g)] = builder
            return g, data.n_verts * 60 + len(data.idx) * 4
        return self._get(("mesh", key), "mesh", make)

    def mesh_data(self, gpu_mesh):
        """GPU mesh'inin yerel MeshData'sı (yeniden üretilir; toplu çizim/LOD kurulumunda bir kez kullanılır)."""
        b = self.builders.get(id(gpu_mesh))
        return b() if b is not None else None

    def texset(self, name, **kw):
        def make():
            from . import cache
            ts = cache.texset(name, TX.GENERATORS[name], **kw)
            g = TX.GpuTexSet(self.ctx, ts, self.aniso)
            n = ts.albedo.shape[0] * ts.albedo.shape[1]
            return g, int(n * (8 + 4 + 4) * 1.34)
        return self._get(("tex", name, tuple(sorted(kw.items()))), "texture", make)

    def program(self, name, vs, fs, gs=None, defines=None):
        return self.programs.get(name, vs, fs, gs, defines)

    def release(self, obj):
        for k, r in self.items.items():
            if r.obj is obj:
                r.refs = max(0, r.refs - 1)
                return

    def collect(self):
        """Kimsenin kullanmadığı kaynakları serbest bırakır."""
        dead = [k for k, r in self.items.items() if r.refs <= 0]
        for k in dead:
            try:
                self.items.pop(k).obj.release()
            except Exception as ex:
                log.warn("gpu.res", f"{k} bırakılamadı: {ex}")
        return len(dead)

    def stats(self):
        out = {"mesh": 0, "texture": 0, "bytes": 0, "programs": len(self.programs.cache)}
        for r in self.items.values():
            out[r.kind] += 1
            out["bytes"] += r.bytes
        return out

    def release_all(self):
        for r in self.items.values():
            try:
                r.obj.release()
            except Exception:
                pass
        self.items.clear()
        self.programs.release()
        for t in (self.white, self.flat_normal, self.default_orm):
            t.release()
