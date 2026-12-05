# -*- coding: utf-8 -*-
"""
ZAMANSAL KENAR YUMUŞATMA (TAA)
Yöntem (Karis 2014 "High Quality Temporal Supersampling", Unreal Engine 4; Pedersen 2016 INSIDE sunumu):
  1) Her karede izdüşüm matrisi piksel altı miktarda kaydırılır (Halton 2,3 dizisi, 8 örnek) — böylece ardışık
     kareler pikselin farklı noktalarını örnekler.
  2) Geçmiş (önceki çıktı) yeniden izdüşümle okunur: derinlikten dünya konumu → önceki karenin (kaydırmasız) VP'si.
  3) Hayalet (ghosting) önleme: geçmiş renk, şimdiki karenin 3×3 komşuluğunun YCoCg uzayındaki min/max kutusuna
     kırpılır (neighbourhood clipping); ekran dışına düşen geçmiş atılır.
  4) Karışım: çıktı = mix(şimdiki, geçmiş, 0,9); parlak piksellerin titremesini azaltmak için ağırlıklar ton eşlenmiş
     parlaklıkla (1/(1+L)) dengelenir.
Sınırlar (dürüstçe): nesne başına hız tamponu yoktur → hareketli nesneler (rover, NPC, bayrak) yalnız komşuluk
kırpmasıyla korunur; hızlı hareketlerinde hafif iz kalabilir. Bu yüzden varsayılan KAPALIDIR (ayarlardan açılır);
açıkken FXAA kapatılır (ikisi birlikte gereksiz bulanıklık yapar).
"""
import numpy as np

from . import glmath as M

F32 = np.float32

TAA_FS = r"""
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_cur;
uniform sampler2D u_hist;
uniform sampler2D u_depth;
uniform mat4 u_inv_vp;       // bu karenin KAYDIRMASIZ ters VP'si
uniform mat4 u_prev_vp;      // önceki karenin kaydırmasız VP'si
uniform vec2 u_texel;
uniform vec2 u_jitter_uv;    // bu karenin kaydırması (uv) — şimdiki örneği piksel merkezine geri çekmek için
uniform float u_feedback;
uniform float u_reset;

vec3 rgb2ycocg(vec3 c) {
    return vec3(0.25 * c.r + 0.5 * c.g + 0.25 * c.b, 0.5 * c.r - 0.5 * c.b, -0.25 * c.r + 0.5 * c.g - 0.25 * c.b);
}
vec3 ycocg2rgb(vec3 c) {
    return vec3(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z);
}
// kutu kırpma: geçmişi komşuluk AABB merkezine doğru çekerek içine sok (min/max kıskacından daha az titrer)
vec3 clip_aabb(vec3 mn, vec3 mx, vec3 q) {
    vec3 c = 0.5 * (mx + mn);
    vec3 e = 0.5 * (mx - mn) + 1e-4;
    vec3 v = q - c;
    vec3 a = abs(v / e);
    float m = max(a.x, max(a.y, a.z));
    return m > 1.0 ? c + v / m : q;
}
void main() {
    vec2 uv = v_uv - u_jitter_uv;
    vec3 cur = texture(u_cur, uv).rgb;
    if (u_reset > 0.5) { f_color = vec4(cur, 1.0); return; }
    // komşuluk (YCoCg) ve en yakın derinlik (kenarlarda ön plan nesnesinin hızını kullan)
    vec3 mn = vec3(1e9), mx = vec3(-1e9), m1 = vec3(0.0), m2 = vec3(0.0);
    float dmin = 1.0;
    vec2 duv = v_uv;
    for (int y = -1; y <= 1; y++)
        for (int x = -1; x <= 1; x++) {
            vec2 o = vec2(float(x), float(y)) * u_texel;
            vec3 s = rgb2ycocg(texture(u_cur, uv + o).rgb);
            mn = min(mn, s); mx = max(mx, s);
            m1 += s; m2 += s * s;
            float d = texture(u_depth, v_uv + o).r;
            if (d < dmin) { dmin = d; duv = v_uv + o; }
        }
    // varyans kırpma kutusu (Salvi 2016): ortalama ± 1,25σ, min/max ile kesiştir
    vec3 mu = m1 / 9.0;
    vec3 sig = sqrt(max(m2 / 9.0 - mu * mu, 0.0));
    mn = max(mn, mu - 1.25 * sig);
    mx = min(mx, mu + 1.25 * sig);
    vec4 ndc = vec4(duv * 2.0 - 1.0, dmin * 2.0 - 1.0, 1.0);
    vec4 wp = u_inv_vp * ndc;
    wp /= wp.w;
    vec4 pp = u_prev_vp * wp;
    vec2 puv = pp.xy / max(pp.w, 1e-4) * 0.5 + 0.5;
    vec2 vel = duv - puv;
    vec2 huv = v_uv - vel;
    if (pp.w <= 0.0 || huv.x < 0.0 || huv.y < 0.0 || huv.x > 1.0 || huv.y > 1.0) {
        f_color = vec4(cur, 1.0);
        return;
    }
    vec3 hist = texture(u_hist, huv).rgb;
    hist = ycocg2rgb(clip_aabb(mn, mx, rgb2ycocg(hist)));
    // hızlı harekette geçmişe daha az güven (bulanıklığı sınırla)
    float speed = length(vel / u_texel);
    float fb = mix(u_feedback, 0.75, saturate(speed / 24.0));
    float wc = (1.0 - fb) / (1.0 + luma(cur));
    float wh = fb / (1.0 + luma(hist));
    f_color = vec4((cur * wc + hist * wh) / (wc + wh), 1.0);
}
"""


def halton(i, b):
    f, r = 1.0, 0.0
    while i > 0:
        f /= b
        r += f * (i % b)
        i //= b
    return r


class TemporalAA:
    N = 8

    def __init__(self, ctx, res):
        from .shaders.post import QUAD_VS
        self.ctx = ctx
        self.prog = res.program("taa", QUAD_VS, TAA_FS)
        self.enabled = False
        self.feedback = 0.9
        self.index = 0
        self.jitter = (0.0, 0.0)            # piksel cinsinden (−0,5..0,5)
        self.prev_vp = None
        self.hist = []                      # [(tex, fb), (tex, fb)]
        self.size = None
        self.cur = 0
        self.reset = True
        self.last_active = False

    def next_jitter(self):
        self.index = (self.index + 1) % self.N
        self.jitter = (halton(self.index + 1, 2) - 0.5, halton(self.index + 1, 3) - 0.5)
        return self.jitter

    def jitter_proj(self, proj, size):
        """İzdüşüm matrisine piksel altı kaydırma ekler (glmath sütun vektörü düzeni: clip = P·v)."""
        if not self.enabled:
            return proj
        jx, jy = self.next_jitter()
        P = np.array(proj, F32, copy=True)
        P[0, 2] += 2.0 * jx / size[0]
        P[1, 2] += 2.0 * jy / size[1]
        return P

    def _ensure(self, post, size):
        if self.size == size and self.hist and all(t in [x for x, _ in post.targets] for t, _ in self.hist):
            return
        self.hist = [post._tex(size, 4) for _ in range(2)]
        self.size = size
        self.reset = True

    def run(self, post, hdr, depth, vp_unjittered):
        vp = np.asarray(vp_unjittered, F32)
        prev, self.prev_vp = self.prev_vp, vp.copy()
        self.last_active = False
        if not self.enabled:
            self.reset = True
            return hdr
        size = hdr.size
        self._ensure(post, size)
        src = self.hist[self.cur][0]
        self.cur ^= 1
        dst, dfb = self.hist[self.cur]
        reset = self.reset or prev is None
        # Şimdiki örnek kaydırılmış konumda bırakılır: geçmişte biriken farklı kaydırmalı örneklerin ortalaması piksel
        # alanı üzerinde süper örnekleme verir (geri kaydırıp çift doğrusal okumak bunu bulanıklaştırırdı).
        ju = (0.0, 0.0)
        post._pass(self.prog, dfb, size, u_cur=hdr, u_hist=src, u_depth=depth, u_inv_vp=M.inverse(vp),
                   u_prev_vp=prev if prev is not None else vp, u_texel=(1.0 / size[0], 1.0 / size[1]),
                   u_jitter_uv=ju, u_feedback=float(self.feedback), u_reset=1.0 if reset else 0.0)
        self.reset = False
        self.last_active = True
        return dst
