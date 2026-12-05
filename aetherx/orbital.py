# -*- coding: utf-8 -*-
"""
YÖRÜNGE MEKANİĞİ (Uzay Programı'nın hesap çekirdeği)

Gerçek fizik, sabitler IAU/NASA değerleri:
  * Çekim parametreleri μ = GM: Güneş 1,32712440018e20 m³/s², Dünya 3,986004418e14 m³/s².
  * Dünya ekvator yarıçapı 6.378,137 km (WGS-84). 1 AB = 149.597.870.700 m (IAU 2012).
  * Yörünge yarı büyük eksenleri (AB, J2000 ortalama): Venüs 0,723 · Dünya 1,000 · Mars 1,524 · Jüpiter 5,203 ·
    Satürn 9,537 · Plüton 39,48.
Formüller:
  * Dairesel hız v = √(μ/r); dönem T = 2π√(a³/μ) (Kepler III).
  * Hohmann aktarımı: Δv₁ = √(μ/r₁)(√(2r₂/(r₁+r₂)) − 1), Δv₂ = √(μ/r₂)(1 − √(2r₁/(r₁+r₂))), süre = T_aktarım/2.
  * Gezegenler arası çıkış (yamalı konik): C3 = v∞²; alçak yörüngeden gereken Δv = √(C3 + 2μ/r₀) − √(μ/r₀).
  * Tsiolkovsky: Δv = Isp·g₀·ln(m₀/m_f). Kademe yapı katsayısı ε = m_kuru/(m_kuru + m_yakıt) ile tek kademe için
    m₀ = m_yük · R(1−ε)/(1−Rε), R = e^(Δv/(Isp·g₀)). Rε ≥ 1 ise o Δv tek kademeyle aşılamaz: Δv kademelere bölünür.
Basitleştirmeler [VARSAYIM]: dairesel ve eş düzlemli gezegen yörüngeleri, fırlatma penceresi beklenmez, yörünge
eğim değişimi ve atmosfer kayıpları ayrı hesaplanmaz (fırlatıcı kapasitesi zaten alçak yörüngeye verilen yüktür).
"""
import math

MU_SUN = 1.32712440018e20
MU_EARTH = 3.986004418e14
R_EARTH = 6378.137e3
AU = 149597870700.0
G0 = 9.80665
DAY = 86400.0
YEAR = 365.25 * DAY

A_AU = {"venus": 0.723, "earth": 1.000, "mars": 1.524, "jupiter": 5.203, "saturn": 9.537, "pluto": 39.48}


def circular_speed(mu, r):
    return math.sqrt(mu / r)


def period(mu, a):
    return 2.0 * math.pi * math.sqrt(a ** 3 / mu)


def hohmann(mu, r1, r2):
    """(Δv₁, Δv₂, süre s) — r1 -> r2 dairesel yörüngeler arası."""
    at = (r1 + r2) / 2.0
    dv1 = math.sqrt(mu / r1) * (math.sqrt(2.0 * r2 / (r1 + r2)) - 1.0)
    dv2 = math.sqrt(mu / r2) * (1.0 - math.sqrt(2.0 * r1 / (r1 + r2)))
    return abs(dv1), abs(dv2), math.pi * math.sqrt(at ** 3 / mu)


def interplanetary(target):
    """Dünya'dan hedef gezegene Hohmann: (C3 km²/s², varışta v∞ m/s, süre s)."""
    r1, r2 = A_AU["earth"] * AU, A_AU[target] * AU
    dv1, dv2, tof = hohmann(MU_SUN, r1, r2)
    return (dv1 / 1000.0) ** 2, dv2, tof


def dv_from_leo(c3_km2s2, alt_km=200.0):
    """Alçak Dünya yörüngesinden verilen C3'e ulaşmak için gereken itki (m/s). C3 < 0: bağlı (ör. Ay, L2)."""
    r0 = R_EARTH + alt_km * 1e3
    return math.sqrt(c3_km2s2 * 1e6 + 2.0 * MU_EARTH / r0) - math.sqrt(MU_EARTH / r0)


def leo_to_orbit(alt_km, leo_km=200.0):
    """Alçak park yörüngesinden dairesel hedef yörüngeye Hohmann (m/s, s). Hedef alçaksa 0."""
    if alt_km <= leo_km + 1.0:
        return 0.0, 0.0
    d1, d2, t = hohmann(MU_EARTH, R_EARTH + leo_km * 1e3, R_EARTH + alt_km * 1e3)
    return d1 + d2, t


def stage_count(dv, isp, eps, limit=0.8, max_stages=3):
    """Δv'yi eşit bölen en az kademe sayısı (her kademede R·ε < limit). Aşılamazsa None."""
    for n in range(1, max_stages + 1):
        R = math.exp(dv / n / (isp * G0))
        if R * eps < limit:
            return n
    return None


def initial_mass(payload, dv, isp=350.0, eps=0.10):
    """Yükü dv kadar hızlandıran üst kademelerle birlikte alçak yörüngedeki toplam kütle (kg). Olanaksızsa None."""
    if dv <= 0.0:
        return float(payload), 0
    n = stage_count(dv, isp, eps)
    if n is None:
        return None, 0
    R = math.exp(dv / n / (isp * G0))
    k = R * (1.0 - eps) / (1.0 - R * eps)
    return payload * k ** n, n
