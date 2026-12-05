# -*- coding: utf-8 -*-
"""
STANDART PBR GÖLGELENDİRİCİSİ (bütün katı nesneler)
Köşe: model matrisi (tekil ya da örnekli), normal/teğet dönüşümü, rüzgârla salınım yok (Mars'ta bitki yok).
Parça:
  * Doku takımı (albedo sRGB->doğrusal, normal haritası, ORM) ya da üç düzlemli (triplanar) dünya UV'si
  * Malzeme çarpanları: renk tonu, pürüzlülük, metal, ışıma
  * Mars tozu birikimi: yukarı bakan yüzeylerde ve çukurlarda kırmızı toz katmanı (pürüzlülüğü artırır,
    metalliği azaltır) — gerçek Mars araçlarında görülen etki (NASA rover görüntüleri)
  * Güneş (kademeli gölgeli) + en fazla 16 nokta ışık + yarıküre ortamı + hava perspektifi
  * Çıktı: HDR doğrusal renk (son işlemde ton eşlenir)
"""

VS = r"""
#include "common"
#include "frame"
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
in vec3 in_col;
in vec4 in_tan;
#ifdef INSTANCED
in mat4 in_model;
in vec4 in_ipar;
#else
uniform mat4 u_model;
uniform vec4 u_ipar;
#endif
out vec3 v_wpos;
out vec3 v_nrm;
out vec4 v_tan;
out vec2 v_uv;
out vec3 v_col;
out vec4 v_par;
out float v_vdepth;
void main() {
#ifdef INSTANCED
    mat4 model = in_model;
    v_par = in_ipar;
#else
    mat4 model = u_model;
    v_par = u_ipar;
#endif
    vec4 w = model * vec4(in_pos, 1.0);
    mat3 nm = transpose(inverse(mat3(model)));
    v_wpos = w.xyz;
    v_nrm = normalize(nm * in_nrm);
    v_tan = vec4(normalize(mat3(model) * in_tan.xyz), in_tan.w);
    v_uv = in_uv;
    v_col = in_col;
    vec4 vp = u_view * w;
    v_vdepth = -vp.z;
    gl_Position = u_proj * vp;
}
"""

FS = r"""
#define HAS_ENV 1
#include "common"
#include "frame"
#include "noise"
#include "envmap"
#include "pbr"
#include "shadows"
#include "atmosphere"
#include "normals"
in vec3 v_wpos;
in vec3 v_nrm;
in vec4 v_tan;
in vec2 v_uv;
in vec3 v_col;
in vec4 v_par;
in float v_vdepth;
out vec4 f_color;

uniform sampler2D u_albedo;
uniform sampler2D u_normal;
uniform sampler2D u_orm;
uniform vec3 u_tint;
uniform float u_rough;
uniform float u_metal;
uniform vec3 u_emissive;
uniform float u_uv_scale;
uniform float u_normal_k;
uniform float u_triplanar;
uniform float u_dust_k;
uniform float u_alpha;
uniform float u_textured;
uniform float u_vcol;          // köşe rengi malzemeye çarpılsın mı
uniform float u_emit_tex;      // doku rengiyle ışıma (ekranlar); 0 = yok
uniform int u_nlights;
uniform vec3 u_lpos[16];
uniform vec3 u_lcol[16];
uniform float u_lrad[16];

vec3 sample_tri(sampler2D t, vec3 p, vec3 w) {
    return texture(t, p.zy).rgb * w.x + texture(t, p.xz).rgb * w.y + texture(t, p.xy).rgb * w.z;
}

void main() {
    vec3 N = normalize(v_nrm);
    if (!gl_FrontFacing) N = -N;
    vec3 V = normalize(u_cam_pos - v_wpos);
    vec3 albedo = u_tint;
    float ao = 1.0, rough = u_rough, metal = u_metal;
    if (u_textured > 0.5) {
        vec3 a, nm, orm;
        if (u_triplanar > 0.5) {
            vec3 w = triplanar_w(N, 4.0);
            vec3 p = v_wpos * u_uv_scale;
            a = sample_tri(u_albedo, p, w);
            orm = sample_tri(u_orm, p, w);
            vec3 nz = unpack_normal(texture(u_normal, p.xy).rgb);
            vec3 ny = unpack_normal(texture(u_normal, p.xz).rgb);
            vec3 nx = unpack_normal(texture(u_normal, p.zy).rgb);
            // Whiteout karışımı (yönlü normal haritası üç düzlemde)
            vec3 tx = vec3(nx.xy + N.zy, abs(nx.z) * N.x);
            vec3 ty = vec3(ny.xy + N.xz, abs(ny.z) * N.y);
            vec3 tz = vec3(nz.xy + N.xy, abs(nz.z) * N.z);
            vec3 Nt = normalize(tx.zyx * w.x + ty.xzy * w.y + tz.xyz * w.z);
            N = normalize(mix(N, Nt, u_normal_k));
        } else {
            vec2 uv = v_uv * u_uv_scale;
            a = texture(u_albedo, uv).rgb;
            orm = texture(u_orm, uv).rgb;
            vec3 tn = unpack_normal(texture(u_normal, uv).rgb);
            tn.xy *= u_normal_k;
            mat3 T = length(v_tan.xyz) > 0.5 ? tbn(N, v_tan.xyz, v_tan.w) : cotangent_frame(N, v_wpos, uv);
            N = normalize(T * normalize(tn));
        }
        albedo *= a;
        ao = orm.r;
        rough = clamp(rough * orm.g * 1.6, 0.04, 1.0);
        metal = clamp(metal * orm.b * 1.2, 0.0, 1.0);
    }
    if (u_vcol > 0.5) albedo *= v_col;
    albedo *= v_par.rgb;
    // Mars tozu: yukarı bakan yüzeyler + düşük frekanslı leke
    if (u_dust_k > 0.0) {
        float up = saturate(N.y * 1.4 - 0.25);
        float n = fbm(v_wpos.xz * 0.9 + v_wpos.y * 0.3, 4);
        float d = saturate(up * u_dust_k * (0.55 + 0.9 * n) + u_dust * 0.25 * up);
        vec3 dust = vec3(0.52, 0.30, 0.18) * (0.8 + 0.4 * n);
        albedo = mix(albedo, dust, d);
        rough = mix(rough, 0.95, d);
        metal = mix(metal, 0.0, d);
    }
    vec3 L = normalize(u_sun_dir);
    float NoL = dot(N, L);
    float sh = shadow_factor(v_wpos, normalize(v_nrm), v_vdepth, saturate(NoL));
    vec3 col = brdf_direct(N, V, L, albedo, rough, metal, u_sun_color * sh);
    col += ambient_light(N, V, albedo, rough, metal, ao, u_sky_up, u_sky_down);
    for (int i = 0; i < 16; i++) {
        if (i >= u_nlights) break;
        vec3 d = u_lpos[i] - v_wpos;
        float dist = length(d);
        float att = sq(saturate(1.0 - sq(dist / u_lrad[i]))) / (1.0 + dist * dist);
        if (att > 0.0) col += brdf_direct(N, V, d / dist, albedo, rough, metal, u_lcol[i] * att);
    }
    col += (u_emissive + albedo * u_emit_tex) * v_par.a;            // örnek/parça başına ışıma çarpanı (yanıp sönen işaretler)
    col = aerial(col, v_wpos, u_cam_pos, L, u_day, u_dust);
    f_color = vec4(col, u_alpha);
}
"""

DEPTH_VS = r"""
in vec3 in_pos;
#ifdef INSTANCED
in mat4 in_model;
#else
uniform mat4 u_model;
#endif
uniform mat4 u_light_vp;
void main() {
#ifdef INSTANCED
    mat4 model = in_model;
#else
    mat4 model = u_model;
#endif
    gl_Position = u_light_vp * model * vec4(in_pos, 1.0);
}
"""

DEPTH_FS = r"""
void main() { }
"""
