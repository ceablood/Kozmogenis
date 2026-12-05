# -*- coding: utf-8 -*-
"""
GÖLGELENDİRİCİ (SHADER) YÖNETİCİSİ
  * Kaynaklar `shaders/` paketindeki Python modüllerinde metin olarak durur (paketlemede kaybolmaz, pygbag ile uyumlu).
  * `#include "ad"` ön işlemcisi: ortak kütüphaneler (ışık, PBR, gölge, sis, gürültü) tek yerde yazılır.
  * `#define` ayarları programa özel eklenebilir (ör. gölge kademe sayısı, kalite).
  * Derleme hatası satır numarası, açılmış kaynaktan doğru dosya/satıra çevrilerek günlüğe yazılır.
  * Uniform yazımı güvenli: programda olmayan (derleyicinin attığı) uniform sessizce atlanır.
"""
import re

import numpy as np

from ..core import log
from . import glmath as M
from .shaders import LIBRARY

HEADER = "#version 330 core\n"
_INC = re.compile(r'^\s*#include\s+"([^"]+)"\s*$', re.M)


def preprocess(src, defines=None, _depth=0, _seen=None):
    """#include açar; (kaynak, satır haritası) döndürür. Satır haritası: [(dosya, satır)] her çıktı satırı için."""
    _seen = set() if _seen is None else _seen
    out, origin = [], []
    for i, line in enumerate(src.split("\n")):
        m = _INC.match(line)
        if m:
            name = m.group(1)
            if name in _seen:
                continue                                  # bir kez dahil et
            if name not in LIBRARY:
                raise KeyError(f"bilinmeyen #include: {name}")
            _seen.add(name)
            sub, sub_o = preprocess(LIBRARY[name], None, _depth + 1, _seen)
            out.extend(sub)
            origin.extend((name if f == "<ana>" else f, ln) for f, ln in sub_o)
            continue
        out.append(line)
        origin.append(("<ana>", i + 1))
    if _depth == 0:
        head = [HEADER.strip()] + [f"#define {k} {v}" for k, v in (defines or {}).items()]
        return "\n".join(head + out), [("<başlık>", 0)] * len(head) + origin
    return out, origin


def _explain(err, origin):
    """Sürücü hata satırlarını (0(LINE) ya da 0:LINE) gerçek dosya/satıra çevirir."""
    def rep(m):
        n = int(m.group(1))
        if 1 <= n <= len(origin):
            f, ln = origin[n - 1]
            return f"{f}:{ln}"
        return m.group(0)
    s = re.sub(r"0\((\d+)\)", rep, err)
    return re.sub(r"0:(\d+)", rep, s)


class Program:
    def __init__(self, ctx, name, vs, fs, gs=None, defines=None):
        self.name = name
        self.ctx = ctx
        self.sources = (vs, fs, gs)              # sıcak yeniden yükleme (hotreload.py) için ana metinler
        self.defines = dict(defines or {})
        self.retired = []                        # eski GL programları: kimlikleri VAO önbelleklerinde yeniden
        self.prog = self._compile(vs, fs, gs)    # kullanılmasın diye hemen serbest bırakılmaz
        self.members = set(self.prog)
        self.version = 1

    def _compile(self, vs, fs, gs):
        srcs = {}
        origins = {}
        for kind, src in (("vertex_shader", vs), ("fragment_shader", fs), ("geometry_shader", gs)):
            if src:
                s, o = preprocess(src, self.defines)
                srcs[kind], origins[kind] = s, o
        try:
            return self.ctx.program(**srcs)
        except Exception as ex:
            msg = str(ex)
            for kind, o in origins.items():
                if kind.split("_")[0] in msg.lower():
                    msg = _explain(msg, o)
            log.error("gpu.shader", f"{self.name} derlenemedi: {msg[:1500]}")
            raise RuntimeError(f"gölgelendirici '{self.name}' derlenemedi: {msg[:400]}") from ex

    def recompile(self, vs=None, fs=None, gs=None):
        """Yeni kaynakla derler; başarısızsa eski program çalışmaya devam eder ve hata yükseltilir."""
        v0, f0, g0 = self.sources
        vs, fs, gs = vs or v0, fs or f0, gs if gs is not None else g0
        new = self._compile(vs, fs, gs)
        self.retired.append(self.prog)
        self.prog = new
        self.members = set(new)
        self.sources = (vs, fs, gs)
        self.version += 1
        return self

    def has(self, key):
        return key in self.members

    def set(self, key, value):
        """Uniform yaz. numpy 4×4 matris GL sırasına çevrilir; listeler/demetler doğrudan."""
        if key not in self.members:
            return False
        u = self.prog[key]
        if isinstance(value, np.ndarray):
            if value.shape == (4, 4):
                u.write(M.to_gl(value))
            elif value.shape == (3, 3):
                u.write(np.ascontiguousarray(value.T, dtype=np.float32).tobytes())
            elif value.ndim == 2:                         # dizi uniform (ör. vec3[16])
                u.write(np.ascontiguousarray(value, dtype=np.float32).tobytes())
            elif value.ndim == 3 and value.shape[1:] == (4, 4):
                u.write(np.ascontiguousarray(np.transpose(value, (0, 2, 1)), dtype=np.float32).tobytes())
            else:
                u.value = tuple(float(x) for x in value)
        elif isinstance(value, bool):
            u.value = int(value)
        else:
            u.value = value
        return True

    def set_many(self, **kw):
        for k, v in kw.items():
            self.set(k, v)

    def release(self):
        for p in [self.prog] + self.retired:
            try:
                p.release()
            except Exception:
                pass
        self.retired = []


class ProgramCache:
    """(ad, tanımlar) başına tek program; yeniden derlemeden paylaşılır."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.cache = {}

    def get(self, name, vs, fs, gs=None, defines=None):
        key = (name, tuple(sorted((defines or {}).items())))
        p = self.cache.get(key)
        if p is None:
            p = self.cache[key] = Program(self.ctx, name, vs, fs, gs, defines)
        return p

    def release(self):
        for p in self.cache.values():
            p.release()
        self.cache.clear()
