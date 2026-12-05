# -*- coding: utf-8 -*-
"""Koloni yaşam desteği: enerji dengesi, gündüz/gece, oksijen ve su, radyasyon, krizler, onarım, eski kayıt göçü."""
import math
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
if "aetherx.config" not in sys.modules:
    os.environ["HOME"] = tempfile.mkdtemp(prefix="aetherx_cl_")

from aetherx import colony_life as CL      # noqa: E402
from aetherx import data as D               # noqa: E402
from aetherx.game import Game               # noqa: E402


def col(planet, **b):
    c = {"planet": planet, "pop": 6.0, "level": 1, "buildings": {k["key"]: 0 for k in D.COLONY_BUILDINGS}}
    c["buildings"].update(b)
    return CL.ensure(c)


class PhysicsTest(unittest.TestCase):
    def test_solar_inverse_square(self):
        for p, au in (("mars", 1.524), ("jupiter", 5.2), ("venus", 0.723)):
            self.assertAlmostEqual(CL.SOLAR[p], 1 / au ** 2, delta=0.02)

    def test_day_night(self):
        self.assertGreater(CL.daylight("moon", CL.DAY_H["moon"] * 0.25), 0.99)
        self.assertEqual(CL.daylight("moon", CL.DAY_H["moon"] * 0.75), 0.0)
        c = col("moon", solar=4)
        c["hour"] = CL.DAY_H["moon"] * 0.75
        self.assertAlmostEqual(CL.power(c)[0], CL.BASE_KW)          # gece panel üretmez

    def test_reactor_independent_of_sun_and_dust(self):
        c = col("mars", reactor=1)
        c["hour"] = CL.DAY_H["mars"] * 0.75
        night = CL.power(c)[0]
        c["crisis"] = {"key": "dust", "left": 50}
        self.assertAlmostEqual(CL.power(c)[0], night)
        self.assertAlmostEqual(night, CL.BASE_KW + CL.REACTOR_KW)

    def test_dust_storm_cuts_solar(self):
        c = col("mars", solar=4)
        c["hour"] = CL.DAY_H["mars"] * 0.25
        clear = CL.power(c)[0] - CL.BASE_KW
        c["crisis"] = {"key": "dust", "left": 50}
        self.assertAlmostEqual(CL.power(c)[0] - CL.BASE_KW, clear * 0.15)

    def test_oxygen_budget_matches_bvad(self):
        self.assertAlmostEqual(CL.O2_PER_PERSON_H * 24, 0.84)
        c = col("mars", oxygen=0)
        c["pop"], c["o2"] = 20.0, 1.0
        rng = random.Random(0)
        for _ in range(10):
            CL.tick(c, rng)
        self.assertEqual(c["o2"], 0.0)
        self.assertLess(CL.happiness_mod(c, 1.0), -39)

    def test_battery_carries_night(self):
        c = col("mars", solar=3, battery=2)
        c["energy"] = CL.battery_cap(c)
        c["hour"] = CL.DAY_H["mars"] * 0.55                      # gece başı
        r = CL.tick(c, random.Random(0), hours=1)
        self.assertEqual(r["power"], 1.0)
        c2 = col("mars", solar=3, mine=3, icedrill=3, greenhouse=2)
        c2["energy"] = 0.0
        c2["hour"] = CL.DAY_H["mars"] * 0.55
        self.assertLess(CL.tick(c2, random.Random(0))["power"], 1.0)

    def test_shield_reduces_dose(self):
        a, b = col("moon"), col("moon", shield=2)
        self.assertLess(CL.dose_rate(b), CL.dose_rate(a))
        self.assertLessEqual(CL.dose_rate(a), CL.DOSE["moon"])
        a["crisis"] = {"key": "spe", "left": 10}
        self.assertGreater(CL.dose_rate(a), CL.DOSE["moon"])

    def test_crisis_breaks_and_planet_rules(self):
        c = col("venus", oxygen=2)
        CL.start_crisis(c, "failure", random.Random(1))
        self.assertEqual(CL.broken_count(c), 1)
        self.assertNotIn("venus", CL.CRISES["meteor"]["planets"])     # yoğun atmosfer
        self.assertNotIn("venus", CL.CRISES["dust"]["planets"])


class GameIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.g.new("T", (1, 2, 3))
        self.g.s["agency"]["money"] = 10 ** 7

    def test_found_colony_has_life_support(self):
        self.assertTrue(self.g.found_colony("mars")[0])
        c = self.g.colony("mars")
        for k, n in CL.START.items():
            self.assertEqual(c["buildings"][k], n)
        st = self.g.colony_life("mars")
        self.assertIn("prod_kw", st)

    def test_old_save_migration(self):
        g = self.g
        g.s["colonies"]["moon"] = {"planet": "moon", "founded": 1, "level": 2, "pop": 8.0, "happiness": 60.0,
                                   "buildings": {"house": 2, "mine": 1, "hut": 1, "gym": 0, "hospital": 0,
                                                 "school": 0, "park": 0}, "storage": 0.0, "food": 50.0,
                                   "happy_buff": 0.0}
        g._normalize(g.s)
        c = g.colony("moon")
        self.assertEqual(c["buildings"]["solar"], CL.START["solar"])
        self.assertEqual(c["buildings"]["reactor"], 0)
        for k in ("energy", "o2", "water", "dose", "broken"):
            self.assertIn(k, c)
        g._tick_colonies()

    def test_managed_colony_thrives_neglected_suffers(self):
        g = self.g
        g.rng.seed(5)
        self.assertTrue(g.found_colony("moon")[0])
        self.assertTrue(g.found_colony("jupiter")[0])
        for p in ("moon", "jupiter"):
            g.colony(p)["level"] = 2
        for k in ("reactor", "oxygen", "oxygen", "battery", "house", "greenhouse", "shield"):
            self.assertTrue(g.colony_build("moon", k)[0], k)
        for h in range(800):
            g._tick_colonies()
            if CL.broken_count(g.colony("moon")):
                g.colony_repair("moon")
        m, j = g.colony("moon"), g.colony("jupiter")
        self.assertGreater(m["o2"], 5.0)
        self.assertGreater(m["happiness"], j["happiness"])
        self.assertEqual(CL.broken_count(m), 0)

    def test_repair_costs_money(self):
        g = self.g
        g.found_colony("mars")
        c = g.colony("mars")
        c["broken"] = {"oxygen": 1}
        before = g.money
        self.assertTrue(g.colony_repair("mars")[0])
        self.assertLess(g.money, before)
        self.assertFalse(g.colony_repair("mars")[0])

    def test_broken_mine_stops_production(self):
        g = self.g
        g.found_colony("mars")
        c = g.colony("mars")
        r0 = g.colony_rates(c)["mine"]
        c["broken"] = {"mine": 1}
        self.assertEqual(g.colony_rates(c)["mine"], 0.0)
        self.assertGreater(r0, 0.0)


if __name__ == "__main__":
    unittest.main()
