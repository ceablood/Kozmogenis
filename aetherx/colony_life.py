# -*- coding: utf-8 -*-
"""
KOLONİ YAŞAM DESTEĞİ — enerji, oksijen, su, radyasyon ve krizler (saatlik, oyun saatiyle)

Gerçek dayanaklar (sayılar oyun ölçeğine çevrilmeden önceki değerlerdir):
  * Güneş ışınımı 1 AB'de 1361 W/m² (güneş sabiti); uzaklığın karesiyle azalır:
      Ay 1,00 · Mars 1,524 AB → 0,43 · Jüpiter sistemi 5,2 AB → 0,037.
    Venüs: 0,723 AB → yörüngede 1,91. Koloni bulut katmanının üstünde (~50 km) yüzen bir habitat kabul edilir
    [VARSAYIM: bu yükseklikte ışığın çoğu ulaşır; yüzeyde yalnız ~%2-3'ü kalır].
  * Gündüz/gece: Ay'ın güneş günü 29,53 Dünya günü (≈354 saat gündüz + 354 saat gece); Mars solu 24,66 saat;
    Venüs bulut katmanında atmosfer ~4 günde döner (süper rotasyon) → ~48 saat gündüz; Jüpiter kolonisi Kallisto'da
    kabul edilir [VARSAYIM] (eş zamanlı dönüş, 16,7 günlük gün → ~200 saat gündüz).
  * Fisyon reaktörü: NASA Fission Surface Power projesinin hedefi 40 kWe, güneşten bağımsız (Kilopower/KRUSTY 2018
    denemesinin büyütülmüşü).
  * Oksijen: bir insan günde ~0,84 kg O₂ tüketir (NASA BVAD, Anderson vd. 2018). Perseverance MOXIE, Mars
    havasındaki CO₂'den saatte 6-12 g O₂ üretti (2021-2023, toplam 122 g). Koloni ölçeğindeki üretici MOXIE'nin
    büyütülmüşüdür [VARSAYIM: birim başına saatte 0,12 kg ≈ 3,4 kişi]. Ay'da oksijen regolitten (erimiş regolit
    elektrolizi), Kallisto'da buzdan (su elektrolizi) elde edilir.
  * Su: kişi başı günde ~3,5 kg içme + yemek suyu (BVAD); ISS su geri kazanımı 2023'te %98'e ulaştı. Erken koloni
    için geri kazanım %90 kabul edilir [VARSAYIM]. Ay'ın kalıcı gölgeli kraterlerinde, Mars'ın yüzey altında ve
    Kallisto'da buz bol; Venüs'te su neredeyse yok — bulutlardaki sülfürik asit damlalarından ayrıştırılır
    [VARSAYIM: verim 0,2].
  * Radyasyon (yüzey, korunmasız): Ay 1,37 mSv/gün (Chang'e-4 LND, Zhang vd. 2020); Mars 0,64 mSv/gün
    (Curiosity RAD, Hassler vd. 2014); Venüs bulut katmanı Dünya'ya yakın, üstteki atmosfer koruyor [VARSAYIM 0,05];
    Kallisto ~0,1 mSv/gün (Jüpiter'in radyasyon kuşaklarının dışında; Europa'da günde ~5 Sv).
    Habitat içi ×0,5, her Radyasyon Kalkanı (regolit seti) ×0,7 [VARSAYIM]. NASA kariyer sınırı 600 mSv.
  * Krizler: Mars küresel toz fırtınası (2018'de Opportunity'yi susturan fırtınada optik derinlik τ≈10,8; güneş
    enerjisi %90+ düştü); güneş parçacık olayı; mikrometeoroit (havasız Ay ve Kallisto); ekipman arızası.
    Olasılıklar oyun içindir [VARSAYIM], gerçek sıklıklar değildir.
Enerji birimi kW, depolar kWh / kg. Bir oyun saati = bir saatlik tick.
"""
import math

SOLAR = {"moon": 1.0, "mars": 0.43, "venus": 1.91, "jupiter": 0.037}
DAY_H = {"moon": 708.7, "mars": 24.66, "venus": 96.0, "jupiter": 400.8}       # tam gün-gece çevrimi, saat
DOSE = {"moon": 1.37, "mars": 0.64, "venus": 0.05, "jupiter": 0.10}           # mSv/gün, korunmasız yüzey
ICE = {"moon": 1.0, "mars": 0.8, "venus": 0.2, "jupiter": 1.5}                # buz sondajı verimi (göreli)
AIRLESS = {"moon", "jupiter"}

PANEL_KW = 12.0           # bir panel tarlasının 1361 W/m²'deki tepe gücü [VARSAYIM ~40 m², %22 verim]
REACTOR_KW = 40.0         # NASA FSP hedefi
BATTERY_KWH = 200.0
BASE_KW = 10.0            # iniş modülünün yakıt pili/RTG'si, sürekli [VARSAYIM]
BASE_BATTERY_KWH = 50.0
O2_PER_PERSON_H = 0.84 / 24.0
O2_UNIT_H = 0.12
O2_BASE_H = 0.20          # iniş modülünün kendi yaşam desteği, ~6 kişilik [VARSAYIM]
O2_GREEN_H = 0.03         # bir seranın bitkilerinden
WATER_PER_PERSON_H = 3.5 / 24.0
RECYCLE = 0.90
ICE_UNIT_H = 0.5
WATER_GREEN_H = 0.15
O2_CAP, WATER_CAP = 40.0, 120.0
SHIELD_K = 0.7
INDOOR = 0.5
CAREER_MSV = 600.0

# güç tüketimi (kW): kişi başı yaşam alanı + bina başı
KW_PERSON = 1.0
KW_BUILDING = {"house": 0.5, "mine": 3.0, "hut": 1.0, "gym": 0.8, "hospital": 2.0, "school": 1.0, "park": 1.0,
               "oxygen": 1.5, "icedrill": 2.0, "greenhouse": 4.0, "shield": 0.0, "solar": 0.0, "reactor": 0.0,
               "battery": 0.0}

START = {"solar": 2, "oxygen": 1, "icedrill": 1}       # kuruluşta ve eski kayıtlarda verilen başlangıç birimleri

CRISES = {
    "dust": {"name": "Küresel toz fırtınası", "planets": {"mars"}, "p": 1 / 400, "hours": (60, 200),
             "desc": "Güneş enerjisi %85 düştü (2018 fırtınası gibi)."},
    "spe": {"name": "Güneş parçacık olayı", "planets": {"moon", "mars", "jupiter"}, "p": 1 / 300, "hours": (20, 40),
            "desc": "Radyasyon dozu geçici olarak katlandı; kalkanlar korur."},
    "meteor": {"name": "Mikrometeoroit çarpması", "planets": AIRLESS, "p": 1 / 500, "hours": (0, 0),
               "desc": "Bir bina hasar gördü; onarılana dek çalışmaz."},
    "failure": {"name": "Ekipman arızası", "planets": {"moon", "mars", "venus", "jupiter"}, "p": 1 / 450,
                "hours": (0, 0), "desc": "Bir yaşam destek birimi bozuldu; onarılana dek çalışmaz."},
}
FAIL_KEYS = ("oxygen", "solar", "icedrill", "reactor", "greenhouse", "battery")


def ensure(c):
    """Eski kayıtları ve yeni kolonileri tamamlar."""
    b = c.setdefault("buildings", {})
    for k, n in START.items():
        b.setdefault(k, n)
    c.setdefault("energy", BASE_BATTERY_KWH)
    c.setdefault("o2", O2_CAP * 0.6)
    c.setdefault("water", WATER_CAP * 0.6)
    c.setdefault("dose", 0.0)
    c.setdefault("broken", {})
    c.setdefault("crisis", None)          # {"key", "left"}
    c.setdefault("hour", 0.0)
    return c


def working(c, key):
    return max(0, c["buildings"].get(key, 0) - c.get("broken", {}).get(key, 0))


def daylight(planet, hour):
    """0..1: güneş yüksekliğinin pozitif kısmı (sinüs), çevrim ortalaması 1/π."""
    ph = (hour % DAY_H[planet]) / DAY_H[planet]
    return max(0.0, math.sin(2.0 * math.pi * ph))


def battery_cap(c):
    return BASE_BATTERY_KWH + BATTERY_KWH * working(c, "battery")


def power(c, hour=None):
    """(üretim kW, tüketim kW)."""
    p = c["planet"]
    h = c.get("hour", 0.0) if hour is None else hour
    sun = SOLAR[p] * daylight(p, h)
    cr = c.get("crisis")
    if cr and cr["key"] == "dust":
        sun *= 0.15
    prod = BASE_KW + working(c, "solar") * PANEL_KW * sun + working(c, "reactor") * REACTOR_KW
    use = c["pop"] * KW_PERSON + sum(KW_BUILDING.get(k, 0.0) * working(c, k) for k in c["buildings"])
    return prod, use


def avg_solar_kw(c):
    """Bir çevrim boyunca ortalama panel üretimi (ortalama sinüs 1/π)."""
    return working(c, "solar") * PANEL_KW * SOLAR[c["planet"]] / math.pi


def dose_rate(c):
    """Kolonist başına ortalama doz hızı, mSv/gün."""
    p = c["planet"]
    d = DOSE[p]
    cr = c.get("crisis")
    if cr and cr["key"] == "spe":
        d *= 6.0
    inside = INDOOR * SHIELD_K ** c["buildings"].get("shield", 0)
    return d * (0.3 + 0.7 * inside)            # zamanın %70'i içeride [VARSAYIM]


def tick(c, rng, hours=1.0):
    """Bir oyun saati. Dönüş: {"power": 0..1, "o2_ok", "water_ok", "events": [(tür, metin)]}"""
    ensure(c)
    events = []
    c["hour"] = c.get("hour", 0.0) + hours
    prod, use = power(c)
    cap = battery_cap(c)
    net = (prod - use) * hours
    e = c["energy"] + net
    if e >= 0:
        ratio = 1.0
        c["energy"] = min(cap, e)
    else:
        avail = c["energy"] + prod * hours
        ratio = max(0.0, min(1.0, avail / max(1e-9, use * hours)))
        c["energy"] = 0.0
    # oksijen ve su (enerji yetmezse üretim de düşer)
    o2_prod = (O2_BASE_H + O2_UNIT_H * working(c, "oxygen") + O2_GREEN_H * working(c, "greenhouse")) * ratio
    o2_use = c["pop"] * O2_PER_PERSON_H
    c["o2"] = max(0.0, min(O2_CAP + 20 * working(c, "oxygen"), c["o2"] + (o2_prod - o2_use) * hours))
    w_prod = ICE_UNIT_H * ICE[c["planet"]] * working(c, "icedrill") * ratio
    w_use = c["pop"] * WATER_PER_PERSON_H * (1 - RECYCLE) + WATER_GREEN_H * working(c, "greenhouse")
    c["water"] = max(0.0, min(WATER_CAP, c["water"] + (w_prod - w_use) * hours))
    c["dose"] += dose_rate(c) * hours / 24.0
    # kriz
    cr = c.get("crisis")
    if cr:
        cr["left"] -= hours
        if cr["left"] <= 0:
            events.append(("end", f"{CRISES[cr['key']]['name']} sona erdi"))
            c["crisis"] = None
    else:
        for k, d in CRISES.items():
            if c["planet"] in d["planets"] and rng.random() < d["p"] * hours:
                events.append(start_crisis(c, k, rng))
                break
    return {"power": ratio, "o2_ok": c["o2"] > 0.0, "water_ok": c["water"] > 0.0, "events": events,
            "o2_net": o2_prod - o2_use, "water_net": w_prod - w_use}


def start_crisis(c, key, rng):
    d = CRISES[key]
    lo, hi = d["hours"]
    if hi > 0:
        c["crisis"] = {"key": key, "left": float(rng.randint(lo, hi))}
        return ("crisis", f"{d['name']}: {d['desc']}")
    pool = [k for k in (FAIL_KEYS if key == "failure" else FAIL_KEYS + ("mine", "hut")) if working(c, k) > 0]
    if not pool:
        return ("none", "")
    k = rng.choice(pool)
    c["broken"][k] = c["broken"].get(k, 0) + 1
    return ("broken", f"{d['name']}: {k}")


def broken_count(c):
    return sum(c.get("broken", {}).values())


def happiness_mod(c, ratio):
    """Mutluluk hedefine ek (negatif)."""
    m = 0.0
    if ratio < 1.0:
        m -= 30.0 * (1.0 - ratio)
    if c["o2"] <= 0.0:
        m -= 40.0
    elif c["o2"] < 5.0:
        m -= 10.0
    if c["water"] <= 0.0:
        m -= 20.0
    dr = dose_rate(c)
    if dr > 0.5:
        m -= min(20.0, (dr - 0.5) * 12.0)
    if c.get("crisis"):
        m -= 5.0
    return m


def work_mod(c, ratio):
    k = 0.4 + 0.6 * ratio
    if c["o2"] <= 0.0:
        k *= 0.3
    return k


def status(c):
    """Arayüz ve NOVA için özet."""
    ensure(c)
    prod, use = power(c)
    o2_need = c["pop"] * O2_PER_PERSON_H
    o2_make = O2_BASE_H + O2_UNIT_H * working(c, "oxygen") + O2_GREEN_H * working(c, "greenhouse")
    return {"prod_kw": prod, "use_kw": use, "avg_solar_kw": avg_solar_kw(c),
            "reactor_kw": working(c, "reactor") * REACTOR_KW, "energy": c["energy"], "energy_cap": battery_cap(c),
            "o2": c["o2"], "o2_make": o2_make, "o2_need": o2_need, "water": c["water"],
            "dose_rate": dose_rate(c), "dose": c["dose"], "crisis": c.get("crisis"), "broken": dict(c.get("broken", {})),
            "day": daylight(c["planet"], c.get("hour", 0.0)) > 0.0}
