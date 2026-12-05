# -*- coding: utf-8 -*-
"""
YÜZEY RADYASYONU — galaktik kozmik ışın (GCR) arka planı, güneş parçacık olayları (SPE), kişisel dozimetre
Ölçüm dayanağı:
  * Curiosity RAD, Gale kraterinde (Hassler vd. 2014, Science 343): soğurulan doz 0,210 ± 0,040 mGy/gün,
    eşdeğer doz 0,64 ± 0,12 mSv/gün (Ağustos 2012 – Haziran 2013). → kalite çarpanı ≈ 3,05.
  * Mars yolculuğunda (MSL seyir evresi, Zeitlin vd. 2013, Science 340): 1,84 mSv/gün — karşılaştırma için.
  * Eylül 2017 güneş olayı: RAD yüzeyde ~418 µGy ek doz ölçtü (Hassler vd. 2018, GRL) — yüzeyde ölçülen en büyük
    SPE; arka planın iki günlük toplamı mertebesinde.
  * NASA kariyer sınırı (NASA-STD-3001, 2022): 600 mSv etkin doz (yaş ve cinsiyetten bağımsız).
  * 24. ve 25. güneş çevrimleri arası minimum: Aralık 2019 (NASA/NOAA Güneş Çevrimi Tahmin Paneli).
Model:
  * GCR, güneş etkinliğiyle ters orantılı değişir (güneş rüzgârı kozmik ışınları saptırır):
        D(t) = 0,64 · m(t) / m(t_RAD),  m(t) = 1 + A·cos(2π·(t − t_min)/11 yıl)
    t_RAD = 2013,0 (ölçüm ortası) normalize eder. [A = 0,25 VARSAYIM: Mars yüzeyinde çevrim boyunca doz değişiminin
    kabaca ±%25 olduğu kabul edilir; çevrim periyodu ortalama 11 yıl, gerçek çevrimler 9–14 yıl arasıdır.]
  * SPE: Poisson süreci, oran = 0,003/sol · (1 + 2·etkinlik) [VARSAYIM — RAD'ın yüzeyde gördüğü belirgin olay
    sayısının kaba ölçeği]; toplam doz log-normal (ortanca 0,06 mGy, en çok 1 mGy), ~30 saatlik üstel azalma.
    Kalite çarpanı 1,5 [VARSAYIM — SPE protonları GCR'den daha düşük LET'li].
  * Korunma: habitat içi GCR ×0,5, SPE ×0,2 [VARSAYIM — duvar + çatı regoliti ≈ 20 g/cm²; SPE protonları yumuşak
    tayflı olduğundan çok daha iyi durdurulur, GCR'nin ikincil parçacıkları yüzünden kazanç sınırlıdır].
  * NPC'ler zamanının %70'ini habitatta geçirir [VARSAYIM].
Konsol: `dose` (anlık oran, birikimler, kariyer sınırına kalan), `dose spe` (elle olay — test).
"""
import math

import numpy as np

GCR_RAD = 0.64                 # mSv/gün (Hassler 2014)
GCR_ABS = 0.210                # mGy/gün
CRUISE = 1.84                  # mSv/gün (Zeitlin 2013)
SPE_2017 = 0.418               # mGy (Hassler 2018)
CAREER = 600.0                 # mSv (NASA-STD-3001, 2022)
SOLAR_MIN = 2019.95
CYCLE = 11.0
T_RAD = 2013.0
AMP = 0.25
Q_SPE = 1.5
SHIELD_GCR, SHIELD_SPE = 0.5, 0.2
NPC_INDOOR = 0.7
SOL_HOURS = 24.66              # oyunun sol uzunluğu (saat)
EARTH_DAY_PER_SOL = 1.0275


def year_from_dtj(dtj):
    return 2000.0 + float(dtj) / 365.25


def solar_activity(year):
    """0 (minimum) .. 1 (maksimum) — kosinüs çevrim yaklaşımı."""
    return 0.5 - 0.5 * math.cos(2.0 * math.pi * (year - SOLAR_MIN) / CYCLE)


def _m(year):
    return 1.0 + AMP * math.cos(2.0 * math.pi * (year - SOLAR_MIN) / CYCLE)


def gcr_rate(year):
    """Yüzey GCR eşdeğer doz hızı, mSv/(Dünya günü)."""
    return GCR_RAD * _m(year) / _m(T_RAD)


class SPE:
    __slots__ = ("total", "left", "tau_h", "t_h")

    def __init__(self, total_mgy, tau_h=30.0 / 3.0):
        self.total = total_mgy
        self.left = total_mgy
        self.tau_h = tau_h
        self.t_h = 0.0

    def take(self, hours):
        """Bu süre içinde verilen soğurulan doz (mGy) — üstel azalan akı."""
        d = self.left * (1.0 - math.exp(-hours / self.tau_h))
        self.left -= d
        self.t_h += hours
        return d

    @property
    def done(self):
        return self.left < self.total * 0.01


class Dosimetry:
    def __init__(self, rng=None):
        self.rng = rng or np.random.default_rng(31)
        self.doses = {}                 # ad -> mSv
        self.spe = None
        self.spe_count = 0
        self.year = 2026.0
        self.rate = gcr_rate(self.year)
        self.spe_rate = 0.0             # mSv/gün (dışarıda), etkin olay
        self.on_spe = None              # geri çağırma(toplam mGy)
        self.enabled = True

    def set_time(self, dtj):
        if dtj is not None:
            self.year = year_from_dtj(dtj)
        self.rate = gcr_rate(self.year)

    def trigger_spe(self, total_mgy=None):
        if total_mgy is None:
            total_mgy = float(min(1.0, self.rng.lognormal(math.log(0.06), 0.9)))
        self.spe = SPE(total_mgy)
        self.spe_count += 1
        if self.on_spe:
            self.on_spe(total_mgy)
        return self.spe

    def update(self, game_hours, people):
        """people: {ad: içeride_oran (0..1)}. Oyun saatiyle doz biriktirir."""
        if not self.enabled or game_hours <= 0.0:
            self.spe_rate = 0.0
            return
        days = game_hours / SOL_HOURS * EARTH_DAY_PER_SOL
        act = solar_activity(self.year)
        lam = 0.003 * (1.0 + 2.0 * act) * game_hours / SOL_HOURS
        if self.spe is None and self.rng.random() < 1.0 - math.exp(-lam):
            self.trigger_spe()
        spe_msv = 0.0
        if self.spe is not None:
            spe_msv = self.spe.take(game_hours) * Q_SPE
            if self.spe.done:
                self.spe = None
        self.spe_rate = spe_msv / max(days, 1e-9)
        gcr = self.rate * days
        for name, indoor in people.items():
            f_g = 1.0 - indoor * (1.0 - SHIELD_GCR)
            f_s = 1.0 - indoor * (1.0 - SHIELD_SPE)
            self.doses[name] = self.doses.get(name, 0.0) + gcr * f_g + spe_msv * f_s

    def days_to_limit(self, name, indoor=0.0):
        d = self.doses.get(name, 0.0)
        per_day = self.rate * (1.0 - indoor * (1.0 - SHIELD_GCR))
        return (CAREER - d) / per_day if per_day > 0 else float("inf")

    def describe(self, name="oyuncu", indoor=0.0):
        d = self.doses.get(name, 0.0)
        act = solar_activity(self.year)
        s = (f"{self.year:.1f} · güneş etkinliği %{act * 100:.0f} · GCR {self.rate:.2f} mSv/gün "
             f"(RAD 2012–13: {GCR_RAD}; yolculuk: {CRUISE})")
        if self.spe is not None:
            s += f" · GÜNEŞ OLAYI sürüyor: +{self.spe_rate:.2f} mSv/gün"
        yrs = self.days_to_limit(name, indoor) / 365.25
        s += (f"\n{name}: {d:.2f} mSv (kariyer sınırı {CAREER:.0f} mSv'nin %{d / CAREER * 100:.2f}) · "
              f"bu koşullarda sınıra ~{yrs:.0f} yıl")
        return s
