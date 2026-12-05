# -*- coding: utf-8 -*-
"""
MOTOR KONSOLU (geliştirici / meraklı oyuncu)
Keşif ekranında F10 (ya da ` tuşu) ile açılır. Komutlar motorun gerçek düğmelerine bağlıdır; her komut ne yaptığını
ve sonucunu yazar. Oyun ilerlemesine (para, puan, görev) dokunan komut YOKTUR — yalnız görüntü, zaman ve hava
gözlemi içindir. Komut geçmişi (yukarı/aşağı ok), Tab ile tamamlama, PgUp/PgDn kaydırma.

Komutlar:
  help [komut]          komut listesi / ayrıntı
  stats                 çizim çağrısı, üçgen, ayıklanan nesne, ışık, geçiş süreleri, çözünürlük
  prof [on|off]         CPU/GPU zamanlama katmanı (GPU zaman sorguları; açıkken küçük bir ek yük vardır)
  gfx [anahtar [değer]] 3B MOTOR ayarlarını oku/yaz (ayarlar sayfasındakilerle aynı anahtarlar)
  view [ad]             ara tampon görünümü: normal, depth, ao, bloom, shadow, lum, rays, flare, vol, thermal
  wire                  tel kafes çizimi aç/kapa
  time [saat|off]       gökyüzü saatini geçici olarak sabitle (oyun saati değişmez)
  weather [durum]       hava durumunu göster / zorla (clear, hazy, regional, global, auto)
  meteor [bolid]        göğe bir meteor (ya da bolid) gönder
  drone                 keşif dronunu hemen kaldır
  fov [derece]          görüş açısı
  ev [değer]            pozlama düzeltmesi (EV)
  tp x z                oyuncuyu ışınla (yalnız boş zemine)
  cache [clear]         disk önbelleği durumu / temizle
  lights                bu karedeki yerel ışıklar
  shot [hdr]            ekran görüntüsünü kaydet; hdr = doğrusal ışınım (.hdr, ton eşlemesiz)
  pano [genişlik]       360° eşdikdörtgen panorama (6 küp yüzü → .hdr + .png)
  mars                  Mars24: Ls, mevsim, güneş-altı enlemi, ışınım, güneşin yeri
  pick [x y]            ekrandaki nesneyi seç (GPU kimlik tamponu); varsayılan ekran ortası
  export [dosya] [m]    sahneyi glTF 2.0 (.glb) olarak dışa aktar; m = oyuncu çevresi yarıçapı
  bench [kare] [senaryo] kıyaslama: sabit kamera yolu; FPS, %1 düşük, p95 (gunduz/gun_batimi/gece/firtina)
  clouds [0..1|auto]    su buzu bulutları: örtme, mevsim (günöte kuşağı), alacakaranlık ışığı
  moons [next]          Phobos/Deimos konumu, evresi, tutulması; next = sonraki Güneş geçişi (1 Mars yılı)
  panels [clean]        güneş paneli toz çarpanı, son temizlenme olayı; clean = elle temizlik (astronot fırçası)
  reload [auto|all]     gölgelendiricileri yeniden derle (değişen kaynaklar); auto = kaydedince otomatik
  wb [dogal|dunya|goz|K]  beyaz dengesi: doğal (Mars ışığı), dunya (D65'e tam Bradford uyarlaması), goz (CIECAM02
                        kısmi uyarlama), K = elle renk sıcaklığı; argümansız: sahne ışığının renk sıcaklığı
  sun                   güneş takvimi: doğuş/batış, gün uzunluğu, öğle yüksekliği, alacakaranlık, sonraki olay
  comms                 Dünya bağlantısı: ışık gecikmesi, DTE penceresi, sonraki pencere, sonraki güneş kavuşumu
  sound [K]             Mars akustiği: ses hızı (sıcaklığa göre), gecikme, empedans farkı; bekleyen gecikmeli sesler
  dose [spe]            radyasyon dozimetresi (Curiosity RAD temelli): GCR oranı, güneş olayı, birikim, kariyer sınırı
  seismo [test M km|plot]  sismometre: son marsquake'ler (Mw, kaynak, S−P, yer hızı); test = elle olay;
                        plot = son olayın sentetik sismogramı (PNG)
  rover                 teramekanik: zemin türü, tekerlek gömülmesi, patinaj, bu zeminde tırmanılabilir en dik eğim
  rec key|play [sn]|save ad|load ad|export [fps] [sn]|clear   kamera yolu kaydı (Catmull–Rom, sabit hız)
  sky [ad]              gökyüzü: ufuk üstündeki gezegenler ve parlak yıldızlar (gerçek konumlar); ad = tek cisim
  clear                 konsolu temizle
"""
import math
import os

GFX_KEYS = ("gpu_shadows", "gpu_ssao", "gpu_rays", "gpu_bloom", "gpu_fxaa", "gpu_view", "gpu_scale", "gpu_target",
            "gpu_particles", "gpu_interiors", "gpu_autoexp", "gpu_flare", "gpu_mblur", "gpu_taa", "gpu_volume",
            "gpu_occlusion")
VIEWS = ("normal", "depth", "ao", "bloom", "shadow", "lum", "rays", "flare", "vol", "thermal")
WEATHER = ("clear", "hazy", "regional", "global", "auto")


def _parse(v):
    lv = v.lower()
    if lv in ("on", "açık", "acik", "true", "1", "evet"):
        return True
    if lv in ("off", "kapalı", "kapali", "false", "0", "hayır", "hayir"):
        return False
    if lv in ("auto", "oto"):
        return "auto"
    try:
        f = float(v.replace(",", "."))
        return int(f) if f.is_integer() and "." not in v and "," not in v else f
    except ValueError:
        return v


class Console:
    MAX_LINES = 400

    def __init__(self, view=None, explore=None, settings=None):
        self.view = view
        self.ex = explore
        self.settings = settings         # get/set ile modül (aetherx.settings) ya da sözlük benzeri
        self.open = False
        self.text = ""
        self.lines = [("Kozmogenis motor konsolu — 'help' yaz.", "info")]
        self.history = []
        self.hpos = None
        self.scroll = 0
        self.cmds = {}
        for name in ("help", "stats", "prof", "gfx", "view", "wire", "time", "weather", "meteor", "drone", "fov", "ev",
                     "tp", "cache", "lights", "shot", "mars", "moons", "clouds", "bench", "pick", "export", "sky",
                     "pano", "panels", "reload", "rover", "rec", "seismo", "wb", "dose", "sound", "comms", "sun", "clear"):
            self.cmds[name] = getattr(self, "c_" + name)

    # ------------------------------------------------------------ çıktı
    def out(self, s, kind="ok"):
        for ln in str(s).split("\n"):
            self.lines.append((ln, kind))
        self.lines = self.lines[-self.MAX_LINES:]
        self.scroll = 0

    def err(self, s):
        self.out(s, "err")

    # ------------------------------------------------------------ giriş
    def toggle(self):
        self.open = not self.open
        return self.open

    def complete(self):
        parts = self.text.split(" ")
        if len(parts) == 1:
            pool = sorted(self.cmds)
        elif parts[0] == "gfx" and len(parts) == 2:
            pool = list(GFX_KEYS)
        elif parts[0] == "view" and len(parts) == 2:
            pool = list(VIEWS)
        elif parts[0] == "weather" and len(parts) == 2:
            pool = list(WEATHER)
        else:
            return
        cand = [c for c in pool if c.startswith(parts[-1])]
        if len(cand) == 1:
            parts[-1] = cand[0]
            self.text = " ".join(parts) + " "
        elif cand:
            self.out("  ".join(cand), "info")

    def history_step(self, d):
        if not self.history:
            return
        if self.hpos is None:
            self.hpos = len(self.history)
        self.hpos = max(0, min(len(self.history), self.hpos + d))
        self.text = self.history[self.hpos] if self.hpos < len(self.history) else ""

    def submit(self, line=None):
        line = (self.text if line is None else line).strip()
        self.text = ""
        self.hpos = None
        if not line:
            return None
        self.history.append(line)
        self.history = self.history[-100:]
        self.out("> " + line, "cmd")
        name, *args = line.split()
        fn = self.cmds.get(name.lower())
        if fn is None:
            self.err(f"bilinmeyen komut: {name} (help)")
            return False
        try:
            fn(*args)
            return True
        except TypeError:
            self.err(f"kullanım hatası — 'help {name}'")
        except Exception as ex:                       # konsol oyunu düşürmemeli
            self.err(f"hata: {ex}")
        return False

    # ------------------------------------------------------------ yardımcılar
    def _need_view(self):
        if self.view is None:
            raise RuntimeError("GPU görünümü yok (yazılım çizici çalışıyor)")
        return self.view

    def _set(self, k, v):
        if self.settings is None:
            raise RuntimeError("ayar deposu yok")
        self.settings.set(k, v)

    def _get(self, k):
        from .gfxconfig import DEFAULTS
        if self.settings is None:
            return DEFAULTS[k]
        v = self.settings.get(k)
        return DEFAULTS[k] if v is None else v

    # ------------------------------------------------------------ komutlar
    def c_help(self, name=None):
        doc = __doc__.split("Komutlar:")[1]
        rows = [r for r in doc.strip("\n").split("\n") if r.strip()]
        if name:
            rows = [r for r in rows if r.strip().startswith(name)]
            if not rows:
                return self.err(f"böyle bir komut yok: {name}")
        for r in rows:
            self.out(r.rstrip(), "info")

    def c_stats(self):
        v = self._need_view()
        st = v.r.stats or {}
        tri = f"{st.get('triangles', 0):,}".replace(",", ".")
        self.out(f"çizim çağrısı {st.get('draw_calls', 0)} · üçgen {tri} · "
                 f"düğüm {st.get('nodes', 0)} (çizilen {st.get('drawn', 0)}, ayıklanan {st.get('culled', 0)})")
        self.out(f"örnek {st.get('instances', 0)} · ışık {st.get('lights', 0)} · spot {len(v.r.spots)} · "
                 f"çözünürlük {st.get('res')} (ölçek {v.r.render_scale:.2f})")
        self.out(f"işlemci: gölge {st.get('ms_shadow', 0):.1f} ms · sahne {st.get('ms_scene', 0):.1f} ms · "
                 f"son işlem {st.get('ms_post', 0):.1f} ms")
        ae = v.r.post.autoexp
        if ae.enabled:
            k, avg, tgt = ae.read()
            self.out(f"göz uyumu ×{k:.2f} ({math.log2(max(k, 1e-6)):+.2f} EV) · ortalama parlaklık {avg:.3f} · hedef ×{tgt:.2f}")
        self.out(f"mercek parlaması {'açık' if v.r.post.flare.enabled else 'kapalı'} · hareket bulanıklığı "
                 f"{'açık' if v.r.post.mblur.enabled else 'kapalı'}")
        oc = v.r.occlusion
        if oc is not None and oc.enabled:
            s = oc.stats
            self.out(f"örtülme: {s['tested']} sınandı · {s['skipped']} çizilmedi (arkada) · {s['queries']} sorgu")
        ts = getattr(v.terrain, "stats", {})
        if ts:
            self.out(f"arazi yamaları {ts.get('patches', 0)} · parçacık çarpanı {v.particles.k:.2f}")

    def c_prof(self, state=None):
        v = self._need_view()
        on = (not v.profiling) if state is None else bool(_parse(state))
        v.set_profiling(on)
        self.out("profil katmanı " + ("açık" if on else "kapalı") +
                 ("" if not on or v.prof.gpu_ok else " (GPU zaman sorgusu desteklenmiyor: yalnız işlemci süreleri)"))

    def c_gfx(self, key=None, val=None):
        if key is None:
            for k in GFX_KEYS:
                self.out(f"{k:14s} = {self._get(k)}")
            return
        if key not in GFX_KEYS:
            k2 = "gpu_" + key
            if k2 not in GFX_KEYS:
                return self.err(f"bilinmeyen ayar: {key}")
            key = k2
        if val is None:
            return self.out(f"{key} = {self._get(key)}")
        v = _parse(val)
        self._set(key, v)
        self.out(f"{key} ← {v}")

    def c_view(self, name="normal"):
        v = self._need_view()
        if name not in VIEWS:
            return self.err("görünümler: " + ", ".join(VIEWS))
        v.r.thermal.active = name == "thermal"
        v.r.post.debug_view = None if name in ("normal", "thermal") else name
        self.out(f"görünüm: {name}")
        if name == "thermal":
            env = v.r.env
            tau = 0.45 + max(0.0, env.dust - 0.1) * 5.5
            Ts = v.r.thermal.surface_temp(env.sol or 0, env.hour, tau)
            lo, hi = v.r.thermal.t_range
            self.out(f"termal: düz zemin {Ts - 273.15:+.0f} °C (1B ısı modeli, I=350) · palet {lo - 273.15:.0f}…"
                     f"{hi - 273.15:+.0f} °C", "info")

    def c_wire(self):
        v = self._need_view()
        v.wireframe = not v.wireframe
        self.out("tel kafes " + ("açık" if v.wireframe else "kapalı"))

    def c_time(self, h=None):
        v = self._need_view()
        if h is None:
            cur = v.hour_override if v.hour_override is not None else (self.ex.hour() if self.ex else 0)
            return self.out(f"gök saati {cur:.2f}" + (" (sabit)" if v.hour_override is not None else ""))
        if h.lower() in ("off", "kapalı", "kapali"):
            v.hour_override = None
            return self.out("gök saati oyun saatine döndü")
        x = float(h.replace(",", ".")) % 24.0
        v.hour_override = x
        self.out(f"gök saati {x:.2f}'e sabitlendi (oyun saati değişmedi)")

    def c_mars(self):
        """Mars24: Ls, mevsim, güneş-altı enlemi, uzaklık, ışınım, güneşin yeri (oyun solu ve saati için)."""
        v = self._need_view()
        env = v.r.env
        c = env.clock
        sol = env.sol if env.sol is not None else 0
        c.at(sol, env.hour)
        alt, az = c.sun(env.hour)
        self.out(f"sol {sol} · LTST {env.hour:05.2f} · {c.season()}")
        self.out(f"δs {c.dec:+.2f}° · r {c.r_au:.3f} AB · ışınım {c.irradiance():.0f} W/m² · EOT {c.eot * 4:+.1f} dk")
        self.out(f"güneş: yükseklik {alt:+.1f}° · azimut {az:.1f}° · toz mevsimi {c.dust_season():.2f}")

    def c_moons(self, arg=None):
        v = self._need_view()
        env = v.r.env
        for st in env.moons.state.values():
            state = "Mars gölgesinde" if st.lit < 0.5 else ("ufkun altında" if st.alt < 0 else "görünür")
            self.out(f"{st.name.capitalize():7s} yükseklik {st.alt:+6.1f}° · azimut {st.az:5.1f}° · "
                     f"çap {math.degrees(st.radius) * 2:.3f}° · evre %{st.phase * 100:.0f} · {state}")
        if env.sun_loss > 0:
            self.out(f"GÜNEŞ GEÇİŞİ sürüyor: ışık %{env.sun_loss * 100:.1f} azaldı", "info")
        if arg == "next":
            sol = env.sol if env.sol is not None else 0
            for name in ("phobos", "deimos"):
                r = env.moons.next_transit(sol, env.hour, env.clock, name, sols=669)
                if r is None:
                    self.out(f"{name.capitalize()}: bir Mars yılı içinde bu enlemden geçiş yok")
                else:
                    s, lt, dur, fr = r
                    self.out(f"{name.capitalize()}: sol {s}, yerel saat {int(lt):02d}:{int(lt % 1 * 60):02d} · "
                             f"~{dur:.0f} sn · en çok %{fr * 100:.0f} örtme")

    def c_sky(self, name=None):
        from .astro import compass
        v = self._need_view()
        env = v.r.env
        a = env.astro
        if not env.astro_on:
            return self.err("gökyüzü hesabı oyun solu gerektirir (Mars24)")
        if name:
            key = name.lower()
            cand = [b for b in list(a.bodies.values()) + a.stars if key in (b.name.lower(), b.label.lower())]
            if not cand:
                return self.err("bilinmeyen cisim (örnek: dünya, jüpiter, sirius)")
            b = cand[0]
            self.out(f"{b.label}: yükseklik {b.alt:+.1f}° · azimut {b.az:.1f}° ({compass(b.az)}) · kadir {b.mag:+.2f}"
                     + (f" · uzaklık {b.dist_au:.2f} AB · Güneş'ten {b.elong:.1f}° · aydınlık %{b.phase * 100:.0f}"
                        if b in a.bodies.values() else ""))
            if b.name == "earth":
                self.out(f"ışık gecikmesi {b.dist_au * 499.005 / 60:.1f} dk · Ay ile açısal ayrım "
                         f"{a.earth_moon_sep * 60:.1f}′", "info")
            return
        vis = a.visible(min_alt=3.0)
        if not vis:
            return self.out("ufuk üstünde parlak cisim yok")
        day = env.day > 0.3
        for b in vis[:12]:
            tag = " (gündüz görünmez)" if day and b.mag > -3.5 else ""
            self.out(f"{b.label:16s} {b.alt:+5.1f}° {compass(b.az):>3s} · kadir {b.mag:+.1f}{tag}")

    def c_panels(self, action=None):
        v = self._need_view()
        dc = v.dustcover
        if action == "clean":
            g = dc.clean(0.95, v.r.env.sol, round(v.r.env.hour, 1), "elle temizlik")
            self.out(f"paneller temizlendi: +%{g * 100:.0f}", "info")
        elif action is not None:
            return self.err("kullanım: panels [clean]")
        self.out(dc.describe())
        f = dc.farm
        self.out(f"tarla: {f.n} panel · merkez ({f.x:.0f}, {f.z:.0f}) · yarıçap {f.r:.0f} m · "
                 f"temizlenme kaydı {len(dc.events)}")

    def c_reload(self, mode=None):
        v = self._need_view()
        from .hotreload import ShaderReloader
        rl = getattr(v, "reloader", None)
        if rl is None:
            rl = v.reloader = ShaderReloader(v.res.programs)
        if mode == "auto":
            rl.auto = not rl.auto
            return self.out(f"otomatik yeniden yükleme {'açık' if rl.auto else 'kapalı'} · {len(rl.names)} modül izleniyor")
        done, errs, dt = rl.reload(force=(mode == "all"))
        self.out(f"{done} program yeniden derlendi ({dt * 1000:.0f} ms)" if done or not errs else "derlenemedi",
                 "info" if not errs else "err")
        for name, msg in errs[:4]:
            self.err(f"{name}: {msg[:200]}")

    def c_rover(self):
        from .terramechanics import NAMES, max_grade
        v = self._need_view()
        tm = v.terra
        self.out(tm.describe())
        soil = tm.dominant_soil()
        self.out(f"{NAMES.get(soil, soil)} zeminde en dik tırmanış ≈ {max_grade(soil):.0f}° · eğim "
                 f"{math.degrees(v.vehicle.pitch):+.1f}°", "info")

    def c_wb(self, mode=None):
        v = self._need_view()
        if mode is not None:
            try:
                v.wb.set(mode)
            except ValueError as ex:
                return self.err(str(ex))
            v.wb.update(v.r.env, 1.0)
        self.out(v.wb.describe(v.r.env), "info")

    def c_sun(self):
        from .ephemeris import SunCalendar
        v = self._need_view()
        env = v.r.env
        if env.sol is None:
            return self.err("Mars saati yok (sol bilinmiyor)")
        ck = type(env.clock)(env.clock.lat, env.clock.lon_e)      # ayrı saat: oyunun saat durumu bozulmasın
        ck.msd0 = env.clock.msd0
        self.out(SunCalendar(ck).describe(env.sol, env.hour), "info")

    def c_comms(self):
        from .astro import MarsSky
        from .comms import next_conjunction
        v = self._need_view()
        env = v.r.env
        if env.sol is None or not env.astro_on:
            return self.err("Mars saati yok (sol bilinmiyor)")
        cm = v.comms
        cm.update(env.clock, env.astro)
        self.out(cm.describe(), "info")
        if not cm.window:
            nw = cm.next_window(env.clock, env.sol, env.hour, MarsSky, env.astro.lat)
            self.out(f"sonraki DTE penceresi: sol {nw[0]} saat {nw[1]:05.2f}" if nw else "48 saat içinde pencere yok",
                     "info")
        nc = next_conjunction(env.clock.dtj)
        if nc:
            sols = (nc[0] - env.clock.dtj) / 1.0275
            self.out(f"sonraki güneş kavuşumu kesintisi: ~{max(0.0, sols):.0f} sol sonra, {(nc[1] - nc[0]):.0f} gün "
                     f"(en küçük açı {nc[2]:.1f}°)", "info")

    def c_sound(self, T=None):
        from . import acoustics as A
        self.out(A.describe(float(T) if T else 240.0), "info")
        try:
            from .. import soundsys
            snd = soundsys.SOUND
        except Exception:
            snd = None
        if snd is not None:
            self.out(f"yolda {len(snd.prop.queue)} gecikmeli ses · kalkış rampası {snd.pad}", "info")

    def c_dose(self, action=None):
        from .radiation import NPC_INDOOR
        v = self._need_view()
        ds = v.dosimetry
        if action == "spe":
            e = ds.trigger_spe()
            return self.out(f"güneş parçacık olayı başladı: toplam ~{e.total:.3f} mGy (2017 olayı: 0,418 mGy)")
        ds.set_time(v.r.env.clock.dtj if v.r.env.sol is not None else None)
        for ln in ds.describe("oyuncu", 1.0 if v.interior is not None else 0.0).split("\n"):
            self.out(ln, "info")
        npc = [d for k, d in ds.doses.items() if k.startswith("npc")]
        if npc:
            self.out(f"NPC ortalaması {sum(npc) / len(npc):.2f} mSv (zamanın %{NPC_INDOOR * 100:.0f}'ı habitatta)", "info")

    def c_seismo(self, action=None, mag=None, dist=None):
        from .seismic import gr_rate
        v = self._need_view()
        sm = v.seismo
        if action == "test":
            sol = v.r.env.sol if v.r.env.sol is not None else 0
            q = sm.make(sol, v.r.env.hour, float(mag) if mag else 3.0, float(dist) if dist else 1600.0)
            sm.trigger(q, real_delay=False)
            return self.out(f"olay tetiklendi: {q.describe()}")
        if action == "plot":
            if not sm.log:
                return self.err("çizilecek olay yok (önce 'seismo test')")
            from ..config import SAVE_DIR
            q = sm.log[-1]
            path = sm.plot(q, str(SAVE_DIR / "sismogram" / f"sol{q.sol}_M{q.mag:.1f}.png"))
            return self.out(f"sismogram kaydedildi: {path} (mavi P, turuncu S varışı)")
        self.out(f"Mw ≥ 3 beklenen: {gr_rate(3.0):.1f}/Mars yılı · Mw ≥ {sm.m_min:.0f}: "
                 f"{sm.rate_per_sol():.3f}/sol · yolda {len(sm.pending)} dalga")
        if not sm.log:
            return self.out("henüz kayıt yok (çoğu olay yalnız sismometreyle görülür)", "info")
        for q in sm.log[-6:]:
            self.out(q.describe(), "info")

    def c_rec(self, action="key", a=None, b=None):
        v = self._need_view()
        rc = v.recorder
        if action == "key":
            n = rc.add(v.cam, v.r.env.hour)
            return self.out(f"anahtar kare {n} eklendi")
        if action == "clear":
            rc.clear()
            return self.out("kamera yolu temizlendi")
        if action == "save":
            return self.out(f"kaydedildi: {os.path.basename(rc.save(a or 'yol'))}")
        if action == "load":
            return self.out(f"{rc.load(a or 'yol')} anahtar kare yüklendi")
        if len(rc.keys) < 2:
            return self.err("en az 2 anahtar kare gerekir ('rec key')")
        if action == "play":
            d = rc.play(float(a) if a else None)
            return self.out(f"oynatılıyor: {rc.spline.length:.0f} m · {d:.1f} sn")
        if action == "export":
            from ..config import SAVE_DIR
            fps = int(a or 30)
            folder = str(SAVE_DIR / "kamera_yollari" / "kareler")
            n = rc.export_frames(v, folder, fps, float(b) if b else None)
            return self.out(f"{n} kare yazıldı → {folder} (ffmpeg -framerate {fps} -i kare_%05d.png yol.mp4)")
        return self.err("kullanım: rec key|play|save|load|export|clear")

    def c_bench(self, frames="90", scenario="gunduz"):
        from .benchmark import SCENARIOS, Benchmark, format_report, system_info
        v = self._need_view()
        if scenario not in SCENARIOS:
            return self.err("senaryolar: " + ", ".join(SCENARIOS))
        fb, size = getattr(v, "_last_fb", None), getattr(v, "_last_size", (0, 0))
        if fb is None or not size[0]:
            return self.err("henüz çizilmiş kare yok")
        r = Benchmark(v, fb, size).run(scenario, max(10, min(2000, int(frames))), warmup=5)
        for ln in format_report([r], system_info(v.ctx)).split("\n"):
            self.out(ln, "info")

    def c_pick(self, x=None, y=None):
        v = self._need_view()
        if getattr(v, "picker", None) is None:
            from .picking import Picker
            v.picker = Picker(v.ctx, v.res)
        w, h = getattr(v, "_last_size", (0, 0))
        if not w:
            return self.err("henüz çizilmiş kare yok")
        px = w // 2 if x is None else int(float(x))
        py = h // 2 if y is None else int(float(y))
        r = v.picker.pick(v, px, py, (w, h))
        txt = f"seçilen: {r.label}"
        if r.material is not None:
            txt += f" · malzeme {r.material.name}"
        if r.dist is not None:
            txt += f" · {r.dist:.1f} m · konum ({r.world[0]:.1f}, {r.world[1]:.1f}, {r.world[2]:.1f})"
        self.out(txt)
        return r

    def c_export(self, path="kozmogenis_sahne.glb", radius=None):
        from .gltf import export_scene
        v = self._need_view()
        p = self.ex.player if self.ex is not None and hasattr(self.ex, "player") else None
        center = (p.x, p.y, p.z) if (p is not None and radius is not None) else None
        info = export_scene(v.scene, path, center=center, radius=float(radius) if radius is not None else None)
        self.out(f"glTF yazıldı: {info['path']} · {info['bytes'] / 1e6:.1f} MB · {info['nodes']} düğüm, "
                 f"{info['instances']} örnek, {info['meshes']} mesh, {info['materials']} malzeme")

    def c_clouds(self, arg=None):
        v = self._need_view()
        cl = v.r.clouds
        if arg is not None:
            if arg == "auto":
                cl.extra = 0.0
            else:
                cl.extra = max(0.0, min(1.0, float(arg.replace(",", "."))))
        from .clouds import aphelion_belt
        cl.update(v.r.env)
        self.out(f"bulut örtüsü %{cl.cover * 100:.0f} · günöte kuşağı {aphelion_belt(cl.last_ls, cl.lat):.2f} "
                 f"(Ls {cl.last_ls:.0f}°) · yükseklik {cl.height_km:.0f} km · güneş görür %{cl.twilight * 100:.0f}"
                 + (f" · zorlama +{cl.extra:.2f}" if cl.extra else ""))

    def c_weather(self, state=None):
        wt = getattr(self.ex, "weather", None)
        if wt is None:
            return self.err("hava modülü yok")
        if state is None:
            self.out(f"hava {wt.state} · τ {wt.tau():.2f} · rüzgâr {wt.wind_speed:.1f} m/s · kırağı {wt.frost:.2f}")
            if self.view is not None and hasattr(self.view, "saltation"):
                self.out(self.view.saltation.describe(wt.wind_speed), "info")
            fm = getattr(self.view, "frost", None) if self.view is not None else None
            if fm is not None and self.view.r.env.sol is not None:
                self.out(fm.describe(), "info")
            return True
        if state == "auto":
            wt.forced = None
            return self.out("hava kendi döngüsüne bırakıldı")
        if state not in WEATHER:
            return self.err("durumlar: " + ", ".join(WEATHER))
        wt.force(state)
        self.out(f"hava → {state}")

    def c_meteor(self, kind=None):
        v = self._need_view()
        m = v.meteors.spawn(bolide=(kind in ("bolid", "bolide")))
        self.out(f"{'bolid' if m.bolide else 'meteor'} gönderildi · Mars giriş hızı {m.v_kms:.1f} km/s "
                 f"(yalnız gece görünür)")

    def c_drone(self):
        v = self._need_view()
        d = v.props.drone
        if d.state != "charge":
            return self.out(f"dron zaten uçuşta ({d.state})")
        d.timer = 0.0
        self.out("dron kalkışa hazır")

    def c_fov(self, deg=None):
        v = self._need_view()
        if deg is None:
            return self.out(f"görüş açısı {v.fov_override or v.cam.fov:.0f}°")
        f = max(20.0, min(110.0, float(deg)))
        v.fov_override = f
        self.out(f"görüş açısı {f:.0f}°")

    def c_ev(self, val=None):
        v = self._need_view()
        if val is None:
            return self.out(f"pozlama düzeltmesi {v.ev_bias:+.2f} EV")
        v.ev_bias = max(-4.0, min(4.0, float(val.replace(",", "."))))
        self.out(f"pozlama düzeltmesi {v.ev_bias:+.2f} EV")

    def c_tp(self, x, z):
        p = getattr(self.ex, "player", None)
        if p is None:
            return self.err("oyuncu yok")
        x, z = float(x), float(z)
        if p.blocked(x, z):
            return self.err("orası dolu (yapı/kaya) ya da sınırın dışında")
        p.x, p.z = x, z
        p.y = self.ex.world.h(x, z)
        self.out(f"ışınlandı: ({x:.1f}, {z:.1f}), yükseklik {p.y:.2f} m")

    def c_cache(self, action=None):
        from . import cache
        c = cache.get()
        if action == "clear":
            return self.out(f"{c.clear()} dosya silindi")
        self.out(f"önbellek {c.folder}\n  {c.size_mb():.1f} MB · bu oturum isabet {c.hits}, ıska {c.misses}"
                 + ("" if c.enabled else " · KAPALI"))

    def c_lights(self):
        v = self._need_view()
        ls = getattr(v.r, "lights", [])
        self.out(f"{len(ls)} nokta ışık, {len(v.r.spots)} spot")
        for d, p, c, r in ls[:16]:
            self.out(f"  ({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f})  yarıçap {r:.0f} m  şiddet {max(c):.1f}  kameraya {d:.0f} m")

    def c_shot(self, kind=None):
        v = self._need_view()
        from ..config import SAVE_DIR
        folder = str(SAVE_DIR / "fotograflar")
        if kind == "hdr":                               # doğrusal ışınım, ton eşlemesiz (Radiance RGBE)
            from .panorama import capture_hdr
            p = capture_hdr(v, folder)
        else:
            p = v.save_photo(folder)
        self.out(f"kaydedildi: {os.path.basename(p)}" if p else "kaydedilemedi")

    def c_pano(self, width="2048"):
        from .panorama import capture_panorama
        v = self._need_view()
        try:
            w = max(256, min(8192, int(width)))
        except ValueError:
            return self.err("kullanım: pano [genişlik]")
        from ..config import SAVE_DIR
        hdr, png, dt = capture_panorama(v, str(SAVE_DIR / "fotograflar"), w)
        self.out(f"360° panorama {w}×{w // 2}: {os.path.basename(hdr)}" + (f" + {os.path.basename(png)}" if png else "")
                 + f" · {dt:.1f} sn")

    def c_clear(self):
        self.lines = []

    # ------------------------------------------------------------ çizim (pygame yüzeyi)
    COLORS = {"ok": (220, 226, 235), "info": (150, 200, 255), "err": (255, 120, 110), "cmd": (255, 210, 120)}

    def draw(self, surf, font, overlay=None):
        """font(size) -> pygame.font.Font. overlay: ek satırlar (profil katmanı)."""
        import pygame
        W, H = surf.get_size()
        h = int(H * 0.42)
        bg = pygame.Surface((W, h), pygame.SRCALPHA)
        bg.fill((8, 10, 16, 215))
        surf.blit(bg, (0, 0))
        pygame.draw.line(surf, (255, 140, 60), (0, h), (W, h), 2)
        f = font(15)
        lh = f.get_linesize()
        y = h - 34
        txt = f.render("> " + self.text + ("_" if (pygame.time.get_ticks() // 500) % 2 == 0 else " "), True, (255, 230, 170))
        surf.blit(txt, (14, y + 6))
        rows = self.lines[:len(self.lines) - self.scroll] if self.scroll else self.lines
        for s, kind in reversed(rows):
            y -= lh
            if y < 6:
                break
            surf.blit(f.render(s, True, self.COLORS.get(kind, (220, 220, 220))), (14, y))
        if overlay:
            self.draw_overlay(surf, font, overlay, h + 8)

    @staticmethod
    def draw_overlay(surf, font, lines, y0=8):
        import pygame
        f = font(14)
        lh = f.get_linesize()
        w = max(f.size(s)[0] for s in lines) + 20
        W = surf.get_width()
        bg = pygame.Surface((w, lh * len(lines) + 12), pygame.SRCALPHA)
        bg.fill((8, 10, 16, 190))
        surf.blit(bg, (W - w - 12, y0))
        for i, s in enumerate(lines):
            surf.blit(f.render(s, True, (170, 255, 190)), (W - w - 2, y0 + 6 + i * lh))
