"""ΛΞTHERBØT — Sultan Profile Card AAA (Master Template + Dynamic Pillow + 16-Frame GIF).

Architecture:
- Uses `assets/sultan_aaa/sultan_master_template.png` (1536×864, 16:9) as clean
  text-free, avatar-free Royal Fantasy × Cosmic Purple × Metallic Gold foundation.
- All user data (real Discord avatar, branding, Sultan badge, username, bio,
  level, fish level, AETH cash, voice time, partner status, DND/online status,
  member date, server name, footer) is rendered dynamically via Pillow.
- Static elements (avatar, text, numbers, panels) stay 100% rock-steady.
- Living 16-frame seamless GIF animates ONLY:
  A. Golden Orbital Ring around avatar
  B. Royal Particles & diagonal sparkles
  C. Crystal breathing glow & moving highlight
  D. Metallic Light Sweep across outer ornate gold frame
  E. Subtle cosmic purple Background Aura pulse
  F. Delicate Crown Highlight glints

Public reusable functions:
- `assets_available() -> bool`
- `render_sultan_profile_card(...) -> Image.Image`
- `render_sultan_profile_gif(...) -> io.BytesIO`
"""
from __future__ import annotations

import io
import math
import os
import random
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

MASTER_W, MASTER_H = 1536, 864
ASSET_REL_PATH = os.path.join("assets", "sultan_aaa", "sultan_master_template.png")

_TEMPLATE_CACHE: dict[tuple[int, int], Image.Image] = {}
_FRAME_MASK_CACHE: dict[tuple[int, int], Image.Image] = {}

# Pre-seeded deterministic particle & crystal coordinates in 1536×864 master space
_CRYSTALS = (
    # (x, y, radius, phase)
    (58, 66, 38, 0.0),
    (1478, 66, 38, 1.57),
    (1478, 798, 38, 3.14),
    (58, 798, 38, 4.71),
    (768, 56, 30, 0.8),
    (768, 816, 30, 3.9),
    (32, 412, 24, 2.2),
    (1504, 412, 24, 5.2),
)

_CROWNS = (
    # (x, y, phase) — top-left crown & avatar crown
    (324, 56, 0.4),
    (266, 224, 2.6),
    (304, 70, 3.9),
    (242, 236, 5.1),
)

_PARTICLE_SEEDS = [
    # (x0, y0, dx, dy, size, phase, kind)  kind: 0=mote, 1=sparkle
    (120, 145, 22, -18, 2.6, 0.1, 0),
    (430, 175, 18, -24, 3.0, 1.3, 1),
    (590, 128, -20, -16, 2.4, 2.1, 0),
    (910, 195, 26, -22, 3.4, 3.4, 1),
    (1390, 260, -18, -20, 2.8, 4.2, 0),
    (1425, 495, -24, -18, 3.2, 5.0, 1),
    (118, 510, 16, -22, 2.5, 0.9, 0),
    (458, 418, 20, -18, 2.9, 2.8, 1),
    (680, 725, 18, -14, 2.2, 1.7, 0),
    (1210, 722, -16, -18, 2.6, 4.6, 0),
    (160, 745, 24, -18, 3.1, 3.1, 1),
    (1355, 155, -20, -16, 2.8, 5.7, 1),
    (835, 118, 16, -12, 2.1, 0.5, 0),
    (515, 795, 20, -12, 2.3, 2.5, 0),
    (1025, 800, -18, -14, 2.4, 4.9, 0),
    (385, 285, 18, -20, 2.6, 1.9, 1),
]


def _find_template_path() -> str | None:
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, ASSET_REL_PATH),
        os.path.join(os.getcwd(), ASSET_REL_PATH),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def assets_available() -> bool:
    """Return True if the 1536×864 AAA Sultan master template PNG is present."""
    return _find_template_path() is not None


def _default_load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    start_size: int,
    min_size: int,
    load_font_fn: Callable,
    bold: bool = True,
) -> tuple[ImageFont.ImageFont, str]:
    """Shrink font size gracefully to fit `max_width`; truncate with ellipsis only at `min_size`."""
    s = start_size
    while s >= min_size:
        font = load_font_fn(s, bold=bold)
        bb = draw.textbbox((0, 0), text, font=font)
        if (bb[2] - bb[0]) <= max_width:
            return font, text
        s -= 2

    font = load_font_fn(min_size, bold=bold)
    trimmed = text
    while len(trimmed) > 3:
        candidate = trimmed[:-1] + "…"
        bb = draw.textbbox((0, 0), candidate, font=font)
        if (bb[2] - bb[0]) <= max_width:
            return font, candidate
        trimmed = trimmed[:-1]
    return font, trimmed


def _draw_text_shadow(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    anchor: str = "lm",
    shadow: tuple[int, int, int, int] = (8, 2, 18, 220),
    offset: int = 2,
) -> None:
    x, y = xy
    draw.text((x + offset, y + offset), text, font=font, fill=shadow, anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _create_profile_background(size: tuple[int, int] = (MASTER_W, MASTER_H)) -> Image.Image:
    """Load and cache the clean 1536×864 AAA Royal Sultan master template PNG."""
    if size in _TEMPLATE_CACHE:
        return _TEMPLATE_CACHE[size].copy()
    path = _find_template_path()
    if path is None:
        raise FileNotFoundError(f"Sultan AAA master template missing: {ASSET_REL_PATH}")
    im = Image.open(path).convert("RGBA")
    if im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    _TEMPLATE_CACHE.clear()
    _TEMPLATE_CACHE[size] = im
    return im.copy()


def _get_frame_sweep_mask(size: tuple[int, int]) -> Image.Image:
    """Build soft mask covering the outer ornate gold frame so light sweep stays off text/avatar."""
    if size in _FRAME_MASK_CACHE:
        return _FRAME_MASK_CACHE[size]
    W, H = size
    sx, sy = W / MASTER_W, H / MASTER_H
    mask = Image.new("L", (W, H), 255)
    md = ImageDraw.Draw(mask)
    # Punch out the interior content area so metallic sweep glides ONLY across outer frame
    md.rounded_rectangle(
        (int(88 * sx), int(92 * sy), int(W - 88 * sx), int(H - 82 * sy)),
        radius=int(24 * sx),
        fill=0,
    )
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(3, int(8 * sx))))
    _FRAME_MASK_CACHE.clear()
    _FRAME_MASK_CACHE[size] = mask
    return mask


def _draw_avatar_frame(
    canvas: Image.Image,
    avatar_bytes: bytes | None,
    display_name: str,
    status_str: str,
    load_font_fn: Callable,
    scale: float,
) -> tuple[int, int, int, tuple[int, int, int, int]]:
    """Render circular Discord avatar with ImageOps.fit, UnsharpMask, golden border & subtle shadow."""
    cx = int(round(266 * scale))
    cy = int(round(398 * scale))
    r = int(round(112 * scale))
    diam = r * 2

    status_map = {
        "online": (34, 197, 94, 255),
        "idle": (250, 204, 21, 255),
        "dnd": (239, 68, 68, 255),
        "offline": (148, 163, 184, 255),
    }
    st_col = status_map.get(str(status_str or "online").lower(), status_map["online"])

    # Soft inner shadow backing inside avatar recess
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.ellipse((cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4), fill=(6, 2, 16, 200))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=max(2, int(6 * scale))))
    canvas.alpha_composite(sh)

    # High-res antialiased circular mask (2× supersampled)
    m_big = Image.new("L", (diam * 2, diam * 2), 0)
    ImageDraw.Draw(m_big).ellipse((0, 0, diam * 2 - 1, diam * 2 - 1), fill=255)
    mask = m_big.resize((diam, diam), Image.Resampling.LANCZOS)

    av_img: Image.Image | None = None
    if avatar_bytes:
        try:
            raw = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            fitted = ImageOps.fit(raw, (diam, diam), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            # Gentle crispness enhancement matching streak_card_luxury.py
            rgb_sharp = fitted.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.0, percent=110, threshold=3))
            av_img = rgb_sharp.convert("RGBA")
        except Exception:
            av_img = None

    if av_img is None:
        # Styled royal initial fallback ONLY if Discord avatar download fails/missing
        av_img = Image.new("RGBA", (diam, diam), (34, 16, 62, 255))
        ad = ImageDraw.Draw(av_img)
        initial = (display_name or "A").strip()[:1].upper() or "A"
        f_init = load_font_fn(max(24, int(104 * scale)), bold=True)
        ad.text((diam // 2, diam // 2), initial, font=f_init, fill=(233, 213, 255, 255), anchor="mm")

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(av_img, (cx - r, cy - r), mask)

    # Crisp golden circular rim right inside the sculpted master template ring
    ld = ImageDraw.Draw(layer)
    ld.ellipse(
        (cx - r, cy - r, cx + r, cy + r),
        outline=(250, 212, 92, 250),
        width=max(2, int(4 * scale)),
    )
    ld.ellipse(
        (cx - r + 2, cy - r + 2, cx + r - 2, cy + r - 2),
        outline=(255, 251, 235, 195),
        width=max(1, int(1.5 * scale)),
    )
    canvas.alpha_composite(layer)
    return cx, cy, r, st_col


def _draw_profile_information(
    canvas: Image.Image,
    display_name: str,
    level: int,
    progress_pct: float,
    total_voice_str: str,
    total_cash_str: str,
    title_str: str,
    partner_str: str,
    fish_level: int,
    server_name: str,
    bio_text: str,
    status_str: str,
    joined_str: str,
    st_col: tuple[int, int, int, int],
    load_font_fn: Callable,
    scale: float,
) -> None:
    """Render all dynamic Discord profile text cleanly inside the master template's empty slots."""
    ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    sx = scale
    sy = scale

    # 1. Top-left branding: ΛΞTHERBØT + subtitle
    f_brand = load_font_fn(max(18, int(46 * sx)), bold=True)
    _draw_text_shadow(d, (112 * sx, 152 * sy), "ΛΞTHERBØT", f_brand, (245, 232, 255, 255), anchor="lm", offset=2)
    f_sub = load_font_fn(max(9, int(14 * sx)), bold=True)
    # Angled cyber slashes flanking subtitle
    for i in range(3):
        sx0 = (112 + i * 9) * sx
        d.line([(sx0, 196 * sy), (sx0 + 5 * sx, 184 * sy)], fill=(192, 132, 252, 235), width=max(1, int(2.5 * sx)))
    _draw_text_shadow(
        d, (144 * sx, 190 * sy),
        "PREMIUM AI CYBER COMMAND CENTER",
        f_sub, (226, 204, 255, 245), anchor="lm", offset=1,
    )
    for i in range(3):
        sx0 = (456 + i * 9) * sx
        d.line([(sx0, 196 * sy), (sx0 + 5 * sx, 184 * sy)], fill=(192, 132, 252, 235), width=max(1, int(2.5 * sx)))

    # 2. Sultan rank badge (between twin gold diamonds)
    f_sul = load_font_fn(max(12, int(24 * sx)), bold=True)
    _draw_text_shadow(d, (600 * sx, 267 * sy), "★ SULTAN ★", f_sul, (254, 243, 199, 255), anchor="mm", offset=1)

    # 3. Username Discord (auto-fit so long usernames stay strictly clear of mascot!)
    uname = (display_name or "Unknown").strip()
    f_user, uname_fit = _fit_font(d, uname, int(385 * sx), int(58 * sx), int(28 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (490 * sx, 342 * sy), uname_fit, f_user, (255, 255, 255, 255), anchor="lm", offset=3)

    # 4. Server line beneath username
    srv_clean = (server_name or "AETHER SQUAD").strip()
    d.ellipse((492 * sx, 392 * sy, 514 * sx, 414 * sy), fill=(168, 85, 247, 255), outline=(245, 232, 255, 220), width=1)
    f_srv, srv_fit = _fit_font(d, srv_clean, int(340 * sx), int(20 * sx), int(13 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (526 * sx, 403 * sy), srv_fit, f_srv, (226, 204, 255, 245), anchor="lm", offset=1)

    # 5. Bio bar
    bio_clean = (bio_text or "").strip().strip('"').strip("'")
    if not bio_clean:
        bio_clean = (title_str or "ROYAL SULTAN MEMBER").strip()
    bio_disp = f'"{bio_clean}"'
    f_bio, bio_fit = _fit_font(d, bio_disp, int(442 * sx), int(24 * sx), int(15 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (512 * sx, 468 * sy), bio_fit, f_bio, (254, 243, 199, 250), anchor="lm", offset=1)

    # 6. Level & Fish Level badges under avatar
    f_lvl = load_font_fn(max(14, int(32 * sx)), bold=True)
    _draw_text_shadow(d, (266 * sx, 577 * sy), f"★ LEVEL {int(level)} ★", f_lvl, (255, 251, 235, 255), anchor="mm", offset=2)

    f_fish = load_font_fn(max(11, int(21 * sx)), bold=True)
    _draw_text_shadow(d, (266 * sx, 646 * sy), f"Fish Lv.{int(fish_level)}", f_fish, (233, 213, 255, 250), anchor="mm", offset=1)

    # 7. Three stat boxes (Total AETH Cash, Total Voice Time, Partner Status)
    f_lbl = load_font_fn(max(10, int(17 * sx)), bold=True)

    # Box 1: AETH Cash + crisp vector coin/gem icon
    ix1, iy1 = 524 * sx, 548 * sy
    ir = 10 * sx
    d.ellipse((ix1 - ir, iy1 - ir, ix1 + ir, iy1 + ir), outline=(250, 204, 21, 245), width=max(1, int(2 * sx)))
    d.polygon([(ix1, iy1 - 5 * sx), (ix1 + 5 * sx, iy1), (ix1, iy1 + 5 * sx), (ix1 - 5 * sx, iy1)], fill=(254, 240, 138, 255))
    _draw_text_shadow(d, (542 * sx, 548 * sy), "TOTAL AETH CASH:", f_lbl, (216, 180, 254, 240), anchor="lm", offset=1)
    cash_disp = (total_cash_str or "0 AETH Cash").strip()
    f_cash, cash_fit = _fit_font(d, cash_disp, int(260 * sx), int(26 * sx), int(15 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (512 * sx, 592 * sy), cash_fit, f_cash, (250, 204, 21, 255), anchor="lm", offset=1)

    # Box 2: Voice Time + crisp vector clock icon
    ix2, iy2 = 860 * sx, 548 * sy
    d.ellipse((ix2 - ir, iy2 - ir, ix2 + ir, iy2 + ir), outline=(125, 211, 252, 245), width=max(1, int(2 * sx)))
    d.line([(ix2, iy2), (ix2, iy2 - 6 * sx)], fill=(224, 242, 254, 255), width=max(1, int(2 * sx)))
    d.line([(ix2, iy2), (ix2 + 5 * sx, iy2 + 2 * sx)], fill=(224, 242, 254, 255), width=max(1, int(2 * sx)))
    _draw_text_shadow(d, (878 * sx, 548 * sy), "TOTAL VOICE TIME:", f_lbl, (216, 180, 254, 240), anchor="lm", offset=1)
    vc_disp = (total_voice_str or "0 jam 0 menit").strip()
    f_vc, vc_fit = _fit_font(d, vc_disp, int(258 * sx), int(24 * sx), int(14 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (848 * sx, 592 * sy), vc_fit, f_vc, (125, 211, 252, 255), anchor="lm", offset=1)

    # Box 3: Partner Status
    _draw_text_shadow(d, (1182 * sx, 548 * sy), "PARTNER STATUS:", f_lbl, (216, 180, 254, 240), anchor="lm", offset=1)
    part_disp = (partner_str or "Belum Ada").strip()
    f_part, part_fit = _fit_font(d, part_disp, int(244 * sx), int(28 * sx), int(16 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (1182 * sx, 592 * sy), part_fit, f_part, (244, 114, 182, 255), anchor="lm", offset=1)

    # 8. Bottom status bar: Status | Member Sejak | Server Identity
    st_label = str(status_str or "online").upper()
    dr = max(6, int(11 * sx))
    dx, dy = int(508 * sx), int(684 * sy)
    d.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), fill=st_col, outline=(255, 255, 255, 210), width=1)
    f_st = load_font_fn(max(12, int(24 * sx)), bold=True)
    _draw_text_shadow(d, (dx + dr + 12 * sx, dy), st_label, f_st, st_col, anchor="lm", offset=1)

    # Tiny vector calendar icon before Member Sejak
    cal_x, cal_y = 682 * sx, dy
    d.rounded_rectangle((cal_x - 10 * sx, cal_y - 9 * sy, cal_x + 10 * sx, cal_y + 10 * sy), radius=2, outline=(216, 180, 254, 245), width=max(1, int(1.8 * sx)))
    d.line([(cal_x - 10 * sx, cal_y - 3 * sy), (cal_x + 10 * sx, cal_y - 3 * sy)], fill=(216, 180, 254, 245), width=max(1, int(1.6 * sx)))
    f_mem = load_font_fn(max(11, int(22 * sx)), bold=True)
    _draw_text_shadow(d, (702 * sx, dy), f"Member Sejak:  {joined_str or '-'}", f_mem, (243, 232, 255, 250), anchor="lm", offset=1)

    # Tiny vector crown icon next to server badge
    cr_x, cr_y = 1170 * sx, dy
    d.polygon([
        (cr_x - 10 * sx, cr_y + 6 * sy),
        (cr_x - 11 * sx, cr_y - 5 * sy),
        (cr_x - 4 * sx, cr_y + 1 * sy),
        (cr_x, cr_y - 8 * sy),
        (cr_x + 4 * sx, cr_y + 1 * sy),
        (cr_x + 11 * sx, cr_y - 5 * sy),
        (cr_x + 10 * sx, cr_y + 6 * sy),
    ], fill=(233, 213, 255, 245), outline=(168, 85, 247, 255))
    f_srvm, srvm_fit = _fit_font(d, srv_clean, int(225 * sx), int(18 * sx), int(12 * sx), load_font_fn, bold=True)
    _draw_text_shadow(d, (1190 * sx, dy), srvm_fit, f_srvm, (254, 243, 199, 245), anchor="lm", offset=1)

    # 9. Footer plate
    f_foot = load_font_fn(max(12, int(24 * sx)), bold=True)
    _draw_text_shadow(
        d, (768 * sx, 762 * sy),
        "ΛΞTHERBØT   ◆   ADVANCED DISCORD SYSTEM",
        f_foot, (245, 215, 135, 245), anchor="mm", offset=1,
    )

    # Thin progress line tucked neatly below Level badge top rim (subtle RPG touch)
    pct = max(0.0, min(100.0, float(progress_pct or 0.0))) / 100.0
    pb_x1, pb_x2, pb_y = int(172 * sx), int(360 * sx), int(611 * sy)
    d.rounded_rectangle((pb_x1, pb_y, pb_x2, pb_y + max(3, int(4 * sy))), radius=2, fill=(36, 16, 62, 210))
    fill_x = pb_x1 + int((pb_x2 - pb_x1) * pct)
    if fill_x > pb_x1 + 2:
        d.rounded_rectangle((pb_x1, pb_y, fill_x, pb_y + max(3, int(4 * sy))), radius=2, fill=(250, 204, 21, 255))

    canvas.alpha_composite(ov)


def _render_background_aura(size: tuple[int, int], t: float) -> Image.Image:
    """Effect E: Subtle breathing cosmic purple nebula aura (never obscures text)."""
    W, H = size
    sx, sy = W / MASTER_W, H / MASTER_H
    pulse = 0.5 + 0.5 * math.sin(t * math.pi * 2.0)

    aura = Image.new("RGBA", size, (0, 0, 0, 0))
    ad = ImageDraw.Draw(aura)
    # Soft nebula bloom near upper crystal & behind avatar ring
    r1 = int((175 + 22 * pulse) * sx)
    cx1, cy1 = int(266 * sx), int(398 * sy)
    ad.ellipse((cx1 - r1, cy1 - r1, cx1 + r1, cy1 + r1), fill=(168, 85, 247, int(22 + 24 * pulse)))

    r2 = int((135 + 14 * (1.0 - pulse)) * sx)
    cx2, cy2 = int(760 * sx), int(125 * sy)
    ad.ellipse((cx2 - r2, cy2 - r2, cx2 + r2, cy2 + r2), fill=(192, 132, 252, int(18 + 20 * (1.0 - pulse))))

    return aura.filter(ImageFilter.GaussianBlur(radius=max(12, int(28 * sx))))


def _render_golden_orbit(size: tuple[int, int], cx: int, cy: int, r: int, t: float, scale: float) -> Image.Image:
    """Effect A: Smooth rotating golden energy orbital ring & trailing spark around avatar."""
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    ang = t * 360.0
    r_orb = r + max(5, int(10 * scale))
    r_out = r + max(12, int(21 * scale))

    # Primary golden energy arcs
    od.arc((cx - r_orb, cy - r_orb, cx + r_orb, cy + r_orb), start=ang, end=ang + 110, fill=(254, 240, 138, 225), width=max(2, int(4 * scale)))
    od.arc((cx - r_orb, cy - r_orb, cx + r_orb, cy + r_orb), start=ang + 180, end=ang + 290, fill=(245, 188, 48, 200), width=max(2, int(3.5 * scale)))
    # Outer counter-rotating cosmic violet whisper
    od.arc((cx - r_out, cy - r_out, cx + r_out, cy + r_out), start=-ang, end=-ang + 85, fill=(216, 180, 254, 165), width=max(1, int(2.5 * scale)))

    # Leading glowing golden orb trails
    for offset in (0.0, 0.5):
        for i in range(10):
            a_rad = math.radians(ang + offset * 360.0 - i * 4.5)
            ox = cx + r_orb * math.cos(a_rad)
            oy = cy + r_orb * math.sin(a_rad)
            fall = 1.0 - i / 10.0
            pr = max(1, int((4.2 if i < 2 else 2.6) * scale * fall))
            col = (255, 251, 235, int(245 * fall)) if i < 3 else (250, 204, 21, int(200 * fall))
            od.ellipse((ox - pr, oy - pr, ox + pr, oy + pr), fill=col)

    return ov


def _render_crystal_glow(size: tuple[int, int], t: float, scale: float) -> Image.Image:
    """Effect C: Breathing purple-magenta glow + moving cross flare on ornate crystals."""
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)

    for cx, cy, rad, ph in _CRYSTALS:
        p = 0.5 + 0.5 * math.sin(t * math.pi * 2.0 + ph)
        x, y = int(cx * scale), int(cy * scale)
        gr = int((rad * (0.75 + 0.45 * p)) * scale)
        od.ellipse((x - gr, y - gr, x + gr, y + gr), fill=(192, 132, 252, int(45 + 85 * p)))

        # Sharp diamond flare pulsing at crystal center
        fsz = int((8 + 14 * p) * scale)
        fa = int(90 + 165 * p)
        od.line([(x - fsz, y), (x + fsz, y)], fill=(255, 245, 255, fa), width=max(1, int(2 * scale)))
        od.line([(x, y - fsz), (x, y + fsz)], fill=(255, 245, 255, fa), width=max(1, int(2 * scale)))
        dr = max(2, int(3.5 * scale))
        od.ellipse((x - dr, y - dr, x + dr, y + dr), fill=(255, 255, 255, fa))

    return ov.filter(ImageFilter.GaussianBlur(radius=max(1.2, 2.2 * scale)))


def _render_crown_highlight(size: tuple[int, int], t: float, scale: float) -> Image.Image:
    """Effect F: Delicate glint sparkles appearing cleanly on the royal gold crowns."""
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for cx, cy, ph in _CROWNS:
        p = max(0.0, math.sin(t * math.pi * 2.0 + ph)) ** 2
        if p < 0.08:
            continue
        x, y = int(cx * scale), int(cy * scale)
        sz = int((4 + 10 * p) * scale)
        a = int(245 * p)
        od.line([(x - sz, y), (x + sz, y)], fill=(255, 251, 235, a), width=max(1, int(2 * scale)))
        od.line([(x, y - sz), (x, y + sz)], fill=(255, 251, 235, a), width=max(1, int(2 * scale)))
        od.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 255, 255, a))
    return ov


def _render_royal_particles(size: tuple[int, int], t: float, scale: float) -> Image.Image:
    """Effect B: Floating golden motes & diagonal sparkles drifting seamlessly in a loop."""
    ov = Image.new("RGBA", size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for x0, y0, dx, dy, sz, ph, kind in _PARTICLE_SEEDS:
        # Smooth periodic float so frame 15 wraps seamlessly back to frame 0
        wave = math.sin(t * math.pi * 2.0 + ph)
        fade = 0.5 + 0.5 * math.sin(t * math.pi * 2.0 + ph * 1.3)
        px = int((x0 + dx * 0.5 * wave) * scale)
        py = int((y0 + dy * 0.5 * wave) * scale)
        a = int(55 + 190 * fade)
        if kind == 1:
            l = max(3, int((sz * 2.2 * (0.6 + 0.5 * fade)) * scale))
            od.line([(px - l, py), (px + l, py)], fill=(254, 240, 138, a), width=max(1, int(1.4 * scale)))
            od.line([(px, py - l), (px, py + l)], fill=(254, 240, 138, a), width=max(1, int(1.4 * scale)))
            od.ellipse((px - 1, py - 1, px + 1, py + 1), fill=(255, 255, 255, a))
        else:
            r = max(1, int(sz * scale))
            col = (254, 243, 199, a) if ph < 3.0 else (233, 213, 255, int(a * 0.85))
            od.ellipse((px - r, py - r, px + r, py + r), fill=col)
    return ov


def _render_light_sweep(size: tuple[int, int], t: float) -> Image.Image:
    """Effect D: Elegant metallic champagne light sweep across outer gold frame ONLY."""
    W, H = size
    band = Image.new("RGBA", size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    sweep_x = int((-0.25 + 1.65 * t) * W)
    bw = max(48, int(W * 0.08))
    slant = int(H * 0.45)

    bd.polygon(
        [(sweep_x - bw, 0), (sweep_x + bw, 0), (sweep_x + bw - slant, H), (sweep_x - bw - slant, H)],
        fill=(255, 248, 210, 88),
    )
    bd.polygon(
        [(sweep_x - bw // 3, 0), (sweep_x + bw // 3, 0), (sweep_x + bw // 3 - slant, H), (sweep_x - bw // 3 - slant, H)],
        fill=(255, 255, 245, 165),
    )
    band = band.filter(ImageFilter.GaussianBlur(radius=8))

    # Strict frame-only mask so avatar, username, and numbers stay rock-steady & readable
    mask = _get_frame_sweep_mask(size)
    br, bg, bb, ba = band.split()
    return Image.merge("RGBA", (br, bg, bb, ImageChops.multiply(ba, mask)))


def render_sultan_profile_card(
    display_name: str,
    level: int = 1,
    progress_pct: float = 0.0,
    total_voice_str: str = "0 jam 0 menit",
    total_cash_str: str = "0 AETH Cash",
    title_str: str = "",
    partner_str: str = "Belum Ada",
    fish_level: int = 1,
    avatar_bytes: bytes | None = None,
    server_name: str = "AETHER SQUAD",
    bio_text: str = "",
    status_str: str = "online",
    joined_str: str = "-",
    target_size: tuple[int, int] = (MASTER_W, MASTER_H),
    load_font_fn: Callable | None = None,
) -> Image.Image:
    """Render static AAA Sultan Profile Card (default 1536×864 RGBA)."""
    fn = load_font_fn or _default_load_font
    scale = target_size[0] / float(MASTER_W)

    canvas = _create_profile_background(target_size)
    _cx, _cy, _r, st_col = _draw_avatar_frame(
        canvas=canvas,
        avatar_bytes=avatar_bytes,
        display_name=display_name,
        status_str=status_str,
        load_font_fn=fn,
        scale=scale,
    )
    _draw_profile_information(
        canvas=canvas,
        display_name=display_name,
        level=level,
        progress_pct=progress_pct,
        total_voice_str=total_voice_str,
        total_cash_str=total_cash_str,
        title_str=title_str,
        partner_str=partner_str,
        fish_level=fish_level,
        server_name=server_name,
        bio_text=bio_text,
        status_str=status_str,
        joined_str=joined_str,
        st_col=st_col,
        load_font_fn=fn,
        scale=scale,
    )
    return canvas


def _build_shared_palette(base_rgba: Image.Image, cx: int, cy: int, r: int) -> Image.Image:
    W, H = base_rgba.size
    av_crop = base_rgba.crop(
        (max(0, cx - r), max(0, cy - r), min(W, cx + r), min(H, cy + r))
    ).convert("RGB")
    pal_canvas = base_rgba.convert("RGB").copy()
    pal_canvas.paste(av_crop.resize((280, 280), Image.Resampling.BILINEAR), (0, 0))
    pd = ImageDraw.Draw(pal_canvas)
    swatches = [
        (255, 251, 235), (254, 243, 199), (250, 204, 21), (234, 179, 8),
        (217, 119, 6), (168, 85, 247), (192, 132, 252), (233, 213, 255),
        (126, 34, 206), (88, 28, 135), (244, 114, 182), (125, 211, 252),
    ]
    sh = max(8, (H - 280) // len(swatches))
    for i, col in enumerate(swatches):
        y0 = 280 + i * sh
        if y0 < H:
            pd.rectangle((0, y0, 280, min(H, y0 + sh)), fill=col)
    return pal_canvas.quantize(colors=256, method=Image.Quantize.MEDIANCUT)


def render_sultan_profile_gif(
    display_name: str,
    level: int = 1,
    progress_pct: float = 0.0,
    total_voice_str: str = "0 jam 0 menit",
    total_cash_str: str = "0 AETH Cash",
    title_str: str = "",
    partner_str: str = "Belum Ada",
    fish_level: int = 1,
    avatar_bytes: bytes | None = None,
    server_name: str = "AETHER SQUAD",
    bio_text: str = "",
    status_str: str = "online",
    joined_str: str = "-",
    n_frames: int = 16,
    duration_ms: int = 95,
    gif_size: tuple[int, int] = (1024, 576),
    load_font_fn: Callable | None = None,
) -> io.BytesIO:
    """Render 16-frame seamless AAA Sultan Profile Card GIF (avatar & text stay 100% static)."""
    fn = load_font_fn or _default_load_font
    # Render crisp static base at full 1536×864 master resolution first, then downsample with LANCZOS
    static_master = render_sultan_profile_card(
        display_name=display_name,
        level=level,
        progress_pct=progress_pct,
        total_voice_str=total_voice_str,
        total_cash_str=total_cash_str,
        title_str=title_str,
        partner_str=partner_str,
        fish_level=fish_level,
        avatar_bytes=avatar_bytes,
        server_name=server_name,
        bio_text=bio_text,
        status_str=status_str,
        joined_str=joined_str,
        target_size=(MASTER_W, MASTER_H),
        load_font_fn=fn,
    )
    base_rgba = static_master if gif_size == (MASTER_W, MASTER_H) else static_master.resize(gif_size, Image.Resampling.LANCZOS)
    scale = gif_size[0] / float(MASTER_W)
    cx, cy, r = int(round(266 * scale)), int(round(398 * scale)), int(round(112 * scale))

    palette = _build_shared_palette(base_rgba, cx, cy, r)

    frames: list[Image.Image] = []
    for f_idx in range(n_frames):
        t = f_idx / float(n_frames)
        fr = base_rgba.copy()
        fr = Image.alpha_composite(fr, _render_background_aura(gif_size, t))
        fr = Image.alpha_composite(fr, _render_crystal_glow(gif_size, t, scale))
        fr = Image.alpha_composite(fr, _render_light_sweep(gif_size, t))
        fr = Image.alpha_composite(fr, _render_golden_orbit(gif_size, cx, cy, r, t, scale))
        fr = Image.alpha_composite(fr, _render_crown_highlight(gif_size, t, scale))
        fr = Image.alpha_composite(fr, _render_royal_particles(gif_size, t, scale))
        rgb = fr.convert("RGB")
        frames.append(rgb.quantize(palette=palette, dither=Image.Dither.NONE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    frames.clear()
    _TEMPLATE_CACHE.clear()
    _FRAME_MASK_CACHE.clear()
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
