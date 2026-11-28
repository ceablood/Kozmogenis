# -*- coding: utf-8 -*-
"""
GÖREV YÖNETİCİSİ (Mars)
Görevler veri olarak tanımlanır; ilerleme yalnız olaylardan gelir (core/events). Görev yöneticisi oyun
sistemlerini doğrudan çağırmaz: "mars.sample", "mars.zone_visited", "npc.talk", "rover.arrived", "rocket.launched"…
olaylarını dinler. Ödüller (para / RP) bitince tek bir yerde verilir.
Durum kampanya kaydındadır: game.s["mars"]["missions"] = {"active": [...], "done": [...], "progress": {...}}
Görev türleri (hedef tipi):
  visit (bölge) · sample (numune türü ya da herhangi) · analyze · talk (rol) · drive (yapı/bölge, rover ile)
  · launch (rampa) · repair (NPC ile birlikte, enerji merkezi)
Hikâye ve ödüller OYUN TASARIMIDIR; görev metinlerindeki bilimsel açıklamalar gerçek bilgiye dayanır ve öyle etiketlenir.
"""
from ..core import events, log

# id, başlık, veren rol, açıklama, hedefler [(tür, hedef, adet)], ödül (para, rp), önkoşul
MISSIONS = [
    ("m_first_walk", "İlk Adımlar", "scientist", "Koloniyi tanı: Kontrol Merkezi'ne ve Laboratuvar'a uğra.",
     [("interact", "control", 1), ("interact", "lab", 1)], (500, 10), None),
    ("m_crater", "Krater Örneği", "scientist", "Büyük Krater'den kayaç numunesi getir ve laboratuvarda analiz et.",
     [("sample", "kayaç", 1), ("analyze", None, 1)], (1500, 40), "m_first_walk"),
    ("m_ice", "Su Arayışı", "scientist", "Buz Yatağı'na git ve buz numunesi al. (Gerçek: Mars'ın kutuplarında ve orta "
     "enlemlerde yüzeye yakın su buzu bulunur — NASA/MRO, Phoenix.)", [("visit", "ice", 1), ("sample", "buz", 1)], (2500, 60),
     "m_crater"),
    ("m_rover", "Sürüş Ehliyeti", "engineer", "Hangardaki rover'a bin ve Kaya Mostrası'na sür.",
     [("drive", "outcrop", 1)], (2000, 30), "m_first_walk"),
    ("m_survey", "Geniş Tarama", "scientist", "Beş keşif bölgesinin hepsini ziyaret et.",
     [("visit", "*", 5)], (4000, 80), "m_rover"),
    ("m_power", "Enerji Bakımı", "engineer", "Enerji Merkezi'nde mühendisle birlikte panelleri temizle (toz üretimi düşürür).",
     [("repair", "energy", 1)], (1800, 25), "m_first_walk"),
    ("m_meteor", "Gökten Gelen", "scientist", "Göktaşı Alanı'ndan numune al. (Gerçek: Mars'ta Curiosity ve Opportunity "
     "demir-nikel göktaşları buldu — NASA.)", [("sample", "göktaşı", 1)], (2200, 50), "m_rover"),
    ("m_launch", "Yörüngeye Dönüş", "pilot", "Roket Alanı'ndan bir fırlatma gerçekleştir.",
     [("launch", "pad", 1)], (5000, 100), "m_power"),
]
BY_ID = {m[0]: m for m in MISSIONS}


class MissionManager:
    def __init__(self, game, toast=None):
        self.game = game
        self.toast = toast or (lambda *a, **k: None)
        self._subs = []
        for ev in ("mars.interact", "mars.zone_visited", "mars.sample", "mars.analyzed", "npc.talk", "rover.arrived",
                   "rocket.launched", "npc.task_with_player"):
            self._subs.append((ev, events.on(ev, self.on_event)))

    def close(self):
        for ev, fn in self._subs:
            events.off(ev, fn)
        self._subs = []

    @property
    def st(self):
        m = self.game.s.setdefault("mars", {})
        d = m.setdefault("missions", {})
        d.setdefault("active", [])
        d.setdefault("done", [])
        d.setdefault("progress", {})
        d.setdefault("visited_any", [])
        return d

    # ------------------------------------------------------------ sorgular
    def available(self, role=None):
        st = self.st
        out = []
        for mid, title, giver, desc, objs, rew, pre in MISSIONS:
            if mid in st["active"] or mid in st["done"]:
                continue
            if pre and pre not in st["done"]:
                continue
            if role and giver != role:
                continue
            out.append(mid)
        return out

    def active(self):
        return list(self.st["active"])

    def accept(self, mid):
        if mid not in self.available():
            return False
        self.st["active"].append(mid)
        self.st["progress"][mid] = [0] * len(BY_ID[mid][4])
        events.emit("mission.accepted", id=mid)
        self.toast(f"Yeni görev: {BY_ID[mid][1]}", "cyan", "flag")
        return True

    def progress_text(self, mid):
        m = BY_ID[mid]
        pr = self.st["progress"].get(mid, [0] * len(m[4]))
        return [(self.obj_label(o), min(pr[i], o[2]), o[2]) for i, o in enumerate(m[4])]

    @staticmethod
    def obj_label(o):
        t, target, n = o
        from .world import STRUCTURES, ZONES
        names = {s[0]: s[1] for s in STRUCTURES}
        names.update({z[0]: z[1] for z in ZONES})
        return {"interact": f"{names.get(target, target)} ziyareti", "visit": "Keşif bölgesi ziyareti" if target == "*"
                else f"{names.get(target, target)} ziyareti", "sample": f"Numune: {target}", "analyze": "Laboratuvarda analiz",
                "talk": f"Konuş: {target}", "drive": f"Rover ile {names.get(target, target)}",
                "launch": "Fırlatma", "repair": f"{names.get(target, target)} bakımı"}[t]

    # ------------------------------------------------------------ olaylar
    def on_event(self, ev):
        name = ev["name"]
        kind = {"mars.interact": "interact", "mars.zone_visited": "visit", "mars.sample": "sample", "mars.analyzed": "analyze",
                "npc.talk": "talk", "rover.arrived": "drive", "rocket.launched": "launch", "npc.task_with_player": "repair"}[name]
        key = ev.get("key") or ev.get("zone") or ev.get("sample") or ev.get("role") or ev.get("target")
        if kind == "sample":
            key = ev.get("sample")
        amount = ev.get("count", 1) if kind == "analyze" else 1
        if kind == "visit":
            va = self.st["visited_any"]
            if key in va:
                key = None                    # "*" sayacı aynı bölgeyi iki kez saymaz
            else:
                va.append(key)
        st = self.st
        for mid in list(st["active"]):
            objs = BY_ID[mid][4]
            pr = st["progress"].setdefault(mid, [0] * len(objs))
            for i, (t, target, n) in enumerate(objs):
                if t != kind or pr[i] >= n:
                    continue
                if target in (None, "*") and (kind != "visit" or key is not None) or target == key or \
                        (kind == "visit" and target == ev.get("zone")):
                    pr[i] = min(n, pr[i] + amount)
            if all(pr[i] >= o[2] for i, o in enumerate(objs)):
                self.complete(mid)

    def complete(self, mid):
        st = self.st
        st["active"].remove(mid)
        st["done"].append(mid)
        money, rp = BY_ID[mid][5]
        self.game.earn(money, rp)
        log.info("missions", f"{mid} tamamlandı")
        events.emit("mission.completed", id=mid, money=money, rp=rp)
        self.toast(f"Görev tamamlandı: {BY_ID[mid][1]} (+{money} · +{rp} RP)", "green", "trophy")
