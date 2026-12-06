# -*- coding: utf-8 -*-
"""
KOZMOGENİS masaüstü seslendirme kurulumu (isteğe bağlı, bir kez).
  python tools/ses_kur.py
1) Piper TTS'yi kurar (pip install piper-tts; açık kaynak, çevrimdışı çalışır).
2) Türkçe "fahrettin" sesini Hugging Face'teki resmî rhasspy/piper-voices deposundan indirir (~60 MB) ve SHA-256 ile
   doğrular. Veri seti lisansı: CC0. Not: model, İngilizce "lessac" sesinden ince ayarlanmıştır; lessac veri setinin
   lisansı araştırma/ticari olmayan kullanım içindir. KOZMOGENİS ücretsiz, ticari olmayan bir oyundur.
Dosyalar oyunun kayıt klasörüne (…/.aetherx/ses/) yazılır; oyun açılışta bulursa NOVA gerçek sesle konuşur.
Tarayıcı sürümü bu kuruluma ihtiyaç duymaz (tarayıcının kendi Türkçe sesini kullanır).
"""
import hashlib
import os
import subprocess
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aetherx.voice import MODEL_DIR, MODEL_NAME  # noqa: E402

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/tr/tr_TR/fahrettin/medium/"
SHA256 = {MODEL_NAME: "39081c47270180e8a0dfac69b07bf329fb6d039fcc1279dbe26c2daf2848b190"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("1/2 Piper TTS kuruluyor…")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "piper-tts"])
    if r.returncode != 0:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "piper-tts"])
    if r.returncode != 0:
        print("Piper kurulamadı. İnternet bağlantısını kontrol edip tekrar dene.")
        return 1
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    print(f"2/2 Türkçe ses indiriliyor → {MODEL_DIR}")
    for name in (MODEL_NAME, MODEL_NAME + ".json"):
        dst = MODEL_DIR / name
        tmp = str(dst) + ".part"
        urllib.request.urlretrieve(BASE + name, tmp)
        if name in SHA256 and sha256(tmp) != SHA256[name]:
            os.remove(tmp)
            print(f"{name}: SHA-256 eşleşmedi, dosya silindi. Kurulum iptal.")
            return 1
        os.replace(tmp, dst)
        print(f"  {name} ✓")
    print("Hazır. Oyunu yeniden başlat; NOVA artık Türkçe sesle konuşur (AYARLAR > SES > Seslendirme).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
