# -*- coding: utf-8 -*-
"""
NPC DAVRANIŞ SİSTEMİ (Mars kolonistleri)
Her NPC bir durum makinesidir:
  idle -> (görev seç) -> walk (A* yolu + yerel kaçınma) -> work (iş animasyonu, süre) -> idle ...
  gece (20:00–06:00): rest — kendi yaşam alanına yürür, içeri girer (görünmez), sabah çıkar.
  talk: oyuncu konuşunca durur ve oyuncuya döner; diyalog kapanınca kaldığı yerden devam eder.
Görev seçimi kurallıdır (rol + saat + koloni ihtiyacı + kişilik): mühendis enerji/hangar/kule, bilim insanı
laboratuvar/yakın bölgeler, pilot rampa/kontrol, doktor yaşam alanı/sera, madenci depo/mostra.
Bitince "npc.task_done" olayı yayınlanır; görev yöneticisi ve koloni bunu dinler.
Performans: uzaktaki NPC'ler (>60 m) seyrek güncellenir; karede en çok 2 yol araması yapılır (sıra).
"""
import math
import random
from collections import deque

from ..colony3d import colonist_packed
from ..core import events
from ..npc import Persona
from . import nav as Nav

ROLES = ["engineer", "scientist", "pilot", "doctor", "miner"]
ROLE_TR = {"engineer": "Mühendis", "scientist": "Bilim İnsanı", "pilot": "Pilot", "doctor": "Doktor", "miner": "Madenci"}
HOME = ["hab_a", "hab_b", "hab_c"]
SPEED = 1.6

# rol -> [(yer, iş pozu, süre aralığı, ağırlık, açıklama)]
TASKS = {
    "engineer": [("energy", "repair", (14, 26), 3, "güneş panellerinin tozunu temizliyor"),
                 ("hangar", "build", (12, 22), 2, "rover'ın tekerlek motorlarını kontrol ediyor"),
                 ("comms", "repair", (10, 18), 1, "anten bağlantılarını sıkılaştırıyor")],
    "scientist": [("lab", "scan", (14, 24), 3, "numuneleri spektrometrede inceliyor"),
                  ("zone:crater", "dig", (16, 26), 1, "krater kenarında katman ölçümü yapıyor"),
                  ("greenhouse", "water", (10, 16), 1, "seradaki bitkilerin büyümesini ölçüyor")],
    "pilot": [("pad", "scan", (12, 20), 3, "roketin yakıt hatlarını kontrol ediyor"),
              ("control", "type", (12, 22), 2, "uçuş planını hesaplıyor")],
    "doctor": [("hab_b", "talk", (10, 18), 2, "revirde ekibin sağlık kontrolünü yapıyor"),
               ("greenhouse", "water", (10, 16), 2, "sebzelerin besin değerini kaydediyor")],
    "miner": [("depot", "carry", (10, 18), 3, "maden sandıklarını depoya taşıyor"),
              ("zone:outcrop", "dig", (16, 28), 1, "mostradan kayaç topluyor")],
}

# rol -> gerçek bilgiler (kaynaklı); diyalogda "GERÇEK VERİ" etiketiyle gösterilir
FACTS = {
    "engineer": ["Mars'ta güneş ışınımı Dünya'nın yaklaşık %43'ü kadardır; Opportunity'nin panelleri toz yüzünden "
                 "verim kaybetti, rüzgâr temizleyince toparlandı (NASA/JPL).",
                 "Perseverance enerjisini güneşten değil, plütonyum-238 ile çalışan bir radyoizotop jeneratörden "
                 "(MMRTG, ~110 W) alır (NASA)."],
    "scientist": ["Mars'ın yüzey basıncı ortalama ~6 mbar'dır; Dünya'nın yaklaşık %0,6'sı (NASA).",
                  "Curiosity, Gale Krateri'nde eski bir göl yatağının izlerini buldu: Mars bir zamanlar sıvı su "
                  "barındırıyordu (NASA/JPL)."],
    "pilot": ["Mars'tan kaçış hızı ~5,03 km/s; Dünya'da 11,19 km/s (NASA gezegen bilgi sayfası).",
              "Ingenuity helikopteri 2021–2024 arasında Mars'ta 72 uçuş yaptı; ince atmosferde uçmak için pervaneleri "
              "~2.400 dev/dk döndü (NASA/JPL)."],
    "doctor": ["Mars yüzeyinde radyasyon dozu günde ~0,7 mSv civarındadır; Dünya'daki yıllık doğal dozun kabaca birkaç "
               "günlük karşılığı (Curiosity RAD ölçümleri, NASA).",
               "Mars'ta yerçekimi 3,71 m/s²: kemik ve kas kaybını önlemek için düzenli egzersiz gerekir (NASA)."],
    "miner": ["Mars'ın kırmızı rengi yüzeydeki demir oksitten (pas) gelir (NASA).",
              "Mars toprağında perkloratlar bulunur; insan için zararlıdır, ama roket yakıtı ve oksijen üretiminde "
              "kullanılabilir (NASA/Phoenix)."],
}


class NPC:
    def __init__(self, idx, role, world, navg, rng):
        self.id = idx
        self.p = Persona(7300 + idx * 31, role)
        from .speech import profile
        self.voice = profile(self.p)                        # kalıcı ses profili (Türkçe seslendirme)
        self.role = role
        self.world, self.nav = world, navg
        self.home = HOME[idx % len(HOME)]
        hx, hz = world.door(world.structure(self.home))
        self.x, self.z = hx, hz
        for _ in range(40):                                  # kapı çevresinde boş bir yer
            x, z = hx + rng.uniform(-3, 3), hz + rng.uniform(-3, 3)
            if not world.is_blocked(x, z):
                self.x, self.z = x, z
                break
        self.y = world.h(self.x, self.z)
        self.heading = rng.uniform(0, math.tau)
        self.state = "idle"
        self.timer = rng.uniform(0.5, 3)
        self.task = None
        self.path = []
        self.want_path = None
        self.phase = self.p.phase
        self.hidden = False
        self.stuck_t = 0.0
        self.last_pos = (self.x, self.z)
        self.rng = rng
        self.acc = 0.0
        self.helped = False

    # ------------------------------------------------------------ karar
    def target_of(self, where):
        if where.startswith("zone:"):
            zn = next(z for z in self.world.zones if z["key"] == where[5:])
            a = self.rng.uniform(0, math.tau)
            return zn["x"] + math.cos(a) * zn["r"] * 0.6, zn["z"] + math.sin(a) * zn["r"] * 0.6
        s = self.world.structure(where)
        dx, dz = self.world.door(s)
        return dx + self.rng.uniform(-1.2, 1.2), dz + self.rng.uniform(-1.2, 1.2)

    def pick_task(self, hour):
        if hour >= 20 or hour < 6:
            self.task = ("rest", self.home, "rest", (0, 0), "dinleniyor")
            return self.target_of(self.home)
        opts = TASKS[self.role]
        bias = getattr(self, "bias", {}) or {}
        wts = [o[3] * bias.get((self.role, o[0]), 1.0) for o in opts]   # danışman önerisi (yalnız ağırlık)
        k = self.rng.uniform(0, sum(wts))
        for o, wt in zip(opts, wts):
            k -= wt
            if k <= 0:
                break
        self.task = ("work",) + o[:2] + (o[2], o[4])
        return self.target_of(o[0])

    def describe(self):
        if self.state == "talk":
            return "seninle konuşuyor"
        if not self.task:
            return "biraz soluklanıyor"
        verb = self.task[4]
        if self.state == "walk":
            name = self.task[1]
            nm = name[5:] if name.startswith("zone:") else name
            from .world import STRUCTURES, ZONES
            names = {s[0]: s[1] for s in STRUCTURES}
            names.update({z[0]: z[1] for z in ZONES})
            return f"{names.get(nm, nm)} yolunda; birazdan {verb}"
        return verb

    # ------------------------------------------------------------ hareket
    def update(self, dt, hour, others, player, pathq):
        self.phase += dt
        if self.state == "talk":
            self.heading = math.atan2(player.x - self.x, player.z - self.z)
            return
        if self.state == "rest":
            if 6 <= hour < 20:
                self.hidden = False
                self.state, self.timer = "idle", self.rng.uniform(0.2, 2)
            return
        night = hour >= 20 or hour < 6
        if night and self.state in ("walk", "work", "idle") and not (self.task and self.task[0] == "rest") \
                and self.want_path is None:
            self.want_path = self.pick_task(hour)              # akşam oldu: işi bırak, eve dön
            pathq.append(self)
            self.state, self.timer = "idle", 99
            return
        if self.state == "idle":
            self.timer -= dt
            if self.timer <= 0 and self.want_path is None:
                goal = self.pick_task(hour)
                self.want_path = goal
                pathq.append(self)
            return
        if self.state == "work":
            self.timer -= dt
            if self.timer <= 0:
                events.emit("npc.task_done", npc=self.id, role=self.role, place=self.task[1], helped=self.helped)
                self.helped = False
                self.state, self.timer = "idle", self.rng.uniform(1, 4) / max(0.3, self.p.work_k)
            return
        if self.state == "walk":
            if not self.path:
                self.arrive()
                return
            tx, tz = self.path[0]
            dx, dz = tx - self.x, tz - self.z
            d = math.hypot(dx, dz)
            if d < 0.6:
                self.path.pop(0)
                return
            vx, vz = dx / d, dz / d
            # yerel kaçınma: yakın NPC'ler ve oyuncu
            for o in others:
                if o is self or o.hidden:
                    continue
                ox, oz = self.x - o.x, self.z - o.z
                od = ox * ox + oz * oz
                if 1e-4 < od < 1.4:
                    k = (1.4 - od) / 1.4 * 1.6
                    vx += ox / math.sqrt(od) * k
                    vz += oz / math.sqrt(od) * k
            px, pz = self.x - player.x, self.z - player.z
            pd = px * px + pz * pz
            if 1e-4 < pd < 2.0 and not player.hidden:
                vx += px / math.sqrt(pd) * 1.2
                vz += pz / math.sqrt(pd) * 1.2
            m = math.hypot(vx, vz) or 1.0
            spd = SPEED * self.p.speed_k
            nx, nz = self.x + vx / m * spd * dt, self.z + vz / m * spd * dt
            if not self.world.is_blocked(nx, nz):
                self.x, self.z = nx, nz
            elif not self.world.is_blocked(nx, self.z):
                self.x = nx
            elif not self.world.is_blocked(self.x, nz):
                self.z = nz
            want = math.atan2(vx, vz)
            dd = (want - self.heading + math.pi) % math.tau - math.pi
            self.heading += dd * min(1.0, dt * 8)
            self.y = self.world.h(self.x, self.z)
            # takılma: 2,5 sn'de 0,3 m'den az ilerlediyse yeniden yol
            self.stuck_t += dt
            if self.stuck_t > 2.5:
                if math.hypot(self.x - self.last_pos[0], self.z - self.last_pos[1]) < 0.3:
                    self.want_path = self.path[-1] if self.path else None
                    if self.want_path:
                        pathq.append(self)
                        self.state = "idle"
                        self.timer = 99
                self.stuck_t = 0.0
                self.last_pos = (self.x, self.z)

    def arrive(self):
        if self.task and self.task[0] == "rest":
            self.state, self.hidden = "rest", True
            return
        self.state = "work"
        lo, hi = self.task[3]
        self.timer = self.rng.uniform(lo, hi) / max(0.3, self.p.work_k)

    def got_path(self, path):
        self.want_path = None
        if path:
            self.path = path
            self.state = "walk"
            self.stuck_t = 0.0
            self.last_pos = (self.x, self.z)
        else:
            self.state, self.timer = "idle", self.rng.uniform(2, 5)     # ulaşılamaz: başka görev seçer

    def pose(self):
        if self.state == "walk":
            return "carry" if self.task and self.task[2] == "carry" else "walk", None, self.task and self.task[2] == "carry"
        if self.state == "work":
            job = self.task[2]
            return "work", {"carry": "lift", "rest": None}.get(job, job), False
        if self.state == "talk":
            return "work", "talk", False
        return "idle", None, False


class Colonists:
    """NPC'leri barındıran modül: keşif sahnesine `modules["npcs"]` olarak bağlanır."""

    def __init__(self, world, player, hour_fn, count=10, seed=91):
        self.world, self.player, self.hour_fn = world, player, hour_fn
        self.nav = Nav.NavGrid(world)
        rng = random.Random(seed)
        self.npcs = [NPC(i, ROLES[i % len(ROLES)], world, self.nav, rng) for i in range(count)]
        self.pathq = deque()
        self.talking = None
        self.slow_acc = 0.0

    def update(self, dt):
        hour = self.hour_fn()
        n = 0
        while self.pathq and n < 2:                          # karede en çok 2 A*
            a = self.pathq.popleft()
            if a.want_path is None:
                continue
            a.got_path(self.nav.astar((a.x, a.z), a.want_path))
            n += 1
        self.slow_acc += dt
        slow = self.slow_acc >= 0.25
        if slow:
            sdt, self.slow_acc = self.slow_acc, 0.0
        p = self.player
        for a in self.npcs:
            far = math.hypot(a.x - p.x, a.z - p.z) > 60
            if far and not slow:
                continue
            a.update(sdt if far else dt, hour, self.npcs, p, self.pathq)

    def set_bias(self, bias):
        for a in self.npcs:
            a.bias = bias

    def nearest(self, x, z, r=2.4):
        best, bd = None, r
        for a in self.npcs:
            if a.hidden:
                continue
            d = math.hypot(a.x - x, a.z - z)
            if d < bd:
                best, bd = a, d
        return best

    def start_talk(self, a):
        self.talking = a
        a._prev = (a.state, a.timer)
        a.state = "talk"
        events.emit("npc.talk", role=a.role, npc=a.id)

    def end_talk(self):
        a = self.talking
        if a is not None:
            a.state, a.timer = a._prev if a._prev[0] != "talk" else ("idle", 1.0)
        self.talking = None

    _lod = {}

    @classmethod
    def lod_pack(cls, col):
        """Uzak NPC için 10 yüzlü sade model (gövde + kask); renk başına bir kez kurulur."""
        key = tuple(col)
        pk = cls._lod.get(key)
        if pk is None:
            from ..colony3d import Mesh, pack_faces
            m = Mesh()
            m.box(0, 0, 0.0, 0.45, 0.3, 1.25, (200, 150, 120), side_col=tuple(int(c * 0.8) for c in col))
            m.box(0, 0, 1.25, 0.34, 0.34, 0.34, (230, 230, 236))
            pk = cls._lod[key] = pack_faces(m.faces)
        return pk

    def packs(self):
        from .render import transform_pack
        out = []
        p = self.player
        for a in self.npcs:
            d = math.hypot(a.x - p.x, a.z - p.z)
            if a.hidden or d > 45:
                continue
            if d > 18:                                       # LOD: uzakta sade model
                out.append(transform_pack(self.lod_pack(a.p.col), a.x, a.y, a.z, a.heading))
                continue
            st, job, carry = a.pose()
            out.append(colonist_packed(a.x, a.y, a.z, a.heading, a.p.col, a.phase, st, carry, "mars", job, a.p.skin))
        return out

    def map_points(self):
        return [(a.x, a.z, a.p.col) for a in self.npcs if not a.hidden]

    def to_dict(self):
        return [{"x": round(a.x, 2), "z": round(a.z, 2)} for a in self.npcs]
