# -*- coding: utf-8 -*-
"""
GÖKTAŞLARI (meteor izleri ve bolidler)
Gece gökyüzünde kısa ışık izleri. Hız ve parlaklık dağılımı GERÇEK veriden kurulur:
  * NASA/JPL CNEOS Fireball API kayıtları (oyunda nova_ai/data/nasa_snapshot.json; canlı veri gelirse o) Dünya
    atmosferinde ölçülmüş bolidlerdir. Mars'a taşırken yörüngesel fizik kullanılır:
        v_sonsuz = √(v_Dünya² − 11,19²)       (Dünya'nın kurtulma hızı çıkarılır: gezegen-dışı hız)
        v_Mars   = √(v_sonsuz² + 5,03²)       (Mars'ın kurtulma hızı eklenir)
    Böylece Mars'taki giriş hızları Dünya'dakinden düşük çıkar (gerçekte de öyledir).
  * Enerji dağılımı (×10¹⁰ J) parlaklık sıralaması için kullanılır: kayıtlardaki enerjilerin logaritmasından
    örneklenir; en parlak %5 "bolid" olur (daha uzun, renkli, parçalanan iz).
  * Sıklık oyun içi bir varsayımdır: gece saatinde ortalama 6 dakikada bir sıradan meteor (Poisson süreci).
    Gerçek Mars meteor sıklığı ölçülmemiştir (Curiosity/Spirit kameralarıyla birkaç aday gözlem vardır).
Çizim: gökkubbe üzerinde (kameradan 1100 m) kameraya dönük şerit; baştan kuyruğa sönen toplamsal ışık. Dağlar ve
yapılar derinlik testiyle izi örter. Toz yoğunluğu (τ) izi soldurur.
"""
import json
import math
import os

import numpy as np

from . import glmath as M

F32 = np.float32
V_ESC_EARTH = 11.19
V_ESC_MARS = 5.03
SKY_R = 1100.0

VS = r"""
#include "common"
#include "frame"
in vec3 in_pos;        // şerit köşesi (dünya)
in vec2 in_t;          // x: iz boyunca 0 kuyruk .. 1 baş, y: enine -1..1
in vec4 in_col;        // renk + parlaklık
out vec2 v_t;
out vec4 v_col;
void main() {
    v_t = in_t;
    v_col = in_col;
    gl_Position = u_view_proj * vec4(in_pos, 1.0);
}
"""

FS = r"""
#include "common"
#include "frame"
in vec2 v_t;
in vec4 v_col;
out vec4 f_color;
void main() {
    float across = exp(-v_t.y * v_t.y * 5.0);            // enine Gauss profili
    float along = pow(v_t.x, 2.2);                       // kuyruğa doğru sönüm
    float head = smoothstep(0.92, 1.0, v_t.x) * 2.5;     // parlak baş
    float night = 1.0 - smoothstep(0.1, 0.45, u_day);
    float clear = exp(-u_dust * 2.2);
    vec3 c = v_col.rgb * v_col.a * (along + head) * across * night * clear;
    f_color = vec4(c, 1.0);
}
"""


def _snapshot_items():
    p = os.path.join(os.path.dirname(os.path.dirname(__file__)), "nova_ai", "data", "nasa_snapshot.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("fireball", {}).get("items", [])
    except (OSError, ValueError):
        return []


def mars_entry_speed(v_earth):
    """Dünya'da ölçülen giriş hızından (km/s) Mars giriş hızı (km/s); yörüngesel enerji korunumu."""
    v_inf2 = max(0.0, v_earth * v_earth - V_ESC_EARTH * V_ESC_EARTH)
    return math.sqrt(v_inf2 + V_ESC_MARS * V_ESC_MARS)


class MeteorStats:
    """Fireball kayıtlarından örnekleme tabloları (hız ve log-enerji)."""

    def __init__(self, items=None):
        items = _snapshot_items() if items is None else items
        v = [mars_entry_speed(float(i["v_kms"])) for i in items if i.get("v_kms")]
        e = [math.log10(float(i["energy_e10j"])) for i in items if i.get("energy_e10j")]
        self.speeds = np.array(v or [12.0, 15.0, 18.0], F32)
        self.log_e = np.array(e or [0.5], F32)
        self.n_records = len(items)
        self.bolide_cut = float(np.percentile(self.log_e, 95)) if len(self.log_e) > 3 else 9.0

    def sample(self, rng):
        v = float(rng.choice(self.speeds)) * rng.uniform(0.92, 1.08)
        le = float(rng.choice(self.log_e)) + rng.normal(0, 0.15)
        return v, le


class Meteor:
    __slots__ = ("start", "dir", "speed", "life", "age", "bright", "color", "bolide", "frags", "v_kms")

    def __init__(self, start, d, speed, life, bright, color, bolide):
        self.start, self.dir, self.speed, self.life = start, d, speed, life
        self.age = 0.0
        self.bright, self.color, self.bolide = bright, color, bolide
        self.frags = []


class Meteors:
    MAX = 24
    SEG = 10                       # şerit bölüm sayısı

    def __init__(self, ctx, res, stats=None, seed=7):
        self.ctx = ctx
        self.prog = res.program("meteor", VS, FS)
        self.stats = stats or MeteorStats()
        self.rng = np.random.default_rng(seed)
        self.items = []
        self.rate = 1.0 / 360.0     # gece: saniyede ortalama meteor (6 dk'da bir) — varsayım
        self.timer = float(self.rng.exponential(1.0 / self.rate))
        nverts = self.MAX * 3 * (self.SEG + 1) * 2
        self.vbo = ctx.buffer(reserve=nverts * 9 * 4, dynamic=True)
        self.vao = ctx.vertex_array(self.prog.prog, [(self.vbo, "3f 2f 4f", "in_pos", "in_t", "in_col")])
        self.n = 0
        self.seen = 0               # görülen meteor sayısı (istatistik)
        self.bolides = 0
        self.on_bolide = None       # bolid görülünce çağrılır (NOVA yorumu için)

    # ------------------------------------------------------------ üretim
    def spawn(self, bolide=None):
        rng = self.rng
        v, le = self.stats.sample(rng)
        is_bolide = (le >= self.stats.bolide_cut) if bolide is None else bolide
        # gökkubbede rastgele başlangıç (ufkun 20° üstü .. başucu), aşağı-yana doğru hareket
        az = rng.uniform(0, math.tau)
        el = math.radians(rng.uniform(25, 75))
        start = np.array((math.cos(az) * math.cos(el), math.sin(el), math.sin(az) * math.cos(el)), F32)
        side = np.cross(start, (0, 1, 0)).astype(F32)
        side /= max(1e-6, np.linalg.norm(side))
        down = np.cross(side, start).astype(F32)
        a = rng.uniform(-0.9, 0.9)
        d = M.normalize(side * math.sin(a) - down * math.cos(a) * 0.9)
        speed = v / rng.uniform(80.0, 140.0)  # açısal hız (rad/sn) = hız / uzaklık; iz ~80–140 km ötede (≈ 8–15°/sn)
        life = rng.uniform(0.5, 1.2) * (2.2 if is_bolide else 1.0)
        bright = 10 ** ((le - self.stats.log_e.mean()) * 0.35) * (6.0 if is_bolide else 1.5)
        # renk: hızlı meteorlar daha mavi-yeşil (Mg, Fe çizgileri), yavaşlar turuncu (Na) — kaba yaklaşım
        k = min(1.0, max(0.0, (v - 8.0) / 20.0))
        color = np.array((1.0 - 0.3 * k, 0.75 + 0.2 * k, 0.45 + 0.5 * k), F32)
        m = Meteor(start, d, speed, life, bright, color, is_bolide)
        m.v_kms = v
        if is_bolide:
            m.frags = [(rng.uniform(0.55, 0.85), rng.normal(0, 0.03, 3).astype(F32)) for _ in range(rng.integers(2, 5))]
            self.bolides += 1
            if self.on_bolide is not None:
                self.on_bolide(v)
        self.items.append(m)
        self.seen += 1
        return m

    def update(self, dt, env):
        night = env.day < 0.25
        if night:
            self.timer -= dt
            if self.timer <= 0:
                self.timer = float(self.rng.exponential(1.0 / self.rate))
                if len(self.items) < self.MAX:
                    self.spawn()
        for m in self.items:
            m.age += dt
        self.items = [m for m in self.items if m.age < m.life]

    # ------------------------------------------------------------ çizim
    def _ribbon(self, out, cam_pos, a, b, w, col, bright):
        """a (kuyruk) -> b (baş) arası kameraya dönük şerit; out'a üçgen köşeleri ekler."""
        seg = self.SEG
        pts = [a + (b - a) * (i / seg) for i in range(seg + 1)]
        for i in range(seg):
            p0, p1 = pts[i], pts[i + 1]
            t0, t1 = i / seg, (i + 1) / seg
            fwd = p1 - p0
            view = p0 - cam_pos
            side = np.cross(fwd, view)
            side = side / max(1e-6, np.linalg.norm(side)) * w
            q = ((p0 - side, t0, -1), (p0 + side, t0, 1), (p1 - side, t1, -1), (p1 + side, t1, 1))
            for k in (0, 2, 1, 1, 2, 3):
                p, t, s = q[k]
                out.extend((*p, t, s, *col, bright))

    def draw_transparent(self, r):
        if not self.items or r.env.day > 0.45:
            return
        cam = np.asarray(r.cam.pos, F32)
        R = min(SKY_R, r.cam.far * 0.9)                  # uzak kırpma düzleminin içinde kal
        px = R * math.radians(r.cam.fov) / max(1, r.size[1])   # bir pikselin o uzaklıktaki boyu
        verts = []
        for m in self.items:
            f = m.age / m.life
            fade = math.sin(math.pi * min(1.0, f * 1.1)) ** 0.7
            head_dir = M.normalize(m.start + m.dir * m.speed * m.age)
            tail_dir = M.normalize(m.start + m.dir * m.speed * max(0.0, m.age - 0.35 - (0.4 if m.bolide else 0.0)))
            head = cam + head_dir * R
            tail = cam + tail_dir * R
            w = px * (1.6 if not m.bolide else 3.5)
            self._ribbon(verts, cam, tail, head, w, m.color, m.bright * fade)
            for at, off in m.frags:                      # bolid parçalanması: ana izden ayrılan küçük izler
                if f > at:
                    g = (f - at) / (1 - at)
                    h2 = cam + M.normalize(head_dir + off * g) * R
                    t2 = cam + M.normalize(head_dir * 0.999 + off * g * 0.5) * R
                    self._ribbon(verts, cam, t2, h2, px * 1.2, m.color * np.array((1.0, 0.8, 0.6), F32), m.bright * 0.4 * (1 - g))
        if not verts:
            return
        data = np.array(verts, F32)
        n = len(data) // 9
        cap = self.vbo.size // 36
        n = min(n, cap)
        self.vbo.write(data[:n * 9].tobytes())
        ctx = self.ctx
        r.set_frame(self.prog)
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.ONE, ctx.ONE
        ctx.depth_mask = False
        ctx.disable(ctx.CULL_FACE)
        self.vao.render(vertices=n)
        ctx.enable(ctx.CULL_FACE)
        ctx.depth_mask = True
        ctx.disable(ctx.BLEND)

    def release(self):
        self.vao.release()
        self.vbo.release()
