# -*- coding: utf-8 -*-
"""
MALZEMELER (fiziksel tabanlı)
Bir malzeme: doku takımı (isteğe bağlı) + çarpanlar. Gölgelendirici standard.py; değerler gerçek dünya
ölçümlerine yakın seçilmiştir (pürüzlülük 0 ayna .. 1 mat; metal 0 yalıtkan / 1 iletken).
Mars kütüphanesi: regolit, bazalt, boyalı modül, alüminyum, altın vizör (EVA kaskı), cam, güneş paneli,
kıyafet kumaşı, lastik, ışıyan pencere, roket beyazı/kırmızısı, rover gövdesi, kaynak ışığı…
"""
import numpy as np

F32 = np.float32


class Material:
    __slots__ = ("name", "tex", "tint", "rough", "metal", "emissive", "uv_scale", "normal_k", "triplanar", "dust",
                 "alpha", "transparent", "double_sided", "vcol", "emit_tex", "heat")

    def __init__(self, name, tex=None, tint=(1, 1, 1), rough=0.6, metal=0.0, emissive=(0, 0, 0), uv_scale=1.0,
                 normal_k=1.0, triplanar=False, dust=0.0, alpha=1.0, double_sided=False, vcol=False, emit_tex=0.0):
        self.name = name
        self.heat = (0.3, 0.0)                 # termal görünüm: (albedo, iç ısı akısı W/m²)
        self.tex = tex
        self.tint = np.asarray(tint, F32) ** 2.2            # sRGB ton -> doğrusal
        self.rough, self.metal = rough, metal
        self.emissive = np.asarray(emissive, F32)
        self.uv_scale, self.normal_k, self.triplanar, self.dust = uv_scale, normal_k, triplanar, dust
        self.alpha = alpha
        self.transparent = alpha < 0.999
        self.double_sided = double_sided
        self.vcol = vcol
        self.emit_tex = emit_tex                             # doku rengiyle ışıma (ekranlar)

    def apply(self, prog, res):
        if self.tex is not None:
            self.tex.bind(0)
        else:
            res.white.use(0)
            res.flat_normal.use(1)
            res.default_orm.use(2)
        prog.set_many(u_albedo=0, u_normal=1, u_orm=2, u_tint=tuple(self.tint), u_rough=float(self.rough),
                      u_metal=float(self.metal), u_emissive=tuple(self.emissive), u_uv_scale=float(self.uv_scale),
                      u_normal_k=float(self.normal_k), u_triplanar=float(self.triplanar), u_dust_k=float(self.dust),
                      u_alpha=float(self.alpha), u_textured=1.0 if self.tex is not None else 0.0,
                      u_vcol=1.0 if self.vcol else 0.0, u_emit_tex=float(self.emit_tex))


def mars_library(res, quality="high"):
    """Bütün Mars malzemeleri. Doku boyutu kaliteye göre (düşük 256, yüksek 512, ultra 1024)."""
    n = {"low": 256, "medium": 256, "high": 512, "ultra": 1024}.get(quality, 512)
    regolith = res.texset("regolith", n=n)
    basalt = res.texset("basalt", n=n)
    panel = res.texset("panel", n=max(256, n // 2))
    painted = res.texset("painted", n=max(256, n // 2))
    solar = res.texset("solar", n=256)
    fabric = res.texset("fabric", n=256)
    L = {}
    L["regolith"] = Material("regolit", regolith, (1, 1, 1), 1.0, 0.0, uv_scale=0.25, triplanar=True)
    L["rock"] = Material("bazalt", basalt, (1.0, 0.92, 0.86), 0.9, 0.0, uv_scale=0.6, triplanar=True, dust=0.55)
    L["rock_red"] = Material("pas kaya", basalt, (1.25, 0.85, 0.7), 0.95, 0.0, uv_scale=0.5, triplanar=True, dust=0.7)
    L["hab"] = Material("boyalı modül", painted, (0.95, 0.94, 0.92), 0.85, 0.0, uv_scale=0.35, dust=0.35)
    L["hab_trim"] = Material("koyu kaplama", panel, (0.36, 0.38, 0.42), 0.8, 0.5, uv_scale=0.5, dust=0.25)
    L["aluminum"] = Material("alüminyum", panel, (0.9, 0.91, 0.93), 0.55, 1.0, uv_scale=0.4, dust=0.3)
    L["steel"] = Material("çelik", panel, (0.62, 0.63, 0.66), 0.6, 1.0, uv_scale=0.8, dust=0.2)
    L["gold"] = Material("altın vizör", None, (1.0, 0.78, 0.36), 0.12, 1.0)
    L["glass"] = Material("cam", None, (0.35, 0.5, 0.6), 0.05, 0.0, alpha=0.45)
    L["window"] = Material("ışıyan pencere", None, (0.3, 0.45, 0.6), 0.1, 0.0, emissive=(0.0, 0.0, 0.0))
    L["window_lit"] = Material("aydınlık pencere", None, (0.5, 0.55, 0.6), 0.1, 0.0, emissive=(3.2, 2.4, 1.5))
    L["solar"] = Material("güneş paneli", solar, (1, 1, 1), 1.0, 1.0, uv_scale=0.5, dust=0.25)
    L["suit"] = Material("EVA kıyafeti", fabric, (1, 1, 1), 1.0, 0.0, uv_scale=2.0, dust=0.25)
    L["suit_orange"] = Material("turuncu şerit", fabric, (1.0, 0.45, 0.15), 1.0, 0.0, uv_scale=2.0)
    L["rubber"] = Material("lastik", None, (0.12, 0.12, 0.13), 0.9, 0.0, dust=0.6)
    L["rocket_white"] = Material("roket gövdesi", painted, (0.97, 0.97, 0.96), 0.45, 0.0, uv_scale=0.3, dust=0.15)
    L["rocket_red"] = Material("roket burnu", painted, (0.85, 0.2, 0.12), 0.45, 0.0, uv_scale=0.3)
    L["rocket_black"] = Material("ısı kalkanı", None, (0.06, 0.06, 0.07), 0.7, 0.0)
    L["rover"] = Material("rover gövdesi", painted, (0.92, 0.92, 0.9), 0.6, 0.1, uv_scale=0.6, dust=0.5)
    L["rover_frame"] = Material("rover şasisi", panel, (0.5, 0.52, 0.56), 0.5, 0.9, uv_scale=1.0, dust=0.5)
    L["lamp"] = Material("lamba", None, (1, 1, 1), 0.3, 0.0, emissive=(6.0, 5.0, 3.6))
    L["beacon"] = Material("işaret ışığı", None, (1, 0.3, 0.2), 0.3, 0.0, emissive=(9.0, 1.2, 0.6))
    L["accent_cyan"] = Material("durum ışığı", None, (0.3, 0.9, 1.0), 0.3, 0.0, emissive=(0.6, 2.4, 3.2))
    L["pad"] = Material("beton rampa", basalt, (0.62, 0.6, 0.58), 0.85, 0.0, uv_scale=0.3, dust=0.6)
    L["yellow"] = Material("sarı işaret", painted, (0.95, 0.75, 0.1), 0.6, 0.0, uv_scale=0.5, dust=0.4)
    L["container_orange"] = Material("kap turuncu", panel, (0.85, 0.42, 0.16), 0.6, 0.3, uv_scale=0.5, dust=0.45)
    L["container_blue"] = Material("kap mavi", panel, (0.2, 0.42, 0.7), 0.6, 0.3, uv_scale=0.5, dust=0.45)
    L["plant"] = Material("bitki", None, (0.25, 0.6, 0.22), 0.7, 0.0, emissive=(0.02, 0.06, 0.02))
    scr = res.texset("screen", n=256)
    scr2 = res.texset("screen", n=256, seed=11, hue=(1.0, 0.7, 0.25))
    L["screen"] = Material("ekran", scr, (1, 1, 1), 0.2, 0.0, emit_tex=2.6)
    L["screen_amber"] = Material("ekran (amber)", scr2, (1, 1, 1), 0.2, 0.0, emit_tex=2.4)
    L["leaf"] = Material("yaprak", res.texset("leaf", n=128), (1, 1, 1), 0.6, 0.0, double_sided=True,
                         emissive=(0.0, 0.0, 0.0))
    L["soil"] = Material("yetiştirme ortamı", regolith, (0.45, 0.36, 0.3), 1.0, 0.0, uv_scale=1.5)
    L["skin"] = Material("cilt", None, (0.85, 0.65, 0.52), 0.6, 0.0)
    from .thermal import heat_for
    for key, m in L.items():                        # termal görünüm: (albedo, iç ısı akısı) kütüphane anahtarından
        m.heat = heat_for(key)
    return L
