# -*- coding: utf-8 -*-
"""
OPENGL BAĞLAMI
  * Pencere bağlamı: pygame OPENGL penceresi açıldıktan sonra moderngl.create_context().
  * Başsız bağlam: testler ve ekran görüntüsü için EGL (sürücü yoksa Mesa llvmpipe yazılım GPU'su).
  * Yetenek denetimi: en az OpenGL 3.3 çekirdek; doku boyutu, örnekleme (MSAA), kayan nokta çerçeve tamponu.
  * Herhangi bir adım başarısız olursa `available()` False döner ve oyun yazılım çizicisine düşer — hata günlüğe
    yazılır, oyun çökmez.
"""
import os
import sys

from ..core import log

WEB = sys.platform == "emscripten"
MIN_VERSION = 330


class Caps:
    def __init__(self, ctx):
        info = ctx.info
        self.renderer = info.get("GL_RENDERER", "?")
        self.vendor = info.get("GL_VENDOR", "?")
        self.version_str = info.get("GL_VERSION", "?")
        self.version = ctx.version_code
        self.max_texture = int(info.get("GL_MAX_TEXTURE_SIZE", 4096))
        self.max_samples = int(info.get("GL_MAX_SAMPLES", 0))
        self.max_aniso = float(info.get("GL_MAX_TEXTURE_MAX_ANISOTROPY", 1.0) or 1.0)
        self.software = any(s in self.renderer.lower() for s in ("llvmpipe", "softpipe", "swrast", "software"))
        # 16 bit kayan nokta çerçeve tamponu: HDR için gerekli; 3.3 çekirdekte zorunlu, yine de denenir
        self.float_fbo = True
        try:
            t = ctx.texture((4, 4), 4, dtype="f2")
            f = ctx.framebuffer(color_attachments=[t])
            f.release()
            t.release()
        except Exception:
            self.float_fbo = False

    def describe(self):
        return (f"{self.renderer} · OpenGL {self.version_str} · en büyük doku {self.max_texture}"
                + (" · yazılım GPU" if self.software else ""))


class GL:
    """Tek bağlam sarmalayıcısı. `GL.get()` ile paylaşılır."""
    _inst = None

    def __init__(self, ctx, kind):
        self.ctx = ctx
        self.kind = kind                    # "window" | "standalone"
        self.caps = Caps(ctx)
        log.info("gpu", f"bağlam hazır ({kind}): {self.caps.describe()}")

    @classmethod
    def get(cls):
        return cls._inst

    @classmethod
    def release(cls):
        if cls._inst is not None:
            try:
                cls._inst.ctx.release()
            except Exception:
                pass
        cls._inst = None


def _check(ctx, kind):
    if ctx.version_code < MIN_VERSION:
        raise RuntimeError(f"OpenGL {ctx.version_code} < {MIN_VERSION}")
    return GL(ctx, kind)


def create_window_context():
    """pygame OPENGL penceresi açıkken çağrılır."""
    if WEB or os.environ.get("AETHERX_NO_GPU"):
        return None
    try:
        import moderngl
    except Exception as ex:
        log.warn("gpu", f"moderngl yok: {ex}")
        return None
    last = None
    # Linux'ta bazı dağıtımlarda yalnız libGL.so.1 bulunur (geliştirici paketi yoksa libGL.so yoktur)
    for kw in ({}, {"libgl": "libGL.so.1"}, {"libgl": "libGL.so.1", "libx11": "libX11.so.6"}):
        try:
            g = _check(moderngl.create_context(require=MIN_VERSION, **kw), "window")
            GL._inst = g
            return g
        except Exception as ex:
            last = ex
            if not kw and sys.platform != "linux":
                break
    log.warn("gpu", f"pencere bağlamı açılamadı: {last}")
    return None


def create_standalone_context():
    if WEB or os.environ.get("AETHERX_NO_GPU"):
        return None
    try:
        import moderngl
    except Exception as ex:
        log.warn("gpu", f"moderngl yok: {ex}")
        return None
    for backend in ("egl", None):
        try:
            ctx = (moderngl.create_standalone_context(require=MIN_VERSION, backend=backend) if backend
                   else moderngl.create_standalone_context(require=MIN_VERSION))
            g = _check(ctx, "standalone")
            GL._inst = g
            return g
        except Exception as ex:
            log.warn("gpu", f"başsız bağlam ({backend or 'varsayılan'}) açılamadı: {ex}")
    return None


def available():
    """moderngl kurulu mu ve tarayıcıda değil miyiz (bağlam açmadan hızlı denetim)."""
    if WEB or os.environ.get("AETHERX_NO_GPU"):
        return False
    try:
        import moderngl  # noqa: F401
        return True
    except Exception:
        return False
