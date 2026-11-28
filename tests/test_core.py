# -*- coding: utf-8 -*-
"""Çekirdek: olay yolu, hata yalıtımı, API yöneticisi, GitHub Gist bulut (yerel sahte sunucuyla, gerçek ağ yok)."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aetherx import settings as SET                     # noqa: E402
from aetherx.core import events, modules, log, keys     # noqa: E402
from aetherx.core import api as A, cloud as CL          # noqa: E402


def wait(cond, sec=5.0):
    t0 = time.time()
    while time.time() - t0 < sec:
        if cond():
            return True
        time.sleep(0.02)
    return False


class Server:
    """Sahte HTTP sunucusu: yolu -> (durum, gövde) ya da işleyici."""
    def __init__(self):
        self.routes = {}
        self.calls = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n).decode() if n else ""
                outer.calls.append((self.command, self.path, body, self.headers.get("Authorization")))
                h = outer.routes.get((self.command, self.path.split("?")[0]))
                st, out = h(body, self.headers) if callable(h) else (h or (404, "{}"))
                self.send_response(st)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out.encode())
            do_GET = do_POST = do_PATCH = _do

            def log_message(self, *a):
                pass
        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


class EventsAndModules(unittest.TestCase):
    def test_bad_subscriber_does_not_break_others(self):
        got = []
        events.on("t.x", lambda ev: 1 / 0)
        events.on("t.x", lambda ev: got.append(ev["v"]))
        n0 = log.COUNTS["error"]
        events.emit("t.x", v=7)
        self.assertEqual(got, [7])
        self.assertEqual(log.COUNTS["error"], n0 + 1)

    def test_emit_later_from_thread(self):
        got = []
        events.on("t.y", lambda ev: got.append(1))
        th = threading.Thread(target=lambda: events.emit_later("t.y"))
        th.start(); th.join()
        self.assertEqual(got, [])
        events.pump()
        self.assertEqual(got, [1])

    def test_failing_module_is_disabled_not_fatal(self):
        class Bad:
            def update(self, dt):
                raise RuntimeError("bozuk")

        class Good:
            n = 0

            def update(self, dt):
                self.n += 1
        modules.register("bad_t", Bad())
        g = modules.register("good_t", Good())
        for _ in range(8):
            modules.update_all(0.016)
        st = {n: (en, f) for n, en, f, _e, _ms in modules.status()}
        self.assertFalse(st["bad_t"][0])
        self.assertTrue(st["good_t"][0])
        self.assertEqual(g.n, 8)
        modules.REG.pop("bad_t"); modules.REG.pop("good_t")


class ApiManagerTest(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self.tmp = tempfile.mkdtemp()
        self._cache = A.CACHE_FILE
        A.CACHE_FILE = __import__("pathlib").Path(self.tmp) / "c.json"
        self.m = A.ApiManager()
        self.m.register(A.Source("t", lambda: self.srv.url + "/d", self.parse, provider="TEST",
                                 snapshot=lambda: ({"v": -1}, "2026-01-01")))
        SET.set("api_interval_min", 5, save=False)

    def tearDown(self):
        self.srv.close()
        A.CACHE_FILE = self._cache

    @staticmethod
    def parse(raw):
        d = json.loads(raw)
        if not isinstance(d.get("v"), int):
            raise ValueError("v yok")
        return {"v": d["v"]}

    def test_live_then_interval_then_cache(self):
        self.srv.routes[("GET", "/d")] = (200, '{"v": 3}')
        d, origin, _ = self.m.get("t")
        self.assertEqual((d, origin), ({"v": -1}, "snapshot"))        # ilk an: anlık görüntü, istek arka planda
        self.assertTrue(wait(lambda: "t" in self.m.data))
        self.assertEqual(self.m.get("t")[:2], ({"v": 3}, "live"))
        n = len(self.srv.calls)
        for _ in range(5):
            self.m.get("t"); self.m.update(0.1)
        time.sleep(0.2)
        self.assertEqual(len(self.srv.calls), n)                      # aralık dolmadan yeni istek yok
        m2 = A.ApiManager()                                           # yeni oturum, ağ yok: cihazdaki önbellek
        m2.register(A.Source("t", lambda: "http://127.0.0.1:1/x", self.parse, snapshot=lambda: ({"v": -1}, "x")))
        self.assertEqual(m2.get("t")[:2], ({"v": 3}, "cache"))

    def test_invalid_data_rejected_and_backoff(self):
        self.srv.routes[("GET", "/d")] = (200, '{"bozuk": true}')
        self.m.refresh("t")
        self.assertTrue(wait(lambda: "t" not in self.m.busy))
        self.assertNotIn("t", self.m.data)
        self.assertIn("v yok", self.m.err["t"])
        src = self.m.sources["t"]
        self.assertGreater(src.next_ok, time.time() + 50)              # hata beklemesi
        self.assertFalse(self.m.refresh("t"))
        self.assertEqual(self.m.get("t")[1], "snapshot")

    def test_http_error_handled(self):
        self.srv.routes[("GET", "/d")] = (500, "x")
        self.m.refresh("t")
        self.assertTrue(wait(lambda: "t" not in self.m.busy))
        self.assertIn("500", self.m.err["t"])


class CloudTest(unittest.TestCase):
    def setUp(self):
        self.srv = Server()
        self._base = CL.BASE
        CL.BASE = self.srv.url
        self.tmp = tempfile.mkdtemp()
        self._kf = keys.KEY_FILE
        keys.KEY_FILE = __import__("pathlib").Path(self.tmp) / "k.json"
        SET.set("cloud_on", True, save=False)
        SET.set("cloud_gist", "", save=False)
        self.c = CL.Cloud()
        self.c.payload_fn = lambda: {"game": {"agency": {"name": "ORION"}, "money": 5}, "settings": {}}
        self.applied = []
        self.c.apply_fn = self.applied.append
        self.gist = {}

        def create(body, h):
            d = json.loads(body)
            self.gist = {"id": "g1", "description": d["description"], "files": {CL.FILE: {"content": d["files"][CL.FILE]["content"]}}}
            return 201, json.dumps(self.gist)

        def patch(body, h):
            self.gist["files"][CL.FILE]["content"] = json.loads(body)["files"][CL.FILE]["content"]
            return 200, json.dumps(self.gist)
        self.srv.routes[("GET", "/gists")] = (200, "[]")
        self.srv.routes[("POST", "/gists")] = create
        self.srv.routes[("PATCH", "/gists/g1")] = patch
        self.srv.routes[("GET", "/gists/g1")] = lambda b, h: (200, json.dumps(self.gist))

    def tearDown(self):
        self.srv.close()
        CL.BASE = self._base
        keys.KEY_FILE = self._kf
        SET.set("cloud_on", False, save=False)
        SET.set("cloud_gist", "", save=False)

    def run_until(self, cond, sec=5):
        return wait(lambda: (self.c.update(0.05), cond())[1], sec)

    def test_unconfigured_is_explicit(self):
        self.assertFalse(self.c.connect())
        self.assertIn("Yapılandırılmadı", self.c.status_text())

    def test_create_then_patch_private_gist(self):
        keys.put("github", "ghp_testtoken1234")
        self.assertEqual(oct(os.stat(keys.KEY_FILE).st_mode & 0o777), "0o600")
        self.c.connect()
        self.assertTrue(self.run_until(lambda: self.c.state == "ready"))
        self.c.push()
        self.assertTrue(self.run_until(lambda: not self.c.pending and self.c.state == "ready"))
        post = [c for c in self.srv.calls if c[0] == "POST"][0]
        self.assertFalse(json.loads(post[2])["public"])
        self.assertEqual(post[3], "Bearer ghp_testtoken1234")
        self.assertEqual(SET.get("cloud_gist"), "g1")
        self.c.payload_fn = lambda: {"game": {"agency": {"name": "ORION"}, "money": 9}, "settings": {}}
        self.c.push()
        self.assertTrue(self.run_until(lambda: not self.c.pending))
        self.assertTrue(any(c[0] == "PATCH" for c in self.srv.calls))
        self.assertEqual(json.loads(self.gist["files"][CL.FILE]["content"])["game"]["money"], 9)

    def test_bad_token(self):
        keys.put("github", "ghp_wrong")
        self.srv.routes[("GET", "/gists")] = (401, '{"message":"Bad credentials"}')
        self.c.connect()
        self.assertTrue(self.run_until(lambda: self.c.state == "error"))
        self.assertIn("anahtar", self.c.status_text())

    def test_offline_queue_then_send(self):
        keys.put("github", "ghp_testtoken1234")
        CL.BASE = "http://127.0.0.1:1"                               # bağlantı yok
        self.c.push()
        self.assertTrue(self.run_until(lambda: self.c.state == "pending"))
        self.assertTrue(self.c.pending)
        CL.BASE = self.srv.url                                        # internet geri geldi
        self.c.retry_t = 0
        self.assertTrue(self.run_until(lambda: not self.c.pending and self.c.state == "ready"))
        self.assertEqual(SET.get("cloud_gist"), "g1")

    def test_remote_newer_offered_not_forced(self):
        keys.put("github", "ghp_testtoken1234")
        remote = {"format": CL.FORMAT, "saved_at": time.time() + 1e6, "game": {"agency": {"name": "BULUT"}}, "settings": {}}
        self.gist = {"id": "g1", "description": CL.DESC, "files": {CL.FILE: {"content": json.dumps(remote)}}}
        self.srv.routes[("GET", "/gists")] = lambda b, h: (200, json.dumps([self.gist]))
        self.c.connect()
        self.assertTrue(self.run_until(lambda: self.c.state == "ready"))
        self.assertTrue(self.c.remote_newer)
        self.assertEqual(self.applied, [])                            # kendiliğinden ezmez
        self.assertTrue(self.c.pull())
        self.assertEqual(self.applied[0]["game"]["agency"]["name"], "BULUT")


if __name__ == "__main__":
    unittest.main()
