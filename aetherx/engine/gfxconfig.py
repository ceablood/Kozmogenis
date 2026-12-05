# -*- coding: utf-8 -*-
"""
GPU GRAFİK AYARLARI
Oyuncunun AYARLAR > 3B MOTOR sayfasında seçtiği değerler (settings.py'deki gpu_* anahtarları) çiziciye burada uygulanır.
Her değer gerçek bir düğmeye bağlıdır:
  gpu_shadows   0 kapalı | 1024 | 1536 | 2048 | 3072  → CascadedShadows.enabled / set_size
  gpu_ssao      SSAO geçişi (PostFX.ssao)
  gpu_rays      güneş ışık hüzmeleri (PostFX.rays)
  gpu_bloom     parlama şiddeti çarpanı (PostFX.bloom_k = taban × değer; 0 = kapalı)
  gpu_fxaa      kenar yumuşatma geçişi (PostFX.fxaa)
  gpu_view      görüş mesafesi (m): Renderer.view_dist ve kamera uzak düzlemi
  gpu_scale     iç çözünürlük ölçeği (0,5–1,0); 0 = DİNAMİK (hedef kare süresine göre kendini ayarlar)
  gpu_target    dinamik çözünürlüğün hedef FPS'i (30/45/60)
  gpu_particles parçacık yoğunluğu çarpanı
  gpu_interiors yapı paneli açıkken iç mekânı göster
  gpu_autoexp   göz uyumu (exposure.AutoExposure; düşük kalitede kapalı)
  gpu_flare     mercek parlaması (lensflare.LensFlare; düşük kalitede kapalı)
  gpu_mblur     kamera hareket bulanıklığı (motionblur.MotionBlur; varsayılan kapalı)
  gpu_volume    hacimsel ışık / gölge perdeleri (volumetric.VolumetricLight; yalnız yüksek/ultra)
  gpu_occlusion donanım örtülme ayıklaması (occlusion.OcclusionCuller; düşük kalitede kapalı)
  gpu_taa       zamansal kenar yumuşatma (taa.TemporalAA; varsayılan kapalı, açıkken FXAA devre dışı)
"auto" değeri olan alanlar kalite kademesinin varsayılanını korur.
"""
from . import renderer as R
from .shadows import SIZES

DEFAULTS = {"gpu_shadows": "auto", "gpu_ssao": True, "gpu_rays": True, "gpu_bloom": 1.0, "gpu_fxaa": True, "gpu_view": "auto",
            "gpu_scale": "auto", "gpu_target": 45, "gpu_particles": 1.0, "gpu_interiors": True,
            "gpu_autoexp": True, "gpu_flare": True, "gpu_mblur": False, "gpu_taa": False, "gpu_volume": True,
            "gpu_occlusion": True}
SHADOW_CHOICES = ("auto", 0, 1024, 2048, 3072)
VIEW_CHOICES = ("auto", 160, 260, 420, 600)
SCALE_CHOICES = ("auto", 0, 0.67, 0.8, 1.0)
TARGET_CHOICES = (30, 45, 60)
BLOOM_BASE = 0.06


class DynamicResolution:
    """Kare süresini izleyip iç çözünürlüğü 0,5–1,0 arasında ayarlar. Ani sıçramalara tepki vermemek için üstel
    ortalama kullanılır; değişiklik en sık 0,5 sn'de bir ve %5'lik adımlarla yapılır (her değişim hedefleri yeniden
    kurar — sık yapılırsa kendisi takılma yaratır)."""

    def __init__(self, target_fps=45, lo=0.5, hi=1.0):
        self.target_ms = 1000.0 / target_fps
        self.lo, self.hi = lo, hi
        self.scale = hi
        self.avg = None
        self.cool = 0.0

    def update(self, frame_ms, dt):
        self.avg = frame_ms if self.avg is None else self.avg * 0.9 + frame_ms * 0.1
        self.cool -= dt
        if self.cool > 0:
            return self.scale
        r = self.avg / self.target_ms
        new = self.scale
        if r > 1.08:
            new = self.scale - 0.05
        elif r < 0.8:
            new = self.scale + 0.05
        new = round(min(self.hi, max(self.lo, new)), 2)
        if new != self.scale:
            self.scale = new
            self.cool = 0.5
        return self.scale


class GpuGraphics:
    def __init__(self, get=None):
        self.get = get or (lambda k: DEFAULTS[k])
        self.dyn = None

    def value(self, k):
        try:
            v = self.get(k)
        except KeyError:
            v = None
        return DEFAULTS[k] if v is None else v

    def apply(self, view):
        """MarsView'a (renderer, kamera, parçacıklar) uygula. Her kare çağrılması ucuzdur (yalnız değişeni kurar)."""
        r = view.r
        q = r.quality
        sh = self.value("gpu_shadows")
        if sh == 0:
            r.shadows.enabled = False
        else:
            r.shadows.enabled = True
            r.shadows.set_size(SIZES.get(q, 2048) if sh == "auto" else int(sh))
        r.post.ssao = bool(self.value("gpu_ssao")) and q != "low"
        r.post.rays = bool(self.value("gpu_rays")) and q != "low"
        r.post.bloom_k = BLOOM_BASE * float(self.value("gpu_bloom"))
        r.post.fxaa = bool(self.value("gpu_fxaa"))
        ae = bool(self.value("gpu_autoexp")) and q != "low"
        if ae and not r.post.autoexp.enabled:
            r.post.autoexp.reset = True
        r.post.autoexp.enabled = ae
        r.post.flare.enabled = bool(self.value("gpu_flare")) and q != "low"
        mb = bool(self.value("gpu_mblur"))
        if mb and not r.post.mblur.enabled:
            r.post.mblur.reset = True
        r.post.mblur.enabled = mb
        r.volume.enabled = bool(self.value("gpu_volume")) and q in ("high", "ultra")
        if r.occlusion is not None:
            r.occlusion.enabled = bool(self.value("gpu_occlusion"))
        taa = bool(self.value("gpu_taa"))
        if taa and not r.post.taa.enabled:
            r.post.taa.reset = True
        r.post.taa.enabled = taa
        vd = self.value("gpu_view")
        r.view_dist = R.VIEW_DIST.get(q, 300.0) if vd == "auto" else float(vd)
        view.cam.far = max(600.0, r.view_dist * 3.5)
        sc = self.value("gpu_scale")
        if sc == 0:
            tgt = int(self.value("gpu_target"))
            if self.dyn is None or abs(self.dyn.target_ms - 1000.0 / tgt) > 1e-6:
                self.dyn = DynamicResolution(tgt)
        else:
            self.dyn = None
            r.render_scale = R.RENDER_SCALE.get(q, 1.0) if sc == "auto" else float(sc)
        if hasattr(view, "particles"):
            view.particles.k = view.particles.base_k * float(self.value("gpu_particles"))

    def frame(self, view, frame_ms, dt):
        """Dinamik çözünürlük açıksa ölçeği güncelle (çizimden sonra, ölçülen kare süresiyle)."""
        if self.dyn is not None:
            view.r.render_scale = self.dyn.update(frame_ms, dt)
        return view.r.render_scale
