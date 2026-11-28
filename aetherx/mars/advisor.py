# -*- coding: utf-8 -*-
"""
NOVA MARS DANIŞMANI — destekleyici yapay zekâ (oyunu yönetmez)
Yetki sınırı: danışman oyunun durumunu DOĞRUDAN okumaz ve hiçbir şeyi değiştirmez. Keşif ekranı ona yalnız
`snapshot()` ile seçilmiş, salt okunur bir özet verir; danışman da yalnız tanımlı işlevlerle yanıt döndürür:
  report(s)        — durum özeti (oyun verisi)
  suggest(s)       — sıradaki en yararlı adım (kurallı karar + gerekçe)
  npc_bias(s)      — NPC görev ağırlıkları için öneri (ör. batarya düşükse mühendis hangara)
  explain(topic)   — gerçek bilgi (kaynaklı) ya da oyun yardımı
Her satır türüyle döner: ("real" | "sim" | "ai", metin) — ekran bunları ayrı etiketlerle gösterir.
"""
from .missions import BY_ID

REAL = {
    "o2": "Mars atmosferi ~%95 CO₂ ve ~6 mbar basınçlıdır; insan basınçlı kıyafet olmadan nefes alamaz (NASA).",
    "battery": "Mars'ta güneş ışınımı Dünya'nın ~%43'üdür; toz fırtınaları güneş enerjisini haftalarca düşürebilir (NASA/JPL).",
    "orbit": "Alçak Mars yörüngesi için ~3,4–3,5 km/s yatay hız gerekir; Mars'tan kaçış hızı ~5,03 km/s (NASA).",
    "samples": "Perseverance, Jezero Krateri'nde topladığı kaya örneklerini tüplere mühürleyip yüzeye bırakır; Dünya'ya "
               "getirilmeleri planlanmaktadır (NASA Mars Örnek Getirme).",
}


def snapshot(scene):
    """Danışmana verilecek EN AZ veri: sayılar ve kimlikler; oyun nesnelerine başvuru yok."""
    st = scene.st
    mm = getattr(scene, "missions", None)
    rv = getattr(scene, "rover", None)
    act = []
    if mm is not None:
        for mid in mm.active():
            act.append((mid, [(lab, have, need) for lab, have, need in mm.progress_text(mid)]))
    return {
        "hour": scene.hour(), "o2": st["o2"], "samples": sum(st["samples"].values()), "analyzed": st["analyzed"],
        "visited": list(st["visited"]), "active": act, "available": (mm.available() if mm else []),
        "mode": scene.mode, "battery": rv.battery if rv else None, "damage": rv.damage if rv else None,
        "fuel": scene.game.s.get("fuel", 0),
    }


def report(s):
    out = [("sim", f"Kıyafet oksijeni %{s['o2']:.0f} · bekleyen numune {s['samples']} · analiz edilen {s['analyzed']}")]
    if s["battery"] is not None:
        out.append(("sim", f"Rover bataryası %{s['battery']:.0f} · araç durumu %{100 - s['damage']:.0f}"))
    out.append(("sim", f"Ajans yakıt deposu: {s['fuel']:.0f} birim (fırlatma 40 ister)"))
    for mid, objs in s["active"]:
        left = [lab for lab, have, need in objs if have < need]
        out.append(("sim", f"Görev «{BY_ID[mid][1]}»: kalan — {', '.join(left) or 'yok'}"))
    return out


def suggest(s):
    """Kurallı öncelik sırası; ilk uyan öneri + gerekçe (NOVA YORUMU) + ilgili gerçek bilgi."""
    if s["o2"] < 25 and s["mode"] == "foot":
        return [("ai", "Önce oksijen: en yakın yaşam alanına git ve kıyafetini doldur. Diğer işler bekleyebilir."),
                ("real", REAL["o2"])]
    if s["battery"] is not None and s["battery"] < 25:
        return [("ai", "Rover bataryası düşük. Uzak bölgelere çıkmadan Araç Hangarı önünde şarj et."), ("real", REAL["battery"])]
    if s["samples"] > 0:
        return [("ai", f"Elinde {s['samples']} numune var: Laboratuvar'da analiz edersen RP kazanır, görevlerin ilerler."),
                ("real", REAL["samples"])]
    for mid, objs in s["active"]:
        for lab, have, need in objs:
            if have < need:
                return [("ai", f"Sıradaki adım: «{lab}» ({BY_ID[mid][1]}). Haritada (M) yerini görebilirsin.")]
    if s["available"]:
        m = BY_ID[s["available"][0]]
        role = {"scientist": "bilim insanı", "engineer": "mühendis", "pilot": "pilot"}.get(m[2], m[2])
        return [("ai", f"Yeni görev için bir {role} ile konuş: «{m[1]}».")]
    if s["fuel"] >= 40:
        return [("ai", "Bütün görevler bitti gibi. Roket Alanı'ndan bir yörünge denemesi yapabilirsin."), ("real", REAL["orbit"])]
    return [("ai", "Koloni sakin. Keşif bölgelerini gezip numune toplamak her zaman işe yarar.")]


def npc_bias(s):
    """NPC görev ağırlığı çarpanları: {(rol, yer): çarpan}. Yalnız öneri; NPC modülü kendi kararını verir."""
    b = {}
    if s["battery"] is not None and s["battery"] < 30:
        b[("engineer", "hangar")] = 3.0
    if s["samples"] > 0:
        b[("scientist", "lab")] = 2.0
    if s["fuel"] >= 40:
        b[("pilot", "pad")] = 1.5
    return b
