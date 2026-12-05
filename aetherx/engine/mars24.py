# -*- coding: utf-8 -*-
"""
MARS24 — Mars güneş saati ve mevsimi (NASA GISS algoritması)
Kaynak: Allison, M. & McEwen, M. (2000), "A post-Pathfinder evaluation of areocentric solar coordinates with
improved timing recipes for Mars seasonal/diurnal climate studies", Planet. Space Sci. 48, 215–235;
NASA GISS Mars24 Sunclock — "Algorithm and worked examples" (adımlar A–D aşağıda aynı adlarla).

Oyundaki kullanım:
  * Koloni Jezero Krateri'ndedir (Perseverance iniş bölgesi): 18,38° K, 77,58° D (NASA/JPL).
  * Oyun saati = koloninin YEREL GERÇEK GÜNEŞ ZAMANI (LTST): öğlen 12:00'de güneş meridyendedir.
  * Oyun solu n → Mars Sol Tarihi MSD = MSD₀ + n; MSD₀ = 5 Aralık 2026 00:00 UTC'nin MSD'si (sabit başlangıç).
  * Güneşin yüksekliği ve yönü: güneş-altı enlemi (δs, Ls'den) + saat açısı (LTST'den) ile küresel astronomi.
  * Işınım: Mars–Güneş uzaklığı r (AB) ile 1361 / r² W/m² — günberide (Ls ≈ 251°) ~717, günötede ~493 W/m².
  * Mevsim: Ls 0° kuzey ilkbaharı; Ls 180–360° (güney yazı) toz fırtınası mevsimidir — hava modülü buna uyar.
"""
import math
from datetime import datetime, timezone

JEZERO_LAT = 18.38
JEZERO_LON_E = 77.58
SOLAR_CONST = 1361.0
SOL_RATIO = 1.0274912517                  # Mars günü / Dünya günü
EPOCH = datetime(2026, 12, 5, tzinfo=timezone.utc)

# (yürürlük JD, TAI-UTC artık saniye) — 1999 sonrası tablo (IERS)
_LEAP = ((2451179.5, 32), (2453736.5, 33), (2454832.5, 34), (2456109.5, 35), (2457204.5, 36), (2457754.5, 37))

_PBS = ((0.0071, 2.2353, 49.409), (0.0057, 2.7543, 168.173), (0.0039, 1.1177, 191.837), (0.0037, 15.7866, 21.736),
        (0.0021, 2.1354, 15.704), (0.0020, 2.4694, 95.528), (0.0018, 32.8493, 49.095))


def _sin(d):
    return math.sin(math.radians(d))


def _cos(d):
    return math.cos(math.radians(d))


# ------------------------------------------------------------ A: zaman
def julian_date(dt):
    """A-1/A-2: UTC datetime -> Jülyen tarihi (UT)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp() / 86400.0 + 2440587.5


def tt_minus_utc(jd_ut):
    """A-4: TT − UTC (saniye) = 32,184 + artık saniyeler."""
    leap = 32
    for jd, n in _LEAP:
        if jd_ut >= jd:
            leap = n
    return 32.184 + leap


def dt_j2000(jd_ut):
    """A-5: J2000 TT'den bu yana geçen gün."""
    return jd_ut + tt_minus_utc(jd_ut) / 86400.0 - 2451545.0


# ------------------------------------------------------------ B: güneş boylamı Ls
def orbit(dt_j):
    """B-1..B-5: (M ortalama anomali, α_FMS, ν−M merkez denklemi, Ls) — derece."""
    M = (19.3871 + 0.52402073 * dt_j) % 360.0
    a_fms = (270.3871 + 0.524038496 * dt_j) % 360.0
    pbs = sum(A * _cos(0.985626 * dt_j / tau + phi) for A, tau, phi in _PBS)
    eoc = ((10.691 + 3.0e-7 * dt_j) * _sin(M) + 0.623 * _sin(2 * M) + 0.050 * _sin(3 * M) + 0.005 * _sin(4 * M)
           + 0.0005 * _sin(5 * M) + pbs)
    ls = (a_fms + eoc) % 360.0
    return M, a_fms, eoc, ls


# ------------------------------------------------------------ C: Mars zamanı
def eot_deg(ls, eoc):
    """C-1: zaman denklemi (derece; 15° = 1 Mars saati)."""
    return 2.861 * _sin(2 * ls) - 0.071 * _sin(4 * ls) + 0.002 * _sin(6 * ls) - eoc


def msd_from_dtj(dt_j):
    """C-2: Mars Sol Tarihi."""
    return (dt_j - 4.5) / SOL_RATIO + 44796.0 - 0.0009626


def dtj_from_msd(msd):
    return (msd - 44796.0 + 0.0009626) * SOL_RATIO + 4.5


def mst_hours(msd):
    """C-3: Ortalama Güneş Zamanı (başlangıç meridyeni, Airy-0)."""
    return (24.0 * msd) % 24.0


def ltst_hours(msd, lon_e, eot):
    """C-4/C-5: yerel gerçek güneş zamanı (doğu boylamı)."""
    lmst = (mst_hours(msd) + lon_e / 15.0) % 24.0
    return (lmst + eot / 15.0) % 24.0


# ------------------------------------------------------------ D: güneş konumu
def declination(ls):
    """D-1: güneş-altı enlemi (derece)."""
    return math.degrees(math.asin(0.42565 * _sin(ls))) + 0.25 * _sin(ls)


def helio_distance(M):
    """D-2: Mars–Güneş uzaklığı (AB)."""
    return 1.5236 * (1.00436 - 0.09309 * _cos(M) - 0.004336 * _cos(2 * M) - 0.00031 * _cos(3 * M)
                     - 0.00003 * _cos(4 * M))


def sun_alt_az(lat, dec, hour_angle):
    """Küresel astronomi: (yükseklik, azimut) derece; azimut kuzeyden doğuya."""
    sa = _sin(lat) * _sin(dec) + _cos(lat) * _cos(dec) * _cos(hour_angle)
    alt = math.degrees(math.asin(max(-1.0, min(1.0, sa))))
    # sin A = −sin H · cos δ / cos h ;  cos A = (sin δ − sin h · sin φ) / (cos h · cos φ)   (cos h ortak, atılır)
    az = math.degrees(math.atan2(-_sin(hour_angle) * _cos(dec), (_sin(dec) - sa * _sin(lat)) / max(1e-9, _cos(lat))))
    return alt, az % 360.0


class MarsClock:
    """Oyun solu + yerel güneş saati -> Ls, güneş yönü, ışınım, mevsim."""

    def __init__(self, lat=JEZERO_LAT, lon_e=JEZERO_LON_E, epoch=EPOCH):
        self.lat, self.lon_e = lat, lon_e
        self.msd0 = math.floor(msd_from_dtj(dt_j2000(julian_date(epoch))))
        self.ls = 0.0
        self.dec = 0.0
        self.r_au = 1.52
        self.eot = 0.0
        self.msd = self.msd0
        self.dtj = None

    def at(self, sol, ltst):
        """Oyun solunun LTST saatindeki yörünge durumu. Ls bir sol içinde ~0,5° değişir; LTST'ye göre ayarlanır."""
        # LTST -> MSD: koloninin öğlen anı yaklaşık MSD + (12 − boylam/15 − EOT/15)/24; bir yineleme yeter
        msd = self.msd0 + sol + (ltst - self.lon_e / 15.0) / 24.0
        for _ in range(2):
            M, _a, eoc, ls = orbit(dtj_from_msd(msd))
            eot = eot_deg(ls, eoc)
            msd = self.msd0 + sol + (ltst - self.lon_e / 15.0 - eot / 15.0) / 24.0
        self.msd = msd
        self.dtj = dtj_from_msd(msd)                     # J2000'den gün (TT) — astro.py gezegen konumları için
        M, _a, eoc, ls = orbit(self.dtj)
        self.ls, self.eot = ls, eot_deg(ls, eoc)
        self.dec = declination(ls)
        self.r_au = helio_distance(M)
        return self

    def sun_vector(self, ltst):
        """Dünya uzayında güneşe doğru birim vektör (doğu +X, kuzey −Z, yukarı +Y)."""
        alt, az = self.sun(ltst)
        ch = _cos(alt)
        return (_sin(az) * ch, _sin(alt), -_cos(az) * ch)

    def sun(self, ltst):
        """(yükseklik°, azimut°) — saat açısı LTST'den (öğlen 0)."""
        return sun_alt_az(self.lat, self.dec, (ltst - 12.0) * 15.0)

    def irradiance(self):
        """Atmosfer üstü ışınım (W/m²)."""
        return SOLAR_CONST / (self.r_au * self.r_au)

    def season(self):
        ls = self.ls
        north = ("ilkbahar", "yaz", "sonbahar", "kış")[int(ls // 90) % 4]
        return f"Kuzey yarıkürede {north} (Ls {ls:.0f}°)"

    def dust_season(self):
        """Toz fırtınası mevsimi çarpanı: Ls 180–360 arasında yüksek, en çok Ls ≈ 250 (günberi çevresi)."""
        return max(0.0, math.cos(math.radians(self.ls - 250.0)))     # Ls 160–340 arası pozitif
