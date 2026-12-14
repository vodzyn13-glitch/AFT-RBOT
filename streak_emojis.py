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
    """Render kartu profil streak animasi dengan 2 avatar kiri-kanan & api menyala di tengah."""
    W, H = 760, 280
    _, outer_rgb, mid_rgb, core_rgb = _tier_colors_for_count(count)

    # Background AI Cyber dark gradient
    bg = Image.new("RGBA", (W, H), (10, 8, 22, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(10 + 18 * (1 - t)),
            int(8 + 6 * t),
            int(28 + 26 * (1 - t)),
            255,
        ))

    # Ambient glow behind avatars and center flame
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 140, 20, W // 2 + 140, 240), fill=(*mid_rgb, 85))
    gd.ellipse((45, 35, 225, 215), fill=(*outer_rgb, 65))
    gd.ellipse((W - 225, 35, W - 45, 215), fill=(*outer_rgb, 65))
    glow = glow.filter(ImageFilter.GaussianBlur(32))
    bg = Image.alpha_composite(bg, glow)

    # Outer cyber frame
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=22, fill=(12, 10, 28, 175), outline=(*mid_rgb, 175), width=2)

    # Top badge
    top_txt = f"AETHERBOT STREAK  •  {tier_name}"
    tf = _load_pil_font(13, True)
    tb = ud.textbbox((0, 0), top_txt, font=tf)
    ud.text(((W - (tb[2] - tb[0])) // 2, 24), top_txt, font=tf, fill=(*core_rgb, 240))

    # Avatars (Left & Right)
    av_size = 116
    av1_x, av1_y = 74, 70
    av2_x, av2_y = W - 74 - av_size, 70
    av1 = _circle_avatar(av1_bytes, av_size, name1, mid_rgb)
    av2 = _circle_avatar(av2_bytes, av_size, name2, mid_rgb)
    ui.paste(av1, (av1_x, av1_y), av1)
    ui.paste(av2, (av2_x, av2_y), av2)

    # Usernames below avatars
    nf = _load_pil_font(17, True)
    n1 = name1[:15]
    n2 = name2[:15]
    b1 = ud.textbbox((0, 0), n1, font=nf)
    b2 = ud.textbbox((0, 0), n2, font=nf)
    ud.text((av1_x + (av_size - (b1[2] - b1[0])) // 2, 200), n1, font=nf, fill=(245, 245, 255, 255))
    ud.text((av2_x + (av_size - (b2[2] - b2[0])) // 2, 200), n2, font=nf, fill=(245, 245, 255, 255))

    # Center streak count & optional relation label
    day_txt = f"{count} HARI"
    df = _load_pil_font(28, True)
    db = ud.textbbox((0, 0), day_txt, font=df)
    ud.text(((W - (db[2] - db[0])) // 2, 184), day_txt, font=df, fill=(255, 255, 255, 255))

    if relation_label:
        rel_txt = f"• {relation_label.upper()} •"
        rf = _load_pil_font(14, True)
        rb = ud.textbbox((0, 0), rel_txt, font=rf)
        ud.text(((W - (rb[2] - rb[0])) // 2, 224), rel_txt, font=rf, fill=(*core_rgb, 250))

    static_img = Image.alpha_composite(bg, ui)

    # Animate 16 frames: energy connector beams + central burning flame + avatar ring pulse + embers
    FRAMES = 16
    frames: list[Image.Image] = []
    cx, cy_base = W // 2, 165

    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        sway1 = math.sin(ang) * 6
        sway2 = math.cos(ang * 2) * 4

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Energy lines connecting both avatars to center fire
        beam_alpha = int(120 + 105 * pulse)
        d.line([(av1_x + av_size + 6, av1_y + av_size // 2), (cx - 46, 122)], fill=(*mid_rgb, beam_alpha), width=3)
        d.line([(cx + 46, 122), (av2_x - 6, av2_y + av_size // 2)], fill=(*mid_rgb, beam_alpha), width=3)

        # Glowing rings around both avatars
        ring_w = 4
        d.ellipse((av1_x - 4, av1_y - 4, av1_x + av_size + 4, av1_y + av_size + 4), outline=(*mid_rgb, int(170 + 80 * pulse)), width=ring_w)
        d.ellipse((av2_x - 4, av2_y - 4, av2_x + av_size + 4, av2_y + av_size + 4), outline=(*mid_rgb, int(170 + 80 * pulse)), width=ring_w)

        # Animated Flame right in the center between the two photos
        outer_pts = [
            (cx + sway1 * 0.7, 58 - pulse * 6),
            (cx + 22 + sway2 * 0.4, 86),
            (cx + 38, 118),
            (cx + 34, 146),
            (cx + 18, 162),
            (cx, cy_base),
            (cx - 18, 162),
            (cx - 34, 146),
            (cx - 38, 118),
            (cx - 22 - sway2 * 0.4, 86),
        ]
        d.polygon(outer_pts, fill=(*outer_rgb, 245))

        mid_pts = [
            (cx + sway2 * 0.6, 76 - pulse * 4),
            (cx + 18 + sway1 * 0.3, 104),
            (cx + 26, 132),
            (cx + 14, 156),
            (cx, 160),
            (cx - 14, 156),
            (cx - 26, 132),
            (cx - 18 - sway1 * 0.3, 104),
        ]
        d.polygon(mid_pts, fill=(*mid_rgb, 255))

        core_pts = [
            (cx - sway1 * 0.4, 102),
            (cx + 12, 128),
            (cx + 9, 148),
            (cx, 154),
            (cx - 9, 148),
            (cx - 12, 128),
        ]
        d.polygon(core_pts, fill=(*core_rgb, 255))

        # Rising spark embers around center flame
        for bx_off, phase in [(-24, 0.0), (24, 1.8), (0, 3.4), (-14, 4.7)]:
            prog = (t + phase / (2 * math.pi)) % 1.0
            ey = int(105 - prog * 52)
            ex = int(cx + bx_off + math.sin(ang + phase) * 5)
            er = 3 if prog < 0.65 else 2
            ea = int(240 * (1.0 - prog))
            d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(*core_rgb, ea))

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=65,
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
