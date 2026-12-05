# -*- coding: utf-8 -*-
"""
ÇİZİCİ — bir karenin geçişleri
  1) Ortam: güneş, gökyüzü renkleri, uyduların konumu (sky.Environment)
  2) Kademeli gölge haritaları: gölge atan opak nesneler + örnekli gruplar + arazi (shadows.py)
  3) HDR hedefe (RGBA16F + derinlik dokusu):
       arazi (terrain.py) -> opak nesneler (malzemeye göre sıralı) -> örnekli gruplar -> gökyüzü (derinlik ≤ 1)
       -> saydamlar (uzaktan yakına, karışımlı) -> parçacıklar (toplamsal/alfa)
  4) Son işlem: SSAO, bloom, ACES, renk derecelendirme, vinyet, gren, FXAA (post.py)
  5) Hedef çerçeve tamponuna (pencere ya da ekran görüntüsü için FBO)
Dış çizerler (arazi, parçacık, iz) `draw_opaque(renderer)`, `draw_shadow(renderer, prog, vp)`,
`draw_transparent(renderer)` yöntemlerinden istediklerini sağlar.
İstatistik: çizim çağrısı, üçgen, ayıklanan nesne, geçiş süreleri (profiler.py ile).
"""
import math
import time

import numpy as np

from . import glmath as M
from .envprobe import EnvProbe
from .post import PostFX
from .shadows import CascadedShadows
from .sky import Environment, Sky
from .shaders import standard as STD

F32 = np.float32
VIEW_DIST = {"low": 160.0, "medium": 220.0, "high": 300.0, "ultra": 420.0}
RENDER_SCALE = {"low": 0.67, "medium": 0.8, "high": 1.0, "ultra": 1.0}


class FullscreenQuad:
    """Tam ekran üçgen çifti; program başına VAO."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.vbo = ctx.buffer(np.array((-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1), F32).tobytes())
        self.vaos = {}

    def render(self, prog):
        v = self.vaos.get(id(prog))
        if v is None:
            v = self.vaos[id(prog)] = self.ctx.vertex_array(prog, [(self.vbo, "2f", "in_pos")])
        v.render()

    def release(self):
        for v in self.vaos.values():
            v.release()
        self.vbo.release()


class _NullSection:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


_NULL = _NullSection()


def _null_section(_name):
    return _NULL


class Renderer:
    def __init__(self, ctx, res, quality="high"):
        self.ctx = ctx
        self.res = res
        self.quality = quality
        self.quad = FullscreenQuad(ctx)
        self.env = Environment()
        self.sky = Sky(ctx, res, self.quad)
        from .clouds import CloudLayer
        self.clouds = CloudLayer(ctx, res, self.quad)
        self.clouds.enabled = quality != "low"
        from .volumetric import VolumetricLight
        self.volume = VolumetricLight(ctx, res, self.quad)
        self.volume.enabled = quality in ("high", "ultra")
        from .occlusion import OcclusionCuller
        self.occlusion = OcclusionCuller(ctx, res) if quality != "low" else None
        self.volume.steps = 32 if quality == "ultra" else 24
        self.shadows = CascadedShadows(ctx, res, quality)
        self.post = PostFX(ctx, res, self.quad, quality)
        from .shlight import SHLight
        self.sh = SHLight()                          # sondadan küresel harmonik yaygın ışık (shlight.py)
        self._indoor = False
        self.probe = EnvProbe(ctx, self, 64 if quality in ("high", "ultra") else 32)
        self.p_std = res.program("standard", STD.VS, STD.FS)
        self.p_inst = res.program("standard_i", STD.VS, STD.FS, defines={"INSTANCED": 1})
        self.size = None
        self.hdr = self.depth = self.fbo = None
        self.view_dist = VIEW_DIST.get(quality, 300.0)
        self.render_scale = RENDER_SCALE.get(quality, 1.0)
        self.extras = []                     # arazi, parçacıklar…
        self.spots = []                      # spot ışıklar (görünüm her kare doldurabilir)
        self.wireframe = False               # konsol: tel kafes (yalnız sahne geçişi)
        self.prof = None                     # Profiler: açıkken geçişler CPU/GPU zamanlanır
        self.lights = []
        self.stats = {}
        self._frame = {}
        self.cam = None
        self.exposure_ev = 0.0                # fotoğraf kipi EV kaydırması
        self._vp_clean = None
        from .thermal import ThermalView
        self.thermal = ThermalView(self.env.clock)   # termal kamera görünümü (konsol: view thermal)
        self._was_indoor = False
        self._last_post = None

    # ------------------------------------------------------------ hedefler
    def resize(self, w, h):
        w, h = max(8, int(w * self.render_scale)), max(8, int(h * self.render_scale))
        if self.size == (w, h):
            return
        import moderngl
        for o in (self.fbo, self.hdr, self.depth):
            if o is not None:
                o.release()
        self.size = (w, h)
        self.hdr = self.ctx.texture((w, h), 4, dtype="f2")
        self.hdr.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.hdr.repeat_x = self.hdr.repeat_y = False
        self.depth = self.ctx.depth_texture((w, h))
        self.depth.repeat_x = self.depth.repeat_y = False
        # moderngl derinlik dokularını karşılaştırma kipiyle ("<=") oluşturur; SSAO, ışık hüzmesi ve alan derinliği
        # gölgelendiricileri derinliği sayı olarak okur (sampler2D) — karşılaştırma açıkken okunan değer tanımsızdır.
        self.depth.compare_func = ""
        self.fbo = self.ctx.framebuffer(color_attachments=[self.hdr], depth_attachment=self.depth)

    # ------------------------------------------------------------ kare uniform'ları
    def set_frame(self, prog):
        f = self._frame
        for k, v in f.items():
            prog.set(k, v)

    def _prep_frame(self, cam, env):
        view, proj, vp, ivp = cam.matrices()
        self._vp_clean = vp                       # kaydırmasız VP: ayıklama, TAA/hareket bulanıklığı yeniden izdüşümü
        if self.post.taa.enabled:
            proj = self.post.taa.jitter_proj(proj, self.size)
            vp = proj @ view
            ivp = M.inverse(vp)
        self._frame = {
            "u_view": view, "u_proj": proj, "u_view_proj": vp, "u_inv_view_proj": ivp,
            "u_cam_pos": tuple(cam.pos), "u_sun_dir": tuple(env.sun_dir), "u_sun_color": tuple(env.sun_color),
            "u_sky_up": tuple(env.sky_up), "u_sky_down": tuple(env.sky_down), "u_time": float(env.time),
            "u_day": float(env.day), "u_dust": float(env.dust),
            "u_deposit": float(getattr(env, "deposit", 0.0)), "u_near_far": (cam.near, cam.far),
            "u_resolution": (float(self.size[0]), float(self.size[1])), "u_thermal": 0.0,
            "u_atmo": tuple(float(x) for x in getattr(env, "atmo", (1.0, 1.0, 1.0, 1.0))),
        }
        if self.thermal.active:
            tau = 0.45 + max(0.0, env.dust - 0.1) * 5.5          # hava modülünün toz→τ eşlemesiyle uyumlu
            self._frame.update(self.thermal.uniforms(env, tau))
        return view, proj, vp

    def _lights(self, prog, lights):
        n = min(16, len(lights))
        prog.set("u_nlights", n)
        if n:
            pos = np.zeros((16, 3), F32)
            col = np.zeros((16, 3), F32)
            rad = np.ones(16, F32)
            for i, (_d, p, c, r) in enumerate(lights[:16]):
                pos[i], col[i], rad[i] = p, c, r
            prog.set("u_lpos", pos)
            prog.set("u_lcol", col)
            if prog.has("u_lrad"):
                prog.prog["u_lrad"].write(rad.tobytes())
        # spot ışıklar (kask feneri, rover farları): renderer.spots = [(konum, yön, renk, iç°, dış°, menzil)]
        if prog.has("u_nspots"):
            sp = self.spots[:4]
            prog.set("u_nspots", len(sp))
            if sp:
                P = np.zeros((4, 3), F32)
                D = np.zeros((4, 3), F32)
                Cc = np.zeros((4, 3), F32)
                K = np.zeros((4, 3), F32)
                for i, (pos, d, c, inner, outer, rng) in enumerate(sp):
                    P[i], D[i], Cc[i] = pos, d, c
                    K[i] = (math.cos(math.radians(inner)), math.cos(math.radians(outer)), rng)
                for name, arr in (("u_spos", P), ("u_sdir", D), ("u_scol", Cc), ("u_scone", K)):
                    if prog.has(name):
                        prog.prog[name].write(arr.tobytes())

    def prepare_program(self, prog, lights=()):
        self.set_frame(prog)
        self.shadows.bind(prog)
        self.probe.bind(prog)
        if self._indoor:                                    # iç mekânda dış gökyüzü SH'si uygulanmaz
            prog.set("u_sh_on", 0.0)
        else:
            self.sh.bind(prog, self.env.sky_up)
        self._lights(prog, lights)

    # ------------------------------------------------------------ ana çizim
    def render(self, scene, cam, target_fb, target_size, flip=False, indoor=None):
        """indoor: iç mekân çizimi — {"ambient_up", "ambient_down", "exposure"}; güneş/gölge/arazi/gökyüzü
        kapatılır, yalnızca sahnenin nokta ışıkları ve verilen ortam ışığı aydınlatır."""
        ctx = self.ctx
        t0 = time.perf_counter()
        self.cam = cam
        self.resize(*target_size)
        cam.aspect = self.size[0] / self.size[1]
        self._indoor = indoor is not None
        env = self.env
        view, proj, vp = self._prep_frame(cam, env)
        vp_clean = self._vp_clean
        if indoor is not None:
            self._frame.update(u_sun_color=(0.0, 0.0, 0.0), u_sky_up=tuple(indoor.get("ambient_up", (0.06, 0.06, 0.07))),
                               u_sky_down=tuple(indoor.get("ambient_down", (0.03, 0.028, 0.025))), u_dust=0.0, u_deposit=0.0)
        else:
            self.probe.update(env)
        frustum = M.Frustum(vp_clean)
        sec = self.prof.section if self.prof is not None else _null_section
        # 1) gölgeler
        with sec("gölge"):
            self._shadow_pass(scene, cam, env, indoor)
        t1 = time.perf_counter()
        # 2) sahne
        with sec("sahne"):
            dc, tris = self._scene_pass(scene, cam, env, frustum, indoor)
        t2 = time.perf_counter()
        # 3) son işlem
        with sec("son işlem"):
            self._post_pass(cam, env, vp_clean, proj, target_fb, target_size, flip, indoor)
        t3 = time.perf_counter()
        st = dict(scene.stats)
        st.update(draw_calls=dc, triangles=tris, ms_shadow=(t1 - t0) * 1000, ms_scene=(t2 - t1) * 1000,
                  ms_post=(t3 - t2) * 1000, res=self.size)
        self.stats = st
        return st

    def _shadow_pass(self, scene, cam, env, indoor):
        ctx = self.ctx
        if indoor is None and self.shadows.enabled and env.day > 0.02:
            self.shadows.compute(cam, env.sun_dir)

            def items(c, fr):
                op, _tr, inst, _l = scene.collect(None, cam.pos, self.shadows.splits[c] + 60, env.time, True, fr)
                return op, inst
            self.shadows.render(items)
            for ex in self.extras:
                if hasattr(ex, "draw_shadow"):
                    for c in range(self.shadows.n):
                        ctx.viewport = (c * self.shadows.size, 0, self.shadows.size, self.shadows.size)
                        ex.draw_shadow(self, self.shadows.mats[c], self.shadows.frusta[c])

    def _scene_pass(self, scene, cam, env, frustum, indoor):
        ctx = self.ctx
        thermal = self.thermal.active
        opaque, transparent, inst, lights = scene.collect(frustum, cam.pos, self.view_dist, env.time)
        for ex in (self.extras if indoor is None else ()):            # alev gibi geçici ışıklar en öne
            fl = getattr(ex, "frame_light", None)
            L = fl() if fl else None
            if L is not None:
                lights = [L] + lights[:15]
        self.lights = lights
        self.fbo.use()
        ctx.viewport = (0, 0, *self.size)
        self.fbo.clear(0.0, 0.0, 0.0, 1.0, depth=1.0)
        ctx.wireframe = self.wireframe
        ctx.enable(ctx.DEPTH_TEST)
        ctx.enable(ctx.CULL_FACE)
        ctx.cull_face = "back"
        ctx.disable(ctx.BLEND)
        extras = self.extras if indoor is None else ()
        for ex in extras:
            if hasattr(ex, "draw_opaque"):
                ex.draw_opaque(self)
        dc = 0
        tris = 0
        p = self.p_std
        self.prepare_program(p, lights)
        cur = None
        occ = self.occlusion
        candidates = opaque
        if occ is not None and indoor is None:
            occ.begin(cam.pos)
            opaque = occ.filter(opaque, cam.pos)
        for it in opaque:
            if it.material is not cur:
                cur = it.material
                cur.apply(p, self.res)
                if thermal:
                    p.set("u_theat", getattr(cur, "heat", (0.3, 0.0)))
                if cur.double_sided:
                    ctx.disable(ctx.CULL_FACE)
                else:
                    ctx.enable(ctx.CULL_FACE)
            p.set("u_model", it.model)
            p.set("u_ipar", tuple(it.params))
            it.mesh.draw(p)
            dc += 1
            tris += it.mesh.n_idx // 3
        ctx.enable(ctx.CULL_FACE)
        pi = self.p_inst
        if inst:
            self.prepare_program(pi, lights)
            for comp, mesh, mats, pars in inst:
                comp.material.apply(pi, self.res)
                if thermal:
                    pi.set("u_theat", getattr(comp.material, "heat", (0.3, 0.0)))
                mesh.set_instances(mats, pars)
                mesh.draw(pi, instanced=True)
                dc += 1
                tris += mesh.n_idx // 3 * len(mats)
        if occ is not None and indoor is None:              # bir sonraki kare için sınır kutusu sorguları
            occ.issue(candidates, self._frame["u_view_proj"], cam.pos, self.fbo)
        if indoor is None:
            self.sky.draw(self, env)
            if not thermal and getattr(env, "atmo", (1, 1, 1, 1.0))[3] > 0.0:   # havasız gökte bulut yok
                self.clouds.draw(self, env)
        # saydamlar
        if transparent:
            ctx.enable(ctx.BLEND)
            ctx.blend_func = ctx.SRC_ALPHA, ctx.ONE_MINUS_SRC_ALPHA
            self.prepare_program(p, lights)
            for it in transparent:
                it.material.apply(p, self.res)
                p.set("u_model", it.model)
                p.set("u_ipar", tuple(it.params))
                it.mesh.draw(p)
                dc += 1
            ctx.disable(ctx.BLEND)
        for ex in (extras if not thermal else ()):          # termal: toz/parçacık/alev katmanları çizilmez
            if hasattr(ex, "draw_transparent"):
                ex.draw_transparent(self)
        ctx.wireframe = False
        return dc, tris

    def _post_pass(self, cam, env, vp, proj, target_fb, target_size, flip, indoor):
        self.post.exposure = (env.exposure if indoor is None else indoor.get("exposure", 1.2)) * (2.0 ** self.exposure_ev)
        self.post.near_far = (cam.near, cam.far)
        sun_uv = None
        if indoor is None and env.sun_dir[1] > -0.05:
            pc = vp @ np.array((*(cam.pos + env.sun_dir * 1000.0), 1.0), F32)
            if pc[3] > 0:
                sun_uv = (float(pc[0] / pc[3] * 0.5 + 0.5), float(pc[1] / pc[3] * 0.5 + 0.5))
        self.post.sun_uv = sun_uv
        self.post.rays_k = 0.0 if indoor is not None else env.day * (0.6 + 1.4 * env.dust) * (1.0 + 1.5 * max(0.0, 0.35 - float(env.sun_dir[1])))
        self.post.shadow_tex = self.shadows.tex
        th = self.thermal.active
        self.post.raw = th
        self.post.vol_tex = self.volume.render(self, env) if (indoor is None and not th) else None
        self.post.mblur.note_camera(cam.pos)
        if indoor is not None and not self._was_indoor:            # iç/dış geçişinde göz uyumu ve bulanıklık sıfırlanır
            self.post.autoexp.reset = self.post.mblur.reset = True
        elif indoor is None and self._was_indoor:
            self.post.autoexp.reset = self.post.mblur.reset = True
        self._was_indoor = indoor is not None
        now = time.perf_counter()
        dt = 1.0 / 60.0 if self._last_post is None else min(0.25, now - self._last_post)
        self._last_post = now
        self.post.run(self.hdr, self.depth, proj, target_fb, target_size, env.time, flip, vp=vp, dt=dt)

    def release(self):
        for o in (self.fbo, self.hdr, self.depth):
            if o is not None:
                o.release()
        self.shadows.release()
        self.volume.release()
        self.probe.release()
        self.post.release()
        self.quad.release()
