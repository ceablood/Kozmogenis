# -*- coding: utf-8 -*-
"""
BULUT KAYIT — GitHub Gist
Oyuncu kendi GitHub hesabında yalnız "gist" yetkisi olan bir kişisel erişim anahtarı (token) oluşturur ve
AYARLAR > VERİ > Bulut'a girer. Anahtar oyun dosyalarında değil, yalnız oyuncunun cihazında saklanır (core/keys.py).
Kayıt, oyuncunun hesabındaki GİZLİ bir gist'te "aetherx_kayit.json" dosyası olarak tutulur:
  kampanya (ilerleme, görevler, koloniler, araçlar), ayarlar ve API önbelleğinin özeti.
Davranış:
  * Varsayılan KAPALI. Anahtar yoksa durum "yapılandırılmadı" olarak açıkça gösterilir; oyun yerel kayıtla çalışır.
  * Her yerel kayıttan sonra bulut kuyruğa alınır ve arka planda gönderilir (ana döngü beklemez).
  * Bağlantı yoksa kuyrukta bekler; 60 sn'de bir yeniden denenir, internet gelince gönderilir.
  * Bağlanırken buluttaki kayıt yereldekinden yeniyse oyuncuya "buluttan yükle" seçeneği sunulur; otomatik ezilmez.
"""
import json
import time

from . import events, keys, log, net

BASE = "https://api.github.com"
FILE = "aetherx_kayit.json"
DESC = "Kozmogenis bulut kaydı (otomatik)"
LEGACY_DESC = "AETHER-X bulut kaydı (otomatik)"      # eski sürümlerin oluşturduğu gist de bulunur
FORMAT = "aetherx-bulut-1"
RETRY = 60.0


class Cloud:
    def __init__(self):
        self.state = "off"          # off | unconfigured | connecting | ready | sending | pending | error
        self.message = ""
        self.req = None
        self.kind = None
        self.pending = False
        self.retry_t = 0.0
        self.last_push = 0.0
        self.remote = None          # bağlanınca okunan buluttaki kayıt (dict) — yereldekinden yeniyse
        self.remote_newer = False
        self.payload_fn = None      # () -> dict   (uygulama verir: kampanya + ayarlar)
        self.apply_fn = None        # (dict) -> None (buluttan yükle)

    # ------------------------------------------------------------ ayarlar
    @staticmethod
    def _set():
        from .. import settings as SET
        return SET

    def enabled(self):
        return bool(self._set().get("cloud_on"))

    def token(self):
        return keys.get("github")

    def gist_id(self):
        return self._set().get("cloud_gist") or ""

    def headers(self):
        return {"Authorization": "Bearer " + (self.token() or ""), "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"}

    def status(self):
        """(çevrilebilir kalıp, değer) — ayarlar ekranı tr(kalıp).format(değer) ile gösterir."""
        if not self.enabled():
            return "Kapalı (yalnız yerel kayıt)", ""
        if not self.token():
            return "Yapılandırılmadı: GitHub anahtarı (gist yetkili) girilmedi", ""
        if self.state == "ready":
            return ("Bağlı · son gönderim {0}", time.strftime("%H:%M", time.localtime(self.last_push))) if self.last_push \
                else ("Bağlı · henüz gönderim yok", "")
        return {"connecting": ("Bağlanıyor…", ""), "sending": ("Gönderiliyor…", ""),
                "pending": ("Bağlantı yok: kayıt kuyrukta, yeniden denenecek", ""),
                "error": ("Hata: {0}", self.message)}.get(self.state, ("Hazır", ""))

    def status_text(self):
        t, v = self.status()
        return t.format(v)

    # ------------------------------------------------------------ işlemler
    def connect(self):
        """Anahtarı dener; gist kimliği yoksa var olan KOZMOGENİS gist'ini arar, bulamazsa ilk gönderimde oluşturulur."""
        if not (self.enabled() and self.token()):
            self.state = "unconfigured" if self.enabled() else "off"
            return False
        self.state = "connecting"
        gid = self.gist_id()
        url = f"{BASE}/gists/{gid}" if gid else f"{BASE}/gists?per_page=100"
        self._send("connect", "GET", url)
        return True

    def push(self):
        """Yerel kayıttan sonra çağrılır: kuyruğa alır, hemen ya da bağlantı gelince gönderir."""
        if not (self.enabled() and self.token() and self.payload_fn):
            return False
        self.pending = True
        if self.req is None:
            self._push_now()
        return True

    def pull(self):
        """Buluttaki kaydı oyuna uygular (oyuncu onayıyla çağrılır)."""
        if self.remote and self.apply_fn:
            self.apply_fn(self.remote)
            self.remote_newer = False
            log.info("cloud", "buluttaki kayıt yüklendi")
            return True
        return False

    def _push_now(self):
        try:
            data = self.payload_fn()
        except Exception as ex:
            log.error("cloud", f"kayıt hazırlanamadı: {ex}", ex)
            self.pending = False
            return
        data = dict(data, format=FORMAT, saved_at=time.time())
        body = json.dumps({"description": DESC, "public": False,
                           "files": {FILE: {"content": json.dumps(data, ensure_ascii=False, separators=(",", ":"))}}})
        gid = self.gist_id()
        self.state = "sending"
        if gid:
            self._send("push", "PATCH", f"{BASE}/gists/{gid}", body)
        else:
            self._send("push", "POST", f"{BASE}/gists", body)

    def _send(self, kind, method, url, body=None):
        self.kind = kind
        self.req = net.request(method, url, self.headers(), body)

    # ------------------------------------------------------------ yanıtlar
    def _finish(self, r):
        kind, self.req, self.kind = self.kind, None, None
        if r.status in (401, 403):
            self.state, self.message = "error", "anahtar geçersiz ya da gist yetkisi yok"
            self.pending = False
            log.warn("cloud", self.message)
            return
        if not r.ok:
            if r.status == 404 and kind in ("connect", "push") and self.gist_id():
                self._set().set("cloud_gist", "")            # gist silinmiş: yeniden oluşturulacak
                self.state = "ready" if kind == "connect" else "pending"
                return
            self.state, self.message = "pending" if self.pending else "error", r.error or f"HTTP {r.status}"
            self.retry_t = RETRY
            log.warn("cloud", f"{kind}: {self.message}")
            return
        try:
            d = r.json()
        except Exception as ex:
            self.state, self.message = "error", f"yanıt okunamadı: {ex}"
            return
        if kind == "connect":
            gist = d if isinstance(d, dict) else next((g for g in d if g.get("description") in (DESC, LEGACY_DESC) and FILE in g.get("files", {})), None)
            if gist:
                self._set().set("cloud_gist", gist["id"])
                self._read_remote(gist)
            self.state = "ready"
            events.emit("cloud.connected", remote_newer=self.remote_newer)
            if self.pending:
                self._push_now()
        elif kind == "push":
            if d.get("id"):
                self._set().set("cloud_gist", d["id"])
            self.pending = False
            self.last_push = time.time()
            self.state = "ready"
            events.emit("cloud.pushed")
        elif kind == "raw":
            self._accept_remote(r.text)

    def _read_remote(self, gist):
        f = gist.get("files", {}).get(FILE)
        if not f:
            return
        if f.get("truncated") and f.get("raw_url"):        # büyük dosya: ham adresten ayrıca okunur
            self._send("raw", "GET", f["raw_url"])
            return
        self._accept_remote(f.get("content") or "")

    def _accept_remote(self, text):
        try:
            d = json.loads(text)
        except Exception:
            log.warn("cloud", "buluttaki kayıt bozuk, yok sayıldı")
            return
        if not isinstance(d, dict) or d.get("format") != FORMAT or not isinstance(d.get("game"), dict):
            log.warn("cloud", "buluttaki kayıt tanınmayan biçimde, yok sayıldı")
            return
        local_t = d.get("_local_t") or 0
        try:
            from ..config import SAVE_FILE
            local_t = SAVE_FILE.stat().st_mtime if SAVE_FILE.exists() else 0
        except Exception:
            pass
        self.remote = d
        self.remote_newer = float(d.get("saved_at", 0)) > local_t + 5
        if self.remote_newer:
            events.emit("cloud.remote_newer", saved_at=d.get("saved_at"))

    # ------------------------------------------------------------ döngü
    def update(self, dt):
        net.poll()
        if self.req is not None and self.req.done:
            self._finish(self.req)
        if self.req is None and self.pending and self.state in ("pending", "error", "ready"):
            self.retry_t -= dt
            if self.retry_t <= 0 or self.state == "ready":
                self.retry_t = RETRY
                self._push_now()


CLOUD = Cloud()
