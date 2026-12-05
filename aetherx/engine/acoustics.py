# -*- coding: utf-8 -*-
"""
MARS AKUSTİĞİ — ses hızı, ses gecikmesi, hareketli kaynakta "gecikmeli zaman" (retarded time), empedans farkı
Ölçüm dayanağı: Perseverance SuperCam mikrofonu (Maurice vd. 2022, Nature 605): Jezero'da ses hızı ~240 m/s;
~240 Hz üstündeki sesler ~250 m/s ile yayılır (CO₂ moleküllerinin titreşim gevşemesi — Güneş sistemindeki tek
"iki ses hızlı" ortam). Ingenuity'nin pervane sesi ve SuperCam lazer çıtırtıları bu farkı ölçmede kullanıldı.
Fizik:
  * İdeal gaz ses hızı c = √(γ·R·T / M). Mars: M = 43,34 g/mol (CO₂ %95 + N₂ + Ar), γ ≈ 1,29 (soğuk CO₂),
    T = 240 K → c ≈ 244 m/s (ölçümle uyumlu). Sıcaklığa göre hesaplanır (gündüz/gece farkı birkaç m/s).
  * Empedans: aynı akustik güç Mars'ta çok daha düşük basınç genliği üretir. Z = ρ·c; Mars (ρ ≈ 0,020 kg/m³,
    c ≈ 240) Z ≈ 4,8, Dünya (1,2 × 343) Z ≈ 412 → basınç oranı √(Z_M/Z_D) ≈ 0,108 → ≈ −19 dB
    ("Mars'ta sesler ~20 dB daha sessiz" bulgusuyla uyumlu).
  * Küresel yayılma: basınç ∝ 1/r.
  * Hareketli kaynak: dinleyicinin ŞİMDİ duyduğu ses, kaynağın t_e anındaki konumundan çıkmıştır:
        t − t_e = |x_dinleyici − x_kaynak(t_e)| / c        (ikiye bölmeyle çözülür; sesten hızlı kaynakta
                                                                   birden çok çözüm olabilir, en geç olanı bulunur)
    Roket kalkışında: 1 km'deki gözlemci kalkışı ~4 sn sonra duyar ve roket ses hızını aşınca (Mars'ta ~240 m/s —
    Dünya'dakinden daha erken) duyulan ses kaynağın çok gerisinde kalır.
Modellenmeyen: frekansa bağlı soğurma (Mars'ta yüksek frekanslar Dünya'dakinden çok daha hızlı sönümlenir; ölçülen
katsayılar burada kullanılmadı — oyunun ses örnekleri süzülmez). Empedans farkı ses düzeyine UYGULANMAZ (oynanış
için); yalnız konsol/belgede raporlanır.
"""
import bisect
import math

R_GAS = 8.314462618
M_MARS = 0.04334
GAMMA_MARS = 1.29
RHO_MARS = 0.020
C_LOW, C_HIGH = 240.0, 250.0           # Maurice vd. 2022 (alt/üst frekans bandı)
C_EARTH, RHO_EARTH = 343.0, 1.204


def speed_of_sound(T=240.0, M=M_MARS, gamma=GAMMA_MARS):
    return math.sqrt(gamma * R_GAS * T / M)


def impedance_db(rho=RHO_MARS, c=C_LOW):
    """Aynı akustik güçte Mars/Dünya basınç düzeyi farkı (dB)."""
    return 10.0 * math.log10((rho * c) / (RHO_EARTH * C_EARTH))


def spreading_gain(r, r_ref=1.0):
    return r_ref / max(r, r_ref)


class Propagation:
    """Gecikmeli çalma kuyruğu (gerçek saniye)."""

    def __init__(self, c=C_LOW):
        self.c = c
        self.queue = []                  # (kalan sn, işlev)

    def delay(self, dist):
        return max(0.0, dist) / self.c

    def schedule(self, dist, fn):
        d = self.delay(dist)
        if d <= 0.03:
            fn()
            return 0.0
        self.queue.append([d, fn])
        return d

    def update(self, dt):
        due = []
        for item in self.queue:
            item[0] -= dt
            if item[0] <= 0.0:
                due.append(item)
        if due:
            self.queue = [q for q in self.queue if q[0] > 0.0]
            for _t, fn in due:
                fn()
        return len(due)

    def clear(self):
        self.queue = []


class RetardedSource:
    """Konum geçmişi tutulan hareketli kaynak (ör. roket). record(t, (x, y, z)); heard(t, dinleyici) →
    (yayın anı t_e, uzaklık) ya da ses henüz ulaşmadıysa None."""

    def __init__(self, c=C_LOW, keep=600.0):
        self.c = c
        self.keep = keep
        self.ts = []
        self.ps = []

    def reset(self):
        self.ts, self.ps = [], []

    def record(self, t, pos):
        if self.ts and t <= self.ts[-1]:
            if t < self.ts[-1] - 1e-9:           # zaman geri gitti (yeniden kalkış): geçmişi sil
                self.reset()
            else:
                self.ps[-1] = tuple(pos)
                return
        self.ts.append(float(t))
        self.ps.append(tuple(float(v) for v in pos))
        while self.ts and self.ts[0] < t - self.keep:
            self.ts.pop(0)
            self.ps.pop(0)

    def pos_at(self, t):
        ts = self.ts
        if not ts:
            return None
        if t <= ts[0]:
            return self.ps[0]
        if t >= ts[-1]:
            return self.ps[-1]
        i = bisect.bisect_right(ts, t)
        a, b = ts[i - 1], ts[i]
        f = (t - a) / (b - a) if b > a else 0.0
        pa, pb = self.ps[i - 1], self.ps[i]
        return tuple(pa[k] + (pb[k] - pa[k]) * f for k in range(3))

    def _dist(self, t, listener):
        p = self.pos_at(t)
        return math.sqrt(sum((p[k] - listener[k]) ** 2 for k in range(3)))

    def heard(self, t, listener):
        if not self.ts:
            return None
        t0 = self.ts[0]

        def g(te):                                    # > 0: o anda çıkan ses şimdiye dek ulaştı
            return (t - te) - self._dist(te, listener) / self.c

        if g(t0) < 0.0:
            return None                               # ilk kaydın sesi bile henüz ulaşmadı
        lo, hi = t0, t
        if g(hi) >= 0.0:
            return hi, self._dist(hi, listener)
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            if g(mid) >= 0.0:
                lo = mid
            else:
                hi = mid
        return lo, self._dist(lo, listener)


def describe(T=240.0):
    c = speed_of_sound(T)
    return (f"ses hızı {c:.0f} m/s ({T:.0f} K; ölçülen {C_LOW:.0f}/{C_HIGH:.0f} m/s, alt/üst bant) · Dünya {C_EARTH:.0f} m/s"
            f" · aynı güçte ses düzeyi {impedance_db(RHO_MARS, c):+.1f} dB · 1 km'de gecikme {1000.0 / c:.1f} sn")
