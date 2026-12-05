# -*- coding: utf-8 -*-
"""
MARS KEŞİF — gezilebilir 3B koloni (oyuncu yaya; rover, NPC'ler ve görevler ayrı modüllerden bağlanır).
Kontroller: W A S D yürü · SHIFT koş · SPACE zıpla · E etkileşim · sağ tık/sol tık sürükle kamera · tekerlek yakınlaştır ·
M büyük harita · ESC çık. Dokunmatik: sol altta hareket çubuğu, sağ altta düğmeler (dokunuş algılanınca görünür).
Ekranlarda veri türü etiketlenir: GERÇEK VERİ (NASA/TÜBİTAK/TÜİK ya da gerçek fizik), OYUN SİMÜLASYONU, NOVA YORUMU.
"""
import math
import os
import sys

import pygame

from . import Scene
from .. import i18n
from ..config import C, H, TOPBAR_H, W
from ..core import events, log
from ..fx import draw_glow
from ..i18n import tr
from ..mars import world as Wd
from ..mars.player import Player
from ..mars.render import Renderer, transform_pack
from ..colony3d import colonist_packed
from ..ui import Button, chip, draw_bar, draw_paragraph, draw_text, glass_panel

WEB = sys.platform == "emscripten"
O2_DRAIN = 0.35            # %/sn kask dışında (oyun dengesi: ~4,5 dk)
TAG = {"real": ("GERÇEK VERİ", C["green"]), "sim": ("OYUN SİMÜLASYONU", C["gold"]), "ai": ("NOVA YORUMU", C["violet"])}


def _clip(text, n):
    """Uzun metni cümle sınırında kısaltır (kelime ortasında kesmez)."""
    if len(text) <= n:
        return text
    cut = text[:n]
    i = max(cut.rfind(". "), cut.rfind("; "))
    return (cut[:i + 1] if i > n // 3 else cut[:cut.rfind(" ")]) + " …"


class _WeatherTick:
    """Hava sistemini oyun saatine bağlar (modül döngüsünde korumalı çalışır)."""

    def __init__(self, scene):
        self.sc = scene
        self.last = None
        self.clock = None

    def update(self, dt):
        sc = self.sc
        try:
            m = sc.game.s["clock"]["minutes"]
        except Exception:
            return
        dh = 0.0 if self.last is None else max(0.0, (m - self.last) / 60.0)
        self.last = m
        if dh > 0:                                     # Mars24 toz mevsimi (Ls) fırtına olasılığını ağırlıklandırır
            try:
                if self.clock is None:
                    from ..engine.mars24 import MarsClock
                    self.clock = MarsClock()
                sc.weather.season = self.clock.at(sc.sol(), 12.0).dust_season()
            except Exception:
                pass
        sc.weather.update(dh, sc.hour(), dt)


def _desc_prev(a):
    st = a.state
    a.state = a._prev[0] if getattr(a, "_prev", None) else st
    d = a.describe()
    a.state = st
    return d


def mars_state(game):
    m = game.s.setdefault("mars", {})
    m.setdefault("player", {"x": 3.0, "z": 9.0, "heading": math.pi})
    m.setdefault("o2", 100.0)
    m.setdefault("samples", {})              # tür -> adet
    m.setdefault("sampled", {})              # bölge -> son numune günü
    m.setdefault("visited", [])
    m.setdefault("analyzed", 0)
    return m


class ExploreScene(Scene):
    music = "colony"
    ambient = "wind"
    title = "MARS KOLONİSİ"
    bloom_k = 0.6

    def __init__(self, app):
        super().__init__(app)
        self.world = getattr(app, "mars_world", None)
        if self.world is None:
            self.world = app.mars_world = Wd.World()
        self.r = Renderer(self.world)
        self.player = None
        self.touch = WEB
        self.stick = None            # (merkez, değer) dokunmatik çubuk
        self.stick_v = (0.0, 0.0)
        self.drag = None
        self.panel = None            # açık bilgi paneli
        self.big_map = False
        self.prompt = None
        self.rocket_loc = None
        self.modules = {}            # npcs, rover (görev yöneticisi core/modules'ta)
        self.mode = "foot"           # foot | rover | rocket
        self.rover = None
        self.ascent = None
        self._cam_hold = 0.0

    # ------------------------------------------------------------ yaşam döngüsü
    def enter(self, **kw):
        if not self.game.s:
            return
        self.st = mars_state(self.game)
        p = self.st["player"]
        if self.player is None:
            self.player = Player(self.world, p["x"], p["z"], p["heading"])
            self.r.cam.g_yaw = self.player.heading + math.pi
            self.r.cam.snap(self.player.x, self.player.y, self.player.z)
            self._init_modules()
        self.panel = None
        self.rebuild()
        self._gpu_init()
        events.emit("mars.entered")

    # ------------------------------------------------------------ GPU görünümü
    def _gpu_init(self):
        """GPU kipinde Mars sahnesini motorla kurar (bir kez, uygulamada saklanır). Hata: yazılım çiziciye dönüş."""
        self.gpu = None
        if getattr(self.app, "gl", None) is None or getattr(self.app, "gpu_failed", False):
            return
        try:
            v = getattr(self.app, "mars_gpu", None)
            if v is None or v.ex is not self:
                from ..engine.marsview import MarsView
                q = i18n.PREFS.get("quality", "high")
                v = self.app.mars_gpu = MarsView(self.app.gl.ctx, self, q)
            from .. import settings as SET_
            v.gfx.get = SET_.get                      # AYARLAR > 3B MOTOR değerleri canlı uygulanır
            self.gpu = v
            self.bloom_k = 0.0                        # GPU kendi bloom'unu yapar; işlemci bloom'u kapalı
        except Exception as ex:
            log.error("explore.gpu", f"GPU sahnesi kurulamadı, yazılım çizici: {ex}", ex)
            self.app.gpu_failed = True
            self.gpu = None

    def _init_modules(self):
        """NPC'ler ve görev yöneticisi ayrı modüllerdir; biri hata verirse sahne çalışmaya devam eder."""
        from ..core import modules as M
        from ..mars.npcs import Colonists
        from ..mars.missions import MissionManager
        try:
            self.modules["npcs"] = Colonists(self.world, self.player, self.hour)
        except Exception as ex:
            log.error("mars.npcs", f"başlatılamadı: {ex}", ex)
        from ..engine.weather import Weather
        self.weather = Weather(seed=int(self.game.s.get("seed", 17)) % 9973)
        if isinstance(self.st.get("weather"), dict):
            self.weather.load(self.st["weather"])
        self.modules["weather"] = _WeatherTick(self)
        from ..mars.speech import NpcSpeech
        self.speech = self.modules["speech"] = NpcSpeech(self)
        # NOVA görev olaylarını sesli bildirir (seslendirme kapalıysa robot bipleri)
        from ..mars.missions import BY_ID as _BY
        self._nova_subs = [
            ("mission.completed", events.on("mission.completed", lambda ev: self.app.audio.speak(
                tr("Tebrikler! «{0}» görevi tamamlandı.").format(tr(_BY[ev["id"]][1]))))),
            ("mission.accepted", events.on("mission.accepted", lambda ev: self.app.audio.speak(
                tr("Yeni görev: {0}.").format(tr(_BY[ev["id"]][1]))))),
            ("rocket.launched", events.on("rocket.launched", lambda ev: self.app.audio.speak(
                tr("Yörüngeye ulaştık. Harika bir uçuştu!")))),
            ("weather.changed", events.on("weather.changed", self._on_weather)),
            ("sky.bolide", events.on("sky.bolide", self._on_bolide)),
            ("sky.transit", events.on("sky.transit", self._on_transit)),
            ("sky.devil", events.on("sky.devil", self._on_devil)),
            ("seismic.quake", events.on("seismic.quake", self._on_quake)),
            ("radiation.spe", events.on("radiation.spe", self._on_spe)),
            ("comms.blackout", events.on("comms.blackout", self._on_blackout)),
        ]
        from ..mars.rover import Rover
        from ..mars.ascent import Ascent
        rd = self.st.get("rover")
        self.rover = Rover.from_dict(self.world, rd) if rd else Rover(self.world, 7.0, 9.5, -math.pi / 2)
        self.modules["rover"] = self.rover
        self.ascent = Ascent()
        old = M.get("missions")
        if old is not None:
            old.close()
        self.missions = MissionManager(self.game, self.app.toast)
        from .. import soundsys
        self.sound = soundsys.get(self.app.audio)
        if self.sound is not None:
            M.register("sound", self.sound)
        self._bias_t = 0.0
        M.register("missions", self.missions)
        if not self.missions.active() and "m_first_walk" in self.missions.available():
            self.missions.accept("m_first_walk")

    @property
    def dust_level(self):
        w = getattr(self, "weather", None)
        return w.dust if w is not None else 0.12

    def _on_weather(self, ev):
        msgs = {"regional": "Dikkat: bölgesel toz fırtınası başlıyor. Görüş ve güneş enerjisi düşecek.",
                "global": "Dikkat: küresel toz fırtınası! Güneş panelleri neredeyse hiç üretmeyecek; dışarıda dikkatli ol.",
                "hazy": "Hava puslanıyor; rüzgâr artıyor.", "clear": "Toz dağıldı, hava açıldı."}
        txt = tr(msgs.get(ev["state"], ""))
        if txt:
            self.app.toast(txt, "orange" if ev["state"] in ("regional", "global") else "cyan", "warning")
            self.app.audio.speak(txt)

    def _on_bolide(self, ev):
        """GPU gökyüzünde parlak bir bolid görüldü (hız: NASA CNEOS kayıtlarından Mars'a çevrilmiş)."""
        txt = tr("Gökyüzünde parlak bir bolid! Mars'a giriş hızı yaklaşık {0} km/s.").format(i18n.num(ev["speed"], 1))
        self.app.toast(txt, "gold", "star")

    def _on_devil(self, ev):
        """Koloniye yakın geçen toz şeytanı (devils.py; Perseverance Jezero'da öğle saatlerinde sık gözledi)."""
        txt = tr("Toz şeytanı yaklaşık {0} m ötede geçiyor (yükseklik ~{1} m).").format(ev["dist"], ev["height"])
        self.app.toast(txt, "orange", "warning")

    def _on_blackout(self, ev):
        """Güneş kavuşumu (comms.py): Güneş–Dünya–Mars açısı 2°'nin altında, Dünya'yla bağlantı kesilir."""
        if ev["on"]:
            txt = tr("Güneş kavuşumu başladı: Güneş, Dünya ile Mars arasına girdi. Dünya'yla bağlantı yaklaşık iki hafta kesik.")
        else:
            txt = tr("Güneş kavuşumu bitti: Dünya ile bağlantı yeniden kuruldu.")
        self.app.toast(txt, "gold", "global")

    def _on_spe(self, ev):
        """Güneş parçacık olayı (radiation.py; Curiosity RAD ölçümlerine dayalı). Habitat dozu ~5 kat azaltır."""
        txt = tr("Radyasyon uyarısı: güneş parçacık olayı başladı. Habitata girmek dozu azaltır.")
        self.app.toast(txt, "orange", "warning")
        self.app.audio.speak(txt)

    def _on_quake(self, ev):
        """Marsquake (seismic.py; InSight SEIS istatistikleri). Uzak olaylar hissedilmez, yalnız M ≥ 3 bildirilir."""
        if not ev["felt"] and ev["mag"] < 3.0:
            return
        txt = tr("Sismometre: Mw {0} marsquake, {1} km ötede ({2}); S−P farkı {3} sn.").format(
            i18n.num(ev["mag"], 1), ev["dist"], ev["source"], ev["s_p"])
        if ev["felt"]:
            txt += " " + tr("Zemin sarsıldı!")
        self.app.toast(txt, "orange" if ev["felt"] else "cyan", "warning" if ev["felt"] else "info")

    def _on_transit(self, ev):
        """Phobos ya da Deimos Güneş'in önünden geçiyor (moons.py, gerçek yörünge geometrisi)."""
        name = "Phobos" if ev["moon"] == "phobos" else "Deimos"
        txt = tr("{0} Güneş'in önünden geçiyor: güneş ışığı yüzde {1} azaldı.").format(name, i18n.num(ev["cover"] * 100, 0))
        self.app.toast(txt, "gold", "star")

    def exit(self):
        if getattr(self, "weather", None) is not None and self.game.s:
            self.st["weather"] = self.weather.to_dict()
        if getattr(self, "sound", None) is not None:
            self.sound.stop_all()
        for name, fn in getattr(self, "_nova_subs", []):
            events.off(name, fn)
        self._nova_subs = []
        if self.player is not None and self.game.s:
            if self.mode == "rover":
                self.exit_rover()
            self.st["player"] = self.player.to_dict()
            if self.rover is not None:
                self.st["rover"] = self.rover.to_dict()

    def rebuild(self):
        self.widgets = []
        if self.mode == "rocket" and self.ascent is not None:
            self._rocket_buttons()
        elif self.panel:
            self._panel_buttons()

    # ------------------------------------------------------------ zaman
    def hour(self):
        try:
            return (self.game.s["clock"]["minutes"] / 60.0) % 24
        except Exception:
            return 12.0

    def sol(self):
        try:
            return int(self.game.s["clock"]["minutes"] // (24 * 60))
        except Exception:
            return 0

    # ------------------------------------------------------------ girdi
    @property
    def show_topbar(self):
        g = getattr(self, "gpu", None)
        return not (g is not None and (g.cinematic or (g.photo.active and g.photo.hide_ui)))

    @show_topbar.setter
    def show_topbar(self, v):
        pass

    @property
    def freeze_game(self):
        g = getattr(self, "gpu", None)
        con = getattr(self, "console", None)
        return bool(g is not None and g.photo.active) or bool(con is not None and con.open)   # konsolda oyun durur

    def _console(self):
        con = getattr(self, "console", None)
        if con is None:
            from ..engine.console import Console
            from .. import settings as SET_
            con = self.console = Console(getattr(self, "gpu", None), self, SET_)
        con.view = getattr(self, "gpu", None)
        return con

    def _console_event(self, e):
        """Konsol açıkken bütün klavye girdisi konsola gider."""
        con = self.console
        if e.type == pygame.TEXTINPUT:
            if e.text not in "`\"":
                con.text += e.text
            return True
        if e.type != pygame.KEYDOWN:
            return e.type in (pygame.KEYUP,)
        k = e.key
        if k in (pygame.K_ESCAPE, pygame.K_F10, pygame.K_BACKQUOTE):
            con.open = False
        elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            con.submit()
        elif k == pygame.K_BACKSPACE:
            con.text = con.text[:-1]
        elif k == pygame.K_UP:
            con.history_step(-1)
        elif k == pygame.K_DOWN:
            con.history_step(1)
        elif k == pygame.K_TAB:
            con.complete()
        elif k == pygame.K_PAGEUP:
            con.scroll = min(len(con.lines) - 1, con.scroll + 8)
        elif k == pygame.K_PAGEDOWN:
            con.scroll = max(0, con.scroll - 8)
        return True

    def _photo_key(self, e):
        g = self.gpu
        ph = g.photo
        k = e.key
        if k in (pygame.K_ESCAPE, pygame.K_p):
            ph.exit()
            self.show_topbar = True
            self.app.toast("Fotoğraf kipi kapandı", "cyan", "check")
        elif k in (pygame.K_RETURN, pygame.K_F12):
            from ..config import SAVE_DIR
            path = g.save_photo(str(SAVE_DIR / "fotograflar"))
            self.app.toast(tr("Fotoğraf kaydedildi: {0}").format(os.path.basename(path)) if path else tr("Kaydedilemedi"),
                           "green" if path else "red", "save")
            self.app.audio.play("pickup", 0.6)
        elif k == pygame.K_h:
            ph.hide_ui = not ph.hide_ui
        elif k == pygame.K_f:
            g.focus_at_center()
        elif k == pygame.K_t:
            ph.hour = ((ph.hour if ph.hour is not None else self.hour()) + 1.0) % 24
        elif k == pygame.K_m:
            ph.mastcam = not ph.mastcam
        elif k in (pygame.K_LEFTBRACKET, pygame.K_MINUS):
            ph.exposure = max(-3.0, ph.exposure - 0.25)
        elif k in (pygame.K_RIGHTBRACKET, pygame.K_EQUALS, pygame.K_PLUS):
            ph.exposure = min(3.0, ph.exposure + 0.25)
        elif k in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
            ph.aperture = {pygame.K_1: 0.0, pygame.K_2: 0.4, pygame.K_3: 1.0, pygame.K_4: 2.2}[k]
        return True

    def handle(self, e):
        g = getattr(self, "gpu", None)
        con = getattr(self, "console", None)
        if con is not None and con.open:
            return self._console_event(e)
        if e.type == pygame.KEYDOWN and e.key in (pygame.K_F10, pygame.K_BACKQUOTE) and not (g is not None and g.photo.active):
            self._console().toggle()
            return True
        if g is not None and g.photo.active:
            if e.type == pygame.KEYDOWN:
                return self._photo_key(e)
            if e.type == pygame.MOUSEMOTION and pygame.mouse.get_pressed()[0]:
                g.photo.look(e.rel[0], e.rel[1])
                return True
            if e.type == pygame.MOUSEWHEEL:
                g.photo.fov = max(15.0, min(90.0, g.photo.fov - e.y * 3))
                return True
            return True
        if g is not None and g.cinematic and e.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            g.flyover.skip()                              # tanıtım uçuşunu atla
            return True
        if g is not None and e.type == pygame.KEYDOWN and e.key == pygame.K_p and not self.panel and self.mode != "rocket":
            g.photo.enter(g.cam)
            self.show_topbar = False
            self.app.toast("Fotoğraf kipi: WASD/QE uç · sürükle bak · F odak · 1-4 diyafram · [ ] pozlama · T saat · "
                           "H arayüz · M Mastcam · ENTER kaydet · P çık", "cyan", "flask")
            return True
        if super().handle(e):
            return True
        if e.type in (pygame.FINGERDOWN, pygame.FINGERMOTION):
            self.touch = True
        if self.panel:
            if e.type == pygame.KEYDOWN and e.key in (pygame.K_ESCAPE, pygame.K_e):
                self.close_panel()
                return True
            return False
        if self.mode == "rocket" and e.type == pygame.KEYDOWN:
            a = self.ascent
            if e.key == pygame.K_o:
                self._toggle_auto()
            elif e.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self._warp({pygame.K_1: 1, pygame.K_2: 4, pygame.K_3: 10}[e.key])
            elif e.key == pygame.K_ESCAPE:
                self.close_rocket()
            elif e.key == pygame.K_SPACE and a.state == "pre":
                self.rocket_start()
            return True
        if self.mode == "rover" and e.type == pygame.KEYDOWN:
            if e.key == pygame.K_e:
                self.exit_rover()
                return True
            if e.key == pygame.K_c:
                self.rover.cam_mode = "cockpit" if self.rover.cam_mode == "chase" else "chase"
                return True
            if e.key == pygame.K_ESCAPE:
                self.exit_rover()
                return True
            if e.key == pygame.K_m:
                self.big_map = not self.big_map
                return True
            return e.key in (pygame.K_SPACE,)
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.app.go("colony" if self.game.s["colonies"].get("mars") else "base")
                return True
            if e.key == pygame.K_e:
                self.interact()
                return True
            if e.key == pygame.K_SPACE:
                if self.player.jump():
                    self.app.audio.play("whoosh", 0.25)
                return True
            if e.key == pygame.K_m:
                self.big_map = not self.big_map
                return True
            if e.key == pygame.K_n:
                self.open_advisor()
                return True
        if e.type == pygame.MOUSEWHEEL:
            self.r.cam.zoom(e.y)
            return True
        if e.type == pygame.MOUSEBUTTONDOWN:
            if self.touch and e.button == 1 and self._touch_button(e.pos):
                return True
            if self.touch and e.button == 1 and e.pos[0] < W * 0.4 and e.pos[1] > H * 0.45:
                self.stick = e.pos
                return True
            if e.button in (1, 3):
                self.drag = e.pos
                return True
        if e.type == pygame.MOUSEBUTTONUP:
            self.drag = None
            if self.stick:
                self.stick, self.stick_v = None, (0.0, 0.0)
            return False
        if e.type == pygame.MOUSEMOTION:
            if self.stick:
                dx, dy = e.pos[0] - self.stick[0], e.pos[1] - self.stick[1]
                m = max(1.0, math.hypot(dx, dy) / 70)
                self.stick_v = (dx / 70 / m, dy / 70 / m)
                return True
            if self.drag:
                self.r.cam.orbit(e.pos[0] - self.drag[0], e.pos[1] - self.drag[1])
                self.drag = e.pos
                self._cam_hold = 2.0                     # araçta: elle çevrilen kamera 2 sn sonra arkaya döner
                return True
        return False

    def _touch_buttons(self):
        if self.mode == "rover":
            return [("İN", (W - 110, H - 150), self.exit_rover),
                    ("KAMERA", (W - 230, H - 90), lambda: setattr(self.rover, "cam_mode",
                                                                   "cockpit" if self.rover.cam_mode == "chase" else "chase")),
                    ("FREN", (W - 110, H - 270), self._toggle_run)]
        return [("E", (W - 110, H - 150), self.interact), ("ZIPLA", (W - 230, H - 90), self.player.jump),
                ("KOŞ", (W - 110, H - 270), self._toggle_run)]

    def _touch_button(self, pos):
        for _lab, c, fn in self._touch_buttons():
            if math.hypot(pos[0] - c[0], pos[1] - c[1]) < 48:
                fn()
                return True
        return False

    def _toggle_run(self):
        self.touch_run = not getattr(self, "touch_run", False)

    # ------------------------------------------------------------ etkileşim
    def nearest(self):
        """Oyuncunun yakınındaki en yakın etkileşim: NPC, yapı kapısı ya da keşif bölgesi."""
        px, pz = self.player.x, self.player.z
        cands = []
        if self.rover is not None and self.mode == "foot":
            d = math.hypot(self.rover.x - px, self.rover.z - pz)
            if d < 3.6:
                cands.append((d - 0.5, ("rover", self.rover)))
        col = self.modules.get("npcs")
        if col is not None:
            a = col.nearest(px, pz)
            if a is not None:
                cands.append((math.hypot(a.x - px, a.z - pz), ("npc", a)))
        for s in self.world.structures:
            dx, dz = self.world.door(s)
            d = math.hypot(px - dx, pz - dz)
            if d < 3.2:
                cands.append((d, ("structure", s)))
        for zn in self.world.zones:
            d = math.hypot(px - zn["x"], pz - zn["z"])
            if d < zn["r"]:
                cands.append((3.0 + d * 0.1, ("zone", zn)))      # bölge geniş: içindeki kişi/kapı önceliklidir
        return min(cands, key=lambda c: c[0])[1] if cands else None

    def interact(self):
        n = self.nearest()
        if not n:
            return False
        kind, obj = n
        if kind == "rover":
            return self.enter_rover()
        if kind == "npc":
            self.modules["npcs"].start_talk(obj)
            self.panel = {"kind": "npc", "obj": obj, "reply": None}
            self.speech.say(obj, tr("Merhaba! Ben {0}. Bugün {1}.").format(obj.p.name.split()[0], tr(_desc_prev(obj))))
            self.app.audio.play("click", 0.6)
            self.rebuild()
            return True
        self.panel = {"kind": kind, "obj": obj}
        if kind == "zone" and obj["key"] not in self.st["visited"]:
            self.st["visited"].append(obj["key"])
            events.emit("mars.zone_visited", zone=obj["key"])
        events.emit("mars.interact", kind=kind, key=obj["key"])
        self.app.audio.play("click", 0.6)
        self.rebuild()
        return True

    # ------------------------------------------------------------ rover
    def enter_rover(self):
        if self.rover is None or self.mode != "foot":
            return False
        self.mode = "rover"
        self.rover.occupied = True
        self.player.hidden = True
        self.r.cam.g_dist = 12.0
        self.r.cam.g_pitch = 16.0
        events.emit("rover.entered")
        self.app.audio.play("success", 0.4)
        return True

    def exit_rover(self):
        rv = self.rover
        if abs(rv.v) > 0.5:
            self.app.toast("Önce dur (hız 0,5 m/s altına inmeli)", "orange", "warning")
            return False
        ca, sa = math.cos(rv.heading), math.sin(rv.heading)
        for side in (-2.2, 2.2, -3.0, 3.0):                     # aracın yanında boş yer
            x, z = rv.x + side * ca, rv.z - side * sa
            if not self.player.blocked(x, z):
                self.player.x, self.player.z = x, z
                break
        self.player.y = self.world.h(self.player.x, self.player.z)
        self.player.hidden = False
        rv.occupied = False
        rv.v = 0.0
        rv.cam_mode = "chase"
        self.mode = "foot"
        self.r.cam.g_dist = 9.0
        self.r.cam.g_pitch = 22.0
        events.emit("rover.exited")
        return True

    # ------------------------------------------------------------ roket
    def open_rocket(self):
        self.close_panel()
        self.mode = "rocket"
        if self.ascent.state in ("orbit", "fail"):
            self.ascent.reset()
        self.ascent.warp = 4
        self.rebuild()

    def close_rocket(self):
        if self.ascent.state in ("count", "flight"):
            return
        if self.ascent.state in ("orbit", "fail"):
            self.ascent.reset()                                # yeni roket rampaya getirilir
        self.mode = "foot"
        self.r.cam.g_dist, self.r.cam.g_pitch = 9.0, 22.0
        self.rebuild()

    def load_fuel(self):
        if self.ascent.load_fuel(self.game):
            self.app.toast("Rokete 40 birim yakıt yüklendi", "orange", "fuel")
        else:
            self.app.toast("Ajans yakıt deposunda yeterli yakıt yok (40 gerekli)", "red", "warning")
        self.rebuild()

    def rocket_start(self):
        if self.ascent.start():
            self.app.audio.play("whoosh", 0.6)
        self.rebuild()

    def _rocket_buttons(self):
        a = self.ascent
        x, y = W - 520, H - 44 - 50
        btns = []
        if a.state == "pre":
            btns = [("YAKIT YÜKLE", self.load_fuel, not a.fuel_loaded), ("FIRLAT", self.rocket_start, a.fuel_loaded)]
        elif a.state in ("count", "flight"):
            btns = [("OTOPİLOT", self._toggle_auto, True), ("×1", lambda: self._warp(1), True), ("×4", lambda: self._warp(4), True),
                    ("×10", lambda: self._warp(10), True)]
        btns.append(("ÇIKIŞ" if a.state not in ("orbit", "fail") else "TAMAM", self.close_rocket, a.state not in ("count", "flight")))
        bw = (496 - 6 * (len(btns) - 1)) // len(btns)
        for i, (lab, fn, ok) in enumerate(btns):
            b = self.add(Button((x + i * (bw + 6), y, bw, 44), lab, fn, accent=C["red"], size=13))
            b.set_enabled(bool(ok), "Şu an yapılamaz")

    def _toggle_auto(self):
        self.ascent.auto = not self.ascent.auto
        self.rebuild()

    def _warp(self, k):
        self.ascent.warp = k
        self.rebuild()

    # ------------------------------------------------------------ NOVA danışmanı
    def open_advisor(self):
        from ..mars import advisor as AD
        snap = AD.snapshot(self)                 # danışmana yalnız bu özet verilir
        self.panel = {"kind": "advisor", "obj": {"key": "nova", "name": "NOVA · Mars Danışmanı",
                                                 "desc": "Destekleyici yapay zekâ: yalnız sana verilen özetle öneri yapar, oyunu yönetmez."},
                      "lines": AD.suggest(snap) + AD.report(snap)}
        self.app.audio.play("ping", 0.5)
        self.app.audio.speak(self.panel["lines"][0][1])            # NOVA önerisini sesli söyler
        self.rebuild()

    def close_panel(self):
        if self.panel and self.panel["kind"] == "npc" and self.modules.get("npcs"):
            self.modules["npcs"].end_talk()
        self.panel = None
        self.rebuild()

    def _panel_buttons(self):
        kind, o = self.panel["kind"], self.panel["obj"]
        x, y = W // 2 - 360, H - 118
        acts = []
        if kind == "npc":
            return self._npc_buttons(o, x, y)
        if kind == "zone":
            acts.append(("NUMUNE AL", self.take_sample, self._can_sample(o)))
        elif o["key"].startswith("hab"):
            acts.append(("OKSİJEN DOLDUR", self.refill, self.st["o2"] < 99.5))
        elif o["key"] == "lab":
            acts.append(("NUMUNELERİ ANALİZ ET", self.analyze, sum(self.st["samples"].values()) > 0))
        elif o["key"] == "pad":
            acts.append(("ROKET KONTROL PANELİ", self.open_rocket, True))
        elif o["key"] == "control":
            acts.append(("GÖREV EKRANI", lambda: self.app.go("quests"), True))
            acts.append(("NOVA DANIŞMANI", self.open_advisor, True))
        for i, (lab, fn, ok) in enumerate(acts):
            b = self.add(Button((x + i * 250, y, 240, 46), lab, fn, accent=C["cyan"], size=14))
            b.set_enabled(bool(ok), "Şu an yapılamaz")
        self.add(Button((x + 720 - 150, y, 150, 46), "KAPAT", self.close_panel, accent=C["text_dim"], size=14,
                        hotkey=pygame.K_ESCAPE))

    # ------------------------------------------------------------ NPC diyaloğu
    def _npc_buttons(self, a, x, y):
        opts = [("NE YAPIYORSUN?", lambda: self.npc_reply("doing")),
                ("GÖREV VAR MI?", lambda: self.npc_reply("mission")),
                ("BİR ŞEY ÖĞRET", lambda: self.npc_reply("fact"))]
        if a._prev[0] == "work" and a.task and a.task[1] == "energy" and not a.helped:
            opts.append(("YARDIM EDEYİM", lambda: self.npc_reply("help")))
        offer = self.panel.get("offer")
        if offer:
            opts.append(("GÖREVİ KABUL ET", lambda: self.accept_offer()))
        bw = 168
        for i, (lab, fn) in enumerate(opts):
            self.add(Button((x + i * (bw + 6), y, bw, 46), lab, fn, accent=C["cyan"], size=12))
        self.add(Button((x + 720 - 120, y - 56, 120, 44), "HOŞÇA KAL", self.close_panel, accent=C["text_dim"], size=12,
                        hotkey=pygame.K_ESCAPE))

    def npc_reply(self, what):
        from ..mars import npcs as NP
        from ..mars.missions import BY_ID
        a = self.panel["obj"]
        self.panel["offer"] = None
        if what == "doing":
            state = a._prev[0]
            a.state = state
            txt = tr("Şu an {0}.").format(tr(a.describe()))
            a.state = "talk"
            self.panel["reply"] = ("sim", txt)
        elif what == "mission":
            av = self.missions.available(a.role)
            if av:
                m = BY_ID[av[0]]
                self.panel["offer"] = av[0]
                self.panel["reply"] = ("sim", tr("Senin için bir işim var: «{0}». {1}").format(tr(m[1]), tr(m[3])))
            else:
                act = [BY_ID[m][1] for m in self.missions.active()]
                self.panel["reply"] = ("sim", tr("Şimdilik yok. Elindeki görevler: {0}").format(", ".join(tr(t) for t in act) or tr("yok")))
        elif what == "fact":
            facts = NP.FACTS[a.role]
            k = getattr(a, "_fact_i", 0)
            a._fact_i = k + 1
            self.panel["reply"] = ("real", tr(facts[k % len(facts)]))
        elif what == "help":
            a.helped = True
            events.emit("npc.task_with_player", target="energy", npc=a.id)
            self.game.earn(0, 5)
            self.panel["reply"] = ("sim", tr("Sağ ol! Birlikte daha hızlı oldu. Panellerin verimi geri geldi."))
        if self.panel.get("reply"):
            self.speech.say(a, self.panel["reply"][1])
        self.rebuild()

    def accept_offer(self):
        mid = self.panel.get("offer")
        if mid and self.missions.accept(mid):
            self.panel["offer"] = None
            self.panel["reply"] = ("sim", tr("Harika, kolay gelsin! Görev listene eklendi."))
            self.speech.say(self.panel["obj"], self.panel["reply"][1])
        self.rebuild()

    def _can_sample(self, zn):
        return self.st["sampled"].get(zn["key"], -1) != self.sol()

    def take_sample(self):
        zn = self.panel["obj"]
        if not self._can_sample(zn):
            return
        self.st["sampled"][zn["key"]] = self.sol()
        self.st["samples"][zn["sample"]] = self.st["samples"].get(zn["sample"], 0) + 1
        self.app.toast(tr("Numune alındı: {0}").format(tr(zn["sample"])), "green", "flask")
        events.emit("mars.sample", zone=zn["key"], sample=zn["sample"])
        self.rebuild()

    def refill(self):
        self.st["o2"] = 100.0
        self.app.toast("Kıyafet oksijeni dolduruldu", "cyan", "check")
        self.rebuild()

    def analyze(self):
        n = sum(self.st["samples"].values())
        rp = n * 15
        self.game.earn(0, rp)
        self.st["analyzed"] += n
        self.st["samples"] = {}
        self.app.toast(tr("Analiz tamam: +{0} RP").format(rp), "violet", "flask")
        events.emit("mars.analyzed", count=n, rp=rp)
        self.rebuild()

    # ------------------------------------------------------------ güncelleme
    def update(self, dt):
        super().update(dt)
        if not self.game.s or self.player is None:
            return
        g = getattr(self, "gpu", None)
        if g is not None and (g.photo.active or g.cinematic):
            if g.photo.active:
                k = pygame.key.get_pressed()
                g.photo.move((k[pygame.K_w] - k[pygame.K_s]), (k[pygame.K_d] - k[pygame.K_a]), (k[pygame.K_e] - k[pygame.K_q]), dt,
                             k[pygame.K_LSHIFT], g.terrain.height)
            try:
                g.sync(dt)
            except Exception as ex:
                log.error("explore.gpu", f"eşitleme: {ex}", ex)
            return
        fwd = right = 0.0
        run = False
        if not self.panel:
            k = pygame.key.get_pressed()
            fwd = (k[pygame.K_w] or k[pygame.K_UP]) - (k[pygame.K_s] or k[pygame.K_DOWN])
            right = (k[pygame.K_d] or k[pygame.K_RIGHT]) - (k[pygame.K_a] or k[pygame.K_LEFT])
            run = k[pygame.K_LSHIFT] or k[pygame.K_RSHIFT] or getattr(self, "touch_run", False)
            if self.stick:
                fwd, right = -self.stick_v[1], self.stick_v[0]
        if self.mode == "rover":
            self._update_rover(fwd, right, dt)
        elif self.mode == "rocket":
            self._update_rocket(dt)
        else:
            self.player.move(fwd, right, run, self.r.cam.forward_xz(), dt)
            self.r.cam.follow(self.player.x, self.player.y, self.player.z, dt)
        # kıyafet oksijeni: dışarıda azalır; rover ve kalkış kabini basınçlıdır (oyun simülasyonu)
        if self.mode == "foot":
            self.st["o2"] = max(0.0, self.st["o2"] - O2_DRAIN * dt)
        if self.st["o2"] <= 0:
            hab = self.world.structure("hab_a")
            dx, dz = self.world.door(hab)
            self.player.x, self.player.z = dx, dz - 1.5
            self.st["o2"] = 60.0
            self.app.toast("Oksijen bitti: ekip seni Yaşam Alanı A'ya taşıdı", "red", "warning")
            events.emit("mars.rescued")
        elif self.st["o2"] < 20 and int(self.t * 2) % 8 == 0 and getattr(self, "_o2_warn", 0) < self.t - 8:
            self._o2_warn = self.t
            self.app.toast("Oksijen düşük: bir yaşam alanına dön", "orange", "warning")
        n = self.nearest()
        if n and not self.panel and self.mode == "foot":
            nm = (tr("Konuş: {0}").format(n[1].p.name)) if n[0] == "npc" else (tr("Rover'a bin") if n[0] == "rover"
                                                                               else tr(n[1]["name"]))
            self.prompt = tr("[E] {0}").format(nm) if not self.touch else nm
        else:
            self.prompt = None
        self._sound_update(dt)
        if getattr(self, "gpu", None) is not None:
            try:
                self.gpu.sync(dt)
                pn = self.panel
                want = pn["obj"]["key"] if pn and pn.get("kind") == "structure" and self.gpu.gfx.value("gpu_interiors") else None
                cur = self.gpu.interior.key if self.gpu.interior is not None else None
                if want != cur:
                    if want is None or not self.gpu.show_interior(want):
                        self.gpu.hide_interior()
            except Exception as ex:
                log.error("explore.gpu", f"eşitleme: {ex}", ex)
                self.gpu = None
                self.bloom_k = 0.6
        self._bias_t -= dt
        if self._bias_t <= 0 and self.modules.get("npcs") is not None:
            from ..mars import advisor as AD
            self._bias_t = 10.0
            self.modules["npcs"].set_bias(AD.npc_bias(AD.snapshot(self)))
        for name, mod in self.modules.items():
            up = getattr(mod, "update", None)
            if up:
                try:
                    up(dt)
                except Exception as ex:
                    log.error("explore." + name, str(ex), ex)

    def _sound_update(self, dt):
        snd = self.sound
        if snd is None:
            return
        snd.set_listener(self.player.x, self.player.z, self.r.cam.yaw)
        rv = self.rover
        if rv is not None and (rv.occupied or abs(rv.v) > 0.1):
            snd.loop("rover", "vehicle", "engine", None if rv.occupied else (rv.x, rv.z), 0.25 + 0.6 * min(1.0, abs(rv.v) / 8))
        a = self.ascent
        if snd.pad is None:
            pad = self.world.structure("pad")
            snd.pad = (pad["x"], pad["z"]) if pad else None
        if a is not None and a.state == "flight" and a.throttle > 0:
            snd.rocket(a.t, a.h, 0.9)
        col = self.modules.get("npcs")
        if col is not None:
            for n in col.npcs:
                if n.state == "work" and not n.hidden and n.task and n.task[2] in ("repair", "build", "dig"):
                    snd.play("npc", "repair" if n.task[2] != "dig" else "tick", (n.x, n.z), 0.5, key=f"npc{n.id}", cooldown=2.5)
        if self.mode == "foot" and self.st["o2"] < 20:
            snd.play("alert", "alarm", None, 0.6, key="o2", cooldown=8.0)

    def _update_rover(self, fwd, right, dt):
        rv = self.rover
        k = pygame.key.get_pressed()
        hb = k[pygame.K_SPACE] or getattr(self, "touch_run", False)
        rv.drive(fwd, right, hb, dt)
        self.player.x, self.player.z, self.player.y = rv.x, rv.z, rv.y
        cam = self.r.cam
        self._cam_hold = max(0.0, self._cam_hold - dt)
        if rv.cam_mode == "cockpit":
            fx, fz = math.sin(rv.heading), math.cos(rv.heading)
            cam.g_yaw = rv.heading + math.pi
            cam.g_dist, cam.g_pitch = 0.6, 6.0
            cam.follow(rv.x + fx * 2.3, rv.y + 1.35, rv.z + fz * 2.3, dt, k=30)
            cam.yaw = cam.g_yaw
        else:
            if self._cam_hold <= 0:
                cam.g_yaw = rv.heading + math.pi
            if cam.g_dist < 6:
                cam.g_dist, cam.g_pitch = 12.0, 16.0
            cam.follow(rv.x, rv.y, rv.z, dt)

    def _update_rocket(self, dt):
        a = self.ascent
        prev = a.state
        if not a.auto and a.state == "flight":
            k = pygame.key.get_pressed()
            a.throttle = max(0.0, min(1.0, a.throttle + ((k[pygame.K_w] or k[pygame.K_UP]) - (k[pygame.K_s] or k[pygame.K_DOWN])) * dt * 0.6))
            a.pitch = max(0.0, min(90.0, a.pitch + ((k[pygame.K_d] or k[pygame.K_RIGHT]) - (k[pygame.K_a] or k[pygame.K_LEFT])) * dt * 15))
        a.step(dt)
        x, y, z = self._pad_xyz if hasattr(self, "_pad_xyz") else (0.0, 0.0, -48.0)
        vis = min(a.h, 600.0)
        cam = self.r.cam
        cam.g_dist = 46.0 + vis * 0.15
        cam.g_pitch = 12.0 + min(40.0, vis * 0.08)
        cam.follow(x, y + 6 + vis, z, dt, k=4 if a.warp == 1 and a.h < 300 else 40)
        if a.state != prev:
            if a.state == "orbit":
                self.app.toast("Yörüngeye ulaşıldı!", "green", "trophy")
                self.game.log("Mars'tan alçak yörüngeye fırlatma başarılı", "good")
            elif a.state == "fail":
                self.app.toast(tr("Fırlatma başarısız: {0}").format(tr(a.msg)), "red", "warning")
            self.rebuild()

    # ------------------------------------------------------------ çizim
    def dynamic_packs(self):
        p = self.player
        packs = []
        if not p.hidden:
            st = "walk" if p.state == "walk" else "idle"
            packs.append(colonist_packed(p.x, p.y, p.z, p.heading, (230, 120, 60), p.phase, st, False, "mars"))
        if self.rocket_loc is None:
            pad = self.world.structure("pad")
            from ..colony3d import pack_faces
            self.rocket_loc = pack_faces(Wd.rocket_mesh(0.0, 0.0, 0.0).faces)
            self._pad_xyz = (pad["x"] - 2.0, self.world.h(pad["x"], pad["z"]) + 0.5, pad["z"])
        a = self.ascent
        if a is not None and a.state in ("pre", "count") or (a is not None and a.state == "flight" and a.h < 60000):
            x, y, z = self._pad_xyz                       # 600 m'den sonra görüntü sabitlenir; uçuş panelden izlenir
            packs.append(transform_pack(self.rocket_loc, x, y + (min(a.h, 600.0) if a.state == "flight" else 0.0), z, 0.0))
        elif a is None:
            packs.append(transform_pack(self.rocket_loc, *self._pad_xyz, 0.0))
        if self.rover is not None:
            packs.append(self.rover.pack())
        for name, mod in self.modules.items():
            if name == "rover":
                continue
            fn = getattr(mod, "packs", None)
            if fn:
                packs.extend(fn())
        return packs

    def _draw_cine_overlay(self, surf):
        g = self.gpu
        if g.cinematic:
            for y0 in (0, H - 70):                              # sinema şeritleri
                pygame.draw.rect(surf, (0, 0, 0, 255), (0, y0, W, 70))
            draw_text(surf, "MARS KOLONİSİ", (W // 2, 26), 26, C["text"], bold=True, anchor="center")
            draw_text(surf, "Herhangi bir tuş: atla", (W - 24, H - 36), 14, C["text_dim"], anchor="midright")
            return
        ph = g.photo
        if ph.mastcam:
            s_ = H
            x0 = (W - s_) // 2
            pygame.draw.rect(surf, (0, 0, 0, 200), (0, 0, x0, H))
            pygame.draw.rect(surf, (0, 0, 0, 200), (x0 + s_, 0, W - x0 - s_, H))
        if ph.hide_ui:
            return
        lines = [tr("FOTOĞRAF KİPİ"), tr("Görüş açısı {0:.0f}° · pozlama {1:+.2f} EV").format(ph.fov, ph.exposure),
                 tr("Odak {0:.1f} m · diyafram {1}").format(ph.focus, ["kapalı", "f/8", "f/4", "f/1,8"][
                     [0.0, 0.4, 1.0, 2.2].index(ph.aperture) if ph.aperture in (0.0, 0.4, 1.0, 2.2) else 0]),
                 tr("Saat {0:02d}:00").format(int(ph.hour if ph.hour is not None else self.hour()))]
        r = pygame.Rect(24, 24, 360, 30 + 22 * len(lines))
        glass_panel(surf, r, C["cyan"], 170, 12)
        for k, ln in enumerate(lines):
            draw_text(surf, ln, (r.x + 14, r.y + 12 + k * 22), 15 if k else 17, C["text"] if k else C["cyan"], bold=not k, raw=True)
        pygame.draw.circle(surf, (255, 255, 255, 160), (W // 2, H // 2), 6, 1)

    def ao_items(self):
        """Temas gölgesi alacak hareketli nesneler: (x, z, yarıçap)."""
        out = []
        if not self.player.hidden:
            out.append((self.player.x, self.player.z, 0.5))
        if self.rover is not None:
            out.append((self.rover.x, self.rover.z, 2.3))
        col = self.modules.get("npcs")
        if col is not None:
            out.extend((a.x, a.z, 0.45) for a in col.npcs if not a.hidden)
        return out

    def draw(self, surf):
        if not self.game.s or self.player is None:
            surf.fill((10, 8, 12))
            return
        rect = pygame.Rect(0, 0, W, H)
        if getattr(self, "gpu", None) is not None:
            try:
                fb, size = self.app.gl.scene_target()
                self.gpu.render(fb, size)
                ft = self.app.clock.get_time()
                if ft > 0:
                    self.gpu.gfx.frame(self.gpu, float(ft), ft / 1000.0)   # dinamik çözünürlük (açıksa)
                if self.gpu.interior is not None:           # iç mekân: dış dünya etiketleri çizilmez
                    surf.fill((0, 0, 0, 0))
                    self.draw_widgets(surf)
                    self._draw_console(surf)
                    return
                self.r.last = self.gpu.last                 # HUD etiketleri GPU kamerasıyla hizalı
                surf.fill((0, 0, 0, 0))                     # 3B görüntü arayüzün altında (bindirme)
                if self.gpu.photo.active or self.gpu.cinematic:
                    self._draw_cine_overlay(surf)
                    return
            except Exception as ex:
                log.error("explore.gpu", f"çizim: {ex}", ex)
                self.gpu = None
                self.bloom_k = 0.6
                self.r.draw(surf, rect, self.hour(), self.dynamic_packs(), ao_dyn=self.ao_items())
        else:
            self.r.draw(surf, rect, self.hour(), self.dynamic_packs(), ao_dyn=self.ao_items())
        self.draw_hud(surf)
        self.draw_widgets(surf)
        self._draw_console(surf)

    def _draw_console(self, surf):
        con = getattr(self, "console", None)
        g = getattr(self, "gpu", None)
        prof = g.prof.lines() if g is not None and g.profiling else None
        from ..ui import font
        if con is not None and con.open:
            con.draw(surf, font, prof)
        elif prof:
            from ..engine.console import Console
            Console.draw_overlay(surf, font, prof, TOPBAR_H + 8)

    def draw_hud(self, surf):
        # sol üst: başlık + gerçek koşullar
        x, y = 24, TOPBAR_H + 14
        glass_panel(surf, (x, y, 360, 148), C["orange"], 170, 14)
        draw_text(surf, "MARS KOLONİSİ", (x + 16, y + 10), 20, C["text"], bold=True)
        draw_text(surf, tr("Sol {0} · saat {1:02d}:{2:02d}").format(self.sol() + 1, int(self.hour()), int(self.hour() % 1 * 60)),
                  (x + 16, y + 36), 14, C["text_dim"], raw=True)
        draw_bar(surf, (x + 16, y + 96, 328, 16), self.st["o2"] / 100, C["cyan"] if self.st["o2"] > 20 else C["red"],
                 label=tr("Kıyafet O₂"), value=f"%{self.st['o2']:.0f}", size=12)
        ns = sum(self.st["samples"].values())
        draw_text(surf, tr("Numune: {0} · yerçekimi 3,71 m/s² (NASA)").format(ns), (x + 16, y + 120), 13, C["text_dim"], raw=True)
        wt = getattr(self, "weather", None)
        if wt is not None:
            wd = wt.state_dict()
            col = C["orange"] if wd["state"] in ("regional", "global") else C["text_dim"]
            draw_text(surf, tr("Hava: {0} · toz τ {1} · rüzgâr {2} m/s").format(tr(wd["name"]), wd["tau"], wd["wind"]),
                      (x + 16, y + 56), 13, col, raw=True)
        self.draw_missions(surf)
        self.draw_npc_labels(surf)
        self.draw_minimap(surf)
        from ..mars import hud as MH
        if self.mode == "rover":
            MH.rover_dashboard(surf, self.rover)
        elif self.mode == "rocket":
            self.draw_flame(surf)
            MH.rocket_panel(surf, self.ascent, self.game.s.get("fuel", 0))
        if self.prompt:
            draw_text(surf, self.prompt, (W // 2, H - 150), 22, C["text"], bold=True, anchor="center", glow=C["cyan"], raw=True)
        if self.panel:
            self.draw_panel(surf)
        if self.touch and not self.panel:
            self.draw_touch(surf)
        if self.mode == "foot":
            draw_text(surf, "WASD yürü · SHIFT koş · SPACE zıpla · E etkileşim · N NOVA · sürükle: kamera · M harita · ESC çık",
                      (W // 2, H - 22), 13, C["text_mute"], anchor="center")
        if self.big_map:
            self.draw_bigmap(surf)

    def draw_missions(self, surf):
        mm = getattr(self, "missions", None)
        if mm is None:
            return
        from ..mars.missions import BY_ID
        act = mm.active()
        x, y = 24, TOPBAR_H + 176
        h = 40 + sum(22 + 20 * len(BY_ID[m][4]) for m in act[:3]) if act else 64
        glass_panel(surf, (x, y, 360, h), C["gold"], 160, 14)
        draw_text(surf, "GÖREVLER", (x + 16, y + 10), 15, C["gold"], bold=True)
        yy = y + 36
        if not act:
            draw_text(surf, "Bir kolonistle konuşup görev iste.", (x + 16, yy), 13, C["text_dim"])
        for mid in act[:3]:
            draw_text(surf, BY_ID[mid][1], (x + 16, yy), 15, C["text"], bold=True)
            yy += 22
            for label, have, need in mm.progress_text(mid):
                ok = have >= need
                draw_text(surf, ("✓ " if ok else "○ ") + tr(label) + (f"  {have}/{need}" if need > 1 else ""), (x + 26, yy), 13,
                          C["green"] if ok else C["text_dim"], raw=True)
                yy += 20

    def draw_npc_labels(self, surf):
        col = self.modules.get("npcs")
        if col is None or not hasattr(self.r, "last"):
            return
        import numpy as np
        eye, f, r, u, fpx, cx, cy = self.r.last
        for a in col.npcs:
            if a.hidden:
                continue
            d = math.hypot(a.x - self.player.x, a.z - self.player.z)
            if d > (20 if getattr(self, "speech", None) and a.id in self.speech.bubbles else 14):
                continue
            P = np.array((a.x, a.y + 2.1, a.z), np.float32) - eye
            z = float(P @ f)
            if z < 0.5:
                continue
            sx, sy = cx + fpx * float(P @ r) / z, cy - fpx * float(P @ u) / z
            if not self._visible(eye, a.x, a.z):
                continue                                      # yapının arkasındaki kişinin adı görünmez
            bub = getattr(self, "speech", None) and self.speech.bubbles.get(a.id)
            if bub and not (self.panel and self.panel.get("obj") is a):
                self._bubble(surf, int(sx), int(sy) - 16, bub[0], a.p.col)
            al = int(255 * max(0.0, min(1.0, (14 - d) / 6)))
            if al <= 0:
                continue
            draw_text(surf, a.p.name.split()[0], (int(sx), int(sy)), 13, a.p.col, bold=True, anchor="midbottom", raw=True, alpha=al)

    def draw_flame(self, surf):
        a = self.ascent
        if a.state != "flight" or a.h > 60000 or a.throttle <= 0 or not hasattr(self.r, "last"):
            return
        import numpy as np
        eye, f, r, u, fpx, cx, cy = self.r.last
        x, y, z = self._pad_xyz
        P = np.array((x, y + min(a.h, 600.0) - 0.6, z), np.float32) - eye
        zz = float(P @ f)
        if zz > 0.5:
            sx, sy = cx + fpx * float(P @ r) / zz, cy - fpx * float(P @ u) / zz
            rr = int(fpx * (1.6 + a.throttle * 1.4) / zz) + 4
            draw_glow(surf, (int(sx), int(sy + rr * 0.6)), rr * 2, (255, 170, 80), 0.9)
            draw_glow(surf, (int(sx), int(sy + rr * 0.4)), rr, (255, 240, 200), 1.0)

    def _bubble(self, surf, x, y, text, col):
        from ..ui import wrap_text
        lines = wrap_text(text, 14, 250, False, True)[:3]
        w = 20 + max(len(ln) for ln in lines) * 7.6
        w = int(min(272, w))
        h = 12 + 19 * len(lines)
        r = pygame.Rect(x - w // 2, y - h - 12, w, h)
        pygame.draw.rect(surf, (14, 18, 30), r, 0, 10)
        pygame.draw.rect(surf, col, r, 2, 10)
        pygame.draw.polygon(surf, (14, 18, 30), [(x - 7, r.bottom - 1), (x + 7, r.bottom - 1), (x, r.bottom + 9)])
        for k, ln in enumerate(lines):
            draw_text(surf, ln, (r.x + 10, r.y + 6 + k * 19), 14, C["text"], raw=True)

    def _visible(self, eye, x, z):
        """Kameradan noktaya yatay görüş hattında yapı var mı (ızgara örneklemesi)."""
        ex, ez = float(eye[0]), float(eye[2])
        d = math.hypot(x - ex, z - ez)
        n = max(2, int(d / 0.8))
        for k in range(1, n - 1):
            t = k / n
            px, pz = ex + (x - ex) * t, ez + (z - ez) * t
            if self.world.is_blocked(px, pz) and float(eye[1]) * (1 - t) < 4.5:
                return False
        return True

    def _map_pt(self, x, z, r, scale):
        return int(r.centerx + x * scale), int(r.centery + z * scale)

    def draw_minimap(self, surf):
        r = pygame.Rect(W - 224, TOPBAR_H + 14, 200, 200)
        glass_panel(surf, r, C["orange"], 170, 14)
        sc = 1.0      # 1 px = 1 m; oyuncu merkezde
        px, pz = self.player.x, self.player.z
        clip = surf.get_clip()
        surf.set_clip(r.inflate(-8, -8))
        for s in self.world.structures:
            cx, cy = r.centerx + (s["x"] - px) * sc, r.centery + (s["z"] - pz) * sc
            pygame.draw.rect(surf, (200, 200, 210), (cx - s["w"] / 2 * sc, cy - s["d"] / 2 * sc, s["w"] * sc, s["d"] * sc), 0, 2)
        for zn in self.world.zones:
            cx, cy = r.centerx + (zn["x"] - px) * sc, r.centery + (zn["z"] - pz) * sc
            pygame.draw.circle(surf, C["gold"], (int(cx), int(cy)), max(3, int(zn["r"] * sc)), 1)
        if self.rover is not None:
            pygame.draw.circle(surf, C["orange"], (int(r.centerx + (self.rover.x - px) * sc), int(r.centery + (self.rover.z - pz) * sc)), 4)
        for mod in self.modules.values():
            fn = getattr(mod, "map_points", None)
            if fn:
                for (mx, mz, col) in fn():
                    pygame.draw.circle(surf, col, (int(r.centerx + (mx - px) * sc), int(r.centery + (mz - pz) * sc)), 2)
        surf.set_clip(clip)
        h = self.player.heading
        tip = (r.centerx + math.sin(h) * 9, r.centery + math.cos(h) * 9)
        pygame.draw.polygon(surf, C["cyan"], [tip, (r.centerx + math.sin(h + 2.5) * 6, r.centery + math.cos(h + 2.5) * 6),
                                               (r.centerx + math.sin(h - 2.5) * 6, r.centery + math.cos(h - 2.5) * 6)])
        draw_text(surf, "M: büyük harita", (r.centerx, r.bottom + 6), 12, C["text_mute"], anchor="midtop")

    def draw_bigmap(self, surf):
        r = pygame.Rect(W // 2 - 330, H // 2 - 330 + 20, 660, 660)
        glass_panel(surf, r, C["orange"], 235, 18)
        sc = 600 / Wd.SIZE
        for s in self.world.structures:
            cx, cy = self._map_pt(s["x"], s["z"], r, sc)
            pygame.draw.rect(surf, (210, 210, 220), (cx - s["w"] / 2 * sc, cy - s["d"] / 2 * sc, s["w"] * sc, s["d"] * sc), 0, 2)
        for zn in self.world.zones:
            cx, cy = self._map_pt(zn["x"], zn["z"], r, sc)
            pygame.draw.circle(surf, C["gold"], (cx, cy), int(zn["r"] * sc), 2)
            draw_text(surf, zn["name"], (cx, cy + int(zn["r"] * sc) + 4), 13, C["gold"], anchor="midtop")
        for s in self.world.structures:
            if s["w"] >= 9:
                cx, cy = self._map_pt(s["x"], s["z"], r, sc)
                draw_text(surf, s["name"], (cx, cy), 11, C["text"], anchor="center", bold=True)
        px, py = self._map_pt(self.player.x, self.player.z, r, sc)
        draw_glow(surf, (px, py), 14, C["cyan"], 0.8)
        pygame.draw.circle(surf, C["cyan"], (px, py), 5)
        draw_text(surf, "Harita oyun tasarımıdır (gerçek bir Mars bölgesi değildir) · M: kapat", (r.centerx, r.bottom - 26), 13,
                  C["text_mute"], anchor="center")

    def draw_panel(self, surf):
        kind, o = self.panel["kind"], self.panel["obj"]
        if kind == "npc":
            return self.draw_dialog(surf, o)
        r = pygame.Rect(W // 2 - 380, 150, 760, H - 150 - 56)
        glass_panel(surf, r, C["cyan"], 235, 18)
        draw_text(surf, o["name"], (r.x + 24, r.y + 18), 26, C["text"], bold=True)
        y = r.y + 60
        draw_paragraph(surf, o["desc"], (r.x + 24, y), r.w - 48, 15, C["text_dim"])
        y += 52
        for tag, lines in self.panel_lines(kind, o):
            lab, col = TAG[tag]
            chip(surf, (r.x + 24, y), lab, col, 12)
            y += 28
            for ln in lines:
                y += draw_paragraph(surf, ln, (r.x + 24, y), r.w - 48, 15, C["text"], raw=True) + 6
            y += 8
            if y > r.bottom - 110:
                break

    def draw_dialog(self, surf, a):
        from ..mars.npcs import ROLE_TR
        r = pygame.Rect(W // 2 - 380, H - 400, 760, 260)
        glass_panel(surf, r, a.p.col, 235, 18)
        draw_text(surf, a.p.name, (r.x + 24, r.y + 16), 24, C["text"], bold=True, raw=True)
        draw_text(surf, tr(ROLE_TR[a.role]) + " · " + tr(a.p.trait), (r.x + 24, r.y + 48), 14, a.p.col, raw=True)
        rep = self.panel.get("reply")
        if rep is None:
            rep = ("sim", tr("Merhaba! Ben {0}. Bugün {1}.").format(a.p.name.split()[0], tr(_desc_prev(a))))
        lab, col = TAG[rep[0]]
        chip(surf, (r.x + 24, r.y + 82), lab, col, 12)
        draw_paragraph(surf, rep[1], (r.x + 24, r.y + 112), r.w - 48, 16, C["text"], raw=True)

    def panel_lines(self, kind, o):
        """(etiket, satırlar) blokları. Gerçek veri ile oyun verisi ayrı bloklarda."""
        out = []
        if kind == "advisor":
            return [(tag, [txt]) for tag, txt in self.panel["lines"]]
        if kind == "zone":
            done = not self._can_sample(o)
            out.append(("sim", [tr("Numune türü: {0}. Her bölgeden günde (sol) bir numune alınabilir.").format(tr(o["sample"])),
                                tr("Bugün alındı.") if done else tr("Bugün henüz alınmadı.")]))
            return out
        k = o["key"]
        if k == "control":
            from ..core.api import API
            from ..nova_ai import live as LV
            rows = []
            for s in API.status():
                org = {"live": tr("canlı"), "cache": tr("cihazda saklı"), "snapshot": tr("tarihli anlık görüntü")}[s["origin"]]
                rows.append(f"{s['provider']} · {tr(s['label'])}: {org}" + (f" · {tr('hata')}: {s['error'][:40]}" if s["error"] else ""))
            out.append(("real", rows))
            tr_ = i18n.LANG == "tr"
            out.append(("real", [_clip(LV.impact_risk(tr_)[0], 300), _clip(LV.tubitak_news(tr_)[0], 260)]))
        elif k == "comms":
            from ..nova_ai import physics as P
            lo, hi = P.light_delay("earth", "mars")
            out.append(("real", [tr("Dünya–Mars ışık gecikmesi (tek yön): {0:.1f}–{1:.1f} dakika. Gezegenlerin yörünge verisinden hesaplanır.")
                                 .format(lo / 60, hi / 60)]))
        elif k == "lab":
            s = self.st["samples"]
            out.append(("sim", [tr("Bekleyen numuneler: {0}").format(", ".join(f"{tr(a)} ×{b}" for a, b in s.items()) or tr("yok")),
                                tr("Analiz edilen toplam numune: {0}. Her numune 15 RP kazandırır.").format(self.st["analyzed"])]))
        elif k.startswith("hab"):
            out.append(("sim", [tr("Kıyafet oksijeni: %{0:.0f}. Yaşam alanında doldurulur.").format(self.st["o2"])]))
            out.append(("real", [tr("Mars atmosferi: ortalama ~6 mbar, %95 CO₂ (NASA). İnsan basınçlı yaşam alanı ve kıyafet olmadan yaşayamaz.")]))
        elif k == "energy":
            out.append(("real", [tr("Mars yörüngesinde güneş ışınımı ~590 W/m² (Dünya'da ~1361): paneller daha büyük olmalı; toz fırtınaları üretimi düşürür.")]))
        elif k == "greenhouse":
            out.append(("real", [tr("Mars'ta bir gün (sol) 24 sa 39 dk 35 sn sürer (NASA).")]))
        elif k == "pad":
            from ..nova_ai import physics as P
            out.append(("real", [tr("Mars'tan kaçış hızı ~5,03 km/s (Dünya: 11,19 km/s). Düşük yerçekimi kalkışı kolaylaştırır.")]))
            out.append(("sim", [tr("Kalkış benzetimi gerçek Mars sabitleriyle (yerçekimi, atmosfer yoğunluğu, roket denklemi) "
                                   "hesaplanır; roketin kendisi oyun tasarımıdır. Yakıt ajans deposundan yüklenir (40 birim).")]))
        elif k == "hangar":
            out.append(("sim", [tr("Araç garajı ve şarj istasyonu.")]))
        elif k == "depot":
            inv = self.game.s.get("inventory", {})
            out.append(("sim", [tr("Ajans deposundaki maden türü: {0}").format(len([v for v in inv.values() if v]))]))
        return out

    def draw_touch(self, surf):
        c = (150, H - 150)
        pygame.draw.circle(surf, (255, 255, 255), c, 80, 2)
        k = self.stick_v
        pygame.draw.circle(surf, C["cyan"], (int(c[0] + k[0] * 60), int(c[1] + k[1] * 60)), 30)
        for lab, pos, _fn in self._touch_buttons():
            on = lab == "KOŞ" and getattr(self, "touch_run", False)
            pygame.draw.circle(surf, C["cyan"] if on else (40, 50, 70), pos, 46)
            pygame.draw.circle(surf, C["cyan"], pos, 46, 2)
            draw_text(surf, lab, pos, 15, C["text"], bold=True, anchor="center")
