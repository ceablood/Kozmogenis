# -*- coding: utf-8 -*-
"""
UZAY PROGRAMI EKRANI
Sol: kategori ve araç seçimi. Orta: gerçek referans, rota ve fırlatıcı seçimi, fizik hesabı (Δv, C3, kademe,
alçak yörünge kütlesi / fırlatıcı kapasitesi, yolculuk süresi). Sağ: şematik yörünge çizimi (ölçeksiz) ve
yörüngedeki araçlar. Hesaplar spaceprog.plan / orbital.py'dedir; burada yalnız gösterilir.
"""
import math

import pygame

from . import Scene
from .. import orbital as O
from .. import spaceprog as SP
from ..config import C, H, TOPBAR_H
from ..fx import draw_glow, scale_color
from .deepspace_view import DeepSpaceView
from ..ui import Button, Tabs, draw_bar, draw_icon, draw_paragraph, draw_text, glass_panel, fmt_num

EARTH_DESTS = {"leo400": 400, "leo540": 540, "sso700": 700, "meo": 20200, "gto": 35786}
HELIO = {"venus": 0.723, "earth": 1.0, "mars": 1.524, "jupiter": 5.203, "saturn": 9.537, "pluto": 39.48}
DEST_AU = {"venus": 0.723, "mars": 1.524, "jupiter": 5.203, "jupiter_ga": 5.203, "saturn": 9.537, "saturn_ga": 9.537,
           "pluto": 39.48, "pluto_ga": 39.48, "bennu": 1.126, "dimorphos": 1.64}
STATE_TR = {"transit": "Yolda", "return": "Dönüşte", "active": "Çalışıyor", "done": "Tamamlandı", "lost": "Kaybedildi"}
STATE_COL = {"transit": C["cyan"], "return": C["gold"], "active": C["green"], "done": C["text_dim"], "lost": C["red"]}


def _dur(days):
    if days < 1.0:
        return f"{days * 24:.1f} saat"
    if days < 400:
        return f"{days:.0f} gün"
    return f"{days / SP.YR:.1f} yıl"


def _game_dur(minutes):
    sec = minutes / 2.0                                       # GAME_MIN_PER_SEC = 2
    return f"{sec:.0f} sn" if sec < 90 else f"{sec / 60:.1f} dk"


class ProgramScene(Scene):
    music = "base"
    ambient = "amb_control"
    title = "UZAY PROGRAMI"
    title_icon = "satellite"
    accent = C["cyan"]

    def __init__(self, app):
        super().__init__(app)
        self.ensure_bg("deep", 31, 0.7)
        self.cat = 0
        self.sel = {}
        self.dest = {}
        self.launcher = {}
        self.deep = DeepSpaceView(self)

    @property
    def is_deep(self):
        return self.cat == len(SP.CATEGORIES)

    def enter(self, cat=None, **kw):
        if cat is not None:
            self.cat = cat
        self.rebuild()

    # ------------------------------------------------------------ seçim
    def kinds(self):
        c = SP.CATEGORIES[self.cat][0]
        return [k for k in SP.KINDS if k["cat"] == c]

    def kind(self):
        ks = self.kinds()
        key = self.sel.get(self.cat, ks[0]["key"])
        return SP.KIND[key] if key in SP.KIND else ks[0]

    def plan(self):
        k = self.kind()
        return self.game.space_plan(k["key"], self.dest.get(k["key"]), self.launcher.get(k["key"]))

    def set_cat(self, i):
        self.cat = i
        self.app.audio.play("tick")
        self.rebuild()

    def pick(self, key):
        self.sel[self.cat] = key
        self.app.audio.play("tick")
        self.rebuild()

    def set_dest(self, key):
        self.dest[self.kind()["key"]] = key
        self.launcher.pop(self.kind()["key"], None)            # rota değişince uygun fırlatıcı yeniden önerilir
        self.rebuild()

    def set_launcher(self, key):
        self.launcher[self.kind()["key"]] = key
        self.rebuild()

    def launch(self):
        k = self.kind()
        if self.act(self.game.space_launch, k["key"], self.dest.get(k["key"]), self.launcher.get(k["key"]),
                    ok_sound="whoosh"):
            self.app.say(f"{k['name']} fırlatıldı. Yolculuğu Uzay Programı ekranından izleyebilirsin.", "happy")
        self.rebuild()

    # ------------------------------------------------------------ arayüz
    def rebuild(self):
        self.widgets = []
        self.back_button()
        self.add(Tabs((40, TOPBAR_H + 100, 960, 46),
                      [c[1] for c in SP.CATEGORIES] + ["DERİN UZAY"], self.set_cat, C["cyan"], self.cat,
                      [c[2] for c in SP.CATEGORIES] + ["antenna"]))
        if self.is_deep:
            self.deep.build()
            return
        cur = self.kind()
        for i, k in enumerate(self.kinds()):
            b = self.add(Button((40, TOPBAR_H + 166 + i * 58, 340, 50), k["name"], (lambda key=k["key"]: self.pick(key)),
                                accent=C["cyan"], icon=k["icon"], size=14))
            b.selected = k["key"] == cur["key"]
        p = self.plan()
        x0, y = 400, TOPBAR_H + 372
        if len(cur["dests"]) > 1:
            for i, dk in enumerate(cur["dests"]):
                b = self.add(Button((x0 + i * 296, y, 288, 40), SP.DESTS[dk][0], (lambda d=dk: self.set_dest(d)),
                                    accent=C["violet"], size=13))
                b.selected = p["dest"]["key"] == dk
        y += 52
        pad = max(1, self.game.lvl("pads"))
        for i, L in enumerate(SP.LAUNCHERS):
            b = self.add(Button((x0 + i * 148, y, 142, 40), L["name"].replace(" fırlatıcı", "").upper(),
                                (lambda key=L["key"]: self.set_launcher(key)), accent=C["gold"], size=12,
                                tooltip=f"{L['ref']}: alçak yörüngeye {fmt_num(L['leo'])} kg · {L['cost']} Para"))
            b.selected = p["launcher"]["key"] == L["key"]
            if L["pad"] > pad:
                b.set_enabled(False, f"Rampa seviyesi {L['pad']} gerekli")
        lb = self.add(Button((x0, H - 140, 590, 56), f"FIRLAT · {fmt_num(p['cost'])} PARA", self.launch,
                             accent=C["green"], icon="rocket", size=18, style="big"))
        lb.set_enabled(p["ok"], p["why"][0] if p["why"] else "")

    def update(self, dt):
        super().update(dt)
        st = SP.state(self.game)
        sig = (self.game.money // 50, len(st["assets"]), tuple(a["state"] for a in st["assets"]), self.game.lvl("pads"),
               len(self.game.s["research"]["done"]))
        if getattr(self, "_sig", None) != sig:
            self._sig = sig
            self.rebuild()

    # ------------------------------------------------------------ çizim
    def draw(self, surf):
        g = self.game
        self.bg.draw(surf, 0.7)
        sm = SP.summary(g)
        self.draw_title(surf, sub=f"{sm['active']} araç çalışıyor · {sm['transit']} yolda · {sm['lost']} kayıp · "
                                  f"zaman ölçeği: 1 gerçek gün = 1 oyun dakikası")
        if self.is_deep:
            self.draw_widgets(surf)
            self.deep.draw(surf)
            return
        k, p = self.kind(), self.plan()
        self.draw_detail(surf, k, p)
        self.draw_diagram(surf, pygame.Rect(1020, TOPBAR_H + 100, 540, 330), k, p)
        self.draw_assets(surf, pygame.Rect(1020, TOPBAR_H + 446, 540, H - TOPBAR_H - 530))
        self.draw_widgets(surf)

    def draw_detail(self, surf, k, p):
        r = pygame.Rect(400, TOPBAR_H + 166, 600, 196)
        glass_panel(surf, r, C["cyan"], 170, 16)
        draw_icon(surf, k["icon"], (r.x + 30, r.y + 28), 22, C["cyan"])
        draw_text(surf, k["name"].upper(), (r.x + 54, r.y + 14), 20, C["text"], bold=True)
        draw_text(surf, f"{fmt_num(k['mass'])} kg · yapım {fmt_num(k['build'])} Para", (r.right - 18, r.y + 18), 13,
                  C["text_dim"], anchor="topright")
        draw_paragraph(surf, "Gerçek örnek: " + k["ref"], (r.x + 20, r.y + 50), r.w - 40, 13, C["gold"], max_lines=3)
        draw_paragraph(surf, k["desc"], (r.x + 20, r.y + 108), r.w - 40, 13, C["text_dim"], max_lines=2)
        pay = k.get("pay", {})
        bits = []
        if pay.get("money"):
            bits.append(f"{fmt_num(pay['money'])} Para")
        if pay.get("rp"):
            bits.append(f"{fmt_num(pay['rp'])} Puan")
        life = f"ömür boyu ({_dur(k['life'])}): " + " + ".join(bits) if bits else ""
        arr = k.get("arrive") or k.get("ret")
        if arr:
            life += ("  ·  " if life else "") + ("dönüşte" if k.get("ret") else "varışta") + \
                f" +{fmt_num(arr.get('rp', 0))} Puan" + (f", +{arr['money']} Para" if arr.get("money") else "")
        draw_text(surf, "Getiri " + life, (r.x + 20, r.bottom - 30), 13, C["green"], bold=True, max_w=r.w - 40)
        # fizik paneli
        f = pygame.Rect(400, TOPBAR_H + 472, 600, H - TOPBAR_H - 632)
        glass_panel(surf, f, C["violet"], 160, 16)
        d = p["dest"]
        y = f.y + 14
        draw_text(surf, f"Hedef: {d['name']}", (f.x + 18, y), 15, C["text"], bold=True)
        draw_text(surf, d["note"], (f.right - 18, y + 2), 12, C["text_dim"], anchor="topright", max_w=300)
        y += 30
        rows = [("Gereken itki (alçak yörüngeden)", f"Δv {d['dv'] / 1000:.2f} km/s")]
        if "c3" in d:
            rows.append(("Fırlatma enerjisi", f"C3 {d['c3']:.1f} km²/s²"))
        rows.append(("Yolculuk", f"{_dur(p['travel_days'])} gerçek · oyunda {_game_dur(p['game_min'])}"))
        if p["m0"] is not None:
            rows.append(("Üst kademe", f"{p['stages']} kademe · Isp {SP.UPPER_ISP:.0f} s"))
        rows.append(("Başarısızlık riski", f"%{p['risk'] * 100:.0f} (fırlatma{' + iniş' if k.get('rover') else ' + varış' if k.get('risk') else ''})"))
        for a, b in rows:
            draw_text(surf, a, (f.x + 18, y), 13, C["text_dim"])
            draw_text(surf, b, (f.right - 18, y), 13, C["text"], bold=True, anchor="topright")
            y += 22
        L = p["launcher"]
        y += 4
        if p["m0"] is None:
            draw_text(surf, "Bu Δv üç kademeyle bile aşılamaz.", (f.x + 18, y), 13, C["red"], bold=True)
        else:
            fr = p["m0"] / L["leo"]
            draw_text(surf, f"Alçak yörünge kütlesi {p['m0'] / 1000:.1f} t / {L['name'].lower()} ({L['ref']}) "
                            f"{L['leo'] / 1000:.1f} t", (f.x + 18, y), 12, C["text_dim"], max_w=f.w - 36)
            draw_bar(surf, (f.x + 18, y + 20, f.w - 36, 10), min(1.0, fr), C["green"] if fr <= 1.0 else C["red"], glow=False)
        if p["why"]:
            draw_text(surf, p["why"][0], (f.x + 18, f.bottom - 26), 13, C["orange"], bold=True, max_w=f.w - 36)
        elif p["best"] is not None and p["best"]["key"] != L["key"]:
            draw_text(surf, f"Daha ucuz yeterli fırlatıcı: {p['best']['name']}", (f.x + 18, f.bottom - 26), 12, C["gold"])

    def draw_diagram(self, surf, r, k, p):
        glass_panel(surf, r, C["blue"] if "blue" in C else C["cyan"], 190, 16)
        pygame.draw.rect(surf, (4, 6, 14), r.inflate(-12, -12), border_radius=12)
        old = surf.get_clip()
        surf.set_clip(r.inflate(-12, -12))
        dk = p["dest"]["key"]
        if dk in EARTH_DESTS or dk in ("l2", "moon"):
            self._earth_view(surf, r)
            label = "Dünya yörüngeleri (yarıçap logaritmik)"
        else:
            self._helio_view(surf, r)
            label = "Güneş sistemi (yarıçap karekök ölçekli, şematik)"
        surf.set_clip(old)
        draw_text(surf, label, (r.x + 16, r.bottom - 26), 11, C["text_mute"])

    def _earth_rpx(self, alt_km):
        return 34 + 112 * math.log10((O.R_EARTH / 1e3 + alt_km) / 6378.0) / math.log10(42164.0 / 6378.0)

    def _earth_view(self, surf, r):
        cx, cy = r.x + 230, r.centery - 6
        pygame.draw.circle(surf, (40, 90, 170), (cx, cy), 30)
        pygame.draw.circle(surf, (120, 190, 255), (cx, cy), 30, 2)
        draw_glow(surf, (cx, cy), 50, (80, 150, 255), 0.35)
        for dk, alt in EARTH_DESTS.items():
            rr = self._earth_rpx(alt)
            pygame.draw.circle(surf, (40, 60, 90) if dk != self.plan()["dest"]["key"] else C["cyan"], (cx, cy), int(rr), 1)
        draw_text(surf, "GEO", (cx + self._earth_rpx(35786) + 4, cy - 8), 10, C["text_mute"])
        draw_text(surf, "MEO", (cx + self._earth_rpx(20200) + 4, cy - 8), 10, C["text_mute"])
        # L2 ve Ay: çizim dışı yön okları
        draw_text(surf, "→ L2 (1,5 milyon km)", (r.right - 150, cy - 40), 11, C["text_dim"])
        draw_text(surf, "→ Ay (384.400 km)", (r.right - 150, cy + 30), 11, C["text_dim"])
        g = self.game
        for a in SP.state(g)["assets"]:
            if a["state"] not in ("active", "transit") or a["dest"] not in EARTH_DESTS:
                continue
            alt = EARTH_DESTS[a["dest"]]
            per_h = O.period(O.MU_EARTH, O.R_EARTH + alt * 1e3) / 3600.0
            ang = self.t * 2 * math.pi / (per_h * 2.0) + a["id"] * 1.7          # gerçek dönem oranında (2 sn/saat)
            rr = self._earth_rpx(alt)
            col = C["green"] if a["state"] == "active" else C["cyan"]
            px, py = cx + math.cos(ang) * rr, cy + math.sin(ang) * rr
            pygame.draw.circle(surf, col, (int(px), int(py)), 4)
            draw_glow(surf, (px, py), 10, col, 0.5)

    def _helio_rpx(self, au):
        return 14 + 150 * math.sqrt(au / 39.48)

    def _helio_view(self, surf, r):
        cx, cy = r.x + 270, r.centery - 6
        draw_glow(surf, (cx, cy), 26, (255, 210, 120), 0.9)
        pygame.draw.circle(surf, (255, 220, 140), (cx, cy), 7)
        for name, au in HELIO.items():
            rr = self._helio_rpx(au)
            pygame.draw.circle(surf, (50, 60, 80), (cx, cy), int(rr), 1)
            ang = -0.6 - 0.35 * list(HELIO).index(name)
            col = (120, 190, 255) if name == "earth" else (200, 170, 140)
            pygame.draw.circle(surf, col, (int(cx + math.cos(ang) * rr), int(cy + math.sin(ang) * rr)), 3)
        g = self.game
        sel = self.plan()["dest"]["key"]
        items = [(None, sel, 0.0)] + [(a, a["dest"], SP.progress(g, a)) for a in SP.state(g)["assets"]
                                      if a["state"] in ("transit", "return") and a["dest"] in DEST_AU]
        for a, dk, prog in items:
            if dk not in DEST_AU:
                continue
            r1, r2 = self._helio_rpx(1.0), self._helio_rpx(DEST_AU[dk])
            base = -0.6 + (a["id"] * 0.9 if a else 0.0)
            ac = (r1 + r2) / 2.0                                  # şematik aktarım elipsi (Güneş odakta)
            pts = []
            for i in range(41):
                th = math.pi * i / 40
                rad = ac * (1 - ((r2 - r1) / (r1 + r2)) ** 2) / (1 - (r2 - r1) / (r1 + r2) * math.cos(th))
                pts.append((cx + math.cos(base + th) * rad, cy + math.sin(base + th) * rad))
            col = C["gold"] if a is None else STATE_COL[a["state"]]
            pygame.draw.lines(surf, scale_color(col, 0.6 if a is None else 1.0), False, pts, 1)
            if a is not None:
                i = int(min(40, prog * 40)) if a["state"] == "transit" else int(max(0, 40 - prog * 40))
                pygame.draw.circle(surf, col, (int(pts[i][0]), int(pts[i][1])), 4)
                draw_glow(surf, pts[i], 10, col, 0.6)

    def draw_assets(self, surf, r):
        glass_panel(surf, r, C["green"], 170, 16)
        g = self.game
        st = SP.state(g)["assets"]
        draw_text(surf, "ARAÇLAR", (r.x + 18, r.y + 12), 16, C["text"], bold=True)
        if not st:
            draw_paragraph(surf, "Henüz araç yok. Soldan bir araç seç, rotasını ve fırlatıcısını belirle, fırlat.",
                           (r.x + 18, r.y + 44), r.w - 36, 13, C["text_dim"])
            return
        rows = sorted(st, key=lambda a: (a["state"] in ("done", "lost"), -a["id"]))
        y = r.y + 42
        for a in rows[: max(1, (r.h - 50) // 40)]:
            k = SP.KIND[a["kind"]]
            col = STATE_COL[a["state"]]
            draw_icon(surf, k["icon"], (r.x + 30, y + 14), 16, col)
            draw_text(surf, a["name"], (r.x + 50, y), 13, C["text"], bold=True, max_w=200)
            label = STATE_TR[a["state"]]
            if a["state"] == "lost":
                label = a.get("why", label)
            elif a["state"] == "active" and k.get("rover"):
                label += f" · {a['km']:.1f} km · güç %{a['power'] * 100:.0f}"
            elif a["state"] == "active" and a.get("supply", 0) > 0:
                label += f" · ikmal {a['supply']:.0f} gün"
            draw_text(surf, label, (r.x + 50, y + 18), 11, col, max_w=250)
            if a["state"] in ("transit", "return", "active"):
                draw_bar(surf, (r.x + 290, y + 8, 100, 6), SP.progress(g, a), col, glow=False)
            e = a["earned"]
            txt = " · ".join(t for t in ((f"{e['rp']:.0f} Puan" if e["rp"] else ""),
                                         (f"{e['money']:.0f} Para" if e["money"] else "")) if t) or "-"
            draw_text(surf, txt,
                      (r.right - 16, y + 4), 11, C["gold"], anchor="topright")
            y += 40
