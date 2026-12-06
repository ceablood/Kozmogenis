# -*- coding: utf-8 -*-
"""Kayıt sistemi: bütünlük özeti, yedek döndürme, bozuk kayıttan kurtarma, NOVA defterinin kayıtla taşınması."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import aetherx.game as G  # noqa: E402
from aetherx.core.api import API  # noqa: E402
from aetherx.nova_ai import deepspace as DS  # noqa: E402

API.refresh = lambda *a, **k: None


class SaveSystem(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self._old = (G.SAVE_DIR, G.SAVE_FILE, DS.LEARNER)
        G.SAVE_DIR, G.SAVE_FILE = self.dir, self.dir / "kampanya.json"
        DS.LEARNER = DS.Learner(str(self.dir / "nova_bilgi.json"))
        self.g = G.Game()
        self.g.new("TEST", (62, 230, 255))

    def tearDown(self):
        G.SAVE_DIR, G.SAVE_FILE, DS.LEARNER = self._old

    def _age_backup(self, sec=3600):
        b1 = G.Game._backup_path(1)
        t = time.time() - sec
        os.utime(b1, (t, t))

    def test_checksum_written_and_verified(self):
        d = json.loads(G.SAVE_FILE.read_text("utf-8"))
        self.assertEqual(d["_sum"], G.Game._digest(d))
        self.assertEqual(d["version"], 5)
        st, why = G.Game._read_valid(G.SAVE_FILE)
        self.assertIsNone(why)
        d["agency"]["money"] += 10 ** 6                    # elle değiştirilmiş / yarım yazılmış kayıt
        G.SAVE_FILE.write_text(json.dumps(d), "utf-8")
        self.assertEqual(G.Game._read_valid(G.SAVE_FILE)[1], "özet tutmuyor")

    def test_old_saves_without_checksum_still_load(self):
        d = json.loads(G.SAVE_FILE.read_text("utf-8"))
        d.pop("_sum")
        d["version"] = 4
        G.SAVE_FILE.write_text(json.dumps(d), "utf-8")
        g2 = G.Game()
        self.assertTrue(g2.load())
        self.assertIsNone(g2.load_note)

    def test_backup_rotation_is_throttled(self):
        self.g.save()                                      # 2. kayıt: ilk yedek oluşur
        self.assertTrue(G.Game._backup_path(1).exists())
        self.g.save()
        self.assertFalse(G.Game._backup_path(2).exists())   # 10 dk dolmadan döndürülmez
        for _ in range(4):
            self._age_backup()
            self.g.save()
        self.assertEqual(len(self.g.backups()), 3)
        self.assertFalse(G.Game._backup_path(4).exists())

    def test_corrupt_main_recovers_from_backup(self):
        self.g.earn(1234)
        self.g.save()                                      # yedek1 = bu durum
        money = self.g.money
        self._age_backup()
        self.g.earn(999)
        self.g.save()                                      # yedek1 döner, ana kayıt yenilenir
        G.SAVE_FILE.write_text('{"agency": {"name": "TE', "utf-8")   # yarım yazılmış dosya
        g2 = G.Game()
        self.assertTrue(g2.has_save())
        self.assertTrue(g2.load())
        self.assertIn("yedek1", g2.load_note)
        self.assertEqual(g2.money, money)                  # en yeni sağlam yedek = son kayıttan önceki ana dosya
        self.assertTrue((self.dir / "kampanya.bozuk.json").exists())
        self.assertTrue(g2.save_summary() is not None)

    def test_load_specific_backup(self):
        self.g.save()
        m0 = self.g.money
        self._age_backup()
        self.g.earn(500)
        self.g.save()
        g2 = G.Game()
        self.assertTrue(g2.load(backup=1))
        self.assertEqual(g2.money, m0 + 0)
        self.assertIn("yedek1", g2.load_note)

    def test_delete_removes_backups(self):
        self.g.save()
        self.g.delete_save()
        self.assertFalse(self.g.has_save())

    def test_nova_notebook_travels_with_save(self):
        DS.LEARNER.observe(True)
        n = DS.LEARNER.count()
        self.assertGreater(n, len(DS.PROBES) + 4)          # sondalar + NASA/JPL/TÜBİTAK canlı kaynakları
        self.assertIn("exo", DS.LEARNER.facts)
        self.g.save()
        # başka cihaz: boş defter, aynı kayıt
        DS.LEARNER = DS.Learner(str(self.dir / "baska_cihaz.json"))
        self.assertEqual(DS.LEARNER.count(), 0)
        g2 = G.Game()
        self.assertTrue(g2.load())
        self.assertEqual(DS.LEARNER.count(), n)
        self.assertEqual(DS.LEARNER.pending(), 0)
        self.assertEqual(DS.LEARNER.count(), n)            # pending() deftere dokunmaz

    def test_pending_and_greeting(self):
        from aetherx import i18n
        from aetherx.nova_ai.engine import NovaAI
        old, i18n.LANG = i18n.LANG, "tr"
        self.addCleanup(setattr, i18n, "LANG", old)
        ai = NovaAI(self.g)
        k = DS.LEARNER.pending()
        self.assertGreater(k, 0)
        self.assertEqual(DS.LEARNER.count(), 0)
        self.assertIn(f"{k} yeni bilgi", ai.greet())
        DS.learn_answer(True, game=self.g)
        self.assertNotIn("yeni bilgi geldi", ai.greet())


class SettingsScreen(unittest.TestCase):
    def test_data_tab_with_backups_draws_and_restores(self):
        import aetherx.app as A
        d = Path(tempfile.mkdtemp())
        old = (G.SAVE_DIR, G.SAVE_FILE, DS.LEARNER)
        self.addCleanup(lambda: (setattr(G, "SAVE_DIR", old[0]), setattr(G, "SAVE_FILE", old[1]), setattr(DS, "LEARNER", old[2])))
        G.SAVE_DIR, G.SAVE_FILE = d, d / "kampanya.json"
        DS.LEARNER = DS.Learner(str(d / "n.json"))
        app = A.App(headless=True)
        app.game.new("TEST", (62, 230, 255))
        app.game.save()
        app.on_game_ready()
        app.go("settings", instant=True)
        app.scene.set_cat("data")
        import aetherx.scenes.settings_scene as SS
        last_y = app.scene.rows[-1][0]
        self.assertLessEqual(last_y + app.scene.row_h, SS.PY + SS.PH - 64)   # son satır alttaki kayıt yolu yazısına binmez
        app.update(1 / 60)
        app.draw()
        app.scene.load_backup(1)                           # 1. tık: onay ister
        self.assertIsNone(app.game.load_note)
        app.draw()
        app.scene.load_backup(1)                           # 2. tık: yükler
        self.assertIn("yedek1", app.game.load_note)
        app.update(1 / 60)
        app.draw()


if __name__ == "__main__":
    unittest.main()
