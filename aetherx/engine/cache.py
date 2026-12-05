# -*- coding: utf-8 -*-
"""
DİSK ÖNBELLEĞİ (prosedürel veri)
Prosedürel dokular ve arazi yükseklik haritası her açılışta yeniden üretilmek zorunda değildir. Üretilen diziler
~/.aetherx/cache/gpu/ altında sıkıştırılmamış .npz olarak saklanır (okuması üretiminden hızlıdır).
Anahtar: üretici işlevin KAYNAK KODU + parametreler + motor sürümü (+ arazi için yapı yerleşimi) üzerinden SHA-1.
Böylece üretici kod değişirse önbellek kendiliğinden geçersizleşir; eski dosyalar boyut sınırını aşınca en eski
erişilenden başlanarak silinir (LRU).
Ölçüm (llvmpipe'lı test makinesi, işlemci): yükseklik haritası 1024² ≈ 0,42 sn; ultra regolit doku seti 1024² ≈ 0,8 sn;
önbellekten okuma ikisinde de ≈ 0,01–0,03 sn.
Web sürümünde (pygbag) GPU motoru kullanılmadığından bu modül de kullanılmaz.
"""
import hashlib
import inspect
import os
import time

import numpy as np

VERSION = "1"
LIMIT_MB = 256


def cache_dir():
    base = os.environ.get("AETHERX_CACHE")
    if base:
        return base
    from ..config import SAVE_DIR
    return os.path.join(str(SAVE_DIR), "cache", "gpu")


class DiskCache:
    def __init__(self, folder=None, limit_mb=LIMIT_MB, enabled=True):
        self.folder = folder or cache_dir()
        self.limit = limit_mb * 1024 * 1024
        self.enabled = enabled and os.environ.get("AETHERX_NO_CACHE") is None
        self.hits = self.misses = 0
        self._src = {}

    # ------------------------------------------------------------ anahtar
    def _source(self, fn):
        k = id(fn)
        s = self._src.get(k)
        if s is None:
            try:
                s = inspect.getsource(fn)
            except (OSError, TypeError):
                s = getattr(fn, "__qualname__", repr(fn))
            self._src[k] = s
        return s

    def key(self, name, fn, params, extra=""):
        h = hashlib.sha1()
        h.update(VERSION.encode())
        h.update(name.encode())
        h.update(self._source(fn).encode())
        h.update(repr(sorted(params.items())).encode())
        h.update(str(extra).encode())
        return f"{name}-{h.hexdigest()[:20]}"

    def path(self, key):
        return os.path.join(self.folder, key + ".npz")

    # ------------------------------------------------------------ oku / yaz
    def load(self, key):
        if not self.enabled:
            return None
        p = self.path(key)
        try:
            with np.load(p, allow_pickle=False) as z:
                out = {k: z[k] for k in z.files}
            os.utime(p)                               # LRU için erişim zamanı
            return out
        except (OSError, ValueError, KeyError):
            return None

    def store(self, key, arrays):
        if not self.enabled:
            return False
        try:
            os.makedirs(self.folder, exist_ok=True)
            tmp = self.path(key) + ".tmp.npz"
            np.savez(tmp, **arrays)
            os.replace(tmp, self.path(key))           # yarım yazılmış dosya kalmasın
            self.trim()
            return True
        except OSError:
            return False

    def get_or_make(self, name, fn, params, pack, unpack, extra=""):
        """fn(**params) üretir; pack(sonuç) -> {ad: dizi}; unpack(sözlük) -> sonuç."""
        k = self.key(name, fn, params, extra)
        d = self.load(k)
        if d is not None:
            try:
                self.hits += 1
                return unpack(d)
            except (KeyError, ValueError):
                pass
        self.misses += 1
        t = time.perf_counter()
        res = fn(**params)
        self.make_s = time.perf_counter() - t           # son üretimin süresi (ölçüm için)
        self.store(k, pack(res))
        return res

    def trim(self):
        try:
            files = [os.path.join(self.folder, f) for f in os.listdir(self.folder) if f.endswith(".npz")]
        except OSError:
            return
        stats = []
        total = 0
        for f in files:
            try:
                st = os.stat(f)
            except OSError:
                continue
            stats.append((st.st_atime, st.st_size, f))
            total += st.st_size
        stats.sort()
        while total > self.limit and stats:
            _, size, f = stats.pop(0)
            try:
                os.remove(f)
                total -= size
            except OSError:
                pass

    def clear(self):
        n = 0
        try:
            for f in os.listdir(self.folder):
                if f.endswith(".npz"):
                    os.remove(os.path.join(self.folder, f))
                    n += 1
        except OSError:
            pass
        return n

    def size_mb(self):
        try:
            return sum(os.path.getsize(os.path.join(self.folder, f)) for f in os.listdir(self.folder)) / 1048576
        except OSError:
            return 0.0


_CACHE = None


def get():
    global _CACHE
    if _CACHE is None:
        _CACHE = DiskCache()
    return _CACHE


# ------------------------------------------------------------ hazır sarmalayıcılar
def texset(name, gen, **kw):
    from .texture import TexSet
    return get().get_or_make(
        "tex_" + name, gen, kw,
        lambda t: {"albedo": t.albedo.astype(np.float16), "normal": t.normal.astype(np.float16),
                   "orm": t.orm.astype(np.float16)},
        lambda d: TexSet(d["albedo"].astype(np.float32), d["normal"].astype(np.float32), d["orm"].astype(np.float32), name))


def heightmap(world, builder):
    sig = repr([(s["key"], s.get("x"), s.get("z"), s.get("w"), s.get("d")) for s in world.structures])
    return get().get_or_make("terrain_hm", lambda: np.asarray(builder(world), np.float32), {}, lambda H: {"h": H},
                             lambda d: d["h"].astype(np.float32),
                             extra=sig + get()._source(builder) + get()._source(type(world)))
