# -*- coding: utf-8 -*-
"""
TOZ ŞEYTANLARI (dust devils) — dönen, yükselen toz sütunları
Gerçek dayanak:
  * Spirit (Gusev, 2005), Curiosity ve Perseverance (Jezero) toz şeytanlarını yüzeyden filme aldı; MRO/HiRISE
    yörüngeden onlarca km'lik koyu "izler" fotoğrafladı (parlak ince toz kalkınca altta koyu yüzey açığa çıkar).
  * Jezero gözlemleri (Newman vd. 2022, Science Advances; Perseverance MEDA/Navcam): öğle saatlerinde en sık
    (yaklaşık 11:00–14:00 LTST), gün ısıtması (konveksiyon) en güçlüyken. Çaplar ~5–100+ m, görünen yükseklikler
    birkaç yüz metreye ulaşabilir; ortam rüzgârıyla birkaç m/sn hızla sürüklenir; her iki yönde de dönerler.
  * Mevsim: yerel ilkbahar–yazda (kuzey yarıkürede Ls 0–180) daha çok; küresel toz fırtınasında azalır (gün ısıtması
    düşer, atmosfer kararlılaşır).
Uygulama:
  * Doğum hızı (saatlik olasılık) = taban × öğle eğrisi (Gauss, merkez 12,5 LTST, σ 1,6 sa) × mevsim × (1 − fırtına).
  * Her şeytan: konum, sürüklenme (rüzgâr + rastgele), yarıçap, görünen yükseklik, dönüş yönü, ömür (büyüme/sönme).
  * Çizim: huni biçimli açık uçlu silindir (lathe); gölgelendirici silindirik koordinatlarda dönen fbm ile yoğunluk,
    yükseklikle ve merkez boşluğuyla (gerçek şeytanların içi görece boştur) azalır; güneşle aydınlatılan toz rengi,
    kenarda daha saydam (yol uzunluğu kısa). Alfa karışımı, derinlik yazmaz.
  * Taban: parçacık sistemine toz bulutu yayılır; arazi maskesine koyu iz yazılır (terrain.paint_devil).
Sınır: sütun tek yüzey katmanıdır (hacimsel ışın yürüyüşü değil); şeytan oyun mantığını (enerji, NPC) etkilemez.
"""
import math

import numpy as np

from . import glmath as M
from . import mesh as MS

F32 = np.float32

VS = r"""
#include "common"
#include "frame"
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
uniform mat4 u_model;
out vec3 v_local;
out vec3 v_wpos;
out vec3 v_nrm;
void main() {
    v_local = in_pos;
    vec4 w = u_model * vec4(in_pos, 1.0);
    v_wpos = w.xyz;
    v_nrm = normalize(mat3(u_model) * in_nrm);
    gl_Position = u_view_proj * w;
}
"""

FS = r"""
#include "common"
#include "frame"
#include "noise"
in vec3 v_local;
in vec3 v_wpos;
in vec3 v_nrm;
uniform float u_spin;          // açısal hız (rad/sn, işaret = dönüş yönü)
uniform float u_alpha;         // ömür boyunca büyüme/sönme × şiddet
uniform float u_seed;
uniform vec3 u_dust_col;
out vec4 f_color;
void main() {
    float h = clamp(v_local.y, 0.0, 1.0);                        // 0 taban .. 1 tepe
    vec3 V = normalize(u_cam_pos - v_wpos);
    vec3 Nn = normalize(v_nrm);
    float edge = abs(dot(Nn, V));
    float thick = pow(edge, 1.3);                                  // sütunun ortasından bakış: uzun yol
    float ang = atan(v_local.z, v_local.x);
    // dönen, yükseldikçe kıvrılan toz bantları
    float twist = ang + u_spin * u_time - h * 5.0;
    float n1 = fbm3(vec3(cos(twist) * 1.3 + u_seed, h * 7.0 - u_time * 1.6, sin(twist) * 1.3), 4);
    float n2 = fbm3(vec3(twist * 0.8, h * 18.0 - u_time * 3.0, u_seed), 3);
    float bands = smoothstep(0.3, 0.75, 0.5 + 0.5 * (n1 * 0.8 + n2 * 0.5));     // fbm3 ≈ −1..1
    // dikey profil: tabanda yoğun ve geniş toz eteği, yukarıda incelir, tepede kaybolur
    float prof = exp(-h * 2.6) * 0.85 + 0.15 * (1.0 - h);
    prof *= smoothstep(0.0, 0.12, h) * smoothstep(1.0, 0.75, h);
    float a = (0.3 + 0.7 * bands) * prof * thick * u_alpha;               // ince toz perdesi + yoğun bantlar
    if (a < 0.003) discard;
    vec3 L = normalize(u_sun_dir);
    float fwd = pow(saturate(dot(-V, L)), 4.0);                    // ince toz ileri saçar (ters ışıkta parlar)
    vec3 lit = u_sun_color * (0.22 + 0.55 * fwd) + u_sky_up * 0.9;
    vec3 col = u_dust_col * lit;
    f_color = vec4(col, saturate(a));
}
"""


def noon_curve(ltst, mu=12.5, sigma=1.6):
    """Öğle saatlerinde toz şeytanı sıklığı (0..1)."""
    return math.exp(-0.5 * ((ltst - mu) / sigma) ** 2)


def season_factor(ls):
    """Kuzey ilkbahar–yazında (Ls 0–180) daha çok: 0,5 .. 1,0."""
    return 0.75 + 0.25 * math.sin(math.radians(ls))


class Devil:
    __slots__ = ("x", "z", "vx", "vz", "radius", "height", "spin", "life", "age", "power", "seed", "told")

    def __init__(self, x, z, vx, vz, radius, height, spin, life, power, seed):
        self.x, self.z, self.vx, self.vz = x, z, vx, vz
        self.radius, self.height, self.spin = radius, height, spin
        self.life, self.age, self.power, self.seed = life, 0.0, power, seed
        self.told = False

    @property
    def fade(self):
        """Büyüme (ilk %15) ve sönme (son %25) zarfı."""
        t = self.age / max(self.life, 1e-3)
        return min(1.0, t / 0.15) * min(1.0, (1.0 - t) / 0.25)


class DustDevilField:
    BASE_RATE = 7.0        # öğle tepesinde, oyun saati başına ortalama doğum (oyun hızlandırılmış zamanda yaşar)
    MAX = 4

    def __init__(self, ctx, res, rng=None, ground=None):
        self.ctx = ctx
        self.ground = ground             # (x, z) -> zemin yüksekliği
        self.prog = res.program("dust_devil", VS, FS)
        self.mesh = res.mesh("devil_funnel", lambda: MS.lathe(
            [(1.0, 0.0), (0.9, 0.05), (0.85, 0.15), (0.95, 0.35), (1.2, 0.6), (1.6, 0.85), (2.1, 1.0)], 28))
        self.rng = rng or np.random.default_rng(23)
        self.devils = []
        self.enabled = True
        self.dust_col = (0.62, 0.42, 0.28)
        self.spawned = 0
        self.on_pass = None              # (devil, mesafe) — koloniye yakın geçişte bir kez çağrılır

    def rate(self, ltst, ls, storm_dust):
        """Oyun saati başına beklenen doğum sayısı."""
        calm = max(0.0, 1.0 - max(0.0, storm_dust - 0.3) * 2.0)
        return self.BASE_RATE * noon_curve(ltst) * season_factor(ls) * calm

    def spawn(self, around, wind, power=None):
        """around: (x, z) — şeytan 60–180 m uzakta doğar (oyuncu içinden geçmesin diye)."""
        rng = self.rng
        a = rng.uniform(0, math.tau)
        d = rng.uniform(60.0, 180.0)
        x, z = around[0] + math.cos(a) * d, around[1] + math.sin(a) * d
        pw = float(rng.uniform(0.6, 1.3) if power is None else power)
        radius = float(rng.uniform(4.0, 12.0) * pw)        # çap ~8–30 m (Jezero gözlemlerinin orta aralığı)
        height = float(rng.uniform(60.0, 220.0) * pw)
        drift = rng.normal(0.0, 1.2, 2)
        vx = float(wind[0] * 0.8 + drift[0])
        vz = float(wind[2] * 0.8 + drift[1])
        spin = float(rng.choice((-1.0, 1.0)) * rng.uniform(1.5, 3.5))
        life = float(rng.uniform(40.0, 110.0))
        dv = Devil(x, z, vx, vz, radius, height, spin, life, pw, float(rng.uniform(0, 100)))
        self.devils.append(dv)
        self.spawned += 1
        return dv

    def update(self, dt, game_hours, ltst, ls, storm_dust, wind, focus, particles=None, terrain=None):
        """dt: gerçek sn (hareket), game_hours: geçen oyun saati (doğum olasılığı)."""
        if not self.enabled:
            self.devils.clear()
            return
        lam = self.rate(ltst, ls, storm_dust) * max(0.0, game_hours)
        if len(self.devils) < self.MAX and self.rng.random() < 1.0 - math.exp(-lam):
            self.spawn(focus, wind)
        for dv in list(self.devils):
            dv.age += dt
            if dv.age >= dv.life:
                self.devils.remove(dv)
                continue
            dv.x += dv.vx * dt
            dv.z += dv.vz * dt
            # yavaş yön oynaması (gerçek şeytanlar dolambaçlı yol çizer)
            j = self.rng.normal(0.0, 0.35, 2) * dt
            dv.vx += float(j[0])
            dv.vz += float(j[1])
            f = dv.fade
            if particles is not None and f > 0.2:
                n = max(1, int(6 * dv.power * f * getattr(particles, "k", 1.0)))
                th = self.rng.uniform(0, math.tau, n)
                rr = dv.radius * self.rng.uniform(0.6, 1.4, n)
                gy = float(self.ground(dv.x, dv.z)) if self.ground else 0.0
                pos = np.stack((dv.x + np.cos(th) * rr, np.full(n, gy + 0.3), dv.z + np.sin(th) * rr), 1).astype(F32)
                tang = np.stack((-np.sin(th), np.zeros(n), np.cos(th)), 1).astype(F32) * (dv.spin * dv.radius * 0.9)
                vel = tang + np.array((dv.vx, 2.5 * dv.power, dv.vz), F32)
                for k in range(n):
                    particles.dust.emit(1, pos[k], vel[k], 3.0, 0.8, 4.5, (0.7, 0.48, 0.32, 0.3), 4, drag=0.3,
                                        grav=-0.1, spin=1.0, rng=particles.rng)
            if terrain is not None and f > 0.3:
                terrain.paint_devil(dv.x, dv.z, dv.radius * 0.9, 0.35 * f * dv.power)
            if self.on_pass is not None and focus is not None:
                d = math.hypot(dv.x - focus[0], dv.z - focus[1])
                if d < 45.0 and not dv.told:
                    dv.told = True
                    self.on_pass(dv, d)

    def draw_transparent(self, r):
        if not self.devils:
            return
        ctx = self.ctx
        p = self.prog
        r.set_frame(p)
        p.set("u_dust_col", self.dust_col)
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.SRC_ALPHA, ctx.ONE_MINUS_SRC_ALPHA
        ctx.depth_mask = False
        ctx.disable(ctx.CULL_FACE)
        cam = r.cam.pos
        for dv in sorted(self.devils, key=lambda d: -((d.x - cam[0]) ** 2 + (d.z - cam[2]) ** 2)):
            gy = float(self.ground(dv.x, dv.z)) if self.ground else 0.0
            m = M.translate(dv.x, gy, dv.z) @ M.scale(dv.radius, dv.height, dv.radius)
            p.set("u_model", m)
            p.set("u_spin", dv.spin)
            p.set("u_alpha", float(0.75 * dv.fade * min(1.2, dv.power)))
            p.set("u_seed", dv.seed)
            self.mesh.draw(p)
        ctx.enable(ctx.CULL_FACE)
        ctx.depth_mask = True
        ctx.disable(ctx.BLEND)
