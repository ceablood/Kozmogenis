# -*- coding: utf-8 -*-
"""Uzay Programı: yörünge mekaniği (gerçek değerlerle karşılaştırma) ve oyun akışı."""
import os
import random
import sys
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aetherx import orbital as O          # noqa: E402
from aetherx import spaceprog as SP       # noqa: E402


class OrbitalTest(unittest.TestCase):
    def test_textbook_values(self):
        self.assertAlmostEqual(O.period(O.MU_EARTH, O.R_EARTH + 35786e3) / 3600, 23.934, places=2)   # yıldız günü
        self.assertAlmostEqual(O.circular_speed(O.MU_EARTH, O.R_EARTH + 400e3), 7669, delta=5)        # ISS ~7,67 km/s
        c3, _v, tof = O.interplanetary("mars")
        self.assertAlmostEqual(tof / O.DAY, 259, delta=1)                                            # Hohmann ~259 gün
        self.assertAlmostEqual(c3, 8.7, delta=0.2)
        self.assertAlmostEqual(O.dv_from_leo(c3) / 1000, 3.6, delta=0.1)                             # Mars'a çıkış ~3,6 km/s
        _c, _v, tv = O.interplanetary("venus")
        self.assertAlmostEqual(tv / O.DAY, 146, delta=1)
        _c, _v, tj = O.interplanetary("jupiter")
        self.assertAlmostEqual(tj / O.YEAR, 2.73, delta=0.02)

    def test_rocket_equation_and_staging(self):
        m, n = O.initial_mass(1000.0, 0.0)
        self.assertEqual((m, n), (1000.0, 0))
        m1, n1 = O.initial_mass(1000.0, 3000.0)
        self.assertEqual(n1, 1)
        R = __import__("math").exp(3000.0 / (350 * O.G0))
        self.assertAlmostEqual(m1, 1000.0 * R * 0.9 / (1 - R * 0.1), places=3)
        _m, n2 = O.initial_mass(478.0, 8917.0)                  # New Horizons enerjisi: tek kademe yetmez
        self.assertGreaterEqual(n2, 2)

    def test_gravity_assist_tradeoffs(self):
        d, ga = SP.dest("saturn"), SP.dest("saturn_ga")
        self.assertLess(ga["dv"], d["dv"])                       # yardım: daha az enerji ...
        self.assertGreater(ga["days"], d["days"])                # ... daha uzun yol
        p, pg = SP.dest("pluto"), SP.dest("pluto_ga")
        self.assertLess(pg["days"], p["days"] / 4)               # New Horizons: 45 yerine 9,5 yıl


class ProgramGameTest(unittest.TestCase):
    def setUp(self):
        from aetherx.game import Game
        self.g = Game()
        self.g.new("TEST", (62, 230, 255))
        self.g.s["agency"]["money"] = 100000

    def test_launcher_capacity_and_pads(self):
        g = self.g
        g.s["buildings"]["pads"] = 1
        p = g.space_plan("haberlesme")
        self.assertFalse(p["ok"])                                # 8 t > hafif fırlatıcı; orta için rampa 2
        self.assertTrue(g.space_plan("kupsat")["ok"])
        g.s["buildings"]["pads"] = 2
        self.assertTrue(g.space_plan("haberlesme")["ok"])
        self.assertFalse(g.space_plan("haberlesme", launcher="hafif")["ok"])
        self.assertFalse(g.space_plan("sonda_saturn")["ok"])      # araştırma gerekli (RTG, DSN)

    def test_flow_arrival_income_and_save(self):
        g = self.g
        g.s["buildings"]["pads"] = 3
        g.s["research"]["done"] += ["lander", "rtg", "dsn"]
        rng = random.Random(1)
        money0 = g.money
        for k in ("sonda_mars", "navigasyon", "navigasyon", "navigasyon", "navigasyon", "ist_modul"):
            ok, why = SP.launch(g, k, rng=type("R", (), {"random": staticmethod(lambda: 0.0)})())
            self.assertTrue(ok and not why, why)
        self.assertLess(g.money, money0)
        self.assertFalse(g.space_plan("ikmal")["ok"])             # modül henüz yolda: kenetlenecek istasyon yok
        g.s["clock"]["minutes"] += 60
        SP.tick(g, rng)
        ok, why = g.space_launch("ikmal")
        self.assertTrue(ok, why)
        rp0 = g.rp
        for _ in range(6):                                        # 6 oyun saati = 360 gün: Mars'a varış (259 gün)
            g.s["clock"]["minutes"] += 60
            SP.tick(g, rng)
        st = {a["kind"]: a["state"] for a in SP.state(g)["assets"]}
        self.assertIn(st["sonda_mars"], ("active", "lost"))
        self.assertEqual(st["ikmal"], "done")
        self.assertEqual(SP.count(g, "navigasyon"), 4)
        self.assertGreater(g.rp, rp0)
        mod = next(a for a in SP.state(g)["assets"] if a["kind"] == "ist_modul")
        self.assertGreater(mod["earned"]["rp"], 0)
        # kayıt/yükleme: alan korunur, eski kayıtta oluşturulur
        s = g._normalize(__import__("json").loads(__import__("json").dumps(g.s)))
        self.assertEqual(len(s["space"]["assets"]), len(SP.state(g)["assets"]))
        old = dict(g.s)
        old.pop("space")
        self.assertEqual(g._normalize(old)["space"]["assets"], [])

    def test_rover_power_models(self):
        a = {"power": 1.0}
        k = SP.KIND["gez_mars_rtg"]
        for _ in range(int(14 * SP.YR / SP.DAYS_PER_HOUR)):
            SP._rover_power(a, k, random)
        self.assertTrue(0.5 < a["power"] < 0.7)                   # 14 yılda bozunma + yıpranma
        b = {"power": 1.0}
        never = type("R", (), {"random": staticmethod(lambda: 1.0)})()
        for _ in range(20):
            SP._rover_power(b, SP.KIND["gez_mars"], never)        # hiç temizlenmezse toz gücü bitirir
        self.assertLess(b["power"], 0.25)


class ProgramSceneTest(unittest.TestCase):
    def test_scene_draws_all_categories(self):
        import aetherx.app as A
        app = A.App(headless=True)
        g = app.game
        g.new("TEST", (62, 230, 255))
        app.on_game_ready()
        app.go("program", instant=True)
        for i in range(len(SP.CATEGORIES)):
            app.scene.set_cat(i)
            for k in app.scene.kinds():
                app.scene.pick(k["key"])
                app.update(1 / 60)
                app.draw()
        self.assertIn("program", [n[0] for n in A.NAV])
        self.assertNotIn("explore", A.SCENES)


if __name__ == "__main__":
    unittest.main()
