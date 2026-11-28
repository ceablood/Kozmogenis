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
        rp0 = self.app.game.s.get("rp", 0)
        sc.close_panel()
        sc.analyze()
        self.assertEqual(self.app.game.s["rp"], rp0 + 15)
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
