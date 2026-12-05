# -*- coding: utf-8 -*-
"""
SON İŞLEM: HDR sahne -> SSAO -> bloom -> birleştirme/ton eşleme -> FXAA -> hedef.
Ara hedefler çözünürlük değişince yeniden kurulur. Kalite kademesi: SSAO ve bloom düşükte kapalı/sığ.
"""
import numpy as np

from . import glmath as M
from .shaders import post as P

F32 = np.float32


class PostFX:
    def __init__(self, ctx, res, quad, quality="high"):
        self.ctx, self.res, self.quad = ctx, res, quad
        self.q = quality
        g = res.program
        self.p_ssao = g("ssao", P.QUAD_VS, P.SSAO_FS)
        self.p_aob = g("ao_blur", P.QUAD_VS, P.AO_BLUR_FS)
        self.p_bright = g("bright", P.QUAD_VS, P.BRIGHT_FS)
        self.p_down = g("down", P.QUAD_VS, P.DOWN_FS)
        self.p_up = g("up", P.QUAD_VS, P.UP_FS)
        self.p_comp = g("composite", P.QUAD_VS, P.COMPOSITE_FS)
        self.p_fxaa = g("fxaa", P.QUAD_VS, P.FXAA_FS)
        self.p_debug = g("debugview", P.QUAD_VS, P.DEBUG_FS)
        self.debug_view = None             # konsol: None | "depth" | "ao" | "bloom" | "shadow" | "lum" | "rays"
        self.shadow_tex = None
        self.p_blit = g("blit", P.QUAD_VS, P.BLIT_FS)
        self.p_rays = g("godrays", P.QUAD_VS, P.GODRAY_FS)
        self.p_dof = g("dof", P.QUAD_VS, P.DOF_FS)
        self.dof_focus = 12.0
        self.dof_aperture = 0.0
        self.near_far = (0.1, 1000.0)
        self.sun_uv = None
        self.rays_k = 0.0
        self.rays = quality in ("medium", "high", "ultra")
        self.kernel = M.hemisphere_kernel(16)
        self.size = None
        self.targets = []
        # ayarlanabilir değerler (sahne/ortam değiştirebilir)
        self.exposure = 1.0
        self.bloom_k = 0.06
        self.ao_k = 0.85
        self.vignette = 0.28
        self.grain = 0.012
        self.saturation = 1.06
        self.lift = (0.985, 0.995, 1.03)
        self.gain = (1.03, 1.0, 0.96)
        self.fxaa = True
        self.ssao = quality in ("high", "ultra", "medium")
        self.bloom_levels = {"low": 3, "medium": 4, "high": 5, "ultra": 6}.get(quality, 5)
        # ek etkiler (ayrı modüller): göz uyumu, mercek parlaması, kamera hareket bulanıklığı
        from .exposure import AutoExposure
        from .lensflare import LensFlare
        from .motionblur import MotionBlur
        self.autoexp = AutoExposure(ctx, res, quad)
        self.autoexp.enabled = quality in ("medium", "high", "ultra")
        self.flare = LensFlare(ctx, res)
        self.flare.enabled = quality in ("high", "ultra")
        self.mblur = MotionBlur(ctx, res)
        from .taa import TemporalAA
        self.taa = TemporalAA(ctx, res)
        self.one = ctx.texture((1, 1), 4, dtype="f4", data=np.ones(4, F32).tobytes())   # kapalı etkiler için yer tutucu
        self.black = ctx.texture((1, 1), 4, dtype="f1", data=bytes(4))
        self.dt = 1.0 / 60.0
        self.vp = None
        self.vol_tex = None                 # çizici her kare doldurur (volumetric.VolumetricLight)
        self.vol_ext = 0.35
        self.raw = False                    # termal görünüm: ton eşleme yok
        self.wb = np.eye(3, dtype=np.float32)   # beyaz dengesi matrisi (colorimetry.py); birim = doğal renk

    # ------------------------------------------------------------ hedefler
    def _tex(self, size, comps=4, dtype="f2"):
        import moderngl
        t = self.ctx.texture(size, comps, dtype=dtype)
        t.filter = (moderngl.LINEAR, moderngl.LINEAR)
        t.repeat_x = t.repeat_y = False
        fb = self.ctx.framebuffer(color_attachments=[t])
        self.targets.append((t, fb))
        return t, fb

    def resize(self, w, h):
        if self.size == (w, h):
            return
        for t, fb in self.targets:
            fb.release()
            t.release()
        self.targets = []
        self.size = (w, h)
        hw, hh = max(1, w // 2), max(1, h // 2)
        self.ao_raw, self.ao_raw_fb = self._tex((hw, hh), 1, "f1")
        self.ao, self.ao_fb = self._tex((hw, hh), 1, "f1")
        self.chain = []
        cw, ch = hw, hh
        for _ in range(self.bloom_levels):
            self.chain.append(self._tex((max(1, cw), max(1, ch))))
            cw, ch = cw // 2, ch // 2
        self.ldr, self.ldr_fb = self._tex((w, h), 4, "f1")
        self.ray_tex, self.ray_fb = self._tex((max(1, w // 2), max(1, h // 2)), 4)
        self.dof_tex, self.dof_fb = self._tex((w, h), 4)

    def _pass(self, prog, fb, size, **uni):
        fb.use()
        self.ctx.viewport = (0, 0, *size)
        unit = 0
        for k, v in uni.items():
            if hasattr(v, "use") and hasattr(v, "size"):
                v.use(unit)
                prog.set(k, unit)
                unit += 1
            else:
                prog.set(k, v)
        self.quad.render(prog.prog)

    # ------------------------------------------------------------ zincir
    def run(self, hdr, depth, cam_proj, target_fb, target_size, time=0.0, flip=False, vp=None, dt=None):
        ctx = self.ctx
        ctx.disable(ctx.DEPTH_TEST)
        ctx.disable(ctx.BLEND)
        w, h = hdr.size
        self.resize(w, h)
        if vp is not None:                                   # TAA en başta: sonraki geçişler yumuşatılmış HDR'yi görür
            hdr = self.taa.run(self, hdr, depth, vp)
        hs = self.ao.size
        if self.ssao and self.ao_k > 0:
            self._pass(self.p_ssao, self.ao_raw_fb, hs, u_depth=depth, u_proj=cam_proj, u_inv_proj=M.inverse(cam_proj),
                       u_kernel=self.kernel, u_texel=(1.0 / hs[0], 1.0 / hs[1]), u_radius=0.65, u_power=1.6)
            self._pass(self.p_aob, self.ao_fb, hs, u_ao=self.ao_raw, u_depth=depth, u_texel=(1.0 / hs[0], 1.0 / hs[1]))
        else:
            self.ao_fb.use()
            self.ao_fb.clear(1.0, 1.0, 1.0, 1.0)
        # bloom
        t0, fb0 = self.chain[0]
        self._pass(self.p_bright, fb0, t0.size, u_src=hdr, u_threshold=1.4, u_knee=0.6)
        for i in range(1, len(self.chain)):
            src = self.chain[i - 1][0]
            t, fb = self.chain[i]
            self._pass(self.p_down, fb, t.size, u_src=src, u_texel=(1.0 / src.size[0], 1.0 / src.size[1]))
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.ONE, ctx.ONE
        for i in range(len(self.chain) - 1, 0, -1):
            src = self.chain[i][0]
            t, fb = self.chain[i - 1]
            self._pass(self.p_up, fb, t.size, u_src=src, u_texel=(1.0 / src.size[0], 1.0 / src.size[1]), u_radius=1.0)
        ctx.disable(ctx.BLEND)
        rays_on = bool(self.rays and self.sun_uv is not None and self.rays_k > 0.02
                       and -0.3 < self.sun_uv[0] < 1.3 and -0.3 < self.sun_uv[1] < 1.3)
        if rays_on:
            self._pass(self.p_rays, self.ray_fb, self.ray_tex.size, u_depth=depth, u_hdr=hdr, u_sun_uv=self.sun_uv,
                       u_strength=self.rays_k, u_decay=0.965)
        src_hdr = hdr
        if self.dof_aperture > 0.01:                         # fotoğraf kipi: alan derinliği HDR'de (bokeh parlak kalır)
            self._pass(self.p_dof, self.dof_fb, (w, h), u_src=hdr, u_depth=depth, u_near_far=self.near_far,
                       u_focus=self.dof_focus, u_aperture=self.dof_aperture, u_texel=(1.0 / w, 1.0 / h))
            src_hdr = self.dof_tex
        if vp is not None:
            src_hdr = self.mblur.run(self, src_hdr, depth, vp)
        ae = None
        if self.autoexp.enabled and not self.raw:
            ae = self.autoexp.update(hdr, self.exposure, self.dt if dt is None else dt)
        flare = None
        if self.flare.enabled and self.flare.strength > 0 and len(self.chain) > 1 and not self.raw:
            flare = self.flare.run(self, self.chain[1][0], depth, self.sun_uv, w / max(1, h), time)
        self._pass(self.p_comp, self.ldr_fb, (w, h), u_hdr=src_hdr, u_ao=self.ao, u_bloom=self.chain[0][0], u_depth=depth,
                   u_exposure=self.exposure, u_bloom_k=self.bloom_k, u_ao_k=self.ao_k if self.ssao else 0.0,
                   u_vignette=self.vignette, u_grain=self.grain, u_saturation=self.saturation, u_lift=self.lift,
                   u_gain=self.gain, u_time=time, u_rays=self.ray_tex, u_rays_on=1.0 if rays_on else 0.0,
                   u_autoexp=ae if ae is not None else self.one, u_auto_on=1.0 if ae is not None else 0.0,
                   u_flare=flare if flare is not None else self.black, u_flare_k=self.flare.strength if flare is not None else 0.0,
                   u_vol=self.vol_tex if self.vol_tex is not None else self.one, u_vol_on=1.0 if self.vol_tex is not None else 0.0,
                   u_vol_ext=self.vol_ext, u_raw=1.0 if self.raw else 0.0, u_wb=self.wb)
        self._pass(self.p_fxaa, target_fb, target_size, u_src=self.ldr, u_texel=(1.0 / w, 1.0 / h),
                   u_on=1.0 if (self.fxaa and not self.taa.last_active) else 0.0)
        if self.debug_view:
            self._debug(hdr, depth, target_fb, target_size, rays_on)

    DEBUG_MODES = {"depth": 1, "ao": 2, "bloom": 3, "shadow": 4, "lum": 5, "rays": 6, "flare": 3, "vol": 3}

    def _debug(self, hdr, depth, target_fb, target_size, rays_on):
        mode = self.DEBUG_MODES.get(self.debug_view)
        src = {"depth": depth, "ao": self.ao, "bloom": self.chain[0][0], "shadow": self.shadow_tex, "lum": hdr,
               "rays": self.ray_tex if rays_on else None,
               "flare": self.flare.tex if self.flare.enabled else None, "vol": self.vol_tex}.get(self.debug_view)
        if mode is None or src is None:
            return
        cmp = None
        if self.debug_view == "shadow":                         # gölge atlası karşılaştırmalı: geçici kapat
            cmp = src.compare_func
            src.compare_func = ""
        self._pass(self.p_debug, target_fb, target_size, u_src=src, u_mode=mode, u_near_far=self.near_far,
                   u_exposure=self.exposure)
        if cmp is not None:
            src.compare_func = cmp

    def release(self):
        for t, fb in self.targets:
            fb.release()
            t.release()
        self.targets = []
        self.autoexp.release()
        self.one.release()
        self.black.release()
