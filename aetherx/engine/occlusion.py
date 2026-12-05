# -*- coding: utf-8 -*-
"""
DONANIM ÖRTÜLME AYIKLAMASI (occlusion culling) — "binanın arkasındaki nesneyi çizme"
Görüş konisi ayıklaması (frustum) ekran dışını atar; ama koloni içinde kameranın önündeki bir modül, arkasındaki
onlarca nesneyi gizler. Yöntem (GPU Gems 2, bölüm 6 "Hardware Occlusion Queries Made Useful" düzeninin sade hâli):
  1. Opak geçişten sonra her nesnenin SINIR KUTUSU renk ve derinlik yazmadan çizilir, etrafına bir "örnek sayısı"
     sorgusu (GL_SAMPLES_PASSED) sarılır. Kutunun bir pikseli bile derinlik sınamasını geçerse nesne görünürdür.
  2. Sonuç BİR SONRAKİ karede okunur (GPU'yu bekletmemek için bir kare gecikme). Önceki karede örtülmüş nesne bu
     karede çizilmez; yine de kutusu sorgulanır, görünür olunca bir sonraki karede geri gelir.
  3. Güvenlik: kamera kutunun içindeyse ya da çok yakınsa (yarıçapın 1,5 katı) her zaman çizilir; yeni görülen
     nesne ilk karede çizilir; kamera bir karede 4 m'den fazla sıçrarsa (ışınlanma) tüm geçmiş silinir.
Bir kare gecikmenin bedeli: hızlı dönüşte bir nesne bir kare geç belirebilir (bilinen ödünleşim). Gölge geçişi
ayıklanmaz (ışıktan görünen nesne kameradan örtülü olsa da gölge düşürür).
Sınır: kutu sorgusu küçük nesnelerde (taş, alet) kazandırmaz — yalnız yarıçapı `min_radius`'tan büyükler sorgulanır.
"""
import numpy as np

from . import glmath as M

F32 = np.float32

VS = r"""
in vec3 in_pos;
uniform mat4 u_vp;
uniform mat4 u_model;
void main() { gl_Position = u_vp * u_model * vec4(in_pos, 1.0); }
"""
FS = r"""
out vec4 f_color;
void main() { f_color = vec4(1.0); }
"""

# birim küp (−0,5..0,5), 12 üçgen
_CUBE_V = np.array([(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)], F32)
_CUBE_I = np.array((0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4,
                    1, 5, 7, 1, 7, 3), np.uint32)


class _Entry:
    __slots__ = ("query", "visible", "frame", "pending")

    def __init__(self, query):
        self.query = query
        self.visible = True
        self.frame = -1
        self.pending = False


class OcclusionCuller:
    def __init__(self, ctx, res):
        self.ctx = ctx
        self.prog = res.program("occlusion_box", VS, FS)
        self.vbo = ctx.buffer(_CUBE_V.tobytes())
        self.ibo = ctx.buffer(_CUBE_I.tobytes())
        self.vao = ctx.vertex_array(self.prog.prog, [(self.vbo, "3f", "in_pos")], self.ibo)
        self.entries = {}
        self.enabled = True
        self.min_radius = 1.2
        self.frame = 0
        self._last_cam = None
        self.stats = {"tested": 0, "skipped": 0, "queries": 0}

    @staticmethod
    def key(item):
        return (id(item.mesh), hash(item.model.tobytes()))

    def begin(self, cam_pos):
        self.frame += 1
        cp = np.asarray(cam_pos, F32)
        if self._last_cam is not None and float(np.linalg.norm(cp - self._last_cam)) > 4.0:
            self.reset()
        self._last_cam = cp.copy()
        self.stats = {"tested": 0, "skipped": 0, "queries": 0}

    def _box_model(self, item):
        b = item.mesh.bounds
        lo, hi = b.lo, b.hi
        size = np.maximum(hi - lo, 0.05) * 1.02                 # %2 pay: kutu yüzeyi geometriyle çakışmasın
        c = (lo + hi) * 0.5
        return item.model @ M.translate(*c) @ M.scale(*size)

    def _radius(self, item):
        b = item.mesh.bounds
        s = float(np.max(np.linalg.norm(item.model[:3, :3], axis=0)))
        return float(np.linalg.norm(b.hi - b.lo)) * 0.5 * s

    def filter(self, items, cam_pos):
        """Önceki karede örtülü bulunanları çıkarır (sorgu sonuçlarını burada okur)."""
        if not self.enabled:
            return items
        out = []
        cp = np.asarray(cam_pos, F32)
        for it in items:
            r = self._radius(it)
            if r < self.min_radius:
                out.append(it)
                continue
            self.stats["tested"] += 1
            e = self.entries.get(self.key(it))
            if e is not None and e.pending:
                e.visible = e.query.samples > 0              # bir kare önceki sorgu (GPU çoktan bitirmiştir)
                e.pending = False
            near = float(np.linalg.norm(it.model[:3, 3] - cp)) < r * 1.5
            if e is None or e.visible or near:
                out.append(it)
            else:
                self.stats["skipped"] += 1
        return out

    def issue(self, items, vp, cam_pos, fbo):
        """Opak geçişten sonra: sınır kutularını renk/derinlik yazmadan, örnek sorgusuyla çizer.
        fbo: o an bağlı sahne hedefi (renk/derinlik maskesi moderngl'de çerçeve tamponuna aittir)."""
        if not self.enabled:
            return
        ctx = self.ctx
        fbo.color_mask = (False, False, False, False)
        fbo.depth_mask = False
        fbo.use()
        ctx.disable(ctx.CULL_FACE)                            # kutu içinden bakılsa da yüz bulunsun
        self.prog.set("u_vp", vp)
        seen = set()
        for it in items:
            if self._radius(it) < self.min_radius:
                continue
            k = self.key(it)
            if k in seen:
                continue
            seen.add(k)
            e = self.entries.get(k)
            if e is None:
                e = self.entries[k] = _Entry(ctx.query(samples=True))
            self.prog.set("u_model", self._box_model(it))
            with e.query:
                self.vao.render()
            e.pending = True
            e.frame = self.frame
            self.stats["queries"] += 1
        fbo.color_mask = (True, True, True, True)
        fbo.depth_mask = True
        fbo.use()                                             # maskeleri GL durumuna geri uygula
        ctx.enable(ctx.CULL_FACE)
        if len(self.entries) > 4096:                          # uzun süre görülmeyenleri at
            old = [k for k, e in self.entries.items() if self.frame - e.frame > 600]
            for k in old:
                self.entries.pop(k, None)

    def reset(self):
        for e in self.entries.values():
            e.visible = True
            e.pending = False

    def release(self):
        self.vao.release()
        self.vbo.release()
        self.ibo.release()
        self.entries.clear()
