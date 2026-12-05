# -*- coding: utf-8 -*-
"""
GPU GEZEGEN ÇİZİCİSİ
space3d.render_body'nin (işlemcide numpy ile piksel piksel küre çizen işlev) ekran kartı karşılığı. Aynı girdileri
alır, aynı biçimde çıktı verir — RGBA uint8 (2R, 2R, 4) — böylece Güneş Sistemi, ajans, giriş, koloni, uçuş ve
yaşam ekranlarının hepsi değişiklik yapmadan GPU'dan yararlanır. Görüntü ekran dışı bir çerçeve tamponuna çizilir
ve geri okunur (glReadPixels).

İşlemci sürümüyle aynı ışık modeli (görsel tutarlılık), ama:
  * her piksel için çift doğrusal + mip örnekleme (küçük çizimde titreşme ve kumlanma yok, büyükte keskin)
  * bulut gölgeleri, halka gölgesi, okyanus parıltısı, gece şehir ışıkları ve atmosfer kenar ışığı her boyutta
    (işlemci sürümünde bazıları küçük yarıçapta kapatılıyordu)
  * ton eşleme (ACES yaklaşımı) ve doygunluk gölgelendiricide
Işık modeli: atmosferli gezegenlerde yumuşak alacakaranlık + Lambert; havasız gövdelerde Ay-Lambert
(Lommel-Seeliger + Lambert karışımı, McEwen 1991) — keskin terminatör, dolunayda kenar kararması yok.
"""
import math

import numpy as np

F32 = np.float32

VS = r"""
in vec2 in_pos;
void main() { gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

FS = r"""
#define TAU 6.28318530718
#define PI 3.14159265359
uniform sampler2D u_rgb;
uniform sampler2D u_spec;
uniform sampler2D u_lights;
uniform sampler2D u_cloud;
uniform sampler2D u_ring;       // halka opaklık profili (N×1)
uniform float u_R;
uniform float u_obl;
uniform mat3 u_M;               // gezegen -> görüş
uniform vec3 u_L;               // Güneş yönü (görüş uzayı)
uniform float u_spin;
uniform float u_t;
uniform int u_emissive;
uniform int u_has_cloud;
uniform int u_has_spec;
uniform int u_has_lights;
uniform int u_atmo;             // atmosferli mi
uniform vec3 u_atmo_col;
uniform float u_atmo_k;
uniform vec3 u_cloud_rgb;
uniform float u_cloud_speed;
uniform float u_cloud_op;
uniform float u_limb;
uniform int u_ring_on;
uniform vec2 u_ring_r;          // iç, dış yarıçap (gezegen yarıçapı birimi)
uniform float u_ring_n;
uniform int u_cine;
uniform int u_earth;
out vec4 f_color;

float smooth_(float a, float b, float x) { float t = clamp((x - a) / (b - a), 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }

vec2 equirect(vec3 p) {
    return vec2(atan(p.x, p.z) / TAU + 0.5, 0.5 - asin(clamp(p.y, -1.0, 1.0)) / PI);
}

vec3 grade(vec3 x) {
    vec3 lin = pow(max(x, 0.0), vec3(2.2)) * 1.18;
    vec3 tm = clamp((lin * (2.51 * lin + 0.03)) / (lin * (2.43 * lin + 0.59) + 0.14), 0.0, 1.0);
    vec3 g = pow(tm, vec3(1.0 / 2.2));
    float l = dot(g, vec3(0.2126, 0.7152, 0.0722));
    return clamp(l + (g - l) * 1.08, 0.0, 1.0);
}

void main() {
    float n = 2.0 * u_R;
    float cx = (floor(gl_FragCoord.x) + 0.5 - u_R) / u_R;
    float row = n - 1.0 - floor(gl_FragCoord.y);             // üstten satır (işlemci düzeni)
    float cy = (row + 0.5 - u_R) / u_R;
    float vx = cx, vy = -cy / u_obl;
    float rr = vx * vx + vy * vy;
    if (rr > 1.0) { f_color = vec4(0.0); return; }
    float vz = sqrt(max(0.0, 1.0 - rr));
    vec3 v = vec3(vx, vy, vz);
    float aa = clamp((1.0 - sqrt(rr)) * u_R * u_obl, 0.0, 1.0);
    vec3 nb = transpose(u_M) * v;                            // gezegen uzayında yüzey normali
    vec2 uv = equirect(nb);
    float uu = fract(uv.x - u_spin / TAU);
    vec2 tuv = vec2(uu, uv.y);
    // dikiş (u = 0/1) çevresinde mip seçimi sıçramasın: türevleri sarılmış koordinattan al
    vec2 dx = dFdx(vec2(fract(uu + 0.5), uv.y)), dy = dFdy(vec2(fract(uu + 0.5), uv.y));
    vec3 rgb = textureGrad(u_rgb, tuv, dx, dy).rgb;
    vec3 outc;
    if (u_emissive == 1) {
        outc = rgb * (0.5 + 0.5 * pow(vz, 0.55));
        f_color = vec4(outc, aa);
        return;
    }
    float ndl = dot(v, u_L);
    float day = smooth_(-0.06, 0.28, ndl);
    float ca = 0.0;
    float cs_u = 0.0;
    if (u_has_cloud == 1 && u_cloud_op > 0.01) {
        float cc = fract(uu + u_t * 0.004 * u_cloud_speed);
        ca = textureGrad(u_cloud, vec2(cc, uv.y), dx, dy).r * u_cloud_op;
        rgb = rgb + (u_cloud_rgb - rgb) * ca;
    }
    float lam = clamp(ndl, 0.0, 1.0);
    float lit;
    if (u_atmo == 1) {
        lit = 0.05 + day * (0.22 + 0.78 * pow(lam, 0.85));
    } else {
        float mu = clamp(vz, 0.02, 1.0);
        float ls = 2.0 * lam / (lam + mu + 1e-6);
        lit = 0.03 + smooth_(-0.015, 0.05, ndl) * (0.6 * min(ls, 1.3) + 0.4 * lam);
    }
    if (u_has_cloud == 1 && u_earth == 1 && ca >= 0.0) {
        // bulut gölgesi: yüzeyden Güneş'e doğru kaydırılmış noktadaki bulut yeri gölgeler
        vec3 Lb = transpose(u_M) * u_L;
        vec3 tl = Lb - dot(Lb, nb) * nb;
        vec3 pb = normalize(nb + tl * 0.018);
        vec2 us = equirect(pb);
        float su = fract(us.x - u_spin / TAU + u_t * 0.004 * u_cloud_speed);
        float cs = textureGrad(u_cloud, vec2(su, us.y), dx, dy).r;
        lit *= 1.0 - 0.42 * cs * (1.0 - ca);
    }
    if (u_limb > 0.0) lit *= 1.0 - u_limb + u_limb * sqrt(vz);
    if (u_ring_on == 1) {
        vec3 N = u_M[1];                                     // halka düzleminin normali (görüş uzayı)
        float ln = dot(u_L, N);
        if (abs(ln) >= 0.02) {
            float t = -dot(v, N) / ln;
            vec3 h = v + t * u_L;
            float r = length(h);
            if (t > 0.0 && r > u_ring_r.x && r < u_ring_r.y) {
                float k = (r - u_ring_r.x) / (u_ring_r.y - u_ring_r.x);
                float o = texture(u_ring, vec2((floor(k * (u_ring_n - 1.0)) + 0.5) / u_ring_n, 0.5)).r;
                lit *= 1.0 - 0.78 * o;
            }
        }
    }
    outc = rgb * lit;
    if (u_has_spec == 1) {
        vec3 hv = normalize(u_L + vec3(0.0, 0.0, 1.0));
        float sp = pow(clamp(dot(v, hv), 0.0, 1.0), 70.0) * textureGrad(u_spec, tuv, dx, dy).r * day * (1.0 - ca);
        outc += sp * (210.0 / 255.0);
    }
    if (u_has_lights == 1) {
        float night = 1.0 - smooth_(-0.22, 0.02, ndl);
        float lg = textureGrad(u_lights, tuv, dx, dy).r * night * (1.0 - ca * 0.7);
        outc += lg * vec3(1.0, 196.0 / 255.0, 116.0 / 255.0);
    }
    if (u_atmo == 1) {
        float fres = pow(1.0 - vz, 2.6) * smooth_(-0.25, 0.4, ndl) * u_atmo_k;
        outc += fres * u_atmo_col;
    }
    if (u_cine == 1) {
        float rimk = pow(1.0 - vz, 3.5);
        outc += rimk * (1.0 - day) * (34.0 / 255.0) * vec3(0.45, 0.65, 1.0);
        outc += rimk * day * (22.0 / 255.0) * vec3(1.0, 0.8, 0.6);
    }
    f_color = vec4(grade(outc), aa);
}
"""


class PlanetRenderer:
    """Bir GL bağlamında gezegen diski çizer. Dokular (anahtar, çözünürlük) başına bir kez yüklenir."""

    MAX_TEX = 24

    def __init__(self, ctx):
        import moderngl
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader="#version 330\n" + VS, fragment_shader="#version 330\n" + FS)
        quad = np.array((-1, -1, 1, -1, -1, 1, 1, 1), F32)
        self.vbo = ctx.buffer(quad.tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f", "in_pos")])
        self.tex = {}
        self.rings = {}
        self.fbos = {}
        self.white = ctx.texture((1, 1), 1, b"\x00")
        self.calls = 0
        self.ms = 0.0
        self._lin = moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR

    # ------------------------------------------------------------ kaynaklar
    def _upload(self, arr, comps):
        a = np.ascontiguousarray(arr)
        if a.dtype != np.uint8:
            a = (np.clip(a, 0, 1) * 255).astype(np.uint8)
        h, w = a.shape[:2]
        t = self.ctx.texture((w, h), comps, a.tobytes())
        t.build_mipmaps()
        t.filter = self._lin
        t.repeat_x = True
        t.repeat_y = False
        t.anisotropy = 8.0
        return t

    def textures(self, key, th, tex):
        k = (key, th)
        e = self.tex.get(k)
        if e is None:
            if len(self.tex) >= self.MAX_TEX:                       # en eskiyi bırak
                old = next(iter(self.tex))
                for t in self.tex.pop(old).values():
                    if t is not None:
                        t.release()
            e = {"rgb": self._upload(tex["rgb"], 3)}
            for q in ("spec", "lights", "cloud"):
                e[q] = self._upload(tex[q], 1) if q in tex else None
            self.tex[k] = e
        return e

    def ring_tex(self, kind, op):
        t = self.rings.get(kind)
        if t is None:
            a = np.asarray(op, F32).reshape(1, -1)
            t = self.rings[kind] = self.ctx.texture((a.shape[1], 1), 1, a.tobytes(), dtype="f4")
            import moderngl
            t.filter = moderngl.NEAREST, moderngl.NEAREST
        return t

    def _fbo(self, n):
        f = self.fbos.get(n)
        if f is None:
            if len(self.fbos) > 12:
                for t, fb in self.fbos.values():
                    fb.release()
                    t.release()
                self.fbos.clear()
            t = self.ctx.texture((n, n), 4)
            f = self.fbos[n] = (t, self.ctx.framebuffer(color_attachments=[t]))
        return f

    # ------------------------------------------------------------ çizim
    def render(self, key, R, M, L, spin, t, tex, ring=None, obl=1.0, emissive=False, atmo=None, ring_profile=None,
               cinematic=False):
        import time
        t0 = time.perf_counter()
        R = max(2, int(R))
        n = R * 2
        T = self.textures(key, tex["th"], tex)
        p = self.prog
        for unit, name in enumerate(("rgb", "spec", "lights", "cloud")):
            (T[name] or self.white).use(unit)
            p["u_" + name].value = unit
        op_ = 0.0
        if "cloud" in tex:
            op_ = 1.0
            if tex.get("storm"):
                op_ = min(1.0, max(0.0, math.sin(t * 0.11) * 1.5 - 0.35) ** 0.8)
        self._set("u_R", float(R))
        self._set("u_obl", float(obl))
        self._set("u_M", tuple(np.asarray(M, F32).T.reshape(-1)))       # GLSL sütun düzeni
        self._set("u_L", tuple(float(x) for x in L))
        self._set("u_spin", float(spin))
        self._set("u_t", float(t))
        self._set("u_emissive", 1 if emissive else 0)
        self._set("u_has_cloud", 1 if T["cloud"] is not None else 0)
        self._set("u_has_spec", 1 if T["spec"] is not None else 0)
        self._set("u_has_lights", 1 if T["lights"] is not None else 0)
        self._set("u_atmo", 1 if atmo else 0)
        if atmo:
            self._set("u_atmo_col", tuple(c / 255.0 for c in atmo[0]))
            self._set("u_atmo_k", float(atmo[1]))
        self._set("u_cloud_rgb", tuple(c / 255.0 for c in tex.get("cloud_rgb", (255, 255, 255))))
        self._set("u_cloud_speed", float(tex.get("cloud_speed", 0.0)))
        self._set("u_cloud_op", float(op_))
        self._set("u_limb", float(tex.get("limb", 0.0)))
        self._set("u_earth", 1 if key == "earth" else 0)
        self._set("u_cine", 1 if cinematic else 0)
        if ring is not None and ring_profile is not None:
            inner, outer, op, _col = ring_profile
            rt = self.ring_tex(ring, op)
            rt.use(4)
            self._set("u_ring", 4)
            self._set("u_ring_on", 1)
            self._set("u_ring_r", (float(inner), float(outer)))
            self._set("u_ring_n", float(len(op)))
        else:
            self._set("u_ring_on", 0)
        tx, fb = self._fbo(n)
        fb.use()
        self.ctx.viewport = (0, 0, n, n)
        self.ctx.disable(self.ctx.BLEND)
        self.ctx.disable(self.ctx.DEPTH_TEST)
        fb.clear(0.0, 0.0, 0.0, 0.0)
        self.vao.render(mode=self.ctx.TRIANGLE_STRIP)
        img = np.frombuffer(fb.read(components=4, alignment=1), np.uint8).reshape(n, n, 4)[::-1]
        self.calls += 1
        self.ms = (time.perf_counter() - t0) * 1000.0
        return np.ascontiguousarray(img)

    def _set(self, name, v):
        try:
            self.prog[name].value = v
        except KeyError:
            pass                                                    # derleyicinin attığı kullanılmayan uniform

    def release(self):
        for e in self.tex.values():
            for t in e.values():
                if t is not None:
                    t.release()
        for t in self.rings.values():
            t.release()
        for t, fb in self.fbos.values():
            fb.release()
            t.release()
        self.vao.release()
        self.vbo.release()
        self.prog.release()
        self.white.release()
