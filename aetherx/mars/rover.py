# -*- coding: utf-8 -*-
"""
ROVER (basınçlı, mürettebatlı keşif aracı — NASA'nın SEV kavramına benzer; oyundaki değerler OYUN DENGESİDİR)
Fizik (bisiklet modeli, yükseklik haritası üzerinde):
  * Motor kuvveti, fren, yuvarlanma direnci (μ·m·g), eğim bileşeni (m·g·sinθ) — g = 3,71 m/s² (NASA).
  * Hava direnci ihmal edilir: Mars atmosferi ~%1 yoğunlukta (gerçek), bu hızlarda etkisi çok küçüktür.
  * Direksiyon: hıza bağlı dönüş hızı; yüksek hızda keskin dönüş sınırlanır. El freni SPACE.
  * Çarpışma: dört köşe noktası dünya ızgarasında denetlenir; çarpınca durur, hafif hasar alır.
Enerji: batarya (oyun için küçültülmüş), motor gücü + yardımcı yük harcar; frende kısmi geri kazanım; Araç
Hangarı önündeki şarj noktasında dolar. Bitince "aksak mod": en çok 0,4 m/s.
Kontroller: W gaz · S fren/geri · A/D direksiyon · SPACE el freni · C kamera (takip / kokpit) · E in-bin.
"""
import math

import numpy as np

from ..colony3d import Mesh, pack_faces, _v
from ..core import events
from . import world as Wd

MASS = 3000.0
F_MOTOR = 6500.0
F_BRAKE = 9000.0
MU_ROLL = 0.05
V_MAX, V_REV = 8.0, 3.0
WHEELBASE = 3.0
STEER_MAX = 0.55
BATTERY_KWH = 1.5          # oyun dengesi: ~25 dk sürüş
AUX_W = 300.0
EFF = 0.85
CHARGE_PCT_S = 4.0
HALF_W, HALF_L = 1.25, 2.0


def _wheel(m, cx, cy, cz, r, w, col):
    """x ekseni boyunca sekizgen prizma teker."""
    k = 8
    rim = []
    for side in (-w / 2, w / 2):
        ring = [_v(cx + side, cy + r * math.cos(math.tau * q / k), cz + r * math.sin(math.tau * q / k)) for q in range(k)]
        rim.append(ring)
    c = _v(cx, cy, cz)
    for q in range(k):
        q2 = (q + 1) % k
        m.quad([rim[0][q], rim[0][q2], rim[1][q2], rim[1][q]], col, c)
    for side in (0, 1):
        ring = rim[side]
        for q in range(0, k - 2, 2):
            m.quad([ring[0], ring[q + 1], ring[q + 2], ring[min(k - 1, q + 3)]], (90, 92, 98), c)


def rover_mesh():
    m = Mesh()
    body, trim = (232, 230, 224), (60, 66, 80)
    m.box(0, 0, 0.75, 2.2, 3.6, 0.35, (150, 154, 162))                       # şasi
    m.box(0, -0.2, 1.1, 2.1, 2.6, 1.35, body, side_col=(220, 216, 208))     # kabin
    m.box(0, 1.35, 1.1, 2.0, 0.9, 0.9, body)                                 # burun
    m.panel([_v(-0.9, 1.55, 1.81), _v(0.9, 1.55, 1.81), _v(0.85, 2.15, 1.82), _v(-0.85, 2.15, 1.82)], (70, 120, 170), emit=0.3)
    m.panel([_v(-0.95, 1.3, 1.8), _v(0.95, 1.3, 1.8), _v(0.95, 2.1, 1.12), _v(-0.95, 2.1, 1.12)], (80, 130, 180), emit=0.25)
    m.box(0, -1.2, 2.45, 1.6, 1.2, 0.08, (34, 52, 110))                     # güneş paneli
    m.cyl(-0.7, -1.5, 2.45, 0.05, 0.9, (200, 200, 206), seg=4, cap=False)    # anten
    m.box(0, 1.82, 1.25, 1.7, 0.08, 0.25, trim)
    for wx in (-1.2, 1.2):
        for wz in (-1.3, 0.0, 1.3):
            _wheel(m, wx, 0.45, wz, 0.45, 0.4, (44, 46, 52))
    return m


class Rover:
    def __init__(self, world, x, z, heading=0.0):
        self.w = world
        self.x, self.z, self.heading = x, z, heading
        self.y = world.h(x, z)
        self.v = 0.0
        self.steer = 0.0
        self.battery = 100.0
        self.damage = 0.0
        self.occupied = False
        self.cam_mode = "chase"
        self.pitch = self.roll = 0.0
        self.odometer = 0.0
        self.power_kw = 0.0
        self.charging = False
        self._loc = None
        self.arrived = set()
        self.gear = "N"

    # ------------------------------------------------------------ fizik
    def corners(self, x, z, h):
        ca, sa = math.cos(h), math.sin(h)
        out = []
        for lx, lz in ((-HALF_W, -HALF_L), (HALF_W, -HALF_L), (HALF_W, HALF_L), (-HALF_W, HALF_L)):
            out.append((x + lx * ca + lz * sa, z - lx * sa + lz * ca))
        return out

    def hits(self, x, z, h):
        return any(self.w.is_blocked(cx, cz) for cx, cz in self.corners(x, z, h))

    def drive(self, throttle, steer_in, handbrake, dt):
        """throttle: -1..1 (S = fren, durunca geri), steer_in: -1..1."""
        fx, fz = math.sin(self.heading), math.cos(self.heading)
        # eğim: ileri yönde yükseklik farkı
        h0 = self.w.h(self.x - fx, self.z - fz)
        h1 = self.w.h(self.x + fx, self.z + fz)
        grade = (h1 - h0) / 2.0
        sin_t = grade / math.sqrt(1 + grade * grade)
        limp = self.battery <= 0.0
        motor = brake = 0.0
        if throttle > 0.05:
            if self.v < -0.2:
                brake = F_BRAKE * throttle
            else:
                motor = F_MOTOR * throttle
                self.gear = "D"
        elif throttle < -0.05:
            if self.v > 0.2:
                brake = F_BRAKE * -throttle
            else:
                motor = -F_MOTOR * 0.6 * -throttle
                self.gear = "R"
        if handbrake:
            brake = F_BRAKE * 1.2
        if limp:
            motor *= 0.15
        sgn = 1.0 if self.v > 0 else (-1.0 if self.v < 0 else 0.0)
        roll = MU_ROLL * MASS * Wd.GRAV * sgn
        a = (motor - brake * sgn - roll - MASS * Wd.GRAV * sin_t) / MASS
        nv = self.v + a * dt
        if sgn != 0 and nv * self.v < 0 and abs(motor) < 1:       # fren/yuvarlanma yön değiştirmez, durdurur
            nv = 0.0
        vmax = 0.4 if limp else V_MAX
        self.v = max(-V_REV, min(vmax, nv))
        if abs(self.v) < 0.05 and abs(motor) < 1:
            self.v = 0.0
            if throttle == 0:
                self.gear = "N"
        # direksiyon: yüksek hızda sınırlı
        lim = STEER_MAX / (1 + abs(self.v) * 0.12)
        target = steer_in * lim
        self.steer += (target - self.steer) * min(1.0, dt * 4.0)
        yaw = self.v * math.tan(self.steer) / WHEELBASE
        nh = self.heading - yaw * dt
        nx, nz = self.x + math.sin(nh) * self.v * dt, self.z + math.cos(nh) * self.v * dt
        if self.hits(nx, nz, nh):
            if abs(self.v) > 2.5:
                self.damage = min(100.0, self.damage + abs(self.v) * 1.5)
                events.emit("rover.crash", speed=abs(self.v))
            self.v = -self.v * 0.2
        else:
            self.odometer += math.hypot(nx - self.x, nz - self.z)
            self.x, self.z, self.heading = nx, nz, nh
        self.x = max(-Wd.HALF + 3, min(Wd.HALF - 3, self.x))
        self.z = max(-Wd.HALF + 3, min(Wd.HALF - 3, self.z))
        # gövde eğimi (teker yüksekliklerinden)
        c = self.corners(self.x, self.z, self.heading)
        hs = [self.w.h(px, pz) for px, pz in c]
        self.y = sum(hs) / 4
        self.pitch = math.atan2((hs[2] + hs[3]) - (hs[0] + hs[1]), 2 * 2 * HALF_L)
        self.roll = math.atan2((hs[1] + hs[2]) - (hs[0] + hs[3]), 2 * 2 * HALF_W)
        # enerji
        p_mech = max(0.0, motor * self.v)
        regen = max(0.0, brake * abs(self.v)) * 0.3
        self.power_kw = (p_mech / EFF + AUX_W - regen) / 1000.0
        self.battery = max(0.0, min(100.0, self.battery - self.power_kw * dt / 3600.0 / BATTERY_KWH * 100.0))
        if self.battery <= 0 and not limp:
            events.emit("rover.battery_empty")

    def update(self, dt):
        # şarj: Araç Hangarı kapısı önünde dururken
        hx, hz = self.w.door(self.w.structure("hangar"))
        self.charging = abs(self.v) < 0.1 and math.hypot(self.x - hx, self.z - hz) < 9.0
        if self.charging:
            self.battery = min(100.0, self.battery + CHARGE_PCT_S * dt)
        if self.occupied:
            for zn in self.w.zones:
                if math.hypot(self.x - zn["x"], self.z - zn["z"]) < zn["r"] and zn["key"] not in self.arrived:
                    self.arrived.add(zn["key"])
                    events.emit("rover.arrived", target=zn["key"])
                    events.emit("mars.zone_visited", zone=zn["key"])
            for s in self.w.structures:
                dx, dz = self.w.door(s)
                if math.hypot(self.x - dx, self.z - dz) < 8 and s["key"] not in self.arrived:
                    self.arrived.add(s["key"])
                    events.emit("rover.arrived", target=s["key"])
            # bölgeden çıkınca tekrar sayılabilsin
            self.arrived = {k for k in self.arrived if self._near(k)}

    def _near(self, key):
        zn = next((z for z in self.w.zones if z["key"] == key), None)
        if zn:
            return math.hypot(self.x - zn["x"], self.z - zn["z"]) < zn["r"] + 4
        s = self.w.structure(key)
        dx, dz = self.w.door(s)
        return math.hypot(self.x - dx, self.z - dz) < 12

    # ------------------------------------------------------------ çizim
    def pack(self):
        if self._loc is None:
            self._loc = pack_faces(rover_mesh().faces)
        loc = self._loc
        # eğim: önce pitch (x ekseni), roll (z ekseni), sonra yön (y)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        cr, sr = math.cos(self.roll), math.sin(self.roll)
        Rp = np.array(((1, 0, 0), (0, cp, -sp), (0, sp, cp)), np.float32)
        Rr = np.array(((cr, sr, 0), (-sr, cr, 0), (0, 0, 1)), np.float32)
        ca, sa = math.cos(self.heading), math.sin(self.heading)
        Ry = np.array(((ca, 0, -sa), (0, 1, 0), (sa, 0, ca)), np.float32)
        R = Rp @ Rr @ Ry
        t = np.array((self.x, self.y, self.z), np.float32)
        out = dict(loc)
        out["P"] = loc["P"] @ R + t
        out["inner"] = loc["inner"] @ R + t
        out["cen"] = loc["cen"] @ R + t
        out["n"] = loc["n"] @ R
        return out

    def to_dict(self):
        return {"x": round(self.x, 2), "z": round(self.z, 2), "heading": round(self.heading, 3), "battery": round(self.battery, 1),
                "damage": round(self.damage, 1), "odometer": round(self.odometer, 1)}

    @classmethod
    def from_dict(cls, world, d):
        r = cls(world, d["x"], d["z"], d.get("heading", 0.0))
        r.battery, r.damage, r.odometer = d.get("battery", 100.0), d.get("damage", 0.0), d.get("odometer", 0.0)
        return r
