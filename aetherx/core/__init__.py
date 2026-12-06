# -*- coding: utf-8 -*-
"""
KOZMOGENİS // ÇEKİRDEK
Oyun modüllerinin birbirini doğrudan çağırmadan, kontrollü arayüzlerle konuştuğu altyapı:
  log.py      — hata ve olay günlüğü (bellekte halka tampon + masaüstünde dosya)
  events.py   — olay yolu: yayınla/abone ol; bir abonenin hatası ötekileri ve oyunu durdurmaz
  modules.py  — modül kaydı: her modülün update/draw çağrısı korunur; sürekli hata veren modül kapatılır
  api.py      — merkezi API yöneticisi: kaynak kaydı, yenileme aralığı, doğrulama, yerel önbellek, çevrimdışı yedek
  keys.py     — API anahtarları: yalnız ortam değişkeni ya da kullanıcının cihazındaki dosya; oyun dosyalarında yok
  cloud.py    — bulut kayıt: GitHub Gist (oyuncunun kendi anahtarıyla), çevrimdışıyken kuyruk
"""
