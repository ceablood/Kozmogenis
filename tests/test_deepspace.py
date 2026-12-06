# -*- coding: utf-8 -*-
"""Derin uzay verisi: ayrıştırıcılar (gerçek yanıt biçimleriyle), konum taşıma, NOVA niyetleri, bilgi defteri,
altı dilde eksiksiz çeviri ve Uzay Programı > DERİN UZAY ekranı."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from aetherx.core.api import API  # noqa: E402
from aetherx.nova_ai import deepspace as DS  # noqa: E402

API.refresh = lambda *a, **k: None        # testler ağa çıkmaz: yalnız oyunla gelen anlık görüntü

HZ = {"result": "header\n Date__(UT)__HR:MN, , , hEcl-Lon,hEcl-Lat, r, rdot, delta, deldot, 1-way_down_LT,\n$$SOE\n"
                " 2026-Dec-06 00:00, , , 255.1234, 34.5678, 172.5508315054, 16.8815341,  173.356130180515, 18.1004558,"
                "  1441.75897112,\n 2026-Dec-07 00:00, , , 255.1, 34.5, 172.56, 16.88, 173.36, 17.67, 1441.84,\n$$EOE\n"}
DSN = """<dsn>
<station name="cdscc" friendlyName="Canberra" timeUTC="1796535626000" timeZoneOffset="39600000"/>
<dish name="DSS43" activity="Spacecraft Telemetry, Tracking, and Command">
  <downSignal active="true" signalType="data" dataRate="40" band="X" power="-160" spacecraft="VGR1" spacecraftID="-31"/>
  <downSignal active="false" signalType="none" dataRate="0" band="S" power="0" spacecraft="VGR1" spacecraftID="-31"/>
  <target name="VGR1" id="31" uplegRange="2.59e10" downlegRange="2.59e10" rtlt="173000"/>
</dish>
<dish name="DSS35" activity="Engineering Upgrades"><target name="DSN" id="99" uplegRange="-1" downlegRange="-1" rtlt="-1"/></dish>
</dsn>"""
RSS = """<rss><channel>
<item><title>Pillars of gas</title><link>https://esawebb.org/images/potm2611e/</link>
<description>&lt;p&gt;A close-up of a nebula.&lt;/p&gt;</description><pubDate>Thu, 03 Dec 2026 10:00:00 +0100</pubDate>
<enclosure url="https://cdn.esawebb.org/archives/images/screen/potm2611e.jpg" type="image/jpeg"/></item>
<item><title>Newsletter</title><link>https://esahubble.org/images/ST-ECF-Newsletters-Banner/</link>
<pubDate>Mon, 02 Nov 2026 18:42:48 +0100</pubDate><enclosure url="https://x/b.jpg"/></item>
</channel></rss>"""


class Parsers(unittest.TestCase):
    def test_horizons(self):
        d = DS.parse_horizons(json.dumps(HZ))
        self.assertAlmostEqual(d["delta_au"], 173.356130180515)
        self.assertAlmostEqual(d["lt_min"], 1441.75897112)
        self.assertAlmostEqual(d["lon"], 255.1234)
        self.assertEqual(d["date"], "2026-12-06")
        # ışık süresi uzaklıkla tutarlı: 173,356 AB / c = 1441,8 dk
        self.assertAlmostEqual(d["delta_au"] * DS.AU_KM / DS.C_KMS / 60, d["lt_min"], delta=0.5)
        with self.assertRaises(ValueError):
            DS.parse_horizons(json.dumps({"result": "No ephemeris for target"}))

    def test_dsn(self):
        d = DS.parse_dsn(DSN)
        self.assertEqual(len(d["links"]), 1)                  # bakımdaki DSS35 (DSN, id 99) atlanır
        l = d["links"][0]
        self.assertEqual((l["sc"], l["name"], l["station"], l["dish"], l["rate"]), ("VGR1", "Voyager 1", "Canberra", "DSS43", 40.0))
        self.assertEqual(l["rtlt_s"], 173000.0)
        self.assertTrue(d["time_utc"].startswith("2026-12-0"))

    def test_esa_feed(self):
        d = DS.parse_images(RSS)
        self.assertEqual([x["id"] for x in d["items"]], ["potm2611e"])   # bülten afişi bilim görüntüsü değil
        x = d["items"][0]
        self.assertEqual((x["date"], x["desc"]), ("2026-12-03", "A close-up of a nebula."))

    def test_bundled_snapshot(self):
        s = DS.snapshot()
        self.assertEqual(len(s["hz"]), len(DS.PROBES))
        self.assertGreater(s["hz"]["voyager1"]["delta_au"], 150)
        self.assertTrue(s["dsn"]["links"])
        for w in ("webb", "hubble"):
            items = s["img_" + w]["items"]
            self.assertTrue(items)
            self.assertTrue(DS.thumb_path(items[0]["id"]), "en yeni görüntünün küçük resmi oyunla gelmeli")


class Physics(unittest.TestCase):
    def test_extrapolation_uses_range_rate(self):
        d0 = DS.snapshot()["hz"]["voyager1"]
        d1, tag, _w, ex = DS.position("voyager1", now=d0["t"] + 365.25 * 86400)
        # Voyager 1 bir yılda ~3,8 AB uzaklaşır (Δ̇ ≈ 18 km/s)
        self.assertAlmostEqual(d1["delta_au"] - d0["delta_au"], d0["deldot"] * 365.25 * 86400 / DS.AU_KM, places=6)
        self.assertTrue(3.0 < d1["delta_au"] - d0["delta_au"] < 4.5)
        h0 = DS.snapshot()["hz"]["hubble"]
        h1 = DS.position("hubble", now=h0["t"] + 86400 * 30)[0]
        self.assertEqual(h1["delta_au"], h0["delta_au"])     # yörüngedeki araç doğrusal taşınmaz

    def test_planet_longitudes_match_orbiters(self):
        s = DS.snapshot()["hz"]
        t = s["jwst"]["t"]
        diff = lambda a, b: abs((a - b + 180) % 360 - 180)
        self.assertLess(diff(DS.planet_lon("earth", t), s["jwst"]["lon"]), 3.0)       # JWST, Dünya'nın arkasında L2'de
        self.assertLess(diff(DS.planet_lon("mars", t), s["mro"]["lon"]), 12.0)        # dış merkezlilik ihmal (VARSAYIM)
        self.assertLess(diff(DS.planet_lon("jupiter", t), s["juno"]["lon"]), 8.0)


class Nova(unittest.TestCase):
    def setUp(self):
        self.book = DS.Learner(os.path.join(tempfile.mkdtemp(), "b.json"))
        self._old = DS.LEARNER
        DS.LEARNER = self.book

    def tearDown(self):
        DS.LEARNER = self._old

    def test_intents(self):
        from aetherx.nova_ai.engine import NovaAI
        ai = NovaAI()
        cases = [("Voyager 1 nerede?", "Voyager 1"), ("James Webb ne kadar uzakta", "L2"), ("DSN şu an kiminle konuşuyor", "Derin Uzay"),
                 ("son webb görüntüsü", "James Webb: en yeni"), ("uzay sondaları nerede", "İzlediğim"),
                 ("NOVA'yı güncelle", "yeni bilgi"), ("ne öğrendin", "Son öğrendiklerim"), ("hubble nerede", "yükseklikte")]
        for q, want in cases:
            self.assertIn(want, ai.reply(q), q)
        self.assertIn("Voyager 2", ai.reply("peki voyager 2"))
        self.assertNotIn("Voyager", ai.reply("Mars'ta yerçekimi ne kadar"))

    def test_learner_only_records_changes(self):
        n1 = self.book.observe(True)
        self.assertGreater(len(n1), len(DS.PROBES))
        self.assertEqual(self.book.observe(True), [])
        again = DS.Learner(self.book.path)                    # defter diskten geri yüklenir
        self.assertEqual(again.count(), self.book.count())

    def test_learn_rewards_research_points(self):
        from aetherx.game import Game
        g = Game()
        g.new("TEST", (62, 230, 255))
        rp0 = g.s["agency"]["rp"]
        DS.learn_answer(True, self.book, game=g)
        self.assertEqual(g.s["agency"]["rp"] - rp0, 30)       # sınır: aktarım başına en çok 30
        DS.learn_answer(True, self.book, game=g)
        self.assertEqual(g.s["agency"]["rp"] - rp0, 30)       # yeni veri yoksa puan yok

    def test_all_languages_translate(self):
        from aetherx import i18n
        from aetherx.nova_ai import tx
        from aetherx.nova_ai.engine import NovaAI
        old = i18n.LANG
        try:
            for lang in ("de", "fr", "es", "ru"):
                i18n.LANG = lang
                tx.MISSES.clear()
                for p in DS.PROBES:
                    DS.probe_answer(p[0], False)
                DS.dsn_answer(False); DS.images_answer(False); DS.overview_answer(False)
                book = DS.Learner(os.path.join(tempfile.mkdtemp(), "b.json"))
                DS.learned_answer(False, book)
                DS.learn_answer(False, book); DS.learn_answer(False, book); DS.learned_answer(False, book)
                NovaAI().help()
                self.assertEqual(sorted(tx.MISSES), [], lang)
        finally:
            i18n.LANG = old


class Screen(unittest.TestCase):
    def test_deep_space_tab_draws(self):
        import aetherx.app as A
        from aetherx import spaceprog as SP
        app = A.App(headless=True)
        app.game.new("TEST", (62, 230, 255))
        app.on_game_ready()
        app.go("program", instant=True)
        app.scene.set_cat(len(SP.CATEGORIES))
        for p in DS.PROBES:
            app.scene.deep.pick(p[0])
            app.update(1 / 60)
            app.draw()
        for _ in range(7):
            app.scene.deep.cycle(1)
            app.draw()
        app.scene.set_cat(0)                                  # normal sekmeye dönüş bozulmaz
        app.update(1 / 60)
        app.draw()


if __name__ == "__main__":
    unittest.main()
