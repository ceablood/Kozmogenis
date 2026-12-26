# Üçüncü taraf bileşenler ve veri kaynakları

## Masaüstü paketindeki yazılımlar
| Bileşen | Lisans | Kaynak |
|---|---|---|
| Python | PSF-2.0 | https://www.python.org |
| pygame-ce (SDL2, SDL_image, SDL_mixer, SDL_ttf) | LGPL-2.1 (SDL: zlib) | https://github.com/pygame-community/pygame-ce |
| NumPy | BSD-3-Clause | https://numpy.org |
| ModernGL, glcontext | MIT | https://github.com/moderngl |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| PyInstaller önyükleyicisi | GPL-2.0, paketlenen uygulamaya istisna tanır | https://pyinstaller.org |

LGPL gereği pygame-ce ve SDL kütüphaneleri `_internal` klasöründe ayrı dosyalardır; kendi sürümünüzle değiştirebilirsiniz.

## Veri ve görüntüler
| Kaynak | Kullanım |
|---|---|
| NASA/JPL SSD-CNEOS (yakın geçiş, Sentry, Fireball), JPL Horizons | asteroit ve uzay aracı verisi |
| NASA Exoplanet Archive (IPAC), NASA EONET, NASA DSN Now | ötegezegen sayısı, doğa olayları, anten durumu |
| NASA Blue Marble, Black Marble, LRO LROC, Viking MDIM 2.1, Cassini PIA07782 | gezegen dokuları |
| ESA/Webb (NASA & CSA), ESA/Hubble & NASA | teleskop görüntüleri, CC BY 4.0 |
| TÜBİTAK RSS | duyuru başlıkları |
| TÜİK Nüfus İstatistikleri Portalı | 81 ilin göstergeleri |

Kozmogenis bağımsız bir projedir. NASA, ESA, TÜBİTAK ve TÜİK ile bağı yoktur; bu kurumlarca onaylanmamıştır.
