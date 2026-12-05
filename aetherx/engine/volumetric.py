# -*- coding: utf-8 -*-
"""
HACİMSEL IŞIK (tozlu havada 3B ışık hüzmeleri ve gölge perdeleri)
Neden: ekran-uzayı ışık hüzmesi (post GODRAY) yalnız güneş ekrandayken ve gökyüzü maskesinden çalışır. Gerçek
hacimsel ışıkta havadaki toz, güneşi gören her noktada ışığı saçar; bir yapının gölgesi havada karanlık bir "perde"
olarak görünür — Mars'ta toz yükü yüksekken (τ > 1) belirgindir.
Yöntem (ışın yürüyüşü, yarım çözünürlük):
  * Her piksel için kameradan yüzeye (en çok `max_dist` m) N adım; adım başlangıcı piksel karmasıyla titretilir
    (bantlanma yerine gürültü; TAA/bulanıklık onu yumuşatır).
  * Her adımda: toz yoğunluğu ρ(y) = ρ₀·(taban + toz)·e^(−y/H) × hafif 3B gürültü (rüzgârla akan),
    gölge = kademeli gölge atlasından TEK örnek (hangi kademe: bakış derinliği), saçılma = Henyey-Greenstein g≈0,55
    (toz ileri saçar), geçirgenlik T ← T·e^(−σ_t·ρ·Δs).
  * Çıktı: rgb = toplam içe saçılma, a = geçirgenlik → birleştirmede c·T + saçılma.
  * Yüzey gölgelendiricilerindeki hava perspektifi (aerial) zaten uzak sisi verir; bu geçiş onu ikilememek için
    yakın mesafede (varsayılan 140 m) ve düşük sönümle çalışır, asıl katkısı GÖLGELİ/AYDINLIK ayrımıdır.
Sınır: ışık yalnız güneştendir (nokta ışık/fener hüzmeleri hacimsel değildir); gölge örneği tek dokunuştur (PCF yok).
"""
import numpy as np

F32 = np.float32

VS = r"""
in vec2 in_pos;
out vec2 v_uv;
out vec2 v_ndc;
void main() { v_uv = in_pos * 0.5 + 0.5; v_ndc = in_pos; gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
#include "shadows"
in vec2 v_uv;
in vec2 v_ndc;
out vec4 f_color;
uniform sampler2D u_depth;
uniform float u_max_dist;
uniform float u_density;       // ρ₀ (1/m)
uniform float u_height;        // ölçek yüksekliği (m)
uniform float u_ground;        // zemin yüksekliği (koloni ortalaması)
uniform float u_g;             // HG asimetri
uniform vec3 u_wind;
uniform int u_steps;
uniform float u_ext;           // sönüm/saçılma oranı (albedo tersi)

float hg(float mu, float g) {
    float g2 = g * g;
    return (1.0 - g2) / (4.0 * PI * pow(max(1.0 + g2 - 2.0 * g * mu, 1e-4), 1.5));
}

float vol_shadow(vec3 wp, float vd) {
    if (u_shadow_on < 0.5) return 1.0;
    for (int c = 0; c < CASCADES; c++) {
        if (vd < u_cascade_splits[c]) {
            vec4 p = u_shadow_mats[c] * vec4(wp, 1.0);
            vec3 s = p.xyz / p.w * 0.5 + 0.5;
            if (s.x < 0.0 || s.x > 1.0 || s.y < 0.0 || s.y > 1.0 || s.z > 1.0) return 1.0;
            return texture(u_shadow, vec3((s.x + float(c)) / float(CASCADES), s.y, s.z - 0.002));
        }
    }
    return 1.0;
}

void main() {
    float d = texture(u_depth, v_uv).r;
    vec4 w = u_inv_view_proj * vec4(v_ndc, d * 2.0 - 1.0, 1.0);
    vec3 P = w.xyz / w.w;
    vec3 ro = u_cam_pos;
    vec3 rd = P - ro;
    float len = length(rd);
    rd /= max(len, 1e-4);
    float dist = min(len, u_max_dist);
    vec3 fwd = normalize(vec3(u_view[0][2], u_view[1][2], u_view[2][2])) * -1.0;   // kamera ileri (bakış derinliği için)
    vec3 L = normalize(u_sun_dir);
    float phase = hg(dot(rd, L), u_g);
    float ds = dist / float(u_steps);
    float jit = hash12(gl_FragCoord.xy + fract(u_time * 7.31) * 113.0);
    vec3 scat = vec3(0.0);
    float T = 1.0;
    for (int i = 0; i < 48; i++) {
        if (i >= u_steps) break;
        float t = (float(i) + jit) * ds;
        vec3 p = ro + rd * t;
        float h = max(p.y - u_ground, 0.0);
        float n = 0.65 + 0.35 * fbm3(p * 0.035 + u_wind * u_time * 0.035, 2);
        float rho = u_density * exp(-h / u_height) * n;
        float sh = vol_shadow(p, dot(p - ro, fwd));
        vec3 Ls = u_sun_color * sh * phase + u_sky_up * 0.08;        // güneş + az gökyüzü ışığı
        float sig = rho * u_ext;
        float a = exp(-sig * ds);
        // enerji korunumlu adım integrali (Hillaire 2015): ∫ T·σs·L ds
        scat += T * Ls * rho * (1.0 - a) / max(sig, 1e-6);
        T *= a;
        if (T < 0.02) break;
    }
    f_color = vec4(scat, T);
}
"""


class VolumetricLight:
    def __init__(self, ctx, res, quad):
        import moderngl
        self.ctx, self.quad = ctx, quad
        self.prog = res.program("volumetric", VS, FS)
        self.enabled = True
        self.max_dist = 140.0
        self.steps = 24
        self.base = 0.0016              # açık havada bile ince toz (Mars τ ≈ 0,3–0,6)
        self.dust_k = 0.018
        self.height = 300.0
        self.g = 0.55
        self.ext = 0.8                  # toz tek saçılma albedosu ~0,9 (MER/MSL): sönüm saçılmaya yakın
        self.tex = self.fb = None
        self.size = None
        self._mgl = moderngl
        self.last_active = False

    def _ensure(self, size):
        if self.size == size and self.tex is not None:
            return
        if self.fb is not None:
            self.fb.release()
            self.tex.release()
        self.tex = self.ctx.texture(size, 4, dtype="f2")
        self.tex.filter = (self._mgl.LINEAR, self._mgl.LINEAR)
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fb = self.ctx.framebuffer(color_attachments=[self.tex])
        self.size = size

    def density(self, dust):
        return self.base + self.dust_k * max(0.0, dust)

    def render(self, r, env, ground_y=0.0):
        """Renderer'dan çağrılır (sahne geçişinden sonra). Döndürür: yarım çözünürlüklü (saçılma, geçirgenlik) dokusu."""
        self.last_active = False
        if not self.enabled or env.day < 0.03:
            return None
        w, h = r.size
        self._ensure((max(1, w // 2), max(1, h // 2)))
        ctx = self.ctx
        p = self.prog
        r.set_frame(p)
        r.shadows.bind(p)
        r.depth.use(0)
        p.set("u_depth", 0)
        p.set("u_max_dist", float(self.max_dist))
        p.set("u_density", float(self.density(env.dust)))
        p.set("u_height", float(self.height))
        p.set("u_ground", float(ground_y))
        p.set("u_g", float(self.g))
        p.set("u_wind", (1.0, 0.0, 0.4))
        p.set("u_steps", int(self.steps))
        p.set("u_ext", float(self.ext))
        ctx.disable(ctx.DEPTH_TEST)
        ctx.disable(ctx.BLEND)
        self.fb.use()
        ctx.viewport = (0, 0, *self.size)
        self.quad.render(p.prog)
        self.last_active = True
        return self.tex

    def release(self):
        if self.fb is not None:
            self.fb.release()
            self.tex.release()
