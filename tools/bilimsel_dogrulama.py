# -*- coding: utf-8 -*-
"""
BİLİMSEL DOĞRULAMA: oyunun yörünge hesaplarını (aetherx/orbital.py) yayımlanmış değerlerle karşılaştırır.
  python3 tools/bilimsel_dogrulama.py         tabloyu yazdırır, docs/bilimsel_dogrulama.csv dosyasını yazar
Bir satır toleransı aşarsa çıkış kodu 1 olur. Yalnız standart kütüphane kullanır; herkes yineleyebilir.
"""
import csv
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from aetherx import orbital as O  # noqa: E402

NSSDC = "NASA NSSDC Gezegen Bilgi Tablosu"
MU, RE = O.MU_EARTH, O.R_EARTH


def year_days(p):
    return O.period(O.MU_SUN, O.A_AU[p] * O.AU) / O.DAY


def rows():
    """(nicelik, birim, model, yayımlanmış değer, kaynak, tolerans %)"""
    return [
        ("Venüs yılı", "gün", year_days("venus"), 224.7, NSSDC, 1),
        ("Dünya yılı", "gün", year_days("earth"), 365.2, NSSDC, 1),
        ("Mars yılı", "gün", year_days("mars"), 687.0, NSSDC, 1),
        ("Jüpiter yılı", "gün", year_days("jupiter"), 4331.0, NSSDC, 1),
        ("Satürn yılı", "gün", year_days("saturn"), 10747.0, NSSDC, 1),
        ("Plüton yılı", "gün", year_days("pluto"), 90560.0, NSSDC, 1),
        ("Yer eşzamanlı dönem (35.786 km)", "saat", O.period(MU, RE + 35786e3) / 3600, 23.934, "Dünya yıldız günü, NASA NSSDC", 1),
        ("GPS dönemi (20.200 km)", "saat", O.period(MU, RE + 20200e3) / 3600, 11.967, "yarım yıldız günü (GPS yörünge tanımı)", 1),
        ("Dünya'dan kaçış hızı", "km/s", math.sqrt(2 * MU / RE) / 1000, 11.2, NSSDC, 1),
    ]


def main():
    data, bad = [], 0
    for name, unit, model, ref, src, tol in rows():
        err = (model - ref) / ref * 100
        bad += abs(err) > tol
        data.append((name, unit, round(model, 3), ref, round(err, 2), tol, src))
        print(f"{'TAMAM' if abs(err) <= tol else 'HATA '} {name:34} model {model:11.3f}  yayın {ref:9} {unit:5} fark %{err:+.2f}")
    with open(os.path.join(ROOT, "docs", "bilimsel_dogrulama.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(("nicelik", "birim", "model", "yayimlanmis", "fark_yuzde", "tolerans_yuzde", "kaynak"))
        w.writerows(data)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
