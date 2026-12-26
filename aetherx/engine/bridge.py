# -*- coding: utf-8 -*-
"""
PYGAME ↔ GPU KÖPRÜSÜ
Oyunun bütün 2B arayüzü (menüler, HUD, paneller) pygame yüzeylerine çizilmeye devam eder. GPU kipinde:
  1) pencere OPENGL bayrağıyla açılır; mantıksal ekran 1600×900 bir pygame yüzeyidir (saydam kanallı),
  2) 3B sahne (varsa) ayrı bir RGBA8 dokuya çizilir,
  3) arayüz yüzeyi her karede dokuya yüklenir ve 3B görüntünün üstüne alfa karışımıyla bindirilir,
  4) sonuç pencereye en-boy oranı korunarak (kenar boşluklu) ölçeklenir.
Fare: pencere pikselinden mantıksal koordinata çevrilir (olaylar ve pygame.mouse.get_pos).
Yükleme maliyeti: 1600×900×4 bayt ≈ 5,8 MB/kare; yalnız değişen kare yüklenir.
"""
import numpy as np
import pygame

from ..core import log
from . import context as CTX
from .shaders import post as P

F32 = np.float32

COMPOSE_FS = r"""
in vec2 v_uv;
out vec4 f_color;
uniform sampler2D u_scene;
uniform sampler2D u_ui;
uniform float u_has_scene;
void main() {
    vec2 uv = vec2(v_uv.x, 1.0 - v_uv.y);              // pygame yüzeyi yukarıdan aşağı
    vec4 ui = texture(u_ui, uv);
    vec3 base = u_has_scene > 0.5 ? texture(u_scene, v_uv).rgb : vec3(0.0);
    f_color = vec4(mix(base, ui.rgb, ui.a), 1.0);
}
"""


class Bridge:
    def __init__(self, logical_size, ctx):
        import moderngl
        self.W, self.H = logical_size
        self.ctx = ctx
        self.ui_tex = ctx.texture((self.W, self.H), 4)
        self.ui_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.scene_tex = ctx.texture((self.W, self.H), 4)
        self.scene_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.scene_fb = ctx.framebuffer(color_attachments=[self.scene_tex])
        from .program import Program
        self.prog = Program(ctx, "compose", P.QUAD_VS, COMPOSE_FS)
        self.vbo = ctx.buffer(np.array((-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1), F32).tobytes())
        self.vao = ctx.vertex_array(self.prog.prog, [(self.vbo, "2f", "in_pos")])
        self.window = pygame.display.get_surface().get_size() if pygame.display.get_surface() else (self.W, self.H)
        self.viewport = (0, 0, self.W, self.H)
        self.has_scene = False
        self._fit()

    # ------------------------------------------------------------ pencere ve fare
    def _fit(self):
        ww, wh = self.window
        s = min(ww / self.W, wh / self.H)
        vw, vh = int(self.W * s), int(self.H * s)
        self.viewport = ((ww - vw) // 2, (wh - vh) // 2, vw, vh)

    def resize(self, w, h):
        self.window = (max(1, w), max(1, h))
        self._fit()

    def to_logical(self, pos):
        x0, y0, vw, vh = self.viewport
        x = (pos[0] - x0) * self.W / max(1, vw)
        y = (pos[1] - y0) * self.H / max(1, vh)
        return int(min(max(x, 0), self.W - 1)), int(min(max(y, 0), self.H - 1))

    def map_event(self, e):
        """Fare olaylarının konumunu mantıksal koordinata çevirir (yeni olay nesnesi)."""
        if e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP) and hasattr(e, "pos"):
            d = dict(e.dict)
            d["pos"] = self.to_logical(e.pos)
            if "rel" in d:
                x0, y0, vw, vh = self.viewport
                d["rel"] = (int(d["rel"][0] * self.W / max(1, vw)), int(d["rel"][1] * self.H / max(1, vh)))
            return pygame.event.Event(e.type, d)
        if e.type in (pygame.VIDEORESIZE, getattr(pygame, "WINDOWRESIZED", -1), getattr(pygame, "WINDOWSIZECHANGED", -1)):
            sz = getattr(e, "size", None) or (getattr(e, "x", 0), getattr(e, "y", 0))
            if sz and sz[0] > 0:
                self.resize(*sz)
        return e

    def mouse_pos(self):
        return self.to_logical(_REAL_GET_POS())

    # ------------------------------------------------------------ kare
    def scene_target(self):
        """3B çizicinin hedefi: (çerçeve tamponu, boyut)."""
        self.has_scene = True
        return self.scene_fb, (self.W, self.H)

    def present(self, ui_surface):
        ctx = self.ctx
        data = pygame.image.tobytes(ui_surface, "RGBA")
        self.ui_tex.write(data)
        ctx.screen.use()
        ctx.viewport = (0, 0, *self.window)
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        ctx.viewport = self.viewport
        ctx.disable(ctx.DEPTH_TEST)
        ctx.disable(ctx.BLEND)
        self.scene_tex.use(0)
        self.ui_tex.use(1)
        self.prog.set("u_scene", 0)
        self.prog.set("u_ui", 1)
        self.prog.set("u_has_scene", 1.0 if self.has_scene else 0.0)
        self.vao.render()
        pygame.display.flip()
        self.has_scene = False

    def release(self):
        for o in (self.vao, self.vbo, self.scene_fb, self.scene_tex, self.ui_tex):
            o.release()
        self.prog.release()


_REAL_GET_POS = pygame.mouse.get_pos


def open_window(logical, caption, hidden=False):
    """GPU penceresini açar; başarısızsa None (çağıran yazılım kipine döner)."""
    if not CTX.available():
        return None
    try:
        info = pygame.display.get_desktop_sizes()[0] if hasattr(pygame.display, "get_desktop_sizes") else logical
        s = min(1.0, info[0] * 0.92 / logical[0], info[1] * 0.88 / logical[1])
        size = (int(logical[0] * s), int(logical[1] * s))
        for attr, val in ((pygame.GL_CONTEXT_MAJOR_VERSION, 3), (pygame.GL_CONTEXT_MINOR_VERSION, 3),
                          (pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)):
            pygame.display.gl_set_attribute(attr, val)
        try:
            pygame.display.gl_set_attribute(pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG, 1)     # macOS
        except Exception:
            pass
        flags = pygame.OPENGL | pygame.DOUBLEBUF | pygame.RESIZABLE | (pygame.HIDDEN if hidden else 0)
        try:
            pygame.display.set_mode(size, flags, vsync=1)
        except Exception:                                  # bazı sürücülerde OpenGL için vsync yok
            pygame.display.set_mode(size, flags)
        pygame.display.set_caption(caption)
        g = CTX.create_window_context()
        if g is None:
            raise RuntimeError("bağlam açılamadı")
        br = Bridge(logical, g.ctx)
        br.resize(*size)
        pygame.mouse.get_pos = br.mouse_pos               # bütün oyun mantıksal fare koordinatı görür
        log.info("gpu", f"GPU penceresi {size[0]}×{size[1]} · {g.caps.describe()}")
        return br
    except Exception as ex:
        log.warn("gpu", f"GPU penceresi açılamadı, yazılım çiziciye dönülüyor: {ex}")
        try:
            pygame.mouse.get_pos = _REAL_GET_POS
            pygame.display.quit()                          # OpenGL penceresi ve 3.3 ayarları yazılım penceresine taşınmasın
            pygame.display.init()
        except Exception:
            pass
        return None
