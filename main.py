# -*- coding: utf-8 -*-
# /// script
# dependencies = [
#     "pygame-ce",
#     "numpy",
# ]
# ///
"""
KOZMOGENİS  //  Uzay Ajansı Komuta Simülasyonu

En kolay başlatma:
    Windows : BASLAT.bat dosyasına çift tıkla
    macOS / Linux : terminalde  sh baslat.sh

Elle:
    python -m pip install -r requirements.txt
    python main.py

Bu dosya açılışta gereken kütüphaneleri (pygame-ce, numpy) kontrol eder, eksikse
kurar; oyun bir hatayla kapanırsa nedenini ekranda gösterir ve aetherx_hata.txt
dosyasına yazar.
"""
import os
import subprocess
import sys
import traceback

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
FROZEN = bool(getattr(sys, "frozen", False))      # PyInstaller ile paketlenmiş masaüstü uygulaması
# Kurulu uygulamanın klasörü yazılabilir olmayabilir (Program Files, /Applications): günlük kayıt klasörüne yazılır
LOG = os.path.join(os.path.expanduser("~"), ".aetherx", "aetherx_hata.txt") if FROZEN else os.path.join(HERE, "aetherx_hata.txt")


def say(msg):
    try:
        print(msg, flush=True)
    except Exception:
        try:
            print(msg.encode("ascii", "replace").decode(), flush=True)
        except Exception:
            pass


def pause():
    """Çift tıklamayla açılan konsol penceresi hemen kapanmasın."""
    try:
        if sys.stdin and sys.stdin.isatty():
            input("\nPress Enter to close...")
    except Exception:
        pass


def popup(title, text):
    if FROZEN:                                    # pakette tkinter yok; SDL'nin kendi ileti kutusu kullanılır
        try:
            import pygame
            pygame.display.message_box(title, text, message_type="error")
        except Exception:
            pass
        return
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showerror(title, text)
        root.destroy()
    except Exception:
        pass


def pip_install(*pkgs):
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", *pkgs]
    say("Installing: " + " ".join(pkgs) + "  (needs an internet connection, may take a minute)")
    try:
        r = subprocess.call(cmd)
        if r != 0:
            subprocess.call([sys.executable, "-m", "ensurepip", "--upgrade"])
            r = subprocess.call(cmd + ["--user"])
        return r == 0
    except Exception as ex:
        say(f"Could not run pip: {ex}")
        return False


def setup_frozen():
    """Masaüstü paketi: macOS/Linux'ta paketli Python sistemin kök sertifikalarını bulamaz; certifi kullanılır
    (yoksa NASA ve TÜBİTAK'a HTTPS bağlantısı kurulamaz). Windows kendi sertifika deposunu kullanır."""
    if sys.platform != "win32" and "SSL_CERT_FILE" not in os.environ:
        try:
            import certifi
            os.environ["SSL_CERT_FILE"] = certifi.where()
        except Exception:
            pass


GPU_OK = os.path.join(os.path.expanduser("~"), ".aetherx", "gpu_denetimi.txt")


def gpu_probe_child():
    """Ayrı süreçte: gizli GPU penceresi açıp birkaç kare çizer. Çıkış kodu 0 = GPU motoru kullanılabilir."""
    if sys.platform == "win32":
        try:                                      # sürücü çökerse Windows hata penceresi çıkmasın
            import ctypes
            ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002)
        except Exception:
            pass
    import pygame
    pygame.display.init()
    from aetherx.engine import bridge
    br = bridge.open_window((1600, 900), "Kozmogenis", hidden=True)
    if br is None:
        return 3
    ui = pygame.Surface((1600, 900), pygame.SRCALPHA)
    for _ in range(3):
        pygame.event.pump()
        br.present(ui)
    return 0


def check_gpu():
    """Bozuk ya da eski ekran kartı sürücüsü OpenGL açarken bütün süreci çökertebilir; Python bunu yakalayamaz.
    Bu yüzden GPU önce ayrı süreçte denenir, olmazsa yazılım çizicisi kullanılır. Başarılı sonuç saklanır; oyun düzgün
    kapanmazsa kayıt silinmiş olur ve denetim yinelenir."""
    from aetherx import __version__
    if os.environ.get("AETHERX_NO_GPU"):
        return
    try:
        with open(GPU_OK, encoding="utf-8") as f:
            ok = f.read().strip() == __version__
        os.remove(GPU_OK)
    except OSError:
        ok = False
    if not ok:
        try:
            ok = subprocess.run([sys.executable, "--gpu-denetimi"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=30).returncode == 0
        except Exception:
            ok = False
    if not ok:
        os.environ["AETHERX_NO_GPU"] = "1"
        from aetherx.core import log
        log.warn("gpu", "GPU denetimi başarısız: yazılım çizicisi kullanılıyor (ekran kartı sürücüsünü güncellemek çözebilir)")


def gpu_mark_ok():
    if os.environ.get("AETHERX_NO_GPU"):
        return
    try:
        from aetherx import __version__
        with open(GPU_OK, "w", encoding="utf-8") as f:
            f.write(__version__)
    except OSError:
        pass


def crash_log():
    """Yerel kod çökmesinde (sürücü, SDL) çağrı yığını ~/.aetherx/cokme.txt dosyasına yazılır."""
    try:
        import faulthandler
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        faulthandler.enable(open(os.path.join(os.path.dirname(LOG), "cokme.txt"), "w", encoding="utf-8"))
    except Exception:
        pass


def ensure_deps():
    if FROZEN:                                    # her şey paketin içinde; pip çalıştırılmaz
        return
    if sys.version_info < (3, 8):
        msg = (f"Python {sys.version.split()[0]} is too old. KOZMOGENİS needs Python 3.8 or newer.\n"
               "Install a current version from https://www.python.org/downloads/")
        say(msg)
        popup("KOZMOGENİS", msg)
        pause()
        sys.exit(1)
    need = []
    try:
        import pygame  # noqa: F401
    except Exception:
        # Python 3.14+ için klasik pygame paketi yok; pygame-ce her sürümde kurulabiliyor
        need.append("pygame-ce")
    try:
        import numpy  # noqa: F401
    except Exception:
        need.append("numpy")
    if need:
        say("Missing libraries found: " + ", ".join(need))
        if not pip_install(*need):
            msg = ("The required libraries could not be installed.\nRun this in a terminal:\n\n"
                   f'  "{sys.executable}" -m pip install pygame-ce numpy\n\nthen start the game again.')
            say(msg)
            popup("KOZMOGENİS", msg)
            pause()
            sys.exit(1)
        import importlib
        importlib.invalidate_caches()
        try:
            import pygame  # noqa: F401,F811
            import numpy  # noqa: F401,F811
        except Exception:
            msg = ("The libraries were installed but could not be loaded. Close the game and start it again.\n"
                   "If the problem persists:  python -m pip uninstall -y pygame  then  python -m pip install pygame-ce numpy")
            say(msg)
            popup("KOZMOGENİS", msg)
            pause()
            sys.exit(1)


def main():
    if FROZEN:
        setup_frozen()
    if "--gpu-denetimi" in sys.argv:
        sys.path.insert(0, HERE)
        sys.exit(gpu_probe_child())
    if "--selftest" in sys.argv:                  # paketin sağlam olduğunu denetler (penceresiz, geçici kayıt klasörü)
        import tempfile
        out = sys.argv[sys.argv.index("--selftest") + 1:][:1]
        os.environ["SDL_VIDEODRIVER"] = os.environ["SDL_AUDIODRIVER"] = "dummy"
        os.environ["HOME"] = os.environ["USERPROFILE"] = tempfile.mkdtemp(prefix="kozmogenis_test_")
        sys.path.insert(0, HERE)
        from aetherx.selftest import run
        sys.exit(run(out[0] if out else None))
    ensure_deps()
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    if FROZEN:
        crash_log()
        check_gpu()
    try:
        from aetherx.app import App
        frames = int(os.environ.get("AETHERX_TEST_FRAMES", "0") or 0) or None    # otomatik test için
        App(max_frames=frames).run()
        if FROZEN:
            gpu_mark_ok()
    except SystemExit:
        raise
    except BaseException:
        tb = traceback.format_exc()
        try:
            import platform
            import pygame
            info = (f"Python {platform.python_version()} · {platform.platform()} · "
                    f"pygame {getattr(pygame.version, 'ver', '?')}\n\n")
        except Exception:
            info = ""
        try:
            os.makedirs(os.path.dirname(LOG), exist_ok=True)
            with open(LOG, "w", encoding="utf-8") as f:
                f.write(info + tb)
        except Exception:
            pass
        say("\nKOZMOGENİS closed because of an error:\n" + tb)
        say(f"Details were written to: {LOG}")
        popup("KOZMOGENİS error", "The game closed because of an error.\n\n" + tb.strip().splitlines()[-1] +
              f"\n\nDetails: {LOG}\nYou can share this file with the developer.")
        try:
            import pygame
            pygame.quit()
        except Exception:
            pass
        pause()
        sys.exit(1)


async def main_web():
    """Tarayıcı sürümü (pygbag / WebAssembly). GitHub Pages'te çalışır."""
    import asyncio  # noqa: F401
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    from aetherx.app import App
    app = App()
    await app.run_async()


if sys.platform == "emscripten":
    import asyncio
    import numpy  # noqa: F401  (pygbag paket önyüklemesi için)
    import pygame  # noqa: F401
    asyncio.run(main_web())
elif __name__ == "__main__":
    main()
