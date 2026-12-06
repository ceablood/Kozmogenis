# -*- coding: utf-8 -*-
"""
KOZMOGENİS // ORGANİZMALAR, EVRİM VE EKOSİSTEM
  MicrobialLifeEngine · FloraEvolutionEngine · FaunaEvolutionEngine · EvolutionEngine · EcosystemSimulationEngine

Model (oyun ölçeğinde, açıklanabilir):
  * Genom: sıcaklık optimumu/toleransı, basınç, kimyasal ve ışınım toleransı, metabolizma, beden boyu,
    hareket, algı, savunma, üreme hızı, beslenme, yaşam alanı, sosyallik.
  * Uygunluk (0..1): çevre koşulları genoma göre (Gauss sıcaklık eğrisi, eşik toleranslar, enerji erişimi).
  * Ekosistem: genelleştirilmiş Lotka–Volterra. Üreticiler taşıma kapasitesine kadar lojistik büyür,
    tüketiciler av biyokütlesinden verimle beslenir, ölen biyokütle döküntü havuzuna gider, ayrıştırıcılar
    döküntüyü besine çevirir. Karbon, azot, oksijen ve su havuzları bu akışlarla değişir.
  * Evrim: doğal seçilim (uygunluk eğimine doğru kayma), mutasyon, genetik sürüklenme (küçük popülasyonda
    büyük), darboğaz, coğrafi izolasyon (her biyom ayrı alt popülasyon) ve ayrışma eşiğini geçince türleşme;
    biyokütle eşik altına inince yok oluş.
  * Uyarlamalar (0..1, mutasyonla değişir; her birinin bir yararı ve bir bedeli vardır — yalnız yararının
    işe yaradığı ortamda seçilir):
      kriptobiyoz  — kuruma/donmaya dayanıklı uyku evresi (tardigradlar, bakteri sporları): sıcaklık ve ışınım
                     toleransı artar; büyüme yavaşlar.
      pigment      — UV koruyucu pigment (melanin, karotenoid; Deinococcus, likenler): yüzeyde ışınım dayanımı.
      sıcakkanlılık— iç ısı üretimi (kuşlar, memeliler): sıcaklık aralığı genişler; besin ihtiyacı artar,
                     oksijenli solunum gerekir.
      biyolüminesans — ışık üretimi (derin deniz canlıları, ateşböcekleri): karanlık yaşam alanında avlanma/eş
                     bulma yararı; aydınlık ortamda avcıya görünme bedeli.
      simbiyoz     — ortak yaşam (likenler, mikoriza, mercan–alg): fakir biyomlarda üreticinin kimyasal dayanımı ve
                     enerji erişimi artar; zengin biyomda ortağa pay bedeli.
  * Büyük evrimsel geçişler (seyrek): sudan karaya çıkış, karadan havaya (küçük bedenler), yer altına iniş;
    beslenme değişimi (otçul → hepçil → etçil). Yeni yaşam alanında uygunluk ata türünkünden yüksekse yeni bir
    tür doğar ("geçiş"). Kitlesel yok oluştan sonra boşalan nişlerde hayatta kalanların çeşitliliği artar
    ("adaptif radyasyon"); farklı soylardan türlerin benzer genoma ulaşması "yakınsak evrim" olarak kaydedilir.
Birimler: biyokütle "göreli birim"dir (biyom kapasitesi 100). Yıllar oyun yılıdır.
"""
from __future__ import annotations

import copy
import math
import random
from dataclasses import dataclass, field, replace

METABOLISM = ("fotosentez", "kemosentez", "anaerobik", "heterotrof")
DIET = ("üretici", "otçul", "etçil", "hepçil", "ayrıştırıcı")
HABITAT = ("su", "kara", "hava", "yeraltı", "buzaltı")
KINGDOM = ("mikrop", "bitki", "mantar", "hayvan")

# biyom -> kullanılabilir yaşam alanları ve taşıma kapasitesi çarpanı
BIOME_HABITATS = {
    "tropikal orman": ("kara", "hava", "su", "yeraltı"), "çöl": ("kara", "yeraltı", "hava"),
    "okyanus": ("su",), "resif": ("su",), "buzul": ("kara", "buzaltı", "su"), "buz altı okyanusu": ("buzaltı", "su"),
    "volkanik bölge": ("kara", "yeraltı"), "sıcak su kaynakları": ("su", "yeraltı"), "tuz ovası": ("kara",),
    "çorak ova": ("kara",), "yer altı mağaraları": ("yeraltı",), "toz ovası": ("kara", "yeraltı"),
    "kutup buzulu": ("buzaltı", "yeraltı"), "kanyon": ("kara", "yeraltı"), "regolit ovası": ("yeraltı",),
    "kalıcı gölgeli krater": ("yeraltı", "buzaltı"), "volkanik ova": ("kara",), "tessera yayla": ("kara",),
    "bulut kuşağı": ("hava",),
}
# biyomun gezegen ortalamasına göre sıcaklık farkı (°C; Dünya biyom iklimlerinin kaba ortalamaları)
BIOME_TEMP = {"tropikal orman": 12, "çöl": 15, "buzul": -30, "kutup buzulu": -40, "volkanik bölge": 45,
              "sıcak su kaynakları": 60, "resif": 10, "okyanus": 2, "tuz ovası": 10, "kalıcı gölgeli krater": -150}
BIOME_CAPACITY = {"tropikal orman": 1.6, "okyanus": 1.3, "resif": 1.5, "çöl": 0.35, "buzul": 0.3,
                  "buz altı okyanusu": 0.5, "volkanik bölge": 0.5, "sıcak su kaynakları": 0.8, "tuz ovası": 0.2}


@dataclass
class Genome:
    temp_opt: float = 20.0
    temp_tol: float = 25.0         # Gauss genişliği (°C)
    press_min: float = 0.3         # bar
    press_max: float = 5.0
    chem_tol: float = 0.3          # asit/tuz/kükürt dayanımı
    rad_tol: float = 0.2
    metabolism: str = "heterotrof"
    size: float = -5.0             # log10 metre (-6 bakteri, 0 = 1 m)
    speed: float = 0.0
    sense: float = 0.0
    defense: float = 0.2
    repro: float = 0.5
    diet: str = "üretici"
    habitat: str = "su"
    social: float = 0.0
    dormancy: float = 0.0          # kriptobiyoz
    pigment: float = 0.0           # UV koruyucu pigment
    endothermy: float = 0.0        # sıcakkanlılık
    glow: float = 0.0              # biyolüminesans
    symbiosis: float = 0.0         # ortak yaşam

    NUM = ("temp_opt", "temp_tol", "chem_tol", "rad_tol", "size", "speed", "sense", "defense", "repro", "social",
           "dormancy", "pigment", "endothermy", "glow", "symbiosis")
    SCALE = {"temp_opt": 60.0, "temp_tol": 40.0, "chem_tol": 1.0, "rad_tol": 1.0, "size": 6.0, "speed": 1.0,
             "sense": 1.0, "defense": 1.0, "repro": 1.0, "social": 1.0,
             "dormancy": 1.0, "pigment": 1.0, "endothermy": 1.0, "glow": 1.0, "symbiosis": 1.0}
    ADAPT = ("dormancy", "pigment", "endothermy", "glow", "symbiosis")
    ADAPT_TR = {"dormancy": "kriptobiyoz", "pigment": "UV pigmenti", "endothermy": "sıcakkanlılık",
                "glow": "biyolüminesans", "symbiosis": "simbiyoz"}

    def adaptations(self, thr=0.35):
        """Belirgin uyarlamalar (Türkçe adlarıyla)."""
        return [self.ADAPT_TR[k] for k in self.ADAPT if getattr(self, k) >= thr]

    def distance(self, o):
        """Normalize genetik uzaklık (türleşme ölçütü). Uyarlamalar yarım ağırlıkla sayılır: tek başına bir uyarlamanın
        sürüklenmesi türleşmeyi hızlandırmasın (eski tür sayısı dengesi korunur)."""
        d = sum(((getattr(self, k) - getattr(o, k)) / self.SCALE[k]) ** 2 * (0.25 if k in self.ADAPT else 1.0)
                for k in self.NUM)
        d += 0.5 * (self.metabolism != o.metabolism) + 0.5 * (self.diet != o.diet) + 0.3 * (self.habitat != o.habitat)
        return math.sqrt(d)

    def mutated(self, rng, rate=0.05):
        # sıcak yol (tür başına nesil adımında 4 kez): replace() yerine sığ kopya, sınırlar önceden hesaplı.
        # Rastgele sayı sırası eskisiyle aynıdır; sonuçlar birebir aynı kalır.
        g = copy.copy(self)
        d = g.__dict__
        gauss = rng.gauss
        for k, sc, lo, hi in _MUT:
            v = d[k] + gauss(0, rate) * sc
            d[k] = hi if v > hi else (lo if v < lo else v)
        return g


_MUT = tuple((k, Genome.SCALE[k] * 0.25,
              *{"temp_opt": (-60, 130), "temp_tol": (3, 60), "size": (-6.5, 1.5)}.get(k, (0.0, 1.0)))
             for k in Genome.NUM)


@dataclass
class Species:
    sid: int
    name: str
    kingdom: str
    genome: Genome
    biome: str
    biomass: float
    born_year: float = 0.0
    parent: int | None = None
    real: bool = False             # Dünya'da gerçekten var olan grup (temsilî özelliklerle)
    kurgusal: bool = False
    note: str = ""
    extinct_year: float | None = None
    discovered: bool = False
    lineage_genome: Genome | None = None      # türleşme ölçütü için ata genomu
    variance: float = 1.0                       # kalıtsal çeşitlilik (darboğazda düşer)

    @property
    def alive(self):
        return self.extinct_year is None

    @property
    def trophic(self):
        return {"üretici": 1, "ayrıştırıcı": 1, "otçul": 2, "hepçil": 2.5, "etçil": 3}[self.genome.diet]


def acidity(env, biome):
    """0..1 kimyasal stres: kükürt dioksit, tuz ve volkanik ortam."""
    return min(1.0, env.atmosphere.get("SO2", 0) * 50 + (0.6 if biome in ("tuz ovası", "volkanik bölge") else 0))


def local_temp(env, biome, habitat):
    """Yaşam alanının yerel sıcaklığı (°C): biyom iklimi + yer altı/buz altı/su tamponlaması."""
    T = env.temp_c + BIOME_TEMP.get(biome, 0) * (1.0 if env.pressure_bar and env.pressure_bar > 0.05 else 0.4)
    if habitat in ("yeraltı", "buzaltı"):
        T = max(T, -5.0 + env.internal_heat * 30) if T < 0 else min(T, 60 + env.internal_heat * 30)
    elif habitat == "su" and (env.oceans or env.surface_water > 0.05):
        T = max(-1.8, min(T, 35.0 if biome != "sıcak su kaynakları" else 80.0))
    if biome == "sıcak su kaynakları":
        T = 75.0
    return T


DARK_HABITATS = ("yeraltı", "buzaltı")


def is_dark(env, biome, habitat):
    return habitat in DARK_HABITATS or (habitat == "su" and (biome in ("okyanus", "buz altı okyanusu")
                                                             or env.irradiance < 60))


def fitness(g, env, biome):
    """0..1: bu genomun bu gezegen/biyomda yaşama ve çoğalma uygunluğu."""
    habs = BIOME_HABITATS.get(biome, ("kara",))
    if g.habitat not in habs:
        return 0.0
    T = local_temp(env, biome, g.habitat)
    animal_land = g.diet != "üretici" and g.habitat in ("kara", "hava")
    tol = g.temp_tol * (1.0 + 0.8 * g.dormancy) * (1.0 + 0.6 * g.endothermy * animal_land)
    ft = math.exp(-((T - g.temp_opt) / max(1.0, tol)) ** 2)
    p = env.pressure_bar if env.pressure_bar is not None else 1.0
    if g.habitat in ("yeraltı", "buzaltı", "su"):
        p = max(p, 1.0)          # su/kaya altında basınç sıvı suyu korur
    fp = 1.0 if g.press_min <= p <= g.press_max else 0.15
    acid = acidity(env, biome)
    poor = BIOME_CAPACITY.get(biome, 0.6) < 0.6
    sym = g.symbiosis if g.diet == "üretici" else 0.0
    chem_tol = g.chem_tol + 0.25 * sym * poor
    fc = 1.0 if chem_tol >= acid else max(0.0, 1.0 - (acid - chem_tol) * 2)
    surface = g.habitat in ("kara", "hava")
    rad = env.radiation * (0.15 if g.habitat in ("yeraltı", "buzaltı", "su") else 1.0)
    rad_tol = g.rad_tol + 0.3 * g.dormancy + 0.35 * g.pigment * surface
    fr = 1.0 if rad_tol >= rad else max(0.0, 1.0 - (rad - rad_tol) * 2.5)
    fe = 1.0
    if g.diet == "üretici":
        light = min(1.0, env.irradiance / 400.0) * (0.05 if g.habitat in ("yeraltı", "buzaltı") else 1.0)
        chem = min(1.0, env.geology + env.internal_heat * 0.5) * (1.4 if biome in ("sıcak su kaynakları", "volkanik bölge") else 1.0)
        fe = {"fotosentez": light, "kemosentez": min(1.0, chem), "anaerobik": 0.4 + 0.3 * chem}.get(g.metabolism, 0.1)
        if g.metabolism == "fotosentez" and env.atmosphere.get("CO2", 0) < 1e-4 and not env.oceans:
            fe *= 0.3
        fe *= 1.0 + 0.3 * sym * poor                     # likenler/mikoriza: fakir toprakta besin erişimi
    if g.metabolism == "heterotrof" and g.habitat != "su" and env.atmosphere.get("O2", 0) < 0.05 and g.size > -3:
        fe *= 0.25               # büyük, hareketli hayvanlar oksijenli solunuma dayanır
    # uyarlamaların bedelleri (yararı işe yaramayan ortamda seçilim aleyhine çalışır)
    cost = 1.0 - 0.2 * g.dormancy - 0.08 * g.pigment - 0.15 * g.endothermy - 0.1 * sym * (not poor)
    if g.endothermy > 0.05 and env.atmosphere.get("O2", 0) < 0.05 and g.habitat != "su":
        cost -= 0.3 * g.endothermy                        # iç ısı üretimi oksijenli solunum ister
    if g.glow > 0.0:
        cost += (0.12 if is_dark(env, biome, g.habitat) else -0.1) * g.glow
    return max(0.0, min(1.0, ft * fp * fc * fr * fe * max(0.0, cost)))


class Ecosystem:
    """Bir gezegendeki bütün biyomların besin ağı ve madde döngüleri."""

    def __init__(self, env, species, rng=None):
        self.env = env
        self.species = species                 # liste (tüm biyomlar)
        self.rng = rng or random.Random(7)
        self.detritus = {}                     # biyom -> döküntü biyokütlesi
        self.pools = {"karbon": 1.0, "azot": 1.0, "oksijen": env.atmosphere.get("O2", 0.0), "su": env.surface_water}
        self.flux = {"fotosentez": 0.0, "solunum": 0.0, "ayrıştırma": 0.0}

    def biomes(self):
        out = {}
        for s in self.species:
            if s.alive:
                out.setdefault(s.biome, []).append(s)
        return out

    def capacity(self, biome):
        return 100.0 * BIOME_CAPACITY.get(biome, 0.6) * (0.4 + 0.6 * min(1.0, self.pools["azot"]))

    def step(self, dt):
        """dt: yıl. Kararlılık için alt adımlarla tümleştirilir."""
        n = max(1, min(40, int(dt / 0.5) + 1))
        h = dt / n
        self._fit = {}                       # uygunluk önbelleği: genom ve çevre bir step() içinde değişmez
        self._biomes = self.biomes()         # tür listesi ve canlılık da alt adımlarda değişmez
        try:
            for _ in range(n):
                self._substep(h)
        finally:
            self._fit = None
            self._biomes = None

    def _substep(self, h):
        env = self.env
        photo = resp = decomp = 0.0
        for biome, sp in (getattr(self, "_biomes", None) or self.biomes()).items():
            K = self.capacity(biome)
            prod = [s for s in sp if s.genome.diet == "üretici"]
            P = sum(s.biomass for s in prod)
            det = self.detritus.get(biome, 0.0)
            new_det = 0.0
            cache = getattr(self, "_fit", None)
            if cache is None:
                fit = {s.sid: fitness(s.genome, env, biome) for s in sp}
            else:
                fit = {}
                for s in sp:
                    k = (s.sid, id(s.genome), biome)
                    f = cache.get(k)
                    if f is None:
                        f = cache[k] = fitness(s.genome, env, biome)
                    fit[s.sid] = f
            # üreticiler: ortak kapasite için yarışan lojistik büyüme
            for s in prod:
                # farklı türler arası rekabet katsayısı 0,5 (<1): niş ayrımıyla birlikte yaşayabilirler
                crowd = s.biomass + 0.5 * (P - s.biomass)
                r = 0.6 * (0.3 + s.genome.repro) * fit[s.sid]
                g = r * s.biomass * (1 - crowd / max(1e-6, K))
                die = 0.05 * s.biomass + (0.4 * s.biomass if fit[s.sid] < 0.05 else 0)
                s.biomass += (g - die) * h
                new_det += die * h
                if s.genome.metabolism == "fotosentez":
                    photo += max(0.0, g) * h
            # tüketiciler: av seçimi beslenmeye göre; saldırı = algı+hız, av savunması azaltır
            cons = [s for s in sp if s.genome.diet in ("otçul", "etçil", "hepçil")]
            for c in cons:
                prey = [p for p in sp if p is not c and p.biomass > 0 and self._eats(c, p)]
                # Holling tip II: kişi başı alım doyar (avcı avı sınırsız tüketemez)
                # metabolik ölçekleme (Kleiber): küçük canlıların kütle başına alım ve ölüm hızı yüksektir ~ M^-1/4
                ks = 10 ** (-0.25 * c.genome.size)
                hunt = {"etçil": 5.0, "hepçil": 1.5}.get(c.genome.diet, 1.0)     # avcılar avını etkin arar
                a = 0.1 * ks * hunt * (0.5 + c.genome.sense + c.genome.speed) / 1.5
                cap = 1.0 * ks          # yılda en çok ~kendi kütlesi x ks kadar besin (tüketiciler üretimin küçük bir kısmını yer)
                # sığınak: avın küçük bir kısmı her zaman ulaşılmaz (ör. derinlik, gizlenme) -> av tükenmez
                # üreticilerin ~%40'ı (kök, tohum, derindeki hücreler) otlanamaz; hayvan avının %10'u + 0,5 birimi sığınakta
                vis = {p.sid: max(0.0, (0.6 * p.biomass - 2.0) if p.genome.diet == "üretici" else (0.9 * p.biomass - 0.5))
                       * (1.2 - p.genome.defense) for p in prey}
                avail = sum(vis.values())
                # Beddington–DeAngelis: doyma (kütleye göre üst sınır) + avcılar arası girişim (kalabalık avcı az yer)
                per = a * avail / (1 + a * avail / cap + 0.15 * c.biomass)
                want = per * c.biomass * h
                intake = 0.0
                for p in prey:
                    share = vis[p.sid] / max(1e-9, avail)
                    eaten = min(p.biomass * 0.3, want * share)
                    p.biomass -= eaten
                    intake += eaten
                gain = 0.12 * intake * (0.3 + 0.7 * fit[c.sid]) / max(1e-6, h)
                # yoğunluğa bağlı ölüm (tür içi rekabet, hastalık): kalabalık popülasyon kendini sınırlar
                mort = (0.04 * ks * (1 + 0.15 * c.biomass) + (0.5 if fit[c.sid] < 0.05 else 0)) * c.biomass
                c.biomass += (gain - mort) * h
                new_det += mort * h
                resp += intake * 0.88
            # ayrıştırıcılar döküntüyü besine (azot) çevirir
            decs = [s for s in sp if s.genome.diet == "ayrıştırıcı"]
            D = sum(s.biomass for s in decs)
            used = min(det, 0.02 * D * det * h) if D > 0 else det * 0.01 * h
            for s in decs:
                s.biomass += (0.3 * used * (s.biomass / max(1e-6, D)) - 0.04 * s.biomass * h) * fit[s.sid]
            decomp += used
            self.detritus[biome] = max(0.0, det + new_det - used)
            for s in sp:
                if s.biomass < 1e-3 and s.alive:
                    s.biomass = 0.0
        self.flux = {"fotosentez": photo, "solunum": resp, "ayrıştırma": decomp}
        # döngüler (göreli): fotosentez CO2 bağlar, O2 açar; solunum ve ayrıştırma tersine; ayrıştırma azotu geri döndürür
        self.pools["karbon"] = max(0.05, self.pools["karbon"] + (resp + decomp - photo) * 1e-4)
        self.pools["oksijen"] = max(0.0, min(0.35, self.pools["oksijen"] + (photo - resp - decomp) * 2e-6))
        self.pools["azot"] = max(0.05, min(1.5, self.pools["azot"] + decomp * 2e-4 - 1e-4 * sum(self.detritus.values()) * 1e-2))
        self.pools["su"] = self.env.surface_water

    @staticmethod
    def _eats(c, p):
        d = c.genome.diet
        if d == "otçul":
            return p.genome.diet == "üretici" and p.kingdom in ("bitki", "mikrop")
        if d == "etçil":
            return p.genome.diet in ("otçul", "hepçil") and p.genome.size <= c.genome.size + 0.5
        if d == "hepçil":       # meyve/tohum/yaprak (boydan bağımsız) + küçük otçullar
            return p.genome.diet == "üretici" or (p.genome.diet == "otçul" and p.genome.size <= c.genome.size + 0.3)
        return False

    def food_web(self):
        """(avcı, av) çiftleri: arayüzde besin ağı çizimi için."""
        out = []
        for biome, sp in self.biomes().items():
            for c in sp:
                for p in sp:
                    if p is not c and self._eats(c, p):
                        out.append((c.sid, p.sid))
        return out


class Evolution:
    """Nesiller boyu değişim. step(dt) evrimsel zaman ölçeğinde (binlerce–milyonlarca yıl) çağrılır."""

    SPECIATION_D = 0.55
    BOTTLENECK = 2.0

    def __init__(self, env, species, rng, namer):
        self.env, self.species, self.rng, self.namer = env, species, rng, namer
        self.next_id = max([s.sid for s in species] + [0]) + 1
        self.log = []                          # (olay, tür, veri)

    def step(self, dt_years, year):
        gens = dt_years / 1e4                  # oyun ölçeği: 10.000 yılda bir "nesil adımı"
        if gens <= 0:
            return
        for s in list(self.species):
            if not s.alive:
                continue
            if s.biomass <= 1e-3:
                s.extinct_year = year
                self.log.append(("yok_olus", s, {}))
                continue
            if s.real:
                continue                       # gerçek Dünya grupları değiştirilmez (temsilî, kurgusal evrim yok)
            # darboğaz: küçük popülasyonda çeşitlilik azalır, sürüklenme artar
            if s.biomass < self.BOTTLENECK and s.variance > 0.3:
                s.variance *= 0.6
                inb = self.__dict__.setdefault("_in_bn", set())
                if s.sid not in inb:                        # zaman çizelgesine darboğaza girişte bir kez yazılır
                    inb.add(s.sid)
                    self.log.append(("darbogaz", s, {"biyokutle": s.biomass}))
            elif s.biomass > 2 * self.BOTTLENECK:
                self.__dict__.get("_in_bn", set()).discard(s.sid)
            drift = 0.05 / math.sqrt(max(0.05, s.biomass))
            rate = min(0.5, 0.02 * gens * s.variance + drift * math.sqrt(gens) * 0.2)
            # doğal seçilim: birkaç mutant dener, uygunluğu en yüksek olana doğru kayar
            base = fitness(s.genome, self.env, s.biome)
            best, bf = s.genome, base
            neutral = []
            for _ in range(4):
                m = s.genome.mutated(self.rng, rate)
                f = fitness(m, self.env, s.biome) + self.rng.gauss(0, drift * 0.05)
                if f > bf:
                    best, bf = m, f
                elif f >= base * 0.97:
                    neutral.append(m)
            # nötr evrim: uygunluğu neredeyse aynı varyantlar sürüklenmeyle yayılabilir (optimumdaki türler de değişir)
            if best is s.genome and neutral and self.rng.random() < min(0.9, 0.35 + drift):
                best = self.rng.choice(neutral)
            s.genome = best
            s.variance = min(1.0, s.variance + 0.02 * gens)
            if s.lineage_genome is None:
                s.lineage_genome = replace(s.genome)
            if s.genome.distance(s.lineage_genome) > self.SPECIATION_D and s.biomass > 0.5:
                self._speciate(s, year)
        # coğrafi izolasyon: arada bir başka biyoma göç eden alt popülasyon ayrı evrilir
        for s in list(self.species):
            if s.alive and not s.real and s.biomass > 20 and self.rng.random() < min(0.3, 0.02 * gens):
                self._colonize(s, year)
        # büyük geçişler: yaşam alanı ya da beslenme değişimi (seyrek)
        for s in list(self.species):
            if s.alive and not s.real and s.kingdom == "hayvan" and s.biomass > 5 \
                    and self.rng.random() < min(0.15, self.TRANSITION_P * gens):
                self._transition(s, year)
        self._radiation_check(year, gens)
        if self.rng.random() < min(1.0, 0.05 * gens):
            self._convergence(year)

    TRANSITION_P = 0.004
    # yaşam alanı geçişleri ve koşulları (Dünya tarihindeki örnekler: balıkların karaya çıkışı ~375 milyon yıl önce,
    # böceklerde ve kuşlarda uçuş, mağara canlılarında yer altına iniş)
    HABITAT_STEPS = {"su": ("kara",), "kara": ("hava", "yeraltı", "su"), "yeraltı": ("kara",), "buzaltı": ("su",)}
    DIET_STEPS = {"otçul": ("hepçil",), "hepçil": ("etçil", "otçul"), "etçil": ("hepçil",)}

    def _transition(self, s, year):
        g0 = s.genome
        base = fitness(g0, self.env, s.biome)
        cands = []
        for hab in self.HABITAT_STEPS.get(g0.habitat, ()):
            if hab == "hava" and g0.size > -0.3:
                continue                                       # uçuş küçük ve hafif bedenle evrilir
            g = replace(g0, habitat=hab, speed=min(1.0, g0.speed + (0.2 if hab == "hava" else 0.0)))
            cands.append(("yaşam alanı", f"{g0.habitat} → {hab}", g))
        for d in self.DIET_STEPS.get(g0.diet, ()):
            g = replace(g0, diet=d, size=min(1.5, g0.size + (0.4 if d == "etçil" else 0.0)))
            cands.append(("beslenme", f"{g0.diet} → {d}", g))
        # geçişi kolaylaştıran şey boş niştir (Dünya'da karaya ilk çıkanların rakibi yoktu): hedef nişte daha az tür
        # varsa uygunluk biraz düşük olsa bile (≥%85) yeni soy tutunabilir
        here = [o for o in self.species if o.alive and o.biome == s.biome and o is not s]

        def crowd(kind, g):
            if kind == "yaşam alanı":
                return sum(1 for o in here if o.genome.habitat == g.habitat and o.genome.diet != "üretici")
            return sum(1 for o in here if o.genome.diet == g.diet)

        best = None
        for kind, label, g in cands:
            f = fitness(g, self.env, s.biome)
            if f < 0.2 or f < base * 0.85:
                continue
            if kind == "beslenme":
                tmp = Species(-1, "", s.kingdom, g, s.biome, 1.0)
                if not any(Ecosystem._eats(tmp, o) for o in here):
                    continue                                   # yiyecek yoksa beslenme değişimi tutunmaz
            c_new, c_old = crowd(kind, g), crowd(kind, g0) + 1
            if c_new >= c_old and f <= base * 1.05:
                continue                                       # ne daha boş nişte ne daha uygun
            score = f / (1.0 + c_new)
            if best is None or score > best[3]:
                best = (kind, label, g, score)
        if best is None:
            return
        kind, label, g, f = best
        child = Species(self.next_id, self.namer(s), s.kingdom, g, s.biome, min(2.0, s.biomass * 0.2), year, s.sid,
                        False, True, f"{s.name} soyundan {kind} geçişi: {label}")
        child.lineage_genome = replace(g)
        child.variance = 0.8
        self.next_id += 1
        s.biomass -= child.biomass
        self.species.append(child)
        self.log.append(("gecis", child, {"ata": s.name, "tur": kind, "degisim": label}))

    def _radiation_check(self, year, gens):
        """Kitlesel yok oluştan sonra (son adımda canlı türlerin ≥%40'ı yok olduysa) hayatta kalanların çeşitliliği
        artar ve türleşme kolaylaşır — Kretase–Paleojen sonrası memelilerin çeşitlenmesi gibi."""
        alive = [s for s in self.species if s.alive]
        prev = getattr(self, "_alive_prev", None)
        self._alive_prev = len(alive)
        if prev and prev >= 5 and len(alive) <= prev * 0.6:
            for s in alive:
                if not s.real:
                    s.variance = 1.0
            self.radiation_until = year + 5e5
            if alive:
                self.log.append(("radyasyon", alive[0], {"once": prev, "sonra": len(alive)}))
        self.SPECIATION_D = 0.4 if year < getattr(self, "radiation_until", -1) else type(self).SPECIATION_D

    def _convergence(self, year):
        """Farklı soylardan, farklı biyomlarda yaşayan iki türün genomu çok benzerse (yakınsak evrim; ör. köpekbalığı ve
        yunusun beden biçimi) bir kez kaydedilir. "Atalar farklıydı" ölçütü ata türlerin kayıtlı (son) genomudur."""
        seen = getattr(self, "_conv_seen", set())
        self._conv_seen = seen
        alive = [s for s in self.species if s.alive and not s.real and s.kingdom == "hayvan"]
        if len(alive) > 200:
            alive = self.rng.sample(alive, 200)              # çift taraması O(n²): büyük ağaçlarda örneklem

        by = {o.sid: o for o in self.species}

        for i, a in enumerate(alive):
            pa = by.get(a.parent)
            if pa is None:
                continue
            for b in alive[i + 1:]:
                if a.biome == b.biome or (a.sid, b.sid) in seen:
                    continue
                pb = by.get(b.parent)
                # yakınsama: bugün çok benzerler ama ataları birbirinden belirgin biçimde farklıydı
                if pb is not None and pb is not pa and a.genome.habitat == b.genome.habitat \
                        and a.genome.diet == b.genome.diet and a.genome.distance(b.genome) < 0.25 \
                        and pa.genome.distance(pb.genome) > 0.5:
                    seen.add((a.sid, b.sid))
                    self.log.append(("yakinsak", a, {"diger": b.name, "biyom": b.biome}))
                    return

    def _speciate(self, s, year):
        child = Species(self.next_id, self.namer(s), s.kingdom, replace(s.genome), s.biome, s.biomass * 0.4,
                        year, s.sid, False, True, f"{s.name} soyundan türleşme")
        self.next_id += 1
        child.lineage_genome = replace(child.genome)
        s.biomass *= 0.6
        s.lineage_genome = replace(s.genome)
        self.species.append(child)
        self.log.append(("turlesme", child, {"ata": s.name}))

    def _colonize(self, s, year):
        from .biology import BIOME_HABITATS as BH
        options = [b for b in self.env.biomes if b != s.biome and s.genome.habitat in BH.get(b, ())
                   and not any(o.alive and o.biome == b and o.parent == s.sid for o in self.species)]
        if not options:
            return
        b = self.rng.choice(options)
        if fitness(s.genome, self.env, b) < 0.1:
            return
        sub = Species(self.next_id, s.name, s.kingdom, replace(s.genome), b, 2.0, year, s.sid, False, True,
                      f"{s.biome} → {b} göçü (izole alt popülasyon)")
        sub.lineage_genome = replace(s.genome)
        sub.variance = 0.5
        self.next_id += 1
        s.biomass -= 2.0
        self.species.append(sub)
        self.log.append(("goc", sub, {"from": s.biome, "to": b}))
