# -*- coding: utf-8 -*-
"""
PAKET DENETİMİ: masaüstü paketinin eksiksiz olduğunu gösterir (Kozmogenis --selftest [rapor.txt]).
Veri dosyaları, bütün diller ve bütün ekranlar gerçekten yüklenir; pencere ve ses aygıtı gerekmez.
main.py bu denetimden önce kayıt klasörünü geçici klasöre çevirir: oyuncunun kaydına dokunulmaz.
"""
import json
import os
import sys
import traceback

SCREENS = ("base", "hangar", "research", "crew", "depot", "quests", "nova", "control", "colony", "program", "agency",
           "solar", "life", "settings", "leaderboard")


def _data():
    root = os.path.dirname(os.path.abspath(__file__))
    for name in ("nasa_snapshot", "tubitak_rss", "deepspace_snapshot", "tuik_il", "dsn_names"):
        with open(os.path.join(root, "nova_ai", "data", name + ".json"), encoding="utf-8") as f:
            assert json.load(f), name + " boş"
    for name in ("earth", "moon", "mars", "jupiter", "lights"):
        assert os.path.getsize(os.path.join(root, "nasa", name + ".jpg")) > 10000, name
    assert os.path.exists(os.path.join(root, "simge.png")), "simge.png"


def _langs():
    from . import i18n
    for code, _ in i18n.LANGS:
        if code != "tr":
            __import__(f"aetherx.lang.{code}", fromlist=["T"])


def _https():
    import ssl
    assert ssl.create_default_context().verify_mode == ssl.CERT_REQUIRED


def _gpu():
    import glcontext  # noqa: F401
    import moderngl  # noqa: F401
    from .engine import colonyview, renderer  # noqa: F401


def run(report=None):
    lines, bad = [], 0

    def check(name, fn):
        nonlocal bad
        try:
            fn()
            lines.append("TAMAM  " + name)
        except Exception:
            bad += 1
            lines.append("HATA   " + name + "\n" + traceback.format_exc())

    check("veri dosyaları", _data)
    check("diller", _langs)
    check("HTTPS", _https)
    if getattr(sys, "frozen", False):        # pakette bulunmalı; kaynaktan çalışırken moderngl isteğe bağlıdır
        check("GPU modülleri", _gpu)
    os.environ["AETHERX_SYNC_LOAD"] = "1"
    box = {}

    def start():
        from .app import App
        box["app"] = App(headless=True)
        box["app"].game.new("TEST", (62, 230, 255))
        box["app"].on_game_ready()
    check("açılış", start)
    app = box.get("app")
    if app is not None:
        failed = []
        app._scene_failed = lambda where, ex: failed.append((where, ex))    # hata yalıtımı denetimi gizlemesin

        def screen(name):
            app.go(name, instant=True)
            for _ in range(3):
                app.update(1 / 60)
                app.draw()
            if failed:
                where, ex = failed[0]
                failed.clear()
                raise RuntimeError(f"{where}: {ex}") from ex
        for name in SCREENS:
            check("ekran: " + name, lambda n=name: screen(n))
    from . import __version__
    text = f"KOZMOGENİS {__version__} paket denetimi: {len(lines) - bad} tamam, {bad} hata\n" + "\n".join(lines) + "\n"
    if report:
        with open(report, "w", encoding="utf-8") as f:
            f.write(text)
    try:
        print(text)
    except Exception:
        pass
    return 1 if bad else 0
