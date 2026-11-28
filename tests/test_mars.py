# -*- coding: utf-8 -*-
"""Mars keşif modu: dünya, çarpışma, oyuncu, etkileşimler, çizim (başsız)."""
import math
import os
import sys
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["HOME"] = tempfile.mkdtemp()
os.environ["AETHERX_SYNC_LOAD"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aetherx.mars import world as Wd            # noqa: E402
from aetherx.mars.player import Player          # noqa: E402

W0 = Wd.World()


class WorldTest(unittest.TestCase):
    def test_height_scalar_and_array_agree(self):
        import numpy as np
        xs = np.array([0.0, 58.0, -70.0, 33.3], np.float32)
        zs = np.array([0.0, 42.0, -10.0, 71.1], np.float32)
        arr = W0.height(xs, zs)
        for k in range(4):
            self.assertAlmostEqual(float(arr[k]), W0.h(float(xs[k]), float(zs[k])), places=4)
        self.assertLess(W0.h(58, 42), -3)                  # krater tabanı çukur
        self.assertAlmostEqual(W0.h(0, -48), 0.0, places=2)  # rampa düz

    def test_structures_blocked_doors_open(self):
        from aetherx.mars.nav import NavGrid
        nav = NavGrid(W0)
        start = W0.door(W0.structure("control"))
        for s in W0.structures:                                   # her kapıya yürünerek ulaşılabilir
            self.assertTrue(nav.astar(start, W0.door(s)), s["key"])
        for s in W0.structures:
            if s["key"] != "pad":
                self.assertTrue(W0.is_blocked(s["x"], s["z"]), s["key"])
            dx, dz = W0.door(s)
            self.assertFalse(W0.is_blocked(dx, dz), s["key"])

    def test_lod_chunks_fewer_faces(self):
        a, b, c = (len(W0.chunk_pack(3, 3, l)["P"]) for l in range(3))
        self.assertGreater(a, b)
        self.assertGreater(b, c)


class PlayerTest(unittest.TestCase):
    def test_walk_and_collide(self):
        p = Player(W0, 0.0, 9.0, math.pi)
        for _ in range(600):
            p.move(1, 0, True, (0.0, -1.0), 1 / 60)      # kuzeye (−z) koş: Kontrol Merkezi önünde durmalı
        ctrl = W0.structure("control")
        self.assertGreater(p.z, ctrl["z"] + ctrl["d"] / 2 - 0.1)
        self.assertLess(p.z, 9.0)

    def test_mars_gravity_jump(self):
        p = Player(W0, 0.0, 9.0)
        p.jump()
        top = p.y
        for _ in range(240):
            p.move(0, 0, False, (0, -1), 1 / 60)
            top = max(top, p.y)
        self.assertAlmostEqual(top - W0.h(0, 9), 2.2 ** 2 / (2 * 3.71), delta=0.05)
        self.assertTrue(p.on_ground)


class SceneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.app import App
        from aetherx.nova_ai import live as LV
        LV.LIVE.refresh = lambda *a, **k: None
        cls.app = App(headless=True)
        cls.app.game.new("TEST", (62, 230, 255))
        cls.app.on_game_ready()
        cls.app.go("explore", instant=True)
        cls.sc = cls.app.scene

    def run_frames(self, n=3):
        for _ in range(n):
            self.app.update(1 / 60)
            self.app.draw()

    def test_renders_and_culls(self):
        self.run_frames(3)
        st = self.sc.r.stats
        self.assertGreater(st["faces"], 300)
        self.assertLess(st["chunks"], Wd.NCH * Wd.NCH)    # görüş konisi dışı parçalar atlandı

    def test_sample_and_analyze_flow(self):
        sc = self.sc
        zn = next(z for z in sc.world.zones if z["key"] == "crater")
        sc.player.x, sc.player.z = zn["x"], zn["z"]
        self.run_frames(1)
        self.assertEqual(sc.nearest()[1]["key"], "crater")
        sc.interact()
        sc.take_sample()
        sc.take_sample()                                  # aynı gün ikinci numune alınmaz
        self.assertEqual(sc.st["samples"], {"kayaç": 1})
        rp0 = self.app.game.rp
        sc.close_panel()
        sc.analyze()
        self.assertEqual(self.app.game.rp, rp0 + 15)
        self.assertEqual(sc.st["samples"], {})

    def test_oxygen_rescue(self):
        sc = self.sc
        sc.st["o2"] = 0.01
        sc.player.x, sc.player.z = 60.0, 60.0
        self.run_frames(2)
        hab = sc.world.structure("hab_a")
        self.assertLess(math.hypot(sc.player.x - hab["x"], sc.player.z - hab["z"]), 12)
        self.assertGreater(sc.st["o2"], 50)

    def test_state_saved_with_campaign(self):
        self.sc.player.x = 12.5
        self.sc.exit()
        self.assertEqual(self.app.game.s["mars"]["player"]["x"], 12.5)


if __name__ == "__main__":
    unittest.main()


class NpcAndMissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.app import App
        from aetherx.nova_ai import live as LV
        LV.LIVE.refresh = lambda *a, **k: None
        cls.app = App(headless=True)
        cls.app.game.new("TEST", (62, 230, 255))
        cls.app.on_game_ready()
        cls.app.go("explore", instant=True)
        cls.sc = cls.app.scene

    def test_npcs_navigate_and_go_home_at_night(self):
        import time
        sc = self.sc
        col = sc.modules["npcs"]
        start = [(a.x, a.z) for a in col.npcs]
        worst = 0.0
        for _ in range(60 * 30):
            t = time.perf_counter()
            sc.update(1 / 60)
            worst = max(worst, time.perf_counter() - t)
        moved = sum(1 for a, s0 in zip(col.npcs, start) if math.hypot(a.x - s0[0], a.z - s0[1]) > 3)
        self.assertGreaterEqual(moved, 7)
        self.assertFalse(any(sc.world.is_blocked(a.x, a.z) for a in col.npcs if not a.hidden))
        self.assertLess(worst, 0.25)
        self.app.game.s["clock"]["minutes"] += 13 * 60
        for _ in range(60 * 90):
            sc.update(1 / 60)
        self.assertGreaterEqual(sum(a.hidden for a in col.npcs), 8)
        self.app.game.s["clock"]["minutes"] -= 13 * 60

    def test_astar_avoids_buildings(self):
        nav = self.sc.modules["npcs"].nav
        a = self.sc.world.door(self.sc.world.structure("hab_c"))
        b = self.sc.world.door(self.sc.world.structure("energy"))
        path = nav.astar(a, b)
        self.assertTrue(path)
        prev = a
        for pt in path:
            self.assertTrue(nav.line_free(prev, pt) or pt == b)
            prev = pt

    def test_dialog_and_mission_chain(self):
        from aetherx.mars.missions import MissionManager
        sc = self.sc
        mm = sc.missions
        self.assertIsInstance(mm, MissionManager)
        for key in ("control", "lab"):
            sc.player.x, sc.player.z = sc.world.door(sc.world.structure(key))
            for a in sc.modules["npcs"].npcs:                    # kapıdaki kişiler kenara
                if math.hypot(a.x - sc.player.x, a.z - sc.player.z) < 4:
                    a.x += 6
            sc.interact()
            sc.close_panel()
        self.assertIn("m_first_walk", mm.st["done"])
        sci = next(a for a in sc.modules["npcs"].npcs if a.role == "scientist")
        sc.player.x, sc.player.z = sci.x + 1, sci.z
        sc.interact()
        self.assertEqual(sc.panel["kind"], "npc")
        self.assertEqual(sci.state, "talk")
        sc.npc_reply("mission")
        self.assertEqual(sc.panel["offer"], "m_crater")
        sc.accept_offer()
        sc.npc_reply("fact")
        self.assertEqual(sc.panel["reply"][0], "real")
        sc.close_panel()
        self.assertNotEqual(sci.state, "talk")
        money = self.app.game.money
        from aetherx.core import events
        events.emit("mars.sample", zone="crater", sample="kayaç")
        events.emit("mars.analyzed", count=1, rp=15)
        self.assertIn("m_crater", mm.st["done"])
        self.assertEqual(self.app.game.money, money + 1500)


class VehicleTest(unittest.TestCase):
    def test_rover_physics(self):
        from aetherx.mars.rover import Rover
        rv = Rover(W0, -10.0, 0.0, math.pi)                 # kuzey-güney yolunda, rampaya doğru
        for _ in range(60 * 5):
            rv.drive(1.0, 0.0, False, 1 / 60)
        self.assertAlmostEqual(rv.v, 8.0, places=1)          # en yüksek hız
        self.assertLess(rv.battery, 100.0)
        t = 0.0
        while rv.v > 0 and t < 10:
            rv.drive(-1.0, 0.0, False, 1 / 60)
            t += 1 / 60
        self.assertLess(t, 3.5)                             # fren
        for _ in range(60):
            rv.drive(-1.0, 0.0, False, 1 / 60)
        self.assertLess(rv.v, 0)                             # durunca geri vites
        h0 = rv.heading
        for _ in range(120):
            rv.drive(0.5, 1.0, False, 1 / 60)
        self.assertNotAlmostEqual(rv.heading, h0, places=1)  # direksiyon

    def test_rover_collision_and_charge(self):
        from aetherx.mars.rover import Rover
        rv = Rover(W0, 3.0, 9.5, -math.pi / 2)
        for _ in range(60 * 8):                              # batıya: Yaşam Alanı B'ye çarpar
            rv.drive(1.0, 0.0, False, 1 / 60)
        self.assertFalse(rv.hits(rv.x, rv.z, rv.heading))
        self.assertLess(rv.x, -8)
        rv.x, rv.z, rv.v, rv.battery = 3.0, 9.5, 0.0, 40.0
        rv.update(1.0)
        self.assertTrue(rv.charging)
        self.assertGreater(rv.battery, 40.0)

    def test_ascent_reaches_low_mars_orbit(self):
        from aetherx.mars.ascent import Ascent, TARGET_PERI
        a = Ascent()
        self.assertFalse(a.start())                           # yakıtsız fırlatılamaz
        a.fuel_loaded = True
        self.assertTrue(a.start())
        for _ in range(int(1500 / 0.05)):
            a.step(0.05)
            if a.state in ("orbit", "fail"):
                break
        apo, peri = a.orbit()
        self.assertEqual(a.state, "orbit")
        self.assertGreaterEqual(peri, TARGET_PERI)
        self.assertGreater(math.hypot(a.vx, a.vh), 3300)      # alçak Mars yörünge hızı ~3,4–3,5 km/s

    def test_ascent_manual_no_thrust_fails_or_stays(self):
        from aetherx.mars.ascent import Ascent
        a = Ascent()
        a.fuel_loaded, a.auto = True, False
        a.start()
        a.throttle, a.pitch = 1.0, 80.0                        # neredeyse yatay kalkış: yere düşer
        for _ in range(int(120 / 0.05)):
            a.step(0.05)
            if a.state != "flight" and a.state != "count":
                break
        self.assertEqual(a.state, "fail")


class SoundAndAdvisorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.app import App
        cls.app = App(headless=True)
        cls.app.game.new("TEST", (62, 230, 255))
        cls.app.on_game_ready()
        cls.app.go("explore", instant=True)
        cls.sc = cls.app.scene

    def test_spatial_attenuation_and_pan(self):
        from aetherx import soundsys
        s = soundsys.SoundSystem(self.app.audio)
        s.set_listener(0.0, 0.0, 0.0)                       # kamera yaw 0: ileri = -z, sağ = -x? (spatial tanımına göre)
        near = s.spatial((0.0, -2.0))
        far = s.spatial((0.0, -30.0))
        self.assertGreater(near[0], far[0])
        self.assertIsNone(s.spatial((0.0, -60.0)))           # menzil dışı: çalınmaz
        right = s.spatial((-10.0, 0.0))
        self.assertNotEqual(round(right[1], 2), round(right[2], 2))   # sağ-sol dağılımı
        s.close()

    def test_repeat_guard_and_far_skip(self):
        from aetherx import soundsys
        s = soundsys.SoundSystem(self.app.audio)
        s.play("npc", "tick", (1.0, 1.0), key="k1", cooldown=5)
        s.play("npc", "tick", (1.0, 1.0), key="k1", cooldown=5)
        s.play("npc", "tick", (500.0, 1.0), key="k2")
        self.assertGreaterEqual(s.stats["skipped_repeat"], 1 if s.audio.ok else 0)
        if s.audio.ok:
            self.assertEqual(s.stats["skipped_far"], 1)
        s.close()

    def test_advisor_uses_snapshot_only_and_rules(self):
        from aetherx.mars import advisor as AD
        snap = AD.snapshot(self.sc)
        import json
        json.dumps(snap)                                     # yalnız düz veri (oyun nesnesi yok)
        snap["o2"] = 10.0
        snap["mode"] = "foot"
        sug = AD.suggest(snap)
        self.assertEqual(sug[0][0], "ai")
        self.assertIn("oksijen", sug[0][1].lower())
        self.assertEqual(sug[1][0], "real")
        snap["o2"], snap["battery"] = 90.0, 10.0
        self.assertIn("batarya", AD.suggest(snap)[0][1].lower())
        self.assertEqual(AD.npc_bias(snap)[("engineer", "hangar")], 3.0)

    def test_advisor_panel_opens(self):
        self.sc.open_advisor()
        self.assertEqual(self.sc.panel["kind"], "advisor")
        for _ in range(2):
            self.app.update(1 / 60)
            self.app.draw()
        self.sc.close_panel()


class RealismAndSpeechTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.app import App
        cls.app = App(headless=True)
        cls.app.game.new("TEST", (62, 230, 255))
        cls.app.on_game_ready()
        cls.app.go("explore", instant=True)
        cls.sc = cls.app.scene

    def test_voice_profiles_stable_and_varied(self):
        from aetherx.mars.speech import profile
        col = self.sc.modules["npcs"]
        ps = [a.voice for a in col.npcs]
        self.assertEqual(ps[0], profile(col.npcs[0].p))           # her açılışta aynı
        self.assertEqual({p["gender"] for p in ps}, {"f", "m"})
        self.assertGreater(len({p["pitch"] for p in ps}), 5)

    def test_bark_cooldowns(self):
        sp = self.sc.speech
        col = self.sc.modules["npcs"]
        a = next(n for n in col.npcs if not n.hidden)
        self.sc.player.x, self.sc.player.z = a.x + 2, a.z
        self.sc.panel = None
        sp.next_any, sp.next_npc = 0.0, {}
        self.app.audio.nova_queue = []                            # NOVA konuşurken kolonistler susar
        n0 = sp.spoken
        for _ in range(30):
            sp.update(1 / 60)
        self.assertEqual(sp.spoken, n0 + 1)                       # yakından geçince bir kez konuşur
        self.assertTrue(sp.bubbles)                                # en yakındaki kolonist konuştu
        for _ in range(30):
            self.app.audio.nova_queue = []
            sp.update(1 / 60)
        self.assertEqual(sp.spoken, n0 + 1)                       # bekleme süresi: tekrar etmez

    def test_repitch_keeps_format(self):
        import io
        import wave
        import numpy as np
        from aetherx.voice import _repitch
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes((np.sin(np.arange(22050) * 0.05) * 8000).astype(np.int16).tobytes())
        b.seek(0)
        with wave.open(_repitch(b, 1.25)) as w:
            self.assertEqual(w.getframerate(), 22050)
            self.assertAlmostEqual(w.getnframes(), 22050 / 1.25, delta=2)

    def test_camera_does_not_enter_structures(self):
        from aetherx.mars.render import Camera
        cam = Camera()
        hab = self.sc.world.structure("hab_a")
        cam.tx, cam.tz, cam.ty = hab["x"] + hab["w"] / 2 + 1.5, hab["z"], 0.0
        cam.yaw = cam.g_yaw = -math.pi / 2                          # kamera kubbenin içine doğru
        cam.dist = cam.g_dist = 12.0
        cam.pitch = 10.0
        eye, *_ = cam.basis(self.sc.world)
        self.assertFalse(self.sc.world.is_blocked(float(eye[0]), float(eye[2])))

    def test_ground_detail_renders(self):
        from aetherx import i18n
        old = i18n.PREFS.get("quality")
        i18n.PREFS["quality"] = "high"
        try:
            for _ in range(2):
                self.app.update(1 / 60)
                self.app.draw()
            from aetherx.mars import ground as GD
            self.assertIsNotNone(GD.shared().tex)
        finally:
            i18n.PREFS["quality"] = old
