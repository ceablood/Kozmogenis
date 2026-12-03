# -*- coding: utf-8 -*-
"""
OTOMATİK LOD ÜRETİMİ (köşe kümeleme)
Mesh'in sınır kutusu bir ızgaraya bölünür; aynı hücredeki köşeler tek köşede (ağırlıklı ortalama) birleşir,
çökmüş (alanı sıfır) üçgenler atılır. Hızlı ve kararlı; uzak mesafe için yeterli kalite. Normal ve UV, hücre
ortalamasıyla korunur. Hedef üçgen oranına ikili aramayla ulaşılır.
Kullanım: lods = make_lods(data, ratios=(0.5, 0.2)) -> [(uzaklık, MeshData)] ve MeshRenderer(lods=...).
"""
import numpy as np

from . import mesh as MS

F32 = np.float32


def cluster(data, cells):
    """cells: en uzun eksendeki hücre sayısı."""
    lo, hi = data.pos.min(0), data.pos.max(0)
    size = np.maximum(hi - lo, 1e-5)
    step = float(size.max()) / max(1, cells)
    key = np.floor((data.pos - lo) / step).astype(np.int64)
    k1 = key[:, 0] * 73856093 ^ key[:, 1] * 19349663 ^ key[:, 2] * 83492791
    uniq, inv = np.unique(k1, return_inverse=True)
    inv = inv.reshape(-1)
    n = len(uniq)
    cnt = np.bincount(inv, minlength=n).astype(F32)[:, None]
    pos = np.zeros((n, 3), F32)
    nrm = np.zeros((n, 3), F32)
    uv = np.zeros((n, 2), F32)
    col = np.zeros((n, 3), F32)
    np.add.at(pos, inv, data.pos)
    np.add.at(nrm, inv, data.nrm)
    np.add.at(uv, inv, data.uv)
    np.add.at(col, inv, data.col)
    pos /= cnt
    uv /= cnt
    col /= cnt
    nn = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = nrm / np.maximum(nn, 1e-6)
    t = inv[data.idx.reshape(-1, 3)]
    ok = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
    t = t[ok]
    if len(t):                                              # aynı üçgen iki kez kalmasın
        srt = np.sort(t, axis=1)
        _u, first = np.unique(srt, axis=0, return_index=True)
        t = t[np.sort(first)]
    return MS.MeshData(pos, t.reshape(-1), nrm, uv, col)


def simplify(data, ratio):
    """Üçgen sayısını yaklaşık `ratio` oranına indirir."""
    target = max(4, int(data.n_tris * ratio))
    lo, hi = 2, 256
    best = data
    for _ in range(10):
        mid = (lo + hi) // 2
        out = cluster(data, mid)
        if out.n_tris > target:
            hi = mid - 1
        else:
            best = out
            lo = mid + 1
        if lo > hi:
            break
    return best


def make_lods(data, ratios=(0.45, 0.15), distances=None, radius=None):
    """Yarıçapa göre uzaklıklar: LOD1 ~ 12×r, LOD2 ~ 30×r (ekranda kapladığı alana göre)."""
    r = radius or data.bounds().radius
    distances = distances or [max(20.0, r * 12), max(45.0, r * 30)]
    return [(d, simplify(data, q)) for d, q in zip(distances, ratios)]
