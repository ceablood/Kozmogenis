# -*- coding: utf-8 -*-
"""
DERİN UZAY GÖRÜNÜMÜ (Uzay Programı ekranının son sekmesi) — gerçek sonda ve teleskop verisi
  * Orta: Güneş Sistemi haritası. Araçlar JPL Horizons'un verdiği gerçek güneş merkezli ekliptik boylamda ve Güneş
    uzaklığında çizilir (yarıçap logaritmik: Parker 0,2 AB ile Voyager 1 173 AB aynı haritaya sığsın diye).
    Dünya, Mars ve Jüpiter'in yeri, yörüngelerindeki araçların (JWST, MRO, Juno) gerçek boylamından; diğer gezegenler
    ortalama hareketten (yaklaşık). Seçili araçtan Dünya'ya giden sinyal darbeleri ışık süresiyle orantılı hızda akar.
  * Sağ üst: NASA Derin Uzay Ağı — Goldstone, Madrid, Canberra antenleri ve şu an konuştukları araçlar, veri hızı.
  * Sağ alt: James Webb ve Hubble'ın en yeni bilim görüntüleri (ESA/Webb, ESA/Hubble; CC BY 4.0).
  * NOVA'YA AKTAR: gelen veri NOVA'nın bilgi defterine işlenir (nova_ai/deepspace.Learner).
"""
import math
import random
import time

import pygame

from ..config import C, H, TOPBAR_H
from ..fx import draw_glow, scale_color
from ..nova_ai import deepspace as DS
from ..ui import Button, draw_icon, draw_paragraph, draw_text, glass_panel, fmt_num

ORBITS = {"mercury": 0.387, "venus": 0.723, "earth": 1.0, "mars": 1.524, "jupiter": 5.203, "saturn": 9.537,
          "uranus": 19.19, "neptune": 30.07}
PLANET_COL = {"mercury": (170, 160, 150), "venus": (230, 200, 140), "earth": (110, 180, 255), "mars": (230, 120, 80),
              "jupiter": (220, 180, 140), "saturn": (225, 205, 150), "uranus": (150, 220, 230), "neptune": (110, 140, 255)}
FROM_PROBE = {"earth": "jwst", "mars": "mro", "jupiter": "juno"}       # gezegenin gerçek boylamını veren araç
CAT_COL = {"sonda": (120, 220, 255), "teleskop": (255, 200, 90)}
R_MAX_AU = 180.0


def rpx(au, R):
    """Logaritmik yarıçap: 0 AB → 0, 180 AB → R."""
    return R * math.log1p(max(0.0, au) / 0.25) / math.log1p(R_MAX_AU / 0.25)



PLANET_RAD = {"earth": 3.5, "mars": 3, "jupiter": 6.5, "saturn": 5.5, "uranus": 4.5, "neptune": 4.5}


def shade_ball(surf, c, rad, col, to_sun):
    """Güneş yönünden aydınlatılmış küçük küre: gece yarısı koyu, gündüz yarısı açık, Güneş'e bakan kenarda parlama."""
    x, y = c
    d = math.hypot(*to_sun) or 1.0
    ux, uy = to_sun[0] / d, to_sun[1] / d
    pygame.draw.circle(surf, scale_color(col, 0.32), (round(x), round(y)), round(rad))
    pygame.draw.circle(surf, col, (round(x + ux * rad * 0.28), round(y + uy * rad * 0.28)), max(1, round(rad * 0.8)))
    pygame.draw.circle(surf, scale_color(col, 1.35), (round(x + ux * rad * 0.5), round(y + uy * rad * 0.5)), max(1, round(rad * 0.35)))

class DeepSpaceView:
    def __init__(self, scene):
        self.scene = scene
        self.sel = "voyager1"
        self.img_i = 0
        self._img_cache = {}
        self.t0 = time.time()

    # ------------------------------------------------------------ düğmeler
    def build(self):
        sc = self.scene
        y0 = TOPBAR_H + 160
        for i, p in enumerate(DS.PROBES):
            b = sc.add(Button((40, y0 + i * 39, 340, 34), DS.pname(p[0], True), (lambda k=p[0]: self.pick(k)),
                              accent=C["cyan"] if p[3] == "sonda" else C["gold"],
                              icon="eye" if p[3] == "teleskop" else "satellite", size=12))
            b.selected = p[0] == self.sel
        sc.add(Button((1020, H - 96, 262, 46), "NOVA'YA AKTAR", self.to_nova, accent=C["violet"], icon="nova", size=14,
                      tooltip="Gelen sonda ve teleskop verisini NOVA'nın bilgi defterine işler"))
        sc.add(Button((1298, H - 96, 262, 46), "VERİYİ TAZELE", self.refresh, accent=C["cyan"], icon="antenna", size=14,
                      tooltip="Horizons, DSN ve teleskop akışlarını yeniden çeker (tarayıcıda Horizons anlık görüntüden)"))
        sc.add(Button((1500, TOPBAR_H + 450, 28, 26), "<", lambda: self.cycle(-1), accent=C["gold"], size=12))
        sc.add(Button((1532, TOPBAR_H + 450, 28, 26), ">", lambda: self.cycle(1), accent=C["gold"], size=12))

    def pick(self, key):
        self.sel = key
        self.scene.app.audio.play("tick")
        self.scene.rebuild()

    def cycle(self, d):
        self.img_i += d
        self.scene.app.audio.play("tick")

    def refresh(self):
        DS.refresh_all(force=True)
        self.scene.app.audio.play("tick")
        self.scene.app.toast("Veri kaynakları arka planda tazeleniyor.", "cyan", "antenna")

    def to_nova(self):
        txt, _c = DS.learn_answer(True, game=self.scene.game)
        self.scene.app.say(txt, "happy")
        self.scene.app.audio.play("tick")

    # ------------------------------------------------------------ çizim
    def draw(self, surf):
        self.draw_map(surf, pygame.Rect(400, TOPBAR_H + 160, 600, 440))
        self.draw_detail(surf, pygame.Rect(400, TOPBAR_H + 612, 600, H - TOPBAR_H - 626))
        self.draw_dsn(surf, pygame.Rect(1020, TOPBAR_H + 100, 540, 330))
        self.draw_gallery(surf, pygame.Rect(1020, TOPBAR_H + 442, 540, H - TOPBAR_H - 552))

    def draw_map(self, surf, r):
        glass_panel(surf, r, C["cyan"], 170, 16)
        draw_text(surf, "GÜNEŞ SİSTEMİ · GERÇEK KONUMLAR", (r.x + 18, r.y + 12), 15, C["text"], bold=True)
        draw_text(surf, "ölçek logaritmik", (r.right - 16, r.y + 14), 11, C["text_dim"], anchor="topright")
        draw_text(surf, f"NOVA bilgi defteri: {DS.LEARNER.count()} kayıt", (r.x + 18, r.bottom - 22), 11, C["violet"])
        cx, cy, R = r.centerx, r.centery + 12, min(r.w, r.h) / 2 - 34
        t = time.time() - self.t0
        # arka plan: sabit yıldızlar (tohumlu)
        rnd = 12345
        for _ in range(90):
            rnd = (rnd * 1103515245 + 12345) & 0x7FFFFFFF
            x = r.x + 8 + rnd % (r.w - 16)
            rnd = (rnd * 1103515245 + 12345) & 0x7FFFFFFF
            y = r.y + 40 + rnd % (r.h - 48)
            b = 60 + rnd % 90
            surf.set_at((x, y), (b, b, b + 20))
        # heliopoz (~120 AB, Voyager'ların geçtiği sınır)
        hp = rpx(120.0, R)
        pygame.draw.circle(surf, (60, 50, 90), (cx, cy), int(hp), 1)
        draw_text(surf, "heliopoz ~120 AB", (cx + int(hp * 0.62), cy - int(hp * 0.78)), 10, (130, 110, 170))
        for au in (1, 10, 100):
            draw_text(surf, f"{au} AB", (cx + int(rpx(au, R)) + 2, cy + 2), 9, (90, 100, 130))
        # kuşaklar: asteroit kuşağı (2,2-3,2 AB) ve Kuiper kuşağı (30-50 AB); noktalar temsilîdir, gerçek cisim konumu değil
        for lo, hi, n, col in ((2.2, 3.2, 170, (120, 112, 96)), (30.0, 50.0, 220, (84, 100, 130))):
            rng = random.Random(int(lo * 10))
            for _ in range(n):
                au = lo + (hi - lo) * rng.random() ** 1.3
                a = rng.random() * math.tau + t * 0.004 / au ** 1.5      # iç kuşak daha hızlı döner (Kepler, görsel hız)
                rr = rpx(au, R)
                surf.set_at((int(cx + math.cos(a) * rr), int(cy - math.sin(a) * rr)), scale_color(col, 0.7 + 0.6 * rng.random()))
        draw_glow(surf, (cx, cy), 46, (255, 170, 80), 0.55)
        draw_glow(surf, (cx, cy), 24, (255, 220, 150), 1.0)
        pygame.draw.circle(surf, (255, 236, 180), (cx, cy), 7)
        pygame.draw.circle(surf, (255, 252, 235), (cx, cy), 4)
        hz = {p[0]: DS.position(p[0])[0] for p in DS.PROBES}
        pos = {}
        for name, au in ORBITS.items():
            rr = rpx(au, R)
            pygame.draw.circle(surf, (44, 54, 76), (cx, cy), int(rr), 1)
            src = hz.get(FROM_PROBE.get(name, ""))
            lon = src["lon"] if src else DS.planet_lon(name)
            a = math.radians(lon)
            px, py = cx + math.cos(a) * rr, cy - math.sin(a) * rr
            pos[name] = (px, py)
            col = PLANET_COL[name]
            rad = PLANET_RAD.get(name, 3)
            draw_glow(surf, (px, py), rad * 3, col, 0.35)
            if name == "saturn":                             # halka (arka yarısı gezegenin arkasında kalır)
                ring = pygame.Rect(0, 0, rad * 5, rad * 1.8)
                ring.center = (int(px), int(py))
                pygame.draw.arc(surf, scale_color(col, 0.8), ring, 0, math.pi, 1)
            shade_ball(surf, (px, py), rad, col, (cx - px, cy - py))
            if name == "saturn":
                pygame.draw.arc(surf, scale_color(col, 1.1), ring, math.pi, math.tau, 1)
        for name, lab in (("earth", "Dünya"), ("mars", "Mars"), ("jupiter", "Jüpiter"), ("saturn", "Satürn"),
                          ("uranus", "Uranüs"), ("neptune", "Neptün")):
            draw_text(surf, lab, (pos[name][0] + 6, pos[name][1] - 14), 9, scale_color(PLANET_COL[name], 0.85))
        # araçlar
        sel_pt = None
        for p in DS.PROBES:
            d = hz.get(p[0])
            if not d:
                continue
            rr = rpx(d["r_au"], R)
            a = math.radians(d["lon"])
            px, py = cx + math.cos(a) * rr, cy - math.sin(a) * rr
            if d["delta_au"] < 0.05:                         # Dünya'nın yanındakiler üst üste binmesin
                k = [q[0] for q in DS.PROBES if hz.get(q[0]) and hz[q[0]]["delta_au"] < 0.05].index(p[0])
                px, py = pos["earth"][0] + 10 * math.cos(k * 1.9 + 0.6), pos["earth"][1] + 10 * math.sin(k * 1.9 + 0.6)
            col = CAT_COL[p[3]]
            on = p[0] == self.sel
            if on:
                sel_pt = (px, py, d)
            pygame.draw.polygon(surf, col if on else scale_color(col, 0.75),
                                [(px, py - 4), (px + 4, py), (px, py + 4), (px - 4, py)])
            if on or d["r_au"] > 30:
                draw_text(surf, DS.pname(p[0], True).split(" Uzay")[0], (px + 7, py - 6), 11 if on else 10, col if on else C["text_dim"])
        if sel_pt:
            px, py, d = sel_pt
            draw_glow(surf, (px, py), 16, C["gold"], 0.9)
            pygame.draw.circle(surf, C["gold"], (int(px), int(py)), 9, 1)
            ex, ey = pos["earth"]
            pygame.draw.line(surf, (70, 80, 110), (px, py), (ex, ey), 1)
            # sinyal darbeleri: çizgi boyunca sürekli akış; hız ışık süresiyle ters orantılı (görsel, ölçeksiz)
            period = 1.2 + min(6.0, math.log1p(d["lt_min"]) * 0.9)
            for k in range(4):
                f = ((t / period) + k / 4.0) % 1.0
                qx, qy = px + (ex - px) * f, py + (ey - py) * f
                draw_glow(surf, (qx, qy), 6, (140, 230, 255), 0.8)
            draw_text(surf, f"ışık süresi {DS._dur(d['lt_min'], True)}", ((px + ex) / 2 + 6, (py + ey) / 2), 11, (150, 220, 255))

    def draw_detail(self, surf, r):
        glass_panel(surf, r, C["gold"], 170, 16)
        p = DS.PROBE[self.sel]
        d, tag, when, ex = DS.position(self.sel)
        draw_icon(surf, "eye" if p[3] == "teleskop" else "satellite", (r.x + 30, r.y + 24), 18, CAT_COL[p[3]])
        draw_text(surf, f"{DS.pname(self.sel, True)} · {p[4]}", (r.x + 50, r.y + 12), 17, C["text"], bold=True)
        if not d:
            draw_text(surf, "Konum verisi yok.", (r.x + 18, r.y + 48), 13, C["text_dim"])
            return
        km = d["delta_au"] * DS.AU_KM
        rows = [("Dünya'ya uzaklık", f"{DS._n(d['delta_au'], 3, True)} AB" if km > 5e6 else f"{fmt_num(km)} km"),
                ("Güneş'e uzaklık", f"{DS._n(d['r_au'], 3, True)} AB"),
                ("Işık süresi (tek yön)", DS._dur(d["lt_min"], True)),
                ("Güneş'e göre radyal hız", f"{DS._n(d['rdot'], 2, True)} km/s")]
        live = DS.dsn_for(self.sel)
        if live:
            l = max(live, key=lambda q: q["rate"])
            rows.append(("DSN bağlantısı", f"{l['station']} {l['dish']}" + (f" · {DS._rate(l['rate'], True)}" if l["rate"] else "")))
        y = r.y + 44
        for i, (a, b) in enumerate(rows):
            x = r.x + 18 + (i % 2) * 290
            draw_text(surf, a, (x, y), 11, C["text_dim"])
            draw_text(surf, b, (x, y + 14), 14, C["text"], bold=True)
            if i % 2:
                y += 36
        if len(rows) % 2:
            y += 36
        draw_paragraph(surf, p[5], (r.x + 18, y), r.w - 36, 12, C["text_dim"], max_lines=2)
        src = ("JPL Horizons · canlı" if tag == "live" else f"JPL Horizons · {when}" +
               (" · bugüne ekstrapolasyon" if tag == "snapshot" and ex > 1 else ""))
        draw_text(surf, src, (r.right - 16, r.bottom - 20), 10, C["text_dim"], anchor="topright")

    def draw_dsn(self, surf, r):
        glass_panel(surf, r, C["green"], 170, 16)
        links, tag, when = DS.dsn_links()
        draw_text(surf, "NASA DERİN UZAY AĞI · ŞU AN", (r.x + 18, r.y + 12), 15, C["text"], bold=True)
        draw_text(surf, ("canlı " if tag == "live" else "") + (when or ""), (r.right - 16, r.y + 14), 10, C["text_dim"],
                  anchor="topright")
        t = time.time() - self.t0
        stations = ["Goldstone", "Madrid", "Canberra"]
        w = (r.w - 36) / 3
        maxrate = max([l["rate"] for l in links] + [1.0])
        for i, st in enumerate(stations):
            x = r.x + 18 + i * w
            sl = [l for l in links if l["station"] == st]
            # anten simgesi: çanak + darbe halkaları (bağlantı varsa)
            ax, ay = int(x + w / 2), r.y + 74
            pygame.draw.arc(surf, C["green"], (ax - 18, ay - 14, 36, 22), math.pi, 2 * math.pi, 2)
            pygame.draw.line(surf, C["green"], (ax, ay - 3), (ax, ay + 14), 2)
            pygame.draw.line(surf, C["green"], (ax - 10, ay + 14), (ax + 10, ay + 14), 2)
            if sl:
                for k in range(3):
                    f = (t * 0.6 + k / 3.0) % 1.0
                    rad = int(10 + f * 26)
                    col = scale_color(C["green"], 1.0 - f)
                    pygame.draw.arc(surf, col, (ax - rad, ay - 10 - rad, rad * 2, rad * 2), math.pi * 0.25, math.pi * 0.75, 1)
            draw_text(surf, st.upper(), (ax, ay + 20), 12, C["text"], bold=True, anchor="midtop")
            y = ay + 42
            seen = set()
            for l in sorted(sl, key=lambda q: -q["rate"]):
                if l["name"] in seen:
                    continue
                seen.add(l["name"])
                if y > r.bottom - 34:
                    break
                draw_text(surf, l["name"], (x + 6, y), 11, C["text"], max_w=w - 12)
                sub = f"{l['dish']} · " + (DS._rate(l["rate"], True) if l["rate"] else "sinyal yok/izleme")
                draw_text(surf, sub, (x + 6, y + 14), 10, C["text_dim"], max_w=w - 12)
                if l["rate"]:
                    bw = (w - 12) * math.log1p(l["rate"]) / math.log1p(maxrate)
                    pygame.draw.rect(surf, scale_color(C["green"], 0.8), (x + 6, y + 28, int(bw), 3))
                y += 38
            if not sl:
                draw_text(surf, "bağlantı yok", (ax, y), 11, C["text_dim"], anchor="midtop")
        draw_text(surf, "Kaynak: NASA DSN Now (eyes.nasa.gov)", (r.x + 18, r.bottom - 20), 10, C["text_dim"])

    def _thumb(self, item):
        if item["id"] in self._img_cache:
            return self._img_cache[item["id"]]
        p = DS.local_thumb(item)
        if not p:
            return None
        try:
            img = pygame.image.load(p).convert()
        except Exception:
            img = None
        self._img_cache[item["id"]] = img
        return img

    def draw_gallery(self, surf, r):
        glass_panel(surf, r, C["gold"], 170, 16)
        items = []
        for w in ("webb", "hubble"):
            its, tag, when = DS.images(w)
            items += [(w, x) for x in its[:3]]
        draw_text(surf, "TELESKOPLARDAN SON GÖRÜNTÜLER", (r.x + 18, r.y + 12), 15, C["text"], bold=True)
        if not items:
            draw_text(surf, "Görüntü verisi yok.", (r.x + 18, r.y + 46), 12, C["text_dim"])
            return
        w, x = items[self.img_i % len(items)]
        img = self._thumb(x)
        box = pygame.Rect(r.x + 18, r.y + 42, 220, r.h - 60)
        pygame.draw.rect(surf, (6, 10, 22), box)
        if img:
            iw, ih = img.get_size()
            s = min(box.w / iw, box.h / ih)
            im = pygame.transform.smoothscale(img, (max(1, int(iw * s)), max(1, int(ih * s))))
            surf.blit(im, im.get_rect(center=box.center))
        else:
            draw_paragraph(surf, "Küçük resim indiriliyor ya da bu cihazda yok.", (box.x + 10, box.y + 10), box.w - 20, 11,
                           C["text_dim"])
        pygame.draw.rect(surf, scale_color(C["gold"], 0.7), box, 1)
        tx = box.right + 14
        nm = "JAMES WEBB" if w == "webb" else "HUBBLE"
        draw_text(surf, f"{nm} · {x['date']}", (tx, box.y), 12, C["gold"], bold=True)
        draw_paragraph(surf, x["title"], (tx, box.y + 20), r.right - tx - 16, 14, C["text"], bold=True, max_lines=3)
        draw_paragraph(surf, x["desc"], (tx, box.y + 82), r.right - tx - 16, 11, C["text_dim"], max_lines=6)
        draw_text(surf, f"{self.img_i % len(items) + 1}/{len(items)} · {DS.CREDIT[w]}", (tx, r.bottom - 22), 10, C["text_dim"],
                  max_w=r.right - tx - 16)
