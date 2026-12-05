# -*- coding: utf-8 -*-
"""
HAREKET BULANIKLIĞI (kamera kaynaklı) — yeniden izdüşüm yöntemi
Gerçek kamerada deklanşör açıkken görüntü hareket eder; film kameralarının 180° deklanşörü (pozlama = kare süresinin
yarısı) insan gözüne doğal gelen bulanıklığı verir. Burada:
  1) Her piksel için derinlikten dünya konumu: P = (VP⁻¹ · NDC) (bu karenin ters görünüm-izdüşümü)
  2) Aynı nokta önceki karenin VP'siyle ekrana izdüşürülür → ekran-uzayı hız vektörü v = uv − uv_önceki
  3) v, deklanşör oranıyla (shutter = açı/360) ölçeklenir, en fazla `max_px` piksele kırpılır, HDR görüntü v boyunca
     N kez örneklenir (titreşimli başlangıçla şeritlenme gizlenir).
Sınırlar (dürüstçe): yalnız KAMERA hareketi bulanıklaşır; hareketli nesnelerin (rover, drone) kendi hız tamponu yoktur —
nesne başına hız için G-tamponuna ek bir hedef gerekir. Kamera ışınlanınca (kesme/sahne değişimi) bulanıklık bir kare
için kapatılır (`reset`).
"""
import numpy as np

from . import glmath as M

F32 = np.float32

MBLUR_FS = r"""
#include "common"
#include "noise"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform sampler2D u_depth;
uniform mat4 u_inv_vp;
uniform mat4 u_prev_vp;
uniform float u_shutter;
uniform float u_max_px;
uniform vec2 u_res;
uniform int u_samples;
void main() {
    float d = texture(u_depth, v_uv).r;
    vec4 ndc = vec4(v_uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0);
    vec4 wp = u_inv_vp * ndc;
    wp /= wp.w;
    vec4 pp = u_prev_vp * wp;
    vec2 puv = pp.xy / max(pp.w, 1e-4) * 0.5 + 0.5;
    vec2 vel = (v_uv - puv) * u_shutter;
    vec2 vpx = vel * u_res;
    float len = length(vpx);
    if (pp.w <= 0.0 || len < 0.5) { f_color = vec4(texture(u_src, v_uv).rgb, 1.0); return; }
    if (len > u_max_px) vel *= u_max_px / len;
    float j = hash12(gl_FragCoord.xy) - 0.5;
    vec3 sum = vec3(0.0);
    float wsum = 0.0;
    for (int i = 0; i < 16; i++) {
        if (i >= u_samples) break;
        float t = (float(i) + j) / float(u_samples) - 0.5;
        vec2 uv = clamp(v_uv + vel * t, vec2(0.001), vec2(0.999));
        // ön plandaki nesne arka planın üstüne taşmasın: çok daha yakın örnekleri azalt
        float ds = texture(u_depth, uv).r;
        float w = ds + 0.002 < d ? 0.35 : 1.0;
        sum += texture(u_src, uv).rgb * w;
        wsum += w;
    }
    f_color = vec4(sum / max(wsum, 1e-4), 1.0);
}
"""


class MotionBlur:
    def __init__(self, ctx, res):
        from .shaders.post import QUAD_VS
        self.ctx = ctx
        self.prog = res.program("motionblur", QUAD_VS, MBLUR_FS)
        self.enabled = False                 # varsayılan kapalı (bazı oyuncularda baş dönmesi yapar); ayarlardan açılır
        self.shutter = 0.5                   # 180° deklanşör
        self.max_px = 24.0
        self.samples = 10
        self.prev_vp = None
        self.reset = True
        self.teleport_m = 6.0                # tek karede bu kadar yer değiştiren kamera "kesme" sayılır
        self._prev_pos = None
        self.tex = self.fb = None
        self.last_active = False

    def note_camera(self, cam_pos):
        p = np.asarray(cam_pos, F32)
        if self._prev_pos is not None and float(np.linalg.norm(p - self._prev_pos)) > self.teleport_m:
            self.reset = True
        self._prev_pos = p.copy()

    def run(self, post, src, depth, vp):
        """src: HDR (ya da alan derinliği çıktısı). Döndürür: bulanık doku ya da (kapalıysa) src."""
        vp = np.asarray(vp, F32)
        prev, self.prev_vp = self.prev_vp, vp.copy()
        self.last_active = False
        if not self.enabled or prev is None or self.reset:
            self.reset = False
            return src
        size = src.size
        if self.tex is None or self.tex.size != size or self.tex not in [t for t, _ in post.targets]:
            self.tex, self.fb = post._tex(size, 4)
        post._pass(self.prog, self.fb, size, u_src=src, u_depth=depth, u_inv_vp=M.inverse(vp), u_prev_vp=prev,
                   u_shutter=float(self.shutter), u_max_px=float(self.max_px), u_res=(float(size[0]), float(size[1])),
                   u_samples=int(self.samples))
        self.last_active = True
        return self.tex
