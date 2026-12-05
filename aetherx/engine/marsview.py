# -*- coding: utf-8 -*-
"""
MARS GÖRÜNÜMÜ (oyun ↔ motor bağlayıcısı)
Oyun mantığı (mars/*: dünya, oyuncu, NPC'ler, rover, kalkış) değişmez; bu sınıf her karede o durumu okur ve
GPU sahnesine yansıtır. Oyun bu sınıfa hiçbir şey yazdırmaz (tek yönlü).
Kurulum: arazi + yapı modelleri (mars.world yerleşimi) + örnekli kayalar + tüneller + roket + rover + astronotlar.
Her kare:
  ortam (saat, toz) -> kamera (oyunun kamera düzeneğinden) -> oyuncu/NPC konum ve animasyon durumları ->
  rover konumu + süspansiyon + tekerlek dönüşü -> roket irtifası + egzoz -> parçacıklar (toz izi, ayak tozu,
  toz şeytanları) -> gece pencere ışıkları -> çizim.
HUD'un 3B etiketleri için oyunun beklediği izdüşüm demeti (`last`) aynı biçimde sağlanır.
"""
import math
import random

import numpy as np

from ..core import events, log
from . import glmath as M
from . import mesh as MS
from . import models as MD
from .animation import PIVOT, AstronautAnimator, RoverAnimator
from .ik import FootIK, HeadLook
from .camera import Camera
from .materials import mars_library
from .particles import Particles
from .physics import RaycastVehicle
from .renderer import Renderer
from .resources import Resources
from .scene import InstancedRenderer, MeshRenderer, Node, Scene
from .terrain import Terrain

F32 = np.float32
ROLE_ACCENT = {"engineer": "suit_orange", "scientist": "accent_cyan", "pilot": "rocket_red", "doctor": "hab",
               "miner": "yellow"}
ANIMATED = {"pencere", "izleyici_panel", "izleyici_cerceve", "canak", "canak_besleme", "hangar_kapisi", "isaret"}
JOB_ANIM = {"dig": "dig", "scan": "scan", "talk": "talk", "lift": "work", "repair": "work", "build": "work",
            "water": "scan", "type": "work", "carry": "walk"}


class MarsView:
    def __init__(self, ctx, explore, quality="high"):
        self.ctx = ctx
        self.ex = explore
        self.world = explore.world
        self.quality = quality
        self.res = Resources(ctx)
        self.L = mars_library(self.res, quality)
        self.r = Renderer(ctx, self.res, quality)
        self.terrain = Terrain(ctx, self.res, self.world, quality)
        self.particles = Particles(ctx, self.res, quality, lambda x, z: self.terrain.height(x, z))
        from .meteors import Meteors
        self.meteors = Meteors(ctx, self.res)
        self.meteors.on_bolide = lambda v: events.emit("sky.bolide", speed=round(v, 1))
        self._transit_prev = 0.0
        from .devils import DustDevilField
        self.devils = DustDevilField(ctx, self.res, ground=lambda x, z: float(self.terrain.height(x, z)))
        self.devils.enabled = quality != "low"
        self.devils.on_pass = lambda d, dist: events.emit("sky.devil", dist=round(dist), height=round(d.height))
        self.r.extras += [self.terrain, self.particles, self.meteors, self.devils]
        self.cam = Camera(fov=58.0, near=0.12, far=1500.0)
        self.icam = Camera(fov=70.0, near=0.05, far=60.0)
        from .gfxconfig import GpuGraphics
        from .profiler import Profiler
        self.gfx = GpuGraphics()             # oyun, ayarlardan okuyan bir get ile değiştirir
        self.prof = Profiler(ctx)
        self.profiling = False               # konsol: prof
        self.wireframe = False               # konsol: wire
        self.hour_override = None            # konsol: time (yalnız gökyüzü/ışık)
        self.fov_override = None             # konsol: fov
        self.ev_bias = 0.0                   # konsol: ev
        self.scene = Scene()
        self.interior = None
        self._interiors = {}
        self._int_t = 0.0
        self.windows = []
        self.rng = random.Random(7)
        self._build()
        self.last = None
        self._last_fb = None
        self._last_size = (0, 0)
        self._foot_phase = 0.0
        self._devil_t = 30.0
        self._track_t = 0.0
        self._prev_hour = None
        from .frost import FrostModel
        self.frost = FrostModel(self.r.thermal) if quality != "low" else None
        from .dustcover import DustCover, PanelFarm
        self.dustcover = DustCover(PanelFarm.from_scene(self.scene, self.L["solar"],      # yalnız sabit tarla
                                                         exclude=(self.rover, getattr(self, "drone", None))))
        self._left_foot = False
        self._wheel_prev = None
        from .terramechanics import Terramechanics
        self.terra = Terramechanics(len(self.vehicle.wheels), soil_at=self._soil_at)
        self.terra.on_slip = lambda s, soil: events.emit("rover.slip", slip=round(s, 2), soil=soil)
        from .saltation import Saltation
        self.saltation = Saltation()
        from .colorimetry import WhiteBalance
        self.wb = WhiteBalance()
        from .radiation import Dosimetry
        self.dosimetry = Dosimetry()
        self.dosimetry.on_spe = lambda mgy: events.emit("radiation.spe", mgy=round(mgy, 3))
        from .comms import Comms
        self.comms = Comms()
        self.comms.on_window = lambda op: events.emit("comms.window", open=op, delay=round(self.comms.delay))
        self.comms.on_blackout = lambda on: events.emit("comms.blackout", on=on)
        from .seismic import Seismometer
        self.seismo = Seismometer()
        self.seismo.on_quake = lambda q: events.emit("seismic.quake", mag=round(q.mag, 1), dist=round(q.dist),
                                                     source=q.source, felt=q.felt, s_p=round(q.s_minus_p))
        from .recorder import Recorder
        try:
            from ..config import SAVE_DIR
            self.recorder = Recorder(str(SAVE_DIR / "kamera_yollari"))
        except Exception:
            self.recorder = Recorder()
        from .props import Props
        self.props = Props(self)
        from .cinematic import PhotoMode, colony_flyover
        self.photo = PhotoMode()
        self.flyover = None if self.ex.st.get("flyover_done") else colony_flyover(self.world)
        log.info("gpu", "Mars sahnesi kuruldu")

    @staticmethod
    def _soil_at(x, z):
        """Tekerlek altındaki toprak: koloni yolu sıkışmış, krater içleri sürüklenme kumuyla dolu, gerisi regolit."""
        from ..mars.world import CRATERS, on_road
        if on_road(x, z):
            return "yol"
        for cx, cz, r, _dep in CRATERS:
            if (x - cx) ** 2 + (z - cz) ** 2 < (0.55 * r) ** 2:
                return "kum"
        return "regolit"

    # ------------------------------------------------------------ kurulum
    def _build(self):
        w, L, res, root = self.world, self.L, self.res, self.scene.root
        for s in w.structures:
            mk = MD.STRUCTURE_MODELS[s["key"]](s)
            yaw = 0.0
            dx, dz = w.door(s)                       # hava kilidi/kapı oyunun kapı noktasına baksın
            if s["key"].startswith("hab"):
                yaw = math.atan2(-(dx - s["x"]), -(dz - s["z"])) + math.pi
            node = MD.instantiate(mk, res, L, root, (s["x"], w.h(s["x"], s["z"]), s["z"]), yaw)
            node.tag = s["key"]
        from ..mars.world import TUNNELS
        for a, b in TUNNELS:
            sa, sb = w.structure(a), w.structure(b)
            ra, rb = min(sa["w"], sa["d"]) / 2, min(sb["w"], sb["d"]) / 2
            dx, dz = sb["x"] - sa["x"], sb["z"] - sa["z"]
            Ln = math.hypot(dx, dz)
            p0 = (sa["x"] + dx / Ln * (ra - 0.4), 1.0, sa["z"] + dz / Ln * (ra - 0.4))
            p1 = (sb["x"] - dx / Ln * (rb - 0.4), 1.0, sb["z"] - dz / Ln * (rb - 0.4))
            key = f"tunnel_{a}_{b}"
            tube = res.mesh(key, lambda p0=p0, p1=p1: MS.tube([p0, ((p0[0] + p1[0]) / 2, 1.05, (p0[2] + p1[2]) / 2), p1], 0.95, 24))
            n = root.add(Node(key, (0, w.h((p0[0] + p1[0]) / 2, (p0[2] + p1[2]) / 2), 0)))
            n.attach(MeshRenderer(tube, L["hab"]))
            for t in np.linspace(0.15, 0.85, 4):
                rx, rz = p0[0] + (p1[0] - p0[0]) * t, p0[2] + (p1[2] - p0[2]) * t
                ring = res.mesh("tunnel_ring", lambda: MS.torus(1.0, 0.07, 32, 8).transform(M.rotate_x(math.pi / 2)))
                ang = math.atan2(p1[0] - p0[0], p1[2] - p0[2])
                rn = root.add(Node("halka", (rx, w.h(rx, rz) + 1.0, rz), M.quat_axis((0, 1, 0), ang)))
                rn.attach(MeshRenderer(ring, L["hab_trim"]))
        # kayalar: 6 çeşit, örnekli
        variants = MD.rock_variants()
        meshes = [res.mesh(k, b) for k, b in variants]
        groups = [[] for _ in meshes]
        rng = np.random.default_rng(5)
        for k, (x, z, s_, a, t_) in enumerate(w.rocks):
            groups[k % len(meshes)].append(M.translate(x, w.h(x, z) - 0.08 * s_, z) @ M.rotate_y(a)
                                           @ M.scale(s_ * 0.95, s_ * rng.uniform(0.65, 0.95), s_ * 0.9))
        # dağınık küçük çakıllar (görsel; çarpışmasız)
        pebbles = []
        for _ in range({"low": 400, "medium": 900, "high": 1800, "ultra": 3200}.get(self.quality, 1800)):
            x, z = rng.uniform(-95, 95, 2)
            if abs(x) < 34 and -26 < z < 24:
                continue
            s_ = rng.uniform(0.05, 0.22)
            pebbles.append(M.translate(x, w.h(x, z), z) @ M.rotate_y(rng.uniform(0, 6.28)) @ M.scale(s_, s_ * 0.7, s_))
        from . import lodgen
        for (key, build), mesh, mats in zip(variants, meshes, groups):
            if mats:
                lods = [(d, res.mesh(f"{key}_lod{i}", (lambda dd=dd: dd))) for i, (d, dd) in
                        enumerate(lodgen.make_lods(build(), (0.4, 0.12), (35.0, 90.0)))]
                root.add(Node("kayalar")).attach(InstancedRenderer(mesh, self.L["rock"], np.array(mats), max_dist=260,
                                                                   lods=lods))
        root.add(Node("çakıllar")).attach(InstancedRenderer(meshes[0], self.L["rock_red"], np.array(pebbles), shadow=False,
                                                            max_dist=70, cell=25))
        # roket
        pad = w.structure("pad")
        self.pad_xyz = (pad["x"] - 1.0, w.h(pad["x"], pad["z"]) + 0.35, pad["z"])
        self.rocket = MD.instantiate(MD.rocket(), res, L, root, self.pad_xyz)
        from .cloth import Flag
        self.flag = Flag(self, -4.5, 1.5, 6.0, 1.2)            # kontrol merkezi kapısının batısında
        from .plume import Plume
        noz = [(math.cos(i / 3 * math.tau) * 0.55, 0.4, math.sin(i / 3 * math.tau) * 0.55, 0.5) for i in range(3)]
        self.plume = Plume(self.ctx, res, noz + [(0.0, 0.25, 0.0, 0.58)])
        self.r.extras.append(self.plume)
        # rover
        self.rover = MD.instantiate(MD.rover(), res, L, root)
        self.rover_anim = RoverAnimator(self.rover)
        self.vehicle = RaycastVehicle([(-1.25, 0, -1.45), (1.25, 0, -1.45), (-1.25, 0, 0), (1.25, 0, 0), (-1.25, 0, 1.45),
                                       (1.25, 0, 1.45)])
        rv = self.ex.rover
        self.vehicle.reset(w.h(rv.x, rv.z) if rv else 0.0)
        # oyuncu ve kolonistler
        self.player = MD.instantiate(MD.astronaut("suit_orange"), res, L, root)
        self.player_anim = AstronautAnimator(self.player)
        if self.quality != "low":                            # eğimde ayak yerleştirme (ik.py)
            self.player_anim.ik = FootIK(PIVOT, self.terrain.height)
        self.npcs = {}
        col = self.ex.modules.get("npcs")
        if col is not None:
            for a in col.npcs:
                node = MD.instantiate(MD.astronaut(ROLE_ACCENT.get(a.role, "suit_orange")), res, L, root)
                an = AstronautAnimator(node)
                if self.quality != "low":
                    an.ik = FootIK(PIVOT, self.terrain.height)
                    an.look = HeadLook()
                self.npcs[a.id] = (node, an)
        # durağan yapı parçalarını malzeme+bölgeye göre birleştir (çizim çağrısı azalır); pencereler (gece değişir),
        # saydamlar ve hareketli modeller hariç
        from .batching import batch
        structure_roots = {id(n) for n in root.children if n.tag}
        static_nodes = set()
        for n in root.children:
            if id(n) in structure_roots or n.name.startswith(("tunnel_", "halka")):
                for c in n.walk():
                    static_nodes.add(id(c))
        made, merged = batch(self.scene, res, res.mesh_data,
                             lambda node, comp: id(node) in static_nodes and not comp.material.transparent
                             and node.name not in ANIMATED)
        self.batch_info = (made, merged)
        for n in root.walk():
            for c in n.components:
                if isinstance(c, MeshRenderer) and n.name == "pencere":
                    self.windows.append(c)

    # ------------------------------------------------------------ eşitleme
    def sync(self, dt):
        rl = getattr(self, "reloader", None)
        if rl is not None:                                   # konsol `reload auto`: kaydedilen gölgelendirici yenilenir
            rl.poll(dt)
        ex, w = self.ex, self.world
        hour = ex.hour() if self.hour_override is None else self.hour_override
        self.r.env.sol = ex.sol() if hasattr(ex, "sol") else None
        self.r.env.update(hour, getattr(ex, "dust_level", 0.12), dt)
        loss = self.r.env.sun_loss                       # Phobos/Deimos Güneş geçişi başladı mı
        if loss > 0.0 and self._transit_prev <= 0.0:
            who = max(self.r.env.moons.state.values(), key=lambda m: m.transit)
            events.emit("sky.transit", moon=who.name, cover=round(loss, 3))
        self._transit_prev = loss
        # kamera: fotoğraf kipi > tanıtım uçuşu > oyunun kamera düzeneği (çarpışma ve zemin denetimi orada)
        if self.recorder.playing and self.recorder.update(dt, self.cam):
            pass                                             # kayıtlı kamera yolu oynatılıyor (recorder.py)
        elif self.photo.active:
            if self.photo.hour is not None:
                self.r.env.update(self.photo.hour, getattr(ex, "dust_level", 0.12), 0.0)
            self.photo.apply(self.cam)
            self.r.exposure_ev = self.photo.exposure
            self.r.post.dof_aperture = self.photo.aperture
            self.r.post.dof_focus = self.photo.focus
        elif self.flyover is not None and not self.flyover.done:
            pos, look = self.flyover.update(dt)
            self.cam.pos, self.cam.target = pos, look
            self.cam.fov = 50.0
        else:
            if self.flyover is not None:
                self.flyover = None
                ex.st["flyover_done"] = True
            eye, f, rr, u = ex.r.cam.basis(w)
            self.cam.pos = np.asarray(eye, F32)
            self.cam.target = np.asarray(eye + f * 10.0, F32)
            self.cam.fov = self.fov_override or 58.0
            self.r.exposure_ev = self.ev_bias
            self.r.post.dof_aperture = 0.0
        self.cam.update(dt)
        lit = self.r.env.day < 0.35
        for c in self.windows:
            c.material = self.L["window_lit"] if lit else self.L["window"]
        # oyuncu
        p = ex.player
        self.player.visible = not p.hidden
        self.player.set_pos(p.x, p.y, p.z)
        self.player.set_yaw(p.heading)
        run = p.speed > 3.0
        self.player_anim.set_state("run" if run and p.state == "walk" else ("walk" if p.state == "walk" else "idle"))
        self.player_anim.update(dt, p.speed)
        if p.state == "walk" and not p.hidden:
            self._foot_phase += dt * p.speed * 0.9
            if self._foot_phase > 1.0:
                self._foot_phase = 0.0
                self.particles.footstep(np.array((p.x, p.y + 0.05, p.z), F32))
                tr = self.terrain.tracks
                if tr is not None:                          # sol/sağ bot izi, yürüme çizgisinin 11 cm yanında
                    self._left_foot = not self._left_foot
                    side = -0.11 if self._left_foot else 0.11
                    rx, rz = math.cos(p.heading), -math.sin(p.heading)
                    tr.boot(p.x + rx * side, p.z + rz * side, p.heading, self._left_foot, 1.0 if not run else 0.8)
        # kolonistler
        col = ex.modules.get("npcs")
        if col is not None:
            for a in col.npcs:
                pair = self.npcs.get(a.id)
                if pair is None:
                    continue
                node, anim = pair
                d = math.hypot(a.x - p.x, a.z - p.z)
                node.visible = not a.hidden and d < 140
                if not node.visible:
                    continue
                node.set_pos(a.x, a.y, a.z)
                node.set_yaw(a.heading)
                st = a.state
                if st == "walk":
                    anim.set_state("walk")
                elif st == "work" and a.task:
                    anim.set_state(JOB_ANIM.get(a.task[2], "work"))
                elif st == "talk":
                    anim.set_state("talk")
                if anim.look is not None:                    # konuşan/yakındaki kolonist oyuncunun kaskına bakar
                    anim.look.target = (p.x, p.y + 1.7, p.z) if (st == "talk" or d < 4.0) else None
                else:
                    anim.set_state("idle")
                if d < 60:                                   # uzaktakilerin iskeleti güncellenmez (performans)
                    anim.update(dt, 1.4 if st == "walk" else 0.0)
                if st == "work" and a.task and a.task[2] in ("repair", "build") and d < 30 and self.rng.random() < dt * 3:
                    self.particles.sparks_at(np.array((a.x + math.sin(a.heading) * 0.5, a.y + 1.0, a.z + math.cos(a.heading) * 0.5), F32), 5)
        # rover
        rv = ex.rover
        if rv is not None:
            self.vehicle.step(dt, rv.x, rv.z, rv.heading, w.h)
            q = M.quat_mul(M.quat_axis((0, 1, 0), rv.heading), M.quat_mul(M.quat_axis((1, 0, 0), -self.vehicle.pitch),
                                                                          M.quat_axis((0, 0, 1), self.vehicle.roll)))
            base_y = self.vehicle.y - self.vehicle.wheels[0].rest
            self.rover.set_pos(rv.x, base_y, rv.z)
            self.rover.set_rot(q)
            tm = self.terra
            tm.update(self.vehicle, rv.x, rv.z, rv.heading, self.vehicle.pitch, rv.v)
            # patinajda tekerlek yerden hızlı döner; gömülen tekerlek görselde toprağa iner
            self.rover_anim.update(dt, rv.v * tm.spin_factor(), rv.steer,
                                   [c - ws.sink for c, ws in zip(self.vehicle.wheel_offsets(), tm.wheels)])
            if abs(rv.v) > 0.8:
                back = np.array((rv.x - math.sin(rv.heading) * 2.0, w.h(rv.x, rv.z) + 0.3, rv.z - math.cos(rv.heading) * 2.0), F32)
                vel = np.array((math.sin(rv.heading), 0, math.cos(rv.heading)), F32) * rv.v
                self.particles.dust_trail(back, vel, min(1.6, abs(rv.v) / 4))
                tr = self.terrain.tracks
                wheels = [(rv.x + math.cos(rv.heading) * sx, rv.z - math.sin(rv.heading) * sx) for sx in (-1.25, 1.25)]
                if tr is not None and self._wheel_prev is not None:
                    for (ax, az), (bx, bz) in zip(self._wheel_prev, wheels):
                        if math.hypot(bx - ax, bz - az) < 1.5:      # ışınlanmada çizgi çekme
                            tr.wheel(ax, az, bx, bz, 0.42, min(1.0, 0.35 + tm.mean_sink() * 10.0))   # iz ∝ gömülme
                self._wheel_prev = wheels
                self._track_t += dt
                if self._track_t > 0.05:
                    self._track_t = 0.0
                    for sx in (-1.25, 1.25):
                        tx = rv.x + math.cos(rv.heading) * sx
                        tz = rv.z - math.sin(rv.heading) * sx
                        self.terrain.paint_track(tx, tz, 0.5, 0.55)
            else:
                self._wheel_prev = None
        if self.terrain.tracks is not None:
            self.terrain.tracks.recenter(p.x, p.z)
            wt0 = getattr(ex, "weather", None)
            self.terrain.tracks.weather(dt, wt0.dust if wt0 is not None else 0.0)
        self.terrain.flush()
        focus = [(p.x, p.y, p.z)] + ([(rv.x, rv.y, rv.z)] if rv is not None else [])
        self.props.update(dt, self.r.env, focus)
        # roket
        a = ex.ascent
        if a is not None:
            show = a.state in ("pre", "count") or (a.state == "flight" and a.h < 8000)
            self.rocket.visible = show
            alt = a.h if a.state == "flight" else 0.0
            self.rocket.set_pos(self.pad_xyz[0] + a.x * 0.02 * 0, self.pad_xyz[1] + alt, self.pad_xyz[2])
            self.plume.set_state((self.pad_xyz[0], self.pad_xyz[1] + alt, self.pad_xyz[2]),
                                 a.throttle if a.state == "flight" else 0.0, alt)
            if a.state == "flight":
                self.cam.add_shake(min(0.6, 30.0 / max(30.0, alt)) * dt * 6) if alt < 400 else None
                nozzle = np.array((self.pad_xyz[0], self.pad_xyz[1] + alt + 0.2, self.pad_xyz[2]), F32)
                self.particles.exhaust(nozzle, a.vh, a.throttle, self.pad_xyz[1] if alt < 40 else None)
        # toz şeytanları (devils.py): öğle saatlerinde, mevsime ve fırtınaya bağlı olasılıkla
        hour_now = self.r.env.hour
        gh = 0.0 if self._prev_hour is None else (hour_now - self._prev_hour) % 24.0
        if gh > 6.0:                                      # saat geri alındı ya da büyük sıçrama: doğum sayma
            gh = 0.0
        self._prev_hour = hour_now
        wt = getattr(ex, "weather", None)
        wind = wt.wind_vec() if wt is not None else np.array((2.0, 0.0, 1.0), F32)
        ls = self.r.env.clock.ls if self.r.env.sol is not None else 60.0
        self.devils.update(dt, gh, hour_now, ls, wt.dust if wt is not None else 0.1, wind, (p.x, p.z),
                           self.particles, self.terrain)
        if wt is not None:
            ws = wt.wind_speed * (1.0 + 0.35 * wt.gust)        # kum taşınımı: fiziksel eşik (saltation.py)
            self.saltation.update(dt, ws)
            if self.saltation.active:
                self.saltation.emit(self.particles, (p.x, p.z), wt.wind_vec(), dt, self.terrain.height)
                if self.terrain.tracks is not None:
                    self.terrain.tracks.erode(gh * 3600.0 / 60.0, self.saltation.erosion)   # oyun dakikası başına
        self.r.post.wb = self.wb.update(self.r.env, dt)        # beyaz dengesi (colorimetry.py)
        if self.r.env.sol is not None and gh > 0.0:            # dozimetre (radiation.py): oyuncu + NPC'ler
            from .radiation import NPC_INDOOR
            self.dosimetry.set_time(self.r.env.clock.dtj)
            people = {"oyuncu": 1.0 if self.interior is not None else 0.0}
            for nid in self.npcs:
                people[f"npc{nid}"] = NPC_INDOOR
            self.dosimetry.update(gh, people)
        if self.r.env.sol is not None and self.r.env.astro_on:  # Dünya bağlantısı (comms.py)
            self.comms.update(self.r.env.clock, self.r.env.astro)
        sol_now = self.r.env.sol                               # marsquake (seismic.py): S dalgası varınca
        self.seismo.update(dt, gh if sol_now is not None else 0.0, sol_now or 0, hour_now)
        if self.seismo.shake > 0.0:
            self.cam.add_shake(self.seismo.shake * dt * 2.0)
        if wt is not None:
            self.particles.wind = wt.wind_vec() * 0.35          # ince atmosfer: parçacığa etkisi düşük
            self.dustcover.update(gh, wt.tau(), self.devils.devils, wt.wind_speed * (1.0 + 0.35 * wt.gust),
                                  self.r.env.sol, round(hour_now, 1))
            self.r.env.deposit = self.dustcover.deposit
            fm = self.frost
            if fm is not None and self.r.env.sol is not None:      # fiziksel kırağı (frost.py): yüzey T < kırağı noktası
                fm.update(gh, self.r.env.sol, hour_now, wt.tau(), self.r.env.clock)
                self.terrain.frost = fm.coverage()
            else:
                self.terrain.frost = wt.frost
            if wt.dust > 0.45:                                 # fırtınada esen toz perdesi
                k = (wt.dust - 0.45) * 2.0
                n = int(6 * k * self.particles.k) + 1
                for _ in range(n):
                    off = np.array((self.rng.uniform(-30, 30), self.rng.uniform(0.2, 4.0), self.rng.uniform(-30, 30)), F32)
                    pos = self.cam.pos + off
                    pos[1] = self.terrain.height(pos[0], pos[2]) + off[1]
                    self.particles.dust.emit(1, pos, wt.wind_vec() * 0.5, 5.0, 1.5, 6.0, (0.7, 0.48, 0.32, 0.22), 4,
                                             drag=0.8, grav=0.0, spin=0.4, rng=self.particles.rng)
        self.particles.update(dt, self.cam.pos)
        self.meteors.update(dt, self.r.env)
        wind = wt.wind_vec() if wt is not None else np.array((3.0, 0.0, 1.0), F32)
        self.flag.update(dt, wind, self.cam.pos)
        self._update_spots(p, rv)

    # ------------------------------------------------------------ fenerler
    def _update_spots(self, p, rv):
        """Gece (ya da yoğun tozda) kask feneri ve rover farları. Kask feneri bakış yönünde 10° aşağı eğik; rover'ın
        iki farı 1,1 m yükseklikte, 2° aşağı. Renkler sıcak-beyaz LED (≈5000 K)."""
        env = self.r.env
        need = env.day < 0.3 or env.dust > 0.55
        self.r.spots = []
        if not need:
            return
        k = 1.0 - M.smoothstep(0.15, 0.3, env.day) if env.day < 0.3 else 0.6
        led = np.array((1.0, 0.94, 0.86), F32)
        if rv is not None and rv.occupied:
            fw = np.array((math.sin(rv.heading), -0.035, math.cos(rv.heading)), F32)
            rt = np.array((math.cos(rv.heading), 0.0, -math.sin(rv.heading)), F32)
            base = np.array((rv.x, self.vehicle.y + 0.55, rv.z), F32) + fw * 2.3
            for sx in (-0.75, 0.75):
                self.r.spots.append((base + rt * sx, fw, led * 60.0 * k, 14.0, 30.0, 45.0))
        elif not p.hidden:
            fw = np.array((math.sin(p.heading) * math.cos(0.17), -math.sin(0.17), math.cos(p.heading) * math.cos(0.17)), F32)
            head = np.array((p.x, p.y + 1.72, p.z), F32) + fw * 0.25
            self.r.spots.append((head, fw, led * 22.0 * k, 12.0, 26.0, 22.0))

    # ------------------------------------------------------------ iç mekân
    def show_interior(self, key):
        """Yapının iç mekânını gösterir (yapı paneli açıkken). Sahneler ilk istekte kurulur ve saklanır."""
        from . import interiors as IN
        if key not in IN.BUILDERS:
            self.interior = None
            return False
        sc = self._interiors.get(key)
        if sc is None:
            sc = self._interiors[key] = IN.InteriorScene(self, key, self.world.structure(key))
        self.interior = sc
        self._int_t = 0.0
        x, z, yaw = sc.it.spawn
        sc.player.set_pos(x, 0.0, z)
        sc.player.set_yaw(yaw)
        col = self.ex.modules.get("npcs")
        n = 0
        if col is not None and sc.it.kind == "hab":
            n = sum(1 for a in col.npcs if a.hidden and getattr(a, "home", None) == key)
        sc.place_sleepers(n)
        return True

    def hide_interior(self):
        self.interior = None

    def set_profiling(self, on):
        self.profiling = bool(on)
        self.prof.cpu.clear()
        self.prof.gpu.clear()
        self.prof.frames.clear()

    def render(self, target_fb, size):
        if not self.profiling:
            return self._render(target_fb, size)
        self.prof.frame()
        with self.prof.section("kare"):
            return self._render(target_fb, size)

    def _render(self, target_fb, size):
        self._last_fb, self._last_size = target_fb, size
        self.gfx.apply(self)
        self.r.wireframe = self.wireframe
        self.r.prof = self.prof if self.profiling else None
        if self.interior is not None:
            from .interiors import INDOOR_LIGHT
            sc = self.interior
            self._int_t += 1.0 / 30.0
            sc.orbit_camera(self.icam, self._int_t)
            self.icam.update(0.0)
            spots, self.r.spots = self.r.spots, []
            st = self.r.render(sc.scene, self.icam, target_fb, size, indoor=INDOOR_LIGHT[sc.it.kind])
            self.r.spots = spots
            return st
        st = self.r.render(self.scene, self.cam, target_fb, size)
        # HUD etiketleri için izdüşüm (oyunun yazılım kamerasıyla aynı biçim)
        W, H = size
        fpx = (H / 2) / math.tan(math.radians(self.cam.fov) / 2)
        fwd = self.cam.forward
        right = self.cam.right
        up = np.cross(right, fwd).astype(F32)
        self.last = (self.cam.pos.copy(), fwd, right, up, fpx, W / 2, H / 2)
        return st

    @property
    def cinematic(self):
        return self.flyover is not None and not self.flyover.done

    def focus_at_center(self):
        """Fotoğraf kipi: ekran ortasındaki nesneye odaklan — derinlik tamponundan (yapılar dahil); gökyüzüyse
        araziye ışın atılır."""
        d = None
        try:
            w, h = self.r.size
            raw = self.r.fbo.read(viewport=(w // 2, h // 2, 1, 1), attachment=-1, dtype="f4")
            z = float(np.frombuffer(raw, np.float32)[0])
            if z < 0.99999:
                n, f = self.cam.near, self.cam.far
                zn = z * 2 - 1
                d = 2 * n * f / (f + n - zn * (f - n))
        except Exception as ex:
            log.warn("gpu", f"odak derinliği okunamadı: {ex}")
        if d is None:
            from .physics import heightfield_ray
            d = heightfield_ray(self.cam.pos, self.photo.forward(), self.terrain.height, 400.0, 0.3)
        if d is not None:
            self.photo.focus = float(d)
        return d

    def save_photo(self, folder):
        fb = self._last_fb
        if fb is None:
            return None
        w, h = self._last_size
        img = np.frombuffer(fb.read(components=3), np.uint8).reshape(h, w, 3)[::-1]
        if self.photo.mastcam:                         # gezgin kamerası oranı (1:1, kenar karartma)
            s_ = min(w, h)
            x0, y0 = (w - s_) // 2, (h - s_) // 2
            img = img[y0:y0 + s_, x0:x0 + s_]
        return self.photo.save(img, (w, h), folder)

    def release(self):
        try:
            self.particles.release()
            self.meteors.release()
            self.flag.release()
            self.terrain.release()
            self.r.release()
            self.res.release_all()
        except Exception as ex:
            log.warn("gpu", f"Mars sahnesi bırakılırken: {ex}")
