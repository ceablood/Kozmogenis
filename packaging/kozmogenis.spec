# -*- mode: python ; coding: utf-8 -*-
# KOZMOGENİS masaüstü paketi (PyInstaller). Kökten çalıştır:  pyinstaller --noconfirm packaging/kozmogenis.spec
# Klasör kipi (onedir): açılış hızlıdır ve LGPL'li pygame-ce/SDL kütüphaneleri kullanıcı tarafından değiştirilebilir.
import os
import re
import sys
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = os.path.dirname(SPECPATH)
sys.path.insert(0, ROOT)
VERSION = re.search(r'__version__ = "([^"]+)"', open(os.path.join(ROOT, "aetherx", "__init__.py"), encoding="utf-8").read()).group(1)
AX = os.path.join(ROOT, "aetherx")

datas = [(os.path.join(AX, "nasa"), "aetherx/nasa"),
         (os.path.join(AX, "nova_ai", "data"), "aetherx/nova_ai/data"),
         (os.path.join(AX, "lang", "keys.json"), "aetherx/lang"),
         (os.path.join(AX, "simge.png"), "aetherx"),
         (os.path.join(ROOT, "docs", "UCUNCU_TARAF.md"), ".")]
for pkg in ("pygame-ce", "numpy", "moderngl", "glcontext", "certifi"):       # lisans metinleri pakette dursun
    datas += copy_metadata(pkg)

a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT], datas=datas,
             hiddenimports=collect_submodules("aetherx") + collect_submodules("glcontext") + ["moderngl", "certifi"],
             excludes=["tkinter", "PIL", "piper", "matplotlib", "scipy", "PyInstaller"])
pyz = PYZ(a.pure)
icon = os.path.join(SPECPATH, "kozmogenis.icns" if sys.platform == "darwin" else "kozmogenis.ico")
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Kozmogenis", console=False, icon=icon, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Kozmogenis", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Kozmogenis.app", icon=icon, bundle_identifier="io.github.ceablood.kozmogenis", version=VERSION,
                 info_plist={"NSHighResolutionCapable": True, "CFBundleDisplayName": "Kozmogenis"})
