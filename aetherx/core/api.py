# -*- coding: utf-8 -*-
"""
MERKEZİ API YÖNETİCİSİ
Bütün dış veri (NASA, TÜBİTAK, TÜİK…) buradan geçer; oyun sistemleri ağa doğrudan çıkmaz.
  * Kaynak kaydı: ad, adres üreteci, ayrıştırıcı (doğrulayıcı), tarayıcıda izin var mı, anlık görüntü yedeği.
  * Yenileme aralığı AYARLAR > VERİ'den (varsayılan 5 dk). Yalnız son 15 dakikada istenen kaynaklar yenilenir
    (gereksiz istek yok); hata olursa bekleme süresi katlanarak uzar (en çok 30 dk).
  * İstekler ana döngüyü bloke etmez: masaüstünde iş parçacığı, tarayıcıda fetch + her karede yoklama.
  * Gelen veri önce ayrıştırıcıda doğrulanır; geçersizse atılır, önceki iyi veri kalır.
  * Son başarılı veriler cihazda saklanır (~/.aetherx/api_onbellek.json); bağlantı yokken önce bu, o da yoksa
    oyunla gelen tarihli anlık görüntü kullanılır. Hangisinin kullanıldığı her yanıtta belirtilir.
  * Güncelleme olunca "api.updated" olayı yayınlanır; veriyi isteyen modül get() ile alır.
"""
import json
import sys
import threading
import time

from . import events, keys, log
from ..config import SAVE_DIR

WEB = sys.platform == "emscripten"
CACHE_FILE = SAVE_DIR / "api_onbellek.json"
WANT_WINDOW = 15 * 60          # bu süre içinde istenmiş kaynaklar arka planda tazelenir
MAX_BACKOFF = 30 * 60
INTERVAL_CHOICES = (1, 5, 15, 30, 60)


def interval_sec():
    try:
        from .. import settings as SET
        return max(1, int(SET.get("api_interval_min"))) * 60
    except Exception:
        return 5 * 60


class Source:
    def __init__(self, name, url, parse, provider="NASA", web_ok=False, snapshot=None, key=None, timeout=15,
                 label=""):
        self.name, self.url, self.parse, self.provider = name, url, parse, provider
        self.web_ok, self.snapshot, self.key, self.timeout, self.label = web_ok, snapshot, key, timeout, label or name
        self.wanted = 0.0          # son istenme zamanı
        self.next_ok = 0.0         # bu zamandan önce yeniden istenmez (aralık / hata beklemesi)
        self.fails = 0
        self.last_error = ""
        self.last_try = 0.0


class ApiManager:
    def __init__(self):
        self.sources = {}
        self.data = {}             # ad -> (veri, zaman) — bu oturumda canlı gelen
        self.cache = {}            # ad -> (veri, zaman) — önceki oturumlardan saklanan son iyi veri
        self.busy = set()
        self.err = {}
        self._web = {}
        self._cache_loaded = False
        self.requests = 0          # gönderilen istek sayısı (test/ölçüm)

    # ------------------------------------------------------------ kayıt
    def register(self, src):
        self.sources[src.name] = src
        return src

    # ------------------------------------------------------------ önbellek
    def _load_cache(self):
        if self._cache_loaded:
            return
        self._cache_loaded = True
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                d = json.load(f)
            for k, v in d.items():
                if isinstance(v, dict) and "data" in v and "t" in v:
                    self.cache[k] = (v["data"], float(v["t"]))
        except FileNotFoundError:
            pass
        except Exception as ex:
            log.warn("api", f"önbellek okunamadı, yok sayıldı: {ex}")

    def _save_cache(self):
        try:
            SAVE_DIR.mkdir(parents=True, exist_ok=True)
            out = {k: {"data": v[0], "t": v[1]} for k, v in {**self.cache, **self.data}.items()}
            tmp = CACHE_FILE.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
            tmp.replace(CACHE_FILE)
        except Exception as ex:
            log.warn("api", f"önbellek yazılamadı: {ex}")

    # ------------------------------------------------------------ okuma
    def get(self, name):
        """(veri, köken 'live'|'cache'|'snapshot', zaman metni). Eskiyse arka planda tazelemeyi tetikler."""
        self._load_cache()
        src = self.sources[name]
        src.wanted = time.time()
        have = self.data.get(name)
        if not have or time.time() - have[1] > interval_sec():
            self.refresh(name)
        if have:
            return have[0], "live", time.strftime("%Y-%m-%d %H:%M", time.localtime(have[1]))
        c = self.cache.get(name)
        if c:
            return c[0], "cache", time.strftime("%Y-%m-%d %H:%M", time.localtime(c[1]))
        snap, when = src.snapshot()
        return snap, "snapshot", when

    def origin(self, name):
        if name in self.data:
            return "live"
        return "cache" if name in self.cache else "snapshot"

    # ------------------------------------------------------------ istek
    def refresh(self, name, force=False):
        src = self.sources[name]
        now = time.time()
        if name in self.busy or (WEB and not src.web_ok):
            return False
        if not force and now < src.next_ok:
            return False
        try:
            url = src.url(keys.get(src.key)) if src.key else src.url()
        except Exception as ex:
            self.err[name] = f"adres: {ex}"
            return False
        self.busy.add(name)
        src.last_try = now
        self.requests += 1
        if WEB:
            try:
                import platform as _pf
                tag = f"__aetherx_api_{name}"
                _pf.window.eval(f"window.{tag}=null;fetch({json.dumps(url)}).then(r=>r.ok?r.text():Promise.reject('HTTP '+r.status))"
                                f".then(t=>{{window.{tag}={{ok:true,t:t}}}}).catch(e=>{{window.{tag}={{ok:false,t:String(e)}}}});")
                self._web[name] = (tag, now)
            except Exception as ex:
                self._done(name, None, ex)
            return True

        def work():
            try:
                import urllib.request
                req = urllib.request.Request(url, headers={"User-Agent": "aetherx-game"})
                with urllib.request.urlopen(req, timeout=src.timeout) as r:
                    raw = r.read().decode("utf-8")
                self._done(name, raw, None)
            except Exception as ex:
                self._done(name, None, ex)
        threading.Thread(target=work, daemon=True).start()
        return True

    def _done(self, name, raw, ex):
        src = self.sources[name]
        if ex is None:
            try:
                val = src.parse(raw)                     # ayrıştırma = doğrulama; biçim bozuksa hata atar
                if val is None:
                    raise ValueError("boş/uygunsuz veri")
                self.data[name] = (val, time.time())
                self.err.pop(name, None)
                src.fails = 0
                src.next_ok = time.time() + interval_sec()
                if not WEB:
                    self._save_cache()
                events.emit_later("api.updated", source=name, provider=src.provider)
            except Exception as pex:
                ex = pex
        if ex is not None:
            src.fails += 1
            src.last_error = self.err[name] = str(ex)[:120]
            src.next_ok = time.time() + min(MAX_BACKOFF, 60 * 2 ** min(src.fails, 5))
            log.warn("api", f"{name}: {src.last_error}")
            events.emit_later("api.failed", source=name, error=src.last_error)
        self.busy.discard(name)

    # ------------------------------------------------------------ döngü
    def poll(self):
        """Tarayıcıda biten fetch'leri toplar (her kare)."""
        if not self._web:
            return
        import platform as _pf
        for name, (tag, t0) in list(self._web.items()):
            try:
                v = getattr(_pf.window, tag)
                if v is not None and v is not False:
                    del self._web[name]
                    self._done(name, str(v.t), None) if bool(v.ok) else self._done(name, None, RuntimeError(str(v.t)))
                elif time.time() - t0 > 20:
                    del self._web[name]
                    self._done(name, None, TimeoutError("zaman aşımı"))
            except Exception as ex:
                self._web.pop(name, None)
                self._done(name, None, ex)

    def update(self, dt):
        self.poll()
        now = time.time()
        for name, src in self.sources.items():           # yalnız yakın zamanda istenmiş ve süresi dolmuş olanlar
            if src.wanted and now - src.wanted < WANT_WINDOW and now >= src.next_ok and name in self.data:
                self.refresh(name)

    def status(self):
        out = []
        for name, src in self.sources.items():
            have = self.data.get(name) or self.cache.get(name)
            out.append({"name": name, "label": src.label, "provider": src.provider, "origin": self.origin(name),
                        "t": have[1] if have else None, "error": self.err.get(name, ""), "web_ok": src.web_ok,
                        "busy": name in self.busy})
        return out


API = ApiManager()
