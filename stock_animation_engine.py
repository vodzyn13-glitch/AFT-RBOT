"""
ΛΞTHERBØT Living Stock Terminal GIF Animation Engine.

Clean modular separation:
- AnimationScene: exact pixel geometry exported by static rendering engine
- Animation layer engine: chart light beam, latest-candle pulse, MA/EMA glow, volume sheen, LIVE/sentiment sheen
- Frame compositor: strict chart clipping mask + alpha compositing over cached static base
- GIF encoder: 12-frame seamless loop (120ms, infinite loop, adaptive palette, 2x LANCZOS support)
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class AnimationConfig:
    width: int = 980
    height: int = 740
    frames: int = 12
    duration_ms: int = 120
    loop: int = 0
    palette_colors: int = 192
    supersample: int = 2


ANIM_CFG = AnimationConfig()


@dataclass
class AnimationScene:
    """Exact native-resolution (980x740) coordinates exported by static renderer."""
    chart_box: tuple[int, int, int, int]          # (cx0, cy0, cx1, cy1)
    plot_box: tuple[int, int, int, int]           # (px0, py0, px1, py1)
    last_close_pt: tuple[int, int]                # (mx, my)
    last_close_val_text: str                      # formatted price pill text
    last_candle_body: tuple[int, int, int, int]   # (x0, y0, x1, y1)
    last_candle_wick: tuple[int, int, int, int]   # (mx, y_hi, mx, y_lo)
    last_candle_is_bull: bool
    candle_bodies: list[tuple[int, int, int, int, bool]] = field(default_factory=list)
    vol_bars: list[tuple[int, int, int, int, bool]] = field(default_factory=list)
    ma5_pts: list[tuple[int, int]] = field(default_factory=list)
    ema9_pts: list[tuple[int, int]] = field(default_factory=list)
    ema21_pts: list[tuple[int, int]] = field(default_factory=list)
    resistance_y: Optional[int] = None
    support_y: Optional[int] = None
    sentiment_bar_box: Optional[tuple[int, int, int, int]] = None
    live_box: tuple[int, int, int, int] = (868, 22, 956, 46)
    outer_box: tuple[int, int, int, int] = (8, 8, 972, 732)
    cyan: tuple[int, int, int] = (34, 211, 238)
    cyan_soft: tuple[int, int, int] = (56, 189, 248)
    bull: tuple[int, int, int] = (34, 197, 94)
    bear: tuple[int, int, int] = (244, 63, 94)
    gold: tuple[int, int, int] = (250, 204, 21)
    violet: tuple[int, int, int] = (192, 132, 252)


def _dashed_h(
    draw: ImageDraw.ImageDraw,
    x0: int,
    x1: int,
    y: int,
    color: tuple[int, int, int, int],
    dash: int = 5,
    gap: int = 5,
    width: int = 1,
) -> None:
    x = x0
    step = max(2, dash + gap)
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += step


def _build_chart_clip_mask(size: tuple[int, int], box: tuple[int, int, int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    md = ImageDraw.Draw(mask)
    md.rectangle(box, fill=255)
    return mask


def _draw_glow_segment(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[tuple[int, int]],
    phase: float,
    color: tuple[int, int, int],
    width: int = 3,
    alpha_max: int = 130,
) -> None:
    """Draw a subtle traveling neon highlight segment along an indicator line."""
    n = len(pts)
    if n < 3:
        return
    head = phase * (n - 1)
    for i in range(n - 1):
        # Circular distance for seamless wrap
        d = abs(i - head)
        d = min(d, max(1.0, (n - 1) - d))
        if d <= 2.6:
            strength = max(0.0, 1.0 - d / 2.6)
            alpha = int(alpha_max * (strength ** 1.6))
            if alpha > 8:
                draw.line([pts[i], pts[i + 1]], fill=(*color, alpha), width=width)


def _fit_pill_text(draw: ImageDraw.ImageDraw, text: str, max_w: int, font_loader) -> tuple[str, ImageFont.ImageFont]:
    txt = str(text or "")
    for sz in (11, 10, 9, 8):
        fnt = font_loader(sz, bold=True)
        bb = draw.textbbox((0, 0), txt, font=fnt)
        if (bb[2] - bb[0]) <= max_w:
            return txt, fnt
    return txt, font_loader(8, bold=True)


def render_animation_overlay(
    frame_idx: int,
    total_frames: int,
    scene: AnimationScene,
    chart_clip_mask: Image.Image,
    font_loader,
    size: tuple[int, int] = (ANIM_CFG.width, ANIM_CFG.height),
    anim_mode: str = "pro",
) -> Image.Image:
    """
    Build one transparent RGBA overlay containing ONLY animated layers:
    - Chart-clipped neon scanning beam, MA/EMA traveling glow, S/R shimmer, candle & volume pulses
    - Unclipped LIVE badge, price guide pill, radar marker, sentiment sheen, outer border sweep
    """
    W, H = size
    phase = (frame_idx % max(1, total_frames)) / float(max(1, total_frames))  # [0, 1)
    ang = phase * math.pi * 2.0
    pulse = 0.5 + 0.5 * math.sin(ang)          # smooth 0..1 sine
    pulse2 = 0.5 + 0.5 * math.cos(ang * 2.0)   # subtle harmonic

    is_pro = str(anim_mode).lower() != "standard"
    clipped_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # ── LAYER 1: CLIPPED INSIDE CHART PLOT (PRO ANIMATED TERMINAL ONLY) ──────
    if is_pro:
        chart_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(chart_ov)
        px0, py0, px1, py1 = scene.plot_box
        pw = max(1, px1 - px0)

        # 1a. Soft horizontal neon scanning beam (wraps seamlessly left->right)
        beam_cx = px0 + int(phase * pw)
        beam_w = max(24, int(pw * 0.09))
        for dx in range(-beam_w, beam_w + 1, 3):
            bx = beam_cx + dx
            if bx < px0 or bx > px1:
                continue
            falloff = 1.0 - (abs(dx) / beam_w)
            alpha = int(20 * (falloff ** 1.8))
            if alpha > 0:
                cd.line([(bx, py0), (bx, py1)], fill=(*scene.cyan, alpha), width=3)

        # 1b. Animated Support/Resistance dashed highlight shimmer
        sr_alpha = int(42 + 48 * pulse2)
        if scene.resistance_y is not None and py0 <= scene.resistance_y <= py1:
            _dashed_h(cd, px0 + 6, px1 - 36, scene.resistance_y, (*scene.bear, sr_alpha), dash=6, gap=6, width=1)
        if scene.support_y is not None and py0 <= scene.support_y <= py1:
            _dashed_h(cd, px0 + 6, px1 - 36, scene.support_y, (*scene.bull, sr_alpha), dash=6, gap=6, width=1)

        # 1c. Subtle traveling glow along MA5, EMA9, EMA21
        _draw_glow_segment(cd, scene.ema21_pts, (phase + 0.15) % 1.0, scene.cyan, width=4, alpha_max=105)
        _draw_glow_segment(cd, scene.ema9_pts, (phase + 0.45) % 1.0, scene.violet, width=4, alpha_max=115)
        _draw_glow_segment(cd, scene.ma5_pts, (phase + 0.72) % 1.0, scene.gold, width=4, alpha_max=125)

        # 1d. Subtle alternating shimmer on historical candles (never moves OHLC!)
        n_c = len(scene.candle_bodies)
        if n_c > 0:
            for i, (x0, y0, x1, y1, is_bull) in enumerate(scene.candle_bodies):
                w_val = 0.5 + 0.5 * math.sin(ang + (i / max(1, n_c)) * math.pi * 2.0)
                if w_val > 0.68:
                    col = scene.bull if is_bull else scene.bear
                    al = int(34 * ((w_val - 0.68) / 0.32))
                    cd.rectangle((x0, y0, x1, y1), fill=(*col, al))

        # 1e. Volume bars subtle alternating highlight (heights strictly unchanged!)
        n_v = len(scene.vol_bars)
        if n_v > 0:
            for i, (vx0, vy0, vx1, vy1, is_bull) in enumerate(scene.vol_bars):
                v_wave = 0.5 + 0.5 * math.sin(ang - (i / max(1, n_v)) * math.pi * 2.0)
                if v_wave > 0.55:
                    vcol = scene.bull if is_bull else scene.bear
                    val = int(52 * ((v_wave - 0.55) / 0.45))
                    cd.rectangle((vx0, vy0, vx1, vy1), fill=(*vcol, val))
                    cd.line([(vx0, vy0), (vx1, vy0)], fill=(*vcol, min(200, val * 3)), width=1)

        # 1f. Latest candle pulsing glow & animated wick highlight
        lc_col = scene.bull if scene.last_candle_is_bull else scene.bear
        lx0, ly0, lx1, ly1 = scene.last_candle_body
        pad_g = int(2 + 3 * pulse)
        cd.rounded_rectangle(
            (lx0 - pad_g, ly0 - pad_g, lx1 + pad_g, ly1 + pad_g),
            radius=3,
            outline=(*lc_col, int(90 + 130 * pulse)),
            width=2,
        )
        wx0, wy_hi, _, wy_lo = scene.last_candle_wick
        cd.line([(wx0, wy_hi), (wx0, wy_lo)], fill=(255, 255, 255, int(65 + 115 * pulse)), width=1)

        # Apply strict plot clipping mask so ZERO light leaks outside the chart panel
        clipped_ov.paste(chart_ov, (0, 0), mask=chart_clip_mask)

    # ── LAYER 2: UNCLIPPED UI ANIMATIONS ─────────────────────────────────────
    ud = ImageDraw.Draw(clipped_ov)
    cx0, cy0, cx1, cy1 = scene.chart_box

    # 2a. Slow top neon light sweep on outer frame & chart top edge (PRO mode)
    if is_pro:
        ox0, oy0, ox1, oy1 = scene.outer_box
        sweep_x = ox0 + 24 + int(phase * max(1, (ox1 - ox0) - 48))
        sw_len = 90
        for dx in range(-sw_len, sw_len + 1, 6):
            sx = sweep_x + dx
            if ox0 + 16 <= sx <= ox1 - 16:
                fa = int(125 * ((1.0 - abs(dx) / sw_len) ** 1.7))
                ud.line([(sx, oy0), (min(sx + 6, ox1 - 16), oy0)], fill=(*scene.cyan, fa), width=2)

        csweep_x = cx0 + 18 + int(((phase + 0.35) % 1.0) * max(1, (cx1 - cx0) - 36))
        csw_len = 70
        for dx in range(-csw_len, csw_len + 1, 6):
            sx = csweep_x + dx
            if cx0 + 12 <= sx <= cx1 - 12:
                fa = int(155 * ((1.0 - abs(dx) / csw_len) ** 1.8))
                ud.line([(sx, cy0), (min(sx + 6, cx1 - 12), cy0)], fill=(*scene.cyan, fa), width=2)

    # 2b. Soft blinking LIVE pill top-right
    lbx0, lby0, lbx1, lby1 = scene.live_box
    l_cy = (lby0 + lby1) // 2
    ud.rounded_rectangle(
        (lbx0, lby0, lbx1, lby1),
        radius=(lby1 - lby0) // 2,
        fill=(12, 48, 42, 255),
        outline=(52, 211, 153, int(130 + 120 * pulse)),
        width=1,
    )
    dot_r = 3 + (1 if pulse > 0.55 else 0)
    ud.ellipse((lbx0 + 15 - dot_r, l_cy - dot_r, lbx0 + 15 + dot_r, l_cy + dot_r), fill=(74, 222, 128, int(185 + 70 * pulse)))
    ud.text((lbx0 + 26, l_cy - 6), "LIVE", font=font_loader(11, bold=True), fill=(240, 253, 244, 255))

    # 2c. Soft neon pulse on current price dashed line + right Y-axis pill
    last_mx, last_my = scene.last_close_pt
    _dashed_h(ud, cx0 + 8, cx1 - 2, last_my, (*scene.cyan, int(125 + 95 * pulse)), dash=5, gap=5, width=1)
    pill_x0, pill_x1 = cx1 + 4, W - 14
    pill_txt, pill_fnt = _fit_pill_text(ud, scene.last_close_val_text, max(36, (pill_x1 - pill_x0) - 8), font_loader)
    ud.rounded_rectangle((pill_x0, last_my - 10, pill_x1, last_my + 10), radius=5, fill=(14, 165, 233, 255))
    ud.text((pill_x0 + 5, last_my - 6), pill_txt, font=pill_fnt, fill=(8, 12, 24, 255))

    # 2d. Breathing radar marker on latest close point
    pr_outer = int(6 + 6 * pulse)
    ud.ellipse(
        (last_mx - pr_outer, last_my - pr_outer, last_mx + pr_outer, last_my + pr_outer),
        outline=(*scene.cyan, int(230 * (1.0 - 0.55 * pulse))),
        width=2,
    )
    ud.ellipse((last_mx - 4, last_my - 4, last_mx + 4, last_my + 4), fill=(255, 255, 255, 255), outline=(*scene.cyan, 255), width=2)

    # 2e. Subtle animated specular highlight sweeping across market sentiment bar (numbers untouched!)
    if is_pro and scene.sentiment_bar_box is not None:
        sbx0, sby0, sbx1, sby1 = scene.sentiment_bar_box
        sbw = max(1, sbx1 - sbx0)
        sh_x = sbx0 + int(phase * sbw)
        sh_w = max(14, int(sbw * 0.14))
        for dx in range(-sh_w, sh_w + 1, 3):
            sx = sh_x + dx
            if sbx0 + 3 <= sx <= sbx1 - 3:
                sa = int(78 * ((1.0 - abs(dx) / sh_w) ** 1.8))
                ud.line([(sx, sby0 + 1), (sx, sby1 - 1)], fill=(255, 255, 255, sa), width=3)

    return clipped_ov


def encode_animated_terminal_gif(
    static_base: Image.Image,
    scene: AnimationScene,
    font_loader,
    frames_count: int = ANIM_CFG.frames,
    duration_ms: int = ANIM_CFG.duration_ms,
    palette_colors: int = ANIM_CFG.palette_colors,
    anim_mode: str = "pro",
) -> io.BytesIO:
    """
    Composite `frames_count` seamless animation layers over cached `static_base`
    and encode an optimized infinite-loop GIF.
    """
    size = static_base.size
    chart_clip_mask = _build_chart_clip_mask(size, scene.plot_box)
    frames: list[Image.Image] = []

    for f_idx in range(frames_count):
        ov = render_animation_overlay(f_idx, frames_count, scene, chart_clip_mask, font_loader, size=size, anim_mode=anim_mode)
        comp_rgba = static_base.copy()
        comp_rgba.alpha_composite(ov)
        ov.close()
        pal_frame = comp_rgba.convert("P", palette=Image.Palette.ADAPTIVE, colors=palette_colors)
        frames.append(pal_frame)
        # Promptly release per-frame intermediates to keep peak memory low
        del ov, comp_rgba

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=ANIM_CFG.loop,
        optimize=True,
        disposal=2,
    )
    frames.clear()
    try:
        from aether_guard import trim_memory as _ag_trim
        _ag_trim()
    except Exception:
        pass
    buf.seek(0)
    return buf
