# -*- coding: utf-8 -*-
"""
YÜZEY TOZ BİRİKİMİ VE "TEMİZLENME OLAYLARI" (güneş panelleri)
Gözlem dayanağı (NASA/JPL, MER gezginleri Spirit ve Opportunity):
  * Panel "toz çarpanı" (temiz panele göre üretim oranı) açık havada sol başına ~%0,2–0,3 azalır
    (Stella, Ewell & Hoskin 2005; Lemmon vd. 2015). InSight'ta benzer hız gözlendi; fırtınada çok daha hızlı:
    Opportunity 2018 küresel fırtınasında τ ≈ 10,8 ile üretim birkaç günde durma noktasına geldi.
  * "Temizlenme olayları": Spirit'in panelleri toz şeytanı/rüzgâr geçişlerinde bir gecede %20–30'a varan güç
    kazandı (2005, sol 420 civarı ve sonrası). Rüzgâr hamlesi de kısmen temizler.
Model:
  * Çarpan F ∈ (0, 1]: dF/dsol = −k₀·(τ/τ₀)·F_kalan, k₀ = 0,0028/sol, τ₀ = 0,5 (birikim atmosferdeki tozla orantılı).
    [Doğrusal birikim, gözlenen ortalama hızın biçimi; yüzey yapışması, yağış boyutu dağılımı yok.]
  * Temizlenme: bir toz şeytanının çekirdeği panel tarlasının r + 2·r_şeytan yakınından geçerse birikimin
    %30–80'i kalkar (gücüne göre); rüzgâr > 18 m/s hamlede birikimin %5'i.
  * Görsel: biriken toz yukarı bakan yüzeylerde ince örtü olarak çizilir (u_deposit); panel dışındaki yapılar da
    tozlanır ama panel çarpanı yalnız panel tarlası için izlenir.
Oyun kullanımı: power_factor (0..1) — koloni enerji hesabı isterse çarpan olarak kullanabilir; temizlenmede
"colony.panels_cleaned" olayı yayınlanır. [Motor değeri sunar; enerji ekonomisine bağlamak oyun tarafının işi.]
"""
import math

import numpy as np

F32 = np.float32


class PanelFarm:
    """Panel düğümlerinin kapsadığı alan (x, z, yarıçap)."""

    def __init__(self, centers):
        c = np.asarray(centers, F32).reshape(-1, 3)
        if len(c) == 0:
            self.x = self.z = 0.0
            self.r = 0.0
            self.n = 0
            return
        self.x, self.z = float(c[:, 0].mean()), float(c[:, 2].mean())
        self.r = float(np.max(np.hypot(c[:, 0] - self.x, c[:, 2] - self.z))) + 2.0
        self.n = len(c)

    @classmethod
    def from_scene(cls, scene, material, exclude=()):
        """exclude: hareketli kökler (rover, drone) — onların panelleri tarlaya sayılmaz."""
        from .scene import MeshRenderer
        skip = {id(n) for n in exclude if n is not None}
        pts = []
        stack = [scene.root]
        while stack:
            node = stack.pop()
            if id(node) in skip:
                continue
            stack.extend(node.children)
            for comp in node.components:
                if isinstance(comp, MeshRenderer) and comp.material is material:
                    pts.append(node.world_pos.copy())
        return cls(pts)


class DustCover:
    K0 = 0.0028              # 1/sol, τ = 0,5'te (MER ortalaması)
    TAU0 = 0.5
    MIN_F = 0.08             # tamamen kapanmış panel bile dağınık ışıktan biraz üretir

    def __init__(self, farm=None, rng=None, start=0.85):
        self.farm = farm or PanelFarm([])
        self.F = float(start)                # oyun başlangıcında paneller bir süredir dışarıda (çarpan 0,85)
        self.rng = rng or np.random.default_rng(11)
        self.events = []                     # (sol, saat, kazanç, neden)
        self._seen = set()                   # aynı şeytan bir kez temizler
        self.enabled = True

    @property
    def power_factor(self):
        return self.F

    @property
    def deposit(self):
        """Görsel örtü 0..1 (F 1 → 0; F 0,4 → 1)."""
        return float(min(1.0, max(0.0, (1.0 - self.F) / 0.6)))

    def accumulate(self, sols, tau):
        """sols: geçen sol (kesirli). Birikim atmosferdeki tozla orantılı."""
        if sols <= 0:
            return
        k = self.K0 * max(0.05, tau) / self.TAU0
        # dF = −k·(F − MIN_F) → üstel yaklaşım (büyük adımda kararlı)
        self.F = self.MIN_F + (self.F - self.MIN_F) * math.exp(-k * sols)

    def clean(self, fraction, sol=None, hour=None, why="toz şeytanı"):
        """Birikimin `fraction` kadarı kalkar. Döndürür: güç kazancı (çarpan farkı)."""
        before = self.F
        self.F = self.F + (1.0 - self.F) * max(0.0, min(1.0, fraction))
        gain = self.F - before
        if gain > 0.002:
            self.events.append((sol, hour, gain, why))
            self.events = self.events[-20:]
            try:
                from ..core import events
                events.emit("colony.panels_cleaned", gain=round(gain, 3), factor=round(self.F, 3), cause=why)
            except Exception:
                pass
        return gain

    def update(self, game_hours, tau, devils=(), wind=0.0, sol=None, hour=None, sol_hours=24.0):
        if not self.enabled:
            return self
        self.accumulate(game_hours / sol_hours, tau)
        f = self.farm
        if f.n:
            for dv in devils:
                key = id(dv)
                if key in self._seen:
                    continue
                if math.hypot(dv.x - f.x, dv.z - f.z) < f.r + 2.0 * dv.radius:
                    self._seen.add(key)
                    frac = 0.3 + 0.5 * min(1.0, float(getattr(dv, "power", 0.6)))
                    self.clean(frac, sol, hour, "toz şeytanı")
            if len(self._seen) > 200:
                self._seen = set(list(self._seen)[-50:])
        if wind > 18.0 and self.rng.random() < min(1.0, game_hours * 2.0):
            self.clean(0.05, sol, hour, "rüzgâr hamlesi")
        return self

    def describe(self):
        s = f"panel toz çarpanı {self.F:.2f} (üretim %{self.F * 100:.0f}) · örtü {self.deposit:.2f}"
        if self.events:
            sol, hr, g, why = self.events[-1]
            s += f" · son temizlenme: {why} +%{g * 100:.0f}" + (f" (sol {sol})" if sol is not None else "")
        return s


def project_sols(F0, tau, sols, k0=DustCover.K0):
    """Temizlenme olmadan n sol sonraki çarpan (araç/test)."""
    d = DustCover(start=F0)
    d.K0 = k0
    d.accumulate(sols, tau)
    return d.F
