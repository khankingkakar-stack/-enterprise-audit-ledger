import math
import os
import random
import struct
import tempfile
import wave

from kivy.app import App
from kivy.clock import Clock
from kivy.core.audio import SoundLoader
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Mesh, Rectangle, Triangle
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label

Window.clearcolor = (0.05, 0.14, 0.30, 1.0)

FOV_FACTOR = 0.88
MAX_Z = 135.0
SUN_DIR = (0.46, 0.78, -0.42)


def vec_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vec_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vec_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vec_norm(v):
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def lerp3(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    )


def build_wav_sounds():
    """Synthesize clean offline mobile sound effects with zero permissions."""
    sounds = {}
    tmp_dir = tempfile.gettempdir()
    sr = 22050

    specs = {
        "ring": (0.22, lambda t: math.sin(2 * math.pi * (580 + 520 * t) * t) * math.exp(-t * 9)),
        "laser": (0.14, lambda t: math.sin(2 * math.pi * (1150 - 6500 * t) * t) * math.exp(-t * 18)),
        "boom": (0.32, lambda t: (random.uniform(-1, 1) * 0.7 + math.sin(2 * math.pi * 85 * t)) * math.exp(-t * 8)),
    }

    for name, (dur, fn) in specs.items():
        path = os.path.join(tmp_dir, f"wk_sky_{name}.wav")
        if not os.path.exists(path):
            n_samples = int(sr * dur)
            with wave.open(path, "w") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                frames = bytearray()
                for i in range(n_samples):
                    val = max(-0.95, min(0.95, fn(i / sr)))
                    frames.extend(struct.pack("<h", int(val * 32767)))
                wf.writeframes(bytes(frames))
        snd = SoundLoader.load(path)
        if snd:
            sounds[name] = snd
    return sounds


class WaleedSkyAce3D(FloatLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.sounds = build_wav_sounds()
        self.sound_on = True
        self.cockpit_mode = False
        self.state = "TITLE"  # TITLE | PLAY | OVER

        # Touch Flight Stick State
        self.stick_active = False
        self.stick_origin = (0.0, 0.0)
        self.stick_pos = (0.0, 0.0)
        self.input_x = 0.0
        self.input_y = 0.0
        self.turbo_active = False

        # Keyboard support for testing on Windows PC
        self.keys_down = set()
        Window.bind(on_key_down=self._on_key_down, on_key_up=self._on_key_up)

        self.reset_flight(keep_title=True)
        self._build_ui()
        Clock.schedule_interval(self.update, 1.0 / 60.0)

    def _build_ui(self):
        # Top-Left HUD Telemetry
        self.hud_label = Label(
            text="",
            pos_hint={"x": 0.02, "top": 0.985},
            size_hint=(0.62, 0.07),
            halign="left",
            valign="middle",
            bold=True,
            font_size="16sp",
            color=(1, 1, 1, 1),
        )
        self.hud_label.bind(size=lambda inst, val: setattr(inst, "text_size", val))
        self.add_widget(self.hud_label)

        # Top-Right Camera & Audio Buttons
        self.btn_cam = Button(
            text="CAM: 3D CHASE",
            pos_hint={"right": 0.98, "top": 0.98},
            size_hint=(0.17, 0.065),
            background_color=(0.12, 0.35, 0.65, 0.85),
            bold=True,
            font_size="13sp",
        )
        self.btn_cam.bind(on_release=self.toggle_camera)
        self.add_widget(self.btn_cam)

        self.btn_snd = Button(
            text="SFX: ON",
            pos_hint={"right": 0.80, "top": 0.98},
            size_hint=(0.12, 0.065),
            background_color=(0.12, 0.45, 0.45, 0.85),
            bold=True,
            font_size="13sp",
        )
        self.btn_snd.bind(on_release=self.toggle_sound)
        self.add_widget(self.btn_snd)

        # Bottom-Right Android Touch Action Buttons (FIRE + TURBO)
        self.btn_fire = Button(
            text="FIRE",
            pos_hint={"right": 0.97, "y": 0.05},
            size_hint=(0.14, 0.14),
            background_color=(0.90, 0.25, 0.25, 0.85),
            bold=True,
            font_size="16sp",
        )
        self.btn_fire.bind(on_press=lambda *_: self.fire_laser())
        self.add_widget(self.btn_fire)

        self.btn_turbo = Button(
            text="TURBO",
            pos_hint={"right": 0.81, "y": 0.05},
            size_hint=(0.14, 0.14),
            background_color=(0.95, 0.60, 0.10, 0.85),
            bold=True,
            font_size="15sp",
        )
        self.btn_turbo.bind(on_press=lambda *_: setattr(self, "turbo_active", True))
        self.btn_turbo.bind(on_release=lambda *_: setattr(self, "turbo_active", False))
        self.add_widget(self.btn_turbo)

        # Center Title / Launch / Restart Overlay
        self.title_lbl = Label(
            text="[b][color=#FFD83B]WALEED KHAN GAMES[/color][/b]\n[size=20sp]3D SKY ACE • ANDROID EDITION[/size]",
            markup=True,
            pos_hint={"center_x": 0.5, "center_y": 0.64},
            size_hint=(0.9, 0.22),
            halign="center",
            font_size="34sp",
        )
        self.add_widget(self.title_lbl)

        self.sub_lbl = Label(
            text="Drag Left Side to Fly • Tap FIRE to Blast Drones • Hold TURBO",
            pos_hint={"center_x": 0.5, "center_y": 0.48},
            size_hint=(0.9, 0.08),
            halign="center",
            font_size="15sp",
            color=(0.88, 0.96, 1.0, 1.0),
        )
        self.add_widget(self.sub_lbl)

        self.btn_start = Button(
            text="TAKE OFF",
            pos_hint={"center_x": 0.5, "center_y": 0.34},
            size_hint=(0.30, 0.11),
            background_color=(0.10, 0.72, 0.42, 0.95),
            bold=True,
            font_size="20sp",
        )
        self.btn_start.bind(on_release=self.start_game)
        self.add_widget(self.btn_start)

    def play_sfx(self, name):
        if self.sound_on and name in self.sounds:
            snd = self.sounds[name]
            snd.stop()
            snd.play()

    def toggle_camera(self, *_):
        self.cockpit_mode = not self.cockpit_mode
        self.btn_cam.text = "CAM: COCKPIT" if self.cockpit_mode else "CAM: 3D CHASE"

    def toggle_sound(self, *_):
        self.sound_on = not self.sound_on
        self.btn_snd.text = "SFX: ON" if self.sound_on else "SFX: OFF"

    def start_game(self, *_):
        self.reset_flight(keep_title=False)
        self.state = "PLAY"
        self.title_lbl.opacity = 0
        self.sub_lbl.opacity = 0
        self.btn_start.opacity = 0
        self.btn_start.disabled = True

    def reset_flight(self, keep_title=False):
        self.plane_x = 0.0
        self.plane_y = 4.6
        self.plane_vx = 0.0
        self.plane_vy = 0.0
        self.cam_roll = 0.0
        self.cam_pitch = 0.0
        self.speed = 23.0
        self.world_z = 0.0
        self.score = 0
        self.shields = 4
        self.hit_flash = 0.0
        self.lasers = []
        self.particles = []

        self.rings = [
            {
                "x": random.uniform(-6.2, 6.2),
                "y": random.uniform(2.5, 7.8),
                "z": 36.0 + i * 12.0,
                "r": 2.2,
                "spin": random.uniform(0, math.tau),
                "passed": False,
            }
            for i in range(9)
        ]

        self.drones = [
            {
                "x": random.uniform(-7.5, 7.5),
                "y": random.uniform(2.2, 8.0),
                "z": 52.0 + i * 18.0,
                "r": 1.15,
                "phase": random.uniform(0, math.tau),
                "alive": True,
            }
            for i in range(6)
        ]

        self.clouds = [
            [random.uniform(-26, 26), random.uniform(10.0, 17.0), random.uniform(18, MAX_Z), random.uniform(2.4, 4.2)]
            for _ in range(14)
        ]

        if not keep_title:
            self.state = "PLAY"

    def fire_laser(self):
        if self.state != "PLAY":
            return
        self.play_sfx("laser")
        for wing_off in (-0.85, 0.85):
            self.lasers.append({
                "x": self.plane_x + wing_off,
                "y": self.plane_y - 0.05,
                "z": 5.4,
            })

    def _on_key_down(self, win, key, scancode, codepoint, modifiers):
        self.keys_down.add(key)
        if key == 32:  # Space
            if self.state in ("TITLE", "OVER"):
                self.start_game()
            else:
                self.fire_laser()
        elif key == 99:  # C
            self.toggle_camera()

    def _on_key_up(self, win, key, scancode):
        self.keys_down.discard(key)

    def on_touch_down(self, touch):
        if super().on_touch_down(touch):
            return True
        if self.state == "PLAY" and touch.x < self.width * 0.65:
            self.stick_active = True
            self.stick_origin = (touch.x, touch.y)
            self.stick_pos = (touch.x, touch.y)
            touch.ud["flight_stick"] = True
            return True
        return False

    def on_touch_move(self, touch):
        if touch.ud.get("flight_stick"):
            dx = touch.x - self.stick_origin[0]
            dy = touch.y - self.stick_origin[1]
            max_r = min(self.width, self.height) * 0.16
            dist = math.hypot(dx, dy)
            if dist > max_r and dist > 0:
                dx = dx / dist * max_r
                dy = dy / dist * max_r
            self.stick_pos = (self.stick_origin[0] + dx, self.stick_origin[1] + dy)
            self.input_x = dx / max_r
            self.input_y = dy / max_r
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.ud.get("flight_stick"):
            self.stick_active = False
            self.input_x = 0.0
            self.input_y = 0.0
            return True
        return super().on_touch_up(touch)

    def terrain_h(self, x, zw):
        ax = abs(x)
        if ax < 8.5:
            return 0.0
        slope = min(1.0, (ax - 8.5) / 14.0)
        h = math.sin(x * 0.23 + zw * 0.07) * 4.2 + math.cos(x * 0.14 - zw * 0.05) * 2.8 + 4.0
        return max(0.0, h * slope)

    def project(self, x, y, z, cam_x, cam_y, cam_roll, cam_pitch):
        rx = x - cam_x
        ry = y - cam_y
        rz = z

        cp, sp = math.cos(cam_pitch), math.sin(cam_pitch)
        py = ry * cp - rz * sp
        pz = ry * sp + rz * cp
        if pz <= 0.25:
            pz = 0.25

        cr, sr = math.cos(cam_roll), math.sin(cam_roll)
        tx = rx * cr - py * sr
        ty = rx * sr + py * cr

        fov = min(self.width, self.height) * FOV_FACTOR
        scale = fov / pz
        sx = self.width * 0.5 + tx * scale
        sy = self.height * 0.5 + ty * scale
        return sx, sy, pz, scale

    def push_quad(self, verts_list, idx_list, pts_3d, base_col, fog_col, cam_x, cam_y, cam_roll, cam_pitch):
        e1 = vec_sub(pts_3d[1], pts_3d[0])
        e2 = vec_sub(pts_3d[2], pts_3d[0])
        normal = vec_norm(vec_cross(e1, e2))
        ndotl = vec_dot(normal, SUN_DIR)
        light = 0.60 + 0.62 * max(0.0, ndotl) - 0.15 * max(0.0, -ndotl)

        lit = (
            max(0.0, min(1.0, base_col[0] * light)),
            max(0.0, min(1.0, base_col[1] * light)),
            max(0.0, min(1.0, base_col[2] * light)),
        )

        projected = []
        avg_z = 0.0
        for p in pts_3d:
            sx, sy, pz, _ = self.project(p[0], p[1], p[2], cam_x, cam_y, cam_roll, cam_pitch)
            projected.append((sx, sy))
            avg_z += pz
        avg_z /= len(pts_3d)

        fog_t = max(0.0, min(1.0, (avg_z / MAX_Z) ** 1.4))
        fc = lerp3(lit, fog_col, fog_t)

        base_idx = len(verts_list) // 8
        for sx, sy in projected:
            verts_list.extend([sx, sy, 0.0, 0.0, fc[0], fc[1], fc[2], 1.0])

        if len(projected) == 4:
            idx_list.extend([base_idx, base_idx + 1, base_idx + 2, base_idx, base_idx + 2, base_idx + 3])
        elif len(projected) == 3:
            idx_list.extend([base_idx, base_idx + 1, base_idx + 2])

    def update(self, dt):
        dt = min(0.05, dt)
        now = Clock.get_time()

        # Merge touch stick + optional keyboard arrows/WASD
        kx = (1.0 if 275 in self.keys_down or 100 in self.keys_down else 0.0) - (
            1.0 if 276 in self.keys_down or 97 in self.keys_down else 0.0
        )
        ky = (1.0 if 273 in self.keys_down or 119 in self.keys_down else 0.0) - (
            1.0 if 274 in self.keys_down or 115 in self.keys_down else 0.0
        )
        mx = max(-1.0, min(1.0, self.input_x + kx))
        my = max(-1.0, min(1.0, self.input_y + ky))

        if self.state == "TITLE":
            self.plane_x = math.sin(now * 1.1) * 4.5
            self.plane_y = 4.8 + math.cos(now * 1.6) * 1.1
            self.plane_vx = math.cos(now * 1.1) * 4.9
            self.plane_vy = -math.sin(now * 1.6) * 1.7
            self.world_z += 22.0 * dt
            self.cam_roll = -self.plane_vx * 0.015
            self.cam_pitch = self.plane_vy * 0.012
        elif self.state == "PLAY":
            target_spd = 36.0 if self.turbo_active else 23.5
            self.speed += (target_spd - self.speed) * min(1.0, dt * 4.5)

            self.plane_vx += (mx * 10.5 - self.plane_vx) * min(1.0, dt * 8.5)
            self.plane_vy += (my * 8.5 - self.plane_vy) * min(1.0, dt * 8.5)

            self.plane_x = max(-8.8, min(8.8, self.plane_x + self.plane_vx * dt))
            self.plane_y = max(1.2, min(9.8, self.plane_y + self.plane_vy * dt))

            self.cam_roll += (-self.plane_vx * 0.016 - self.cam_roll) * min(1.0, dt * 7.5)
            self.cam_pitch += (self.plane_vy * 0.013 - self.cam_pitch) * min(1.0, dt * 7.5)

            self.world_z += self.speed * dt
            self.score += int(self.speed * dt * 6)

            # Update Lasers
            for lsr in self.lasers[:]:
                lsr["z"] += 95.0 * dt
                if lsr["z"] > MAX_Z:
                    self.lasers.remove(lsr)

            # Golden Rings
            for r in self.rings:
                r["z"] -= self.speed * dt
                r["spin"] += dt * 2.0
                if not r["passed"] and 3.5 <= r["z"] <= 5.5:
                    if math.hypot(r["x"] - self.plane_x, r["y"] - self.plane_y) < r["r"] + 0.75:
                        r["passed"] = True
                        self.score += 150
                        self.play_sfx("ring")
                if r["z"] < 1.0:
                    r["z"] = MAX_Z
                    r["x"] = random.uniform(-6.2, 6.2)
                    r["y"] = random.uniform(2.5, 7.8)
                    r["passed"] = False

            # 3D Enemy Drones (Shoot with FIRE or dodge)
            for d in self.drones:
                d["z"] -= self.speed * 1.15 * dt
                d["phase"] += dt * 2.5
                dx_pos = d["x"] + math.sin(d["phase"]) * 1.4
                dy_pos = d["y"] + math.cos(d["phase"] * 1.3) * 0.5

                if d["alive"]:
                    # Check Laser Hits
                    for lsr in self.lasers[:]:
                        if abs(lsr["z"] - d["z"]) < 3.2 and math.hypot(lsr["x"] - dx_pos, lsr["y"] - dy_pos) < d["r"] + 0.7:
                            d["alive"] = False
                            self.score += 250
                            self.play_sfx("boom")
                            if lsr in self.lasers:
                                self.lasers.remove(lsr)
                            for _ in range(14):
                                self.particles.append({
                                    "x": dx_pos,
                                    "y": dy_pos,
                                    "z": d["z"],
                                    "vx": random.uniform(-6, 6),
                                    "vy": random.uniform(-6, 6),
                                    "vz": random.uniform(-6, 6),
                                    "life": 0.45,
                                })
                            break

                if d["alive"] and 3.8 <= d["z"] <= 5.2:
                    if math.hypot(dx_pos - self.plane_x, dy_pos - self.plane_y) < d["r"] + 0.45:
                        self.shields -= 1
                        self.hit_flash = 0.35
                        self.play_sfx("boom")
                        d["z"] = MAX_Z
                        if self.shields <= 0:
                            self.state = "OVER"
                            self.title_lbl.text = f"[b][color=#FF5555]MISSION COMPLETE[/color][/b]\n[size=22sp]FINAL SCORE: {self.score}[/size]"
                            self.sub_lbl.text = "WALEED KHAN GAMES • TAP BELOW TO FLY AGAIN"
                            self.btn_start.text = "FLY AGAIN"
                            self.title_lbl.opacity = 1
                            self.sub_lbl.opacity = 1
                            self.btn_start.opacity = 1
                            self.btn_start.disabled = False

                if d["z"] < 1.0:
                    d["z"] = MAX_Z
                    d["x"] = random.uniform(-7.5, 7.5)
                    d["y"] = random.uniform(2.2, 8.0)
                    d["alive"] = True

            for cl in self.clouds:
                cl[2] -= self.speed * 0.8 * dt
                if cl[2] < 2.0:
                    cl[0] = random.uniform(-26, 26)
                    cl[1] = random.uniform(10.0, 17.0)
                    cl[2] = MAX_Z

        for p in self.particles[:]:
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["z"] += p["vz"] * dt
            p["life"] -= dt
            if p["life"] <= 0:
                self.particles.remove(p)

        if self.hit_flash > 0:
            self.hit_flash = max(0.0, self.hit_flash - dt)

        self.hud_label.text = (
            f"WALEED KHAN GAMES  |  SCORE: {self.score}  |  "
            f"SHIELDS: {'♥ ' * max(0, self.shields)}  |  ALT: {int(self.plane_y * 120)} FT"
        )
        self.render_3d_scene()

    def render_3d_scene(self):
        self.canvas.before.clear()
        w, h = self.width, self.height
        cam_x = self.plane_x if self.cockpit_mode else self.plane_x * 0.68
        cam_y = self.plane_y + (0.28 if self.cockpit_mode else 1.25)

        sky_top = (0.05, 0.14, 0.34)
        sky_hor = (0.56, 0.79, 0.97)
        ground_fog = (0.38, 0.65, 0.60)

        verts = []
        indices = []

        # 1. Hardware OpenGL Sky Dome Gradient Quad
        v_sky = [
            0, 0, 0, 0, sky_hor[0], sky_hor[1], sky_hor[2], 1,
            w, 0, 0, 0, sky_hor[0], sky_hor[1], sky_hor[2], 1,
            w, h, 0, 0, sky_top[0], sky_top[1], sky_top[2], 1,
            0, h, 0, 0, sky_top[0], sky_top[1], sky_top[2], 1,
        ]
        verts.extend(v_sky)
        indices.extend([0, 1, 2, 0, 2, 3])

        # 2. 3D Valley & Mountain Terrain Mesh
        slice_len = 6.5
        num_slices = 21
        scroll_off = self.world_z % slice_len
        base_idx = int(self.world_z // slice_len)
        x_cols = [-34, -22, -14, -8.5, -4.2, 4.2, 8.5, 14, 22, 34]

        for i in range(num_slices, 0, -1):
            z1 = max(0.8, i * slice_len - scroll_off)
            z2 = (i + 1) * slice_len - scroll_off
            if z2 <= 0.8:
                continue
            zw1 = (base_idx + i) * slice_len
            zw2 = (base_idx + i + 1) * slice_len
            band = (base_idx + i) % 2

            for ci in range(len(x_cols) - 1):
                xl, xr = x_cols[ci], x_cols[ci + 1]
                p1 = (xl, self.terrain_h(xl, zw1), z1)
                p2 = (xr, self.terrain_h(xr, zw1), z1)
                p3 = (xr, self.terrain_h(xr, zw2), z2)
                p4 = (xl, self.terrain_h(xl, zw2), z2)

                if xl == -4.2 and xr == 4.2:
                    col = (0.20, 0.24, 0.30) if band == 0 else (0.25, 0.29, 0.36)
                elif max(p1[1], p2[1], p3[1], p4[1]) > 5.5:
                    col = (0.90, 0.95, 0.99)
                elif max(p1[1], p2[1], p3[1], p4[1]) > 1.8:
                    col = (0.27, 0.43, 0.33) if band == 0 else (0.24, 0.39, 0.30)
                else:
                    col = (0.16, 0.48, 0.26) if band == 0 else (0.19, 0.54, 0.30)

                self.push_quad(verts, indices, [p1, p2, p3, p4], col, ground_fog, cam_x, cam_y, self.cam_roll, self.cam_pitch)

            if band == 0:
                self.push_quad(
                    verts, indices,
                    [(-0.16, 0.03, z1), (0.16, 0.03, z1), (0.16, 0.03, z2), (-0.16, 0.03, z2)],
                    (0.95, 0.97, 1.0), ground_fog, cam_x, cam_y, self.cam_roll, self.cam_pitch
                )

        # 3. Sort & Batch 3D Torus Rings + 3D Octahedral Enemy Drones Far-to-Near
        items = [("ring", r["z"], r) for r in self.rings] + [
            ("drone", d["z"], d) for d in self.drones if d["alive"]
        ]
        for kind, _, obj in sorted(items, key=lambda x: x[1], reverse=True):
            if kind == "ring":
                segs = 14
                rm = obj["r"]
                rt = 0.24
                rc = (0.25, 0.95, 0.55) if obj["passed"] else (1.0, 0.80, 0.14)
                for s in range(segs):
                    a1 = (s / segs) * math.tau + obj["spin"]
                    a2 = ((s + 1) / segs) * math.tau + obj["spin"]
                    q = [
                        (obj["x"] + math.cos(a1) * rm, obj["y"] + math.sin(a1) * rm, obj["z"] - rt),
                        (obj["x"] + math.cos(a2) * rm, obj["y"] + math.sin(a2) * rm, obj["z"] - rt),
                        (obj["x"] + math.cos(a2) * (rm - rt), obj["y"] + math.sin(a2) * (rm - rt), obj["z"] + rt),
                        (obj["x"] + math.cos(a1) * (rm - rt), obj["y"] + math.sin(a1) * (rm - rt), obj["z"] + rt),
                    ]
                    self.push_quad(verts, indices, q, rc, sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            else:
                dx = obj["x"] + math.sin(obj["phase"]) * 1.4
                dy = obj["y"] + math.cos(obj["phase"] * 1.3) * 0.5
                dz = obj["z"]
                dr = obj["r"]
                top = (dx, dy + dr, dz)
                bot = (dx, dy - dr, dz)
                fl = (dx - dr, dy, dz - dr)
                fr = (dx + dr, dy, dz - dr)
                br = (dx + dr, dy, dz + dr)
                bl = (dx - dr, dy, dz + dr)
                dc = (0.92, 0.22, 0.28)
                for tri in ([top, fl, fr], [top, fr, br], [top, br, bl], [top, bl, fl], [bot, fr, fl], [bot, br, fr]):
                    self.push_quad(verts, indices, tri, dc, sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)

        # 4. 3D Laser Bolts
        for lsr in self.lasers:
            lx, ly, lz = lsr["x"], lsr["y"], lsr["z"]
            self.push_quad(
                verts, indices,
                [(lx - 0.08, ly, lz), (lx + 0.08, ly, lz), (lx + 0.08, ly, lz + 2.4), (lx - 0.08, ly, lz + 2.4)],
                (0.20, 1.0, 0.90), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch
            )

        # 5. Full Volumetric 3D Fighter Jet + Ground Shadow (Chase View)
        if not self.cockpit_mode:
            pz = 4.7
            bank = -self.plane_vx * 0.072
            pitch = self.plane_vy * 0.048
            yaw = self.plane_vx * 0.025

            def jpt(lx, ly, lz):
                y1 = ly * math.cos(pitch) - lz * math.sin(pitch)
                z1 = ly * math.sin(pitch) + lz * math.cos(pitch)
                x2 = lx * math.cos(yaw) + z1 * math.sin(yaw)
                z2 = -lx * math.sin(yaw) + z1 * math.cos(yaw)
                x3 = x2 * math.cos(bank) - y1 * math.sin(bank)
                y3 = x2 * math.sin(bank) + y1 * math.cos(bank)
                return (self.plane_x + x3, self.plane_y + y3, pz + z2)

            # Ground Shadow
            self.push_quad(
                verts, indices,
                [(self.plane_x, 0.04, pz + 1.5), (self.plane_x - 1.55, 0.04, pz - 0.35), (self.plane_x, 0.04, pz - 1.0), (self.plane_x + 1.55, 0.04, pz - 0.35)],
                (0.08, 0.22, 0.14), ground_fog, cam_x, cam_y, self.cam_roll, self.cam_pitch
            )

            nose = jpt(0.0, -0.02, 1.75)
            can_f = jpt(0.0, 0.16, 0.85)
            can_t = jpt(0.0, 0.32, 0.25)
            spine = jpt(0.0, 0.16, -1.05)
            cl = jpt(-0.34, 0.03, 0.45)
            cr = jpt(0.34, 0.03, 0.45)
            wl = jpt(-1.68, -0.05, -0.45)
            wr = jpt(1.68, -0.05, -0.45)
            wbl = jpt(-0.32, 0.02, -0.55)
            wbr = jpt(0.32, 0.02, -0.55)
            fl = jpt(-0.32, 0.56, -1.02)
            fr = jpt(0.32, 0.56, -1.02)

            # Wings, Fuselage, Tail Fins, Canopy & Afterburner
            self.push_quad(verts, indices, [cl, wl, wbl], (0.86, 0.91, 0.97), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [cr, wbr, wr], (0.91, 0.95, 0.99), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [nose, can_f, cl], (0.80, 0.86, 0.94), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [nose, cr, can_f], (0.88, 0.93, 0.98), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [can_t, spine, wbl, cl], (0.78, 0.84, 0.92), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [can_t, cr, wbr, spine], (0.86, 0.91, 0.97), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [wbl, fl, spine], (0.88, 0.20, 0.26), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [wbr, spine, fr], (0.94, 0.26, 0.32), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [can_f, can_t, cl], (0.14, 0.65, 0.92), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)
            self.push_quad(verts, indices, [can_f, cr, can_t], (0.22, 0.75, 0.98), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch)

            flame = 0.45 + random.uniform(0.0, 0.25) + (0.35 if self.turbo_active else 0.0)
            self.push_quad(
                verts, indices,
                [jpt(-0.18, 0.05, -1.06), jpt(0.18, 0.05, -1.06), jpt(0.0, 0.02, -1.06 - flame)],
                (1.0, 0.68, 0.15), sky_hor, cam_x, cam_y, self.cam_roll, self.cam_pitch
            )

        with self.canvas.before:
            Mesh(
                vertices=verts,
                indices=indices,
                fmt=[(b"vPosition", 2, "float"), (b"vTexCoords0", 2, "float"), (b"vColor", 4, "float")],
                mode="triangles",
            )

            # Sun Disc, Soft 3D Clouds, Explosion Sparks & Virtual Touch Stick Overlay
            sx, sy, _, _ = self.project(18, 22, MAX_Z, cam_x * 0.15, cam_y * 0.15, self.cam_roll * 0.4, self.cam_pitch)
            Color(1.0, 0.97, 0.78, 0.35)
            Ellipse(pos=(sx - 55, sy - 55), size=(110, 110))
            Color(1.0, 0.98, 0.85, 0.90)
            Ellipse(pos=(sx - 26, sy - 26), size=(52, 52))

            for cl in self.clouds:
                cx, cy, _, sc = self.project(cl[0], cl[1], cl[2], cam_x, cam_y, self.cam_roll, self.cam_pitch)
                rad = max(8, sc * cl[3] * 0.45)
                Color(0.96, 0.98, 1.0, 0.85)
                Ellipse(pos=(cx - rad, cy - rad * 0.6), size=(rad * 2, rad * 1.2))
                Ellipse(pos=(cx - rad * 1.4, cy - rad * 0.5), size=(rad * 1.4, rad * 0.9))
                Ellipse(pos=(cx + rad * 0.1, cy - rad * 0.5), size=(rad * 1.4, rad * 0.9))

            for p in self.particles:
                px, py, _, sc = self.project(p["x"], p["y"], p["z"], cam_x, cam_y, self.cam_roll, self.cam_pitch)
                pr = max(3, sc * 0.16 * (p["life"] / 0.45))
                Color(1.0, 0.75, 0.20, min(1.0, p["life"] * 2.2))
                Ellipse(pos=(px - pr, py - pr), size=(pr * 2, pr * 2))

            if self.cockpit_mode and self.state == "PLAY":
                # Fighter HUD Target Crosshair & Pitch Ladder
                Color(0.25, 1.0, 0.65, 0.75)
                cx0, cy0 = w * 0.5, h * 0.5
                Line(circle=(cx0, cy0, 34), width=1.6)
                Line(points=[cx0 - 52, cy0, cx0 - 18, cy0], width=1.6)
                Line(points=[cx0 + 18, cy0, cx0 + 52, cy0], width=1.6)
                Line(points=[cx0, cy0 + 18, cx0, cy0 + 44], width=1.6)

            if self.stick_active:
                ox, oy = self.stick_origin
                tx, ty = self.stick_pos
                r_base = min(w, h) * 0.13
                Color(1.0, 1.0, 1.0, 0.22)
                Line(circle=(ox, oy, r_base), width=2.0)
                Color(0.35, 0.85, 1.0, 0.55)
                Ellipse(pos=(tx - 24, ty - 24), size=(48, 48))

            if self.hit_flash > 0:
                Color(1.0, 0.2, 0.2, 0.35 * (self.hit_flash / 0.35))
                Rectangle(pos=(0, 0), size=(w, h))

class WaleedSkyAceApp(App):
    def build(self):
        self.title = "Waleed Khan Games - 3D Sky Ace"
        return WaleedSkyAce3D()

if __name__ == "__main__":
    WaleedSkyAceApp().run()
