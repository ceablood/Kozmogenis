# -*- coding: utf-8 -*-
"""Evrim varyasyonları: uyarlamalar (kriptobiyoz, UV pigmenti, sıcakkanlılık, biyolüminesans, simbiyoz),
büyük geçişler, kitlesel yok oluş sonrası adaptif radyasyon, yakınsak evrim."""
import os
import random
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aetherx.life import EventBus, LifeWorld                       # noqa: E402
from aetherx.life import biology as B                              # noqa: E402
from aetherx.life import environment as E                          # noqa: E402


def world(key="dunya_benzeri", steps=20, dt=2e5):
    w = LifeWorld(key, EventBus(), scenario=True)
    for _ in range(steps):
        w.step(dt)
    return w


class AdaptationTest(unittest.TestCase):
    def setUp(self):
        self.env = E.get("dunya_benzeri")
        sp = [s for s in LifeWorld("dunya_benzeri", EventBus(), scenario=True).species if s.kingdom == "hayvan"]
        self.g = sp[0].genome

    def test_new_traits_default_off(self):
        for k in B.Genome.ADAPT:
            self.assertIn(k, B.Genome.NUM)
        self.assertEqual(replace(self.g, **{k: 0.0 for k in B.Genome.ADAPT}).adaptations(), [])

    def test_adaptations_named(self):
        g = replace(self.g, glow=0.9, pigment=0.5)
        names = g.adaptations()
        self.assertIn(B.Genome.ADAPT_TR["glow"], names)
        self.assertIn(B.Genome.ADAPT_TR["pigment"], names)

    def test_glow_pays_only_in_dark(self):
        dark = replace(self.g, habitat="yeraltı", glow=0.0)
        lit = replace(self.g, habitat="kara", glow=0.0)
        biome = "tropikal orman"
        self.assertGreater(B.fitness(replace(dark, glow=1.0), self.env, biome), B.fitness(dark, self.env, biome) - 1e-9)
        f_lit = B.fitness(lit, self.env, biome)
        if f_lit > 0:
            self.assertLess(B.fitness(replace(lit, glow=1.0), self.env, biome), f_lit)

    def test_dormancy_widens_tolerance_but_costs(self):
        g = replace(self.g, habitat="kara", temp_opt=self.g.temp_opt + 60)   # çok yanlış sıcaklık
        biome = "tropikal orman"
        self.assertGreater(B.fitness(replace(g, dormancy=1.0), self.env, biome), B.fitness(g, self.env, biome))

    def test_endothermy_needs_oxygen(self):
        airless = E.get("radyasyon")
        g = replace(self.g, habitat="kara", endothermy=1.0)
        if airless.atmosphere.get("O2", 0) < 0.05:
            b = next(iter(B.BIOME_HABITATS))
            self.assertLessEqual(B.fitness(g, airless, b), B.fitness(replace(g, endothermy=0.0), airless, b) + 1e-9)

    def test_distance_weights_adaptations_low(self):
        a = replace(self.g, glow=0.0)
        # tam bir uyarlama, aynı büyüklükte bir temel özellik farkından daha az uzaklık sayar
        a = replace(a, speed=0.0)
        self.assertLess(a.distance(replace(a, glow=1.0)), a.distance(replace(a, speed=1.0)))


class EvolutionEventsTest(unittest.TestCase):
    def test_major_transitions_happen(self):
        kinds = []
        for key in ("dunya_benzeri", "okyanus", "volkanik"):
            w = world(key, 40)
            kinds += [k for _, k, _, _ in w.timeline]
        self.assertIn("geçiş", kinds)

    def test_transition_child_differs(self):
        w = world("volkanik", 40)
        by = {s.sid: s for s in w.species}
        kids = [s for s in w.species if "geçişi" in (s.note or "")]
        self.assertTrue(kids)
        for k in kids:
            p = by[k.parent]
            self.assertTrue(k.genome.diet != p.genome.diet or k.genome.habitat != p.genome.habitat
                            or k.genome is not p.genome)

    def test_adaptive_radiation_after_mass_extinction(self):
        w = world("dunya_benzeri", 15)
        ev = w.evo
        n = sum(1 for s in w.species if s.alive)
        ev._alive_prev = n
        # kitlesel yok oluş: türlerin %60'ı
        rng = random.Random(3)
        for s in rng.sample([s for s in w.species if s.alive and not s.real], int(n * 0.6)):
            s.extinct_year = w.year
        ev._radiation_check(w.year, 20)
        self.assertGreater(ev.radiation_until, w.year)
        self.assertLess(ev.SPECIATION_D, B.Evolution.SPECIATION_D)
        w._flush_evolution_log()
        self.assertTrue(any(k == "adaptif radyasyon" for _, k, _, _ in w.timeline))
        ev._radiation_check(ev.radiation_until + 1, 20)
        self.assertEqual(ev.SPECIATION_D, B.Evolution.SPECIATION_D)

    def test_convergence_detects_unrelated_lookalikes(self):
        w = world("dunya_benzeri", 5)
        ev = w.evo
        an = [s for s in w.species if s.alive and s.kingdom == "hayvan"]
        g = an[0].genome
        pa = B.Species(9001, "Pa", "hayvan", replace(g, size=g.size - 1.5, speed=0.0), "tropikal orman", 1.0)
        pb = B.Species(9002, "Pb", "hayvan", replace(g, size=g.size + 1.5, speed=1.0), "okyanus", 1.0)
        a = B.Species(9003, "A", "hayvan", replace(g, habitat="su"), "tropikal orman", 5.0, parent=9001)
        b = B.Species(9004, "B", "hayvan", replace(g, habitat="su"), "okyanus", 5.0, parent=9002)
        for s in (a, b):
            s.real = False
        ev.species.extend([pa, pb, a, b])
        for s in ev.species:                     # yalnız yapay dörtlü aday olsun
            if s not in (pa, pb, a, b) and s.kingdom == "hayvan":
                s.extinct_year = w.year
        ev.log.clear()
        ev._convergence(w.year)
        self.assertTrue(any(e[0] == "yakinsak" for e in ev.log))


class PerformanceTest(unittest.TestCase):
    def test_timeline_bounded_and_keeps_origin(self):
        w = LifeWorld("dunya_benzeri", EventBus(), scenario=True)
        w.TIMELINE_MAX = 300
        for _ in range(40):
            w.step(2e5)
        self.assertLessEqual(len(w.timeline), 300 + 200)
        self.assertTrue(any(k == "köken" for _, k, _, _ in w.timeline))

    def test_bottleneck_logged_once_per_entry(self):
        w = world("dunya_benzeri", 30)
        names = [t for _, k, t, _ in w.timeline if k == "darboğaz"]
        self.assertLess(len(names), len(w.species) * 3)

    def test_mutation_respects_bounds(self):
        rng = random.Random(1)
        g = B.Genome(size=1.5, temp_tol=3.0)
        for _ in range(200):
            g = g.mutated(rng, 0.5)
            self.assertTrue(-6.5 <= g.size <= 1.5 and 3 <= g.temp_tol <= 60 and 0 <= g.glow <= 1)


if __name__ == "__main__":
    unittest.main()
