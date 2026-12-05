# -*- coding: utf-8 -*-
"""
MARS GÖKYÜZÜ ASTRONOMİSİ — gerçek yıldızlar, gezegenler ve Mars'tan görünen Dünya
Yıldızlar artık rastgele değil: parlak yıldızlar gerçek konumlarında (J2000 sağ açıklık/dik açıklık), gök küresi
Mars'ın kendi ekseni etrafında döner (yıldız günü 24 sa 37 dk 22 sn), kutup yönü IAU değerinden.
Gezegenler Kepler yörüngeleriyle hesaplanır; Mars'tan bakınca Dünya sabah/akşam "yıldızı" olarak görünür (≈ −2,5 kadir)
ve yakınında Ay.

Veri kaynakları:
  * Gezegen yörünge öğeleri: E. M. Standish, "Keplerian Elements for Approximate Positions of the Major Planets"
    (JPL SSD, Tablo 1: 1800–2050, J2000 ekliptiği). Doğruluk: iç gezegenlerde ~1′ mertebesi.
  * Mars kutbu ve dönüşü: IAU WGCCRE 2009 — α₀ = 317,68143° − 0,1061°T, δ₀ = 52,88650° − 0,0609°T.
  * Ekliptik eğikliği ε = 23,43928° (J2000).
  * Ay: ortalama öğeler (yörünge 384 400 km, eğiklik 5,145°, düğüm gerilemesi 18,6 yıl) — yalnız Dünya'ya göre
    açısal ayrım için; Ay'ın konumu ±1° kadar yaklaşıktır (pertürbasyonlar yok).
  * Yıldız kataloğu: en parlak ~60 yıldız, J2000 konumları ve V kadirleri (Yale Parlak Yıldız Kataloğu değerleri,
    yuvarlanmış: konumlar ~0,1°, kadirler ~0,05). Yalnız parlak yıldızlar gerçek; sönük arka plan prosedüreldir
    ama o da gök küresiyle birlikte döner. Öz hareket ve presesyon (Mars'ta ~1°/170 yıl) ihmal.
  * Galaktik kuzey kutbu (Samanyolu bandının yönü): α = 192,85948°, δ = 27,12825° (J2000).
Yerel gökyüzü: Mars24'ün yerel gerçek güneş zamanı (LTST) referans alınır — Güneş'in saat açısı LTST'den, diğer
cisimlerinki Mars ekvator çerçevesindeki sağ açıklık farkından. Böylece Güneş ile yıldızlar birbirine göre tutarlıdır;
test: bu çerçevede hesaplanan güneş dik açıklığı Mars24'ün güneş-altı enlemiyle karşılaştırılır.
Parlaklık: gezegenlerde V = H + 5·log₁₀(r·Δ) − 2,5·log₁₀ q(α), q Lambert küresi evre işlevi (yaklaşık).
"""
import math

import numpy as np

F32 = np.float32
OBLIQUITY = 23.43928
MARS_POLE = (317.68143, -0.1061, 52.88650, -0.0609)      # α₀, α̇ (°/yüzyıl), δ₀, δ̇
GAL_POLE = (192.85948, 27.12825)
AU_KM = 149597870.7

# Standish Tablo 1: a (AB), e, I, L, ϖ, Ω  ve yüzyıllık değişimleri
ELEMENTS = {
    "venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),
              (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
             (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
               (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
}
# mutlak kadir H (V(1,0)) — yaklaşık; Satürn halkasız
ABS_MAG = {"venus": -4.40, "earth": -3.99, "jupiter": -9.40, "saturn": -8.88, "moon": 0.21}
PLANET_COLOR = {"venus": (1.0, 0.97, 0.88), "earth": (0.72, 0.84, 1.0), "jupiter": (1.0, 0.93, 0.82),
                "saturn": (1.0, 0.9, 0.7), "moon": (0.95, 0.94, 0.92)}
NAMES_TR = {"venus": "Venüs", "earth": "Dünya", "jupiter": "Jüpiter", "saturn": "Satürn", "moon": "Ay"}

# (ad, α saat, δ derece, V kadir, B−V)
STARS = (
    ("Sirius", 6.7525, -16.716, -1.46, 0.00), ("Canopus", 6.3992, -52.696, -0.74, 0.15),
    ("Rigil Kentaurus", 14.6600, -60.834, -0.27, 0.71), ("Arcturus", 14.2610, 19.182, -0.05, 1.23),
    ("Vega", 18.6156, 38.784, 0.03, 0.00), ("Capella", 5.2782, 45.998, 0.08, 0.80),
    ("Rigel", 5.2423, -8.202, 0.13, -0.03), ("Procyon", 7.6550, 5.225, 0.34, 0.42),
    ("Achernar", 1.6286, -57.237, 0.46, -0.16), ("Betelgeuse", 5.9195, 7.407, 0.50, 1.85),
    ("Hadar", 14.0637, -60.373, 0.61, -0.23), ("Altair", 19.8464, 8.868, 0.76, 0.22),
    ("Acrux", 12.4433, -63.099, 0.76, -0.24), ("Aldebaran", 4.5987, 16.509, 0.86, 1.54),
    ("Antares", 16.4901, -26.432, 0.96, 1.83), ("Spica", 13.4199, -11.161, 0.97, -0.23),
    ("Pollux", 7.7553, 28.026, 1.14, 1.00), ("Fomalhaut", 22.9608, -29.622, 1.16, 0.09),
    ("Deneb", 20.6905, 45.280, 1.25, 0.09), ("Mimosa", 12.7953, -59.689, 1.25, -0.23),
    ("Regulus", 10.1395, 11.967, 1.40, -0.11), ("Adhara", 6.9771, -28.972, 1.50, -0.21),
    ("Castor", 7.5767, 31.888, 1.58, 0.03), ("Shaula", 17.5601, -37.104, 1.62, -0.22),
    ("Gacrux", 12.5194, -57.113, 1.63, 1.60), ("Bellatrix", 5.4189, 6.350, 1.64, -0.22),
    ("Elnath", 5.4382, 28.608, 1.65, -0.13), ("Miaplacidus", 9.2200, -69.717, 1.67, 0.07),
    ("Alnilam", 5.6036, -1.202, 1.69, -0.18), ("Alnair", 22.1372, -46.961, 1.73, -0.13),
    ("Alnitak", 5.6793, -1.943, 1.77, -0.21), ("Alioth", 12.9005, 55.960, 1.77, -0.02),
    ("Dubhe", 11.0621, 61.751, 1.79, 1.07), ("Mirfak", 3.4054, 49.861, 1.79, 0.48),
    ("Wezen", 7.1399, -26.393, 1.83, 0.68), ("Sargas", 17.6220, -42.998, 1.86, 0.40),
    ("Kaus Australis", 18.4029, -34.385, 1.85, -0.03), ("Avior", 8.3752, -59.510, 1.86, 1.28),
    ("Alkaid", 13.7923, 49.313, 1.86, -0.19), ("Menkalinan", 5.9921, 44.948, 1.90, 0.03),
    ("Atria", 16.8111, -69.028, 1.91, 1.44), ("Alhena", 6.6285, 16.399, 1.92, 0.00),
    ("Peacock", 20.4275, -56.735, 1.94, -0.20), ("Polaris", 2.5303, 89.264, 1.98, 0.60),
    ("Mirzam", 6.3783, -17.956, 1.98, -0.24), ("Alphard", 9.4598, -8.659, 1.98, 1.44),
    ("Hamal", 2.1196, 23.462, 2.00, 1.15), ("Diphda", 0.7265, -17.987, 2.02, 1.02),
    ("Nunki", 18.9211, -26.297, 2.05, -0.13), ("Menkent", 14.1114, -36.370, 2.06, 1.01),
    ("Mizar", 13.3988, 54.925, 2.04, 0.02), ("Saiph", 5.7959, -9.670, 2.07, -0.18),
    ("Alpheratz", 0.1398, 29.091, 2.06, -0.11), ("Kochab", 14.8451, 74.156, 2.08, 1.47),
    ("Rasalhague", 17.5822, 12.560, 2.08, 0.15), ("Algol", 3.1361, 40.956, 2.12, -0.05),
    ("Denebola", 11.8177, 14.572, 2.13, 0.09), ("Mintaka", 5.5334, -0.299, 2.23, -0.22),
    ("Schedar", 0.6751, 56.537, 2.24, 1.17), ("Caph", 0.1530, 59.150, 2.28, 0.34),
)


def _rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array(((1, 0, 0), (0, c, -s), (0, s, c)), np.float64)


def radec_vec(ra_deg, dec_deg):
    ra, de = math.radians(ra_deg), math.radians(dec_deg)
    return np.array((math.cos(de) * math.cos(ra), math.cos(de) * math.sin(ra), math.sin(de)), np.float64)


def vec_radec(v):
    v = v / np.linalg.norm(v)
    return math.degrees(math.atan2(v[1], v[0])) % 360.0, math.degrees(math.asin(max(-1.0, min(1.0, v[2]))))


def kepler(Mrad, e):
    E = Mrad + e * math.sin(Mrad)
    for _ in range(8):                                   # Newton yinelemesi
        E -= (E - e * math.sin(E) - Mrad) / (1 - e * math.cos(E))
    return E


def helio_ecliptic(name, T):
    """Standish yöntemi: T = J2000'den bu yana Jülyen yüzyılı. Döndürür: J2000 ekliptik konum (AB)."""
    el, rate = ELEMENTS[name]
    a, e, I, L, wb, Om = (el[i] + rate[i] * T for i in range(6))
    w = wb - Om
    Mdeg = ((L - wb + 180.0) % 360.0) - 180.0
    E = kepler(math.radians(Mdeg), e)
    xp = a * (math.cos(E) - e)
    yp = a * math.sqrt(1 - e * e) * math.sin(E)
    w, Om, I = math.radians(w), math.radians(Om), math.radians(I)
    cw, sw, cO, sO, cI, sI = math.cos(w), math.sin(w), math.cos(Om), math.sin(Om), math.cos(I), math.sin(I)
    x = (cw * cO - sw * sO * cI) * xp + (-sw * cO - cw * sO * cI) * yp
    y = (cw * sO + sw * cO * cI) * xp + (-sw * sO + cw * cO * cI) * yp
    z = (sw * sI) * xp + (cw * sI) * yp
    return np.array((x, y, z), np.float64)


def moon_geocentric(d):
    """Ay'ın Dünya merkezli ekliptik konumu (AB), ortalama öğelerle. d: J2000'den gün."""
    L = math.radians((218.316 + 13.176396 * d) % 360.0)          # ortalama boylam
    Om = math.radians((125.045 - 0.0529538083 * d) % 360.0)      # yükselen düğüm (geriler)
    i = math.radians(5.145)
    u = L - Om                                                   # enlem argümanı (dairesel yörünge)
    r = 384400.0 / AU_KM
    x = r * (math.cos(Om) * math.cos(u) - math.sin(Om) * math.sin(u) * math.cos(i))
    y = r * (math.sin(Om) * math.cos(u) + math.cos(Om) * math.sin(u) * math.cos(i))
    z = r * math.sin(u) * math.sin(i)
    return np.array((x, y, z), np.float64)


def mars_frame(T):
    """J2000 ekvatoru (ICRF) → Mars ekvator çerçevesi dönüşüm matrisi (satırlar: x, y, z=kutup)."""
    a0 = math.radians(MARS_POLE[0] + MARS_POLE[1] * T)
    d0 = math.radians(MARS_POLE[2] + MARS_POLE[3] * T)
    zp = np.array((math.cos(d0) * math.cos(a0), math.cos(d0) * math.sin(a0), math.sin(d0)))
    xp = np.cross((0.0, 0.0, 1.0), zp)                           # Mars ekvatorunun ICRF ekvatorunu kestiği düğüm
    xp /= np.linalg.norm(xp)
    yp = np.cross(zp, xp)
    return np.stack((xp, yp, zp))


def ecl_to_eq():
    return _rot_x(math.radians(OBLIQUITY))


def bv_to_rgb(bv):
    """B−V renk indeksinden yaklaşık RGB (Ballesteros 2012 sıcaklığı + kara cisim yaklaşımı)."""
    T = 4600.0 * (1.0 / (0.92 * bv + 1.7) + 1.0 / (0.92 * bv + 0.62))
    t = T / 100.0
    r = 1.0 if t <= 66 else min(1.0, 1.292936 * (t - 60) ** -0.1332047592)
    g = (0.39008157 * math.log(t) - 0.63184144) if t <= 66 else 1.129890861 * (t - 60) ** -0.0755148492
    b = 1.0 if t >= 66 else (0.0 if t <= 19 else 0.54320679 * math.log(t - 10) - 1.19625409)
    c = np.clip(np.array((r, g, b), np.float64), 0.0, 1.0)
    return tuple(float(x) for x in c / max(c.max(), 1e-6))


def phase_q(alpha):
    """Lambert küresi evre işlevi (0..1)."""
    return max(1e-4, (math.sin(alpha) + (math.pi - alpha) * math.cos(alpha)) / math.pi)


class Body:
    __slots__ = ("name", "label", "ra", "dec", "alt", "az", "dir", "mag", "color", "dist_au", "elong", "phase")

    def __init__(self, name, label):
        self.name, self.label = name, label
        self.ra = self.dec = self.alt = self.az = 0.0
        self.dir = np.zeros(3, F32)
        self.mag, self.color = 9.0, (1.0, 1.0, 1.0)
        self.dist_au = self.elong = self.phase = 0.0


def local_dir(lat, dec, H):
    """(yükseklik°, azimut°) ve dünya uzayı birim vektör (doğu +X, kuzey −Z, yukarı +Y — mars24 ile aynı)."""
    from .mars24 import sun_alt_az
    alt, az = sun_alt_az(lat, dec, H)
    ca = math.cos(math.radians(alt))
    v = (math.sin(math.radians(az)) * ca, math.sin(math.radians(alt)), -math.cos(math.radians(az)) * ca)
    return alt, az, np.array(v, F32)


class MarsSky:
    """Mars yüzeyinden gök: update(clock, ltst) → bodies (gezegenler + Ay), stars, sky_rot (gök→yerel)."""

    MAX_POINTS = 72

    def __init__(self, lat):
        self.lat = lat
        self.T = 0.0
        self.bodies = {k: Body(k, NAMES_TR[k]) for k in ("venus", "earth", "moon", "jupiter", "saturn")}
        self.stars = [Body(s[0], s[0]) for s in STARS]
        for b, s in zip(self.stars, STARS):
            b.mag, b.color = s[3], bv_to_rgb(s[4])
        self.sun_ra = self.sun_dec = 0.0
        self.sky_rot = np.eye(3, dtype=F32)                       # Mars ekvator çerçevesi → yerel (dünya) uzayı
        self.gal_pole = np.array((0.0, 1.0, 0.0), F32)
        self.earth_sun_sep = 0.0
        self._eq = ecl_to_eq()
        self._star_eq = np.stack([radec_vec(s[1] * 15.0, s[2]) for s in STARS])

    def _mars_radec(self, v_eq, R):
        return vec_radec(R @ v_eq)

    def update(self, clock, ltst):
        dtj = getattr(clock, "dtj", None)
        if dtj is None:
            return self
        T = dtj / 36525.0
        self.T = T
        R = mars_frame(T)
        E = self._eq
        mars = helio_ecliptic("mars", T)
        sun_eq = E @ (-mars)
        self.sun_ra, self.sun_dec = vec_radec(R @ sun_eq)
        H_sun = (ltst - 12.0) * 15.0
        # gök (Mars ekvator) → yerel: yıldız saati açısı = H_sun + α_sun
        lst = math.radians(H_sun + self.sun_ra)                   # yerel yıldız zamanı (derece→radyan)
        self.sky_rot = self._sky_matrix(lst)
        r_mars = float(np.linalg.norm(mars))
        earth = helio_ecliptic("earth", T)
        for name, b in self.bodies.items():
            if name == "moon":
                pos = earth + moon_geocentric(dtj)
                H = ABS_MAG["moon"]
            else:
                pos = helio_ecliptic(name, T)
                H = ABS_MAG[name]
            rel = pos - mars
            dist = float(np.linalg.norm(rel))
            r = float(np.linalg.norm(pos))
            # evre açısı: Güneş–cisim–Mars
            ca = float(np.dot(-pos, -rel) / (r * dist))
            alpha = math.acos(max(-1.0, min(1.0, ca)))
            b.ra, b.dec = vec_radec(R @ (E @ rel))
            b.alt, b.az, b.dir = local_dir(self.lat, b.dec, H_sun + self.sun_ra - b.ra)
            b.mag = H + 5.0 * math.log10(r * dist) - 2.5 * math.log10(phase_q(alpha))
            b.color = PLANET_COLOR[name]
            b.dist_au = dist
            b.phase = (1 + math.cos(alpha)) / 2                   # aydınlık kesir
            se = float(np.dot(rel, -mars) / (dist * r_mars))
            b.elong = math.degrees(math.acos(max(-1.0, min(1.0, se))))   # Güneş'ten açısal uzaklık
        e, m = self.bodies["earth"], self.bodies["moon"]
        self.earth_sun_sep = e.elong
        self.earth_moon_sep = math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(e.dir, m.dir))))))
        loc = (self.sky_rot @ (R @ self._star_eq.T)).T            # yıldızlar: Mars çerçevesi → yerel
        for b, v in zip(self.stars, loc):
            b.dir = v.astype(F32)
            b.alt = math.degrees(math.asin(max(-1.0, min(1.0, float(v[1])))))
        gp = self.sky_rot @ (R @ radec_vec(*GAL_POLE))
        self.gal_pole = gp.astype(F32)
        return self

    def _sky_matrix(self, lst):
        """Mars ekvator çerçevesindeki vektörü yerel dünya uzayına (doğu +X, yukarı +Y, kuzey −Z) çevirir."""
        phi = math.radians(self.lat)
        # ekvator → saat açısı çerçevesi: H = LST − α  ⇒  z ekseni etrafında −LST dönüşü (x: meridyen, y: batı)
        c, s = math.cos(lst), math.sin(lst)
        Rz = np.array(((c, s, 0), (s, -c, 0), (0, 0, 1)), np.float64)   # (cos H, sin H) bileşenleri; y = batı
        # saat açısı çerçevesi (x meridyen ekvator, y batı, z kutup) → yerel (doğu, yukarı, −kuzey)
        sp, cp = math.sin(phi), math.cos(phi)
        # meridyendeki ekvator noktası: yükseklik 90−φ, güneyde → (0, cosφ, +sinφ) [−Z kuzey, +Z güney]
        ex = np.array((0.0, cp, sp))
        wy = np.array((-1.0, 0.0, 0.0))                           # batı = −doğu
        pz = np.array((0.0, sp, -cp))                             # gök kutbu: kuzeyde φ yükseklikte
        Bm = np.stack((ex, wy, pz), axis=1)
        return (Bm @ Rz).astype(F32)

    # ------------------------------------------------------------ çizim verisi
    def points(self, night, dust, max_mag=2.6):
        """Gölgelendiriciye: (N, 4) yön + parlaklık, (N, 3) renk. Ufuk altı ve sönükler atılır."""
        out, col = [], []
        ext_k = 0.35 + 1.6 * dust
        items = list(self.bodies.values()) + self.stars
        for b in items:
            if b.dir[1] < -0.01 or b.mag > max_mag:
                continue
            # atmosfer sönümü (hava kütlesi): Mars'ta τ ≈ 0,4–0,9 tipik
            am = 1.0 / max(0.05, float(b.dir[1]) + 0.08)
            # ekran parlaklığı: gerçek oran 10^(−0,4·Δm) yerine sıkıştırılmış 10^(−0,25·m) — monitörün dinamik aralığı
            # dar; böylece 2. kadir yıldız da görünür, Dünya (−2) ışık parlaması eşiğini aşmaz (en çok 2,0)
            k = min(2.0, 0.6 * 10 ** (-0.25 * b.mag)) * math.exp(-ext_k * am * 0.35)
            vis = night if b.name not in ("venus", "jupiter") else min(1.0, night * 1.6)
            if b.name in ("earth", "venus") and b.elong < 12:     # Güneş'e çok yakın: parlak gökte görünmez
                vis *= max(0.0, (b.elong - 6) / 6)
            I = k * vis
            if I < 0.004:
                continue
            out.append((float(b.dir[0]), float(b.dir[1]), float(b.dir[2]), I))
            col.append(b.color)
            if len(out) >= self.MAX_POINTS:
                break
        return np.array(out, F32).reshape(-1, 4), np.array(col, F32).reshape(-1, 3)

    def visible(self, min_alt=5.0):
        """Ufuk üstündeki gezegenler ve parlak yıldızlar (konsol için), parlaklık sırasıyla."""
        items = [b for b in list(self.bodies.values()) + self.stars if b.alt > min_alt]
        return sorted(items, key=lambda b: b.mag)


def compass(az):
    names = ("K", "KKD", "KD", "DKD", "D", "DGD", "GD", "GGD", "G", "GGB", "GB", "BGB", "B", "BKB", "KB", "KKB")
    return names[int((az % 360) / 22.5 + 0.5) % 16]
