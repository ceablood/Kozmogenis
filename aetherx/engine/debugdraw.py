# -*- coding: utf-8 -*-
"""
HATA AYIKLAMA ÇİZİMİ
Kare başına biriktirilen çizgiler (dünya uzayında), tek çağrıyla çizilir; derinlik testli ya da üstte.
Yardımcılar: çizgi, ok, eksen, sınır kutusu, küre (3 halka), görüş konisi, ızgara, yol (NPC A*), metin yerine
işaretçi. F9 ile açılan "motor görünümü"nde kullanılır: ayıklanan nesneler, gölge kademeleri, NPC yolları.
"""
import math

import numpy as np

from . import glmath as M
from .program import Program

F32 = np.float32

VS = r"""
#include "frame"
in vec3 in_pos;
in vec4 in_col;
out vec4 v_col;
void main() { v_col = in_col; gl_Position = u_view_proj * vec4(in_pos, 1.0); }
"""
FS = r"""
in vec4 v_col;
out vec4 f_color;
void main() { f_color = v_col; }
"""


class DebugDraw:
    def __init__(self, ctx, cap=40000):
        self.ctx = ctx
        self.cap = cap
        self.prog = Program(ctx, "debug", VS, FS)
        self.buf = ctx.buffer(reserve=cap * 2 * 7 * 4)
        self.vao = ctx.vertex_array(self.prog.prog, [(self.buf, "3f 4f", "in_pos", "in_col")])
        self.lines = []
        self.enabled = False

    def line(self, a, b, col=(1, 1, 0, 1)):
        if self.enabled and len(self.lines) < self.cap:
            self.lines.append((tuple(a), tuple(b), col))

    def arrow(self, a, b, col=(0, 1, 1, 1), head=0.3):
        a, b = np.asarray(a, F32), np.asarray(b, F32)
        self.line(a, b, col)
        d = M.normalize(b - a)
        side = M.normalize(np.cross(d, (0, 1, 0))) if abs(d[1]) < 0.95 else np.array((1, 0, 0), F32)
        self.line(b, b - d * head + side * head * 0.5, col)
        self.line(b, b - d * head - side * head * 0.5, col)

    def axes(self, m, s=1.0):
        o = m[:3, 3]
        for i, c in enumerate(((1, 0, 0, 1), (0, 1, 0, 1), (0, 0.4, 1, 1))):
            self.line(o, o + m[:3, i] * s, c)

    def box(self, aabb, col=(0.2, 1, 0.3, 1)):
        c = aabb.corners()
        for i, j in ((0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)):
            self.line(c[i], c[j], col)

    def sphere(self, c, r, col=(1, 0.6, 0.2, 1), seg=24):
        c = np.asarray(c, F32)
        for ax in range(3):
            prev = None
            for k in range(seg + 1):
                a = math.tau * k / seg
                v = [0.0, 0.0, 0.0]
                v[(ax + 1) % 3] = math.cos(a) * r
                v[(ax + 2) % 3] = math.sin(a) * r
                p = c + np.array(v, F32)
                if prev is not None:
                    self.line(prev, p, col)
                prev = p

    def frustum(self, inv_vp, col=(1, 1, 1, 1)):
        ndc = [(x, y, z) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
        c = M.transform_points(inv_vp, ndc)
        for i, j in ((0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)):
            self.line(c[i], c[j], col)

    def grid(self, center, size=20, step=1.0, y=0.0, col=(0.4, 0.4, 0.5, 0.6)):
        cx, cz = center
        n = int(size / step)
        for k in range(-n, n + 1):
            self.line((cx + k * step, y, cz - size), (cx + k * step, y, cz + size), col)
            self.line((cx - size, y, cz + k * step), (cx + size, y, cz + k * step), col)

    def path(self, pts, y_fn, col=(0.3, 0.9, 1, 1), lift=0.15):
        prev = None
        for x, z in pts:
            p = (x, y_fn(x, z) + lift, z)
            if prev is not None:
                self.line(prev, p, col)
            prev = p

    def flush(self, renderer, on_top=False):
        if not self.lines:
            return
        data = np.empty((len(self.lines) * 2, 7), F32)
        for i, (a, b, c) in enumerate(self.lines):
            data[2 * i, :3], data[2 * i, 3:] = a, c
            data[2 * i + 1, :3], data[2 * i + 1, 3:] = b, c
        self.buf.write(data.tobytes())
        renderer.set_frame(self.prog)
        ctx = self.ctx
        if on_top:
            ctx.disable(ctx.DEPTH_TEST)
        ctx.enable(ctx.BLEND)
        ctx.blend_func = ctx.SRC_ALPHA, ctx.ONE_MINUS_SRC_ALPHA
        import moderngl
        self.vao.render(moderngl.LINES, vertices=len(data))
        ctx.disable(ctx.BLEND)
        ctx.enable(ctx.DEPTH_TEST)
        self.lines.clear()

    def release(self):
        self.vao.release()
        self.buf.release()
        self.prog.release()
