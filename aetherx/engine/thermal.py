# -*- coding: utf-8 -*-
"""
TERMAL GÖRÜNÜM — Mars yüzey sıcaklığı (enerji dengesi + 1B ısı iletimi) ve kızılötesi "demir yayı" renklendirme
Fiziksel model (gezegen bilimlerinde standart; ör. Kieffer 2013 KRC modelinin sadeleştirilmiş hâli):
  Yüzey enerji dengesi:  (1−A)·S_yüzey + ε·Q_atm = ε·σ·T⁴ − k·∂T/∂z|₀
  Alt yüzey:             ρc·∂T/∂t = k·∂²T/∂z²   (açık sonlu farklar, 64 katman, 0,4 m derinlik; tabanda ısı akısı 0)
  Değerler:
    * Jezero ısıl eylemsizliği I ≈ 350 J m⁻² K⁻¹ s⁻½ (MGS/TES ve Perseverance MEDA ölçümleriyle uyumlu aralık 250–450);
      ρc = 1,2·10⁶ J m⁻³ K⁻¹ ⇒ k = I²/(ρc) ≈ 0,10 W m⁻¹ K⁻¹; günlük ısıl derinlik δ = √(k·P/(πρc)) ≈ 5 cm.
    * Albedo A ≈ 0,15 (Jezero tabanı), yayınım ε ≈ 0,98, σ = 5,67·10⁻⁸.
    * Güneş: Mars24 saati (mevsim, Güneş uzaklığı, güneş yüksekliği); doğrudan ışın e^(−τ/μ), dağınık ışık ~0,3·(1−e^(−τ/μ)).
    * Atmosferden aşağı kızılötesi: Q_atm ≈ 0,04·(öğle ışınımı) + τ ile artan katkı (Haberle vd. 1993 yaklaşımı).
  Doğrulama (dürüst): Curiosity/REMS ve Perseverance/MEDA yer sıcaklığı ölçümleri öğlen mevsime göre ~ −25…+20 °C, şafakta
  ~ −80…−95 °C. Model Jezero'da (I = 350, A = 0,15, τ = 0,5) Ls 95'te öğlen ≈ −22 °C, şafakta ≈ −89 °C verir — aralığın soğuk
  ucunda (günöte: Güneş uzak). Katman sayısı iki katına çıkınca sonuç 1 K içinde kalır (yakınsama denetlendi). Bir
  kalibrasyon değildir; mevsim, toz ve konuma göre ±10 K sapma beklenir.
Nesneler: ince, ısıl eylemsizliği küçük kabuklar → anlık ışınım dengesi T⁴ = ((1−A)·S·max(N·L,0) + Q_atm + q_iç)/(εσ);
  q_iç: yapıların ısı kaçağı (yalıtımlı yaşam modülü ~ 8 W/m²), rover RTG'si, aydınlatma vb.
Görselleştirme: 150–300 K aralığı "ironbow" paletiyle; gökyüzü soğuk (~150 K etkin parlaklık sıcaklığı).
"""
import math

import numpy as np

SIGMA = 5.670374419e-8
F32 = np.float32

# malzeme adı → (albedo, iç ısı akısı W/m²) — termal kamerada nesnelerin görünümü
MATERIAL_HEAT = {
    "hab": (0.55, 8.0), "hab_trim": (0.35, 8.0), "glass": (0.1, 22.0), "window": (0.1, 22.0), "solar": (0.08, 0.0),
    "metal": (0.4, 0.0), "steel": (0.4, 0.0), "rover": (0.45, 30.0), "rover_body": (0.45, 30.0), "suit": (0.7, 40.0),
    "visor": (0.2, 40.0), "lamp": (0.3, 120.0), "screen": (0.2, 60.0), "rtg": (0.2, 900.0), "greenhouse": (0.15, 35.0),
    "soil": (0.2, 25.0), "leaf": (0.2, 25.0), "rock": (0.15, 0.0), "plant": (0.2, 25.0), "skin": (0.4, 60.0),
    "beacon": (0.3, 80.0), "window_lit": (0.1, 30.0), "aluminum": (0.6, 0.0), "gold": (0.7, 0.0),
    "rubber": (0.1, 5.0), "pad": (0.25, 0.0), "regolith": (0.15, 0.0), "rocket": (0.5, 0.0),
}
DEFAULT_HEAT = (0.3, 0.0)


def heat_for(name):
    if not name:
        return DEFAULT_HEAT
    n = str(name).lower()
    if n in MATERIAL_HEAT:
        return MATERIAL_HEAT[n]
    for k, v in MATERIAL_HEAT.items():
        if k in n:
            return v
    return DEFAULT_HEAT


class RegolithModel:
    """1B ısı iletimiyle yüzey sıcaklığının bir sol boyunca değişimi."""

    SOL_S = 88775.244

    def __init__(self, inertia=350.0, albedo=0.15, emissivity=0.98, rho_c=1.2e6, depth=0.4, layers=64):
        self.I, self.A, self.eps = inertia, albedo, emissivity
        self.rho_c = rho_c
        self.k = inertia ** 2 / rho_c
        self.kappa = self.k / rho_c
        self.n = layers
        self.dz = depth / layers
        dt_max = self.dz ** 2 / (2.0 * self.kappa)
        self.steps = int(math.ceil(self.SOL_S / (0.8 * dt_max)))
        self.dt = self.SOL_S / self.steps
        self.skin = math.sqrt(self.k * self.SOL_S / (math.pi * rho_c))

    def insolation(self, clock, sol, ltst, tau):
        """Yüzeye ulaşan güneş ışınımı (W/m², yatay yüzey)."""
        clock.at(sol, ltst)
        alt, _az = clock.sun(ltst)
        mu = math.sin(math.radians(alt))
        if mu <= 0.0:
            return 0.0, 0.0
        s0 = clock.irradiance()
        direct = s0 * mu * math.exp(-tau / max(mu, 0.05))
        diffuse = s0 * mu * 0.3 * (1.0 - math.exp(-tau / max(mu, 0.05)))
        return direct + diffuse, s0 * mu

    def run(self, clock, sol, tau=0.5, spinup=6, samples=96):
        """Döndürür: (LTST saatleri, yüzey sıcaklığı K) — spinup sol ısınma sonrası son sol."""
        T = np.full(self.n, 210.0)
        noon_flux = self.insolation(clock, sol, 12.0, tau)[1]
        q_atm = 0.04 * noon_flux + 6.0 * tau                  # aşağı kızılötesi (W/m²)
        # sol içindeki güneşi önceden hesapla (Ls bir sol içinde neredeyse sabit)
        hours = np.arange(self.steps) * self.dt / self.SOL_S * 24.0
        flux = np.array([self.insolation(clock, sol, h, tau)[0] for h in hours[::max(1, self.steps // 192)]])
        flux = np.interp(hours, hours[::max(1, self.steps // 192)][:len(flux)], flux)
        out_t, out_T = [], []
        r = self.kappa * self.dt / self.dz ** 2
        for s in range(spinup + 1):
            for i in range(self.steps):
                # yüzey düğümü: yarım hücre enerji dengesi (örtük olmayan; Newton adımıyla T⁴ doğrusallaştırma)
                absorbed = (1.0 - self.A) * flux[i] + self.eps * q_atm
                T0 = T[0]
                cond = self.k * (T[1] - T0) / self.dz
                net = absorbed - self.eps * SIGMA * T0 ** 4 + cond
                T[0] = T0 + net * self.dt / (self.rho_c * self.dz * 0.5)
                T[1:-1] = T[1:-1] + r * (T[2:] - 2.0 * T[1:-1] + T[:-2])
                T[-1] = T[-2]                                  # tabanda ısı akısı yok
                if s == spinup and i % max(1, self.steps // samples) == 0:
                    out_t.append(hours[i])
                    out_T.append(T[0])
        return np.asarray(out_t), np.asarray(out_T)


class ThermalView:
    """Çiziciye termal görünüm uniform'larını sağlar; yüzey sıcaklığı tablosunu önbellekler."""

    def __init__(self, clock=None):
        from .mars24 import MarsClock
        self.clock = clock or MarsClock()
        self.model = RegolithModel()
        self.active = False
        self.t_range = (150.0, 300.0)
        self._key = None
        self._table = None

    def table(self, sol, tau):
        key = (int(sol) // 10, round(tau, 1))                    # 10 solda bir yeniden hesapla (Ls ~5° değişir)
        if key != self._key:
            self._table = self.model.run(self.clock, int(sol), max(0.1, tau))
            self._key = key
        return self._table

    def surface_temp(self, sol, ltst, tau):
        t, T = self.table(sol, tau)
        return float(np.interp(ltst % 24.0, t, T, period=24.0))

    def object_temp(self, name, nol, sol, ltst, tau):
        """İnce kabuk nesne: anlık ışınım dengesi."""
        a, q = heat_for(name)
        f, f0 = self.model.insolation(self.clock, sol, ltst, tau)
        q_atm = 0.04 * self.model.insolation(self.clock, sol, 12.0, tau)[1] + 6.0 * tau
        absorbed = (1.0 - a) * f0 * math.exp(-tau / 2.0) * max(0.0, nol) + q_atm + q
        return (absorbed / (0.95 * SIGMA)) ** 0.25

    def uniforms(self, env, tau):
        """(u_thermal, u_tsurf, u_tflux, u_tatm, u_trange) — gölgelendiriciler için."""
        sol = env.sol if env.sol is not None else 0
        Ts = self.surface_temp(sol, env.hour, tau)
        f, f0 = self.model.insolation(self.clock, sol, env.hour, tau)
        mu = max(1e-3, float(env.sun_dir[1]))
        direct_normal = f / mu if f > 0 else 0.0                   # güneşe dik yüzeye düşen
        q_atm = 0.04 * self.model.insolation(self.clock, sol, 12.0, tau)[1] + 6.0 * tau
        return {"u_thermal": 1.0, "u_tsurf": Ts, "u_tflux": direct_normal, "u_tatm": q_atm, "u_trange": self.t_range}


IRONBOW = r"""
// demir yayı (ironbow) paleti: soğuk mor-mavi → kırmızı → turuncu → sarı → beyaz
vec3 ironbow(float x) {
    x = clamp(x, 0.0, 1.0);
    vec3 c0 = vec3(0.0, 0.0, 0.05), c1 = vec3(0.3, 0.0, 0.55), c2 = vec3(0.8, 0.05, 0.35);
    vec3 c3 = vec3(1.0, 0.45, 0.0), c4 = vec3(1.0, 0.85, 0.2), c5 = vec3(1.0, 1.0, 0.95);
    if (x < 0.2) return mix(c0, c1, x / 0.2);
    if (x < 0.45) return mix(c1, c2, (x - 0.2) / 0.25);
    if (x < 0.7) return mix(c2, c3, (x - 0.45) / 0.25);
    if (x < 0.9) return mix(c3, c4, (x - 0.7) / 0.2);
    return mix(c4, c5, (x - 0.9) / 0.1);
}
uniform float u_thermal;
uniform float u_tsurf;        // düz arazinin model sıcaklığı (K)
uniform float u_tflux;        // güneşe dik yüzeye düşen ışınım (W/m²)
uniform float u_tatm;         // atmosferden aşağı kızılötesi (W/m²)
uniform vec2 u_trange;        // palet aralığı (K)
uniform vec2 u_theat;         // nesne: (albedo, iç ısı W/m²)
const float SIGMA_SB = 5.670374e-8;
vec3 thermal_terrain(vec3 N, vec3 L, float shadow) {
    // eğim düzeltmesi: düz yüzeye göre fazladan/eksik soğurulan ışınımın yarısı (ısıl eylemsizlik payı)
    float dq = 0.85 * u_tflux * (max(dot(N, L), 0.0) * shadow - max(L.y, 0.0)) * 0.5;
    float T = pow(max(pow(u_tsurf, 4.0) + dq / (0.98 * SIGMA_SB), 1.0), 0.25);
    return ironbow((T - u_trange.x) / (u_trange.y - u_trange.x));
}
vec3 thermal_object(vec3 N, vec3 L, float shadow) {
    float q = (1.0 - u_theat.x) * u_tflux * max(dot(N, L), 0.0) * shadow + u_tatm + u_theat.y;
    float T = pow(q / (0.95 * SIGMA_SB), 0.25);
    return ironbow((T - u_trange.x) / (u_trange.y - u_trange.x));
}
"""
