# -*- coding: utf-8 -*-
"""
KADEMELİ GÖLGE HARİTALARI (CSM)
Kameranın görüş konisi uzaklığa göre 3 dilime bölünür (pratik bölme: doğrusal + logaritmik karışım). Her dilim
için güneş yönünden dik (ortografik) bir gölge kamerası, dilimin sınır küresini saracak biçimde kurulur;
kenar titremesini önlemek için izdüşüm metin hücresine (texel) yaslanır. Bütün kademeler tek bir derinlik
atlasında yan yana durur. Örnekleme lib.SHADOWS'taki döndürülmüş Poisson PCF ile yapılır.
Kalite: düşük 1×1024 (tek kademe değil, 3 kademe küçük çözünürlük), yüksek 3×2048, ultra 3×3072.
"""
import math

import numpy as np

from . import glmath as M
from .shaders import standard as STD

F32 = np.float32
SIZES = {"low": 1024, "medium": 1536, "high": 2048, "ultra": 3072}


class CascadedShadows:
    def __init__(self, ctx, res, quality="high", cascades=3, max_dist=160.0):
        import moderngl
        self.ctx = ctx
        self.n = cascades
        self.size = SIZES.get(quality, 2048)
        self.max_dist = max_dist
        self.tex = ctx.depth_texture((self.size * cascades, self.size))
        self.tex.compare_func = "<="
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fbo = ctx.framebuffer(depth_attachment=self.tex)
        self.prog = res.program("depth", STD.DEPTH_VS, STD.DEPTH_FS)
        self.prog_i = res.program("depth_i", STD.DEPTH_VS, STD.DEPTH_FS, defines={"INSTANCED": 1})
        self.mats = np.stack([M.identity()] * cascades)
        self.splits = np.zeros(cascades, F32)
        self.frusta = [None] * cascades
        self.enabled = True

    def set_size(self, size):
        """Gölge atlasının kademe çözünürlüğünü değiştirir (ayarlar ekranından, anında)."""
        import moderngl
        size = int(size)
        if size == self.size:
            return
        self.fbo.release()
        self.tex.release()
        self.size = size
        self.tex = self.ctx.depth_texture((self.size * self.n, self.size))
        self.tex.compare_func = "<="
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fbo = self.ctx.framebuffer(depth_attachment=self.tex)

    def compute(self, cam, sun_dir, lam=0.72):
        near, far = cam.near, min(cam.far, self.max_dist)
        splits = []
        for i in range(1, self.n + 1):
            p = i / self.n
            log_ = near * (far / near) ** p
            lin = near + (far - near) * p
            splits.append(lam * log_ + (1 - lam) * lin)
        self.splits = np.array(splits, F32)
        inv_view = M.inverse(cam.view)
        sun = M.normalize(np.asarray(sun_dir, F32))
        prev = near
        for c, d in enumerate(splits):
            corners = M.frustum_slice_corners(inv_view, cam.fov, cam.aspect, prev, d)
            center = corners.mean(0)
            radius = float(np.max(np.linalg.norm(corners - center, axis=1)))
            radius = math.ceil(radius * 16) / 16
            eye = center + sun * (radius + 120.0)
            view = M.look_at(eye, center, (0, 1, 0))
            proj = M.ortho(-radius, radius, -radius, radius, 0.5, radius * 2 + 240.0)
            vp = proj @ view
            # metin hücresine yaslama: kamera kayarken gölge kenarları titremez
            texel = 2 * radius / self.size
            o = vp @ np.array((0, 0, 0, 1), F32)
            sx = (o[0] / o[3]) / texel
            sy = (o[1] / o[3]) / texel
            fix = M.translate((round(sx) - sx) * texel, (round(sy) - sy) * texel, 0)
            vp = fix @ vp
            self.mats[c] = vp
            self.frusta[c] = M.Frustum(vp)
            prev = d

    def render(self, scene_items_fn):
        """scene_items_fn(cascade_index, frustum) -> (öğeler, örnekli gruplar)."""
        ctx = self.ctx
        self.fbo.use()
        self.fbo.clear(depth=1.0)
        ctx.enable(ctx.DEPTH_TEST)
        ctx.enable(ctx.CULL_FACE)
        ctx.front_face = "ccw"
        ctx.cull_face = "front"                   # arka yüzlerden gölge: ince yüzeylerde sivilce azalır
        for c in range(self.n):
            ctx.viewport = (c * self.size, 0, self.size, self.size)
            items, inst = scene_items_fn(c, self.frusta[c])
            vp = self.mats[c]
            self.prog.set("u_light_vp", vp)
            for it in items:
                self.prog.set("u_model", it.model)
                it.mesh.draw(self.prog)
            self.prog_i.set("u_light_vp", vp)
            for comp, mesh, mats, _p in inst:
                mesh.set_instances(mats)
                mesh.draw(self.prog_i, instanced=True)
        ctx.cull_face = "back"

    def bind(self, prog, unit=7):
        self.tex.use(unit)
        prog.set("u_shadow", unit)
        prog.set("u_shadow_mats", self.mats)
        prog.set("u_cascade_splits", tuple(float(x) for x in self.splits))
        prog.set("u_shadow_texel", 1.0 / (self.size * self.n))
        prog.set("u_shadow_on", 1.0 if self.enabled else 0.0)

    def release(self):
        self.fbo.release()
        self.tex.release()
