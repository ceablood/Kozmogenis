# -*- coding: utf-8 -*-
"""
Oyunla gelen TÜM veri kayıtlarını (anlık görüntüleri) bugünün verisiyle yeniler (geliştirici aracı):
  python3 tools/veri_guncelle.py
  * aetherx/nova_ai/data/nasa_snapshot.json  — JPL yakın geçiş, Sentry, Fireball, Ötegezegen Arşivi, EONET
  * aetherx/nova_ai/data/tubitak_rss.json    — TÜBİTAK duyuruları
  * aetherx/nova_ai/data/tuik_il.json        — TÜİK il göstergeleri (81 il × yıllar)
  * derin uzay (Horizons, DSN, ESA/Webb-Hubble) — tools/derin_uzay_guncelle.py
Bir kaynak inmezse o kaynağın eski kaydı ve eski tarihi korunur (yarım/bozuk veri yazılmaz). API anahtarı yok.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
from aetherx.nova_ai import live as LV, tuik as TU  # noqa: E402

DATA = os.path.join(ROOT, "aetherx", "nova_ai", "data")


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "kozmogenis-snapshot"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def _write(name, d):
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))


def nasa(today):
    p = os.path.join(DATA, "nasa_snapshot.json")
    with open(p, encoding="utf-8") as f:
        s = json.load(f)
    ok = []
    for kind in ("cad", "exo", "eonet", "sentry", "fireball"):
        try:
            d = LV._parse(kind, get(LV.URLS[kind]()))
        except Exception as ex:
            print("NASA HATA", kind, ex)
            continue
        if kind == "exo":
            s["exoplanets"].update(planets=d["planets"], hosts=d["hosts"])
        elif kind == "cad":
            end = (dt.date.today() + dt.timedelta(days=60)).isoformat()
            s["cad"] = {"source": f"NASA/JPL SBDB Close Approach Data API (ssd-api.jpl.nasa.gov/cad.api), dist ≤ 0.05 au, {today} → {end}",
                        "items": d["items"]}
        else:
            d["source"] = s.get(kind, {}).get("source", "")
            s[kind] = d
        s[kind + "_fetched"] = today
        ok.append(kind)
    if len(ok) == 5:
        s["fetched"] = today
    _write("nasa_snapshot.json", s)
    print("NASA:", ok, "| ötegezegen", s["exoplanets"]["planets"], "| sentry", s["sentry"]["count"])


def tubitak(today):
    try:
        d = LV.parse_rss(get(LV.URLS["tubitak"]()))
    except Exception as ex:
        print("TÜBİTAK HATA", ex)
        return
    if d["items"]:
        _write("tubitak_rss.json", {"items": d["items"], "source": "TÜBİTAK RSS (tubitak.gov.tr/tr/rss.xml)", "fetched": today})
    print("TÜBİTAK:", len(d["items"]), "duyuru")


def tuik(today):
    p = os.path.join(DATA, "tuik_il.json")
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    ok = bad = changed = 0
    for key, ind in d["indicators"].items():
        try:
            years, vals = TU.parse_portal(get(TU.LIVE_URL.format(key)))
        except Exception as ex:
            bad += 1
            print("TÜİK HATA", key, ex)
            continue
        changed += years != ind["years"] or vals != ind["values"]
        ind["years"], ind["values"] = years, vals
        ok += 1
    if bad == 0:
        d["fetched"] = today
    d.pop("_live", None)
    _write("tuik_il.json", d)
    print(f"TÜİK: {ok} gösterge indi, {bad} inmedi, {changed} değişti")


def main():
    today = dt.date.today().isoformat()
    nasa(today)
    tubitak(today)
    tuik(today)
    import derin_uzay_guncelle
    derin_uzay_guncelle.main()


if __name__ == "__main__":
    main()
