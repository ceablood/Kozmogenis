# -*- coding: utf-8 -*-
"""
PARÇACIK GÖLGELENDİRİCİSİ — kameraya dönük dörtgenler (billboard), örnekli çizim.
Örnek verisi: konum (3), boyut, renk (4), dönme, kare (atlas) indeksi.
Işık: toz parçacıkları güneşe bakan yüzden aydınlanır (yarı saydam hacim yaklaşımı: ileri saçılma); alev ve
kıvılcım kendinden ışıklı (toplamsal karışım). Hava perspektifi uygulanır.
"""

VS = r"""
#include "common"
#include "frame"
in vec2 in_corner;              // (-1..1)
in vec4 in_p;                   // xyz konum, w boyut
in vec4 in_c;                   // renk + alfa
in vec2 in_r;                   // dönme, atlas karesi
out vec2 v_uv;
out vec4 v_col;
out vec3 v_wpos;
flat out float v_frame;
void main() {
    vec3 right = vec3(u_view[0][0], u_view[1][0], u_view[2][0]);
    vec3 up = vec3(u_view[0][1], u_view[1][1], u_view[2][1]);
    float c = cos(in_r.x), s = sin(in_r.x);
    vec2 q = mat2(c, -s, s, c) * in_corner;
    vec3 w = in_p.xyz + (right * q.x + up * q.y) * in_p.w;
    v_uv = in_corner * 0.5 + 0.5;
    v_col = in_c;
    v_wpos = w;
    v_frame = in_r.y;
    gl_Position = u_view_proj * vec4(w, 1.0);
}
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
#include "atmosphere"
in vec2 v_uv;
in vec4 v_col;
in vec3 v_wpos;
flat in float v_frame;
out vec4 f_color;
uniform sampler2D u_tex;        // 4×4 atlas
uniform float u_additive;
void main() {
    vec2 cell = vec2(mod(v_frame, 4.0), floor(v_frame / 4.0));
    vec4 t = texture(u_tex, (cell + v_uv) / 4.0);
    float a = t.a * v_col.a;
    if (a < 0.003) discard;
    vec3 col;
    if (u_additive > 0.5) {
        col = v_col.rgb * t.rgb;
        f_color = vec4(col * a, a);
        return;
    }
    vec3 V = normalize(u_cam_pos - v_wpos);
    float fwd = pow(saturate(dot(-V, u_sun_dir)), 4.0);      // ileri saçılma: güneşe karşı bakınca parlar
    vec3 light = u_sun_color * (0.35 + 1.2 * fwd) + u_sky_up * 1.2;
    col = v_col.rgb * t.rgb * light;
    col = aerial(col, v_wpos, u_cam_pos, u_sun_dir, u_day, u_dust);
    f_color = vec4(col, a);
}
"""
