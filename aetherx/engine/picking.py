# -*- coding: utf-8 -*-
"""
GPU NESNE SEÇİMİ (picking) — "ekrandaki şu piksel hangi nesne?"
Yöntem: sahnedeki her çizim birimi bir tamsayı kimlikle (R32UI) ayrı bir hedefe çizilir; istenen piksel okunur.
Örnekli gruplarda kimlik = taban + gl_InstanceID, böylece tek bir kaya bile seçilebilir. Arazi ve gökyüzü kimlik
yazmaz (0); onlar için dünya konumu çizicinin son karesindeki derinlik dokusundan geri izdüşümle bulunur.
Kullanım: konsol `pick [x y]` (varsayılan ekran ortası) — düğüm adı/etiketi, malzeme, uzaklık, dünya konumu.
Seçim yalnız istenince yapılır (her kare değil): bir ek çizim geçişi kadar maliyetlidir.
"""
import numpy as np

from . import glmath as M
from .scene import InstancedRenderer, MeshRenderer

F32 = np.float32

VS = r"""
in vec3 in_pos;
#ifdef INSTANCED
in mat4 in_model;
flat out int v_inst;
#else
uniform mat4 u_model;
#endif
uniform mat4 u_vp;
void main() {
#ifdef INSTANCED
    mat4 model = in_model;
    v_inst = gl_InstanceID;
#else
    mat4 model = u_model;
#endif
    gl_Position = u_vp * model * vec4(in_pos, 1.0);
}
"""

FS = r"""
uniform uint u_id;
#ifdef INSTANCED
flat in int v_inst;
#endif
out uint f_id;
void main() {
#ifdef INSTANCED
    f_id = u_id + uint(v_inst);
#else
    f_id = u_id;
#endif
}
"""


class PickResult:
    __slots__ = ("node", "component", "instance", "material", "dist", "world", "pixel")

    def __init__(self, node=None, component=None, instance=None, material=None, dist=None, world=None, pixel=None):
        self.node, self.component, self.instance = node, component, instance
        self.material, self.dist, self.world, self.pixel = material, dist, world, pixel

    @property
    def label(self):
        if self.node is None:
            return "zemin" if self.world is not None else "gökyüzü"
        n = self.node
        name = n.name or "?"
        while n is not None and n.tag is None:
            n = n.parent
        tag = n.tag if n is not None else None
        s = f"{name}" + (f" [{tag}]" if tag and tag != name else "")
        if self.instance is not None:
            s += f" #{self.instance}"
        return s


class Picker:
    def __init__(self, ctx, res):
        self.ctx = ctx
        self.p = res.program("pick", VS, FS)
        self.pi = res.program("pick_i", VS, FS, defines={"INSTANCED": 1})
        self.size = None
        self.tex = self.depth = self.fb = None
        self.table = []                  # kimlik aralıkları: (başlangıç, bitiş, düğüm, bileşen)
        self.max_dist = 400.0

    def _ensure(self, size):
        if self.size == size:
            return
        for o in (self.fb, self.tex, self.depth):
            if o is not None:
                o.release()
        self.tex = self.ctx.texture(size, 1, dtype="u4")
        self.depth = self.ctx.depth_renderbuffer(size)
        self.fb = self.ctx.framebuffer(color_attachments=[self.tex], depth_attachment=self.depth)
        self.size = size

    def render_ids(self, scene, cam, size):
        """Kimlik hedefini doldurur; kimlik → (düğüm, bileşen) tablosunu kurar."""
        self._ensure(size)
        ctx = self.ctx
        view, proj, vp, _ivp = cam.matrices()
        self.fb.use()
        ctx.viewport = (0, 0, *size)
        self.fb.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        ctx.enable(ctx.DEPTH_TEST)
        ctx.disable(ctx.BLEND)
        ctx.disable(ctx.CULL_FACE)                          # çift yüzlü malzemeler de seçilebilsin
        self.p.set("u_vp", vp)
        self.pi.set("u_vp", vp)
        self.table = []
        nid = 1
        stack = [scene.root]
        cam_pos = np.asarray(cam.pos, F32)
        while stack:
            node = stack.pop()
            if not node.visible:
                continue
            stack.extend(node.children)
            for comp in node.components:
                if isinstance(comp, MeshRenderer):
                    c, r = comp.sphere()
                    dist = float(np.linalg.norm(c - cam_pos))
                    if dist - r > self.max_dist:
                        continue
                    self.p.set("u_model", node.world)
                    self.p.prog["u_id"].value = nid
                    comp.pick(dist).draw(self.p)
                    self.table.append((nid, nid + 1, node, comp))
                    nid += 1
                elif isinstance(comp, InstancedRenderer):
                    if not comp.cells:
                        continue
                    mats = np.concatenate([c[2] for c in comp.cells])        # hücre sırasıyla sabit dizilim
                    pars = np.concatenate([c[3] for c in comp.cells])
                    comp.mesh.set_instances(mats, pars)
                    self.pi.prog["u_id"].value = nid
                    comp.mesh.draw(self.pi, instanced=True)
                    self.table.append((nid, nid + len(mats), node, comp))
                    nid += len(mats)
        ctx.enable(ctx.CULL_FACE)
        return nid - 1

    def lookup(self, ident):
        for a, b, node, comp in self.table:
            if a <= ident < b:
                return node, comp, (ident - a if b - a > 1 else None)
        return None, None, None

    def pick(self, view, x, y, size=None):
        """(x, y): hedef görüntüde piksel (sol üst köşe başlangıç). view: ColonyView."""
        size = size or view._last_size
        if not size or not size[0]:
            return PickResult()
        w, h = int(size[0]), int(size[1])
        self.render_ids(view.scene, view.cam, (w, h))
        px, py = int(np.clip(x, 0, w - 1)), int(np.clip(h - 1 - y, 0, h - 1))
        raw = self.fb.read(viewport=(px, py, 1, 1), components=1, dtype="u4")
        ident = int(np.frombuffer(raw, np.uint32)[0])
        res = PickResult(pixel=(px, py))
        # dünya konumu: çizicinin derinlik dokusundan (arazi dahil)
        rd = view.r.depth
        if rd is not None:
            rw, rh = rd.size
            qx, qy = int(px * rw / w), int(py * rh / h)
            d = self._read_depth(rd, qx, qy)
            if d < 1.0:
                ndc = np.array(((px + 0.5) / w * 2 - 1, (py + 0.5) / h * 2 - 1, d * 2 - 1, 1.0), F32)
                ivp = M.inverse(view.cam.matrices()[2])
                wp = ivp @ ndc
                res.world = (wp[:3] / wp[3]).astype(F32)
                res.dist = float(np.linalg.norm(res.world - view.cam.pos))
        if ident:
            node, comp, inst = self.lookup(ident)
            res.node, res.component, res.instance = node, comp, inst
            res.material = getattr(comp, "material", None)
        return res

    def _read_depth(self, tex, x, y):
        """Derinlik dokusunu bir piksellik FBO'ya kopyalamadan okur (moderngl derinlik dokusu read destekler)."""
        x = max(0, min(tex.size[0] - 1, x))
        y = max(0, min(tex.size[1] - 1, y))
        try:
            raw = tex.read(alignment=4)
            arr = np.frombuffer(raw, F32).reshape(tex.size[1], tex.size[0])
            return float(arr[y, x])
        except Exception:
            return 1.0

    def release(self):
        for o in (self.fb, self.tex, self.depth):
            if o is not None:
                o.release()
