# -*- coding: utf-8 -*-
"""5.5 grafik: uzay arka planı katman sırası (hata düzeltmesi), Samanyolu, iniş paralaksı, koloni zemin deseni,
Atlas etiketlerinin çakışmaması."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

pygame.init()
pygame.display.set_mode((16, 16))

from aetherx import cinema, fx  # noqa: E402
from aetherx.config import H, W  # noqa: E402


class SpaceBackground(unittest.TestCase):
    def test_layer_order_keeps_space_visible(self):
        """Eskiden (toplama, çarpma) ters açılıyordu: arka plan önce beyaza doyuyor, sonra ~%3'e karartılıyordu."""
        bg = fx.SpaceBackground("ember", 71, 420, 0.9)
        layers = cinema.space_layers("ember", bg.vig, 1.0)
        if not layers:
            self.skipTest("sinematik katman kapalı")
        add, mul = layers
        self.assertGreater(pygame.surfarray.array3d(mul).mean(), 120)     # çarpma katmanı aydınlık (fırça × vinyet)
        self.assertLess(pygame.surfarray.array3d(add).mean(), 60)        # toplama katmanı sönük (pus + sıcak ışık)
        out = pygame.Surface((W, H))
        bg.draw(out)
        m = pygame.surfarray.array3d(out).mean()
        self.assertTrue(10 < m < 120, m)

    def test_milky_way_band(self):
        mw = fx.milky_way("deep", 5)
        a = pygame.surfarray.array3d(mw).astype(float).sum(2)
        self.assertEqual(mw.get_size(), (W, H))
        self.assertGreater(a.max(), 60)                                    # şeritte yoğun yıldız tozu
        self.assertGreater(float((a > 20).mean()), 0.05)                   # şerit ekranın görünür bir kısmını kaplar
        self.assertIs(fx.milky_way("deep", 5), mw)                         # önbellek


class GpuThread(unittest.TestCase):
    def test_gpu_used_only_on_owner_thread(self):
        """OpenGL bağlamı tek iş parçacığına aittir: arka plan yüklemesi GPU çizicisini çağırmamalı (macOS'ta çökertiyordu)."""
        import threading
        import numpy as np
        from aetherx import space3d as S3
        callers = []

        class Fake:
            def render(self, *a, **k):
                callers.append(threading.get_ident())
                return np.zeros((4, 4, 4), np.uint8)
        old = S3._GPU
        S3.set_gpu(Fake())
        try:
            L = S3.norm3(np.array((-0.7, 0.35, 0.62), dtype=np.float32))
            out = []
            t = threading.Thread(target=lambda: out.append(S3.render_body("moon", 24, S3.rot_x(0.3), L, th=128)))
            t.start()
            t.join()
            self.assertEqual(out[0].shape, (48, 48, 4))
            self.assertEqual(callers, [])
            S3.render_body("moon", 24, S3.rot_x(0.3), L, th=128)
            self.assertEqual(callers, [threading.get_ident()])
        finally:
            S3.set_gpu(old)


class Scenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from aetherx.core.api import API
        API.refresh = lambda *a, **k: None
        import aetherx.app as A
        # Arka plan yüklemesi sürerken draw() yalnız yükleme ekranını çizer: önce yüklemenin bitmesi beklenir
        os.environ["AETHERX_SYNC_LOAD"] = "1"
        try:
            cls.app = A.App(headless=True)
        finally:
            os.environ.pop("AETHERX_SYNC_LOAD", None)
        cls.app.game.new("TEST", (62, 230, 255))
        cls.app.on_game_ready()

    def test_landing_parallax_layers(self):
        from aetherx import rocket as R
        for pk in ("mars", "moon"):
            self.app.mission = {"design": R.empty_design(pk),
                                "result": {"planet": pk, "landed": True, "fuel_left": 50, "fuel_max": 100}}
            self.app.go("landing", instant=True)
            sc = self.app.scene
            self.assertEqual(len(sc.far), 3)
            pars = [layer[0] for layer in sc.far]
            self.assertEqual(pars, sorted(pars))                           # uzak sıra en yavaş kayar
            for _ in range(5):
                self.app.update(1 / 60)
                self.app.draw()

    def test_colony_ground_field(self):
        from aetherx.colony3d import ground_field
        f, rim = ground_field("moon", 20)
        self.assertEqual(f.shape, (20, 20))
        self.assertAlmostEqual(float(f.min()), 0.0, places=5)
        self.assertAlmostEqual(float(f.max()), 1.0, places=5)
        self.assertLess(float(rim.min()), 0)                               # krater çanağı koyu
        self.assertGreater(float(rim.max()), 0)                            # kenarı açık
        self.assertIs(ground_field("moon", 20)[0], f)

    def test_atlas_labels_do_not_overlap(self):
        from aetherx.scenes import solar as S
        self.app.go("solar", instant=True)
        sc = self.app.scene
        drawn = []
        orig = S.draw_text

        def spy(surf, text, pos, size, *a, **k):
            if k.get("anchor") == "midtop" and size in (14, 16) and a and a[0] != (0, 0, 0):
                w, h = S.font(size, True).size(text)
                drawn.append(pygame.Rect(int(pos[0] - w / 2), int(pos[1]), w, h))
            return orig(surf, text, pos, size, *a, **k)
        S.draw_text = spy
        try:
            for _ in range(3):
                drawn.clear()
                self.app.update(1 / 60)
                self.app.draw()
        finally:
            S.draw_text = orig
        self.assertTrue(drawn)
        for i, a in enumerate(drawn):
            self.assertTrue(S.VIEW.contains(a) or S.VIEW.colliderect(a))
            for b in drawn[i + 1:]:
                self.assertFalse(a.colliderect(b), (a, b))


if __name__ == "__main__":
    unittest.main()
