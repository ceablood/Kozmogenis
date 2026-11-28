# -*- coding: utf-8 -*-
"""Araç kontrol panelleri: rover gösterge paneli ve roket kalkış paneli (yalnız çizim; mantık rover.py / ascent.py)."""
import math

import pygame

from ..config import C, H, W
from ..i18n import tr
from ..ui import chip, draw_bar, draw_text, glass_panel
from . import ascent as A


def _gauge(surf, c, r, frac, col, label, value):
    pygame.draw.circle(surf, (20, 26, 44), c, r)
    pygame.draw.circle(surf, (70, 80, 110), c, r, 2)
    a0, a1 = math.radians(225), math.radians(-45)
    n = 40
    pts = []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        pts.append((c[0] + math.cos(a) * (r - 8), c[1] - math.sin(a) * (r - 8)))
    pygame.draw.lines(surf, (50, 60, 84), False, pts, 6)
    m = max(1, int(n * max(0.0, min(1.0, frac))))
    pygame.draw.lines(surf, col, False, pts[:m + 1], 6)
    draw_text(surf, value, (c[0], c[1] - 6), 26, C["text"], bold=True, anchor="center", raw=True)
    draw_text(surf, label, (c[0], c[1] + 22), 12, C["text_dim"], anchor="center")


def rover_dashboard(surf, rv):
    r = pygame.Rect(W // 2 - 430, H - 190, 860, 168)
    glass_panel(surf, r, C["orange"], 215, 18)
    kmh = abs(rv.v) * 3.6
    _gauge(surf, (r.x + 90, r.y + 88), 66, kmh / 30.0, C["cyan"], "km/sa", f"{kmh:.0f}")
    draw_text(surf, rv.gear, (r.x + 90, r.y + 140), 18, C["gold"], bold=True, anchor="center", raw=True)
    x = r.x + 180
    draw_bar(surf, (x, r.y + 22, 300, 18), rv.battery / 100, C["green"] if rv.battery > 20 else C["red"],
             label=tr("Batarya"), value=f"%{rv.battery:.0f}" + (" ⚡" if rv.charging else ""), size=12)
    draw_bar(surf, (x, r.y + 66, 300, 18), 1 - rv.damage / 100, C["gold"], label=tr("Araç durumu"), value=f"%{100 - rv.damage:.0f}",
             size=12)
    draw_text(surf, tr("Güç: {0:.1f} kW · Kilometre: {1:.2f} km").format(rv.power_kw, rv.odometer / 1000), (x, r.y + 104), 14,
              C["text"], raw=True)
    draw_text(surf, tr("Eğim {0:+.0f}° · Yatış {1:+.0f}°").format(math.degrees(rv.pitch), math.degrees(rv.roll)), (x, r.y + 128), 14,
              C["text_dim"], raw=True)
    # direksiyon göstergesi
    cx, cy = r.x + 600, r.y + 84
    pygame.draw.circle(surf, (70, 80, 110), (cx, cy), 48, 3)
    a = -rv.steer * 2.2 + math.pi / 2
    for d in (0, math.pi * 2 / 3, -math.pi * 2 / 3):
        pygame.draw.line(surf, C["text"], (cx, cy), (cx + math.cos(a + d) * 46, cy - math.sin(a + d) * 46), 3)
    draw_text(surf, "Direksiyon", (cx, cy + 62), 12, C["text_dim"], anchor="center")
    x2 = r.x + 680
    chip(surf, (x2, r.y + 18), "OYUN SİMÜLASYONU", C["gold"], 11)
    draw_text(surf, tr("Kamera: {0}").format(tr("Kokpit") if rv.cam_mode == "cockpit" else tr("Takip")), (x2, r.y + 50), 13,
              C["text"], raw=True)
    lines = ["W gaz · S fren/geri", "A/D direksiyon", "SPACE el freni", "C kamera · E in"]
    for k, ln in enumerate(lines):
        draw_text(surf, ln, (x2, r.y + 74 + k * 20), 12, C["text_dim"])
    if rv.battery <= 0:
        draw_text(surf, "BATARYA BİTTİ: aksak mod (en çok 0,4 m/s). Hangarda şarj et.", (r.centerx, r.y - 18), 15, C["red"],
                  bold=True, anchor="center")


def rocket_panel(surf, asc, game_fuel):
    r = pygame.Rect(W - 520, 150, 496, H - 200)
    glass_panel(surf, r, C["red"], 225, 18)
    draw_text(surf, "ROKET KONTROL PANELİ", (r.x + 20, r.y + 16), 20, C["text"], bold=True)
    chip(surf, (r.x + 20, r.y + 48), "GERÇEK FİZİK · OYUN ROKETİ", C["green"], 11)
    apo, peri = asc.orbit()
    v = math.hypot(asc.vx, asc.vh)
    twr = (A.THRUST * asc.throttle) / (asc.mass * asc.gravity()) if asc.prop > 0 else 0.0
    rows = [
        (tr("Durum"), {"pre": tr("Rampada"), "count": tr("Geri sayım {0:.0f}").format(max(0, asc.count)),
                       "flight": tr("Uçuşta"), "orbit": tr("YÖRÜNGEDE"), "fail": tr("BAŞARISIZ")}[asc.state]),
        (tr("Görev süresi"), f"T+{int(asc.t // 60):02d}:{int(asc.t % 60):02d}"),
        (tr("İrtifa"), f"{asc.h / 1000:,.1f} km".replace(",", ".")),
        (tr("Hız"), f"{v:,.0f} m/s".replace(",", ".")),
        (tr("Dikey hız"), f"{asc.vh:+,.0f} m/s".replace(",", ".")),
        (tr("Apoapsis"), "∞" if apo == float("inf") else f"{apo / 1000:,.0f} km".replace(",", ".")),
        (tr("Periapsis"), "—" if peri < 0 else f"{peri / 1000:,.0f} km".replace(",", ".")),
        (tr("İtki / Eğim"), f"%{asc.throttle * 100:.0f} · {asc.pitch:.0f}°"),
        (tr("İtki/ağırlık"), f"{twr:.2f}"),
        (tr("Dinamik basınç (en çok)"), f"{asc.q:,.0f} Pa ({asc.maxq:,.0f})".replace(",", ".")),
        (tr("Kalan Δv"), f"{asc.dv_left():,.0f} m/s".replace(",", ".")),
        (tr("Otomatik pilot"), (tr("AÇIK") + f" · {asc.ap_phase}") if asc.auto else tr("KAPALI")),
        (tr("Zaman hızı"), f"×{asc.warp}"),
    ]
    y = r.y + 80
    for k, v_ in rows:
        draw_text(surf, k, (r.x + 20, y), 14, C["text_dim"], raw=True)
        draw_text(surf, v_, (r.right - 20, y), 15, C["text"], bold=True, anchor="topright", raw=True)
        y += 24
    y += 14
    draw_bar(surf, (r.x + 20, y + 6, r.w - 40, 18), asc.prop / A.PROP, C["orange"], label=tr("Yakıt"),
             value=f"%{asc.prop / A.PROP * 100:.0f}", size=12)
    y += 44
    if asc.state == "pre":
        draw_text(surf, tr("Ajans yakıt deposu: {0:.0f} · Yükleme: {1:.0f} birim").format(game_fuel, A.FUEL_COST), (r.x + 20, y),
                  13, C["text_dim"], raw=True)
        y += 20
        draw_text(surf, tr("Yakıt yüklendi") if asc.fuel_loaded else tr("Yakıt yüklenmedi"), (r.x + 20, y), 13,
                  C["green"] if asc.fuel_loaded else C["orange"], raw=True)
        y += 24
    # yörünge çizimi (Mars ve yol)
    plot = pygame.Rect(r.x + 20, y + 4, r.w - 40, max(60, r.bottom - y - 90))
    pygame.draw.rect(surf, (8, 10, 20), plot, 0, 8)
    sc = plot.h / 2 / (A.R + 400e3)
    c = (plot.centerx, plot.centery + int(A.R * sc * 0.0))
    pygame.draw.circle(surf, (170, 90, 60), c, int(A.R * sc))
    pygame.draw.circle(surf, (120, 140, 200), c, int((A.R + A.TARGET_PERI) * sc), 1)
    pts = []
    for (x, h) in asc.track[-600:] + [(asc.x, asc.h)]:
        ang = x / A.R
        rr = (A.R + h) * sc
        pts.append((c[0] + math.sin(ang) * rr, c[1] - math.cos(ang) * rr))
    if len(pts) > 1:
        pygame.draw.lines(surf, C["cyan"], False, pts, 2)
    pygame.draw.circle(surf, C["gold"], (int(pts[-1][0]), int(pts[-1][1])), 4)
    draw_text(surf, "W/S itki · A/D eğim · O otopilot · 1/2/3 zaman", (plot.centerx, plot.bottom + 8), 12, C["text_mute"],
              anchor="midtop")
