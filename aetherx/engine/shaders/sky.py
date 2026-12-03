# -*- coding: utf-8 -*-
"""
GÖKYÜZÜ: tam ekran üçgen; her piksel için bakış yönü ters görüntü-izdüşüm matrisinden.
  * Gündüz: Mars atmosferi (lib.ATMOSPHERE) — karamel gök, güneş çevresinde mavi hâle
  * Güneş diski: Mars'tan görünen açısal çap ~0,35° (Dünya'dan ~0,53°) — yörünge uzaklığı 1,52 AU (NASA)
  * Gece: yıldızlar (hücre karmalı, titreşimli), Samanyolu bandı, Phobos ve Deimos diskleri (yönleri işlemcide
    gerçek dolanım sürelerinden hesaplanır; Phobos gökte Deimos'tan ~3 kat büyük görünür)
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
uniform float u_sun_size;

float stars(vec3 d) {
    vec3 p = d * 220.0;
    vec3 c = floor(p);
    float h = hash13(c);
    if (h < 0.965) return 0.0;
    vec3 f = fract(p) - 0.5;
    float s = smoothstep(0.08, 0.0, length(f)) * (h - 0.965) * 28.0;
    return s * (0.75 + 0.25 * sin(u_time * 3.0 + h * 50.0));
}

float disc(vec3 d, vec3 c, float size) {
    return smoothstep(size, size * 0.8, acos(clamp(dot(d, normalize(c)), -1.0, 1.0)));
}

void main() {
    vec4 w = u_inv_view_proj * vec4(v_ndc, 1.0, 1.0);
    vec3 dir = normalize(w.xyz / w.w - u_cam_pos);
    vec3 sun = normalize(u_sun_dir);
    vec3 col = mars_sky(dir, sun, u_day, u_dust);
    // güneş diski + parlak çekirdek (HDR: bloom bunu yakalar)
    float mu = dot(dir, sun);
    float sd = smoothstep(cos(u_sun_size), cos(u_sun_size * 0.7), mu);
    col += vec3(14.0, 12.5, 10.5) * sd * saturate(sun.y * 6.0 + 0.3);
    col += vec3(1.2, 1.0, 0.8) * pow(saturate(mu), 400.0) * 2.5;
    float night = saturate(1.0 - u_day * 1.8);
    if (night > 0.0 && dir.y > -0.02) {
        float s = stars(dir);
        // Samanyolu: eğik bant boyunca yoğun gürültü
        vec3 g = normalize(vec3(0.3, 0.85, 0.42));
        float band = exp(-sq(dot(dir, g)) * 18.0) * (0.4 + 0.6 * fbm(dir.xz * 6.0 + dir.y * 3.0, 4));
        col += (vec3(s) + vec3(0.06, 0.06, 0.09) * band) * night * (1.0 - u_dust * 0.8);
        col += vec3(0.75, 0.68, 0.6) * disc(dir, u_phobos, 0.0055) * night * 1.4;
        col += vec3(0.75, 0.7, 0.62) * disc(dir, u_deimos, 0.0018) * night * 1.2;
    }
    f_color = vec4(col, 1.0);
}
"""
