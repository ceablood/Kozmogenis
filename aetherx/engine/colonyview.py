# -*- coding: utf-8 -*-
"""
KOLONİ GÖRÜNÜMÜ (koloni ↔ GPU motoru bağlayıcısı)
colony3d.Colony3D (ızgara, yerleşim, kolonist ajanları, kamera düzeneği) oyun mantığıdır; bu sınıf her karede o
durumu okur ve GPU sahnesine yansıtır (tek yönlü). Motorun bütün geçişleri kullanılır: kademeli gölge, PBR ışık,
çevre sondası, SSAO, bloom, mercek parlaması, otomatik pozlama, bayrak kumaşı, parçacıklar, roket egzozu.
Ölçek: 1 koloni hücresi = S metre (tekdüze). GPU dünyası koloni dünyasının S katı olduğundan Colony3D'nin
izdüşümü (etiketler, seçim, yerleştirme önizlemesi) GPU görüntüsüyle birebir örtüşür.
Gezegen: sky.PROFILES (Ay/Kallisto havasız kara gök, Venüs bulut katmanı, Mars atmosferi) + zemin tonu.
"""
import math

import numpy as np

from ..core import log
from . import glmath as M
from . import models as MD
from .animation import AstronautAnimator
from .camera import Camera
from .materials import mars_library
from .particles import Particles
from .renderer import Renderer
from .resources import Resources
from .scene import Scene
from .terrain import Terrain

F32 = np.float32
S = 4.0                       # metre / hücre
JOB_ANIM = {"dig": "dig", "scan": "scan", "talk": "talk", "lift": "work", "repair": "work", "build": "work",
            "water": "scan"}
ROLE_ACCENT = {"engineer": "suit_orange", "scientist": "accent_cyan", "pilot": "rocket_red", "doctor": "hab",
               "miner": "yellow"}
ROCK_TINT = {"moon": (0.8, 0.8, 0.8), "jupiter": (0.66, 0.64, 0.62), "venus": (1.0, 0.84, 0.62)}
ANIMATED = {"pencere", "isaret", "matkap", "izleyici_panel", "izleyici_cerceve", "hangar_kapisi"}
CRATERS = ((-70.0, 55.0, 22.0, 3.0), (85.0, -40.0, 30.0, 4.0), (40.0, 95.0, 16.0, 2.0), (-95.0, -80.0, 26.0, 3.5),
           (110.0, 70.0, 18.0, 2.5))      # yalnız havasız gezegenlerde (Ay, Kallisto): görsel, yerleşim dışında


class Site:
    """Arazi için dünya bağdaştırıcısı: Terrain'in beklediği height(X, Z) ve structures (önbellek imzası)."""

    def __init__(self, world, planet):
        self.w = world
        self.planet = planet
        self.airless = planet in ("moon", "jupiter")
        self.craters = CRATERS if self.airless else ()
        hs = world.heights if world.heights is not None else np.zeros((2, 2), F32)
        self.structures = [{"key": f"koloni_{planet}", "x": round(float(hs.sum()), 3), "z": hs.shape[0], "w": S, "d": 0}]

    def height(self, X, Z):
        X, Z = np.asarray(X, F32), np.asarray(Z, F32)
        half = self.w_half()
        inner = self.w.heights_at(X / S, Z / S) * S                      # ızgara dışında kenar değeri
        out = np.maximum(np.abs(X), np.abs(Z)) - half
        fade = np.clip(1.0 - out / 24.0, 0.0, 1.0)
        rnd = (np.sin(X * 0.045 + 1.3) * np.cos(Z * 0.038 + 0.4) * 1.6 + np.sin((X + Z) * 0.11) * 0.35)
        h = inner * fade + rnd * (1.0 - fade)
        for cx, cz, r, dep in self.craters:                              # kase + kenar sırtı
            dd = np.sqrt((X - cx) ** 2 + (Z - cz) ** 2) / r
            h = h - dep * np.clip(1 - dd * dd, 0, 1) + dep * 0.4 * np.exp(-((dd - 1.0) / 0.2) ** 2)
        return h.astype(F32)

    def w_half(self):
        from ..colony3d import HALF
        return HALF * S


class ColonyView:
    def __init__(self, ctx, world, quality="high"):
        self.ctx, self.world, self.quality = ctx, world, quality
        self.planet = world.planet
        self.res = Resources(ctx)
        self.L = dict(mars_library(self.res, quality))
        if self.planet in ROCK_TINT:                          # Mars dışı: paslı kaya/toz tonu yerine gezegen tonu
            from .materials import Material
            for k in ("rock", "rock_red"):
                o = self.L[k]
                self.L[k] = Material(o.name, o.tex, ROCK_TINT[self.planet], o.rough, 0.0, uv_scale=o.uv_scale,
                                     triplanar=True, dust=0.0)
        self.r = Renderer(ctx, self.res, quality)
        self.r.env.set_planet(self.planet)
        self.site = Site(world, self.planet)
        self.terrain = Terrain(ctx, self.res, self.site, quality)
        from .sky import PROFILES
        self.terrain.tint = PROFILES[self.r.env.planet]["tint"]
        if self.terrain.tracks is not None:
            self.terrain.tracks = None                       # ayrıntılı iz penceresi oyuncu içindir; burada yok
        self.particles = Particles(ctx, self.res, quality, lambda x, z: self.terrain.height(x, z))
        self.r.extras += [self.terrain, self.particles]
        self.meteors = None
        if self.planet == "mars":                            # atmosfere giren göktaşı izi yalnız atmosferde görünür
            from .meteors import Meteors
            self.meteors = Meteors(ctx, self.res)
            self.r.extras.append(self.meteors)
        self.cam = Camera(fov=2 * math.degrees(math.atan(0.4)), near=0.2, far=1500.0)   # Colony3D: fpx = 1,25·h
        self.devils = None
        if self.planet == "mars":                            # toz şeytanları (devils.py): yalnız atmosferli Mars'ta
            from .devils import DustDevilField
            self.devils = DustDevilField(ctx, self.res, ground=self._ground)
            self.devils.enabled = quality != "low"
            self.r.extras.append(self.devils)
        from .gfxconfig import GpuGraphics
        from .profiler import Profiler
        self.gfx = GpuGraphics()
        self.prof = Profiler(ctx)
        self.profiling = False
        self.hour_override = None                            # kıyaslama/test: gök saati sabitlenir
        self.batch_info = (0, 0)
        self._batch_n = 0
        self._prev_hour = None
        self.scene = Scene()
        self.buildings = {}                                  # yerleşim kaydı id -> (düğüm, imza)
        self.windows = []
        self.agents = {}
        self._hsig = None
        self._fb = self._tex = self._depth = None
        self._size = (0, 0)
        self._blit = None
        self._foot_t = 0.0
        self.dust_level = 0.12                               # Mars: koloni sahnesinin toz fırtınası yoğunluğu
        self._build_static()
        self.sync(0.0)
        log.info("gpu", f"Koloni sahnesi kuruldu ({self.planet})")

    # ------------------------------------------------------------ kurulum
    def _ground(self, x, z):
        return float(self.terrain.height(x, z))

    def _build_static(self):
        from ..colony3d import HALF
        res, L, root = self.res, self.L, self.scene.root
        # fırlatma rampası + roket (ızgaranın dışında, kuzeydoğu)
        px, pz = (HALF + 9.0) * S, -(HALF - 2.0) * S
        gy = self._ground(px, pz)
        MD.instantiate(MD.launch_pad(7.0), res, L, root, (px, gy, pz))
        self.rocket = MD.instantiate(MD.rocket(), res, L, root, (px - 1.0, gy + 0.35, pz))
        self.pad_xyz = (px - 1.0, gy + 0.35, pz)
        MD.instantiate(MD.comms_tower(12.0), res, L, root, ((HALF + 3.0) * S, self._ground((HALF + 3.0) * S, 6.0), 6.0))
        from .cloth import Flag
        fx, fz = -(HALF + 1.5) * S, (HALF - 1.0) * S
        self.flag = Flag(self, fx, fz, 6.0, 1.2)
        # devriye gezgini (rover): koloni çevresinde dairesel yol; tekerlek dönüşü + toz izi (Venüs'te yüzen habitat: yok)
        self.rover = self.rover_anim = None
        if self.planet != "venus":
            from .animation import RoverAnimator
            self.rover = MD.instantiate(MD.rover(), res, L, root)
            self.rover_anim = RoverAnimator(self.rover)
            self.rover_a = 0.3
        # kayalar (örnekli, ızgara dışı)
        variants = MD.rock_variants()
        meshes = [res.mesh(k, b) for k, b in variants]
        groups = [[] for _ in meshes]
        rng = np.random.default_rng(sum(map(ord, self.planet)))
        lim = HALF * S + 3.0
        n = {"low": 120, "medium": 260, "high": 420, "ultra": 700}.get(self.quality, 420)
        for k in range(n):
            x, z = rng.uniform(-150, 150, 2)
            if max(abs(x), abs(z)) < lim:
                continue
            s_ = rng.uniform(0.25, 1.6) * (1.6 if rng.random() < 0.08 else 1.0)
            groups[k % len(meshes)].append(M.translate(x, self._ground(x, z) - 0.1 * s_, z) @ M.rotate_y(rng.uniform(0, 6.28))
                                           @ M.scale(s_, s_ * rng.uniform(0.6, 0.95), s_ * 0.9))
        from .scene import InstancedRenderer, Node
        from . import lodgen
        for (key, build), mesh, mats in zip(variants, meshes, groups):
            if mats:
                lods = [(d, res.mesh(f"{key}_lod{i}", (lambda dd=dd: dd))) for i, (d, dd) in
                        enumerate(lodgen.make_lods(build(), (0.4, 0.12), (35.0, 90.0)))]
                root.add(Node("kayalar")).attach(InstancedRenderer(mesh, L["rock"], np.array(mats), max_dist=300, lods=lods))
        # durağan süslemeler (rampa, kule, bayrak direği) tek seferde birleştirilir: çizim çağrısı azalır
        from .batching import batch
        keep = {id(n) for n in self.rocket.walk()}
        self.batch_info = batch(self.scene, res, res.mesh_data,
                                lambda node, comp: id(node) not in keep and not comp.material.transparent
                                and node.name not in ANIMATED and not node.name.startswith("bayrak"), tag="_dekor")

    def _batch_building(self, node):
        """Tamamlanan yapının parçalarını malzemeye göre birleştir (habitat ~60 parça -> ~10 çağrı). Pencereler (gece
        yanar), saydamlar ve hareketli parçalar ayrı kalır. Dönüş: sahnedeki grup düğümü (söküm için)."""
        from .batching import batch
        from .scene import Node
        tmp = Scene()
        self.scene.root.remove(node)
        tmp.root.add(node)
        self._batch_n += 1
        made, merged = batch(tmp, self.res, self.res.mesh_data,
                             lambda n, c: not c.material.transparent and n.name not in ANIMATED, cell=1e6,
                             tag=f"_y{self._batch_n}")
        group = Node("yapı_grubu")
        for ch in list(tmp.root.children):
            group.add(ch)
        group.tag = node.tag
        self.scene.root.add(group)
        b0, b1 = self.batch_info
        self.batch_info = (b0 + made, b1 + merged)
        return group

    def _sync_heights(self):
        """Bina temelleri düzleştirilince ızgara yükseklikleri değişir: yalnız o pencere yeniden yazılır."""
        hs = self.world.heights
        sig = None if hs is None else hash(hs.tobytes())
        if sig == self._hsig or hs is None:
            return
        self._hsig = sig
        self.terrain.refresh_region(self.site.height, -self.site.w_half() - 4, self.site.w_half() + 4)

    def _sync_buildings(self):
        from ..colony3d import HALF, FOOT
        lay = self.world.layout()
        seen = set()
        for e in lay:
            eid = id(e)
            seen.add(eid)
            fw, fd = FOOT[e["key"]]
            rw, rd = self.world.foot(e["key"], e["rot"])
            cx, cz = (e["gx"] - HALF + rw / 2) * S, (e["gz"] - HALF + rd / 2) * S
            sig = (e["key"], e["gx"], e["gz"], e["rot"])
            cur = self.buildings.get(eid)
            if cur is None or cur[1] != sig:
                if cur is not None:
                    self.scene.root.remove(cur[0])
                mk = MD.COLONY_MODELS[e["key"]](fw * S, fd * S)
                y = float(e.get("pad", 0.0)) * S
                node = MD.instantiate(mk, self.res, self.L, self.scene.root, (cx, y, cz), -e["rot"] * math.pi / 2,
                                      prefix=e["key"] + "_")
                node.tag = e["key"]
                wins = [c for n in node.walk() for c in n.components if n.name == "pencere" and hasattr(c, "material")]
                self.buildings[eid] = (node, sig, wins)
                cur = self.buildings[eid]
            prog = float(e.get("prog", 1.0))
            node = cur[0]
            if prog >= 1.0:
                if len(cur) < 4:                                  # tamamlandı: bir kez birleştir
                    node.set_scale((1.0, 1.0, 1.0))
                    node = self._batch_building(node)
                    self.buildings[eid] = (node, sig, cur[2], True)
                continue
            node.visible = prog >= 0.2                           # plan aşaması: yalnız Colony3D'nin hayaleti
            node.set_scale((1.0, max(0.05, (prog - 0.2) / 0.8), 1.0))   # yapım: aşağıdan yukarı yükselir
        for eid in [i for i in self.buildings if i not in seen]:
            self.scene.root.remove(self.buildings.pop(eid)[0])
        self.windows = [c for v in self.buildings.values() for c in v[2]]

    def _sync_agents(self, dt):
        res, L, root = self.res, self.L, self.scene.root
        live = set()
        for a in self.world.agents:
            live.add(id(a))
            pair = self.agents.get(id(a))
            if pair is None:
                node = MD.instantiate(MD.astronaut(ROLE_ACCENT.get(a.role, "suit_orange")), res, L, root)
                pair = self.agents[id(a)] = (node, AstronautAnimator(node))
            node, anim = pair
            node.visible = not a.hidden
            if a.hidden:
                continue
            x, z = a.x * S, a.z * S
            node.set_pos(x, self._ground(x, z), z)
            node.set_yaw(a.heading)
            st = a.state
            if st in ("walk", "carry", "walk_home"):
                anim.set_state("walk")
            elif st == "work":
                anim.set_state(JOB_ANIM.get(a.job, "work"))
            else:
                anim.set_state("idle")
            anim.update(dt, 1.4 if st in ("walk", "carry", "walk_home") else 0.0)
            if st == "work" and a.job in ("repair", "build") and np.random.random() < dt * 3:
                self.particles.sparks_at(np.array((x + math.sin(a.heading) * 0.5, self._ground(x, z) + 1.0,
                                                   z + math.cos(a.heading) * 0.5), F32), 5)
            if st in ("walk", "carry") and self.planet != "venus" and np.random.random() < dt * 2.5:
                self.particles.footstep(np.array((x, self._ground(x, z) + 0.05, z), F32))
        for k in [k for k in self.agents if k not in live]:
            root.remove(self.agents.pop(k)[0])

    # ------------------------------------------------------------ eşitleme
    def sync(self, dt):
        w = self.world
        hour = w.hour() if getattr(w, "game", None) is not None else 10.0
        if self.hour_override is not None:
            hour = self.hour_override
        env = self.r.env
        env.update(hour, self.dust_level if self.planet == "mars" else 0.0, dt)
        self._sync_heights()
        self._sync_buildings()
        self._sync_agents(dt)
        lit = env.day < 0.35
        for c in self.windows:
            c.material = self.L["window_lit"] if lit else self.L["window"]
        # kamera: Colony3D düzeneği × S
        ty = w.height(w.cam.tx, w.cam.tz)
        eye, f, _r, _u = w.cam.basis(ty)
        self.cam.pos = np.asarray(eye, F32) * S
        self.cam.target = self.cam.pos + np.asarray(f, F32) * 10.0
        self.cam.far = 1500.0
        self.cam.update(dt)
        self._drive(dt)
        wind = np.zeros(3, F32) if self.site.airless else np.array((2.5, 0.0, 1.0), F32)
        self.particles.wind = wind * 0.35
        self.particles.update(dt, self.cam.pos)
        if self.meteors is not None:
            self.meteors.update(dt, env)
        gh = 0.0 if self._prev_hour is None else (env.hour - self._prev_hour) % 24.0
        self._prev_hour = env.hour
        if self.devils is not None:                          # öğle saatlerinde, toza bağlı olasılıkla doğar
            self.devils.update(dt, gh if gh < 6.0 else 0.0, env.hour, 60.0, self.dust_level, wind,
                               (float(self.cam.pos[0]), float(self.cam.pos[2])), self.particles, self.terrain)
        self.flag.update(dt, wind, self.cam.pos)              # havasızda kumaş yalnız yerçekimiyle asılı kalır

    def _drive(self, dt, v=2.2):
        """Gezgin, ızgaranın 3 hücre dışından geçen R yarıçaplı çemberde v m/s ile döner (görsel devriye)."""
        if self.rover is None:
            return
        R = self.site.w_half() + 3.0 * S
        self.rover_a = (self.rover_a + v / R * dt) % math.tau
        a = self.rover_a
        x, z = math.cos(a) * R, math.sin(a) * R
        head = math.atan2(-math.sin(a), math.cos(a))           # teğet yön (saat yönünün tersi)
        y0 = self._ground(x, z)
        fx, fz = math.sin(head), math.cos(head)
        pitch = math.atan2(self._ground(x + fx * 1.5, z + fz * 1.5) - self._ground(x - fx * 1.5, z - fz * 1.5), 3.0)
        self.rover.set_pos(x, y0, z)
        self.rover.set_rot(M.quat_mul(M.quat_axis((0, 1, 0), head), M.quat_axis((1, 0, 0), -pitch)))
        self.rover_anim.update(dt, v, 0.0)
        if dt > 0:                                           # havasızda toz balistik uçar; yine de kalkar
            back = np.array((x - fx * 2.0, y0 + 0.3, z - fz * 2.0), F32)
            self.particles.dust_trail(back, np.array((fx, 0.0, fz), F32) * v, 0.5)

    # ------------------------------------------------------------ çizim
    def _ensure(self, size):
        if self._size == size and self._fb is not None:
            return
        for o in (self._fb, self._tex):
            if o is not None:
                o.release()
        self._tex = self.ctx.texture(size, 4)
        self._fb = self.ctx.framebuffer(color_attachments=[self._tex])
        self._size = size

    def set_profiling(self, on):
        self.profiling = bool(on)
        self.prof.cpu.clear()
        self.prof.gpu.clear()
        self.prof.frames.clear()

    def render(self, target_fb, size):
        """Doğrudan hedefe (test, kıyaslama)."""
        self._last_fb, self._last_size = target_fb, size
        self.gfx.apply(self)
        self.r.prof = self.prof if self.profiling else None
        if not self.profiling:
            return self.r.render(self.scene, self.cam, target_fb, size)
        self.prof.frame()
        with self.prof.section("kare"):
            return self.r.render(self.scene, self.cam, target_fb, size)

    def render_into(self, scene_fb, full_size, rect):
        """Ekran dikdörtgenine çiz: ekran dışı çerçeveye çizip sahne tamponunun o bölgesine kopyala."""
        x, y, w, h = rect
        self._ensure((w, h))
        st = self.render(self._fb, (w, h))
        if self._blit is None:
            vs = "in vec2 in_pos; out vec2 v_uv; void main(){ v_uv = in_pos*0.5+0.5; gl_Position = vec4(in_pos,0,1);}"
            fs = "uniform sampler2D u_src; in vec2 v_uv; out vec4 f; void main(){ f = vec4(texture(u_src, v_uv).rgb, 1.0);}"
            self._blit = self.res.program("colony_blit", vs, fs)
            q = np.array((-1, -1, 1, -1, -1, 1, 1, 1), F32)
            self._qbuf = self.ctx.buffer(q.tobytes())
            self._qvao = self.ctx.vertex_array(self._blit.prog, [(self._qbuf, "2f", "in_pos")])
        ctx = self.ctx
        scene_fb.use()
        ctx.disable(ctx.DEPTH_TEST | ctx.BLEND)
        ctx.viewport = (0, 0, *full_size)
        scene_fb.clear(0.0, 0.0, 0.0, 1.0)
        ctx.viewport = (x, full_size[1] - (y + h), w, h)
        self._tex.use(0)
        self._blit.set("u_src", 0)
        self._qvao.render(mode=ctx.TRIANGLE_STRIP)
        ctx.viewport = (0, 0, *full_size)
        return st

    def release(self):
        try:
            for o in (self._fb, self._tex):
                if o is not None:
                    o.release()
            self.particles.release()
            if self.meteors is not None:
                self.meteors.release()
            self.flag.release()
            self.terrain.release()
            self.r.release()
            self.res.release_all()
        except Exception as ex:
            log.warn("gpu", f"koloni sahnesi bırakılırken: {ex}")
