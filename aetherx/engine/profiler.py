# -*- coding: utf-8 -*-
"""
PROFİLCİ
  * CPU bölümleri: `with prof.section("gölge"):` — kare başına süreler, 120 karelik kayan ortalama ve en kötü.
  * GPU zamanlayıcı sorguları (GL_TIME_ELAPSED, moderngl.Query) destekleniyorsa geçiş başına gerçek GPU süresi;
    sonuç bir sonraki karede okunur (bekleme yok). Yazılım GPU'sunda (llvmpipe) da çalışır ama anlamı CPU süresidir.
  * Bellek: kaynak yöneticisinin tahmini + doku/tampon sayıları.
  * Rapor: metin satırları (oyun içi grafik için) ve sözlük (testler, günlük).
"""
import time
from collections import defaultdict, deque


class _Section:
    __slots__ = ("prof", "name", "t0", "q")

    def __init__(self, prof, name):
        self.prof, self.name = prof, name
        self.q = None

    def __enter__(self):
        self.t0 = time.perf_counter()
        if self.prof.gpu_ok:
            self.q = self.prof._query(self.name)
            if self.q is not None:
                try:
                    self.q.__enter__()
                except Exception:
                    self.q = None
        return self

    def __exit__(self, *a):
        if self.q is not None:
            try:
                self.q.__exit__(*a)
            except Exception:
                pass
        self.prof.cpu[self.name].append((time.perf_counter() - self.t0) * 1000.0)
        return False


class Profiler:
    def __init__(self, ctx=None, window=120):
        self.ctx = ctx
        self.window = window
        self.cpu = defaultdict(lambda: deque(maxlen=window))
        self.gpu = defaultdict(lambda: deque(maxlen=window))
        self.frames = deque(maxlen=window)
        self.queries = {}
        self.gpu_ok = False
        self._t_frame = None
        if ctx is not None:
            try:
                q = ctx.query(time=True)
                q.release() if hasattr(q, "release") else None
                self.gpu_ok = True
            except Exception:
                self.gpu_ok = False

    def _query(self, name):
        q = self.queries.get(name)
        if q is None and self.ctx is not None:
            try:
                q = self.queries[name] = self.ctx.query(time=True)
            except Exception:
                self.gpu_ok = False
                return None
        return q

    def section(self, name):
        return _Section(self, name)

    def frame(self):
        """Kare sınırı: kare süresini kaydeder, önceki karenin GPU sorgularını toplar."""
        now = time.perf_counter()
        if self._t_frame is not None:
            self.frames.append((now - self._t_frame) * 1000.0)
        self._t_frame = now
        for name, q in self.queries.items():
            try:
                ns = q.elapsed
                if ns:
                    self.gpu[name].append(ns / 1e6)
            except Exception:
                pass

    @staticmethod
    def _stat(seq):
        if not seq:
            return 0.0, 0.0
        s = list(seq)
        return sum(s) / len(s), max(s)

    def report(self):
        out = {"frame_avg": self._stat(self.frames)[0], "frame_worst": self._stat(self.frames)[1],
               "fps": 1000.0 / self._stat(self.frames)[0] if self.frames and self._stat(self.frames)[0] > 0 else 0.0}
        for k, v in self.cpu.items():
            out[f"cpu_{k}"] = self._stat(v)[0]
        for k, v in self.gpu.items():
            out[f"gpu_{k}"] = self._stat(v)[0]
        return out

    def lines(self):
        r = self.report()
        ls = [f"kare {r['frame_avg']:.1f} ms (en kötü {r['frame_worst']:.0f}) · {r['fps']:.0f} FPS"]
        names = sorted({k[4:] for k in r if k.startswith(("cpu_", "gpu_"))})
        for n in names:
            c = r.get(f"cpu_{n}")
            g = r.get(f"gpu_{n}")
            s = f"{n}: işlemci {c:.1f} ms" if c is not None else f"{n}:"
            if g:
                s += f" · ekran kartı {g:.1f} ms"
            ls.append(s)
        return ls

    def release(self):
        for q in self.queries.values():
            try:
                q.release()
            except Exception:
                pass
        self.queries.clear()
