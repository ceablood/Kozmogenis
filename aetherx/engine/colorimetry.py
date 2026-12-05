# -*- coding: utf-8 -*-
"""
RENK BİLİMİ — beyaz dengesi ve kromatik uyarlama (Mars ışığı altında "gerçek renk" mi, "Dünya ışığında" mı?)
NASA Mars fotoğraflarını çoğu zaman iki biçimde yayımlar: "doğal renk" (kameranın gördüğü, sarı-kahve gök altında)
ve "beyaz dengeli" (sahne Dünya gün ışığında olsaydı nasıl görünürdü — jeologlar kayaç renklerini böyle karşılaştırır;
Mastcam-Z kalibrasyon hedefi bu yüzden roverın üstünde taşınır). Bu modül aynı seçimi oyuna getirir:
  * dogal  — uyarlama yok (kamera/ham görünüm; varsayılan, oyunun bugüne kadarki görünümü).
  * dunya  — tam uyarlama: sahne aydınlatıcısının beyazı D65'e (Dünya öğle gün ışığı) taşınır.
  * goz    — insan gözü kısmi uyarlaması: CIECAM02 uyarlama derecesi
             D = F·(1 − (1/3,6)·exp((−L_A − 42)/92)), F = 1 (ortalama çevre) — parlak gün ışığında D ≈ 1, alacakaranlıkta
             azalır (göz loş ışıkta renk sabitliğini kısmen kaybeder).
  * <K>    — elle renk sıcaklığı (ör. `wb 5000`): beyaz noktası Planck eğrisinde o sıcaklık olan aydınlatıcı varsayılır.
Gerçek sabitler: sRGB ↔ XYZ matrisleri (IEC 61966-2-1, D65), Bradford koni yanıtı matrisi (Lam 1985; CIECAM97s'de
kullanılan), Planck eğrisi yaklaşımı (Kim vd. 2002, kübik), ilişkili renk sıcaklığı (McCamy 1992).
Sahne aydınlatıcısı: GÜNEŞ + GÖK — oyunun ışık modelindeki (sky.py) sun_color·sin(yükseklik) + sky_up toplamının renk
koordinatı. [Bu, çizicinin aydınlatma rengidir, Mars'ta ölçülmüş bir tayf değildir; çizicinin renkleri doğrusal sRGB
kabul edilir.] L_A (uyarlama parlaklığı): yatay aydınlanma E ≈ ışınım·geçirgenlik·sin(yükseklik)·105 lm/W
[güneş ışığı ışık etkinliği 93–120 lm/W aralığından seçildi — varsayım], L_A = 0,2·E/π (CIECAM02 önerisi: beyazın %20'si).
Matris son işlemde ton eşlemeden ÖNCE doğrusal HDR renge uygulanır (shaders/post.py, u_wb).
"""
import math

import numpy as np

SRGB_TO_XYZ = np.array(((0.4124564, 0.3575761, 0.1804375),
                        (0.2126729, 0.7151522, 0.0721750),
                        (0.0193339, 0.1191920, 0.9503041)))
XYZ_TO_SRGB = np.linalg.inv(SRGB_TO_XYZ)
BRADFORD = np.array(((0.8951, 0.2664, -0.1614),
                     (-0.7502, 1.7135, 0.0367),
                     (0.0389, -0.0685, 1.0296)))
BRADFORD_INV = np.linalg.inv(BRADFORD)
D65_XY = (0.31271, 0.32902)
EFFICACY = 105.0                    # lm/W (varsayım; bkz. üst açıklama)
MODES = ("dogal", "dunya", "goz")


def xy_to_XYZ(x, y, Y=1.0):
    return np.array((x * Y / y, Y, (1.0 - x - y) * Y / y))


def XYZ_to_xy(XYZ):
    s = float(np.sum(XYZ))
    return (float(XYZ[0] / s), float(XYZ[1] / s)) if s > 1e-12 else D65_XY


def rgb_to_xy(rgb):
    return XYZ_to_xy(SRGB_TO_XYZ @ np.asarray(rgb, np.float64))


def planck_xy(T):
    """Planck eğrisi (Kim vd. 2002 kübik yaklaşımı), 1667–25000 K."""
    T = min(max(float(T), 1667.0), 25000.0)
    if T <= 4000.0:
        x = -0.2661239e9 / T ** 3 - 0.2343589e6 / T ** 2 + 0.8776956e3 / T + 0.179910
    else:
        x = -3.0258469e9 / T ** 3 + 2.1070379e6 / T ** 2 + 0.2226347e3 / T + 0.240390
    if T <= 2222.0:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif T <= 4000.0:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return x, y


def cct(x, y):
    """İlişkili renk sıcaklığı (McCamy 1992) — Planck eğrisine yakın noktalar için ±2 K (2856–6500 K)."""
    n = (x - 0.3320) / (0.1858 - y)
    return 449.0 * n ** 3 + 3525.0 * n ** 2 + 6823.3 * n + 5520.33


def degree_of_adaptation(LA, F=1.0):
    """CIECAM02 D (0..1)."""
    return min(1.0, max(0.0, F * (1.0 - (1.0 / 3.6) * math.exp((-LA - 42.0) / 92.0))))


def bradford_matrix(src_xy, dst_xy=D65_XY, D=1.0):
    """Doğrusal sRGB'de src beyazını dst beyazına taşıyan 3×3 matris (D: kısmi uyarlama)."""
    ws = BRADFORD @ xy_to_XYZ(*src_xy)
    wd = BRADFORD @ xy_to_XYZ(*dst_xy)
    gain = D * (wd / ws) + (1.0 - D)
    M = BRADFORD_INV @ np.diag(gain) @ BRADFORD
    return (XYZ_TO_SRGB @ M @ SRGB_TO_XYZ).astype(np.float32)


def scene_illuminant(env):
    """Çizicinin yatay bir yüzeye düşen ışık rengi (doğrusal sRGB): güneş·sin(yükseklik) + gök."""
    elev = max(0.0, float(env.sun_dir[1]))
    return np.asarray(env.sun_color, np.float64) * elev + np.asarray(env.sky_up, np.float64)


def adapting_luminance(env, dust_tau=None):
    elev = max(0.0, float(env.sun_dir[1]))
    tau = 0.35 + 1.6 * float(getattr(env, "dust", 0.0)) if dust_tau is None else dust_tau
    E = float(getattr(env, "irradiance", 590.0)) * math.exp(-tau / max(0.05, elev + 0.08)) * elev * EFFICACY
    E += 3.0                                  # gök ve alacakaranlık katkısı için küçük taban [varsayım]
    return 0.2 * E / math.pi


class WhiteBalance:
    def __init__(self):
        self.mode = "dogal"
        self.kelvin = None
        self.matrix = np.eye(3, dtype=np.float32)
        self.src_xy = D65_XY
        self.D = 0.0
        self.LA = 0.0
        self._smooth = None

    def set(self, mode):
        """mode: 'dogal' | 'dunya' | 'goz' | sayı (K). Döndürür: anlaşılır ad."""
        try:
            k = float(mode)
        except (TypeError, ValueError):
            k = None
        if k is not None:
            if not 1667.0 <= k <= 25000.0:
                raise ValueError("renk sıcaklığı 1667–25000 K aralığında olmalı")
            self.mode, self.kelvin = "kelvin", k
        elif mode in MODES:
            self.mode, self.kelvin = mode, None
        else:
            raise ValueError(f"bilinmeyen kip: {mode}")
        self._smooth = None
        return self.mode

    def update(self, env, dt=1.0):
        if self.mode == "dogal":
            self.matrix = np.eye(3, dtype=np.float32)
            self.D = 0.0
            return self.matrix
        if self.mode == "kelvin":
            src = planck_xy(self.kelvin)
            D = 1.0
        else:
            src = rgb_to_xy(scene_illuminant(env))
            self.LA = adapting_luminance(env)
            D = 1.0 if self.mode == "dunya" else degree_of_adaptation(self.LA)
        # göz uyumu gibi yumuşak geçiş (~2 sn zaman sabiti), ani saat atlamalarında takılmasın diye sınırlı
        tgt = np.array((src[0], src[1], D))
        if self._smooth is None:
            self._smooth = tgt
        else:
            k = 1.0 - math.exp(-dt / 2.0)
            self._smooth = self._smooth + (tgt - self._smooth) * k
        self.src_xy = (float(self._smooth[0]), float(self._smooth[1]))
        self.D = float(self._smooth[2])
        self.matrix = bradford_matrix(self.src_xy, D65_XY, self.D)
        return self.matrix

    def describe(self, env=None):
        x, y = rgb_to_xy(scene_illuminant(env)) if env is not None else self.src_xy
        s = f"kip {self.mode}" + (f" ({self.kelvin:.0f} K)" if self.kelvin else "")
        s += f" · sahne ışığı x={x:.3f} y={y:.3f} ≈ {cct(x, y):.0f} K"
        if self.mode != "dogal":
            s += f" · uyarlama D={self.D:.2f}"
        if self.mode == "goz":
            s += f" · L_A ≈ {self.LA:.0f} cd/m²"
        return s
