"""
ΛΞTHERBØT — AAA Luxury Pair Streak Card Compositor
Uses a high-resolution painted Fantasy RPG template (assets/streak_template_luxury.png)
with per-tier color grading, real Discord avatars, metallic gradient typography,
and seamless 12-frame animated GIF compositing.
Zero changes required to database, commands, rewards, or streak calculations.
"""

from __future__ import annotations

import colorsys
import io
import math
import os
import random
from functools import lru_cache
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

# =============================================================================
# 1. OFFICIAL TIER CONFIGURATION (7 TIERS — EXACT MILESTONE RULES)
# =============================================================================

CANVAS_W = 960
CANVAS_H = 540
OUTPUT_SIZE = (800, 450)
NUM_FRAMES = 10
FRAME_DURATION_MS = 130

GOLD_DARK = (120, 82, 22)
GOLD_MID = (212, 168, 68)
GOLD_BRIGHT = (255, 228, 138)
GOLD_WHITE = (255, 248, 214)

FROST_PRIMARY = (115, 232, 255)
FROST_WHITE = (232, 252, 255)

# Template slot coordinates for 960x540 resized assets/streak_template_luxury.png
TEMPLATE_SLOTS = {
    "left_av": (163, 174, 150),     # cx, cy, diameter
    "right_av": (798, 174, 148),
    "top_banner": (480, 31, 310),   # cx, cy, max_w
    "left_name": (163, 286, 150),
    "right_name": (798, 286, 150),
    "hari_shield": (480, 260, 248),
    "rel_badge": (480, 313, 160),
    "prog_label": (480, 344, 380),
    "prog_bar": (106, 365, 854, 382),  # x0, y0, x1, y1
    "hud_boxes": [
        (46, 405, 262, 474),
        (274, 405, 472, 474),
        (488, 405, 686, 474),
        (698, 405, 914, 474),
    ],
}

STREAK_LUXURY_TIERS: dict[str, dict[str, Any]] = {
    "STARTER": {
        "flame": {"h_scale": 0.68, "w_scale": 0.74, "turb": 0.36, "sway": 0.42, "warp_px": 4.0, "speed": 1, "intensity": 0.62, "sparks": 6, "mode": "gentle"},
        "level": 1, "min_days": 1, "next_days": 3, "next_label": "KUNING",
        "primary": (255, 198, 128), "secondary": (182, 132, 88),
        "target_hue": 0.075, "hue_spread": 0.14, "sat_mul": 0.38, "bri_mul": 0.78,
        "particle_count": 14, "ember_count": 10,
    },
    "UNCOMMON": {
        "flame": {"h_scale": 0.80, "w_scale": 0.84, "turb": 0.54, "sway": 0.62, "warp_px": 6.2, "speed": 1, "intensity": 0.82, "sparks": 10, "mode": "active"},
        "level": 2, "min_days": 3, "next_days": 10, "next_label": "ORANYE",
        "primary": (255, 214, 58), "secondary": (228, 168, 32),
        "target_hue": 0.128, "hue_spread": 0.16, "sat_mul": 1.08, "bri_mul": 1.04,
        "particle_count": 22, "ember_count": 14,
    },
    "RARE": {
        "flame": {"h_scale": 0.92, "w_scale": 0.92, "turb": 0.72, "sway": 0.80, "warp_px": 8.0, "speed": 2, "intensity": 0.94, "sparks": 14, "mode": "aggressive"},
        "level": 3, "min_days": 10, "next_days": 30, "next_label": "MERAH",
        "primary": (255, 122, 24), "secondary": (214, 78, 18),
        "target_hue": 0.048, "hue_spread": 0.14, "sat_mul": 1.22, "bri_mul": 0.98,
        "particle_count": 26, "ember_count": 18,
    },
    "EPIC": {
        "flame": {"h_scale": 1.02, "w_scale": 0.98, "turb": 0.86, "sway": 0.92, "warp_px": 9.4, "speed": 2, "intensity": 1.04, "sparks": 18, "mode": "roaring"},
        "level": 4, "min_days": 30, "next_days": 100, "next_label": "PINK",
        "primary": (242, 42, 68), "secondary": (148, 18, 36),
        "target_hue": 0.985, "hue_spread": 0.14, "sat_mul": 1.24, "bri_mul": 0.86,
        "particle_count": 32, "ember_count": 22,
    },
    "LEGENDARY": {
        "flame": {"h_scale": 1.08, "w_scale": 1.04, "turb": 0.82, "sway": 1.08, "warp_px": 9.8, "speed": 2, "intensity": 1.10, "sparks": 20, "mode": "celestial"},
        "level": 5, "min_days": 100, "next_days": 200, "next_label": "UNGU",
        "primary": (255, 96, 182), "secondary": (216, 86, 186),
        "target_hue": 0.905, "hue_spread": 0.22, "sat_mul": 1.04, "bri_mul": 1.04,
        "particle_count": 38, "ember_count": 24,
    },
    "MYTHIC": {
        "flame": {"h_scale": 1.14, "w_scale": 1.10, "turb": 0.98, "sway": 1.15, "warp_px": 10.6, "speed": 3, "intensity": 1.16, "sparks": 24, "mode": "cosmic"},
        "level": 6, "min_days": 200, "next_days": 365, "next_label": "IMMORTAL",
        "primary": (172, 78, 255), "secondary": (236, 64, 212),
        "target_hue": 0.768, "hue_spread": 0.45, "sat_mul": 1.18, "bri_mul": 1.02,
        "particle_count": 44, "ember_count": 26,
    },
    "IMMORTAL": {
        "flame": {"h_scale": 1.20, "w_scale": 1.16, "turb": 1.12, "sway": 1.24, "warp_px": 11.8, "speed": 3, "intensity": 1.26, "sparks": 28, "mode": "divine"},
        "level": 7, "min_days": 365, "next_days": 365, "next_label": "MAX TIER",
        "primary": (44, 224, 255), "secondary": (72, 178, 255),
        "target_hue": 0.525, "hue_spread": 0.22, "sat_mul": 1.16, "bri_mul": 1.06,
        "particle_count": 54, "ember_count": 30,
    },
}

def resolve_luxury_tier_key(count: int) -> str:
    if count >= 365:
        return "IMMORTAL"
    if count >= 200:
        return "MYTHIC"
    if count >= 100:
        return "LEGENDARY"
    if count >= 30:
        return "EPIC"
    if count >= 10:
        return "RARE"
    if count >= 3:
        return "UNCOMMON"
    return "STARTER"


def _fmt_short_cash(val: int) -> str:
    val = int(val or 0)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.1f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}K"
    return str(val)


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _rgba(rgb: tuple[int, int, int], a: int) -> tuple[int, int, int, int]:
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), max(0, min(255, int(a))))


# =============================================================================
# 2. TEMPLATE LOADER & PER-TIER HUE GRADING (CACHED)
# =============================================================================

_TEMPLATE_CACHE: dict[tuple[str, bool], Image.Image] = {}


def _find_luxury_template() -> str | None:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "assets", "streak_template_luxury.png"),
        os.path.join(base_dir, "streak_template_luxury.png"),
        os.path.join(os.getcwd(), "assets", "streak_template_luxury.png"),
    ]
    for p in candidates:
        if os.path.isfile(p):
            return p
    return None


def _shift_violet_hue_keep_gold(
    im: Image.Image,
    target_hue: float,
    hue_spread: float,
    sat_mul: float,
    bri_mul: float,
) -> Image.Image:
    """Remap purple/violet/magenta energy aura toward an exact tier target_hue using a
    soft-feathered mask while keeping metallic gold crowns, chains, frames, and bevels untouched."""
    arr = np.array(im.convert("RGB"), dtype=np.float32) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    deltac = maxc - minc
    sat = np.where(maxc > 1e-5, deltac / np.maximum(maxc, 1e-5), 0.0)

    # RGB -> Hue [0..1]
    h = np.zeros_like(maxc)
    mask_r = (deltac > 1e-5) & (maxc == r)
    mask_g = (deltac > 1e-5) & (maxc == g)
    mask_b = (deltac > 1e-5) & (maxc == b)
    h[mask_r] = ((g[mask_r] - b[mask_r]) / deltac[mask_r]) % 6.0
    h[mask_g] = ((b[mask_g] - r[mask_g]) / deltac[mask_g]) + 2.0
    h[mask_b] = ((r[mask_b] - g[mask_b]) / deltac[mask_b]) + 4.0
    h /= 6.0

    # Smooth feathered aura mask targeting purple/indigo/violet/magenta (center ~0.759)
    # Ramps softly so zero cobalt/purple fringes remain while preserving blacks & whites.
    wh_low = np.clip((h - 0.58) / 0.08, 0.0, 1.0)
    wh_high = np.clip((0.99 - h) / 0.05, 0.0, 1.0)
    wh = np.minimum(wh_low, wh_high)
    # Wrap-friendly safeguard: include deep crimson-magenta wisps (h >= 0.96) ONLY when blue > green
    cool_magenta = (h >= 0.94) & (b > g * 1.06)
    wh = np.where(cool_magenta, np.clip((b - g * 1.02) / 0.14, 0.0, 1.0), wh)

    ws = np.clip((sat - 0.06) / 0.12, 0.0, 1.0)
    wv = np.clip((maxc - 0.04) / 0.08, 0.0, 1.0)
    aura_w = wh * ws * wv

    # Strict metallic gold / warm bronze / amber flame protection
    gold_protect = ((h >= 0.005) & (h <= 0.22)) | ((r > b * 1.35) & (g > b * 1.05))
    aura_w = np.where(gold_protect, 0.0, aura_w)

    # Map source hue around template median (0.759) tightly onto tier's exact target_hue
    src_center = 0.759
    delta_h = ((h - src_center + 0.5) % 1.0) - 0.5
    mapped_h = (target_hue + delta_h * hue_spread) % 1.0

    new_s = np.clip(sat * (1.0 + aura_w * (sat_mul - 1.0)), 0.0, 1.0)
    new_v = np.clip(maxc * (1.0 + aura_w * (bri_mul - 1.0)), 0.0, 1.0)

    # Vectorized HSV -> RGB for the recolored aura layer
    i = np.floor(mapped_h * 6.0).astype(np.int32)
    f = mapped_h * 6.0 - i
    p_ = new_v * (1.0 - new_s)
    q_ = new_v * (1.0 - f * new_s)
    t_ = new_v * (1.0 - (1.0 - f) * new_s)
    i = i % 6

    recolored = np.zeros_like(arr)
    for k, (rk, gk, bk) in enumerate([
        (new_v, t_, p_), (q_, new_v, p_), (p_, new_v, t_),
        (p_, q_, new_v), (t_, p_, new_v), (new_v, p_, q_),
    ]):
        m = (i == k)
        recolored[..., 0][m] = rk[m]
        recolored[..., 1][m] = gk[m]
        recolored[..., 2][m] = bk[m]

    # Soft alpha blend between original pixel (gold/black/white) and calibrated tier aura
    w3 = aura_w[..., np.newaxis]
    out = arr * (1.0 - w3) + recolored * w3
    rgb_u8 = np.clip(out * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(rgb_u8, "RGB").convert("RGBA")

def _get_graded_template(tier_key: str, is_frozen: bool) -> Image.Image | None:
    ck = (tier_key, is_frozen)
    if ck in _TEMPLATE_CACHE:
        return _TEMPLATE_CACHE[ck]

    tpl_path = _find_luxury_template()
    if not tpl_path:
        return None

    cfg = STREAK_LUXURY_TIERS[tier_key]
    _theme_png = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "assets",
        "streak_themes",
        f"streak_{tier_key.lower()}.png",
    )
    if os.path.exists(_theme_png):
        graded = Image.open(_theme_png).convert("RGBA")
        if graded.size != (CANVAS_W, CANVAS_H):
            graded = graded.resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
    else:
        raw = Image.open(tpl_path).convert("RGB").resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
        graded = _shift_violet_hue_keep_gold(raw, cfg["target_hue"], cfg["hue_spread"], cfg["sat_mul"], cfg["bri_mul"])

    if is_frozen:
        # Transform entire tier PNG into a crisp icy-blue frozen theme (0 extra files/RAM)
        arr = np.asarray(graded.convert("RGB"), dtype=np.float32)
        lum = (0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2])[..., None]
        desat = arr * 0.25 + lum * 0.75
        ice_tint = np.array([115.0, 205.0, 255.0], dtype=np.float32) / 255.0
        iced = np.clip(desat * (0.45 + 0.90 * ice_tint) + np.array([6.0, 22.0, 42.0]), 0, 255).astype(np.uint8)
        graded = Image.fromarray(iced, mode="RGB").convert("RGBA")

        frost = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(frost)
        fd.polygon([(0, 0), (290, 0), (0, 220)], fill=_rgba(FROST_WHITE, 82))
        fd.polygon([(CANVAS_W, 0), (CANVAS_W - 290, 0), (CANVAS_W, 220)], fill=_rgba(FROST_WHITE, 82))
        fd.polygon([(0, CANVAS_H), (260, CANVAS_H), (0, CANVAS_H - 180)], fill=_rgba(FROST_PRIMARY, 95))
        fd.polygon([(CANVAS_W, CANVAS_H), (CANVAS_W - 260, CANVAS_H), (CANVAS_W, CANVAS_H - 180)], fill=_rgba(FROST_PRIMARY, 95))
        fd.rectangle((0, 0, CANVAS_W, 18), fill=_rgba(FROST_PRIMARY, 85))
        fd.rectangle((0, CANVAS_H - 18, CANVAS_W, CANVAS_H), fill=_rgba(FROST_PRIMARY, 85))
        frost = frost.filter(ImageFilter.GaussianBlur(16))
        graded.alpha_composite(frost)

    if len(_TEMPLATE_CACHE) >= 1:
        _TEMPLATE_CACHE.clear()
    _TEMPLATE_CACHE[ck] = graded
    return graded


# =============================================================================
# 3. FONTS & TEXT HELPERS
# =============================================================================

@lru_cache(maxsize=64)
def _load_font(size: int, style: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates_map = {
        "display": [
            "/usr/share/fonts/opentype/urw-base35/NimbusRoman-BoldItalic.otf",
            "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ],
        "bold": [
            "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
            "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ],
        "semibold": [
            "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
            "/usr/share/fonts/opentype/inter/InterDisplay-Medium.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ],
    }
    for path in candidates_map.get(style, candidates_map["bold"]):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _fit_text(draw: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 11, style: str = "bold"):
    sz = start_sz
    while sz >= min_sz:
        f = _load_font(sz, style)
        bbox = draw.textbbox((0, 0), text, font=f)
        if (bbox[2] - bbox[0]) <= max_w:
            return f, text
        sz -= 1
    f = _load_font(min_sz, style)
    t = text
    while len(t) > 1:
        if (draw.textbbox((0, 0), t + "…", font=f)[2] - draw.textbbox((0, 0), t + "…", font=f)[0]) <= max_w:
            return f, t + "…"
        t = t[:-1]
    return f, t


def _draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: tuple[int, int, int, int]):
    ri = r * 0.22
    pts = [
        (cx, cy - r), (cx + ri, cy - ri),
        (cx + r, cy), (cx + ri, cy + ri),
        (cx, cy + r), (cx - ri, cy + ri),
        (cx - r, cy), (cx - ri, cy - ri),
    ]
    draw.polygon(pts, fill=color)


def _draw_diamond(draw: ImageDraw.ImageDraw, cx: float, cy: float, rx: float, ry: float, fill, outline=None, width=1):
    pts = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    draw.polygon(pts, fill=fill, outline=outline)
    if outline and width > 1:
        draw.line(pts + [pts[0]], fill=outline, width=width)


def _draw_hud_icon(draw: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, color: tuple[int, int, int]):
    c = _rgba(color, 255)
    hi = _rgba((255, 255, 255), 235)
    if kind == "calendar":
        draw.rounded_rectangle((cx - 11, cy - 9, cx + 11, cy + 11), radius=3, fill=_rgba(color, 65), outline=c, width=2)
        draw.rectangle((cx - 11, cy - 9, cx + 11, cy - 3), fill=c)
        for sx in (-5, 5):
            draw.line([(cx + sx, cy - 13), (cx + sx, cy - 7)], fill=hi, width=2)
    elif kind == "chat":
        draw.rounded_rectangle((cx - 12, cy - 9, cx + 12, cy + 6), radius=6, fill=_rgba(color, 95), outline=c, width=2)
        draw.polygon([(cx - 5, cy + 5), (cx - 9, cy + 12), (cx + 1, cy + 5)], fill=c)
        for dx in (-5, 0, 5):
            draw.ellipse((cx + dx - 1.5, cy - 2.8, cx + dx + 1.5, cy + 0.2), fill=hi)
    elif kind == "level":
        pts = [(cx, cy - 12), (cx + 10, cy + 1), (cx + 4, cy + 1), (cx + 4, cy + 11), (cx - 4, cy + 11), (cx - 4, cy + 1), (cx - 10, cy + 1)]
        draw.polygon(pts, fill=_rgba(color, 145), outline=hi)
    elif kind == "cash":
        for dy in (6, 0, -6):
            draw.ellipse((cx - 9, cy + dy - 4, cx + 9, cy + dy + 4), fill=_rgba(GOLD_MID, 235), outline=_rgba(GOLD_WHITE, 235), width=1)
        draw.ellipse((cx - 9, cy - 9, cx + 9, cy - 2), fill=_rgba(GOLD_BRIGHT, 255), outline=_rgba(GOLD_WHITE, 255), width=1)


def _draw_gradient_text(
    canvas: Image.Image,
    text: str,
    cx: float, cy: float,
    font: ImageFont.FreeTypeFont,
    top_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
    glow_rgb: tuple[int, int, int],
    stroke_w: int = 3,
):
    tmp_d = ImageDraw.Draw(canvas)
    bbox = tmp_d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = 24
    layer = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    tx, ty = pad - bbox[0], pad - bbox[1]

    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.text((tx, ty), text, font=font, fill=_rgba(glow_rgb, 210), stroke_width=stroke_w + 3, stroke_fill=_rgba(glow_rgb, 175))
    glow = glow.filter(ImageFilter.GaussianBlur(7))
    layer.alpha_composite(glow)

    ld.text((tx + 2, ty + 4), text, font=font, fill=(6, 3, 12, 235), stroke_width=stroke_w + 1, stroke_fill=(6, 3, 12, 235))

    mask = Image.new("L", layer.size, 0)
    ImageDraw.Draw(mask).text((tx, ty), text, font=font, fill=255)
    grad = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    px = grad.load()
    for y in range(layer.height):
        t = max(0.0, min(1.0, (y - pad) / max(1, th)))
        col = _lerp_rgb(top_rgb, (255, 255, 255), 0.38 * (1.0 - t / 0.45)) if t < 0.45 else _lerp_rgb(top_rgb, bot_rgb, (t - 0.45) / 0.55)
        for x in range(layer.width):
            px[x, y] = (col[0], col[1], col[2], 255)
    grad.putalpha(mask)

    ld.text((tx, ty), text, font=font, fill=(0, 0, 0, 0), stroke_width=stroke_w, stroke_fill=(36, 18, 8, 255))
    layer.alpha_composite(grad)
    canvas.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def _make_circle_avatar(av_bytes: bytes | None, size: int, fallback_letter: str = "?", fallback_rgb: tuple[int, int, int] = (92, 58, 168)) -> Image.Image:
    im = None
    if av_bytes:
        try:
            im = Image.open(io.BytesIO(av_bytes)).convert("RGBA")
            im = ImageOps.fit(im, (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            im = im.filter(ImageFilter.UnsharpMask(radius=1.0, percent=85, threshold=2))
        except Exception:
            im = None
    if im is None:
        im = Image.new("RGBA", (size, size), _rgba(fallback_rgb, 255))
        d = ImageDraw.Draw(im)
        f = _load_font(int(size * 0.48), "bold")
        bb = d.textbbox((0, 0), fallback_letter, font=f)
        d.text(((size - (bb[2] - bb[0])) / 2 - bb[0], (size - (bb[3] - bb[1])) / 2 - bb[1]), fallback_letter, font=f, fill=(255, 255, 255, 255))

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out



# =============================================================================
# 3B. REAL DYNAMIC FLAME ENGINE (6-LAYER PROCEDURAL + LIVE PAINTED WARP)
# =============================================================================

# ROI strictly over the central flame heart, pinned above X HARI shield (y=220)
FLAME_ROI = (376, 68, 584, 220)  # x0, y0, x1, y1 -> 208x152 px
FLAME_BASE_CX = 478.0
FLAME_BASE_CY = 204.0


def _build_flame_coords():
    x0, y0, x1, y1 = FLAME_ROI
    w, h = x1 - x0, y1 - y0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    gx = xx + x0
    gy = yy + y0
    # Normalized coordinates: nx in [-1..1] around flame center, ny in [0 (base) .. 1 (top tip)]
    nx = (gx - FLAME_BASE_CX) / 56.0
    ny = (FLAME_BASE_CY - gy) / 110.0
    return xx, yy, gx, gy, nx, ny


_FLAME_XX, _FLAME_YY, _FLAME_GX, _FLAME_GY, _FLAME_NX, _FLAME_NY = _build_flame_coords()


def _build_crown_shield_mask(roi_rgb: np.ndarray) -> np.ndarray:
    """Protect the painted metallic gold royal crown (y < 116) and top of shield (y > 214)
    so dynamic flames lick naturally around/behind the crown without distorting it."""
    r = roi_rgb[..., 0] / 255.0
    g = roi_rgb[..., 1] / 255.0
    b = roi_rgb[..., 2] / 255.0
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    # Soft bottom clip above X HARI shield (y=212..220)
    shield_fade = np.clip((218.0 - _FLAME_GY) / 10.0, 0.0, 1.0)

    # Crown band sits roughly x in [410..548], y in [54..115]
    in_crown_y = np.clip((118.0 - _FLAME_GY) / 12.0, 0.0, 1.0)
    in_crown_x = np.clip(1.0 - (np.abs(_FLAME_GX - 480.0) - 52.0) / 18.0, 0.0, 1.0)
    crown_metal = np.clip((lum - 0.18) / 0.22, 0.0, 1.0) * in_crown_y * in_crown_x
    # Keep central diamond & bright gold crown edges crisp (allow faint backlight behind crown!)
    crown_open = 1.0 - 0.86 * crown_metal
    return (shield_fade * crown_open).astype(np.float32)


def _build_warp_mask() -> np.ndarray:
    """Smooth elliptical mask strictly over the painted flame plume (excluding crown & shield)."""
    dx = (_FLAME_GX - 480.0) / 78.0
    dy = (_FLAME_GY - 166.0) / 50.0
    r2 = dx * dx + dy * dy
    env = np.clip(1.0 - r2, 0.0, 1.0)
    env = env * env * (3.0 - 2.0 * env)  # smoothstep
    # Pin strictly zero near crown (y <= 116) and shield (y >= 216)
    top_pin = np.clip((_FLAME_GY - 114.0) / 14.0, 0.0, 1.0)
    bot_pin = np.clip((216.0 - _FLAME_GY) / 12.0, 0.0, 1.0)
    return (env * top_pin * bot_pin).astype(np.float32)


_FLAME_WARP_MASK = _build_warp_mask()


def _warp_painted_flame_region(roi_rgb: np.ndarray, phase: float, fcfg: dict[str, Any]) -> np.ndarray:
    """Directly deform/advect the painted flame pixels using periodic fluid sway so the
    actual flame body bends, ripples, and licks upward smoothly every single frame."""
    h, w, _ = roi_rgb.shape
    amp = float(fcfg["warp_px"])
    turb = float(fcfg["turb"])
    sway = float(fcfg["sway"])
    spd = int(fcfg["speed"])

    # Height factor: base pinned, upper tips move strongly
    h_fac = np.clip((214.0 - _FLAME_GY) / 96.0, 0.0, 1.0) ** 1.15
    m = _FLAME_WARP_MASK * h_fac

    # Seamless periodic domain warp using integer harmonic multiples of phase
    disp_x = (
        np.sin(_FLAME_NY * 5.6 - phase * spd) * (amp * sway)
        + np.sin(_FLAME_NY * 10.5 - phase * (spd + 1) + _FLAME_NX * 3.1) * (amp * 0.42 * turb)
        + np.cos(_FLAME_NX * 4.4 + phase * spd) * (amp * 0.25 * sway)
    ) * m
    disp_y = (
        np.cos(_FLAME_NY * 6.8 - phase * spd + _FLAME_NX * 2.2) * (amp * 0.34 * turb)
        - np.sin(_FLAME_NX * 3.2 - phase * spd) * (amp * 0.20 * sway)
    ) * m

    src_x = np.clip(_FLAME_XX - disp_x, 0.0, w - 1.001)
    src_y = np.clip(_FLAME_YY - disp_y, 0.0, h - 1.001)

    x0 = np.floor(src_x).astype(np.int32)
    y0 = np.floor(src_y).astype(np.int32)
    fx = (src_x - x0)[..., np.newaxis]
    fy = (src_y - y0)[..., np.newaxis]
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)

    c00 = roi_rgb[y0, x0]
    c10 = roi_rgb[y0, x1]
    c01 = roi_rgb[y1, x0]
    c11 = roi_rgb[y1, x1]
    out = (c00 * (1 - fx) + c10 * fx) * (1 - fy) + (c01 * (1 - fx) + c11 * fx) * fy
    return np.clip(out, 0.0, 255.0).astype(np.float32)


def _periodic_flame_noise(nx: np.ndarray, ny: np.ndarray, phase: float, spd: int, turb: float) -> np.ndarray:
    """Multi-octave upward-flowing periodic fluid turbulence (100% seamless loop)."""
    # Advect vertically with integer phase frequency so t=0 matches t=2*pi identically
    v1 = ny * 3.6 - phase * spd
    v2 = ny * 7.2 - phase * (spd + 1)
    v3 = ny * 11.4 - phase * (spd + 2)
    n1 = np.sin(nx * 2.8 + np.sin(v1) * 1.15 + phase * spd) * np.cos(v1 * 0.85 - nx * 1.6)
    n2 = np.sin(nx * 5.6 - np.cos(v2) * 0.95 - phase) * np.sin(v2 + nx * 2.9)
    n3 = np.cos(nx * 9.2 + v3 + np.sin(nx * 4.1 - phase))
    return (0.56 * n1 + 0.30 * n2 + 0.14 * n3) * turb


def _render_dynamic_flame_layer(
    base_roi_rgb: np.ndarray,
    crown_open: np.ndarray,
    phase: float,
    t_norm: float,
    fcfg: dict[str, Any],
    pri: tuple[int, int, int],
    sec: tuple[int, int, int],
    is_frozen: bool,
    rng_seed: int,
) -> Image.Image:
    """Compose the full 6-layer living magical flame directly onto the warped ROI:
    1. Surrounding aura  2. Outer flame silhouette  3. Middle flame body
    4. Inner bright flame  5. White-gold core  6. Direct flame-body sparks."""
    h_scale = float(fcfg["h_scale"])
    w_scale = float(fcfg["w_scale"])
    turb = float(fcfg["turb"])
    sway = float(fcfg["sway"])
    spd = int(fcfg["speed"])
    intensity = float(fcfg["intensity"])
    mode = str(fcfg["mode"])

    # Step A: physically warp the painted central flame in the template
    warped = _warp_painted_flame_region(base_roi_rgb, phase, fcfg) / 255.0

    # Coordinate frame scaled by tier height/width evolution
    ny = _FLAME_NY / h_scale
    # Organic lateral flame-tip bending (zero at base, sweeping wave at upper tips)
    bend = (
        np.sin(ny * 3.4 - phase * spd) * 0.24 * sway
        + np.sin(ny * 6.5 - phase * (spd + 1)) * 0.10 * turb
    ) * np.clip(ny, 0.0, 1.35) ** 1.15
    if mode in ("celestial", "cosmic", "divine"):
        # Twin-ribbon helical sway for top tiers
        bend += np.cos(ny * 4.8 + phase * spd) * 0.08 * sway * np.clip(ny, 0.0, 1.2)

    nx = (_FLAME_NX - bend) / w_scale
    ny_pos = np.clip(ny, 0.0, 1.5)

    # Layer-specific turbulence fields moving at DIFFERENT speeds & scales
    n_outer = _periodic_flame_noise(nx, ny, phase, spd, turb * 1.05)
    n_mid = _periodic_flame_noise(nx * 1.25 + 0.35, ny * 1.1 + 0.12, phase + 1.1, spd + 1, turb * 0.95)
    n_inner = _periodic_flame_noise(nx * 1.45 - 0.25, ny * 1.2, phase + 2.3, spd + 1, turb * 0.72)

    # Dynamic flame silhouette width tapers organically from wide heart base to sharp curling tips
    base_envelope = np.clip(1.0 - np.abs(ny - 0.06) / 1.05, 0.0, 1.0)
    taper = np.clip(1.0 - ny_pos * 0.78, 0.06, 1.12)
    dist_outer = np.abs(nx + n_outer * 0.36 * np.clip(ny_pos, 0.1, 1.3)) / taper
    dist_mid = np.abs(nx + n_mid * 0.28 * np.clip(ny_pos, 0.12, 1.3)) / (taper * 0.72)
    dist_inner = np.abs(nx + n_inner * 0.20 * np.clip(ny_pos, 0.1, 1.3)) / (taper * 0.44)

    # Vertical tip flickering (flame tips genuinely shoot up and fall back down!)
    tip_mod = 0.12 * np.sin(phase * spd + nx * 3.2) + 0.08 * np.cos(phase * (spd + 1) - nx * 4.5)
    v_outer = np.clip((1.06 + tip_mod * turb - ny) / 0.34, 0.0, 1.0)
    v_mid = np.clip((0.90 + tip_mod * 0.85 * turb - ny) / 0.28, 0.0, 1.0)
    v_inner = np.clip((0.68 + tip_mod * 0.65 * turb - ny) / 0.24, 0.0, 1.0)
    v_base = np.clip((ny + 0.14) / 0.18, 0.0, 1.0)

    # 1. Surrounding Aura
    aura = np.exp(-((_FLAME_NX * 0.85) ** 2 + ((_FLAME_NY - 0.38) * 0.92) ** 2) * 1.45)
    aura *= (0.28 + 0.12 * np.sin(phase * spd)) * intensity

    # 2. Outer Flame Silhouette
    f_outer = np.clip(1.0 - dist_outer * 0.92 + n_outer * 0.26, 0.0, 1.0) ** 1.45 * v_outer * v_base * base_envelope
    # 3. Middle Flame Body (dual counter-licking tongues for mythic/immortal/legendary)
    f_mid = np.clip(1.0 - dist_mid * 0.96 + n_mid * 0.22, 0.0, 1.0) ** 1.55 * v_mid * v_base
    if mode in ("roaring", "celestial", "cosmic", "divine"):
        side_lick = np.exp(-((np.abs(nx) - 0.42) ** 2) * 14.0) * np.clip(1.0 - np.abs(ny - 0.42) / 0.56, 0.0, 1.0)
        f_mid = np.clip(f_mid + side_lick * (0.45 + 0.30 * np.sin(ny * 6.0 - phase * spd)), 0.0, 1.0)

    # 4. Inner Bright Flame
    f_inner = np.clip(1.0 - dist_inner * 1.05 + n_inner * 0.16, 0.0, 1.0) ** 1.6 * v_inner * v_base

    # 5. White-Gold Energy Core (pulsing & flickering at heart base)
    core_flick = 0.86 + 0.22 * np.sin(phase * (spd + 1) + 0.6)
    core_r = np.sqrt((_FLAME_NX * 1.18) ** 2 + ((_FLAME_NY - 0.16) * 2.05) ** 2)
    f_core = np.clip(1.0 - core_r * 1.15, 0.0, 1.0) ** 2.1 * core_flick

    # Color palette for additive flame layers
    c_pri = np.array(FROST_PRIMARY if is_frozen else pri, dtype=np.float32) / 255.0
    c_sec = np.array(FROST_PRIMARY if is_frozen else sec, dtype=np.float32) / 255.0
    c_gold = np.array(FROST_WHITE if is_frozen else GOLD_BRIGHT, dtype=np.float32) / 255.0
    c_white = np.array(FROST_WHITE if is_frozen else GOLD_WHITE, dtype=np.float32) / 255.0

    # Combine layers with controlled contrast so flame tendrils stay razor sharp (no white blowout)
    add_rgb = (
        aura[..., np.newaxis] * (0.55 * c_pri + 0.45 * c_sec) * 0.34
        + f_outer[..., np.newaxis] * (0.72 * c_sec + 0.28 * c_pri) * (0.48 * intensity)
        + f_mid[..., np.newaxis] * (0.72 * c_pri + 0.28 * c_gold) * (0.52 * intensity)
        + f_inner[..., np.newaxis] * (0.55 * c_pri + 0.45 * c_white) * (0.46 * intensity)
        + f_core[..., np.newaxis] * c_white * (0.36 * intensity)
    )

    # Apply crown & shield protection mask so crown stays razor sharp & gold
    add_rgb *= crown_open[..., np.newaxis]

    # Screen blend onto warped flame ROI (keeps shadows deep and highlights silky, never boxy!)
    comp = 1.0 - (1.0 - np.clip(warped, 0.0, 1.0)) * (1.0 - np.clip(add_rgb, 0.0, 1.0))
    # Subtle extra saturation lift inside active moving flame body only
    out_img = Image.fromarray(np.clip(comp * 255.0, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    # 6. Direct Flame-Body Sparks spawned off the living flame tips & carried upward
    sp_ov = Image.new("RGBA", out_img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sp_ov)
    n_sparks = int(fcfg["sparks"])
    srng = random.Random(rng_seed + 313)
    for si in range(n_sparks):
        life = (t_norm * (1 + (si % 2)) + srng.random()) % 1.0
        # Launch from inside the moving flame contour & drift with the sway wave
        base_x = 102.0 + srng.uniform(-34, 34) * w_scale
        sway_dx = math.sin(life * 5.2 + si * 1.4) * (10.0 * sway)
        sx = base_x + sway_dx
        sy = 128.0 - life * (86.0 * h_scale)
        # Fade out smoothly as spark rises above crown
        alpha = int(235 * math.sin(life * math.pi) * (1.0 if sy > 46 else max(0.0, (sy - 20) / 26.0)))
        if alpha <= 8:
            continue
        col = FROST_WHITE if (is_frozen and si % 2 == 0) else (GOLD_WHITE if si % 3 == 0 else pri)
        sr = srng.uniform(0.9, 1.9) * (1.0 - 0.40 * life)
        sd.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=_rgba(col, alpha))
    out_img.alpha_composite(sp_ov)
    return out_img


# =============================================================================
# 4. MAIN ENTRYPOINT — COMPOSITED AAA ANIMATED GIF
# =============================================================================

def render_luxury_streak_card_gif_sync(
    name1: str,
    name2: str,
    av1_bytes: bytes | None,
    av2_bytes: bytes | None,
    count: int,
    tier_name: str,
    relation_label: str | None = None,
    created_str: str = "-",
    interactions: int = 0,
    lv1: int = 1,
    lv2: int = 1,
    cash1: int = 0,
    cash2: int = 0,
    is_frozen: bool = False,
) -> io.BytesIO:
    """Render AAA Luxury Pair Streak GIF composited directly onto painted template PNG."""
    W, H = CANVAS_W, CANVAS_H
    tier_key = resolve_luxury_tier_key(int(count or 0))
    cfg = STREAK_LUXURY_TIERS[tier_key]
    pri = FROST_PRIMARY if is_frozen else cfg["primary"]
    sec = FROST_PRIMARY if is_frozen else cfg["secondary"]

    base = _get_graded_template(tier_key, is_frozen)
    if base is None:
        raise FileNotFoundError("assets/streak_template_luxury.png tidak ditemukan")
    base = base.copy()

    # 1. Paste real circular Discord avatars INSIDE the painted gold-violet rings
    lx, ly, ld = TEMPLATE_SLOTS["left_av"]
    rx, ry, rd = TEMPLATE_SLOTS["right_av"]
    av1 = _make_circle_avatar(av1_bytes, ld, (name1[:1] or "A").upper(), (110, 62, 185))
    av2 = _make_circle_avatar(av2_bytes, rd, (name2[:1] or "B").upper(), (68, 92, 198))
    base.alpha_composite(av1, (lx - ld // 2, ly - ld // 2))
    base.alpha_composite(av2, (rx - rd // 2, ry - rd // 2))

    # Subtle glowing inner rim on avatars to blend seamlessly into painted gold rings
    d = ImageDraw.Draw(base)
    d.ellipse((lx - ld // 2, ly - ld // 2, lx + ld // 2, ly + ld // 2), outline=_rgba(GOLD_BRIGHT, 215), width=2)
    d.ellipse((rx - rd // 2, ry - rd // 2, rx + rd // 2, ry + rd // 2), outline=_rgba(GOLD_BRIGHT, 215), width=2)

    # 2. Top Banner text
    tbx, tby, tbw = TEMPLATE_SLOTS["top_banner"]
    banner_txt = f"BEKU • {tier_key}" if is_frozen else f"AETHERBOT • {tier_key}"
    bf, btxt = _fit_text(d, banner_txt, tbw, 17, min_sz=12, style="bold")
    bb = d.textbbox((0, 0), btxt, font=bf)
    d.text((tbx - (bb[2] - bb[0]) / 2 - bb[0], tby - (bb[3] - bb[1]) / 2 - bb[1]), btxt, font=bf, fill=_rgba(FROST_WHITE if is_frozen else GOLD_WHITE, 255))

    # 3. Usernames inside painted left & right chamfered nameplates
    for (nx, ny, nw), uname in ((TEMPLATE_SLOTS["left_name"], name1), (TEMPLATE_SLOTS["right_name"], name2)):
        uf, utxt = _fit_text(d, uname, nw, 20, min_sz=12, style="bold")
        ubb = d.textbbox((0, 0), utxt, font=uf)
        d.text((nx - (ubb[2] - ubb[0]) / 2 - ubb[0] + 2, ny - (ubb[3] - ubb[1]) / 2 - ubb[1] + 2), utxt, font=uf, fill=(4, 2, 10, 245))
        d.text((nx - (ubb[2] - ubb[0]) / 2 - ubb[0], ny - (ubb[3] - ubb[1]) / 2 - ubb[1]), utxt, font=uf, fill=(255, 252, 245, 255))

    # 4. Dominant "X HARI" metallic gradient inside central shield
    hx, hy, hw = TEMPLATE_SLOTS["hari_shield"]
    hari_txt = f"{int(count or 0)} HARI"
    hf, htxt = _fit_text(d, hari_txt, hw + 18, 58, min_sz=32, style="display")
    _draw_gradient_text(
        base, htxt, hx, hy, hf,
        GOLD_WHITE if not is_frozen else FROST_WHITE,
        pri if not is_frozen else FROST_PRIMARY,
        pri if not is_frozen else FROST_PRIMARY,
        stroke_w=4,
    )

    # 5. Relationship badge with glowing vector sparkles (no missing glyphs!)
    rel_x, rel_y, rel_w = TEMPLATE_SLOTS["rel_badge"]
    rel_clean = (relation_label or "").strip()
    rel_txt = rel_clean.upper() if rel_clean else "PASANGAN STREAK"
    rf, rtxt = _fit_text(d, rel_txt, rel_w, 15, min_sz=10, style="bold")
    rbb = d.textbbox((0, 0), rtxt, font=rf)
    rtw, rth = rbb[2] - rbb[0], rbb[3] - rbb[1]
    d.text((rel_x - rtw / 2 - rbb[0], rel_y - rth / 2 - rbb[1]), rtxt, font=rf, fill=(255, 248, 255, 255))
    for gs in (-1, 1):
        gx = rel_x + gs * min(84, rtw / 2 + 15)
        _draw_sparkle(d, gx, rel_y, 6.2, _rgba(pri if not is_frozen else FROST_PRIMARY, 255))
        _draw_sparkle(d, gx, rel_y, 2.8, _rgba((255, 255, 255), 255))

    # 6. Milestone progress label & ratio
    prev_m = cfg["min_days"]
    next_m = cfg["next_days"]
    next_lbl = cfg["next_label"]
    if tier_key == "IMMORTAL":
        prog_ratio = 1.0
        prog_txt = f"TIER MAKSIMAL • {count:,} HARI"
    else:
        span = max(1, next_m - prev_m)
        done = max(0, min(span, count - prev_m))
        prog_pct = int(round((done / span) * 100))
        prog_ratio = max(0.06, min(1.0, count / max(1, next_m)))
        prog_txt = f"MENUJU {next_lbl} • {count} / {next_m} HARI ({prog_pct}%)"

    plx, ply, plw = TEMPLATE_SLOTS["prog_label"]
    pf, ptxt = _fit_text(d, prog_txt, plw, 13, min_sz=10, style="bold")
    pbb = d.textbbox((0, 0), ptxt, font=pf)
    d.text((plx - (pbb[2] - pbb[0]) / 2 - pbb[0], ply - (pbb[3] - pbb[1]) / 2 - pbb[1]), ptxt, font=pf, fill=_rgba(GOLD_WHITE, 245))

    # 7. Bottom 4 Luxury Glass HUD Panels
    stats = [
        ("calendar", "DIBUAT", str(created_str or "-"), sec),
        ("chat", "INTERAKSI", f"{int(interactions or 0):,} Chat", sec),
        ("level", "LEVEL", f"Lv.{int(lv1 or 1)} × Lv.{int(lv2 or 1)}", pri if not is_frozen else FROST_PRIMARY),
        ("cash", "AETH CASH", f"{_fmt_short_cash(cash1)} × {_fmt_short_cash(cash2)}", GOLD_BRIGHT),
    ]
    for (bx0, by0, bx1, by1), (ik, lbl, val, icol) in zip(TEMPLATE_SLOTS["hud_boxes"], stats):
        bcy = (by0 + by1) / 2
        bw = bx1 - bx0
        _draw_hud_icon(d, ik, bx0 + 30, bcy, icol)
        lf = _load_font(12, "semibold")
        d.text((bx0 + 54, by0 + 16), lbl, font=lf, fill=_rgba(GOLD_WHITE, 215))
        vf, vtxt = _fit_text(d, val, int(bw - 64), 19, min_sz=12, style="bold")
        d.text((bx0 + 55, by0 + 38), vtxt, font=vf, fill=(4, 2, 10, 235))
        d.text((bx0 + 54, by0 + 36), vtxt, font=vf, fill=(255, 255, 255, 255))

    # 8. Build 12-frame seamless GIF with layered lighting, particles & animated progress sweep
    pb_x0, pb_y0, pb_x1, pb_y1 = TEMPLATE_SLOTS["prog_bar"]
    pb_w = pb_x1 - pb_x0
    fill_w = max(18, int(pb_w * prog_ratio))

    pal_swatches = [
        GOLD_DARK, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE,
        pri, sec, FROST_PRIMARY, FROST_WHITE, (255, 255, 255), (10, 6, 20),
    ]
    rng_seed = 77 + cfg["level"] * 13
    flame_base_roi_rgb = np.array(base.crop(FLAME_ROI).convert("RGB"), dtype=np.float32)
    flame_crown_open = _build_crown_shield_mask(flame_base_roi_rgb)

    # Build shared 256-color palette ONCE (eliminates 13 redundant MEDIANCUT quantizations)
    _base_rgb = base.convert("RGB")
    _pal_c = Image.new("RGB", (W, H + 4), (0, 0, 0))
    _pal_c.paste(_base_rgb, (0, 0))
    _pds = ImageDraw.Draw(_pal_c)
    _sww = max(1, W // len(pal_swatches))
    for _si, _sc in enumerate(pal_swatches):
        _pds.rectangle((_si * _sww, H, (_si + 1) * _sww, H + 4), fill=_sc)
    _shared_quant = _pal_c.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    del _pal_c, _pds, _base_rgb

    frames: list[Image.Image] = []
    for f_idx in range(NUM_FRAMES):
        t_norm = f_idx / NUM_FRAMES
        phase = t_norm * 2.0 * math.pi
        fr = base.copy()

        # REAL DYNAMIC 6-LAYER LIVING FLAME ENGINE (actual flame silhouette moves!)
        lvl = cfg["level"]
        pulse = 0.55 + 0.45 * math.sin(phase)
        flicker = 0.5 + 0.5 * math.sin(phase * 2.0 + 0.7)
        core_col = FROST_PRIMARY if is_frozen else pri
        fx0, fy0, fx1, fy1 = FLAME_ROI
        flame_frame = _render_dynamic_flame_layer(
            flame_base_roi_rgb,
            flame_crown_open,
            phase,
            t_norm,
            cfg["flame"],
            pri,
            sec,
            is_frozen,
            rng_seed,
        )
        fr.paste(flame_frame, (fx0, fy0))

        # Unique per-tier celestial orbital rings & rune geometry (not just color shift!)
        if lvl >= 3:
            ring_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            rod = ImageDraw.Draw(ring_ov)
            n_rings = min(4, lvl - 1)
            ring_defs = [
                (156, 36, -15, core_col, 1.0),
                (180, 44, 17, GOLD_BRIGHT if not is_frozen else FROST_WHITE, -1.0),
                (204, 52, -5, sec, 0.8),
                (226, 60, 26, FROST_PRIMARY if is_frozen else pri, -0.9),
            ]
            for ri in range(n_rings):
                rrx, rry, rtilt, rcol, rdir = ring_defs[ri]
                tmp_r = Image.new("RGBA", (520, 220), (0, 0, 0, 0))
                trd = ImageDraw.Draw(tmp_r)
                trd.ellipse((260 - rrx, 110 - rry, 260 + rrx, 110 + rry), outline=_rgba(rcol, 92 if lvl < 7 else 135), width=2)
                ang = phase * rdir + ri * 1.6
                nx = 260 + math.cos(ang) * rrx
                ny = 110 + math.sin(ang) * rry
                trd.ellipse((nx - 5, ny - 5, nx + 5, ny + 5), fill=_rgba((255, 255, 255), 245))
                trd.ellipse((nx - 9, ny - 9, nx + 9, ny + 9), outline=_rgba(rcol, 200), width=2)
                rot_r = tmp_r.rotate(rtilt + math.sin(phase) * 2.5 * rdir, resample=Image.Resampling.BICUBIC)
                ring_ov.alpha_composite(rot_r, (480 - 260, 160 - 110))
            # Sacred hex halo strictly for MYTHIC (6) and IMMORTAL (7)
            if lvl >= 6:
                hex_pts = []
                rot_off = phase * 0.15
                h_rad = 118 if lvl == 6 else 132
                for hi in range(6):
                    ha = rot_off + hi * (math.pi / 3.0)
                    hex_pts.append((480 + math.cos(ha) * h_rad, 158 + math.sin(ha) * h_rad * 0.85))
                rod.polygon(hex_pts, outline=_rgba(GOLD_BRIGHT if not is_frozen else FROST_WHITE, 115 if lvl == 6 else 165))
            # Exclusive crown star flares flanking IMMORTAL
            if lvl == 7:
                for fx, fy, fs in ((480, 62, 16 + 4 * flicker), (370, 108, 11 + 3 * pulse), (590, 108, 11 + 3 * pulse)):
                    _draw_sparkle(rod, fx, fy, fs, _rgba(GOLD_WHITE if not is_frozen else FROST_WHITE, 235))
            fr.alpha_composite(ring_ov)

        # Animated Progress Bar Energy Fill + Light Sweep
        bar_img = Image.new("RGBA", (fill_w, pb_y1 - pb_y0), (0, 0, 0, 0))
        bxd = ImageDraw.Draw(bar_img)
        for bx in range(fill_w):
            ft = bx / max(1, fill_w - 1)
            c = _lerp_rgb(pri, GOLD_WHITE if not is_frozen else FROST_WHITE, ft * 0.58)
            bxd.line([(bx, 0), (bx, bar_img.height)], fill=_rgba(c, 238))
        sw_x = int(-42 + t_norm * (fill_w + 84))
        bxd.polygon([(sw_x, 0), (sw_x + 32, 0), (sw_x + 12, bar_img.height), (sw_x - 20, bar_img.height)], fill=(255, 255, 255, 135))
        bmask = Image.new("L", bar_img.size, 0)
        ImageDraw.Draw(bmask).rounded_rectangle((0, 0, bar_img.width - 1, bar_img.height - 1), radius=7, fill=255)
        bar_img.putalpha(bmask)
        fr.alpha_composite(bar_img, (pb_x0, pb_y0))

        fd = ImageDraw.Draw(fr)
        hx_pb = min(pb_x1 - 4, pb_x0 + fill_w)
        _draw_diamond(fd, hx_pb, (pb_y0 + pb_y1) / 2, 8, 12, _rgba(GOLD_WHITE if not is_frozen else FROST_WHITE, 255), _rgba(pri, 255), 2)

        # Floating sparkles & rising embers
        pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pld = ImageDraw.Draw(pl)
        rng = random.Random(rng_seed)
        for i in range(cfg["particle_count"]):
            px = rng.randint(36, W - 36)
            py = rng.randint(28, H - 80)
            tw = max(0.15, 0.55 + 0.45 * math.sin(2 * math.pi * (t_norm + rng.random())))
            col = FROST_WHITE if (is_frozen and i % 2 == 0) else (GOLD_WHITE if i % 3 == 0 else pri)
            r = rng.uniform(2.2, 6.2)
            if r >= 4.2:
                _draw_sparkle(pld, px, py - 5 * math.sin(2 * math.pi * (t_norm + i * 0.17)), r * 1.4, _rgba(col, int(225 * tw)))
            else:
                pld.ellipse((px - r * tw, py - r * tw, px + r * tw, py + r * tw), fill=_rgba(col, int(215 * tw)))

        for i in range(cfg["ember_count"]):
            off = (t_norm + i / max(1, cfg["ember_count"])) % 1.0
            ex = 480 + rng.uniform(-125, 125) + math.sin(off * 2 * math.pi + i) * 14
            ey = 230 - off * 170
            ea = int(235 * math.sin(off * math.pi))
            er = rng.uniform(1.6, 3.0)
            pld.ellipse((ex - er, ey - er, ex + er, ey + er), fill=_rgba(FROST_PRIMARY if is_frozen else GOLD_BRIGHT, ea))
        fr.alpha_composite(pl)

        # Subtle diagonal light shimmer laser across card
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sx = int(-260 + t_norm * (W + 520))
        sd.polygon([(sx, 0), (sx + 48, 0), (sx - 150, H), (sx - 198, H)], fill=(255, 255, 255, 20))
        fr.alpha_composite(sh)

        # Reuse shared palette (preserves gold & tier vibrancy, eliminates per-frame MEDIANCUT)
        rgb = fr.convert("RGB").resize(OUTPUT_SIZE, Image.Resampling.LANCZOS)
        frames.append(rgb.quantize(palette=_shared_quant, dither=Image.Dither.NONE))
        del pl, sh, fr, rgb

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=FRAME_DURATION_MS,
        loop=0,
        optimize=True,
    )
    frames.clear()
    try:
        from aether_guard import trim_memory as _ag_trim
        _ag_trim()
    except Exception:
        import gc as _gc; _gc.collect()
        try:
            import ctypes as _ct
            _ct.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass
    buf.seek(0)
    return buf
