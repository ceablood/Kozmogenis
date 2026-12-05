# -*- coding: utf-8 -*-
"""
GÜNEŞ TAKVİMİ — gün doğumu/batımı, gün uzunluğu, öğle yüksekliği, alacakaranlık (Mars24 saatinden, analitik)
  * Saat açısı: cos H₀ = (sin h₀ − sin φ·sin δ) / (cos φ·cos δ); doğuş = 12 − H₀/15, batış = 12 + H₀/15 (LTST).
    LTST (yerel gerçek güneş zamanı) kullanıldığı için öğle tam 12:00'dır; zaman denklemi mars24'te ayrıca vardır.
  * h₀ = −(Güneş'in görünür yarıçapı): Mars'tan Güneş ~0,35° çaplıdır (1,52 AB'de; uzaklıkla değişir).
    Mars'ta atmosferik kırılma ihmal edilebilir (yüzey basıncı Dünya'nın ~%0,6'sı) — Dünya'daki −0,833°'nin aksine.
  * Alacakaranlık sınırları Dünya geleneğiyle (−6°, −12°, −18°) GEOMETRİK olarak verilir. [Mars'ta yüksek toz
    katmanı yüzünden gök, Güneş ufkun ~16–18° altına inene dek hafif aydınlık kalabilir (Pathfinder/Spirit gözlemleri,
    ~2 saate varan alacakaranlık) — bu modül yalnız açıyı hesaplar, parlaklığı sky.py çizer.]
  * Sürekli gündüz/gece (kutup bölgeleri, oyunda enlem değiştirilirse): cos H₀ aralık dışı → None.
Gün uzunluğu "Mars saati" (1/24 sol = 1,0275 Dünya saati) cinsindendir.
"""
import math

from .mars24 import _cos, _sin

SUN_RADIUS_1AU = 0.2666            # Güneş'in 1 AB'den görünür yarıçapı (derece)


def sun_radius_deg(r_au):
    return SUN_RADIUS_1AU / max(r_au, 0.1)


def hour_angle(lat, dec, h0):
    """Güneşin h0 yüksekliğinden geçtiği saat açısı (derece); hiç geçmiyorsa +inf (hep üstte) / −inf (hep altta)."""
    c = (_sin(h0) - _sin(lat) * _sin(dec)) / max(1e-12, _cos(lat) * _cos(dec))
    if c <= -1.0:
        return math.inf
    if c >= 1.0:
        return -math.inf
    return math.degrees(math.acos(c))


def rise_set(lat, dec, h0):
    """(doğuş, batış) LTST saat; sürekli gündüz/gece → None."""
    H = hour_angle(lat, dec, h0)
    if not math.isfinite(H):
        return None
    return 12.0 - H / 15.0, 12.0 + H / 15.0


class SunCalendar:
    def __init__(self, clock):
        self.clock = clock

    def day(self, sol):
        """O solun özeti: sözlük (saatler LTST)."""
        ck = self.clock
        ck.at(sol, 12.0)
        lat, dec = ck.lat, ck.dec
        h0 = -sun_radius_deg(ck.r_au)
        out = {"sol": sol, "ls": ck.ls, "dec": dec, "noon_alt": 90.0 - abs(lat - dec), "h0": h0}
        rs = rise_set(lat, dec, h0)
        H = hour_angle(lat, dec, h0)
        out["rise"], out["set"] = rs if rs else (None, None)
        out["length"] = 24.0 if H == math.inf else (0.0 if H == -math.inf else 2.0 * H / 15.0)
        for name, ang in (("civil", -6.0), ("nautical", -12.0), ("astro", -18.0)):
            r = rise_set(lat, dec, ang)
            out[name] = r
        return out

    def next_event(self, sol, ltst):
        """Sonraki doğuş ya da batış: (ad, sol, saat)."""
        for s in (sol, sol + 1, sol + 2):
            d = self.day(s)
            if d["rise"] is None:
                continue
            for name, t in (("doğuş", d["rise"]), ("batış", d["set"])):
                if s > sol or t > ltst:
                    return name, s, t
        return None

    def describe(self, sol, ltst):
        d = self.day(sol)

        def hm(t):
            if t is None:
                return "—"
            h = int(t) % 24
            return f"{h:02d}:{int(round((t - int(t)) * 60)) % 60:02d}"

        if d["rise"] is None:
            s = "sürekli gündüz" if d["length"] >= 24.0 else "sürekli gece"
        else:
            s = f"doğuş {hm(d['rise'])} · batış {hm(d['set'])} · gün {d['length']:.2f} Mars saati"
        civ = d["civil"]
        s += (f" · öğle yüksekliği {d['noon_alt']:.1f}° · δ {d['dec']:+.1f}° (Ls {d['ls']:.0f}°)"
              f" · alacakaranlık (−6°) {hm(civ[0]) if civ else '—'}–{hm(civ[1]) if civ else '—'}")
        ne = self.next_event(sol, ltst)
        if ne:
            s += f" · sonraki {ne[0]}: sol {ne[1]} {hm(ne[2])}"
        return s
