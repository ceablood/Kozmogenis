# -*- coding: utf-8 -*-
"""
SON İŞLEM ZİNCİRİ
  SSAO      — derinlikten görüntü-uzayı konumu ve normali; 16 örnekli yarıküre çekirdeği; yarım çözünürlük
  AO_BLUR   — derinliğe duyarlı 4×4 bulanıklaştırma (kenarlar taşmaz)
  BRIGHT    — yumuşak eşikli parlaklık çıkarımı (bloom girdisi)
  DOWN/UP   — çift süzgeçli (dual-filter) bulanık zincir: 13 dokunuşlu küçültme, çadır süzgeçli büyütme
  COMPOSITE — AO + bloom + pozlama + ACES + renk derecelendirme (Mars sıcak/gölge soğuk) + vinyet + film greni
  FXAA      — kenar yumuşatma (Lottes 3.11 sadeleştirilmiş)
"""

QUAD_VS = r"""
in vec2 in_pos;
out vec2 v_uv;
void main() { v_uv = in_pos * 0.5 + 0.5; gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

SSAO_FS = r"""
#include "common"
#include "noise"
in vec2 v_uv;
out vec4 f_ao;
uniform sampler2D u_depth;
uniform mat4 u_proj;
uniform mat4 u_inv_proj;
uniform vec3 u_kernel[16];
uniform vec2 u_texel;
uniform float u_radius;
uniform float u_power;
vec3 view_pos(vec2 uv) {
    float d = texture(u_depth, uv).r;
    vec4 p = u_inv_proj * vec4(uv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0);
    return p.xyz / p.w;
}
void main() {
    float d0 = texture(u_depth, v_uv).r;
    if (d0 >= 0.99999) { f_ao = vec4(1.0); return; }
    vec3 P = view_pos(v_uv);
    vec3 px = view_pos(v_uv + vec2(u_texel.x, 0.0)) - P;
    vec3 py = view_pos(v_uv + vec2(0.0, u_texel.y)) - P;
    vec3 N = normalize(cross(px, py));
    float a = hash12(gl_FragCoord.xy) * TAU;
    vec3 rnd = vec3(cos(a), sin(a), 0.0);
    vec3 T = normalize(rnd - N * dot(rnd, N));
    mat3 TBN = mat3(T, cross(N, T), N);
    float occ = 0.0;
    float rad = u_radius * clamp(-P.z * 0.08, 0.4, 3.0);
    for (int i = 0; i < 16; i++) {
        vec3 s = P + TBN * u_kernel[i] * rad;
        vec4 o = u_proj * vec4(s, 1.0);
        vec2 uv = o.xy / o.w * 0.5 + 0.5;
        float sz = view_pos(uv).z;
        float range = smoothstep(0.0, 1.0, rad / abs(P.z - sz));
        occ += (sz >= s.z + 0.03 ? 1.0 : 0.0) * range;
    }
    float ao = pow(1.0 - occ / 16.0, u_power);
    f_ao = vec4(ao, ao, ao, 1.0);
}
"""

AO_BLUR_FS = r"""
in vec2 v_uv;
out vec4 f_ao;
uniform sampler2D u_ao;
uniform sampler2D u_depth;
uniform vec2 u_texel;
void main() {
    float d0 = texture(u_depth, v_uv).r;
    float s = 0.0, w = 0.0;
    for (int y = -2; y < 2; y++)
        for (int x = -2; x < 2; x++) {
            vec2 uv = v_uv + (vec2(x, y) + 0.5) * u_texel;
            float dd = abs(texture(u_depth, uv).r - d0);
            float k = 1.0 / (1e-4 + dd * 4000.0);
            s += texture(u_ao, uv).r * k;
            w += k;
        }
    float ao = s / w;
    f_ao = vec4(ao, ao, ao, 1.0);
}
"""

BRIGHT_FS = r"""
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform float u_threshold;
uniform float u_knee;
void main() {
    vec3 c = texture(u_src, v_uv).rgb;
    float br = max(c.r, max(c.g, c.b));
    float soft = clamp(br - u_threshold + u_knee, 0.0, 2.0 * u_knee);
    soft = soft * soft / (4.0 * u_knee + 1e-5);
    float contrib = max(soft, br - u_threshold) / max(br, 1e-5);
    f_color = vec4(min(c * contrib, vec3(64.0)), 1.0);
}
"""

DOWN_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform vec2 u_texel;
void main() {
    vec2 t = u_texel;
    vec3 a = texture(u_src, v_uv + t * vec2(-2, 2)).rgb, b = texture(u_src, v_uv + t * vec2(0, 2)).rgb;
    vec3 c = texture(u_src, v_uv + t * vec2(2, 2)).rgb, d = texture(u_src, v_uv + t * vec2(-2, 0)).rgb;
    vec3 e = texture(u_src, v_uv).rgb, f = texture(u_src, v_uv + t * vec2(2, 0)).rgb;
    vec3 g = texture(u_src, v_uv + t * vec2(-2, -2)).rgb, h = texture(u_src, v_uv + t * vec2(0, -2)).rgb;
    vec3 i = texture(u_src, v_uv + t * vec2(2, -2)).rgb, j = texture(u_src, v_uv + t * vec2(-1, 1)).rgb;
    vec3 k = texture(u_src, v_uv + t * vec2(1, 1)).rgb, l = texture(u_src, v_uv + t * vec2(-1, -1)).rgb;
    vec3 m = texture(u_src, v_uv + t * vec2(1, -1)).rgb;
    vec3 o = e * 0.125 + (a + c + g + i) * 0.03125 + (b + d + f + h) * 0.0625 + (j + k + l + m) * 0.125;
    f_color = vec4(o, 1.0);
}
"""

UP_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform vec2 u_texel;
uniform float u_radius;
void main() {
    vec2 t = u_texel * u_radius;
    vec3 s = texture(u_src, v_uv).rgb * 4.0;
    s += (texture(u_src, v_uv + vec2(-t.x, 0)).rgb + texture(u_src, v_uv + vec2(t.x, 0)).rgb
        + texture(u_src, v_uv + vec2(0, -t.y)).rgb + texture(u_src, v_uv + vec2(0, t.y)).rgb) * 2.0;
    s += texture(u_src, v_uv + vec2(-t.x, -t.y)).rgb + texture(u_src, v_uv + vec2(t.x, -t.y)).rgb
       + texture(u_src, v_uv + vec2(-t.x, t.y)).rgb + texture(u_src, v_uv + vec2(t.x, t.y)).rgb;
    f_color = vec4(s / 16.0, 1.0);
}
"""

COMPOSITE_FS = r"""
#include "common"
#include "noise"
#include "tonemap"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_hdr;
uniform sampler2D u_ao;
uniform sampler2D u_bloom;
uniform sampler2D u_depth;
uniform float u_exposure;
uniform float u_bloom_k;
uniform float u_ao_k;
uniform float u_vignette;
uniform float u_grain;
uniform float u_saturation;
uniform vec3 u_lift;
uniform vec3 u_gain;
uniform float u_time;
uniform sampler2D u_rays;
uniform float u_rays_on;
uniform sampler2D u_autoexp;     // 1×1 göz uyumu oranı (exposure.py)
uniform float u_auto_on;
uniform sampler2D u_flare;       // mercek parlaması (lensflare.py)
uniform float u_flare_k;
uniform sampler2D u_vol;         // hacimsel ışık (volumetric.py): rgb saçılma, a geçirgenlik (yarım çözünürlük)
uniform float u_vol_on;
uniform float u_vol_ext;         // geçirgenliğin uygulanma payı (yüzeylerdeki hava perspektifiyle ikilenmesin)
uniform mat3 u_wb;               // beyaz dengesi / kromatik uyarlama (colorimetry.py), doğrusal sRGB
uniform float u_raw;             // termal görünüm: ton eşleme/derecelendirme yok, palet renkleri olduğu gibi
void main() {
    vec3 c = texture(u_hdr, v_uv).rgb;
    if (u_raw > 0.5) {
        vec3 r = linear_to_srgb(saturate3(c));
        r += (hash12(gl_FragCoord.xy + fract(u_time) * 731.0) - 0.5) * 0.02;   // algılayıcı gürültüsü
        f_color = vec4(saturate3(r), luma(saturate3(r)));
        return;
    }
    float ao = texture(u_ao, v_uv).r;
    if (u_rays_on > 0.5) c += texture(u_rays, v_uv).rgb;
    c *= mix(1.0, ao, u_ao_k);
    if (u_vol_on > 0.5) {
        vec4 vl = texture(u_vol, v_uv);
        c = c * mix(1.0, vl.a, u_vol_ext) + vl.rgb;
    }
    c += texture(u_bloom, v_uv).rgb * u_bloom_k;
    c += texture(u_flare, v_uv).rgb * u_flare_k;
    c = max(u_wb * c, vec3(0.0));
    float ex = u_exposure * mix(1.0, texture(u_autoexp, vec2(0.5)).r, u_auto_on);
    vec3 m = tonemap(c, ex);
    // renk derecelendirme: gölgelere hafif soğuk kaldırma, ışıklara sıcak kazanç (Mars sinematik görünümü)
    float l = luma(m);
    m = m * mix(u_lift, u_gain, smoothstep(0.0, 1.0, l)) + u_lift * 0.04 * (1.0 - l);
    m = mix(vec3(luma(m)), m, u_saturation);
    vec2 q = v_uv - 0.5;
    m *= 1.0 - u_vignette * smoothstep(0.35, 0.95, length(q * vec2(1.05, 1.0)));
    m += (hash12(gl_FragCoord.xy + fract(u_time) * 731.0) - 0.5) * u_grain;
    f_color = vec4(saturate3(m), luma(saturate3(m)));     // alfa = luma (FXAA girdisi)
}
"""

FXAA_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform vec2 u_texel;
uniform float u_on;
float L(vec2 uv) { return texture(u_src, uv).a; }
void main() {
    vec3 rgbM = texture(u_src, v_uv).rgb;
    if (u_on < 0.5) { f_color = vec4(rgbM, 1.0); return; }
    float lM = L(v_uv);
    float lNW = L(v_uv + vec2(-1, 1) * u_texel), lNE = L(v_uv + vec2(1, 1) * u_texel);
    float lSW = L(v_uv + vec2(-1, -1) * u_texel), lSE = L(v_uv + vec2(1, -1) * u_texel);
    float lMin = min(lM, min(min(lNW, lNE), min(lSW, lSE)));
    float lMax = max(lM, max(max(lNW, lNE), max(lSW, lSE)));
    if (lMax - lMin < max(0.0312, lMax * 0.125)) { f_color = vec4(rgbM, 1.0); return; }
    vec2 dir = vec2(-((lNW + lNE) - (lSW + lSE)), ((lNW + lSW) - (lNE + lSE)));
    float red = max((lNW + lNE + lSW + lSE) * 0.03125, 1.0 / 128.0);
    float rcp = 1.0 / (min(abs(dir.x), abs(dir.y)) + red);
    dir = clamp(dir * rcp, vec2(-8.0), vec2(8.0)) * u_texel;
    vec3 a = 0.5 * (texture(u_src, v_uv + dir * (1.0 / 3.0 - 0.5)).rgb + texture(u_src, v_uv + dir * (2.0 / 3.0 - 0.5)).rgb);
    vec3 b = a * 0.5 + 0.25 * (texture(u_src, v_uv + dir * -0.5).rgb + texture(u_src, v_uv + dir * 0.5).rgb);
    float lB = dot(b, vec3(0.299, 0.587, 0.114));
    f_color = vec4((lB < lMin || lB > lMax) ? a : b, 1.0);
}
"""

BLIT_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform float u_flip;
void main() { f_color = texture(u_src, u_flip > 0.5 ? vec2(v_uv.x, 1.0 - v_uv.y) : v_uv); }
"""

# Hata ayıklama görünümü (konsol: "view <ad>"): ara tamponlardan birini ekrana basar.
#  mode 1 derinlik (doğrusal, 0 yakın .. 1 uzak; log ölçek), 2 SSAO, 3 bloom (ton eşlemeli), 4 gölge atlası,
#  5 parlaklık (sahte renk: mavi koyu .. kırmızı parlak; EV adımları), 6 ışık hüzmesi maskesi
DEBUG_FS = r"""
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform int u_mode;
uniform vec2 u_near_far;
uniform float u_exposure;
vec3 heat(float x) {
    x = clamp(x, 0.0, 1.0);
    return clamp(vec3(1.5 - abs(4.0 * x - 3.0), 1.5 - abs(4.0 * x - 2.0), 1.5 - abs(4.0 * x - 1.0)), 0.0, 1.0);
}
void main() {
    vec4 t = texture(u_src, v_uv);
    vec3 c;
    if (u_mode == 1) {
        float z = linearize_depth(t.r, u_near_far.x, u_near_far.y);
        c = vec3(log(1.0 + z) / log(1.0 + u_near_far.y));
    } else if (u_mode == 2) {
        c = vec3(t.r);
    } else if (u_mode == 3) {
        c = t.rgb / (1.0 + t.rgb);
    } else if (u_mode == 4) {
        c = vec3(t.r);                                   // ortografik: doğrusal derinlik
    } else if (u_mode == 5) {
        float ev = log2(max(luma(t.rgb) * u_exposure, 1e-4));
        c = heat((ev + 6.0) / 10.0);
    } else {
        c = t.rgb;
    }
    f_color = vec4(c, 1.0);
}
"""

GODRAY_FS = r"""
// Güneş ışınları (crepuscular rays): gökyüzü maskesi güneşin ekran konumuna doğru ışınsal bulanıklaştırılır.
// Mars'ta tozlu havada gün doğumu/batımında belirgindir. Maske: derinlik = 1 olan (gökyüzü) pikseller.
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_depth;
uniform sampler2D u_hdr;
uniform vec2 u_sun_uv;
uniform float u_strength;
uniform float u_decay;
void main() {
    vec2 d = (u_sun_uv - v_uv) / 40.0;
    vec2 uv = v_uv;
    float illum = 1.0, acc = 0.0;
    for (int i = 0; i < 40; i++) {
        uv += d;
        if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) break;
        float sky = step(0.99999, texture(u_depth, uv).r);
        acc += sky * illum;
        illum *= u_decay;
    }
    vec3 sunc = texture(u_hdr, u_sun_uv).rgb;
    float fall = saturate(1.0 - length((v_uv - u_sun_uv) * vec2(1.6, 1.0)) * 0.9);
    f_color = vec4(vec3(1.0, 0.82, 0.62) * acc / 40.0 * u_strength * fall * min(luma(sunc), 6.0) * 0.18, 1.0);
}
"""

DOF_FS = r"""
// Alan derinliği (fotoğraf kipi): odak uzaklığından sapmaya göre bulanıklık yarıçapı (CoC), altın açılı
// spiral örnekleme (Vogel diski). Ön plan ve arka plan ayrı ağırlıklandırılır.
#include "common"
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_src;
uniform sampler2D u_depth;
uniform vec2 u_near_far;
uniform float u_focus;
uniform float u_aperture;
uniform vec2 u_texel;
float coc(float d) {
    float z = linearize_depth(d, u_near_far.x, u_near_far.y);
    return clamp(abs(z - u_focus) / max(z, 0.1) * u_aperture * 0.35, 0.0, 1.0);
}
void main() {
    float c0 = coc(texture(u_depth, v_uv).r);
    vec3 sum = texture(u_src, v_uv).rgb;
    float w = 1.0;
    const float GA = 2.39996323;
    for (int i = 1; i < 64; i++) {
        float r = sqrt(float(i) / 64.0) * c0 * 10.0;
        float a = float(i) * GA;
        vec2 uv = v_uv + vec2(cos(a), sin(a)) * r * u_texel;
        float cs = coc(texture(u_depth, uv).r);
        float k = smoothstep(0.0, 1.0, cs * 10.0 - r + 1.0);
        sum += texture(u_src, uv).rgb * k;
        w += k;
    }
    f_color = vec4(sum / w, 1.0);
}
"""
