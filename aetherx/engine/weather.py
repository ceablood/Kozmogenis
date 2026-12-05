# -*- coding: utf-8 -*-
"""
MARS HAVASI
Durumlar ve gerçek dayanakları (NASA/JPL):
  * Açık (clear): optik derinlik τ ≈ 0,3–0,6; hafif rüzgâr (2–7 m/s), ara sıra toz şeytanları.
  * Bölgesel toz fırtınası (regional storm): τ 1–3; rüzgâr 15–25 m/s; günlerce sürer. Güneş ışığı belirgin düşer —
    Opportunity gezgini 2018 küresel fırtınasında τ ≈ 10,8'e ulaşan tozla enerjisiz kaldı.
  * Küresel fırtına (global): τ > 4; Mars yılında (687 gün) birkaç yılda bir görülür.
  * Sabah su buzu sisi ve kırağı: Viking 2 iniş aracı kış sabahlarında yüzeyde ince kırağı fotoğrafladı.
Not: Mars atmosferi çok ince (~%1) olduğu için 25 m/s rüzgârın itme etkisi Dünya'da ~2,5 m/s gibidir; fırtına
araçları devirmez ama görüşü ve güneş enerjisini ciddi düşürür (filmlerdeki şiddetli fırtına abartılıdır).
Sistem toz yoğunluğunu (0..1, görsel), rüzgârı, güneş enerjisi çarpanını ve olay bildirimlerini üretir. Oyun
mantığı (enerji, uyarılar) yalnız `state()` sözlüğünü okur.
"""
import math
import random

import numpy as np

from ..core import events

F32 = np.float32

STATES = {
    #           toz   rüzgâr (m/s)  süre (oyun saati)  olasılık ağırlığı
    "clear": (0.10, (2.0, 7.0), (10, 30), 0.70),
    "hazy": (0.28, (5.0, 11.0), (6, 16), 0.18),
    "regional": (0.62, (14.0, 24.0), (8, 30), 0.10),
    "global": (0.92, (18.0, 30.0), (30, 70), 0.02),
}
TAU = {"clear": 0.45, "hazy": 0.9, "regional": 2.2, "global": 5.0}
NAMES = {"clear": "Açık", "hazy": "Puslu", "regional": "Bölgesel toz fırtınası", "global": "Küresel toz fırtınası"}


class Weather:
    def __init__(self, seed=17, start="clear"):
        self.rng = random.Random(seed)
        self.state = start
        self.target = STATES[start][0]
        self.dust = self.target
        self.wind_dir = self.rng.uniform(0, math.tau)
        self.wind_speed = 4.0
        self.remaining = self.rng.uniform(*STATES[start][2])
        self.gust = 0.0
        self.frost = 0.0
        self.forced = None
        self.season = 0.5                   # Mars24 toz mevsimi çarpanı (0 kuzey yazı .. 1 günberi, Ls≈250°)

    # ------------------------------------------------------------ yardımcılar
    def tau(self):
        """Görsel toz düzeyinden yaklaşık optik derinlik (doğrusal ara değer)."""
        keys = sorted(STATES, key=lambda k: STATES[k][0])
        d = self.dust
        for a, b in zip(keys, keys[1:]):
            da, db = STATES[a][0], STATES[b][0]
            if d <= db:
                t = (d - da) / (db - da) if db > da else 0
                return TAU[a] + (TAU[b] - TAU[a]) * max(0.0, min(1.0, t))
        return TAU[keys[-1]]

    def solar_factor(self, sun_elev):
        """Panel çıkışı çarpanı: Beer-Lambert, yol uzunluğu ~1/sin(yükseklik) (alçak güneşte daha çok toz)."""
        if sun_elev <= 0:
            return 0.0
        air = 1.0 / max(0.08, math.sin(sun_elev))
        return math.exp(-self.tau() * air * 0.55)

    def wind_vec(self):
        g = 1.0 + 0.35 * self.gust
        return np.array((math.cos(self.wind_dir), 0.0, math.sin(self.wind_dir)), F32) * self.wind_speed * g

    def force(self, state):
        """Görev/test için: belirli havaya geçir."""
        if state in STATES:
            self._enter(state)
            self.forced = state

    # ------------------------------------------------------------ durum makinesi
    def _pick(self):
        # Fırtına ağırlıkları mevsime göre: Mars'ta bölgesel/küresel fırtınaların çoğu Ls 180–360 arasında
        # (MGS/MRO gözlemleri; Kass vd. 2016). season=0,5 eski sabit dağılımı verir (çarpan 1).
        k = 0.4 + 1.2 * max(0.0, min(1.0, self.season))
        w = {n: v[3] * (k if n in ("regional", "global") else 1.0) for n, v in STATES.items()}
        r = self.rng.random() * sum(w.values())
        acc = 0.0
        for n, wt in w.items():
            acc += wt
            if r <= acc:
                return n
        return "clear"

    def _enter(self, state):
        prev = self.state
        self.state = state
        self.target = STATES[state][0]
        self.remaining = self.rng.uniform(*STATES[state][2])
        if state != prev:
            events.emit("weather.changed", state=state, prev=prev, label=NAMES[state], tau=TAU[state])

    def update(self, dt_game_hours, hour, dt_real=0.0):
        """dt_game_hours: geçen oyun saati; hour: günün saati (kırağı için)."""
        self.remaining -= dt_game_hours
        if self.remaining <= 0 and self.forced is None:
            nxt = self._pick()
            if self.state in ("regional", "global") and nxt in ("regional", "global"):
                nxt = "hazy"                          # fırtına ardından durulma
            self._enter(nxt)
        # toz yavaş değişir (fırtına saatler içinde kurulur)
        k = 1 - math.exp(-dt_game_hours * 0.45)
        self.dust += (self.target - self.dust) * k
        lo, hi = STATES[self.state][1]
        want = lo + (hi - lo) * (0.5 + 0.5 * math.sin(hour * 0.7 + self.wind_dir))
        self.wind_speed += (want - self.wind_speed) * (1 - math.exp(-dt_game_hours * 1.5))
        self.wind_dir += (self.rng.random() - 0.5) * 0.05 * dt_game_hours
        self.gust = max(0.0, self.gust - dt_real * 0.8)
        if self.rng.random() < dt_real * (0.05 + 0.3 * self.dust):
            self.gust = self.rng.uniform(0.4, 1.0)
        # kırağı: gece yarısından sabah 9'a, açık havada (bulutsuz gece daha soğuk)
        night = 1.0 if (hour < 7.5 or hour > 22.0) else max(0.0, (9.0 - hour) / 1.5) if hour < 9.0 else 0.0
        self.frost += ((night * (1.0 - self.dust)) - self.frost) * (1 - math.exp(-dt_game_hours * 0.8))

    def state_dict(self):
        return {"state": self.state, "name": NAMES[self.state], "dust": round(self.dust, 3), "tau": round(self.tau(), 2),
                "wind": round(self.wind_speed, 1), "frost": round(self.frost, 2)}

    def to_dict(self):
        return {"state": self.state, "dust": self.dust, "remaining": self.remaining, "wind_dir": self.wind_dir}

    def load(self, d):
        try:
            self.state = d.get("state", "clear")
            self.target = STATES[self.state][0]
            self.dust = float(d.get("dust", self.target))
            self.remaining = float(d.get("remaining", 10))
            self.wind_dir = float(d.get("wind_dir", 0.0))
        except Exception:
            pass
