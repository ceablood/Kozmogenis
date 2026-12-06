# -*- coding: utf-8 -*-
"""
NOVA SOHBET MOTORU — serbest metinli soruları anlar ve yanıtlar.
Akış: normalize -> varlıklar (gök cismi, sayılar) -> niyet puanlama -> yanıtlayıcı -> bağlam belleği.
Yanıt dili oyunun diline göre seçilir: Türkçe ya da İngilizce (diğer dillerde İngilizce yanıt verilir).
Kaynaklar: facts.py (NASA gerçek veri), physics.py (formüller), concepts.py (sözlük), howto.py (oyun rehberi),
ve canlı oyun durumu (game.Game).
"""
import random

from .. import i18n
from . import concepts as CO
from . import facts as F
from . import howto as HT
from . import lexicon as LX
from . import physics as P
from . import gamestate as GS
from .quiz import Quiz, convert
from . import tuik as TU
from . import live as LV
from . import deepspace as DS
from .mind import Mind
from . import tx as TX
from .neural import IntentNet, build_dataset

# niyet -> anahtar sözcükler (normalize, kök ya da tam)
INTENT_WORDS = {
    "greet": ("merhaba", "selam", "hello", "hi", "hey", "gunaydin", "iyi aksamlar", "good morning", "hallo", "bonjour", "hola",
              "privet", "naber", "nasilsin", "how are you"),
    "thanks": ("tesekkur", "sagol", "eyvallah", "thanks", "thank you", "thx", "danke", "merci", "gracias", "spasibo"),
    "identity": ("sen kimsin", "kimsin", "who are you", "what are you", "nova kim", "adin ne", "your name", "nesin"),
    "help": ("yardim", "help", "ne yapabilirsin", "what can you do", "neler sorabilirim", "komut", "commands", "ornek"),
    "gravity": ("yercekimi", "yer cekimi", "cekim kuvveti", "cekimi nasil", "cekim", "gravity", "g kuvveti", "kutle cekimi", "gravitasyon", "schwerkraft", "gravite", "gravedad"),
    "temp": ("sicaklik", "derece", "sicak", "soguk", "temperature", "temp", "hot", "cold", "isi"),
    "day": ("gun uzunlugu", "bir gun", "gunu", "day length", "how long is a day", "donus", "rotation", "sol"),
    "year": ("bir yil", "yili", "yil uzunlugu", "year", "yorunge suresi", "orbital period", "gunes etrafinda"),
    "distance": ("uzaklik", "mesafe", "ne kadar uzak", "kac km", "distance", "how far", "far"),
    "moons": ("uydu", "uydusu", "moons", "satellites", "kac uydu", "how many moons"),
    "atmo": ("atmosfer", "hava", "atmosphere", "air", "gaz", "basinc", "pressure", "nefes", "breathe"),
    "size": ("buyukluk", "buyuk", "boyut", "yaricap", "cap", "size", "radius", "diameter", "big", "kucuk", "small"),
    "mass": ("kutle", "mass", "agir", "heavy"),
    "escape": ("kacis", "escape"),
    "missions": ("gorevler", "gorev", "mission", "missions", "kim gitti", "who visited", "visited", "tarih", "history",
                 "arac", "probe", "sonda", "rover", "gezgin", "ziyaret"),
    "hazards": ("tehlike", "zorluk", "riskler", "hazard", "danger", "dangers", "challenge", "yasanabilir", "habitable",
                "yasayabilir", "survive", "hayatta"),
    "compare": ("karsilastir", "kiyasla", "compare", "versus", "vs", "fark", "difference", "hangisi"),
    "transfer": ("transfer", "yolculuk", "ne kadar surer", "kac gun", "gitmek", "gidis", "how long", "travel", "trip",
                 "ulasmak", "varmak", "reach", "fly to", "gitsem"),
    "delay": ("gecikme", "delay", "sinyal", "signal", "iletisim", "communication", "radyo", "radio", "isik ne kadar", "light time"),
    "weight": ("kilom", "kac kilo", "agirligim", "weight", "weigh", "tartilir", "kilo gelir"),
    "jump": ("ziplama", "zipla", "jump", "sicrama"),
    "sunlight": ("gunes isigi", "isinim", "sunlight", "solar flux", "irradiance", "panel verimi", "gunes enerjisi ne kadar"),
    "rocket_eq": ("roket denklemi", "tsiolkovsky", "rocket equation", "delta v hesapla", "dv hesapla", "isp"),
    "orbit_calc": ("yorunge hizi", "orbital velocity", "orbit speed", "yorunge periyodu", "orbital period at", "yorungede"),
    "facts": ("hakkinda", "anlat", "bilgi", "tell me", "about", "nedir", "what is", "facts", "ilginc", "interesting", "bahset"),
    # oyun
    "advice": ("ne yapmaliyim", "ne yapayim", "tavsiye", "oneri", "advice", "what should i do", "next step", "siradaki"),
    "suggest": ("gorev oner", "nereye gideyim", "where should i go", "suggest mission", "hedef oner", "nereye"),
    "forecast": ("tahmin", "forecast", "hava durumu", "firtina ne zaman", "when storm", "uzay havasi"),
    "best_time": ("en iyi firlatma", "ne zaman firlatayim", "best launch", "when to launch", "firlatma saati"),
    "status": ("durum", "durumum", "status", "rapor", "report", "ozet", "summary", "nasil gidiyor", "how am i doing"),
    "colonies": ("kolonilerim", "koloniler nasil", "my colonies", "colony status", "koloni durumu"),
    "money_now": ("ne kadar param", "kac param", "how much money", "bakiye", "balance", "kasam"),
    "score_now": ("skorum", "puanim", "my score", "siram", "my rank", "kacinci"),
    "game_time": ("saat kac", "oyun saati", "what time", "hangi gun", "kacinci gun", "game time"),
    "joke": ("saka", "fikra", "joke", "funny", "komik", "guldur"),
    "depot": ("depo", "depom", "depot", "my depot", "envanter", "inventory", "madenlerim", "storage", "neyim var", "stok", "my minerals"),
    "fuel_now": ("yakitim", "yakit durumu", "ne kadar yakit", "fuel level", "my fuel", "fuel status", "yakit kaldi"),
    "space_now": ("uydularim", "uydularım", "uzay programi", "uzay programı", "sondalarim", "sondalarım", "teleskoplarim",
                  "teleskoplarım", "my satellites", "space program", "my probes", "my telescopes"),
    "crew_now": ("ekibim", "murettebatim", "astronotlarim", "my crew", "crew status", "kim hasta", "who is sick", "ekip durumu"),
    "research_next": ("ne arastirayim", "hangi arastirma", "what to research", "research next", "arastirma oner",
                      "sonraki arastirma", "which research", "arastirma durumu", "research status"),
    "design_check": ("roketim", "tasarimim", "my rocket", "my design", "rocket check", "tasarim kontrol", "roketimi kontrol",
                     "roket hazir mi", "is my rocket ready", "check my rocket"),
    "plan": ("ne lazim", "ne gerekli", "neler gerekli", "unlock", "kilidi", "kilidini", "how do i get to", "how to reach",
             "gidebilir miyim", "can i go", "nasil giderim", "what do i need", "requirements", "gereksinim"),
    "quiz": ("bana soru sor", "soru sor", "quiz", "bilgi yarismasi", "test me", "sinav", "trivia", "yarisma"),
    "asteroids": ("asteroit", "asteroid", "yakin gecis", "close approach", "dunyaya yaklasan", "near earth", "neo",
                  "gok tasi yaklasiyor", "yaklasan asteroit"),
    "impact_risk": ("carpacak mi", "will it hit", "carpma olasiligi", "carpma riski", "impact risk", "impact probability",
                    "sentry", "dunyaya carpar mi", "dunyaya carpacak", "tehlikeli asteroit", "hazardous asteroid", "torino",
                    "palermo"),
    "fireballs": ("bolid", "fireball", "fireballs", "ates topu", "meteor patlamasi", "gokyuzunde patlayan", "atmosferde patlayan",
                  "goktasi dustu", "gok tasi dustu", "meteor dustu", "bolide"),
    "tubitak_news": ("tubitak", "tubitak haber", "tubitak duyuru", "tubitak cagri", "tubitak destek", "tubitakta ne var",
                     "turkiye bilim haberleri"),
    "exoplanets": ("kac otegezegen", "otegezegen sayisi", "how many exoplanets", "exoplanet count", "kac gezegen kesfedildi",
                   "kesfedilen gezegen", "otegezegen kesfi"),
    "earth_events": ("dogal afet", "orman yangini", "orman yanginlari", "yanginlar", "yangin", "wildfire", "wildfires", "fires", "eonet", "dogal olay", "natural events", "volkan",
                     "yanardag", "kasirga", "hurricane", "dunyada neler oluyor", "what is happening on earth", "sel", "flood"),
    "deep_dsn": ("dsn", "derin uzay agi", "deep space network", "kiminle konusuyor", "hangi araclarla konusuyor", "antenler",
                 "who is dsn talking to", "dsn now", "goldstone", "canberra anteni", "madrid anteni"),
    "deep_images": ("webb goruntusu", "hubble goruntusu", "teleskop goruntusu", "son goruntu", "yeni goruntu", "en yeni goruntu",
                    "webb fotografi", "hubble fotografi", "telescope image", "latest image", "webb image", "hubble image",
                    "uzay fotografi", "teleskoplar ne gordu", "what did webb see", "goruntuler"),
    "deep_list": ("sondalar nerede", "uzay sondalari", "aktif sondalar", "where are the probes", "space probes", "derin uzay",
                  "sondalar ne kadar uzakta", "deep space", "izledigin araclar", "uzay araclari nerede"),
    "deep_learn": ("nova guncelle", "novayi guncelle", "nova yi guncelle", "kendini guncelle", "update nova", "update yourself",
                   "veriyi aktar", "verileri aktar", "yeni verileri ogren", "learn new data", "bilgini guncelle", "veri aktar"),
    "deep_learned": ("ne ogrendin", "neler ogrendin", "what did you learn", "bilgi defteri", "defterin", "son ogrendiklerin",
                     "what have you learned"),
    "probe": tuple(a for p in DS.PROBES for a in p[7]) + ("voyager",),
    "chance": ("ihtimal", "ihtimalim", "basari ihtimali", "basari ihtimalim", "olasilik", "sans", "basarir miyim", "basarir mi", "chance", "probability", "odds", "riskli mi",
               "basari orani", "will i succeed", "will it work", "tutar mi"),
    "convert": ("kac km/sa", "kac km/s", "kac km", "kac kelvin", "kelvin", "fahrenheit", "convert", "cevir", "in km",
                "in km/h", "to km"),
}

# Almanca, Fransızca, İspanyolca, Rusça anahtar sözcükler (normalize edilmiş: küçük harf, aksansız; Rusçada ≥5 harfli
# sözcükler önek olarak da eşleşir: "гравитац" -> гравитация/гравитации)
INTENT_WORDS_ML = {
    "greet": ("hallo", "guten tag", "servus", "bonjour", "salut", "bonsoir", "hola", "buenos dias", "buenas", "привет",
              "здравствуй", "добрый день"),
    "thanks": ("danke", "vielen dank", "merci", "gracias", "muchas gracias", "спасибо", "благодарю"),
    "identity": ("wer bist du", "was bist du", "qui es tu", "qui etes vous", "quien eres", "que eres", "кто ты", "что ты такое"),
    "help": ("hilfe", "was kannst du", "aide", "que sais tu faire", "ayuda", "que puedes hacer", "помощь", "помоги", "что ты умеешь"),
    "gravity": ("schwerkraft", "anziehungskraft", "gravitation", "pesanteur", "gravedad", "гравитац", "сила тяжести", "притяжени"),
    "temp": ("temperatur", "wie heiss", "wie kalt", "temperature", "quelle temperature", "temperatura", "que temperatura",
             "температур", "насколько жарко", "насколько холодно"),
    "day": ("tageslange", "ein tag", "duree du jour", "un jour", "duracion del dia", "un dia", "сутки", "длина дня", "день на"),
    "year": ("ein jahr", "umlaufzeit", "une annee", "periode orbitale", "un ano", "periodo orbital", "один год", "год на",
             "период обращения"),
    "distance": ("entfernung", "abstand", "wie weit", "a quelle distance", "loin", "distancia", "que tan lejos", "a que distancia",
                 "расстояни", "как далеко"),
    "moons": ("monde", "wie viele monde", "lunes", "combien de lunes", "lunas", "cuantas lunas", "спутник", "сколько спутников"),
    "atmo": ("atmosphare", "luft", "atmosphere", "air", "atmosfera", "aire", "атмосфер", "воздух", "давлени"),
    "size": ("grosse", "wie gross", "durchmesser", "taille", "diametre", "tamano", "que tan grande", "diametro", "размер",
             "диаметр", "насколько больш"),
    "mass": ("masse", "masa", "сколько весит планета", "масса"),
    "escape": ("fluchtgeschwindigkeit", "vitesse de liberation", "velocidad de escape", "вторая космическая", "скорость убегания"),
    "missions": ("missionen", "sonden", "wer war dort", "missions", "sondes", "misiones", "sondas", "миссии", "аппараты",
                 "кто летал"),
    "hazards": ("gefahren", "gefahrlich", "risiken", "dangers", "dangereux", "risques", "peligros", "peligroso", "riesgos",
                "опасност", "опасно", "риски"),
    "compare": ("vergleiche", "vergleich", "comparer", "compare", "comparar", "compara", "сравни", "сравнени"),
    "transfer": ("wie lange", "wie viele tage", "reise", "flug zum", "combien de temps", "combien de jours", "voyage",
                 "cuanto tarda", "cuantos dias", "viaje", "сколько лететь", "сколько дней", "перелет", "полет до"),
    "delay": ("verzogerung", "signal", "funksignal", "delai", "signal radio", "retraso", "senal", "задержк", "сигнал"),
    "weight": ("wie viel wiege", "wiegen", "gewicht", "combien pese", "poids", "cuanto peso", "peso", "сколько буду весить",
               "вес", "весит"),
    "jump": ("springen", "sprung", "sauter", "saut", "saltar", "salto", "прыгн", "прыжок"),
    "sunlight": ("sonnenlicht", "sonneneinstrahlung", "ensoleillement", "luz solar", "солнечный свет", "освещенност"),
    "rocket_eq": ("raketengleichung", "equation de la fusee", "ecuacion del cohete", "уравнение циолковского"),
    "orbit_calc": ("bahngeschwindigkeit", "vitesse orbitale", "velocidad orbital", "орбитальная скорость"),
    "facts": ("erzahl", "uber", "was ist", "parle moi", "qu est ce que", "hablame", "que es", "расскажи", "что такое"),
    "advice": ("was soll ich tun", "rat", "tipp", "que dois je faire", "conseil", "que debo hacer", "consejo",
               "что мне делать", "совет"),
    "suggest": ("mission vorschlagen", "wohin soll ich", "suggere une mission", "ou aller", "sugiere una mision", "adonde voy",
                "предложи миссию", "куда лететь"),
    "forecast": ("vorhersage", "weltraumwetter", "sturm", "prevision", "meteo spatiale", "tempete", "pronostico",
                 "clima espacial", "tormenta", "прогноз", "космическая погода", "буря"),
    "best_time": ("beste startzeit", "wann starten", "meilleure heure", "quand lancer", "mejor hora", "cuando lanzar",
                  "лучшее время запуска", "когда запускать"),
    "status": ("status", "bericht", "statut", "rapport", "estado", "informe", "статус", "отчет", "как дела у агентства"),
    "colonies": ("meine kolonien", "mes colonies", "mis colonias", "мои колонии"),
    "money_now": ("wie viel geld", "kontostand", "combien d argent", "solde", "cuanto dinero", "saldo", "сколько денег", "баланс"),
    "score_now": ("mein punktestand", "mein rang", "mon score", "mon rang", "mi puntuacion", "mi puesto", "мой счет", "мое место"),
    "game_time": ("wie spat", "spielzeit", "quelle heure", "quelle heure est il", "que hora", "hora del juego", "который час",
                  "игровое время"),
    "joke": ("witz", "erzahl einen witz", "blague", "raconte une blague", "chiste", "cuentame un chiste", "шутк", "анекдот"),
    "depot": ("mein depot", "lager", "lagerbestand", "mon depot", "stock", "mi deposito", "almacen", "склад", "запасы"),
    "fuel_now": ("treibstoff", "mein treibstoff", "carburant", "mon carburant", "combustible", "mi combustible", "топливо"),
    "space_now": ("meine satelliten", "raumfahrtprogramm", "mes satellites", "programme spatial", "mis satelites",
                  "programa espacial", "мои спутники", "космическая программа"),
    "crew_now": ("meine crew", "besatzung", "mon equipage", "equipage", "mi tripulacion", "tripulacion", "мой экипаж", "экипаж"),
    "research_next": ("was soll ich erforschen", "forschung", "que rechercher", "recherche", "que investigo", "investigacion",
                      "что исследовать", "исследовани"),
    "design_check": ("pruf meine rakete", "meine rakete", "verifie ma fusee", "ma fusee", "revisa mi cohete", "mi cohete",
                     "проверь мою ракету", "моя ракета"),
    "plan": ("was brauche ich", "freischalten", "que faut il", "debloquer", "que necesito", "desbloquear", "что нужно",
             "как открыть"),
    "quiz": ("quiz", "quizz", "frag mich", "interroge moi", "preguntame", "викторин", "задай вопрос"),
    "asteroids": ("asteroid", "asteroiden", "erdnah", "asteroide", "asteroides", "geocroiseur", "cercanos a la tierra",
                  "астероид", "сближени"),
    "impact_risk": ("einschlag", "einschlagsrisiko", "einschlagswahrscheinlichkeit", "risque d impact", "probabilite d impact",
                    "riesgo de impacto", "probabilidad de impacto", "столкновени", "угроза столкновения"),
    "deep_dsn": ("dsn now", "deep space network", "reseau deep space", "red de espacio profundo", "сеть дальней связи", "dsn"),
    "deep_images": ("webb bild", "hubble bild", "neuestes bild", "image de webb", "image de hubble", "derniere image",
                    "imagen del webb", "imagen del hubble", "ultima imagen", "снимок уэбба", "снимок хаббла", "последний снимок"),
    "deep_list": ("raumsonden", "wo sind die sonden", "sondes spatiales", "ou sont les sondes", "sondas espaciales",
                  "donde estan las sondas", "космические зонды", "где зонды"),
    "deep_learn": ("nova aktualisieren", "aktualisiere nova", "mets nova a jour", "actualiza a nova", "обнови nova", "обнови нову"),
    "deep_learned": ("was hast du gelernt", "qu as tu appris", "que aprendiste", "что ты узнала", "что ты узнал"),
    "fireballs": ("feuerball", "feuerkugel", "boliden", "boule de feu", "bolide", "bola de fuego", "bolido", "болид", "огненный шар"),
    "tubitak_news": ("tubitak", "тюбитак"),
    "exoplanets": ("exoplaneten", "wie viele exoplaneten", "exoplanetes", "combien d exoplanetes", "exoplanetas",
                   "cuantos exoplanetas", "экзопланет"),
    "earth_events": ("waldbrand", "waldbrande", "naturereignis", "naturkatastrophe", "feux de foret", "incendies", "catastrophe",
                     "incendios", "incendio forestal", "desastre natural", "пожар", "стихийн", "природные события"),
    "chance": ("chance", "wahrscheinlichkeit", "schaffe ich", "probabilite", "chances", "vais je reussir", "probabilidad",
               "posibilidad", "lo lograre", "шанс", "вероятност", "получится ли"),
}
for _k, _v in INTENT_WORDS_ML.items():
    INTENT_WORDS[_k] = tuple(INTENT_WORDS.get(_k, ())) + _v

# Genel sözcüklerle tetiklenen niyetler daha düşük ağırlık alır (özgül niyet kazansın)
INTENT_WEIGHT = {"facts": 0.4, "status": 0.8, "distance": 0.9, "size": 0.8, "mass": 0.8, "transfer": 0.9, "joke": 1.3, "impact_risk": 1.3}

# Bir niyet bir gök cismi gerektiriyorsa (bağlamdan da gelebilir)
BODY_INTENTS = {"gravity", "temp", "day", "year", "distance", "moons", "atmo", "size", "mass", "escape", "missions", "hazards",
                "weight", "jump", "sunlight", "orbit_calc", "facts"}
SMALL = {"greet", "thanks", "identity", "help", "joke", "quiz", "convert", None}
_NET = None
import threading as _threading
_NET_LOCK = _threading.Lock()


def get_net():
    """Sinir ağı tek sefer eğitilir (sabit tohum) ve tüm NOVA örnekleri tarafından paylaşılır."""
    global _NET
    if _NET is not None:
        return _NET
    with _NET_LOCK:
        if _NET is not None:
            return _NET
        from . import facts as _F
        extra = {"concept": [kw for kws, _, _ in CO.CONCEPTS.values() for kw in kws[:3]],
                 "howto": [f"nasil {kw}" for kws, _ in HT.HOWTO.values() for kw in kws[:2]] +
                          [f"how do i {kw}" for kws, _ in HT.HOWTO.values() for kw in kws[:1]],
                 "tuik": [kw for kws, *_ in TU.IND.values() for kw in kws[:3]] +
                         ["turkiye nufusu", "istanbul nufusu", "ankara ortanca yas", "en kalabalik il", "il nufusu"]}
        names = [n for k, b in _F.BODIES.items() for n in b["name"]]
        X, Y, classes = build_dataset(INTENT_WORDS, extra, [LX.normalize(n) for n in names])
        net = IntentNet()
        net.train(X, Y, classes)
        _NET = net
    return _NET


GAME_INTENTS = {"advice", "suggest", "forecast", "best_time", "status", "colonies", "money_now", "score_now", "game_time",
                "depot", "fuel_now", "crew_now", "space_now", "research_next", "design_check"}

JOKES = [("Astronotlar neden asla çay içmez? Çünkü bardaklar yörüngeye girer.", "Why don't astronauts drink tea? The cups keep going into orbit."),
         ("Bir atom diğerine: 'Bir elektronumu kaybettim!' — 'Emin misin?' — 'Evet, pozitifim.'",
          "One atom to another: 'I lost an electron!' 'Are you sure?' 'Yes, I'm positive.'"),
         ("Ay neden hiç aç değil? Çünkü hep dolunay.", "Why is the Moon never hungry? It's always full."),
         ("Uzayda kimse seni duyamaz; ama hesaplarını yine de iki kez kontrol ederim.",
          "In space no one can hear you scream, but I still double-check your math.")]


class NovaAI:
    """Tek oturumluk sohbet beyni. game: game.Game (None olabilir: menüde genel bilgi)."""

    def __init__(self, game=None, brain=None, mind=None):
        self.mind = mind or Mind()
        self.game = game
        self.brain = brain                 # nova.NovaBrain (oyun durumuna dayalı tavsiyeler)
        self.last_body = None
        self.last_intent = None
        self.turns = 0
        self.quiz = Quiz()

    # ------------------------------------------------------------- dil
    @property
    def tr_(self):
        return i18n.LANG == "tr"

    def L(self, pair):
        return pair[0] if self.tr_ else TX.translate(pair[1])

    def nm(self, key):
        return TX.body_name(key, F.name(key, "tr" if self.tr_ else "en"))

    # ------------------------------------------------------------- ana giriş
    def respond(self, text):
        """Tam yanıt: {'text', 'intent', 'conf', 'think' (sn), 'mood', 'probs' (ağın ilk 3 tahmini)}."""
        self._conf, self._intent, self._probs, self._fallback = 1.0, None, [], False
        out = self._core(text)
        intent, conf = self._intent, self._conf
        if self._fallback:
            intent, conf = None, 0.0
        self.mind.hear(LX.normalize(text or ""), intent)
        pre = ""
        if intent not in SMALL and intent is not None:
            pre = self.mind.opener(self.tr_) + self.mind.hedge(conf, self.tr_)
        return {"text": pre + out, "intent": intent, "conf": conf, "think": self.mind.think_time(intent, len(text or "")),
                "mood": self.mind.face(), "probs": self._probs}

    def reply(self, text):
        return self.respond(text)["text"]

    def _core(self, text):
        text = (text or "").strip()
        if not text:
            return self.L(("Bir şey yazmadın. Örneğin: 'Mars'ta yerçekimi ne kadar?'", "You didn't type anything. Try: 'What is the gravity on Mars?'"))
        self.turns += 1
        norm = LX.normalize(text)
        if self.quiz.pending:                                   # bekleyen yarışma sorusu: önce yanıt olarak değerlendir
            self._intent = "quiz"
            if LX.has_any(norm, ("pas", "gec", "skip", "pass", "cevap ne", "answer", "bilmiyorum", "don't know", "dont know")):
                expl = self.quiz.skip()
                return self.L(("Doğru yanıt: ", "The answer is: ")) + self.L(expl) + "." + self.L((" Yeni soru için 'soru sor' yaz.", " Type 'quiz' for another."))
            if LX.numbers(norm) or LX.find_bodies(norm) or len(LX.tokens(norm)) <= 3:
                ok, expl = self.quiz.check(text)
                head = self.L(("Doğru! ", "Correct! ")) if ok else self.L(("Yanlış. ", "Not quite. "))
                return (head + self.L(("Yanıt: ", "Answer: ")) + self.L(expl) + "." +
                        self.L((f" Skorun {self.quiz.score}/{self.quiz.asked}. Devam için 'soru sor'.",
                                f" Score {self.quiz.score}/{self.quiz.asked}. Type 'quiz' to continue.")))
            self.quiz.pending = None
        conv = convert(norm, self.tr_) if LX.has_any(norm, INTENT_WORDS["convert"]) or "=" in text else None
        if conv:
            self._intent = "convert"
            return TX.loc(conv)
        bodies = LX.find_bodies(norm)
        nums = LX.numbers(norm)
        if not bodies and TU.wants_tuik(norm):                 # TÜİK il/Türkiye istatistiği
            ans = TU.answer(norm, self.tr_)
            if ans:
                self._intent, self._conf = "tuik", ans[1]
                self.last_intent = "tuik"
                return ans[0]
        intent, score = self.classify(norm, bodies, nums)
        self._conf = min(0.99, 0.8 + 0.08 * score) if intent else 0.0
        # sinir ağı: kurallar bir şey bulamazsa ya da ağ çok farklı bir şeyden çok eminse onun kararı
        try:
            preds = get_net().predict(norm)
        except Exception:
            preds = []
        self._probs = preds[:3]
        if preds:
            top, p = preds[0]
            if intent is None and p >= 0.4:
                intent, self._conf = top, p
            elif intent == top:
                self._conf = max(self._conf, p)
            elif p > 0.85 and score < 1.6 and top != "facts":
                intent, self._conf = top, p
        if intent == "tuik":
            ans = TU.answer(norm, self.tr_)
            if ans:
                self._intent = "tuik"
                return ans[0]
            intent = None
        # "peki ya Mars?" / "what about Venus?" -> önceki niyeti yeni cisimle tekrarla
        if intent in (None, "facts") and bodies and self.last_intent in BODY_INTENTS and LX.has_any(
                norm, ("peki", "ya", "what about", "and", "how about", "ayrica", "bunu", "onun", "its", "und", "was ist mit", "et", "et pour",
                       "y", "y en", "и", "а", "а на")) and len(LX.tokens(norm)) <= 5:
            intent = self.last_intent
        if not bodies and self.last_intent in BODY_INTENTS and "ay" in LX.tokens(norm) and len(LX.tokens(norm)) <= 4:
            bodies = ["moon"]                              # "peki ya Ay?" — kısa takip sorusunda Ay = Moon
            if intent is None:
                intent = self.last_intent
        pronoun = LX.has_any(norm, ("onun", "orada", "orasi", "bunun", "its", "it", "there", "peki", "ya", "what about", "how about"))
        if intent in BODY_INTENTS and not bodies and self.last_body and (intent != "facts" or pronoun):
            bodies = [self.last_body]
        try:
            out = self.dispatch(intent, norm, bodies, nums, text)
        except Exception as ex:            # hesap/veri hatası sohbeti kırmasın
            out = self.L(("Bunu hesaplarken bir sorun çıktı", "Something went wrong while working that out")) + f" ({type(ex).__name__})."
        if bodies:
            self.last_body = bodies[-1] if intent in ("transfer", "delay", "compare") else bodies[0]
        if intent:
            self.last_intent = intent
        self._intent = intent
        return out

    # ------------------------------------------------------------- niyet
    def classify(self, norm, bodies, nums):
        scores = {}
        toks = set(LX.tokens(norm))
        stems_ = set(LX.stems(norm))
        for intent, words in INTENT_WORDS.items():
            s = 0.0
            for w in words:
                if " " in w:
                    if w in norm:
                        s += 2.0 + 0.1 * len(w)
                elif w in toks:
                    s += 1.5
                elif w in stems_ or (len(w) >= 5 and any(t.startswith(w) for t in toks)):
                    s += 1.0
            if s:
                scores[intent] = s * INTENT_WEIGHT.get(intent, 1.0)
        # bağlam ipuçları
        if len(bodies) >= 2:
            if "transfer" in scores or LX.has_any(norm, ("dan", "den", "from", "to", "e", "a")):
                scores["transfer"] = scores.get("transfer", 0) + 0.8
            if "delay" in scores:
                scores["delay"] += 1.5
            if "compare" in scores:
                scores["compare"] += 1.5
        if "transfer" in scores and len(bodies) < 2 and not LX.has_any(norm, ("dan", "den", "tan", "ten", "from", "to", "a", "e", "ya", "ye")):
            scores["transfer"] *= 0.4                      # "Ay'da bir gün ne kadar sürer" yolculuk sorusu değil
        pk = DS.find_probe(norm)
        if pk:
            self._probe = pk
            img = LX.has_any(norm, ("goruntu", "goruntusu", "fotograf", "fotografi", "image", "images", "photo", "resim"))
            if img and pk in ("jwst", "hubble"):
                scores["deep_images"] = scores.get("deep_images", 0) + 4.0
            else:
                scores["probe"] = scores.get("probe", 0) + 3.5
        if "impact_risk" in scores and "asteroids" in scores:   # "asteroit çarpma riski": risk sorusu, geçiş listesi değil
            scores["impact_risk"] += scores["asteroids"]
        if bodies and not scores:
            scores["facts"] = 0.5
        if nums and ("rocket_eq" in scores or LX.has_any(norm, ("isp",))):
            scores["rocket_eq"] = scores.get("rocket_eq", 0) + 2.0
        if nums and bodies and "weight" in scores:
            scores["weight"] += 1.0
        if CO.find(norm) and not bodies and not any(k in scores for k in GAME_INTENTS | {"rocket_eq", "weight"}):
            scores["concept"] = 1.6 + (1.0 if LX.has_any(norm, ("nedir", "what is", "ne demek", "explain", "acikla", "meaning", "was ist", "was bedeutet",
                                              "qu est ce que", "c est quoi", "que es", "que significa", "что такое", "что значит")) else 0)
        if HT.find(norm) and LX.has_any(norm, ("nasil", "how", "how do", "how to", "nereden", "ne ise yarar", "nasil yapilir", "where")):
            scores["howto"] = scores.get("howto", 0) + 2.6
        if not scores:
            return None, 0
        intent = max(scores, key=scores.get)
        return intent, scores[intent]

    def dispatch(self, intent, norm, bodies, nums, raw):
        b = bodies[0] if bodies else None
        self._colony_body = b
        own = LX.has_any(norm, ("kolonim", "kolonimiz", "my", "benim", "bizim", "our", "mein", "meine", "meiner", "unsere", "ma",
                                "mon", "mes", "notre", "mi", "mis", "nuestra", "мой", "моя", "мои", "наша"))
        colw = ("koloni", "kolonim", "kolonimiz", "kolonisi", "colony", "base", "us", "kolonie", "mondkolonie", "marskolonie",
                "colonie", "colonia", "колония", "колонии", "колонию")
        if b and self.game and self.game.s and (LX.has_any(norm, colw) or any("kolonie" in t for t in LX.tokens(norm))) \
                and (intent not in ("howto", "concept") or own):
            if self.game.colony(b) if b in F.GAME_TARGETS else None:
                intent = "colonies"
        if intent == "greet":
            return self.greet()
        if intent == "thanks":
            return self.L(random.choice([("Rica ederim. Yörüngede görüşürüz.", "You're welcome. See you in orbit."),
                                         ("Her zaman. Başka sorun var mı?", "Any time. Anything else?")]))
        if intent == "facts" and not bodies:
            return self.fallback(norm)
        if intent == "identity":
            return self.identity()
        if intent == "help":
            return self.help()
        if intent == "joke":
            return self.L(random.choice(JOKES))
        if intent == "asteroids":
            txt, c = LV.asteroids(self.tr_)
            self._conf = max(self._conf, c) if self._conf else c
            return txt
        if intent == "impact_risk":
            return LV.impact_risk(self.tr_)[0]
        if intent == "fireballs":
            return LV.fireballs(self.tr_)[0]
        if intent == "probe":
            pk = DS.find_probe(norm) or getattr(self, "_probe", None) or "voyager1"
            self._probe = pk
            return DS.probe_answer(pk, self.tr_)[0]
        if intent == "deep_dsn":
            return DS.dsn_answer(self.tr_)[0]
        if intent == "deep_images":
            pk = DS.find_probe(norm)
            return DS.images_answer(self.tr_, {"jwst": "webb", "hubble": "hubble"}.get(pk))[0]
        if intent == "deep_list":
            return DS.overview_answer(self.tr_)[0]
        if intent == "deep_learn":
            return DS.learn_answer(self.tr_, game=self.game)[0]
        if intent == "deep_learned":
            return DS.learned_answer(self.tr_)[0]
        if intent == "tubitak_news":
            return LV.tubitak_news(self.tr_, norm)[0]
        if intent == "exoplanets":
            return LV.exoplanets(self.tr_)[0]
        if intent == "earth_events":
            return LV.earth_events(self.tr_, norm)[0]
        if intent == "chance":
            return self.chance(b)
        if intent == "quiz":
            q = self.quiz.new_question()
            return self.L(("Soru: ", "Question: ")) + self.L(q) + self.L((" (Bilmiyorsan 'pas' yaz.)", " (Type 'skip' if you don't know.)"))
        if intent == "convert":
            return self.L(("Çevirmek için sayı ve birim yaz: ör. '7,8 km/s kaç km/sa', '5 AU kaç km', '-180 derece kelvin'.",
                           "Give a number and unit, e.g. '7.8 km/s in km/h', '5 AU in km', '-180 C to kelvin'."))
        if intent == "plan" and self.game and self.game.s:
            tb = next((x for x in bodies if x in F.GAME_TARGETS), None)
            if tb:
                return GS.target_plan(self, self.game, tb)
        if intent == "plan":
            intent = "hazards" if bodies else "help"
            if intent == "help":
                return self.help()
        if intent == "concept":
            return self.concept(CO.find(norm))
        if intent == "howto":
            return self.howto(HT.find(norm))
        if intent in GAME_INTENTS:
            return self.game_answer(intent)
        if intent == "rocket_eq":
            return self.rocket_eq(norm, nums)
        if intent == "transfer":
            return self.transfer(bodies)
        if intent == "delay":
            return self.delay(bodies)
        if intent == "compare":
            return self.compare(bodies)
        if intent in BODY_INTENTS:
            if not b:
                return self.L(("Hangi gök cismini soruyorsun? Örneğin Ay, Mars, Venüs, Jüpiter, Titan, Europa.",
                               "Which body do you mean? For example the Moon, Mars, Venus, Jupiter, Titan or Europa."))
            return getattr(self, "a_" + intent)(b, nums, norm)
        return self.fallback(norm)

    # ------------------------------------------------------------- sohbet
    def greet(self):
        n = self.game.name if self.game and self.game.s else None
        if n:
            out = self.L((f"Merhaba {n}! Bana gezegenleri, roket fiziğini ya da ajansının durumunu sorabilirsin.",
                          f"Hello {n}! Ask me about planets, rocket physics or your agency's status."))
            k = DS.LEARNER.pending()
            if k:
                out += " " + self.L((f"Son aktarımdan beri sondalardan ve teleskoplardan {k} yeni bilgi geldi; 'NOVA'yı güncelle' dersen öğrenirim.",
                                     f"{k} new facts have arrived from probes and telescopes since the last transfer; say 'update NOVA' and I'll learn them."))
            return out
        return self.L(("Merhaba! Ben NOVA. Bana uzayla ilgili her şeyi sorabilirsin.", "Hello! I'm NOVA. Ask me anything about space."))

    def identity(self):
        return self.L(("Ben NOVA, ajansının yapay zekâ asistanıyım. Bilgilerim NASA'nın gezegen verilerine, gerçek yörünge mekaniği "
                       "formüllerine ve oyunundaki canlı duruma dayanıyor. İnternete bağlı değilim; bilmediğimi uydurmam.",
                       "I'm NOVA, your agency's AI assistant. My knowledge comes from NASA planetary data, real orbital mechanics "
                       "formulas and your live game state. I'm not connected to the Internet, and I won't make up what I don't know."))

    def help(self):
        return self.L(("Şunları sorabilirsin:\n• 'Mars'ta yerçekimi ne kadar?' · 'Titan hakkında anlat'\n• 'Dünya'dan Jüpiter'e kaç gün?' · "
                       "'Mars ile iletişim gecikmesi'\n• '80 kg Ay'da kaç kilo?' · 'Isp 320 kütle 500 ton boş 150 ton roket denklemi'\n"
                       "• 'Delta-v nedir?' · 'Para nasıl kazanırım?' · 'Ne yapmalıyım?' · 'Durum raporu'\n"
                       "• 'Depom' · 'Ekibim' · 'Ne araştırayım?' · 'Roketimi kontrol et' · 'Mars'a gitmek için ne lazım?'\n"
                       "• 'Soru sor' (bilgi yarışması) · '7,8 km/s kaç km/sa' · '5 AU kaç km'",
                       "You can ask:\n• 'What is the gravity on Mars?' · 'Tell me about Titan'\n• 'How many days from Earth to Jupiter?' · "
                       "'Signal delay to Mars'\n• 'How much does 80 kg weigh on the Moon?' · 'rocket equation isp 320 mass 500 t dry 150 t'\n"
                       "• 'What is delta-v?' · 'How do I earn money?' · 'What should I do?' · 'Status report'\n"
                       "• 'My depot' · 'My crew' · 'What to research?' · 'Check my rocket' · 'What do I need to go to Mars?'\n"
                       "• 'Quiz' (trivia) · '7.8 km/s in km/h' · '5 AU in km'")) + "\n" + \
            self.L(("• 'Voyager 1 nerede?' · 'DSN kiminle konuşuyor?' · 'Son Webb görüntüsü' · 'NOVA'yı güncelle' · 'Ne öğrendin?'",
                    "• 'Where is Voyager 1?' · 'Who is DSN talking to?' · 'Latest Webb image' · 'Update NOVA' · 'What did you learn?'"))

    def overview(self):
        """Güneş Sistemi özeti (gerçek veri): gezegenler, Güneş'e uzaklık ve uydu sayısı."""
        rows = []
        for k in ("mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune"):
            b = F.BODIES[k]
            rows.append(TX.loc(f"{self.nm(k)} ({self._n(b['a_au'], 2)} AU, {b['moons']} ") + self.L(("uydu", "moons")) + ")")
        return self.L(("Güneş Sistemi'nde 8 gezegen var: ", "The Solar System has 8 planets: ")) + ", ".join(rows) + ". " + \
            self.L(("Hangisini merak ediyorsan adını yaz; çekimini, sıcaklığını, görevlerini anlatayım.",
                    "Name one and I'll tell you about its gravity, temperature and missions."))

    def fallback(self, norm):
        self._fallback = True
        if LX.has_any(norm, ("gezegen", "gezegenler", "planets", "planet", "gunes sistemi", "solar system")):
            self._fallback = False
            return self.overview()
        hint = self.L(("Bunu tam anlayamadım. ", "I didn't quite get that. "))
        c = CO.find(norm)
        if c:
            return self.concept(c)
        h = HT.find(norm)
        if h:
            return self.howto(h)
        return hint + self.L(("Bir gezegen adı, bir kavram (ör. 'Hohmann nedir') ya da oyunla ilgili bir soru dene. 'Yardım' yazarsan örnekleri gösteririm.",
                              "Try a planet name, a concept (e.g. 'what is Hohmann') or a game question. Type 'help' for examples."))

    def concept(self, key):
        if not key:
            return self.fallback("")
        _, desc, game = CO.CONCEPTS[key]
        out = self.L(desc)
        if game:
            out += "\n" + self.L(("Oyunda: ", "In the game: ")) + self.L(game)
        return out

    def howto(self, key):
        if not key:
            return self.fallback("")
        return self.L(HT.HOWTO[key][1])

    # ------------------------------------------------------------- gök cismi yanıtları
    def _n(self, x, d=1):
        return P.fmt_num(x, d, self.tr_)

    def a_facts(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        kind = {"star": ("bir yıldız", "a star"), "planet": ("bir gezegen", "a planet"), "moon": ("bir uydu", "a moon"),
                "dwarf": ("bir cüce gezegen", "a dwarf planet")}[d["kind"]]
        head = f"{self.nm(b)}: {self.L(kind)}"
        if d.get("parent"):
            head += self.L((f" ({self.nm(d['parent'])} uydusu)", f" (moon of {self.nm(d['parent'])})"))
        head += ". "
        parts = [self.L(("Yarıçap", "Radius")) + f" {self._n(d['radius'], 0)} km",
                 self.L(("çekim", "gravity")) + f" {self._n(d['g'], 2)} m/s²",
                 self.L(("sıcaklık", "temperature")) + f" ~{d['temp']} °C"]
        notes = F.NOTES.get(b, [])
        k = self.turns % len(notes) if notes else 0
        extra = (" " + self.L(notes[k])) if notes else ""
        if b in F.GAME_TARGETS:
            extra += self.L((" Oyunda bu hedefe gidebilirsin.", " You can fly there in the game."))
        return TX.loc(head + ", ".join(parts) + ".") + extra

    def a_gravity(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        ratio = d["g"] / F.BODIES["earth"]["g"]
        return self.L((f"{LX.ek(self.nm(b), 'in')} yüzey çekimi {self._n(d['g'], 2)} m/s², yani Dünya'nın {self._n(ratio, 2)} katı. "
                       f"Dünya'da 70 kg gelen biri orada {self._n(70 * ratio, 1)} kg gibi hisseder.",
                       f"Surface gravity on {self.nm(b)} is {self._n(d['g'], 2)} m/s², {self._n(ratio, 2)} times Earth's. "
                       f"Someone who weighs 70 kg on Earth would feel like {self._n(70 * ratio, 1)} kg there."))

    def a_temp(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        t = d["temp"]
        extra = ""
        if b == "moon":
            extra = self.L((" Gündüz ~+120 °C, gece ~−130 °C'ye kadar iner.", " Days reach ~+120 °C, nights drop to ~−130 °C."))
        elif b == "mercury":
            extra = self.L((" Gündüz ~430 °C, gece ~−180 °C.", " Daytime ~430 °C, night ~−180 °C."))
        elif b == "mars":
            extra = self.L((" Ekvatorda yaz öğlesi ~20 °C'ye çıkabilir, kutuplarda ~−125 °C'ye iner.",
                            " Equatorial summer noons can reach ~20 °C; the poles drop to ~−125 °C."))
        elif b == "sun":
            extra = self.L((" (Görünen yüzey, fotosfer; dış katman korona 1 milyon °C'yi aşar.)",
                            " (Visible surface, the photosphere; the outer corona exceeds 1 million °C.)"))
        elif d["p_bar"] is None:
            extra = self.L((" (Gaz devi: bulut tepesi sıcaklığı; derinlere indikçe ısınır.)", " (Gas giant: cloud-top temperature; it heats up with depth.)"))
        return self.L((f"{LX.ek(self.nm(b), 'in')} ortalama sıcaklığı yaklaşık {t} °C.", f"The average temperature on {self.nm(b)} is about {t} °C.")) + extra

    def a_day(self, b, nums=None, norm=""):
        h = F.BODIES[b]["day"]
        txt = P.fmt_dur(h * 3600, self.tr_)
        rel = h / 24.0
        return self.L((f"{LX.ek(self.nm(b), 'da')} bir gün (güneş doğuşundan doğuşa) {txt} sürer — Dünya gününün {self._n(rel, 2)} katı.",
                       f"A day on {self.nm(b)} (sunrise to sunrise) lasts {txt}, {self._n(rel, 2)} Earth days."))

    def a_year(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        if not d.get("year"):
            return self.L(("Güneş bir yıldız; kendi etrafında yılı yok, ama Samanyolu merkezini ~230 milyon yılda dolanır.",
                           "The Sun has no year of its own, but it circles the Milky Way's centre every ~230 million years."))
        y = d["year"]
        if d.get("parent"):
            return self.L((f"{self.nm(b)}, {self.nm(d['parent'])} etrafında bir turu {self._n(y, 2)} günde tamamlar.",
                           f"{self.nm(b)} completes one orbit of {self.nm(d['parent'])} in {self._n(y, 2)} days."))
        return self.L((f"{self.nm(b)} Güneş'i {self._n(y, 0 if y > 1000 else 1)} Dünya gününde ({self._n(y / 365.25, 2)} yıl) dolanır.",
                       f"{self.nm(b)} orbits the Sun in {self._n(y, 0 if y > 1000 else 1)} Earth days ({self._n(y / 365.25, 2)} years)."))

    def a_distance(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        if b == "earth":
            return self.L(("Dünya, Güneş'ten ortalama 149,6 milyon km (1 AU) uzaktadır.", "Earth is on average 149.6 million km (1 AU) from the Sun."))
        if d.get("parent"):
            km = d["orbit_km"]
            base = self.L((f"{self.nm(b)}, {LX.ek(self.nm(d['parent']), 'a')} ortalama {self._n(km, 0)} km uzaklıkta dolanır.",
                           f"{self.nm(b)} orbits {self.nm(d['parent'])} at an average of {self._n(km, 0)} km."))
            if d["parent"] == "earth":
                return base + self.L((" Işık bu yolu ~1,3 saniyede alır.", " Light covers that in about 1.3 seconds."))
            lo, hi = P.distance_range_m("earth", d["parent"])
            return base + self.L((f" Dünya'dan uzaklığı {P.fmt_dist(lo, True)} ile {P.fmt_dist(hi, True)} arasında değişir.",
                                  f" Its distance from Earth ranges between {P.fmt_dist(lo, False)} and {P.fmt_dist(hi, False)}."))
        if b == "sun":
            return self.a_distance("earth")
        lo, hi = P.distance_range_m("earth", b)
        return self.L((f"{self.nm(b)} Güneş'ten ortalama {self._n(d['a_au'], 3)} AU ({P.fmt_dist(d['a_au'] * P.AU, True)}) uzakta. "
                       f"Dünya'ya uzaklığı yaklaşık {P.fmt_dist(lo, True)} ile {P.fmt_dist(hi, True)} arasında değişir.",
                       f"{self.nm(b)} is {self._n(d['a_au'], 3)} AU ({P.fmt_dist(d['a_au'] * P.AU, False)}) from the Sun on average. "
                       f"Its distance from Earth ranges from about {P.fmt_dist(lo, False)} to {P.fmt_dist(hi, False)}."))

    def a_moons(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        if d["kind"] == "moon":
            return self.L((f"{self.nm(b)} kendisi bir uydu; {self.nm(d['parent'])} etrafında dolanır.",
                           f"{self.nm(b)} is itself a moon, orbiting {self.nm(d['parent'])}."))
        n = d["moons"]
        kids = [k for k, v in F.BODIES.items() if v.get("parent") == b]
        named = ", ".join(self.nm(k) for k in kids)
        out = self.L((f"{self.nm(b)} için bilinen uydu sayısı: {n}.", f"Known moons of {self.nm(b)}: {n}."))
        if named:
            out += self.L((f" Bildiklerim: {named}.", f" I know about: {named}."))
        if n > 10:
            out += self.L((" (Sayı yeni keşiflerle artıyor; Ağustos 2026 itibarıyla.)", " (The count grows with new discoveries; as of August 2026.)"))
        return out

    def a_atmo(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        p = d["p_bar"]
        if p is None:
            ps = self.L(("katı yüzey olmadığından yüzey basıncı tanımsız", "no solid surface, so surface pressure is undefined"))
        elif p == 0:
            ps = self.L(("yüzey basıncı yok denecek kadar düşük", "surface pressure is practically zero"))
        else:
            ps = self.L((f"yüzey basıncı {self._n(p, 3 if p < 0.1 else 1)} bar (Dünya: 1 bar)", f"surface pressure {self._n(p, 3 if p < 0.1 else 1)} bar (Earth: 1 bar)"))
        breathe = "" if b == "earth" else self.L((" İnsan orada giysisiz nefes alamaz.", " A human cannot breathe there without a suit."))
        return f"{self.nm(b)}: {self.L(d['atm'])}; {ps}.{breathe}"

    def a_size(self, b, nums=None, norm=""):
        d = F.BODIES[b]
        r = d["radius"]
        rel = r / F.BODIES["earth"]["radius"]
        vol = rel ** 3
        if rel >= 1:
            cmp_ = self.L((f"Dünya'nın {self._n(rel, 2)} katı genişliğinde; içine yaklaşık {self._n(vol, 0)} Dünya sığar.",
                           f"{self._n(rel, 2)} times as wide as Earth; about {self._n(vol, 0)} Earths would fit inside."))
        else:
            cmp_ = self.L((f"çapı Dünya'nın %{self._n(rel * 100, 1)}'i kadar.", f"its diameter is {self._n(rel * 100, 1)}% of Earth's."))
        return self.L((f"{LX.ek(self.nm(b), 'in')} yarıçapı {self._n(r, 0)} km (çap {self._n(2 * r, 0)} km); {cmp_}",
                       f"{self.nm(b)} has a radius of {self._n(r, 0)} km (diameter {self._n(2 * r, 0)} km); {cmp_}"))

    def a_mass(self, b, nums=None, norm=""):
        m = F.BODIES[b]["mass"]
        rel = m / F.BODIES["earth"]["mass"]
        return self.L((f"{LX.ek(self.nm(b), 'in')} kütlesi {self._sci(m * 1e24)} kg; Dünya'nın {self._n(rel, 4 if rel < 0.01 else 2)} katı.",
                       f"{self.nm(b)} has a mass of {self._sci(m * 1e24)} kg, {self._n(rel, 4 if rel < 0.01 else 2)} times Earth's."))

    def _sci(self, x):
        import math
        e = int(math.floor(math.log10(abs(x))))
        m = x / 10 ** e
        return f"{self._n(m, 2)}×10^{e}"

    def a_escape(self, b, nums=None, norm=""):
        v = P.escape_velocity(b)
        alt = P.low_orbit_alt(b)
        vo = P.orbital_velocity(b, alt)
        return self.L((f"{LX.ek(self.nm(b), 'in')} yüzeyinden kaçış hızı {P.fmt_speed(v, True)}. {self._n(alt, 0)} km yükseklikte dairesel yörünge hızı "
                       f"{P.fmt_speed(vo, True)}.",
                       f"Escape velocity from {self.nm(b)} is {P.fmt_speed(v, False)}. Circular orbit speed at {self._n(alt, 0)} km is "
                       f"{P.fmt_speed(vo, False)}."))

    def a_orbit_calc(self, b, nums=None, norm=""):
        alt = next((v for v, u, _ in (nums or []) if u in ("km", "")), None) or P.low_orbit_alt(b)
        v = P.orbital_velocity(b, alt)
        t = P.orbital_period(b, alt)
        return self.L((f"{self.nm(b)} etrafında {self._n(alt, 0)} km yükseklikte dairesel yörünge: hız {P.fmt_speed(v, True)}, "
                       f"bir tur {P.fmt_dur(t, True)}. (v = √(μ/r))",
                       f"Circular orbit {self._n(alt, 0)} km above {self.nm(b)}: speed {P.fmt_speed(v, False)}, one lap takes "
                       f"{P.fmt_dur(t, False)}. (v = √(μ/r))"))

    def a_missions(self, b, nums=None, norm=""):
        ms = F.MISSIONS.get(b)
        if not ms:
            par = F.BODIES[b].get("parent")
            if par and F.MISSIONS.get(par):
                ms = F.MISSIONS[par]
                head = self.L((f"{self.nm(b)} için özel bir görev kaydım yok; {self.nm(par)} sistemindeki görevler:",
                               f"I have no dedicated missions for {self.nm(b)}; missions to the {self.nm(par)} system:"))
            else:
                return self.L((f"{self.nm(b)} için kayıtlı görev bilgim yok.", f"I have no mission records for {self.nm(b)}."))
        else:
            head = self.L((f"{self.nm(b)} için önemli görevler:", f"Key missions to {self.nm(b)}:"))
        lines = [f"• {y} {n}: {self.L(d)}" for y, n, d in sorted(ms)]
        return head + "\n" + "\n".join(lines)

    def a_hazards(self, b, nums=None, norm=""):
        hz = F.HAZARDS.get(b)
        if not hz:
            d = F.BODIES[b]
            bits = []
            if d["p_bar"] in (0, 0.0) or (d["p_bar"] is not None and d["p_bar"] < 0.01):
                bits.append(self.L(("atmosfer yok: basınçlı yaşam alanı ve radyasyon kalkanı gerekir", "no atmosphere: pressurised habitats and radiation shielding needed")))
            if d["temp"] < -100:
                bits.append(self.L((f"aşırı soğuk (~{d['temp']} °C)", f"extreme cold (~{d['temp']} °C)")))
            if d["temp"] > 100:
                bits.append(self.L((f"aşırı sıcak (~{d['temp']} °C)", f"extreme heat (~{d['temp']} °C)")))
            if d["p_bar"] is None:
                bits.append(self.L(("katı yüzey yok", "no solid surface")))
            flux = P.solar_flux(b) if b != "sun" else None
            if flux and flux < 100:
                bits.append(self.L((f"zayıf güneş ışığı (~{self._n(flux, 0)} W/m²)", f"weak sunlight (~{self._n(flux, 0)} W/m²)")))
            if not bits:
                return self.L((f"{self.nm(b)} için özel risk kaydım yok.", f"I have no specific hazard notes for {self.nm(b)}."))
            return self.L((f"{self.nm(b)} için başlıca zorluklar: ", f"Main challenges on {self.nm(b)}: ")) + "; ".join(bits) + "."
        out = self.L((f"{LX.ek(self.nm(b), 'da')} gerçek dünyadaki başlıca tehlikeler:", f"Main real-world hazards on {self.nm(b)}:"))
        return out + "\n" + "\n".join("• " + self.L(h) for h in hz)

    def a_weight(self, b, nums=None, norm=""):
        kg = next((v for v, u, _ in (nums or []) if u in ("kg", "", "t", "ton")), 70.0)
        w = P.weight_on(b, kg)
        return self.L((f"Dünya'da {self._n(kg, 1)} kg gelen biri {LX.ek(self.nm(b), 'da')} {self._n(w, 1)} kg gibi tartılır "
                       f"(kütle aynı kalır, yalnız ağırlık değişir).",
                       f"Someone who weighs {self._n(kg, 1)} kg on Earth would register {self._n(w, 1)} kg on {self.nm(b)} "
                       f"(mass stays the same; only weight changes)."))

    def a_jump(self, b, nums=None, norm=""):
        h = P.jump_height(b, 0.5)
        return self.L((f"Dünya'da 50 cm zıplayabilen biri {LX.ek(self.nm(b), 'da')} aynı güçle yaklaşık {self._n(h, 2)} m zıplar.",
                       f"Someone who jumps 50 cm on Earth would reach about {self._n(h, 2)} m on {self.nm(b)} with the same push."))

    def a_sunlight(self, b, nums=None, norm=""):
        f = P.solar_flux(b) if b != "sun" else None
        if not f:
            return self.L(("Güneş'in yüzeyinde ışınım ~63 MW/m²'dir.", "At the Sun's surface the flux is ~63 MW/m²."))
        return self.L((f"{LX.ek(self.nm(b), 'da')} güneş ışınımı yaklaşık {self._n(f, 0)} W/m² (Dünya: 1.361 W/m², oran %{self._n(f / 13.61, 1)}).",
                       f"Sunlight at {self.nm(b)} is about {self._n(f, 0)} W/m² (Earth: 1,361 W/m², {self._n(f / 13.61, 1)}%)."))

    # ------------------------------------------------------------- iki cisim
    def _pair(self, bodies):
        if len(bodies) >= 2:
            return bodies[0], bodies[1]
        if len(bodies) == 1:
            return ("earth", bodies[0]) if bodies[0] != "earth" else (self.last_body or "moon", "earth")
        return None, None

    def transfer(self, bodies):
        a, b = self._pair(bodies)
        if not a:
            return self.L(("Nereden nereye? Örneğin: 'Dünya'dan Mars'a kaç gün?'", "From where to where? E.g. 'How many days from Earth to Mars?'"))
        if F.BODIES[a].get("parent") == b or F.BODIES[b].get("parent") == a:
            moon = a if F.BODIES[a].get("parent") else b
            par = F.BODIES[moon]["parent"]
            r1 = P.radius_m(par) + P.low_orbit_alt(par) * 1000
            r2 = F.BODIES[moon]["orbit_km"] * 1000
            dv1, dv2, t = P.hohmann(r1, r2, P.mu(par))
            out = self.L((f"{self.nm(par)} alçak yörüngesinden {LX.ek(self.nm(moon), 'a')} Hohmann transferi ~{P.fmt_dur(t, True)} sürer; "
                          f"çıkış ateşlemesi {P.fmt_speed(dv1, True)}.",
                          f"A Hohmann transfer from low {self.nm(par)} orbit to {self.nm(moon)} takes ~{P.fmt_dur(t, False)}; "
                          f"departure burn {P.fmt_speed(dv1, False)}."))
            if moon == "moon":
                out += self.L((" (Apollo bu yolu ~3 günde aldı.)", " (Apollo made the trip in about 3 days.)"))
            return out
        tr_ = P.transfer(a, b)
        if not tr_:
            return self.L(("Bu iki cisim aynı gezegen sisteminde; güneş merkezli transfer gerekmez.", "Both bodies are in the same planetary system; no heliocentric transfer needed."))
        syn = P.synodic_days(a, b)
        win = ""
        if syn:
            win = self.L((f" Uygun fırlatma pencereleri ~{self._n(syn, 0)} günde bir ({self._n(syn / 30.44, 1)} ay) açılır.",
                          f" Launch windows open about every {self._n(syn, 0)} days ({self._n(syn / 30.44, 1)} months)."))
        return self.L((f"{self.nm(a)} → {self.nm(b)} Hohmann transferi: ~{P.fmt_dur(tr_['days'] * P.DAY, True)}. Güneş merkezli Δv: "
                       f"çıkışta {P.fmt_speed(tr_['dv_depart'], True)}, varışta {P.fmt_speed(tr_['dv_arrive'], True)}.{win} "
                       f"(Dairesel, eş düzlemli yörünge varsayımı; gerçek görevler biraz farklıdır.)",
                       f"{self.nm(a)} → {self.nm(b)} Hohmann transfer: ~{P.fmt_dur(tr_['days'] * P.DAY, False)}. Heliocentric Δv: "
                       f"{P.fmt_speed(tr_['dv_depart'], False)} at departure, {P.fmt_speed(tr_['dv_arrive'], False)} at arrival.{win} "
                       f"(Assumes circular, coplanar orbits; real missions differ somewhat.)"))

    def delay(self, bodies):
        a, b = self._pair(bodies)
        if not a:
            a, b = "earth", "mars"
        lo, hi = P.light_delay(a, b)
        if abs(lo - hi) < 1e-6:
            return self.L((f"{self.nm(a)} ile {self.nm(b)} arasında radyo sinyali tek yönde {P.fmt_dur(lo, True)} gecikir.",
                           f"A radio signal between {self.nm(a)} and {self.nm(b)} takes {P.fmt_dur(lo, False)} one way."))
        return self.L((f"{self.nm(a)} ile {self.nm(b)} arasında tek yönlü sinyal gecikmesi {P.fmt_dur(lo, True)} (en yakın) ile "
                       f"{P.fmt_dur(hi, True)} (en uzak) arasında değişir. Soru-cevap için bunu ikiyle çarp.",
                       f"One-way signal delay between {self.nm(a)} and {self.nm(b)} ranges from {P.fmt_dur(lo, False)} (closest) to "
                       f"{P.fmt_dur(hi, False)} (farthest). Double it for a question and answer."))

    def compare(self, bodies):
        if len(bodies) < 2:
            if len(bodies) == 1:
                bodies = [bodies[0], "earth" if bodies[0] != "earth" else "mars"]
            else:
                return self.L(("Hangi iki cismi karşılaştırayım?", "Which two bodies should I compare?"))
        a, b = bodies[0], bodies[1]
        A, B = F.BODIES[a], F.BODIES[b]
        rows = [(("Yarıçap", "Radius"), A["radius"], B["radius"], "km", 0),
                (("Çekim", "Gravity"), A["g"], B["g"], "m/s²", 2),
                (("Sıcaklık", "Temperature"), A["temp"], B["temp"], "°C", 0),
                (("Gün", "Day"), A["day"], B["day"], self.L(("saat", "h")), 1),
                (("Uydu", "Moons"), A["moons"], B["moons"], "", 0)]
        lines = [f"{self.nm(a)} vs {self.nm(b)}:"]
        for lab, x, y, u, d in rows:
            lines.append(TX.loc(f"• {self.L(lab)}: {self._n(x, d)} {u} · {self._n(y, d)} {u}".rstrip()))
        big = a if A["radius"] > B["radius"] else b
        lines.append(self.L((f"{self.nm(big)} daha büyük; yarıçap oranı {self._n(max(A['radius'], B['radius']) / min(A['radius'], B['radius']), 2)}.",
                             f"{self.nm(big)} is larger; radius ratio {self._n(max(A['radius'], B['radius']) / min(A['radius'], B['radius']), 2)}.")))
        return "\n".join(lines)

    # ------------------------------------------------------------- hesap
    def rocket_eq(self, norm, nums):
        isp = None
        masses = []
        for v, u, prev in nums:
            if prev == "isp" or (isp is None and u in ("s", "sn", "saniye", "second", "seconds")):
                isp = v
                continue
            k = 1000.0 if u in ("t", "ton") else 1.0
            masses.append(v * k)
        if isp is None:
            free = [v for v, u, _ in nums if u == ""]
            if free and 100 <= free[0] <= 10000 and len(nums) >= 3:
                isp = free[0]
                masses = masses[1:]
        if isp is None or len(masses) < 2:
            return self.L(("Hesap için Isp ve iki kütle gerekli: dolu kütle ve boş kütle. Örnek: 'roket denklemi isp 320 kütle 500 ton boş 150 ton'.",
                           "I need Isp and two masses: full and empty. Example: 'rocket equation isp 320 mass 500 t dry 150 t'."))
        m0, mf = max(masses[:2]), min(masses[:2])
        dv = P.tsiolkovsky(isp, m0, mf)
        reach = []
        for k, need in (("leo", 9400), ("tli", 9400 + 3150), ("moon", 9400 + 5900), ("mars", 9400 + 3600 + 4000)):
            if dv >= need:
                reach.append(k)
        names = {"leo": ("Dünya alçak yörüngesi", "low Earth orbit"), "tli": ("Ay'a transfer", "trans-lunar injection"),
                 "moon": ("Ay yüzeyi", "the lunar surface"), "mars": ("Mars yüzeyi (aerofrenle)", "the Martian surface (with aerobraking)")}
        tail = (self.L(("Tek kademeyle ulaşabileceğin en uzak nokta: ", "Farthest you could reach in one stage from Earth: ")) + self.L(names[reach[-1]]) + "."
                if reach else self.L(("Bu, Dünya'dan yörüngeye çıkmak için (~9,4 km/s) yetmez; kademe ekle.",
                                      "That isn't enough to reach Earth orbit (~9.4 km/s); add a stage.")))
        return self.L((f"Δv = {self._n(isp, 0)} s × 9,81 × ln({self._n(m0 / 1000, 1)} t / {self._n(mf / 1000, 1)} t) = {P.fmt_speed(dv, True)}. ",
                       f"Δv = {self._n(isp, 0)} s × 9.81 × ln({self._n(m0 / 1000, 1)} t / {self._n(mf / 1000, 1)} t) = {P.fmt_speed(dv, False)}. ")) + tail

    def chance(self, body=None):
        """Olasılık sorusu: varsa son tasarımın gerçek risk hesabı, yoksa hedefin oyun risk değeri; insan gibi yorumlu."""
        g = self.game
        if not g or not g.s:
            return self.L(("Olasılık hesaplamak için önce bir kampanya ve roket tasarımı lazım.",
                           "I need a campaign and a rocket design before I can estimate odds."))
        from .. import data as D
        d = g.s.get("last_design")
        if d and (body is None or d.get("planet") == body):
            from .. import rocket as R
            rk = R.analyze(g, d).get("risk") or {}
            sp = rk.get("success", 0)
            sp = sp if sp <= 1 else sp / 100
            fp = rk.get("fail", 0)
            fp = fp if fp <= 1 else fp / 100
            tgt = i18n.tr(D.PLANET[d.get("planet", "moon")]["name"])
            if sp >= 0.8:
                feel = ("İçim rahat.", "I feel good about it.")
            elif sp >= 0.6:
                feel = ("Fena değil ama bir yedek plan iyi olur.", "Not bad, but a backup plan would help.")
            else:
                feel = ("Açıkçası tedirginim; tasarımı güçlendirmeyi öneririm.", "Honestly I'm uneasy; I'd strengthen the design.")
            storm = ""
            try:
                if g.storm_active():
                    storm = self.L((" Şu an fırtına var; beklemek ihtimali artırır.", " There's a storm now; waiting improves the odds."))
            except Exception:
                pass
            return self.L((f"{tgt} görevinde başarı ihtimalini %{round(sp * 100)}, başarısızlığı %{round(fp * 100)} görüyorum "
                           f"(tasarım analizinin hesabı). {feel[0]}{storm}",
                           f"I put the chance of success on the {tgt} mission at {round(sp * 100)}% and failure at {round(fp * 100)}% "
                           f"(from the design analysis). {feel[1]}{storm}"))
        tb = body if body in D.PLANET else None
        if tb:
            r = D.PLANET[tb]["risk"]
            return self.L((f"Tasarım olmadan kesin konuşamam; {i18n.tr(D.PLANET[tb]['name'])} için oyunun taban riski %{round(r * 100)}. "
                           f"İyi bir tasarımla başarı ihtimali bunun üstüne çıkar. Tasarlayıp tekrar sorarsan hesaplarım.",
                           f"I can't be precise without a design; the base risk for {i18n.tr(D.PLANET[tb]['name'])} is {round(r * 100)}%. "
                           f"A good design raises the odds. Design one and ask again and I'll compute it."))
        return self.L(("Hangi görevin ihtimalini soruyorsun? Bir roket tasarla ya da hedef söyle (ör. 'Mars'a başarı ihtimalim').",
                       "Which mission do you mean? Design a rocket or name a target (e.g. 'my chance on Mars')."))

    # ------------------------------------------------------------- oyun durumu
    def game_answer(self, intent):
        g = self.game
        if not g or not g.s:
            return self.L(("Önce bir ajans kurmalı ya da kayıtlı kampanyaya devam etmelisin; o zaman durumunu okuyabilirim.",
                           "Create an agency or continue a saved campaign first; then I can read your status."))
        br = self.brain
        T = i18n.tr
        if intent == "advice" and br:
            return T(br.advisor()[1])
        if intent == "suggest" and br:
            return T(br.suggest()[0])
        if intent == "forecast" and br:
            return T(br.forecast())
        if intent == "best_time" and br:
            return T(br.answer("best"))
        if intent == "colonies" and self._colony_body:
            d = GS.colony_detail(self, g, self._colony_body)
            if d:
                return d
        if intent == "colonies" and br:
            return T(br.answer("colonies"))
        if intent == "status" and br:
            return T(br.answer("status"))
        if intent == "money_now":
            return self.L((f"Kasanda {P.fmt_num(g.money, 0, True)} Para ve {P.fmt_num(g.rp, 0, True)} araştırma puanı var.",
                           f"You have {P.fmt_num(g.money, 0, False)} money and {P.fmt_num(g.rp, 0, False)} research points."))
        if intent == "score_now":
            from .. import online
            sc = online.score_of(g)
            rows = online.sorted_rows(online.local_load(), "score")
            me = online.campaign_id(g)
            rank = next((i + 1 for i, r in enumerate(rows) if r.get("id") == me), None)
            out = self.L((f"Skorun: {P.fmt_num(sc, 0, True)}.", f"Your score: {P.fmt_num(sc, 0, False)}."))
            if rank:
                out += self.L((f" Bu cihazdaki sıralamada {rank}. / {len(rows)}.", f" You are #{rank} of {len(rows)} on this device."))
            return out + self.L((" Çevrimiçi sıra için SIRALAMA ekranını aç.", " Open the LEADERBOARD screen for the online rank."))
        if intent == "depot":
            return GS.depot(self, g)
        if intent == "fuel_now":
            return GS.fuel(self, g)
        if intent == "crew_now":
            return GS.crew(self, g)
        if intent == "space_now":
            return GS.space(self, g)
        if intent == "research_next":
            return GS.research_next(self, g)
        if intent == "design_check":
            return GS.design_check(self, g)
        if intent == "game_time":
            return self.L((f"Oyun saati: {g.day}. gün, {g.time_label()}.", f"Game time: day {g.day}, {g.time_label()}."))
        return self.fallback("")
