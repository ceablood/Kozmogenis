# -*- coding: utf-8 -*-
"""
GÖKYÜZÜ YANSIMA KÜPÜ (ortam sondası)
Gökyüzü gölgelendiricisi altı yöne (küp yüzleri) 64×64 çizilir ve mipmap'lenir. PBR gölgelendiricisi yansıma
yönünde bu küpü pürüzlülüğe göre bulanık seviyeden örnekler: cam, metal ve altın vizör gökyüzünü ve güneşi
gerçekçi biçimde yansıtır; pürüzlü yüzeyler yalnız yumuşak renk alır.
Güncelleme: güneş 1,5°'den fazla döndüğünde ya da toz yoğunluğu değiştiğinde (saniyede en çok bir kez).
"""
import math

import numpy as np

from . import glmath as M

F32 = np.float32
# küp yüzü: (ileri, yukarı) — OpenGL küp harita kuralı (+X, -X, +Y, -Y, +Z, -Z)
FACES = [((1, 0, 0), (0, -1, 0)), ((-1, 0, 0), (0, -1, 0)), ((0, 1, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, -1)),
         ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, -1, 0))]


class EnvProbe:
    def __init__(self, ctx, renderer, size=64):
        import moderngl
        self.ctx = ctx
        self.r = renderer
        self.size = size
        self.cube = ctx.texture_cube((size, size), 3, dtype="f2")
        self.cube.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.mips = int(math.log2(size))
        self.face_tex = ctx.texture((size, size), 3, dtype="f2")
        self.face_fb = ctx.framebuffer(color_attachments=[self.face_tex])
        self.key = None
        self.t_last = -99.0
        self.updates = 0

    def needs_update(self, env):
        k = (tuple(np.round(env.sun_dir, 3)), round(env.dust, 2), round(env.day, 2), getattr(env, "planet", "mars"))
        if self.key is None:
            return True
        if env.time - self.t_last < 1.0:
            return False
        old_sun = np.array(self.key[0], F32)
        return float(np.dot(old_sun, env.sun_dir)) < math.cos(math.radians(1.5)) or k[1:] != self.key[1:]

    def update(self, env):
        if not self.needs_update(env):
            return False
        sky = self.r.sky
        prog = sky.prog
        saved = dict(self.r._frame)
        ctx = self.ctx
        faces, vps = [], []
        for i, (fwd, up) in enumerate(FACES):
            view = M.look_at((0, 0, 0), fwd, up)
            proj = M.perspective(90.0, 1.0, 0.1, 10.0)
            vp = proj @ view
            self.r._frame.update(u_view=view, u_proj=proj, u_view_proj=vp, u_inv_view_proj=M.inverse(vp),
                                 u_cam_pos=(0.0, 0.0, 0.0))
            self.face_fb.use()
            ctx.viewport = (0, 0, self.size, self.size)
            ctx.disable(ctx.DEPTH_TEST)
            self.r.set_frame(prog)
            sky.set_sky_uniforms(env, points=False)          # yansımada yıldız noktası yok (gürültü olur)
            prog.set("u_sun_size", math.radians(0.35))
            self.r.quad.render(prog.prog)
            data = self.face_tex.read()
            self.cube.write(i, data)
            faces.append(np.frombuffer(data, np.float16).reshape(-1, 3).astype(np.float64))
            vps.append(vp)
        self.cube.build_mipmaps()
        self.r._frame = saved
        sh = getattr(self.r, "sh", None)
        if sh is not None and sh.enabled:                   # yaygın ışık için küresel harmonikler (shlight.py)
            sh.update(faces, vps, self.size, env)
        self.key = (tuple(np.round(env.sun_dir, 3)), round(env.dust, 2), round(env.day, 2), getattr(env, "planet", "mars"))
        self.t_last = env.time
        self.updates += 1
        return True

    def bind(self, prog, unit=9):
        self.cube.use(unit)
        prog.set("u_env", unit)
        prog.set("u_env_on", 1.0)
        prog.set("u_env_mips", float(self.mips))

    def release(self):
        self.face_fb.release()
        self.face_tex.release()
        self.cube.release()
