# -*- coding: utf-8 -*-
"""
AETHER-X // MARS KEŞİF MODU
Gezilebilir 3B Mars kolonisi. Modüller:
  world.py     — arazi (krater, kum tepesi, kaya), koloni yapıları, keşif bölgeleri, çarpışma ve yol ızgarası
  render.py    — 3B çizim: parçalı arazi, LOD, görüş mesafesi, ekran dışı ayıklama, Mars gökyüzü ve ışığı
  player.py    — yaya oyuncu: kameraya göre hareket, çarpışma, etkileşim
  (sonraki aşamalar) npcs.py, missions.py, rover.py, rocket_pad.py
Oyun verisi (para, görevler, koloniler) game.py'de kalır; bu paket yalnız Mars sahnesinin durumunu tutar ve
kampanya kaydının "mars" alanına yazar.
"""
