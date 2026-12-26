# -*- coding: utf-8 -*-
"""
KOZMOGENİS // UYGULAMA
Pencere, ana döngü, sahne yöneticisi, üst bar (HUD), olay pencereleri,
bildirimler, NOVA balonu ve sahne geçişleri.
"""
import math
import sys
import traceback

import os
import random
import pygame

from . import cinema
from . import art
from . import data as D
from . import i18n
from .audio import Audio
from .config import C, FPS, H, TITLE, TOPBAR_H, W  # noqa: F401
from . import settings as SET
from .i18n import tr
from .fx import overlay, Transition, draw_glow, scale_color, Spring, ease_out_back, clamp
from .game import Game
from .nova import NovaBrain, NovaBubble, draw_nova_face
from .ui import (UI, Button, Toasts, draw_bar, draw_cursor, draw_icon, draw_text, draw_tooltip,
                 fmt_num, glass_panel, text_size, wrap_text, chip)


WEB = sys.platform == "emscripten"      # pygbag ile tarayıcıda çalışıyor
SCENES = {
    "intro": ("intro", "IntroScene"),
    "base": ("base", "BaseScene"),
    "hangar": ("hangar", "HangarScene"),
    "launch": ("launch", "LaunchScene"),
    "flight": ("flight", "FlightScene"),
    "landing": ("landing", "LandingScene"),
    "results": ("results", "ResultsScene"),
    "research": ("research", "ResearchScene"),
    "crew": ("crew", "CrewScene"),
    "depot": ("depot", "DepotScene"),
    "quests": ("quests", "QuestsScene"),
    "nova": ("nova_room", "NovaRoomScene"),
    "control": ("control", "ControlScene"),
    "colony": ("colony", "ColonyScene"),
    "program": ("program", "ProgramScene"),
    "agency": ("agency", "AgencyScene"),
    "solar": ("solar", "SolarScene"),
    "life": ("life", "LifeScene"),
    "settings": ("settings_scene", "SettingsScene"),
    "leaderboard": ("leaderboard", "LeaderboardScene"),
}

NAV = [
    ("base", "ÜS", "home"), ("hangar", "HANGAR", "wrench"), ("research", "AR-GE", "flask"),
    ("crew", "EKİP", "astro"), ("program", "PROGRAM", "satellite"), ("colony", "KOLONİ", "flag"), ("quests", "GÖREV", "chart"),
    ("solar", "ATLAS", "planet"), ("life", "YAŞAM", "flask"), ("nova", "NOVA", "nova"), ("agency", "AJANS", "settings"),
]

COLOR_KEYS = {"cyan": C["cyan"], "gold": C["gold"], "green": C["green"], "red": C["red"], "orange": C["orange"],
              "pink": C["pink"], "lime": C["lime"], "violet": C["violet"], "magenta": C["magenta"]}


class App:
    def __init__(self, headless=False, max_frames=None):
        try:            # pre_init pygame.init()'ten ÖNCE çağrılmalı; yoksa varsayılan küçük tampon kalır (çatırtı)
            from .audio import BUFFER
            pygame.mixer.pre_init(44100, -16, 2, BUFFER)
        except Exception:
            pass
        pygame.init()
        flags = 0
        if hasattr(pygame, "SCALED"):
            flags |= pygame.SCALED | pygame.RESIZABLE
        self.flags = flags
        # GPU motoru (OpenGL): masaüstünde, ayar açıksa; açılamazsa yazılım çiziciye sessizce dönülür
        self.gl = None
        i18n.load_prefs()
        if not headless and not WEB and SET.get("gpu_engine"):
            from .engine import bridge as _br
            self.gl = _br.open_window((W, H), TITLE)
        if self.gl is not None:
            self.screen = pygame.Surface((W, H), pygame.SRCALPHA)     # 2B arayüz; GPU'da 3B'nin üstüne bindirilir
            try:                                                      # gezegen küreleri de ekran kartında
                from .engine.planet import PlanetRenderer
                from . import space3d as _S3
                _S3.set_gpu(PlanetRenderer(self.gl.ctx))
            except Exception as ex:
                print("[app] GPU gezegen çizici kurulamadı:", ex)
        else:
          try:
            self.screen = pygame.display.set_mode((W, H), flags, vsync=1)
          except TypeError:
            self.screen = pygame.display.set_mode((W, H), flags)
          except Exception:
            self.screen = pygame.display.set_mode((W, H))
        pygame.display.set_caption(TITLE)
        if not WEB:
            try:
                pygame.display.set_icon(pygame.image.load(os.path.join(os.path.dirname(__file__), "simge.png")))
            except Exception:
                pass
        try:
            pygame.mouse.set_visible(False)
        except Exception:
            pass
        try:
            pygame.key.start_text_input()
        except Exception:
            pass
        self.clock = pygame.time.Clock()
        i18n.load_prefs()
        SET.boot()                            # açılışta Ultra + sınırsız FPS (AYARLAR > PERFORMANS)
        self.game = Game()
        self.audio = Audio()
        self.audio.preload()
        # Yaşam Motoru <-> Kozmik Ses Motoru ortak olay yolu (iki motor birbirini doğrudan çağırmaz)
        from .life.events import EventBus
        from .cae import CosmicAudio
        self.bus = EventBus()
        self.cae = CosmicAudio(self.audio, self.bus, i18n.PREFS)
        UI.sound_hook = self._ui_sound
        self.nova = NovaBrain(self.game)
        self.bubble = NovaBubble(self.audio)
        self.toasts = Toasts()
        self.trans = Transition()
        self.scenes = {}
        self.scene = None
        self.scene_name = None
        self.running = True
        self.max_frames = max_frames
        self.frame = 0
        self.fps_show = bool(SET.get("show_fps"))
        self.save_t = 0.0
        from collections import deque
        self.frame_ms = deque(maxlen=180)     # ayrıntılı performans grafiği
        self.slow_t = 0.0                     # dinamik kalite: FPS'in düşük kaldığı süre
        self._bright = None
        self.modal = None
        self.modal_buttons = []
        self.modal_k = Spring(0.0, 170, 18)
        self.nav_buttons = []
        self._build_nav()
        self.fullscreen = False
        SET.apply_audio(self)
        self._init_core()
        self.go("intro", instant=True)
        self.start_loading()

    # --------------------------------------------------------------- çekirdek modüller
    def _init_core(self):
        """API yöneticisi ve bulut modülü kaydolur; her karede korumalı güncellenir (bkz. core/modules.py)."""
        from .core import modules, events, log
        from .core.api import API
        from .core.cloud import CLOUD
        from .nova_ai import live as _live  # noqa: F401  (NASA/TÜBİTAK kaynaklarını API'ye kaydeder)
        modules.register("api", API)
        modules.register("cloud", CLOUD)
        CLOUD.payload_fn = self._cloud_payload
        CLOUD.apply_fn = self._cloud_apply
        events.on("game.saved", lambda ev: CLOUD.push())
        events.on("cloud.remote_newer", lambda ev: self.toast(tr("Bulutta daha yeni bir kayıt var: AYARLAR > VERİ"), "cyan", "save"))
        self.scene_errors = 0
        if CLOUD.enabled():
            CLOUD.connect()
        log.info("app", "çekirdek modüller hazır")

    def _scene_failed(self, where, ex):
        from .core import log
        self.scene_errors = getattr(self, "scene_errors", 0) + 1
        log.error("scene." + str(self.scene_name), f"{where}: {ex}", ex)
        if self.scene_errors >= 3 and not self.trans.active:   # sürekli hata: güvenli ekrana dön
            self.scene_errors = 0
            safe = "base" if self.game.s and self.scene_name != "base" else "intro"
            self.toast(tr("Ekran hatası günlüğe yazıldı; güvenli ekrana dönüldü"), "red", "cross")
            try:
                self.go(safe, instant=True)
            except Exception as ex2:
                log.error("app", f"güvenli ekrana dönülemedi: {ex2}", ex2)

    def _cloud_payload(self):
        from .core.api import API
        return {"game": self.game.s or {}, "settings": dict(i18n.PREFS.get("settings") or {}),
                "api": {"status": API.status(), "cache": {k: v[0] for k, v in API.data.items()}}}

    def _cloud_apply(self, d):
        """Buluttaki kaydı yerel kayda yazar ve kampanyayı yeniden yükler (oyuncu onayıyla)."""
        import json as _json
        from .config import SAVE_DIR, SAVE_FILE
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        with open(SAVE_FILE, "w", encoding="utf-8") as f:
            _json.dump(d["game"], f, ensure_ascii=False)
        st = d.get("settings")
        if isinstance(st, dict):
            keep = {k: i18n.PREFS.get("settings", {}).get(k) for k in ("cloud_on", "cloud_gist")}
            i18n.PREFS["settings"] = dict(st, **{k: v for k, v in keep.items() if v is not None})
            i18n.save_prefs()
        if self.game.load():
            self.on_game_ready()
            self.toast(tr("Buluttaki kayıt yüklendi"), "green", "save")

    # --------------------------------------------------------------- yükleme
    def start_loading(self):
        """İlk açılışta ağır görselleri (Dünya dokusu, boyalı menü) arka planda hazırla.
        Bu sırada pencere yükleme ekranı gösterir ve tepki vermeye devam eder
        (Windows'ta 'Yanıt vermiyor' uyarısı çıkmaz)."""
        from . import paint
        from . import space3d as S3
        self.load_steps = []
        self.load_planets = {}
        if not paint.is_ready("menu", (W + 48, H + 27)):
            # her adım bir NASA dokusunu hazırlar; yükleme ekranı hazır olan gezegeni hemen gösterir
            self.load_steps = [("earth", lambda: S3.texture("earth", 1024)),
                               ("moon", lambda: S3.texture("moon", 512)),
                               ("mars", lambda: S3.texture("mars", 512)),
                               ("venus", lambda: S3.texture("venus", 512)),
                               ("jupiter", lambda: S3.texture("jupiter", 512)),
                               ("menu", lambda: paint.warm("menu", (W + 48, H + 27)))]
        if self.audio.ok:                     # menü ve üs müziği önceden: sahneye girince takılma olmaz
            self.load_steps.append(("music", lambda: self.audio.prepare_music(("menu", "base"))))
        self.load_done = 0
        self.load_error = None
        self.loading = False
        if not self.load_steps:
            return
        if WEB:                              # tarayıcı (WebAssembly): iş parçacığı yok, adımlar kareler arasında
            self.loading = True
            self.load_t = 0.0
            return
        if os.environ.get("AETHERX_SYNC_LOAD") == "1":
            for _, fn in self.load_steps:
                fn()
            self.load_done = len(self.load_steps)
            return
        import threading

        def work():
            try:
                for _, fn in self.load_steps:
                    fn()
                    self.load_done += 1
            except Exception as ex:          # yükleme başarısız olsa da oyun açılsın
                self.load_error = ex
            self.loading = False
        self.loading = True
        self.load_t = 0.0
        threading.Thread(target=work, daemon=True).start()

    LOAD_LABEL = {"earth": "Dünya · NASA Blue Marble + Black Marble", "moon": "Ay · NASA LRO renkli mozaiği",
                  "mars": "Mars · NASA Viking küresel mozaiği", "venus": "Venüs · bulut katmanı",
                  "jupiter": "Jüpiter · NASA Cassini haritası", "menu": "Ana menü görseli", "music": "Müzik ve ses"}

    def _load_planet(self, key, R):
        """Dokusu hazır gezegeni bir kez 3B çizer (NASA dokusu + Güneş ışığı) ve önbelleğe alır."""
        img = self.load_planets.get(key)
        if img is None:
            from . import space3d as S3
            import numpy as np
            th = 1024 if key == "earth" else 512
            if not S3.has_texture(key, th):
                return None
            try:
                M = S3.rot_z(math.radians(-14)) @ S3.rot_x(0.3)
                L = S3.norm3(np.array((-0.7, 0.35, 0.62), dtype=np.float32))
                img = S3.to_surface(S3.render_body(key, R, M, L, {"earth": 1.9, "moon": 0.2, "mars": 2.4}.get(key, 0.6),
                                                   0.0, th))
            except Exception:
                img = False
            self.load_planets[key] = img
        return img or None

    def draw_loading(self):
        surf = self.screen
        surf.fill((3, 5, 14))
        t = self.load_t
        rng = random.Random(4)
        for _ in range(320):
            x, y = rng.randint(0, W - 1), rng.randint(0, H - 1)
            b = int(70 + 130 * (0.5 + 0.5 * math.sin(t * rng.uniform(0.5, 2.0) + x)))
            surf.set_at((x, y), (b, b, min(255, b + 30)))
        draw_glow(surf, (W // 2, 150), 360, C["cyan"], 0.16)
        draw_glow(surf, (W - 200, H - 120), 300, (150, 90, 255), 0.12)
        draw_text(surf, "UZAY AJANSI · KOLONİ · MEDENİYET", (W // 2, 70), 15, C["cyan"], bold=True, anchor="midtop")
        draw_text(surf, "KOZMOGENİS", (W // 2, 150), 96, C["white"], bold=True, anchor="center", glow=C["cyan"], raw=True)
        draw_text(surf, "Gezegenler NASA görüntüleri ve NASA verileriyle", (W // 2, 210), 18, C["text_dim"], anchor="midtop")
        # gezegen sırası: dokusu hazır olan NASA görüntüsüyle belirir, olmayan dönen halka
        keys = ["moon", "mars", "earth", "venus", "jupiter"]
        sizes = {"moon": 52, "mars": 62, "earth": 84, "venus": 76, "jupiter": 104}
        xs = [W * 0.14, W * 0.32, W * 0.5, W * 0.68, W * 0.86]
        cy = 400
        for key, x in zip(keys, xs):
            R = sizes[key]
            img = self._load_planet(key, R)
            nd = D.NASA[key]
            if img:
                from . import space3d as S3
                halo = S3.atmo_halo(key, R, (-0.7, 0.35, 0.62))        # gerçekçi atmosfer halesi (havasız Ay'da yok)
                if halo:
                    surf.blit(halo, (int(x) - halo.get_width() // 2, cy - halo.get_height() // 2))
                surf.blit(img, (x - img.get_width() / 2, cy - img.get_height() / 2))
                col = C["text"]
            else:
                a = (t * 3 + x) % math.tau
                pygame.draw.circle(surf, (30, 40, 70), (int(x), cy), R, 1)
                pygame.draw.arc(surf, C["cyan"], (x - R, cy - R, R * 2, R * 2), a, a + 1.4, 2)
                col = C["text_dim"]
            draw_text(surf, nd["name"].upper(), (x, cy + 118), 17, col, bold=True, anchor="midtop")
            g = i18n.num(nd['g'], 2)
            dk = i18n.num(nd['diam_km'])
            draw_text(surf, f"{g} m/s² · {dk} km", (x, cy + 142), 13, C["text_dim"],
                      anchor="midtop")
            draw_text(surf, f"ort. {nd['temp_c']} °C", (x, cy + 160), 13, C["text_dim"], anchor="midtop")
        draw_text(surf, f"Kaynak: {D.NASA_SOURCE}", (W // 2, cy + 190), 12, scale_color(C["text_dim"], 0.8),
                  anchor="midtop")
        # ilerleme
        n = max(1, len(self.load_steps))
        frac = min(1.0, (self.load_done + 0.5) / n)
        draw_bar(surf, (W // 2 - 320, 650, 640, 12), frac, C["cyan"])
        cur = self.load_steps[min(self.load_done, n - 1)][0] if self.load_steps else "menu"
        draw_text(surf, self.LOAD_LABEL.get(cur, "Hazırlanıyor") + " hazırlanıyor…", (W // 2, 676), 17, C["text"],
                  bold=True, anchor="midtop")
        draw_text(surf, f"{int(frac * 100)}%", (W // 2 + 320, 630), 14, C["cyan"], anchor="bottomright")
        # dönen NASA bilgisi
        fact, src = D.NASA_FACTS[int(t / 5) % len(D.NASA_FACTS)]
        r = pygame.Rect(W // 2 - 420, 730, 840, 86)
        glass_panel(surf, r, C["gold"], 150, 14, glow=False)
        draw_text(surf, fact, (r.centerx, r.y + 16), 17, C["text"], anchor="midtop", max_w=r.w - 40)
        draw_text(surf, "Kaynak: " + src, (r.centerx, r.y + 52), 13, C["gold"], anchor="midtop")
        self.present()

    def draw_captions(self, surf):
        """Erişilebilirlik: sesli olayların altyazıları (Kozmik Ses Motoru)."""
        caps = list(self.cae.events.captions)[-2:] if self.cae.settings["captions"] else []
        y = H - 34
        for _, txt in reversed(caps):
            txt = i18n.tr(txt)
            w, h = text_size(txt, 15, raw=True)
            r = pygame.Rect(W // 2 - w // 2 - 12, y - 4, w + 24, h + 8)
            pygame.draw.rect(surf, (4, 8, 18), r, border_radius=8)
            pygame.draw.rect(surf, (40, 80, 110), r, 1, border_radius=8)
            draw_text(surf, txt, (W // 2, y), 15, C["text"], anchor="midtop", raw=True)
            y -= h + 12

    # ----------------------------------------------------------------- yardımcı
    def _ui_sound(self, name):
        if name == "hover":                       # düğme üzeri sesi kaldırıldı
            return
        vol = {"hover": 0.35, "tick": 0.4, "type": 0.5}.get(name, 0.8)
        self.audio.play(name, vol * self.audio.ui_vol / 0.8)

    def toast(self, text, color="cyan", icon="check"):
        self.toasts.push(text, COLOR_KEYS.get(color, color if isinstance(color, tuple) else C["cyan"]), icon)

    def say(self, text, mood="calm", highlight=None, priority=False):
        if not priority and not SET.get("nova_hints"):      # AYARLAR > OYUN: NOVA ipuçları kapalı
            return
        self.bubble.level = max(1, self.game.nova_level) if self.game.s else 1
        self.bubble.say(text, mood, highlight, priority)

    def on_game_ready(self):
        """Yeni oyun / kayıt yüklendikten sonra: kıyafet stili, korunan isimler."""
        g = self.game
        art.SUIT_STYLE = g.s["suit"]["type"]
        i18n.protected.clear()
        i18n.protected.update({g.name, g.name.upper()})
        i18n._cache.clear()

    def get_scene(self, name):
        sc = self.scenes.get(name)
        if sc is None:
            mod_name, cls_name = SCENES[name]
            mod = __import__(f"aetherx.scenes.{mod_name}", fromlist=[cls_name])
            sc = getattr(mod, cls_name)(self)
            self.scenes[name] = sc
        return sc

    def go(self, name, instant=False, **kw):
        def switch():
            if self.scene:
                try:
                    self.scene.exit()
                except Exception:
                    traceback.print_exc()
            self.scene = self.get_scene(name)
            self.scene_name = name
            self.scene.enter(**kw)
            if self.scene.music:
                self.audio.music(self.scene.music)
            self.audio.ambient(self.scene.ambient)
            for b in self.nav_buttons:
                b.selected = (b.data == name)
        if instant:
            switch()
        else:
            if self.trans.active:
                return
            self.audio.play("whoosh", 0.5)
            self.trans.start(switch, 0.32)

    # ------------------------------------------------------------------ üst bar
    def _build_nav(self):
        self.nav_buttons = []
        x = W - 24
        for key, label, icon in reversed(NAV):
            w = 76
            x -= w + 3
            b = Button((x, 10, w, 44), label, (lambda k=key: self.go(k)), icon=icon, size=12, style="tab",
                       tooltip=None, data=key)
            self.nav_buttons.append(b)
        self.nav_buttons.reverse()

    def draw_topbar(self, surf):
        g = self.game
        bar = getattr(self, "_topbar_grad", None)       # değişmeyen degrade bir kez çizilir
        if bar is None:
            bar = self._topbar_grad = pygame.Surface((W, TOPBAR_H), pygame.SRCALPHA)
            for y in range(TOPBAR_H):
                k = y / TOPBAR_H
                pygame.draw.line(bar, (6, 12, 28, int(235 - 60 * k)), (0, y), (W, y))
        surf.blit(bar, (0, 0))
        acc = g.color
        pygame.draw.line(surf, scale_color(acc, 0.6), (0, TOPBAR_H), (W, TOPBAR_H), 1)
        draw_glow(surf, ((self.frame * 3) % W, TOPBAR_H), 20, acc, 0.5)
        # amblem
        cx, cy = 38, TOPBAR_H // 2
        draw_glow(surf, (cx, cy), 30, acc, 0.7)
        pygame.draw.circle(surf, (8, 14, 30), (cx, cy), 21)
        pygame.draw.circle(surf, acc, (cx, cy), 21, 2)
        draw_icon(surf, "rocket", (cx, cy), 24, acc)
        draw_text(surf, g.name.upper(), (68, 9), 19, C["text"], bold=True)
        xp, need, frac = g.xp_progress()
        draw_text(surf, f"SV {g.s['agency']['level']} · {g.badge()}", (68, 33), 12, scale_color(acc, 1.0), bold=True)
        draw_bar(surf, (68, 51, 190, 5), frac, acc, glow=False)
        # kaynaklar
        x = 280
        items = [
            ("money", fmt_num(g.money), C["gold"], "Para"),
            ("rp", fmt_num(g.rp), C["cyan"], "Araştırma Puanı"),
            ("fuel", f"{int(g.s['fuel'])}/{g.fuel_cap()}", C["orange"], "Yakıt Deposu (kg)"),
            ("clock", g.time_label(), C["text"], "Oyun saati"),
        ]
        for icon, val, col, tip in items:
            w = text_size(val, 16, True)[0] + 42
            r = pygame.Rect(x, 12, w, 40)
            s = pygame.Surface(r.size, pygame.SRCALPHA)
            pygame.draw.rect(s, (*col, 22), s.get_rect(), border_radius=12)
            pygame.draw.rect(s, (*col, 90), s.get_rect(), 1, border_radius=12)
            surf.blit(s, r)
            draw_icon(surf, icon, (r.x + 18, r.centery), 18, col)
            draw_text(surf, val, (r.x + 32, r.centery), 16, C["text"], bold=True, anchor="midleft")
            if r.collidepoint(UI.mouse):
                UI.set_tooltip(tip, col)
            x += w + 6
        storm = g.storm_active()
        if storm and self.scene_name not in ("solar", "base"):
            k = 0.5 + 0.5 * math.sin(UI.time * 6)
            chip(surf, (W - 24, TOPBAR_H + 8), "GÜNEŞ FIRTINASI", scale_color(C["gold"], 0.7 + 0.3 * k), 13,
                 anchor="topright", icon="storm")
        elif g.s["research"]["active"] and self.scene_name not in ("solar", "research"):
            key, frac, left = g.research_progress()
            r = pygame.Rect(W - 224, TOPBAR_H + 8, 200, 32)
            draw_text(surf, D.RESEARCH_BY_KEY[key]["name"], (r.x, r.y), 12, C["text"], bold=True, max_w=200)
            draw_bar(surf, (r.x, r.y + 20, 200, 6), frac, C["cyan"], glow=False)
        for b in self.nav_buttons:
            if b.data == "quests":
                b.badge = g.unclaimed_quests() or None
            b.draw(surf)

    # --------------------------------------------------------------- modal
    def open_event(self, ev):
        self.modal = {"kind": "event", "ev": ev}
        self.modal_k.snap(0.0)
        self.modal_k.target = 1.0
        self.modal_buttons = []
        n = len(ev["choices"])
        bw = 560
        for i, ch in enumerate(ev["choices"]):
            b = Button((W // 2 - bw // 2, H // 2 + 30 + i * 62, bw, 50), ch["label"],
                       (lambda j=i: self._resolve_event(j)), accent=C["gold"] if i == 0 else C["cyan"], size=16)
            self.modal_buttons.append(b)
        self.audio.play("alarm", 0.4)
        self.say(f"{self.game.name}, karar vermen gereken bir durum var: {ev['title']}.", "think")

    def _resolve_event(self, i):
        notes = self.game.resolve_event(i) or []
        self.modal = None
        self.modal_buttons = []
        if notes:
            self.toast(" · ".join(notes), "gold", "star")
        if self.scene:
            self.scene.rebuild()

    def open_victory(self):
        self.modal = {"kind": "victory"}
        self.modal_k.snap(0.0)
        self.modal_k.target = 1.0
        self.modal_buttons = [Button((W // 2 - 180, H // 2 + 170, 360, 56), "KAMPANYAYA DEVAM", self._close_victory,
                                     accent=C["gold"], size=18, style="big")]
        self.audio.play("success")
        self.audio.music("menu")
        self.say(f"Tebrikler {self.game.name}! Jüpiter'de dev koloniyi kurdun. İnsanlık artık gezegenler arası bir tür.",
                 "happy", priority=True)

    def _close_victory(self):
        self.game.s["flags"]["victory_seen"] = True
        self.game.save()
        self.modal = None
        self.modal_buttons = []
        if self.scene and self.scene.music:
            self.audio.current = None
            self.audio.music(self.scene.music)

    def draw_modal(self, surf):
        if not self.modal:
            return
        k = clamp(self.modal_k.value, 0, 1.2)
        overlay(surf, (2, 4, 12, int(180 * min(1, k))))
        if self.modal["kind"] == "event":
            ev = self.modal["ev"]
            n = len(ev["choices"])
            r = pygame.Rect(0, 0, 680, 220 + n * 62)
            r.center = (W // 2, H // 2 + 20 + int((1 - k) * 60))
            glass_panel(surf, r, C["gold"], 230, 20, strong=True)
            draw_icon(surf, "warning", (r.x + 44, r.y + 44), 30, C["gold"])
            draw_text(surf, "AJANS KARARI", (r.x + 80, r.y + 22), 14, C["gold"], bold=True)
            draw_text(surf, ev["title"], (r.x + 80, r.y + 40), 28, C["text"], bold=True)
            lines = wrap_text(ev["text"], 18, r.w - 80)
            for i, ln in enumerate(lines[:4]):
                draw_text(surf, ln, (r.x + 40, r.y + 92 + i * 24), 18, C["text_dim"], raw=True)
            for i, b in enumerate(self.modal_buttons):
                b.rect.y = r.y + 150 + i * 62
        elif self.modal["kind"] == "victory":
            r = pygame.Rect(0, 0, 820, 460)
            r.center = (W // 2, H // 2 + int((1 - k) * 80))
            glass_panel(surf, r, C["gold"], 235, 24, strong=True)
            t = UI.time
            for i in range(14):
                a = t * 0.5 + i * math.tau / 14
                draw_glow(surf, (r.centerx + math.cos(a) * 330, r.y + 110 + math.sin(a) * 60), 26, C["gold"], 0.5)
            draw_icon(surf, "trophy", (r.centerx, r.y + 90), 70, C["gold"])
            draw_text(surf, "KAMPANYA ZAFERİ", (r.centerx, r.y + 150), 44, C["gold"], bold=True, anchor="midtop",
                      glow=C["gold"])
            draw_text(surf, f"{self.game.name}, Jüpiter'de dev koloniyi kurdu!", (r.centerx, r.y + 214), 22, C["text"],
                      bold=True, anchor="midtop")
            st = self.game.s["stats"]
            draw_text(surf, f"{st['launches']} fırlatma · {st['asteroids']} asteroit · {st['photos']} fotoğraf · "
                            f"{self.game.colony_count()} koloni · Gün {self.game.day}",
                      (r.centerx, r.y + 256), 17, C["text_dim"], anchor="midtop")
            draw_text(surf, "Güneş Sistemi artık senin. Kolonileri büyütmeye devam edebilirsin.",
                      (r.centerx, r.y + 290), 17, C["text_dim"], anchor="midtop")
            for b in self.modal_buttons:
                b.rect.centery = r.y + 380
        for b in self.modal_buttons:
            b.draw(surf)

    # ---------------------------------------------------------------- döngü
    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        try:
            pygame.display.toggle_fullscreen()
        except Exception:
            pass

    def handle_event(self, e):
        if self.gl is not None:
            e = self.gl.map_event(e)                 # pencere pikseli -> mantıksal 1600×900
        if e.type == pygame.QUIT:
            self.running = False
            return
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_F11:
                self.toggle_fullscreen()
                return
            if e.key == pygame.K_F3:
                self.fps_show = not self.fps_show
                SET.set("show_fps", self.fps_show)
                return
        # pencere odağı kaybolunca sesi duraklat (AYARLAR > SES)
        if e.type in (getattr(pygame, "WINDOWFOCUSLOST", -1), getattr(pygame, "WINDOWFOCUSGAINED", -1)):
            if SET.get("audio")["mute_unfocused"] and pygame.mixer.get_init():
                if e.type == pygame.WINDOWFOCUSLOST:
                    pygame.mixer.pause()
                else:
                    pygame.mixer.unpause()
        if self.trans.active:
            return
        if self.modal:
            UI.modal_lock = True
            for b in self.modal_buttons:
                if b.handle(e):
                    break
            return
        UI.modal_lock = False
        if self.bubble.handle(e):
            return
        if self.scene and self.scene.show_topbar and self.game.s:
            for b in self.nav_buttons:
                if b.handle(e):
                    return
        if self.scene:
            self.scene.handle(e)

    def perf_update(self, dt):
        """Kare süresi geçmişi + dinamik kalite (FPS 6 sn boyunca 30'un altındaysa kaliteyi bir kademe düşür)."""
        self.frame_ms.append(dt * 1000.0)
        if not SET.get("dyn_quality") or getattr(self, "loading", False) or self.trans.active:
            self.slow_t = 0.0
            return
        fps = self.clock.get_fps()
        self.slow_t = self.slow_t + dt if 0 < fps < 30 else 0.0
        lv = i18n.quality_level()
        if self.slow_t > 6.0 and lv > 0:
            self.slow_t = -10.0                  # yeni kademe ölçülsün diye bekleme
            i18n.PREFS["quality"] = i18n.QUALITY_ORDER[lv - 1]
            i18n.save_prefs()
            self.toast(tr("Dinamik kalite: {0}").format(tr(i18n.QUALITY_LABEL[i18n.PREFS["quality"]][0])), "orange", "settings")

    def update(self, dt):
        self.perf_update(dt)
        UI.time += dt
        UI.mouse = pygame.mouse.get_pos()
        UI.tooltip = None
        g = self.game
        if g.s and self.scene_name not in ("intro",) and not getattr(self.scene, "freeze_game", False):
            g.update(dt)
            for text, color, icon, sound in g.notes:
                self.toast(text, color, icon)
                if sound:
                    self.audio.play(sound, 0.7)
            g.notes.clear()
            if not self.modal and self.scene and self.scene.allow_events and not self.trans.active:
                if g.s["flags"]["victory"] and not g.s["flags"]["victory_seen"]:
                    self.open_victory()
                else:
                    ev = g.pending_event()
                    if ev:
                        self.open_event(ev)
        self.audio.update(dt)
        self.bus.t += dt
        self.cae.update(dt)
        from .core import modules as _mods, events as _ev
        _mods.update_all(dt)                  # API, bulut ve öteki modüller: hata verirse yalıtılır
        _ev.pump()
        if self.scene:
            try:
                self.scene.update(dt)
                self.scene_errors = 0
            except Exception as ex:           # bir ekranın hatası oyunu çökertmez: günlüğe yazılır, üsse dönülür
                self._scene_failed("update", ex)
        if self.scene and self.scene.show_topbar and g.s:
            for b in self.nav_buttons:
                b.update(dt)
        for b in self.modal_buttons:
            b.update(dt)
        self.modal_k.update(dt)
        self.bubble.x = getattr(self.scene, "bubble_x", 24) if self.scene else 24
        self.bubble.update(dt)
        self.toasts.update(dt)
        self.trans.update(dt)

    def draw(self):
        if getattr(self, "loading", False):
            self.load_t = getattr(self, "load_t", 0.0) + 1 / 60
            self.draw_loading()
            return
        surf = self.screen
        if self.scene:
            try:
                self.scene.draw(surf)
            except Exception as ex:
                self._scene_failed("draw", ex)
                surf.fill((6, 8, 18))
            cinema.bloom(surf, i18n.quality().get("bloom", 0.6) * self.scene.bloom_k)
            if self.scene.show_topbar and self.game.s:
                self.draw_topbar(surf)
        self.bubble.draw(surf)
        self.draw_modal(surf)
        self.toasts.draw(surf)
        self.draw_captions(surf)
        draw_tooltip(surf)
        self.trans.draw(surf)
        b = float(SET.get("brightness"))
        if abs(b - 1.0) > 0.01:                    # AYARLAR > GÖRÜNTÜ: parlaklık
            if self._bright is None or self._bright[0] != round(b, 2):
                ov = pygame.Surface((W, H))
                v = int(abs(b - 1.0) * 255)
                ov.fill((v, v, v))
                self._bright = (round(b, 2), ov)
            surf.blit(self._bright[1], (0, 0), special_flags=pygame.BLEND_RGB_ADD if b > 1 else pygame.BLEND_RGB_SUB)
        if self.fps_show:
            draw_text(surf, f"{self.clock.get_fps():.0f} FPS", (W - 10, H - 24), 14, C["lime"], anchor="topright", raw=True)
        if SET.get("perf_graph") and len(self.frame_ms) > 2:
            self.draw_perf(surf)
        acc = self.game.color if self.game.s else C["cyan"]
        want_sys = not SET.get("custom_cursor")
        if want_sys != getattr(self, "_sys_cursor", False):
            self._sys_cursor = want_sys
            try:
                pygame.mouse.set_visible(want_sys)
            except Exception:
                pass
        draw_cursor(surf, acc)
        self.present()

    def present(self):
        """Kareyi ekrana ver: GPU kipinde arayüz dokusu 3B görüntünün üstüne bindirilir."""
        if self.gl is not None:
            try:
                self.gl.present(self.screen)
                return
            except Exception as ex:
                from .core import log
                log.error("gpu", f"sunum hatası: {ex}", ex)
        pygame.display.flip()

    def draw_perf(self, surf):
        """Kare süresi grafiği (ms): yeşil çizgi 16,7 ms (60 FPS), sarı 33 ms (30 FPS)."""
        gw, gh = 300, 90
        x0, y0 = W - gw - 14, H - gh - 48
        pygame.draw.rect(surf, (6, 10, 22), (x0, y0, gw, gh), border_radius=6)
        mx = 50.0
        for ms, col in ((16.7, (60, 160, 90)), (33.3, (190, 160, 60))):
            yy = y0 + gh - ms / mx * gh
            pygame.draw.line(surf, col, (x0, yy), (x0 + gw, yy), 1)
        data = list(self.frame_ms)
        pts = [(x0 + i * gw / (len(data) - 1), y0 + gh - min(mx, v) / mx * gh) for i, v in enumerate(data)]
        pygame.draw.lines(surf, C["cyan"], False, pts, 1)
        avg = sum(data) / len(data)
        worst = max(data)
        draw_text(surf, tr("kare") + f" {avg:.1f} ms · " + tr("en kötü") + f" {worst:.0f} ms · " + tr(i18n.QUALITY_LABEL[i18n.PREFS.get('quality', 'high')][0]),
                  (x0 + 6, y0 + 4), 11, C["text"], raw=True)

    async def run_async(self):
        """Tarayıcı sürümü (pygbag): her karede kontrolü tarayıcıya geri ver."""
        import asyncio
        while self.running and getattr(self, "loading", False):
            dt = self.clock.tick(30) / 1000.0
            self.load_t += dt
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.running = False
            self.draw_loading()
            await asyncio.sleep(0)
            if self.load_done < len(self.load_steps):
                try:
                    self.load_steps[self.load_done][1]()
                except Exception as ex:
                    self.load_error = ex
                self.load_done += 1
            else:
                self.loading = False
        while self.running:
            dt = self.clock.tick(SET.get("fps_cap") or 0) / 1000.0
            dt = min(dt, 1 / 20)
            for e in pygame.event.get():
                self.handle_event(e)
            self.update(dt)
            self.draw()
            self.frame += 1
            self.autosave(dt)
            await asyncio.sleep(0)

    def autosave(self, dt):
        """AYARLAR > OYUN: belirlenen dakikada bir kampanyayı kaydet (0 = yalnız olaylarda kaydedilir)."""
        m = SET.get("autosave_min")
        if not (m and self.game.s):
            return
        self.save_t += dt
        if self.save_t >= m * 60:
            self.save_t = 0.0
            try:
                self.game.save()
            except Exception:
                pass

    def run(self):
        while self.running and getattr(self, "loading", False):
            dt = self.clock.tick(30) / 1000.0
            self.load_t += dt
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.running = False
            self.draw_loading()
        while self.running:
            dt = self.clock.tick(SET.get("fps_cap") or 0) / 1000.0
            dt = min(dt, 1 / 20)
            for e in pygame.event.get():
                self.handle_event(e)
            self.update(dt)
            self.draw()
            self.frame += 1
            self.autosave(dt)
            if self.max_frames and self.frame >= self.max_frames:
                break
        if self.game.s:
            self.game.save()
        pygame.quit()
