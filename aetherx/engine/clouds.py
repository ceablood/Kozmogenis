# -*- coding: utf-8 -*-
"""
MARS SU BUZU BULUTLARI — mevsime bağlı ince bulut katmanı
Gerçek dayanak:
  * Mars'ta ince su buzu bulutları olur (optik derinlik genelde < 0,3). En belirgini "Aphelion Cloud Belt" (günöte
    bulut kuşağı): Ls ≈ 40°–140° arasında ekvator çevresinde (yaklaşık 10° G – 30° K) oluşur — Hubble, MGS/TES ve
    MRO/MARCI gözlemleri (Clancy vd. 1996; Smith 2004). Jezero (18,4° K) bu kuşağın içindedir.
  * Bulutlar ~10–40 km yükseklikte olur; mezosferik CO₂ bulutları 60–80 km'de, daha seyrektir.
  * Curiosity 2019 ve 2021'de alacakaranlıkta parlayan bulutlar fotoğrafladı (ör. Sol 3075 "iridescent clouds"):
    Güneş batmışken yüksek bulutlar hâlâ güneş görür. Bir yükseklik h'deki bulutun güneş görebildiği en düşük
    güneş yüksekliği: −arccos(R / (R + h)) (R = 3.389,5 km). h = 30 km için ≈ −7,6° — bu oyunda hesaplanır.
  * Buz kristalleri ileri saçılım yapar: Güneş'e yakın bakınca bulut kenarları parlar (Henyey-Greenstein, g ≈ 0,7).
Uygulama: gökyüzü piksellerinde (derinlik = 1) bakış ışını yatay bulut düzlemiyle kesilir, kesişim noktasında rüzgârla
sürüklenen fbm gürültüsü yoğunluk verir; örtme oranı mevsim + toz + rastgele günlük değişimle belirlenir; renk:
güneş ışığı (alacakaranlıkta kızıl→mavi), ileri saçılım, ortam ışığı. Alfa karışımıyla gökyüzünün üstüne çizilir.
Sınır (dürüstçe): tek katmanlı 2B bulut; hacimsel (ışın yürüyüşlü) değildir; bulut gölgesi zemine düşmez.
"""
import math

import numpy as np

R_MARS_KM = 3389.5

VS = r"""
in vec2 in_pos;
out vec2 v_ndc;
void main() { v_ndc = in_pos; gl_Position = vec4(in_pos, 1.0, 1.0); }
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
in vec2 v_ndc;
out vec4 f_color;
uniform float u_cover;        // 0..1 örtme oranı
uniform float u_height;       // bulut tabanı (oyun ölçeğinde, m) — ufka doğru sıkışmayı belirler
uniform vec2 u_wind;          // sürüklenme (m/sn, oyun ölçeğinde)
uniform float u_twilight;     // güneş ufkun altındayken bulutun hâlâ aldığı güneş (0..1)
uniform vec3 u_cloud_sun;     // bulut yüksekliğinde güneş ışığının rengi/şiddeti
uniform float u_scale;        // gürültü ölçeği
uniform float u_opacity;      // en çok opaklık (Mars bulutları incedir)

float hg(float mu, float g) {
    float g2 = g * g;
    return (1.0 - g2) / (4.0 * PI * pow(1.0 + g2 - 2.0 * g * mu, 1.5));
}

void main() {
    vec4 w = u_inv_view_proj * vec4(v_ndc, 1.0, 1.0);
    vec3 dir = normalize(w.xyz / w.w - u_cam_pos);
    if (dir.y < 0.015 || u_cover <= 0.001) discard;
    float t = u_height / dir.y;
    vec2 p = (u_cam_pos.xz + dir.xz * t + u_wind * u_time) * u_scale;
    // katmanlı gürültü: büyük ölçekli "dalga" bulutları (rüzgâr yönünde uzamış) + ince lifler
    vec2 q = vec2(p.x * 0.6, p.y);
    float base = fbm(q, 5);
    float fib = fbm(q * 3.7 + vec2(base * 2.0, 0.0), 3);
    float d = saturate((base * 0.75 + fib * 0.35) - (1.0 - u_cover) * 0.9);
    d = smoothstep(0.0, 0.45, d);
    // ufka yakın bulutlar uzaklıkla incelir (hava perspektifi) ve gökyüzüne karışır
    float horizon = smoothstep(0.015, 0.18, dir.y);
    float a = d * u_opacity * horizon;
    if (a < 0.002) discard;
    vec3 sun = normalize(u_sun_dir);
    float mu = dot(dir, sun);
    float phase = hg(mu, 0.7) * 6.0 + 0.35;               // ileri saçılım (kristal halesi)
    vec3 lit = u_cloud_sun * phase * (0.6 + 0.4 * (1.0 - d));   // ince kenarlar daha parlak
    vec3 amb = u_sky_up * 0.9 + vec3(0.02, 0.025, 0.035) * (1.0 - u_day);
    vec3 col = lit + amb;
    f_color = vec4(col, a);
}
"""


def aphelion_belt(ls, lat_deg):
    """Günöte bulut kuşağı yoğunluğu (0..1): Ls ≈ 90° çevresinde en yüksek, ekvator kuşağında."""
    s = math.exp(-((((ls - 90.0 + 180.0) % 360.0) - 180.0) / 38.0) ** 2)
    b = math.exp(-((lat_deg - 8.0) / 16.0) ** 2)
    return s * b


def twilight_light(sun_elev_deg, height_km):
    """Bulut yüksekliğinde güneşin görülme oranı: yüzeyde batmış güneş yüksek bulutu hâlâ aydınlatır.
    Döndürür: (oran 0..1, bulut yüksekliğindeki ufuk alçalması derece)."""
    dip = math.degrees(math.acos(R_MARS_KM / (R_MARS_KM + height_km)))
    k = (sun_elev_deg + dip) / max(1e-3, dip + 2.0)
    return max(0.0, min(1.0, k)), dip


class CloudLayer:
    def __init__(self, ctx, res, quad, lat=18.38):
        self.ctx, self.quad = ctx, quad
        self.prog = res.program("clouds", VS, FS)
        self.lat = lat
        self.enabled = True
        self.height_km = 28.0
        self.cover = 0.0
        self.extra = 0.0                    # konsol/görev zorlaması (0..1 eklenir)
        self.wind = np.array((6.0, 2.5), np.float32)
        self.twilight = 0.0
        self.day_seed = 0.0
        self.last_ls = 0.0

    def coverage(self, ls, dust, sol=0):
        """Mevsim + toz + günlük değişim → örtme oranı. Toz fırtınasında su buzu bulutları azalır (atmosfer ısınır)."""
        belt = aphelion_belt(ls, self.lat)
        # günlük değişkenlik (deterministik: aynı sol aynı bulut)
        day = 0.5 + 0.5 * math.sin(sol * 2.399 + 1.3) * math.cos(sol * 0.71)
        c = 0.06 + 0.55 * belt * (0.6 + 0.4 * day)
        c *= max(0.0, 1.0 - dust * 1.4)
        return max(0.0, min(1.0, c + self.extra))

    def update(self, env):
        ls = env.clock.ls if env.sol is not None else self.last_ls
        self.last_ls = ls
        self.cover = self.coverage(ls, env.dust, env.sol or 0)
        elev = math.degrees(math.asin(max(-1.0, min(1.0, float(env.sun_dir[1])))))
        self.twilight, _dip = twilight_light(elev, self.height_km)

    def sun_color(self, env):
        """Bulut yüksekliğindeki güneş ışığı: gündüz yüzeydekiyle aynı tonda, alacakaranlıkta kızıl → soğuk mavi."""
        if float(env.sun_dir[1]) > 0.05:
            return tuple(np.asarray(env.sun_color, np.float32) * 0.5)
        tw = self.twilight
        warm = np.array((1.0, 0.55, 0.32), np.float32)
        cold = np.array((0.55, 0.7, 1.0), np.float32)   # Mars alacakaranlığında güneş çevresi mavimsi (toz saçılması)
        col = warm * tw + cold * (1.0 - tw) * tw
        return tuple(col * 1.2 * tw)

    def draw(self, renderer, env):
        if not self.enabled:
            return
        self.update(env)
        if self.cover <= 0.01:
            return
        p = self.prog
        renderer.set_frame(p)
        p.set("u_cover", float(self.cover))
        # oyun ölçeğinde bulut tabanı: gerçek 28 km'yi doğrudan kullanmak ufukta yoğunluğu doğru verir ama gürültü
        # ölçeği km cinsinden seçilir (bir bulut "dalgası" ~5–10 km)
        p.set("u_height", float(self.height_km * 1000.0))
        p.set("u_wind", tuple(float(x) for x in self.wind))
        p.set("u_twilight", float(self.twilight))
        p.set("u_cloud_sun", self.sun_color(env))
        p.set("u_scale", 1.0 / 9000.0)
        p.set("u_opacity", 0.55)
        ctx = self.ctx
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.SRC_ALPHA, ctx.ONE_MINUS_SRC_ALPHA
        ctx.depth_func = "<="
        ctx.enable(ctx.DEPTH_TEST)
        ctx.depth_mask = False
        self.quad.render(p.prog)
        ctx.depth_mask = True
        ctx.depth_func = "<"
        ctx.disable(ctx.BLEND)
