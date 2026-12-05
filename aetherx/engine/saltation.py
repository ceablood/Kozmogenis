# -*- coding: utf-8 -*-
"""
KUM TAŞINIMI (saltasyon) — rüzgârın kum tanelerini zıplatarak sürüklemesi
Eskiden toz yalnız fırtına "durumuna" bağlıydı. Şimdi rüzgâr hızından fiziksel eşikle hesaplanır:
  * Logaritmik rüzgâr profili: u(z) = (u*/κ)·ln(z/z₀), κ = 0,4; z₀ ≈ 1 cm (Viking/Pathfinder yüzey pürüzlülüğü
    0,1–3 cm aralığı). Ölçüm yüksekliği 1,5 m (MEDA/REMS sensörleri ~1,5 m'de). → sürtünme hızı u*.
  * Akışkan eşiği (taneyi ilk kez kaldıran): Shao & Lu (2000), J. Geophys. Res. 105:
        u*_t = √( A_N · (σ_p·g·d + γ/(ρ_a·d)) ),  A_N = 0,0123, γ = 3×10⁻⁴ kg/s², σ_p = ρ_p/ρ_a
    Mars: ρ_a ≈ 0,020 kg/m³ (Jezero, ~7 hPa, ~210 K), ρ_p = 3000 kg/m³ (bazalt), g = 3,71 → d = 100 µm için
    u*_t ≈ 1,6 m/s (literatürdeki 1,5–2 m/s ile uyumlu) — 1,5 m'de ~20 m/s rüzgâr demek.
  * Darbe eşiği (süren saltasyon): Kok (2010, PRL 104) Mars'ta saltasyonun akışkan eşiğinin çok altında
    sürebildiğini gösterdi (çarpan taneler yenilerini koparır). [Burada u*_i = 0,3·u*_t alınır — Kok'un "bir
    mertebe" sonucunun ihtiyatlı yaklaşımı; histerezis: başlamak için u*_t, sürmek için u*_i.]
  * Kütle akısı (White 1979): Q = 2,61·(ρ_a/g)·u*³·(1 − u*_i/u*)·(1 + u*_i/u*)²   (kg/m/s)
Görsel ve oyun bağlantıları: akı, yere yakın (0,05–0,6 m) hızlı akan kum şeritleri olarak parçacıkla çizilir
(akıyla orantılı yoğunluk); tekerlek ve bot izleri akıyla orantılı silinir (Spirit/Opportunity izleri aylar içinde
rüzgârla doldu). Rüzgârın kendisi weather.py'den gelir; bu modül yalnız eşiği ve akıyı hesaplar.
"""
import math

import numpy as np

KAPPA = 0.4
G = 3.71
F32 = np.float32


def friction_velocity(u, z=1.5, z0=0.01):
    return KAPPA * max(0.0, u) / math.log(z / z0)


def wind_at(u_star, z, z0=0.01):
    return u_star / KAPPA * math.log(max(z, z0 * 1.01) / z0)


def fluid_threshold(d=100e-6, rho_a=0.020, rho_p=3000.0, g=G, A=0.0123, gamma=3e-4):
    return math.sqrt(A * (rho_p / rho_a * g * d + gamma / (rho_a * d)))


def white_flux(u_star, u_t, rho_a=0.020, g=G):
    if u_star <= u_t:
        return 0.0
    r = u_t / u_star
    return 2.61 * rho_a / g * u_star ** 3 * (1.0 - r) * (1.0 + r) ** 2


class Saltation:
    IMPACT = 0.3                 # u*_i / u*_t (Kok 2010'a dayalı yaklaşım)

    def __init__(self, d=100e-6, rho_a=0.020, z0=0.01, z_ref=1.5, rng=None):
        self.d, self.rho_a, self.z0, self.z_ref = d, rho_a, z0, z_ref
        self.u_t = fluid_threshold(d, rho_a)
        self.u_i = self.IMPACT * self.u_t
        self.active = False
        self.u_star = 0.0
        self.flux = 0.0
        self.rng = rng or np.random.default_rng(5)
        self.enabled = True
        self._acc = 0.0
        self.erosion = 0.0           # son güncellemenin iz silme oranı (1/sn)

    def update(self, dt, wind_speed, wind_dir_vec=None):
        if not self.enabled:
            self.active, self.flux = False, 0.0
            return self
        us = friction_velocity(wind_speed, self.z_ref, self.z0)
        self.u_star = us
        if not self.active and us > self.u_t:
            self.active = True                                # akışkan eşiği aşıldı: taneler kalkar
        elif self.active and us < self.u_i:
            self.active = False                               # darbe eşiğinin altında durur
        self.flux = white_flux(us, self.u_i, self.rho_a) if self.active else 0.0
        # iz silme: akı 0,01 kg/m/s civarında bir iz birkaç dakikada (oyun zamanı) yarıya iner [ölçek ayarı]
        self.erosion = self.flux * 0.6
        return self

    def emit(self, particles, focus, wind_vec, dt, ground=None):
        """Odak çevresinde yere yakın kum şeritleri. wind_vec: (3,) m/s (yatay)."""
        if self.flux <= 0.0 or particles is None:
            return 0
        w = np.asarray(wind_vec, F32)
        sp = float(np.linalg.norm(w)) or 1.0
        dirv = w / sp
        self._acc += dt * min(260.0, 2500.0 * self.flux) * particles.k
        n = int(self._acc)
        if n <= 0:
            return 0
        self._acc -= n
        fx, fz = float(focus[0]), float(focus[1])
        side = np.array((-dirv[2], 0.0, dirv[0]), F32)
        cnt = 0
        for _ in range(n):
            a = self.rng.uniform(-14.0, 14.0)
            b = self.rng.uniform(-25.0, 10.0)                 # rüzgâr yönünde odaktan geriye doğru yayılır
            x = fx + side[0] * a + dirv[0] * b
            z = fz + side[2] * a + dirv[2] * b
            y = (float(ground(x, z)) if ground else 0.0) + self.rng.uniform(0.05, 0.4)
            hop = wind_at(self.u_star, 0.2, self.z0) * 0.5       # tane, 20 cm'deki rüzgârın ~yarısı hızla gider
            v = dirv * hop + np.array((0.0, self.rng.uniform(0.2, 0.9), 0.0), F32)
            particles.dust.emit(1, np.array((x, y, z), F32), v[None, :], 1.6, 0.18, 0.9, (0.72, 0.46, 0.30, 0.42), 4,
                                drag=0.3, grav=0.9, spin=0.2, jitter=0.05, rng=particles.rng)
            cnt += 1
        return cnt

    def describe(self, wind_speed=None):
        s = (f"u* {self.u_star:.2f} m/s (eşik {self.u_t:.2f}, sürme {self.u_i:.2f}) · "
             + (f"kum taşınıyor: akı {self.flux * 1000:.1f} g/m/s" if self.active else "kum durgun"))
        if wind_speed is not None:
            s += f" · 1,5 m rüzgâr {wind_speed:.1f} m/s (başlatma için ≥ {wind_at(self.u_t, self.z_ref, self.z0):.0f})"
        return s
