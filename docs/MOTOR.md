# Kozmogenis GPU Motoru (`aetherx/engine/`)

Oyunun 3B Mars kolonisi artık ekran kartında (OpenGL 3.3 çekirdek profil, [moderngl](https://github.com/moderngl/moderngl))
çizilir. Eski yazılım çizici (`colony3d`, `mars/render`) silinmedi; şu durumlarda oyun onunla çalışmayı sürdürür:

- tarayıcı sürümü (pygbag / WebAssembly),
- moderngl kurulu olmayan ya da OpenGL 3.3 açamayan makineler,
- **AYARLAR > PERFORMANS > GPU motoru** kapalıyken.

**Boyut:** 72 Python dosyası (gölgelendiriciler dahil), **13.833 satır** (5.0.da 15.007; 5.2.de Mars ekranı modülleri çıktı, koloni görünümü eklendi). Sayım
`find aetherx/engine -name "*.py" | xargs cat | wc -l` ile yapıldı; dolgu kod yoktur. Her modülün başında ne yaptığı,
hangi gerçek veriyi kullandığı ve hangi değerlerin **varsayım** olduğu yazar.

## Mimari (bir karenin yolu)

```
app.App ──► bridge.py (pygame penceresi + 2B arayüzü doku olarak bindirir)
              │
              ▼
colonyview.ColonyView.sync(dt)    koloni durumunu (yapılar, inşaat, astronotlar, rover) sahneye aktarır;
                                  gezegen profili (Mars/Ay/Venüs/Jüpiter uyduları) ışığı ve atmosferi seçer
   ├─ Mars24 saati, gökyüzü, uydular, gezegenler, bulutlar        (mars24, sky, moons, astro, clouds)
   ├─ hava, toz şeytanları, kum taşınımı, kırağı, panel tozu      (weather, devils, saltation, frost, dustcover)
   ├─ animasyon + ayak IK'sı, araç süspansiyonu, teramekanik       (animation, ik, physics, terramechanics)
   ├─ sismometre, dozimetre, Dünya bağlantısı, beyaz dengesi      (seismic, radiation, comms, colorimetry)
   └─ kamera yolu oynatma, sinematik kamera, fotoğraf kipi        (recorder, cinematic, camera)
              │
              ▼
renderer.Renderer.render()
   1. kademeli gölge haritaları (CSM, PCF)                         shadows.py
   2. çevre sondası: gökyüzü küpü + SH9 ortam ışığı               envprobe.py, shlight.py
   3. donanım örtülme ayıklaması (bir kare gecikmeli)             occlusion.py
   4. opak geçiş: PBR (metal/pürüzlülük), arazi, örnekli kayalar  shaders/standard.py, terrain.py
   5. gökyüzü (atmosfer saçılması, yıldızlar, gezegenler)         sky.py, shaders/sky.py
   6. saydam + parçacıklar + roket alevi + meteorlar              particles.py, plume.py, meteors.py
   7. son işlem: SSAO → hacimsel ışık → güneş hüzmeleri → bloom → mercek parlaması → göz uyumu
      → beyaz dengesi → ACES ton eşleme → renk derecelendirme → FXAA/TAA → hareket bulanıklığı
                                                                   post.py, volumetric.py, exposure.py, lensflare.py,
                                                                   taa.py, motionblur.py
```

## Modüller

| Grup | Dosyalar |
|---|---|
| Temel | `context` (bağlam, yetenek denetimi, yedeğe düşme), `glmath`, `program` (#include, hata satırı), `resources`, `texture`, `mesh`, `scene`, `camera`, `materials`, `cache` (disk önbelleği) |
| Çizim | `renderer`, `shadows`, `sky`, `terrain`, `post`, `particles`, `envprobe`, `shlight`, `occlusion`, `taa`, `volumetric`, `exposure`, `lensflare`, `motionblur`, `batching`, `lodgen`, `planet` |
| İçerik | `models` (11 yapı, roket, rover, astronot, kayalar), `props`, `interiors`, `cloth` (Verlet bayrak), `plume`, `meteors`, `tracks`, `devils`, `clouds` |
| Hareket | `animation`, `ik`, `physics` (süspansiyonlu araç), `terramechanics` |
| Gerçek Mars | `mars24`, `astro`, `moons`, `weather`, `thermal`, `frost`, `saltation`, `dustcover`, `seismic`, `radiation`, `comms`, `ephemeris`, `acoustics`, `colorimetry` |
| Araçlar | `profiler`, `debugdraw`, `benchmark`, `picking`, `gltf` (.glb dışa aktarım), `panorama` (360° + HDR), `recorder` (kamera yolu → PNG dizisi), `hotreload`, `cinematic` |
| Bağlantı | `bridge`, `colonyview`, `gfxconfig` (ayarlar sayfası ↔ çizici) |

## Gerçek veri ve kaynakları

| Konu | Kullanılan veri |
|---|---|
| Güneş saati, mevsim (Ls), ışınım | Allison & McEwen 2000 (NASA GISS Mars24 algoritması) |
| Gezegen konumları | Standish (JPL) yaklaşık yörünge elemanları; Mars kutbu IAU 2009 |
| Phobos, Deimos | gerçek yörünge elemanları, Güneş geçişleri |
| Göktaşı hızları | NASA CNEOS bolid kayıtlarından Mars'a çevrilmiş |
| Yüzey sıcaklığı | enerji dengesi + 1B ısı iletimi (KRC modelinin sadeleştirilmişi); REMS/MEDA aralıklarıyla karşılaştırıldı |
| Kırağı | Murphy & Koop 2005 buz buhar basıncı; mevsimsel basınç ve su buharı |
| Kum taşınımı | Shao & Lu 2000 eşiği, Kok 2010 histerezisi, White 1979 akısı |
| Panel tozu | MER (Spirit/Opportunity) toz birikimi ve temizlenme olayları |
| Teramekanik | Bekker–Wong, Janosi–Hanamoto; Sojourner/MER toprak aralıkları |
| Marsquake | InSight SEIS: 1319 olay, en büyüğü S1222a Mw 4,7, Cerberus Fossae; P ≈ 7,5, S ≈ 4,2 km/s |
| Radyasyon | Curiosity RAD: 0,64 mSv/gün (Hassler 2014); 2017 SPE 418 µGy; NASA-STD-3001 600 mSv |
| Dünya bağlantısı | ışık süresi; güneş kavuşumu açısı < 2° (test: 2023 kesintisi 12–25 Kasım; NASA moratoryumu 11–25 Kasım) |
| Ses | Perseverance SuperCam mikrofonu: ~240 / 250 m/s (Maurice vd. 2022) |
| Renk | sRGB/XYZ (IEC 61966-2-1), Bradford, CIECAM02 uyarlama derecesi, Kim vd. 2002 Planck eğrisi, McCamy 1992 |
| Bayrak | 2893 sayılı Türk Bayrağı Kanunu ölçüleri; Mars hava yoğunluğuyla rüzgâr basıncı |

## Motor konsolu (F10 ya da `)

Konsol yalnız görüntü, zaman ve gözlem içindir; para, puan ya da görev değiştiren bir komutu yoktur. Komutların tam
listesi `help` ile alınır. Bazıları:

- **Görüntü:** `stats`, `prof`, `gfx`, `view`, `wire`, `time`, `ev`, `wb`.
- **Görüntü kaydı:** `shot [hdr]`, `pano`, `rec`, `export`, `pick`, `bench`.
- **Gök:** `sky`, `moons`, `sun`, `mars`, `clouds`.
- **Ortam:** `weather`, `panels`, `rover`, `seismo`, `dose`, `comms`, `sound`.
- **Geliştirici:** `reload auto` (gölgelendirici kaydedilince oyun kapanmadan yeniden derlenir), `cache`.

## Testler

```
SDL_VIDEODRIVER=dummy python3 -m unittest discover -s tests
```

208 test var (5.3: derin uzay verisi testleri; 5.4: kayıt sistemi testleri; 5.5: grafik testleri). Ölçüm: `python3 -m aetherx.engine.benchmark --planet moon`. GPU testleri başsız EGL bağlamıyla çalışır. Ekran kartı yoksa bu testler atlanır; diğerleri çalışır.

## Dürüst sınırlar

- **Yalnız yazılım GPU'sunda denendi.** Bütün GPU testleri ve görsel denetimler Mesa llvmpipe (yazılım OpenGL)
  üzerinde yapıldı. Gerçek bir ekran kartında (NVIDIA/AMD/Intel) çalıştırılmadı, kare hızı ölçülmedi.
- **Tarayıcıda yok.** Tarayıcı sürümü eski yazılım çiziciyi kullanır; bu motor orada çalışmaz.
- **Varsayımlar modül başlıklarında işaretli.** Önemlileri:
  - Marsquake yer hızı bağıntısı Dünya kabuğu biçimindedir.
  - Radyasyonda güneş çevrimi genliği ±%25, habitat korunma çarpanları ve NPC'lerin habitatta geçirdiği zaman varsayımdır.
  - Saltasyon darbe eşiği 0,3 kabul edildi.
  - DTE en düşük yüksekliği 10° alındı; güneş ışığının ışık etkinliği 105 lm/W alındı.
  - Teramekanik toprak değerleri kaynak aralıklarının ortasıdır.
- **Yıldız kataloğu** (60 parlak yıldız) bellekten yuvarlanmış koordinatlar içerir (~0,1°).
- **Termal model** soğuk tarafa kayar. Bu yüzden kırağı çoğu gece oluşur; fırtınalı geceler modelde ölçümlerdeki
  kadar ılık değildir.
- **Rover hızı** oyunun kendi modelinde kalır. Teramekanik yalnız gömülme, patinaj, iz derinliği ve uyarı üretir.
- **Panel tozu** görsel ve konsolda vardır, ama oyun ekonomisindeki enerji üretimine bağlanmadı.
- **Akustik:**
  - Sesin frekansa bağlı soğurulması modellenmedi.
  - Mars'taki ~19 dB empedans farkı ses düzeyine uygulanmaz; yalnız raporlanır.
- **Örtülme ayıklaması** bir kare gecikmelidir. Kamera ışınlanınca bir kare boyunca fazla nesne çizilebilir.
