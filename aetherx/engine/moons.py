# -*- coding: utf-8 -*-
"""
PHOBOS VE DEIMOS — gerçek yörünge geometrisiyle gökteki yerleri, evreleri, Mars gölgesine girmeleri ve Güneş geçişleri

Veriler (NASA/JPL "Planetary Satellite Mean Elements" ve NASA Mars Fact Sheet):
  Phobos: yarı büyük eksen 9.376 km, yıldız dolanımı 0,31891 gün (7,654 sa), eğim 1,08°, ortalama çap ~22,2 km,
          geometrik albedo 0,071 — Mars yüzeyinden 6.000 km'ye yakın; gökte BATIDAN doğar, günde ~2 kez geçer.
  Deimos: 23.458 km, 1,26244 gün (30,30 sa), eğim 1,79°, ortalama çap ~12,4 km, albedo 0,068.
  Mars: ekvator yarıçapı 3.396,2 km (ortalama 3.389,5), yıldız günü 24,6229 sa, sol 24,6597 sa, yıl 686,98 gün.

Yöntem (küresel astronomi, düzlem dışı eğimin düğüm doğrultusu sabit tutularak):
  * Mars merkezli eylemsiz çerçeve: z = Mars dönme ekseni. Güneş yönü (δs = güneş-altı enlemi Mars24'ten, boylam ψs).
  * Gözlemcinin eylemsiz boylamı φ = ψs + (LTST − 12)·15° (yerel güneş saati tanımı).
  * Uydu: dairesel yörünge, açı θ = θ₀ + 2π·t/P, x ekseni çevresinde i kadar eğik.
  * Topo-merkezli vektör = uydu − gözlemci (Mars yarıçapı kadar yüzeyde) → doğu/kuzey/yukarı → oyun dünyası
    (doğu +X, yukarı +Y, kuzey −Z; mars24.MarsClock.sun_vector ile aynı).
  * Açısal yarıçap = ½·çap / uzaklık; evre: küre gölgelemesi gölgelendiricide (güneş yönüyle).
  * Mars gölgesi: uydu Güneş'in karşı yanında ve gölge silindiri içindeyse (|m⊥| < R) güneş ışığı almaz — Phobos
    ekinoks dönemlerinde neredeyse her yörüngede tutulur (gerçek gözlem: Curiosity/Perseverance).
  * Güneş geçişi (transit): iki diskin örtüşme alanı / Güneş diski alanı kadar güneş ışığı azalır. Perseverance
    2 Nisan 2022'de Phobos'un ~40 sn süren geçişini filme aldı; Phobos Güneş'i hiçbir zaman tam örtmez.
Sınırlar (dürüstçe): θ₀ başlangıç açıları gerçek efemeriden değil, sabit seçilmiştir (oyun başlangıcı 2026-12-05'e
bağlı gerçek konum değildir); yörünge dairesel kabul edilir (Phobos e = 0,015); düğüm devinimi yoktur.
Ekranda okunabilsin diye diskler `DISPLAY_SCALE` kadar büyütülerek çizilir (gerçek Phobos ~0,2°, Deimos ~0,03°).
"""
import math

import numpy as np

F32 = np.float32
R_MARS = 3389.5
SIDEREAL_DAY_H = 24.6229
SOL_H = 24.6597
YEAR_H = 686.98 * 24.0
SUN_RADIUS_KM = 696000.0
AU_KM = 1.495978707e8
DISPLAY_SCALE = 2.5

MOONS = {
    "phobos": {"a": 9376.0, "P": 0.31891 * 24.0, "i": 1.08, "d": 22.2, "albedo": 0.071, "theta0": 0.4,
               "color": (0.62, 0.55, 0.48)},
    "deimos": {"a": 23458.0, "P": 1.26244 * 24.0, "i": 1.79, "d": 12.4, "albedo": 0.068, "theta0": 2.1,
               "color": (0.66, 0.6, 0.52)},
}


def disc_overlap(r1, r2, d):
    """İki dairenin kesişim alanı (yarıçaplar r1, r2; merkezler arası d) — standart mercek alanı formülü."""
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    a = r1 * r1 * math.acos(max(-1.0, min(1.0, (d * d + r1 * r1 - r2 * r2) / (2 * d * r1))))
    b = r2 * r2 * math.acos(max(-1.0, min(1.0, (d * d + r2 * r2 - r1 * r1) / (2 * d * r2))))
    c = 0.5 * math.sqrt(max(0.0, (-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2)))
    return a + b - c


class MoonState:
    __slots__ = ("name", "dir", "dist", "radius", "alt", "az", "lit", "transit", "phase")

    def __init__(self, name):
        self.name = name
        self.dir = np.array((0.0, -1.0, 0.0), F32)
        self.dist = 1.0
        self.radius = 0.0
        self.alt = -90.0
        self.az = 0.0
        self.lit = 1.0
        self.transit = 0.0
        self.phase = 1.0


class MoonSky:
    """Gözlemci (enlem) için iki uydunun anlık durumu."""

    def __init__(self, lat=18.38):
        self.lat = math.radians(lat)
        self.state = {k: MoonState(k) for k in MOONS}
        self.sun_loss = 0.0                  # Güneş geçişinin kestiği ışık oranı (0..1)

    # ------------------------------------------------------------ çerçeveler
    @staticmethod
    def elapsed_hours(sol, ltst):
        """Oyun başlangıcından (sol 0, LTST 0) geçen Dünya saati."""
        return (sol + ltst / 24.0) * SOL_H

    def _frame(self, t_h, ltst):
        """Gözlemcinin eylemsiz konumu ve yerel doğu/kuzey/yukarı eksenleri (dizi girdiye uyumlu)."""
        psi_s = 2 * math.pi * t_h / YEAR_H
        phi = psi_s + (np.asarray(ltst, dtype=float) - 12.0) / 24.0 * 2 * math.pi
        cl, sl = math.cos(self.lat), math.sin(self.lat)
        cp, sp = np.cos(phi), np.sin(phi)
        up = np.stack([cl * cp, cl * sp, np.full_like(cp, sl)], -1)
        east = np.stack([-sp, cp, np.zeros_like(cp)], -1)
        north = np.stack([-sl * cp, -sl * sp, np.full_like(cp, cl)], -1)
        return psi_s, up, east, north

    @staticmethod
    def sun_inertial(psi_s, dec_deg):
        d = math.radians(dec_deg)
        return np.array((math.cos(d) * math.cos(psi_s), math.cos(d) * math.sin(psi_s), math.sin(d)))

    @staticmethod
    def moon_inertial(m, t_h):
        th = m["theta0"] + 2 * math.pi * np.asarray(t_h, dtype=float) / m["P"]
        i = math.radians(m["i"])
        x, y = np.cos(th), np.sin(th)
        return np.stack([x, y * math.cos(i), y * math.sin(i)], -1) * m["a"]

    @staticmethod
    def to_world(v, east, north, up):
        e = np.sum(v * east, -1)
        n = np.sum(v * north, -1)
        u = np.sum(v * up, -1)
        return np.stack([e, u, -n], -1)

    # ------------------------------------------------------------ anlık
    def update(self, sol, ltst, dec_deg=0.0, r_au=1.52):
        t_h = self.elapsed_hours(sol, ltst)
        psi_s, up, east, north = self._frame(t_h, ltst)
        obs = up * R_MARS
        sun_i = self.sun_inertial(psi_s, dec_deg)
        sun_w = self.to_world(sun_i, east, north, up)
        sun_r = SUN_RADIUS_KM / (r_au * AU_KM)
        self.sun_loss = 0.0
        for name, m in MOONS.items():
            st = self.state[name]
            mi = self.moon_inertial(m, t_h)
            topo = mi - obs
            dist = float(np.linalg.norm(topo))
            w = self.to_world(topo / dist, east, north, up)
            st.dir = w.astype(F32)
            st.dist = dist
            st.radius = 0.5 * m["d"] / dist
            st.alt = math.degrees(math.asin(max(-1.0, min(1.0, float(w[1])))))
            st.az = math.degrees(math.atan2(float(w[0]), float(-w[2]))) % 360.0
            # Mars gölgesi (silindir yaklaşımı; yarı gölge payı ~%3)
            along = float(np.dot(mi, sun_i))
            perp = float(np.linalg.norm(mi - along * sun_i))
            st.lit = 1.0 if along > 0 else float(np.clip((perp - R_MARS * 0.97) / (R_MARS * 0.06), 0.0, 1.0))
            # evre: Güneş–uydu–gözlemci açısı
            to_sun = sun_i * 2.28e8 - mi
            cos_ph = float(np.dot(to_sun / np.linalg.norm(to_sun), -topo / dist))
            st.phase = 0.5 * (1.0 + cos_ph)
            # Güneş geçişi
            sep = math.acos(max(-1.0, min(1.0, float(np.dot(w, sun_w)))))
            frac = disc_overlap(sun_r, st.radius, sep) / (math.pi * sun_r * sun_r) if st.alt > -1 else 0.0
            st.transit = frac
            self.sun_loss = max(self.sun_loss, frac)
        return self

    # ------------------------------------------------------------ öngörü
    def next_transit(self, sol, ltst, clock, name="phobos", sols=12, step_s=4.0):
        """Sonraki Güneş geçişini arar (vektörlü). Döndürür: (sol, LTST, süre sn, en çok örtme oranı) ya da None.
        clock: mars24.MarsClock (her sol için güneş-altı enlemi ve uzaklığı)."""
        m = MOONS[name]
        step_h = step_s / 3600.0
        for k in range(sols):
            s = sol + k
            c = clock.at(s, 12.0)
            dec, r_au = c.dec, c.r_au
            start = ltst if k == 0 else 0.0
            n = int((24.0 - start) * SOL_H / step_h / 24.0)
            if n <= 0:
                continue
            lt = start + np.arange(n) * (24.0 / (SOL_H / step_h))
            t_h = self.elapsed_hours(s, lt)
            psi_s = 2 * math.pi * t_h / YEAR_H
            phi = psi_s + (lt - 12.0) / 24.0 * 2 * math.pi
            cl, sl = math.cos(self.lat), math.sin(self.lat)
            up = np.stack([cl * np.cos(phi), cl * np.sin(phi), np.full_like(phi, sl)], -1)
            d = math.radians(dec)
            sun_i = np.stack([math.cos(d) * np.cos(psi_s), math.cos(d) * np.sin(psi_s), np.full_like(psi_s, math.sin(d))], -1)
            mi = self.moon_inertial(m, t_h)
            topo = mi - up * R_MARS
            dist = np.linalg.norm(topo, axis=-1)
            u = topo / dist[:, None]
            sep = np.arccos(np.clip(np.sum(u * sun_i, -1), -1.0, 1.0))
            sun_r = SUN_RADIUS_KM / (r_au * AU_KM)
            hit = (sep < sun_r + 0.5 * m["d"] / dist) & (np.sum(sun_i * up, -1) > 0.0)
            if hit.any():
                idx = np.nonzero(hit)[0]
                first = idx[0]
                run = idx[idx - first == np.arange(len(idx))]       # ilk kesintisiz dizi
                fr = max(disc_overlap(sun_r, 0.5 * m["d"] / float(dist[j]), float(sep[j])) for j in run) / (math.pi * sun_r * sun_r)
                return s, float(lt[first]), len(run) * step_s, fr
        return None
