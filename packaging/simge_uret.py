# -*- coding: utf-8 -*-
"""Uygulama simgesini üretir (geliştirici aracı, Pillow gerekir): python3 packaging/simge_uret.py
Oyunun kendi 3B çizicisiyle Dünya (NASA Blue Marble, kamu malı) + özgün yörünge halkası. NASA/TÜBİTAK logosu kullanılmaz."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.environ["SDL_VIDEODRIVER"] = "dummy"
import numpy as np  # noqa: E402
import pygame  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

pygame.init()
pygame.display.set_mode((64, 64))
from aetherx import space3d as S3  # noqa: E402

N = 1024
M = S3.rot_z(math.radians(-14)) @ S3.rot_x(0.3)
L = S3.norm3(np.array((-0.7, 0.35, 0.62), dtype=np.float32))
s = S3.to_surface(S3.render_body("earth", 290, M, L, 1.9, 0.0, 1024))
earth = Image.frombytes("RGBA", s.get_size(), pygame.image.tobytes(s, "RGBA"))
bg = Image.new("RGBA", (N, N))
ImageDraw.Draw(bg).rounded_rectangle((40, 40, N - 40, N - 40), 210, fill=(7, 12, 32, 255))
ring = Image.new("RGBA", (N, N))
d = ImageDraw.Draw(ring)
d.ellipse((90, 392, N - 90, 632), outline=(62, 230, 255, 255), width=26)
d.ellipse((800, 384, 884, 468), fill=(255, 206, 84, 255))
ring = ring.rotate(24, Image.BICUBIC)
front = ring.copy()                                     # halkanın ön yarısı gezegenin önünden geçer
mask = Image.new("L", (N, N))
ImageDraw.Draw(mask).rectangle((0, N // 2, N, N), fill=255)
mask = mask.rotate(24, Image.BICUBIC)
img = Image.alpha_composite(bg, ring)
img.alpha_composite(earth, ((N - earth.width) // 2, (N - earth.height) // 2))
img = Image.composite(Image.alpha_composite(img, front), img, mask)
img.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "aetherx", "simge.png"), optimize=True)
img.save(os.path.join(HERE, "kozmogenis.ico"), sizes=[(k, k) for k in (16, 32, 48, 64, 128, 256)])
img.save(os.path.join(HERE, "kozmogenis.icns"))
