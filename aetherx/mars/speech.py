# -*- coding: utf-8 -*-
"""
NPC KONUŞMALARI (Türkçe seslendirme)
  * Her kolonistin kalıcı bir ses profili vardır: cinsiyet (ada göre), hız, perde, tını — kimlik tohumundan üretilir,
    her açılışta aynıdır. Profil voice.py'ye verilir (tarayıcıda cihazın Türkçe sesi, masaüstünde Piper).
  * Sohbet: diyalog yanıtları konuşanın sesiyle okunur; yazı ekranda kalır.
  * Yol üstü konuşmalar: oyuncu 6 m yakınından geçince kolonist kısa bir cümle söyler (rolüne, saate, oyuncunun
    durumuna göre). Kişi başına 75 sn, genel 9 sn bekleme; diyalog açıkken ya da NOVA konuşurken susarlar.
    Ses uzaklıkla kısılır (ses yöneticisinin NPC kategorisi düzeyiyle).
  * Seslendirme kapalıysa ya da cihazda Türkçe ses yoksa konuşma balonu yine görünür (sessiz).
Cümleler OYUN METNİDİR; bilimsel bilgi veren cümleler (diyalogdaki "bir şey öğret") gerçek bilgiye dayanır.
"""
import math
import random
import time

from ..core import events

FEMALE = {"Ada", "Elif", "Mira", "Lina", "Zeynep", "Nova", "Maya", "Ayla", "Iris", "Yuki", "Nadia", "Sofia", "Amara", "Ece",
          "Deniz"}

BARKS = {
    "any": ["Selam! Kolay gelsin.", "Merhaba, her şey yolunda mı?", "Bugün rüzgâr sakin, toz azaldı.",
            "Kıyafet bağlantılarını kontrol etmeyi unutma.", "Selam komutan!"],
    "engineer": ["Panelleri yine toz kapladı, temizleyeceğim.", "Rover'ın tekerlek motoru iyi durumda.",
                 "Enerji şebekesi dengede."],
    "scientist": ["Krater numunelerinden ilginç sonuçlar çıkıyor.", "Laboratuvara yeni numune bekliyorum.",
                  "Buz yatağı gerçekten umut verici."],
    "pilot": ["Rampa hazır, yakıt gelince uçabiliriz.", "Yörünge pencereleri bu hafta iyi.",
              "Ince atmosferde iniş her zaman zordur."],
    "doctor": ["Su içmeyi ihmal etme.", "Radyasyon dozunu takip ediyorum, bugün normal.", "Düzenli egzersiz şart."],
    "miner": ["Depoya yeni sandıklar geldi.", "Mostrada güzel katmanlar var.", "Bu kayalar demirden kıpkırmızı."],
    "night": ["İyi geceler!", "Ben artık dinlenmeye gidiyorum.", "Yıldızlar bu gece çok net."],
    "low_o2": ["Oksijenin azalıyor, bir yaşam alanına uğra!", "Dikkat et, kıyafet oksijenin düşük."],
    "rover": ["Rover'la dikkatli sür!", "Güzel sürüş!"],
}


def profile(persona):
    first = persona.name.split()[0]
    rng = random.Random(persona.seed * 7 + 3)
    female = first in FEMALE
    return {"gender": "f" if female else "m",
            "rate": round(rng.uniform(0.93, 1.1), 3),
            "pitch": round(rng.uniform(1.18, 1.32) if female else rng.uniform(0.86, 1.0), 3),     # masaüstü (Piper)
            "pitch_web": round(rng.uniform(1.0, 1.15) if female else rng.uniform(0.85, 1.0), 3),  # tarayıcı sesi
            "timbre": round(rng.random(), 3)}


class NpcSpeech:
    def __init__(self, scene):
        self.scene = scene
        self.next_any = 0.0
        self.next_npc = {}
        self.bubbles = {}            # npc id -> (metin, bitiş zamanı)
        self.spoken = 0
        self.rng = random.Random(5)

    def _voice(self):
        from .. import voice
        return voice.get()

    def _audio_ok(self):
        au = self.scene.app.audio
        return au.ok and au.enabled and getattr(au, "tts", True)

    def volume_at(self, a):
        snd = getattr(self.scene, "sound", None)
        if snd is None:
            return 0.8
        sp = snd.spatial((a.x, a.z))
        if sp is None:
            return 0.0
        return max(0.15, min(1.0, sp[0] * 1.6)) * snd.level("npc")

    def say(self, a, text, near=True):
        """Kolonist konuşur: balon + (varsa) ses. near=False: uzaklıkla kısılır."""
        now = time.monotonic()
        self.bubbles[a.id] = (text, now + max(3.0, len(text) * 0.07))
        self.spoken += 1
        events.emit("npc.speak", npc=a.id, text=text)
        if not self._audio_ok():
            return False
        vol = self.volume_at(a) if not near else self.scene.sound.level("npc") if getattr(self.scene, "sound", None) else 0.8
        if vol <= 0.01:
            return False
        return self._voice().speak(text, vol, a.voice, tag=f"npc{a.id}")

    def bark_line(self, a):
        sc = self.scene
        h = sc.hour()
        pool = []
        if h >= 19.5 or h < 6:
            pool += BARKS["night"]
        if sc.mode == "foot" and sc.st["o2"] < 30:
            pool = BARKS["low_o2"]
        elif sc.mode == "rover":
            pool = BARKS["rover"]
        else:
            pool += BARKS["any"] + BARKS.get(a.role, []) * 2
        return self.rng.choice(pool)

    def update(self, dt):
        sc = self.scene
        now = time.monotonic()
        for k in [k for k, (_t, end) in self.bubbles.items() if end < now]:
            del self.bubbles[k]
        col = sc.modules.get("npcs")
        if col is None or sc.panel or now < self.next_any:
            return
        if self.scene.app.audio.speaking:                    # NOVA ya da başka biri konuşuyor
            return
        px, pz = sc.player.x, sc.player.z
        best = None
        for a in col.npcs:
            if a.hidden or a.state == "talk" or now < self.next_npc.get(a.id, 0):
                continue
            d = math.hypot(a.x - px, a.z - pz)
            if d < 6.0 and (best is None or d < best[0]):
                best = (d, a)
        if best is None:
            return
        a = best[1]
        a.heading = math.atan2(px - a.x, pz - a.z)            # konuşurken oyuncuya döner
        self.say(a, self.bark_line(a), near=False)
        self.next_any = now + 9.0
        self.next_npc[a.id] = now + 75.0
