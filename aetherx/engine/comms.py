# -*- coding: utf-8 -*-
"""
DÜNYA İLE İLETİŞİM — ışık gecikmesi, doğrudan bağlantı (DTE) penceresi, güneş kavuşumu kesintisi
Gerçek geometri (astro.py'nin Standish yörünge elemanlarıyla):
  * Tek yön ışık süresi = Dünya–Mars uzaklığı / c (c = 299 792,458 km/s). Mars en yakınken (~0,37 AB) ~3 dk,
    kavuşumda (~2,67 AB) ~22 dk. Komut → yanıt en az bunun iki katı sürer; Mars'taki araçlar bu yüzden kendi başına
    karar verir (Perseverance AutoNav).
  * DTE penceresi: Dünya koloninin ufkunun üstündeyken yüksek kazançlı antenle doğrudan X-bant bağlantı kurulabilir.
    [En düşük yükseklik 10° VARSAYIM — ufuk yakınında arazi ve atmosfer kaybı.] Diğer zamanlarda veriler yörünge
    aracıyla aktarılır (MRO, MAVEN, TGO); yörünge geçişleri bu modelde YOK.
  * Güneş kavuşumu: Dünya'dan bakınca Mars Güneş'e çok yaklaştığında güneş koronası radyo sinyalini bozar. NASA,
    Güneş–Dünya–Mars açısı ~2°'nin altına inince Mars araçlarına komut göndermeyi durdurur (yaklaşık iki hafta,
    her ~26 ayda bir — 2019, 2021, 2023 kavuşumları). Bu açı burada hesaplanır.
  * Bağıl veri hızı: serbest uzay yol kaybı 1/d² → hız ∝ (d_ref/d)²; d_ref = 1 AB'de 1 kabul edilir (mutlak hız
    verilmez — anten ve güç bütçesi oyunda modellenmedi).
Olay: "comms.window" (open: True/False) — pencere açılıp kapanınca; "comms.blackout" (on) — kavuşum.
Konsol: `comms` (gecikme, Dünya'nın yeri, pencere durumu, sonraki pencere, sonraki kavuşum).
"""
import math

import numpy as np

from .astro import AU_KM, helio_ecliptic

C_KM_S = 299792.458
MIN_ELEV = 10.0
CONJ_DEG = 2.0


def light_time_s(dist_au):
    return dist_au * AU_KM / C_KM_S


def sep_angle(T):
    """Güneş–Dünya–Mars açısı (derece), Dünya'dan bakışla. T: J2000'den Jülyen yüzyılı."""
    e = helio_ecliptic("earth", T)
    m = helio_ecliptic("mars", T)
    a = -e
    b = m - e
    c = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def earth_mars_au(T):
    return float(np.linalg.norm(helio_ecliptic("mars", T) - helio_ecliptic("earth", T)))


def relative_rate(dist_au):
    return 1.0 / max(dist_au, 1e-3) ** 2


def next_conjunction(dtj, horizon_days=900, step=1.0):
    """dtj'den sonra ilk kavuşum kesintisinin (başlangıç, bitiş, en küçük açı) — gün cinsinden dtj; yoksa None."""
    t = dtj
    inside = sep_angle(t / 36525.0) < CONJ_DEG
    if inside:                                   # zaten içindeyse: bitişi bul
        start = t
        while sep_angle(t / 36525.0) < CONJ_DEG and t < dtj + horizon_days:
            t += step
        return start, t, min(sep_angle(x / 36525.0) for x in np.arange(start, t + step, step))
    while t < dtj + horizon_days:
        t += step
        if sep_angle(t / 36525.0) < CONJ_DEG:
            start = t
            while sep_angle(t / 36525.0) < CONJ_DEG:
                t += step
            return start, t, min(sep_angle(x / 36525.0) for x in np.arange(start, t + step, step))
    return None


class Comms:
    def __init__(self):
        self.dist_au = 1.5
        self.delay = light_time_s(1.5)
        self.sep = 40.0
        self.earth_alt = -90.0
        self.window = False
        self.blackout = False
        self.on_window = None            # geri çağırma(açık mı)
        self.on_blackout = None          # geri çağırma(kesinti var mı)
        self._first = True

    def update(self, clock, astro):
        """Her güncellemede: env.clock (dtj) ve env.astro (MarsSky) okunur."""
        dtj = getattr(clock, "dtj", None)
        if dtj is None:
            return self
        T = dtj / 36525.0
        self.dist_au = earth_mars_au(T)
        self.delay = light_time_s(self.dist_au)
        self.sep = sep_angle(T)
        self.earth_alt = float(astro.bodies["earth"].alt)
        win = self.earth_alt > MIN_ELEV and not self.sep < CONJ_DEG
        bo = self.sep < CONJ_DEG
        if self._first:
            self.window, self.blackout, self._first = win, bo, False
            return self
        if win != self.window:
            self.window = win
            if self.on_window:
                self.on_window(win)
        if bo != self.blackout:
            self.blackout = bo
            if self.on_blackout:
                self.on_blackout(bo)
        return self

    def next_window(self, clock, sol, ltst, astro_cls, lat, max_hours=48.0, step_h=0.25):
        """Sonraki DTE pencere açılışı (sol, ltst) — ayrı bir saat/gök örneğiyle ileri tarama."""
        ck = type(clock)(clock.lat, clock.lon_e)
        ck.msd0 = clock.msd0
        sky = astro_cls(lat)
        h = 0.0
        prev = None
        while h <= max_hours:
            t = ltst + h
            s, l = sol + int(t // 24.0), t % 24.0
            ck.at(s, l)
            sky.update(ck, l)
            up = sky.bodies["earth"].alt > MIN_ELEV
            if prev is False and up:
                return s, l
            prev = up
            h += step_h
        return None

    def describe(self):
        m, s = divmod(int(round(self.delay)), 60)
        st = ("KAVUŞUM KESİNTİSİ" if self.blackout else
              ("DTE penceresi açık" if self.window else "DTE kapalı — yörünge aracı aktarımı"))
        return (f"Dünya {self.dist_au:.3f} AB · tek yön gecikme {m} dk {s:02d} sn (gidiş-dönüş {2 * self.delay / 60:.1f} dk)"
                f" · Güneş–Dünya–Mars {self.sep:.1f}° · Dünya yüksekliği {self.earth_alt:+.1f}° · {st}"
                f" · bağıl veri hızı ×{relative_rate(self.dist_au):.2f} (1 AB'ye göre)")
