# -*- coding: utf-8 -*-
"""
GÖLGELENDİRİCİ SICAK YENİDEN YÜKLEME (geliştirici aracı)
Gölgelendirici kaynakları Python modüllerinde metin sabitleridir (shaders/*.py ve volumetric.py gibi modüller).
Oyun açıkken bir kaynak dosyası kaydedilince:
  1. Dosyanın değişme zamanı (mtime) izlenir (yalnız istenince ya da yarım saniyede bir yoklanır — dosya sistemi
     bildirimi kullanılmaz, her platformda çalışır).
  2. Değişen modül yeniden yüklenmeden ÖNCE içindeki her metin sabitinin (ad → metin) eşlemesi alınır; programların
     sakladığı kaynak metinleri bu eşlemeden "hangi modülün hangi sabiti" olarak tanınır.
  3. importlib.reload sonrası aynı adlı sabitin yeni metni programa verilir; #include kütüphanesi (shaders/lib.py)
     değiştiyse ortak LIBRARY sözlüğü YERİNDE güncellenir ve tüm programlar yeniden derlenir.
  4. Derleme hatası olursa eski program çalışmaya devam eder; hata dosya:satır olarak raporlanır (program.py).
Konsol: `reload` (hemen yokla ve yeniden derle), `reload auto` (yarım saniyede bir otomatik).
Sınır: yalnız gölgelendirici metinleri yenilenir; Python mantığı (uniform hesapları) için oyunu yeniden başlatmak
gerekir. Paketlenmiş tarayıcı sürümünde (pygbag) kaynak dosyası olmadığından devre dışıdır.
"""
import importlib
import os
import sys
import time

from ..core import log

ENGINE_PKG = __name__.rsplit(".", 1)[0]


def _str_consts(mod):
    return {k: v for k, v in vars(mod).items() if isinstance(v, str) and len(v) > 40 and not k.startswith("__")}


class ShaderReloader:
    def __init__(self, programs, modules=None):
        """programs: program.ProgramCache. modules: izlenecek modül adları (varsayılan: gölgelendirici içerenler)."""
        self.programs = programs
        self.auto = False
        self.interval = 0.5
        self._t = 0.0
        self.names = modules or self._discover()
        self.mtimes = {n: self._mtime(n) for n in self.names}
        self.last = None                    # son rapor: (derlenen, hatalı, süre)

    def _discover(self):
        out = []
        for name, mod in list(sys.modules.items()):
            if mod is None or not name.startswith(ENGINE_PKG):
                continue
            if any(("void main" in v) for v in _str_consts(mod).values()) or name.endswith("shaders.lib"):
                out.append(name)
        return sorted(out)

    @staticmethod
    def _mtime(name):
        mod = sys.modules.get(name)
        f = getattr(mod, "__file__", None)
        try:
            return os.path.getmtime(f) if f else None
        except OSError:
            return None

    def changed(self):
        out = []
        for n in self.names:
            m = self._mtime(n)
            if m is not None and m != self.mtimes.get(n):
                out.append(n)
        return out

    def poll(self, dt):
        """Oyun döngüsünden: auto açıksa aralıkla yoklar."""
        if not self.auto:
            return None
        self._t += dt
        if self._t < self.interval:
            return None
        self._t = 0.0
        ch = self.changed()
        return self.reload(ch) if ch else None

    def reload(self, names=None, force=False):
        """names: yeniden yüklenecek modüller (None: değişenler; force: hepsi). Döndürür: (derlenen, hatalar)."""
        t0 = time.perf_counter()
        names = list(self.names if force else (names if names is not None else self.changed()))
        if not names:
            self.last = (0, [], 0.0)
            return self.last
        # 1. eski metin → (modül, ad) eşlemesi
        where = {}
        for n in names:
            mod = sys.modules.get(n)
            if mod is not None:
                for k, v in _str_consts(mod).items():
                    where[id(v)] = (n, k)
                    where.setdefault(v, (n, k))
        lib_changed = any(n.endswith("shaders.lib") for n in names)
        # 2. yeniden yükle
        for n in names:
            mod = sys.modules.get(n)
            if mod is None:
                continue
            try:
                spec = getattr(mod, "__spec__", None)
                if spec is not None and spec.loader is not None and getattr(mod, "__file__", None):
                    spec.loader.exec_module(mod)          # aynı modül nesnesinde yeniden çalıştır (importlib.reload gibi)
                else:
                    importlib.reload(mod)
            except Exception as ex:                       # sözdizimi hatası: modül eski hâliyle kalır
                log.error("gpu.reload", f"{n} yüklenemedi: {ex}")
                self.mtimes[n] = self._mtime(n)
                self.last = (0, [(n, str(ex))], time.perf_counter() - t0)
                return self.last
            self.mtimes[n] = self._mtime(n)
        if lib_changed:
            from .shaders import lib as L
            from . import shaders as S
            S.LIBRARY.clear()
            S.LIBRARY.update(L.LIBRARY)                  # program.py aynı sözlük nesnesini tutar
            from . import program as P
            P.LIBRARY = S.LIBRARY
        # 3. etkilenen programları derle
        done, errors = 0, []
        for prog in list(self.programs.cache.values()):
            new = []
            touched = lib_changed
            for src in prog.sources:
                hit = where.get(id(src)) or (where.get(src) if src else None)
                if src and hit is not None:
                    mod = sys.modules.get(hit[0])
                    nv = getattr(mod, hit[1], src)
                    touched = touched or nv != src
                    new.append(nv)
                else:
                    new.append(src)
            if not touched:
                continue
            try:
                prog.recompile(*new)
                done += 1
            except Exception as ex:
                errors.append((prog.name, str(ex)))
        dt = time.perf_counter() - t0
        log.info("gpu.reload", f"{done} program yeniden derlendi, {len(errors)} hata ({dt * 1000:.0f} ms)")
        self.last = (done, errors, dt)
        return self.last
