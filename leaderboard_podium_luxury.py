"""
ΛΞTHERBØT — Six Legendary Podium Design System (Top 1, 2, 3 Only — 16:9 Landscape)
Dedicated standalone engine rendering six distinct AAA Luxury RPG kingdoms onto
assets/podium_themes/podium_<mode>.png (960x540) — matching streak_card_luxury.py quality.
No ranking list 4-10, no mascots, no castles, zero changes to DB/SQL/commands.
"""

from __future__ import annotations

import io
import math
import os
import random
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

CANVAS_W = 960
CANVAS_H = 540
OUTPUT_SIZE = (800, 450)
NUM_FRAMES = 10
FRAME_DURATION_MS = 130

GOLD_DARK = (128, 86, 22)
GOLD_MID = (218, 174, 68)
GOLD_BRIGHT = (255, 232, 138)
GOLD_WHITE = (255, 250, 222)
SILVER_BRIGHT = (215, 236, 255)
BRONZE_BRIGHT = (255, 178, 132)

# Exact pixel-measured coordinates on 960x540 16:9 templates
SLOTS: dict[str, Any] = {
    "header_cx": 176,
    "highest_box": (622, 22, 786, 104),
    "rank_box": (796, 22, 936, 104),
    # (cx, cy, diam, plate_x0, plate_y0, plate_x1, plate_y1, num_cy, rim_rgb)
    "podium": {
        1: (480, 178, 98, 396, 232, 564, 326, 386, GOLD_BRIGHT),
        2: (180, 226, 84, 110, 276, 250, 364, 404, SILVER_BRIGHT),
        3: (780, 232, 80, 712, 282, 848, 366, 404, BRONZE_BRIGHT),
    },
}

# Six distinct kingdom visual configurations (declarative & easy to extend)
PODIUM_THEMES: dict[str, dict[str, Any]] = {
    "voice": {
        "display_title": "Top Voice",
        "kingdom": "SOUND KINGDOM",
        "primary": (56, 189, 248),
        "secondary": (45, 212, 191),
        "title_top": (255, 255, 255),
        "title_bot": (110, 218, 255),
        "anim_mode": "soundwave",
        "high_label": "TOP LEVEL",
        "rank_label": "YOUR RANK",
        "dual_avatar": False,
    },
    "cash": {
        "display_title": "Gold Vault",
        "kingdom": "TREASURY KINGDOM",
        "primary": (250, 204, 21),
        "secondary": (245, 158, 11),
        "title_top": (255, 250, 222),
        "title_bot": (245, 176, 42),
        "anim_mode": "coins",
        "high_label": "TOP CASH",
        "rank_label": "YOUR RANK",
        "dual_avatar": False,
    },
    "couple": {
        "display_title": "Couple Rank",
        "kingdom": "LOVE DYNASTY",
        "primary": (244, 114, 182),
        "secondary": (239, 68, 118),
        "title_top": (255, 240, 248),
        "title_bot": (244, 114, 182),
        "anim_mode": "hearts",
        "high_label": "TOP RING",
        "rank_label": "YOUR COUPLE",
        "dual_avatar": True,
    },
    "clan": {
        "display_title": "Clan Citadel",
        "kingdom": "EMERALD KINGDOM",
        "primary": (52, 211, 153),
        "secondary": (16, 185, 129),
        "title_top": (236, 255, 246),
        "title_bot": (52, 211, 153),
        "anim_mode": "emerald",
        "high_label": "TOP CLAN KAS",
        "rank_label": "YOUR CLAN",
        "dual_avatar": False,
    },
    "museum": {
        "display_title": "Grand Gallery",
        "kingdom": "CELESTIAL GALLERY",
        "primary": (168, 130, 255),
        "secondary": (56, 189, 248),
        "title_top": (240, 246, 255),
        "title_bot": (132, 188, 255),
        "anim_mode": "aquatic",
        "high_label": "TOP MUSEUM",
        "rank_label": "YOUR RANK",
        "dual_avatar": False,
    },
    "streak": {
        "display_title": "Streak Rank",
        "kingdom": "INFERNO DYNASTY",
        "primary": (251, 146, 60),
        "secondary": (239, 68, 68),
        "title_top": (255, 246, 214),
        "title_bot": (251, 112, 42),
        "anim_mode": "inferno",
        "high_label": "TOP STREAK",
        "rank_label": "YOUR STREAK",
        "dual_avatar": True,
    },
}

_TPL_CACHE: dict[str, Image.Image] = {}


def _find_theme_template(mode_key: str) -> str | None:
    base = os.path.dirname(os.path.abspath(__file__))
    fname = f"podium_{mode_key}.png"
    for p in (
        os.path.join(base, "assets", "podium_themes", fname),
        os.path.join(os.getcwd(), "assets", "podium_themes", fname),
    ):
        if os.path.isfile(p):
            return p
    return None


def _get_template(mode_key: str) -> Image.Image:
    k = mode_key if mode_key in PODIUM_THEMES else "voice"
    if k in _TPL_CACHE:
        return _TPL_CACHE[k]
    path = _find_theme_template(k)
    if not path:
        raise FileNotFoundError(f"Template assets/podium_themes/podium_{k}.png tidak ditemukan")
    im = Image.open(path).convert("RGBA").resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
    if len(_TPL_CACHE) >= 1:
        _TPL_CACHE.clear()
    _TPL_CACHE[k] = im
    return im


def _rgba(rgb: tuple[int, int, int], a: int) -> tuple[int, int, int, int]:
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), max(0, min(255, int(a))))


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


@lru_cache(maxsize=64)
def _load_font(size: int, style: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    cands = {
        "display": [
            "/usr/share/fonts/opentype/urw-base35/NimbusRoman-BoldItalic.otf",
            "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
        "bold": [
            "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
            "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ],
        "semibold": [
            "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ],
    }
    for p in cands.get(style, cands["bold"]):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _fit_text(draw: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 9, style: str = "bold"):
    sz = start_sz
    while sz >= min_sz:
        f = _load_font(sz, style)
        bb = draw.textbbox((0, 0), text, font=f)
        if (bb[2] - bb[0]) <= max_w:
            return f, text
        sz -= 1
    f = _load_font(min_sz, style)
    t = text
    while len(t) > 1:
        bb = draw.textbbox((0, 0), t + "…", font=f)
        if (bb[2] - bb[0]) <= max_w:
            return f, t + "…"
        t = t[:-1]
    return f, t


def _draw_centered(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill, shadow: bool = True):
    bb = draw.textbbox((0, 0), text, font=font)
    tx = cx - (bb[2] - bb[0]) / 2 - bb[0]
    ty = cy - (bb[3] - bb[1]) / 2 - bb[1]
    if shadow:
        draw.text((tx + 1, ty + 2), text, font=font, fill=(4, 2, 10, 235))
    draw.text((tx, ty), text, font=font, fill=fill)


def _draw_gradient_text(
    canvas: Image.Image,
    text: str,
    cx: float, cy: float,
    font,
    top_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
    glow_rgb: tuple[int, int, int],
    stroke_w: int = 2,
):
    td = ImageDraw.Draw(canvas)
    bb = td.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad = 16
    layer = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    tx, ty = pad - bb[0], pad - bb[1]

    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).text((tx, ty), text, font=font, fill=_rgba(glow_rgb, 210), stroke_width=stroke_w + 2, stroke_fill=_rgba(glow_rgb, 165))
    layer.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5)))

    ld = ImageDraw.Draw(layer)
    ld.text((tx + 2, ty + 3), text, font=font, fill=(6, 3, 14, 240), stroke_width=stroke_w + 1, stroke_fill=(6, 3, 14, 240))

    mask = Image.new("L", layer.size, 0)
    ImageDraw.Draw(mask).text((tx, ty), text, font=font, fill=255)
    grad = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    px = grad.load()
    for y in range(layer.height):
        t = max(0.0, min(1.0, (y - pad) / max(1, th)))
        col = _lerp_rgb(top_rgb, bot_rgb, t)
        for x in range(layer.width):
            px[x, y] = (col[0], col[1], col[2], 255)
    grad.putalpha(mask)
    ld.text((tx, ty), text, font=font, fill=(0, 0, 0, 0), stroke_width=stroke_w, stroke_fill=(22, 12, 8, 255))
    layer.alpha_composite(grad)
    canvas.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def _make_circle_avatar(av_bytes: bytes | None, size: int, letter: str, bg_rgb: tuple[int, int, int]) -> Image.Image:
    im = None
    if av_bytes:
        try:
            im = Image.open(io.BytesIO(av_bytes)).convert("RGBA")
            im = ImageOps.fit(im, (size, size), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            im = im.filter(ImageFilter.UnsharpMask(radius=0.9, percent=82, threshold=2))
        except Exception:
            im = None
    if im is None:
        im = Image.new("RGBA", (size, size), _rgba(bg_rgb, 255))
        d = ImageDraw.Draw(im)
        f = _load_font(int(size * 0.48), "bold")
        ch = next((c for c in str(letter) if c.isalnum()), "?")
        _draw_centered(d, size / 2, size / 2, ch.upper(), f, (255, 255, 255, 255), shadow=False)

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


def _draw_sparkle(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: tuple[int, int, int, int]):
    ri = r * 0.22
    pts = [
        (cx, cy - r), (cx + ri, cy - ri), (cx + r, cy), (cx + ri, cy + ri),
        (cx, cy + r), (cx - ri, cy + ri), (cx - r, cy), (cx - ri, cy - ri),
    ]
    d.polygon(pts, fill=color)


def _draw_mini_heart(d: ImageDraw.ImageDraw, cx: float, cy: float, s: float, fill):
    d.ellipse((cx - s, cy - s * 0.85, cx + s * 0.1, cy + s * 0.25), fill=fill)
    d.ellipse((cx - s * 0.1, cy - s * 0.85, cx + s, cy + s * 0.25), fill=fill)
    d.polygon([(cx - s * 0.96, cy - s * 0.05), (cx + s * 0.96, cy - s * 0.05), (cx, cy + s * 1.1)], fill=fill)


def _draw_stat_icon(d: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, color: tuple[int, int, int]):
    c = _rgba(color, 255)
    hi = (255, 255, 255, 240)
    if kind == "star":
        d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=c, outline=hi, width=1)
        _draw_sparkle(d, cx, cy, 5.5, hi)
    elif kind == "crown_dot":
        d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=_rgba(GOLD_BRIGHT, 255), outline=hi, width=1)
        _draw_sparkle(d, cx, cy, 5.5, hi)


def render_legendary_podium_gif_sync(
    mode: str,
    podium_entries: list[dict],
    highest_text: str = "0",
    highest_label: str | None = None,
    your_rank_text: str = "—",
    your_rank_label: str | None = None,
    title_override: str | None = None,
) -> io.BytesIO:
    """Render 960x540 16:9 AAA Luxury RPG Top 1-2-3 Podium GIF with unique kingdom theme."""
    mode_key = (mode or "voice").lower().strip()
    if mode_key == "economy":
        mode_key = "cash"
    tcfg = PODIUM_THEMES.get(mode_key, PODIUM_THEMES["voice"])
    pri = tcfg["primary"]
    sec = tcfg["secondary"]

    base = _get_template(mode_key).copy()
    d = ImageDraw.Draw(base)

    # 1. Top-Left Header (Clean, compact — NO mascot!)
    hcx = SLOTS["header_cx"]
    _draw_centered(d, hcx, 38, "ΛΞTHERBØT", _load_font(15, "bold"), _rgba(GOLD_WHITE, 235))
    title_txt = title_override or tcfg["display_title"]
    tf, tfit = _fit_text(d, title_txt, 258, 34, min_sz=20, style="display")
    _draw_gradient_text(base, tfit, hcx, 69, tf, tcfg["title_top"], tcfg["title_bot"], pri, stroke_w=2)
    _draw_centered(d, hcx, 94, tcfg["kingdom"], _load_font(9, "bold"), _rgba(pri, 235))

    # 2. Top-Right HIGHEST & YOUR RANK boxes
    hx0, hy0, hx1, hy1 = SLOTS["highest_box"]
    h_box_cx = (hx0 + hx1) / 2
    _draw_centered(d, h_box_cx, hy0 + 18, "HIGHEST", _load_font(12, "bold"), _rgba(GOLD_BRIGHT, 240))
    hf, hfit = _fit_text(d, str(highest_text or "0"), (hx1 - hx0) - 22, 26, min_sz=14, style="bold")
    _draw_centered(d, h_box_cx, hy0 + 46, hfit, hf, (255, 255, 255, 255))
    _draw_centered(d, h_box_cx, hy1 - 15, str(highest_label or tcfg["high_label"])[:14], _load_font(9, "bold"), _rgba(pri, 225))

    rx0, ry0, rx1, ry1 = SLOTS["rank_box"]
    r_box_cx = (rx0 + rx1) / 2
    rf, rfit = _fit_text(d, str(your_rank_text or "—"), (rx1 - rx0) - 48, 28, min_sz=14, style="bold")
    _draw_centered(d, r_box_cx, ry0 + 34, rfit, rf, _rgba(GOLD_WHITE, 255))
    _draw_centered(d, r_box_cx, ry1 - 18, str(your_rank_label or tcfg["rank_label"])[:12], _load_font(9, "bold"), _rgba(GOLD_BRIGHT, 235))

    # 3. Three Integrated 3D Podiums (Top 2 left, Top 1 center, Top 3 right)
    for rank in (2, 1, 3):
        cx, cy, diam, px0, py0, px1, py1, num_cy, rim_col = SLOTS["podium"][rank]
        entry = podium_entries[rank - 1] if (rank - 1) < len(podium_entries) else None
        if not entry:
            continue

        # Dual-avatar support for Couple Rank & Streak Rank
        if tcfg["dual_avatar"] and entry.get("name2"):
            sub_d = int(diam * 0.64)
            shift = int(sub_d * 0.34)
            av1 = _make_circle_avatar(entry.get("av1"), sub_d, entry.get("name1", "A"), pri)
            av2 = _make_circle_avatar(entry.get("av2"), sub_d, entry.get("name2", "B"), sec)
            base.alpha_composite(av1, (int(cx - sub_d // 2 - shift), int(cy - sub_d // 2)))
            base.alpha_composite(av2, (int(cx - sub_d // 2 + shift), int(cy - sub_d // 2)))
            d = ImageDraw.Draw(base)
            d.ellipse((cx - sub_d // 2 - shift, cy - sub_d // 2, cx + sub_d // 2 - shift, cy + sub_d // 2), outline=_rgba(rim_col, 245), width=2)
            d.ellipse((cx - sub_d // 2 + shift, cy - sub_d // 2, cx + sub_d // 2 + shift, cy + sub_d // 2), outline=_rgba(rim_col, 245), width=2)
            disp_name = f"{str(entry.get('name1', ''))[:7]} & {str(entry.get('name2', ''))[:7]}"
        else:
            av_im = _make_circle_avatar(entry.get("av1"), diam, entry.get("name1", "U"), pri if rank != 1 else GOLD_MID)
            base.alpha_composite(av_im, (int(cx - diam // 2), int(cy - diam // 2)))
            d = ImageDraw.Draw(base)
            d.ellipse((cx - diam // 2, cy - diam // 2, cx + diam // 2, cy + diam // 2), outline=_rgba(rim_col, 245), width=2)
            disp_name = str(entry.get("name1", "User"))

        # Clean readability nameplate inside painted dark obsidian box
        pw = px1 - px0
        d.rounded_rectangle((px0 + 4, py0 + 4, px1 - 4, py1 - 4), radius=7, fill=(6, 4, 14, 175))
        nf, nfit = _fit_text(d, disp_name, pw - 16, 19 if rank == 1 else 16, min_sz=10, style="bold")
        _draw_centered(d, cx, py0 + (22 if rank == 1 else 19), nfit, nf, (255, 255, 255, 255))

        # Divider line
        d.line([(px0 + 18, py0 + (39 if rank == 1 else 34)), (px1 - 18, py0 + (39 if rank == 1 else 34))], fill=_rgba(rim_col, 110), width=1)

        # Primary value with badge icon
        val_txt = str(entry.get("val_text", ""))
        vf, vfit = _fit_text(d, val_txt, pw - 42, 22 if rank == 1 else 18, min_sz=11, style="bold")
        vbb = d.textbbox((0, 0), vfit, font=vf)
        vw = vbb[2] - vbb[0]
        vy = py0 + (56 if rank == 1 else 51)
        _draw_stat_icon(d, "crown_dot" if rank == 1 else "star", cx - vw / 2 - 11, vy, pri if rank != 1 else GOLD_BRIGHT)
        d.text((cx - vw / 2 + 7 - vbb[0], vy - (vbb[3] - vbb[1]) / 2 - vbb[1]), vfit, font=vf, fill=(255, 255, 255, 255))

        # Secondary meta subtitle
        meta_txt = str(entry.get("meta", ""))
        mf, mfit = _fit_text(d, meta_txt, pw - 16, 11, min_sz=8, style="semibold")
        _draw_centered(d, cx, py1 - (14 if rank == 1 else 13), mfit, mf, (215, 224, 240, 230))

        # Big metallic podium number (1 / 2 / 3)
        nf_big = _load_font(62 if rank == 1 else 50, "display")
        _draw_gradient_text(
            base, str(rank), cx, num_cy, nf_big,
            GOLD_WHITE if rank == 1 else (255, 255, 255),
            rim_col,
            rim_col if rank != 1 else GOLD_BRIGHT,
            stroke_w=3,
        )

    # 4. Seamless 12-frame category-specific animations
    amode = tcfg["anim_mode"]
    pal_swatches = [GOLD_DARK, GOLD_MID, GOLD_BRIGHT, GOLD_WHITE, pri, sec, SILVER_BRIGHT, BRONZE_BRIGHT, (255, 255, 255), (10, 6, 20)]
    rng_seed = 101 + sum(ord(c) for c in mode_key)

    # Build shared 256-color palette ONCE (eliminates 11 redundant MEDIANCUT quantizations)
    _base_rgb = base.convert("RGB")
    _pal_c = Image.new("RGB", (CANVAS_W, CANVAS_H + 4), (0, 0, 0))
    _pal_c.paste(_base_rgb, (0, 0))
    _pds = ImageDraw.Draw(_pal_c)
    _sww = max(1, CANVAS_W // len(pal_swatches))
    for _si, _sc in enumerate(pal_swatches):
        _pds.rectangle((_si * _sww, CANVAS_H, (_si + 1) * _sww, CANVAS_H + 4), fill=_sc)
    _shared_quant = _pal_c.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    del _pal_c, _pds, _base_rgb

    frames: list[Image.Image] = []
    for f_idx in range(NUM_FRAMES):
        t_norm = f_idx / NUM_FRAMES
        phase = t_norm * 2.0 * math.pi
        fr = base.copy()
        pulse = 0.5 + 0.5 * math.sin(phase)

        # Controlled Top-1 crown & medallion halo pulse
        glow = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gr = int(64 + 16 * pulse)
        gd.ellipse((480 - gr, 148 - gr, 480 + gr, 148 + gr), fill=_rgba(pri if amode != "coins" else GOLD_BRIGHT, int(20 + 18 * pulse)))
        glow = glow.filter(ImageFilter.GaussianBlur(22))
        fr.alpha_composite(glow)

        # Category-distinct animated effects
        ov = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        rng = random.Random(rng_seed)

        if amode == "soundwave":
            # Pulsing cyan equalizer bars left/right behind Top 1
            for side in (-1, 1):
                for bi in range(8):
                    bx = 480 + side * (162 + bi * 13)
                    bh = int(10 + 22 * (0.5 + 0.5 * math.sin(phase * 2 + bi * 0.75)))
                    od.rounded_rectangle((bx - 3, 180 - bh, bx + 3, 180 + bh), radius=2, fill=_rgba(pri, 145))
            for i in range(18):
                px, py = rng.randint(40, CANVAS_W - 40), rng.randint(60, 440)
                tw = max(0.2, 0.55 + 0.45 * math.sin(phase + i))
                _draw_sparkle(od, px, py, 4.2, _rgba(pri if i % 2 else sec, int(205 * tw)))

        elif amode == "coins":
            # Imperial golden dust glints & treasury ring sparkle
            for i in range(28):
                off = (t_norm + i / 28.0) % 1.0
                px = rng.randint(36, CANVAS_W - 36)
                py = 460 - off * 360
                a = int(225 * math.sin(off * math.pi))
                if i % 3 == 0:
                    _draw_sparkle(od, px, py, 5.2, _rgba(GOLD_WHITE, a))
                else:
                    od.ellipse((px - 2.2, py - 2.2, px + 2.2, py + 2.2), fill=_rgba(GOLD_BRIGHT, a))

        elif amode == "hearts":
            # Gently rising romantic rose-gold hearts & soft sparkles
            for i in range(18):
                off = (t_norm + i / 18.0) % 1.0
                px = rng.randint(48, CANVAS_W - 48) + math.sin(off * 2 * math.pi + i) * 8
                py = 450 - off * 340
                a = int(215 * math.sin(off * math.pi))
                if i % 2 == 0:
                    _draw_mini_heart(od, px, py, 4.6, _rgba(pri, a))
                else:
                    _draw_sparkle(od, px, py, 4.5, _rgba(GOLD_WHITE, a))

        elif amode == "emerald":
            # Crisp emerald rune energy motes & expanding diamond pulses
            for i in range(22):
                px, py = rng.randint(40, CANVAS_W - 40), rng.randint(50, 460)
                tw = max(0.2, 0.55 + 0.45 * math.sin(phase + i * 0.8))
                r = 4.6 if i % 3 == 0 else 2.6
                _draw_sparkle(od, px, py, r, _rgba(pri if i % 2 else GOLD_BRIGHT, int(215 * tw)))

        elif amode == "aquatic":
            # Bioluminescent floating water bubbles rising gracefully
            for i in range(24):
                off = (t_norm + i / 24.0) % 1.0
                px = rng.randint(40, CANVAS_W - 40) + math.sin(off * 2 * math.pi + i) * 10
                py = 470 - off * 390
                r = rng.uniform(2.0, 5.2)
                a = int(205 * math.sin(off * math.pi))
                od.ellipse((px - r, py - r, px + r, py + r), outline=_rgba(sec if i % 2 else pri, a), width=1)
                if r > 3.6:
                    od.ellipse((px - r * 0.35, py - r * 0.4, px - r * 0.1, py - r * 0.15), fill=_rgba((255, 255, 255), a))

        elif amode == "inferno":
            # Rising molten embers & flickering crimson-gold flame aura behind Top 1
            for side in (-1, 1):
                fx = 480 + side * (86 + 10 * math.sin(phase * 2 + side))
                fy = 152 - 14 * pulse
                od.ellipse((fx - 18, fy - 28, fx + 18, fy + 28), fill=_rgba(pri, int(68 + 38 * pulse)))
            for i in range(30):
                off = (t_norm + i / 30.0) % 1.0
                px = rng.randint(60, CANVAS_W - 60) + math.sin(off * 3 * math.pi + i) * 12
                py = 460 - off * 350
                a = int(235 * math.sin(off * math.pi))
                er = rng.uniform(1.6, 3.2)
                od.ellipse((px - er, py - er, px + er, py + er), fill=_rgba(GOLD_BRIGHT if i % 3 == 0 else pri, a))

        fr.alpha_composite(ov)

        # Subtle diagonal light sweep across card
        sh = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
        sx = int(-240 + t_norm * (CANVAS_W + 480))
        ImageDraw.Draw(sh).polygon([(sx, 0), (sx + 44, 0), (sx - 160, CANVAS_H), (sx - 204, CANVAS_H)], fill=(255, 255, 255, 16))
        fr.alpha_composite(sh)

        rgb = fr.convert("RGB").resize(OUTPUT_SIZE, Image.Resampling.LANCZOS)
        frames.append(rgb.quantize(palette=_shared_quant, dither=Image.Dither.NONE))
        del ov, sh, fr, rgb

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
