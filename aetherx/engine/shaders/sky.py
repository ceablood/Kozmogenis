# -*- coding: utf-8 -*-
"""
GÖKYÜZÜ: tam ekran üçgen; her piksel için bakış yönü ters görüntü-izdüşüm matrisinden.
  * Gündüz: Mars atmosferi (lib.ATMOSPHERE) — karamel gök, güneş çevresinde mavi hâle
  * Güneş diski: Mars'tan görünen açısal çap ~0,35° (Dünya'dan ~0,53°) — yörünge uzaklığı 1,52 AU (NASA)
  * Gece: yıldızlar (hücre karmalı, titreşimli), Samanyolu bandı
  * Phobos ve Deimos: yön, açısal boyut ve Mars gölgesi işlemcide (moons.py) gerçek yörüngeden; diskler küre
    olarak güneş yönüyle gölgelenir (evre kendiliğinden çıkar), kraterli yüzey gürültüyle. Uydu opaktır: arkasındaki
    yıldızları ve Güneş diskini örter (Güneş geçişi), ama önündeki atmosfer saçılması korunur.
"""

VS = r"""
in vec2 in_pos;
out vec2 v_ndc;
void main() { v_ndc = in_pos; gl_Position = vec4(in_pos, 1.0, 1.0); }
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
#include "atmosphere"
in vec2 v_ndc;
out vec4 f_color;
uniform vec3 u_phobos;
uniform vec3 u_deimos;
uniform float u_phobos_r;
uniform float u_deimos_r;
uniform float u_phobos_lit;
uniform float u_deimos_lit;
uniform vec3 u_phobos_col;
uniform vec3 u_deimos_col;
uniform float u_sun_size;
uniform float u_thermal;       // termal görünüm: gökyüzü soğuk (~150 K etkin parlaklık sıcaklığı)

float stars(vec3 d) {
    vec3 p = d * 220.0;
    vec3 c = floor(p);
    float h = hash13(c);
    if (h < 0.965) return 0.0;
    vec3 f = fract(p) - 0.5;
    float s = smoothstep(0.08, 0.0, length(f)) * (h - 0.965) * 28.0;
    return s * (0.75 + 0.25 * sin(u_time * 3.0 + h * 50.0));
}

// küre uydu: x = kapsama (0..1), yzw = ışıklı yüzey rengi
vec4 moon(vec3 d, vec3 c, float r, vec3 sun, float lit, vec3 alb, float seed) {
    vec3 cn = normalize(c);
    float cosang = dot(d, cn);
    if (cosang < cos(r * 1.5)) return vec4(0.0);
    vec3 t = normalize(cross(cn, abs(cn.y) < 0.99 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0)));
    vec3 b = cross(t, cn);
    vec2 q = vec2(dot(d, t), dot(d, b)) / max(r, 1e-6);
    // düzensiz biçim (Phobos 27×22×18 km): kenar yarıçapı açıya göre hafif değişir
    float ang = atan(q.y, q.x);
    float rim = 1.0 + 0.08 * sin(ang * 2.0 + seed) + 0.04 * sin(ang * 5.0 + seed * 3.0);
    float rr = length(q) / rim;
    float cover = smoothstep(1.0, 0.82, rr);
    if (cover <= 0.0) return vec4(0.0);
    vec3 n = normalize(t * q.x / rim + b * q.y / rim - cn * sqrt(max(0.0, 1.0 - rr * rr)));
    // krater dokusu: kenarları ışıklı/gölgeli küçük çukurlar (Stickney benzeri büyük bir krater dahil)
    float crater = fbm(q * 3.0 + seed, 4);
    // düzensiz yerleşim: her hücrede rastgele merkez ve boyut, iki ölçek üst üste
    float pits = 0.0;
    vec2 fc = vec2(0.0);
    for (int k = 0; k < 2; k++) {
        vec2 cell = q * (2.6 + 2.9 * float(k)) + seed * (1.0 + float(k));
        vec2 id = floor(cell);
        vec2 h = hash22(id);
        vec2 o = fract(cell) - (0.25 + 0.5 * h);
        float rad = 0.12 + 0.2 * hash12(id + 7.0);
        float p = smoothstep(rad, rad * 0.55, length(o)) * step(0.45, h.x * h.y + 0.3);
        if (p > pits) { pits = p; fc = o / rad * 0.5; }
    }
    float stickney = smoothstep(0.42, 0.25, length(q - vec2(-0.35, 0.2)));
    n = normalize(n + (t * fc.x + b * fc.y) * pits * 0.6 - (t * (q.x + 0.35) + b * (q.y - 0.2)) * stickney * 0.8);
    float l = max(dot(n, sun), 0.0) * lit;
    // ışınım: albedo ~0,07 (çok koyu, kömür gibi) × güneş (~3,4 birim) — gece göz uyumuyla görünür olur
    vec3 colr = alb * (0.7 + 0.6 * crater) * (1.0 - 0.35 * pits) * l * 0.42 + alb * 0.004;
    return vec4(cover, colr);
}

void main() {
    vec4 w = u_inv_view_proj * vec4(v_ndc, 1.0, 1.0);
    vec3 dir = normalize(w.xyz / w.w - u_cam_pos);
    if (u_thermal > 0.5) {                                   // ufka doğru daha sıcak (atmosfer yolu uzar)
        float k = exp(-max(dir.y, 0.0) * 4.0);
        f_color = vec4(mix(vec3(0.0, 0.0, 0.004), vec3(0.03, 0.0, 0.07), k), 1.0);
        return;
    }
    vec3 sun = normalize(u_sun_dir);
    vec3 col = mars_sky(dir, sun, u_day, u_dust);
    // arka plan (uydunun örtebileceği): güneş diski + yıldızlar
    vec3 back = vec3(0.0);
    float mu = dot(dir, sun);
    float sd = smoothstep(cos(u_sun_size), cos(u_sun_size * 0.7), mu);
    back += vec3(14.0, 12.5, 10.5) * sd * saturate(sun.y * 6.0 + 0.3);
    col += vec3(1.2, 1.0, 0.8) * pow(saturate(mu), 400.0) * 2.5;      // hâle: atmosferde, örtülmez
    float night = saturate(1.0 - u_day * 1.8);
    if (night > 0.0 && dir.y > -0.02) {
        float s = stars(dir);
        // Samanyolu: eğik bant boyunca yoğun gürültü
        vec3 g = normalize(vec3(0.3, 0.85, 0.42));
        float band = exp(-sq(dot(dir, g)) * 18.0) * (0.4 + 0.6 * fbm(dir.xz * 6.0 + dir.y * 3.0, 4));
        back += (vec3(s) + vec3(0.06, 0.06, 0.09) * band) * night * (1.0 - u_dust * 0.8);
    }
    if (dir.y > -0.02) {
        // uydular: atmosfer önlerinde kalır (gündüz soluk görünürler); tozla sönükleşir
        float ext = exp(-(0.35 + 1.6 * u_dust) / max(0.05, dir.y + 0.08));
        vec4 ph = moon(dir, u_phobos, u_phobos_r, sun, u_phobos_lit, u_phobos_col, 1.7);
        vec4 de = moon(dir, u_deimos, u_deimos_r, sun, u_deimos_lit, u_deimos_col, 4.3);
        float cover = max(ph.x, de.x);
        back *= 1.0 - cover;
        back += (ph.yzw * ph.x + de.yzw * de.x) * ext;
    }
    f_color = vec4(col + back, 1.0);
}
"""
