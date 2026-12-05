# -*- coding: utf-8 -*-
"""
GPU MOTORU KIYASLAMA ARACI (benchmark)
Amaç: "hızlı mı?" sorusuna ölçüyle cevap vermek — aynı kamera yolu, aynı saat ve hava, aynı çözünürlükte tekrarlanabilir
ölçüm. Sonuçlar ekran kartına/sürücüye bağlıdır; rapor GL_RENDERER bilgisini de yazar (ör. llvmpipe = yazılım
OpenGL, gerçek ekran kartından çok yavaştır).

Kullanım (pencere açmadan, EGL ile):
    python -m aetherx.engine.benchmark --quality high --size 1280x720 --frames 240 --out sonuc.json
Oyun içinden: konsol (F10) → `bench [kare]` (açık sahnede kısa ölçüm).

Senaryolar (her biri kendi kamera yolunda):
  gunduz      — koloni üstünde öğle (10:00), açık hava
  gun_batimi  — alçak güneş, uzun gölgeler, ışık hüzmeleri (18:20)
  gece        — fenerler, yapı lambaları, yıldızlar (22:30)
  firtina     — bölgesel toz fırtınası (toz 0,8), parçacık perdesi
Ölçülenler: kare süresi (CPU duvar saati, ctx.finish ile GPU tamamlanması dahil), geçiş başına işlemci süresi,
destekleniyorsa GPU zaman sorguları; çizim çağrısı ve üçgen sayısı. İstatistik: ortalama, medyan, p95, p99,
"%1 en düşük FPS" (en yavaş %1 karelerin ortalamasından), en kötü kare.
"""
import argparse
import json
import math
import os
import platform
import sys
import time

import numpy as np

F32 = np.float32

SCENARIOS = {
    "gunduz": {"hour": 10.0, "dust": 0.12, "weather": "clear",
               "path": [((60.0, 30.0, -80.0), (0.0, 3.0, -20.0)), ((10.0, 14.0, -40.0), (0.0, 2.0, 0.0)),
                        ((-30.0, 8.0, 0.0), (0.0, 2.0, 10.0)), ((-10.0, 3.0, 25.0), (10.0, 1.5, 5.0))]},
    "gun_batimi": {"hour": 18.3, "dust": 0.25, "weather": "hazy",
                   "path": [((-40.0, 6.0, 30.0), (20.0, 4.0, 0.0)), ((0.0, 4.0, 20.0), (40.0, 6.0, -10.0)),
                            ((25.0, 3.0, 5.0), (60.0, 5.0, -5.0))]},
    "gece": {"hour": 22.5, "dust": 0.1, "weather": "clear",
             "path": [((5.0, 2.0, 15.0), (0.0, 1.5, 0.0)), ((-15.0, 3.0, 5.0), (0.0, 2.0, -10.0)),
                      ((-5.0, 6.0, -25.0), (10.0, 1.0, 0.0))]},
    "firtina": {"hour": 13.0, "dust": 0.8, "weather": "regional",
                "path": [((20.0, 5.0, 20.0), (0.0, 2.0, 0.0)), ((-20.0, 4.0, 10.0), (0.0, 3.0, -15.0)),
                         ((-10.0, 10.0, -30.0), (15.0, 1.0, 0.0))]},
}


class HeadlessExplore:
    """MarsView'in okuduğu kadar keşif ekranı (oyun döngüsü olmadan)."""

    def __init__(self):
        import types
        from ..mars.ascent import Ascent
        from ..mars.player import Player
        from ..mars.render import Camera as SoftCam
        from ..mars.rover import Rover
        from ..mars.world import World
        self.world = World()
        self.player = Player(self.world, 3.0, 9.0, math.pi)
        self.rover = Rover(self.world, 7.0, 9.5, -math.pi / 2)
        self.ascent = Ascent()
        self.st = {"flyover_done": True}
        self.modules = {}
        self.r = types.SimpleNamespace(cam=SoftCam())
        self.r.cam.snap(3.0, 0.0, 9.0)
        self._hour = 10.0
        self._sol = 140
        self.dust_level = 0.12
        self.weather = None

    def hour(self):
        return self._hour

    def sol(self):
        return self._sol


def percentile(xs, q):
    if not xs:
        return 0.0
    return float(np.percentile(np.asarray(xs, np.float64), q))


def summarize(frames_ms):
    """Kare sürelerinden özet (ms ve FPS)."""
    xs = [x for x in frames_ms if x > 0]
    if not xs:
        return {"frames": 0}
    a = np.asarray(xs, np.float64)
    worst = np.sort(a)[::-1]
    k = max(1, int(math.ceil(len(a) * 0.01)))
    low1 = 1000.0 / float(worst[:k].mean())
    return {"frames": len(a), "mean_ms": float(a.mean()), "median_ms": percentile(xs, 50), "p95_ms": percentile(xs, 95),
            "p99_ms": percentile(xs, 99), "worst_ms": float(a.max()), "fps_mean": 1000.0 / float(a.mean()),
            "fps_1pct_low": low1, "stdev_ms": float(a.std())}


class Benchmark:
    def __init__(self, view, fb, size):
        self.v, self.fb, self.size = view, fb, size

    def _set_scenario(self, sc):
        ex = self.v.ex
        if hasattr(ex, "_hour"):
            ex._hour = sc["hour"]
            ex.dust_level = sc["dust"]
        else:                                                    # gerçek oyunda saati değiştirmeyiz: gök saati sabitlenir
            self.v.hour_override = sc["hour"]
        wt = getattr(ex, "weather", None)
        if wt is not None and hasattr(wt, "force"):
            wt.force(sc["weather"])

    def run(self, name, frames=240, warmup=20, dt=1.0 / 60.0):
        from .cinematic import CameraPath
        sc = SCENARIOS[name]
        v = self.v
        ctx = v.ctx
        old_override = v.hour_override
        self._set_scenario(sc)
        path = CameraPath(sc["path"], frames * dt)
        frame_ms, cpu = [], {"gölge": [], "sahne": [], "son işlem": []}
        gpu = {}
        draws, tris = [], []
        prof_was = v.profiling
        v.set_profiling(True) if hasattr(v, "set_profiling") else None
        try:
            for i in range(warmup + frames):
                v.sync(dt)
                pos, look = path.update(dt if i >= warmup else 0.0)
                gy = float(v.terrain.height(pos[0], pos[2]))
                v.cam.pos = np.array((pos[0], max(pos[1], gy + 1.2), pos[2]), F32)
                v.cam.target = np.asarray(look, F32)
                t0 = time.perf_counter()
                v.render(self.fb, self.size)
                ctx.finish()
                t1 = time.perf_counter()
                if i < warmup:
                    continue
                frame_ms.append((t1 - t0) * 1000.0)
                st = v.r.stats or {}
                cpu["gölge"].append(st.get("ms_shadow", 0.0))
                cpu["sahne"].append(st.get("ms_scene", 0.0))
                cpu["son işlem"].append(st.get("ms_post", 0.0))
                draws.append(st.get("draw_calls", 0))
                tris.append(st.get("triangles", 0))
            rep = v.prof.report() if getattr(v, "prof", None) is not None else {}
            for k, val in rep.items():
                if k.startswith("gpu_"):
                    gpu[k[4:]] = float(val)
        finally:
            v.hour_override = old_override
            if hasattr(v, "set_profiling"):
                v.set_profiling(prof_was)
            wt = getattr(v.ex, "weather", None)
            if wt is not None:
                wt.forced = None
        out = summarize(frame_ms)
        out.update(scenario=name, cpu_pass_ms={k: float(np.mean(x)) if x else 0.0 for k, x in cpu.items()},
                   gpu_pass_ms=gpu, draw_calls=float(np.mean(draws)) if draws else 0.0,
                   triangles=float(np.mean(tris)) if tris else 0.0, resolution=list(v.r.size or self.size))
        return out


def system_info(ctx):
    info = {}
    try:
        info = {k: str(ctx.info.get(k, "")) for k in ("GL_RENDERER", "GL_VENDOR", "GL_VERSION")}
    except Exception:
        pass
    info.update(python=sys.version.split()[0], platform=platform.platform())
    r = info.get("GL_RENDERER", "").lower()
    info["software_gl"] = any(w in r for w in ("llvmpipe", "softpipe", "swrast", "software"))
    return info


def format_report(results, info):
    ls = [f"Ekran kartı: {info.get('GL_RENDERER', '?')} ({info.get('GL_VERSION', '?')})"]
    if info.get("software_gl"):
        ls.append("UYARI: yazılım OpenGL (ekran kartı yok) — sonuçlar gerçek donanımı temsil etmez.")
    ls.append(f"{'senaryo':12s} {'ort. FPS':>9s} {'%1 düşük':>9s} {'medyan':>8s} {'p95':>8s} {'en kötü':>8s} "
              f"{'çağrı':>6s} {'üçgen':>9s}")
    for r in results:
        if not r.get("frames"):
            continue
        ls.append(f"{r['scenario']:12s} {r['fps_mean']:9.1f} {r['fps_1pct_low']:9.1f} {r['median_ms']:7.1f}ms "
                  f"{r['p95_ms']:7.1f}ms {r['worst_ms']:7.1f}ms {r['draw_calls']:6.0f} {r['triangles']:9.0f}")
        cp = r["cpu_pass_ms"]
        line = "             işlemci: " + " · ".join(f"{k} {v:.1f} ms" for k, v in cp.items())
        if r.get("gpu_pass_ms"):
            line += " | ekran kartı: " + " · ".join(f"{k} {v:.1f} ms" for k, v in r["gpu_pass_ms"].items())
        ls.append(line)
    return "\n".join(ls)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kozmogenis GPU motoru kıyaslama aracı")
    ap.add_argument("--quality", default="high", choices=("low", "medium", "high", "ultra"))
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--frames", type=int, default=240)
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--out", default=None, help="JSON çıktı dosyası")
    a = ap.parse_args(argv)
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    w, h = (int(x) for x in a.size.lower().split("x"))
    from . import context
    from .marsview import MarsView
    g = context.create_standalone_context()
    if g is None:
        print("OpenGL 3.3 bağlamı kurulamadı (EGL/sürücü yok).")
        return 2
    ctx = g.ctx
    ex = HeadlessExplore()
    t0 = time.perf_counter()
    v = MarsView(ctx, ex, a.quality)
    build_s = time.perf_counter() - t0
    out_tex = ctx.texture((w, h), 4)
    fb = ctx.framebuffer(color_attachments=[out_tex])
    bench = Benchmark(v, fb, (w, h))
    results = [bench.run(n, a.frames) for n in a.scenarios.split(",") if n in SCENARIOS]
    info = system_info(ctx)
    info.update(quality=a.quality, size=[w, h], scene_build_s=round(build_s, 2))
    print(format_report(results, info))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"system": info, "results": results}, f, ensure_ascii=False, indent=2)
        print(f"JSON yazıldı: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
