# TÜBİTAK 2204-A için uygunluk notu

Dayanak: tubitak.gov.tr'de yayımlanan 2026-2027 çağrı metni ve 2027 Lise Proje Rehberi (26 Aralık 2026'da okundu; dosya
adlarında "onaya sunulan" yazıyor). Başvurudan önce yarışma sayfasındaki son sürümü denetleyin. Bu belge resmî bir onay değildir.

## Elenme riski taşıyan kurallar: başvurudan önce karar verin
| Kural | Kozmogenis için anlamı |
|---|---|
| **4.1.9** Son başvuru tarihinden önce aynı ya da benzer içerikle herhangi bir proje yarışmasına başvurulmuşsa proje elenir | Eski deponun adı `Nasa-space-apps`. Proje NASA Space Apps ya da başka bir yarışmaya girdiyse bu kural geçerli olabilir. TÜBİTAK'a yazılı sorun. |
| **Hatırlatma (bölüm 8) ve rehber 2.3** Proje tamamıyla öğrencinin kendi bilgi, beceri ve düşüncesinden kaynaklanmalı; destek alınan kişi ve kaynaklar belirtilmeli | Depo geçmişinde yapay zekâ aracıyla (Claude Code) yazılmış çok sayıda değişiklik var. Hangi kısmı kimin yaptığı raporda açıkça yazılmalı. Okunan iki belgede yapay zekâyla kod yazmaya özel bir kural bulunamadı; kabul edilip edilmeyeceğini TÜBİTAK'a sorun. |
| **4.1.11** Başvuru belgelerinde kurum, firma, ürün ya da marka öne çıkarılamaz | Proje adında ve raporda NASA, ESA gibi adlar yalnız kaynak gösterirken geçmeli. |
| **4.2.13** Başvuru sistemi kapandıktan sonra bilgi değiştirilemez | Tarihler için yarışma sayfasındaki çağrı takvimine bakın. |

## Rapor biçimi
Proje adı en çok 15 kelime; özet 150-250 kelime; en çok 5 anahtar kelime; rapor 2-20 sayfa ve sitedeki Proje Yazım
Şablonu ile; kaynaklar APA biçiminde; sığmayan ekler "EK BELGELER" kısmına. Raporu öğrenci kendi cümleleriyle yazmalıdır.

Rehber (3.6.12) yazılım projelerinde yalnız ürünü değil, süreci ve bilimsel bulguyu da arıyor: açık bir araştırma sorusu,
alan yazın karşılaştırması, kabul görmüş bir geliştirme modeli, test ve ölçüm. "Bir oyun yaptık" tek başına yetmez.
Ölçülebilir soru örnekleri:
- Dairesel ve eş düzlemli yörünge varsayımı, gerçek görevlerin yolculuk süresinden ne kadar sapar?
- Simülasyonu kullanan öğrencilerin yörünge mekaniği ön test ve son test puanları değişir mi? (Anket ve test için izin/onam gerekir.)

## Raporda kullanılabilecek, yinelenebilir kanıtlar
| Kanıt | Nerede |
|---|---|
| Hesap çekirdeğinin formülleri ve varsayımları | `aetherx/orbital.py` |
| Yayımlanmış değerlerle karşılaştırma (9 nicelik, en büyük fark %0,18) | `python3 tools/bilimsel_dogrulama.py` → `docs/bilimsel_dogrulama.csv` |
| Otomatik testler | `python -m unittest discover -s tests` |
| Üç işletim sisteminde çalışan paket | `.github/workflows/masaustu.yml` |
| Veri kaynakları ve lisanslar | `docs/UCUNCU_TARAF.md`, oyunda AJANS > DAHA FAZLA |

Tablodaki karşılaştırma modelin fiziğinin doğru uygulandığını gösterir. Gerçek görev sürelerini tahmin ettiğini göstermez:
model fırlatma penceresini ve yörünge eğimini hesaba katmaz (ör. Mars Hohmann 259 gün, MRO ise ~7,5 ayda vardı).

## Gerçek olan ve olmayan
- **Gerçek ve kaynaklı:** gezegen değerleri, NASA/JPL, EONET, DSN, ötegezegen, TÜBİTAK ve TÜİK verileri, gezegen
  haritaları, teleskop görüntüleri, gerçek görevlerin kütle, süre ve C3 değerleri.
- **Gerçek değil:** para, gelir, risk ve kriz olasılıkları, canlı türleri ve koloni verimleri. Kodda `[VARSAYIM]` diye işaretlidir.
- **Kayıt tarihleri:** yakın geçiş, Sentry, Fireball, EONET ve TÜBİTAK 26 Aralık 2026; ötegezegen, TÜİK, Horizons, DSN ve
  ESA görüntüleri 6 Aralık 2026. İnternet varken uygulama bu kaynakları canlı yeniler.
- **5.6'da kaynağı bulunan değerler:** Juno C3 31,1 ve OSIRIS-REx C3 29,3 km²/s² (ULA görev özetleri); Cassini C3 16,6
  (NASA/JPL DESCANSO 17); New Horizons C3 157,7-163,9 (JHU/APL); Göktürk-1 1.060 kg (ESA) ve 695 km (eoPortal). Değerler arama
  sonuçlarındaki alıntılardan alındı; raporda kullanmadan önce asıl belgeyi açıp sayfa numarasıyla kaynak gösterin.
- **Hâlâ varsayım:** DART C3 değeri (yayımlanan pencere 3,44-7,66; oyunda 6,0).
