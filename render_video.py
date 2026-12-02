#!/usr/bin/env python3
"""Render the Bug Rain Dodge promo frames with PIL.

Every frame is deterministic: fixed seeds, a fixed 1/30 s timestep, no network
and no external assets. Frames are 1080x1920 at 30 fps, written as
frames/frame_%05d.png. Use --test to render only the first 30 frames of each
segment as a smoke test.
"""

import argparse
import math
import os
import random
import re
import sys
import time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
SS = 2  # draw at 2x, then downsample for clean edges
FPS = 30
TOTAL_SECONDS = 48.0

SEGMENTS = (
    ("prompt", 0.0, 3.0),
    ("code", 3.0, 13.0),
    ("play", 13.0, 43.0),
    ("end", 43.0, 48.0),
)

FONT_DIR = "/usr/share/fonts/truetype/dejavu"
SANS = "DejaVuSans.ttf"
SANS_B = "DejaVuSans-Bold.ttf"
MONO = "DejaVuSansMono.ttf"
MONO_B = "DejaVuSansMono-Bold.ttf"

INK = (248, 250, 252, 255)
MUTED = (148, 163, 184, 255)
DIM = (100, 116, 139, 255)
CYAN = (56, 189, 248, 255)
GREEN = (74, 222, 128, 255)
RED = (239, 68, 68, 255)

ASSETS = {}
SIM = None


# --------------------------------------------------------------------------- #
# helpers


@lru_cache(maxsize=None)
def F(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), max(1, int(round(size * SS))))


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def ease_out(k):
    k = clamp(k)
    return 1 - (1 - k) ** 3


class Canvas:
    """Draws in 1080x1920 logical coordinates on a 2x canvas."""

    def __init__(self, img):
        self.img = img
        self.d = ImageDraw.Draw(img, "RGBA")

    def _box(self, box):
        return [box[0] * SS, box[1] * SS, box[2] * SS, box[3] * SS]

    def rect(self, box, fill=None, outline=None, width=1):
        self.d.rectangle(self._box(box), fill=fill, outline=outline,
                         width=max(1, int(round(width * SS))))

    def rrect(self, box, radius, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(self._box(box), radius=radius * SS, fill=fill,
                                 outline=outline,
                                 width=max(1, int(round(width * SS))))

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.d.ellipse(self._box(box), fill=fill, outline=outline,
                       width=max(1, int(round(width * SS))))

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill,
                     outline=outline, width=width)

    def line(self, pts, fill, width=1, joint="curve"):
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill,
                    width=max(1, int(round(width * SS))), joint=joint)

    def text(self, xy, s, font, fill, anchor="la"):
        self.d.text((xy[0] * SS, xy[1] * SS), s, font=font, fill=fill, anchor=anchor)

    def tw(self, s, font):
        return self.d.textlength(s, font=font) / SS


def make_vgrad(w, h, top, bottom):
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        f = y / max(1, h - 1)
        px[0, y] = tuple(int(round(top[i] + (bottom[i] - top[i]) * f)) for i in range(3))
    return strip.resize((w, h), Image.BILINEAR)


def radial_glow(img, cx, cy, diameter, color, peak):
    layer = Image.new("RGB", (diameter, diameter), color)
    grad = Image.radial_gradient("L").point(
        lambda v: min(255, int(round(v * 255.0 / 181.0))))
    mask = ImageOps.invert(grad).resize(
        (diameter, diameter), Image.BILINEAR)
    mask = mask.point(lambda v: int(v * peak))
    img.paste(layer, (int(cx - diameter / 2), int(cy - diameter / 2)), mask)


def make_night_bg(seed=7, with_ground=False, glow_peak=0.2, vignette=0.35):
    img = make_vgrad(W * SS, H * SS, (10, 16, 32), (9, 19, 36))
    radial_glow(img, W * SS / 2, 220 * SS, 2200, (56, 189, 248), glow_peak)
    cv = Canvas(img)

    rng = random.Random(seed)
    for _ in range(220):
        x = rng.uniform(0, W)
        y = rng.uniform(0, H)
        r = rng.uniform(0.4, 2.0)
        a = rng.randint(35, 145)
        cv.circle(x, y, r, fill=(186, 230, 253, a))

    for x in range(0, W + 1, 60):
        cv.line([(x, 0), (x, H)], fill=(96, 140, 220, 22), width=0.6)
    for y in range(0, H + 1, 60):
        cv.line([(0, y), (W, y)], fill=(96, 140, 220, 22), width=0.6)

    vig = Image.radial_gradient("L").resize((W * SS, H * SS), Image.BILINEAR)
    vig = vig.point(lambda v: int(v * vignette))
    img.paste(Image.new("RGB", (W * SS, H * SS), (0, 0, 0)), (0, 0), vig)
    return img


def make_end_bg():
    base = make_night_bg(seed=8, with_ground=False, glow_peak=0.1, vignette=0.55)
    dark = Image.new("RGB", base.size, (2, 4, 10))
    img = Image.blend(base, dark, 0.55)
    radial_glow(img, W * SS / 2, 900 * SS, 2200, (56, 189, 248), 0.16)
    return img


def make_red_mask():
    m = Image.radial_gradient("L").resize((W * SS, H * SS), Image.BILINEAR)
    return m.point(lambda v: int(max(0.0, (v - 120) / 135.0) * 255))


def gradient_rrect(w, h, radius, top, bottom):
    grad = Image.new("RGB", (w, h))
    px = grad.load()
    for y in range(h):
        f = y / max(1, h - 1)
        col = tuple(int(round(top[i] + (bottom[i] - top[i]) * f)) for i in range(3))
        for x in range(w):
            px[x, y] = col
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(grad, (0, 0), mask)
    return out


def make_player_sprite():
    w, h = 240, 300
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = 120, 160

    d.line([(cx - 40, cy - 68), (cx - 62, cy - 114)], fill=(56, 189, 248, 255), width=6)
    d.line([(cx + 40, cy - 68), (cx + 62, cy - 114)], fill=(56, 189, 248, 255), width=6)
    d.ellipse([cx - 68, cy - 120, cx - 56, cy - 108], fill=(125, 211, 252, 255))
    d.ellipse([cx + 56, cy - 120, cx + 68, cy - 108], fill=(125, 211, 252, 255))

    body = gradient_rrect(184, 156, 40, (125, 211, 252), (14, 165, 233))
    img.alpha_composite(body, (cx - 92, cy - 78))
    d.rounded_rectangle([cx - 92, cy - 78, cx + 91, cy + 77], radius=40,
                        outline=(3, 105, 161, 255), width=5)

    d.rounded_rectangle([cx - 72, cy - 66, cx + 72, cy - 50], radius=8,
                        fill=(186, 230, 253, 255))
    for ex in (cx - 38, cx + 38):
        d.ellipse([ex - 25, cy - 45, ex + 25, cy + 5], fill=(248, 250, 252, 255))
        d.ellipse([ex - 13, cy - 31, ex + 13, cy - 5], fill=(11, 17, 32, 255))
        d.ellipse([ex - 9, cy - 36, ex - 2, cy - 29], fill=(255, 255, 255, 255))
    d.arc([cx - 22, cy + 2, cx + 22, cy + 42], start=20, end=160,
          fill=(11, 17, 32, 255), width=5)
    d.ellipse([cx - 68, cy + 12, cx - 48, cy + 30], fill=(251, 182, 193, 255))
    d.ellipse([cx + 48, cy + 12, cx + 68, cy + 30], fill=(251, 182, 193, 255))
    return img


def make_mini_sprite():
    w, h = 64, 58
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    body = gradient_rrect(56, 48, 14, (125, 211, 252), (14, 165, 233))
    img.alpha_composite(body, (4, 5))
    d.rounded_rectangle([4, 5, 59, 52], radius=14, outline=(3, 105, 161, 255), width=3)
    for ex in (22, 42):
        d.ellipse([ex - 6, 20, ex + 6, 32], fill=(248, 250, 252, 255))
        d.ellipse([ex - 3, 23, ex + 3, 29], fill=(11, 17, 32, 255))
    d.arc([22, 26, 42, 44], start=20, end=160, fill=(11, 17, 32, 255), width=2)
    return img


def make_bug_sprite(r):
    size = int(round(r * 3.4))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cy = size // 2
    leg = max(4, int(round(r * 0.12)))

    for i in (-1, 0, 1):
        oy = cy + i * r * 0.34
        d.line([(cx - r * 0.7, oy), (cx - r * 1.18, oy - r * 0.2)],
               fill=(127, 29, 29, 255), width=leg)
        d.line([(cx + r * 0.7, oy), (cx + r * 1.18, oy - r * 0.2)],
               fill=(127, 29, 29, 255), width=leg)
    d.line([(cx - r * 0.28, cy - r * 0.75), (cx - r * 0.5, cy - r * 1.18)],
           fill=(127, 29, 29, 255), width=leg)
    d.line([(cx + r * 0.28, cy - r * 0.75), (cx + r * 0.5, cy - r * 1.18)],
           fill=(127, 29, 29, 255), width=leg)
    for ax in (cx - r * 0.5, cx + r * 0.5):
        d.ellipse([ax - 5, cy - r * 1.18 - 5, ax + 5, cy - r * 1.18 + 5],
                  fill=(252, 165, 165, 255))

    d.ellipse([cx - r, cy - r * 0.82, cx + r, cy + r * 0.82],
              fill=(220, 38, 38, 255), outline=(153, 27, 27, 255),
              width=max(4, int(round(r * 0.08))))
    d.ellipse([cx - r * 0.55, cy - r * 0.6, cx + r * 0.25, cy - r * 0.1],
              fill=(248, 113, 113, 255))
    for ex in (cx - r * 0.3, cx + r * 0.3):
        d.ellipse([ex - r * 0.25, cy - r * 0.33, ex + r * 0.25, cy + r * 0.17],
                  fill=(255, 255, 255, 255))
        d.ellipse([ex - r * 0.12, cy - r * 0.2, ex + r * 0.12, cy + r * 0.04],
                  fill=(28, 10, 10, 255))
    return img


def make_check_sprite(r=48):
    size = 220
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    cx = cy = size // 2

    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(22, 163, 74, 255),
              outline=(134, 239, 172, 255), width=5)
    pts = [(cx - r * 0.36, cy + r * 0.02),
           (cx - r * 0.08, cy + r * 0.30),
           (cx + r * 0.40, cy - r * 0.30)]
    d.line(pts, fill=(255, 255, 255, 255), width=int(r * 0.26), joint="curve")
    for px, py in pts:
        rr = int(r * 0.13)
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 255, 255, 255))

    glow = base.filter(ImageFilter.GaussianBlur(14))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(glow)
    out.alpha_composite(base)
    return out


def blit(dst, sprite, cx, cy, scale=1.0, alpha=1.0):
    """Paste a sprite centred on a 540x960 game coordinate."""
    px = int(cx * 2 * SS)
    py = int(cy * 2 * SS)
    if scale != 1.0:
        size = (max(1, int(sprite.width * scale)),
                max(1, int(sprite.height * scale)))
        sprite = sprite.resize(size, Image.LANCZOS)
    if alpha < 0.999:
        sprite = sprite.copy()
        sprite.putalpha(sprite.getchannel("A").point(lambda v: int(v * alpha)))
    dst.paste(sprite, (px - sprite.width // 2, py - sprite.height // 2), sprite)


# --------------------------------------------------------------------------- #
# code montage


TOKEN_RE = re.compile(
    r"(//[^\n]*|/\*.*?\*/)"
    r"|('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`(?:[^`\\]|\\.)*`)"
    r"|(\b\d+(?:\.\d+)?\b)"
    r"|(\b(?:const|let|var|function|return|if|else|for|of|in|new|class|this|true|false|null|undefined|async|await|try|catch|throw|typeof|while|switch|case|break|continue|Math|random)\b)"
    r"|(</?[A-Za-z][\w-]*|/?>)"
    r"|(\s+)"
    r"|(.)",
    re.S,
)


def token_color(m):
    if m.group(1):
        return (100, 116, 139, 255)
    if m.group(2):
        return (134, 239, 172, 255)
    if m.group(3):
        return (251, 191, 36, 255)
    if m.group(4):
        return (56, 189, 248, 255)
    if m.group(5):
        return (244, 114, 182, 255)
    s = m.group(0)
    if s in "{}()[];,.:":
        return (148, 163, 184, 255)
    return (226, 232, 240, 255)


def render_code_line(text, lineno):
    img = Image.new("RGBA", (1920, 104), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    mono = F(MONO, 28)
    small = F(MONO, 22)
    d.text((80, 52), f"{lineno:>3}", font=small, fill=(71, 85, 105, 255), anchor="rm")
    x = 110.0
    for tok in TOKEN_RE.finditer(text):
        s = tok.group(0)
        if x + d.textlength(s, font=mono) > 1900:
            break
        d.text((x, 52), s, font=mono, fill=token_color(tok), anchor="lm")
        x += d.textlength(s, font=mono)
    return img


def load_code(path, limit=110):
    with open(path, encoding="utf-8") as fh:
        raw = fh.read().splitlines()
    items = []
    for lineno, line in enumerate(raw, 1):
        line = line.replace("\t", "    ").rstrip()
        if not line.strip():
            continue
        if len(line) > 52:
            line = line[:49] + "..."
        items.append((lineno, line))
        if len(items) >= limit:
            break
    return items


# --------------------------------------------------------------------------- #
# deterministic play simulation


class GameSim:
    W, H = 540.0, 960.0
    PW, PH = 92.0, 78.0
    PY = 782.0

    def __init__(self, seed=15, seconds=30.0):
        self.rng = random.Random(seed)
        self.dt = 1.0 / FPS
        self.t = 0.0
        self.px = self.W / 2
        self.score = 0
        self.display = 0.0
        self.lives = 3
        self.bugs = []
        self.checks = []
        self.frames = []
        self.spawn_bug = 0.15
        self.spawn_check = 0.7
        self.invuln = 0.0
        self.close_t = None
        self.close_pos = None
        self.close_gap = 999.0
        self.catch_t = None
        self.catch_pos = None
        self.hit_t = None
        self.hit_pos = None
        self.catches = []
        self.hits = []
        self.script_close = False
        self.script_pop = False
        self.dead = False

        self.bugs = [
            self._bug(self.W * 0.18, 110, 22, 190),
            self._bug(self.W * 0.82, -40, 24, 225),
        ]
        self.checks = [self._check(self.W / 2, 130, 24, 220, "start")]

        for _ in range(int(seconds * FPS)):
            self._update()
            self._snapshot()

    def _bug(self, x, y, r, vy, tag="normal"):
        return {"x": float(x), "y": float(y), "r": float(r), "vy": float(vy),
                "seed": self.rng.uniform(0, math.tau), "tag": tag}

    def _check(self, x, y, r, vy, tag="normal"):
        return {"x": float(x), "y": float(y), "r": float(r), "vy": float(vy),
                "seed": self.rng.uniform(0, math.tau), "tag": tag}

    def _gap(self, cx, cy, r):
        nx = min(max(cx, self.px - self.PW / 2), self.px + self.PW / 2)
        ny = min(max(cy, self.PY), self.PY + self.PH)
        return math.hypot(cx - nx, cy - ny) - r

    def _ai_target(self):
        relevant = []
        for b in self.bugs:
            if b["y"] > self.PY + self.PH + b["r"]:
                continue
            tt = (self.PY - b["y"]) / b["vy"]
            dx = abs(b["x"] - self.px)
            if tt > 2.6 or dx > 240:
                continue
            weight = 1.2 if b["tag"] == "close" else 0.0
            relevant.append((tt - weight, dx, b))

        if relevant:
            relevant.sort(key=lambda z: (z[0], z[1]))
            danger = relevant[0][2]
            safe = self.PW / 2 + danger["r"] + 26
            best = None
            for cand in (danger["x"] - safe, danger["x"] + safe, self.px):
                cand = min(max(cand, 48), self.W - 48)
                margin = 999.0
                for b in self.bugs:
                    if b["y"] > self.PY + self.PH + b["r"]:
                        continue
                    gap = abs(cand - b["x"]) - (self.PW / 2 + b["r"])
                    margin = min(margin, gap)
                score = margin - 0.10 * abs(cand - self.px)
                if best is None or score > best[0]:
                    best = (score, cand)
            return best[1]

        pop = [c for c in self.checks if c["tag"] == "pop" and c["y"] < self.PY]
        if pop:
            return min(max(pop[0]["x"], 48), self.W - 48)

        ahead = [c for c in self.checks if c["y"] < self.PY + 20]
        if ahead:
            c = min(ahead, key=lambda c: (self.PY - c["y"]) / c["vy"])
            return min(max(c["x"], 48), self.W - 48)
        return self.px

    def _update(self):
        if self.dead:
            return
        dt = self.dt
        self.t += dt
        self.invuln = max(0.0, self.invuln - dt)
        prog = min(1.0, self.t / 60.0)

        if not self.script_close and self.t >= 10.3:
            self.bugs.append(self._bug(self.px + 64, -40, 26, 340, "close"))
            self.script_close = True
        if not self.script_pop and self.t >= 16.0:
            self.checks.append(self._check(self.px + 12, -40, 26, 300, "pop"))
            self.script_pop = True

        self.spawn_bug -= dt
        if self.spawn_bug <= 0:
            self.spawn_bug = 1.5 - 0.4 * prog + self.rng.uniform(-0.10, 0.12)
            r = self.rng.uniform(18, 24)
            x = self.rng.uniform(40, 500)
            for _ in range(10):
                clear_player = abs(x - self.px) > 105
                clear_checks = all(abs(x - c["x"]) > 72 for c in self.checks)
                if clear_player and clear_checks:
                    break
                x = self.rng.uniform(40, 500)
            self.bugs.append(self._bug(x, -32, r,
                                       (160 + 90 * prog) * self.rng.uniform(0.92, 1.12)))

        self.spawn_check -= dt
        if self.spawn_check <= 0:
            self.spawn_check = 1.7 - 0.45 * prog + self.rng.uniform(-0.12, 0.15)
            x = self.rng.uniform(40, 500)
            for _ in range(12):
                if all(abs(x - b["x"]) > 110 for b in self.bugs):
                    break
                x = self.rng.uniform(40, 500)
            self.checks.append(self._check(x, -32, 24, 170 + 40 * prog, "normal"))

        target = self._ai_target()
        step = 560 * dt
        if self.px < target:
            self.px = min(target, self.px + step)
        elif self.px > target:
            self.px = max(target, self.px - step)
        self.px = min(max(self.px, 48), self.W - 48)

        for b in list(self.bugs):
            b["y"] += b["vy"] * dt
            if b["y"] - b["r"] > self.H:
                self.bugs.remove(b)
                continue
            if b["tag"] == "close" and self.PY - 260 < b["y"] < self.PY + self.PH + 40:
                gap = self._gap(b["x"], b["y"], b["r"])
                if 0 < gap < self.close_gap:
                    self.close_gap = gap
                    self.close_t = self.t
                    self.close_pos = (b["x"], b["y"])
            if self.invuln <= 0 and self._gap(b["x"], b["y"], b["r"]) <= 0:
                self.bugs.remove(b)
                self.lives -= 1
                self.invuln = 1.5
                self.hit_t = self.t
                self.hit_pos = (b["x"], b["y"])
                self.hits.append((self.t, b["x"], b["y"]))
                if self.lives <= 0:
                    self.dead = True
                    break

        for c in list(self.checks):
            c["y"] += c["vy"] * dt
            if c["y"] - c["r"] > self.H:
                self.checks.remove(c)
                continue
            if self._gap(c["x"], c["y"], c["r"]) <= 0:
                self.checks.remove(c)
                self.score += 10
                self.catches.append((self.t, c["x"], c["y"]))
                if c["tag"] == "pop":
                    self.catch_t = self.t
                    self.catch_pos = (c["x"], c["y"])

        if self.display < self.score:
            self.display = min(float(self.score),
                               self.display + max(2.0, (self.score - self.display) * 0.3))

    def _snapshot(self):
        self.frames.append({
            "t": self.t,
            "px": self.px,
            "score": self.score,
            "display": self.display,
            "lives": self.lives,
            "invuln": self.invuln,
            "time_left": max(0.0, 60.0 - self.t),
            "bugs": tuple((b["x"], b["y"], b["r"], b["seed"]) for b in self.bugs),
            "checks": tuple((c["x"], c["y"], c["r"], c["seed"]) for c in self.checks),
        })

    def summary(self):
        close = "none" if self.close_t is None else f"{self.close_t:.2f}s"
        pop = "none" if self.catch_t is None else f"{self.catch_t:.2f}s"
        hit = "none" if self.hit_t is None else f"{self.hit_t:.2f}s"
        return (f"score={self.score} lives={self.lives} "
                f"catches={len(self.catches)} hits={len(self.hits)} "
                f"close_call={close} min_gap={self.close_gap:.1f}px "
                f"feature_catch={pop} hit={hit} dead={self.dead}")


# --------------------------------------------------------------------------- #
# scenes


def draw_prompt(t):
    frame = ASSETS["term_bg"].copy()
    cv = Canvas(frame)

    cv.text((100, 140), "make.fun", F(SANS_B, 34), INK, "lm")
    cv.circle(100 + cv.tw("make.fun", F(SANS_B, 34)) + 18, 140, 5, fill=CYAN)
    cv.text((1000, 140), "prompt → agent → game", F(SANS, 24), (148, 163, 184, 230), "rm")

    for width, alpha in ((10, 18), (6, 42)):
        cv.rrect((100, 540, 980, 1440), 26, outline=(56, 189, 248, alpha), width=width)
    cv.rrect((100, 540, 980, 1440), 26, fill=(9, 17, 32, 250),
             outline=(34, 50, 78, 255), width=2)

    for i, col in enumerate(((239, 68, 68), (250, 204, 21), (34, 197, 94))):
        cv.circle(140 + i * 40, 585, 9, fill=col + (255,))
    cv.text((260, 585), "agent — session 001", F(MONO, 24), (148, 163, 184, 255), "lm")
    cv.circle(930, 585, 5, fill=(74, 222, 128, 255))
    cv.text((946, 585), "live", F(MONO, 20), (148, 163, 184, 255), "lm")
    cv.line([(100, 630), (980, 630)], fill=(30, 41, 59, 255), width=2)

    cv.text((150, 720), "xiaogui@makefun", F(MONO_B, 30), (74, 222, 128, 255), "lm")
    x1 = 150 + cv.tw("xiaogui@makefun", F(MONO_B, 30)) + 18
    cv.text((x1, 720), "~ %", F(MONO_B, 30), CYAN, "lm")

    line1 = "Build me a tiny"
    line2 = "browser game."
    total = len(line1) + len(line2)
    n = int(clamp((t - 0.35) / 0.075, 0, total))
    s1 = line1[:min(n, len(line1))]
    s2 = line2[:max(0, n - len(line1))]

    f = F(MONO_B, 58)
    cv.text((150, 840), s1, f, INK, "lm")
    cv.text((150, 940), s2, f, INK, "lm")

    typing = n < total
    if typing or int(t * 4) % 2 == 0:
        if n < len(line1):
            cx = 150 + cv.tw(s1, f) + 8
            cy = 840
        else:
            cx = 150 + cv.tw(s2, f) + 8
            cy = 940
        cv.rect((cx, cy - 38, cx + 22, cy + 38), fill=(56, 189, 248, 235))

    if t > 2.35:
        a = int(230 * clamp((t - 2.35) / 0.35))
        cv.text((150, 1100), "> agent starting...", F(MONO, 26), (56, 189, 248, a), "lm")

    cv.line([(100, 1340), (980, 1340)], fill=(30, 41, 59, 255), width=1)
    cv.text((150, 1382), "make.fun", F(MONO_B, 22), CYAN, "lm")
    cv.circle(900, 1382, 5, fill=(74, 222, 128, 255))
    cv.text((920, 1382), "agent ready", F(MONO, 20), (148, 163, 184, 255), "lm")

    cv.text((540, 1580), "one prompt. one game.", F(SANS, 26),
            (100, 116, 139, 235), "mm")
    return frame


def paste_clipped(dst, src, x, y, clip_top, clip_bottom):
    top = max(y, clip_top)
    bottom = min(y + 52, clip_bottom)
    if bottom <= top:
        return
    sy0 = int(round((top - y) * SS))
    sy1 = int(round((bottom - y) * SS))
    crop = src.crop((0, sy0, src.width, sy1))
    dst.paste(crop, (int(x * SS), int(top * SS)), crop)


def draw_code(t):
    frame = ASSETS["code_bg"].copy()
    cv = Canvas(frame)

    cv.text((90, 110), "make.fun", F(SANS_B, 30), INK, "lm")
    cv.text((1000, 110), "agent session · live", F(SANS, 22), (148, 163, 184, 230), "rm")

    status = "agent: writing game.html"
    n = int(clamp((t - 3.0) / 0.05, 0, len(status)))
    cv.text((110, 190), "›", F(MONO_B, 30), (74, 222, 128, 255), "lm")
    cv.text((150, 190), status[:n], F(MONO_B, 30), CYAN, "lm")
    if n < len(status) or int(t * 3) % 2 == 0:
        sx = 150 + cv.tw(status[:n], F(MONO_B, 30)) + 5
        cv.rect((sx, 172, sx + 16, 208), fill=(56, 189, 248, 230))

    cv.rrect((50, 240, 1030, 1560), 28, fill=(11, 20, 38, 248),
             outline=(34, 50, 78, 255), width=2)
    cv.line([(60, 242), (1020, 242)], fill=(56, 189, 248, 45), width=1)
    for i, col in enumerate(((239, 68, 68), (250, 204, 21), (34, 197, 94))):
        cv.circle(90 + i * 40, 285, 9, fill=col + (255,))
    cv.text((210, 285), "game.html", F(MONO, 26), (226, 232, 240, 255), "lm")
    cv.text((990, 285), "540 × 960", F(MONO, 22), DIM, "rm")
    cv.line([(50, 330), (1030, 330)], fill=(30, 41, 59, 255), width=2)

    lines = ASSETS["code_imgs"]
    p = clamp((t - 3.4) / 9.0)
    scroll = p * max(0, len(lines) - 22)
    first = int(scroll)
    frac = scroll - first
    for row in range(24):
        idx = first + row
        if idx >= len(lines):
            break
        y = 350 + (row - frac) * 52
        paste_clipped(frame, lines[idx], 60, y, 350, 1545)

    prog = clamp((t - 3.0) / 10.0)
    bar_x, bar_y, bar_w, bar_h = 90, 1650, 900, 34
    cv.rrect((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), 17, fill=(30, 41, 59, 230))
    if prog > 0.005:
        fill_w = max(34, bar_w * prog)
        cv.rrect((bar_x, bar_y, bar_x + fill_w, bar_y + bar_h), 17,
                 fill=(56, 189, 248, 255))
        cv.line([(bar_x + 14, bar_y + 9), (bar_x + fill_w - 14, bar_y + 9)],
                fill=(186, 230, 253, 150), width=2)

    dots = "." * (1 + int(t * 3) % 3)
    cv.text((90, 1730), "agent working" + dots, F(MONO, 26), CYAN, "lm")
    cv.text((990, 1730), f"{int(prog * 100)}%", F(MONO_B, 26), INK, "rm")

    stages = [("writing", 0.0, 0.4), ("testing", 0.4, 0.75), ("rendering", 0.75, 1.01)]
    current = "writing"
    for name, lo, hi in stages:
        if lo <= prog < hi:
            current = name
    f3 = F(MONO, 22)
    parts = ["writing", " · ", "testing", " · ", "rendering"]
    widths = [cv.tw(s, f3) for s in parts]
    x = 540 - sum(widths) / 2
    for s, w in zip(parts, widths):
        if s == " · ":
            col = (71, 85, 105, 255)
        elif s == current:
            col = CYAN
        else:
            col = DIM
        cv.text((x, 1792), s, f3, col, "lm")
        x += w
    return frame


def draw_play(sim, idx):
    snap = sim.frames[idx]
    t = snap["t"]
    frame = ASSETS["game_bg"].copy()
    cv = Canvas(frame)

    # score / lives / timer
    cv.text((52, 84), "SCORE", F(SANS_B, 26), (226, 232, 240, 170), "lm")
    last_catch = sim.catches[-1][0] if sim.catches else -9
    pop = 1.0 + (0.14 * math.sin(math.pi * clamp((t - last_catch) / 0.3))
                 if 0 <= t - last_catch < 0.3 else 0.0)
    score = str(int(snap["display"])).zfill(3)
    if pop != 1.0:
        cx, cy = 52, 158
        tw = cv.tw(score, F(SANS_B, 68))
        cv.text((cx + tw / 2, cy), score, F(SANS_B, 68 * pop), INK, "mm")
    else:
        cv.text((52, 158), score, F(SANS_B, 68), INK, "lm")

    bw, bx, by = 300, 390, 60
    cv.rrect((bx, by, bx + bw, by + 16), 8, fill=(148, 163, 184, 56))
    frac = snap["time_left"] / 60.0
    cv.rrect((bx, by, bx + max(8, bw * frac), by + 16), 8,
             fill=(248, 113, 113, 255) if frac < 0.17 else (56, 189, 248, 255))

    for i in range(3):
        lx, ly = 1012 - i * 76, 68
        blit(frame, ASSETS["mini"], lx / 2, ly / 2,
             alpha=1.0 if i < snap["lives"] else 0.22)
    cv.text((1036, 144), "LIVES", F(SANS_B, 22), (226, 232, 240, 170), "rm")

    # particles from catches and hits
    for ct, cx, cy in sim.catches:
        age = t - ct
        if 0 <= age < 0.7:
            rng = random.Random(int(ct * 1000) + 3)
            for _ in range(10):
                ang = rng.uniform(0, math.tau)
                spd = rng.uniform(40, 130)
                px = cx + math.cos(ang) * spd * age
                py = cy + math.sin(ang) * spd * age + 90 * age * age
                a = int(220 * (1 - age / 0.7))
                cv.circle(px * 2, py * 2, max(1.5, 4 * (1 - age / 0.7)), fill=(74, 222, 128, a))
    for ht, hx, hy in sim.hits:
        age = t - ht
        if 0 <= age < 0.6:
            rng = random.Random(int(ht * 1000) + 5)
            for _ in range(12):
                ang = rng.uniform(0, math.tau)
                spd = rng.uniform(50, 150)
                px = hx + math.cos(ang) * spd * age
                py = hy + math.sin(ang) * spd * age + 80 * age * age
                a = int(220 * (1 - age / 0.6))
                cv.circle(px * 2, py * 2, max(1.5, 5 * (1 - age / 0.6)), fill=(239, 68, 68, a))

    for x, y, r, seed in snap["checks"]:
        blit(frame, ASSETS["check"], x, y)
    for x, y, r, seed in snap["bugs"]:
        key = 40 if r <= 21 else 46 if r <= 24 else 52
        ang = math.sin(t * 2.2 + seed) * 0.18
        index = int(round(ang * 36 / math.tau)) % 36
        blit(frame, ASSETS["bugs"][key][index], x, y)

    alpha = 1.0
    if snap["invuln"] > 0:
        alpha = 0.45 + 0.55 * abs(math.sin(t * 16))
    blit(frame, ASSETS["player"], snap["px"], 821 + math.sin(t * 5) * 1.5, alpha=alpha)

    # close call: red edge flash and speed lines
    if sim.close_t is not None:
        dtc = t - sim.close_t
        if 0 <= dtc < 0.6:
            a = 1 - dtc / 0.6
            mask = ASSETS["red_mask"].point(lambda v: int(v * 0.6 * a))
            frame.paste((239, 68, 68), (0, 0, W * SS, H * SS), mask)
            if sim.close_pos:
                sx, sy = sim.close_pos
                for k in (-18, 0, 18):
                    cv.line([((sx + k) * 2, (sy - 150) * 2), ((sx + k) * 2, (sy + 20) * 2)],
                            fill=(254, 202, 202, int(190 * a)), width=3)

    # feature catch: enlarged check, ring and +10
    if sim.catch_t is not None:
        dtp = t - sim.catch_t
        if 0 <= dtp < 0.65:
            a = 1 - max(0.0, (dtp - 0.45) / 0.2)
            cx, cy = sim.catch_pos
            k = 1 + 1.2 * math.sin(math.pi * min(1.0, dtp / 0.45))
            cv.circle(cx * 2, cy * 2, 48 + 150 * dtp,
                      outline=(74, 222, 128, int(190 * a)),
                      width=max(1, 6 * (1 - dtp / 0.65)))
            blit(frame, ASSETS["check"], cx, cy, scale=k, alpha=a)
            cv.text((cx * 2, cy * 2 - 70 - 150 * dtp), "+10",
                    F(SANS_B, 56), (74, 222, 128, int(255 * a)), "mm")
            if dtp < 0.15:
                cv.rect((0, 0, W, H), fill=(34, 197, 94, int(22 * (1 - dtp / 0.15))))

    # intro title
    if t < 2.2:
        a = int(255 * clamp(min(t / 0.3, (2.2 - t) / 0.7)))
        y = 360 + 70 * ease_out(t / 0.45)
        cv.text((540, y + 5), "BUG RAIN DODGE", F(SANS_B, 88), (14, 165, 233, int(a * 0.55)), "mm")
        cv.text((540, y), "BUG RAIN DODGE", F(SANS_B, 88), (248, 250, 252, a), "mm")
        cv.text((540, y + 78), "dodge the bugs · catch the checks",
                F(SANS_B, 28), (148, 163, 184, int(230 * a / 255)), "mm")

    cv.text((540, 1836), "played by the agent that built it",
            F(SANS, 24), (148, 163, 184, 210), "mm")
    return frame


def draw_end(t):
    frame = ASSETS["end_bg"].copy()
    cv = Canvas(frame)

    palette = ((56, 189, 248), (74, 222, 128), (248, 250, 252),
               (251, 191, 36), (244, 114, 182))
    rng = random.Random(2026)
    for i in range(70):
        x = rng.uniform(0, W)
        spd = rng.uniform(60, 190)
        phase = rng.uniform(0, 2200)
        size = rng.uniform(4, 12)
        col = palette[i % len(palette)]
        y = (phase + spd * t) % 2100 - 100
        sway = math.sin(t * 1.6 + i) * 16
        cv.rect((x + sway, y, x + sway + size, y + size * 0.6), fill=col + (210,))

    cv.text((540, 290), "RUN COMPLETE", F(MONO, 28), (148, 163, 184, 230), "mm")

    cv.rrect((80, 340, 1000, 1560), 42, fill=(12, 22, 40, 242),
             outline=(56, 189, 248, 120), width=3)
    cv.rrect((96, 356, 984, 1544), 34, outline=(56, 189, 248, 30), width=1)

    blit(frame, ASSETS["player"], 540, 620 + math.sin(t * 2.6) * 8, scale=1.18)
    cv.ellipse((470, 706, 610, 726), fill=(0, 0, 0, 60))

    cv.text((540, 790), "SCORE", F(SANS_B, 32), (148, 163, 184, 230), "mm")

    final = SIM.score
    k = clamp((t - 0.12) / 0.9)
    shown = int(round(final * ease_out(k)))
    if k < 1:
        shown = min(final, shown + (5 if int(t * FPS) % 2 == 0 else 0))
    cv.text((540, 950), str(shown), F(SANS_B, 210), INK, "mm")

    cv.line([(200, 1080), (880, 1080)], fill=(56, 189, 248, 60), width=3)
    cv.text((540, 1170), "Built by an AI agent", F(SANS_B, 50), CYAN, "mm")
    cv.text((540, 1245), "Bug Rain Dodge · one prompt, one game",
            F(SANS, 24), (148, 163, 184, 230), "mm")

    cv.rrect((200, 1330, 880, 1440), 24, fill=(12, 30, 54, 255),
             outline=(56, 189, 248, 180), width=2)
    cv.text((540, 1385), "Play it: github.com/xiaogui917",
            F(MONO, 28), INK, "mm")

    cv.text((540, 1515), "make.fun · post-x-the-agent-builds-a-game",
            F(SANS, 20), (100, 116, 139, 235), "mm")

    if t > 4.55:
        a = clamp((t - 4.55) / 0.45)
        frame = Image.blend(frame, Image.new("RGB", frame.size, (0, 0, 0)), a)
    return frame


# --------------------------------------------------------------------------- #
# frames


def frame_segment(idx):
    for name, start, end in SEGMENTS:
        lo = int(round(start * FPS))
        hi = int(round(end * FPS))
        if lo <= idx < hi:
            return name, (idx - lo) / FPS
    raise ValueError(f"frame {idx} outside the timeline")


def render_frame(idx):
    name, t = frame_segment(idx)
    if name == "prompt":
        frame = draw_prompt(t)
    elif name == "code":
        frame = draw_code(t)
    elif name == "play":
        frame = draw_play(SIM, idx - int(round(13 * FPS)))
    else:
        frame = draw_end(t)
    return frame.resize((W, H), Image.LANCZOS)


def clear_frames(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):
        if re.fullmatch(r"frame_\d{5}\.png", name):
            os.remove(os.path.join(out_dir, name))


def frame_indices(test):
    if not test:
        return list(range(int(round(TOTAL_SECONDS * FPS))))
    out = []
    for _, start, _ in SEGMENTS:
        base = int(round(start * FPS))
        out.extend(range(base, base + 30))
    return out


def init_assets():
    print("preparing assets...", flush=True)
    ASSETS["game_bg"] = make_night_bg(seed=7, with_ground=False,
                                     glow_peak=0.22, vignette=0.30)
    ASSETS["term_bg"] = make_night_bg(seed=5, with_ground=False,
                                     glow_peak=0.16, vignette=0.50)
    ASSETS["code_bg"] = make_night_bg(seed=6, with_ground=False,
                                     glow_peak=0.12, vignette=0.55)
    ASSETS["end_bg"] = make_end_bg()
    ASSETS["player"] = make_player_sprite()
    ASSETS["mini"] = make_mini_sprite()
    ASSETS["check"] = make_check_sprite()
    ASSETS["bugs"] = {}
    for r in (40, 46, 52):
        base = make_bug_sprite(r)
        ASSETS["bugs"][r] = [base.rotate(a, resample=Image.BICUBIC)
                             for a in range(0, 360, 10)]
    ASSETS["red_mask"] = make_red_mask()

    here = os.path.dirname(os.path.abspath(__file__))
    entries = load_code(os.path.join(here, "game.html"))
    ASSETS["code_lines"] = entries
    ASSETS["code_imgs"] = [render_code_line(line, n) for n, line in entries]
    print(f"assets ready ({len(entries)} code lines)", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Render Bug Rain Dodge promo frames.")
    parser.add_argument("--test", action="store_true",
                        help="render only the first 30 frames of each segment")
    parser.add_argument("--out", default="frames", help="frame output directory")
    parser.add_argument("--seed", type=int, default=15, help="play-sim seed")
    args = parser.parse_args()

    global SIM
    init_assets()
    SIM = GameSim(seed=args.seed)
    print("game sim: " + SIM.summary(), flush=True)
    if SIM.close_t is None:
        print("warning: no close call was detected", file=sys.stderr)
    if SIM.catch_t is None:
        print("warning: no feature catch was detected", file=sys.stderr)
    if SIM.dead:
        print("warning: the agent lost all lives", file=sys.stderr)

    print("segments:")
    for name, start, end in SEGMENTS:
        print(f"  {name:6s} {start:5.1f}-{end:5.1f}s  "
              f"{int(round((end - start) * FPS)):4d} frames")
    print(f"total {int(round(TOTAL_SECONDS * FPS))} frames / "
          f"{TOTAL_SECONDS:.1f}s @ {FPS}fps")

    indices = frame_indices(args.test)
    if args.test:
        print(f"test mode: first 30 frames of each segment -> {len(indices)} frames")
        print("(the play simulation still runs the whole 30 s, so events are checked)")

    clear_frames(args.out)
    started = time.time()
    for n, idx in enumerate(indices):
        img = render_frame(idx)
        img.save(os.path.join(args.out, f"frame_{idx:05d}.png"),
                 "PNG", compress_level=1)
        if (n + 1) % 100 == 0 or n + 1 == len(indices):
            print(f"rendered {n + 1}/{len(indices)} frames", flush=True)

    elapsed = time.time() - started
    print(f"done: {len(indices)} frames in {elapsed:.1f}s "
          f"({len(indices) / max(elapsed, 0.001):.1f} fps)")
    print(f"final score shown on the end card: {SIM.score}")


if __name__ == "__main__":
    main()
