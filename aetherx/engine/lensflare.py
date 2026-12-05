# -*- coding: utf-8 -*-
"""
MERCEK PARLAMASI (lens flare) — kamera merceğinin iç yansımaları
Fiziksel dayanak: çok elemanlı objektiflerde parlak bir kaynak, cam yüzeyler arasında yansıyarak görüntü merkezine göre
ayna konumlarda "hayalet" (ghost) lekeler, ışık kaynağının çevresinde halka (halo) ve yıldız biçimli kırınım
(diyafram kanatlarından) üretir. Mars gezginlerinin (ör. Curiosity Mastcam) güneşe yakın karelerinde de görülür.
Bu nedenle etki yalnız "kamera" görünümüne aittir; oyuncu isterse AYARLAR > 3B MOTOR'dan kapatır.

İki bileşen:
  1) Görüntü-uzayı hayaletleri (John Chapman, "Pseudo Lens Flare", 2013 yöntemi): bloom zincirinin parlak (eşiklenmiş)
     dokusu ekran merkezine göre ters çevrilir, merkez doğrultusunda N kez örneklenir; her hayalet kaynağına göre
     merkezden uzaklaştıkça söner. Renk sapması (kromatik aberasyon) her kanalı biraz farklı ölçekle örnekler.
     Yarım/çeyrek çözünürlükte çalışır, ardından bloom gibi birleştirmede eklenir.
  2) Güneş yıldızı: güneş ekrandaysa ve görünürse 6 kollu kırınım yıldızı + hafif halka. Görünürlük, güneşin çevresindeki
     derinlik dokusunun gökyüzü oranı ile ölçülür (araziye/binaya gizlenen güneş parlamaz).
"""
FLARE_FS = r"""
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_bright;       // bloom eşik dokusu (yalnız parlak kaynaklar)
uniform sampler2D u_depth;
uniform vec2 u_sun_uv;
uniform float u_sun_vis_on;       // güneş ekranda mı (CPU'dan)
uniform float u_aspect;
uniform int u_ghosts;
uniform float u_dispersal;
uniform float u_halo;
uniform float u_ca;               // renk sapması miktarı
uniform float u_star;             // güneş yıldızı şiddeti
uniform float u_time;

uniform float u_thr;              // yalnız gerçekten parlak kaynaklar (güneş, alev, lamba) hayalet üretir
vec3 sample_ca(vec2 uv, vec2 dir) {
    vec3 c = vec3(texture(u_bright, uv + dir * u_ca).r,
                  texture(u_bright, uv).g,
                  texture(u_bright, uv - dir * u_ca).b);
    return max(c - vec3(u_thr), vec3(0.0));
}

float sun_visibility() {
    // güneşin çevresinde 5×5 derinlik örneği: gökyüzü (derinlik 1) oranı
    float v = 0.0;
    for (int y = -2; y <= 2; y++)
        for (int x = -2; x <= 2; x++) {
            vec2 uv = u_sun_uv + vec2(float(x), float(y)) * vec2(0.006 / u_aspect, 0.006);
            if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) continue;
            v += step(0.99999, texture(u_depth, uv).r);
        }
    return v / 25.0;
}

void main() {
    vec2 uv = vec2(1.0) - v_uv;                         // görüntü merkezine göre ayna
    vec2 gv = (vec2(0.5) - uv) * u_dispersal;
    vec2 dir = normalize(gv + 1e-6);
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 8; i++) {
        if (i >= u_ghosts) break;
        vec2 o = fract(uv + gv * float(i));
        float w = pow(1.0 - saturate(length(vec2(0.5) - o) / 0.7071), 10.0);
        // her hayalet kendi tonunda (kaplama katmanlarının dalga boyu seçiciliği)
        vec3 tint = mix(vec3(1.0, 0.75, 0.55), vec3(0.55, 0.75, 1.0), float(i) / 7.0);
        acc += sample_ca(o, dir) * w * tint;
    }
    // halo: merkezden sabit uzaklıkta halka
    vec2 hv = normalize(gv + 1e-6) * u_halo;
    vec2 hp = fract(uv + hv);
    float hw = pow(1.0 - saturate(length(vec2(0.5) - hp) / 0.7071), 5.0);
    acc += sample_ca(hp, dir) * hw * vec3(1.0, 0.85, 0.7) * 0.4;
    // güneş yıldızı (kırınım): 6 kol, güneşe uzaklıkla sönümlenir
    if (u_sun_vis_on > 0.5 && u_star > 0.0) {
        float vis = sun_visibility();
        vec2 d = (v_uv - u_sun_uv) * vec2(u_aspect, 1.0);
        float r = length(d);
        float a = atan(d.y, d.x);
        float arms = pow(abs(cos(a * 3.0)), 60.0) + 0.6 * pow(abs(cos(a * 3.0 + 1.5708)), 120.0);
        float star = arms * exp(-r * 9.0) * 1.6 + exp(-r * 40.0) * 2.0;
        float ring = exp(-pow((r - 0.11) * 60.0, 2.0)) * 0.12;
        acc += vec3(1.0, 0.86, 0.68) * (star + ring) * u_star * vis;
    }
    f_color = vec4(acc, 1.0);
}
"""


class LensFlare:
    def __init__(self, ctx, res):
        from .shaders.post import QUAD_VS
        self.ctx = ctx
        self.prog = res.program("lensflare", QUAD_VS, FLARE_FS)
        self.enabled = True
        self.ghosts = 6
        self.dispersal = 0.32
        self.halo = 0.55
        self.ca = 0.006
        self.strength = 0.12               # birleştirmede eklenme çarpanı
        self.threshold = 2.5               # parlak doku üstünde ek eşik (tozlu gökyüzü hayalet üretmesin)
        self.star = 0.6
        self.tex = self.fb = None

    def ensure(self, post, size):
        """Sonuç dokusu PostFX'in hedef listesinde tutulur (yeniden boyutlandırmada birlikte silinir)."""
        if self.tex is None or self.tex.size != size or self.tex not in [t for t, _ in post.targets]:
            self.tex, self.fb = post._tex(size, 4)
        return self.tex

    def run(self, post, bright, depth, sun_uv, aspect, time):
        size = bright.size
        self.ensure(post, size)
        on_screen = sun_uv is not None and 0.0 <= sun_uv[0] <= 1.0 and 0.0 <= sun_uv[1] <= 1.0
        post._pass(self.prog, self.fb, size, u_bright=bright, u_depth=depth,
                   u_sun_uv=tuple(sun_uv) if sun_uv is not None else (-9.0, -9.0),
                   u_sun_vis_on=1.0 if on_screen else 0.0, u_aspect=float(aspect), u_ghosts=int(self.ghosts),
                   u_dispersal=self.dispersal, u_halo=self.halo, u_ca=self.ca, u_star=self.star, u_thr=self.threshold, u_time=float(time))
        return self.tex
