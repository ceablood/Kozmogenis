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

# Gezegen profilleri (koloni görünümü). Işınım: güneş sabiti 1361 W/m² ÷ uzaklık² (Ay 1 AB, Mars 1,524 AB → ~590,
# Venüs 0,723 AB → 2601, Jüpiter sistemi 5,2 AB → ~50). Venüs kolonisi bulut katmanında (~50 km) yüzen habitattır
# [VARSAYIM, colony_life.py ile aynı]; buradaki ışık yönsüz ve sarımsıdır. Jüpiter kolonisi Kallisto'dadır [VARSAYIM].
# atmo: (renk çarpanı r, g, b, yoğunluk) — 0 havasız (siyah gök, pus yok), 1 Mars, >1 kalın bulut.
# tint: zemin dokusu (r, g, b, renksizleştirme): Mars dokuları paslı; Ay gri bazalt, Kallisto koyu buz-kaya.
PROFILES = {
    "mars": {"irr": 590.0, "atmo": (1.0, 1.0, 1.0, 1.0), "tint": (1.0, 1.0, 1.0, 0.0), "moons": True,
             "up": (0.42, 0.30, 0.22), "down": (0.30, 0.15, 0.08), "ext": 0.35},
    "moon": {"irr": 1361.0, "atmo": (1.0, 1.0, 1.0, 0.0), "tint": (0.62, 0.61, 0.60, 1.0), "moons": False,
             "up": (0.0, 0.0, 0.0), "down": (0.26, 0.25, 0.24), "ext": 0.0},
    "venus": {"irr": 2601.0, "atmo": (1.55, 1.30, 0.75, 1.8), "tint": (0.86, 0.66, 0.40, 0.8), "moons": False,
              "up": (0.62, 0.50, 0.30), "down": (0.40, 0.30, 0.16), "ext": 1.6},
    "jupiter": {"irr": 50.3, "atmo": (1.0, 1.0, 1.0, 0.0), "tint": (0.50, 0.47, 0.44, 1.0), "moons": False,
                "up": (0.0, 0.0, 0.0), "down": (0.22, 0.21, 0.20), "ext": 0.0},
}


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
        self.planet = "mars"
        self.profile = PROFILES["mars"]

    def set_planet(self, planet):
        """Koloni görünümü: gezegen profilini seç (bilinmeyen anahtar Mars sayılır)."""
        self.planet = planet if planet in PROFILES else "mars"
        self.profile = PROFILES[self.planet]
        if self.planet != "mars":
            self.sol = None
            self.astro_on = False

    @property
    def atmo(self):
        return self.profile["atmo"]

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
            self.irradiance = self.profile["irr"]
            if self.profile["moons"]:
                self.moons.update(0, self.hour, 0.0, 1.52)
        self.sun_loss = self.moons.sun_loss if self.profile["moons"] else 0.0
        self.sun_dir = s
        elev = float(s[1])
        self.day = M.smoothstep(-0.12, 0.18, elev)
        warm = M.smoothstep(0.35, 0.0, abs(elev))                   # alçak güneş: daha uzun yol, daha sıcak
        pf = self.profile
        base = 3.4 * (self.irradiance / 590.0)                      # ~3,4 birim öğle (Mars); ışınımla ölçeklenir
        dust = self.dust * min(1.0, pf["atmo"][3])                  # havasızda toz yok
        ext = pf["ext"] + 1.6 * dust
        trans = math.exp(-ext / max(0.05, elev + 0.08))             # atmosfer geçirgenliği (yol uzunluğu); havasızda 1
        warm = warm * min(1.0, pf["atmo"][3])                       # havasızda güneş rengi alçakta da beyaz
        col = np.array((1.0, 0.92 - 0.18 * warm, 0.82 - 0.32 * warm), F32)
        if pf["atmo"][3] > 1.0:                                     # kalın bulut: ışık sarımsı ve dağınık
            col = col * np.array(pf["atmo"][:3], F32) / 1.55
        self.sun_color = col * base * trans * M.smoothstep(-0.05, 0.08, elev) * (1.0 - self.sun_loss)
        d = self.day
        up, down = np.array(pf["up"], F32), np.array(pf["down"], F32)
        k = base / 3.4                                              # ortam ışığı da ışınımla ölçeklenir
        self.sky_up = (up * (0.15 + 0.85 * d) * (1.0 + dust * 0.4) * min(k, 1.6) + np.array((0.010, 0.010, 0.018), F32))
        self.sky_down = down * (0.1 + 0.6 * d) * min(k, 1.6) + np.array((0.004, 0.003, 0.004), F32)
        if pf["moons"]:
            self.phobos = self.moons.state["phobos"].dir
            self.deimos = self.moons.state["deimos"].dir
        else:                                                       # Phobos/Deimos yalnız Mars göğünde
            self.phobos = self.deimos = M.vec3(0, -1, 0)
        # otomatik pozlama: gece daha uzun pozlama (insan gözü uyumu); parlak/sönük güneşte göz uyumu (kısmi)
        comp = (590.0 / self.irradiance) ** 0.75                 # Mars'ta 1; gece yalnız göz uyumu kalır
        self.exposure = (0.95 + 1.6 * (1.0 - d)) * (1.0 + (comp - 1.0) * d)


class Sky:
    def __init__(self, ctx, res, quad):
        self.ctx, self.quad = ctx, quad
        self.prog = res.program("sky", SKY.VS, SKY.FS)

    def set_sky_uniforms(self, env, points=True):
        """Uydu, gök küresi ve nokta kaynak uniform'ları (çevre sondası da çağırır; orada points=False)."""
        p = self.prog
        from .moons import DISPLAY_SCALE, MOONS
        show = getattr(env, "profile", PROFILES["mars"])["moons"]
        for k in ("phobos", "deimos"):
            st = env.moons.state[k]
            p.set(f"u_{k}", tuple(st.dir) if show else (0.0, -1.0, 0.0))
            p.set(f"u_{k}_r", float(st.radius * DISPLAY_SCALE) if show else 0.0)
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
