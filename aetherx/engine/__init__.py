# -*- coding: utf-8 -*-
"""
KOZMOGENİS GPU MOTORU
Ekran kartında (OpenGL 3.3 çekirdek profil, moderngl) çalışan 3B motor. Yazılımla çizen eski motorun
(colony3d / mars.render) yerine geçer; ekran kartı yoksa (tarayıcı, sürücüsüz makine) oyun eski çiziciyle sürer.

Katmanlar:
  context.py    — OpenGL bağlamı (pencere / başsız EGL), yetenek denetimi, yedeğe düşme
  glmath.py     — vektör, matris, dördey (quaternion), görüş konisi, sınır kutuları
  shaders/      — GLSL kaynakları; program.py: #include ön işlemcisi, derleme ve hata raporu
  resources.py  — doku, mesh, program önbelleği; sayım ve serbest bırakma
  texture.py    — prosedürel dokular (gürültü, normal haritaları) ve GPU'ya yükleme
  mesh.py       — köşe biçimleri, ilkel şekiller, normal/teğet hesabı, örnekleme (instancing)
  scene.py      — sahne ağacı, dönüşümler, bileşenler, görüş konisi ayıklaması, LOD
  camera.py     — perspektif kamera, takip/yörünge denetleyicileri
  materials.py  — fiziksel tabanlı (PBR) malzemeler ve Mars malzeme kütüphanesi
  renderer.py   — kare grafiği: gölge -> derinlik -> opak -> gökyüzü -> saydam -> parçacık -> son işlem
  shadows.py    — kademeli gölge haritaları (CSM) + PCF
  sky.py        — Mars atmosfer saçılması, güneş, yıldızlar, Phobos/Deimos
  terrain.py    — yükseklik haritalı arazi, parçalı LOD, eğime göre doku karışımı
  post.py       — HDR, SSAO, bloom, ACES ton eşleme, renk derecelendirme, FXAA, vinyet
  particles.py  — toz, egzoz, ayak izi tozu (örneklenmiş billboard)
  models.py     — ayrıntılı prosedürel modeller (yapılar, roket, rover, astronot, kayalar)
  animation.py  — hiyerarşik iskelet ve yürüme/çalışma döngüleri
  physics.py    — süspansiyonlu araç fiziği, ışın atma
  bridge.py     — pygame köprüsü: 2B arayüzü doku olarak bindirir, pencere ölçekleme
  profiler.py   — CPU/GPU zamanlama, kare istatistikleri
"""
