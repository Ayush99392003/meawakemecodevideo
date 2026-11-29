import os
import math
import textwrap
import subprocess
import logging
from typing import List, Tuple, Dict, Any, Optional
from PIL import Image, ImageDraw, ImageFont

from src.media_engine.stickman_cast import SceneCast, StickmanActor, build_scene_cast, ColorRGB

logger = logging.getLogger(__name__)


# Candidate font paths across Windows and Ubuntu (GitHub Actions)
BOLD_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]

REGULAR_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
]

MONO_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\consolab.ttf",
    r"C:\Windows\Fonts\lucon.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
]


def _load_font(candidates: List[str], size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


class FontPack:
    def __init__(self, scale: float = 1.0):
        self.h1 = _load_font(BOLD_FONT_CANDIDATES, int(50 * scale))
        self.h2 = _load_font(BOLD_FONT_CANDIDATES, int(38 * scale))
        self.metric = _load_font(BOLD_FONT_CANDIDATES, int(86 * scale))
        self.body = _load_font(REGULAR_FONT_CANDIDATES, int(26 * scale))
        self.body_bold = _load_font(BOLD_FONT_CANDIDATES, int(26 * scale))
        self.small = _load_font(REGULAR_FONT_CANDIDATES, int(21 * scale))
        self.mono = _load_font(MONO_FONT_CANDIDATES, int(22 * scale))
        self.tag = _load_font(MONO_FONT_CANDIDATES, int(18 * scale))


def _blend(c1: ColorRGB, c2: ColorRGB, alpha: float) -> ColorRGB:
    alpha = max(0.0, min(1.0, alpha))
    return (
        int(c1[0] * (1.0 - alpha) + c2[0] * alpha),
        int(c1[1] * (1.0 - alpha) + c2[1] * alpha),
        int(c1[2] * (1.0 - alpha) + c2[2] * alpha),
    )


def _draw_thick_line(draw: ImageDraw.ImageDraw, p1: Tuple[float, float], p2: Tuple[float, float], color: ColorRGB, width: int) -> None:
    x1, y1 = int(round(p1[0])), int(round(p1[1]))
    x2, y2 = int(round(p2[0])), int(round(p2[1]))
    draw.line([(x1, y1), (x2, y2)], fill=color, width=width)
    r = max(1, width // 2)
    draw.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=color)
    draw.ellipse([x2 - r, y2 - r, x2 + r, y2 + r], fill=color)


def _wrap_text(text: str, font: ImageFont.ImageFont, max_width: int, max_lines: int = 4) -> List[str]:
    words = text.split()
    if not words:
        return []
    lines: List[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = font.getbbox(candidate)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines - 1:
                break
    if len(lines) < max_lines:
        # Append remaining words if we exited early or finished cleanly
        remaining_idx = sum(len(l.split()) for l in lines)
        leftover = " ".join(words[remaining_idx:])
        if leftover:
            while len(leftover) > 3:
                bbox = font.getbbox(leftover)
                if (bbox[2] - bbox[0]) <= max_width:
                    break
                leftover = leftover[:-4].rstrip() + "..."
            lines.append(leftover)
    return lines[:max_lines]


def _draw_rounded_box(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    fill: ColorRGB,
    outline: Optional[ColorRGB] = None,
    outline_width: int = 2,
    radius: int = 16
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_width)


def _build_static_stage_bg(
    width: int,
    height: int,
    cast: SceneCast,
    slide_index: int,
    total_slides: int,
    aspect_ratio: str,
    fonts: FontPack
) -> Image.Image:
    """Pre-renders background grid, glow, header, and progress bar once per slide."""
    bg_color = (9, 13, 22)
    img = Image.new("RGB", (width, height), color=bg_color)
    draw = ImageDraw.Draw(img)

    # Subtle radial glow circles (stepped blends for smooth ambient tech feel)
    accent = cast.accent_color
    cx = width // 2 if aspect_ratio == "9:16" else int(width * 0.28)
    cy = int(height * 0.55) if aspect_ratio == "9:16" else int(height * 0.52)
    for step in range(8, 0, -1):
        rad = int((min(width, height) * 0.65) * (step / 8.0))
        alpha = 0.12 * (1.0 - step / 9.0)
        c = _blend(bg_color, accent, alpha)
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=c)

    # Tech grid
    grid_step = 64 if aspect_ratio == "9:16" else 80
    grid_col = (20, 29, 46)
    for gx in range(0, width, grid_step):
        draw.line([(gx, 0), (gx, height)], fill=grid_col, width=1)
    for gy in range(0, height, grid_step):
        draw.line([(0, gy), (width, gy)], fill=grid_col, width=1)

    # Header bar
    if aspect_ratio == "9:16":
        hx1, hx2, hy = 70, width - 70, 145
        pill_label = f"PART {slide_index}/{total_slides}"
    else:
        hx1, hx2, hy = 90, width - 90, 50
        pill_label = f"SLIDE {slide_index}/{total_slides}"

    # Category dot + name
    cat_label = cast.category.replace("_", " ").upper()
    draw.ellipse([hx1, hy + 10, hx1 + 16, hy + 26], fill=accent)
    draw.text((hx1 + 28, hy + 4), f"AI DISPATCH // {cat_label}", font=fonts.mono, fill=accent)

    # Progress pill on top right
    pb = fonts.mono.getbbox(pill_label)
    pw = (pb[2] - pb[0]) + 36
    _draw_rounded_box(draw, (hx2 - pw, hy - 2, hx2, hy + 38), fill=(22, 32, 50), outline=(51, 65, 85), outline_width=2, radius=18)
    draw.text((hx2 - pw + 18, hy + 5), pill_label, font=fonts.mono, fill=(226, 232, 240))
    draw.line([(hx1, hy + 52), (hx2, hy + 52)], fill=(30, 41, 59), width=2)

    # Progress bar
    ratio = slide_index / max(1, total_slides)
    if aspect_ratio == "9:16":
        py = 1435
        _draw_rounded_box(draw, (70, py, width - 70, py + 8), fill=(30, 41, 59), radius=4)
        fill_w = max(12, int((width - 140) * ratio))
        _draw_rounded_box(draw, (70, py, 70 + fill_w, py + 8), fill=accent, radius=4)
    else:
        py = height - 10
        draw.rectangle([0, py, width, height], fill=(20, 29, 46))
        draw.rectangle([0, py, int(width * ratio), height], fill=accent)

    return img


def _draw_prop(
    draw: ImageDraw.ImageDraw,
    prop: str,
    x: float,
    y: float,
    scale: float,
    color: ColorRGB,
    t: float,
    facing: str = "right"
) -> None:
    if prop == "none":
        return

    s = scale
    dir_sign = -1 if facing == "left" else 1

    if prop == "laptop":
        lx, ly = x + dir_sign * 44 * s, y - 62 * s
        # Slim grounded tech stand from floor up to laptop
        _draw_thick_line(draw, (lx, ly + 4 * s), (lx, y), (51, 65, 85), max(2, int(4 * s)))
        _draw_thick_line(draw, (lx - 18 * s, y), (lx + 18 * s, y), (51, 65, 85), max(2, int(4 * s)))
        # Base & glowing screen
        _draw_thick_line(draw, (lx - 26 * s, ly), (lx + 26 * s, ly), (148, 163, 184), max(2, int(5 * s)))
        _draw_thick_line(draw, (lx - 20 * s, ly), (lx - 32 * s, ly - 32 * s), color, max(2, int(5 * s)))
        # Screen glow pulse
        glow_r = (6 + 2 * math.sin(t * 6)) * s
        draw.ellipse([lx - glow_r, ly - 24 * s - glow_r, lx + glow_r, ly - 24 * s + glow_r], fill=_blend((9, 13, 22), color, 0.45))

    elif prop == "megaphone":
        mx, my = x + dir_sign * 55 * s, y - 105 * s
        pts = [
            (mx, my),
            (mx + dir_sign * 34 * s, my - 16 * s),
            (mx + dir_sign * 34 * s, my + 16 * s),
        ]
        draw.polygon(pts, fill=color, outline=(248, 250, 252))
        # Animated sound arcs
        for i in range(3):
            phase = ((t * 2.5 + i * 0.33) % 1.0)
            arc_x = mx + dir_sign * (38 + phase * 36) * s
            arc_h = (10 + phase * 18) * s
            if phase < 0.85:
                _draw_thick_line(draw, (arc_x, my - arc_h), (arc_x + dir_sign * 6 * s, my), color, max(1, int(3 * s)))
                _draw_thick_line(draw, (arc_x + dir_sign * 6 * s, my), (arc_x, my + arc_h), color, max(1, int(3 * s)))

    elif prop == "shield":
        sx, sy = x + dir_sign * 48 * s, y - 78 * s
        pts = [
            (sx, sy - 30 * s),
            (sx + 24 * s, sy - 18 * s),
            (sx + 20 * s, sy + 14 * s),
            (sx, sy + 30 * s),
            (sx - 20 * s, sy + 14 * s),
            (sx - 24 * s, sy - 18 * s),
        ]
        draw.polygon(pts, fill=_blend((9, 13, 22), color, 0.35), outline=color)

    elif prop == "chart":
        cx, cy = x + dir_sign * 72 * s, y - 40 * s
        _draw_rounded_box(draw, (int(cx - 38 * s), int(cy - 68 * s), int(cx + 38 * s), int(cy)), fill=(15, 23, 42), outline=(71, 85, 105), radius=8)
        pts = [
            (cx - 28 * s, cy - 15 * s),
            (cx - 8 * s, cy - 34 * s),
            (cx + 8 * s, cy - 26 * s),
            (cx + 28 * s, cy - 54 * s),
        ]
        for i in range(len(pts) - 1):
            _draw_thick_line(draw, pts[i], pts[i + 1], color, max(2, int(4 * s)))

    elif prop == "server_rack":
        rx, ry = x + dir_sign * 88 * s, y
        _draw_rounded_box(draw, (int(rx - 28 * s), int(ry - 135 * s), int(rx + 28 * s), int(ry)), fill=(15, 23, 42), outline=(71, 85, 105), radius=6)
        for row in range(4):
            by = ry - 118 * s + row * 28 * s
            draw.rectangle([rx - 20 * s, by, rx + 20 * s, by + 14 * s], fill=(30, 41, 59))
            led_on = int((t * 4 + row) % 2) == 0
            led_col = color if led_on else (100, 116, 139)
            draw.ellipse([rx + 10 * s, by + 4 * s, rx + 16 * s, by + 10 * s], fill=led_col)

    elif prop == "whiteboard":
        wx, wy = x + dir_sign * 92 * s, y - 10 * s
        _draw_rounded_box(draw, (int(wx - 45 * s), int(wy - 130 * s), int(wx + 45 * s), int(wy - 45 * s)), fill=(15, 23, 42), outline=color, radius=8)
        _draw_thick_line(draw, (wx - 22 * s, wy - 45 * s), (wx - 30 * s, wy), (100, 116, 139), max(2, int(4 * s)))
        _draw_thick_line(draw, (wx + 22 * s, wy - 45 * s), (wx + 30 * s, wy), (100, 116, 139), max(2, int(4 * s)))
        for row in range(3):
            ly = wy - 110 * s + row * 20 * s
            progress = min(1.0, max(0.2, (t * 0.9 - row * 0.4)))
            _draw_thick_line(draw, (wx - 32 * s, ly), (wx - 32 * s + 60 * s * progress, ly), color, max(2, int(3 * s)))

    elif prop == "chip":
        kx, ky = x + dir_sign * 65 * s, y - 135 * s + math.sin(t * 3.5) * 6 * s
        _draw_rounded_box(draw, (int(kx - 18 * s), int(ky - 18 * s), int(kx + 18 * s), int(ky + 18 * s)), fill=(15, 23, 42), outline=color, radius=5)
        draw.rectangle([kx - 8 * s, ky - 8 * s, kx + 8 * s, ky + 8 * s], fill=color)

    elif prop == "lightbulb":
        bx, by = x, y - 215 * s + math.sin(t * 4.0) * 5 * s
        glow_col = (250, 204, 21)
        draw.ellipse([bx - 16 * s, by - 16 * s, bx + 16 * s, by + 16 * s], fill=_blend((9, 13, 22), glow_col, 0.35))
        draw.ellipse([bx - 10 * s, by - 10 * s, bx + 10 * s, by + 10 * s], fill=glow_col)


def _draw_stickman(
    draw: ImageDraw.ImageDraw,
    actor: StickmanActor,
    base_x: float,
    floor_y: float,
    t: float,
    fonts: FontPack,
    global_scale: float = 1.0,
    is_speaking: bool = True
) -> None:
    s = global_scale * actor.scale
    color = actor.color
    stroke = max(4, int(9 * s))
    dir_sign = -1 if actor.facing == "left" else 1

    # Bounce / celebrate jump
    jump_y = 0.0
    if actor.pose == "celebrate":
        jump_y = abs(math.sin(t * 5.2)) * 22 * s
    elif actor.pose == "wave":
        jump_y = abs(math.sin(t * 2.5)) * 6 * s

    breath = math.sin(t * 3.2) * 2.5 * s
    foot_y = floor_y - jump_y

    # Proportions
    leg_len = 74 * s
    torso_len = 72 * s
    head_r = 25 * s

    hip_x = base_x
    hip_y = foot_y - leg_len + breath * 0.4

    # Torso lean for expressive poses
    lean_x = 0.0
    if actor.pose == "argue_right":
        lean_x = 12 * s
    elif actor.pose == "argue_left":
        lean_x = -12 * s
    elif actor.pose == "type_laptop":
        lean_x = dir_sign * 10 * s

    shoulder_x = hip_x + lean_x
    shoulder_y = hip_y - torso_len + breath

    # Talking head-bob
    head_bob = math.sin(t * 9.0) * 2.5 * s if is_speaking else 0.0
    head_cx = shoulder_x + lean_x * 0.25
    head_cy = shoulder_y - head_r - 8 * s + head_bob

    # Soft ground shadow
    shadow_w = 34 * s * (1.0 - jump_y / (120 * s))
    draw.ellipse([base_x - shadow_w, floor_y - 5 * s, base_x + shadow_w, floor_y + 6 * s], fill=_blend((9, 13, 22), color, 0.25))

    # Draw background prop behind or beside actor
    if actor.prop in ("server_rack", "whiteboard", "chart", "chip", "lightbulb"):
        _draw_prop(draw, actor.prop, base_x, floor_y, s, color, t, actor.facing)

    # Legs
    stance = 20 * s
    knee_bend = 8 * s if actor.pose == "celebrate" else 0.0
    left_foot = (hip_x - stance, foot_y)
    right_foot = (hip_x + stance, foot_y)
    left_knee = (hip_x - stance * 0.65, hip_y + leg_len * 0.5 - knee_bend)
    right_knee = (hip_x + stance * 0.65, hip_y + leg_len * 0.5 - knee_bend)

    _draw_thick_line(draw, (hip_x, hip_y), left_knee, color, stroke)
    _draw_thick_line(draw, left_knee, left_foot, color, stroke)
    _draw_thick_line(draw, (hip_x, hip_y), right_knee, color, stroke)
    _draw_thick_line(draw, right_knee, right_foot, color, stroke)

    # Torso
    _draw_thick_line(draw, (hip_x, hip_y), (shoulder_x, shoulder_y), color, stroke + 1)

    # Arms based on pose
    upper_arm = 38 * s
    forearm = 36 * s
    l_shoulder = (shoulder_x - 4 * s, shoulder_y + 6 * s)
    r_shoulder = (shoulder_x + 4 * s, shoulder_y + 6 * s)

    if actor.pose == "wave":
        l_elbow = (l_shoulder[0] - 22 * s, l_shoulder[1] + 24 * s)
        l_hand = (l_elbow[0] - 8 * s, l_elbow[1] + 24 * s)
        wave_ang = math.sin(t * 7.5) * 0.45
        r_elbow = (r_shoulder[0] + 28 * s, r_shoulder[1] - 12 * s)
        r_hand = (r_elbow[0] + math.sin(wave_ang) * 28 * s, r_elbow[1] - 32 * s)

    elif actor.pose == "celebrate":
        swing = math.sin(t * 6.5) * 10 * s
        l_elbow = (l_shoulder[0] - 26 * s, l_shoulder[1] - 20 * s)
        l_hand = (l_elbow[0] - 12 * s, l_elbow[1] - 32 * s + swing)
        r_elbow = (r_shoulder[0] + 26 * s, r_shoulder[1] - 20 * s)
        r_hand = (r_elbow[0] + 12 * s, r_elbow[1] - 32 * s - swing)

    elif actor.pose == "point_up":
        l_elbow = (l_shoulder[0] - 20 * s, l_shoulder[1] + 26 * s)
        l_hand = (l_elbow[0] + 6 * s, l_elbow[1] + 20 * s)
        bob = math.sin(t * 5.0) * 8 * s
        r_elbow = (r_shoulder[0] + dir_sign * 26 * s, r_shoulder[1] - 18 * s)
        r_hand = (r_elbow[0] + dir_sign * 14 * s, r_elbow[1] - 38 * s + bob)

    elif actor.pose in ("argue_right", "argue_left"):
        jab = math.sin(t * 8.0) * 14 * s
        l_elbow = (l_shoulder[0] - dir_sign * 18 * s, l_shoulder[1] + 22 * s)
        l_hand = (l_elbow[0] + dir_sign * 10 * s, l_elbow[1] + 18 * s)
        r_elbow = (r_shoulder[0] + dir_sign * 26 * s, r_shoulder[1] + 6 * s)
        r_hand = (r_elbow[0] + dir_sign * (28 * s + jab), r_elbow[1] - 12 * s)

    elif actor.pose == "type_laptop":
        typ1 = math.sin(t * 14.0) * 5 * s
        typ2 = math.cos(t * 14.0) * 5 * s
        l_elbow = (l_shoulder[0] + dir_sign * 14 * s, l_shoulder[1] + 28 * s)
        l_hand = (l_elbow[0] + dir_sign * 22 * s, l_elbow[1] - 4 * s + typ1)
        r_elbow = (r_shoulder[0] + dir_sign * 20 * s, r_shoulder[1] + 24 * s)
        r_hand = (r_elbow[0] + dir_sign * 22 * s, r_elbow[1] - 4 * s + typ2)

    elif actor.pose == "think":
        l_elbow = (l_shoulder[0] - 20 * s, l_shoulder[1] + 26 * s)
        l_hand = (l_elbow[0] + 16 * s, l_elbow[1] + 18 * s)
        r_elbow = (r_shoulder[0] + 24 * s, r_shoulder[1] + 12 * s)
        r_hand = (head_cx + 12 * s, head_cy + head_r + 2 * s)

    elif actor.pose in ("megaphone", "shield_up"):
        l_elbow = (l_shoulder[0] - dir_sign * 18 * s, l_shoulder[1] + 26 * s)
        l_hand = (l_elbow[0] - dir_sign * 8 * s, l_elbow[1] + 24 * s)
        r_elbow = (r_shoulder[0] + dir_sign * 24 * s, r_shoulder[1] + 4 * s)
        r_hand = (r_elbow[0] + dir_sign * 22 * s, r_elbow[1] - 14 * s)

    else:  # explain
        g1 = math.sin(t * 5.5) * 12 * s
        g2 = math.cos(t * 5.5) * 12 * s
        l_elbow = (l_shoulder[0] - 22 * s, l_shoulder[1] + 16 * s)
        l_hand = (l_elbow[0] - 14 * s, l_elbow[1] - 10 * s + g1)
        r_elbow = (r_shoulder[0] + 24 * s, r_shoulder[1] + 14 * s)
        r_hand = (r_elbow[0] + 18 * s, r_elbow[1] - 12 * s + g2)

    _draw_thick_line(draw, l_shoulder, l_elbow, color, stroke - 1)
    _draw_thick_line(draw, l_elbow, l_hand, color, stroke - 1)
    _draw_thick_line(draw, r_shoulder, r_elbow, color, stroke - 1)
    _draw_thick_line(draw, r_elbow, r_hand, color, stroke - 1)

    # Handheld props
    if actor.prop in ("laptop", "megaphone", "shield"):
        _draw_prop(draw, actor.prop, base_x, floor_y - jump_y, s, color, t, actor.facing)

    # Head glow ring + filled dark interior + colored stroke
    glow_r = head_r + 6 * s
    draw.ellipse([head_cx - glow_r, head_cy - glow_r, head_cx + glow_r, head_cy + glow_r], fill=_blend((9, 13, 22), color, 0.28))
    draw.ellipse([head_cx - head_r, head_cy - head_r, head_cx + head_r, head_cy + head_r], fill=(15, 23, 42), outline=color, width=max(3, int(6 * s)))

    # Eyes (blink periodically)
    blinking = (t % 3.4) > 3.26
    eye_dx = 7 * s + (3 * s * dir_sign if actor.facing != "front" else 0)
    eye_y = head_cy - 3 * s
    for ex in (head_cx - 7 * s + (2 * s * dir_sign if actor.facing != "front" else 0),
               head_cx + 7 * s + (2 * s * dir_sign if actor.facing != "front" else 0)):
        if blinking:
            draw.line([(ex - 4 * s, eye_y), (ex + 4 * s, eye_y)], fill=(248, 250, 252), width=max(2, int(2 * s)))
        else:
            er = max(2, int(3.2 * s))
            draw.ellipse([ex - er, eye_y - er, ex + er, eye_y + er], fill=(248, 250, 252))

    # Mouth (animated when speaking)
    mouth_y = head_cy + 9 * s
    mouth_x = head_cx + (2 * s * dir_sign if actor.facing != "front" else 0)
    if is_speaking and math.sin(t * 14.0) > -0.1:
        mh = (3 + 3 * abs(math.sin(t * 14.0))) * s
        draw.ellipse([mouth_x - 6 * s, mouth_y - mh * 0.5, mouth_x + 6 * s, mouth_y + mh], fill=color)
    else:
        draw.line([(mouth_x - 5 * s, mouth_y), (mouth_x + 5 * s, mouth_y)], fill=color, width=max(2, int(2 * s)))

    # Accessories
    if actor.accessory == "glasses":
        gx_off = 2 * s * dir_sign if actor.facing != "front" else 0
        draw.rectangle([head_cx - 14 * s + gx_off, eye_y - 6 * s, head_cx - 1 * s + gx_off, eye_y + 5 * s], outline=(248, 250, 252), width=max(2, int(2 * s)))
        draw.rectangle([head_cx + 1 * s + gx_off, eye_y - 6 * s, head_cx + 14 * s + gx_off, eye_y + 5 * s], outline=(248, 250, 252), width=max(2, int(2 * s)))
    elif actor.accessory == "visor":
        vx_off = 3 * s * dir_sign if actor.facing != "front" else 0
        _draw_rounded_box(draw, (int(head_cx - 18 * s + vx_off), int(eye_y - 6 * s), int(head_cx + 18 * s + vx_off), int(eye_y + 6 * s)), fill=_blend((15, 23, 42), color, 0.7), outline=(248, 250, 252), outline_width=2, radius=4)
    elif actor.accessory == "antenna":
        _draw_thick_line(draw, (head_cx, head_cy - head_r), (head_cx + math.sin(t * 4) * 5 * s, head_cy - head_r - 18 * s), color, max(2, int(3 * s)))
        draw.ellipse([head_cx + math.sin(t * 4) * 5 * s - 5 * s, head_cy - head_r - 23 * s, head_cx + math.sin(t * 4) * 5 * s + 5 * s, head_cy - head_r - 13 * s], fill=(250, 204, 21))
    elif actor.accessory == "headphones":
        draw.arc([head_cx - head_r - 4 * s, head_cy - head_r - 6 * s, head_cx + head_r + 4 * s, head_cy + head_r], 180, 360, fill=(226, 232, 240), width=max(3, int(4 * s)))
        draw.rounded_rectangle([head_cx - head_r - 7 * s, head_cy - 8 * s, head_cx - head_r + 2 * s, head_cy + 10 * s], radius=3, fill=color)
        draw.rounded_rectangle([head_cx + head_r - 2 * s, head_cy - 8 * s, head_cx + head_r + 7 * s, head_cy + 10 * s], radius=3, fill=color)
    elif actor.accessory == "cap":
        draw.arc([head_cx - head_r, head_cy - head_r - 4 * s, head_cx + head_r, head_cy + 4 * s], 180, 360, fill=color, width=max(4, int(7 * s)))
        _draw_thick_line(draw, (head_cx - 4 * s, head_cy - head_r + 4 * s), (head_cx + dir_sign * 34 * s, head_cy - head_r + 6 * s), color, max(3, int(5 * s)))
    elif actor.accessory == "hoodie":
        draw.arc([head_cx - head_r - 6 * s, head_cy - head_r - 8 * s, head_cx + head_r + 6 * s, head_cy + head_r + 6 * s], 155, 385, fill=color, width=max(3, int(5 * s)))

    # Name badge beneath floor
    nb = fonts.tag.getbbox(actor.name)
    nw = (nb[2] - nb[0]) + 18
    _draw_rounded_box(draw, (int(base_x - nw / 2), int(floor_y + 10 * s), int(base_x + nw / 2), int(floor_y + 34 * s)), fill=(15, 23, 42), outline=color, outline_width=1, radius=10)
    draw.text((int(base_x - (nb[2] - nb[0]) / 2), int(floor_y + 13 * s)), actor.name, font=fonts.tag, fill=color)

    # Optional speech bubble
    if actor.speech_bubble and t > 0.25:
        sb = fonts.tag.getbbox(actor.speech_bubble)
        sw = (sb[2] - sb[0]) + 22
        sh = 30
        bx = int(head_cx - sw / 2)
        by = int(head_cy - head_r - 58 * s)
        _draw_rounded_box(draw, (bx, by, bx + sw, by + sh), fill=color, radius=12)
        draw.text((bx + 11, by + 5), actor.speech_bubble, font=fonts.tag, fill=(9, 13, 22))


def _draw_slide_content_card(
    draw: ImageDraw.ImageDraw,
    slide_data: Dict[str, Any],
    cast: SceneCast,
    card_box: Tuple[int, int, int, int],
    t: float,
    duration: float,
    fonts: FontPack
) -> None:
    x1, y1, x2, y2 = card_box
    w = x2 - x1
    accent = cast.accent_color
    layout = slide_data.get("layout_type", "bullet_list")
    heading = str(slide_data.get("heading", ""))
    body_points = slide_data.get("body_points") or []
    highlight = slide_data.get("highlight_value")

    if layout == "title_hook":
        cy = y1 + 30
        if highlight:
            hb = fonts.mono.getbbox(str(highlight))
            hw = (hb[2] - hb[0]) + 32
            _draw_rounded_box(draw, (x1, cy, x1 + hw, cy + 44), fill=_blend((9, 13, 22), accent, 0.2), outline=accent, outline_width=2, radius=10)
            draw.text((x1 + 16, cy + 10), str(highlight), font=fonts.mono, fill=accent)
            cy += 68

        h_lines = _wrap_text(heading, fonts.h1, w - 20, max_lines=3)
        for line in h_lines:
            draw.text((x1, cy), line, font=fonts.h1, fill=(248, 250, 252))
            cy += int(fonts.h1.size * 1.25)

        cy += 20
        for idx, pt in enumerate(body_points[:3]):
            appear_t = idx * 0.45
            if t < appear_t:
                continue
            fade = min(1.0, (t - appear_t) / 0.3)
            box_fill = _blend((9, 13, 22), (22, 32, 50), fade)
            pt_lines = _wrap_text(pt, fonts.body, w - 70, max_lines=2)
            box_h = 34 + len(pt_lines) * int(fonts.body.size * 1.3)
            _draw_rounded_box(draw, (x1, cy, x2, cy + box_h), fill=box_fill, outline=(51, 65, 85), radius=14)
            draw.text((x1 + 22, cy + 16), ">", font=fonts.body_bold, fill=accent)
            ty = cy + 16
            for pl in pt_lines:
                draw.text((x1 + 50, ty), pl, font=fonts.body, fill=(226, 232, 240))
                ty += int(fonts.body.size * 1.3)
            cy += box_h + 16

    elif layout == "metric_highlight":
        cy = y1 + 24
        h_lines = _wrap_text(heading.upper(), fonts.h2, w - 20, max_lines=2)
        for line in h_lines:
            lb = fonts.h2.getbbox(line)
            lw = lb[2] - lb[0]
            draw.text((x1 + (w - lw) // 2, cy), line, font=fonts.h2, fill=(148, 163, 184))
            cy += int(fonts.h2.size * 1.25)

        cy += 24
        if highlight:
            pulse = 1.0 + 0.03 * math.sin(t * 5.0)
            stat_str = str(highlight)
            sb = fonts.metric.getbbox(stat_str)
            sw = sb[2] - sb[0]
            sh = sb[3] - sb[1]
            card_pad = 36
            _draw_rounded_box(
                draw,
                (x1 + 20, cy, x2 - 20, cy + sh + card_pad * 2),
                fill=_blend((9, 13, 22), (245, 158, 11), 0.14),
                outline=(245, 158, 11),
                outline_width=3,
                radius=22
            )
            draw.text((x1 + (w - sw) // 2, cy + card_pad - 6), stat_str, font=fonts.metric, fill=(250, 204, 21))
            cy += sh + card_pad * 2 + 28

        for idx, pt in enumerate(body_points[:3]):
            if t < idx * 0.5:
                continue
            pt_lines = _wrap_text(pt, fonts.body, w - 80, max_lines=2)
            box_h = 28 + len(pt_lines) * int(fonts.body.size * 1.25)
            _draw_rounded_box(draw, (x1 + 20, cy, x2 - 20, cy + box_h), fill=(20, 29, 46), outline=(51, 65, 85), radius=14)
            ty = cy + 14
            for pl in pt_lines:
                pb = fonts.body.getbbox(pl)
                draw.text((x1 + (w - (pb[2] - pb[0])) // 2, ty), pl, font=fonts.body, fill=(226, 232, 240))
                ty += int(fonts.body.size * 1.25)
            cy += box_h + 14

    elif layout == "comparison":
        cy = y1 + 16
        h_lines = _wrap_text(heading, fonts.h2, w - 20, max_lines=2)
        for line in h_lines:
            lb = fonts.h2.getbbox(line)
            draw.text((x1 + (w - (lb[2] - lb[0])) // 2, cy), line, font=fonts.h2, fill=(248, 250, 252))
            cy += int(fonts.h2.size * 1.25)

        cy += 20
        col_gap = 28
        col_w = (w - col_gap) // 2

        left_title = str(slide_data.get("comparison_left_title") or "PREVIOUS")[:20].upper()
        left_pts = slide_data.get("comparison_left_points") or ["Legacy bottleneck", "High overhead"]
        right_title = str(slide_data.get("comparison_right_title") or "NEW WAY")[:20].upper()
        right_pts = slide_data.get("comparison_right_points") or ["Zero-shot speed", "Native tooling"]

        max_pts = max(len(left_pts[:4]), len(right_pts[:4]))
        col_h = min(y2 - cy - 10, max(260, 110 + max_pts * 72))
        right_accent = (56, 189, 248) if accent == (244, 63, 94) else accent

        # Left column (Coral/Red)
        lx1, lx2 = x1, x1 + col_w
        _draw_rounded_box(draw, (lx1, cy, lx2, cy + col_h), fill=(36, 17, 28), outline=(251, 113, 133), outline_width=2, radius=18)
        draw.text((lx1 + 22, cy + 20), left_title, font=fonts.mono, fill=(251, 113, 133))
        draw.line([(lx1 + 20, cy + 56), (lx2 - 20, cy + 56)], fill=(120, 45, 65), width=2)
        ly = cy + 74
        for pt in left_pts[:4]:
            for pl in _wrap_text(f"x {pt}", fonts.small, col_w - 40, max_lines=3):
                draw.text((lx1 + 22, ly), pl, font=fonts.small, fill=(226, 232, 240))
                ly += int(fonts.small.size * 1.3)
            ly += 12

        # Right column (Positive Accent)
        rx1, rx2 = lx2 + col_gap, x2
        _draw_rounded_box(draw, (rx1, cy, rx2, cy + col_h), fill=(13, 33, 52), outline=right_accent, outline_width=3, radius=18)
        draw.text((rx1 + 22, cy + 20), right_title, font=fonts.mono, fill=right_accent)
        draw.line([(rx1 + 20, cy + 56), (rx2 - 20, cy + 56)], fill=_blend((13, 33, 52), right_accent, 0.5), width=2)
        ry = cy + 74
        for pt in right_pts[:4]:
            for pl in _wrap_text(f"+ {pt}", fonts.small, col_w - 40, max_lines=3):
                draw.text((rx1 + 22, ry), pl, font=fonts.small, fill=(255, 255, 255))
                ry += int(fonts.small.size * 1.3)
            ry += 12

        # VS Badge
        vs_cx = x1 + w // 2
        vs_cy = cy + col_h // 2
        draw.ellipse([vs_cx - 26, vs_cy - 26, vs_cx + 26, vs_cy + 26], fill=(245, 158, 11), outline=(9, 13, 22), width=3)
        draw.text((vs_cx - 15, vs_cy - 11), "VS", font=fonts.mono, fill=(9, 13, 22))

    else:  # bullet_list
        cy = y1 + 16
        # Left accent stripe + heading
        h_lines = _wrap_text(heading, fonts.h2, w - 40, max_lines=2)
        stripe_h = len(h_lines) * int(fonts.h2.size * 1.25)
        draw.rectangle([x1, cy, x1 + 8, cy + stripe_h], fill=accent)
        for line in h_lines:
            draw.text((x1 + 24, cy), line, font=fonts.h2, fill=(248, 250, 252))
            cy += int(fonts.h2.size * 1.25)

        cy += 24
        num_pts = max(1, len(body_points[:4]))
        step_dur = (duration * 0.75) / num_pts
        active_idx = min(num_pts - 1, int(t / max(0.3, step_dur)))

        for idx, pt in enumerate(body_points[:4]):
            appear_t = idx * 0.45
            if t < appear_t:
                continue
            is_active = idx == active_idx
            outline_col = accent if is_active else (45, 58, 82)
            fill_col = _blend((15, 23, 42), accent, 0.12) if is_active else (15, 23, 42)
            pt_lines = _wrap_text(pt.lstrip("• ").strip(), fonts.body, w - 95, max_lines=2)
            box_h = 32 + len(pt_lines) * int(fonts.body.size * 1.3)

            _draw_rounded_box(draw, (x1, cy, x2, cy + box_h), fill=fill_col, outline=outline_col, outline_width=2 if is_active else 1, radius=14)
            # Check circle
            draw.ellipse([x1 + 18, cy + 18, x1 + 50, cy + 50], fill=accent if is_active else (51, 65, 85))
            draw.text((x1 + 27, cy + 21), str(idx + 1), font=fonts.mono, fill=(9, 13, 22) if is_active else (226, 232, 240))

            ty = cy + 16
            for pl in pt_lines:
                draw.text((x1 + 66, ty), pl, font=fonts.body, fill=(248, 250, 252) if is_active else (203, 213, 225))
                ty += int(fonts.body.size * 1.3)
            cy += box_h + 16


def render_animated_slide_clip(
    slide_data: Dict[str, Any],
    story_context: str,
    slide_index: int,
    total_slides: int,
    audio_path: str,
    srt_path: str,
    duration: float,
    output_clip_path: str,
    aspect_ratio: str = "9:16",
    video_type: str = "SHORT",
    fps: int = 24,
    burn_captions: bool = False
) -> bool:
    """
    Universally renders an animated multi-color stickman scene for either 9:16 (Shorts/Reels)
    or 16:9 (Long-Form Deep Dive) and pipes raw RGB frames straight to FFmpeg.
    """
    os.makedirs(os.path.dirname(output_clip_path), exist_ok=True)
    width, height = (1080, 1920) if aspect_ratio == "9:16" else (1920, 1080)
    fonts = FontPack(scale=1.0 if aspect_ratio == "9:16" else 1.02)

    cast = build_scene_cast(
        slide_data=slide_data,
        story_context=story_context,
        slide_index=slide_index,
        total_slides=total_slides,
        video_type=video_type
    )

    bg_base = _build_static_stage_bg(width, height, cast, slide_index, total_slides, aspect_ratio, fonts)

    # Define responsive layout regions
    if aspect_ratio == "9:16":
        card_box = (70, 230, width - 70, 930)
        stage_x1, stage_x2 = 70, width - 70
        floor_y = 1385
        stickman_scale = 1.25
    else:
        stage_x1, stage_x2 = 90, 760
        floor_y = 850
        card_box = (810, 145, width - 90, 905)
        stickman_scale = 1.45

    # Position 1, 2, or 3+ stickmen evenly across the stage floor
    num_actors = len(cast.actors)
    stage_w = stage_x2 - stage_x1
    actor_positions: List[float] = []
    if num_actors == 1:
        actor_positions = [stage_x1 + stage_w * 0.5]
    elif num_actors == 2:
        actor_positions = [stage_x1 + stage_w * 0.30, stage_x1 + stage_w * 0.70]
    else:
        for i in range(num_actors):
            frac = (i + 1) / (num_actors + 1)
            actor_positions.append(stage_x1 + stage_w * frac)

    # Build FFmpeg command with subtitle burn-in + fallback
    from src.media_engine.video_assembler import escape_ffmpeg_path
    escaped_srt = escape_ffmpeg_path(srt_path)
    font_size = "16" if aspect_ratio == "9:16" else "22"
    # Note: PlayResY defaults to 288 in libass SRT renderer; MarginV=65 places Shorts captions right below stage & above YouTube bottom UI
    margin_v = "65" if aspect_ratio == "9:16" else "24"
    subtitle_filter = (
        f"subtitles='{escaped_srt}':force_style='FontSize={font_size},"
        f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=3,Outline=2,Shadow=1,MarginV={margin_v},Alignment=2'"
    )

    def _run_ffmpeg_pipe(use_subtitles: bool) -> bool:
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{width}x{height}",
            "-r", str(fps),
            "-i", "-",
            "-i", audio_path,
        ]
        if use_subtitles and os.path.exists(srt_path) and os.path.getsize(srt_path) > 0:
            cmd.extend(["-vf", subtitle_filter])
        cmd.extend([
            "-c:v", "libx264",
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-t", f"{duration:.3f}",
            output_clip_path
        ])

        import tempfile
        err_file = tempfile.TemporaryFile()
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_file)
        total_frames = max(fps, int(math.ceil(duration * fps)))
        try:
            for f_idx in range(total_frames):
                t = f_idx / float(fps)
                frame = bg_base.copy()
                draw = ImageDraw.Draw(frame)

                # Grounded stage floor line
                draw.line([(stage_x1, floor_y), (stage_x2, floor_y)], fill=cast.accent_color, width=3)

                # Draw slide content card (animated reveal)
                _draw_slide_content_card(draw, slide_data, cast, card_box, t, duration, fonts)

                # Draw animated multi-color stickmen
                for actor_idx, (actor, ax) in enumerate(zip(cast.actors, actor_positions)):
                    # Alternate speaking cadence subtly when multiple stickmen appear
                    is_speaking = (actor_idx == 0) or (int(t / 2.2) % num_actors == actor_idx)
                    _draw_stickman(
                        draw=draw,
                        actor=actor,
                        base_x=ax,
                        floor_y=floor_y,
                        t=t,
                        fonts=fonts,
                        global_scale=stickman_scale,
                        is_speaking=is_speaking
                    )

                if proc.stdin:
                    proc.stdin.write(frame.tobytes())

            if proc.stdin:
                proc.stdin.close()
            proc.wait()
            err_file.seek(0)
            stderr_data = err_file.read()
            err_file.close()
            if proc.returncode != 0:
                logger.warning(f"FFmpeg pipe error (subtitles={use_subtitles}): {stderr_data.decode('utf-8', errors='ignore')[:300]}")
                return False
            return True
        except BrokenPipeError:
            proc.wait()
            err_file.seek(0)
            stderr_data = err_file.read()
            err_file.close()
            logger.warning(f"FFmpeg broken pipe (subtitles={use_subtitles}): {stderr_data.decode('utf-8', errors='ignore')[:300]}")
            return False

    if burn_captions:
        if _run_ffmpeg_pipe(use_subtitles=True):
            return True
        logger.info("Retrying animated clip render without SRT subtitle filter...")

    return _run_ffmpeg_pipe(use_subtitles=False)
