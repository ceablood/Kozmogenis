# -*- coding: utf-8 -*-
"""
DERİN UZAY CANLI VERİSİ — uzay sondaları ve uzay teleskoplarından gelen gerçek veriler (API anahtarı yok)
  * NASA/JPL Horizons API (ssd.jpl.nasa.gov/api/horizons.api): her araç için güneş merkezli ekliptik boylam/enlem,
    Güneş'e ve Dünya'ya uzaklık (AB), uzaklaşma hızları (km/s) ve ışığın araçtan Dünya'ya gelme süresi.
  * NASA DSN Now (eyes.nasa.gov/dsn/data/dsn.xml): Derin Uzay Ağı'nın Goldstone, Madrid ve Canberra antenlerinin şu an
    hangi araçla konuştuğu, aşağı bağlantı veri hızı (bit/s), bant, gidiş-dönüş ışık süresi. Araç adları DSN Now'ın
    kendi yapılandırmasından (eyes.nasa.gov/apps/dsn-now/config.xml) alınıp data/dsn_names.json'a kaydedildi.
  * ESA/Webb ve ESA/Hubble görüntü akışları (esawebb.org/images/feed, esahubble.org/images/feed): iki teleskobun en yeni
    yayımlanmış bilim görüntüleri (CC BY 4.0; künye: ESA/Webb, NASA & CSA · ESA/Hubble & NASA).
Tarayıcıda DSN ve ESA akışları canlı çekilir (hepsi CORS izni verir). Horizons tarayıcıdan okumaya izin vermez:
orada oyunla gelen tarihli anlık görüntü kullanılır ve uzaklık, Horizons'un verdiği uzaklaşma hızıyla bugüne taşınır
(d = d₀ + ḋ·Δt; yanıtta "ekstrapolasyon" diye yazılır). Ağ yoksa her kaynak anlık görüntüye döner.

NOVA'YI GÜNCELLEME: Learner gelen veriyi NOVA'nın bilgi defteriyle karşılaştırır; yeni ya da değişen her bilgi deftere
yazılır ve NOVA "ne öğrendin" sorusunda bunları anlatır. Defter cihazda saklanır (SAVE_DIR/nova_bilgi.json).
"""
import datetime as _dt
import json
import math
import os
import re
import time

from .tx import pick as _pick

DATA = os.path.join(os.path.dirname(__file__), "data")
_SNAP_PATH = os.path.join(DATA, "deepspace_snapshot.json")
_NAMES_PATH = os.path.join(DATA, "dsn_names.json")
AU_KM = 149597870.7
C_KMS = 299792.458

# (anahtar, Horizons kimliği, ad, tür, fırlatma yılı, kısa bilgi TR, kısa bilgi EN, eş adlar — normalize edilmiş)
PROBES = [
    ("voyager1", -31, "Voyager 1", "sonda", 1977, "2012'den beri yıldızlararası uzayda; insan yapımı en uzak cisim.",
     "In interstellar space since 2012; the most distant human-made object.", ("voyager 1", "voyager1", "voyager bir", "вояджер 1", "вояджер1", "вояджер-1")),
    ("voyager2", -32, "Voyager 2", "sonda", 1977, "Dört dev gezegenin hepsini ziyaret eden tek sonda; 2018'de yıldızlararası uzaya geçti.",
     "The only probe to visit all four giant planets; entered interstellar space in 2018.", ("voyager 2", "voyager2", "voyager iki", "вояджер 2", "вояджер2", "вояджер-2")),
    ("newhorizons", -98, "New Horizons", "sonda", 2006, "2015'te Plüton'un, 2019'da Arrokoth'un yanından geçti.",
     "Flew past Pluto in 2015 and Arrokoth in 2019.", ("new horizons", "newhorizons", "yeni ufuklar")),
    ("parker", -96, "Parker Solar Probe", "sonda", 2018, "Güneş'e en çok yaklaşan araç; Güneş tacının içinden geçer.",
     "The closest any spacecraft has come to the Sun; it flies through the solar corona.", ("parker", "parker solar")),
    ("juno", -61, "Juno", "sonda", 2011, "2016'dan beri Jüpiter yörüngesinde.", "In orbit around Jupiter since 2016.", ("juno",)),
    ("jwst", -170, "James Webb Space Telescope", "teleskop", 2021, "Güneş-Dünya L2 noktasında; 6,5 m altın kaplı ayna, kızılötesi.",
     "At the Sun-Earth L2 point; 6.5 m gold-coated mirror, infrared.", ("jwst", "webb", "james webb", "уэбб", "джеймс уэбб")),
    ("hubble", -48, "Hubble Space Telescope", "teleskop", 1990, "Alçak Dünya yörüngesinde; 2,4 m ayna, görünür ve morötesi.",
     "In low Earth orbit; 2.4 m mirror, visible and ultraviolet.", ("hubble", "hst", "хаббл")),
    ("clipper", -159, "Europa Clipper", "sonda", 2024, "Jüpiter'in buzlu uydusu Europa'ya gidiyor.",
     "On its way to Jupiter's icy moon Europa.", ("europa clipper", "clipper")),
    ("psyche", -255, "Psyche", "sonda", 2023, "Metal zengini asteroit 16 Psyche'ye gidiyor.",
     "On its way to the metal-rich asteroid 16 Psyche.", ("psyche",)),
    ("lucy", -49, "Lucy", "sonda", 2021, "Jüpiter'in Truva asteroitlerine gidiyor.", "On its way to Jupiter's Trojan asteroids.", ("lucy",)),
    ("juice", -28, "JUICE", "sonda", 2023, "ESA'nın Jüpiter ve buzlu uyduları görevi.", "ESA's mission to Jupiter and its icy moons.",
     ("juice",)),
    ("bepi", -121, "BepiColombo", "sonda", 2018, "ESA/JAXA'nın Merkür görevi.", "The ESA/JAXA mission to Mercury.",
     ("bepicolombo", "bepi colombo", "bepi")),
    ("mro", -74, "Mars Reconnaissance Orbiter", "sonda", 2005, "2006'dan beri Mars yörüngesinde; HiRISE kamerası.",
     "In orbit around Mars since 2006; HiRISE camera.", ("mro", "mars reconnaissance")),
    ("osiris", -64, "OSIRIS-APEX", "sonda", 2016, "Bennu örneğini getiren OSIRIS-REx; şimdi Apophis asteroidine gidiyor.",
     "OSIRIS-REx, which returned the Bennu sample; now heading for asteroid Apophis.", ("osiris", "osiris rex", "osiris apex", "apex")),
]
PROBE = {p[0]: p for p in PROBES}


# ------------------------------------------------------------------ kaynak adresleri
def _hz_url(hid):
    t = _dt.datetime.now(_dt.timezone.utc).date()
    return ("https://ssd.jpl.nasa.gov/api/horizons.api?format=json&COMMAND='%d'&OBJ_DATA=NO&MAKE_EPHEM=YES"
            "&EPHEM_TYPE=OBSERVER&CENTER='500@399'&START_TIME='%s'&STOP_TIME='%s'&STEP_SIZE='1d'"
            "&QUANTITIES='18,19,20,21'&CSV_FORMAT=YES" % (hid, t.isoformat(), (t + _dt.timedelta(days=1)).isoformat()))


DSN_URL = "https://eyes.nasa.gov/dsn/data/dsn.xml"
IMG_FEED = {"webb": "https://esawebb.org/images/feed/", "hubble": "https://esahubble.org/images/feed/"}
CREDIT = {"webb": "ESA/Webb, NASA & CSA (CC BY 4.0)", "hubble": "ESA/Hubble & NASA (CC BY 4.0)"}


# ------------------------------------------------------------------ ayrıştırıcılar (saf fonksiyonlar, test edilir)
def parse_horizons(raw):
    """Horizons JSON → ilk satır: tarih, boylam/enlem (°), r ve Δ (AB), ṙ ve Δ̇ (km/s), ışık süresi (dk)."""
    d = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    res = d.get("result", "")
    i, j = res.find("$$SOE"), res.find("$$EOE")
    if i < 0 or j < 0:
        raise ValueError("Horizons: efemeris yok")
    row = [c.strip() for c in res[i + 5:j].strip().splitlines()[0].split(",")]
    nums = [c for c in row[1:] if c]
    # boş bayrak sütunları atlandıktan sonra: lon, lat, r, rdot, delta, deldot, lt
    lon, lat, r, rdot, delta, deldot, lt = (float(x) for x in nums[-7:])
    when = _dt.datetime.strptime(row[0], "%Y-%b-%d %H:%M").replace(tzinfo=_dt.timezone.utc)
    return {"t": when.timestamp(), "date": when.strftime("%Y-%m-%d"), "lon": lon, "lat": lat, "r_au": r, "rdot": rdot,
            "delta_au": delta, "deldot": deldot, "lt_min": lt}


def _names():
    try:
        with open(_NAMES_PATH, encoding="utf-8") as f:
            return json.load(f)["names"]
    except (OSError, ValueError, KeyError):
        return {}


def parse_dsn(raw):
    """dsn.xml → istasyonlar ve araç bağlantıları. Test/bakım hedefleri (DSN, id 99) atlanır."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(raw)
    names = _names()
    station, links, t = None, [], None
    for el in root:
        if el.tag == "station":
            station = el.get("friendlyName") or el.get("name")
            t = t or el.get("timeUTC")
        elif el.tag == "dish" and station:
            downs = {}
            for s in el.findall("downSignal"):
                sc = (s.get("spacecraft") or "").upper()
                try:
                    rate = float(s.get("dataRate") or 0)
                except ValueError:
                    rate = 0.0
                if sc and (s.get("active") == "true" or rate > 0):
                    if rate >= downs.get(sc, (-1.0, ""))[0]:
                        downs[sc] = (rate, s.get("band") or "")
            for tg in el.findall("target"):
                nm = (tg.get("name") or "").upper()
                if not nm or tg.get("id") == "99" or nm in ("DSN", "TEST", "RSTS"):
                    continue
                try:
                    rtlt = float(tg.get("rtlt") or -1)
                    rng = float(tg.get("downlegRange") or -1)
                except ValueError:
                    rtlt, rng = -1.0, -1.0
                rate, band = downs.get(nm, (0.0, ""))
                links.append({"sc": nm, "name": names.get(nm.lower(), nm), "station": station, "dish": el.get("name"),
                              "activity": el.get("activity") or "", "rate": rate, "band": band, "rtlt_s": rtlt, "range_km": rng})
    when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(t) / 1000)) if t and t.isdigit() else ""
    return {"links": links, "time_utc": when}


def parse_images(raw, limit=6):
    """ESA/Webb · ESA/Hubble RSS → en yeni bilim görüntüleri. Afiş/bülten gibi bilim dışı kayıtlar (kimliği
    potm2611a, heic2614a, weic2601b biçiminde olmayanlar) atlanır."""
    import xml.etree.ElementTree as ET
    import email.utils as EU
    root = ET.fromstring(raw)
    out = []
    for it in root.iter("item"):
        link = it.findtext("link") or ""
        m = re.search(r"/images/([^/]+)/?$", link)
        enc = it.find("enclosure")
        if not m or enc is None or not re.fullmatch(r"[a-z]+\d+[a-z]?", m.group(1)):
            continue
        try:
            date = EU.parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()
        except (TypeError, ValueError):
            date = ""
        desc = _html_text(it.findtext("description") or "")
        out.append({"id": m.group(1), "title": (it.findtext("title") or "").strip(), "date": date, "link": link,
                    "thumb": enc.get("url", ""), "desc": desc[:260]})
        if len(out) >= limit:
            break
    return {"items": out}


def _html_text(s):
    import html
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


# ------------------------------------------------------------------ anlık görüntü + kayıt
_SNAP = None


def snapshot():
    global _SNAP
    if _SNAP is None:
        try:
            with open(_SNAP_PATH, encoding="utf-8") as f:
                _SNAP = json.load(f)
        except (OSError, ValueError):
            _SNAP = {"fetched": "", "hz": {}, "dsn": {"links": [], "time_utc": ""}, "img_webb": {"items": []},
                     "img_hubble": {"items": []}}
    return _SNAP


def _snap(name):
    s = snapshot()
    if name.startswith("hz_"):
        return s["hz"].get(name[3:]), s.get("hz_fetched", s["fetched"])
    return s.get(name), s.get(name + "_fetched", s["fetched"])


from ..core.api import API, Source  # noqa: E402

LABELS = {"dsn": "NASA DSN Now (Derin Uzay Ağı)", "img_webb": "ESA/Webb görüntüleri", "img_hubble": "ESA/Hubble görüntüleri"}
if "dsn" not in API.sources:
    API.register(Source("dsn", lambda: DSN_URL, parse_dsn, provider="NASA", web_ok=True, snapshot=lambda: _snap("dsn"),
                        label=LABELS["dsn"]))
    for _k, _u in IMG_FEED.items():
        API.register(Source("img_" + _k, (lambda u=_u: u), parse_images, provider="ESA", web_ok=True,
                            snapshot=(lambda k=_k: _snap("img_" + k)), label=LABELS["img_" + _k]))
    for _p in PROBES:
        API.register(Source("hz_" + _p[0], (lambda h=_p[1]: _hz_url(h)), parse_horizons, provider="NASA/JPL", web_ok=False,
                            snapshot=(lambda k=_p[0]: _snap("hz_" + k)), label=f"JPL Horizons: {_p[2]}", timeout=30))

SOURCES = ["dsn", "img_webb", "img_hubble"] + ["hz_" + p[0] for p in PROBES]


def refresh_all(force=True):
    for n in SOURCES:
        API.refresh(n, force=force)


# ------------------------------------------------------------------ biçim yardımcıları
def _n(x, d, tr_):
    s = f"{x:,.{d}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".") if tr_ else s


def _stamp(tag, when, tr_, src):
    if tag == "live":
        return _pick(tr_, f"({src}, canlı veri, {when})", f"({src}, live data, {when})")
    if tag == "cache":
        return _pick(tr_, f"({src}, cihazda saklanan son canlı veri, {when})", f"({src}, last live data saved on this device, {when})")
    return _pick(tr_, f"({src}, oyunla gelen {when} tarihli anlık görüntü)", f"({src}, bundled snapshot from {when})")


def _dur(minutes, tr_):
    """Süre metni (birim kısaltmaları; çeviri tablosuna girmez, sayılar dil biçimine çevrilir)."""
    if minutes * 60 < 1:
        return f"{_n(minutes * 60000, 1, tr_)} ms"
    if minutes < 1:
        return f"{_n(minutes * 60, 1, tr_)} {'sn' if tr_ else 's'}"
    h, m = divmod(int(round(minutes)), 60)
    if h:
        return f"{h} sa {m} dk" if tr_ else f"{h} h {m} min"
    return f"{_n(minutes, 1, tr_)} {'dk' if tr_ else 'min'}"


def _rate(bps, tr_):
    if bps >= 1e6:
        return f"{_n(bps / 1e6, 2, tr_)} Mbit/s"
    if bps >= 1e3:
        return f"{_n(bps / 1e3, 1, tr_)} kbit/s"
    return f"{bps:.0f} bit/s"


# ------------------------------------------------------------------ veri erişimi
def position(key, now=None):
    """(veri, köken, zaman, ekstrapolasyon_saat). Uzaklıklar Horizons'un uzaklaşma hızıyla bugüne taşınır."""
    d, tag, when = API.get("hz_" + key)
    if not d:
        return None, tag, when, 0.0
    now = time.time() if now is None else now
    # yörüngedeki yakın araçlarda (Hubble, L2) uzaklık salınır: doğrusal taşıma anlamsız, veri olduğu gibi kullanılır
    dt = max(0.0, now - d["t"]) if d["delta_au"] > 0.02 else 0.0
    out = dict(d)
    out["delta_au"] = d["delta_au"] + d["deldot"] * dt / AU_KM
    out["r_au"] = d["r_au"] + d["rdot"] * dt / AU_KM
    out["lt_min"] = out["delta_au"] * AU_KM / C_KMS / 60.0
    return out, tag, when, dt / 3600.0


def all_positions():
    out = []
    for p in PROBES:
        d, tag, when, ex = position(p[0])
        if d:
            out.append((p, d, tag, when, ex))
    return out


def dsn_links():
    d, tag, when = API.get("dsn")
    return (d or {"links": []})["links"], tag, (d or {}).get("time_utc") or when


def dsn_for(key):
    """Bu araç şu an DSN'de mi? DSN kısa adları Horizons adlarından farklıdır: eşleme tablosu."""
    code = {"voyager1": "VGR1", "voyager2": "VGR2", "newhorizons": "NHPC", "parker": "SPP", "juno": "JNO", "jwst": "JWST",
            "clipper": "EURC", "psyche": "PSYC", "lucy": "LUCY", "juice": "JUICE", "bepi": "BEPI", "mro": "MRO",
            "osiris": "ORX", "hubble": "HST"}.get(key)
    links, _tag, _when = dsn_links()
    return [l for l in links if code and l["sc"] == code]


def images(which):
    d, tag, when = API.get("img_" + which)
    return (d or {"items": []})["items"], tag, when


def thumb_path(img_id):
    p = os.path.join(DATA, "thumbs", re.sub(r"[^A-Za-z0-9_.-]", "_", img_id) + ".jpg")
    return p if os.path.exists(p) else None


# ------------------------------------------------------------------ NOVA yanıtları
# İngilizce dallar tx_deep.py'deki kalıplarla DE/FR/ES/RU'ya çevrilir ({0}, {1}… değişken yerleri).
NAME_TR = {"jwst": "James Webb Uzay Teleskobu", "hubble": "Hubble Uzay Teleskobu"}


def pname(key, tr_):
    return NAME_TR.get(key, PROBE[key][2]) if tr_ else PROBE[key][2]


def find_probe(norm):
    best = None
    for p in PROBES:
        for a in p[7]:
            if re.search(r"(^|\s)" + re.escape(a) + r"($|\s)", norm) and (best is None or len(a) > best[1]):
                best = (p[0], len(a))
    if best is None and re.search(r"(^|\s)(voyager|вояджер)($|\s)", norm):
        return "voyager1"
    return best[0] if best else None


def probe_answer(key, tr_):
    p = PROBE[key]
    nm = pname(key, tr_)
    d, tag, when, ex = position(key)
    if not d:
        return _pick(tr_, f"{nm} için konum verisi yok.", f"No position data for {nm}."), 0.5
    km = d["delta_au"] * AU_KM
    sun = d["r_au"]
    if km < 50000:
        alt = km - 6371
        out = _pick(tr_, f"{nm} ({p[4]}) şu an Dünya yüzeyinden yaklaşık {_n(alt, 0, tr_)} km yükseklikte; Güneş'e uzaklığı {_n(sun, 2, tr_)} AB. ",
                    f"{nm} (launched {p[4]}) is now about {alt:,.0f} km above Earth's surface; {sun:.2f} au from the Sun. ")
    elif d["delta_au"] < 0.02:
        out = _pick(tr_, f"{nm} ({p[4]}) şu an Dünya'dan {_n(km, 0, tr_)} km uzakta; Güneş'e uzaklığı {_n(sun, 2, tr_)} AB. ",
                    f"{nm} (launched {p[4]}) is now {km:,.0f} km from Earth; {sun:.2f} au from the Sun. ")
    elif km >= 1e9:
        out = _pick(tr_, f"{nm} ({p[4]}) şu an Dünya'dan {_n(d['delta_au'], 2, tr_)} AB ({_n(km / 1e9, 2, tr_)} milyar km) uzakta; "
                         f"Güneş'e uzaklığı {_n(sun, 2, tr_)} AB. ",
                    f"{nm} (launched {p[4]}) is now {d['delta_au']:.2f} au ({km / 1e9:.2f} billion km) from Earth; {sun:.2f} au from the Sun. ")
    else:
        out = _pick(tr_, f"{nm} ({p[4]}) şu an Dünya'dan {_n(d['delta_au'], 2, tr_)} AB ({_n(km / 1e6, 1, tr_)} milyon km) uzakta; "
                         f"Güneş'e uzaklığı {_n(sun, 2, tr_)} AB. ",
                    f"{nm} (launched {p[4]}) is now {d['delta_au']:.2f} au ({km / 1e6:.1f} million km) from Earth; {sun:.2f} au from the Sun. ")
    out += _pick(tr_, f"Sinyalinin Dünya'ya ulaşması {_dur(d['lt_min'], tr_)} sürüyor. ",
                 f"Its signal takes {_dur(d['lt_min'], tr_)} to reach Earth. ")
    if abs(d["rdot"]) > 0.05 and d["r_au"] > 2:
        v = _n(abs(d["rdot"]), 1, tr_)
        if d["rdot"] > 0:
            out += _pick(tr_, f"Güneş'ten saniyede {v} km ile uzaklaşıyor. ", f"It is receding from the Sun at {v} km/s. ")
        else:
            out += _pick(tr_, f"Güneş'e saniyede {v} km ile yaklaşıyor. ", f"It is approaching the Sun at {v} km/s. ")
    out += _pick(tr_, p[5], p[6]) + " "
    live = dsn_for(key)
    if live:
        l = max(live, key=lambda q: q["rate"])
        if l["rate"]:
            out += _pick(tr_, f"Şu an DSN'in {l['station']} {l['dish']} anteni onunla konuşuyor, veri hızı {_rate(l['rate'], tr_)}. ",
                         f"Right now the DSN {l['station']} {l['dish']} antenna is talking to it, data rate {_rate(l['rate'], tr_)}. ")
        else:
            out += _pick(tr_, f"Şu an DSN'in {l['station']} {l['dish']} anteni onunla konuşuyor. ",
                         f"Right now the DSN {l['station']} {l['dish']} antenna is talking to it. ")
    if tag == "snapshot" and ex > 1:
        out += _pick(tr_, f"(JPL Horizons, {when} anlık görüntüsünden uzaklaşma hızıyla bugüne ekstrapolasyon)",
                     f"(JPL Horizons, extrapolated to today from the {when} snapshot using its range rate)")
    else:
        out += _stamp(tag, when, tr_, "JPL Horizons")
    return out, 0.94


def dsn_answer(tr_):
    links, tag, when = dsn_links()
    if not links:
        return _pick(tr_, "DSN verisinde şu an araç bağlantısı görünmüyor. ", "No spacecraft links in the DSN data right now. ") + \
            _stamp(tag, when, tr_, "NASA DSN Now"), 0.7
    by = {}
    for l in links:
        by.setdefault(l["name"], []).append(l)
    out = _pick(tr_, f"NASA Derin Uzay Ağı şu an {len(by)} araçla bağlantıda. ", f"NASA's Deep Space Network is in contact with {len(by)} spacecraft. ")
    far = max(links, key=lambda q: q["rtlt_s"])
    fast = max(links, key=lambda q: q["rate"])
    items = []
    for nm, ls in sorted(by.items(), key=lambda kv: -max(x["rtlt_s"] for x in kv[1]))[:6]:
        items.append(f"{nm} ({ls[0]['station']} {ls[0]['dish']})")
    out += "; ".join(items) + ". "
    if far["rtlt_s"] > 0:
        out += _pick(tr_, f"En uzaktaki {far['name']}: sinyalin gidip gelmesi {_dur(far['rtlt_s'] / 60, tr_)}. ",
                     f"Farthest: {far['name']}, round-trip light time {_dur(far['rtlt_s'] / 60, tr_)}. ")
    if fast["rate"] > 0:
        out += _pick(tr_, f"En hızlı veri akışı {fast['name']}: {_rate(fast['rate'], tr_)}. ",
                     f"Fastest downlink: {fast['name']} at {_rate(fast['rate'], tr_)}. ")
    return out + _stamp(tag, when, tr_, "NASA DSN Now"), 0.92


def images_answer(tr_, which=None):
    outs = []
    for w in ([which] if which else ["webb", "hubble"]):
        items, tag, when = images(w)
        if not items:
            continue
        nm = "James Webb" if w == "webb" else "Hubble"
        x = items[0]
        line = _pick(tr_, f"{nm}: en yeni görüntü «{x['title']}» ({x['date']}). ", f"{nm}: newest image “{x['title']}” ({x['date']}). ")
        if x["desc"]:
            line += "«" + x["desc"][:170].rstrip(" .,;") + "…» "
        if len(items) > 1:
            line += _pick(tr_, "Öncekiler: ", "Before that: ") + "; ".join(f"{y['title']} ({y['date']})" for y in items[1:3]) + ". "
        outs.append(line + _stamp(tag, when, tr_, CREDIT[w].split(" (")[0]))
    if not outs:
        return _pick(tr_, "Teleskop görüntüsü verisi yok.", "No telescope image data."), 0.5
    return " ".join(outs) + _pick(tr_, " Görüntüler PROGRAM > DERİN UZAY ekranında.", " Images are on PROGRAM > DEEP SPACE."), 0.92


def overview_answer(tr_):
    ps = all_positions()
    if not ps:
        return _pick(tr_, "Sonda verisi yok.", "No probe data."), 0.5
    ps.sort(key=lambda q: -q[1]["delta_au"])
    unit = "AB" if tr_ else "AU"
    parts = [f"{pname(p[0], tr_)} {_n(d['delta_au'], 1 if d['delta_au'] >= 1 else 3, tr_)} {unit}" for p, d, *_ in ps]
    tag, when = ps[0][2], ps[0][3]
    return _pick(tr_, f"İzlediğim {len(ps)} araç ve Dünya'ya uzaklıkları: ", f"The {len(ps)} spacecraft I follow and their distance from Earth: ") + \
        ", ".join(parts) + ". " + _stamp(tag, when, tr_, "JPL Horizons"), 0.9


# ------------------------------------------------------------------ NOVA'nın bilgi defteri
def _book_file():
    from ..config import SAVE_DIR
    return SAVE_DIR / "nova_bilgi.json"


class Learner:
    """Gelen sonda/teleskop verisini NOVA'nın defterine işler. Yalnız değişen bilgi yeni kayıt olur."""

    def __init__(self, path=None):
        self.path = path
        self.facts, self.log = {}, []
        self._loaded = False

    def _p(self):
        return self.path or _book_file()

    def load(self):
        if self._loaded:
            return
        self._loaded = True
        try:
            with open(self._p(), encoding="utf-8") as f:
                d = json.load(f)
            self.facts, self.log = d.get("facts", {}), d.get("log", [])[-200:]
        except (OSError, ValueError):
            pass

    def save(self):
        try:
            p = self._p()
            os.makedirs(os.path.dirname(str(p)), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"facts": self.facts, "log": self.log[-200:]}, f, ensure_ascii=False)
        except OSError:
            pass

    def observe(self, tr_=True):
        """Mevcut verileri deftere işler; yeni öğrenilen bilgilerin metin listesini döndürür."""
        self.load()
        new = []

        def put(key, val, tr_text, en_text):
            if self.facts.get(key) != val:
                self.facts[key] = val
                new.append((tr_text, en_text))

        for p, d, tag, when, ex in all_positions():
            # uzaklık 0,01 AB adımlarla (ör. Voyager birkaç günde bir); yakın araçlar 1000 km adımla
            step = round(d["delta_au"], 2) if d["delta_au"] > 0.02 else round(d["delta_au"] * AU_KM, -3)
            put("dist:" + p[0], step, f"{pname(p[0], True)}: Dünya'dan {_n(d['delta_au'], 2, True)} AB, ışık süresi {_dur(d['lt_min'], True)}",
                f"{p[2]}: {d['delta_au']:.2f} AU from Earth, light time {_dur(d['lt_min'], False)}")
        links, tag, when = dsn_links()
        names = sorted({l["name"] for l in links})
        lst = ", ".join(names[:8])
        put("dsn", names, f"DSN bağlantıları ({when}): {lst}", f"DSN links ({when}): {lst}")
        for w in ("webb", "hubble"):
            items, _t, _w = images(w)
            nm = "Webb" if w == "webb" else "Hubble"
            for x in items[:3]:
                put("img:" + x["id"], x["date"], f"Yeni {nm} görüntüsü: {x['title']} ({x['date']})",
                    f"New {nm} image: {x['title']} ({x['date']})")
        self._observe_live(put)
        if new:
            stamp = time.strftime("%Y-%m-%d %H:%M")
            self.log.extend({"t": stamp, "tr": a, "en": b} for a, b in new)
            self.save()
        return [_pick(tr_, a, b) for a, b in new]

    @staticmethod
    def _observe_live(put):
        """NASA/JPL ve TÜBİTAK canlı kaynakları da deftere girer (live.py ile aynı veri)."""
        from . import live as LVm
        try:
            d = LVm.LIVE.get("exo")[0]
            put("exo", d["planets"], f"Ötegezegen Arşivi: {_n(d['planets'], 0, True)} doğrulanmış ötegezegen",
                f"Exoplanet Archive: {d['planets']:,} confirmed exoplanets")
            d = LVm.LIVE.get("sentry")[0]
            put("sentry", d["count"], f"Sentry: çarpma olasılığı sıfır olmayan {_n(d['count'], 0, True)} cisim",
                f"Sentry: {d['count']:,} objects with a non-zero impact chance")
            now = time.strftime("%Y-%b-%d %H:%M", time.gmtime())
            items = [x for x in LVm.LIVE.get("cad")[0]["items"] if _cad_t(x["date"]) >= _cad_t(now)]
            if items:
                x = items[0]
                put("cad", x["des"], f"Sıradaki yakın geçiş: {x['des']}, {x['date'][:11]}",
                    f"Next close approach: {x['des']} on {x['date'][:11]}")
            fb = LVm.LIVE.get("fireball")[0]["items"]
            if fb:
                put("fireball", fb[0]["date"], f"Son bolid: {fb[0]['date'][:10]}, {_n(fb[0]['impact_kt'], 2, True)} kt",
                    f"Latest fireball: {fb[0]['date'][:10]}, {fb[0]['impact_kt']:.2f} kt")
            ev = LVm.LIVE.get("eonet")[0]["items"]
            put("eonet", len(ev), f"EONET: {len(ev)} açık doğa olayı", f"EONET: {len(ev)} open natural events")
            tb = LVm.LIVE.get("tubitak")[0]["items"]
            if tb:
                put("tubitak", tb[0]["title"], f"Son TÜBİTAK duyurusu: {tb[0]['title']}", f"Latest TÜBİTAK announcement: {tb[0]['title']}")
        except Exception:                      # bir kaynak bozuksa diğerleri yine işlenir
            pass

    def pending(self):
        """Deftere henüz işlenmemiş yeni/değişmiş bilgi sayısı (deftere dokunmadan)."""
        self.load()
        saved = (dict(self.facts), list(self.log))
        try:
            self.save, real = (lambda: None), self.save
            return len(self.observe(True))
        finally:
            self.facts, self.log = saved
            self.save = real

    def export(self):
        self.load()
        return {"facts": dict(self.facts), "log": list(self.log[-200:])}

    def merge(self, d):
        """Kayıttan (başka cihazdan) gelen defteri birleştirir: eksik bilgiler eklenir, günlük tarih sırasıyla birleşir."""
        self.load()
        if not isinstance(d, dict):
            return
        for k, v in (d.get("facts") or {}).items():
            self.facts.setdefault(k, v)
        seen = {(x.get("t"), x.get("tr", x.get("text"))) for x in self.log}
        for x in d.get("log") or []:
            if isinstance(x, dict) and (x.get("t"), x.get("tr", x.get("text"))) not in seen:
                self.log.append(x)
        self.log.sort(key=lambda x: x.get("t", ""))
        self.log = self.log[-200:]
        self.save()

    def count(self):
        self.load()
        return len(self.facts)


def _cad_t(s):
    try:
        return _dt.datetime.strptime(s, "%Y-%b-%d %H:%M")
    except ValueError:
        return _dt.datetime.min


LEARNER = Learner()


def learn_answer(tr_, learner=None, game=None):
    """'NOVA'yı güncelle': kaynakları tazele, defteri güncelle, öğrenileni anlat. Oyunda yeni bilgi araştırma puanı verir."""
    L = learner or LEARNER
    refresh_all(force=False)              # arka planda tazele (aralık dolmuşsa); elde olan veriyle hemen işlenir
    new = L.observe(tr_)
    if not new:
        return _pick(tr_, f"Defterimde {L.count()} bilgi var; son aktarımdan beri yeni ya da değişen veri gelmedi. "
                          "Kaynaklar arka planda tazeleniyor, birazdan tekrar sorabilirsin.",
                     f"My notebook holds {L.count()} facts; no new or changed data since the last transfer. "
                     "Sources are refreshing in the background; ask again shortly."), 0.85
    rp = 0
    if game is not None and getattr(game, "s", None):
        rp = min(30, 2 * len(new))         # [VARSAYIM] oyun dengesi: yeni bilgi başına 2 AP, aktarım başına en çok 30
        game.earn(0, rp=rp)
    if rp:
        head = _pick(tr_, f"Gelen veriyi işledim, {len(new)} yeni bilgi öğrendim (+{rp} araştırma puanı): ",
                     f"I processed the incoming data and learned {len(new)} new facts (+{rp} research points): ")
    else:
        head = _pick(tr_, f"Gelen veriyi işledim, {len(new)} yeni bilgi öğrendim: ",
                     f"I processed the incoming data and learned {len(new)} new facts: ")
    return head + "; ".join(new[:5]) + ("…" if len(new) > 5 else ".") + \
        _pick(tr_, f" Defterimde toplam {L.count()} bilgi var.", f" My notebook now holds {L.count()} facts."), 0.95


def learned_answer(tr_, learner=None):
    L = learner or LEARNER
    L.load()
    if not L.log:
        return _pick(tr_, "Henüz sonda ve teleskoplardan bir şey aktarılmadı. 'NOVA'yı güncelle' de ya da PROGRAM > DERİN UZAY'da "
                          "'NOVA'YA AKTAR'a bas.",
                     "Nothing has been transferred from probes and telescopes yet. Say 'update NOVA' or press 'SEND TO NOVA' on "
                     "PROGRAM > DEEP SPACE."), 0.8
    last = "; ".join(f"{_pick(tr_, x.get('tr', x.get('text', '')), x.get('en', x.get('text', '')))} [{x['t']}]" for x in L.log[-4:])
    return _pick(tr_, "Son öğrendiklerim: ", "What I learned most recently: ") + last + ". " + \
        _pick(tr_, f"Toplam {L.count()} bilgi.", f"{L.count()} facts in total."), 0.9


# ------------------------------------------------------------------ küçük resimler (oyunla gelen + masaüstünde indirilen)
_FETCHING = set()


def local_thumb(item):
    """Görüntünün yerel küçük resmi: oyunla gelen (data/thumbs) ya da masaüstünde indirilmiş (SAVE_DIR/thumbs).
    Yoksa masaüstünde arka planda indirmeyi başlatır ve None döndürür (tarayıcıda yalnız oyunla gelenler)."""
    p = thumb_path(item["id"])
    if p:
        return p
    import sys
    if sys.platform == "emscripten" or not item.get("thumb"):
        return None
    from ..config import SAVE_DIR
    d = os.path.join(str(SAVE_DIR), "thumbs")
    p = os.path.join(d, re.sub(r"[^A-Za-z0-9_.-]", "_", item["id"]) + ".jpg")
    if os.path.exists(p):
        return p
    if item["id"] not in _FETCHING:
        _FETCHING.add(item["id"])
        import threading
        import urllib.request

        def work():
            try:
                os.makedirs(d, exist_ok=True)
                q = urllib.request.Request(item["thumb"], headers={"User-Agent": "kozmogenis-game"})
                with urllib.request.urlopen(q, timeout=20) as r:
                    data = r.read()
                with open(p + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(p + ".tmp", p)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()
    return None


def planet_lon(name, when=None):
    """Gezegenin yaklaşık güneş merkezli ekliptik boylamı (°): J2000 ortalama boylam + ortalama hareket.
    [VARSAYIM] dairesel yörünge; birkaç derece hata olabilir (yalnız haritada yer göstermek için)."""
    L0 = {"mercury": (252.25, 4.09233), "venus": (181.98, 1.60213), "earth": (100.46, 0.985647),
          "mars": (355.45, 0.524033), "jupiter": (34.40, 0.083086), "saturn": (49.95, 0.033459),
          "uranus": (313.24, 0.011730), "neptune": (304.88, 0.005981)}
    t = time.time() if when is None else when
    d = (t - 946728000.0) / 86400.0                         # J2000.0 = 2000-01-01 12:00 UTC
    a, n = L0[name]
    return (a + n * d) % 360.0
