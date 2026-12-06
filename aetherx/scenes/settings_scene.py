# -*- coding: utf-8 -*-
"""
AYARLAR — kategorili, ayrıntılı oyuncu ayarları.
  GÖRÜNTÜ · SES · OYUN · ERİŞİLEBİLİRLİK · DİL · KONTROLLER · VERİ
Her denetim aetherx/settings.py'deki gerçek bir ayarı değiştirir ve anında uygulanır (yalnız yıldız yoğunluğu yeni açılan
ekranlarda görünür; ekranda belirtilir). Ayarlar kampanyadan bağımsız tercih dosyasında saklanır.
"""
import pygame

from . import Scene
from .. import i18n
from .. import settings as SET
from ..config import C, H, SAVE_FILE, W
from ..fx import scale_color
from ..i18n import tr
from ..ui import Button, Slider, TextInput, Toggle, draw_paragraph, draw_text, glass_panel

CATS = [("gfx", "GÖRÜNTÜ", "eye"), ("perf", "PERFORMANS", "chart"), ("gpu", "3B MOTOR", "planet"), ("audio", "SES", "nova"), ("game", "OYUN", "rocket"), ("access", "ERİŞİLEBİLİRLİK", "astro"),
        ("lang", "DİL", "planet"), ("keys", "KONTROLLER", "wrench"), ("data", "VERİ", "save")]
PX, PY = 340, 168                       # sağ panel
PW, PH = W - PX - 40, H - PY - 96
ROW = 62
CX = PX + PW - 470                       # denetimlerin x'i
KEYS = [("Her yer", "Fare", "Düğmeler, kartlar, binalar"), ("Her yer", "F11", "Tam ekran"), ("Her yer", "F3", "FPS göstergesi"),
        ("Her yer", "ESC", "Geri dön / duraklat"), ("Hangar", "SPACE", "Fırlat"), ("Hangar", "N", "NOVA'ya sor"),
        ("Yolculuk", "Fare / W-S", "Roketi yukarı-aşağı oynat"), ("Yolculuk", "SPACE / sol tık", "Lazer ile asteroit kır"),
        ("Yolculuk", "A / D", "Yavaşla / hızlan"), ("Yolculuk", "R", "Tamir et (Mühendis gerekir)"),
        ("Yolculuk", "F", "Fotoğraf çek (Kamera gerekir)"), ("Yolculuk", "TAB", "Büyük Görev Kontrol haritası"),
        ("İniş", "W / SPACE", "Ana motor itkisi"), ("İniş", "A / D", "RCS ile dönüş"), ("İniş", "S", "Dönüşü durdur (SAS)")]


def pct(v):
    return i18n.pct(v * 100)


class SettingsScene(Scene):
    title = "AYARLAR"
    title_icon = "settings"
    accent = C["violet"]
    music = None
    ambient = None

    def __init__(self, app):
        super().__init__(app)
        self.ensure_bg("violet", 29, 0.7)
        self.cat = "gfx"
        self.back = "intro"
        self.rows = []
        self.confirm = None
        self.flash = {}

    def enter(self, cat=None, back=None, **kw):
        if cat:
            self.cat = cat
        if back:
            self.back = back
        elif not self.game.s:
            self.back = "intro"
        self.confirm = None
        self.rebuild()

    # ------------------------------------------------------------------ yardımcı
    def row(self, label, desc=None):
        y = PY + 70 + len(self.rows) * self.row_h
        self.rows.append((y, label, desc))
        return y

    def toggle(self, label, desc, value, fn):
        y = self.row(label, desc)
        self.add(Toggle((CX, y + 6, 440, 36), value, fn, "AÇIK" if value else "KAPALI", C["violet"]))

    def slider(self, label, desc, value, fn, lo=0.0, hi=1.0, fmt=None, color=None):
        y = self.row(label, desc)
        k = (value - lo) / (hi - lo)
        self.add(Slider((CX, y + 22, 440, 18), max(0.0, min(1.0, k)), lambda v: fn(lo + v * (hi - lo)), color or C["cyan"], "",
                        fmt=(lambda v: fmt(lo + v * (hi - lo))) if fmt else (lambda v: pct(lo + v * (hi - lo)))))

    def choice(self, label, desc, options, current, fn, w=None):
        y = self.row(label, desc)
        n = len(options)
        bw = w or (440 - (n - 1) * 8) // n
        for i, (val, lab) in enumerate(options):
            b = self.add(Button((CX + i * (bw + 8), y + 6, bw, 38), lab, (lambda v=val: fn(v)), accent=C["gold"], size=13, style="tab"))
            b.selected = val == current

    # ------------------------------------------------------------------ arayüz
    def rebuild(self):
        self.widgets = []
        self.rows = []
        self.row_h = 46 if self.cat == "audio" else 56 if self.cat == "perf" else 48 if self.cat == "gpu" else 54 if self.cat == "data" else ROW   # kalabalık sayfalar sık
        for i, (k, lab, ic) in enumerate(CATS):
            b = self.add(Button((40, PY + i * 58, 270, 50), lab, (lambda k=k: self.set_cat(k)), accent=C["violet"], icon=ic, size=15,
                                style="tab"))
            b.selected = k == self.cat
        self.add(Button((24, H - 70, 170, 48), "GERİ", lambda: self.app.go(self.back), icon="arrow_left", accent=C["text_dim"],
                        size=17, hotkey=pygame.K_ESCAPE))
        getattr(self, "build_" + self.cat)()
        if self.cat in SET.GROUPS:
            self.add(Button((PX + PW - 330, PY + PH - 58, 300, 40),
                            "EMİN MİSİN? TEKRAR TIKLA" if self.confirm == "cat" else "BU KATEGORİYİ SIFIRLA", self.reset_cat,
                            accent=C["orange"], size=13))

    def set_cat(self, k):
        self.cat = k
        self.confirm = None
        self.rebuild()

    def sset(self, key, v):
        SET.set(key, v, save=False)
        self._dirty = True

    def changed(self, msg=None, rebuild=True):
        self.app.audio.play("click", 0.6)
        if rebuild:
            self.rebuild()

    # --- GÖRÜNTÜ
    def build_gfx(self):
        q = i18n.PREFS.get("quality", "high")
        self.choice("Grafik kalitesi", i18n.QUALITY_LABEL.get(q, ("", ""))[1], [(k, i18n.QUALITY_LABEL[k][0]) for k in i18n.QUALITY_ORDER],
                    q, self.set_quality, 104)
        self.slider("Parlama (bloom)", "Parlak ışıkların çevresindeki ışıma. 0 = kapalı.", SET.get("bloom_k"),
                    lambda v: self.sset("bloom_k", round(v, 2)), 0.0, 1.5, lambda v: f"×{v:.2f}", C["gold"])
        self.toggle("Süzülen toz zerreleri", "Sinematik ışık huzmelerindeki toz parçacıkları.", SET.get("motes"),
                    lambda v: (SET.set("motes", v), self.changed()))
        self.slider("Yıldız yoğunluğu", "Arka plandaki yıldız sayısı (yeni açılan ekranlarda uygulanır).", SET.get("stars_k"),
                    lambda v: self.sset("stars_k", round(v, 2)), 0.25, 1.5, lambda v: f"×{v:.2f}")
        self.slider("Parçacık miktarı", "Toz, kıvılcım, iniş bulutu gibi parçacık efektleri.", SET.get("fx_k"),
                    lambda v: self.sset("fx_k", round(v, 2)), 0.25, 1.5, lambda v: f"×{v:.2f}")
        self.toggle("Sinematik efektler", "Işık huzmeleri, pus, kenar ışığı, fırça dokusu. Yavaş cihazlarda kapat.",
                    i18n.PREFS.get("cinematic", True), self.set_cinema)
        self.slider("Parlaklık", "Bütün ekranın parlaklığı (karanlık ortam / parlak ekran).", SET.get("brightness"),
                    lambda v: self.sset("brightness", round(v, 2)), 0.6, 1.4, lambda v: f"×{v:.2f}", C["gold"])
        y = self.row("Tam ekran", "Kısayol: F11. Tarayıcıda sayfanın tam ekran düğmesini de kullanabilirsin.")
        self.add(Button((CX, y + 6, 440, 38), "TAM EKRANA GEÇ / ÇIK", self.app.toggle_fullscreen, accent=C["violet"], size=14))

    # --- PERFORMANS
    def build_perf(self):
        y = self.row("Hazır ayarlar", "Kalite, FPS ve efektleri tek tıkla birlikte ayarlar.")
        for i, (k, lab) in enumerate((("perf", "PERFORMANS"), ("balanced", "DENGELİ"), ("high", "YÜKSEK"), ("ultra", "ULTRA"))):
            self.add(Button((CX + i * 112, y + 6, 104, 38), lab, (lambda k=k: self.preset(k)), accent=C["gold"], size=12))
        self.toggle("Açılışta en yüksek ayar", "Oyun her açılışta Ultra kalite ve sınırsız FPS ile başlar.", SET.get("boot_max"),
                    lambda v: (SET.set("boot_max", v), self.changed()))
        self.choice("Kare hızı sınırı", "SINIRSIZ: cihazın verebildiği en yüksek FPS. Düşük sınır pil ve işlemci tasarrufu sağlar.",
                    [(f, f"{f}" if f else "SINIRSIZ") for f in SET.FPS_CHOICES], SET.get("fps_cap"),
                    lambda v: (SET.set("fps_cap", v), self.changed()), 82)
        self.toggle("Dinamik kalite", "FPS 6 saniye boyunca 30'un altında kalırsa kalite bir kademe otomatik düşer.",
                    SET.get("dyn_quality"), lambda v: (SET.set("dyn_quality", v), self.changed()))
        self.choice("3B süper örnekleme", "Koloni 3B görünümünde kenar yumuşatma. OTO: kalite kademesine göre.",
                    [(v, f"×{v:g}" if v else "OTO") for v in SET.SS_CHOICES], float(SET.get("ss") or 0),
                    lambda v: (SET.set("ss", v), self.changed()), 104)
        self.toggle("Hareketli kamerada 45 FPS koruması", "Koloni kamerası hareket ederken kare hızı 45'in altına düşerse 3B süper "
                    "örnekleme geçici olarak ×1,5'e iner; kamera durunca tam kaliteye döner.", SET.get("motion_res"),
                    lambda v: (SET.set("motion_res", v), self.changed()))
        self.toggle("GPU motoru (OpenGL)", tr(self._gpu_status()), bool(SET.get("gpu_engine")),
                    lambda v: (SET.set("gpu_engine", v), self.app.toast("Değişiklik yeniden başlatınca geçerli olur", "gold",
                                                                         "settings"), self.changed()))
        self.toggle("FPS göstergesi", "Sağ altta kare hızı (kısayol: F3).", self.app.fps_show, self.set_fps_show)
        self.toggle("Performans grafiği", "Son 180 karenin süresi (ms), 60 ve 30 FPS çizgileriyle.", SET.get("perf_graph"),
                    lambda v: (SET.set("perf_graph", v), self.changed()))

    # --- 3B MOTOR (GPU; engine/gfxconfig.py)
    def build_gpu(self):
        from ..engine import gfxconfig as GC
        on = getattr(self.app, "gl", None) is not None
        auto = lambda v: "OTO" if v == "auto" else v
        self.choice("Gölge çözünürlüğü", tr(self._gpu_status()) if not on else
                    "Kademe başına gölge haritası. Yüksek değer keskin gölge, daha çok GPU belleği.",
                    [(v, auto(v) if v != 0 else "KAPALI") for v in GC.SHADOW_CHOICES], SET.get("gpu_shadows"),
                    lambda v: (SET.set("gpu_shadows", v), self.changed()), 80)
        self.toggle("Ortam kapanması (SSAO)", "Köşe ve temas noktalarında yumuşak gölge.", SET.get("gpu_ssao"),
                    lambda v: (SET.set("gpu_ssao", v), self.changed()))
        self.toggle("Güneş ışık hüzmeleri", "Tozlu havada ve gün batımında belirgin hacimsel ışık.", SET.get("gpu_rays"),
                    lambda v: (SET.set("gpu_rays", v), self.changed()))
        self.slider("Parlama (GPU bloom)", "HDR parlak bölgelerin ışıması. 0 = kapalı.", float(SET.get("gpu_bloom")),
                    lambda v: self.sset("gpu_bloom", round(v, 2)), 0.0, 2.0, lambda v: f"×{v:.2f}", C["gold"])
        self.toggle("Kenar yumuşatma (FXAA)", "Tırtıklı kenarları yumuşatır; maliyeti çok düşüktür.", SET.get("gpu_fxaa"),
                    lambda v: (SET.set("gpu_fxaa", v), self.changed()))
        self.choice("Görüş mesafesi", "Yapı ve kayaların çizildiği en uzak mesafe (metre). Arazi her zaman çizilir.",
                    [(v, auto(v) if v == "auto" else f"{v} m") for v in GC.VIEW_CHOICES], SET.get("gpu_view"),
                    lambda v: (SET.set("gpu_view", v), self.changed()), 80)
        self.choice("İç çözünürlük", "3B görüntünün çizildiği çözünürlük oranı. DİNAMİK: hedef FPS'i korumak için kendini ayarlar.",
                    [(v, "OTO" if v == "auto" else "DİNAMİK" if v == 0 else f"%{int(v * 100)}") for v in GC.SCALE_CHOICES],
                    SET.get("gpu_scale"), lambda v: (SET.set("gpu_scale", v), self.changed()), 80)
        self.choice("Dinamik hedef FPS", "Yalnız iç çözünürlük DİNAMİK iken kullanılır.", [(v, str(v)) for v in GC.TARGET_CHOICES],
                    SET.get("gpu_target"), lambda v: (SET.set("gpu_target", v), self.changed()), 104)
        self.slider("Parçacık yoğunluğu (GPU)", "Toz izi, egzoz, kıvılcım, fırtına perdesi.", float(SET.get("gpu_particles")),
                    lambda v: self.sset("gpu_particles", round(v, 2)), 0.25, 2.0, lambda v: f"×{v:.2f}")
        self.toggle("Göz uyumu (oto pozlama)", "Karanlık/aydınlık geçişlerde pozlama yavaşça uyum sağlar.",
                    SET.get("gpu_autoexp"), lambda v: (SET.set("gpu_autoexp", v), self.changed()))
        self.toggle("Mercek parlaması", "Güneşe bakarken kamera merceği yansımaları ve kırınım yıldızı.",
                    SET.get("gpu_flare"), lambda v: (SET.set("gpu_flare", v), self.changed()))
        self.toggle("Hareket bulanıklığı", "Hızlı kamera dönüşlerinde film kamerası bulanıklığı (180° deklanşör).",
                    SET.get("gpu_mblur"), lambda v: (SET.set("gpu_mblur", v), self.changed()))
        self.toggle("Örtülme ayıklaması", "Binaların arkasında kalan nesneleri çizme (donanım sorgusu; bir kare "
                    "gecikmeli).", SET.get("gpu_occlusion"), lambda v: (SET.set("gpu_occlusion", v), self.changed()))
        self.toggle("Hacimsel ışık", "Tozlu havada güneş hüzmeleri ve yapıların gölge perdeleri (yüksek/ultra).",
                    SET.get("gpu_volume"), lambda v: (SET.set("gpu_volume", v), self.changed()))
        self.toggle("Zamansal kenar yumuşatma (TAA)", "Kareler arası birikimle daha pürüzsüz kenarlar; hareketli nesnelerde "
                    "hafif iz bırakabilir. Açıkken FXAA kapanır.", SET.get("gpu_taa"),
                    lambda v: (SET.set("gpu_taa", v), self.changed()))

    def _gpu_status(self):
        from ..engine import context as _ctx
        g = _ctx.GL.get()
        if getattr(self.app, "gl", None) is not None and g is not None:
            return "Açık: " + g.caps.renderer[:60]
        if not _ctx.available():
            return "Bu cihazda kullanılamıyor (tarayıcı ya da moderngl yok): yazılım çizici"
        return "Kapalı: yazılım çizici (yeniden başlatınca açılır)" if SET.get("gpu_engine") is False else \
            "Açılamadı: ekran kartı sürücüsü OpenGL 3.3 desteklemiyor, yazılım çizici kullanılıyor"

    def preset(self, k):
        SET.apply_preset(k)
        self.app.toast(tr("Hazır ayar uygulandı") + ": " + tr({"perf": "PERFORMANS", "balanced": "DENGELİ", "high": "YÜKSEK",
                                                                 "ultra": "ULTRA"}[k]), "gold", "settings")
        self.changed()

    def reset_cat(self):
        if self.confirm != "cat":
            self.confirm = "cat"
            self.rebuild()
            return
        SET.reset_group(self.cat)
        if self.cat == "perf":
            self.app.fps_show = False
        self.confirm = None
        self.app.toast("Kategori varsayılana döndü", "orange", "settings")
        self.rebuild()

    def set_quality(self, q):
        i18n.PREFS["quality"] = q
        i18n.save_prefs()
        self.changed()

    def set_cinema(self, v):
        i18n.PREFS["cinematic"] = v
        i18n.save_prefs()
        self.changed()

    def set_fps_show(self, v):
        self.app.fps_show = v
        SET.set("show_fps", v)
        self.changed()

    # --- SES
    def build_audio(self):
        a = SET.get("audio")
        self.toggle("Ses ve müzik", "Bütün sesleri aç / kapat.", a["enabled"], lambda v: self.set_audio("enabled", v, True))
        for key, lab, desc, col in (("master", "Ana ses", "Bütün seslerin ortak düzeyi.", C["violet"]),
                                    ("music", "Müzik", "Sahne müzikleri ve dinamik müzik.", C["cyan"]),
                                    ("sfx", "Etkileşim ve efektler", "Numune, görev, fırlatma, patlama, iniş, keşif sesleri.", C["orange"]),
                                    ("amb", "Ortam", "Rüzgâr, okyanus, üs ve kabin uğultusu, canlı sesleri.", C["green"]),
                                    ("vehicle", "Araçlar", "Rover motoru, çarpma, roket kalkışı.", C["red"]),
                                    ("npc", "NPC sesleri", "Kolonistlerin iş sesleri (yakındaysa, konuma göre).", C["lime"]),
                                    ("alert", "Uyarılar", "Oksijen, batarya, geri sayım ve arıza uyarıları.", C["magenta"]),
                                    ("ui", "Arayüz", "Düğme tıklamaları ve bildirimler.", C["gold"]),
                                    ("voice", "NOVA sesi", "NOVA'nın seslendirme düzeyi.", C["pink"])):
            self.slider(lab, desc, a[key], (lambda v, k=key: self.set_audio(k, round(v, 2))), color=col)
        from .. import voice as _voice
        self.toggle("Seslendirme", tr(_voice.get().status()), a.get("tts", True), lambda v: self.set_audio("tts", v, True))
        self.toggle("Arka planda sustur", "Pencere odağını kaybedince ses duraklar.", a["mute_unfocused"],
                    lambda v: self.set_audio("mute_unfocused", v, True))
        # ses testi düğmeleri başlık satırında (sayfada 12 ayar satırı var)
        for i, (lab, fn) in enumerate((("EFEKT", lambda: self.app.audio.play("success")),
                                       ("ARAYÜZ", lambda: self.app._ui_sound("click")),
                                       ("NOVA", lambda: self.app.audio.speak(tr("Merhaba, ben NOVA. Seslendirme ayarların hazır."))),
                                       ("ORTAM", lambda: self.app.audio.play("whoosh")))):
            self.add(Button((PX + 150 + i * 98, PY + 16, 92, 34), lab, fn, accent=C["cyan"], size=12))

    def set_audio(self, k, v, rebuild=False):
        SET.set_audio(k, v, save=rebuild)
        SET.apply_audio(self.app)
        if rebuild:
            self.changed()
        else:
            self._dirty = True

    # --- OYUN
    def build_game(self):
        self.toggle("NOVA ipuçları", "NOVA'nın öneri ve hatırlatmaları. Kapalıyken yalnız önemli uyarılar gösterilir.",
                    SET.get("nova_hints"), lambda v: (SET.set("nova_hints", v), self.changed()))
        self.choice("Otomatik kayıt", "Belirlenen aralıkta kampanya kaydedilir. Fırlatma, koloni, araştırma gibi olaylarda her zaman kaydedilir.",
                    [(m, f"{m} dk" if m else "KAPALI") for m in SET.AUTOSAVE_CHOICES], SET.get("autosave_min"),
                    lambda v: (SET.set("autosave_min", v), self.changed()), 82)
        self.toggle("Açıklama balonları", "Fare bir düğmenin üstünde durunca çıkan açıklamalar.", SET.get("tooltips"),
                    lambda v: (SET.set("tooltips", v), self.changed()))
        self.choice("Oyun hızı", "Oyun saatinin akışı: gelir, günlük olaylar ve koloni üretimi buna göre hızlanır.",
                    [(v, f"×{v:g}") for v in SET.SPEED_CHOICES], float(SET.get("game_speed")),
                    lambda v: (SET.set("game_speed", v), self.changed()), 104)
        y = self.row("Çevrimiçi sıralama sunucusu", "Boşsa sıralama yalnız bu cihazda tutulur. Anahtar gerekmez (server/leaderboard_server.py).")
        self.lb_input = self.add(TextInput((CX, y + 4, 330, 42), str(SET.get("lb_url") or ""), "https://...", 120,
                                           on_submit=lambda t: self.set_lb(t), accent=C["gold"], size=15))
        self.add(Button((CX + 340, y + 6, 100, 38), "KAYDET", lambda: self.set_lb(self.lb_input.text), accent=C["gold"], size=13,
                        style="gold"))
        self.slider("Bildirim süresi", "Sağ üstteki bildirimlerin ekranda kalma süresi.", SET.get("toast_k"),
                    lambda v: self.sset("toast_k", round(v, 2)), 0.5, 2.5, lambda v: f"{4 * v:.0f} s")
        if self.game.s:
            y = self.row("Ajans adı", "Adı AJANS > AYARLAR'dan değiştirebilirsin (Para gerektirir).")
            self.add(Button((CX, y + 6, 440, 38), "AJANS EKRANINA GİT", lambda: self.app.go("agency", tab=3), accent=C["gold"], size=14))

    def set_lb(self, t):
        SET.set("lb_url", t.strip())
        self.app.toast("Sıralama sunucusu kaydedildi" if t.strip() else "Çevrimiçi sıralama kapalı", "gold", "trophy")
        self.changed()

    # --- ERİŞİLEBİLİRLİK
    def build_access(self):
        cs = self.app.cae.settings
        self.toggle("Hareketi azalt", "Ekran geçişleri neredeyse anında olur, ekran sarsıntısı kapanır.", SET.get("reduce_motion"),
                    lambda v: (SET.set("reduce_motion", v), self.changed()))
        self.slider("Ekran sarsıntısı", "Çarpışma, iniş ve patlamalardaki kamera sarsıntısı.", SET.get("shake"),
                    lambda v: self.sset("shake", round(v, 2)), color=C["orange"])
        self.toggle("Altyazılar", "Önemli sesler ekranda yazıyla da gösterilir (gök gürültüsü, keşif, uyarı).", cs["captions"],
                    lambda v: self.set_cae("captions", v))
        self.toggle("Mono ses", "Sol ve sağ kanal birleşir (tek kulaklık / işitme kaybı).", cs["mono"], lambda v: self.set_cae("mono", v))
        self.toggle("Yüksek frekansları azalt", "Tiz sesler yumuşatılır (4 kHz üstü).", cs["reduce_high"],
                    lambda v: self.set_cae("reduce_high", v, True))
        self.toggle("Ani yüksek sesleri sınırla", "Patlama gibi sesler tavanı aşmaz (bozulmasız sınırlayıcı).", cs["limit_loud"],
                    lambda v: self.set_cae("limit_loud", v, True))
        self.toggle("Yüksek kontrast", "Paneller daha opak olur, yazılar arka plandan daha kolay ayrılır.", SET.get("high_contrast"),
                    lambda v: (SET.set("high_contrast", v), self.changed()))
        self.toggle("Oyun imleci", "Kapalıyken işletim sisteminin standart imleci kullanılır.", SET.get("custom_cursor"),
                    lambda v: (SET.set("custom_cursor", v), self.changed()))

    def set_cae(self, k, v, resynth=False):
        cae = self.app.cae
        cae.settings.set(k, v)
        i18n.save_prefs()
        if resynth:                          # süzgeçler sentez sırasında uygulanır: önbellek yenilenir
            cae.assets.cache.clear()
            cae.assets.bytes = 0
            if cae.world is not None:
                cae.refresh_ambience()
        self.changed()

    # --- DİL
    def build_lang(self):
        self.row("Dil", "Oyunun ana dili Türkçe: her açılış Türkçe başlar; burada bu oturum için dili değiştirebilirsin.")
        for i, (code, label) in enumerate(i18n.LANGS):
            b = self.add(Button((PX + 30 + (i % 3) * 300, PY + 150 + (i // 3) * 70, 280, 56), label, (lambda c=code: self.set_lang(c)),
                                accent=C["cyan"], size=17, style="tab"))
            b.selected = i18n.LANG == code

    def set_lang(self, code):
        i18n.set_lang(code)
        if self.game.s:
            self.app.on_game_ready()
        self.changed()

    # --- KONTROLLER
    def build_keys(self):
        pass

    # --- VERİ
    def build_data(self):
        has = bool(self.game.s)
        y = self.row("Kampanyayı kaydet", "Şu anki ilerlemeyi hemen kaydeder.")
        b = self.add(Button((CX, y + 6, 440, 38), "ŞİMDİ KAYDET", self.save_now, accent=C["green"], icon="save", size=14))
        b.set_enabled(has, "Açık bir kampanya yok")
        y = self.row("Ana menü", "Kampanya kaydedilir ve ana menüye dönülür.")
        b = self.add(Button((CX, y + 6, 440, 38), "ANA MENÜYE DÖN", self.to_menu, accent=C["cyan"], icon="home", size=14))
        b.set_enabled(has, "Açık bir kampanya yok")
        from ..core.api import API, INTERVAL_CHOICES
        live = sum(1 for x in API.status() if x["origin"] == "live")
        self.choice("Canlı veri yenileme", tr("NASA, TÜBİTAK, TÜİK verileri bu aralıkla, yalnız kullanılıyorsa yenilenir. Şu an canlı: {0}/{1} kaynak.")
                    .format(live, len(API.sources)),
                    [(m, f"{m} dk") for m in INTERVAL_CHOICES], int(SET.get("api_interval_min")),
                    lambda v: (SET.set("api_interval_min", v), self.changed()), 80)
        from ..core.cloud import CLOUD
        from ..core import keys as _keys
        self.toggle("Bulut kaydı (GitHub)", tr(CLOUD.status()[0]).format(CLOUD.status()[1]), bool(SET.get("cloud_on")), self.set_cloud)
        y = self.row("GitHub anahtarı", "Yalnız 'gist' yetkili kişisel erişim anahtarı. Bu cihazda saklanır, oyun dosyalarına yazılmaz.")
        self.tok_input = self.add(TextInput((CX, y + 4, 330, 42), _keys.get("github") or "", "ghp_… / github_pat_…", 120,
                                            on_submit=self.set_token, accent=C["cyan"], size=15, masked=True))
        self.add(Button((CX + 340, y + 6, 100, 38), "KAYDET", lambda: self.set_token(self.tok_input.text), accent=C["cyan"], size=13))
        y = self.row("Bulutla eşitle", "Kampanya, ayarlar ve son API verileri buluta gönderilir; bulutta daha yeni kayıt varsa yüklenebilir.")
        b = self.add(Button((CX, y + 6, 215, 38), "ŞİMDİ GÖNDER", self.cloud_push, accent=C["green"], icon="save", size=13))
        b.set_enabled(bool(SET.get("cloud_on") and _keys.get("github") and has), "Bulut kapalı, anahtar yok ya da kampanya yok")
        b = self.add(Button((CX + 225, y + 6, 215, 38), "BULUTTAN YÜKLE", CLOUD.pull, accent=C["gold"], size=13))
        b.set_enabled(bool(CLOUD.remote_newer), "Bulutta daha yeni bir kayıt yok")
        bks = self.game.backups()
        y = self.row("Kayıt yedekleri", tr("Her kayıtta bütünlük özeti yazılır; ana kayıt bozulursa en yeni sağlam yedek otomatik yüklenir. "
                                           "Yedek: {0}/3.").format(len(bks)))
        for k, (i, when, day) in enumerate(bks):
            lab = "EMİN MİSİN?" if self.confirm == f"bk{i}" else f"YEDEK {i} · GÜN {day}"
            b = self.add(Button((CX + k * 148, y + 6, 144, 38), lab, (lambda i=i: self.load_backup(i)), accent=C["gold"], size=12,
                                tooltip=f"{when} tarihli yedeğe dön (şu anki ilerleme kaybolur)"))
            b.pulse = self.confirm == f"bk{i}"
        if not bks:
            draw_none = self.add(Button((CX, y + 6, 440, 38), "HENÜZ YEDEK YOK", lambda: None, accent=C["text_dim"], size=13))
            draw_none.set_enabled(False, "İlk yedek, kayıttan 10 dakika sonra oluşur")
        y = self.row("Ayarları sıfırla", "Görüntü, ses, oyun ve erişilebilirlik ayarları varsayılana döner (kampanya etkilenmez).")
        self.add(Button((CX, y + 6, 440, 38), "EMİN MİSİN? TEKRAR TIKLA" if self.confirm == "reset" else "VARSAYILANLARA DÖN",
                        self.reset, accent=C["orange"], size=14))
        y = self.row("Kampanyayı sil", "Kayıt dosyası ve yedekleri kalıcı olarak silinir. Geri alınamaz.")
        b = self.add(Button((CX, y + 6, 440, 38), "EMİN MİSİN? TEKRAR TIKLA" if self.confirm == "delete" else "KAYDI SİL", self.delete,
                            accent=C["red"], icon="cross", size=14, style="danger"))
        b.set_enabled(has or self.game.has_save(), "Kayıt yok")
        b.pulse = self.confirm == "delete"

    def set_cloud(self, v):
        from ..core.cloud import CLOUD
        SET.set("cloud_on", bool(v))
        if v:
            CLOUD.connect()
        self.changed()

    def set_token(self, t):
        from ..core import keys as _keys
        from ..core.cloud import CLOUD
        _keys.put("github", t.strip())
        self.app.toast("Anahtar bu cihaza kaydedildi" if t.strip() else "Anahtar silindi", "cyan", "save")
        if t.strip() and SET.get("cloud_on"):
            CLOUD.connect()
        self.changed()

    def cloud_push(self):
        ok = self.game.save()                       # yerel kayıt -> "game.saved" -> bulut kuyruğu
        self.app.toast("Kaydedildi, buluta gönderiliyor" if ok else "Yerel kayıt başarısız", "green" if ok else "red", "save")

    def save_now(self):
        ok = self.game.save()
        self.app.toast("Kampanya kaydedildi" if ok else "Kayıt başarısız: " + str(self.game.save_error), "green" if ok else "red", "save")

    def to_menu(self):
        self.game.save()
        self.app.go("intro")

    def reset(self):
        if self.confirm != "reset":
            self.confirm = "reset"
            self.rebuild()
            return
        SET.reset()
        cae = self.app.cae.settings
        cae.d.update({k: v for k, v in cae.DEFAULT.items() if k != "vol"})
        cae.d["vol"] = dict(cae.DEFAULT["vol"])
        cae.save()
        i18n.PREFS["cinematic"] = True
        i18n.save_prefs()
        SET.apply_audio(self.app)
        self.app.fps_show = False
        self.confirm = None
        self.app.toast("Ayarlar varsayılana döndü", "orange", "settings")
        self.rebuild()

    def load_backup(self, i):
        if self.confirm != f"bk{i}":
            self.confirm = f"bk{i}"
            self.rebuild()
            return
        self.confirm = None
        if self.game.load(backup=i):
            self.app.on_game_ready()
            self.app.toast(self.game.load_note or "Yedek yüklendi", "gold", "save")
            self.game.save()
        else:
            self.app.toast("Yedek okunamadı", "red", "warning")
        self.rebuild()

    def delete(self):
        if self.confirm != "delete":
            self.confirm = "delete"
            self.rebuild()
            return
        self.game.delete_save()
        self.game.s = None
        self.confirm = None
        self.app.go("intro")

    # ------------------------------------------------------------------- döngü
    def update(self, dt):
        super().update(dt)
        if getattr(self, "_dirty", False) and not pygame.mouse.get_pressed()[0]:
            self._dirty = False
            i18n.save_prefs()            # kaydırıcı bırakılınca diske yaz

    def draw(self, surf):
        self.bg.draw(surf)
        self.draw_title(surf, sub="Görüntü · performans · ses · oyun · erişilebilirlik · dil · kontroller · veri")
        r = pygame.Rect(PX, PY, PW, PH)
        glass_panel(surf, r, C["violet"], 180, 18)
        lab = dict((k, l) for k, l, _ in CATS)[self.cat]
        draw_text(surf, lab, (r.x + 28, r.y + 22), 20, C["text"], bold=True, glow=scale_color(C["violet"], 0.4))
        for y, label, desc in self.rows:
            pygame.draw.line(surf, (40, 46, 74), (r.x + 24, y + self.row_h - 4), (r.right - 24, y + self.row_h - 4), 1)
            draw_text(surf, label, (r.x + 30, y + 6), 16, C["text"], bold=True)
            if desc:
                draw_paragraph(surf, desc, (r.x + 30, y + 28), CX - r.x - 60, 12, C["text_dim"], max_lines=2)
        if self.cat == "keys":
            self.draw_keys(surf, r)
        elif self.cat == "data":
            draw_text(surf, tr("Kayıt dosyası") + f": {SAVE_FILE}", (r.x + 30, r.bottom - 64), 12, C["text_mute"], raw=True, max_w=r.w - 60)
            draw_text(surf, "Ayarlar kampanyadan ayrı saklanır; kaydı silmek ayarları değiştirmez.", (r.x + 30, r.bottom - 40), 12,
                      C["text_dim"])
        elif self.cat == "audio":
            self.draw_meter(surf, r)
        self.draw_widgets(surf)

    def draw_keys(self, surf, r):
        draw_text(surf, "Tuşlar sabittir; bu liste başvuru içindir.", (r.x + 30, r.y + 58), 13, C["text_dim"])
        y = r.y + 92
        for i, (where, key, what) in enumerate(KEYS):
            if i % 2 == 0:
                pygame.draw.rect(surf, (18, 22, 42), (r.x + 20, y - 4, r.w - 40, 30), border_radius=6)
            draw_text(surf, where, (r.x + 34, y), 14, C["cyan"], bold=True)
            draw_text(surf, key, (r.x + 260, y), 14, C["gold"], bold=True)
            draw_text(surf, what, (r.x + 520, y), 14, C["text"])
            y += 32

    def draw_meter(self, surf, r):
        """Canlı çıkış göstergesi: o an çalan kanal sayısı (karıştırma payı)."""
        try:
            busy = sum(1 for i in range(pygame.mixer.get_num_channels()) if pygame.mixer.Channel(i).get_busy())
        except Exception:
            busy = 0
        x, y = r.right - 300, r.y + 24
        draw_text(surf, tr("Çalan ses kanalı") + f": {busy}", (x, y), 13, C["text_dim"], raw=True)
        for i in range(16):
            col = C["green"] if i < 10 else C["gold"] if i < 14 else C["red"]
            on = i < busy
            pygame.draw.rect(surf, col if on else (30, 36, 56), (x + i * 16, y + 22, 12, 10), border_radius=2)
