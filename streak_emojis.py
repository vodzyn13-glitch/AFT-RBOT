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


def render_streak_card_gif_sync(
    name1: str,
    name2: str,
    av1_bytes: bytes | None,
    av2_bytes: bytes | None,
    count: int,
    tier_name: str,
    relation_label: str | None = None,
) -> io.BytesIO:
    """Render kartu profil streak mewah dengan efek HUD & api yang makin epik sesuai jumlah hari."""
    W, H = 760, 300
    _, outer_rgb, mid_rgb, core_rgb = _tier_colors_for_count(count)

    # Level kemewahan 1..7 berdasarkan jumlah hari streak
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

    # 1. Background gradient + subtle cyber grid
    bg = Image.new("RGBA", (W, H), (8, 6, 18, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(8 + outer_rgb[0] * 0.08 * (1 - t)),
            int(6 + outer_rgb[1] * 0.06 * t),
            int(22 + outer_rgb[2] * 0.10 * (1 - t)),
            255,
        ))

    # Subtle cyber grid lines
    for gx in range(0, W, 38):
        bdraw.line([(gx, 0), (gx, H)], fill=(*mid_rgb, 14), width=1)
    for gy in range(0, H, 30):
        bdraw.line([(0, gy), (W, gy)], fill=(*mid_rgb, 14), width=1)

    # 2. Multi-layer ambient glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    center_glow_alpha = min(145, 70 + tier_lvl * 11)
    gd.ellipse((W // 2 - 160, 10, W // 2 + 160, 250), fill=(*mid_rgb, center_glow_alpha))
    gd.ellipse((W // 2 - 90, 50, W // 2 + 90, 210), fill=(*core_rgb, 45 + tier_lvl * 6))
    gd.ellipse((42, 42, 222, 222), fill=(*outer_rgb, 60 + tier_lvl * 6))
    gd.ellipse((W - 222, 42, W - 42, 222), fill=(*outer_rgb, 60 + tier_lvl * 6))
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    bg = Image.alpha_composite(bg, glow)

    # 3. Luxury HUD Frame & Corner Brackets
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, fill=(10, 8, 24, 175), outline=(*mid_rgb, 140), width=2)
    ud.rounded_rectangle((18, 18, W - 18, H - 18), radius=19, outline=(*core_rgb, 55), width=1)

    # Corner accents
    c_len = 26
    for (cx0, cy0, dx, dy) in [
        (12, 12, 1, 1),
        (W - 12, 12, -1, 1),
        (12, H - 12, 1, -1),
        (W - 12, H - 12, -1, -1),
    ]:
        ud.line([(cx0, cy0 + dy * c_len), (cx0, cy0), (cx0 + dx * c_len, cy0)], fill=(*core_rgb, 235), width=3)

    # Top header pill
    top_txt = f"AETHERBOT  •  {tier_name}"
    tf = _load_pil_font(13, True)
    tb = ud.textbbox((0, 0), top_txt, font=tf)
    tw = tb[2] - tb[0]
    ud.rounded_rectangle(((W - tw) // 2 - 18, 22, (W + tw) // 2 + 18, 44), radius=11, fill=(20, 14, 42, 220), outline=(*mid_rgb, 180), width=1)
    ud.text(((W - tw) // 2, 26), top_txt, font=tf, fill=(*core_rgb, 250))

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
        pill_x1 = ax + av_size // 2 - max(nw // 2 + 14, 52)
        pill_x2 = ax + av_size // 2 + max(nw // 2 + 14, 52)
        ud.rounded_rectangle((pill_x1, 202, pill_x2, 230), radius=12, fill=(18, 14, 38, 225), outline=(*mid_rgb, 140), width=1)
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
        ud.rounded_rectangle(((W - rw) // 2 - 14, 236, (W + rw) // 2 + 14, 260), radius=10, fill=(*outer_rgb, 65), outline=(*core_rgb, 200), width=1)
        ud.text(((W - rw) // 2, 241), rel_txt, font=rf, fill=(*core_rgb, 255))
    else:
        sub_txt = "DAILY STREAK"
        sf = _load_pil_font(12, True)
        sb = ud.textbbox((0, 0), sub_txt, font=sf)
        ud.text(((W - (sb[2] - sb[0])) // 2, 240), sub_txt, font=sf, fill=(*core_rgb, 185))

    static_img = Image.alpha_composite(bg, ui)

    # 6. Dynamic Animated Layers (scaling with tier_lvl!)
    FRAMES = 18
    frames: list[Image.Image] = []
    cx, cy_center = W // 2, 122

    spark_count = 4 + tier_lvl * 3
    spark_seeds = [(((i * 37) % 64) - 32, (i * 1.37) % (2 * math.pi)) for i in range(spark_count)]

    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        sway1 = math.sin(ang) * (5 + tier_lvl * 0.6)
        sway2 = math.cos(ang * 2) * (4 + tier_lvl * 0.4)

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Diagonal luxury light sweep for Tier 3+
        if tier_lvl >= 3:
            sweep_x = int(-80 + t * (W + 160))
            d.line([(sweep_x - 45, H - 18), (sweep_x + 45, 18)], fill=(*core_rgb, 28 + tier_lvl * 4), width=22)

        # Energy beams + traveling energy orbs between avatars and center flame
        beam_alpha = int(115 + 110 * pulse)
        l_start_x, l_end_x = av1_x + av_size + 10, cx - 56
        r_start_x, r_end_x = cx + 56, av2_x - 10
        beam_y = av1_y + av_size // 2
        d.line([(l_start_x, beam_y), (l_end_x, beam_y)], fill=(*mid_rgb, beam_alpha), width=2 + (1 if tier_lvl >= 4 else 0))
        d.line([(r_start_x, beam_y), (r_end_x, beam_y)], fill=(*mid_rgb, beam_alpha), width=2 + (1 if tier_lvl >= 4 else 0))

        # Traveling glowing orbs along both beams (Tier 2+)
        if tier_lvl >= 2:
            orb_l = int(l_start_x + (l_end_x - l_start_x) * t)
            orb_r = int(r_end_x - (r_end_x - r_start_x) * t)
            d.ellipse((orb_l - 4, beam_y - 4, orb_l + 4, beam_y + 4), fill=(*core_rgb, 235))
            d.ellipse((orb_r - 4, beam_y - 4, orb_r + 4, beam_y + 4), fill=(*core_rgb, 235))

        # Glowing Avatar Rings + Rotating Outer Arcs (Tier 2+)
        for ax, ay in [(av1_x, av1_y), (av2_x, av2_y)]:
            d.ellipse((ax - 4, ay - 4, ax + av_size + 4, ay + av_size + 4), outline=(*mid_rgb, int(175 + 75 * pulse)), width=4)
            if tier_lvl >= 2:
                deg = (t * 360) % 360
                for off in (0, 180):
                    d.arc((ax - 10, ay - 10, ax + av_size + 10, ay + av_size + 10), start=(deg + off) % 360, end=(deg + off + 65) % 360, fill=(*core_rgb, 190), width=2)

        # Rotating Holographic Reactor Rings around center flame (scales by tier_lvl)
        if tier_lvl >= 2:
            r1 = 56
            deg_cw = (t * 360) % 360
            for off in (0, 120, 240):
                d.arc((cx - r1, cy_center - r1, cx + r1, cy_center + r1), start=(deg_cw + off) % 360, end=(deg_cw + off + 55) % 360, fill=(*core_rgb, 180), width=2)
        if tier_lvl >= 4:
            r2 = 66
            deg_ccw = (-t * 360) % 360
            for off in (40, 160, 280):
                d.arc((cx - r2, cy_center - r2, cx + r2, cy_center + r2), start=(deg_ccw + off) % 360, end=(deg_ccw + off + 45) % 360, fill=(*mid_rgb, 165), width=2)

        # Immortal Crown above center flame (Tier 7: 365+ hari)
        if tier_lvl >= 7:
            cy_c = 54 - int(3 * pulse)
            crown_pts = [(cx - 18, cy_c + 8), (cx - 14, cy_c - 4), (cx - 6, cy_c + 3), (cx, cy_c - 8), (cx + 6, cy_c + 3), (cx + 14, cy_c - 4), (cx + 18, cy_c + 8)]
            d.polygon(crown_pts, fill=(255, 225, 95, 245), outline=(255, 255, 210, 255))

        # Multi-layered Animated Flame at center
        f_scale = 1.0 + min(0.22, tier_lvl * 0.03)
        outer_pts = [
            (cx + sway1 * 0.75, 165 - int(102 * f_scale) - pulse * 7),
            (cx + int(24 * f_scale) + sway2 * 0.45, 165 - int(74 * f_scale)),
            (cx + int(42 * f_scale), 165 - int(44 * f_scale)),
            (cx + int(36 * f_scale), 152),
            (cx + int(19 * f_scale), 168),
            (cx, 172),
            (cx - int(19 * f_scale), 168),
            (cx - int(36 * f_scale), 152),
            (cx - int(42 * f_scale), 165 - int(44 * f_scale)),
            (cx - int(24 * f_scale) - sway2 * 0.45, 165 - int(74 * f_scale)),
        ]
        d.polygon(outer_pts, fill=(*outer_rgb, 245))

        # Side flame licks for Tier 3+
        if tier_lvl >= 3:
            d.polygon([(cx - 34 - sway2 * 0.6, 102), (cx - 22, 126), (cx - 36, 148), (cx - 46, 124)], fill=(*outer_rgb, 215))
            d.polygon([(cx + 34 + sway1 * 0.6, 98), (cx + 46, 124), (cx + 36, 148), (cx + 22, 126)], fill=(*mid_rgb, 215))

        mid_pts = [
            (cx + sway2 * 0.6, 165 - int(84 * f_scale) - pulse * 5),
            (cx + int(19 * f_scale) + sway1 * 0.3, 165 - int(56 * f_scale)),
            (cx + int(27 * f_scale), 138),
            (cx + int(14 * f_scale), 162),
            (cx, 167),
            (cx - int(14 * f_scale), 162),
            (cx - int(27 * f_scale), 138),
            (cx - int(19 * f_scale) - sway1 * 0.3, 165 - int(56 * f_scale)),
        ]
        d.polygon(mid_pts, fill=(*mid_rgb, 255))

        core_pts = [
            (cx - sway1 * 0.4, 165 - int(58 * f_scale)),
            (cx + int(13 * f_scale), 132),
            (cx + int(9 * f_scale), 154),
            (cx, 160),
            (cx - int(9 * f_scale), 154),
            (cx - int(13 * f_scale), 132),
        ]
        d.polygon(core_pts, fill=(*core_rgb, 255))

        # Star Flares for Tier 5+ (Legendary / Mythic / Immortal)
        if tier_lvl >= 5:
            for sx, sy, ph in [(cx - 56, 78, 0.0), (cx + 56, 78, 2.1), (cx - 48, 162, 4.0), (cx + 48, 162, 1.2)]:
                sp_sz = int(4 + 5 * (0.5 + 0.5 * math.sin(ang * 2 + ph)))
                d.polygon([(sx, sy - sp_sz), (sx + 2, sy - 2), (sx + sp_sz, sy), (sx + 2, sy + 2), (sx, sy + sp_sz), (sx - 2, sy + 2), (sx - sp_sz, sy), (sx - 2, sy - 2)], fill=(255, 255, 255, 230))

        # Rising spark embers
        for bx_off, phase in spark_seeds:
            prog = (t + phase / (2 * math.pi)) % 1.0
            ey = int(125 - prog * (58 + tier_lvl * 5))
            ex = int(cx + bx_off + math.sin(ang + phase) * 6)
            er = 3 if prog < 0.65 else 2
            ea = int(245 * (1.0 - prog))
            d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(*core_rgb, ea))

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=60,
        loop=0,
        optimize=True,
    )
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


def render_streak_board_gif_sync(
    title: str,
    subtitle: str,
    entries: list[dict],
    accent_rgb: tuple[int, int, int] = (165, 95, 255),
) -> io.BytesIO:
    """Render kartu GIF mewah untuk !streak list atau !streak top (maks 5 baris)."""
    W = 760
    rows = entries[:5]
    H = max(240, 118 + len(rows) * 44)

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
    for gx in range(0, W, 38):
        bdraw.line([(gx, 0), (gx, H)], fill=(*accent_rgb, 14), width=1)
    for gy in range(0, H, 30):
        bdraw.line([(0, gy), (W, gy)], fill=(*accent_rgb, 14), width=1)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 190, -30, W // 2 + 190, 130), fill=(*accent_rgb, 80))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    bg = Image.alpha_composite(bg, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=22, fill=(10, 8, 24, 180), outline=(*accent_rgb, 150), width=2)

    tf = _load_pil_font(20, True)
    sf = _load_pil_font(12, True)
    rf = _load_pil_font(15, True)
    df = _load_pil_font(13, True)

    tb = ud.textbbox((0, 0), title, font=tf)
    ud.text(((W - (tb[2] - tb[0])) // 2, 24), title, font=tf, fill=(255, 255, 255, 255))
    sb = ud.textbbox((0, 0), subtitle, font=sf)
    ud.text(((W - (sb[2] - sb[0])) // 2, 50), subtitle, font=sf, fill=(195, 225, 255, 220))

    y_pos = 80
    for idx, item in enumerate(rows):
        cnt = int(item.get("count", 0))
        _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)
        ud.rounded_rectangle((28, y_pos, W - 28, y_pos + 36), radius=10, fill=(18, 15, 38, 220), outline=(*m_rgb, 130), width=1)

        # Rank / badge pill
        rank_txt = item.get("rank", f"#{idx + 1}")
        ud.rounded_rectangle((36, y_pos + 6, 78, y_pos + 30), radius=7, fill=(*o_rgb, 210))
        rb = ud.textbbox((0, 0), rank_txt, font=df)
        ud.text((57 - (rb[2] - rb[0]) // 2, y_pos + 10), rank_txt, font=df, fill=(255, 255, 255, 255))

        # Main label (partner or pair)
        label_txt = item.get("label", "-")[:30]
        ud.text((92, y_pos + 9), label_txt, font=rf, fill=(245, 245, 255, 255))

        # Relation / Status tag
        meta_txt = item.get("meta", "")[:22]
        if meta_txt:
            mb = ud.textbbox((0, 0), meta_txt, font=df)
            ud.text((W - 155 - (mb[2] - mb[0]), y_pos + 10), meta_txt, font=df, fill=(*c_rgb, 235))

        # Days count on right
        day_txt = f"{cnt} HARI"
        db = ud.textbbox((0, 0), day_txt, font=rf)
        ud.rounded_rectangle((W - 142, y_pos + 6, W - 36, y_pos + 30), radius=8, fill=(*m_rgb, 55), outline=(*c_rgb, 190), width=1)
        ud.text((W - 89 - (db[2] - db[0]) // 2, y_pos + 9), day_txt, font=rf, fill=(255, 255, 255, 255))

        y_pos += 44

    static_img = Image.alpha_composite(bg, ui)

    FRAMES = 14
    frames: list[Image.Image] = []
    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Diagonal shimmer across the board
        sx = int(-60 + t * (W + 120))
        d.line([(sx - 35, H - 16), (sx + 35, 16)], fill=(255, 255, 255, 24), width=18)

        # Corner accent pulse
        ca = int(165 + 85 * pulse)
        for (cx0, cy0, dx, dy) in [(12, 12, 1, 1), (W - 12, 12, -1, 1), (12, H - 12, 1, -1), (W - 12, H - 12, -1, -1)]:
            d.line([(cx0, cy0 + dy * 20), (cx0, cy0), (cx0 + dx * 20, cy0)], fill=(*accent_rgb, ca), width=3)

        # Mini animated flame dot on each row
        for idx, item in enumerate(rows):
            cnt = int(item.get("count", 0))
            _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)
            ry = 80 + idx * 44 + 18
            rx = W - 130
            sway = math.sin(ang + idx) * 2
            d.polygon([(rx + sway, ry - 7), (rx + 5, ry + 1), (rx, ry + 6), (rx - 5, ry + 1)], fill=(*c_rgb, 245))

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=65, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def build_streak_board_file(
    title: str,
    subtitle: str,
    entries: list[dict],
    filename: str = "streak_board.gif",
    accent_rgb: tuple[int, int, int] = (165, 95, 255),
) -> discord.File | None:
    import asyncio
    if not entries:
        return None
    buf = await asyncio.to_thread(render_streak_board_gif_sync, title, subtitle, entries, accent_rgb)
    return discord.File(buf, filename=filename)
