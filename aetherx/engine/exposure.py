# -*- coding: utf-8 -*-
"""
OTOMATİK POZLAMA (göz uyumu) — tamamen GPU'da, CPU'ya geri okuma yok
Neden: Mars'ta öğle güneşi ile gece/iç mekân arasında parlaklık farkı onlarca kattır. Ortam (sky.Environment) saatle
pozlamayı kabaca ayarlar; ama oyuncu karanlık bir hangar kapısına ya da güneşe baktığında sabit pozlama ya patlatır ya
karartır. Gerçek kameralar ve göz ortalama parlaklığa uyum sağlar.

Yöntem (oyun motorlarında yaygın "log-ortalama parlaklık + üstel uyum"):
  1) LUM geçişi: HDR görüntü 128×64 dokuya küçültülür; her teksel 4 örneğin log(parlaklık) ortalamasını ve merkez
     ağırlığını yazar (r = Σ w·log L, g = Σ w). Ekranın ortası kenarlardan daha önemlidir (kameraların "merkez ağırlıklı"
     ölçümü). Çok parlak güneş diski ve gökyüzü uç değerleri log uzayında kırpılır.
  2) Mip zinciri: sürücü dokuyu 1×1'e kadar ortalar → en küçük düzey = ağırlıklı log-ortalama.
  3) ADAPT geçişi: 1×1 ping-pong dokuda önceki pozlama hedefe üstel yaklaşır. Aydınlığa uyum hızlı (~0,7 sn), karanlığa
     yavaş (~2,5 sn) — insan gözünde de koni/çubuk uyumu bu yönde asimetriktir (karanlığa tam uyum dakikalar sürer;
     oyunda kısaltılmıştır).
  4) Birleştirme gölgelendiricisi 1×1 dokuyu okur: son pozlama = ortam pozlaması × uyum oranı. Oran, ortamın gündüz
     ayarını bozmamak için ±range EV ile sınırlıdır (varsayılan ±1,5 EV).
Hedef oran = (key / (ortalama × ortam pozlaması)) ^ strength. strength = 0,5 "kısmi uyum"dur: sanat yönetiminin
gece/gündüz farkı korunur, yalnız aşırı karanlık/aydınlık sahneler yarı yolda dengelenir. key, öğle sahnesinde oranın
≈ 1 olacağı biçimde ölçülerek seçildi (llvmpipe ölçümü: pozlanmış log-ortalama ≈ 0,115).
"""
import math

import numpy as np

F32 = np.float32

LUM_FS = r"""
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_hdr;
uniform vec2 u_texel;          // kaynak HDR teksel boyutu × (kaynak/hedef oranı / 2)
uniform float u_center;        // merkez ağırlığı şiddeti (0 = düz ortalama)
void main() {
    float s = 0.0;
    for (int i = 0; i < 4; i++) {
        vec2 o = vec2(float(i & 1) - 0.5, float(i >> 1) - 0.5) * u_texel;
        float L = luma(texture(u_hdr, v_uv + o).rgb);
        s += log(clamp(L, 1e-4, 64.0));
    }
    s *= 0.25;
    vec2 q = (v_uv - 0.5) * vec2(1.6, 2.0);
    float w = mix(1.0, exp(-dot(q, q) * 2.2) * 2.0 + 0.15, u_center);
    f_color = vec4(s * w, w, 0.0, 1.0);
}
"""

ADAPT_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_lum;       // mip'li log-parlaklık
uniform sampler2D u_prev;      // önceki 1×1 pozlama (r = uyum oranı, g = ölçülen ortalama, b = hedef)
uniform float u_level;         // en küçük mip düzeyi
uniform float u_dt;
uniform float u_up;            // aydınlanma hızı (1/sn)
uniform float u_down;          // kararma hızı (1/sn)
uniform float u_key;
uniform float u_base;          // ortamın verdiği pozlama
uniform float u_range;         // ±EV sınırı
uniform float u_strength;      // kısmi uyum üssü (1 = tam, 0,5 = yarı yolda)
uniform float u_reset;
void main() {
    vec2 m = textureLod(u_lum, vec2(0.5), u_level).rg;
    float avg = exp(m.x / max(m.y, 1e-4));
    float lo = exp2(-u_range), hi = exp2(u_range);
    float target = clamp(pow(u_key / max(avg * u_base, 1e-4), u_strength), lo, hi);
    float prev = texture(u_prev, vec2(0.5)).r;
    float cur;
    if (u_reset > 0.5 || !(prev > 0.0) || prev > 1e3) {
        cur = target;
    } else {
        // log uzayında yaklaş: algı logaritmiktir; hedef > önceki: sahne karardı, göz açılıyor (yavaş)
        float speed = target > prev ? u_down : u_up;
        float k = 1.0 - exp(-u_dt * speed);
        cur = exp(mix(log(prev), log(target), k));
    }
    f_color = vec4(cur, avg, target, 1.0);
}
"""


class AutoExposure:
    LUM_SIZE = (128, 64)

    def __init__(self, ctx, res, quad):
        import moderngl
        self.ctx, self.quad = ctx, quad
        self.p_lum = res.program("ae_lum", _QUAD_VS(), LUM_FS)
        self.p_adapt = res.program("ae_adapt", _QUAD_VS(), ADAPT_FS)
        self.lum = ctx.texture(self.LUM_SIZE, 2, dtype="f4")
        self.lum.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.lum.repeat_x = self.lum.repeat_y = False
        self.lum_fb = ctx.framebuffer(color_attachments=[self.lum])
        self.levels = int(math.floor(math.log2(max(self.LUM_SIZE)))) # 128 → 7 (1×1)
        self.ping = []
        for _ in range(2):
            t = ctx.texture((1, 1), 4, dtype="f4")
            t.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.ping.append((t, ctx.framebuffer(color_attachments=[t])))
        self.idx = 0
        self.enabled = True
        self.key = 0.12                        # ölçüm: Jezero öğle sahnesinde pozlanmış log-ortalama ≈ 0,115 → oran ≈ 1
        self.range_ev = 1.5
        self.strength = 0.5                    # kısmi uyum: gece yine gece gibi görünsün, yalnız yumuşasın
        self.up = 1.4                          # 1/sn — aydınlığa ~0,7 sn
        self.down = 0.4                        # 1/sn — karanlığa ~2,5 sn
        self.center = 0.6
        self.reset = True
        self._last = None                      # read() önbelleği (yalnız konsol/test için)

    @property
    def tex(self):
        """Birleştirme gölgelendiricisinin okuyacağı güncel 1×1 doku."""
        return self.ping[self.idx][0]

    def _draw(self, prog, fb, size, **uni):
        fb.use()
        self.ctx.viewport = (0, 0, *size)
        unit = 0
        for k, v in uni.items():
            if hasattr(v, "use") and hasattr(v, "size"):
                v.use(unit)
                prog.set(k, unit)
                unit += 1
            else:
                prog.set(k, v)
        self.quad.render(prog.prog)

    def update(self, hdr, base_exposure, dt):
        """HDR'den ölçüp uyumu bir adım ilerletir. Döndürür: birleştirmede okunacak doku."""
        if not self.enabled:
            return None
        w, h = hdr.size
        lw, lh = self.LUM_SIZE
        self._draw(self.p_lum, self.lum_fb, self.LUM_SIZE, u_hdr=hdr,
                   u_texel=(0.5 * w / lw / w, 0.5 * h / lh / h), u_center=self.center)
        self.lum.build_mipmaps()
        src = self.ping[self.idx][0]
        self.idx ^= 1
        dst, dfb = self.ping[self.idx]
        self._draw(self.p_adapt, dfb, (1, 1), u_lum=self.lum, u_prev=src, u_level=float(self.levels),
                   u_dt=float(min(max(dt, 0.0), 0.25)), u_up=self.up, u_down=self.down, u_key=self.key,
                   u_base=float(max(base_exposure, 1e-3)), u_range=self.range_ev, u_strength=self.strength, u_reset=1.0 if self.reset else 0.0)
        self.reset = False
        self._last = None
        return dst

    def read(self):
        """(uyum oranı, ölçülen ortalama parlaklık, hedef oran) — GPU'dan okur; yalnız konsol/test kullanır."""
        if self._last is None:
            b = np.frombuffer(self.tex.read(), F32)
            self._last = (float(b[0]), float(b[1]), float(b[2]))
        return self._last

    def release(self):
        self.lum_fb.release()
        self.lum.release()
        for t, fb in self.ping:
            fb.release()
            t.release()


def _QUAD_VS():
    from .shaders.post import QUAD_VS
    return QUAD_VS
