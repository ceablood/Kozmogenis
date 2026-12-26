# -*- coding: utf-8 -*-
"""Masaüstü paketi ve kaynak sayfası."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class DesktopTest(unittest.TestCase):
    def test_sources_page_rows(self):
        from aetherx.lang import t_more as T
        src, lim = T.ROWS[T.SOURCES], T.ROWS[T.LIMITS]
        self.assertTrue(src[0][0].startswith("Gezegen verileri") and src[-1][0].startswith("Bağımsız proje"))
        self.assertTrue(lim[0][0].startswith("Unreal") and lim[-1][0].startswith("3B kolonideki"))
        self.assertTrue(all(len(r) == 6 for r in T.ROWS))

    def test_science_table(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import bilimsel_dogrulama as B
        for name, _u, model, ref, _s, tol in B.rows():
            self.assertLessEqual(abs(model - ref) / ref * 100, tol, name)

    def test_selftest_leaves_player_save_alone(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, USERPROFILE=home)
            out = os.path.join(home, "rapor.txt")
            r = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--selftest", out], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(r.returncode, 0, text)
            self.assertFalse(os.path.exists(os.path.join(home, ".aetherx")))


if __name__ == "__main__":
    unittest.main()
