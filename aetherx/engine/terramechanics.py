# -*- coding: utf-8 -*-
"""
TERAMEKANİK — tekerlek–regolit etkileşimi (Bekker–Wong modeli)
Rover'ın tekerlekleri Mars toprağına ne kadar gömülür, yokuşta ne kadar patinaj yapar? Spirit 2009'da "Troy"
bölgesinde gevşek sülfatlı toza saplanıp kaldı; Curiosity 2014'te "Hidden Valley" kumunda patinaj yüzünden geri
döndü. Bu modül o fiziği hesaplar ve görsele/olaylara bağlar:
  * Basınç–gömülme (Bekker): p = (k_c/b + k_φ)·zⁿ
  * Statik gömülme (rijit tekerlek, Bekker yaklaşımı): z₀ = [3W / ((3−n)(k_c + b·k_φ)·√D)]^(2/(2n+1))
  * Sıkıştırma direnci: R_c = b·(k_c/b + k_φ)·z^(n+1)/(n+1)
  * Çekiş (Janosi–Hanamoto kayma bağıntısı): H(s) = (A·c + W·tanφ)·[1 − K/(s·L)·(1 − e^(−s·L/K))],
    A = b·L, temas uzunluğu L = (D/2)·acos(1 − 2z/D)
  * Kararlı sürüş: H(s) = R_c + W·sinθ (yokuş bileşeni) → patinaj oranı s ikiye bölmeyle; H(1) yetmiyorsa s = 1
    ("saplandı"). Patinaj gömülmeyi artırır (kazma etkisi, Ding vd. 2011): z = z₀·(1 + 0,6·s).
Toprak parametreleri (yaklaşık, kaynak aralıklarının ortası):
  * regolit (genel): c = 1,0 kPa, φ = 37° — Sojourner tekerlek deneyleri ve MER kazı izlerinden kohezyon
    0,1–1,5 kPa, iç sürtünme 30–40° (Moore vd. 1999; Sullivan vd. 2011); k_c = 1400, k_φ = 820 000, n = 1,0,
    K = 1,8 cm (Wong, "Theory of Ground Vehicles" Mars toprağı benzetimi değerleri).
  * gevşek sürüklenme kumu (krater içleri): c = 0,3 kPa, φ = 32°, k_φ düşük (550 000) — Troy/Hidden Valley benzeri.
  * sıkışmış yol: c = 2,5 kPa, φ = 38°, k yüksek (koloni yolları rover geçişiyle sıkışmış kabul).
Rover: 6 tekerlek, D = 0,96 m (görsel model yarıçapı 0,48), b = 0,40 m; kütle 3000 kg → Mars'ta teker başına
~1,86 kN. [Kütle ve tekerlek ölçüsü oyunun modelinden; Curiosity: 899 kg, D = 0,5 m.]
Çıktılar: tekerlek başına gömülme (iz derinliği ve görsel teker inişi), patinaj (tekerlek dönüş hızı = v/(r(1−s))),
"rover.slip" olayı (s > 0,6 — sürücü uyarısı). Oyunun sürüş hızını değiştirmez: hız oyun modelinde kalır.
"""
import math

SOILS = {
    "regolit": {"c": 1000.0, "phi": 37.0, "kc": 1400.0, "kphi": 820000.0, "n": 1.0, "K": 0.018},
    "kum": {"c": 300.0, "phi": 32.0, "kc": 1000.0, "kphi": 550000.0, "n": 1.0, "K": 0.025},
    "yol": {"c": 2500.0, "phi": 38.0, "kc": 4000.0, "kphi": 2500000.0, "n": 0.9, "K": 0.012},
}
NAMES = {"regolit": "regolit", "kum": "gevşek kum", "yol": "sıkışmış yol"}
G = 3.71


def static_sinkage(W, soil, b, D):
    s = soil
    n = s["n"]
    k = s["kc"] + b * s["kphi"]
    return (3.0 * W / ((3.0 - n) * k * math.sqrt(D))) ** (2.0 / (2.0 * n + 1.0))


def contact_length(z, D):
    z = min(max(z, 0.0), D * 0.5)
    return 0.5 * D * math.acos(1.0 - 2.0 * z / D)


def compaction_resistance(z, soil, b):
    s = soil
    n = s["n"]
    return b * (s["kc"] / b + s["kphi"]) * z ** (n + 1.0) / (n + 1.0)


def thrust(s_ratio, W, z, soil, b, D):
    """Janosi–Hanamoto: verilen patinaj oranında itme kuvveti (N)."""
    L = max(contact_length(z, D), 1e-3)
    A = b * L
    hmax = A * soil["c"] + W * math.tan(math.radians(soil["phi"]))
    if s_ratio <= 1e-6:
        return 0.0
    K = soil["K"]
    j = s_ratio * L
    return hmax * (1.0 - K / j * (1.0 - math.exp(-j / K)))


class WheelState:
    __slots__ = ("sink", "slip", "soil", "resist", "need", "stuck")

    def __init__(self):
        self.sink = 0.0
        self.slip = 0.0
        self.soil = "regolit"
        self.resist = 0.0
        self.need = 0.0
        self.stuck = False


def solve_wheel(W, grade, soil, b=0.40, D=0.96, dig=0.6):
    """Bir tekerlek: (gömülme m, patinaj 0..1, direnç N, gereken N, saplandı mı)."""
    W = max(W, 1.0)
    z0 = static_sinkage(W, soil, b, D)
    need_ext = W * math.sin(grade)                     # yokuş bileşeni (iniş: negatif → frenleme, patinaj yok)

    def balance(s):
        z = z0 * (1.0 + dig * s)
        return thrust(s, W, z, soil, b, D) - compaction_resistance(z, soil, b) - need_ext

    if balance(1.0) < 0.0:
        z = z0 * (1.0 + dig)
        return z, 1.0, compaction_resistance(z, soil, b), need_ext, True
    lo, hi = 1e-5, 1.0
    if balance(lo) >= 0.0:
        return z0, 0.0, compaction_resistance(z0, soil, b), need_ext, False
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if balance(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    s = hi
    z = z0 * (1.0 + dig * s)
    return z, s, compaction_resistance(z, soil, b), need_ext, False


class Terramechanics:
    """RaycastVehicle'ın tekerlek yükleriyle çalışır. soil_at(x, z) → SOILS anahtarı."""

    def __init__(self, n_wheels=6, b=0.40, D=0.96, soil_at=None):
        self.b, self.D = b, D
        self.wheels = [WheelState() for _ in range(n_wheels)]
        self.soil_at = soil_at or (lambda x, z: "regolit")
        self.enabled = True
        self.on_slip = None                # geri çağırma: (ortalama patinaj, toprak adı)
        self._warned = False

    def update(self, vehicle, x, z, heading, pitch, speed):
        """pitch: gövdenin yunuslama açısı (yokuş yukarı pozitif, ileri yönde)."""
        if not self.enabled:
            return self
        ca, sa = math.cos(heading), math.sin(heading)
        sgn = 1.0 if speed >= 0.0 else -1.0
        grade = pitch * sgn                                 # geri giderken yokuşun anlamı tersine döner
        moving = abs(speed) > 0.05
        for ws, w in zip(self.wheels, vehicle.wheels):
            lx, lz = float(w.local[0]), float(w.local[2])
            wx = x + lx * ca + lz * sa
            wz = z - lx * sa + lz * ca
            ws.soil = self.soil_at(wx, wz)
            soil = SOILS.get(ws.soil, SOILS["regolit"])
            W = w.load if w.contact else 0.0
            if W <= 1.0:
                ws.sink = ws.slip = ws.resist = 0.0
                ws.stuck = False
                continue
            z_, s, R, need, stuck = solve_wheel(W, grade if moving else 0.0, soil, self.b, self.D)
            ws.sink, ws.resist, ws.need, ws.stuck = z_, R, need, stuck
            ws.slip = s if moving else 0.0
        s_avg = self.mean_slip()
        if s_avg > 0.6 and not self._warned:
            self._warned = True
            if self.on_slip:
                self.on_slip(s_avg, NAMES.get(self.dominant_soil(), "?"))
        elif s_avg < 0.3:
            self._warned = False
        return self

    def mean_slip(self):
        ws = [w for w in self.wheels if w.sink > 0.0]
        return sum(w.slip for w in ws) / len(ws) if ws else 0.0

    def mean_sink(self):
        ws = [w for w in self.wheels if w.sink > 0.0]
        return sum(w.sink for w in ws) / len(ws) if ws else 0.0

    def dominant_soil(self):
        cnt = {}
        for w in self.wheels:
            cnt[w.soil] = cnt.get(w.soil, 0) + 1
        return max(cnt, key=cnt.get)

    def spin_factor(self):
        """Tekerlek açısal hızı / (v/r) = 1/(1 − s): patinajda teker yerinde döner (sınırlı)."""
        return 1.0 / max(0.15, 1.0 - self.mean_slip())

    def describe(self):
        return (f"zemin {NAMES.get(self.dominant_soil(), '?')} · gömülme {self.mean_sink() * 100:.1f} cm · "
                f"patinaj %{self.mean_slip() * 100:.0f}" + (" · SAPLANDI" if any(w.stuck for w in self.wheels) else ""))


def max_grade(soil_name, W=1860.0, b=0.40, D=0.96):
    """Bu toprakta tırmanılabilen en dik eğim (derece) — patinaj %100'e varmadan."""
    soil = SOILS[soil_name]
    lo, hi = 0.0, math.radians(60.0)
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if solve_wheel(W, mid, soil, b, D)[4]:
            hi = mid
        else:
            lo = mid
    return math.degrees(lo)
