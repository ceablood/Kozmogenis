# -*- coding: utf-8 -*-
"""
GÖKYÜZÜ VE IŞIK ORTAMI
Environment: güneş yönü, ışınım rengi, ortam (gök/zemin) renkleri, toz yoğunluğu, gündüz katsayısı ve uyduların
yönleri — hepsi oyun saatinden hesaplanır. Sky: tam ekran gökyüzü programı.
Gerçek değerler:
  * Mars günü (sol) 24 sa 39 dk 35 sn; oyun saati 24 saatlik gösterir, gün döngüsü buna göre ölçeklenir.
  * Güneş ışınımı Mars yörüngesinde ~590 W/m² (Dünya ~1361): sahne ışık şiddeti bu oranla ölçeklenir.
  * Phobos 7 sa 39 dk'da bir dolanır, batıdan doğar; Deimos 30 sa 18 dk (NASA) — konum, evre, Mars gölgesi ve
    Güneş geçişleri moons.py'de gerçek yörünge geometrisiyle hesaplanır.
  * Güneş Mars'tan ~0,35° açısal çapta görünür.
"""
import math

import numpy as np

from . import glmath as M
from .shaders import sky as SKY

F32 = np.float32
SOLAR_RATIO = 590.0 / 1361.0


class Environment:
    def __init__(self):
        self.hour = 10.0
        self.dust = 0.12
        self.sun_dir = M.vec3(0.4, 0.6, 0.3)
        self.sun_color = M.vec3(1, 1, 1)
        self.sky_up = M.vec3(0.3, 0.2, 0.15)
        self.sky_down = M.vec3(0.15, 0.08, 0.05)
        self.day = 1.0
        self.phobos = M.vec3(0, 1, 0)
        self.deimos = M.vec3(0, 1, 0)
        self.time = 0.0
        self.exposure = 1.0
        self.sol = None                      # oyun solu verilirse güneş Mars24 ile hesaplanır
        from .mars24 import MarsClock
        self.clock = MarsClock()
        self.irradiance = 590.0
        from .moons import MoonSky
        self.moons = MoonSky(self.clock.lat)
        self.sun_loss = 0.0                  # Phobos/Deimos Güneş geçişinin kestiği oran
        self.deposit = 0.0                   # yüzeylerde biriken toz (dustcover.py)
        from .astro import MarsSky
        self.astro = MarsSky(self.clock.lat)  # gerçek yıldızlar, gezegenler, Dünya ve Ay (astro.py)
        self.astro_on = False

    def update(self, hour, dust=None, dt=0.0):
        self.hour = hour % 24.0
        self.time += dt
        if dust is not None:
            self.dust = dust
        if self.sol is not None:              # Mars24: gerçek mevsim (Ls), güneş-altı enlemi, Güneş uzaklığı
            c = self.clock.at(self.sol, self.hour)
            s = M.normalize(np.array(c.sun_vector(self.hour), F32))
            self.irradiance = c.irradiance()
            self.moons.update(self.sol, self.hour, c.dec, c.r_au)
            self.astro.update(c, self.hour)
            self.astro_on = True
        else:
            s = M.sun_direction(self.hour, 18.0, 0.0)
            self.irradiance = 590.0
            self.moons.update(0, self.hour, 0.0, 1.52)
        self.sun_loss = self.moons.sun_loss
        self.sun_dir = s
        elev = float(s[1])
        self.day = M.smoothstep(-0.12, 0.18, elev)
        warm = M.smoothstep(0.35, 0.0, abs(elev))                   # alçak güneş: daha uzun yol, daha sıcak
        base = 3.4 * (self.irradiance / 590.0)                      # ~3,4 birim öğle; günberide ~%21 fazla
        trans = math.exp(-(0.35 + 1.6 * self.dust) / max(0.05, elev + 0.08))   # atmosfer geçirgenliği (yol uzunluğu)
        col = np.array((1.0, 0.92 - 0.18 * warm, 0.82 - 0.32 * warm), F32)
        self.sun_color = col * base * trans * M.smoothstep(-0.05, 0.08, elev) * (1.0 - self.sun_loss)
        d = self.day
        self.sky_up = (np.array((0.42, 0.30, 0.22), F32) * (0.15 + 0.85 * d) * (1.0 + self.dust * 0.4)
                       + np.array((0.010, 0.010, 0.018), F32))
        self.sky_down = np.array((0.30, 0.15, 0.08), F32) * (0.1 + 0.6 * d) + np.array((0.004, 0.003, 0.004), F32)
        self.phobos = self.moons.state["phobos"].dir
        self.deimos = self.moons.state["deimos"].dir
        # otomatik pozlama: gece daha uzun pozlama (insan gözü uyumu), gündüz sabit
        self.exposure = 0.95 + 1.6 * (1.0 - d)


class Sky:
    def __init__(self, ctx, res, quad):
        self.ctx, self.quad = ctx, quad
        self.prog = res.program("sky", SKY.VS, SKY.FS)

    def set_sky_uniforms(self, env, points=True):
        """Uydu, gök küresi ve nokta kaynak uniform'ları (çevre sondası da çağırır; orada points=False)."""
        p = self.prog
        from .moons import DISPLAY_SCALE, MOONS
        for k in ("phobos", "deimos"):
            st = env.moons.state[k]
            p.set(f"u_{k}", tuple(st.dir))
            p.set(f"u_{k}_r", float(st.radius * DISPLAY_SCALE))
            p.set(f"u_{k}_lit", float(st.lit))
            p.set(f"u_{k}_col", MOONS[k]["color"])
        p.set("u_sun_size", math.radians(0.35 / 2) * 1.8)          # biraz büyütülmüş: ekranda okunur
        a = env.astro
        night = max(0.0, min(1.0, 1.0 - env.day * 1.8))
        n = 0
        pts = np.zeros((a.MAX_POINTS, 4), F32)
        cols = np.zeros((a.MAX_POINTS, 3), F32)
        if env.astro_on and points:
            P, C = a.points(night, env.dust)
            n = len(P)
            pts[:n], cols[:n] = P, C
        if env.astro_on:
            p.set("u_sky_rot", a.sky_rot)
            p.set("u_gal_pole", tuple(float(x) for x in a.gal_pole))
        else:
            p.set("u_sky_rot", np.eye(3, dtype=F32))
            p.set("u_gal_pole", (0.3, 0.85, 0.42))
        p.set("u_pts", pts)
        p.set("u_pts_col", cols)
        p.set("u_npts", int(n))

    def draw(self, renderer, env):
        p = self.prog
        renderer.set_frame(p)
        self.set_sky_uniforms(env)
        ctx = self.ctx
        ctx.depth_func = "<="
        ctx.enable(ctx.DEPTH_TEST)
        self.quad.render(p.prog)
        ctx.depth_func = "<"
