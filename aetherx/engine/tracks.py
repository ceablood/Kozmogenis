# -*- coding: utf-8 -*-
"""
AYRINTILI İZ HARİTASI — ayak izleri ve tekerlek izleri (oyuncunun çevresinde 3 cm çözünürlük)
Gerçek dayanak:
  * Mars regoliti ince tozla örtülüdür; Apollo'daki Ay izleri gibi, basılan toz sıkışır ve kenarlarında hafif kabarır.
    Spirit/Opportunity/Curiosity tekerlek izleri sıkışmış toprağın daha düzgün (ışığı daha "parlak" yansıtan) ve
    altındaki koyu malzemeyi açığa çıkaran şeritler olduğunu gösterdi; izler aylarca kalır, toz fırtınalarıyla silinir.
Uygulama:
  * Kayan pencere: oyuncu merkezli SIZE×SIZE doku (R: çöküntü derinliği, G: bozulma/koyulaşma), hücre CELL m.
    Oyuncu merkezden RECENTER m uzaklaşınca dizi tam hücre sayısı kadar kaydırılır (np.roll) ve yeni giren şerit
    temizlenir. Pencere dışında kalan ayrıntı kaybolur; uzun ömürlü kaba iz arazi maskesinde (terrain.paint_track)
    zaten tutulur — iki çözünürlük birlikte çalışır.
  * Bot izi: topuk ve burun elipsleri + enine diş çizgileri (yönlü, sol/sağ ayna); derinlik kenarda yumuşak.
  * Tekerlek izi: önceki ve şimdiki konum arasında şerit; enine "V" diş deseni (tekerlek dönüşüyle uyumlu).
  * GPU'ya yalnız değişen dikdörtgen yazılır (texture.write viewport).
  * Arazi gölgelendiricisi: R'nin eğiminden normal sapması (izin duvarları güneşle gölge yapar), G ile albedo koyulaşır
    ve pürüzlülük biraz azalır (sıkışmış yüzey).
  * Toz fırtınası izleri yavaşça doldurur (decay ∝ toz).
"""
import math

import numpy as np

F32 = np.float32


class TrackDetail:
    SIZE = 1024
    CELL = 0.03                 # m / hücre → 30,7 m pencere
    RECENTER = 7.0

    def __init__(self, ctx=None):
        self.ctx = ctx
        n = self.SIZE
        self.depth = np.zeros((n, n), F32)
        self.dirt = np.zeros((n, n), F32)
        self.cx = self.cz = 0.0
        self.x0 = self.z0 = -n * self.CELL / 2
        self.tex = None
        if ctx is not None:
            import moderngl
            self.tex = ctx.texture((n, n), 2, dtype="f1")
            self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.tex.repeat_x = self.tex.repeat_y = False
            self.tex.write(self._pack(slice(None), slice(None)))
        self.dirty = None               # (i0, j0, i1, j1)
        self.full_dirty = False
        self._decay_t = 0.0
        self.stamps = 0

    @property
    def extent(self):
        return self.SIZE * self.CELL

    def uniform(self):
        """Arazi gölgelendiricisi için (x0, z0, 1/genişlik, açık)."""
        return (float(self.x0), float(self.z0), 1.0 / self.extent, 1.0)

    # ------------------------------------------------------------ pencere
    def recenter(self, x, z):
        if abs(x - self.cx) < self.RECENTER and abs(z - self.cz) < self.RECENTER:
            return False
        di = int(round((x - self.cx) / self.CELL))
        dj = int(round((z - self.cz) / self.CELL))
        n = self.SIZE
        for arr in (self.depth, self.dirt):
            if abs(di) >= n or abs(dj) >= n:
                arr[:] = 0
                continue
            arr[:] = np.roll(arr, (-dj, -di), axis=(0, 1))
            if di > 0:
                arr[:, n - di:] = 0
            elif di < 0:
                arr[:, :-di] = 0
            if dj > 0:
                arr[n - dj:, :] = 0
            elif dj < 0:
                arr[:-dj, :] = 0
        self.cx += di * self.CELL
        self.cz += dj * self.CELL
        self.x0 = self.cx - n * self.CELL / 2
        self.z0 = self.cz - n * self.CELL / 2
        self.full_dirty = True
        return True

    def _mark(self, i0, j0, i1, j1):
        if self.dirty is None:
            self.dirty = [i0, j0, i1, j1]
        else:
            d = self.dirty
            d[0], d[1], d[2], d[3] = min(d[0], i0), min(d[1], j0), max(d[2], i1), max(d[3], j1)

    def _window(self, x, z, r):
        """Dünya (x, z) çevresindeki r metrelik kutunun dizi dilimi ve hücre merkezlerinin dünya koordinatları."""
        n = self.SIZE
        i0 = int((x - r - self.x0) / self.CELL)
        i1 = int((x + r - self.x0) / self.CELL) + 2
        j0 = int((z - r - self.z0) / self.CELL)
        j1 = int((z + r - self.z0) / self.CELL) + 2
        i0, j0, i1, j1 = max(0, i0), max(0, j0), min(n, i1), min(n, j1)
        if i0 >= i1 or j0 >= j1:
            return None
        xs = self.x0 + (np.arange(i0, i1, dtype=F32) + 0.5) * self.CELL
        zs = self.z0 + (np.arange(j0, j1, dtype=F32) + 0.5) * self.CELL
        X, Z = np.meshgrid(xs, zs)
        return (i0, j0, i1, j1), X, Z

    # ------------------------------------------------------------ damgalar
    def boot(self, x, z, heading, left, depth=1.0):
        """Bot izi: ileri yön (sin h, cos h); ~30×12 cm; sol/sağ ayna."""
        w = self._window(x, z, 0.22)
        if w is None:
            return
        (i0, j0, i1, j1), X, Z = w
        fx, fz = math.sin(heading), math.cos(heading)
        rx, rz = fz, -fx
        dx, dz = X - x, Z - z
        u = dx * fx + dz * fz                          # ileri (m)
        v = (dx * rx + dz * rz) * (-1.0 if left else 1.0)
        # topuk elipsi (arka) + burun elipsi (ön, biraz içe dönük)
        heel = ((u + 0.085) / 0.055) ** 2 + (v / 0.045) ** 2
        toe = ((u - 0.06) / 0.085) ** 2 + ((v - 0.008) / 0.055) ** 2
        sd = np.minimum(heel, toe)
        inside = np.clip((1.15 - sd) / 0.35, 0.0, 1.0)
        tread = 0.7 + 0.3 * (np.sin(u * 2 * math.pi / 0.06) > 0.0)       # enine dişler (6 cm: hücre 3 cm, örtüşme yok)
        rim = np.clip(1.0 - np.abs(sd - 1.25) / 0.25, 0.0, 1.0) * 0.25  # kenarda hafif kabarma (negatif çöküntü)
        d = inside * tread * depth - rim * depth
        sl = (slice(j0, j1), slice(i0, i1))
        self.depth[sl] = np.clip(np.maximum(self.depth[sl], d) + np.minimum(d, 0.0) * 0.3, -0.3, 1.0)
        self.dirt[sl] = np.maximum(self.dirt[sl], inside * 0.6)
        self._mark(i0, j0, i1, j1)
        self.stamps += 1

    def wheel(self, x0, z0, x1, z1, width=0.4, depth=0.8, phase=0.0):
        """Tekerlek şeridi: (x0,z0)→(x1,z1); enine V diş deseni."""
        L = math.hypot(x1 - x0, z1 - z0)
        if L < 1e-4:
            return
        mx, mz = (x0 + x1) / 2, (z0 + z1) / 2
        w = self._window(mx, mz, L / 2 + width)
        if w is None:
            return
        (i0, j0, i1, j1), X, Z = w
        fx, fz = (x1 - x0) / L, (z1 - z0) / L
        dx, dz = X - x0, Z - z0
        u = dx * fx + dz * fz
        v = dx * fz - dz * fx
        along = np.clip(np.minimum(u, L - u) / 0.02 + 0.5, 0.0, 1.0)
        across = np.clip((width / 2 - np.abs(v)) / 0.03, 0.0, 1.0)
        m = along * across
        chevron = 0.8 + 0.2 * (np.sin((u + np.abs(v) * 0.8 + phase) * 2 * math.pi / 0.09) > 0.0)
        rim = np.clip(1.0 - np.abs(np.abs(v) - width / 2 - 0.03) / 0.03, 0.0, 1.0) * along * 0.3
        d = m * chevron * depth - rim * depth
        sl = (slice(j0, j1), slice(i0, i1))
        self.depth[sl] = np.clip(np.maximum(self.depth[sl], d) + np.minimum(d, 0.0) * 0.3, -0.3, 1.0)
        self.dirt[sl] = np.maximum(self.dirt[sl], m * 0.8)
        self._mark(i0, j0, i1, j1)
        self.stamps += 1

    # ------------------------------------------------------------ zaman
    def weather(self, dt, dust):
        """Toz fırtınası izleri doldurur: fırtına yoğunluğu 0,45 üstünde iken üstel sönüm."""
        if dust <= 0.45:
            return
        self._decay_t += dt
        if self._decay_t < 2.0:
            return
        k = math.exp(-self._decay_t * (dust - 0.45) * 0.02)
        self._decay_t = 0.0
        self.depth *= k
        self.dirt *= k
        self.full_dirty = True

    def erode(self, dt, rate):
        """Saltasyon (saltation.py): rüzgârla taşınan kum izleri doldurur — e^(−rate·dt), toplu uygulanır."""
        if rate <= 0.0:
            return
        self._erode_acc = getattr(self, "_erode_acc", 0.0) + rate * dt
        if self._erode_acc < 0.02:                     # 1024² dizi: küçük adımları biriktir
            return
        k = math.exp(-self._erode_acc)
        self._erode_acc = 0.0
        self.depth *= k
        self.dirt *= k
        self.full_dirty = True

    def sample(self, x, z):
        """(derinlik, bozulma) — test ve hata ayıklama için."""
        i = int((x - self.x0) / self.CELL)
        j = int((z - self.z0) / self.CELL)
        if 0 <= i < self.SIZE and 0 <= j < self.SIZE:
            return float(self.depth[j, i]), float(self.dirt[j, i])
        return 0.0, 0.0

    def flush(self):
        if self.tex is None:
            self.dirty = None
            self.full_dirty = False
            return
        if self.full_dirty:
            self.tex.write(self._pack(slice(None), slice(None)))
        elif self.dirty is not None:
            i0, j0, i1, j1 = self.dirty
            self.tex.write(self._pack(slice(j0, j1), slice(i0, i1)), viewport=(i0, j0, i1 - i0, j1 - j0))
        self.dirty = None
        self.full_dirty = False

    def _pack(self, sj, si):
        d = np.clip(self.depth[sj, si] * 0.5 + 0.5, 0, 1)        # −1..1 → 0..1 (kabarma negatif)
        g = np.clip(self.dirt[sj, si], 0, 1)
        return np.ascontiguousarray((np.stack((d, g), -1) * 255).astype(np.uint8)).tobytes()

    def release(self):
        if self.tex is not None:
            self.tex.release()
