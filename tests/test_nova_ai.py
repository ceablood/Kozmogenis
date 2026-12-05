# -*- coding: utf-8 -*-
"""NOVA sohbet motoru testleri: niyet tanıma, bağlam, gerçek fizik değerleri, Türkçe ekler, sıralama sunucusu doğrulaması.
Çalıştırma: python -m unittest discover -s tests -v"""
import json
import time
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if "aetherx.config" not in sys.modules:                            # kayıtlar geçici dizine (gerçek ev dizini kirlenmesin)
    import tempfile
    os.environ["HOME"] = tempfile.mkdtemp(prefix="aetherx_test_")

from aetherx import i18n                                           # noqa: E402
from aetherx.nova_ai import NovaAI, lexicon as LX, physics as P    # noqa: E402
from aetherx.nova_ai import facts as F, concepts as CO             # noqa: E402


class Physics(unittest.TestCase):
    def test_earth_mars_hohmann(self):
        t = P.transfer("earth", "mars")
        self.assertAlmostEqual(t["days"], 259, delta=3)            # bilinen değer ~259 gün
        self.assertAlmostEqual(t["dv_depart"], 2945, delta=60)

    def test_synodic(self):
        self.assertAlmostEqual(P.synodic_days("earth", "mars"), 780, delta=5)

    def test_escape_and_orbit(self):
        self.assertAlmostEqual(P.escape_velocity("earth") / 1000, 11.2, delta=0.1)
        self.assertAlmostEqual(P.escape_velocity("moon") / 1000, 2.38, delta=0.05)
        self.assertAlmostEqual(P.orbital_velocity("earth", 400) / 1000, 7.67, delta=0.03)
        self.assertAlmostEqual(P.orbital_period("earth", 400) / 60, 92.6, delta=1.0)

    def test_surface_gravity_matches_table(self):
        # Gaz devleri hariç: NASA'nın 'g' değeri 1 bar düzeyinde ekvator yarıçapı + dönme etkisiyle verilir (μ/r² ortalama yarıçapta farklı).
        for k in ("earth", "moon", "mars", "venus", "mercury", "titan", "europa"):
            self.assertAlmostEqual(P.surface_gravity(k), F.BODIES[k]["g"], delta=F.BODIES[k]["g"] * 0.06, msg=k)

    def test_rocket_equation(self):
        self.assertAlmostEqual(P.tsiolkovsky(300, 100, 30), 300 * 9.80665 * 1.2039728, delta=1)
        self.assertEqual(P.tsiolkovsky(300, 10, 20), 0.0)

    def test_light_delay_mars(self):
        lo, hi = P.light_delay("earth", "mars")
        self.assertTrue(3 * 60 < lo < 5 * 60 and 20 * 60 < hi < 23 * 60)


class Lexicon(unittest.TestCase):
    def test_bodies(self):
        self.assertEqual(LX.find_bodies(LX.normalize("Mars'ta yerçekimi")), ["mars"])
        self.assertEqual(LX.find_bodies(LX.normalize("Dünya'dan Jüpiter'e kaç gün")), ["earth", "jupiter"])
        self.assertEqual(LX.find_bodies(LX.normalize("bu ay çok çalıştım")), [])       # "ay" = month
        self.assertEqual(LX.find_bodies(LX.normalize("Ay'da bir gün")), ["moon"])

    def test_suffixes(self):
        got = [LX.ek(n, c) for n, c in (("Mars", "da"), ("Venüs", "a"), ("Dünya", "in"), ("Ay", "da"), ("Jüpiter", "dan"))]
        self.assertEqual(got, ["Mars'ta", "Venüs'e", "Dünya'nın", "Ay'da", "Jüpiter'den"])

    def test_concepts(self):
        self.assertEqual(CO.find(LX.normalize("Delta-v nedir?")), "delta_v")
        self.assertEqual(CO.find(LX.normalize("what is a hohmann transfer")), "hohmann")


class Dialogue(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")

    def test_english_flow(self):
        i18n.set_lang("en")
        ai = NovaAI()
        self.assertIn("3.70 m/s²", ai.reply("What is the gravity on Mars?"))
        self.assertIn("Venus", ai.reply("and Venus?"))                                 # bağlam: aynı niyet, yeni cisim
        self.assertIn("464", ai.reply("What is the temperature there?"))              # bağlam: son cisim
        self.assertIn("Delta-v", ai.reply("what is delta-v?"))
        self.assertIn("days", ai.reply("How many days from Earth to Mars?"))
        self.assertIn("13.1 kg", ai.reply("How much does 80 kg weigh on the Moon?"))
        self.assertIn("3.78 km/s", ai.reply("rocket equation isp 320 mass 500 t dry 150 t"))
        self.assertIn("help", ai.reply("asdkjh"))

    def test_turkish_flow(self):
        i18n.set_lang("tr")
        ai = NovaAI()
        self.assertIn("Mars'ın yüzey çekimi 3,70", ai.reply("Mars'ta yerçekimi ne kadar?"))
        self.assertIn("Ay'ın yüzey çekimi", ai.reply("peki ya Ay?"))
        self.assertIn("29,5 gün", ai.reply("Ay'da bir gün ne kadar sürer"))
        self.assertIn("Apollo 11", ai.reply("Ay görevleri"))
        self.assertIn("ajans kurmalı", ai.reply("ne yapmalıyım"))                     # kampanya yokken dürüst yanıt

    def test_all_bodies_all_attrs(self):
        for lang in ("en", "tr"):
            i18n.set_lang(lang)
            ai = NovaAI()
            for b in F.BODIES:
                for a in ("facts", "gravity", "temp", "day", "year", "distance", "moons", "atmo", "size", "mass", "escape",
                          "missions", "hazards", "weight", "jump", "sunlight", "orbit_calc"):
                    out = getattr(ai, "a_" + a)(b, [], "")
                    self.assertTrue(isinstance(out, str) and len(out) > 10, (lang, b, a))


class GameAware(unittest.TestCase):
    def setUp(self):
        from aetherx import data as D
        from aetherx.game import Game
        from aetherx.nova import NovaBrain
        self.g = Game()
        self.g.new("ORION", (62, 230, 255))
        self.g.s["inventory"]["moon_rock"] = 40
        self.g.s["colonies"]["moon"] = {"planet": "moon", "founded": 1, "level": 1, "pop": 10.0, "happiness": 40.0,
                                        "buildings": {b["key"]: 1 for b in D.COLONY_BUILDINGS}, "storage": 0.0,
                                        "food": 60.0, "happy_buff": 0.0}
        self.brain = NovaBrain(self.g)

    def tearDown(self):
        i18n.set_lang("en")

    def test_state_answers(self):
        i18n.set_lang("en")
        ai = NovaAI(self.g, self.brain)
        self.assertIn("×40", ai.reply("my depot"))
        self.assertIn("Crew", ai.reply("my crew"))
        self.assertIn("RP", ai.reply("what to research"))
        self.assertIn("locked", ai.reply("what do I need to go to Mars?"))
        self.assertIn("Moon colony", ai.reply("how is my moon colony"))
        self.assertIn("Fuel", ai.reply("my fuel"))
        self.assertIn("PROGRAM", ai.reply("my satellites"))
        self.g.s["agency"]["money"] = 50000
        self.g.s["buildings"]["pads"] = 2
        __import__("random").seed(5)
        self.assertTrue(self.g.space_launch("sonda_mars")[0])
        r = ai.reply("space program")
        self.assertTrue("in transit" in r or "lost" in r, r)
        i18n.set_lang("tr")
        ai = NovaAI(self.g, self.brain)
        self.assertIn("Ay kolonisi", ai.reply("Ay kolonim nasıl"))
        self.assertIn("Koloni kurmak", ai.reply("Ay'da koloni nasıl kurulur"))

    def test_quiz_and_convert(self):
        i18n.set_lang("en")
        ai = NovaAI()
        q = ai.reply("quiz")
        self.assertTrue(q.startswith("Question:"))
        kind, ans = ai.quiz.pending[1], ai.quiz.pending[2]
        reply = {"body": {"saturn": "Saturn", "mercury": "Mercury", "venus": "Venus", "ganymede": "Ganymede"}.get(ans, "x")}.get(kind, str(ans))
        self.assertTrue(ai.reply(reply).startswith("Correct"))
        self.assertIn("28,080 km/h", ai.reply("7.8 km/s in km/h"))
        self.assertIn("93.1 K", ai.reply("-180 C to kelvin"))


class LeaderboardServer(unittest.TestCase):
    def test_clean(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))
        import leaderboard_server as LS
        ok = LS.clean({"id": "a1b2c3d4e5f60718", "name": "ORION", "score": 1200, "money": 5000, "level": 2, "colonies": 1})
        self.assertIsNotNone(ok)
        self.assertIsNone(LS.clean({"id": "not hex!", "name": "x", "score": 1}))
        self.assertIsNone(LS.clean({"id": "a1b2c3d4e5f60718", "name": "x", "score": -5}))


if __name__ == "__main__":
    unittest.main()


class RealDataAndMind(unittest.TestCase):
    """TÜİK/NASA veri yolları, sinir ağı ve duygu modeli (ağ isteği yapılmaz: canlı yenileme kapatılır)."""

    @classmethod
    def setUpClass(cls):
        from aetherx.nova_ai import live as LV
        cls._orig = LV.LIVE.refresh
        LV.LIVE.refresh = lambda kind: None

    @classmethod
    def tearDownClass(cls):
        from aetherx.nova_ai import live as LV
        LV.LIVE.refresh = cls._orig
        i18n.set_lang("en")

    def test_tuik_values_come_from_file(self):
        import json
        from aetherx.nova_ai import tuik as TU
        d = json.load(open(TU._PATH, encoding="utf-8"))
        ist = d["indicators"]["NufusToplam"]["values"][33][-1]
        tot = sum(v[-1] for v in d["indicators"]["NufusToplam"]["values"])
        i18n.set_lang("tr")
        txt = TU.answer(LX.normalize("İstanbul'un nüfusu kaç"), True)[0]
        self.assertIn(f"{ist:,}".replace(",", "."), txt)
        self.assertIn(f"{tot:,}".replace(",", "."), TU.answer(LX.normalize("Türkiye nüfusu"), True)[0])
        self.assertNotIn("NufusErkek", d["indicators"])                         # tutarsız portal verisi alınmadı
        self.assertIn("uydurmam", TU.answer(LX.normalize("Türkiye ortanca yaş"), True)[0])

    def test_province_matching(self):
        from aetherx.nova_ai import tuik as TU
        P = lambda q: TU.find_province(LX.normalize(q))
        self.assertEqual(P("Ankara'nın ortanca yaşı"), 5)
        self.assertEqual(P("İzmir'de doğurganlık"), 34)
        self.assertIsNone(P("karşı tarafın nüfusu"))
        self.assertIsNone(P("bölüm nüfusu"))

    def test_neural_net_generalises(self):
        from aetherx.nova_ai import engine as E
        net = E.get_net()
        self.assertGreater(net.train_acc, 0.95)
        for q, want in (("venüste yer çekimi nasıl", "gravity"), ("dünyaya yakın geçecek asteroitler", "asteroids"),
                        ("depomda ne var", "depot"), ("başarı ihtimalim ne", "chance"), ("orman yangınları", "earth_events")):
            self.assertEqual(net.predict(LX.normalize(q))[0][0], want, q)
        self.assertEqual(len(net.last_hidden), 48)

    def test_respond_has_confidence_and_think_time(self):
        i18n.set_lang("en")
        ai = NovaAI()
        r = ai.respond("What is the gravity on Mars?")
        self.assertEqual(r["intent"], "gravity")
        self.assertGreater(r["conf"], 0.85)
        self.assertTrue(0.3 < r["think"] <= 3.2)
        self.assertIn("exoplanets", ai.reply("how many exoplanets are known").lower())
        self.assertIn("snapshot", ai.reply("how many exoplanets are known"))               # canlı yoksa açıkça söyler
        r = ai.respond("qwzx plorf")
        self.assertIsNone(r["intent"])

    def test_mind_reacts_to_game_events(self):
        from aetherx.game import Game
        from aetherx.nova_ai.mind import Mind
        g = Game()
        g.new("ORION", (62, 230, 255))
        m = Mind()
        m.update(0.0, g)
        joy0, sad0 = m.e["joy"], m.e["sadness"]
        g.s["stats"]["success"] += 1
        m.update(0.0, g)
        self.assertGreater(m.e["joy"], joy0)
        g.s["stats"]["fail"] += 1
        m.update(0.0, g)
        self.assertGreater(m.e["sadness"], sad0)
        for _ in range(600):
            m.update(1.0)                                                        # 10 dk sonra tabana döner
        self.assertAlmostEqual(m.e["sadness"], 0.05, delta=0.02)

    def test_turkish_number_suffix(self):
        self.assertEqual([LX.num_ek(x) for x in ("0,9", "18,3", "0,2", "40", "6")], ["u", "ü", "si", "ı", "sı"])


class Multilingual(unittest.TestCase):
    """NOVA Almanca/Fransızca/İspanyolca/Rusça: tablo tutarlılığı ve geniş tarama (hiçbir yanıt İngilizce kalmamalı)."""

    @classmethod
    def setUpClass(cls):
        from aetherx.nova_ai import live as LV
        cls._orig = LV.LIVE.refresh
        LV.LIVE.refresh = lambda kind: None

    @classmethod
    def tearDownClass(cls):
        from aetherx.nova_ai import live as LV
        LV.LIVE.refresh = cls._orig
        i18n.set_lang("en")

    def test_tables_complete_and_placeholders_match(self):
        import re
        from aetherx.nova_ai import tx_engine, tx_kb
        for T in (tx_engine.T, tx_kb.T):
            for en, tgt in T.items():
                self.assertEqual(len(tgt), 4, en)
                want = sorted(re.findall(r"\{\d+\}", en))
                for t in tgt:
                    self.assertTrue(t.strip(), en)
                    self.assertEqual(sorted(re.findall(r"\{\d+\}", t)), want, (en, t))

    def test_sweep_all_languages(self):
        import tempfile
        from aetherx import data as D
        from aetherx.game import Game
        from aetherx.nova import NovaBrain
        from aetherx.nova_ai import tx, facts as FF
        g = Game()
        g.new("ORION", (62, 230, 255))
        g.s["inventory"]["moon_rock"] = 12
        g.hire(D.CREW_TYPES[0]["key"])
        g.s["colonies"]["moon"] = {"planet": "moon", "founded": 1, "level": 1, "pop": 10.0, "happiness": 30.0,
                                   "buildings": {b["key"]: 1 for b in D.COLONY_BUILDINGS}, "storage": 0.0, "food": 60.0,
                                   "happy_buff": 0.0}
        attrs = ("facts", "gravity", "temp", "day", "year", "distance", "moons", "atmo", "size", "mass", "escape",
                 "missions", "hazards", "weight", "jump", "sunlight", "orbit_calc")
        for lang in ("de", "fr", "es", "ru"):
            i18n.set_lang(lang)
            tx.MISSES.clear()
            ai = NovaAI(g, NovaBrain(g))
            for b in FF.BODIES:
                for a in attrs:
                    self.assertTrue(getattr(ai, "a_" + a)(b, [], ""))
            for fn in (lambda: ai.transfer(["earth", "mars"]), lambda: ai.transfer(["earth", "moon"]),
                       lambda: ai.delay(["earth", "mars"]), lambda: ai.compare(["jupiter", "saturn"]),
                       lambda: ai.rocket_eq(LX.normalize("isp 320 500 t 150 t"), LX.numbers(LX.normalize("isp 320 500 t 150 t"))),
                       lambda: ai.chance("mars"), lambda: ai.overview(), lambda: ai.help(), lambda: ai.identity(),
                       lambda: ai.greet()):
                self.assertTrue(fn())
            for intent in ("depot", "fuel_now", "crew_now", "research_next", "design_check", "money_now", "score_now",
                           "game_time", "colonies"):
                ai._colony_body = "moon"
                self.assertTrue(ai.game_answer(intent))
            for key in CO.CONCEPTS:
                self.assertTrue(ai.concept(key))
            from aetherx.nova_ai import howto as HT, live as LVm, tuik as TU, gamestate as GS
            for key in HT.HOWTO:
                self.assertTrue(ai.howto(key))
            LVm.asteroids(False); LVm.exoplanets(False); LVm.earth_events(False)
            LVm.impact_risk(False); LVm.fireballs(False); LVm.tubitak_news(False, "cagri")
            TU.data()["_live"] = "2026-11-28 12:00"
            TU.source_line(False)
            TU.data().pop("_live", None)
            for q in ("Ankara", "Türkiye", "en kalabalık il", "Türkiye ortanca yaş"):
                TU.answer(LX.normalize(q + " nüfus" if q != "Türkiye ortanca yaş" else q), False)
            TU.answer(LX.normalize("en genç il ortanca yaş en düşük"), False)
            for p in ("mars", "venus", "jupiter"):
                GS.target_plan(ai, g, p)
            ai.mind.e["sadness"] = 0.9
            ai.mind.opener(False); ai.mind.label(False); ai.mind.chips(False); ai.mind.hedge(0.7, False); ai.mind.hedge(0.5, False)
            for _ in range(12):
                ai.quiz.new_question()
                ai.reply("skip")
            self.assertEqual(sorted(tx.MISSES), [], lang)

    def test_understands_questions_in_each_language(self):
        cases = {"de": [("Wie groß ist die Schwerkraft auf dem Mars?", "gravity"), ("Was ist ein schwarzes Loch?", "concept"),
                        ("Bevölkerung von Istanbul", "tuik"), ("Asteroiden in Erdnähe", "asteroids")],
                 "fr": [("Quelle est la gravité sur Mars ?", "gravity"), ("Combien de lunes a Saturne ?", "moons"),
                        ("population d'Istanbul", "tuik")],
                 "es": [("¿Cuál es la gravedad en Marte?", "gravity"), ("población de Estambul", "tuik"),
                        ("¿Cuántos exoplanetas hay?", "exoplanets")],
                 "ru": [("Какая гравитация на Марсе?", "gravity"), ("Что такое дельта-v?", "concept"),
                        ("население Стамбула", "tuik"), ("Сколько дней лететь от Земли до Марса?", "transfer")]}
        for lang, qs in cases.items():
            i18n.set_lang(lang)
            ai = NovaAI()
            for q, want in qs:
                self.assertEqual(ai.respond(q)["intent"], want, (lang, q))
        i18n.set_lang("de")
        self.assertIn("3,70 m/s²", NovaAI().reply("Schwerkraft auf dem Mars"))
        i18n.set_lang("ru")
        self.assertIn("км/с", NovaAI().reply("Сколько дней лететь от Земли до Марса?"))


class TuikExtended(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")

    def test_new_indicators_consistent(self):
        from aetherx.nova_ai import tuik as TU
        d = TU.data()
        for k in ("Evlilik", "OkumaYazmaOran", "AlinanGoc", "VerilenGoc", "BagimlilikToplam", "BagimlilikYasli"):
            self.assertIn(k, d["indicators"])
            self.assertEqual(len(d["indicators"][k]["values"]), 81)
        a, v = d["indicators"]["AlinanGoc"]["values"], d["indicators"]["VerilenGoc"]["values"]
        for j in range(len(d["indicators"]["AlinanGoc"]["years"])):
            self.assertEqual(sum(x[j] for x in a), sum(x[j] for x in v))           # iç göç: alınan = verilen
        lit = [x[-1] for x in d["indicators"]["OkumaYazmaOran"]["values"]]
        self.assertTrue(all(80 <= x <= 100 for x in lit))

    def test_net_migration_answers(self):
        from aetherx.nova_ai import tuik as TU
        self.assertIn("sıfırdır", TU.answer(LX.normalize("Türkiye net göç"), True)[0])
        txt = TU.answer(LX.normalize("Ankara net göç"), True)[0]
        self.assertIn("Hesaplandı", txt)
        self.assertIn("%43,9", TU.answer(LX.normalize("Hakkari bağımlılık oranı"), True)[0])


class VoiceTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")

    def test_clean_reads_units_and_drops_sources(self):
        from aetherx import voice as V
        t = V.clean("Mars'ın yüzey çekimi 3,70 m/s²; ~-65 °C. (NASA, canlı veri, 2026)\n• Kaynak: TÜİK portalı.", "tr")
        self.assertIn("metre bölü saniye kare", t)
        self.assertIn("eksi 65 derece", t)
        self.assertNotIn("NASA, canlı", t)
        self.assertNotIn("Kaynak", t)
        self.assertLessEqual(len(V.clean("Uzun cümle. " * 100, "tr")), V.MAX_CHARS)

    def test_web_engine_builds_speech_call(self):
        import types
        from aetherx import voice as V
        calls = []

        class W:
            def eval(self, js):
                calls.append(js)

            def __getattr__(self, k):
                return "Microsoft Emel (tr-TR)"
        old_web, old_pf = V.WEB, sys.modules.get("platform")
        sys.modules["platform"] = types.SimpleNamespace(window=W())
        V.WEB = True
        try:
            i18n.set_lang("tr")
            v = V.Voice()
            self.assertEqual(v.engine, "web")
            self.assertTrue(v.speak("Merhaba ORION, 3,70 m/s².", 0.5))
            js = calls[-1]
            self.assertIn("SpeechSynthesisUtterance", js)
            self.assertIn('"tr"', js)
            self.assertIn("metre bölü saniye kare", js.encode().decode("unicode_escape") if "\\u" in js else js)
        finally:
            V.WEB = old_web
            if old_pf is None:
                sys.modules.pop("platform", None)
            else:
                sys.modules["platform"] = old_pf

    def test_desktop_without_model_falls_back(self):
        from aetherx import voice as V
        if V.Voice.model_path():
            self.skipTest("bu makinede Türkçe ses modeli kurulu")
        self.assertFalse(V.Voice().speak("Merhaba"))      # gerçek ses yok -> çağıran bip çalar


from aetherx.nova_ai import live as LV  # noqa: E402


class LiveSourcesTest(unittest.TestCase):
    """Canlı kaynaklar: ağ kullanılmaz; ayrıştırıcılar gerçek yanıt biçimleriyle, yanıtlar anlık görüntüyle sınanır."""
    @classmethod
    def setUpClass(cls):
        cls._orig = LV.LIVE.refresh
        LV.LIVE.refresh = lambda kind: None

    @classmethod
    def tearDownClass(cls):
        LV.LIVE.refresh = cls._orig
        i18n.set_lang("en")

    def test_snapshots_answer_honestly(self):
        for fn, src in ((LV.impact_risk, "NASA"), (LV.fireballs, "NASA"), (LV.tubitak_news, "TÜBİTAK")):
            txt, conf = fn(True)
            self.assertIn(f"({src}, oyunla gelen", txt)
            self.assertGreater(conf, 0.5)
        self.assertIn("Torino", LV.impact_risk(True)[0])

    def test_parsers(self):
        rss = ('<?xml version="1.0"?><rss><channel><item><title>4004 Çağrısı Yayınlandı</title><link>https://tubitak.gov.tr/x</link>'
               '<description>&lt;time datetime="2026-11-13T14:13:47+03:00"&gt;&lt;/time&gt;&lt;div class="field--name-field-ozet x"&gt;'
               'Bilim &amp;amp; toplum &lt;b&gt;özeti&lt;/b&gt;&lt;/div&gt;</description></item></channel></rss>')
        it = LV.parse_rss(rss)["items"][0]
        self.assertEqual((it["date"], it["title"]), ("2026-11-13", "4004 Çağrısı Yayınlandı"))
        self.assertIn("özeti", it["summary"])
        sen = LV._parse("sentry", json.dumps({"data": [
            {"fullname": "(2010 RF12)", "ip": "0.1", "ps_cum": "-2.9", "ts_max": "0", "diameter": "0.007", "range": "2095-2122"},
            {"fullname": "29075 (1950 DA)", "ip": "3.4e-04", "ps_cum": "-0.98", "ts_max": None, "diameter": "1.3", "range": "2880-2880"}]}))
        self.assertEqual(sen["items"][0]["des"], "29075 (1950 DA)")
        self.assertEqual(sen["items"][0]["range"], "2880")
        self.assertEqual(sen["top_ip"][0]["des"], "2010 RF12")
        fb = LV._parse("fireball", json.dumps({"fields": ["date", "energy", "impact-e", "lat", "lat-dir", "lon", "lon-dir", "alt", "vel"],
                                                "data": [["2026-10-04 03:14:45", "5.4", "0.18", "41.8", "S", "173.1", "W", "26.9", None]]}))
        self.assertEqual((fb["items"][0]["lat"], fb["items"][0]["lon"]), (-41.8, -173.1))

    def test_tuik_live_refresh_updates_memory(self):
        from aetherx.nova_ai import tuik as TU
        d = TU.data()
        key = "NufusToplam"
        ind = d["indicators"][key]
        old = [list(r) for r in ind["values"]], list(ind["years"]), TU.LIVE_STATE.copy()

        def fake(url):
            if key not in url:
                raise OSError("ağ yok")
            return json.dumps({"sureler": ind["years"], "veriler": [{"duzeyKodu": i + 1, "veri": r[:-1] + [r[-1] + 1]}
                                                                     for i, r in enumerate(ind["values"])]})
        wait = TU.RETRY_WAIT
        TU.RETRY_WAIT = 0.0
        try:
            TU.LIVE_STATE["t"] = 0
            self.assertTrue(TU.refresh_live(fetch=fake))
            for _ in range(200):
                if not TU.LIVE_STATE["busy"]:
                    break
                time.sleep(0.05)
            self.assertEqual(TU.LIVE_STATE["done"], 1)
            self.assertEqual(ind["values"][5][-1], old[0][5][-1] + 1)       # Ankara son yıl +1
            self.assertIn("canlı veri", TU.source_line(True))
            with self.assertRaises(ValueError):
                TU.parse_portal(json.dumps({"sureler": [2024], "veriler": [{"duzeyKodu": 1, "veri": [1]}]}))
        finally:
            TU.RETRY_WAIT = wait
            ind["values"], ind["years"] = old[0], old[1]
            TU.LIVE_STATE.clear(); TU.LIVE_STATE.update(old[2])
            d.pop("_live", None)

    def test_routes_new_questions(self):
        from aetherx import data as D  # noqa: F401
        from aetherx.game import Game
        from aetherx.nova import NovaBrain
        from aetherx.nova_ai import tuik as TU
        old = TU.refresh_live
        TU.refresh_live = lambda *a, **k: False
        try:
            g = Game()
            g.new("ORION", (62, 230, 255))
            cases = {"tr": (("Dünyaya asteroit çarpacak mı?", "Torino ölçeğinde"), ("son bolid nerede düştü", "bolid"),
                            ("TÜBİTAK'ta ne var", "TÜBİTAK'ın son")),
                     "de": (("Einschlagsrisiko eines Asteroiden", "Turiner Skala"), ("gab es einen Feuerball", "Feuerball"),
                            ("TÜBİTAK Neuigkeiten", "Meldungen von TÜBİTAK")),
                     "ru": (("был ли болид", "болид"), ("угроза столкновения с астероидом", "Туринской шкале"))}
            for lg, qs in cases.items():
                i18n.set_lang(lg)
                ai = NovaAI(g, NovaBrain(g))
                for q, want in qs:
                    r = ai.respond(q)
                    self.assertIn(want, r["text"] if isinstance(r, dict) else r, (lg, q))
        finally:
            TU.refresh_live = old


class DwarfPlanetsColonyEvolution(unittest.TestCase):
    """5.1: cüce gezegenler, Atlas ile aynı uydu sayıları, koloni yaşam desteği ve evrim kavramı."""

    def setUp(self):
        i18n.set_lang("tr")

    def tearDown(self):
        i18n.set_lang("en")

    def test_new_bodies_physics_consistent(self):
        G = 6.674e-11
        for k in ("haumea", "makemake", "eris", "charon"):
            b = F.BODIES[k]
            m, r = b["mass"] * 1e24, b["radius"] * 1e3
            self.assertAlmostEqual(G * m / r ** 2, b["g"], delta=0.02, msg=k)
            self.assertAlmostEqual((2 * G * m / r) ** 0.5 / 1e3, b["esc"], delta=0.02, msg=k)
        self.assertEqual(F.BODIES["charon"]["parent"], "pluto")

    def test_moon_counts_match_atlas(self):
        from aetherx import atlas as AT
        for k in ("jupiter", "saturn", "uranus", "neptune", "pluto", "haumea", "makemake", "eris"):
            body = next(b for b in AT.BODIES if b["key"] == k) if isinstance(AT.BODIES, list) else AT.BODIES[k]
            n = next(v for lab, v in body["facts"] if lab == "Uydu sayısı")
            self.assertEqual(str(F.BODIES[k]["moons"]), n, k)

    def test_eris_not_confused_with_turkish_verb(self):
        self.assertEqual(LX.find_bodies(LX.normalize("Mars'a erişim ne kadar sürer")), ["mars"])
        self.assertEqual(LX.find_bodies(LX.normalize("Eris'in kaç uydusu var")), ["eris"])
        self.assertIn("eris", LX.find_bodies(LX.normalize("Wie groß ist die Schwerkraft auf Eris?")))

    def test_concepts(self):
        ai = NovaAI()
        self.assertIn("Haumea", ai.respond("cüce gezegen nedir")["text"])
        self.assertIn("adaptif radyasyon", ai.respond("adaptif radyasyon nedir")["text"])

    def test_colony_life_in_answer(self):
        from aetherx.game import Game
        from aetherx.nova import NovaBrain
        g = Game()
        g.new("ORION", (1, 2, 3))
        g.s["agency"]["money"] = 10 ** 6
        g.found_colony("moon")
        c = g.colony("moon")
        c["broken"] = {"oxygen": 1}
        c["crisis"] = {"key": "spe", "left": 10}
        from aetherx.nova_ai import gamestate as GS
        ai = NovaAI(g, NovaBrain(g))
        txt = GS.colony_detail(ai, g, "moon")
        for w in ("Enerji", "oksijen", "mSv", "parçacık", "ONAR", "Radyasyon Kalkanı"):
            self.assertIn(w, txt)

    def test_mind_worries_on_colony_crisis(self):
        from aetherx.game import Game
        from aetherx.nova_ai.mind import Mind
        g = Game()
        g.new("ORION", (1, 2, 3))
        g.s["agency"]["money"] = 10 ** 6
        g.found_colony("mars")
        m = Mind()
        m.update(0, g)
        w0 = m.e["worry"]
        g.colony("mars")["crisis"] = {"key": "dust", "left": 100}
        m.update(0, g)
        self.assertGreater(m.e["worry"], w0 + 0.2)
