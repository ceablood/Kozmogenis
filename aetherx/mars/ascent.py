# -*- coding: utf-8 -*-
"""
MARS KALKIŞ SİMÜLASYONU (Roket Alanı)
Dikey düzlemde 2B nokta-kütle modeli; GERÇEK fizik sabitleri, OYUN TASARIMI roket:
  * Mars: GM = 4,2828e13 m³/s², yarıçap 3.389,5 km (NASA gezegen bilgi sayfası).
  * Atmosfer: yoğunluk ρ(h) ≈ 0,020 · e^(−h / 11,1 km) kg/m³ (yüzey ~0,020 kg/m³, ölçek yüksekliği ~11 km — NASA).
  * Roket denklemi: ṁ = T / (Isp · g₀); Isp 350 s (metan/oksijen motor sınıfı), itki 250 kN, kuru kütle 8 t,
    yakıt 30 t (oyun tasarımı; Δv ≈ 5,4 km/s).
  * Yörünge: özgül enerji ve açısal momentumdan apoapsis/periapsis hesaplanır. Başarı: motor kapalıyken
    periapsis ≥ 100 km (alçak Mars yörüngesi, ~3,45 km/s).
Kontrol: W/S itki · A/D eğim (dikeyden açı) · O otomatik pilot (yerçekimi dönüşü) · 1/2/3 zaman hızlandırma.
Yakıt kaynağı: ajans yakıt deposu (game.s["fuel"]); fırlatma için 40 birim yüklenir (oyun dengesi).
"""
import math

from ..core import events

GM = 4.2828e13
R = 3389.5e3
G0 = 9.80665
RHO0, HS = 0.020, 11100.0
ISP = 350.0
THRUST = 250e3
DRY, PROP = 8000.0, 30000.0
CDA = 0.5 * math.pi * 1.25 ** 2
FUEL_COST = 40.0
TARGET_PERI = 100e3


class Ascent:
    def __init__(self):
        self.reset()

    def reset(self):
        self.state = "pre"            # pre | count | flight | orbit | fail
        self.t = 0.0
        self.count = 5.0
        self.x = self.h = 0.0         # menzil (m), irtifa (m)
        self.vx = self.vh = 0.0
        self.prop = PROP
        self.throttle = 1.0
        self.pitch = 0.0              # dikeyden açı (derece)
        self.auto = True
        self.warp = 1
        self.maxq = 0.0
        self.q = 0.0
        self.msg = ""
        self.track = []
        self.fuel_loaded = False
        self.ap_phase = "ascent"

    @property
    def mass(self):
        return DRY + self.prop

    def gravity(self):
        r = R + self.h
        return GM / (r * r)

    def orbit(self):
        """(apoapsis, periapsis) irtifa (m). Yörünge yoksa periapsis negatif."""
        r = R + self.h
        # yerel yatay = vx, radyal = vh ; düz Mars yaklaşımı yerine eğrilik: yatay hız açısal momentumu verir
        v2 = self.vx ** 2 + self.vh ** 2
        eps = v2 / 2 - GM / r
        hmom = r * self.vx
        if eps >= 0:
            return float("inf"), r - R
        a = -GM / (2 * eps)
        e = math.sqrt(max(0.0, 1 + 2 * eps * hmom * hmom / (GM * GM)))
        return a * (1 + e) - R, a * (1 - e) - R

    def load_fuel(self, game):
        if game.s.get("fuel", 0) < FUEL_COST:
            return False
        game.s["fuel"] -= FUEL_COST
        self.fuel_loaded = True
        return True

    def start(self):
        if self.state == "pre" and self.fuel_loaded:
            self.state = "count"
            self.count = 5.0
            events.emit("rocket.countdown")
            return True
        return False

    def autopilot(self):
        """Üç evreli profil: yerçekimi dönüşü (apoapsis 150 km olana dek) -> süzülme (apoapsise kadar) ->
        yörüngeye oturma yanması (yatay, periapsis 110 km olunca motor kapanır)."""
        apo, peri = self.orbit()
        ph = getattr(self, "ap_phase", "ascent")
        if ph == "ascent":
            self.pitch = 0.0 if self.h < 800 else min(80.0, 90.0 * min(1.0, ((self.h - 800) / 45000.0) ** 0.5))
            self.throttle = 1.0
            if apo >= 150e3:
                ph = "coast"
        if ph == "coast":
            self.throttle = 0.0
            self.pitch = 90.0
            if self.vh < 40 or self.h > apo - 4000:
                ph = "circ"
        if ph == "circ":
            self.pitch = 90.0
            self.throttle = 1.0 if peri < 110e3 else 0.0
        self.ap_phase = ph

    def step(self, dt):
        if self.state == "count":
            self.count -= dt
            if self.count <= 0:
                self.state = "flight"
                events.emit("rocket.liftoff")
            return
        if self.state != "flight":
            return
        for _ in range(self.warp):
            self._phys(dt)
            if self.state != "flight":
                break

    def _phys(self, dt):
        self.t += dt
        if self.auto:
            self.autopilot()
        thr = THRUST * self.throttle if self.prop > 0 else 0.0
        mdot = thr / (ISP * G0)
        if self.prop - mdot * dt < 0:
            thr *= self.prop / max(1e-6, mdot * dt)
            mdot = self.prop / dt
        a = math.radians(self.pitch)
        ax = thr * math.sin(a) / self.mass
        ah = thr * math.cos(a) / self.mass
        v = math.hypot(self.vx, self.vh)
        rho = RHO0 * math.exp(-self.h / HS)
        self.q = 0.5 * rho * v * v
        self.maxq = max(self.maxq, self.q)
        if v > 0.1:
            drag = self.q * CDA / self.mass                # Cd ≈ 1 · A ≈ yarım kesit (oyun)
            ax -= drag * self.vx / v
            ah -= drag * self.vh / v
        r = R + self.h
        ah += -self.gravity() + self.vx ** 2 / r               # merkezkaç (eğrilik)
        ax += -self.vx * self.vh / r
        self.vx += ax * dt
        self.vh += ah * dt
        self.x += self.vx * dt
        self.h += self.vh * dt
        self.prop = max(0.0, self.prop - mdot * dt)
        if self.h < 0:
            self.h = 0.0
            if self.vh < -5 or self.t > 3:
                self.state, self.msg = "fail", "Roket yere düştü."
                events.emit("rocket.failed", reason="crash")
            else:
                self.vh = max(0.0, self.vh)
        if int(self.t * 2) != int((self.t - dt) * 2):
            self.track.append((self.x, self.h))
        apo, peri = self.orbit()
        if peri >= TARGET_PERI and self.throttle == 0.0 or (peri >= TARGET_PERI and self.prop <= 0):
            self.state, self.msg = "orbit", "Alçak Mars yörüngesindesin."
            events.emit("rocket.launched", target="pad", apo=apo, peri=peri)
        elif self.prop <= 0 and self.vh < 0 and peri < TARGET_PERI and self.h < 50e3:
            self.state, self.msg = "fail", "Yakıt bitti, yörünge hızına ulaşılamadı."
            events.emit("rocket.failed", reason="fuel")

    def dv_left(self):
        return ISP * G0 * math.log(self.mass / DRY) if self.prop > 0 else 0.0
