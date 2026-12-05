# -*- coding: utf-8 -*-
"""
ROKET EGZOZ ALEVİ (hacim benzeri yüzey gölgelendiricisi)
Her motor çanının altında içi boş, çift yüzlü bir koni çizilir; renk gölgelendiricide üretilir:
  * Yakıt: metan + sıvı oksijen (metaloks). Mars'ta yerinde üretim (ISRU, Sabatier tepkimesi: CO₂ + 4H₂ → CH₄ + 2H₂O)
    için en uygun yakıt budur; alevi isli değil, mavimsi-mor çekirdekli ve neredeyse saydamdır.
  * Şok elmasları: aşırı/eksik genişlemiş jette basınç dalgalanmasıyla oluşan parlak düğümler; aralığı yaklaşık
    1,2 × çıkış çapı × √(Pc/Pa) ile ölçeklenir — oyunda kaba bir yaklaşım: ortam basıncı düştükçe aralık uzar.
  * Ortam basıncı: Mars yüzeyinde ~610 Pa, ölçek yüksekliği ~11,1 km (NASA). İrtifa arttıkça basınç düşer, jet
    eksik genişler ve alev yanlara açılır (koni genişler, uzar, söner).
  * Kenar yumuşatma: yüzey normali bakış yönüne dik olduğu yerde saydamlaşır (hacim kalınlığına yaklaşım).
Toplamsal karışım, derinlik yazmaz. Ateşleme sırasında güçlü bir turuncu-beyaz nokta ışık zemini aydınlatır
(renderer.extra_lights).
"""
import math

import numpy as np

from . import glmath as M
from . import mesh as MS

F32 = np.float32
P0 = 610.0           # Pa, Mars ortalama yüzey basıncı
H_SCALE = 11100.0    # m

VS = r"""
#include "common"
#include "frame"
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
uniform mat4 u_model;
out vec3 v_local;
out vec3 v_wpos;
out vec3 v_nrm;
void main() {
    v_local = in_pos;
    vec4 w = u_model * vec4(in_pos, 1.0);
    v_wpos = w.xyz;
    v_nrm = normalize(mat3(u_model) * in_nrm);
    gl_Position = u_view_proj * w;
}
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
in vec3 v_local;
in vec3 v_wpos;
in vec3 v_nrm;
uniform float u_throttle;
uniform float u_diamond;        // şok elması aralığı (yerel birim)
uniform float u_expand;         // 0 yüzey .. 1 vakuma yakın
uniform float u_seed;
out vec4 f_color;
void main() {
    float t = clamp(-v_local.y, 0.0, 1.0);                  // 0 çan çıkışı .. 1 alev ucu
    vec3 V = normalize(u_cam_pos - v_wpos);
    float edge = abs(dot(normalize(v_nrm), V));
    float thick = pow(edge, 1.6);                            // kenarda ince, ortada kalın
    float ang = atan(v_local.z, v_local.x);
    float n = 0.5 + 0.5 * fbm3(vec3(ang * 2.0 + u_seed, t * 6.0 - u_time * 14.0, u_time * 3.0), 3);
    // çekirdek: çan çıkışında parlak, uca doğru söner (genişledikçe daha hızlı)
    float core = exp(-t * (3.2 + 2.0 * u_expand)) * (0.75 + 0.5 * n);
    // şok elmasları: yüzey basıncında belirgin, irtifada kaybolur
    float sd = pow(0.5 + 0.5 * cos(t / max(u_diamond, 0.02) * 6.2832), 6.0) * exp(-t * 4.0) * (1.0 - u_expand);
    vec3 blue = vec3(0.35, 0.45, 1.0);
    vec3 pink = vec3(1.0, 0.55, 0.75);
    vec3 orange = vec3(1.0, 0.55, 0.2);
    vec3 col = blue * core * 2.2 + pink * sd * 3.5 + orange * core * 0.4 * (1.0 - t);
    col *= thick * u_throttle;
    col *= smoothstep(1.0, 0.7, t);                          // uçta yumuşak bitiş
    f_color = vec4(col * 3.0, 1.0);
}
"""


def ambient_pressure(alt_m):
    return P0 * math.exp(-max(0.0, alt_m) / H_SCALE)


class Plume:
    """Roket motorlarının alevi. nozzles: roketin yerel uzayında (x, y, z, çıkış yarıçapı)."""

    def __init__(self, ctx, res, nozzles):
        self.ctx = ctx
        self.prog = res.program("plume", VS, FS)
        self.mesh = res.mesh("plume_cone", lambda: MS.lathe([(1.0, 0.0), (1.08, -0.08), (1.35, -0.35), (1.6, -1.0)], 24))
        self.nozzles = list(nozzles)
        self.active = False
        self.origin = np.zeros(3, F32)
        self.throttle = 0.0
        self.alt = 0.0
        self.light = None

    def set_state(self, origin, throttle, alt):
        self.origin = np.asarray(origin, F32)
        self.throttle = float(throttle)
        self.alt = float(alt)
        self.active = self.throttle > 0.01

    def params(self):
        """(uzunluk ölçeği, genişlik ölçeği, şok aralığı, genişleme) — ortam basıncından."""
        pa = ambient_pressure(self.alt)
        expand = 1.0 - pa / P0                                    # 0 yüzey .. 1 vakum
        length = (11.0 + 14.0 * expand) * (0.6 + 0.4 * self.throttle)
        width = 1.0 + 2.6 * expand ** 0.7
        diamond = min(0.6, 0.12 * math.sqrt(1.0 + 3.0 * expand))   # yerel birimde (alev boyuna oran)
        return length, width, diamond, expand

    def frame_light(self):
        """Zemini aydınlatan ateşleme ışığı (renderer lights biçimi): (mesafe, konum, renk, yarıçap)."""
        if not self.active:
            return None
        pos = self.origin + np.array((0.0, -2.0, 0.0), F32)
        k = self.throttle * (0.85 + 0.15 * math.sin(self.alt * 0.37 + len(self.nozzles)))
        return (0.0, pos, np.array((40.0, 24.0, 16.0), F32) * k, 80.0)

    def draw_transparent(self, r):
        if not self.active:
            return
        ctx = self.ctx
        p = self.prog
        r.set_frame(p)
        L, Wd, dia, ex = self.params()
        p.set("u_throttle", self.throttle)
        p.set("u_diamond", dia)
        p.set("u_expand", ex)
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.ONE, ctx.ONE
        ctx.depth_mask = False
        ctx.disable(ctx.CULL_FACE)
        for i, (x, y, z, re) in enumerate(self.nozzles):
            m = M.translate(self.origin[0] + x, self.origin[1] + y, self.origin[2] + z) @ M.scale(re * Wd, L, re * Wd)
            p.set("u_model", m)
            p.set("u_seed", float(i) * 3.7)
            self.mesh.draw(p)
        ctx.enable(ctx.CULL_FACE)
        ctx.depth_mask = True
        ctx.disable(ctx.BLEND)
