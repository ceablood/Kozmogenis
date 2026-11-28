# -*- coding: utf-8 -*-
"""
NOVA — CANLI VERİ: NASA, TÜBİTAK, TÜİK (anahtarsız, resmî uç noktalar)
  * JPL SBDB Close Approach API  (ssd-api.jpl.nasa.gov/cad.api)      — Dünya'ya yakın geçecek asteroitler
  * JPL Sentry API                (ssd-api.jpl.nasa.gov/sentry.api)   — çarpma olasılığı izlenen cisimler
  * JPL Fireball API              (ssd-api.jpl.nasa.gov/fireball.api) — atmosferde patlayan göktaşları (bolid)
  * NASA Exoplanet Archive TAP    (exoplanetarchive.ipac.caltech.edu) — doğrulanmış ötegezegen sayısı
  * NASA EONET v3                 (eonet.gsfc.nasa.gov)               — Dünya'daki açık doğa olayları (uydu gözlemli)
  * TÜBİTAK RSS                   (tubitak.gov.tr/tr/rss.xml)          — kurumun son duyuru ve haberleri
  * TÜİK Nüfus İstatistikleri Portalı (nip.tuik.gov.tr)                — il göstergeleri (bkz. tuik.refresh_live)
Masaüstünde istekler arka plan iş parçacığında yapılır. Tarayıcıda (pygbag) yalnız CORS izni veren EONET canlı
çekilebilir; diğerleri (JPL, TÜBİTAK, TÜİK sunucuları tarayıcıdan okumaya izin vermez) için oyunla gelen tarihli anlık
görüntü (data/nasa_snapshot.json, data/tubitak_rss.json, data/tuik_il.json) kullanılır. Ağ yoksa ya da hata olursa yine
anlık görüntüye dönülür ve yanıtta hangisinin kullanıldığı açıkça yazılır. API anahtarı kullanılmaz.
"""
import datetime as _dt
import html as _html
import json
import re
import os
import sys
import threading
import time
from .tx import pick as _pick

WEB = sys.platform == "emscripten"
_SNAP_PATH = os.path.join(os.path.dirname(__file__), "data", "nasa_snapshot.json")
_TB_PATH = os.path.join(os.path.dirname(__file__), "data", "tubitak_rss.json")
_SNAP = None
_TB = None
TTL = 30 * 60


def snapshot():
    global _SNAP
    if _SNAP is None:
        with open(_SNAP_PATH, encoding="utf-8") as fh:
            _SNAP = json.load(fh)
    return _SNAP


def tubitak_snapshot():
    global _TB
    if _TB is None:
        with open(_TB_PATH, encoding="utf-8") as fh:
            _TB = json.load(fh)
    return _TB


def _cad_url():
    today = _dt.date.today()
    end = today + _dt.timedelta(days=60)
    return f"https://ssd-api.jpl.nasa.gov/cad.api?date-min={today.isoformat()}&date-max={end.isoformat()}&dist-max=0.05&sort=date"


URLS = {
    "cad": _cad_url,
    "exo": lambda: ("https://exoplanetarchive.ipac.caltech.edu/TAP/sync?query=select+count(*)+as+n,"
                    "+count(distinct+hostname)+as+hosts+from+ps+where+default_flag=1&format=json"),
    "eonet": lambda: "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=200&days=60",
    "sentry": lambda: "https://ssd-api.jpl.nasa.gov/sentry.api",
    "fireball": lambda: "https://ssd-api.jpl.nasa.gov/fireball.api?limit=40",
    "tubitak": lambda: "https://tubitak.gov.tr/tr/rss.xml",
}
SOURCE = {"cad": "NASA", "exo": "NASA", "eonet": "NASA", "sentry": "NASA", "fireball": "NASA", "tubitak": "TÜBİTAK"}
WEB_OK = {"eonet"}                     # tarayıcıda CORS izni olan uç nokta(lar)


def parse_rss(raw, limit=10):
    """TÜBİTAK RSS: başlık, bağlantı, tarih ve kısa özet (HTML temizlenir)."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(raw)
    out = []
    for it in root.iter("item"):
        desc = it.findtext("description") or ""
        m = re.search(r'datetime="(\d{4}-\d{2}-\d{2})', desc)
        date = m.group(1) if m else ""
        if not date and it.findtext("pubDate"):
            try:
                date = _dt.datetime.strptime(it.findtext("pubDate")[5:16], "%d %b %Y").date().isoformat()
            except ValueError:
                date = ""
        oz = re.search(r'field--name-field-ozet[^>]*>(.*?)</div>', desc, re.S)
        summ = _html.unescape(re.sub(r"<[^>]+>", " ", oz.group(1))) if oz else ""
        summ = re.sub(r"\s+", " ", summ).strip()
        out.append({"title": re.sub(r"\s+", " ", (it.findtext("title") or "")).strip(), "link": it.findtext("link") or "",
                    "date": date, "summary": summ[:240]})
        if len(out) >= limit:
            break
    return {"items": out}


def _bare(name):
    """'(2010 RF12)' -> '2010 RF12'; '29075 (1950 DA)' olduğu gibi kalır."""
    n = name.strip()
    return n[1:-1].strip() if n.startswith("(") and n.endswith(")") and n.count("(") == 1 else n


def _parse(kind, raw):
    if kind == "tubitak":
        return parse_rss(raw)
    d = json.loads(raw)
    if kind == "sentry":
        items = []
        for x in d.get("data", []) or []:
            try:
                items.append({"des": _bare(x["fullname"]), "ip": float(x["ip"]), "ps": float(x["ps_cum"]),
                              "ts": int(x["ts_max"] or 0), "d_km": float(x["diameter"]) if x.get("diameter") else None,
                              "range": "–".join(dict.fromkeys(str(x.get("range", "")).split("-")))})
            except (KeyError, TypeError, ValueError):
                continue
        return {"count": len(items), "items": sorted(items, key=lambda q: -q["ps"])[:12],
                "top_ip": sorted(items, key=lambda q: -q["ip"])[:3], "torino_pos": sum(1 for q in items if q["ts"] > 0)}
    if kind == "fireball":
        F = d.get("fields", [])
        items = []
        for r in d.get("data", []) or []:
            x = dict(zip(F, r))
            try:
                lat = float(x["lat"]) * (1 if x.get("lat-dir") == "N" else -1) if x.get("lat") else None
                lon = float(x["lon"]) * (1 if x.get("lon-dir") == "E" else -1) if x.get("lon") else None
                items.append({"date": x["date"], "energy_e10j": float(x["energy"]), "impact_kt": float(x["impact-e"]),
                              "lat": lat, "lon": lon, "alt_km": float(x["alt"]) if x.get("alt") else None,
                              "v_kms": float(x["vel"]) if x.get("vel") else None})
            except (KeyError, TypeError, ValueError):
                continue
        return {"items": items}
    if kind == "cad":
        F = d.get("fields", [])
        items = []
        for r in d.get("data", []) or []:
            x = dict(zip(F, r))
            items.append({"des": x["des"], "date": x["cd"], "dist_au": float(x["dist"]), "v_rel_kms": float(x["v_rel"]),
                          "h": float(x["h"]) if x.get("h") else None})
        return {"items": items}
    if kind == "exo":
        return {"planets": int(d[0]["n"]), "hosts": int(d[0]["hosts"])}
    if kind == "eonet":
        return {"items": [{"title": v["title"], "cat": v["categories"][0]["title"],
                           "date": v["geometry"][-1]["date"] if v.get("geometry") else None} for v in d.get("events", [])]}
    return None


class Live:
    def __init__(self):
        self.data = {}           # kind -> (veri, zaman, "live")
        self.busy = set()
        self.err = {}
        self._web = {}

    def get(self, kind):
        """(veri, kaynak etiketi 'live'|'snapshot', tarih) — eksikse anlık görüntü; arka planda tazelemeyi tetikler."""
        have = self.data.get(kind)
        if not have or time.time() - have[1] > TTL:
            self.refresh(kind)
        if have:
            return have[0], "live", time.strftime("%Y-%m-%d %H:%M", time.localtime(have[1]))
        if kind == "tubitak":
            s = tubitak_snapshot()
            return {"items": s["items"]}, "snapshot", s["fetched"]
        s = snapshot()
        snap = {"cad": lambda: s["cad"], "exo": lambda: {"planets": s["exoplanets"]["planets"], "hosts": s["exoplanets"]["hosts"]},
                "eonet": lambda: s["eonet"], "sentry": lambda: s["sentry"], "fireball": lambda: s["fireball"]}[kind]()
        return snap, "snapshot", s.get(kind + "_fetched", s["fetched"])

    def refresh(self, kind):
        if kind in self.busy or (WEB and kind not in WEB_OK):
            return
        self.busy.add(kind)
        url = URLS[kind]()
        if WEB:
            try:
                import platform as _pf
                tag = f"__aetherx_live_{kind}"
                _pf.window.eval(f"window.{tag}=null;fetch({json.dumps(url)}).then(r=>r.text())"
                                f".then(t=>{{window.{tag}={{ok:true,t:t}}}}).catch(e=>{{window.{tag}={{ok:false,t:String(e)}}}});")
                self._web[kind] = (tag, time.time())
            except Exception as ex:
                self.err[kind] = str(ex)[:100]
                self.busy.discard(kind)
            return

        def work():
            try:
                import urllib.request
                req = urllib.request.Request(url, headers={"User-Agent": "aetherx-game"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    self.data[kind] = (_parse(kind, r.read().decode("utf-8")), time.time())
                    self.err.pop(kind, None)
            except Exception as ex:
                self.err[kind] = str(ex)[:100]
            finally:
                self.busy.discard(kind)
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        """Tarayıcıda her karede çağrılır: tamamlanan fetch sonuçlarını alır."""
        if not self._web:
            return
        import platform as _pf
        for kind, (tag, t0) in list(self._web.items()):
            try:
                v = getattr(_pf.window, tag)
                if v is not None and v is not False:
                    if bool(v.ok):
                        self.data[kind] = (_parse(kind, str(v.t)), time.time())
                    else:
                        self.err[kind] = str(v.t)[:100]
                    del self._web[kind]
                    self.busy.discard(kind)
                elif time.time() - t0 > 15:
                    self.err[kind] = "timeout"
                    del self._web[kind]
                    self.busy.discard(kind)
            except Exception as ex:
                self.err[kind] = str(ex)[:100]
                del self._web[kind]
                self.busy.discard(kind)


LIVE = Live()

AU_KM = 149597870.7
LD_KM = 384400.0


def _stamp(tag, when, tr_, src="NASA"):
    if tag == "live":
        return _pick(tr_, f"({src}, canlı veri, {when})", f"({src}, live data, {when})")
    return _pick(tr_, f"({src}, oyunla gelen {when} tarihli anlık görüntü)", f"({src}, bundled snapshot from {when})")


def _n(x, d, tr_):
    s = f"{x:,.{d}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".") if tr_ else s


def asteroids(tr_):
    d, tag, when = LIVE.get("cad")
    items = d["items"]
    now = _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
    fut = []
    for x in items:
        try:
            t = _dt.datetime.strptime(x["date"], "%Y-%b-%d %H:%M")
        except ValueError:
            continue
        if now - _dt.timedelta(hours=12) <= t <= now + _dt.timedelta(days=60):
            fut.append((t, x))
    if not fut:
        return ((_pick(tr_, "Önümüzdeki dönemde 0,05 AU içinde kayıtlı yakın geçiş görmüyorum. ", "I see no recorded close approach within 0.05 au in the coming period. ")) + _stamp(tag, when, tr_)), 0.8
    closest = min(fut, key=lambda q: q[1]["dist_au"])
    nxt = fut[0]
    def desc(t, x):
        km = x["dist_au"] * AU_KM
        size = ""
        if x.get("h"):
            # mutlak parlaklıktan çap aralığı (albedo 0,25–0,05): D = 1329 km / sqrt(p) * 10^(-H/5)
            lo = 1329 / (0.25 ** 0.5) * 10 ** (-x["h"] / 5) * 1000
            hi = 1329 / (0.05 ** 0.5) * 10 ** (-x["h"] / 5) * 1000
            size = (_pick(tr_, f", tahmini çap {lo:.0f}–{hi:.0f} m", f", estimated size {lo:.0f}–{hi:.0f} m"))
        return (_pick(tr_, f"{x['des']} — {t:%d.%m.%Y %H:%M} UTC, {_n(km, 0, tr_)} km ({_n(km / LD_KM, 1, tr_)} Ay mesafesi), "
                f"{_n(x['v_rel_kms'], 1, tr_)} km/s{size}", f"{x['des']} — {t:%Y-%m-%d %H:%M} UTC, {_n(km, 0, tr_)} km ({_n(km / LD_KM, 1, tr_)} lunar distances), "
                f"{_n(x['v_rel_kms'], 1, tr_)} km/s{size}"))
    same = closest[1]["des"] == nxt[1]["des"]
    cl_tr = "Aynı zamanda dönemin en yakın geçişi bu." if same else f"En yakını: {desc(*closest)}."
    cl_en = "It is also the closest of the period." if same else f"Closest: {desc(*closest)}."
    out = (_pick(tr_, f"Önümüzdeki 60 günde Dünya'ya 0,05 AU'dan yakın {len(fut)} geçiş var. Sıradaki: {desc(*nxt)}. "
           f"{cl_tr} Bu liste yakın geçişleri gösterir; çarpma olasılıkları NASA'nın ayrı Sentry sisteminde izlenir. ", f"There are {len(fut)} approaches closer than 0.05 au in the next 60 days. Next: {desc(*nxt)}. "
           f"{cl_en} This list shows close approaches; impact probabilities are tracked separately by NASA's Sentry system. "))
    return out + _stamp(tag, when, tr_), 0.93


def exoplanets(tr_):
    d, tag, when = LIVE.get("exo")
    return ((_pick(tr_, f"NASA Ötegezegen Arşivi'nde doğrulanmış {_n(d['planets'], 0, tr_)} ötegezegen, {_n(d['hosts'], 0, tr_)} yıldız "
             f"sisteminde kayıtlı. ", f"The NASA Exoplanet Archive lists {_n(d['planets'], 0, tr_)} confirmed exoplanets around {_n(d['hosts'], 0, tr_)} "
             f"host stars. ")) + _stamp(tag, when, tr_)), 0.95


CAT_TR = {"Wildfires": "orman yangını", "Severe Storms": "şiddetli fırtına", "Volcanoes": "yanardağ",
          "Sea and Lake Ice": "deniz/göl buzu", "Floods": "sel", "Earthquakes": "deprem", "Drought": "kuraklık",
          "Dust and Haze": "toz ve pus", "Landslides": "heyelan", "Snow": "kar", "Temperature Extremes": "aşırı sıcaklık",
          "Water Color": "su rengi", "Manmade": "insan kaynaklı"}


def earth_events(tr_, norm=""):
    d, tag, when = LIVE.get("eonet")
    items = d["items"]
    if not items:
        return (_pick(tr_, "Şu an açık doğa olayı kaydı yok. ", "No open natural events right now. ")) + _stamp(tag, when, tr_), 0.8
    from collections import Counter
    cnt = Counter(x["cat"] for x in items)
    parts = ", ".join(f"{(_pick(tr_, CAT_TR.get(c, c), c.lower()))} {n}" for c, n in cnt.most_common())
    turk = [x for x in items if "turkey" in x["title"].lower() or "türkiye" in x["title"].lower() or "turkiye" in x["title"].lower()]
    out = (_pick(tr_, f"NASA EONET şu an {len(items)} açık doğa olayı izliyor: {parts}.", f"NASA EONET is tracking {len(items)} open natural events: {parts}."))
    ex = (turk or items)[:3]
    out += (_pick(tr_, " Örnekler: ", " Examples: ")) + "; ".join(x["title"] for x in ex) + "."
    if turk:
        out += (_pick(tr_, " (Türkiye'de olanlar başta.)", " (Events in Türkiye listed first.)"))
    return out + " " + _stamp(tag, when, tr_), 0.9


# ------------------------------------------------------------------ JPL Sentry: çarpma riski
def _pct(p, tr_):
    """Olasılığı insanca yaz: %10,3 · 1/2.900 gibi."""
    if p >= 0.001:
        return _pick(tr_, f"%{_n(p * 100, 2 if p < 0.01 else 1, True)}", f"{p * 100:.{2 if p < 0.01 else 1}f}%")
    return f"1/{_n(round(1 / p), 0, tr_)}"


def _size(d_km, tr_):
    if d_km is None:
        return ""
    return (_pick(tr_, f"yaklaşık {_n(d_km * 1000, 0, tr_)} m", f"about {_n(d_km * 1000, 0, tr_)} m") if d_km < 1
            else _pick(tr_, f"yaklaşık {_n(d_km, 1, tr_)} km", f"about {_n(d_km, 1, tr_)} km"))


def impact_risk(tr_):
    d, tag, when = LIVE.get("sentry")
    if not d["items"]:
        return _pick(tr_, "Sentry listesi şu an boş görünüyor. ", "The Sentry list looks empty right now. ") + _stamp(tag, when, tr_), 0.7
    top = d["items"][0]
    hi = d["top_ip"][0]
    out = _pick(tr_, f"NASA'nın Sentry sistemi Dünya'ya çarpma olasılığı sıfır olmayan {_n(d['count'], 0, tr_)} cismi izliyor (çoğu için hesap önümüzdeki 100 yılı kapsar). ",
                f"NASA's Sentry system tracks {_n(d['count'], 0, tr_)} objects with a non-zero chance of hitting Earth (for most, the calculation covers the next 100 years). ")
    out += _pick(tr_, f"Palermo ölçeğinde en dikkat çekeni {top['des']}: {_size(top['d_km'], tr_)}, olasılık {_pct(top['ip'], tr_)}, "
                      f"olası tarih aralığı {top['range']}. ",
                 f"The most notable on the Palermo scale is {top['des']}: {_size(top['d_km'], tr_)}, probability {_pct(top['ip'], tr_)}, "
                 f"possible dates {top['range']}. ")
    if hi["des"] != top["des"]:
        out += _pick(tr_, f"En yüksek olasılık {hi['des']} cisminde ({_pct(hi['ip'], tr_)}), ama o {_size(hi['d_km'], tr_)}: "
                          f"atmosferde yanıp dağılacak boyutta. ",
                     f"The highest probability belongs to {hi['des']} ({_pct(hi['ip'], tr_)}), but it is {_size(hi['d_km'], tr_)}: "
                     f"small enough to break up in the atmosphere. ")
    if d["torino_pos"]:
        out += _pick(tr_, f"Torino ölçeğinde 0'dan büyük {d['torino_pos']} cisim var. ",
                     f"{d['torino_pos']} objects are above 0 on the Torino scale. ")
    else:
        out += _pick(tr_, "Torino ölçeğinde hepsi 0: yani hiçbiri şu an gerçek bir tehdit sayılmıyor. ",
                     "All are at 0 on the Torino scale: none is considered a real threat right now. ")
    return out + _stamp(tag, when, tr_), 0.92


# ------------------------------------------------------------------ JPL Fireball: bolidler
def _dist_tr(lat, lon):
    """Türkiye merkezine (39°K, 35°D) büyük daire uzaklığı, km."""
    import math
    if lat is None or lon is None:
        return None
    a, b = math.radians(39.0), math.radians(lat)
    dl = math.radians(lon - 35.0)
    c = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(dl)
    return 6371.0 * math.acos(max(-1.0, min(1.0, c)))


def fireballs(tr_):
    d, tag, when = LIVE.get("fireball")
    items = d["items"]
    if not items:
        return _pick(tr_, "Kayıtlı bolid bulamadım. ", "I found no recorded fireballs. ") + _stamp(tag, when, tr_), 0.7
    last = items[0]
    big = max(items, key=lambda q: q["impact_kt"])

    def where(x):
        if x["lat"] is None:
            return _pick(tr_, "konumu bilinmiyor", "location unknown")
        la = _pick(tr_, f"{_n(abs(x['lat']), 1, True)}°{'K' if x['lat'] >= 0 else 'G'}", f"{abs(x['lat']):.1f}°{'N' if x['lat'] >= 0 else 'S'}")
        lo = _pick(tr_, f"{_n(abs(x['lon']), 1, True)}°{'D' if x['lon'] >= 0 else 'B'}", f"{abs(x['lon']):.1f}°{'E' if x['lon'] >= 0 else 'W'}")
        return f"{la} {lo}"
    out = _pick(tr_, f"ABD hükümet sensörlerinin yakaladığı son bolid {last['date'][:10]} tarihinde, {where(last)} üzerinde; "
                     f"çarpma enerjisi yaklaşık {_n(last['impact_kt'], 2, tr_)} kiloton TNT. ",
                f"The latest fireball seen by US government sensors was on {last['date'][:10]}, over {where(last)}; "
                f"impact energy about {_n(last['impact_kt'], 2, tr_)} kilotons of TNT. ")
    if big is not last:
        out += _pick(tr_, f"Son {len(items)} kayıttaki en güçlüsü {big['date'][:10]} tarihinde: {_n(big['impact_kt'], 2, tr_)} kiloton. ",
                     f"The strongest of the last {len(items)} records was on {big['date'][:10]}: {_n(big['impact_kt'], 2, tr_)} kilotons. ")
    near = [(_dist_tr(x["lat"], x["lon"]), x) for x in items]
    near = [q for q in near if q[0] is not None and q[0] < 1500]
    if near:
        km, x = min(near, key=lambda q: q[0])
        out += _pick(tr_, f"Türkiye'ye en yakını {x['date'][:10]} tarihinde, merkezden yaklaşık {_n(km, 0, tr_)} km uzakta. ",
                     f"The closest to Türkiye was on {x['date'][:10]}, about {_n(km, 0, tr_)} km from its centre. ")
    out += _pick(tr_, "Bunlar çoğunlukla okyanus üzerinde, zararsız patlamalar. ", "Most of these are harmless explosions over the ocean. ")
    return out + _stamp(tag, when, tr_), 0.9


# ------------------------------------------------------------------ TÜBİTAK duyuruları
def tubitak_news(tr_, norm=""):
    d, tag, when = LIVE.get("tubitak")
    items = d["items"]
    if not items:
        return _pick(tr_, "TÜBİTAK akışında haber bulamadım. ", "I found no news in the TÜBİTAK feed. ") + _stamp(tag, when, tr_, "TÜBİTAK"), 0.7
    pick = items
    if any(w in norm for w in ("cagri", "destek", "basvuru", "burs", "call", "grant", "funding")):
        pick = [x for x in items if re.search(r"çağrı|destek|başvuru|burs", x["title"], re.I)] or items
    head = _pick(tr_, f"TÜBİTAK'ın son duyuruları ({len(pick[:4])} başlık, Türkçe yayımlanır): ",
                 f"Latest TÜBİTAK announcements ({len(pick[:4])} headlines, published in Turkish): ")
    lines = "; ".join(f"{x['date']} — «{x['title']}»" for x in pick[:4])
    out = head + lines + ". "
    if pick[0].get("summary"):
        out += _pick(tr_, "İlki hakkında: ", "On the first one: ") + "«" + pick[0]["summary"][:160].rstrip(" .,;") + "…» "
    return out + _stamp(tag, when, tr_, "TÜBİTAK"), 0.9
