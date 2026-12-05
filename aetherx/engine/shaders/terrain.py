# -*- coding: utf-8 -*-
"""
ARAZİ GÖLGELENDİRİCİSİ
Köşe: tek bir düz ızgara parçası (patch) örneklenerek çizilir; her örnek (parça) konum + ölçek taşır.
Yükseklik ve normal, yükseklik haritası dokusundan köşe gölgelendiricisinde okunur (piksel başı pürüzsüz
normal: düz yüzlü karolar yok). Parça kenarlarındaki "etek" köşeleri aşağı itilir: farklı LOD'lar arasındaki
çatlaklar görünmez.
Parça: eğim/yükseklik/gürültüye göre üç malzeme karışımı (ince toz regolit, koyu bazalt kum, kaya),
dik yamaçta üç düzlemli örnekleme, krater tabanında koyu ince taneli malzeme, yol maskesi (sıkıştırılmış
yüzey), lastik izi dokusu, uzakta makro renk değişimi, kademeli gölge + hava perspektifi.
"""

VS = r"""
#include "common"
#include "frame"
in vec3 in_pos;            // patch yereli: x,z in [0,1]; y = etek bayrağı (1: etek)
in vec4 in_ipar;           // örnek: (ofset x, ofset z, boyut, lod)
uniform sampler2D u_height;
uniform vec4 u_hm;         // yükseklik haritası: (dünya min x, min z, boyut, 1/boyut)
out vec3 v_wpos;
out vec2 v_huv;
out float v_vdepth;
out float v_lod;
float H(vec2 uv) { return texture(u_height, uv).r; }
void main() {
    vec2 xz = in_ipar.xy + in_pos.xz * in_ipar.z;
    vec2 uv = (xz - u_hm.xy) * u_hm.w;
    float h = H(uv);
    h -= in_pos.y * (2.0 + in_ipar.z * 0.1);       // etek: komşu LOD çatlaklarını örter
    vec3 w = vec3(xz.x, h, xz.y);
    v_wpos = w;
    v_huv = uv;
    v_lod = in_ipar.w;
    vec4 vp = u_view * vec4(w, 1.0);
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
#include "lights"
#include "shadows"
#include "atmosphere"
#include "normals"
#include "thermal"
in vec3 v_wpos;
in vec2 v_huv;
in float v_vdepth;
in float v_lod;
out vec4 f_color;
uniform sampler2D u_height;
uniform sampler2D u_mask;          // r: yol, g: krater tabanı, b: lastik izi
uniform vec4 u_hm;
uniform sampler2D u_a0; uniform sampler2D u_n0; uniform sampler2D u_o0;   // regolit
uniform sampler2D u_a1; uniform sampler2D u_n1; uniform sampler2D u_o1;   // bazalt kaya
uniform float u_detail;
uniform vec4 u_tint;           // gezegen zemini: rgb ton, w renksizleştirme (Mars 0; Ay/Kallisto gri)
uniform vec2 u_frost;          // kırağı örtüsü (güneşli, gölgeli) — frost.py fiziksel modeli; düz yüzeyde ince, lekeli
uniform sampler2D u_tracks;     // ayrıntılı iz penceresi (tracks.py): r çöküntü (0,5 = düz), g bozulma
uniform vec4 u_tr;              // x0, z0, 1/genişlik, açık

vec3 hnormal(vec2 uv) {
    float t = u_hm.w * u_hm.z / textureSize(u_height, 0).x;   // 1 metin hücresi (uv)
    float e = t;
    float hl = texture(u_height, uv - vec2(e, 0)).r, hr = texture(u_height, uv + vec2(e, 0)).r;
    float hd = texture(u_height, uv - vec2(0, e)).r, hu = texture(u_height, uv + vec2(0, e)).r;
    float m = 2.0 * e * u_hm.z;                                 // dünya metresi
    return normalize(vec3(hl - hr, m, hd - hu));
}

void main() {
    vec3 N0 = hnormal(v_huv);
    vec3 V = normalize(u_cam_pos - v_wpos);
    float dist = length(u_cam_pos - v_wpos);
    vec4 mask = texture(u_mask, v_huv);
    float slope = 1.0 - N0.y;
    float macro = fbm(v_wpos.xz * 0.012, 4);
    float mid = fbm(v_wpos.xz * 0.11 + 3.0, 3);
    // malzeme ağırlıkları
    float rock = smoothstep(0.18, 0.42, slope + (mid - 0.5) * 0.12);
    float dark = saturate(mask.g * 0.8 + smoothstep(0.55, 0.85, macro) * 0.5);
    vec3 tw = triplanar_w(N0, 4.0);
    vec3 p0 = v_wpos * 0.33;
    vec3 p1 = v_wpos * 0.22;
    // regolit (yukarıdan) — ayrıntı uzakta söner (hare/titreşim yok)
    float fade = saturate(1.0 - dist / 140.0) * u_detail;
    vec2 uv0 = v_wpos.xz * 0.33;
    vec3 a0 = texture(u_a0, uv0).rgb;
    vec3 o0 = texture(u_o0, uv0).rgb;
    vec3 n0 = unpack_normal(texture(u_n0, uv0).rgb);
    // ikinci ölçek (döşeme tekrarı görünmesin)
    vec2 uv0b = v_wpos.xz * 0.047 + 0.31;
    a0 = mix(a0, texture(u_a0, uv0b).rgb, 0.35);
    // kaya (üç düzlemli)
    vec3 a1 = texture(u_a1, p1.zy).rgb * tw.x + texture(u_a1, p1.xz).rgb * tw.y + texture(u_a1, p1.xy).rgb * tw.z;
    vec3 o1 = texture(u_o1, p1.zy).rgb * tw.x + texture(u_o1, p1.xz).rgb * tw.y + texture(u_o1, p1.xy).rgb * tw.z;
    vec3 albedo = a0;
    albedo = mix(albedo, albedo * vec3(0.62, 0.55, 0.52), dark);                  // koyu bazaltik kum
    albedo = mix(albedo, a1 * vec3(1.15, 0.95, 0.85), rock);
    albedo *= 0.85 + 0.3 * macro;                                               // geniş renk lekeleri
    if (u_tint.w > 0.0) {                                                       // Ay, Venüs, Kallisto zemini
        float lum = dot(albedo, vec3(0.30, 0.59, 0.11));
        albedo = mix(albedo, vec3(lum) * u_tint.rgb * 1.3, u_tint.w);
    }
    albedo = mix(albedo, albedo * vec3(0.78, 0.74, 0.72), mask.r * 0.85);        // yol
    albedo = mix(albedo, albedo * 0.72, mask.b);                                // lastik izi
    albedo = mix(albedo, albedo * vec3(0.7, 0.68, 0.7), mask.a * (1.0 - rock));  // toz şeytanı izi: parlak toz kalkmış
    // ayrıntılı izler (yalnız yakın pencere): çöküntü eğiminden normal, bozulmadan koyulaşma
    vec3 trackN = vec3(0.0);
    float tdirt = 0.0;
    if (u_tr.w > 0.5) {
        vec2 tuv = (v_wpos.xz - u_tr.xy) * u_tr.z;
        if (tuv.x > 0.0 && tuv.y > 0.0 && tuv.x < 1.0 && tuv.y < 1.0) {
            float tex = 1.0 / float(textureSize(u_tracks, 0).x);
            vec2 c = texture(u_tracks, tuv).rg;
            float dl = texture(u_tracks, tuv - vec2(tex, 0.0)).r, dr = texture(u_tracks, tuv + vec2(tex, 0.0)).r;
            float dd = texture(u_tracks, tuv - vec2(0.0, tex)).r, du = texture(u_tracks, tuv + vec2(0.0, tex)).r;
            vec2 edge = min(tuv, 1.0 - tuv);
            float wfade = smoothstep(0.0, 0.08, min(edge.x, edge.y)) * saturate(1.0 - dist / 25.0);
            // çöküntü derinliği ~2,5 cm; hücre 3 cm → eğim = Δd·0,025 / (2·0,03)
            trackN = vec3(dr - dl, 0.0, du - dd) * 2.0 * 0.025 / 0.06 * 4.0 * wfade;
            tdirt = c.g * wfade;
            albedo *= 1.0 - 0.16 * tdirt;
        }
    }
    float ao = mix(o0.r, o1.r, rock);
    float rough = mix(0.95, 0.88, rock);
    // ayrıntı normali (yalnız yakında)
    vec3 N = N0;
    if (fade > 0.0) {
        mat3 T = cotangent_frame(N0, v_wpos, uv0);
        vec3 nd = normalize(T * n0);
        N = normalize(mix(N0, nd, fade * (1.0 - rock) * 0.9 * (1.0 - 0.85 * tdirt)));   // basılan toz düzleşir
        vec3 nr = unpack_normal(texture(u_n1, p1.xz).rgb);
        N = normalize(mix(N, normalize(cotangent_frame(N0, v_wpos, p1.xz) * nr), fade * rock * 0.8));
        ao = mix(1.0, ao, fade);
    }
    if (tdirt > 0.0 || dot(trackN, trackN) > 0.0) {
        N = normalize(N + trackN);                     // çöküntü: yüksekten alçağa eğim → normal sapar
        rough = mix(rough, 0.78, tdirt * 0.6);         // sıkışmış toz biraz daha düzgün yansıtır
        ao *= 1.0 - 0.25 * tdirt;
    }
    vec3 L = normalize(u_sun_dir);
    float NoL = dot(N, L);
    float sh = shadow_factor(v_wpos, N0, v_vdepth, saturate(dot(N0, L)));
    if (u_thermal > 0.5) { f_color = vec4(srgb_to_linear(thermal_terrain(N, L, sh)), 1.0); return; }
    if (max(u_frost.x, u_frost.y) > 0.01) {
        // gölgede kalan yüzey daha soğuk: örtü gölge çarpanıyla (güneşli ↔ gölgeli) karışır; ince buz düz ve
        // kaya dibi gibi korunaklı yerlerde birikir (gürültü maskesi), dik yamaçta tutunmaz
        float cov = mix(u_frost.y, u_frost.x, sh);
        float mask = smoothstep(0.55 - 0.45 * cov, 0.75 - 0.3 * cov, fbm(v_wpos.xz * 0.35 + 9.0, 4) + 0.15 * (1.0 - ao));
        float fr = cov * saturate(N0.y * 3.0 - 2.0) * mask;
        albedo = mix(albedo, vec3(0.80, 0.80, 0.84), fr * 0.6);
        rough = mix(rough, 0.55, fr * 0.5);           // buz kristalleri: biraz parlak
    }
    vec3 col = brdf_direct(N, V, L, albedo, rough, 0.0, u_sun_color * sh);
    col += ambient_light(N, V, albedo, rough, 0.0, ao, u_sky_up, u_sky_down);
    col += local_lights(v_wpos, N, V, albedo, rough, 0.0);
    col = aerial(col, v_wpos, u_cam_pos, L, u_day, u_dust);
    f_color = vec4(col, 1.0);
}
"""

SHADOW_VS = r"""
in vec3 in_pos;
in vec4 in_ipar;
uniform sampler2D u_height;
uniform vec4 u_hm;
uniform mat4 u_light_vp;
void main() {
    vec2 xz = in_ipar.xy + in_pos.xz * in_ipar.z;
    float h = texture(u_height, (xz - u_hm.xy) * u_hm.w).r - in_pos.y * (2.0 + in_ipar.z * 0.1);
    gl_Position = u_light_vp * vec4(xz.x, h, xz.y, 1.0);
}
"""

SHADOW_FS = r"""
void main() { }
"""
