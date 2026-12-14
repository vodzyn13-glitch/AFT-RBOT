import base64
import io
import logging
import math

import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFilter

logger = logging.getLogger("aetherbot")

# 6 Tier Evolusi Api Streak (Kuning -> Oranye -> Merah -> Pink -> Ungu -> Biru Immortal)
FIRE_EMOJI_SPECS = {
    "aether_fire_starter": ((210, 95, 15), (255, 165, 45), (255, 240, 175)),       # 1-2 hari (Api Awal)
    "aether_fire_uncommon": ((235, 155, 0), (255, 220, 50), (255, 250, 190)),      # 3+ hari (Kuning)
    "aether_fire_rare": ((225, 65, 0), (255, 130, 25), (255, 225, 125)),          # 10+ hari (Oranye)
    "aether_fire_epic": ((195, 15, 45), (255, 48, 72), (255, 175, 145)),          # 30+ hari (Merah)
    "aether_fire_legendary": ((195, 18, 125), (255, 62, 182), (255, 195, 235)),   # 100+ hari (Pink)
    "aether_fire_mythic": ((110, 20, 210), (175, 68, 255), (232, 185, 255)),      # 200+ hari (Ungu)
    "aether_fire_immortal": ((10, 105, 240), (35, 185, 255), (185, 248, 255)),    # 365+ hari (Biru)
}

STREAK_EMOJI_CACHE: dict[str, str] = {}
_SYNC_ATTEMPTED = False


def render_fire_emoji_gif(outer_rgb: tuple[int, int, int], mid_rgb: tuple[int, int, int], core_rgb: tuple[int, int, int]) -> bytes:
    """Render animasi GIF emotikon api transparan 128x128 px (< 35 KB)."""
    size = 128
    frames_count = 14
    frames: list[Image.Image] = []

    for f in range(frames_count):
        t = f / frames_count
        ang = 2 * math.pi * t
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        sway1 = math.sin(ang) * 7
        sway2 = math.cos(ang * 2) * 5
        h_pulse = math.sin(ang) * 5

        outer_pts = [
            (64 + sway1 * 0.7, 14 - h_pulse),
            (84 + sway2 * 0.4, 38),
            (102, 68),
            (98, 96),
            (80, 114),
            (64, 118),
            (48, 114),
            (30, 96),
            (26, 68),
            (44 - sway2 * 0.4, 40),
        ]
        draw.polygon(outer_pts, fill=(*outer_rgb, 255))

        lick_l = [(35 - sway2 * 0.5, 48), (48, 66), (34, 86), (24, 68)]
        lick_r = [(93 + sway1 * 0.5, 45), (104, 68), (94, 88), (80, 66)]
        draw.polygon(lick_l, fill=(*outer_rgb, 240))
        draw.polygon(lick_r, fill=(*mid_rgb, 235))

        mid_pts = [
            (64 + sway2 * 0.6, 30 - h_pulse * 0.6),
            (82 + sway1 * 0.3, 56),
            (90, 84),
            (78, 108),
            (64, 112),
            (50, 108),
            (38, 84),
            (46 - sway1 * 0.3, 56),
        ]
        draw.polygon(mid_pts, fill=(*mid_rgb, 255))

        core_pts = [
            (64 - sway1 * 0.4, 54),
            (76, 76),
            (74, 100),
            (64, 106),
            (54, 100),
            (52, 76),
        ]
        draw.polygon(core_pts, fill=(*core_rgb, 255))

        for bx, phase in [(42, 0.0), (86, 1.7), (62, 3.2)]:
            prog = (t + phase / (2 * math.pi)) % 1.0
            ey = int(42 - prog * 34)
            ex = int(bx + math.sin(ang + phase) * 5)
            er = 3 if prog < 0.7 else 2
            ea = int(255 * (1.0 - prog))
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(*core_rgb, ea))

        soft = img.filter(ImageFilter.GaussianBlur(radius=0.8))
        alpha = soft.getchannel("A")
        frame_rgba = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        frame_rgba.paste(soft, (0, 0), alpha)
        frames.append(frame_rgba)

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=65,
        loop=0,
        disposal=2,
        optimize=True,
    )
    return buf.getvalue()


async def _fetch_app_emojis(bot: commands.Bot) -> dict[str, tuple[int, bool]]:
    """Ambil daftar Application Emoji yang sudah ada pada bot."""
    if hasattr(bot, "fetch_application_emojis"):
        emojis = await bot.fetch_application_emojis()
        return {e.name: (e.id, e.animated) for e in emojis}

    app_id = bot.application_id or (bot.user.id if bot.user else None)
    if not app_id:
        return {}
    route = discord.http.Route("GET", "/applications/{app_id}/emojis", app_id=app_id)
    data = await bot.http.request(route)
    items = data.get("items", []) if isinstance(data, dict) else []
    return {
        item["name"]: (int(item["id"]), bool(item.get("animated", True)))
        for item in items
        if "name" in item and "id" in item
    }


async def _create_app_emoji(bot: commands.Bot, name: str, gif_bytes: bytes) -> tuple[int, bool]:
    """Upload emotikon animasi ke Discord Application Emoji API."""
    if hasattr(bot, "create_application_emoji"):
        created = await bot.create_application_emoji(name=name, image=gif_bytes)
        return created.id, created.animated

    app_id = bot.application_id or (bot.user.id if bot.user else None)
    b64 = base64.b64encode(gif_bytes).decode("ascii")
    payload = {"name": name, "image": f"data:image/gif;base64,{b64}"}
    route = discord.http.Route("POST", "/applications/{app_id}/emojis", app_id=app_id)
    created = await bot.http.request(route, json=payload)
    return int(created["id"]), bool(created.get("animated", True))


async def sync_streak_application_emojis(bot: commands.Bot, force: bool = False) -> dict[str, str]:
    """Sinkronkan 6 emotikon api animasi berwarna ke Discord Application Emoji API."""
    global _SYNC_ATTEMPTED
    if _SYNC_ATTEMPTED and not force and len(STREAK_EMOJI_CACHE) == len(FIRE_EMOJI_SPECS):
        return STREAK_EMOJI_CACHE
    _SYNC_ATTEMPTED = True

    try:
        existing = await _fetch_app_emojis(bot)
    except Exception as err:
        logger.warning("Gagal mengambil Application Emojis: %s", err)
        return STREAK_EMOJI_CACHE

    for name, colors in FIRE_EMOJI_SPECS.items():
        if name in existing:
            eid, animated = existing[name]
            STREAK_EMOJI_CACHE[name] = f"<{'a' if animated else ''}:{name}:{eid}>"
            continue

        try:
            gif_bytes = render_fire_emoji_gif(*colors)
            eid, animated = await _create_app_emoji(bot, name, gif_bytes)
            STREAK_EMOJI_CACHE[name] = f"<{'a' if animated else ''}:{name}:{eid}>"
            logger.info("Uploaded animated streak emoji: %s (id=%s)", name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated streak emoji %s: %s", name, err)

    return STREAK_EMOJI_CACHE


def get_streak_emoji(key: str, fallback: str) -> str:
    """Ambil string emotikon animasi Discord (<a:name:id>) jika sudah tersinkron, atau fallback."""
    return STREAK_EMOJI_CACHE.get(key, fallback)


def _load_pil_font(size: int, bold: bool = False):
    from PIL import ImageFont
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _circle_avatar(avatar_bytes: bytes | None, size: int, fallback_letter: str, accent_rgb: tuple[int, int, int]) -> Image.Image:
    from PIL import ImageOps
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)

    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            av = ImageOps.fit(av, (size, size), Image.Resampling.LANCZOS)
            out.paste(av, (0, 0), mask)
            return out
        except Exception:
            pass

    draw = ImageDraw.Draw(out)
    draw.ellipse((0, 0, size - 1, size - 1), fill=(35, 22, 65, 255))
    f = _load_pil_font(size // 2, bold=True)
    ch = (fallback_letter or "?")[0].upper()
    bb = draw.textbbox((0, 0), ch, font=f)
    draw.text(((size - (bb[2] - bb[0])) // 2, (size - (bb[3] - bb[1])) // 2 - 4), ch, font=f, fill=(*accent_rgb, 255))
    return out


def _tier_colors_for_count(count: int) -> tuple[str, tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    if count >= 365:
        return "aether_fire_immortal", *FIRE_EMOJI_SPECS["aether_fire_immortal"]
    if count >= 200:
        return "aether_fire_mythic", *FIRE_EMOJI_SPECS["aether_fire_mythic"]
    if count >= 100:
        return "aether_fire_legendary", *FIRE_EMOJI_SPECS["aether_fire_legendary"]
    if count >= 30:
        return "aether_fire_epic", *FIRE_EMOJI_SPECS["aether_fire_epic"]
    if count >= 10:
        return "aether_fire_rare", *FIRE_EMOJI_SPECS["aether_fire_rare"]
    if count >= 3:
        return "aether_fire_uncommon", *FIRE_EMOJI_SPECS["aether_fire_uncommon"]
    return "aether_fire_starter", *FIRE_EMOJI_SPECS["aether_fire_starter"]


def _draw_flame(d: ImageDraw.ImageDraw, cx: int, cy_base: int, scale: float, outer_rgb, mid_rgb, core_rgb, sway1: float, sway2: float, pulse: float, side_licks: bool = False):
    outer_pts = [
        (cx + sway1 * 0.75 * scale, cy_base - int(102 * scale) - pulse * 6 * scale),
        (cx + int(24 * scale) + sway2 * 0.45 * scale, cy_base - int(74 * scale)),
        (cx + int(42 * scale), cy_base - int(44 * scale)),
        (cx + int(36 * scale), cy_base - int(18 * scale)),
        (cx + int(19 * scale), cy_base - int(4 * scale)),
        (cx, cy_base),
        (cx - int(19 * scale), cy_base - int(4 * scale)),
        (cx - int(36 * scale), cy_base - int(18 * scale)),
        (cx - int(42 * scale), cy_base - int(44 * scale)),
        (cx - int(24 * scale) - sway2 * 0.45 * scale, cy_base - int(74 * scale)),
    ]
    d.polygon(outer_pts, fill=(*outer_rgb, 245))

    if side_licks:
        d.polygon([
            (cx - int(34 * scale) - sway2 * 0.5, cy_base - int(68 * scale)),
            (cx - int(22 * scale), cy_base - int(44 * scale)),
            (cx - int(36 * scale), cy_base - int(22 * scale)),
            (cx - int(46 * scale), cy_base - int(46 * scale)),
        ], fill=(*outer_rgb, 215))
        d.polygon([
            (cx + int(34 * scale) + sway1 * 0.5, cy_base - int(72 * scale)),
            (cx + int(46 * scale), cy_base - int(46 * scale)),
            (cx + int(36 * scale), cy_base - int(22 * scale)),
            (cx + int(22 * scale), cy_base - int(44 * scale)),
        ], fill=(*mid_rgb, 215))

    mid_pts = [
        (cx + sway2 * 0.6 * scale, cy_base - int(84 * scale) - pulse * 4 * scale),
        (cx + int(19 * scale) + sway1 * 0.3 * scale, cy_base - int(56 * scale)),
        (cx + int(27 * scale), cy_base - int(32 * scale)),
        (cx + int(14 * scale), cy_base - int(8 * scale)),
        (cx, cy_base - int(4 * scale)),
        (cx - int(14 * scale), cy_base - int(8 * scale)),
        (cx - int(27 * scale), cy_base - int(32 * scale)),
        (cx - int(19 * scale) - sway1 * 0.3 * scale, cy_base - int(56 * scale)),
    ]
    d.polygon(mid_pts, fill=(*mid_rgb, 255))

    core_pts = [
        (cx - sway1 * 0.4 * scale, cy_base - int(58 * scale)),
        (cx + int(13 * scale), cy_base - int(38 * scale)),
        (cx + int(9 * scale), cy_base - int(16 * scale)),
        (cx, cy_base - int(10 * scale)),
        (cx - int(9 * scale), cy_base - int(16 * scale)),
        (cx - int(13 * scale), cy_base - int(38 * scale)),
    ]
    d.polygon(core_pts, fill=(*core_rgb, 255))


def render_streak_card_gif_sync(
    name1: str,
    name2: str,
    av1_bytes: bytes | None,
    av2_bytes: bytes | None,
    count: int,
    tier_name: str,
    relation_label: str | None = None,
) -> io.BytesIO:
    """Kartu profil streak dengan upgrade otomatis pada bingkai kotak, bingkai profil, dan line ke api sesuai tier."""
    W, H = 760, 300
    _, outer_rgb, mid_rgb, core_rgb = _tier_colors_for_count(count)

    if count >= 365:
        tier_lvl = 7
    elif count >= 200:
        tier_lvl = 6
    elif count >= 100:
        tier_lvl = 5
    elif count >= 30:
        tier_lvl = 4
    elif count >= 10:
        tier_lvl = 3
    elif count >= 3:
        tier_lvl = 2
    else:
        tier_lvl = 1

    gold_rgb = (255, 220, 95)

    # 1. Background gradient + cyber grid
    bg = Image.new("RGBA", (W, H), (8, 6, 18, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(8 + outer_rgb[0] * 0.09 * (1 - t)),
            int(6 + outer_rgb[1] * 0.07 * t),
            int(22 + outer_rgb[2] * 0.11 * (1 - t)),
            255,
        ))
    grid_alpha = 10 + tier_lvl * 3
    for gx in range(0, W, 38):
        bdraw.line([(gx, 0), (gx, H)], fill=(*mid_rgb, grid_alpha), width=1)
    for gy in range(0, H, 30):
        bdraw.line([(0, gy), (W, gy)], fill=(*mid_rgb, grid_alpha), width=1)

    # 2. Ambient glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 170, 8, W // 2 + 170, 255), fill=(*mid_rgb, min(155, 70 + tier_lvl * 12)))
    gd.ellipse((W // 2 - 95, 45, W // 2 + 95, 215), fill=(*core_rgb, 50 + tier_lvl * 7))
    gd.ellipse((42, 42, 222, 222), fill=(*outer_rgb, 55 + tier_lvl * 8))
    gd.ellipse((W - 222, 42, W - 42, 222), fill=(*outer_rgb, 55 + tier_lvl * 8))
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    bg = Image.alpha_composite(bg, glow)

    # 3. Progressive Outer Box Frame (upgrades per tier!)
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    box_w = 2 if tier_lvl <= 2 else (3 if tier_lvl <= 5 else 4)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, fill=(10, 8, 24, 178), outline=(*mid_rgb, 145 + tier_lvl * 14), width=box_w)

    if tier_lvl >= 2:
        ud.rounded_rectangle((18, 18, W - 18, H - 18), radius=19, outline=(*core_rgb, 60 + tier_lvl * 12), width=1)
    if tier_lvl >= 5:
        ud.rounded_rectangle((23, 23, W - 23, H - 23), radius=15, outline=(*gold_rgb, 80 if tier_lvl == 7 else 45), width=1)

    # Corner accents scaling from simple lines -> armored HUD wings -> Immortal gold diamonds
    c_len = 18 + tier_lvl * 3
    for (cx0, cy0, dx, dy) in [(12, 12, 1, 1), (W - 12, 12, -1, 1), (12, H - 12, 1, -1), (W - 12, H - 12, -1, -1)]:
        c_col = gold_rgb if tier_lvl >= 7 else core_rgb
        ud.line([(cx0, cy0 + dy * c_len), (cx0, cy0), (cx0 + dx * c_len, cy0)], fill=(*c_col, 240), width=2 + (1 if tier_lvl >= 4 else 0))
        if tier_lvl >= 5:
            ox, oy = cx0 + dx * 12, cy0 + dy * 12
            ud.polygon([(ox, oy - 5), (ox + 5, oy), (ox, oy + 5), (ox - 5, oy)], fill=(*c_col, 235))

    # Top header pill
    top_txt = f"AETHERBOT  •  {tier_name}"
    tf = _load_pil_font(13, True)
    tb = ud.textbbox((0, 0), top_txt, font=tf)
    tw = tb[2] - tb[0]
    pill_outline = gold_rgb if tier_lvl >= 7 else mid_rgb
    ud.rounded_rectangle(((W - tw) // 2 - 20, 22, (W + tw) // 2 + 20, 44), radius=11, fill=(20, 14, 42, 225), outline=(*pill_outline, 200), width=1)
    ud.text(((W - tw) // 2, 26), top_txt, font=tf, fill=(*(gold_rgb if tier_lvl >= 7 else core_rgb), 255))

    # 4. Avatars (Left & Right) + Nameplates
    av_size = 114
    av1_x, av1_y = 68, 72
    av2_x, av2_y = W - 68 - av_size, 72
    av1 = _circle_avatar(av1_bytes, av_size, name1, mid_rgb)
    av2 = _circle_avatar(av2_bytes, av_size, name2, mid_rgb)
    ui.paste(av1, (av1_x, av1_y), av1)
    ui.paste(av2, (av2_x, av2_y), av2)

    nf = _load_pil_font(16, True)
    for ax, raw_name in [(av1_x, name1), (av2_x, name2)]:
        nm = raw_name[:14]
        nb = ud.textbbox((0, 0), nm, font=nf)
        nw = nb[2] - nb[0]
        px1 = ax + av_size // 2 - max(nw // 2 + 14, 52)
        px2 = ax + av_size // 2 + max(nw // 2 + 14, 52)
        ud.rounded_rectangle((px1, 202, px2, 230), radius=12, fill=(18, 14, 38, 225), outline=(*pill_outline, 165), width=1)
        ud.text((ax + (av_size - nw) // 2, 207), nm, font=nf, fill=(248, 248, 255, 255))

    # 5. Center Day Counter & Relationship Pill
    day_txt = f"{count} HARI"
    df = _load_pil_font(29, True)
    db = ud.textbbox((0, 0), day_txt, font=df)
    ud.text(((W - (db[2] - db[0])) // 2, 194), day_txt, font=df, fill=(255, 255, 255, 255))

    if relation_label:
        rel_txt = f"✦ {relation_label.upper()} ✦"
        rf = _load_pil_font(13, True)
        rb = ud.textbbox((0, 0), rel_txt, font=rf)
        rw = rb[2] - rb[0]
        ud.rounded_rectangle(((W - rw) // 2 - 14, 236, (W + rw) // 2 + 14, 260), radius=10, fill=(*outer_rgb, 75), outline=(*core_rgb, 215), width=1)
        ud.text(((W - rw) // 2, 241), rel_txt, font=rf, fill=(*core_rgb, 255))
    else:
        sub_txt = "DAILY STREAK"
        sf = _load_pil_font(12, True)
        sb = ud.textbbox((0, 0), sub_txt, font=sf)
        ud.text(((W - (sb[2] - sb[0])) // 2, 240), sub_txt, font=sf, fill=(*core_rgb, 185))

    static_img = Image.alpha_composite(bg, ui)

    # 6. Dynamic Animated Layers (Box Frame Glow, Avatar Frames, Energy Lines, Center Flame)
    FRAMES = 18
    frames: list[Image.Image] = []
    cx, cy_center = W // 2, 122
    spark_count = 4 + tier_lvl * 3
    spark_seeds = [(((i * 37) % 66) - 33, (i * 1.37) % (2 * math.pi)) for i in range(spark_count)]

    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        sway1 = math.sin(ang) * (5 + tier_lvl * 0.6)
        sway2 = math.cos(ang * 2) * (4 + tier_lvl * 0.4)

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Animated outer box pulse/sweep (Tier 3+)
        if tier_lvl >= 3:
            sweep_x = int(-80 + t * (W + 160))
            d.line([(sweep_x - 45, H - 18), (sweep_x + 45, 18)], fill=(*(gold_rgb if tier_lvl == 7 else core_rgb), 26 + tier_lvl * 4), width=22)
        if tier_lvl >= 4:
            d.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, outline=(*(gold_rgb if tier_lvl == 7 else core_rgb), int(70 + 110 * pulse)), width=2)

        # Progressive Energy Lines connecting both avatars to center flame!
        l_start_x, l_end_x = av1_x + av_size + 10, cx - 56
        r_start_x, r_end_x = cx + 56, av2_x - 10
        beam_y = av1_y + av_size // 2
        beam_alpha = int(125 + 115 * pulse)

        if tier_lvl >= 5:
            # Dual/Triple plasma beams
            d.line([(l_start_x, beam_y - 6), (l_end_x, beam_y - 6)], fill=(*mid_rgb, beam_alpha), width=2)
            d.line([(l_start_x, beam_y + 6), (l_end_x, beam_y + 6)], fill=(*mid_rgb, beam_alpha), width=2)
            d.line([(r_start_x, beam_y - 6), (r_end_x, beam_y - 6)], fill=(*mid_rgb, beam_alpha), width=2)
            d.line([(r_start_x, beam_y + 6), (r_end_x, beam_y + 6)], fill=(*mid_rgb, beam_alpha), width=2)
        if tier_lvl >= 7:
            # Immortal golden-white central core beam
            d.line([(l_start_x, beam_y), (l_end_x, beam_y)], fill=(*gold_rgb, 235), width=4)
            d.line([(r_start_x, beam_y), (r_end_x, beam_y)], fill=(*gold_rgb, 235), width=4)
        else:
            d.line([(l_start_x, beam_y), (l_end_x, beam_y)], fill=(*mid_rgb, beam_alpha), width=2 + (1 if tier_lvl >= 3 else 0))
            d.line([(r_start_x, beam_y), (r_end_x, beam_y)], fill=(*mid_rgb, beam_alpha), width=2 + (1 if tier_lvl >= 3 else 0))

        # Traveling energy orbs along beams (1 orb Tier 2-3, 2 orbs Tier 4-6, 3 golden-cyan orbs Tier 7)
        if tier_lvl >= 2:
            orb_n = 3 if tier_lvl >= 7 else (2 if tier_lvl >= 4 else 1)
            for oi in range(orb_n):
                ot = (t + oi / orb_n) % 1.0
                orb_l = int(l_start_x + (l_end_x - l_start_x) * ot)
                orb_r = int(r_end_x - (r_end_x - r_start_x) * ot)
                ocol = gold_rgb if (tier_lvl == 7 and oi % 2 == 0) else core_rgb
                orad = 5 if tier_lvl >= 6 else 4
                d.ellipse((orb_l - orad, beam_y - orad, orb_l + orad, beam_y + orad), fill=(*ocol, 245))
                d.ellipse((orb_r - orad, beam_y - orad, orb_r + orad, beam_y + orad), fill=(*ocol, 245))

        # Progressive Avatar Frames (upgrades per tier!)
        for ax, ay in [(av1_x, av1_y), (av2_x, av2_y)]:
            # Base inner ring
            d.ellipse((ax - 4, ay - 4, ax + av_size + 4, ay + av_size + 4), outline=(*mid_rgb, int(175 + 75 * pulse)), width=4 if tier_lvl >= 3 else 3)
            if tier_lvl >= 2:
                deg = (t * 360) % 360
                for off in (0, 180):
                    d.arc((ax - 9, ay - 9, ax + av_size + 9, ay + av_size + 9), start=(deg + off) % 360, end=(deg + off + 70) % 360, fill=(*core_rgb, 210), width=2)
            if tier_lvl >= 5:
                deg2 = (-t * 360) % 360
                ring3_col = gold_rgb if tier_lvl == 7 else mid_rgb
                for off in (45, 135, 225, 315):
                    d.arc((ax - 15, ay - 15, ax + av_size + 15, ay + av_size + 15), start=(deg2 + off) % 360, end=(deg2 + off + 45) % 360, fill=(*ring3_col, 200), width=2)

        # Center Rotating Reactor Rings
        if tier_lvl >= 2:
            r1 = 56
            deg_cw = (t * 360) % 360
            for off in (0, 120, 240):
                d.arc((cx - r1, cy_center - r1, cx + r1, cy_center + r1), start=(deg_cw + off) % 360, end=(deg_cw + off + 55) % 360, fill=(*core_rgb, 195), width=2)
        if tier_lvl >= 4:
            r2 = 66
            deg_ccw = (-t * 360) % 360
            for off in (40, 160, 280):
                d.arc((cx - r2, cy_center - r2, cx + r2, cy_center + r2), start=(deg_ccw + off) % 360, end=(deg_ccw + off + 45) % 360, fill=(*mid_rgb, 180), width=2)
        if tier_lvl >= 7:
            r3 = 74
            for off in (0, 90, 180, 270):
                d.arc((cx - r3, cy_center - r3, cx + r3, cy_center + r3), start=(deg_cw * 2 + off) % 360, end=(deg_cw * 2 + off + 35) % 360, fill=(*gold_rgb, 215), width=2)

        # Immortal Crown above center flame
        if tier_lvl >= 7:
            cy_c = 52 - int(3 * pulse)
            crown_pts = [(cx - 18, cy_c + 8), (cx - 14, cy_c - 4), (cx - 6, cy_c + 3), (cx, cy_c - 8), (cx + 6, cy_c + 3), (cx + 14, cy_c - 4), (cx + 18, cy_c + 8)]
            d.polygon(crown_pts, fill=(255, 225, 95, 245), outline=(255, 255, 210, 255))

        # Center Flame
        f_scale = 0.96 + min(0.24, tier_lvl * 0.032)
        _draw_flame(d, cx, 170, f_scale, outer_rgb, mid_rgb, core_rgb, sway1, sway2, pulse, side_licks=(tier_lvl >= 3))

        # Star Flares for Tier 5+
        if tier_lvl >= 5:
            for sx, sy, ph in [(cx - 58, 76, 0.0), (cx + 58, 76, 2.1), (cx - 50, 164, 4.0), (cx + 50, 164, 1.2)]:
                sp_sz = int(4 + 5 * (0.5 + 0.5 * math.sin(ang * 2 + ph)))
                scol = gold_rgb if tier_lvl == 7 else (255, 255, 255)
                d.polygon([(sx, sy - sp_sz), (sx + 2, sy - 2), (sx + sp_sz, sy), (sx + 2, sy + 2), (sx, sy + sp_sz), (sx - 2, sy + 2), (sx - sp_sz, sy), (sx - 2, sy - 2)], fill=(*scol, 235))

        # Rising spark embers
        for bx_off, phase in spark_seeds:
            prog = (t + phase / (2 * math.pi)) % 1.0
            ey = int(126 - prog * (58 + tier_lvl * 5))
            ex = int(cx + bx_off + math.sin(ang + phase) * 6)
            er = 3 if prog < 0.65 else 2
            ea = int(245 * (1.0 - prog))
            d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(*core_rgb, ea))

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=60, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def build_streak_card_file(
    user1: discord.abc.User,
    user2: discord.abc.User,
    count: int,
    tier_name: str,
    relation_label: str | None = None,
) -> discord.File | None:
    import asyncio
    av1_bytes = None
    av2_bytes = None
    try:
        av1_bytes = await user1.display_avatar.with_size(256).read()
    except Exception:
        pass
    try:
        av2_bytes = await user2.display_avatar.with_size(256).read()
    except Exception:
        pass
    buf = await asyncio.to_thread(
        render_streak_card_gif_sync,
        user1.display_name,
        user2.display_name,
        av1_bytes,
        av2_bytes,
        count,
        tier_name,
        relation_label,
    )
    return discord.File(buf, filename="streak_card.gif")


def render_streak_podium_gif_sync(
    title: str,
    subtitle: str,
    podium_entries: list[dict],
    list_entries: list[dict],
    accent_rgb: tuple[int, int, int] = (250, 185, 55),
) -> io.BytesIO:
    """Render Podium Juara 1, 2, 3 (2 avatar kiri-kanan + api di tengah) + List #4-#10 di bawah."""
    W = 820
    podium_h = 285
    list_rows = list_entries[:7]  # #4 sampai #10
    list_h = (len(list_rows) * 38 + 26) if list_rows else 18
    H = podium_h + list_h

    bg = Image.new("RGBA", (W, H), (8, 6, 18, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(10 + accent_rgb[0] * 0.08 * (1 - t)),
            int(8 + accent_rgb[1] * 0.06 * t),
            int(24 + accent_rgb[2] * 0.12 * (1 - t)),
            255,
        ))
    for gx in range(0, W, 40):
        bdraw.line([(gx, 0), (gx, H)], fill=(*accent_rgb, 14), width=1)
    for gy in range(0, H, 32):
        bdraw.line([(0, gy), (W, gy)], fill=(*accent_rgb, 14), width=1)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 200, 10, W // 2 + 200, 240), fill=(*accent_rgb, 80))
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    bg = Image.alpha_composite(bg, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, fill=(10, 8, 24, 180), outline=(*accent_rgb, 165), width=2)

    tf = _load_pil_font(20, True)
    sf = _load_pil_font(12, True)
    nf = _load_pil_font(12, True)
    rf = _load_pil_font(14, True)
    df = _load_pil_font(12, True)

    tb = ud.textbbox((0, 0), title, font=tf)
    ud.text(((W - (tb[2] - tb[0])) // 2, 22), title, font=tf, fill=(255, 255, 255, 255))
    sb = ud.textbbox((0, 0), subtitle, font=sf)
    ud.text(((W - (sb[2] - sb[0])) // 2, 48), subtitle, font=sf, fill=(210, 230, 255, 225))

    # Podium slots: Index 0 (#1 center-top), Index 1 (#2 left), Index 2 (#3 right)
    slot_configs = [
        # (center_x, top_y, box_w, box_h, av_size, rank_label, border_col)
        (W // 2, 76, 264, 192, 54, "#1 JUARA 1", (255, 215, 75)),
        (146, 104, 244, 164, 46, "#2 JUARA 2", (195, 210, 230)),
        (W - 146, 104, 244, 164, 46, "#3 JUARA 3", (225, 145, 85)),
    ]

    flame_spots = []
    for idx, sc in enumerate(slot_configs):
        if idx >= len(podium_entries):
            break
        entry = podium_entries[idx]
        sx, sy, bw, bh, av_s, r_lbl, bcol = sc
        cnt = int(entry.get("count", 0))
        _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)

        x1, y1, x2, y2 = sx - bw // 2, sy, sx + bw // 2, sy + bh
        ud.rounded_rectangle((x1, y1, x2, y2), radius=16, fill=(18, 15, 40, 225), outline=(*bcol, 210), width=2)

        # Rank pill
        rb = ud.textbbox((0, 0), r_lbl, font=df)
        rw = rb[2] - rb[0]
        ud.rounded_rectangle((sx - rw // 2 - 12, y1 + 8, sx + rw // 2 + 12, y1 + 28), radius=9, fill=(*bcol, 225))
        ud.text((sx - rw // 2, y1 + 11), r_lbl, font=df, fill=(18, 12, 30, 255))

        # Two Avatars (Left & Right) + Flame Spot in Middle
        av1_x = x1 + 16
        av2_x = x2 - 16 - av_s
        av_y = y1 + 42
        av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), m_rgb)
        av2 = _circle_avatar(entry.get("av2"), av_s, entry.get("name2", "?"), m_rgb)
        ui.paste(av1, (av1_x, av_y), av1)
        ui.paste(av2, (av2_x, av_y), av2)
        ud.ellipse((av1_x - 2, av_y - 2, av1_x + av_s + 2, av_y + av_s + 2), outline=(*m_rgb, 230), width=2)
        ud.ellipse((av2_x - 2, av_y - 2, av2_x + av_s + 2, av_y + av_s + 2), outline=(*m_rgb, 230), width=2)

        # Names under each avatar
        n1 = entry.get("name1", "User 1")[:10]
        n2 = entry.get("name2", "User 2")[:10]
        b1 = ud.textbbox((0, 0), n1, font=nf)
        b2 = ud.textbbox((0, 0), n2, font=nf)
        ud.text((av1_x + (av_s - (b1[2] - b1[0])) // 2, av_y + av_s + 6), n1, font=nf, fill=(245, 245, 255, 255))
        ud.text((av2_x + (av_s - (b2[2] - b2[0])) // 2, av_y + av_s + 6), n2, font=nf, fill=(245, 245, 255, 255))

        # Days count + relation below center flame
        day_txt = f"{cnt} HARI"
        db = ud.textbbox((0, 0), day_txt, font=rf)
        ud.text((sx - (db[2] - db[0]) // 2, y2 - 44), day_txt, font=rf, fill=(255, 255, 255, 255))
        meta = entry.get("meta", "")[:18]
        if meta:
            mb = ud.textbbox((0, 0), meta, font=nf)
            ud.text((sx - (mb[2] - mb[0]) // 2, y2 - 24), meta, font=nf, fill=(*c_rgb, 240))

        flame_spots.append((sx, av_y + av_s - 4, 0.48 if idx == 0 else 0.40, o_rgb, m_rgb, c_rgb, idx == 0))

    # List #4 - #10 below podium
    y_pos = podium_h + 4
    for item in list_rows:
        cnt = int(item.get("count", 0))
        _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)
        ud.rounded_rectangle((28, y_pos, W - 28, y_pos + 32), radius=9, fill=(18, 15, 38, 220), outline=(*m_rgb, 125), width=1)

        rank_txt = item.get("rank", "#4")
        ud.rounded_rectangle((36, y_pos + 5, 76, y_pos + 27), radius=7, fill=(*o_rgb, 210))
        rb = ud.textbbox((0, 0), rank_txt, font=df)
        ud.text((56 - (rb[2] - rb[0]) // 2, y_pos + 8), rank_txt, font=df, fill=(255, 255, 255, 255))

        label_txt = item.get("label", "-")[:34]
        ud.text((88, y_pos + 7), label_txt, font=rf, fill=(245, 245, 255, 255))

        meta_txt = item.get("meta", "")[:20]
        if meta_txt:
            mb = ud.textbbox((0, 0), meta_txt, font=df)
            ud.text((W - 150 - (mb[2] - mb[0]), y_pos + 8), meta_txt, font=df, fill=(*c_rgb, 235))

        day_txt = f"{cnt} HARI"
        db = ud.textbbox((0, 0), day_txt, font=df)
        ud.rounded_rectangle((W - 138, y_pos + 5, W - 36, y_pos + 27), radius=8, fill=(*m_rgb, 60), outline=(*c_rgb, 190), width=1)
        ud.text((W - 87 - (db[2] - db[0]) // 2, y_pos + 8), day_txt, font=df, fill=(255, 255, 255, 255))
        y_pos += 38

    static_img = Image.alpha_composite(bg, ui)

    FRAMES = 14
    frames: list[Image.Image] = []
    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        sway1 = math.sin(ang) * 5
        sway2 = math.cos(ang * 2) * 4

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        sx_sw = int(-70 + t * (W + 140))
        d.line([(sx_sw - 40, H - 18), (sx_sw + 40, 18)], fill=(255, 255, 255, 22), width=20)

        # Animated flames in center of each Podium card (#1, #2, #3)
        for fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, is_first in flame_spots:
            _draw_flame(d, fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, sway1, sway2, pulse, side_licks=is_first)

        # Mini animated flame dots on #4-#10 rows
        for r_i, item in enumerate(list_rows):
            cnt = int(item.get("count", 0))
            _, _, _, c_rgb = _tier_colors_for_count(cnt)
            ry = podium_h + 4 + r_i * 38 + 16
            rx = W - 126
            sw = math.sin(ang + r_i) * 2
            d.polygon([(rx + sw, ry - 6), (rx + 4, ry + 1), (rx, ry + 5), (rx - 4, ry + 1)], fill=(*c_rgb, 245))

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=65, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def build_streak_podium_file(
    guild: discord.Guild,
    rows: list,
    title: str,
    subtitle: str,
    filename: str = "streak_podium.gif",
    accent_rgb: tuple[int, int, int] = (250, 185, 55),
    self_user_id: int | None = None,
) -> discord.File | None:
    import asyncio
    if not rows:
        return None

    async def _read_av(uid: int) -> tuple[str, bytes | None]:
        mem = guild.get_member(uid)
        name = mem.display_name if mem else f"User {str(uid)[-4:]}"
        av_bytes = None
        if mem:
            try:
                av_bytes = await mem.display_avatar.with_size(128).read()
            except Exception:
                pass
        return name, av_bytes

    podium_entries = []
    list_entries = []

    for idx, r in enumerate(rows[:10], start=1):
        u1_id = int(r["user1_id"])
        u2_id = int(r["user2_id"])
        cnt = int(r["streak_count"] or 0)
        rel = r["relation_label"] if "relation_label" in r.keys() else None

        if idx <= 3:
            # Untuk Juara 1, 2, 3: ambil 2 avatar kiri & kanan
            if self_user_id and u2_id == self_user_id:
                u1_id, u2_id = u2_id, u1_id
            n1, av1 = await _read_av(u1_id)
            n2, av2 = await _read_av(u2_id)
            podium_entries.append({
                "name1": n1,
                "name2": n2,
                "av1": av1,
                "av2": av2,
                "count": cnt,
                "meta": rel or "",
            })
        else:
            m1 = guild.get_member(u1_id)
            m2 = guild.get_member(u2_id)
            n1 = m1.display_name[:13] if m1 else f"U{str(u1_id)[-4:]}"
            n2 = m2.display_name[:13] if m2 else f"U{str(u2_id)[-4:]}"
            if self_user_id:
                partner_name = n2 if u1_id == self_user_id else n1
                label = partner_name
            else:
                label = f"{n1} × {n2}"
            list_entries.append({
                "rank": f"#{idx}",
                "label": label,
                "meta": rel or "",
                "count": cnt,
            })

    buf = await asyncio.to_thread(
        render_streak_podium_gif_sync,
        title,
        subtitle,
        podium_entries,
        list_entries,
        accent_rgb,
    )
    return discord.File(buf, filename=filename)
