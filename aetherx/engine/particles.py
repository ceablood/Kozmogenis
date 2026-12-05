# -*- coding: utf-8 -*-
"""
PARÇACIK SİSTEMLERİ
Benzetim işlemcide numpy dizileriyle (her sistem sabit kapasiteli havuz), çizim örnekli billboard ile.
Fizik: Mars yerçekimi (3,71 m/s²), hava direnci (ince atmosfer: düşük), rüzgâr alanı, zemine çarpınca durma.
Hazır yayıcılar (emitter):
  dust_trail   — rover tekerleklerinin kaldırdığı ince toz (hız ve tekerlek dönüşüyle orantılı)
  footstep     — yürürken küçük toz bulutu
  exhaust      — roket egzozu: sıcak çekirdek (toplamsal) + duman (alfa)
  dust_devil   — toz şeytanı: dönerek yükselen toz sütunu. Mars'ta gerçekten görülür; yörüngeden izleri
                 fotoğraflanmıştır (NASA/MRO HiRISE, Spirit gezgini çekimleri)
  motes        — kameranın çevresinde süzülen ince toz zerreleri
  sparks       — kaynak kıvılcımları (mühendis işi)
Atlas: 4×4 prosedürel doku (yumuşak top, gürültülü bulut, kıvılcım çizgisi, halka).
"""
import math

import numpy as np

from . import glmath as M
from .shaders import particles as PS

F32 = np.float32
GRAV = 3.71


def make_atlas(n=64, seed=9):
    """16 kare: 0-3 yumuşak top, 4-11 gürültülü bulutlar, 12-13 kıvılcım, 14 halka, 15 boş."""
    rng = np.random.default_rng(seed)
    tiles = []
    y, x = (np.mgrid[0:n, 0:n].astype(F32) + 0.5) / n * 2 - 1
    r = np.sqrt(x * x + y * y)
    for k in range(16):
        if k < 4:
            a = np.clip(1 - r, 0, 1) ** (1.5 + k * 0.5)
            rgb = np.ones((n, n, 3), F32)
        elif k < 12:
            from .texture import tile_fbm
            nz = tile_fbm(n, 3 + (k % 3), 4, rng)
            a = np.clip(1 - r, 0, 1) ** 1.2 * np.clip(nz * 1.8 - 0.35, 0, 1)
            rgb = np.repeat((0.85 + 0.15 * nz)[..., None], 3, -1)
        elif k < 14:
            a = np.clip(1 - np.abs(x) * 6, 0, 1) * np.clip(1 - np.abs(y), 0, 1) ** 0.5
            rgb = np.ones((n, n, 3), F32)
        elif k == 14:
            a = np.exp(-((r - 0.7) / 0.12) ** 2)
            rgb = np.ones((n, n, 3), F32)
        else:
            a = np.zeros((n, n), F32)
            rgb = np.ones((n, n, 3), F32)
        tiles.append(np.concatenate((rgb, a[..., None]), -1))
    rows = [np.concatenate(tiles[i * 4:(i + 1) * 4], 1) for i in range(4)]
    return np.concatenate(rows, 0)


class Pool:
    """Sabit kapasiteli parçacık havuzu."""

    def __init__(self, cap, additive=False):
        self.cap = cap
        self.additive = additive
        self.p = np.zeros((cap, 3), F32)
        self.v = np.zeros((cap, 3), F32)
        self.life = np.zeros(cap, F32)
        self.max_life = np.ones(cap, F32)
        self.size0 = np.zeros(cap, F32)
        self.size1 = np.zeros(cap, F32)
        self.col = np.zeros((cap, 4), F32)
        self.rot = np.zeros(cap, F32)
        self.spin = np.zeros(cap, F32)
        self.frame = np.zeros(cap, F32)
        self.drag = np.zeros(cap, F32)
        self.grav = np.zeros(cap, F32)
        self.alive = np.zeros(cap, bool)
        self.head = 0

    def emit(self, n, pos, vel, life, size0, size1, col, frame=4, drag=0.6, grav=1.0, spin=0.0, jitter=0.0, rng=None):
        rng = rng or np.random.default_rng()
        n = min(n, self.cap)
        idx = (self.head + np.arange(n)) % self.cap
        self.head = (self.head + n) % self.cap
        self.p[idx] = np.asarray(pos, F32) + (rng.normal(size=(n, 3)) * jitter if jitter else 0)
        self.v[idx] = vel if np.ndim(vel) == 2 else np.asarray(vel, F32)
        lf = np.asarray(life, F32)
        self.life[idx] = self.max_life[idx] = lf if lf.ndim else lf * rng.uniform(0.75, 1.25, n)
        self.size0[idx], self.size1[idx] = size0, size1
        self.col[idx] = col
        self.rot[idx] = rng.uniform(0, math.tau, n)
        self.spin[idx] = rng.uniform(-spin, spin, n) if spin else 0
        self.frame[idx] = frame if np.ndim(frame) else frame + rng.integers(0, 4, n) * (1 if frame >= 4 else 0)
        self.drag[idx], self.grav[idx] = drag, grav
        self.alive[idx] = True

    def update(self, dt, wind, ground=None):
        a = self.alive
        if not a.any():
            return
        self.life[a] -= dt
        dead = a & (self.life <= 0)
        self.alive[dead] = False
        a = self.alive
        v = self.v[a]
        v[:, 1] -= GRAV * self.grav[a] * dt
        v += (wind[None, :] - v) * (1 - np.exp(-self.drag[a] * dt))[:, None]
        self.v[a] = v
        self.p[a] += v * dt
        self.rot[a] += self.spin[a] * dt
        if ground is not None:
            p = self.p[a]
            g = ground(p[:, 0], p[:, 2])
            hit = p[:, 1] < g
            if hit.any():
                p[hit, 1] = g[hit]
                vv = self.v[a]
                vv[hit] *= np.array((0.4, 0.0, 0.4), F32)
                self.v[a] = vv
                self.p[a] = p

    def instances(self):
        a = self.alive
        if not a.any():
            return None
        t = 1 - self.life[a] / np.maximum(self.max_life[a], 1e-4)
        size = self.size0[a] + (self.size1[a] - self.size0[a]) * t
        col = self.col[a].copy()
        col[:, 3] *= np.clip(t * 6, 0, 1) * np.clip((1 - t) * 1.6, 0, 1)          # yumuşak doğuş ve sönüş
        out = np.empty((int(a.sum()), 10), F32)
        out[:, :3] = self.p[a]
        out[:, 3] = size
        out[:, 4:8] = col
        out[:, 8] = self.rot[a]
        out[:, 9] = self.frame[a]
        return out


class Particles:
    def __init__(self, ctx, res, quality="high", ground=None):
        import moderngl
        self.ctx = ctx
        self.res = res
        self.ground = ground
        k = {"low": 0.35, "medium": 0.6, "high": 1.0, "ultra": 1.5}.get(quality, 1.0)
        self.k = self.base_k = k
        self.dust = Pool(int(2500 * k))
        self.smoke = Pool(int(1500 * k))
        self.fire = Pool(int(900 * k), additive=True)
        self.sparks = Pool(int(400 * k), additive=True)
        self.motes = Pool(int(300 * k))
        self.pools = (self.dust, self.smoke, self.motes, self.fire, self.sparks)
        self.wind = M.vec3(1.2, 0.0, 0.4)
        self.rng = np.random.default_rng(3)
        self.devils = []                     # [x, z, yön, ömür, güç]
        atlas = make_atlas()
        self.tex = ctx.texture((atlas.shape[1], atlas.shape[0]), 4, (np.clip(atlas, 0, 1) * 255).astype(np.uint8).tobytes())
        self.tex.build_mipmaps()
        self.tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.prog = res.program("particles", PS.VS, PS.FS)
        quad = np.array((-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1), F32)
        self.qbuf = ctx.buffer(quad.tobytes())
        self.ibuf = ctx.buffer(reserve=10 * 4 * 6000)
        self.vao = ctx.vertex_array(self.prog.prog, [(self.qbuf, "2f", "in_corner"),
                                                    (self.ibuf, "4f 4f 2f/i", "in_p", "in_c", "in_r")])
        self.t = 0.0
        self.mote_t = 0.0

    # ------------------------------------------------------------ yayıcılar
    def dust_trail(self, pos, vel, amount=1.0):
        n = int(self.rng.poisson(6 * amount * self.k))
        if n <= 0:
            return
        v = np.asarray(vel, F32) * 0.25 + self.rng.normal(size=(n, 3)).astype(F32) * (0.4, 0.25, 0.4) + (0, 0.9, 0)
        self.dust.emit(n, pos, v, 2.6, 0.25, 2.4, (0.74, 0.48, 0.32, 0.38), 4, drag=0.8, grav=0.12, spin=0.6, jitter=0.25,
                       rng=self.rng)

    def footstep(self, pos):
        n = max(2, int(5 * self.k))
        v = self.rng.normal(size=(n, 3)).astype(F32) * (0.35, 0.15, 0.35) + (0, 0.35, 0)
        self.dust.emit(n, pos, v, 1.3, 0.08, 0.55, (0.72, 0.47, 0.31, 0.32), 4, drag=1.2, grav=0.15, spin=0.4, jitter=0.08,
                       rng=self.rng)

    def exhaust(self, pos, up_speed, throttle, ground_y=None):
        """Roket motoru: sıcak çekirdek + duman; zemine yakınsa yanlara yayılan toz/duman bulutu."""
        if throttle <= 0:
            return
        n = int(18 * throttle * self.k) + 1
        jet = self.rng.normal(size=(n, 3)).astype(F32) * (0.8, 0.5, 0.8) + (0, -38.0 - up_speed, 0)
        self.fire.emit(n, pos, jet, 0.25, 0.9, 2.6, (5.5, 3.2, 1.4, 0.9), 0, drag=0.4, grav=0.0, jitter=0.25, rng=self.rng)
        m = int(10 * throttle * self.k) + 1
        sm = self.rng.normal(size=(m, 3)).astype(F32) * (2.0, 1.0, 2.0) + (0, -14.0, 0)
        self.smoke.emit(m, pos + np.array((0, -2.0, 0), F32), sm, 6.0, 1.5, 9.0, (0.78, 0.7, 0.62, 0.45), 4, drag=0.5,
                        grav=0.0, spin=0.3, jitter=0.6, rng=self.rng)
        if ground_y is not None and pos[1] - ground_y < 25:
            k = 1 - (pos[1] - ground_y) / 25
            q = int(16 * k * throttle * self.k)
            if q > 0:
                ang = self.rng.uniform(0, math.tau, q)
                sp = self.rng.uniform(8, 20, q)
                vv = np.stack((np.cos(ang) * sp, self.rng.uniform(0.5, 2.5, q), np.sin(ang) * sp), 1).astype(F32)
                gp = np.array((pos[0], ground_y + 0.5, pos[2]), F32)
                self.smoke.emit(q, gp, vv, 5.0, 2.0, 8.0, (0.72, 0.5, 0.34, 0.5), 4, drag=0.45, grav=0.0, spin=0.4,
                                jitter=1.0, rng=self.rng)

    def sparks_at(self, pos, n=6):
        v = self.rng.normal(size=(n, 3)).astype(F32) * (1.5, 1.2, 1.5) + (0, 1.6, 0)
        self.sparks.emit(n, pos, v, 0.6, 0.05, 0.02, (6.0, 4.0, 1.6, 1.0), 12, drag=0.3, grav=1.0, rng=self.rng)

    def spawn_devil(self, x, z, life=40.0, power=1.0):
        a = self.rng.uniform(0, math.tau)
        self.devils.append([x, z, a, life, power])

    # ------------------------------------------------------------ güncelleme
    def update(self, dt, cam_pos=None):
        self.t += dt
        for d in list(self.devils):
            x, z, a, life, pw = d
            d[0] += math.cos(a) * 1.8 * dt + self.wind[0] * dt * 0.5
            d[1] += math.sin(a) * 1.8 * dt + self.wind[2] * dt * 0.5
            d[2] += self.rng.normal() * 0.2 * dt
            d[3] -= dt
            if d[3] <= 0:
                self.devils.remove(d)
                continue
            n = int(14 * pw * self.k)
            th = self.rng.uniform(0, math.tau, n)
            h = self.rng.uniform(0, 1, n) ** 2
            rad = 0.6 + h * 3.5
            gy = float(self.ground(np.array([d[0]]), np.array([d[1]]))[0]) if self.ground else 0.0
            pos = np.stack((d[0] + np.cos(th) * rad, gy + h * 6, d[1] + np.sin(th) * rad), 1).astype(F32)
            tang = np.stack((-np.sin(th), np.zeros(n), np.cos(th)), 1).astype(F32) * (6.0 * pw)
            vel = tang + np.array((0, 3.5, 0), F32)
            for k in range(n):
                self.dust.emit(1, pos[k], vel[k], 3.5, 0.6, 3.0, (0.72, 0.5, 0.33, 0.28), 4, drag=0.25, grav=-0.15,
                               spin=1.0, rng=self.rng)
        if cam_pos is not None:                                   # kamera çevresinde ince zerreler
            self.mote_t += dt
            if self.mote_t > 0.12:
                self.mote_t = 0.0
                n = max(1, int(4 * self.k))
                off = self.rng.uniform(-12, 12, (n, 3)).astype(F32) * (1, 0.35, 1)
                self.motes.emit(n, np.asarray(cam_pos, F32) + off, self.wind * 0.6, 7.0, 0.03, 0.05,
                                (0.9, 0.7, 0.5, 0.35), 0, drag=1.0, grav=0.0, rng=self.rng)
        for p in self.pools:
            p.update(dt, self.wind, self.ground if p is not self.motes else None)

    def count(self):
        return int(sum(p.alive.sum() for p in self.pools))

    # ------------------------------------------------------------ çizim
    def draw_transparent(self, r):
        ctx = self.ctx
        p = self.prog
        r.set_frame(p)
        self.tex.use(0)
        p.set("u_tex", 0)
        ctx.enable(ctx.BLEND)
        ctx.enable(ctx.DEPTH_TEST)
        ctx.depth_mask = False
        cam = np.asarray(r.cam.pos, F32)
        for pool in self.pools:
            data = pool.instances()
            if data is None:
                continue
            if not pool.additive:                                 # alfa: uzaktan yakına
                d = np.sum((data[:, :3] - cam) ** 2, 1)
                data = data[np.argsort(-d)]
                ctx.blend_func = ctx.SRC_ALPHA, ctx.ONE_MINUS_SRC_ALPHA
            else:
                ctx.blend_func = ctx.ONE, ctx.ONE
            data = data[:6000]
            self.ibuf.write(data.tobytes())
            p.set("u_additive", 1.0 if pool.additive else 0.0)
            self.vao.render(instances=len(data))
        ctx.depth_mask = True
        ctx.disable(ctx.BLEND)

    def release(self):
        for o in (self.vao, self.qbuf, self.ibuf, self.tex):
            o.release()
