# -*- coding: utf-8 -*-
"""
SESLENDİRME — NOVA'nın konuşmaları gerçek sesle okunur.
Motorlar (ilk çalışan kullanılır; hiçbiri yoksa eski robot bipleri çalar):
  1) Tarayıcı (pygbag): Web Speech API (speechSynthesis). Yalnız oyunun dilinde bir ses varsa konuşur
     (yanlış aksanla okumaz). Kalite cihaza bağlıdır: Edge/Windows ve Android'de Türkçe sinirsel sesler bulunur.
  2) Masaüstü: Piper (açık kaynak, çevrimdışı) + Türkçe "fahrettin" sesi (veri seti CC0). Model ~60 MB olduğu için
     oyunla gelmez; `python tools/ses_kur.py` bir kez indirir. Sentez arka plan iş parçacığında yapılır (oyun donmaz).
Metin konuşmadan önce temizlenir (madde işaretleri, birimler okunur biçime çevrilir) ve çok uzun yanıtlar kısaltılır.
Ses profili (NPC'ler için): {"rate": hız, "pitch": perde, "gender": "f"|"m", "timbre": 0..1}
  * Tarayıcı: profilin cinsiyetine uyan Türkçe ses seçilir (cihazda varsa), hız ve perde doğrudan uygulanır.
  * Masaüstü: Piper'ın tek Türkçe sesi (erkek) hız (length_scale) ve tını (noise_scale) ile çeşitlendirilir; perde,
    sentezden sonra yeniden örnekleme ile değiştirilir (süre korunacak biçimde önceden yavaşlatılır). Kadın sesi
    için perde yükseltilir — gerçek bir kadın sesi kadar doğal değildir; tarayıcıda cihazın kadın sesi kullanılır.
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
        self.speaker = None             # şu an konuşanın etiketi ("nova", "npc3"…)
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
        if getattr(sys, "frozen", False):          # paketli uygulamada pip/araç betiği yok
            return "Gerçek ses bu masaüstü paketinde yok (bip sesi çalar)"
        return "Gerçek ses kapalı: masaüstünde 'python tools/ses_kur.py' ile Türkçe ses kurulabilir (bip sesi çalar)"

    # ------------------------------------------------------------- konuşma
    def speak(self, text, volume=1.0, profile=None, tag="nova"):
        """Metni seslendirmeyi dener; gerçek ses başladıysa True (çağıran bip çalmaz).
        tag: konuşanın kimliği (ses çalınırken kim konuştuğu `speaker` ile okunur)."""
        lang = i18n.LANG
        t = clean(text, lang)
        if not t:
            return False
        if self.engine == "web":
            ok = self._speak_web(t, WEB_LANG.get(lang, lang), volume, profile)
            if ok:
                self.speaker = tag
            return ok
        if self.engine == "piper" and lang == "tr":
            if self._busy:
                return True                 # önceki cümle hâlâ sentezleniyor: bunu atla, bip de çalma
            self._busy = True
            threading.Thread(target=self._synth, args=(t, volume, profile, tag), daemon=True).start()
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
    def _speak_web(self, t, lang, volume, profile=None):
        import json
        pr = profile or {}
        rate = max(0.6, min(1.5, float(pr.get("rate", 1.0))))
        pitch = max(0.5, min(1.6, float(pr.get("pitch_web", pr.get("pitch", 0.95)))))
        gender = pr.get("gender", "")
        # cinsiyet ipucu: yaygın Türkçe ses adları (Edge: Emel/Ahmet, Google: kadın, iOS: Yelda/Cem)
        js = ("(function(t,lang,vol,rate,pitch,g){var s=window.speechSynthesis;if(!s){window.__aetherx_voice='';return;}"
              "var vs=s.getVoices()||[];var v=null,best=-1;"
              "var F=/emel|seda|filiz|yelda|zeynep|female|kad[ıi]n|google/i,M=/ahmet|tolga|cem|male|erkek/i;"
              "for(var i=0;i<vs.length;i++){var l=(vs[i].lang||'').toLowerCase();if(l.indexOf(lang)!==0)continue;"
              "var n=vs[i].name,sc=/natural|neural|online|google/i.test(n)?1:0;"
              "if(g==='f'&&F.test(n)&&!M.test(n))sc+=2;if(g==='m'&&M.test(n))sc+=2;"
              "if(sc>best){best=sc;v=vs[i];}}"
              "if(!v){window.__aetherx_voice='';return;}"
              "try{s.cancel();var u=new SpeechSynthesisUtterance(t);try{u.voice=v;}catch(e){}u.lang=v.lang;u.volume=vol;"
              "u.rate=rate;u.pitch=pitch;s.speak(u);window.__aetherx_voice=v.name+' ('+v.lang+')';}"
              "catch(e){window.__aetherx_voice='';}})("
              + json.dumps(t) + "," + json.dumps(lang) + "," + json.dumps(max(0.0, min(1.0, float(volume)))) + ","
              + json.dumps(rate) + "," + json.dumps(pitch) + "," + json.dumps(gender) + ");")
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

    def _synth(self, t, volume, profile=None, tag="nova"):
        try:
            v = self._load_piper()
            pr = profile or {}
            rate = max(0.6, min(1.5, float(pr.get("rate", 1.0))))
            pitch = max(0.7, min(1.45, float(pr.get("pitch", 1.0))))
            cfg = None
            try:
                from piper import SynthesisConfig
                # perde yükseltme sesi hızlandırır: önceden pitch kadar yavaşlatılır, böylece süre korunur
                cfg = SynthesisConfig(length_scale=pitch / rate, noise_scale=0.5 + 0.35 * float(pr.get("timbre", 0.5)))
            except Exception:
                cfg = None
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                v.synthesize_wav(t, w, syn_config=cfg) if cfg is not None else v.synthesize_wav(t, w)
            buf.seek(0)
            if abs(pitch - 1.0) > 0.02:
                buf = _repitch(buf, pitch)
            self.ready.append((buf, volume, tag))
        except Exception as ex:
            self._piper_err = str(ex)[:120]
            self.engine = None
        finally:
            self._busy = False

    def pop_ready(self):
        if self.ready:
            return self.ready.pop(0)
        return None


def _repitch(buf, k):
    """WAV'ı k kat hızlı çalınacak biçimde yeniden örnekler (perde ×k, süre ÷k)."""
    import numpy as np
    with wave.open(buf, "rb") as r:
        sr, ch, sw = r.getframerate(), r.getnchannels(), r.getsampwidth()
        x = np.frombuffer(r.readframes(r.getnframes()), np.int16).astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(1)
    n = int(len(x) / k)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.int16)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(y.tobytes())
    out.seek(0)
    return out


VOICE = None


def get():
    global VOICE
    if VOICE is None:
        VOICE = Voice()
    return VOICE
