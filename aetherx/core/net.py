# -*- coding: utf-8 -*-
"""
Bloke etmeyen HTTP isteği. Masaüstü: iş parçacığı + urllib. Tarayıcı: fetch (sonuç her karede poll() ile alınır).
  req = net.request("GET", url, headers={...}, body=None)   ->  Request nesnesi
  req.done / req.ok / req.status / req.text / req.error
"""
import itertools
import json
import sys
import threading
import time

WEB = sys.platform == "emscripten"
_IDS = itertools.count(1)
_PENDING = {}


class Request:
    def __init__(self, method, url, headers, body, timeout):
        self.method, self.url, self.headers, self.body, self.timeout = method, url, headers or {}, body, timeout
        self.done = False
        self.ok = False
        self.status = 0
        self.text = ""
        self.error = ""
        self.t0 = time.time()

    def json(self):
        return json.loads(self.text)


def request(method, url, headers=None, body=None, timeout=20):
    r = Request(method, url, headers, body, timeout)
    if WEB:
        rid = next(_IDS)
        tag = f"__aetherx_net_{rid}"
        opts = {"method": method, "headers": r.headers}
        if body is not None:
            opts["body"] = body
        try:
            import platform as _pf
            _pf.window.eval(f"window.{tag}=null;fetch({json.dumps(url)},{json.dumps(opts)})"
                            f".then(x=>x.text().then(t=>{{window.{tag}={{s:x.status,t:t}}}}))"
                            f".catch(e=>{{window.{tag}={{s:0,t:String(e)}}}});")
            _PENDING[tag] = r
        except Exception as ex:
            r.done, r.error = True, str(ex)
        return r

    def work():
        import urllib.error
        import urllib.request
        try:
            data = body.encode("utf-8") if isinstance(body, str) else body
            q = urllib.request.Request(url, data=data, method=method, headers=dict(r.headers, **{"User-Agent": "aetherx-game"}))
            with urllib.request.urlopen(q, timeout=timeout) as resp:
                r.status = resp.status
                r.text = resp.read().decode("utf-8")
        except urllib.error.HTTPError as ex:
            r.status = ex.code
            try:
                r.text = ex.read().decode("utf-8", "replace")
            except Exception:
                r.text = ""
            r.error = f"HTTP {ex.code}"
        except Exception as ex:
            r.error = str(ex)[:160] or type(ex).__name__
        r.ok = 200 <= r.status < 300
        r.done = True
    threading.Thread(target=work, daemon=True).start()
    return r


def poll():
    if not _PENDING:
        return
    import platform as _pf
    for tag, r in list(_PENDING.items()):
        try:
            v = getattr(_pf.window, tag)
            if v is not None and v is not False:
                r.status = int(v.s)
                r.text = str(v.t)
                r.ok = 200 <= r.status < 300
                if not r.ok:
                    r.error = f"HTTP {r.status}" if r.status else r.text[:160]
                r.done = True
                del _PENDING[tag]
            elif time.time() - r.t0 > r.timeout:
                r.error, r.done = "zaman aşımı", True
                del _PENDING[tag]
        except Exception as ex:
            r.error, r.done = str(ex)[:160], True
            _PENDING.pop(tag, None)
