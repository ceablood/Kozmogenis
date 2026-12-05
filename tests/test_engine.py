# -*- coding: utf-8 -*-
"""GPU motoru: matematik, geometri (sarım yönü), dokular; GPU testleri başsız EGL bağlamıyla (yoksa atlanır)."""
import math
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import tempfile                                  # noqa: E402
_TMP_CACHE = tempfile.mkdtemp(prefix="aetherx_cache_")
os.environ["AETHERX_CACHE"] = _TMP_CACHE         # testler oyuncunun önbelleğine yazmaz

from aetherx.engine import glmath as M          # noqa: E402
from aetherx.engine import mesh as MS           # noqa: E402
from aetherx.engine import texture as TX        # noqa: E402


def outward_ratio(d, center_fn):
    t = d.idx.reshape(-1, 3)
    a, b, c = d.pos[t[:, 0]], d.pos[t[:, 1]], d.pos[t[:, 2]]
    n = np.cross(b - a, c - a)
    cen = (a + b + c) / 3
    ok = np.linalg.norm(n, axis=1) > 1e-9
    return float((np.einsum("ij,ij->i", n, cen - center_fn(cen)) > 0)[ok].mean())


class MathTest(unittest.TestCase):
    def test_look_at_and_projection(self):
        v = M.look_at((0, 0, 5), (0, 0, 0))
        p = M.perspective(60, 1.0, 0.1, 100)
        clip = p @ v @ np.array((0, 0, 0, 1), np.float32)
        self.assertAlmostEqual(clip[0] / clip[3], 0.0, places=5)
        self.assertTrue(-1 < clip[2] / clip[3] < 1)

    def test_quat_roundtrip(self):
        q = M.quat_euler(0.7, -0.3, 0.2)
        q2 = M.mat_to_quat(M.quat_to_mat(q)[:3, :3])
        self.assertGreater(abs(float(np.dot(q, q2))), 0.9999)
        v = M.quat_rotate(M.quat_axis((0, 1, 0), math.pi / 2), np.array((1, 0, 0), np.float32))
        np.testing.assert_allclose(v, (0, 0, -1), atol=1e-5)

    def test_frustum_culls(self):
        vp = M.perspective(60, 1.0, 0.1, 100) @ M.look_at((0, 0, 0), (0, 0, -1))
        fr = M.Frustum(vp)
        self.assertTrue(fr.sphere((0, 0, -10), 1))
        self.assertFalse(fr.sphere((0, 0, 10), 1))
        self.assertFalse(fr.sphere((50, 0, -10), 1))
        self.assertTrue(fr.aabb(M.AABB((-1, -1, -11), (1, 1, -9))))

    def test_rays(self):
        self.assertAlmostEqual(M.AABB((-1, -1, -1), (1, 1, 1)).ray(np.array((0, 0, 5.0)), np.array((0, 0, -1.0))), 4.0, 5)
        self.assertAlmostEqual(M.Sphere((0, 0, 0), 1).ray(np.array((0, 0, 5.0)), np.array((0, 0, -1.0))), 4.0, 5)
        t = M.ray_triangle(np.array((0.2, 0.2, 1.0)), np.array((0, 0, -1.0)), np.array((0, 0, 0.0)),
                           np.array((1, 0, 0.0)), np.array((0, 1, 0.0)))
        self.assertAlmostEqual(t, 1.0, 5)

    def test_sun_moves(self):
        noon, night = M.sun_direction(12.0), M.sun_direction(0.0)
        self.assertGreater(noon[1], 0.5)
        self.assertLess(night[1], 0)


class MeshTest(unittest.TestCase):
    def test_all_primitives_face_outward(self):
        mean = lambda d: (lambda c: d.pos.mean(0))
        cases = {
            "box": (MS.box(1, 2, 3), None), "sphere": (MS.uv_sphere(1, 16, 8), None), "dome": (MS.dome(2), "origin"),
            "ico": (MS.icosphere(1, 2), None), "cyl": (MS.cylinder(0.5, 2), (0, 1, 0)), "capsule": (MS.capsule(), (0, 0.5, 0)),
            "rbox": (MS.rounded_box(2, 1, 1), None), "extrude": (MS.extrude([(0, 0), (1, 0), (1, 1), (0, 1)], 2), (0.5, 1, 0.5)),
            "lathe": (MS.lathe([(0, 0), (1, 0.2), (0.8, 1), (0, 1.2)]), (0, 0.6, 0)),
        }
        for name, (d, ref) in cases.items():
            if ref is None:
                fn = (lambda c, d=d: d.pos.mean(0))
            elif ref == "origin":
                fn = (lambda c: np.zeros(3, np.float32))
            else:
                fn = (lambda c, r=ref: np.array(r, np.float32))
            self.assertGreater(outward_ratio(d, fn), 0.97, name)
        tor = MS.torus(1, 0.2)
        ring = lambda c: c * np.array((1, 0, 1), np.float32) / np.linalg.norm(c * np.array((1, 0, 1)), axis=1, keepdims=True)
        self.assertGreater(outward_ratio(tor, ring), 0.97)
        tb = MS.tube([(0, 0, 0), (0, 0, 1), (0, 0, 2)], 0.3)
        self.assertGreater(outward_ratio(tb, lambda c: c * np.array((0, 0, 1), np.float32)), 0.97)

    def test_tangents_and_merge(self):
        d = MS.MeshData.merge([MS.box(), MS.icosphere(1, 1).translated(3, 0, 0)])
        d.compute_tangents()
        self.assertEqual(d.tan.shape, (d.n_verts, 4))
        np.testing.assert_allclose(np.abs(np.sum(d.tan[:, :3] * d.nrm, 1)).max(), 0, atol=1e-4)
        self.assertEqual(d.interleave().shape[1], 15)

    def test_displace_and_flat(self):
        r = MS.icosphere(1, 2).displace(0.3, 2.0, 5)
        f = r.flat()
        self.assertEqual(f.n_verts, r.n_tris * 3)


class TextureTest(unittest.TestCase):
    def test_tileable(self):
        rng = np.random.default_rng(1)
        n = TX.tile_noise(64, 8, rng)
        self.assertLess(abs(float(n[:, 0].mean() - n[:, -1].mean())), 0.08)
        for name, f in TX.GENERATORS.items():
            ts = f(n=64) if "n" in f.__code__.co_varnames else f()
            self.assertEqual(ts.albedo.shape[-1], 3, name)
            self.assertTrue(np.all((ts.orm >= 0) & (ts.orm <= 1)), name)


class GpuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.engine import context
        g = context.create_standalone_context()
        if g is None:
            raise unittest.SkipTest("OpenGL 3.3 bağlamı yok")
        cls.ctx = g.ctx

    def test_render_frame(self):
        from aetherx.engine.resources import Resources
        from aetherx.engine.renderer import Renderer
        from aetherx.engine.scene import Scene, Node, MeshRenderer
        from aetherx.engine.camera import Camera
        from aetherx.engine.materials import mars_library
        res = Resources(self.ctx)
        L = mars_library(res, "low")
        r = Renderer(self.ctx, res, "low")
        sc = Scene()
        g = res.mesh("g", lambda: MS.grid(40, 40, 8, 8))
        sc.add(Node("zemin")).attach(MeshRenderer(g, L["regolith"]))
        b = res.mesh("b", lambda: MS.box(2, 2, 2))
        sc.add(Node("kutu", (0, 1, 0))).attach(MeshRenderer(b, L["hab"]))
        sc.add(Node("uzak", (0, 1, 900))).attach(MeshRenderer(b, L["hab"]))     # görüş mesafesi dışında
        cam = Camera()
        cam.pos, cam.target = M.vec3(6, 4, 8), M.vec3(0, 1, 0)
        r.env.update(11.0, 0.1, 0.0)
        out = self.ctx.texture((320, 180), 4)
        fb = self.ctx.framebuffer(color_attachments=[out])
        st = r.render(sc, cam, fb, (320, 180))
        self.assertEqual(st["drawn"], 2)
        self.assertEqual(st["culled"], 1)
        img = np.frombuffer(fb.read(components=3), np.uint8).reshape(180, 320, 3)
        self.assertGreater(img.std(), 10)                   # boş/tek renk değil
        self.assertGreater(img[90:, :, 0].mean(), img[90:, :, 2].mean())   # zemin kırmızımsı (Mars)


if __name__ == "__main__":
    unittest.main()


class ClothTest(unittest.TestCase):
    def test_flag_geometry(self):
        from aetherx.engine.cloth import turkish_flag
        img = turkish_flag(120, ss=1)
        self.assertEqual(img.shape, (120, 180, 3))
        G = 120
        white = img[..., 1] > 0.9
        mid = white[G // 2]
        # orta satırda beyaz: hilal (dış ay sol kenarı 0,283 G'de başlar) ve yıldız (merkezi ≈ 1,254 G)
        xs = np.nonzero(mid[int(0.1 * G):])[0] + int(0.1 * G)
        self.assertAlmostEqual(xs.min() / G, 1 / 30 + 0.5 - 0.25, delta=0.02)
        self.assertTrue(white[G // 2, int(1.254 * G)])
        self.assertFalse(white[G // 2, int(0.75 * G)])            # iç ayın içi kırmızı

    def test_cloth_stable_in_wind(self):
        from aetherx.engine.cloth import Cloth
        c = Cloth(1.8, 1.2, 12, 8, pins=[j * 12 for j in range(8)] + list(range(1, 12)))
        for _ in range(120):
            c.step(1 / 60, (20.0, 0.0, 5.0))
        self.assertTrue(np.all(np.isfinite(c.pos)))
        st = np.linalg.norm(c.pos[c.cb] - c.pos[c.ca], axis=1) / c.rest_len
        self.assertLess(st.max(), 1.25)                           # kumaş aşırı uzamıyor
        self.assertGreater(np.abs(c.pos[:, 2]).max(), 0.01)       # rüzgâr gerçekten itiyor


class CacheTest(unittest.TestCase):
    def test_roundtrip_and_invalidation(self):
        from aetherx.engine.cache import DiskCache
        c = DiskCache(tempfile.mkdtemp(prefix="aetherx_c2_"))
        calls = []

        def gen(n=4):
            calls.append(n)
            return np.arange(n, dtype=np.float32)
        pack = lambda a: {"a": a}
        unpack = lambda d: d["a"]
        a = c.get_or_make("t", gen, {"n": 5}, pack, unpack)
        b = c.get_or_make("t", gen, {"n": 5}, pack, unpack)
        self.assertEqual(calls, [5])                     # ikincisi diskten
        np.testing.assert_array_equal(a, b)
        c.get_or_make("t", gen, {"n": 6}, pack, unpack)  # parametre değişti -> yeni üretim
        self.assertEqual(calls, [5, 6])
        self.assertEqual((c.hits, c.misses), (1, 2))
        self.assertEqual(c.clear(), 2)


class PlanetGpuTest(unittest.TestCase):
    def test_matches_cpu(self):
        from aetherx.engine import context
        g = context.create_standalone_context()
        if g is None:
            self.skipTest("OpenGL 3.3 bağlamı yok")
        from aetherx import space3d as S3
        from aetherx.engine.planet import PlanetRenderer
        pr = PlanetRenderer(g.ctx)
        M = S3.rot_z(-0.2) @ S3.rot_x(0.3)
        L = S3.norm3((-0.82, 0.14, 0.55))
        try:
            for key, ring in (("mars", None), ("saturn", "saturn")):
                S3.set_gpu(None)
                cpu = S3.render_body(key, 40, M, L, 1.0, 2.0, 128, ring=ring)
                S3.set_gpu(pr)
                gpu = S3.render_body(key, 40, M, L, 1.0, 2.0, 128, ring=ring)
                self.assertEqual(cpu.shape, gpu.shape)
                m = cpu[..., 3] > 250
                diff = np.abs(cpu[..., :3].astype(int) - gpu[..., :3].astype(int))[m]
                self.assertLess(diff.mean(), 6.0, key)
        finally:
            S3.set_gpu(None)
            pr.release()


class FakeExplore:
    """MarsView'in okuduğu kadar keşif ekranı (GPU testleri için)."""

    def __init__(self):
        import types
        from aetherx.mars.world import World
        from aetherx.mars.player import Player
        from aetherx.mars.render import Camera as SoftCam
        from aetherx.mars.rover import Rover
        from aetherx.mars.ascent import Ascent
        self.world = World()
        self.player = Player(self.world, 3.0, 9.0, math.pi)
        self.rover = Rover(self.world, 7.0, 9.5, -math.pi / 2)
        self.ascent = Ascent()
        self.st = {"flyover_done": True}
        self.modules = {}
        self.r = types.SimpleNamespace(cam=SoftCam())
        self.r.cam.snap(3.0, 0.0, 9.0)
        self._hour = 10.0
        self.dust_level = 0.12

    def hour(self):
        return self._hour


class Mars24Test(unittest.TestCase):
    """NASA GISS Mars24 'worked example' (2000-01-06 00:00 UTC) ve güneş geometrisi."""

    def test_giss_example(self):
        from datetime import datetime, timezone
        from aetherx.engine import mars24 as m
        jd = m.julian_date(datetime(2000, 1, 6, tzinfo=timezone.utc))
        self.assertAlmostEqual(jd, 2451549.5, places=6)
        dtj = m.dt_j2000(jd)
        self.assertAlmostEqual(dtj, 4.50074287, places=5)
        M_, _a, eoc, ls = m.orbit(dtj)
        self.assertAlmostEqual(ls, 277.18758, places=3)
        self.assertAlmostEqual(m.eot_deg(ls, eoc), -5.18774, places=3)
        self.assertAlmostEqual(m.msd_from_dtj(dtj), 44795.99977, places=3)
        self.assertAlmostEqual(m.helio_distance(M_), 1.39351, places=4)
        self.assertAlmostEqual(m.declination(ls), -25.2282, places=2)

    def test_sun_geometry(self):
        from aetherx.engine.mars24 import MarsClock
        c = MarsClock()
        for sol in (0, 150, 330, 500):
            c.at(sol, 12.0)
            alt, az = c.sun(12.0)
            self.assertAlmostEqual(alt, 90.0 - abs(c.lat - c.dec), delta=0.01)
            self.assertAlmostEqual(az, 180.0 if c.dec < c.lat else 0.0, delta=0.5)
            x, y, z = c.sun_vector(9.0)                 # sabah: güneş doğuda (+X)
            self.assertGreater(x, 0.0)
            self.assertTrue(490 < c.irradiance() < 720)
        # bir Mars yılında (668,6 sol) Ls bir tur döner
        a = c.at(10, 12.0).ls
        b = c.at(10 + 669, 12.0).ls
        self.assertLess(abs(((b - a + 180) % 360) - 180), 1.0)

    def test_weather_season(self):
        from aetherx.engine.weather import Weather
        def storms(season):
            w = Weather(seed=3)
            w.season = season
            return sum(w._pick() in ("regional", "global") for _ in range(4000))
        self.assertGreater(storms(1.0), storms(0.0) * 2)


class MoonsTest(unittest.TestCase):
    def test_overlap(self):
        from aetherx.engine.moons import disc_overlap
        self.assertEqual(disc_overlap(1, 1, 3), 0.0)
        self.assertAlmostEqual(disc_overlap(1, 0.5, 0.1), math.pi * 0.25)
        self.assertAlmostEqual(disc_overlap(1, 1, 0.0), math.pi)
        half = disc_overlap(1, 1, 1.0)                      # bilinen değer: 2π/3 − √3/2
        self.assertAlmostEqual(half, 2 * math.pi / 3 - math.sqrt(3) / 2, places=6)

    def test_phobos_rises_west(self):
        from aetherx.engine.moons import MoonSky
        ms = MoonSky()
        seen = []
        prev = None
        for i in range(0, 24 * 40):
            h = i / 40.0
            st = ms.update(0, h).state["phobos"]
            if prev is not None and prev < 0 <= st.alt:
                seen.append(("rise", st.az))
            if prev is not None and prev >= 0 > st.alt:
                seen.append(("set", st.az))
            prev = st.alt
        rises = [az for k, az in seen if k == "rise"]
        sets = [az for k, az in seen if k == "set"]
        self.assertTrue(rises and sets)
        self.assertTrue(all(180 < az < 360 for az in rises))     # batıdan doğar
        self.assertTrue(all(0 < az < 180 for az in sets))        # doğuda batar
        st = ms.update(0, 4.5).state["phobos"]
        self.assertTrue(0.15 < math.degrees(st.radius) * 2 < 0.25)  # tepe noktasına yakın ~0,2°

    def test_transit_search(self):
        from aetherx.engine.mars24 import MarsClock
        from aetherx.engine.moons import MoonSky
        ms = MoonSky()
        r = ms.next_transit(300, 0.0, MarsClock(), "phobos", sols=120)
        self.assertIsNotNone(r)
        sol, lt, dur, fr = r
        self.assertTrue(6.0 < lt < 18.0)                        # gündüz
        self.assertTrue(8.0 <= dur <= 60.0)                      # gerçek geçişler ~30–40 sn
        self.assertTrue(0.0 < fr < 0.45)                         # Phobos Güneş'i tam örtmez


class CloudsTest(unittest.TestCase):
    def test_season_and_twilight(self):
        from aetherx.engine.clouds import aphelion_belt, twilight_light
        self.assertGreater(aphelion_belt(90, 18.4), 0.6)          # günöte kuşağı: Ls 90, Jezero içinde
        self.assertLess(aphelion_belt(250, 18.4), 0.01)          # günberi: yok
        self.assertLess(aphelion_belt(90, 60.0), 0.05)           # yüksek enlem: kuşak dışı
        k, dip = twilight_light(-3.0, 28.0)
        self.assertAlmostEqual(dip, math.degrees(math.acos(3389.5 / (3389.5 + 28.0))), places=6)
        self.assertTrue(6.5 < dip < 8.0)
        self.assertGreater(k, 0.3)                                # batmış güneş yüksek bulutu aydınlatır
        self.assertEqual(twilight_light(-12.0, 28.0)[0], 0.0)


class TracksDevilsTest(unittest.TestCase):
    def test_boot_and_wheel(self):
        from aetherx.engine.tracks import TrackDetail
        tr = TrackDetail(None)
        tr.boot(1.0, 2.0, 0.0, True)
        d, g = tr.sample(1.0, 2.05)                          # burun bölgesi
        self.assertGreater(d, 0.4)
        self.assertGreater(g, 0.3)
        self.assertEqual(tr.sample(1.5, 2.0), (0.0, 0.0))    # 50 cm yanı boş
        tr.wheel(-3.0, -3.0, -3.0, 0.0, 0.4, 0.8)
        self.assertGreater(tr.sample(-3.0, -1.5)[0], 0.5)
        self.assertEqual(tr.sample(-2.5, -1.5), (0.0, 0.0))   # şerit genişliği dışında

    def test_recenter_keeps_prints(self):
        from aetherx.engine.tracks import TrackDetail
        tr = TrackDetail(None)
        tr.boot(2.0, 2.0, 0.0, False)
        before = tr.sample(2.0, 2.05)[0]
        self.assertTrue(tr.recenter(9.0, 0.0))
        self.assertAlmostEqual(tr.sample(2.0, 2.05)[0], before, places=4)   # dünya konumunda aynı iz
        tr.recenter(200.0, 0.0)                               # pencere tamamen kaydı: eski iz yok
        self.assertEqual(tr.sample(2.0, 2.05), (0.0, 0.0))

    def test_storm_fills_tracks(self):
        from aetherx.engine.tracks import TrackDetail
        tr = TrackDetail(None)
        tr.boot(0.0, 0.0, 0.0, True)
        d0 = tr.sample(0.0, 0.05)[0]
        tr.weather(1.0, 0.1)
        self.assertEqual(tr.sample(0.0, 0.05)[0], d0)        # açık havada kalır
        for _ in range(200):
            tr.weather(1.0, 0.92)
        self.assertLess(tr.sample(0.0, 0.05)[0], d0 * 0.2)

    def test_devil_rate_and_life(self):
        from aetherx.engine.devils import DustDevilField, noon_curve
        self.assertGreater(noon_curve(12.5), 0.99)
        self.assertLess(noon_curve(7.0), 0.01)

        class FakeRes:
            def program(self, *a, **k):
                return None

            def mesh(self, *a, **k):
                return None
        f = DustDevilField(None, FakeRes(), np.random.default_rng(1))
        self.assertGreater(f.rate(12.5, 90, 0.1), f.rate(8.0, 90, 0.1) * 10)
        self.assertLess(f.rate(12.5, 90, 0.95), f.rate(12.5, 90, 0.1) * 0.2)   # küresel fırtınada az
        passes = []
        f.on_pass = lambda d, dist: passes.append(dist)
        dv = f.spawn((0.0, 0.0), (0.0, 0.0, 0.0))
        dv.x, dv.z, dv.vx, dv.vz = 30.0, 0.0, 0.0, 0.0
        for _ in range(30):
            f.update(0.5, 0.0, 12.0, 90, 0.1, (0.0, 0.0, 0.0), (0.0, 0.0))
        self.assertEqual(len(passes), 1)                      # yakın geçiş bir kez bildirilir
        for _ in range(400):
            f.update(0.5, 0.0, 3.0, 90, 0.1, (0.0, 0.0, 0.0), (0.0, 0.0))
        self.assertEqual(f.devils, [])                        # ömrü dolar; gece yenisi doğmaz


class ThermalTest(unittest.TestCase):
    def test_regolith_diurnal_range(self):
        from aetherx.engine.mars24 import MarsClock
        from aetherx.engine.thermal import RegolithModel
        c = MarsClock()
        m = RegolithModel()
        self.assertTrue(0.03 < m.skin < 0.07)                    # günlük ısıl derinlik ~5 cm
        t, T = m.run(c, 140, 0.5)
        lo, hi = T.min() - 273.15, T.max() - 273.15
        self.assertTrue(-100 < lo < -70, lo)                      # şafak (REMS/MEDA aralığı)
        self.assertTrue(-40 < hi < 25, hi)                        # öğle
        self.assertTrue(4.0 < t[T.argmin()] < 7.5)                # en soğuk an güneş doğumuna yakın
        self.assertTrue(12.0 < t[T.argmax()] < 14.5)              # en sıcak an öğleden biraz sonra (ısıl gecikme)
        t2, T2 = RegolithModel(depth=0.4, layers=128).run(c, 140, 0.5)
        self.assertLess(abs(T2.max() - T.max()), 1.5)            # katman sayısına duyarsız (yakınsama)
        _t3, T3 = m.run(c, 140, 2.5)
        self.assertLess(T3.max(), T.max() - 10)                   # toz fırtınasında öğle daha serin

    def test_heat_table(self):
        from aetherx.engine.thermal import heat_for
        self.assertEqual(heat_for("rtg")[1], 900.0)
        self.assertEqual(heat_for("rover_frame"), heat_for("rover"))
        self.assertEqual(heat_for("bilinmeyen"), (0.3, 0.0))


class AstroTest(unittest.TestCase):
    def test_sun_matches_mars24(self):
        from aetherx.engine.astro import MarsSky, ecl_to_eq, helio_ecliptic, mars_frame
        from aetherx.engine.mars24 import MarsClock
        c = MarsClock()
        for sol, lt in ((0, 9.0), (170, 15.5), (400, 7.2), (600, 12.0)):
            c.at(sol, lt)
            s = MarsSky(c.lat).update(c, lt)
            self.assertAlmostEqual(s.sun_dec, c.dec, delta=0.4)          # iki bağımsız yöntem: Standish + IAU kutbu vs Mars24
            sv = s.sky_rot @ (mars_frame(s.T) @ (ecl_to_eq() @ -helio_ecliptic("mars", s.T)))
            sv = sv / np.linalg.norm(sv)
            np.testing.assert_allclose(sv, c.sun_vector(lt), atol=0.012)

    def test_earth_from_mars(self):
        from aetherx.engine.astro import MarsSky
        from aetherx.engine.mars24 import MarsClock
        c = MarsClock()
        el, mags, seps = [], [], []
        for sol in range(0, 687, 15):                             # bir Mars yılı
            c.at(sol, 20.0)
            s = MarsSky(c.lat).update(c, 20.0)
            e = s.bodies["earth"]
            el.append(e.elong)
            mags.append(e.mag)
            seps.append(s.earth_moon_sep)
            self.assertTrue(0.37 < e.dist_au < 2.68)                  # Dünya–Mars uzaklık aralığı
        self.assertLess(max(el), 48.5)                            # en büyük uzanım ~47° (iç gezegen)
        self.assertGreater(max(el), 35.0)                         # asin(1/r_Mars): 37°–46° arası
        self.assertTrue(-3.0 < min(mags) < -2.0)                  # en parlak ~ −2,5 kadir
        self.assertLess(max(seps), 0.45)                          # Dünya–Ay ayrımı en çok ~0,4°

    def test_sky_rotation_matches_local(self):
        from aetherx.engine.astro import MarsSky, local_dir, mars_frame, radec_vec, vec_radec
        from aetherx.engine.mars24 import MarsClock
        c = MarsClock().at(50, 2.0)
        s = MarsSky(c.lat).update(c, 2.0)
        R = mars_frame(s.T)
        for ra, de in ((10.0, 20.0), (200.0, -40.0), (317.0, 60.0)):
            v = R @ radec_vec(ra, de)
            mra, mde = vec_radec(v)
            _alt, _az, d = local_dir(c.lat, mde, (2.0 - 12.0) * 15.0 + s.sun_ra - mra)
            np.testing.assert_allclose(s.sky_rot @ v, d, atol=1e-4)
        P, C = s.points(night=1.0, dust=0.1)
        self.assertGreater(len(P), 10)
        self.assertTrue(np.all(P[:, 1] > -0.02))
        self.assertTrue(np.all(P[:, 3] <= 2.0 + 1e-6))            # parlama eşiğinin altında


class PanoramaTest(unittest.TestCase):
    def test_rgbe_roundtrip(self):
        from aetherx.engine.panorama import read_hdr, write_hdr
        rng = np.random.default_rng(3)
        img = (rng.random((7, 11, 3)) ** 3 * 50).astype(np.float32)
        img[0, 0] = 0.0
        p = os.path.join(tempfile.mkdtemp(), "t.hdr")
        write_hdr(p, img)
        back = read_hdr(p)
        self.assertEqual(back.shape, img.shape)
        rel = np.abs(back - img) / np.maximum(img.max(axis=-1, keepdims=True), 1e-6)
        self.assertLess(float(rel.max()), 1.0 / 128)              # RGBE: 8 bit mantis, ortak üs
        self.assertEqual(float(back[0, 0].max()), 0.0)

    def test_cube_to_equirect(self):
        from aetherx.engine.panorama import FACES, equirect_dirs, sample_cube
        n = 64
        g = (np.arange(n) + 0.5) / n * 2 - 1
        xs, ys = np.meshgrid(g, -g)                                # satır 0 = üst (y = +1)
        faces = []
        for fwd, up in FACES:
            f, u = np.array(fwd, np.float32), np.array(up, np.float32)
            r = np.cross(f, u)
            d = f + xs[..., None] * r + ys[..., None] * u
            d /= np.linalg.norm(d, axis=-1, keepdims=True)
            faces.append((d * 0.5 + 0.5).astype(np.float32))      # yön → renk
        dirs = equirect_dirs(128, 64)
        got = sample_cube(faces, dirs)
        err = np.abs(got - (dirs * 0.5 + 0.5))
        self.assertLess(float(err.max()), 0.05)                   # dikişsiz: yüz sınırlarında da doğru yön
        self.assertLess(float(err.mean()), 0.01)


class FrostTest(unittest.TestCase):
    def test_saturation_and_frost_points(self):
        from aetherx.engine.frost import co2_frost_point, frost_point, p_ice
        self.assertAlmostEqual(p_ice(273.15), 611.15, delta=1.0)      # üçlü nokta civarı (Murphy & Koop)
        self.assertAlmostEqual(co2_frost_point(610.0), 148.0, delta=1.0)
        tf = frost_point(0.1)
        self.assertAlmostEqual(p_ice(tf), 0.1, delta=1e-4)
        self.assertTrue(190 < tf < 200)                                # Mars kırağı noktası ~ −75 °C

    def test_diurnal_frost_cycle(self):
        from aetherx.engine.frost import simulate_night
        from aetherx.engine.thermal import ThermalView
        th = ThermalView()
        m, out = simulate_night(th, 150, 0.5)
        at = {round(h, 2): (cs, ch) for h, cs, ch, _T in out}
        self.assertGreater(at[6.0][0], 0.2)                            # şafakta kırağı var
        self.assertEqual(at[15.0][0], 0.0)                             # öğleden sonra yok
        self.assertLess(at[10.0][0], 0.05)                             # güneşte gün doğumundan sonra kalkar
        self.assertGreater(at[9.0][1], at[9.0][0])                     # gölgede daha uzun kalır
        self.assertLess(at[6.0][0], 0.95)                              # ince ve lekeli (tam örtü değil)


class DustCoverTest(unittest.TestCase):
    def test_accumulation_rate(self):
        from aetherx.engine.dustcover import DustCover, project_sols
        f = project_sols(1.0, 0.5, 100)
        per_sol = (1.0 - f) / 100
        self.assertTrue(0.0018 < per_sol < 0.003, per_sol)             # MER: ~%0,2–0,3/sol
        self.assertLess(project_sols(1.0, 5.0, 20), project_sols(1.0, 0.5, 20) - 0.15)   # fırtınada çok hızlı
        self.assertGreaterEqual(project_sols(1.0, 10.0, 5000), DustCover.MIN_F - 1e-6)

    def test_devil_cleaning_once(self):
        import types
        from aetherx.engine.dustcover import DustCover, PanelFarm
        dc = DustCover(PanelFarm([(10.0, 0.0, 10.0), (14.0, 0.0, 12.0)]), start=0.6)
        far = types.SimpleNamespace(x=200.0, z=200.0, radius=6.0, power=1.0)
        near = types.SimpleNamespace(x=12.0, z=11.0, radius=6.0, power=1.0)
        dc.update(0.1, 0.5, [far])
        self.assertEqual(dc.events, [])
        f0 = dc.F
        dc.update(0.1, 0.5, [near], sol=3, hour=13.0)
        self.assertGreater(dc.F - f0, 0.25)                             # Spirit: bir gecede %20–30'a varan kazanç
        f1 = dc.F
        dc.update(0.1, 0.5, [near])                                     # aynı şeytan ikinci kez temizlemez
        self.assertLessEqual(dc.F, f1)
        self.assertEqual(len(dc.events), 1)
        self.assertLess(dc.deposit, 0.5)


class SHLightTest(unittest.TestCase):
    def test_projection_reconstructs_irradiance(self):
        from aetherx.engine.envprobe import FACES
        from aetherx.engine.shlight import A_HAT, face_dirs_weights, irradiance, look_vp, project
        import math as m
        n = 32
        dw = [face_dirs_weights(look_vp(f, u), n) for f, u in FACES]
        # sabit ışınım L=1 → her yönde E = π (Lambert)
        L = project([np.ones((n * n, 3)) for _ in dw], [d for d, _ in dw], [w for _, w in dw])
        np.testing.assert_allclose(irradiance(L, np.array(((0.3, 0.8, -0.5),)) / np.linalg.norm((0.3, 0.8, -0.5)))[0],
                                   (m.pi,) * 3, rtol=0.01)
        # L = max(0, y) (yalnız üstten ışık): yukarı bakan yüzey ~ 2π/3, aşağı bakan ~ 0
        faces = [np.repeat(np.maximum(d[:, 1:2], 0.0), 3, axis=1) for d, _ in dw]
        L2 = project(faces, [d for d, _ in dw], [w for _, w in dw])
        up = irradiance(L2, np.array(((0.0, 1.0, 0.0),)))[0, 0]
        dn = irradiance(L2, np.array(((0.0, -1.0, 0.0),)))[0, 0]
        self.assertAlmostEqual(up, 2 * m.pi / 3, delta=0.08)
        self.assertLess(dn, 0.1)
        self.assertEqual(A_HAT.shape, (9,))


class TerramechanicsTest(unittest.TestCase):
    def test_bekker_wong_behaviour(self):
        import math as m
        from aetherx.engine.terramechanics import SOILS, max_grade, solve_wheel, static_sinkage
        W = 3000 * 3.71 / 6
        z = static_sinkage(W, SOILS["regolit"], 0.40, 0.96)
        self.assertTrue(0.01 < z < 0.08, z)                       # birkaç cm (MER/MSL tekerlek izleri)
        self.assertGreater(static_sinkage(2 * W, SOILS["regolit"], 0.40, 0.96), z)   # yük artınca daha derin
        slips = [solve_wheel(W, m.radians(g), SOILS["regolit"])[1] for g in (0, 5, 10, 15)]
        self.assertEqual(slips, sorted(slips))                    # yokuş dikleştikçe patinaj artar
        self.assertLess(slips[0], 0.1)
        self.assertTrue(solve_wheel(W, m.radians(25), SOILS["kum"])[4])        # gevşek kumda dik yokuş: saplanır
        self.assertLess(max_grade("kum"), max_grade("regolit"))
        self.assertLess(max_grade("regolit"), max_grade("yol"))
        self.assertTrue(15 < max_grade("regolit") < 30)

    def test_vehicle_integration(self):
        from aetherx.engine.physics import RaycastVehicle
        from aetherx.engine.terramechanics import Terramechanics
        v = RaycastVehicle([(-1, 0, -1.4), (1, 0, -1.4), (-1, 0, 0), (1, 0, 0), (-1, 0, 1.4), (1, 0, 1.4)])
        v.reset(0.0)
        for _ in range(240):
            v.step(1 / 60, 0.0, 0.0, 0.0, lambda x, z: 0.0)
        got = []
        tm = Terramechanics(6, soil_at=lambda x, z: "kum")
        tm.on_slip = lambda s, soil: got.append((s, soil))
        tm.update(v, 0.0, 0.0, 0.0, 0.35, 2.0)                   # 20° yokuş, kumda ileri
        self.assertGreater(tm.mean_slip(), 0.6)
        self.assertEqual(len(got), 1)
        self.assertGreater(tm.spin_factor(), 2.0)
        tm.update(v, 0.0, 0.0, 0.0, 0.35, 0.0)                    # dururken patinaj yok
        self.assertEqual(tm.mean_slip(), 0.0)
        self.assertGreater(tm.mean_sink(), 0.0)


class RecorderTest(unittest.TestCase):
    def test_spline_constant_speed_and_json(self):
        import types
        from aetherx.engine.recorder import Key, Recorder, Spline
        keys = [Key((0, 2, 0), (0, 0, 10), 50, 23.0), Key((1, 2, 0.2), (1, 0, 10), 60, 23.5),   # düzensiz aralık
                Key((30, 5, 10), (30, 0, 30), 70, 1.0)]
        sp = Spline(keys)
        self.assertGreater(sp.length, 31.0)
        p0, _l, f0, h0 = sp.sample(0.0)
        p1, _l, f1, h1 = sp.sample(sp.length)
        np.testing.assert_allclose(p0, keys[0].pos, atol=1e-6)            # anahtar karelerden geçer
        np.testing.assert_allclose(p1, keys[-1].pos, atol=1e-6)
        self.assertAlmostEqual(f1, 70.0)
        self.assertAlmostEqual(h1, 1.0)
        pts = np.array([sp.sample(s)[0] for s in np.linspace(0, sp.length, 101)])
        steps = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        self.assertLess(steps.max() / steps.mean(), 1.15)                 # yay uzunluğuyla sabit hız
        _p, _l, _f, hm = sp.sample(sp.length * 0.8)
        self.assertTrue(hm > 23.0 or hm < 1.0)                              # saat gece yarısından sarar
        rc = Recorder(tempfile.mkdtemp())
        cam = types.SimpleNamespace(pos=np.zeros(3, np.float32), target=np.ones(3, np.float32), fov=55.0)
        rc.add(cam, 10.0)
        cam.pos = np.array((5.0, 1.0, 0.0), np.float32)
        rc.add(cam, 11.0)
        rc.save("deneme")
        r2 = Recorder(rc.folder)
        self.assertEqual(r2.load("deneme"), 2)
        d = r2.play()
        self.assertTrue(r2.update(d * 0.5, cam))
        self.assertFalse(r2.update(d, cam) and r2.playing)
        np.testing.assert_allclose(cam.pos, (5.0, 1.0, 0.0), atol=1e-5)


class EphemerisTest(unittest.TestCase):
    def test_rise_set(self):
        from aetherx.engine import ephemeris as E
        from aetherx.engine.mars24 import MarsClock
        self.assertEqual(E.rise_set(0.0, 0.0, 0.0), (6.0, 18.0))                # ekinokste ekvator: 12 saat
        self.assertIsNone(E.rise_set(80.0, 20.0, 0.0))                          # kutup gündüzü
        self.assertEqual(E.hour_angle(-80.0, 20.0, 0.0), -math.inf)             # kutup gecesi
        self.assertAlmostEqual(E.sun_radius_deg(1.524), 0.175, delta=0.002)
        ck = MarsClock()
        cal = E.SunCalendar(ck)
        d = cal.day(170)
        self.assertAlmostEqual(d["rise"] + d["set"], 24.0, places=9)           # LTST: öğle 12:00'da simetrik
        self.assertAlmostEqual(d["noon_alt"], 90.0 - abs(ck.lat - d["dec"]), places=9)
        ck.at(170, d["rise"])
        self.assertAlmostEqual(ck.sun(d["rise"])[0], d["h0"], delta=0.01)      # doğuşta yükseklik = −yarıçap
        self.assertLess(d["civil"][0], d["rise"])
        kind, sol, t = cal.next_event(170, 12.0)
        self.assertEqual((kind, sol), ("batış", 170))


class CommsTest(unittest.TestCase):
    def test_real_geometry(self):
        import datetime as D
        from aetherx.engine import comms as C

        def dtj(y, m, d):
            return (D.datetime(y, m, d, 12) - D.datetime(2000, 1, 1, 12)).days

        t = dtj(2020, 10, 6) / 36525.0                       # en yakın geçiş: 62,07 milyon km = 0,415 AB
        self.assertAlmostEqual(C.earth_mars_au(t), 0.415, delta=0.003)
        self.assertAlmostEqual(C.light_time_s(C.earth_mars_au(t)) / 60.0, 3.45, delta=0.05)
        nc = C.next_conjunction(dtj(2023, 6, 1))               # NASA komut moratoryumu: 11–25 Kasım 2023
        self.assertTrue(dtj(2023, 11, 9) <= nc[0] <= dtj(2023, 11, 14))
        self.assertTrue(dtj(2023, 11, 23) <= nc[1] <= dtj(2023, 11, 27))
        self.assertLess(nc[2], 0.5)
        self.assertGreater(C.light_time_s(C.earth_mars_au(dtj(2023, 11, 18) / 36525.0)) / 60.0, 20.0)

    def test_window_events(self):
        from aetherx.engine.astro import MarsSky
        from aetherx.engine.mars24 import MarsClock
        from aetherx.engine.comms import Comms, MIN_ELEV
        ck = MarsClock()
        sky = MarsSky(ck.lat)
        cm = Comms()
        got = []
        cm.on_window = got.append
        alts = []
        for i in range(0, 24 * 4 * 2):                      # iki sol, 15 dk adım
            h = i * 0.25
            sol, l = 10 + int(h // 24), h % 24
            ck.at(sol, l)
            sky.update(ck, l)
            cm.update(ck, sky)
            alts.append(cm.earth_alt)
        self.assertGreater(max(alts), MIN_ELEV)                # Dünya her sol doğar (kavuşum dışı)
        self.assertLess(min(alts), 0.0)
        self.assertIn(True, got)
        self.assertIn(False, got)
        ck.at(10, 0.0)
        sky.update(ck, 0.0)
        nw = cm.next_window(ck, 10, 0.0, MarsSky, ck.lat)
        self.assertIsNotNone(nw)


class AcousticsTest(unittest.TestCase):
    def test_speed_delay_and_retarded_time(self):
        from aetherx.engine import acoustics as A
        self.assertAlmostEqual(A.speed_of_sound(240.0), 244.0, delta=3.0)       # ölçülen ~240 m/s
        self.assertAlmostEqual(A.speed_of_sound(293.0, 0.02897, 1.4), 343.0, delta=2.0)   # Dünya havası
        self.assertAlmostEqual(A.impedance_db(), -19.3, delta=0.5)
        pr = A.Propagation()
        hit = []
        self.assertAlmostEqual(pr.schedule(480.0, lambda: hit.append(1)), 2.0)
        pr.update(1.9)
        self.assertEqual(hit, [])
        pr.update(0.2)
        self.assertEqual(hit, [1])
        pr.schedule(1.0, lambda: hit.append(2))                    # 4 ms: hemen
        self.assertEqual(hit, [1, 2])
        src = A.RetardedSource()
        L = (960.0, 0.0, 0.0)                                       # rampadan 960 m: kalkış 4 sn sonra duyulur
        for i in range(0, 201):
            t = i * 0.1
            src.record(t, (0.0, 0.5 * 20.0 * t * t, 0.0))          # 20 m/s² ivmeli tırmanış
        src2 = A.RetardedSource()
        src2.record(0.0, (0.0, 0.0, 0.0))
        src2.record(3.0, (0.0, 90.0, 0.0))
        self.assertIsNone(src2.heard(3.0, L))                       # 3 sn: ses yolda
        te, r = src.heard(20.0, L)
        self.assertAlmostEqual(20.0 - te, r / A.C_LOW, delta=1e-3)  # gecikmeli zaman denklemi
        self.assertLess(te, 20.0 - 4.0)


class RadiationTest(unittest.TestCase):
    def test_rates_and_shielding(self):
        from aetherx.engine import radiation as R
        self.assertAlmostEqual(R.gcr_rate(R.T_RAD), 0.64, places=9)          # RAD ölçümüne normalize
        self.assertGreater(R.gcr_rate(R.SOLAR_MIN), R.gcr_rate(R.SOLAR_MIN + 5.5))   # minimumda GCR yüksek
        self.assertAlmostEqual(R.solar_activity(R.SOLAR_MIN), 0.0, places=9)
        ds = R.Dosimetry(rng=np.random.default_rng(0))
        ds.set_time((2026.0 - 2000.0) * 365.25)
        ds.update(R.SOL_HOURS * 100, {"dis": 0.0, "ic": 1.0})                # tek adımda 100 sol (olay olasılığı küçük)
        days = 100 * R.EARTH_DAY_PER_SOL
        self.assertAlmostEqual(ds.doses["ic"] / ds.doses["dis"], R.SHIELD_GCR, delta=0.05)
        self.assertGreater(ds.doses["dis"], 0.5 * ds.rate * days)
        got = []
        ds.on_spe = got.append
        e = ds.trigger_spe(R.SPE_2017)
        before = dict(ds.doses)
        for _ in range(100):
            ds.update(1.0, {"dis": 0.0, "ic": 1.0})
        self.assertEqual(got, [R.SPE_2017])
        d_out = ds.doses["dis"] - before["dis"]
        d_in = ds.doses["ic"] - before["ic"]
        self.assertGreater(d_out, R.SPE_2017 * R.Q_SPE * 0.95)               # olay dozu neredeyse tamamen verildi
        self.assertLess(d_in, d_out * 0.45)
        self.assertIsNone(ds.spe)
        self.assertGreater(ds.days_to_limit("ic", 1.0), ds.days_to_limit("dis"))


class ColorimetryTest(unittest.TestCase):
    def test_reference_values(self):
        from aetherx.engine import colorimetry as C
        # D65 beyazı sRGB'de (1,1,1); CCT ≈ 6504 K; Planck 6500 K ≈ D65'e yakın (Planck eğrisinin biraz altında)
        x, y = C.rgb_to_xy((1.0, 1.0, 1.0))
        self.assertAlmostEqual(x, 0.3127, places=3)
        self.assertAlmostEqual(y, 0.3290, places=3)
        self.assertAlmostEqual(C.cct(x, y), 6504, delta=15)
        x, y = C.planck_xy(2856.0)                      # CIE A aydınlatıcısı: (0,4476, 0,4074)
        self.assertAlmostEqual(x, 0.4476, delta=0.002)
        self.assertAlmostEqual(y, 0.4074, delta=0.002)
        self.assertAlmostEqual(C.cct(x, y), 2856, delta=10)
        self.assertTrue(np.allclose(C.bradford_matrix(C.D65_XY), np.eye(3), atol=1e-5))
        warm = np.array((1.0, 0.7, 0.45))
        Mw = C.bradford_matrix(C.rgb_to_xy(warm))
        out = Mw @ warm
        self.assertAlmostEqual(out[0] / out[2], 1.0, delta=0.02)     # sıcak beyaz → nötr
        self.assertTrue(np.allclose(C.bradford_matrix(C.rgb_to_xy(warm), D=0.0), np.eye(3), atol=1e-6))
        self.assertGreater(C.degree_of_adaptation(2000.0), 0.95)
        self.assertAlmostEqual(C.degree_of_adaptation(0.0), 1.0 - math.exp(-42.0 / 92.0) / 3.6, places=9)
        self.assertLess(C.degree_of_adaptation(0.0), 0.83)           # CIECAM02: F = 1 için alt sınır ≈ 0,82


class SeismicTest(unittest.TestCase):
    def test_travel_times_and_rates(self):
        from aetherx.engine.seismic import Quake, gr_rate, sample_magnitude, Seismometer
        q = Quake(1, 12.0, 3.0, 1600.0, 30.0, "test")
        self.assertAlmostEqual(q.s_minus_p, 1600.4 / 4.2 - 1600.4 / 7.5, delta=1.0)
        self.assertTrue(150.0 < q.s_minus_p < 190.0)           # InSight Cerberus olaylarında gözlenen mertebe
        self.assertFalse(q.felt)                                 # uzak olay hissedilmez
        self.assertTrue(Quake(1, 12.0, 4.7, 50.0, 20.0, "t").felt)
        self.assertAlmostEqual(gr_rate(4.0) / gr_rate(3.0), 0.1, places=6)   # b = 1
        rng = np.random.default_rng(1)
        ms = np.array([sample_magnitude(rng, 2.0) for _ in range(20000)])
        self.assertTrue(ms.min() >= 2.0 and ms.max() <= 5.5)
        frac = (ms >= 3.0).mean()
        self.assertAlmostEqual(frac, 0.1, delta=0.01)            # Gutenberg–Richter oranı
        sm = Seismometer(rng=np.random.default_rng(3))
        got = []
        sm.on_quake = got.append
        for _ in range(200):                                    # 200 × 24,66 oyun saati ≈ 200 sol
            sm.update(10_000.0, 24.66, 1, 12.0)
        exp = sm.rate_per_sol() * 200
        self.assertTrue(0.3 * exp < len(got) < 2.0 * exp + 3)
        t, y = sm.trace(q)
        i_p = int(q.t_p * 10)
        self.assertGreater(np.abs(y[i_p:i_p + 50]).max(), 5 * np.abs(y[:i_p - 5]).max())
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = sm.plot(q, os.path.join(d, "s.png"))
            self.assertGreater(os.path.getsize(p), 1000)


class SaltationTest(unittest.TestCase):
    def test_threshold_and_hysteresis(self):
        from aetherx.engine.saltation import Saltation, fluid_threshold, white_flux, wind_at
        ut = fluid_threshold()
        self.assertTrue(1.3 < ut < 2.2, ut)                        # Mars akışkan eşiği ~1,5–2 m/s
        self.assertLess(fluid_threshold(rho_a=1.2, rho_p=2650.0, g=9.81), 0.4)   # Dünya'da ~0,2–0,3 m/s
        self.assertGreater(fluid_threshold(d=20e-6), fluid_threshold(d=100e-6))  # ince toz kohezyonla daha zor kalkar
        s = Saltation()
        start = wind_at(s.u_t, 1.5)
        s.update(1.0, start * 0.9)
        self.assertFalse(s.active)
        s.update(1.0, start * 1.1)
        self.assertTrue(s.active)
        s.update(1.0, start * 0.5)                                  # eşiğin altında ama sürer (Kok 2010)
        self.assertTrue(s.active)
        self.assertGreater(s.flux, 0.0)
        s.update(1.0, 2.0)
        self.assertFalse(s.active)
        self.assertEqual(white_flux(1.0, 1.2), 0.0)
        self.assertGreater(white_flux(2.0, 0.5), white_flux(1.0, 0.5) * 4)   # ~u*³

    def test_tracks_erode(self):
        from aetherx.engine.tracks import TrackDetail
        tr = TrackDetail.__new__(TrackDetail)
        tr.depth = np.ones((4, 4), np.float32)
        tr.dirt = np.ones((4, 4), np.float32)
        tr.full_dirty = False
        tr.erode(10.0, 0.0693)                                      # e^(−0,693) ≈ yarı
        self.assertAlmostEqual(float(tr.depth[0, 0]), 0.5, delta=0.01)
        self.assertTrue(tr.full_dirty)


class IKTest(unittest.TestCase):
    def test_two_bone_roundtrip(self):
        from aetherx.engine.ik import fk_ankle, two_bone
        for dy, dz in ((-0.86, 0.0), (-0.7, 0.1), (-0.6, -0.2), (-0.5, 0.3)):
            h, k = two_bone(0.42, 0.44, dy, dz)
            y, z = fk_ankle((0.0, 0.0), 0.42, 0.44, h, k)
            self.assertAlmostEqual(y, dy, delta=1e-3)
            self.assertAlmostEqual(z, dz, delta=1e-3)
            self.assertLessEqual(k, 0.0)                         # diz animasyondaki yöne bükülür
        h, k = two_bone(0.42, 0.44, -2.0, 0.0)                   # erişilemez hedef: bacak düz uzanır
        self.assertAlmostEqual(k, 0.0, 1)

    def test_foot_ik_on_slope(self):
        from aetherx.engine.animation import PIVOT
        from aetherx.engine.ik import FootIK, ankle_world
        from aetherx.engine.scene import Node
        ground = lambda x, z: 0.25 * float(x)                    # 14° yan eğim (sol ayak alçakta)
        ik = FootIK(PIVOT, ground)
        for _ in range(120):
            root = Node("a", pos=(0.0, ground(0, 0), 0.0))
            ang, pel = ik.solve(root, {}, 1 / 60)
        self.assertLess(pel, -0.02)                              # leğen alçaldı
        root = Node("a", pos=(0.0, ground(0, 0) + pel, 0.0))
        for side, (ul, ll, _b) in zip("lr", FootIK.LEGS):
            p = ankle_world(root, PIVOT, ik.l1, ik.l2, ang[ul], ang[ll], side)
            self.assertAlmostEqual(float(p[1]) - ik.SOLE, ground(p[0], p[2]), delta=0.02)
        flat = FootIK(PIVOT, lambda x, z: 0.0)
        a2, p2 = flat.solve(Node("b"), {}, 1 / 60)
        self.assertAlmostEqual(p2, 0.0, 5)                       # düz zeminde poz değişmez
        self.assertAlmostEqual(a2["lleg_l"], 0.0, 1)

    def test_head_look_limits(self):
        from aetherx.engine.ik import HeadLook
        from aetherx.engine.scene import Node
        h = HeadLook()
        h.target = (5.0, 1.62, 0.0)                              # tam sağda
        for _ in range(200):
            yaw, pitch = h.update(Node("n"), 1 / 60)
        self.assertAlmostEqual(yaw, 1.22, 2)                     # ±70° sınırında durur
        self.assertAlmostEqual(pitch, 0.0, 2)


class MarsViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.engine import context
        g = context.create_standalone_context()
        if g is None:
            raise unittest.SkipTest("OpenGL 3.3 bağlamı yok")
        from aetherx.engine.marsview import MarsView
        cls.ctx = g.ctx
        cls.ex = FakeExplore()
        cls.v = MarsView(cls.ctx, cls.ex, "low")
        cls.out = cls.ctx.texture((320, 180), 4)
        cls.fb = cls.ctx.framebuffer(color_attachments=[cls.out])

    def test_frame_and_batching(self):
        self.v.sync(1 / 30)
        st = self.v.render(self.fb, (320, 180))
        made, merged = self.v.batch_info
        self.assertGreater(merged, made)                    # birleştirme gerçekten çağrı sayısını azaltıyor
        self.assertGreater(st["triangles"], 10000)
        self.assertIsNotNone(self.v.last)

    def test_interiors_render(self):
        from aetherx.engine import interiors as IN
        for key in IN.BUILDERS:
            self.assertTrue(self.v.show_interior(key))
            it = self.v.interior.it
            self.assertFalse(it.blocked(it.spawn[0], it.spawn[1]))          # giriş noktası serbest
            self.assertTrue(any(p[0] == "exit" for p in it.points))
            st = self.v.render(self.fb, (320, 180))
            self.assertGreater(st["triangles"], 300)
        self.v.hide_interior()
        self.assertIsNone(self.v.interior)

    def test_gfx_settings_apply(self):
        vals = dict(gpu_shadows=0, gpu_view=160, gpu_scale=0, gpu_target=60, gpu_bloom=0.0)
        old = self.v.gfx.get
        self.v.gfx.get = lambda k: vals.get(k, __import__("aetherx.engine.gfxconfig", fromlist=["x"]).DEFAULTS[k])
        try:
            self.v.gfx.apply(self.v)
            self.assertFalse(self.v.r.shadows.enabled)
            self.assertEqual(self.v.r.view_dist, 160.0)
            self.assertEqual(self.v.r.post.bloom_k, 0.0)
            for _ in range(40):                                           # yavaş kareler -> ölçek düşer
                self.v.gfx.frame(self.v, 40.0, 0.6)
            self.assertLess(self.v.r.render_scale, 1.0)
            self.assertGreaterEqual(self.v.r.render_scale, 0.5)
        finally:
            self.v.gfx.get = old
            self.v.gfx.apply(self.v)

    def _with_gfx(self, **over):
        v = self.v
        old_get, old_q = v.gfx.get, v.r.quality
        v.gfx.get = lambda k: over.get(k)
        v.r.quality = "medium"                               # düşük kalitede bu etkiler kapalıdır

        def restore():
            v.gfx.get, v.r.quality = old_get, old_q
            v.gfx.apply(v)
        self.addCleanup(restore)

    def test_auto_exposure_adapts(self):
        self._with_gfx(gpu_autoexp=True)
        v, ae = self.v, self.v.r.post.autoexp
        self.ex._hour = 12.0
        ae.reset = True
        v.sync(1 / 30)
        v.render(self.fb, (320, 180))
        day = ae.read()
        self.assertTrue(0.6 < day[0] < 1.6, day)              # öğlen: ortam pozlaması zaten doğru → oran ≈ 1
        self.ex._hour = 23.0
        v.sync(1 / 30)
        v.render(self.fb, (320, 180))
        k1 = ae.read()[0]
        self.assertLess(abs(k1 - day[0]), 0.25)              # tek karede sıçramaz (karanlığa yavaş uyum)
        for _ in range(4):
            v.sync(1 / 30)
            v.render(self.fb, (320, 180))
        k2, avg, tgt = ae.read()
        self.assertGreater(tgt, day[0])                      # gece: hedef daha açık
        self.assertGreaterEqual(k2, k1 - 1e-4)
        self.assertLessEqual(tgt, 2 ** ae.range_ev + 1e-3)
        self.ex._hour = 10.0

    def test_flare_and_motion_blur(self):
        self._with_gfx(gpu_flare=True, gpu_mblur=True)
        v = self.v
        post = v.r.post
        post.mblur.reset = True
        v.sync(1 / 30)
        v.render(self.fb, (320, 180))
        self.assertFalse(post.mblur.last_active)             # ilk karede önceki matris yok
        v.render(self.fb, (320, 180))
        self.assertTrue(post.mblur.last_active)
        self.assertIsNotNone(post.flare.tex)
        a = np.frombuffer(self.out.read(), np.uint8).reshape(180, 320, 4)[..., :3].astype(np.int16)
        self.assertGreater(a.std(), 3.0)
        post.mblur.note_camera(v.cam.pos + 50.0)             # ışınlanma: bulanıklık bir kare atlanır
        v.render(self.fb, (320, 180))
        self.assertFalse(post.mblur.last_active)

    def test_devil_draws(self):
        v = self.v
        v.devils.enabled = True
        try:
            dv = v.devils.spawn((v.cam.pos[0], v.cam.pos[2]), (1.0, 0.0, 0.0), 1.0)
            dv.age = dv.life * 0.5
            v.sync(1 / 30)
            v.render(self.fb, (320, 180))
            self.assertIn(dv, v.devils.devils)
            ys = [float(v.terrain.height(dv.x, dv.z))]
            self.assertTrue(np.isfinite(ys[0]))
        finally:
            v.devils.devils.clear()
            v.devils.enabled = False

    def test_taa_jitter_and_history(self):
        from aetherx.engine.taa import halton
        self.assertAlmostEqual(halton(1, 2), 0.5)
        self.assertAlmostEqual(halton(2, 3), 2 / 3)
        self._with_gfx(gpu_taa=True)
        v = self.v
        jit = set()
        for _ in range(4):
            v.sync(1 / 30)
            v.render(self.fb, (320, 180))
            jit.add(v.r.post.taa.jitter)
        self.assertTrue(v.r.post.taa.last_active)
        self.assertGreaterEqual(len(jit), 4)                     # her kare farklı piksel altı kaydırma
        P = v.r._frame["u_proj"]
        self.assertNotAlmostEqual(float(P[0, 2]), 0.0, places=6)  # izdüşüm kaydırılmış
        a = np.frombuffer(self.out.read(), np.uint8).reshape(180, 320, 4)[..., :3]
        self.assertGreater(a.astype(np.int16).std(), 3.0)

    def test_benchmark_runs(self):
        from aetherx.engine.benchmark import Benchmark, format_report, summarize, system_info
        s = summarize([10.0] * 99 + [50.0])
        self.assertAlmostEqual(s["fps_1pct_low"], 20.0)
        self.assertAlmostEqual(s["median_ms"], 10.0)
        r = Benchmark(self.v, self.fb, (320, 180)).run("gece", frames=6, warmup=1)
        self.assertEqual(r["frames"], 6)
        self.assertGreater(r["fps_mean"], 0.0)
        self.assertGreater(r["draw_calls"], 10)
        self.assertIsNone(self.v.hour_override)
        txt = format_report([r], system_info(self.ctx))
        self.assertIn("gece", txt)

    def test_volumetric_scatters(self):
        self._with_gfx(gpu_volume=True)
        v = self.v
        v.r.quality = "high"                                  # hacimsel ışık yalnız yüksek/ultra
        v.sync(1 / 30)
        v.render(self.fb, (320, 180))
        self.assertTrue(v.r.volume.last_active)
        px = np.frombuffer(v.r.volume.tex.read(), np.float16).reshape(v.r.volume.size[1], v.r.volume.size[0], 4)
        self.assertTrue(np.isfinite(px).all())
        self.assertGreater(float(px[..., :3].mean()), 0.0)     # içe saçılma var
        self.assertTrue(((px[..., 3] > 0.0) & (px[..., 3] <= 1.0)).all())   # geçirgenlik 0..1

    def test_occlusion_culling_is_invisible(self):
        from aetherx.engine.occlusion import OcclusionCuller
        v = self.v
        v.r.occlusion = oc = OcclusionCuller(self.ctx, v.res)
        self.addCleanup(lambda: (oc.release(), setattr(v.r, "occlusion", None)))
        self.ex._hour = 11.0
        v.sync(1 / 30)
        p = np.array((3.0, float(v.terrain.height(3.0, 9.0)) + 1.6, 9.0), np.float32)
        imgs = []
        for on in (True, True, False):                       # 1: sorgular kurulur, 2: sonuçlar kullanılır, 3: kapalı
            oc.enabled = on
            v.cam.pos, v.cam.target = p, p + np.array((1.0, -0.1, 0.2), np.float32) * 10
            v.r.render(v.scene, v.cam, self.fb, (320, 180))
            imgs.append(np.frombuffer(self.out.read(), np.uint8).reshape(180, 320, 4)[..., :3].astype(int))
            if on:
                st = dict(oc.stats)
        self.assertGreater(st["queries"], 0)
        d = np.abs(imgs[1] - imgs[2])
        self.assertLess(float((d.max(-1) > 24).mean()), 0.002)    # ayıklama görüntüyü değiştirmez
        oc.begin(p + 100.0)                                       # ışınlanma: geçmiş silinir
        self.assertTrue(all(e.visible for e in oc.entries.values()))

    def test_shader_hot_reload(self):
        import importlib.util
        import textwrap
        from aetherx.engine.hotreload import ShaderReloader
        from aetherx.engine.program import ProgramCache
        d = tempfile.mkdtemp()
        path = os.path.join(d, "hr_mod.py")
        body = 'VS = """\nin vec2 in_pos;\nvoid main() { gl_Position = vec4(in_pos, 0.0, 1.0); }\n"""\n' \
               'FS = """\nout vec4 f_color;\nuniform float u_a;\nvoid main() { f_color = vec4(u_a); }\n"""\n'
        with open(path, "w") as f:
            f.write(body)
        name = "aetherx.engine._hr_test_mod"
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        self.addCleanup(sys.modules.pop, name, None)
        spec.loader.exec_module(mod)
        pc = ProgramCache(self.ctx)
        self.addCleanup(pc.release)
        p = pc.get("hr", mod.VS, mod.FS)
        self.assertTrue(p.has("u_a"))
        rl = ShaderReloader(pc, [name])
        self.assertEqual(rl.changed(), [])
        with open(path, "w") as f:
            f.write(body.replace("uniform float u_a;", "uniform float u_a;\nuniform float u_b;").replace("vec4(u_a)", "vec4(u_a + u_b)"))
        os.utime(path, (time.time() + 5, time.time() + 5))
        self.assertEqual(rl.changed(), [name])
        done, errs, _dt = rl.reload()
        self.assertEqual((done, errs), (1, []))
        self.assertTrue(p.has("u_b"))                            # aynı Program nesnesi, yeni GL programı
        self.assertEqual(p.version, 2)
        with open(path, "w") as f:                               # bozuk GLSL: eski program çalışmaya devam eder
            f.write(body.replace("vec4(u_a)", "vec4(u_a +)"))
        os.utime(path, (time.time() + 10, time.time() + 10))
        done, errs, _dt = rl.reload()
        self.assertEqual(done, 0)
        self.assertEqual(len(errs), 1)
        self.assertTrue(p.has("u_b"))

    def test_pick_and_export(self):
        from aetherx.engine.console import Console
        from aetherx.engine.gltf import read_glb
        v = self.v
        v.sync(1 / 30)
        v.render(self.fb, (320, 180))
        c = Console(v, self.ex, {})
        r = c.c_pick()
        self.assertIsNotNone(r)
        self.assertTrue(r.label)
        hits = 0
        for x in range(20, 320, 40):                          # ekranda en az bir nesne seçilebilmeli
            rr = v.picker.pick(v, x, 120, (320, 180))
            hits += rr.node is not None
        self.assertGreater(hits, 0)
        path = os.path.join(tempfile.mkdtemp(), "sahne.glb")
        p = self.ex.player
        from aetherx.engine.gltf import export_scene
        info = export_scene(v.scene, path, center=(p.x, p.y, p.z), radius=40.0)
        doc, binary = read_glb(path)
        self.assertEqual(doc["asset"]["version"], "2.0")
        self.assertEqual(len(doc["nodes"]), info["nodes"] + info["instances"])
        self.assertGreater(info["nodes"], 5)
        self.assertEqual(doc["buffers"][0]["byteLength"], len(binary))
        for acc in doc["accessors"]:
            bv = doc["bufferViews"][acc["bufferView"]]
            comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
            self.assertEqual(bv["byteLength"], acc["count"] * comps * 4)
            self.assertLessEqual(bv["byteOffset"] + bv["byteLength"], len(binary))
        prim = doc["meshes"][0]["primitives"][0]
        pos = doc["accessors"][prim["attributes"]["POSITION"]]
        self.assertEqual(len(pos["min"]), 3)
        idx = doc["accessors"][prim["indices"]]
        bv = doc["bufferViews"][idx["bufferView"]]
        ids = np.frombuffer(binary[bv["byteOffset"]:bv["byteOffset"] + bv["byteLength"]], np.uint32)
        self.assertLess(int(ids.max()), pos["count"])          # indeksler köşe sayısını aşmaz

    def test_ssao_not_flat(self):
        # gerileme: derinlik dokusu karşılaştırma kipinde kalınca SSAO her yerde 1,0 veriyordu
        self.ex._hour = 11.0
        apply = self.v.gfx.apply
        self.v.gfx.apply = lambda view: None              # düşük kalitede SSAO kapalıdır; bu test için zorla aç
        try:
            self.v.r.post.ssao = True
            self.v.sync(1 / 30)
            self.v.render(self.fb, (320, 180))
            ao = np.frombuffer(self.v.r.post.ao.read(), np.uint8)
            self.assertLess(ao.min(), 200)
        finally:
            self.v.gfx.apply = apply

    def test_console_commands(self):
        from aetherx.engine.console import Console

        class Store(dict):
            def set(self, k, v):
                self[k] = v
        st = Store()
        c = Console(self.v, self.ex, st)
        self.assertTrue(c.submit("gfx shadows 1024"))
        self.assertEqual(st["gpu_shadows"], 1024)
        self.assertTrue(c.submit("time 22"))
        self.assertEqual(self.v.hour_override, 22.0)
        self.assertTrue(c.submit("view depth"))
        self.v.sync(1 / 30)
        self.v.render(self.fb, (320, 180))
        self.assertTrue(c.submit("view normal"))
        self.assertTrue(c.submit("time off"))
        self.assertIsNone(self.v.hour_override)
        self.assertFalse(c.submit("yok_boyle"))
        self.assertTrue(c.submit("stats"))
        self.assertTrue(c.submit("mars"))
        self.assertTrue(c.submit("panels clean"))
        self.assertTrue(any("toz çarpanı" in ln for ln, _k in c.lines[-3:]))
        self.assertTrue(c.submit("rover"))
        self.assertTrue(any("tırmanış" in ln for ln, _k in c.lines[-2:]))
        self.assertTrue(c.submit("seismo test 4.5 60"))
        self.v.sync(0.05)
        self.assertTrue(self.v.seismo.log and self.v.seismo.log[-1].felt)
        self.assertTrue(c.submit("seismo"))
        self.assertTrue(any("HİSSEDİLDİ" in ln for ln, _k in c.lines[-3:]), c.lines[-4:])
        self.assertTrue(c.submit("sun"))
        self.assertTrue(c.submit("comms"))
        self.assertTrue(c.submit("sound"))
        self.assertTrue(any("ses hızı" in ln for ln, _k in c.lines[-3:]))
        self.assertTrue(c.submit("dose spe"))
        self.assertTrue(c.submit("dose"))
        self.assertTrue(any("kariyer sınırı" in ln for ln, _k in c.lines[-3:]))
        self.assertTrue(c.submit("wb dunya"))
        self.assertTrue(any("D=1.00" in ln for ln, _k in c.lines[-2:]))
        self.v.sync(0.05)
        self.assertFalse(np.allclose(self.v.r.post.wb, np.eye(3)))
        self.assertTrue(c.submit("wb 99"))
        self.assertEqual(self.v.wb.mode, "dunya")                # geçersiz sıcaklık reddedildi
        self.assertTrue(c.submit("wb dogal"))
        self.v.sync(0.05)
        self.assertTrue(np.allclose(self.v.r.post.wb, np.eye(3)))
        self.assertTrue(c.submit("rec key"))
        self.v.cam.pos = self.v.cam.pos + np.array((4.0, 0.0, 0.0), np.float32)
        self.assertTrue(c.submit("rec key"))
        self.assertTrue(c.submit("rec play 1"))
        self.v.sync(0.5)
        self.assertTrue(self.v.recorder.playing)
        self.v.sync(0.6)
        self.assertFalse(self.v.recorder.playing)
        self.v.recorder.clear()
        self.assertTrue(c.submit("moons"))
        self.assertTrue(any("Phobos" in ln for ln, _k in c.lines[-4:]))
        self.ex.sol = lambda: 0
        try:
            self.v.sync(1 / 30)
            self.assertTrue(c.submit("sky dünya"))
            self.assertTrue(any("ışık gecikmesi" in ln for ln, _k in c.lines[-3:]))
            self.assertTrue(c.submit("sky"))
            from aetherx.engine.panorama import capture_panorama, read_hdr
            hp, pp, _dt = capture_panorama(self.v, tempfile.mkdtemp(), 256)
            pano = read_hdr(hp)
            self.assertEqual(pano.shape, (128, 256, 3))
            self.assertFalse(np.isnan(pano).any())
            self.assertGreater(float(pano.mean()), 0.0)
            self.v.render(self.fb, (320, 180))                    # yakalamadan sonra normal kare (boyut geri)
            rs = self.v.r.render_scale
            self.assertEqual(self.v.r.size, (max(8, int(320 * rs)), max(8, int(180 * rs))))   # ölçek geri yüklendi
        finally:
            del self.ex.sol
            self.v.r.env.sol = None
        self.assertTrue(c.submit("view thermal"))
        self.v.sync(1 / 30)
        self.v.render(self.fb, (320, 180))
        self.assertTrue(self.v.r.post.raw)
        self.assertTrue(c.submit("view normal"))
        self.assertFalse(self.v.r.thermal.active)
        self.assertTrue(c.submit("clouds 0.6"))
        self.v.sync(1 / 30)
        self.v.render(self.fb, (320, 180))
        self.assertTrue(c.submit("clouds auto"))
        self.assertEqual(self.v.r.clouds.extra, 0.0)
        c.text = "wea"
        c.complete()
        self.assertEqual(c.text, "weather ")

    def test_drone_completes_flight(self):
        d = self.v.props.drone
        d.timer = 0.0
        for _ in range(60 * 200):
            d.update(1 / 20)
            if d.flights:
                break
        self.assertEqual(d.flights, 1)
        self.assertEqual(d.state, "charge")

    def test_solar_trackers_follow_sun(self):
        pr = self.v.props
        self.assertGreater(len(pr.trackers), 10)
        self.ex._hour = 9.0
        self.v.sync(0.1)
        q1 = pr.trackers[0][0].rot.copy()
        self.ex._hour = 15.0
        self.v.sync(0.1)
        self.assertGreater(float(np.abs(pr.trackers[0][0].rot - q1).max()), 0.05)

    def test_weather_and_photo(self):
        from aetherx.engine.weather import Weather
        w = Weather()
        w.force("regional")
        for h in range(30):
            w.update(1.0, h % 24, 0.1)
        self.assertGreater(w.tau(), 1.5)
        self.assertLess(w.solar_factor(math.radians(60)), 0.3)
        self.v.photo.enter(self.v.cam)
        self.v.photo.aperture = 1.0
        self.v.sync(0.1)
        self.v.render(self.fb, (320, 180))
        self.assertIsNotNone(self.v.focus_at_center())
        self.v.photo.exit()
