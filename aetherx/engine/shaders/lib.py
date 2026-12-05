# -*- coding: utf-8 -*-
"""
Ortak GLSL kütüphaneleri (#include "ad" ile).
  common      — sabitler, yardımcılar, renk uzayı
  frame       — kare başına uniform'lar (kamera, güneş, zaman, sis) — bütün programlar aynı adları kullanır
  noise       — karma, değer gürültüsü, 3B simpleks, fbm, Voronoi (prosedürel yüzey ayrıntısı)
  pbr         — Cook-Torrance BRDF (GGX dağılımı, Smith-Schlick geometrisi, Schlick Fresnel), yarıküre ortamı
  shadows     — kademeli gölge haritası örneklemesi, Poisson PCF, kademe karışımı
  atmosphere  — Mars gökyüzü rengi (Rayleigh + toz Mie saçılması yaklaşık modeli) ve hava perspektifi
  tonemap     — ACES film eğrisi, sRGB dönüşümü
  normals     — normal haritası çözme, TBN, üç düzlemli (triplanar) örnekleme
"""

COMMON = r"""
const float PI = 3.14159265359;
const float TAU = 6.28318530718;
const float EPSILON = 1e-5;
float saturate(float x) { return clamp(x, 0.0, 1.0); }
vec3 saturate3(vec3 x) { return clamp(x, 0.0, 1.0); }
float sq(float x) { return x * x; }
float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec3 srgb_to_linear(vec3 c) { return pow(max(c, 0.0), vec3(2.2)); }
vec3 linear_to_srgb(vec3 c) { return pow(max(c, 0.0), vec3(1.0 / 2.2)); }
float remap(float x, float a, float b, float c, float d) { return c + (x - a) * (d - c) / (b - a); }
float linearize_depth(float d, float near, float far) {
    float z = d * 2.0 - 1.0;
    return (2.0 * near * far) / (far + near - z * (far - near));
}
"""

FRAME = r"""
uniform mat4 u_view;
uniform mat4 u_proj;
uniform mat4 u_view_proj;
uniform mat4 u_inv_view_proj;
uniform vec3 u_cam_pos;
uniform vec3 u_sun_dir;        // güneşe doğru (birim)
uniform vec3 u_sun_color;      // HDR ışınım
uniform vec3 u_sky_up;         // ortam: gökyüzü (yukarı)
uniform vec3 u_sky_down;       // ortam: zeminden sıçrayan (aşağı)
uniform float u_time;
uniform float u_day;           // 0 gece .. 1 gündüz
uniform float u_dust;          // atmosferdeki toz (0 berrak .. 1 fırtına)
uniform float u_deposit;       // yüzeylerde biriken toz örtüsü 0..1 (dustcover.py; temizlenme olaylarıyla azalır)
uniform vec2 u_near_far;
uniform vec2 u_resolution;
uniform vec4 u_atmo;           // gezegen gökyüzü: rgb renk çarpanı, w atmosfer yoğunluğu (0 havasız, 1 Mars, >1 kalın)
"""

NOISE = r"""
float hash11(float p) { p = fract(p * 0.1031); p *= p + 33.33; p *= p + p; return fract(p); }
float hash12(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
vec2 hash22(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973)); p3 += dot(p3, p3.yzx + 33.33);
                      return fract((p3.xx + p3.yz) * p3.zy); }
float hash13(vec3 p3) { p3 = fract(p3 * 0.1031); p3 += dot(p3, p3.zyx + 31.32); return fract((p3.x + p3.y) * p3.z); }

float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash12(i), b = hash12(i + vec2(1, 0)), c = hash12(i + vec2(0, 1)), d = hash12(i + vec2(1, 1));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p, int oct) {
    float s = 0.0, a = 0.5;
    mat2 r = mat2(0.8, -0.6, 0.6, 0.8);
    for (int i = 0; i < 8; i++) {
        if (i >= oct) break;
        s += a * vnoise(p);
        p = r * p * 2.03 + 17.1;
        a *= 0.5;
    }
    return s;
}

// 3B simpleks gürültü (Ashima Arts / Stefan Gustavson, MIT lisansı)
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec4 permute(vec4 x) { return mod289(((x * 34.0) + 1.0) * x); }
vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }
float snoise(vec3 v) {
    const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);
    const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
    vec3 i = floor(v + dot(v, C.yyy));
    vec3 x0 = v - i + dot(i, C.xxx);
    vec3 g = step(x0.yzx, x0.xyz);
    vec3 l = 1.0 - g;
    vec3 i1 = min(g.xyz, l.zxy);
    vec3 i2 = max(g.xyz, l.zxy);
    vec3 x1 = x0 - i1 + C.xxx;
    vec3 x2 = x0 - i2 + C.yyy;
    vec3 x3 = x0 - D.yyy;
    i = mod289(i);
    vec4 p = permute(permute(permute(i.z + vec4(0.0, i1.z, i2.z, 1.0)) + i.y + vec4(0.0, i1.y, i2.y, 1.0))
                     + i.x + vec4(0.0, i1.x, i2.x, 1.0));
    float n_ = 0.142857142857;
    vec3 ns = n_ * D.wyz - D.xzx;
    vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
    vec4 x_ = floor(j * ns.z);
    vec4 y_ = floor(j - 7.0 * x_);
    vec4 x = x_ * ns.x + ns.yyyy;
    vec4 y = y_ * ns.x + ns.yyyy;
    vec4 h = 1.0 - abs(x) - abs(y);
    vec4 b0 = vec4(x.xy, y.xy);
    vec4 b1 = vec4(x.zw, y.zw);
    vec4 s0 = floor(b0) * 2.0 + 1.0;
    vec4 s1 = floor(b1) * 2.0 + 1.0;
    vec4 sh = -step(h, vec4(0.0));
    vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
    vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
    vec3 p0 = vec3(a0.xy, h.x);
    vec3 p1 = vec3(a0.zw, h.y);
    vec3 p2 = vec3(a1.xy, h.z);
    vec3 p3 = vec3(a1.zw, h.w);
    vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
    p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
    vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
    m = m * m;
    return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
}

float fbm3(vec3 p, int oct) {
    float s = 0.0, a = 0.5;
    for (int i = 0; i < 8; i++) {
        if (i >= oct) break;
        s += a * snoise(p);
        p = p * 2.02 + vec3(13.1, 7.7, 3.3);
        a *= 0.5;
    }
    return s;
}

// Voronoi: (en yakın uzaklık, ikinci en yakın) — çakıl ve çatlak deseni
vec2 voronoi(vec2 x) {
    vec2 n = floor(x), f = fract(x);
    float d1 = 8.0, d2 = 8.0;
    for (int j = -1; j <= 1; j++)
        for (int i = -1; i <= 1; i++) {
            vec2 g = vec2(float(i), float(j));
            vec2 o = hash22(n + g);
            vec2 r = g + o - f;
            float d = dot(r, r);
            if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) { d2 = d; }
        }
    return sqrt(vec2(d1, d2));
}
"""

PBR = r"""
// Cook-Torrance mikro yüzey BRDF. albedo doğrusal; roughness algısal (alpha = r²).
float D_GGX(float NoH, float a) {
    float a2 = a * a;
    float d = NoH * NoH * (a2 - 1.0) + 1.0;
    return a2 / (PI * d * d + 1e-7);
}
float G_SchlickGGX(float NoX, float k) { return NoX / (NoX * (1.0 - k) + k + 1e-7); }
float G_Smith(float NoV, float NoL, float rough) {
    float k = sq(rough + 1.0) / 8.0;                 // doğrudan ışık için Disney yeniden eşlemesi
    return G_SchlickGGX(NoV, k) * G_SchlickGGX(NoL, k);
}
vec3 F_Schlick(float VoH, vec3 F0) { return F0 + (1.0 - F0) * pow(1.0 - VoH, 5.0); }
vec3 F_SchlickRough(float NoV, vec3 F0, float rough) {
    return F0 + (max(vec3(1.0 - rough), F0) - F0) * pow(1.0 - NoV, 5.0);
}

vec3 brdf_direct(vec3 N, vec3 V, vec3 L, vec3 albedo, float rough, float metal, vec3 radiance) {
    vec3 H = normalize(V + L);
    float NoL = saturate(dot(N, L));
    if (NoL <= 0.0) return vec3(0.0);
    float NoV = max(dot(N, V), 1e-4);
    float NoH = saturate(dot(N, H));
    float VoH = saturate(dot(V, H));
    float a = max(rough * rough, 0.002);
    vec3 F0 = mix(vec3(0.04), albedo, metal);
    vec3 F = F_Schlick(VoH, F0);
    vec3 spec = D_GGX(NoH, a) * G_Smith(NoV, NoL, rough) * F / (4.0 * NoV * NoL + 1e-5);
    vec3 kd = (1.0 - F) * (1.0 - metal);
    return (kd * albedo / PI + spec) * radiance * NoL;
}

// Ortam ışığı: yarıküre (gök/zemin) + yansımada gökyüzü renginden yaklaşık "çevre haritası"
// küresel harmonik ışınım (shlight.py ile aynı katsayı düzeni)
uniform vec3 u_sh[9];
uniform float u_sh_on;
vec3 sh_irradiance(vec3 n) {
    return max(vec3(0.0),
          0.282095 * u_sh[0]
        + 0.488603 * (n.y * u_sh[1] + n.z * u_sh[2] + n.x * u_sh[3])
        + 1.092548 * (n.x * n.y * u_sh[4] + n.y * n.z * u_sh[5] + n.x * n.z * u_sh[7])
        + 0.315392 * (3.0 * n.z * n.z - 1.0) * u_sh[6]
        + 0.546274 * (n.x * n.x - n.y * n.y) * u_sh[8]);
}
vec3 ambient_light(vec3 N, vec3 V, vec3 albedo, float rough, float metal, float ao, vec3 sky_up, vec3 sky_down) {
    float NoV = max(dot(N, V), 1e-4);
    vec3 F0 = mix(vec3(0.04), albedo, metal);
    vec3 F = F_SchlickRough(NoV, F0, rough);
    vec3 irr = mix(sky_down, sky_up, N.y * 0.5 + 0.5);
    if (u_sh_on > 0.5) irr = sh_irradiance(N);         // yöne bağlı gökyüzü ışığı (shlight.py, SH9)
    vec3 diff = (1.0 - F) * (1.0 - metal) * albedo * irr;
    vec3 R = reflect(-V, N);
    vec3 env = mix(sky_down, sky_up * 1.4, saturate(R.y * 0.5 + 0.6));
#ifdef HAS_ENV
    // yansıma küpü: gökyüzünün gerçek rengi ve güneşin yansıması; zemin yarıküresi koyu zemin rengine yaklaşır
    vec3 envc = env_specular(R, rough, env);
    env = R.y < 0.0 ? mix(envc, sky_down, saturate(-R.y * 3.0)) : envc;
#endif
    // yaklaşık bölünmüş toplam (Karis) analitik uyumu
    vec2 ab = vec2(1.04, -1.04) * (rough * rough * 0.75 + 0.25 * rough);
    vec3 specE = env * (F * (1.0 - rough * 0.7) + ab.x * 0.02);
    return (diff + specE * mix(1.0, 0.35, rough)) * ao;
}
"""

SHADOWS = r"""
#ifndef CASCADES
#define CASCADES 3
#endif
uniform sampler2DShadow u_shadow;                 // kademeler yan yana tek atlasta (x: [c/C, (c+1)/C])
uniform mat4 u_shadow_mats[CASCADES];
uniform float u_cascade_splits[CASCADES];
uniform float u_shadow_texel;
uniform float u_shadow_on;

const vec2 POISSON[12] = vec2[](
    vec2(-0.326, -0.406), vec2(-0.840, -0.074), vec2(-0.696, 0.457), vec2(-0.203, 0.621),
    vec2(0.962, -0.195), vec2(0.473, -0.480), vec2(0.519, 0.767), vec2(0.185, -0.893),
    vec2(0.507, 0.064), vec2(0.896, 0.412), vec2(-0.322, -0.933), vec2(-0.792, -0.598));

float shadow_cascade(int c, vec3 wpos, vec3 N, float NoL, float rot) {
    vec3 offs = N * (0.02 + 0.06 * (1.0 - NoL)) * float(c + 1);     // normal kaydırma: gölge sivilcesini önler
    vec4 p = u_shadow_mats[c] * vec4(wpos + offs, 1.0);
    vec3 s = p.xyz / p.w * 0.5 + 0.5;
    if (s.x < 0.0 || s.x > 1.0 || s.y < 0.0 || s.y > 1.0 || s.z > 1.0) return 1.0;
    float bias = 0.0007 * float(c + 1);
    float r = u_shadow_texel * float(CASCADES) * (1.6 + float(c) * 0.6);
    float sum = 0.0;
    mat2 R = mat2(cos(rot), -sin(rot), sin(rot), cos(rot));       // piksele göre döndürülmüş Poisson: bantlanma yok
    for (int i = 0; i < 12; i++) {
        vec2 o = R * POISSON[i] * r;
        vec2 uv = clamp(s.xy + o, vec2(0.0005), vec2(0.9995));
        sum += texture(u_shadow, vec3((uv.x + float(c)) / float(CASCADES), uv.y, s.z - bias));
    }
    return sum / 12.0;
}

float shadow_factor(vec3 wpos, vec3 N, float view_depth, float NoL) {
    if (u_shadow_on < 0.5) return 1.0;
    float rot = hash12(gl_FragCoord.xy) * TAU;
    for (int c = 0; c < CASCADES; c++) {
        if (view_depth < u_cascade_splits[c]) {
            float s = shadow_cascade(c, wpos, N, NoL, rot);
            // kademe sınırında yumuşak geçiş
            float edge = u_cascade_splits[c] * 0.88;
            if (c + 1 < CASCADES && view_depth > edge) {
                float s2 = shadow_cascade(c + 1, wpos, N, NoL, rot);
                s = mix(s, s2, saturate((view_depth - edge) / (u_cascade_splits[c] - edge)));
            }
            return s;
        }
    }
    return 1.0;
}
"""

ATMOSPHERE = r"""
// Mars gökyüzü (yaklaşık): ince CO2 atmosferinde Rayleigh saçılması zayıftır; gökyüzünün rengini havada asılı
// ~1,5 µm toz parçacıklarının Mie saçılması belirler: gündüz karamel/somon rengi, güneşin çevresi ise toz
// parçacıklarının ileri saçılımı yüzünden mavimsidir — gün batımında belirgin (NASA/JPL, Curiosity ve Viking gözlemleri).
vec3 mars_sky(vec3 dir, vec3 sun, float day, float dust) {
    float mu = dot(dir, sun);
    float h = max(dir.y, 0.0);
    vec3 zenith = mix(vec3(0.020, 0.018, 0.028), vec3(0.30, 0.17, 0.10), day);
    vec3 horizon = mix(vec3(0.05, 0.035, 0.035), vec3(0.72, 0.45, 0.28), day);
    vec3 col = mix(horizon, zenith, pow(h, 0.45));
    // ileri saçılma halesi (mavi): Henyey-Greenstein g≈0.75
    float g = 0.76;
    float hg = (1.0 - g * g) / pow(1.0 + g * g - 2.0 * g * mu, 1.5) / (4.0 * PI);
    float low = saturate(1.0 - sun.y * 2.2);                    // alçak güneşte belirgin
    col += vec3(0.32, 0.50, 0.85) * hg * (0.35 + 1.6 * low) * saturate(sun.y + 0.12) * (1.0 - 0.5 * dust);
    // geniş sarımsı aydınlanma
    col += vec3(1.0, 0.7, 0.45) * pow(saturate(mu), 6.0) * 0.25 * day;
    // toz fırtınası: renk solar, kahverengileşir
    col = mix(col, vec3(0.55, 0.40, 0.30) * (0.25 + 0.75 * day), dust * 0.6);
    // ufkun altı: zemin yansıması
    if (dir.y < 0.0) col = mix(col, horizon * 0.55, saturate(-dir.y * 6.0));
    return col * 1.05;
}

// Gezegene göre gökyüzü (sky.py PROFILES): havasız (Ay, Kallisto) siyah; Venüs bulut katmanı kalın, sarımsı ve
// yönsüz (güneş diski seçilmez). Mars rengi gerçek gözlem tonlarıdır; diğerleri renk çarpanıyla türetilir.
vec3 planet_sky(vec3 dir, vec3 sun, float day, float dust) {
    float a = u_atmo.w;
    if (a <= 0.001) return vec3(0.0);
    vec3 m = mars_sky(dir, sun, day, dust) * u_atmo.rgb;
    if (a > 1.0) {                                               // kalın bulut: yönsüz, ufka doğru aydınlık
        float h = max(dir.y, 0.0);
        vec3 diffuse = u_atmo.rgb * (0.30 + 0.25 * (1.0 - h)) * (0.06 + 0.94 * day);
        m = mix(m, diffuse, saturate(a - 1.0));
    }
    return m * min(a, 1.0);
}

// Hava perspektifi: uzaklıkla toz pusu (yükseklikle incelen yoğunluk)
vec3 aerial(vec3 col, vec3 wpos, vec3 cam, vec3 sun, float day, float dust) {
    vec3 d = wpos - cam;
    float dist = length(d);
    vec3 dir = d / max(dist, 1e-3);
    // Mars'ta açık havada görüş onlarca km'dir; toz arttıkça hızla düşer (gerçek: tau 0,3–0,6 normal, fırtınada >2)
    float dens = (0.0011 + 0.012 * dust) * exp(-max(wpos.y, 0.0) * 0.012) * u_atmo.w;   // havasızda pus yok
    float f = 1.0 - exp(-dist * dens);
    vec3 haze = planet_sky(normalize(vec3(dir.x, 0.04, dir.z)), sun, day, dust) * 0.8;
    return mix(col, haze, saturate(f));
}
"""

TONEMAP = r"""
// ACES film eğrisi (Narkowicz uyarlaması) + sRGB
vec3 aces(vec3 x) {
    const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
    return saturate3((x * (a * x + b)) / (x * (c * x + d) + e));
}
vec3 tonemap(vec3 hdr, float exposure) { return linear_to_srgb(aces(hdr * exposure)); }
"""

NORMALS = r"""
vec3 unpack_normal(vec3 t) { return normalize(t * 2.0 - 1.0); }
mat3 tbn(vec3 N, vec3 T, float sign) {
    T = normalize(T - N * dot(N, T));
    vec3 B = cross(N, T) * sign;
    return mat3(T, B, N);
}
// Türev tabanlı TBN (teğet verisi yokken; arazi ve prosedürel yüzeyler için)
mat3 cotangent_frame(vec3 N, vec3 p, vec2 uv) {
    vec3 dp1 = dFdx(p), dp2 = dFdy(p);
    vec2 duv1 = dFdx(uv), duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N), dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float invmax = inversesqrt(max(dot(T, T), dot(B, B)) + 1e-12);
    return mat3(T * invmax, B * invmax, N);
}
// Üç düzlemli ağırlıklar (dik yamaçlarda doku esnemesini önler)
vec3 triplanar_w(vec3 N, float k) {
    vec3 w = pow(abs(N), vec3(k));
    return w / (w.x + w.y + w.z + 1e-5);
}
"""

ENVMAP = r"""
// Gökyüzü yansıma küpü (envprobe.py): pürüzlülüğe göre mip seviyesi (pürüzlü yüzey bulanık yansıtır)
uniform samplerCube u_env;
uniform float u_env_on;
uniform float u_env_mips;
vec3 env_specular(vec3 R, float rough, vec3 fallback) {
    if (u_env_on < 0.5) return fallback;
    return textureLod(u_env, R, rough * u_env_mips).rgb;
}
vec3 env_diffuse(vec3 N, vec3 fallback) {
    if (u_env_on < 0.5) return fallback;
    return textureLod(u_env, N, u_env_mips).rgb;
}
"""

# Yerel ışıklar: en çok 16 nokta ışık (yarıçapla yumuşak biten ters-kare zayıflama) + 4 spot (fener, far).
# Spot: iç/dış koni kosinüsleri arasında yumuşak geçiş; ışık "çerezi" yerine merkezden kenara hafif halka deseni
# (gerçek LED fenerlerin yansıtıcı izine benzer). Spotlar gölge düşürmez (gölge atlası yalnız güneş için).
LIGHTS = r"""
uniform int u_nlights;
uniform vec3 u_lpos[16];
uniform vec3 u_lcol[16];
uniform float u_lrad[16];
uniform int u_nspots;
uniform vec3 u_spos[4];
uniform vec3 u_sdir[4];
uniform vec3 u_scol[4];
uniform vec3 u_scone[4];       // x: iç kosinüs, y: dış kosinüs, z: menzil (m)

vec3 local_lights(vec3 P, vec3 N, vec3 V, vec3 albedo, float rough, float metal) {
    vec3 col = vec3(0.0);
    for (int i = 0; i < 16; i++) {
        if (i >= u_nlights) break;
        vec3 d = u_lpos[i] - P;
        float dist = length(d);
        float att = sq(saturate(1.0 - sq(dist / u_lrad[i]))) / (1.0 + dist * dist);
        if (att > 0.0) col += brdf_direct(N, V, d / dist, albedo, rough, metal, u_lcol[i] * att);
    }
    for (int i = 0; i < 4; i++) {
        if (i >= u_nspots) break;
        vec3 d = u_spos[i] - P;
        float dist = length(d);
        vec3 Ld = d / max(dist, 1e-4);
        float cd = dot(-Ld, normalize(u_sdir[i]));
        float cone = smoothstep(u_scone[i].y, u_scone[i].x, cd);
        if (cone <= 0.0) continue;
        float ring = 0.85 + 0.15 * sin(acos(clamp(cd, -1.0, 1.0)) * 60.0);
        float att = sq(saturate(1.0 - sq(dist / u_scone[i].z))) / (1.0 + dist * dist * 0.5);
        col += brdf_direct(N, V, Ld, albedo, rough, metal, u_scol[i] * att * cone * ring);
    }
    return col;
}
"""

def _thermal():
    from ..thermal import IRONBOW
    return IRONBOW


LIBRARY = {"thermal": _thermal(), "lights": LIGHTS, "common": COMMON, "frame": FRAME, "noise": NOISE, "pbr": PBR, "shadows": SHADOWS,
           "atmosphere": ATMOSPHERE, "tonemap": TONEMAP, "normals": NORMALS, "envmap": ENVMAP}
