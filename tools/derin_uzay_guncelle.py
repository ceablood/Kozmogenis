# -*- coding: utf-8 -*-
"""
Derin uzay anlık görüntüsünü yeniler (geliştirici aracı; oyun bunu çalıştırmaz):
  python3 tools/derin_uzay_guncelle.py
Yazdıkları: aetherx/nova_ai/data/deepspace_snapshot.json, dsn_names.json, thumbs/<nasa_id>.jpg (en yeni 3+3 küçük resim).
Kaynaklar: JPL Horizons API, NASA DSN Now, ESA/Webb ve ESA/Hubble görüntü akışları. API anahtarı kullanılmaz.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
from aetherx.nova_ai import deepspace as DS  # noqa: E402

DATA = DS.DATA


def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": "kozmogenis-snapshot"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def names():
    import xml.etree.ElementTree as ET
    root = ET.fromstring(get("https://eyes.nasa.gov/apps/dsn-now/config.xml"))
    out = {sc.get("name").lower(): sc.get("friendlyName") for sc in root.iter("spacecraft") if sc.get("name")}
    with open(os.path.join(DATA, "dsn_names.json"), "w", encoding="utf-8") as f:
        json.dump({"source": "https://eyes.nasa.gov/apps/dsn-now/config.xml", "fetched": dt.date.today().isoformat(),
                   "names": out}, f, ensure_ascii=False, indent=0)
    print("dsn adları:", len(out))


def main():
    names()
    today = dt.date.today().isoformat()
    snap = {"fetched": today, "hz": {}}
    for p in DS.PROBES:
        try:
            snap["hz"][p[0]] = DS.parse_horizons(get(DS._hz_url(p[1])))
            print("horizons", p[2], round(snap["hz"][p[0]]["delta_au"], 3), "AB")
        except Exception as ex:
            print("horizons HATA", p[2], ex)
    snap["dsn"] = DS.parse_dsn(get(DS.DSN_URL))
    print("dsn bağlantı:", len(snap["dsn"]["links"]))
    os.makedirs(os.path.join(DATA, "thumbs"), exist_ok=True)
    keep = set()
    import pygame
    pygame.init()
    for k, u in DS.IMG_FEED.items():
        d = DS.parse_images(get(u))
        snap["img_" + k] = d
        for x in d["items"][:3]:
            fn = os.path.join(DATA, "thumbs", x["id"] + ".jpg")
            keep.add(os.path.basename(fn))
            if not os.path.exists(fn):          # 320 px genişliğe küçültülür (oyun paketi küçük kalsın)
                import io
                img = pygame.image.load(io.BytesIO(get(x["thumb"])), "a.jpg")
                w, h = img.get_size()
                pygame.image.save(pygame.transform.smoothscale(img, (320, max(1, round(h * 320 / w)))), fn)
        print(k, "görüntü:", [x["date"] for x in d["items"]])
    for fn in os.listdir(os.path.join(DATA, "thumbs")):
        if fn not in keep:
            os.remove(os.path.join(DATA, "thumbs", fn))
    with open(os.path.join(DATA, "deepspace_snapshot.json"), "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
