# -*- coding: utf-8 -*-
"""
MARS DEPREMLERİ (marsquake) — InSight SEIS istatistiklerine dayalı olay üretici ve sismometre kaydı
Gözlem dayanağı (NASA InSight, 2018–2022):
  * SEIS 4 yılda 1319 marsquake kaydetti; en büyüğü S1222a, Mw 4,7 (4 Mayıs 2022). Çoğu kaynak Cerberus Fossae
    bölgesinde (InSight'a ~1600 km). Büyüklük dağılımı Gutenberg–Richter biçimli, b ≈ 1 civarı (Knapmeyer vd. 2023).
  * Dalga hızları (InSight sonuçları, yaklaşık): kabuk/manto yolu için P ≈ 7,5 km/s, S ≈ 4,2 km/s
    → 1600 km'de S–P farkı ≈ 170 sn (S0173a gibi olaylarda gözlenen mertebe).
Model:
  * Gutenberg–Richter: log₁₀ N(≥M) = a − b·M, b = 1,0; a, Mars yılında M ≥ 3 için ~6 olay verecek biçimde
    seçildi [InSight kataloğunun kaba ölçeği — oynanış için oyun zamanında hızlandırılmaz, gerçek orandır].
  * Kaynak: %70 Cerberus Fossae yönünde (Jezero'dan uzaklık ~3500–4200 km; koloni Jezero'da), %30 rastgele
    1000–5000 km. Derinlik 20–50 km.
  * Yer sarsıntısı (tepe yer hızı, PGV): log₁₀ PGV[m/s] = 0,9·M − 1,7·log₁₀ R[km] − 3,0
    [Dünya kabuğu için tipik ölçekleme biçiminin yaklaşığı; Mars için doğrulanmış bağıntı DEĞİLDİR]. Sonuç: uzak
    olaylar insanın hissedemeyeceği kadar küçüktür (gerçekte de öyle) — yalnız sismometre görür. Kamera sarsıntısı
    yalnız PGV > 1 mm/s (insanın hissetme eşiği mertebesi) olursa uygulanır.
Konsol: `seismo` (son olaylar: büyüklük, uzaklık, P/S varış, PGV), `seismo test M km` (elle olay).
"""
import math

import numpy as np

VP, VS = 7.5, 4.2               # km/s
B_VALUE = 1.0
EVENTS_M3_PER_YEAR = 6.0
MARS_YEAR_SOLS = 668.6
CERBERUS_DIST = (3500.0, 4200.0)
FELT_PGV = 1e-3                 # m/s


def gr_rate(M, b=B_VALUE, n3=EVENTS_M3_PER_YEAR):
    """M ve üstü olay sayısı / Mars yılı."""
    return n3 * 10 ** (-b * (M - 3.0))


def sample_magnitude(rng, m_min=2.0, b=B_VALUE, m_max=5.5):
    """Kesik Gutenberg–Richter'den büyüklük (ters dönüşüm)."""
    beta = b * math.log(10)
    u = rng.random()
    c = 1.0 - math.exp(-beta * (m_max - m_min))
    return m_min - math.log(1.0 - u * c) / beta


def pgv(M, dist_km):
    return 10 ** (0.9 * M - 1.7 * math.log10(max(dist_km, 1.0)) - 3.0)


class Quake:
    __slots__ = ("sol", "hour", "mag", "dist", "depth", "source", "t_p", "t_s", "pgv", "felt")

    def __init__(self, sol, hour, mag, dist, depth, source):
        self.sol, self.hour, self.mag, self.dist, self.depth, self.source = sol, hour, mag, dist, depth, source
        r = math.hypot(dist, depth)
        self.t_p = r / VP
        self.t_s = r / VS
        self.pgv = pgv(mag, r)
        self.felt = self.pgv > FELT_PGV

    @property
    def s_minus_p(self):
        return self.t_s - self.t_p

    def describe(self):
        return (f"sol {self.sol} {self.hour:05.2f} · Mw {self.mag:.1f} · {self.source} · {self.dist:.0f} km · "
                f"S−P {self.s_minus_p:.0f} sn · PGV {self.pgv * 1000:.3g} mm/s" + (" · HİSSEDİLDİ" if self.felt else ""))


class Seismometer:
    """Oyun zamanında olay üretir; S dalgası varınca (hissedilirse) sarsıntı ve olay yayınlar."""

    def __init__(self, rng=None, m_min=2.0):
        self.rng = rng or np.random.default_rng(23)
        self.m_min = m_min
        self.log = []
        self.pending = []               # (kalan sn, Quake) — dalga yolda
        self.on_quake = None            # geri çağırma(quake) — S dalgası geldiğinde
        self.enabled = True
        self.shake = 0.0

    def rate_per_sol(self):
        return gr_rate(self.m_min) / MARS_YEAR_SOLS

    def make(self, sol, hour, mag=None, dist=None):
        rng = self.rng
        if dist is None:
            if rng.random() < 0.7:
                dist, src = float(rng.uniform(*CERBERUS_DIST)), "Cerberus Fossae"
            else:
                dist, src = float(rng.uniform(1000.0, 5000.0)), "bilinmeyen kaynak"
        else:
            src = "elle"
        m = sample_magnitude(rng, self.m_min) if mag is None else float(mag)
        return Quake(sol, hour, m, dist, float(rng.uniform(20.0, 50.0)), src)

    def trigger(self, q, real_delay=True):
        self.pending.append((q.t_s if real_delay else 0.0, q))
        return q

    def update(self, dt, game_hours, sol, hour):
        """dt: gerçek sn (dalga yolculuğu), game_hours: geçen oyun saati (olay oluşumu)."""
        if not self.enabled:
            return []
        lam = self.rate_per_sol() * game_hours / 24.66        # 1 sol = 24,66 saat
        if lam > 0 and self.rng.random() < 1.0 - math.exp(-lam):
            self.trigger(self.make(sol, hour))
        arrived = []
        keep = []
        for t, q in self.pending:
            t -= dt
            if t <= 0.0:
                arrived.append(q)
            else:
                keep.append((t, q))
        self.pending = keep
        for q in arrived:
            self.log.append(q)
            self.log = self.log[-30:]
            if q.felt:
                self.shake = min(1.2, 0.15 + 40.0 * q.pgv)
            if self.on_quake:
                self.on_quake(q)
        self.shake = max(0.0, self.shake - dt * 0.5)
        return arrived

    def trace(self, q, seconds=400.0, rate=10.0):
        """Sentetik sismogram (görsel/test): P ve S varışında sönümlü sinüs paketleri + gürültü (m/s)."""
        t = np.arange(0.0, seconds, 1.0 / rate)
        rng = np.random.default_rng(int(q.mag * 100 + q.dist))
        noise = rng.normal(0.0, q.pgv * 0.02 + 1e-10, t.size)

        def packet(t0, amp, f):
            x = np.clip(t - t0, 0.0, None)
            return amp * np.exp(-x / 40.0) * np.sin(2 * math.pi * f * x) * (t >= t0)

        return t, noise + packet(q.t_p, q.pgv * 0.35, 1.2) + packet(q.t_s, q.pgv, 0.6)

    def plot(self, q, path, size=(900, 260)):
        """Sentetik sismogramı PNG olarak çizer: zaman ekseni, P ve S varış işaretleri. Döndürür: dosya yolu."""
        import os
        import pygame
        t, y = self.trace(q, seconds=max(60.0, q.t_s * 1.25))
        w, h = size
        surf = pygame.Surface(size)
        surf.fill((14, 12, 16))
        amp = float(np.abs(y).max()) or 1.0
        xs = (t / t[-1] * (w - 20) + 10).astype(int)
        ys = (h / 2 - y / amp * (h / 2 - 20)).astype(int)
        pygame.draw.line(surf, (60, 56, 64), (10, h // 2), (w - 10, h // 2))
        for tm, col in ((q.t_p, (90, 170, 255)), (q.t_s, (255, 150, 70))):
            x = int(tm / t[-1] * (w - 20) + 10)
            pygame.draw.line(surf, col, (x, 8), (x, h - 8), 2)
        pygame.draw.lines(surf, (225, 220, 210), False, list(zip(xs.tolist(), ys.tolist())), 1)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        pygame.image.save(surf, path)
        return path
