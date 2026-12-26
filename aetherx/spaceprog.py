# -*- coding: utf-8 -*-
"""
UZAY PROGRAMI — uydular, sondalar, teleskoplar, istasyon, gezginler ve diğer görevler

Roket atmanın ötesi: her görev gerçek bir aracın sınıfıdır (kütle, yörünge, yolculuk süresi gerçek görevden);
gereken itki ve fırlatıcı seçimi orbital.py'deki gerçek fizikle hesaplanır. Oyuncu bir fırlatıcı seçer; yük
o fırlatıcının alçak yörünge kapasitesini (üst kademeleriyle birlikte) aşıyorsa fırlatma olanaksızdır.

GERÇEK VERİ (kamuya açık görev bilgileri; kaynak listesi README 5.2'de):
  kütleler, yörünge yükseklikleri, yolculuk süreleri, rota ve C3 değerleri her kalemin "ref" metninde.
  Fırlatıcı alçak yörünge kapasiteleri: Electron ~300 kg, Falcon 9 (tek kullanımlık) 22.800 kg,
  Falcon Heavy (tek kullanımlık) 63.800 kg, SLS Block 1 95.000 kg (üretici/NASA yayınları).
VARSAYIM (oyun dengesi, gerçek değil):
  * Zaman ölçeği: 1 gerçek gün = 1 oyun dakikası (1 oyun saati = 60 gün). Mars'a 259 günlük Hohmann aktarımı
    ~4,3 oyun saati, yani ~2 gerçek dakika sürer. Yolculuk süreleri birbirine göre doğrudur.
  * Para ve Puan getirileri, yapım bedelleri, fırlatıcı güvenilirliği ve iniş riskleri oyun değerleridir.
  * Üst kademe Isp 350 s, yapı katsayısı ε 0,10 (kerosen/oksijen üst kademesi düzeyinde).
"""
import random

from . import orbital as O

DAY_PER_GAME_MIN = 1.0                     # 1 oyun dakikası = 1 gerçek gün
DAYS_PER_HOUR = 60.0 * DAY_PER_GAME_MIN    # saatlik tikte geçen gerçek gün
YR = 365.25

CATEGORIES = [("uydu", "UYDULAR", "satellite"), ("sonda", "SONDALAR", "rocket"), ("teleskop", "TELESKOPLAR", "eye"),
              ("istasyon", "İSTASYON", "home"), ("gezgin", "GEZGİNLER", "planet"), ("diger", "DİĞER", "star")]

LAUNCHERS = [
    {"key": "hafif", "name": "Hafif fırlatıcı", "ref": "Electron sınıfı", "leo": 300, "cost": 250, "pad": 1, "rel": 0.93},
    {"key": "orta", "name": "Orta fırlatıcı", "ref": "Falcon 9 sınıfı", "leo": 22800, "cost": 1200, "pad": 2, "rel": 0.99},
    {"key": "agir", "name": "Ağır fırlatıcı", "ref": "Falcon Heavy sınıfı", "leo": 63800, "cost": 2600, "pad": 3, "rel": 0.98},
    {"key": "super", "name": "Süper ağır fırlatıcı", "ref": "SLS Block 1 sınıfı", "leo": 95000, "cost": 6000, "pad": 3,
     "rel": 0.96},
]
LAUNCHER = {x["key"]: x for x in LAUNCHERS}


# ------------------------------------------------------------------ hedefler (rota)
def _dest_orbit(alt):
    dv, t = O.leo_to_orbit(alt)
    return {"dv": dv, "days": max(t / O.DAY, 0.05)}


def _dest_planet(target):
    c3, _vinf, tof = O.interplanetary(target)
    return {"dv": O.dv_from_leo(c3), "c3": c3, "days": tof / O.DAY}


def _dest_c3(c3, days):
    return {"dv": O.dv_from_leo(c3), "c3": c3, "days": days}


def _gto():
    d1, _d2, t = O.hohmann(O.MU_EARTH, O.R_EARTH + 200e3, O.R_EARTH + 35786e3)
    return {"dv": d1, "days": t / O.DAY}           # üst kademe GTO'ya bırakır; uydu kendi yakıtıyla daireselleşir


# (ad, hesap, açıklama). Kütleçekim yardımlı rotalar gerçek görevlerin fırlatma enerjisi (C3) ve süresidir.
DESTS = {
    "leo400": ("Alçak yörünge 400 km", lambda: _dest_orbit(400), "ISS yüksekliği"),
    "leo540": ("Alçak yörünge 540 km", lambda: _dest_orbit(540), "Hubble yüksekliği"),
    "sso700": ("Güneş eşzamanlı 700 km", lambda: _dest_orbit(700), "Kutup yörüngesi; her geçişte aynı yerel saat"),
    "meo": ("Orta yörünge 20.200 km", lambda: _dest_orbit(20200), "GPS takımyıldızı; dönem ~12 saat"),
    "gto": ("Yer eşzamanlı (GTO üzerinden)", _gto, "35.786 km; dönem 23 sa 56 dk"),
    "l2": ("Güneş-Dünya L2", lambda: {"dv": 3200.0, "days": 30.0},
           "1,5 milyon km; JWST 30 günde vardı (Δv ~3,2 km/s)"),
    "moon": ("Ay", lambda: {"dv": 3130.0, "days": 3.0}, "Ay'a aktarım itkisi ~3,13 km/s; Apollo ~3 gün"),
    "venus": ("Venüs (Hohmann)", lambda: _dest_planet("venus"), "Doğrudan aktarım"),
    "mars": ("Mars (Hohmann)", lambda: _dest_planet("mars"), "Doğrudan aktarım"),
    "jupiter": ("Jüpiter (Hohmann)", lambda: _dest_planet("jupiter"), "Doğrudan: yüksek enerji, kısa süre"),
    "jupiter_ga": ("Jüpiter (Dünya yardımı)", lambda: _dest_c3(31.1, 4.9 * YR), "Juno rotası: 4,9 yıl (2011→2016); C3 31,1 km²/s² (ULA görev özeti)"),
    "saturn": ("Satürn (Hohmann)", lambda: _dest_planet("saturn"), "Doğrudan: çok yüksek enerji"),
    "saturn_ga": ("Satürn (V-V-D-J yardımı)", lambda: _dest_c3(16.6, 6.7 * YR), "Cassini rotası: 6 yıl 261 gün; C3 16,6 km²/s² (NASA/JPL DESCANSO 17)"),
    "pluto": ("Plüton (Hohmann)", lambda: _dest_planet("pluto"), "Doğrudan: ~45 yıl"),
    "pluto_ga": ("Plüton (Jüpiter yardımı)", lambda: _dest_c3(157.75, 9.5 * YR),
                 "New Horizons rotası: 9,5 yıl; fırlatma gününe göre C3 157,7–163,9 km²/s² (JHU/APL); burada alt sınır"),
    "bennu": ("Bennu asteroidi", lambda: _dest_c3(29.3, 2.24 * YR), "OSIRIS-REx: ~2,2 yılda vardı; C3 29,3 km²/s² (ULA görev özeti)"),
    "dimorphos": ("Didymos-Dimorphos", lambda: _dest_c3(6.0, 306.0), "DART: 10 ayda çarptı; C3 pencere boyunca 3,44–7,66 km²/s²; burada 6,0 [VARSAYIM]"),
}

# ------------------------------------------------------------------ katalog
# mass: fırlatma kütlesi (kg, kendi yakıtı dahil). life: çalışma ömrü (gerçek gün). pay: ömür boyu toplam getiri
# (oyun değeri) {money, rp}; arrive: varışta tek seferlik. risk: iniş/yakalanma riski (oyun değeri).
KINDS = [
    {"key": "kupsat", "cat": "uydu", "name": "Küp uydu (3U)", "icon": "satellite", "mass": 4, "build": 60,
     "dests": ["leo400"], "life": 2 * YR, "pay": {"rp": 160},
     "ref": "3U CubeSat: ~4 kg, 10×10×30 cm; üniversite ve eğitim görevleri, 1–3 yıl",
     "desc": "Ucuz eğitim uydusu: öğrenci deneyleri ve teknoloji denemesi."},
    {"key": "haberlesme", "cat": "uydu", "name": "Haberleşme uydusu", "icon": "antenna", "mass": 3500, "build": 900,
     "dests": ["gto"], "life": 15 * YR, "pay": {"money": 4200},
     "ref": "Türksat 5A (2021): 3.500 kg, yer eşzamanlı yörünge (GEO); tasarım ömrü 15 yıl [VARSAYIM: tipik]",
     "desc": "TV, internet ve telefon yayını: düzenli gelir."},
    {"key": "gozlem", "cat": "uydu", "name": "Yer gözlem uydusu", "icon": "camera", "mass": 1060, "build": 700,
     "dests": ["sso700"], "life": 7 * YR, "pay": {"money": 2600, "rp": 120},
     "ref": "Göktürk-1 (2016): fırlatma kütlesi 1.060 kg (ESA), güneş eşzamanlı yörünge, ayrılma irtifası 695 km (eoPortal)",
     "desc": "Tarım, afet ve şehir haritaları: veri satışı."},
    {"key": "navigasyon", "cat": "uydu", "name": "Navigasyon uydusu", "icon": "satellite", "mass": 3681, "build": 1100,
     "dests": ["meo"], "life": 15 * YR, "pay": {"money": 3000},
     "ref": "GPS III: 3.681 kg, ~20.200 km yarı eşzamanlı orta yörünge, 15 yıl. Konum bulmak için en az 4 uydu görünmelidir",
     "desc": "4 ve üzeri navigasyon uydusu takımyıldızı kurunca hepsinin geliri ×1,8."},
    {"key": "sonda_venus", "cat": "sonda", "name": "Venüs yörünge sondası", "icon": "rocket", "mass": 1270, "build": 1300,
     "dests": ["venus"], "life": 8 * YR, "pay": {"rp": 300}, "arrive": {"rp": 400}, "risk": 0.05,
     "ref": "Venus Express (2005): 1.270 kg, 153 günde vardı, 9 yıl 2 ay çalıştı",
     "desc": "Bulut ve atmosfer dinamiği."},
    {"key": "sonda_mars", "cat": "sonda", "name": "Mars yörünge sondası", "icon": "rocket", "mass": 2180, "build": 1600,
     "dests": ["mars"], "life": 10 * YR, "pay": {"rp": 600}, "arrive": {"rp": 500}, "risk": 0.06,
     "ref": "MRO (2005): 2.180 kg, ~7,5 ayda vardı; HiRISE kamerası 30 cm/piksel",
     "desc": "Yüksek çözünürlüklü harita, iniş yerleri ve gezginlere veri aktarımı."},
    {"key": "sonda_jupiter", "cat": "sonda", "name": "Jüpiter yörünge sondası", "icon": "rocket", "mass": 3625,
     "build": 2600, "tech": ["dsn"], "dests": ["jupiter_ga", "jupiter"], "life": 5 * YR, "pay": {"rp": 900},
     "arrive": {"rp": 1200}, "risk": 0.08,
     "ref": "Juno (2011): 3.625 kg, 2013'te Dünya yakın geçişi, 2016'da Jüpiter'de (4,9 yıl); 5,2 AB'de güneş paneli",
     "desc": "Kutup yörüngesinden manyetik alan ve iç yapı."},
    {"key": "sonda_saturn", "cat": "sonda", "name": "Satürn yörünge sondası", "icon": "rocket", "mass": 5712,
     "build": 3800, "tech": ["dsn", "rtg"], "dests": ["saturn_ga", "saturn"], "life": 13 * YR, "pay": {"rp": 1500},
     "arrive": {"rp": 1800}, "risk": 0.08,
     "ref": "Cassini (1997): 5.712 kg, Venüs-Venüs-Dünya-Jüpiter yardımıyla 6,7 yılda; 13 yıl çalıştı; RTG",
     "desc": "Halkalar, Titan ve Enceladus gayzerleri."},
    {"key": "sonda_pluto", "cat": "sonda", "name": "Plüton yakın geçiş sondası", "icon": "rocket", "mass": 478,
     "build": 1500, "tech": ["rtg"], "dests": ["pluto_ga", "pluto"], "life": 0, "pay": {}, "arrive": {"rp": 2200},
     "risk": 0.05, "flyby": True,
     "ref": "New Horizons (2006): 478 kg, Jüpiter yardımıyla 9,5 yılda Plüton; C3 157,7–163,9 km²/s² (JHU/APL)",
     "desc": "Tek geçişte bütün verileri toplar; yörüngeye girmez."},
    {"key": "tel_optik", "cat": "teleskop", "name": "Optik uzay teleskobu", "icon": "eye", "mass": 11110, "build": 3000,
     "dests": ["leo540"], "life": 15 * YR, "pay": {"rp": 2400},
     "ref": "Hubble (1990): 11.110 kg, ~540 km, 2,4 m ayna; atmosfer bulanıklığının üstünde",
     "desc": "Görünür ve morötesi gözlem: galaksiler, bulutsular."},
    {"key": "tel_ir", "cat": "teleskop", "name": "Kızılötesi uzay teleskobu", "icon": "eye", "mass": 6500, "build": 5000,
     "tech": ["dsn"], "dests": ["l2"], "life": 20 * YR, "pay": {"rp": 4000},
     "ref": "JWST (2021): 6.500 kg, 6,5 m ayna, L2'de güneş kalkanı arkasında 50 K altında; yaklaşık 1 ayda L2'ye",
     "desc": "İlk galaksiler ve ötegezegen atmosferleri. Soğuk kalmak için L2 gerekir."},
    {"key": "tel_xray", "cat": "teleskop", "name": "X-ışını teleskobu", "icon": "eye", "mass": 2300, "build": 1800,
     "dests": ["leo540"], "life": 3 * YR, "pay": {"rp": 1200},
     "ref": "XRISM (2023): ~2.300 kg, ~550 km. X-ışınları atmosferi geçemez: yalnız uzaydan gözlenir",
     "desc": "Kara delikler ve sıcak gökada kümesi gazı."},
    {"key": "ist_modul", "cat": "istasyon", "name": "İstasyon modülü", "icon": "home", "mass": 20000, "build": 4000,
     "dests": ["leo400"], "life": 25 * YR, "pay": {"rp": 2800}, "upkeep": 10, "max": 6,
     "ref": "Zarya (1998) 19.323 kg, Tianhe (2021) 22.500 kg; ~400 km'de atmosfer sürtünmesi yörüngeyi alçaltır",
     "desc": "Her modül araştırma üretir; ikmal yoksa saatlik bakım (yörünge yükseltme) bedeli öder."},
    {"key": "ikmal", "cat": "istasyon", "name": "Kargo ikmali", "icon": "box", "mass": 9000, "build": 600,
     "dests": ["leo400"], "life": 0, "pay": {}, "needs": "ist_modul", "supply": 180.0,
     "ref": "Dragon kargo sınıfı: istasyona 3.307 kg kargo [araç + kargo toplam kütlesi VARSAYIM]",
     "desc": "İstasyona 180 günlük erzak/yakıt: bu sürede bakım bedeli yok, araştırma ×1,5."},
    {"key": "gez_ay", "cat": "gezgin", "name": "Ay gezgini", "icon": "planet", "mass": 3780, "build": 1500,
     "tech": ["lander"], "dests": ["moon"], "life": 4 * YR, "pay": {"rp": 900}, "risk": 0.08, "rover": "solar",
     "speed": 1.0, "ref": "Chang'e-4 + Yutu-2 (2018): iniş aracıyla 3.780 kg, gezgin ~140 kg; Ay'ın uzak yüzü",
     "desc": "Regolit ve yeraltı katmanları (radar)."},
    {"key": "gez_mars", "cat": "gezgin", "name": "Mars gezgini (güneş)", "icon": "planet", "mass": 1063, "build": 1800,
     "tech": ["lander"], "dests": ["mars"], "life": 15 * YR, "pay": {"rp": 1400}, "risk": 0.12, "rover": "dust",
     "speed": 8.8,
     "ref": "Opportunity (2003): toplam 1.063 kg, gezgin 185 kg; 14 yılda 45,16 km; 2018 küresel toz fırtınasında sustu",
     "desc": "Panelde toz birikir; toz şeytanları zaman zaman temizler (gerçek olaylar). Güç biterse görev biter."},
    {"key": "gez_mars_rtg", "cat": "gezgin", "name": "Mars gezgini (RTG)", "icon": "planet", "mass": 3893, "build": 3200,
     "tech": ["lander", "rtg"], "dests": ["mars"], "life": 14 * YR, "pay": {"rp": 2400}, "risk": 0.10, "rover": "rtg",
     "speed": 7.5,
     "ref": "Curiosity (2011): toplam 3.893 kg, gezgin 899 kg; MMRTG (Pu-238 yarı ömrü 87,7 yıl), tasarım ömrü 14 yıl",
     "desc": "Toz fırtınasından etkilenmez; güç yavaşça azalır."},
    {"key": "ornek", "cat": "diger", "name": "Asteroitten örnek getirme", "icon": "box", "mass": 2110, "build": 3000,
     "tech": ["lander"], "dests": ["bennu"], "life": 0, "pay": {}, "arrive": {"rp": 300}, "risk": 0.06,
     "back": 4.8 * YR, "ret": {"rp": 2500, "money": 800, "rep": 5},
     "ref": "OSIRIS-REx (2016): 2.110 kg; Bennu'dan 121,6 g örnek 2023'te Dünya'ya indi (toplam 7 yıl)",
     "desc": "Varışta küçük ödül; asıl ödül örnek kapsülü Dünya'ya dönünce."},
    {"key": "dart", "cat": "diger", "name": "Gezegen savunması (çarpma)", "icon": "warning", "mass": 610, "build": 1100,
     "dests": ["dimorphos"], "life": 0, "pay": {}, "arrive": {"rp": 1000, "rep": 8}, "risk": 0.05, "flyby": True,
     "ref": "DART (2021): 610 kg, Dimorphos'a ~6,6 km/s ile çarptı; yörünge dönemi 11 sa 52 dk'dan 32 dk kısaldı",
     "desc": "Bir asteroidin yörüngesini çarparak değiştirme denemesi."},
]
KIND = {k["key"]: k for k in KINDS}
UPPER_ISP, UPPER_EPS = 350.0, 0.10


def dest(key):
    name, fn, note = DESTS[key]
    d = dict(fn())
    d.update(key=key, name=name, note=note)
    return d


def plan(game, kind_key, dest_key=None, launcher_key=None):
    """Fırlatma planı: fizik + bedel + engeller. Arayüz ve fırlatma aynı hesabı kullanır."""
    k = KIND[kind_key]
    dk = dest_key if dest_key in k["dests"] else k["dests"][0]
    d = dest(dk)
    m0, stages = O.initial_mass(k["mass"], d["dv"], UPPER_ISP, UPPER_EPS)
    pad = game.lvl("pads") if game is not None else 3
    best = None
    for L in LAUNCHERS:
        if m0 is not None and m0 <= L["leo"] and L["pad"] <= max(1, pad):
            best = L
            break
    lk = launcher_key if launcher_key in LAUNCHER else (best["key"] if best else LAUNCHERS[-1]["key"])
    L = LAUNCHER[lk]
    why = []
    if m0 is None:
        why.append("Bu itki üç kademeyle bile aşılamıyor")
    elif m0 > L["leo"]:
        why.append(f"Yük + üst kademe {m0 / 1000:.1f} t > {L['name'].lower()} kapasitesi {L['leo'] / 1000:.1f} t")
    if L["pad"] > max(1, pad):
        why.append(f"{L['name']} için rampa seviyesi {L['pad']} gerekli")
    if game is not None:
        miss = [t for t in k.get("tech", []) if not game.has_tech(t)]
        if miss:
            from . import data as D
            why.append("Araştırma gerekli: " + ", ".join(D.RESEARCH_BY_KEY[t]["name"] for t in miss if t in D.RESEARCH_BY_KEY))
        if k.get("needs") and not count(game, k["needs"]):
            why.append("Önce bir istasyon modülü yörüngede olmalı")
        if k.get("max") and count(game, k["key"]) >= k["max"]:
            why.append(f"En fazla {k['max']} adet")
    cost = k["build"] + L["cost"]
    if game is not None and game.money < cost:
        why.append(f"{cost} Para gerekli")
    return {"kind": k, "dest": d, "launcher": L, "best": best, "m0": m0, "stages": stages, "cost": cost,
            "travel_days": d["days"], "game_min": d["days"] / DAY_PER_GAME_MIN, "ok": not why, "why": why,
            "risk": 1.0 - L["rel"] * (1.0 - k.get("risk", 0.0))}


# ------------------------------------------------------------------ oyun durumu
def state(game):
    return game.s.setdefault("space", {"assets": [], "seq": 0, "log": []})


def count(game, kind_key, states=("active",)):
    return sum(1 for a in state(game)["assets"] if a["kind"] == kind_key and a["state"] in states)


def launch(game, kind_key, dest_key=None, launcher_key=None, rng=random):
    p = plan(game, kind_key, dest_key, launcher_key)
    if not p["ok"]:
        return False, p["why"][0]
    if not game.spend(p["cost"]):
        return False, f"{p['cost']} Para gerekli"
    st = state(game)
    st["seq"] += 1
    k = p["kind"]
    n = sum(1 for a in st["assets"] if a["kind"] == k["key"]) + 1
    a = {"id": st["seq"], "kind": k["key"], "name": f"{k['name']}-{n}", "dest": p["dest"]["key"],
         "launcher": p["launcher"]["key"], "state": "transit", "t0": game.minutes, "travel": p["travel_days"],
         "power": 1.0, "km": 0.0, "supply": 0.0, "earned": {"money": 0.0, "rp": 0.0}}
    if rng.random() > p["launcher"]["rel"]:
        a["state"] = "lost"
        a["why"] = "Fırlatma başarısız"
        st["assets"].append(a)
        game.log(f"{a['name']}: fırlatma başarısız oldu.", "bad")
        game.notify(f"{a['name']} fırlatmada kaybedildi", "red", "warning", "alarm")
        return True, "Fırlatma başarısız"
    st["assets"].append(a)
    game.add_xp(10 + k["build"] // 100)
    game.log(f"{a['name']} fırlatıldı → {p['dest']['name']} ({_dur(p['travel_days'])}).", "good")
    game.notify(f"{a['name']} fırlatıldı", "cyan", k["icon"], "whoosh")
    return True, ""


def _dur(days):
    if days < 1.0:
        return f"{days * 24:.0f} saat"
    if days < 400:
        return f"{days:.0f} gün"
    return f"{days / YR:.1f} yıl"


def elapsed_days(game, a):
    return (game.minutes - a["t0"]) * DAY_PER_GAME_MIN


def progress(game, a):
    if a["state"] in ("transit", "return"):
        return min(1.0, elapsed_days(game, a) / max(1e-6, a["travel"]))
    if a["state"] == "active":
        life = KIND[a["kind"]]["life"]
        return min(1.0, elapsed_days(game, a) / life) if life else 1.0
    return 1.0


def _reward(game, a, pay, k=1.0, tag=""):
    m, r = pay.get("money", 0) * k, pay.get("rp", 0) * k
    a["earned"]["money"] += m
    a["earned"]["rp"] += r
    return m, r


def tick(game, rng=random):
    """Saatlik (oyun saati = 60 gerçek gün). Yolculuk, varış/iniş, işletme getirisi, güç, ikmal, ömür sonu."""
    st = state(game)
    nav = count(game, "navigasyon")
    tot_m = tot_r = 0.0
    for a in st["assets"]:
        k = KIND[a["kind"]]
        if a["state"] == "transit" and elapsed_days(game, a) >= a["travel"]:
            if rng.random() < k.get("risk", 0.0):
                a["state"], a["why"] = "lost", ("İnişte kaybedildi" if k.get("rover") else "Varışta kaybedildi")
                game.log(f"{a['name']}: {a['why'].lower()}.", "bad")
                game.notify(f"{a['name']}: {a['why']}", "red", "warning", "alarm")
                continue
            m, r = _reward(game, a, k.get("arrive", {}))
            tot_m, tot_r = tot_m + m, tot_r + r
            if k.get("arrive", {}).get("rep"):
                game.s["agency"]["rep"] = min(100, game.s["agency"]["rep"] + k["arrive"]["rep"])
            if k["key"] == "ikmal":
                mods = [b for b in st["assets"] if b["kind"] == "ist_modul" and b["state"] == "active"]
                for b in mods:
                    b["supply"] += k["supply"]
                a["state"] = "done"
                game.log(f"{a['name']} istasyona kenetlendi: {k['supply']:.0f} günlük ikmal.", "good")
                continue
            if k.get("back"):
                a["state"], a["t0"], a["travel"] = "return", game.minutes, k["back"]
                game.log(f"{a['name']} hedefe vardı, örnek alındı; dönüş {_dur(k['back'])}.", "good")
                continue
            a["state"], a["t0"] = ("done" if k.get("flyby") else "active"), game.minutes
            game.log(f"{a['name']} hedefe ulaştı ({DESTS[a['dest']][0]}).", "good")
            game.notify(f"{a['name']} hedefte!", "green", k["icon"], "success")
            continue
        if a["state"] == "return" and elapsed_days(game, a) >= a["travel"]:
            m, r = _reward(game, a, k["ret"])
            tot_m, tot_r = tot_m + m, tot_r + r
            game.s["agency"]["rep"] = min(100, game.s["agency"]["rep"] + k["ret"].get("rep", 0))
            a["state"] = "done"
            game.log(f"{a['name']}: örnek kapsülü Dünya'ya indi!", "good")
            game.notify(f"{a['name']}: örnek Dünya'da!", "gold", "trophy", "success")
            continue
        if a["state"] != "active":
            continue
        life = k["life"]
        hrs = max(1.0, life / DAYS_PER_HOUR)
        mult = 1.0
        if k["key"] == "navigasyon" and nav >= 4:
            mult = 1.8                                       # en az 4 uydu: 3B konum + saat
        if k["key"] == "ist_modul":
            if a["supply"] > 0:
                a["supply"] = max(0.0, a["supply"] - DAYS_PER_HOUR)
                mult = 1.5
            else:
                game.spend(min(game.money, k["upkeep"]))      # yörünge yükseltme yakıtı ve erzak
        if k.get("rover"):
            _rover_power(a, k, rng)
            mult *= a["power"]
            a["km"] += k["speed"] * DAYS_PER_HOUR * a["power"] / 1000.0
        m, r = _reward(game, a, k["pay"], mult / hrs)
        tot_m, tot_r = tot_m + m, tot_r + r
        if elapsed_days(game, a) >= life or a["power"] < 0.25:
            a["state"] = "done"
            reason = "güç yetersiz" if a["power"] < 0.25 else "ömrünü tamamladı"
            game.log(f"{a['name']} {reason} (toplam {a['earned']['rp']:.0f} Puan, {a['earned']['money']:.0f} Para).", "info")
    if tot_m or tot_r:
        st.setdefault("acc", [0.0, 0.0])
        st["acc"][0] += tot_m
        st["acc"][1] += tot_r
        wm, wr = int(st["acc"][0]), int(st["acc"][1])
        st["acc"][0] -= wm
        st["acc"][1] -= wr
        if wm or wr:
            game.earn(wm, wr)
    return tot_m, tot_r


def _rover_power(a, k, rng):
    """Güç modeli. RTG: Pu-238 bozunumu (yarı ömür 87,7 yıl) + ısıl çift yıpranması [VARSAYIM yılda %3]. Güneş (Mars):
    toz birikimi [VARSAYIM 60 günde %8] ve toz şeytanı temizliği [VARSAYIM tik başına %20 olasılık, +%25];
    küresel toz fırtınası [VARSAYIM tik başına %1,5] gücü %20'ye düşürür (Opportunity 2018). Ay: gece/gündüz
    döngüsünü ısıtıcıyla geçirir, güç sabit."""
    yrs = DAYS_PER_HOUR / YR
    if k["rover"] == "rtg":
        a["power"] *= 0.5 ** (yrs / 87.7) * (1.0 - 0.03) ** yrs
    elif k["rover"] == "dust":
        a["power"] *= 0.92
        if rng.random() < 0.20:
            a["power"] = min(1.0, a["power"] + 0.25)
        if rng.random() < 0.015:
            a["power"] *= 0.2


def summary(game):
    st = state(game)
    act = [a for a in st["assets"] if a["state"] == "active"]
    by = {}
    for a in act:
        by[KIND[a["kind"]]["cat"]] = by.get(KIND[a["kind"]]["cat"], 0) + 1
    return {"active": len(act), "transit": sum(a["state"] in ("transit", "return") for a in st["assets"]),
            "lost": sum(a["state"] == "lost" for a in st["assets"]), "by_cat": by}
