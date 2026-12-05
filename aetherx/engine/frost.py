# -*- coding: utf-8 -*-
"""
KIRAĞI (su buzu, gerekirse CO₂ buzu) — fiziksel model
Eski hâli bir kuraldı ("gece + açık hava = kırağı"). Şimdi yüzey sıcaklığı ile buhar basıncından hesaplanır:
  * Yüzey sıcaklığı: thermal.RegolithModel (1B ısı iletimi, ısıl eylemsizlik 350) — günlük döngü, mevsim, toz τ.
  * Su buharı: hacimce karışım oranı (VMR) ~150 ppm ortalama; kuzey yazında (Ls ~90–150) kutup başlığının
    süblimleşmesiyle artar. [Yaklaşım: VMR = 150·(1 + 0,6·cos(Ls − 120°)) ppm — gözlenen mevsim döngüsünün
    biçimi (TES/CRISM sütun ölçümleri) ama yerel değer değil.]
  * Yüzey basıncı: Jezero yüksekliğinde (~−2,6 km) ~7 hPa, CO₂ başlık döngüsüyle ±%10 [yaklaşık iki harmonik].
  * Su buzu doyma basıncı: Murphy & Koop (2005), Q. J. R. Meteorol. Soc. 131, denk. 7:
        ln p_buz = 9,550426 − 5723,265/T + 3,53068·ln T − 0,00728332·T   (p: Pa, T: K, 110 K < T < 273 K)
    Kırağı noktası T_f: p_buz(T_f) = p_buhar — ikiye bölme ile çözülür.
  * CO₂ donma noktası: T = 3148 / (23,102 − ln(0,01·P))  (P: Pa) — 610 Pa'da ≈ 148 K (James vd. 1992).
    Jezero enleminde yüzey bu kadar soğumaz; model yine de hesaplar (yüksek enlemli koloni için).
  * Kalınlık: T < T_f iken birikim hızı ∝ (p_buhar − p_buz(T)) (buhar aşağı akar), T > T_f iken süblimleşme
    ∝ (p_buz(T) − p_buhar). Görünür örtü = 1 − e^(−kalınlık/5 µm). Katsayılar Viking 2 gözlemine göre ayarlı:
    soğuk gecede birkaç µm, gün doğumundan ~1–2 saat sonra kaybolur. [Ayarlı parametre, ölçüm değil.]
  * Gölge: güneş görmeyen yüzey, düz yüzeyden ΔT ≈ ½·doğrudan ışınım/(4σT³) daha soğuktur → gölgede kırağı
    daha geç kalkar. İki durum ayrı izlenir: (güneşli, gölgeli) → gölgelendiricide gölge çarpanıyla karışır.
Gözlem dayanağı: Viking Lander 2 (48° K) kışın ince su buzu kırağısı fotoğrafladı; Curiosity/Perseverance
yerlerinde (Gale, Jezero) gece/şafak kırağısı koşullarının oluştuğu modellendi (Martínez vd. 2016).
"""
import math

SIGMA = 5.670374e-8


def p_ice(T):
    """Su buzu doyma basıncı (Pa), Murphy & Koop 2005."""
    T = max(110.0, min(273.15, T))
    return math.exp(9.550426 - 5723.265 / T + 3.53068 * math.log(T) - 0.00728332 * T)


def frost_point(p_vap):
    """p_ice(T) = p_vap olan T (K)."""
    lo, hi = 110.0, 273.15
    if p_vap <= p_ice(lo):
        return lo
    if p_vap >= p_ice(hi):
        return hi
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if p_ice(mid) < p_vap:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def co2_frost_point(p_pa):
    return 3148.0 / (23.102 - math.log(0.01 * p_pa))


def surface_pressure(ls, p0=700.0):
    """Mevsimsel yüzey basıncı (Pa) — CO₂ döngüsü biçimi (Viking/MSL eğrilerine benzer), yaklaşık."""
    a = math.radians(ls)
    return p0 * (1.0 + 0.07 * math.cos(a - math.radians(255.0)) + 0.035 * math.cos(2.0 * (a - math.radians(60.0))))


def water_vmr(ls, base=150e-6):
    return base * (1.0 + 0.6 * math.cos(math.radians(ls - 120.0)))


class FrostLayer:
    __slots__ = ("um", "co2")

    def __init__(self):
        self.um = 0.0          # su buzu kalınlığı (µm)
        self.co2 = 0.0         # CO₂ buzu (µm) — düşük enlemde hep 0

    def cover(self, scale=5.0):
        return 1.0 - math.exp(-(self.um + self.co2) / scale)


class FrostModel:
    """update(game_hours, sol, ltst, tau) — thermal.ThermalView'den yüzey sıcaklığı alır."""

    K_DEP = 4.0              # µm / (Pa·saat) — birikim (buhar sınırlı) [ayar]
    K_SUB = 160.0            # µm / (Pa·saat) — süblimleşme [ayar]
    MAX_UM = 60.0

    def __init__(self, thermal):
        self.thermal = thermal
        self.sun = FrostLayer()
        self.shade = FrostLayer()
        self.T_f = 195.0
        self.T_co2 = 148.0
        self.p_vap = 0.1
        self.T_sun = self.T_shade = 220.0
        self.ls = 0.0
        self.enabled = True

    def _step(self, layer, T, hours):
        ps = p_ice(T)
        if T < self.T_f:
            layer.um += self.K_DEP * (self.p_vap - ps) * hours
        elif layer.um > 0.0:
            layer.um -= self.K_SUB * (ps - self.p_vap) * hours
        layer.um = max(0.0, min(self.MAX_UM, layer.um))
        if T < self.T_co2:
            layer.co2 = min(self.MAX_UM * 10, layer.co2 + 30.0 * (self.T_co2 - T) * hours)
        elif layer.co2 > 0.0:
            layer.co2 = max(0.0, layer.co2 - 80.0 * (T - self.T_co2) * hours)

    def update(self, game_hours, sol, ltst, tau, clock=None):
        if not self.enabled:
            return self
        clock = clock or self.thermal.clock
        c = clock.at(sol, ltst)
        self.ls = c.ls
        P = surface_pressure(c.ls)
        self.p_vap = water_vmr(c.ls) * P
        self.T_f = frost_point(self.p_vap)
        self.T_co2 = co2_frost_point(P)
        Ts = self.thermal.surface_temp(sol, ltst, tau)
        f, _f0 = self.thermal.model.insolation(clock, sol, ltst, tau)
        dT = 0.5 * 0.85 * max(0.0, f) / (4.0 * SIGMA * Ts ** 3) * 0.5     # gölge: doğrudan payın yarısı ısıl gecikmeyle
        self.T_sun, self.T_shade = Ts, Ts - dT
        # sabit adımlarla tümleştir (saat atlamalarında kararlı)
        h = max(0.0, game_hours)
        n = max(1, int(math.ceil(h / 0.1)))
        for _ in range(min(n, 240)):
            self._step(self.sun, self.T_sun, h / n)
            self._step(self.shade, self.T_shade, h / n)
        return self

    def coverage(self):
        """(güneşli, gölgeli) görünür örtü 0..1."""
        return self.sun.cover(), self.shade.cover()

    def describe(self):
        cs, ch = self.coverage()
        return (f"kırağı noktası {self.T_f - 273.15:.1f} °C (buhar {self.p_vap * 1000:.0f} mPa) · yüzey "
                f"{self.T_sun - 273.15:.1f} °C (gölge {self.T_shade - 273.15:.1f}) · örtü %{cs * 100:.0f} / gölgede "
                f"%{ch * 100:.0f}" + (f" · CO₂ buzu {self.sun.co2:.0f} µm" if self.sun.co2 > 0 else ""))


def simulate_night(thermal, sol, tau=0.5, step_h=0.25):
    """Test/araç: bir solu 24 saat ilerletir; [(saat, örtü_güneş, örtü_gölge, T)] döndürür."""
    m = FrostModel(thermal)
    out = []
    t = 12.0
    for _ in range(int(48 / step_h)):                 # iki gün: ilk gün ısınma (kalıcı durum)
        t += step_h
        m.update(step_h, sol + int(t // 24), t % 24.0, tau)
        if t >= 36.0:
            cs, ch = m.coverage()
            out.append((t % 24.0, cs, ch, m.T_sun))
    return m, out
