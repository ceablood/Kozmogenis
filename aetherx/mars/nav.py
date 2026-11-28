# -*- coding: utf-8 -*-
"""
NPC NAVİGASYONU
  * Gezinme ızgarası: dünya çarpışma ızgarasından 2 m hücrelere indirgenir (hücrede engel varsa kapalı).
  * A*: 8 yönlü, köşe kesme yok, oktil sezgisel; düğüm sınırı (en çok 6000) — uzak/ulaşılmaz hedefte vazgeçer.
  * Yol düzeltme: görüş hattı açık olan ara noktalar atlanır (zikzak yerine düz yürüyüş).
  * Yerel kaçınma (npcs.py): diğer NPC'lerden ve oyuncudan ayrılma kuvveti; takılırsa yeniden yol bulur.
"""
import heapq
import math

import numpy as np

from . import world as Wd

CELL = 2.0


class NavGrid:
    def __init__(self, world):
        self.w = world
        k = int(CELL / world.grid_res)
        b = world.blocked
        n = b.shape[0] // k
        self.n = n
        self.closed = b[:n * k, :n * k].reshape(n, k, n, k).any(axis=(1, 3))
        for s in world.structures:                       # kapı hücreleri açık kalır
            i, j = self.cell(*world.door(s))
            if 0 <= i < n and 0 <= j < n:
                self.closed[i, j] = False
        self.searches = 0
        self.cache = {}                                       # (başlangıç hücresi, hedef hücresi) -> yol

    def cell(self, x, z):
        return int((x + Wd.HALF) / CELL), int((z + Wd.HALF) / CELL)

    def center(self, i, j):
        return -Wd.HALF + (i + 0.5) * CELL, -Wd.HALF + (j + 0.5) * CELL

    def free(self, i, j):
        return 0 <= i < self.n and 0 <= j < self.n and not self.closed[i, j]

    def nearest_free(self, i, j, r=4):
        if self.free(i, j):
            return i, j
        for d in range(1, r + 1):
            for a in range(-d, d + 1):
                for b in (-d, d):
                    for c in ((i + a, j + b), (i + b, j + a)):
                        if self.free(*c):
                            return c
        return None

    def astar(self, start, goal, limit=3500):
        self.searches += 1
        s = self.nearest_free(*self.cell(*start))
        g = self.nearest_free(*self.cell(*goal))
        if s is None or g is None:
            return None
        if s == g:
            return [goal]
        if self.line_free(start, goal):                       # açık arazide düz yürü (A* gerekmez)
            return [goal]
        key = (s, g)
        hit = self.cache.get(key)
        if hit is not None:
            return list(hit[:-1]) + [goal]
        openq = [(0.0, 0, s)]
        came = {s: None}
        cost = {s: 0.0}
        cnt = 0
        while openq:
            _f, _t, cur = heapq.heappop(openq)
            if cur == g:
                break
            cnt += 1
            if cnt > limit:
                return None
            ci, cj = cur
            for di, dj, w in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414),
                              (-1, -1, 1.414)):
                ni, nj = ci + di, cj + dj
                if not self.free(ni, nj):
                    continue
                if di and dj and not (self.free(ci + di, cj) and self.free(ci, cj + dj)):
                    continue                              # köşe kesme yok
                nc = cost[cur] + w
                if nc < cost.get((ni, nj), 1e9):
                    cost[(ni, nj)] = nc
                    came[(ni, nj)] = cur
                    dx, dz = abs(ni - g[0]), abs(nj - g[1])
                    h = (dx + dz) + (1.414 - 2) * min(dx, dz)
                    heapq.heappush(openq, (nc + h, cnt, (ni, nj)))
        if g not in came:
            return None
        cells = []
        c = g
        while c is not None:
            cells.append(c)
            c = came[c]
        cells.reverse()
        pts = [self.center(*c) for c in cells[1:]]
        pts[-1:] = [goal]
        out = self.smooth([start] + pts)[1:]
        if len(self.cache) > 400:
            self.cache.clear()
        self.cache[key] = out
        return out

    def line_free(self, a, b):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(2, int(d / (CELL * 0.5)))
        for k in range(1, n):
            t = k / n
            if not self.free(*self.cell(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)):
                return False
        return True

    def smooth(self, pts):
        if len(pts) < 3:
            return pts
        out = [pts[0]]
        i = 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self.line_free(pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return out
