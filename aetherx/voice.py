# -*- coding: utf-8 -*-
"""
SESLENDİRME — NOVA'nın konuşmaları gerçek sesle okunur.
Motorlar (ilk çalışan kullanılır; hiçbiri yoksa eski robot bipleri çalar):
  1) Tarayıcı (pygbag): Web Speech API (speechSynthesis). Yalnız oyunun dilinde bir ses varsa konuşur
     (yanlış aksanla okumaz). Kalite cihaza bağlıdır: Edge/Windows ve Android'de Türkçe sinirsel sesler bulunur.
  2) Masaüstü: Piper (açık kaynak, çevrimdışı) + Türkçe "fahrettin" sesi (veri seti CC0). Model ~60 MB olduğu için
     oyunla gelmez; `python tools/ses_kur.py` bir kez indirir. Sentez arka plan iş parçacığında yapılır (oyun donmaz).
Metin konuşmadan önce temizlenir (madde işaretleri, birimler okunur biçime çevrilir) ve çok uzun yanıtlar kısaltılır.
"""
import io
import os
import re
import sys
import threading
import wave

from . import i18n
from .config import SAVE_DIR

WEB = sys.platform == "emscripten"
MODEL_NAME = "tr_TR-fahrettin-medium.onnx"
MODEL_DIR = SAVE_DIR / "ses"
MAX_CHARS = 420

UNITS = {
    "tr": ((r"m/s²", "metre bölü saniye kare"), (r"km/s", "kilometre bölü saniye"), (r"m/s", "metre bölü saniye"),
           (r"W/m²", "vat bölü metrekare"), (r"°C", "derece"), (r"\bkm\b", "kilometre"), (r"\bkg\b", "kilogram"),
           (r"\bAU\b", "astronomik birim"), (r"\bRP\b", "araştırma puanı"), (r"Δv", "delta ve"), (r"‰", "binde"),
           (r"\bNASA\b", "NASA"), (r"\bTÜİK\b", "Tüik"), (r"\bTÜBİTAK\b", "Tübitak"), (r"×", " kere "), (r"≈", "yaklaşık"),
           (r"~", "yaklaşık "), (r"→", " ile "), (r"\bsn\b", "saniye"), (r"\bdk\b", "dakika")),
    "en": ((r"m/s²", "metres per second squared"), (r"km/s", "kilometres per second"), (r"m/s", "metres per second"),
           (r"W/m²", "watts per square metre"), (r"°C", "degrees"), (r"\bkm\b", "kilometres"), (r"\bkg\b", "kilograms"),
           (r"\bAU\b", "astronomical units"), (r"Δv", "delta v"), (r"‰", "per mille"), (r"×", " times "), (r"~", "about "),
           (r"≈", "about"), (r"→", " to ")),
}
WEB_LANG = {"tr": "tr", "en": "en", "de": "de", "fr": "fr", "es": "es", "ru": "ru"}


def clean(text, lang):
    """Konuşma için metin: madde işaretleri ve parantez içi kaynak notları atılır, birimler okunur yapılır, kısaltılır."""
    t = text.replace("•", ". ").replace("·", ", ").replace("\n", " ")
    t = re.sub(r"\((?:NASA|Kaynak|Source|Quelle|Source|Fuente|Источник)[^)]*\)", "", t)
    t = re.sub(r"(Kaynak|Source|Quelle|Fuente|Источник)\s*:[^.]*\.", "", t)
    for a, b in UNITS.get(lang, ()):
        t = re.sub(a, b, t)
    minus = {"tr": "eksi ", "en": "minus ", "de": "minus ", "fr": "moins ", "es": "menos ", "ru": "минус "}.get(lang, "-")
    t = re.sub(r"(^|[\s~(])[-−](\d)", lambda m: m.group(1) + minus + m.group(2), t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(\s*[.,;:]\s*)+\.", ".", t)          # temizlikten kalan ". ." artıkları
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    if len(t) > MAX_CHARS:                          # uzun yanıt: ilk cümleler okunur, metnin tamamı ekranda kalır
        cut = t[:MAX_CHARS]
        dot = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[:dot + 1] if dot > 120 else cut
    return t


class Voice:
    def __init__(self):
        self.engine = None              # "web" | "piper" | None
        self.voice_name = ""
        self._piper = None
        self._piper_err = None
        self._lock = threading.Lock()
        self.ready = []                 # sentezi biten masaüstü sesleri (ana iş parçacığında çalınır)
        self._busy = False
        self._detect()

    # ------------------------------------------------------------- motor seçimi
    def _detect(self):
        if WEB:
            self.engine = "web"
            try:                                     # Chrome ses listesini ilk çağrıda yükler: önceden tetikle
                import platform as _pf
                _pf.window.eval("try{window.speechSynthesis&&window.speechSynthesis.getVoices()}catch(e){}")
            except Exception:
                pass
            return
        path = self.model_path()
        if path:
            try:
                import piper  # noqa: F401
                self.engine = "piper"
                self.voice_name = "Piper · fahrettin (tr-TR)"
                threading.Thread(target=self._load_piper, daemon=True).start()   # ilk cümle beklemesin
            except Exception as ex:
                self._piper_err = f"piper kurulu değil ({type(ex).__name__})"

    @staticmethod
    def model_path():
        for p in (os.environ.get("AETHERX_VOICE_MODEL"), MODEL_DIR / MODEL_NAME):
            if p and os.path.exists(str(p)) and os.path.exists(str(p) + ".json"):
                return str(p)
        return None

    def status(self, tr_=True):
        """Ayarlar ekranı için durum metni."""
        if self.engine == "web":
            return (f"Tarayıcı sesi: {self.voice_name}" if self.voice_name else
                    "Tarayıcı sesi (bu dilde ses yoksa bip sesi çalar)")
        if self.engine == "piper":
            return self.voice_name
        return "Gerçek ses kapalı: masaüstünde 'python tools/ses_kur.py' ile Türkçe ses kurulabilir (bip sesi çalar)"

    # ------------------------------------------------------------- konuşma
    def speak(self, text, volume=1.0):
        """Metni seslendirmeyi dener; gerçek ses başladıysa True (çağıran bip çalmaz)."""
        lang = i18n.LANG
        t = clean(text, lang)
        if not t:
            return False
        if self.engine == "web":
            return self._speak_web(t, WEB_LANG.get(lang, lang), volume)
        if self.engine == "piper" and lang == "tr":
            if self._busy:
                return True                 # önceki cümle hâlâ sentezleniyor: bunu atla, bip de çalma
            self._busy = True
            threading.Thread(target=self._synth, args=(t, volume), daemon=True).start()
            return True
        return False

    def stop(self):
        if self.engine == "web":
            try:
                import platform as _pf
                _pf.window.eval("try{window.speechSynthesis&&window.speechSynthesis.cancel()}catch(e){}")
            except Exception:
                pass

    # tarayıcı
    def _speak_web(self, t, lang, volume):
        import json
        js = ("(function(t,lang,vol){var s=window.speechSynthesis;if(!s){window.__aetherx_voice='';return;}"
              "var vs=s.getVoices()||[];var v=null;"
              "for(var i=0;i<vs.length;i++){var l=(vs[i].lang||'').toLowerCase();if(l.indexOf(lang)===0){"
              "if(!v||/natural|neural|online|google/i.test(vs[i].name))v=vs[i];}}"
              "if(!v){window.__aetherx_voice='';return;}"
              "try{s.cancel();var u=new SpeechSynthesisUtterance(t);try{u.voice=v;}catch(e){}u.lang=v.lang;u.volume=vol;"
              "u.rate=1.0;u.pitch=0.95;s.speak(u);window.__aetherx_voice=v.name+' ('+v.lang+')';}"
              "catch(e){window.__aetherx_voice='';}})("
              + json.dumps(t) + "," + json.dumps(lang) + "," + json.dumps(max(0.0, min(1.0, float(volume)))) + ");")
        try:
            import platform as _pf
            _pf.window.eval(js)
            name = getattr(_pf.window, "__aetherx_voice", "")
            self.voice_name = str(name) if name else ""
            return bool(self.voice_name)
        except Exception:
            return False

    # masaüstü
    def _load_piper(self):
        with self._lock:
            if self._piper is None:
                from piper import PiperVoice
                self._piper = PiperVoice.load(self.model_path())
            return self._piper

    def _synth(self, t, volume):
        try:
            v = self._load_piper()
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                v.synthesize_wav(t, w)
            buf.seek(0)
            self.ready.append((buf, volume))
        except Exception as ex:
            self._piper_err = str(ex)[:120]
            self.engine = None
        finally:
            self._busy = False

    def pop_ready(self):
        if self.ready:
            return self.ready.pop(0)
        return None


VOICE = None


def get():
    global VOICE
    if VOICE is None:
        VOICE = Voice()
    return VOICE
