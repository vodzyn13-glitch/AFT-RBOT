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
    "aether_fire_frozen": ((35, 165, 225), (125, 228, 255), (238, 252, 255)),     # Beku (Ganti Hari Belum Nyala)
}


# Tier Emotikon Cincin Beranimasi (cincin termurah 'copper' 10rb memakai emot 💍 biasa)
RING_EMOJI_SPECS = {
    "jade": {
        "emoji_name": "aether_ring_jade",
        "fallback": "💚",
        "band": (90, 210, 145),
        "band_hi": (185, 250, 215),
        "gem": (35, 200, 130),
        "core": (220, 255, 235),
        "level": 1,
    },
    "rose": {
        "emoji_name": "aether_ring_rose",
        "fallback": "🌸",
        "band": (235, 165, 205),
        "band_hi": (255, 225, 240),
        "gem": (244, 114, 182),
        "core": (255, 240, 248),
        "level": 1,
    },
    "silver": {
        "emoji_name": "aether_ring_silver",
        "fallback": "💍",
        "band": (190, 205, 225),
        "band_hi": (240, 248, 255),
        "gem": (125, 211, 252),
        "core": (240, 252, 255),
        "level": 2,
    },
    "amethyst": {
        "emoji_name": "aether_ring_amethyst",
        "fallback": "🔮",
        "band": (175, 130, 235),
        "band_hi": (230, 200, 255),
        "gem": (185, 75, 255),
        "core": (245, 215, 255),
        "level": 1,
    },
    "obsidian": {
        "emoji_name": "aether_ring_obsidian",
        "fallback": "🖤",
        "band": (52, 54, 72),
        "band_hi": (125, 130, 165),
        "gem": (225, 45, 95),
        "core": (255, 175, 205),
        "level": 2,
    },
    "celestial": {
        "emoji_name": "aether_ring_celestial",
        "fallback": "✨",
        "band": (85, 175, 255),
        "band_hi": (205, 242, 255),
        "gem": (55, 215, 255),
        "core": (245, 255, 255),
        "level": 3,
    },
    "eternal": {
        "emoji_name": "aether_ring_eternal",
        "fallback": "👑",
        "band": (235, 180, 45),
        "band_hi": (255, 240, 155),
        "gem": (135, 235, 255),
        "core": (255, 255, 255),
        "level": 4,
    },
    "mythic": {
        "emoji_name": "aether_ring_mythic",
        "fallback": "💎",
        "band": (145, 225, 255),
        "band_hi": (235, 250, 255),
        "gem": (232, 121, 249),
        "core": (255, 255, 255),
        "level": 4,
    },
}


def render_ring_emoji_gif(ring_key: str) -> bytes:
    """Render animasi GIF emotikon cincin transparan 128x128 px (< 35 KB) dengan efek mewah bertingkat."""
    spec = RING_EMOJI_SPECS[ring_key]
    band = spec["band"]
    band_hi = spec["band_hi"]
    gem = spec["gem"]
    core = spec["core"]
    lvl = spec["level"]

    size = 128
    frames_count = 14
    frames: list[Image.Image] = []

    for f in range(frames_count):
        t = f / frames_count
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        cx, cy = 64, 74

        if lvl >= 2:
            r_aura = 46 + int(3 * pulse)
            d.ellipse((cx - r_aura, cy - r_aura, cx + r_aura, cy + r_aura), outline=(*gem, int(90 + 90 * pulse)), width=2 if lvl < 4 else 3)

        if lvl >= 3:
            deg = (t * 360) % 360
            arc_col = band_hi if lvl == 4 else gem
            for off in (0, 120, 240):
                d.arc((12, 16, 116, 120), start=(deg + off) % 360, end=(deg + off + 55) % 360, fill=(*arc_col, 220), width=3)

        d.ellipse((24, 34, 104, 114), outline=(*band, 255), width=13)
        d.ellipse((27, 37, 101, 111), outline=(*band_hi, int(185 + 60 * pulse)), width=4)

        hx = int(cx + math.cos(ang) * 35)
        hy = int(cy + math.sin(ang) * 35)
        d.ellipse((hx - 5, hy - 5, hx + 5, hy + 5), fill=(*core, 225))

        gy = 30
        if lvl == 1:
            pts = [(cx, gy - 16), (cx + 15, gy - 5), (cx + 10, gy + 12), (cx - 10, gy + 12), (cx - 15, gy - 5)]
            d.polygon(pts, fill=(*gem, 255), outline=(*core, 230))
            d.polygon([(cx, gy - 10), (cx + 7, gy), (cx, gy + 7), (cx - 7, gy)], fill=(*core, int(180 + 70 * pulse)))
        elif lvl == 2:
            d.polygon([(cx - 18, gy + 2), (cx - 11, gy - 8), (cx - 4, gy + 2), (cx - 11, gy + 10)], fill=(*gem, 240))
            d.polygon([(cx + 18, gy + 2), (cx + 11, gy - 8), (cx + 4, gy + 2), (cx + 11, gy + 10)], fill=(*gem, 240))
            d.polygon([(cx, gy - 16), (cx + 12, gy), (cx, gy + 14), (cx - 12, gy)], fill=(*gem, 255), outline=(*core, 240))
            d.ellipse((cx - 5, gy - 5, cx + 5, gy + 5), fill=(*core, int(200 + 55 * pulse)))
        elif lvl == 3:
            d.polygon([(cx, gy - 18), (cx + 16, gy - 2), (cx + 10, gy + 14), (cx - 10, gy + 14), (cx - 16, gy - 2)], fill=(*gem, 255), outline=(*core, 245))
            d.polygon([(cx, gy - 12), (cx + 7, gy), (cx, gy + 10), (cx - 7, gy)], fill=(*core, 250))
        else:
            crown = [(cx - 24, gy + 8), (cx - 20, gy - 10), (cx - 9, gy), (cx, gy - 18), (cx + 9, gy), (cx + 20, gy - 10), (cx + 24, gy + 8)]
            d.polygon(crown, fill=(*band_hi, 255), outline=(255, 255, 235, 255))
            d.polygon([(cx, gy - 6), (cx + 10, gy + 6), (cx, gy + 18), (cx - 10, gy + 6)], fill=(*gem, 255), outline=(*core, 255))
            d.ellipse((cx - 4, gy + 2, cx + 4, gy + 10), fill=(*core, 255))

        spark_coords = [(cx + 22, 22, 0.0)]
        if lvl >= 2:
            spark_coords.append((cx - 24, 24, 1.8))
        if lvl >= 3:
            spark_coords.extend([(22, 74, 3.1), (106, 74, 4.7)])
        if lvl >= 4:
            spark_coords.extend([(30, 34, 0.9), (98, 34, 2.5), (64, 114, 4.0)])

        for sx, sy, ph in spark_coords:
            sp = 4 + int((4 + lvl) * (0.5 + 0.5 * math.sin(ang * 2 + ph)))
            scol = (255, 245, 165) if lvl == 4 else core
            d.polygon(
                [(sx, sy - sp), (sx + 2, sy - 2), (sx + sp, sy), (sx + 2, sy + 2), (sx, sy + sp), (sx - 2, sy + 2), (sx - sp, sy), (sx - 2, sy - 2)],
                fill=(*scol, 240),
            )

        soft = img.filter(ImageFilter.GaussianBlur(radius=0.5))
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

STOCK_EMOJI_SPECS = {
    "up": {"emoji_name": "aether_stock_up", "fallback": "📈"},
    "down": {"emoji_name": "aether_stock_down", "fallback": "📉"},
    "flat": {"emoji_name": "aether_stock_flat", "fallback": "➖"},
}

FISH_ROD_EMOJI_SPECS = {
    "basic": {"emoji_name": "aether_rod_basic", "fallback": "🪵"},
    "carbon": {"emoji_name": "aether_rod_carbon", "fallback": "🎣"},
    "pro": {"emoji_name": "aether_rod_pro", "fallback": "⚡"},
    "mythic": {"emoji_name": "aether_rod_mythic", "fallback": "👑"},
    "celestial": {"emoji_name": "aether_rod_celestial", "fallback": "🌌"},
    "quantum": {"emoji_name": "aether_rod_quantum", "fallback": "🔱"},
    "sovereign": {"emoji_name": "aether_rod_sovereign", "fallback": "💎"},
}

FISH_TIER_EMOJI_SPECS = {
    "trash": {"emoji_name": "aether_fish_trash", "fallback": "🥾"},
    "common": {"emoji_name": "aether_fish_common", "fallback": "🐟"},
    "uncommon": {"emoji_name": "aether_fish_uncommon", "fallback": "💠"},
    "rare": {"emoji_name": "aether_fish_rare", "fallback": "🦈"},
    "epic": {"emoji_name": "aether_fish_epic", "fallback": "🐋"},
    "mythic": {"emoji_name": "aether_fish_mythic", "fallback": "💎"},
    "legendary": {"emoji_name": "aether_fish_legendary", "fallback": "🌠"},
}

FISH_SPECIES_EMOJI_SPECS = {
    # Trash
    "old_boot": {"emoji_name": "aether_sp_old_boot", "fallback": "🥾"},
    "rusty_can": {"emoji_name": "aether_sp_rusty_can", "fallback": "🥫"},
    "seaweed": {"emoji_name": "aether_sp_seaweed", "fallback": "🌿"},
    # Common
    "cyber_catfish": {"emoji_name": "aether_sp_catfish", "fallback": "🐟"},
    "silver_shrimp": {"emoji_name": "aether_sp_shrimp", "fallback": "🦐"},
    "neon_koi": {"emoji_name": "aether_sp_koi", "fallback": "🐠"},
    "pearl_clam": {"emoji_name": "aether_sp_clam", "fallback": "🦪"},
    "crystal_crab": {"emoji_name": "aether_sp_crab", "fallback": "🦀"},
    # Uncommon
    "purple_puffer": {"emoji_name": "aether_sp_puffer", "fallback": "🐡"},
    "electric_eel": {"emoji_name": "aether_sp_eel", "fallback": "⚡"},
    "coral_seahorse": {"emoji_name": "aether_sp_seahorse", "fallback": "🐴"},
    "plasma_squid": {"emoji_name": "aether_sp_squid", "fallback": "🦑"},
    "blue_lobster": {"emoji_name": "aether_sp_lobster", "fallback": "🦞"},
    # Rare
    "cyber_shark": {"emoji_name": "aether_sp_shark", "fallback": "🦈"},
    "emerald_turtle": {"emoji_name": "aether_sp_turtle", "fallback": "🐢"},
    "prism_dolphin": {"emoji_name": "aether_sp_dolphin", "fallback": "🐬"},
    "thunder_ray": {"emoji_name": "aether_sp_ray", "fallback": "🐟"},
    "amethyst_octo": {"emoji_name": "aether_sp_octo", "fallback": "🐙"},
    # Epic
    "star_whale": {"emoji_name": "aether_sp_whale", "fallback": "🐋"},
    "lava_angler": {"emoji_name": "aether_sp_angler", "fallback": "🏮"},
    "frost_narwhal": {"emoji_name": "aether_sp_narwhal", "fallback": "🦄"},
    "sea_dragon": {"emoji_name": "aether_sp_dragon", "fallback": "🐉"},
    "crimson_hydra": {"emoji_name": "aether_sp_hydra", "fallback": "🐍"},
    # Mythic
    "poseidon_crown": {"emoji_name": "aether_sp_crown", "fallback": "👑"},
    "abyss_leviathan": {"emoji_name": "aether_sp_leviathan", "fallback": "🌊"},
    "void_pearl": {"emoji_name": "aether_sp_pearl", "fallback": "💎"},
    "golden_kraken": {"emoji_name": "aether_sp_kraken", "fallback": "🐙"},
    "celestial_phoenix_fish": {"emoji_name": "aether_sp_phoenix_koi", "fallback": "🔥"},
    # Legendary (6)
    "aether_god_whale": {"emoji_name": "aether_sp_god_whale", "fallback": "🐳"},
    "neptune_serpent": {"emoji_name": "aether_sp_neptune_serp", "fallback": "🐍"},
    "chronos_dragon": {"emoji_name": "aether_sp_chronos_dragon", "fallback": "🐲"},
    "eclipse_megalodon": {"emoji_name": "aether_sp_eclipse_mega", "fallback": "🦈"},
    "eternal_world_koi": {"emoji_name": "aether_sp_eternal_koi", "fallback": "✨"},
    "aether_core_phoenix": {"emoji_name": "aether_sp_core_phoenix", "fallback": "🦅"},
}

STREAK_EMOJI_CACHE: dict[str, str] = {}
_SYNC_ATTEMPTED = False


def render_fire_emoji_gif(outer_rgb: tuple[int, int, int], mid_rgb: tuple[int, int, int], core_rgb: tuple[int, int, int]) -> bytes:
    """Render animasi GIF emotikon api cyber-crystal futuristik transparan 128x128 px."""
    size = 128
    frames_count = 14
    frames: list[Image.Image] = []

    for f in range(frames_count):
        t = f / frames_count
        ang = 2 * math.pi * t
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        sway1 = math.sin(ang) * 5.5
        sway2 = math.cos(ang * 2) * 4.0
        pulse = 0.5 + 0.5 * math.sin(ang)
        _draw_flame(draw, 64, 114, 0.94, outer_rgb, mid_rgb, core_rgb, sway1, sway2, pulse, side_licks=True, phase_ang=ang)

        soft = img.filter(ImageFilter.GaussianBlur(radius=0.5))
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


def _draw_snowflake_star(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, col: tuple[int, int, int], alpha: int = 230):
    c = (*col, alpha)
    d.line([(cx - r, cy), (cx + r, cy)], fill=c, width=1)
    d.line([(cx, cy - r), (cx, cy + r)], fill=c, width=1)
    dr = max(1, int(r * 0.7))
    d.line([(cx - dr, cy - dr), (cx + dr, cy + dr)], fill=c, width=1)
    d.line([(cx - dr, cy + dr), (cx + dr, cy - dr)], fill=c, width=1)


def render_frozen_fire_emoji_gif() -> bytes:
    """Render animasi GIF emotikon api es/beku cyber-crystal transparan 128x128 px."""
    size = 128
    frames_count = 14
    frames: list[Image.Image] = []

    for f in range(frames_count):
        t = f / frames_count
        ang = 2 * math.pi * t
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        sway1 = math.sin(ang) * 3.0
        pulse = 0.5 + 0.5 * math.sin(ang * 2)
        _draw_frozen_flame(draw, 64, 114, 0.94, sway1, pulse, phase_ang=ang)

        soft = img.filter(ImageFilter.GaussianBlur(radius=0.45))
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
        duration=70,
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
    if _SYNC_ATTEMPTED and not force and len(STREAK_EMOJI_CACHE) >= len(FIRE_EMOJI_SPECS) + len(RING_EMOJI_SPECS) + len(STOCK_EMOJI_SPECS) + len(FISH_ROD_EMOJI_SPECS) + len(FISH_TIER_EMOJI_SPECS) + len(FISH_SPECIES_EMOJI_SPECS):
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
            gif_bytes = render_frozen_fire_emoji_gif() if name == "aether_fire_frozen" else render_fire_emoji_gif(*colors)
            eid, animated = await _create_app_emoji(bot, name, gif_bytes)
            STREAK_EMOJI_CACHE[name] = f"<{'a' if animated else ''}:{name}:{eid}>"
            logger.info("Uploaded animated streak emoji: %s (id=%s)", name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated streak emoji %s: %s", name, err)

    for r_key, r_spec in RING_EMOJI_SPECS.items():
        r_name = r_spec["emoji_name"]
        if r_name in existing:
            eid, animated = existing[r_name]
            STREAK_EMOJI_CACHE[r_name] = f"<{'a' if animated else ''}:{r_name}:{eid}>"
            continue
        try:
            gif_bytes = render_ring_emoji_gif(r_key)
            eid, animated = await _create_app_emoji(bot, r_name, gif_bytes)
            STREAK_EMOJI_CACHE[r_name] = f"<{'a' if animated else ''}:{r_name}:{eid}>"
            logger.info("Uploaded animated ring emoji: %s (id=%s)", r_name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated ring emoji %s: %s", r_name, err)

    for s_key, s_spec in STOCK_EMOJI_SPECS.items():
        s_name = s_spec["emoji_name"]
        if s_name in existing:
            eid, animated = existing[s_name]
            STREAK_EMOJI_CACHE[s_name] = f"<{'a' if animated else ''}:{s_name}:{eid}>"
            continue
        try:
            gif_bytes = render_stock_emoji_gif(s_key)
            eid, animated = await _create_app_emoji(bot, s_name, gif_bytes)
            STREAK_EMOJI_CACHE[s_name] = f"<{'a' if animated else ''}:{s_name}:{eid}>"
            logger.info("Uploaded animated stock emoji: %s (id=%s)", s_name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated stock emoji %s: %s", s_name, err)

    for fr_key, fr_spec in FISH_ROD_EMOJI_SPECS.items():
        fr_name = fr_spec["emoji_name"]
        if fr_name in existing:
            eid, animated = existing[fr_name]
            STREAK_EMOJI_CACHE[fr_name] = f"<{'a' if animated else ''}:{fr_name}:{eid}>"
            continue
        try:
            gif_bytes = render_fish_rod_emoji_gif(fr_key)
            eid, animated = await _create_app_emoji(bot, fr_name, gif_bytes)
            STREAK_EMOJI_CACHE[fr_name] = f"<{'a' if animated else ''}:{fr_name}:{eid}>"
            logger.info("Uploaded animated fish rod emoji: %s (id=%s)", fr_name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated fish rod emoji %s: %s", fr_name, err)

    for ft_key, ft_spec in FISH_TIER_EMOJI_SPECS.items():
        ft_name = ft_spec["emoji_name"]
        if ft_name in existing:
            eid, animated = existing[ft_name]
            STREAK_EMOJI_CACHE[ft_name] = f"<{'a' if animated else ''}:{ft_name}:{eid}>"
            continue
        try:
            gif_bytes = render_fish_tier_emoji_gif(ft_key)
            eid, animated = await _create_app_emoji(bot, ft_name, gif_bytes)
            STREAK_EMOJI_CACHE[ft_name] = f"<{'a' if animated else ''}:{ft_name}:{eid}>"
            logger.info("Uploaded animated fish tier emoji: %s (id=%s)", ft_name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated fish tier emoji %s: %s", ft_name, err)

    for sp_key, sp_spec in FISH_SPECIES_EMOJI_SPECS.items():
        sp_name = sp_spec["emoji_name"]
        if sp_name in existing:
            eid, animated = existing[sp_name]
            STREAK_EMOJI_CACHE[sp_name] = f"<{'a' if animated else ''}:{sp_name}:{eid}>"
            continue
        try:
            gif_bytes = render_fish_species_emoji_gif(sp_key)
            eid, animated = await _create_app_emoji(bot, sp_name, gif_bytes)
            STREAK_EMOJI_CACHE[sp_name] = f"<{'a' if animated else ''}:{sp_name}:{eid}>"
            logger.info("Uploaded animated fish species emoji: %s (id=%s)", sp_name, eid)
        except Exception as err:
            logger.warning("Gagal upload animated fish species emoji %s: %s", sp_name, err)

    return STREAK_EMOJI_CACHE


def get_fish_species_emoji(species_key: str, rarity: str = "common", fallback: str = "🐟") -> str:
    spec = FISH_SPECIES_EMOJI_SPECS.get(species_key)
    if spec and spec["emoji_name"] in STREAK_EMOJI_CACHE:
        return STREAK_EMOJI_CACHE[spec["emoji_name"]]
    return get_fish_rarity_emoji(rarity, spec["fallback"] if spec else fallback)


def get_fish_rod_emoji(rod_key: str, fallback: str = "🎣") -> str:
    spec = FISH_ROD_EMOJI_SPECS.get(rod_key)
    if not spec:
        return fallback
    return STREAK_EMOJI_CACHE.get(spec["emoji_name"], spec["fallback"])


def get_fish_rarity_emoji(rarity: str, fallback: str = "🐟") -> str:
    spec = FISH_TIER_EMOJI_SPECS.get(rarity)
    if not spec:
        return fallback
    return STREAK_EMOJI_CACHE.get(spec["emoji_name"], spec["fallback"])


def get_stock_trend_emoji(direction: str) -> str:
    spec = STOCK_EMOJI_SPECS.get(direction, STOCK_EMOJI_SPECS["flat"])
    return STREAK_EMOJI_CACHE.get(spec["emoji_name"], spec["fallback"])


def get_streak_emoji(key: str, fallback: str) -> str:
    """Ambil string emotikon animasi Discord (<a:name:id>) jika sudah tersinkron, atau fallback."""
    return STREAK_EMOJI_CACHE.get(key, fallback)


def get_ring_emoji(ring_key: str, fallback: str = "💍") -> str:
    """Cincin paling murah ('silver') memakai emot biasa tanpa efek; tier lain memakai emot sistem beranimasi."""
    spec = RING_EMOJI_SPECS.get(ring_key)
    if not spec:
        return fallback
    return STREAK_EMOJI_CACHE.get(spec["emoji_name"], spec["fallback"])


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


def _draw_diamond_shard(d: ImageDraw.ImageDraw, cx: int, cy: int, rx: int, ry: int, col: tuple[int, int, int], hi: tuple[int, int, int], alpha: int = 235):
    pts = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    d.polygon(pts, fill=(*col, alpha), outline=(*hi, min(255, alpha + 20)))
    d.polygon([(cx, cy - ry), (cx + rx, cy), (cx, cy)], fill=(*hi, min(255, alpha)))


def _draw_flame(
    d: ImageDraw.ImageDraw,
    cx: int,
    cy_base: int,
    scale: float,
    outer_rgb,
    mid_rgb,
    core_rgb,
    sway1: float,
    sway2: float,
    pulse: float,
    side_licks: bool = False,
    phase_ang: float = 0.0,
):
    s = scale
    # 1. Holographic energy pedestal underneath
    for rx, ry, col, w, al in [
        (46 * s, 12 * s, outer_rgb, 2, 165),
        (34 * s, 8 * s, mid_rgb, 2, 215),
        (20 * s, 5 * s, core_rgb, 2, 235),
    ]:
        d.ellipse([cx - rx, cy_base - ry + 2 * s, cx + rx, cy_base + ry + 2 * s], outline=(*col, al), width=max(1, int(w)))
    d.ellipse([cx - 28 * s, cy_base - 6 * s, cx + 28 * s, cy_base + 7 * s], fill=(*mid_rgb, 75))

    # 2. Back orbital energy arc
    d.arc([cx - 52 * s, cy_base - 68 * s, cx + 52 * s, cy_base - 14 * s], 185, 355, fill=(*mid_rgb, 145), width=max(1, int(2.5 * s)))

    # 3. Sharp multi-faceted cyber-crystal flame petals
    outer_pts = [
        (cx + sway1 * 0.7 * s, cy_base - int(106 * s) - pulse * 5 * s),
        (cx + int(22 * s) + sway2 * 0.4 * s, cy_base - int(72 * s)),
        (cx + int(40 * s), cy_base - int(42 * s)),
        (cx + int(30 * s), cy_base - int(12 * s)),
        (cx, cy_base - int(2 * s)),
        (cx - int(30 * s), cy_base - int(12 * s)),
        (cx - int(40 * s), cy_base - int(42 * s)),
        (cx - int(22 * s) - sway2 * 0.4 * s, cy_base - int(72 * s)),
    ]
    d.polygon(outer_pts, fill=(*outer_rgb, 245), outline=(*mid_rgb, 220))

    # Side crystal flame blades
    d.polygon([
        (cx - int(46 * s) - sway2 * 0.4, cy_base - int(60 * s)),
        (cx - int(24 * s), cy_base - int(38 * s)),
        (cx - int(28 * s), cy_base - int(10 * s)),
        (cx - int(44 * s), cy_base - int(26 * s)),
    ], fill=(*outer_rgb, 220), outline=(*core_rgb, 150))
    d.polygon([
        (cx + int(46 * s) + sway1 * 0.4, cy_base - int(62 * s)),
        (cx + int(44 * s), cy_base - int(26 * s)),
        (cx + int(28 * s), cy_base - int(10 * s)),
        (cx + int(24 * s), cy_base - int(38 * s)),
    ], fill=(*mid_rgb, 225), outline=(*core_rgb, 160))

    # Mid faceted layer + left/right specular facet lines
    mid_pts = [
        (cx + sway2 * 0.55 * s, cy_base - int(88 * s) - pulse * 3 * s),
        (cx + int(18 * s) + sway1 * 0.25 * s, cy_base - int(54 * s)),
        (cx + int(24 * s), cy_base - int(24 * s)),
        (cx, cy_base - int(4 * s)),
        (cx - int(24 * s), cy_base - int(24 * s)),
        (cx - int(18 * s) - sway1 * 0.25 * s, cy_base - int(54 * s)),
    ]
    d.polygon(mid_pts, fill=(*mid_rgb, 250))
    # Faceted crystal ridge line
    d.polygon([
        (cx + sway2 * 0.55 * s, cy_base - int(88 * s) - pulse * 3 * s),
        (cx + int(18 * s) + sway1 * 0.25 * s, cy_base - int(54 * s)),
        (cx, cy_base - int(4 * s)),
    ], fill=(*core_rgb, 90))

    # White-hot faceted core
    core_pts = [
        (cx - sway1 * 0.3 * s, cy_base - int(60 * s)),
        (cx + int(13 * s), cy_base - int(36 * s)),
        (cx + int(9 * s), cy_base - int(14 * s)),
        (cx, cy_base - int(6 * s)),
        (cx - int(9 * s), cy_base - int(14 * s)),
        (cx - int(13 * s), cy_base - int(36 * s)),
    ]
    d.polygon(core_pts, fill=(*core_rgb, 255))

    # 4. Front swirling orbital energy rings
    d.arc([cx - 52 * s, cy_base - 68 * s, cx + 52 * s, cy_base - 14 * s], 5, 175, fill=(*core_rgb, 225), width=max(1, int(2.5 * s)))
    d.arc([cx - 46 * s, cy_base - 52 * s, cx + 46 * s, cy_base - 4 * s], 10, 170, fill=(*mid_rgb, 185), width=max(1, int(1.8 * s)))

    # 5. Floating crystal shards & starlight sparks
    for ox, oy, ph, rx, ry in [(-38, -78, 0.0, 4, 8), (40, -72, 2.1, 4, 8), (-46, -24, 1.1, 5, 9), (46, -28, 3.6, 5, 9)]:
        bob = math.sin(phase_ang + ph) * 4 * s
        _draw_diamond_shard(d, int(cx + ox * s), int(cy_base + oy * s + bob), max(2, int(rx * s)), max(4, int(ry * s)), mid_rgb, core_rgb, 225)
    for ox, oy, ph in [(-24, -96, 0.4), (26, -92, 2.5), (0, -112, 1.3)]:
        sp_a = int(160 + 95 * (0.5 + 0.5 * math.sin(phase_ang * 2 + ph)))
        sx, sy = int(cx + ox * s), int(cy_base + oy * s)
        d.line([(sx - int(4 * s), sy), (sx + int(4 * s), sy)], fill=(*core_rgb, sp_a), width=1)
        d.line([(sx, sy - int(4 * s)), (sx, sy + int(4 * s))], fill=(*core_rgb, sp_a), width=1)


def _draw_frozen_flame(
    d: ImageDraw.ImageDraw,
    cx: int,
    cy_base: int,
    scale: float,
    sway1: float,
    pulse: float,
    phase_ang: float = 0.0,
):
    outer_rgb, mid_rgb, core_rgb = FIRE_EMOJI_SPECS["aether_fire_frozen"]
    s = scale
    shimmer = sway1 * 0.25 * s

    # Ice holographic pedestal
    for rx, ry, col, al in [(46 * s, 12 * s, outer_rgb, 185), (34 * s, 8 * s, mid_rgb, 225), (20 * s, 5 * s, core_rgb, 240)]:
        d.ellipse([cx - rx, cy_base - ry + 2 * s, cx + rx, cy_base + ry + 2 * s], outline=(*col, al), width=max(1, int(2 * s)))
    d.ellipse([cx - 30 * s, cy_base - 6 * s, cx + 30 * s, cy_base + 7 * s], fill=(*mid_rgb, 70))

    # Jagged frozen ice crystal flame
    outer_pts = [
        (cx + shimmer, cy_base - int(104 * s)),
        (cx + int(22 * s), cy_base - int(70 * s)),
        (cx + int(40 * s), cy_base - int(40 * s)),
        (cx + int(30 * s), cy_base - int(12 * s)),
        (cx, cy_base - int(2 * s)),
        (cx - int(30 * s), cy_base - int(12 * s)),
        (cx - int(40 * s), cy_base - int(40 * s)),
        (cx - int(22 * s), cy_base - int(70 * s)),
    ]
    d.polygon(outer_pts, fill=(*outer_rgb, 240), outline=(*core_rgb, 210))

    # Side ice crystal spikes
    d.polygon([(cx - int(48 * s), cy_base - int(58 * s)), (cx - int(24 * s), cy_base - int(36 * s)), (cx - int(30 * s), cy_base - int(10 * s)), (cx - int(46 * s), cy_base - int(24 * s))], fill=(*mid_rgb, 225), outline=(*core_rgb, 200))
    d.polygon([(cx + int(48 * s), cy_base - int(58 * s)), (cx + int(46 * s), cy_base - int(24 * s)), (cx + int(30 * s), cy_base - int(10 * s)), (cx + int(24 * s), cy_base - int(36 * s))], fill=(*mid_rgb, 225), outline=(*core_rgb, 200))

    mid_pts = [
        (cx - shimmer * 0.4, cy_base - int(84 * s)),
        (cx + int(17 * s), cy_base - int(52 * s)),
        (cx + int(23 * s), cy_base - int(24 * s)),
        (cx, cy_base - int(4 * s)),
        (cx - int(23 * s), cy_base - int(24 * s)),
        (cx - int(17 * s), cy_base - int(52 * s)),
    ]
    d.polygon(mid_pts, fill=(*mid_rgb, 248))
    core_pts = [
        (cx, cy_base - int(60 * s)),
        (cx + int(12 * s), cy_base - int(36 * s)),
        (cx + int(9 * s), cy_base - int(14 * s)),
        (cx, cy_base - int(6 * s)),
        (cx - int(9 * s), cy_base - int(14 * s)),
        (cx - int(12 * s), cy_base - int(36 * s)),
    ]
    d.polygon(core_pts, fill=(*core_rgb, int(215 + 40 * pulse)))

    # Frost energy ring & floating ice shards + snowflakes
    d.arc([cx - 50 * s, cy_base - 64 * s, cx + 50 * s, cy_base - 12 * s], 8, 172, fill=(*core_rgb, 220), width=max(1, int(2 * s)))
    for ox, oy, ph in [(-38, -78, 0.0), (40, -76, 2.2)]:
        bob = math.sin(phase_ang + ph) * 3 * s
        _draw_diamond_shard(d, int(cx + ox * s), int(cy_base + oy * s + bob), max(2, int(4 * s)), max(4, int(8 * s)), mid_rgb, core_rgb, 230)
    for ox, oy in [(-34, -96), (34, -92)]:
        _draw_snowflake_star(d, int(cx + ox * s), int(cy_base + oy * s), max(2, int(4 * s)), (240, 252, 255), 220)


def _compact_num(val: int) -> str:
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}K"
    return str(val)


def render_streak_card_gif_sync(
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
    """Kartu profil streak dengan upgrade otomatis + info Tanggal Dibuat, Interaksi, Level & AETH Cash."""
    W, H = 760, 344
    if is_frozen:
        outer_rgb, mid_rgb, core_rgb = FIRE_EMOJI_SPECS["aether_fire_frozen"]
    else:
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

    # Frost icicles along top frame when frozen
    if is_frozen:
        for ix in range(36, W - 36, 34):
            ih = 10 + ((ix * 7) % 12)
            ud.polygon([(ix - 5, 13), (ix + 5, 13), (ix, 13 + ih)], fill=(185, 240, 255, 175))

    # Top header pill
    top_txt = f"AETHERBOT  •  ❄ BEKU ({tier_name})" if is_frozen else f"AETHERBOT  •  {tier_name}"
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

    if is_frozen:
        rel_txt = f"❄ {relation_label.upper()} • BEKU ❄" if relation_label else "❄ BEKU • CHAT UNTUK CAIRKAN ❄"
        rf = _load_pil_font(12, True)
        rb = ud.textbbox((0, 0), rel_txt, font=rf)
        rw = rb[2] - rb[0]
        ud.rounded_rectangle(((W - rw) // 2 - 14, 232, (W + rw) // 2 + 14, 256), radius=10, fill=(35, 145, 210, 95), outline=(185, 245, 255, 235), width=1)
        ud.text(((W - rw) // 2, 237), rel_txt, font=rf, fill=(225, 250, 255, 255))
    elif relation_label:
        rel_txt = f"✦ {relation_label.upper()} ✦"
        rf = _load_pil_font(13, True)
        rb = ud.textbbox((0, 0), rel_txt, font=rf)
        rw = rb[2] - rb[0]
        ud.rounded_rectangle(((W - rw) // 2 - 14, 232, (W + rw) // 2 + 14, 256), radius=10, fill=(*outer_rgb, 80), outline=(*core_rgb, 220), width=1)
        ud.text(((W - rw) // 2, 237), rel_txt, font=rf, fill=(*core_rgb, 255))
    else:
        sub_txt = "TERBUKA HARI KE-3" if count < 3 else "PILIH STATUS (!streak)"
        sf = _load_pil_font(11, True)
        sb = ud.textbbox((0, 0), sub_txt, font=sf)
        ud.text(((W - (sb[2] - sb[0])) // 2, 238), sub_txt, font=sf, fill=(*core_rgb, 185))

    # Bottom 4-column info bar (Dibuat, Interaksi, Level, AETH Cash)
    bar_y1, bar_y2 = 274, 322
    stat_items = [
        ("DIBUAT", created_str),
        ("INTERAKSI", f"{interactions:,} Chat"),
        ("LEVEL", f"Lv.{lv1}  ×  Lv.{lv2}"),
        ("AETH CASH", f"{_compact_num(cash1)}  ×  {_compact_num(cash2)}"),
    ]
    box_w = 166
    gap = 12
    start_x = (W - (box_w * 4 + gap * 3)) // 2
    lbl_f = _load_pil_font(10, True)
    val_f = _load_pil_font(13, True)
    for bi, (s_lbl, s_val) in enumerate(stat_items):
        bx1 = start_x + bi * (box_w + gap)
        bx2 = bx1 + box_w
        ud.rounded_rectangle((bx1, bar_y1, bx2, bar_y2), radius=10, fill=(16, 14, 36, 225), outline=(*mid_rgb, 115), width=1)
        lb = ud.textbbox((0, 0), s_lbl, font=lbl_f)
        vb = ud.textbbox((0, 0), s_val, font=val_f)
        ud.text((bx1 + (box_w - (lb[2] - lb[0])) // 2, bar_y1 + 7), s_lbl, font=lbl_f, fill=(165, 175, 200, 230))
        ud.text((bx1 + (box_w - (vb[2] - vb[0])) // 2, bar_y1 + 23), s_val, font=val_f, fill=(255, 255, 255, 255))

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

        # Center Flame (Frozen Ice Flame vs Active Tier Flame)
        f_scale = 0.96 + min(0.24, tier_lvl * 0.032)
        if is_frozen:
            _draw_frozen_flame(d, cx, 170, f_scale, sway1, pulse)
        else:
            _draw_flame(d, cx, 170, f_scale, outer_rgb, mid_rgb, core_rgb, sway1, sway2, pulse, side_licks=(tier_lvl >= 3))

        # Star Flares for Tier 5+
        if tier_lvl >= 5:
            for sx, sy, ph in [(cx - 58, 76, 0.0), (cx + 58, 76, 2.1), (cx - 50, 164, 4.0), (cx + 50, 164, 1.2)]:
                sp_sz = int(4 + 5 * (0.5 + 0.5 * math.sin(ang * 2 + ph)))
                scol = gold_rgb if tier_lvl == 7 else (255, 255, 255)
                d.polygon([(sx, sy - sp_sz), (sx + 2, sy - 2), (sx + sp_sz, sy), (sx + 2, sy + 2), (sx, sy + sp_sz), (sx - 2, sy + 2), (sx - sp_sz, sy), (sx - 2, sy - 2)], fill=(*scol, 235))

        # Rising spark embers OR falling snowflakes when frozen
        if is_frozen:
            for si in range(16):
                prog = (t + (si * 0.17)) % 1.0
                sx_base = 34 + ((si * 47) % (W - 68))
                sx_cur = int(sx_base + math.sin(ang + si) * 7)
                sy_cur = int(22 + prog * (H - 50))
                sa = int(215 * (1.0 - abs(prog - 0.5) * 1.3))
                _draw_snowflake_star(d, sx_cur, sy_cur, 3 if si % 2 == 0 else 4, (225, 250, 255), max(60, sa))
        else:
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
    created_str: str = "-",
    interactions: int = 0,
    lv1: int = 1,
    lv2: int = 1,
    cash1: int = 0,
    cash2: int = 0,
    is_frozen: bool = False,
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
        created_str,
        interactions,
        lv1,
        lv2,
        cash1,
        cash2,
        is_frozen,
    )
    return discord.File(buf, filename="streak_card.gif")


def _find_topstreak_template() -> str | None:
    import os
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for cand in (
        os.path.join(base_dir, "assets", "topstreak_template.png"),
        os.path.join(base_dir, "topstreak_template.png"),
        "assets/topstreak_template.png",
        "topstreak_template.png",
    ):
        if os.path.isfile(cand):
            return cand
    return None


def _draw_topstreak_flame(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float = 1.0, pulse: float = 1.0):
    outer = [
        (cx, cy - (12 + 1.5 * pulse) * s), (cx + 6 * s, cy - 4 * s), (cx + 9 * s, cy + 3 * s),
        (cx + 6 * s, cy + 10 * s), (cx, cy + 12 * s), (cx - 6 * s, cy + 10 * s),
        (cx - 9 * s, cy + 3 * s), (cx - 6 * s, cy - 4 * s),
    ]
    inner = [
        (cx, cy - 5 * s), (cx + 4 * s, cy + 1 * s), (cx + 4 * s, cy + 8 * s),
        (cx, cy + 10 * s), (cx - 4 * s, cy + 8 * s), (cx - 4 * s, cy + 1 * s),
    ]
    draw.polygon(outer, fill=(255, int(115 + 30 * pulse), 22, 255))
    draw.polygon(inner, fill=(255, int(215 + 25 * pulse), 95, 255))


def _render_streak_podium_from_template(
    tpl_path: str,
    title: str,
    subtitle: str,
    podium_entries: list[dict],
    list_entries: list[dict],
    highest_count: int = 0,
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR PAIR",
) -> io.BytesIO:
    W, H = 1280, 720
    tpl = Image.open(tpl_path).convert("RGBA")
    if tpl.size != (W, H):
        tpl = tpl.resize((W, H), Image.Resampling.LANCZOS)

    static_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(static_layer)

    f_name_1 = _load_pil_font(17, True)
    f_name_23 = _load_pil_font(15, True)
    f_cnt_1 = _load_pil_font(20, True)
    f_cnt_23 = _load_pil_font(17, True)
    f_chat_1 = _load_pil_font(13, True)
    f_chat_23 = _load_pil_font(12, True)
    f_stat_val = _load_pil_font(22, True)
    f_stat_lbl = _load_pil_font(11, True)
    f_rank = _load_pil_font(15, True)
    f_row_name = _load_pil_font(17, True)
    f_row_val = _load_pil_font(18, True)

    def _paste_av(av_bytes: bytes | None, name: str, cx: int, cy: int, r: int, border_col: tuple[int, int, int, int]):
        d_sz = r * 2
        if av_bytes:
            try:
                av = Image.open(io.BytesIO(av_bytes)).convert("RGBA").resize((d_sz, d_sz), Image.Resampling.LANCZOS)
            except Exception:
                av = None
        else:
            av = None
        if av is None:
            av = Image.new("RGBA", (d_sz, d_sz), (44, 28, 86, 255))
            ad = ImageDraw.Draw(av)
            initial = (name[:1] or "?").upper()
            ad.text((r, r), initial, font=_load_pil_font(max(14, int(r * 0.9)), True), fill=(235, 225, 255, 255), anchor="mm")
        mask = Image.new("L", (d_sz, d_sz), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, d_sz - 1, d_sz - 1), fill=255)
        static_layer.paste(av, (cx - r, cy - r), mask)
        sd.ellipse((cx - r, cy - r, cx + r, cy + r), outline=border_col, width=3)

    # Podium slots: (#2 left, #1 center, #3 right)
    slot_specs = [
        (1, 306, 192, 29, 27, 246, 271, 296, (210, 222, 255, 255)),
        (0, 640, 143, 34, 32, 206, 232, 259, (255, 220, 105, 255)),
        (2, 972, 195, 29, 27, 247, 272, 297, (245, 175, 120, 255)),
    ]

    flame_positions = []
    for entry_idx, cx, ay, r, dx, ny, sy, cy_pill, bcol in slot_specs:
        if entry_idx >= len(podium_entries):
            continue
        ent = podium_entries[entry_idx]
        is_first = (entry_idx == 0)
        _paste_av(ent.get("av1"), ent.get("name1", "?"), cx - dx, ay, r, bcol)
        _paste_av(ent.get("av2"), ent.get("name2", "?"), cx + dx, ay, r, bcol)

        n1 = (ent.get("name1") or "User")[:11]
        n2 = (ent.get("name2") or "User")[:11]
        pair_txt = f"{n1} & {n2}"
        fn = f_name_1 if is_first else f_name_23
        fc = f_cnt_1 if is_first else f_cnt_23
        fch = f_chat_1 if is_first else f_chat_23

        sd.text((cx, ny), pair_txt, font=fn, fill=(255, 255, 255, 255), anchor="mm")
        cnt_str = str(ent.get("count", 0))
        flame_positions.append((cx - 18, sy, 0.88 if is_first else 0.78))
        sd.text((cx + 10, sy), cnt_str, font=fc, fill=(255, 255, 255, 255), anchor="mm")

        meta_txt = (ent.get("meta") or "")[:22]
        if meta_txt:
            sd.text((cx, cy_pill), meta_txt, font=fch, fill=(255, 238, 205, 255), anchor="mm")

    # Top-left subtitle pill (nama server dinamis)
    f_sub_pill = _load_pil_font(14, True)
    sub_txt = (subtitle or "LEADERBOARD").upper()[:36]
    sd.text((232, 31), sub_txt, font=f_sub_pill, fill=(235, 228, 255, 255), anchor="mm")

    # Top-right stat pill: HIGHEST & YOUR PAIR
    # Trophy icon at (980, 44)
    sd.polygon([(973, 35), (987, 35), (984, 46), (976, 46)], fill=(255, 205, 65, 255))
    sd.rectangle((978, 46, 982, 51), fill=(255, 205, 65, 255))
    sd.rectangle((974, 51, 986, 54), fill=(245, 180, 45, 255))
    sd.text((1026, 36), str(highest_count), font=f_stat_val, fill=(255, 255, 255, 255), anchor="mm")
    sd.text((1026, 58), "HIGHEST", font=f_stat_lbl, fill=(215, 205, 245, 255), anchor="mm")

    # Star icon at (1130, 44)
    sx, sy_s = 1130, 44
    star_pts = []
    for k in range(10):
        ang = math.radians(k * 36 - 90)
        rad = 11 if k % 2 == 0 else 4.8
        star_pts.append((sx + rad * math.cos(ang), sy_s + rad * math.sin(ang)))
    sd.polygon(star_pts, fill=(255, 215, 75, 255))
    sd.text((1178, 36), str(your_rank_text), font=f_stat_val, fill=(255, 220, 90, 255), anchor="mm")
    sd.text((1178, 58), (your_rank_label or "YOUR PAIR")[:12], font=f_stat_lbl, fill=(215, 205, 245, 255), anchor="mm")

    # Bottom list 04..10
    for idx, row in enumerate(list_entries[:7]):
        ry = 409 + idx * 40 + 20
        hx, hr = 162, 14
        pts = [(hx + hr * math.cos(math.radians(60 * k - 30)), ry + hr * math.sin(math.radians(60 * k - 30))) for k in range(6)]
        sd.polygon(pts, fill=(45, 25, 95, 235), outline=(145, 95, 245, 255))
        rk_txt = str(row.get("rank", f"{idx + 4:02d}"))
        sd.text((hx, ry), rk_txt, font=f_rank, fill=(225, 210, 255, 255), anchor="mm")
        lbl_txt = (row.get("label") or "")[:36]
        sd.text((205, ry), lbl_txt, font=f_row_name, fill=(245, 245, 255, 255), anchor="lm")
        flame_positions.append((1084, ry, 0.75))
        sd.text((1112, ry), str(row.get("count", 0)), font=f_row_val, fill=(255, 255, 255, 255), anchor="mm")

    base_comp = Image.alpha_composite(tpl, static_layer)

    # Render 4 smooth frames with subtle flame pulse + sparkle twinkle
    frames = []
    n_frames = 4
    for f_idx in range(n_frames):
        pulse = 0.5 + 0.5 * math.sin(2 * math.pi * f_idx / n_frames)
        fl_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fl_layer)
        for fx, fy, fs in flame_positions:
            _draw_topstreak_flame(fd, fx, fy, s=fs, pulse=pulse)
        # Subtle sparkle on #1 crown
        sp_a = int(140 + 115 * pulse)
        for spx, spy in [(572, 102), (708, 102), (640, 56)]:
            fd.line([(spx - 5, spy), (spx + 5, spy)], fill=(255, 245, 190, sp_a), width=2)
            fd.line([(spx, spy - 5), (spx, spy + 5)], fill=(255, 245, 190, sp_a), width=2)
        comp = Image.alpha_composite(base_comp, fl_layer).convert("RGB")
        frames.append(comp.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=220,
        loop=0,
        optimize=False,
    )
    buf.seek(0)
    return buf


def render_streak_podium_gif_sync(
    title: str,
    subtitle: str,
    podium_entries: list[dict],
    list_entries: list[dict],
    accent_rgb: tuple[int, int, int] = (250, 185, 55),
    highest_count: int = 0,
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR RANK",
) -> io.BytesIO:
    """Render Podium 3D modern ala Top Streak (Juara 2-1-3 di atas balok podium + list 04-10 di bawah)."""
    tpl_path = _find_topstreak_template()
    if tpl_path:
        try:
            return _render_streak_podium_from_template(
                tpl_path,
                title,
                subtitle,
                podium_entries,
                list_entries,
                highest_count=highest_count,
                your_rank_text=your_rank_text,
                your_rank_label=your_rank_label,
            )
        except Exception as err:
            logger.warning("Topstreak template render fallback ke procedural: %s", err)
    W = 820
    podium_area_h = 372
    list_rows = list_entries[:7]  # 04 sampai 10
    list_h = (len(list_rows) * 52 + 24) if list_rows else 18
    H = podium_area_h + list_h

    # Dark sleek obsidian gradient background
    bg = Image.new("RGBA", (W, H), (11, 13, 20, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(11 + 8 * (1 - t)),
            int(13 + 10 * (1 - t)),
            int(22 + 16 * (1 - t)),
            255,
        ))

    # Subtle ambient spotlight behind #1 podium
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 190, 60, W // 2 + 190, 320), fill=(35, 85, 195, 70))
    gd.ellipse((W // 2 - 110, 100, W // 2 + 110, 260), fill=(*accent_rgb, 45))
    glow = glow.filter(ImageFilter.GaussianBlur(38))
    bg = Image.alpha_composite(bg, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((10, 10, W - 10, H - 10), radius=20, fill=(14, 16, 24, 180), outline=(42, 48, 68, 220), width=2)

    # Top Header (Left: Subtitle + Title, Right: HIGHEST & YOUR RANK)
    f_sub = _load_pil_font(12, True)
    f_title = _load_pil_font(28, True)
    f_stat = _load_pil_font(26, True)
    f_stat_lbl = _load_pil_font(11, True)
    f_pair = _load_pil_font(15, True)
    f_day_big = _load_pil_font(26, True)
    f_meta = _load_pil_font(11, True)
    f_podium_num = _load_pil_font(44, True)
    f_row_num = _load_pil_font(14, True)
    f_row_name = _load_pil_font(15, True)
    f_row_day = _load_pil_font(20, True)

    ud.text((34, 24), subtitle.upper(), font=f_sub, fill=(145, 155, 178, 230))
    ud.text((34, 42), title, font=f_title, fill=(255, 255, 255, 255))

    # Right stats: HIGHEST & YOUR RANK
    hi_str = str(highest_count)
    hb = ud.textbbox((0, 0), hi_str, font=f_stat)
    hw = hb[2] - hb[0]
    hlb = ud.textbbox((0, 0), "HIGHEST", font=f_stat_lbl)
    hlw = hlb[2] - hlb[0]
    hi_cx = W - 148
    ud.text((hi_cx - hw // 2, 24), hi_str, font=f_stat, fill=(255, 255, 255, 255))
    ud.text((hi_cx - hlw // 2, 56), "HIGHEST", font=f_stat_lbl, fill=(140, 150, 172, 230))

    rk_str = your_rank_text
    rb = ud.textbbox((0, 0), rk_str, font=f_stat)
    rw = rb[2] - rb[0]
    rlb = ud.textbbox((0, 0), your_rank_label, font=f_stat_lbl)
    rlw = rlb[2] - rlb[0]
    rk_cx = W - 66
    ud.text((rk_cx - rw // 2, 24), rk_str, font=f_stat, fill=(250, 200, 65, 255))
    ud.text((rk_cx - rlw // 2, 56), your_rank_label, font=f_stat_lbl, fill=(140, 150, 172, 230))

    # 3D Podium Blocks: #2 (Left), #1 (Center), #3 (Right)
    # (entry_idx, center_x, block_top_y, block_w, block_h, num_str, top_line_col, num_col)
    podium_bottom_y = 356
    blocks = [
        (1, 158, 258, 224, podium_bottom_y - 258, "2", (185, 198, 220), (155, 165, 185)),
        (0, W // 2, 232, 246, podium_bottom_y - 232, "1", (250, 198, 68), (218, 175, 58)),
        (2, W - 158, 274, 224, podium_bottom_y - 274, "3", (225, 138, 72), (188, 108, 52)),
    ]

    flame_spots = []
    for entry_idx, cx, by, bw, bh, num_str, top_col, num_col in blocks:
        bx1, bx2 = cx - bw // 2, cx + bw // 2
        # Draw gradient 3D podium block
        for row_y in range(by, podium_bottom_y):
            prog = (row_y - by) / max(1, bh)
            r_c = int(26 - 12 * prog)
            g_c = int(42 - 22 * prog)
            b_c = int(84 - 48 * prog)
            ud.line([(bx1 + 2, row_y), (bx2 - 2, row_y)], fill=(r_c, g_c, b_c, 240))
        ud.rounded_rectangle((bx1, by, bx2, podium_bottom_y), radius=10, outline=(48, 68, 118, 180), width=1)
        # Glowing top edge on podium block
        ud.line([(bx1 + 6, by), (bx2 - 6, by)], fill=(*top_col, 245), width=3)

        # Big rank number inside podium block
        nb = ud.textbbox((0, 0), num_str, font=f_podium_num)
        ud.text((cx - (nb[2] - nb[0]) // 2, by + max(14, (bh - (nb[3] - nb[1])) // 2 - 4)), num_str, font=f_podium_num, fill=(*num_col, 220))

        if entry_idx >= len(podium_entries):
            continue
        entry = podium_entries[entry_idx]
        cnt = int(entry.get("count", 0))
        is_frz = bool(entry.get("frozen", False))
        if is_frz:
            o_rgb, m_rgb, c_rgb = FIRE_EMOJI_SPECS["aether_fire_frozen"]
        else:
            _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)

        # Paired overlapping circular avatars right above the pair name
        av_s = 50 if entry_idx == 0 else 44
        av_y = by - 134 if entry_idx == 0 else by - 126
        overlap = 8
        av1_x = cx - av_s + overlap // 2
        av2_x = cx - overlap // 2

        av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), m_rgb)
        av2 = _circle_avatar(entry.get("av2"), av_s, entry.get("name2", "?"), m_rgb)
        ui.paste(av1, (av1_x, av_y), av1)
        ui.paste(av2, (av2_x, av_y), av2)
        ud.ellipse((av1_x - 2, av_y - 2, av1_x + av_s + 2, av_y + av_s + 2), outline=(*m_rgb, 245), width=3)
        ud.ellipse((av2_x - 2, av_y - 2, av2_x + av_s + 2, av_y + av_s + 2), outline=(*c_rgb, 245), width=3)

        # Pair names ("Raka & Nadia")
        pair_txt = f"{entry.get('name1', 'User')[:11]} & {entry.get('name2', 'Partner')[:11]}"
        pb = ud.textbbox((0, 0), pair_txt, font=f_pair)
        ud.text((cx - (pb[2] - pb[0]) // 2, av_y + av_s + 10), pair_txt, font=f_pair, fill=(245, 247, 255, 255))

        # Big day number + flame spot next to it
        day_str = str(cnt)
        db = ud.textbbox((0, 0), day_str, font=f_day_big)
        dw = db[2] - db[0]
        total_w = 24 + 8 + dw
        num_x = cx - total_w // 2 + 30
        day_y = av_y + av_s + 32
        ud.text((num_x, day_y), day_str, font=f_day_big, fill=(255, 255, 255, 255))
        flame_spots.append((cx - total_w // 2 + 12, day_y + 24, 0.28, o_rgb, m_rgb, c_rgb, entry_idx == 0, is_frz))

        # Small meta / relation label below number
        meta = (entry.get("meta") or f"{cnt} HARI").upper()[:20]
        mb = ud.textbbox((0, 0), meta, font=f_meta)
        ud.text((cx - (mb[2] - mb[0]) // 2, day_y + 32), meta, font=f_meta, fill=(155, 165, 188, 235))

    # Divider & List 04 - 10 below podium
    y_pos = podium_area_h - 4
    row_flame_spots = []
    for item in list_rows:
        cnt = int(item.get("count", 0))
        row_frz = bool(item.get("frozen", False))
        if row_frz:
            o_rgb, m_rgb, c_rgb = FIRE_EMOJI_SPECS["aether_fire_frozen"]
        else:
            _, o_rgb, m_rgb, c_rgb = _tier_colors_for_count(cnt)
        ud.rounded_rectangle((30, y_pos, W - 30, y_pos + 44), radius=10, fill=(20, 23, 35, 235), outline=(45, 52, 74, 190), width=1)

        rank_num = item.get("rank", "04").lstrip("#").zfill(2)
        ud.text((46, y_pos + 13), rank_num, font=f_row_num, fill=(135, 145, 170, 240))

        label_txt = item.get("label", "-")[:36]
        ud.text((84, y_pos + 7), label_txt, font=f_row_name, fill=(245, 247, 255, 255))

        meta_txt = (item.get("meta") or "ACTIVE STREAK").upper()[:28]
        ud.text((84, y_pos + 25), meta_txt, font=f_meta, fill=(135, 145, 170, 225))

        # Right side: flame + count
        day_str = str(cnt)
        db = ud.textbbox((0, 0), day_str, font=f_row_day)
        dw = db[2] - db[0]
        ud.text((W - 46 - dw, y_pos + 11), day_str, font=f_row_day, fill=(255, 255, 255, 255))
        row_flame_spots.append((W - 46 - dw - 16, y_pos + 30, 0.20, o_rgb, m_rgb, c_rgb, row_frz))

        y_pos += 52

    static_img = Image.alpha_composite(bg, ui)

    # Animate 14 frames: flickering colored flames + subtle sheen on #1 podium
    FRAMES = 14
    frames: list[Image.Image] = []
    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)
        sway1 = math.sin(ang) * 4.5
        sway2 = math.cos(ang * 2) * 3.5

        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Subtle sheen sweep across #1 podium block
        sx_sw = int(W // 2 - 120 + t * 240)
        d.line([(sx_sw - 25, podium_bottom_y - 2), (sx_sw + 25, 234)], fill=(255, 225, 120, 28), width=16)

        for fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, is_first, is_frz in flame_spots:
            if is_frz:
                _draw_frozen_flame(d, fx, fy_base, f_sc, sway1, pulse)
            else:
                _draw_flame(d, fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, sway1, sway2, pulse, side_licks=is_first)

        for fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, row_frz in row_flame_spots:
            if row_frz:
                _draw_frozen_flame(d, fx, fy_base, f_sc, sway1, pulse)
            else:
                _draw_flame(d, fx, fy_base, f_sc, o_rgb, m_rgb, c_rgb, sway1, sway2, pulse, side_licks=False)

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
    highest_count: int = 0,
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR RANK",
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

    from datetime import datetime, timedelta, timezone
    today_wib = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
    podium_entries = []
    list_entries = []

    for idx, r in enumerate(rows[:10], start=1):
        u1_id = int(r["user1_id"])
        u2_id = int(r["user2_id"])
        cnt = int(r["streak_count"] or 0)
        rkeys = r.keys()
        rel = r["relation_label"] if "relation_label" in rkeys else None
        chats = int(r["interaction_count"] or 0) if "interaction_count" in rkeys else 0
        is_frz = cnt > 0 and (r["last_completed_date"] != today_wib)
        meta_parts = ["BEKU"] if is_frz else []
        if rel:
            meta_parts.append(rel.upper())
        if chats > 0:
            meta_parts.append(f"{chats:,} CHATS")
        meta_str = " • ".join(meta_parts) if meta_parts else f"{cnt} HARI"

        if idx <= 3:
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
                "meta": meta_str,
                "frozen": is_frz,
            })
        else:
            m1 = guild.get_member(u1_id)
            m2 = guild.get_member(u2_id)
            n1 = m1.display_name[:14] if m1 else f"U{str(u1_id)[-4:]}"
            n2 = m2.display_name[:14] if m2 else f"U{str(u2_id)[-4:]}"
            label = f"{n1} & {n2}"
            list_entries.append({
                "rank": f"{idx:02d}",
                "label": label,
                "meta": meta_str,
                "count": cnt,
                "frozen": is_frz,
            })

    if highest_count <= 0 and rows:
        highest_count = int(rows[0]["streak_count"] or 0)

    buf = await asyncio.to_thread(
        render_streak_podium_gif_sync,
        title,
        subtitle,
        podium_entries,
        list_entries,
        accent_rgb,
        highest_count,
        your_rank_text,
        your_rank_label,
    )
    return discord.File(buf, filename=filename)


def _draw_podium_badge_icon(d: ImageDraw.ImageDraw, cx: int, cy: int, kind: str, col: tuple[int, int, int], pulse: float):
    """Gambar ikon kecil beranimasi di sebelah nilai utama podium sesuai jenis leaderboard."""
    glow_a = int(190 + 65 * pulse)
    if kind == "cash":
        # Diamond / AETH Cash gem
        pts = [(cx, cy - 9), (cx + 8, cy - 2), (cx, cy + 9), (cx - 8, cy - 2)]
        d.polygon(pts, fill=(*col, glow_a), outline=(230, 255, 245, 255))
        d.line([(cx - 5, cy - 2), (cx + 5, cy - 2)], fill=(255, 255, 255, 220), width=1)
    elif kind == "rpg":
        # Star/Sword Crest
        pts = [(cx, cy - 9), (cx + 3, cy - 3), (cx + 9, cy), (cx + 3, cy + 3), (cx, cy + 9), (cx - 3, cy + 3), (cx - 9, cy), (cx - 3, cy - 3)]
        d.polygon(pts, fill=(*col, glow_a), outline=(255, 235, 200, 255))
    elif kind == "couple":
        # Heart / Ring Gem
        d.ellipse((cx - 8, cy - 7, cx, cy + 1), fill=(*col, glow_a))
        d.ellipse((cx, cy - 7, cx + 8, cy + 1), fill=(*col, glow_a))
        d.polygon([(cx - 8, cy - 2), (cx + 8, cy - 2), (cx, cy + 8)], fill=(*col, glow_a))
    else:
        # Voice / Level Star Orb
        d.ellipse((cx - 7, cy - 7, cx + 7, cy + 7), fill=(*col, glow_a), outline=(230, 255, 255, 245))
        d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=(255, 255, 255, 240))


def render_universal_podium_gif_sync(
    title: str,
    subtitle: str,
    mode: str,
    podium_entries: list[dict],
    list_entries: list[dict],
    accent_rgb: tuple[int, int, int] = (55, 210, 140),
    highest_text: str = "0",
    highest_label: str = "HIGHEST",
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR RANK",
) -> io.BytesIO:
    """Render GIF podium 3D universal (#1-#3 & list #04-#10) untuk Voice, AETH Cash, RPG, dan Couple."""
    W = 760
    list_rows = list_entries[:7]
    podium_area_h = 372
    list_h = (len(list_rows) * 52 + 22) if list_rows else 18
    H = podium_area_h + list_h

    bg = Image.new("RGBA", (W, H), (12, 13, 20, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / max(1, H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(12 + accent_rgb[0] * 0.04 * (1 - t)),
            int(13 + accent_rgb[1] * 0.04 * (1 - t)),
            int(21 + accent_rgb[2] * 0.06 * (1 - t)),
            255,
        ))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 190, 55, W // 2 + 190, 315), fill=(*accent_rgb, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(42))
    bg = Image.alpha_composite(bg, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((10, 10, W - 10, H - 10), radius=20, outline=(*accent_rgb, 95), width=2)

    f_sub = _load_pil_font(11, True)
    f_title = _load_pil_font(28, True)
    f_stat_val = _load_pil_font(22, True)
    f_stat_lbl = _load_pil_font(10, True)
    f_pair = _load_pil_font(14, True)
    f_day_big = _load_pil_font(22, True)
    f_meta = _load_pil_font(10, True)
    f_podium_num = _load_pil_font(44, True)
    f_row_num = _load_pil_font(15, True)
    f_row_name = _load_pil_font(14, True)
    f_row_day = _load_pil_font(16, True)

    ud.text((34, 24), subtitle.upper(), font=f_sub, fill=(145, 155, 180, 225))
    ud.text((34, 40), title, font=f_title, fill=(248, 250, 255, 255))

    # Top-right summary stats
    stat_x = W - 188
    hb = ud.textbbox((0, 0), str(highest_text), font=f_stat_val)
    ud.text((stat_x - (hb[2] - hb[0]) // 2 + 24, 24), str(highest_text), font=f_stat_val, fill=(248, 250, 255, 255))
    hlb = ud.textbbox((0, 0), highest_label, font=f_stat_lbl)
    ud.text((stat_x - (hlb[2] - hlb[0]) // 2 + 24, 52), highest_label, font=f_stat_lbl, fill=(140, 150, 175, 225))

    rk_x = W - 82
    rb = ud.textbbox((0, 0), str(your_rank_text), font=f_stat_val)
    ud.text((rk_x - (rb[2] - rb[0]) // 2 + 12, 24), str(your_rank_text), font=f_stat_val, fill=(250, 195, 55, 255))
    rlb = ud.textbbox((0, 0), your_rank_label, font=f_stat_lbl)
    ud.text((rk_x - (rlb[2] - rlb[0]) // 2 + 12, 52), your_rank_label, font=f_stat_lbl, fill=(140, 150, 175, 225))

    podium_bottom_y = 352
    slots = [
        (1, 148, 266, 198, "2", (155, 165, 185), (185, 195, 215)),
        (0, W // 2, 232, 214, "1", (215, 175, 75), (255, 210, 75)),
        (2, W - 148, 282, 198, "3", (175, 105, 65), (215, 130, 80)),
    ]

    badge_spots = []
    for entry_idx, cx, by, bw, num_str, num_col, top_col in slots:
        bx1, bx2 = cx - bw // 2, cx + bw // 2
        bh = podium_bottom_y - by

        for row_y in range(by, podium_bottom_y):
            prog = (row_y - by) / max(1, bh)
            r_c = int(26 - 12 * prog)
            g_c = int(42 - 22 * prog)
            b_c = int(84 - 48 * prog)
            ud.line([(bx1 + 2, row_y), (bx2 - 2, row_y)], fill=(r_c, g_c, b_c, 240))
        ud.rounded_rectangle((bx1, by, bx2, podium_bottom_y), radius=10, outline=(48, 68, 118, 180), width=1)
        ud.line([(bx1 + 6, by), (bx2 - 6, by)], fill=(*top_col, 245), width=3)

        nb = ud.textbbox((0, 0), num_str, font=f_podium_num)
        ud.text((cx - (nb[2] - nb[0]) // 2, by + max(14, (bh - (nb[3] - nb[1])) // 2 - 4)), num_str, font=f_podium_num, fill=(*num_col, 220))

        if entry_idx >= len(podium_entries):
            continue
        entry = podium_entries[entry_idx]
        ring_col = entry.get("color", accent_rgb)
        av_s = 54 if entry_idx == 0 else 46
        av_y = by - 136 if entry_idx == 0 else by - 126

        if mode in ("couple", "streak"):
            av_s = 48 if entry_idx == 0 else 42
            overlap = 8
            av1_x = cx - av_s + overlap // 2
            av2_x = cx - overlap // 2
            av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), ring_col)
            av2 = _circle_avatar(entry.get("av2"), av_s, entry.get("name2", "?"), ring_col)
            ui.paste(av1, (av1_x, av_y), av1)
            ui.paste(av2, (av2_x, av_y), av2)
            ud.ellipse((av1_x - 2, av_y - 2, av1_x + av_s + 2, av_y + av_s + 2), outline=(*top_col, 245), width=3)
            ud.ellipse((av2_x - 2, av_y - 2, av2_x + av_s + 2, av_y + av_s + 2), outline=(*ring_col, 245), width=3)
            display_name = f"{entry.get('name1', 'User')[:10]} & {entry.get('name2', 'Partner')[:10]}"
        else:
            ax = cx - av_s // 2
            av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), ring_col)
            ui.paste(av1, (ax, av_y), av1)
            ud.ellipse((ax - 2, av_y - 2, ax + av_s + 2, av_y + av_s + 2), outline=(*top_col, 245), width=3)
            display_name = entry.get("name1", "User")[:18]

        pb = ud.textbbox((0, 0), display_name, font=f_pair)
        ud.text((cx - (pb[2] - pb[0]) // 2, av_y + av_s + 10), display_name, font=f_pair, fill=(245, 247, 255, 255))

        val_str = str(entry.get("val_text", "0"))
        db = ud.textbbox((0, 0), val_str, font=f_day_big)
        dw = db[2] - db[0]
        total_w = 20 + 6 + dw
        num_x = cx - total_w // 2 + 24
        day_y = av_y + av_s + 32
        ud.text((num_x, day_y), val_str, font=f_day_big, fill=(255, 255, 255, 255))
        badge_spots.append((cx - total_w // 2 + 10, day_y + 13, ring_col))

        meta = (entry.get("meta") or "").upper()[:22]
        mb = ud.textbbox((0, 0), meta, font=f_meta)
        ud.text((cx - (mb[2] - mb[0]) // 2, day_y + 30), meta, font=f_meta, fill=(155, 165, 188, 235))

    y_pos = podium_area_h - 4
    row_badge_spots = []
    for item in list_rows:
        r_col = item.get("color", accent_rgb)
        ud.rounded_rectangle((30, y_pos, W - 30, y_pos + 44), radius=10, fill=(20, 23, 35, 235), outline=(45, 52, 74, 190), width=1)
        rank_num = item.get("rank", "04").lstrip("#").zfill(2)
        ud.text((46, y_pos + 13), rank_num, font=f_row_num, fill=(135, 145, 170, 240))

        label_txt = item.get("label", "-")[:34]
        ud.text((84, y_pos + 7), label_txt, font=f_row_name, fill=(245, 247, 255, 255))

        meta_txt = (item.get("meta") or "").upper()[:32]
        ud.text((84, y_pos + 25), meta_txt, font=f_meta, fill=(135, 145, 170, 225))

        val_str = str(item.get("val_text", "0"))
        db = ud.textbbox((0, 0), val_str, font=f_row_day)
        dw = db[2] - db[0]
        ud.text((W - 46 - dw, y_pos + 12), val_str, font=f_row_day, fill=(255, 255, 255, 255))
        row_badge_spots.append((W - 46 - dw - 16, y_pos + 22, r_col))
        y_pos += 52

    static_img = Image.alpha_composite(bg, ui)

    FRAMES = 12
    frames: list[Image.Image] = []
    for f in range(FRAMES):
        t = f / FRAMES
        pulse = 0.5 + 0.5 * math.sin(2 * math.pi * t)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        sx_sw = int(W // 2 - 120 + t * 240)
        d.line([(sx_sw - 25, podium_bottom_y - 2), (sx_sw + 25, 234)], fill=(255, 225, 120, 28), width=16)

        for bx, by_c, bcol in badge_spots:
            _draw_podium_badge_icon(d, bx, by_c, mode, bcol, pulse)
        for bx, by_c, bcol in row_badge_spots:
            _draw_podium_badge_icon(d, bx, by_c, mode, bcol, pulse)

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=75, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def build_universal_podium_file(
    guild: discord.Guild | None,
    bot: commands.Bot,
    title: str,
    subtitle: str,
    mode: str,
    items: list[dict],
    filename: str = "leaderboard_podium.gif",
    accent_rgb: tuple[int, int, int] = (55, 210, 140),
    highest_text: str = "0",
    highest_label: str = "HIGHEST",
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR RANK",
) -> discord.File | None:
    """Bangun discord.File GIF podium 3D universal untuk Leaderboard Voice, AETH Cash, RPG, & Couple."""
    import asyncio
    if not items:
        return None

    async def _read_user_av(uid: int) -> tuple[str, bytes | None]:
        user = (guild.get_member(uid) if guild else None) or bot.get_user(uid)
        name = user.display_name if user else f"User {str(uid)[-4:]}"
        av_bytes = None
        if user:
            try:
                av_bytes = await user.display_avatar.with_size(128).read()
            except Exception:
                pass
        return name, av_bytes

    podium_entries = []
    list_entries = []

    for idx, item in enumerate(items[:10], start=1):
        if idx <= 3:
            if mode in ("couple", "streak"):
                n1, av1 = await _read_user_av(item["u1_id"])
                n2, av2 = await _read_user_av(item["u2_id"])
                podium_entries.append({
                    "name1": n1,
                    "name2": n2,
                    "av1": av1,
                    "av2": av2,
                    "val_text": item["val_text"],
                    "meta": item["meta"],
                    "color": item.get("color", accent_rgb),
                })
            else:
                n1, av1 = await _read_user_av(item["uid"])
                podium_entries.append({
                    "name1": n1,
                    "av1": av1,
                    "val_text": item["val_text"],
                    "meta": item["meta"],
                    "color": item.get("color", accent_rgb),
                })
        else:
            list_entries.append({
                "rank": f"{idx:02d}",
                "label": item["label"],
                "meta": item["meta"],
                "val_text": item["val_text"],
                "color": item.get("color", accent_rgb),
            })

    buf = await asyncio.to_thread(
        render_universal_podium_gif_sync,
        title,
        subtitle,
        mode,
        podium_entries,
        list_entries,
        accent_rgb,
        highest_text,
        highest_label,
        your_rank_text,
        your_rank_label,
    )
    return discord.File(buf, filename=filename)


# =========================================
# ANIMATED STOCK EMOJIS & TRADING CHART GIF
# =========================================

def render_stock_emoji_gif(direction: str = "up", size: int = 64) -> bytes:
    """Render 64x64 animated GIF emoji for stock up/down/flat."""
    frames = []
    for f_idx in range(6):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        phase = math.sin((f_idx / 6.0) * math.pi * 2)

        if direction == "up":
            main_c = (34, 211, 102, 255)
            glow_c = (74, 255, 145, 160)
            bars = [16, 26, 22, 36]
            shift = int(-2 * (0.5 + 0.5 * phase))
            # Glowing bars
            for i, bh in enumerate(bars):
                x0 = 8 + i * 12
                y1 = 54
                y0 = max(12, y1 - bh + (shift if i == 3 else 0))
                d.rounded_rectangle((x0, y0, x0 + 8, y1), radius=2, fill=main_c)
            # Rising arrow
            ay = 14 + shift
            d.line([(10, 34), (28, 22), (40, 26), (54, ay)], fill=glow_c, width=5)
            d.line([(10, 34), (28, 22), (40, 26), (54, ay)], fill=(210, 255, 225, 255), width=3)
            d.polygon([(56, ay - 2), (46, ay - 1), (53, ay + 8)], fill=(210, 255, 225, 255))
        elif direction == "down":
            main_c = (239, 68, 68, 255)
            glow_c = (255, 110, 110, 160)
            bars = [38, 28, 32, 16]
            shift = int(2 * (0.5 + 0.5 * phase))
            for i, bh in enumerate(bars):
                x0 = 8 + i * 12
                y1 = 54
                y0 = min(46, y1 - bh + (shift if i == 3 else 0))
                d.rounded_rectangle((x0, y0, x0 + 8, y1), radius=2, fill=main_c)
            ay = 44 + shift
            d.line([(10, 16), (26, 28), (38, 24), (54, ay)], fill=glow_c, width=5)
            d.line([(10, 16), (26, 28), (38, 24), (54, ay)], fill=(255, 215, 215, 255), width=3)
            d.polygon([(56, ay + 2), (46, ay + 1), (53, ay - 8)], fill=(255, 215, 215, 255))
        else:
            main_c = (56, 189, 248, 255)
            for i in range(4):
                x0 = 8 + i * 12
                pulse = int(3 * math.sin((f_idx / 6.0) * math.pi * 2 + i))
                d.rounded_rectangle((x0, 28 + pulse, x0 + 8, 48), radius=2, fill=main_c)
            d.line([(8, 22), (56, 22)], fill=(186, 230, 253, 255), width=3)

        frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=160,
        loop=0,
        disposal=2,
        transparency=0,
    )
    return buf.getvalue()


def _build_candles_from_history(row: dict, hist_rows: list[dict], count: int = 18) -> list[tuple[int, int, int, int, float]]:
    """Kembalikan list (open, high, low, close, vol_score) sebanyak `count` candle."""
    cur_p = int(row["current_price"])
    prev_p = int(row["prev_price"] or cur_p)
    base_p = int(row["base_price"] or cur_p)
    sym = str(row["symbol"])

    closes = [int(h["price"]) for h in hist_rows if h.get("price")]
    scores = [float(h.get("activity_score") or 0.3) for h in hist_rows if h.get("price")]

    if not closes:
        closes = [prev_p, cur_p]
        scores = [0.4, 0.5]
    elif closes[-1] != cur_p:
        closes.append(cur_p)
        scores.append(scores[-1] if scores else 0.5)

    # Jika histori masih sedikit (< count + 1), buat backfill deterministik halus dari base_price
    needed = count + 1
    if len(closes) < needed:
        pad_n = needed - len(closes)
        first_p = closes[0]
        seed_bias = sum(ord(c) for c in sym)
        pad_closes = []
        pad_scores = []
        for i in range(pad_n):
            t = i / max(1, pad_n)
            wave = math.sin((i + seed_bias) * 0.85) * 0.045 + math.cos((i * 1.3) + seed_bias) * 0.025
            p = int(max(100, (base_p * (1.0 - t) + first_p * t) * (1.0 + wave)))
            pad_closes.append(p)
            pad_scores.append(0.35 + 0.25 * abs(math.sin(i + seed_bias)))
        closes = pad_closes + closes
        scores = pad_scores + scores
    else:
        closes = closes[-needed:]
        scores = scores[-needed:]

    candles = []
    for i in range(1, len(closes)):
        op = closes[i - 1]
        cl = closes[i]
        spread = max(8, int(abs(cl - op) * 0.55 + max(op, cl) * 0.015))
        hi = max(op, cl) + int(spread * (0.45 + 0.35 * ((i * 7) % 3) / 2.0))
        lo = max(50, min(op, cl) - int(spread * (0.45 + 0.35 * ((i * 5) % 3) / 2.0)))
        sc = scores[i] if i < len(scores) else 0.4
        candles.append((op, hi, lo, cl, sc))
    return candles[-count:]


def render_stock_market_gif(
    market_rows: list[dict],
    history_by_sym: dict[str, list[dict]],
    focus_sym: str = "AETH",
) -> io.BytesIO:
    """Render TradingView-style animated candlestick + trendline GIF."""
    W, H = 860, 470
    bg = (10, 15, 28)
    card_bg = (17, 25, 44)
    grid_c = (30, 41, 64)
    txt_main = (241, 245, 249)
    txt_dim = (148, 163, 184)
    bull_c = (34, 197, 94)
    bear_c = (239, 68, 68)
    cyan_c = (56, 189, 248)
    gold_c = (250, 204, 21)

    f_title = _load_pil_font(20, bold=True)
    f_sym = _load_pil_font(16, bold=True)
    f_price = _load_pil_font(15, bold=True)
    f_sm = _load_pil_font(12, bold=False)
    f_sm_b = _load_pil_font(12, bold=True)

    rows_by_sym = {r["symbol"]: dict(r) for r in market_rows}
    if focus_sym not in rows_by_sym and market_rows:
        focus_sym = market_rows[0]["symbol"]
    focus_row = rows_by_sym[focus_sym]

    candles = _build_candles_from_history(focus_row, history_by_sym.get(focus_sym, []), count=18)
    all_hi = max(c[1] for c in candles)
    all_lo = min(c[2] for c in candles)
    pad_y = max(20, int((all_hi - all_lo) * 0.14))
    y_max = all_hi + pad_y
    y_min = max(10, all_lo - pad_y)
    y_span = max(1, y_max - y_min)

    # Chart box
    cx0, cy0, cx1, cy1 = 26, 134, 770, 422
    cw = cx1 - cx0
    ch = cy1 - cy0
    vol_h = 46
    price_h = ch - vol_h - 10

    def _py(val: float) -> int:
        ratio = (val - y_min) / y_span
        return int(cy0 + price_h - ratio * price_h)

    # Pre-render static base frame
    base = Image.new("RGB", (W, H), bg)
    bd = ImageDraw.Draw(base)

    # Header bar
    bd.text((26, 16), "AETH STOCK EXCHANGE  •  LIVE CANDLESTICK", font=f_title, fill=txt_main)

    # 4 Ticker Cards
    ordered_syms = [r["symbol"] for r in market_rows][:4]
    card_w = 192
    gap = 12
    for idx, sym in enumerate(ordered_syms):
        r = rows_by_sym[sym]
        cur_p = int(r["current_price"])
        prev_p = int(r["prev_price"] or cur_p)
        pct = ((cur_p - prev_p) / max(1, prev_p)) * 100.0
        is_up = cur_p >= prev_p
        is_focus = (sym == focus_sym)

        x0 = 26 + idx * (card_w + gap)
        y0, x1, y1 = 50, x0 + card_w, 118
        border_c = cyan_c if is_focus else (38, 50, 76)
        bd.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=card_bg, outline=border_c, width=2 if is_focus else 1)

        badge_c = bull_c if is_up else bear_c
        sign = "+" if pct > 0 else ""
        bd.text((x0 + 12, y0 + 8), sym, font=f_sym, fill=cyan_c if is_focus else txt_main)
        bd.text((x0 + 12, y0 + 29), f"{cur_p:,} AETH".replace(",", "."), font=f_price, fill=txt_main)
        bd.text((x0 + 12, y0 + 49), f"{'▲' if is_up else '▼'} {sign}{pct:.1f}%", font=f_sm_b, fill=badge_c)

        # Mini sparkline on right side of card
        mini_c = _build_candles_from_history(r, history_by_sym.get(sym, []), count=8)
        m_hi = max(c[3] for c in mini_c)
        m_lo = min(c[3] for c in mini_c)
        m_sp = max(1, m_hi - m_lo)
        pts = []
        for mi, mc in enumerate(mini_c):
            mx = x1 - 64 + int((mi / max(1, len(mini_c) - 1)) * 52)
            my = y0 + 44 - int(((mc[3] - m_lo) / m_sp) * 26)
            pts.append((mx, my))
        if len(pts) >= 2:
            bd.line(pts, fill=badge_c, width=2)

    # Chart background & grid
    bd.rounded_rectangle((cx0, cy0, cx1, cy1), radius=10, fill=(13, 20, 36), outline=(34, 46, 72), width=1)
    for g in range(5):
        gy = cy0 + int((g / 4.0) * price_h)
        bd.line([(cx0 + 6, gy), (cx1 - 6, gy)], fill=grid_c, width=1)
        g_val = int(y_max - (g / 4.0) * y_span)
        bd.text((cx1 + 10, gy - 7), f"{g_val:,}".replace(",", "."), font=f_sm, fill=txt_dim)

    # Focus label + High/Low/MA5 inside chart
    bd.text(
        (cx0 + 14, cy0 + 8),
        f"{focus_sym} — {focus_row['name']}  •  H: {all_hi:,}  L: {all_lo:,}  •  MA5".replace(",", "."),
        font=f_sm_b,
        fill=txt_dim,
    )

    # Candlesticks + Volume + Trend Line
    n = len(candles)
    step_x = (cw - 36) / max(1, n)
    bar_w = max(10, int(step_x * 0.52))
    line_pts = []

    for i, (op, hi, lo, cl, sc) in enumerate(candles):
        mx = int(cx0 + 22 + i * step_x + step_x * 0.4)
        c_col = bull_c if cl >= op else bear_c

        # Wick
        bd.line([(mx, _py(hi)), (mx, _py(lo))], fill=c_col, width=2)
        # Body (kotak-kotak naik turun)
        by0 = _py(max(op, cl))
        by1 = _py(min(op, cl))
        if by1 - by0 < 4:
            by1 = by0 + 4
        bd.rectangle((mx - bar_w // 2, by0, mx + bar_w // 2, by1), fill=c_col)

        # Volume bar at bottom
        vh = max(4, min(vol_h - 4, int((sc / 1.5) * (vol_h - 6))))
        vy0 = cy1 - 6 - vh
        bd.rectangle((mx - bar_w // 2, vy0, mx + bar_w // 2, cy1 - 6), fill=(36, 99, 68) if cl >= op else (110, 40, 48))
        line_pts.append((mx, _py(cl)))

    # MA5 Moving Average line
    ma_pts = []
    closes_only = [c[3] for c in candles]
    for i in range(len(closes_only)):
        win = closes_only[max(0, i - 4):i + 1]
        ma_val = sum(win) / len(win)
        ma_pts.append((line_pts[i][0], _py(ma_val)))
    if len(ma_pts) >= 2:
        bd.line(ma_pts, fill=(168, 85, 247), width=2)

    # Trend line connecting closes
    if len(line_pts) >= 2:
        bd.line(line_pts, fill=gold_c, width=2)

    # X-axis time labels
    time_labels = [(cx0 + 20, "-3h"), (cx0 + cw // 3, "-2h"), (cx0 + (cw * 2) // 3, "-1h"), (cx1 - 32, "Now")]
    for tx, tlbl in time_labels:
        bd.text((tx, cy1 + 4), tlbl, font=f_sm, fill=txt_dim)

    # Footer
    bd.text((26, 444), "Update otomatis tiap 10 menit (Volatility + Trend + Aktivitas Server)  •  Klik ticker untuk ganti grafik", font=f_sm, fill=txt_dim)

    # Build 4 animated frames with pulsing LIVE badge & latest price marker
    last_x, last_y = line_pts[-1]
    cur_price_val = int(focus_row["current_price"])
    frames = []
    for f_idx in range(4):
        fr = base.copy()
        fd = ImageDraw.Draw(fr)
        pulse_on = (f_idx % 2 == 0)

        # LIVE pill top-right
        pill_c = (22, 163, 74) if pulse_on else (15, 118, 110)
        fd.rounded_rectangle((746, 16, 834, 40), radius=12, fill=pill_c)
        dot_c = (255, 255, 255) if pulse_on else (167, 243, 208)
        fd.ellipse((756, 24, 764, 32), fill=dot_c)
        fd.text((770, 21), "LIVE", font=f_sm_b, fill=(255, 255, 255))

        # Dashed/solid current price line & glowing price tag
        fd.line([(cx0 + 6, last_y), (cx1, last_y)], fill=cyan_c, width=1)
        fd.rounded_rectangle((cx1 + 4, last_y - 10, W - 8, last_y + 10), radius=4, fill=cyan_c)
        fd.text((cx1 + 10, last_y - 7), f"{cur_price_val:,}".replace(",", "."), font=f_sm_b, fill=(10, 15, 28))

        r_rad = 6 if pulse_on else 4
        fd.ellipse((last_x - r_rad, last_y - r_rad, last_x + r_rad, last_y + r_rad), fill=cyan_c, outline=(255, 255, 255), width=2)

        frames.append(fr.convert("P", palette=Image.Palette.ADAPTIVE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=450,
        loop=0,
    )
    buf.seek(0)
    return buf


def _make_circular_avatar(avatar_bytes: bytes | None, size: int) -> Image.Image:
    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        except Exception:
            av = Image.new("RGBA", (size, size), (30, 41, 59, 255))
    else:
        av = Image.new("RGBA", (size, size), (30, 41, 59, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(av, (0, 0), mask)
    return out


def _fit_text_in_box(draw: ImageDraw.ImageDraw, text: str, max_w: int, start_size: int, min_size: int = 12, bold: bool = True):
    """Perkecil font otomatis dan beri '...' jika masih melebihi lebar kotak."""
    txt = str(text or "").strip()
    for sz in range(start_size, min_size - 1, -1):
        font = _load_pil_font(sz, bold=bold)
        bbox = draw.textbbox((0, 0), txt, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return txt, font
    font = _load_pil_font(min_size, bold=bold)
    while len(txt) > 3:
        cand = txt[:-1] + "..."
        bbox = draw.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return cand, font
        txt = txt[:-1]
    return txt, font


def _draw_y_center(draw: ImageDraw.ImageDraw, x: int, y_center: int, text: str, font, fill):
    # Pakai referensi tinggi huruf kapital 'H' agar simbol unicode (seperti ⚜) tidak menggeser posisi vertikal
    bb = draw.textbbox((0, 0), "H", font=font)
    y = y_center - (bb[1] + bb[3]) // 2
    draw.text((x, y), text, font=font, fill=fill)


def _draw_xy_center(draw: ImageDraw.ImageDraw, x_center: int, y_center: int, text: str, font, fill):
    bb_x = draw.textbbox((0, 0), text, font=font)
    bb_y = draw.textbbox((0, 0), "H", font=font)
    x = x_center - (bb_x[0] + bb_x[2]) // 2
    y = y_center - (bb_y[1] + bb_y[3]) // 2
    draw.text((x, y), text, font=font, fill=fill)


def _render_profile_base_image(
    display_name: str,
    level: int,
    progress_pct: float,
    total_voice_str: str,
    total_cash_str: str,
    title_str: str = "",
    partner_str: str = "",
    fish_level: int = 1,
    avatar_bytes: bytes | None = None,
    server_name: str = "AETHER SQUAD",
    bio_text: str = "",
    status_str: str = "online",
    joined_str: str = "-",
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    import os

    st_low = str(status_str or "online").lower()
    st_map = {
        "online": ("ONLINE", (34, 197, 94, 255)),
        "idle": ("IDLE", (250, 204, 21, 255)),
        "dnd": ("DND", (239, 68, 68, 255)),
        "offline": ("OFFLINE", (148, 163, 184, 255)),
    }
    st_lbl, st_col = st_map.get(st_low, ("ONLINE", (34, 197, 94, 255)))

    _pbase = os.path.dirname(os.path.abspath(__file__))
    tpl_path = next(
        (p for p in (
            os.path.join(_pbase, "assets", "profile_template.png"),
            os.path.join("/data/app", "assets", "profile_template.png"),
            "assets/profile_template.png",
            os.path.join(_pbase, "profile_template.png"),
            "profile_template.png",
        ) if os.path.exists(p)),
        os.path.join(_pbase, "profile_template.png"),
    )
    if os.path.exists(tpl_path):
        img = Image.open(tpl_path).convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(img)

        # 1. Avatar bulat di frame kiri (center 205, 322, diameter 216)
        av_size = 216
        av = _make_circular_avatar(avatar_bytes, av_size)
        img.paste(av, (205 - av_size // 2, 322 - av_size // 2), av)

        # 2. Level number tepat di tengah kotak LEVEL (y_center=492)
        lvl_txt, f_lvl = _fit_text_in_box(d, str(level), max_w=76, start_size=36, min_size=18, bold=True)
        _draw_y_center(d, 232, 492, lvl_txt, f_lvl, (255, 255, 255, 255))

        # 3. Pill bawah kiri (Title / Fish Skill) — tepat di tengah pill (x_center=224, y_center=559)
        sub_pill = title_str if title_str else f"Fish Lv.{fish_level}"
        p_txt, f_pill = _fit_text_in_box(d, sub_pill, max_w=150, start_size=22, min_size=12, bold=True)
        _draw_xy_center(d, 224, 559, p_txt, f_pill, (235, 240, 248, 255))

        # 4. Nama Display — besar & pas di tengah area header (x=405..735, y_center=274)
        name_txt, f_name = _fit_text_in_box(d, display_name or "Member", max_w=330, start_size=52, min_size=22, bold=True)
        _draw_y_center(d, 405, 274, name_txt, f_name, (255, 255, 255, 255))

        # 5. Nama Server tepat sejajar tengah ikon Discord (y_center=331)
        srv_txt, f_srv = _fit_text_in_box(d, (server_name or "SERVER").upper(), max_w=275, start_size=24, min_size=13, bold=True)
        _draw_y_center(d, 462, 331, srv_txt, f_srv, (226, 232, 240, 255))

        # 6. Bio box (x=414..818, y_center=385)
        clean_bio = bio_text.strip() if bio_text and bio_text.strip() else "Always active with AETHERBOT"
        bio_quoted = f'"{clean_bio}"'
        bio_fit, f_bio = _fit_text_in_box(d, bio_quoted, max_w=400, start_size=25, min_size=13, bold=True)
        _draw_y_center(d, 416, 385, bio_fit, f_bio, (241, 245, 249, 255))

        # 7. Box 1: Total AETH Cash
        _draw_y_center(d, 462, 466, "TOTAL AETH CASH:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        cash_fit, f_cash = _fit_text_in_box(d, total_cash_str, max_w=242, start_size=27, min_size=15, bold=True)
        _draw_y_center(d, 412, 514, cash_fit, f_cash, (74, 222, 128, 255))

        # 8. Box 2: Total Voice Time
        _draw_y_center(d, 748, 466, "TOTAL VOICE TIME:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        voice_fit, f_voice = _fit_text_in_box(d, total_voice_str, max_w=244, start_size=27, min_size=15, bold=True)
        _draw_y_center(d, 704, 514, voice_fit, f_voice, (103, 232, 249, 255))

        # 9. Box 3: Partner Status
        _draw_y_center(d, 996, 466, "PARTNER STATUS:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        part_val = partner_str if partner_str else "Single"
        part_fit, f_part = _fit_text_in_box(d, part_val, max_w=230, start_size=28, min_size=15, bold=True)
        _draw_y_center(d, 996, 514, part_fit, f_part, (244, 114, 182, 255))

        # 10. Status label
        _draw_y_center(d, 444, 603, st_lbl, _load_pil_font(20, bold=True), st_col)

        # 11. Tanggal gabung sejajar persis dengan 'Member Sejak' (y_center=604)
        join_fit, f_join = _fit_text_in_box(d, joined_str, max_w=210, start_size=21, min_size=13, bold=True)
        _draw_y_center(d, 726, 604, join_fit, f_join, (248, 250, 252, 255))

        # 12. Bottom-right server pill
        bsrv_fit, f_bsrv = _fit_text_in_box(d, (server_name or "SERVER").upper(), max_w=190, start_size=21, min_size=11, bold=True)
        _draw_xy_center(d, 1138, 602, bsrv_fit, f_bsrv, (235, 240, 248, 255))
        return img, st_col

    # Fallback jika profile_template.png tidak ditemukan
    W, H = 860, 320
    img = Image.new("RGBA", (W, H), (10, 15, 28, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, W - 16, H - 16), radius=18, fill=(17, 24, 42, 245), outline=(124, 58, 237, 180), width=2)
    av = _make_circular_avatar(avatar_bytes, 128)
    img.paste(av, (52, 56), av)
    d.text((220, 40), (display_name or "Member")[:24], font=_load_pil_font(28, bold=True), fill=(248, 250, 252, 255))
    d.text((220, 82), f'"{bio_text or "AETHERBOT MEMBER"}"'[:45], font=_load_pil_font(15), fill=(56, 189, 248, 255))
    d.text((220, 130), f"Level {level}  •  {total_cash_str}  •  {total_voice_str}", font=_load_pil_font(16, bold=True), fill=(226, 232, 240, 255))
    return img, st_col


def render_profile_card_png(**kwargs) -> io.BytesIO:
    img, st_col = _render_profile_base_image(**kwargs)
    d = ImageDraw.Draw(img)
    if img.size == (1280, 720):
        d.ellipse((414, 603 - 10, 434, 603 + 10), fill=st_col)
        d.rounded_rectangle((6, 6, 1274, 714), radius=20, outline=(168, 85, 247, 220), width=4)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    buf.seek(0)
    return buf


def render_profile_card_gif(**kwargs) -> io.BytesIO:
    """Render kartu profil beranimasi (rotating neon avatar ring, pulsing outer border, sparkles & status glow)."""
    base_rgba, st_col = _render_profile_base_image(**kwargs)
    # Resize ke 1024x576 agar ukuran GIF ringan & upload Discord super cepat tapi tetap tajam
    scale = 1024 / 1280.0 if base_rgba.size == (1280, 720) else 1.0
    if scale != 1.0:
        base_rgba = base_rgba.resize((1024, 576), Image.Resampling.LANCZOS)

    W, H = base_rgba.size
    cx = int(round(205 * scale))
    cy = int(round(322 * scale))
    r_in = int(round(112 * scale))
    r_out = int(round(120 * scale))
    st_x = int(round(424 * scale))
    st_y = int(round(603 * scale))
    st_r = int(round(8 * scale))

    sparkles = [
        (int(365 * scale), int(235 * scale), 0.0),
        (int(760 * scale), int(250 * scale), 1.3),
        (int(640 * scale), int(165 * scale), 2.5),
        (int(345 * scale), int(445 * scale), 3.7),
        (int(1190 * scale), int(160 * scale), 4.9),
        (int(860 * scale), int(380 * scale), 0.8),
    ]

    # Buat palet 256 warna bersama yang memberi bobot ekstra pada warna asli avatar agar foto profil tidak jadi abu-abu
    av_crop = base_rgba.crop((max(0, cx - r_in), max(0, cy - r_in), min(W, cx + r_in), min(H, cy + r_in))).convert("RGB")
    pal_canvas = base_rgba.convert("RGB").copy()
    pal_canvas.paste(av_crop.resize((360, 360), Image.Resampling.BILINEAR), (0, 0))
    shared_palette = pal_canvas.quantize(colors=256, method=Image.Quantize.MEDIANCUT)

    frames = []
    n_frames = 8
    for f_idx in range(n_frames):
        fr = base_rgba.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)

        ang = (f_idx / n_frames) * 360.0
        pulse = 0.5 + 0.5 * math.sin((f_idx / n_frames) * math.pi * 2)

        # 1. Efek border luar neon berdenyut + sudut glow
        b_alpha = int(145 + 100 * pulse)
        od.rounded_rectangle((3, 3, W - 4, H - 4), radius=18, outline=(168, 85, 247, b_alpha), width=5)
        od.rounded_rectangle((7, 7, W - 8, H - 8), radius=15, outline=(56, 189, 248, int(90 + 110 * (1.0 - pulse))), width=2)

        # 2. Ring neon berputar di sekitar avatar
        if scale != 1.0:
            od.arc((cx - r_in, cy - r_in, cx + r_in, cy + r_in), start=ang, end=ang + 115, fill=(56, 189, 248, 235), width=4)
            od.arc((cx - r_in, cy - r_in, cx + r_in, cy + r_in), start=ang + 180, end=ang + 295, fill=(244, 114, 182, 235), width=4)
            od.arc((cx - r_out, cy - r_out, cx + r_out, cy + r_out), start=-ang, end=-ang + 90, fill=(192, 132, 252, 180), width=3)

            # 3. Pulsing status dot glow
            glow_r = st_r + int(3 + 3 * pulse)
            od.ellipse((st_x - glow_r, st_y - glow_r, st_x + glow_r, st_y + glow_r), fill=(st_col[0], st_col[1], st_col[2], int(80 + 70 * pulse)))
            od.ellipse((st_x - st_r, st_y - st_r, st_x + st_r, st_y + st_r), fill=st_col)

        # 4. Sparkle twinkles
        for sx, sy, ph in sparkles:
            sp = 0.5 + 0.5 * math.sin((f_idx / n_frames) * math.pi * 2 + ph)
            sz = int(4 + 5 * sp)
            sa = int(90 + 165 * sp)
            od.line([(sx - sz, sy), (sx + sz, sy)], fill=(233, 213, 255, sa), width=2)
            od.line([(sx, sy - sz), (sx, sy + sz)], fill=(233, 213, 255, sa), width=2)
            od.ellipse((sx - 2, sy - 2, sx + 2, sy + 2), fill=(255, 255, 255, sa))

        composed = Image.alpha_composite(fr, ov).convert("RGB")
        frames.append(composed.quantize(palette=shared_palette, dither=Image.Dither.FLOYDSTEINBERG))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=120,
        loop=0,
    )
    buf.seek(0)
    return buf


def render_fish_catch_card_png(
    angler_name: str,
    fish_name: str,
    rarity: str,
    sell_price_str: str,
    rod_name: str,
    skill_level: int,
    avatar_bytes: bytes | None = None,
    species_key: str | None = None,
) -> io.BytesIO:
    """Render kartu tangkapan langka (Rare / Epic / Mythic / Legendary) 780x240 PNG dengan artwork museum."""
    import os
    W, H = 780, 240
    palette = {
        "rare": ((168, 85, 247, 255), "RARE CATCH"),
        "epic": ((249, 115, 22, 255), "EPIC CATCH"),
        "mythic": ((250, 204, 21, 255), "MYTHIC CATCH"),
        "legendary": ((244, 63, 94, 255), "LEGENDARY CATCH"),
    }
    accent, tag = palette.get(rarity, ((56, 189, 248, 255), "SPECIAL CATCH"))

    img = Image.new("RGBA", (W, H), (10, 15, 28, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=18, fill=(15, 22, 40, 255), outline=accent, width=3)

    # Cari artwork PNG museum (root maupun subfolder assets/*)
    art_path = ""
    if species_key:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        for folder in (
            os.path.join(base_dir, "assets"),
            os.path.join("/data/app", "assets"),
            "assets",
            base_dir,
            os.path.join(base_dir, "assets", "legend_fish"),
            os.path.join(base_dir, "assets", "rare_fish"),
            os.path.join(base_dir, "assets", "epic_fish"),
            os.path.join(base_dir, "assets", "mythic_fish"),
        ):
            cand = os.path.join(folder, f"{species_key}.png")
            if os.path.isfile(cand):
                art_path = cand
                break

    text_x = 318
    if art_path:
        try:
            cw, ch = 264, 186
            ax0, ay0 = 28, 27
            art_im = Image.open(art_path).convert("RGBA").resize((cw, ch), Image.Resampling.LANCZOS)
            c = 12
            poly = [
                (c, 0), (cw - c, 0), (cw, c), (cw, ch - c),
                (cw - c, ch), (c, ch), (0, ch - c), (0, c),
            ]
            mask = Image.new("L", (cw, ch), 0)
            ImageDraw.Draw(mask).polygon(poly, fill=255)
            img.paste(art_im, (ax0, ay0), mask)
        except Exception:
            art_path = ""

    if not art_path:
        text_x = 176
        av_size = 104
        d.ellipse((38, 54, 38 + av_size + 8, 54 + av_size + 8), fill=(12, 22, 46, 255), outline=accent, width=3)
        if species_key:
            try:
                sp_gif = render_fish_species_emoji_gif(species_key, size=64)
                sp_im = Image.open(io.BytesIO(sp_gif)).convert("RGBA").resize((92, 92), Image.Resampling.LANCZOS)
                img.paste(sp_im, (42 + (av_size - 92) // 2, 58 + (av_size - 92) // 2), sp_im)
            except Exception:
                av = _make_circular_avatar(avatar_bytes, av_size)
                img.paste(av, (42, 58), av)
        else:
            av = _make_circular_avatar(avatar_bytes, av_size)
            img.paste(av, (42, 58), av)

    f_xl = _load_pil_font(26, bold=True)
    f_md = _load_pil_font(16, bold=True)
    f_sm = _load_pil_font(13, bold=False)

    d.rounded_rectangle((text_x, 34, text_x + 158, 62), radius=12, fill=accent)
    d.text((text_x + 14, 41), tag, font=f_sm, fill=(10, 15, 28, 255))

    d.text((text_x, 76), fish_name[:26], font=f_xl, fill=(248, 250, 252, 255))
    d.text((text_x, 118), f"Nilai Jual Shop: {sell_price_str}", font=f_md, fill=(34, 197, 94, 255))
    d.text((text_x, 152), f"Pemancing: {angler_name[:20]}  •  {rod_name}", font=f_sm, fill=(148, 163, 184, 255))
    d.text((text_x, 178), f"Fishing Skill Lv.{skill_level}  •  Pajang di !museum atau !shop sell", font=f_sm, fill=(100, 116, 139, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    buf.seek(0)
    return buf


# =========================================
# ANIMATED FISHING ROD & FISH TIER EMOJIS
# =========================================

def render_fish_rod_emoji_gif(rod_key: str = "basic", size: int = 64) -> bytes:
    """Render 64x64 animated GIF emoji for each fishing rod tier."""
    palettes = {
        "basic": ((161, 98, 7, 255), (217, 119, 6, 255), (147, 197, 253, 255)),
        "carbon": ((51, 65, 85, 255), (56, 189, 248, 255), (186, 230, 253, 255)),
        "pro": ((109, 40, 217, 255), (34, 211, 238, 255), (224, 242, 254, 255)),
        "mythic": ((217, 119, 6, 255), (250, 204, 21, 255), (255, 255, 255, 255)),
        "celestial": ((79, 70, 229, 255), (192, 132, 252, 255), (244, 114, 182, 255)),
        "quantum": ((14, 116, 144, 255), (34, 211, 238, 255), (250, 204, 21, 255)),
        "sovereign": ((190, 18, 60, 255), (244, 63, 94, 255), (254, 240, 138, 255)),
    }
    shaft_c, accent_c, spark_c = palettes.get(rod_key, palettes["basic"])

    frames = []
    for f_idx in range(6):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        phase = math.sin((f_idx / 6.0) * math.pi * 2)
        bob_y = int(round(3 * phase))

        # Diagonal rod shaft
        d.line([(10, 54), (44, 12)], fill=shaft_c, width=6)
        d.line([(12, 52), (44, 12)], fill=accent_c, width=3)
        # Reel circle
        d.ellipse((14, 38, 26, 50), fill=accent_c, outline=(255, 255, 255, 220), width=1)
        # Fishing line & bobbing hook
        hx, hy = 48, 36 + bob_y
        d.line([(44, 12), (hx, hy)], fill=(226, 232, 240, 230), width=2)
        d.arc((hx - 5, hy, hx + 5, hy + 10), start=0, end=200, fill=spark_c, width=2)

        # Tier energy aura
        if rod_key in ("pro", "mythic", "celestial", "quantum", "sovereign"):
            sx = 44 + int(4 * math.cos(f_idx))
            sy = 12 + int(4 * math.sin(f_idx))
            d.line([(sx - 5, sy), (sx + 5, sy)], fill=spark_c, width=2)
            d.line([(sx, sy - 5), (sx, sy + 5)], fill=spark_c, width=2)
        if rod_key in ("mythic", "celestial", "quantum", "sovereign"):
            ring_c = (250, 204, 21, 220) if rod_key == "mythic" else ((192, 132, 252, 230) if rod_key == "celestial" else (34, 211, 238, 240))
            d.ellipse((39, 7, 49, 17), outline=ring_c, width=2)
        if rod_key in ("quantum", "sovereign"):
            d.ellipse((35, 3, 53, 21), outline=(250, 204, 21, 200), width=1)

        frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=150,
        loop=0,
        disposal=2,
        transparency=0,
    )
    return buf.getvalue()


def render_fish_tier_emoji_gif(rarity: str = "common", size: int = 64) -> bytes:
    """Render 64x64 animated GIF emoji for each fish rarity tier."""
    palettes = {
        "trash": ((100, 116, 139, 255), (148, 163, 184, 255), (203, 213, 225, 255)),
        "common": ((22, 163, 74, 255), (74, 222, 128, 255), (220, 252, 231, 255)),
        "uncommon": ((37, 99, 235, 255), (56, 189, 248, 255), (224, 242, 254, 255)),
        "rare": ((126, 34, 206, 255), (192, 132, 252, 255), (243, 232, 255, 255)),
        "epic": ((234, 88, 12, 255), (251, 146, 60, 255), (255, 237, 213, 255)),
        "mythic": ((202, 138, 4, 255), (250, 204, 21, 255), (255, 255, 255, 255)),
        "legendary": ((190, 18, 60, 255), (244, 63, 94, 255), (254, 240, 138, 255)),
    }
    dark_c, main_c, hi_c = palettes.get(rarity, palettes["common"])

    frames = []
    for f_idx in range(6):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        phase = math.sin((f_idx / 6.0) * math.pi * 2)
        dy = int(round(3 * phase))
        tail_wag = int(round(4 * math.cos((f_idx / 6.0) * math.pi * 2)))

        if rarity in ("mythic", "legendary"):
            # Glowing Void Pearl / Gem with pulsing aura
            r_glow = 22 + int(2 * phase)
            d.ellipse((32 - r_glow, 32 - r_glow, 32 + r_glow, 32 + r_glow), outline=main_c, width=3)
            d.polygon([(32, 10 + dy), (52, 32 + dy), (32, 54 + dy), (12, 32 + dy)], fill=dark_c, outline=main_c)
            d.polygon([(32, 16 + dy), (44, 32 + dy), (32, 48 + dy), (20, 32 + dy)], fill=hi_c)
        else:
            # Animated swimming fish body + wagging tail + bubbles
            cy = 34 + dy
            d.polygon([(16, cy), (6, cy - 10 + tail_wag), (6, cy + 10 + tail_wag)], fill=dark_c)
            d.ellipse((14, cy - 13, 52, cy + 13), fill=main_c, outline=hi_c, width=2)
            # Dorsal fin for rare/epic
            if rarity in ("rare", "epic"):
                d.polygon([(26, cy - 12), (34, cy - 22), (40, cy - 12)], fill=dark_c)
            # Eye
            d.ellipse((41, cy - 5, 47, cy + 1), fill=(15, 23, 42, 255))
            d.ellipse((43, cy - 4, 45, cy - 2), fill=(255, 255, 255, 255))
            # Rising bubble
            by = 18 - ((f_idx * 3) % 12)
            d.ellipse((50, by, 56, by + 6), outline=hi_c, width=2)

        frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=150,
        loop=0,
        disposal=2,
        transparency=0,
    )
    return buf.getvalue()


def render_fish_species_emoji_gif(species_key: str = "cyber_catfish", size: int = 64) -> bytes:
    """Render 64x64 animated GIF emoji tailored to each specific fish/trash species."""
    frames = []
    for f_idx in range(6):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        ang = (f_idx / 6.0) * math.pi * 2
        ph = math.sin(ang)
        cph = math.cos(ang)
        dy = int(round(3 * ph))
        dx = int(round(3 * cph))

        if species_key == "old_boot":
            # Sepatu Bot Lama: brown boot rocking + green stink/drip
            d.rectangle((22, 16 + dy, 38, 42 + dy), fill=(120, 82, 52, 255), outline=(72, 48, 30, 255), width=2)
            d.rounded_rectangle((18, 38 + dy, 50, 52 + dy), radius=6, fill=(101, 67, 42, 255), outline=(72, 48, 30, 255), width=2)
            d.rectangle((18, 50 + dy, 50, 55 + dy), fill=(55, 65, 81, 255))
            d.line((26, 24 + dy, 34, 24 + dy), fill=(180, 140, 100, 255), width=2)
            d.line((26, 30 + dy, 34, 30 + dy), fill=(180, 140, 100, 255), width=2)
            wy = 12 + ((f_idx * 4) % 14)
            d.ellipse((46, wy, 52, wy + 7), fill=(132, 204, 22, 220))

        elif species_key == "rusty_can":
            # Kaleng Karatan: grey tin can + rust patches + bubbles
            d.rounded_rectangle((18, 16 + dy, 46, 52 + dy), radius=5, fill=(148, 163, 184, 255), outline=(71, 85, 105, 255), width=2)
            d.ellipse((18, 13 + dy, 46, 21 + dy), fill=(203, 213, 225, 255), outline=(71, 85, 105, 255), width=2)
            d.line((18, 28 + dy, 46, 28 + dy), fill=(100, 116, 139, 255), width=2)
            d.line((18, 38 + dy, 46, 38 + dy), fill=(100, 116, 139, 255), width=2)
            d.ellipse((23, 30 + dy, 32, 39 + dy), fill=(180, 83, 9, 230))
            d.ellipse((35, 40 + dy, 43, 47 + dy), fill=(154, 52, 18, 230))
            by = 14 - ((f_idx * 3) % 10)
            d.ellipse((49, by, 55, by + 6), outline=(186, 230, 253, 255), width=2)

        elif species_key == "seaweed":
            # Rumput Laut Neon: 3 swaying glowing green blades
            for bx, col, h_off in [(20, (22, 163, 74, 255), 0), (32, (74, 222, 128, 255), -6), (44, (34, 197, 94, 255), 2)]:
                sw = int(round(5 * math.sin(ang + bx * 0.1)))
                pts = [(bx - 4, 56), (bx + sw - 3, 36 + h_off), (bx + sw + 2, 14 + h_off), (bx + sw + 6, 36 + h_off), (bx + 4, 56)]
                d.polygon(pts, fill=col)

        elif species_key == "cyber_catfish":
            # Lele Siber: dark-cyan catfish with glowing whiskers
            cy = 34 + dy
            d.polygon([(16, cy), (6, cy - 10 + dx), (6, cy + 10 + dx)], fill=(14, 116, 144, 255))
            d.ellipse((14, cy - 12, 50, cy + 12), fill=(6, 182, 212, 255), outline=(165, 243, 252, 255), width=2)
            d.ellipse((40, cy - 5, 46, cy + 1), fill=(15, 23, 42, 255))
            d.ellipse((42, cy - 4, 44, cy - 2), fill=(56, 189, 248, 255))
            # Cyber whiskers
            d.line((48, cy + 2, 59, cy - 4 + dy), fill=(103, 232, 249, 255), width=2)
            d.line((48, cy + 5, 60, cy + 7 - dy), fill=(103, 232, 249, 255), width=2)

        elif species_key == "neon_koi":
            # Koi Neon: orange & white koi swimming
            cy = 34 + dy
            d.polygon([(18, cy), (6, cy - 12 + dx), (9, cy), (6, cy + 12 + dx)], fill=(251, 146, 60, 255))
            d.ellipse((15, cy - 12, 52, cy + 12), fill=(255, 255, 255, 255), outline=(249, 115, 22, 255), width=2)
            d.ellipse((24, cy - 9, 38, cy + 6), fill=(249, 115, 22, 255))
            d.ellipse((40, cy - 8, 48, cy + 2), fill=(234, 88, 12, 255))
            d.ellipse((42, cy - 5, 47, cy), fill=(15, 23, 42, 255))

        elif species_key == "crystal_crab":
            # Kepiting Kristal: cyan/red-accent crystal crab snapping claws
            cy = 38 + int(round(2 * ph))
            snap = int(round(5 * abs(ph)))
            # Legs
            for lx in (-16, -12, 12, 16):
                d.line((32 + lx, cy + 4, 32 + lx + (6 if lx > 0 else -6), cy + 14), fill=(34, 211, 238, 255), width=3)
            # Claws
            d.ellipse((10, cy - 18 - snap, 22, cy - 6 - snap), fill=(103, 232, 249, 255), outline=(14, 116, 144, 255), width=2)
            d.ellipse((42, cy - 18 - snap, 54, cy - 6 - snap), fill=(103, 232, 249, 255), outline=(14, 116, 144, 255), width=2)
            # Shell
            d.ellipse((16, cy - 10, 48, cy + 12), fill=(6, 182, 212, 255), outline=(207, 250, 254, 255), width=2)
            d.ellipse((24, cy - 5, 29, cy), fill=(15, 23, 42, 255))
            d.ellipse((35, cy - 5, 40, cy), fill=(15, 23, 42, 255))

        elif species_key == "purple_puffer":
            # Buntal Ungu: pulsing spiky pufferfish
            r = 16 + int(round(3 * abs(ph)))
            cx, cy = 32, 32 + dy // 2
            for a_i in range(8):
                a = (a_i / 8.0) * math.pi * 2 + ang * 0.2
                sx, sy = cx + int((r + 7) * math.cos(a)), cy + int((r + 7) * math.sin(a))
                d.line((cx, cy, sx, sy), fill=(216, 180, 254, 255), width=3)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(168, 85, 247, 255), outline=(243, 232, 255, 255), width=2)
            d.ellipse((cx - 8, cy - 6, cx - 2, cy), fill=(15, 23, 42, 255))
            d.ellipse((cx + 2, cy - 6, cx + 8, cy), fill=(15, 23, 42, 255))
            d.ellipse((cx - 3, cy + 3, cx + 3, cy + 8), fill=(244, 114, 182, 255))

        elif species_key == "plasma_squid":
            # Cumi Plasma: bobbing neon pink/magenta squid
            cy = 24 + dy
            for tx in (22, 28, 36, 42):
                sw = int(round(4 * math.sin(ang + tx)))
                d.line((tx, cy + 12, tx + sw, 56), fill=(236, 72, 153, 255), width=4)
            d.polygon([(32, cy - 16), (18, cy + 8), (46, cy + 8)], fill=(219, 39, 119, 255), outline=(251, 207, 232, 255))
            d.ellipse((20, cy + 2, 44, cy + 16), fill=(244, 114, 182, 255))
            d.ellipse((25, cy + 6, 30, cy + 11), fill=(15, 23, 42, 255))
            d.ellipse((34, cy + 6, 39, cy + 11), fill=(15, 23, 42, 255))

        elif species_key == "cyber_shark":
            # Hiu Siber: steel blue shark with tall dorsal fin & cyber eye
            cy = 35 + dy
            d.polygon([(16, cy), (5, cy - 12 + dx), (5, cy + 12 + dx)], fill=(51, 65, 85, 255))
            d.polygon([(26, cy - 11), (35, cy - 26), (42, cy - 11)], fill=(71, 85, 105, 255))
            d.ellipse((14, cy - 13, 55, cy + 13), fill=(100, 116, 139, 255), outline=(226, 232, 240, 255), width=2)
            d.ellipse((43, cy - 5, 49, cy + 1), fill=(239, 68, 68, 255))
            d.line((40, cy + 6, 52, cy + 6), fill=(255, 255, 255, 255), width=2)

        elif species_key == "amethyst_octo":
            # Gurita Amethyst: purple octopus with waving tentacles
            cy = 26 + dy
            for tx in (14, 22, 32, 42, 50):
                sw = int(round(5 * math.sin(ang + tx * 0.2)))
                d.line((tx, cy + 10, tx + sw, 56), fill=(147, 51, 234, 255), width=4)
            d.ellipse((16, cy - 14, 48, cy + 14), fill=(168, 85, 247, 255), outline=(233, 213, 255, 255), width=2)
            d.ellipse((23, cy - 2, 29, cy + 4), fill=(15, 23, 42, 255))
            d.ellipse((35, cy - 2, 41, cy + 4), fill=(15, 23, 42, 255))
            d.ellipse((25, cy - 1, 27, cy + 1), fill=(255, 255, 255, 255))
            d.ellipse((37, cy - 1, 39, cy + 1), fill=(255, 255, 255, 255))

        elif species_key == "star_whale":
            # Paus Bintang: cosmic blue whale + water spout
            cy = 38 + dy
            # Water spout
            sp = int(round(4 * abs(ph)))
            d.line((40, cy - 14, 34, cy - 24 - sp), fill=(125, 211, 252, 255), width=3)
            d.line((40, cy - 14, 46, cy - 24 - sp), fill=(125, 211, 252, 255), width=3)
            d.polygon([(14, cy), (4, cy - 10 + dx), (4, cy + 10 + dx)], fill=(29, 78, 216, 255))
            d.ellipse((12, cy - 15, 56, cy + 15), fill=(37, 99, 235, 255), outline=(147, 197, 253, 255), width=2)
            d.ellipse((44, cy - 4, 49, cy + 1), fill=(255, 255, 255, 255))
            # Stars
            d.ellipse((24, cy - 6, 28, cy - 2), fill=(250, 204, 21, 255))
            d.ellipse((32, cy + 2, 36, cy + 6), fill=(250, 204, 21, 255))

        elif species_key == "sea_dragon":
            # Naga Laut Mini: emerald & gold undulating sea dragon
            pts = []
            for i in range(6):
                px = 10 + i * 9
                py = 34 + int(round(7 * math.sin(ang + i * 0.9)))
                pts.append((px, py))
            for px, py in pts[:-1]:
                d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(16, 185, 129, 255), outline=(110, 231, 183, 255))
            hx, hy = pts[-1]
            d.ellipse((hx - 9, hy - 9, hx + 9, hy + 9), fill=(5, 150, 105, 255), outline=(250, 204, 21, 255), width=2)
            d.polygon([(hx - 2, hy - 8), (hx + 4, hy - 18), (hx + 6, hy - 7)], fill=(250, 204, 21, 255))
            d.ellipse((hx + 1, hy - 4, hx + 5, hy), fill=(250, 204, 21, 255))

        elif species_key == "silver_shrimp":
            # Udang Perak: curved silver-pink shrimp + kicking tail & feelers
            cy = 34 + dy
            d.arc((16, cy - 12, 48, cy + 16), start=190, end=355, fill=(226, 232, 240, 255), width=9)
            d.ellipse((36, cy - 10, 48, cy + 2), fill=(203, 213, 225, 255), outline=(248, 250, 252, 255))
            d.polygon([(18, cy + 2), (10, cy + 10 + dx), (16, cy + 14 + dx)], fill=(244, 114, 182, 255))
            d.ellipse((41, cy - 6, 45, cy - 2), fill=(15, 23, 42, 255))
            d.line((46, cy - 4, 58, cy - 12 + dy), fill=(241, 245, 249, 255), width=2)
            d.line((46, cy - 2, 57, cy + 3 - dy), fill=(241, 245, 249, 255), width=2)

        elif species_key == "pearl_clam":
            # Kerang Mutiara: opening/closing shell revealing glowing pearl
            open_gap = int(round(6 * abs(ph)))
            d.chord((12, 26, 52, 54), start=0, end=180, fill=(244, 114, 182, 255), outline=(251, 207, 232, 255), width=2)
            d.ellipse((25, 27 - open_gap // 2, 39, 41 - open_gap // 2), fill=(255, 255, 255, 255), outline=(186, 230, 253, 255), width=2)
            d.chord((12, 16 - open_gap, 52, 42 - open_gap), start=180, end=360, fill=(236, 72, 153, 255), outline=(251, 207, 232, 255), width=2)

        elif species_key == "electric_eel":
            # Belut Listrik: yellow-cyan undulating eel + electric sparks
            pts = [(8 + i * 9, 34 + int(round(8 * math.sin(ang + i * 0.9)))) for i in range(6)]
            for px, py in pts[:-1]:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(250, 204, 21, 255), outline=(56, 189, 248, 255), width=2)
            hx, hy = pts[-1]
            d.ellipse((hx - 8, hy - 7, hx + 8, hy + 7), fill=(234, 179, 8, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((hx + 1, hy - 3, hx + 5, hy + 1), fill=(15, 23, 42, 255))
            if f_idx % 2 == 0:
                d.line((26, 14, 32, 20, 28, 24), fill=(56, 189, 248, 255), width=2)

        elif species_key == "coral_seahorse":
            # Kuda Laut Koral: orange-coral S-shaped seahorse bobbing
            cy = 34 + dy
            d.ellipse((24, cy - 18, 42, cy - 2), fill=(251, 113, 133, 255), outline=(254, 205, 211, 255), width=2)
            d.line((40, cy - 10, 50, cy - 8), fill=(251, 113, 133, 255), width=5)
            d.ellipse((22, cy - 4, 38, cy + 16), fill=(244, 63, 94, 255), outline=(254, 205, 211, 255), width=2)
            d.arc((24, cy + 10, 40, cy + 24), start=270, end=140, fill=(244, 63, 94, 255), width=5)
            d.ellipse((32, cy - 13, 37, cy - 8), fill=(15, 23, 42, 255))

        elif species_key == "blue_lobster":
            # Lobster Biru: cobalt blue lobster snapping front claws
            cy = 36 + dy // 2
            snap = int(round(4 * abs(ph)))
            d.ellipse((20, cy - 8, 44, cy + 14), fill=(37, 99, 235, 255), outline=(147, 197, 253, 255), width=2)
            d.polygon([(24, cy + 12), (40, cy + 12), (44, cy + 22), (20, cy + 22)], fill=(29, 78, 216, 255))
            d.ellipse((10, cy - 20 - snap, 22, cy - 6 - snap), fill=(59, 130, 246, 255), outline=(191, 219, 254, 255), width=2)
            d.ellipse((42, cy - 20 - snap, 54, cy - 6 - snap), fill=(59, 130, 246, 255), outline=(191, 219, 254, 255), width=2)
            d.ellipse((26, cy - 5, 30, cy - 1), fill=(15, 23, 42, 255))
            d.ellipse((34, cy - 5, 38, cy - 1), fill=(15, 23, 42, 255))

        elif species_key == "emerald_turtle":
            # Penyu Zamrud: emerald green sea turtle paddling flippers
            cy = 34 + dy
            flap = int(round(5 * ph))
            d.ellipse((14, cy - 18 + flap, 28, cy - 4 + flap), fill=(16, 185, 129, 255))
            d.ellipse((36, cy - 18 - flap, 50, cy - 4 - flap), fill=(16, 185, 129, 255))
            d.ellipse((18, cy - 12, 46, cy + 16), fill=(5, 150, 105, 255), outline=(167, 243, 208, 255), width=2)
            d.ellipse((26, cy - 22, 38, cy - 10), fill=(52, 211, 153, 255))
            d.ellipse((28, cy - 18, 31, cy - 15), fill=(15, 23, 42, 255))
            d.ellipse((33, cy - 18, 36, cy - 15), fill=(15, 23, 42, 255))

        elif species_key == "prism_dolphin":
            # Lumba-lumba Prisma: leaping cyan-violet dolphin
            cy = 34 + dy
            d.polygon([(14, cy + 4), (4, cy - 6 + dx), (7, cy + 12 + dx)], fill=(56, 189, 248, 255))
            d.polygon([(28, cy - 10), (35, cy - 22), (40, cy - 9)], fill=(168, 85, 247, 255))
            d.ellipse((12, cy - 11, 50, cy + 11), fill=(56, 189, 248, 255), outline=(224, 242, 254, 255), width=2)
            d.line((46, cy + 2, 57, cy + 4), fill=(125, 211, 252, 255), width=6)
            d.ellipse((41, cy - 5, 46, cy), fill=(15, 23, 42, 255))

        elif species_key == "thunder_ray":
            # Pari Halilintar: flapping manta ray with glowing tail
            cy = 32 + dy
            wing = int(round(6 * ph))
            d.polygon([(32, cy - 12), (8, cy - wing), (22, cy + 12), (42, cy + 12), (56, cy + wing)], fill=(30, 64, 175, 255), outline=(147, 197, 253, 255))
            d.line((32, cy + 12, 32 + dx, 58), fill=(250, 204, 21, 255), width=3)
            d.ellipse((26, cy - 4, 30, cy), fill=(250, 204, 21, 255))
            d.ellipse((34, cy - 4, 38, cy), fill=(250, 204, 21, 255))

        elif species_key == "lava_angler":
            # Anglerfish Magma: dark-red deep-sea fish with glowing lava lure
            cy = 36 + dy
            d.polygon([(16, cy), (6, cy - 10 + dx), (6, cy + 10 + dx)], fill=(153, 27, 27, 255))
            d.ellipse((14, cy - 14, 50, cy + 14), fill=(185, 28, 28, 255), outline=(251, 146, 60, 255), width=2)
            d.arc((32, cy - 26, 56, cy - 4), start=180, end=350, fill=(251, 146, 60, 255), width=2)
            r_lure = 4 + (f_idx % 2)
            d.ellipse((52 - r_lure, cy - 16 - r_lure, 52 + r_lure, cy - 16 + r_lure), fill=(250, 204, 21, 255))
            d.ellipse((39, cy - 6, 45, cy), fill=(254, 240, 138, 255))

        elif species_key == "frost_narwhal":
            # Narwhal Es: icy blue whale with golden-ice spiral tusk
            cy = 36 + dy
            d.polygon([(14, cy), (4, cy - 9 + dx), (4, cy + 9 + dx)], fill=(14, 165, 233, 255))
            d.ellipse((12, cy - 13, 46, cy + 13), fill=(125, 211, 252, 255), outline=(240, 249, 255, 255), width=2)
            d.polygon([(44, cy - 4), (61, cy - 10), (44, cy + 1)], fill=(224, 242, 254, 255))
            d.ellipse((36, cy - 4, 41, cy + 1), fill=(15, 23, 42, 255))

        elif species_key == "crimson_hydra":
            # Hydra Samudra: 3-headed crimson sea serpent
            for hx, hy_off in [(18, dy), (32, -dy), (46, dy)]:
                d.line((32, 54, hx, 24 + hy_off), fill=(185, 28, 28, 255), width=6)
                d.ellipse((hx - 7, 14 + hy_off, hx + 7, 28 + hy_off), fill=(220, 38, 38, 255), outline=(254, 202, 202, 255), width=2)
                d.ellipse((hx - 2, 18 + hy_off, hx + 2, 22 + hy_off), fill=(250, 204, 21, 255))

        elif species_key == "abyss_leviathan":
            # Leviathan Abyss: massive abyssal blue-gold sea monster with glowing aura
            cy = 34 + dy
            d.ellipse((8, 8, 56, 56), outline=(56, 189, 248, 220), width=2)
            d.polygon([(16, cy), (6, cy - 12 + dx), (6, cy + 12 + dx)], fill=(30, 58, 138, 255))
            d.ellipse((14, cy - 14, 52, cy + 14), fill=(29, 78, 216, 255), outline=(250, 204, 21, 255), width=2)
            d.polygon([(26, cy - 13), (32, cy - 23), (38, cy - 13)], fill=(250, 204, 21, 255))
            d.ellipse((41, cy - 5, 47, cy + 1), fill=(250, 204, 21, 255))

        elif species_key == "golden_kraken":
            # Kraken Emas: royal gold kraken with waving tentacles
            cy = 24 + dy
            for tx in (12, 21, 32, 43, 52):
                sw = int(round(5 * math.sin(ang + tx * 0.2)))
                d.line((tx, cy + 10, tx + sw, 56), fill=(217, 119, 6, 255), width=4)
            d.ellipse((15, cy - 14, 49, cy + 14), fill=(250, 204, 21, 255), outline=(254, 249, 195, 255), width=2)
            d.ellipse((23, cy - 2, 28, cy + 3), fill=(15, 23, 42, 255))
            d.ellipse((36, cy - 2, 41, cy + 3), fill=(15, 23, 42, 255))

        elif species_key == "celestial_phoenix_fish":
            # Koi Phoenix Kosmik: fiery gold-magenta cosmic koi with flame tail
            cy = 34 + dy
            d.polygon([(18, cy), (4, cy - 14 + dx), (10, cy), (4, cy + 14 - dx)], fill=(244, 63, 94, 255))
            d.ellipse((15, cy - 12, 52, cy + 12), fill=(251, 146, 60, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((24, cy - 8, 38, cy + 6), fill=(250, 204, 21, 255))
            d.ellipse((41, cy - 5, 47, cy + 1), fill=(255, 255, 255, 255))
            if f_idx % 2 == 0:
                d.ellipse((46, 10, 52, 16), fill=(254, 240, 138, 255))

        elif species_key == "aether_god_whale":
            # Paus Dewa Aether: crimson-gold celestial whale with halo & star aura
            cy = 36 + dy
            d.ellipse((6, 6, 58, 58), outline=(244, 63, 94, 230), width=2)
            d.ellipse((24, cy - 22, 42, cy - 15), outline=(250, 204, 21, 255), width=2)
            d.polygon([(14, cy), (4, cy - 11 + dx), (4, cy + 11 + dx)], fill=(190, 18, 60, 255))
            d.ellipse((12, cy - 14, 54, cy + 14), fill=(225, 29, 72, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((42, cy - 4, 48, cy + 2), fill=(254, 240, 138, 255))
            if f_idx % 2 == 0:
                d.ellipse((22, cy - 6, 26, cy - 2), fill=(255, 255, 255, 255))

        elif species_key == "neptune_serpent":
            # Ular Laut Neptunus: cyan-emerald royal sea serpent with golden trident crest
            d.ellipse((6, 6, 58, 58), outline=(56, 189, 248, 220), width=2)
            pts = [(10 + i * 9, 34 + int(round(8 * math.sin(ang + i * 0.9)))) for i in range(6)]
            for px, py in pts[:-1]:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(14, 165, 233, 255), outline=(250, 204, 21, 255), width=2)
            hx, hy = pts[-1]
            d.ellipse((hx - 9, hy - 9, hx + 9, hy + 9), fill=(2, 132, 199, 255), outline=(254, 240, 138, 255), width=2)
            d.polygon([(hx - 3, hy - 9), (hx + 2, hy - 18), (hx + 6, hy - 8)], fill=(250, 204, 21, 255))
            d.ellipse((hx + 1, hy - 4, hx + 5, hy), fill=(254, 240, 138, 255))

        elif species_key == "eclipse_megalodon":
            # Megalodon Gerhana: obsidian-crimson giant shark with solar eclipse ring
            cy = 36 + dy
            d.ellipse((7, 7, 57, 57), outline=(249, 115, 22, 230), width=2)
            d.polygon([(15, cy), (4, cy - 13 + dx), (4, cy + 13 + dx)], fill=(30, 41, 59, 255))
            d.polygon([(26, cy - 12), (35, cy - 26), (42, cy - 12)], fill=(225, 29, 72, 255))
            d.ellipse((13, cy - 13, 55, cy + 13), fill=(51, 65, 85, 255), outline=(244, 63, 94, 255), width=2)
            d.ellipse((43, cy - 5, 49, cy + 1), fill=(250, 204, 21, 255))
            d.line((40, cy + 6, 52, cy + 6), fill=(254, 240, 138, 255), width=2)

        elif species_key == "aether_core_phoenix":
            # Phoenix Inti Aether: radiant golden-crimson sea phoenix flapping wings
            cy = 34 + dy
            flap = int(round(7 * ph))
            d.ellipse((6, 6, 58, 58), outline=(250, 204, 21, 230), width=2)
            d.polygon([(32, cy), (8, cy - 14 - flap), (16, cy + 6)], fill=(244, 63, 94, 255))
            d.polygon([(32, cy), (56, cy - 14 - flap), (48, cy + 6)], fill=(244, 63, 94, 255))
            d.ellipse((23, cy - 14, 41, cy + 12), fill=(250, 204, 21, 255), outline=(255, 255, 255, 255), width=2)
            d.ellipse((28, cy - 9, 32, cy - 5), fill=(15, 23, 42, 255))
            d.ellipse((34, cy - 9, 38, cy - 5), fill=(15, 23, 42, 255))

        elif species_key == "chronos_dragon":
            # Naga Waktu Chronos: cosmic gold-violet undulating time dragon + clock ring
            d.ellipse((8, 8, 56, 56), outline=(250, 204, 21, 220), width=2)
            pts = [(10 + i * 9, 34 + int(round(7 * math.sin(ang + i * 0.9)))) for i in range(6)]
            for px, py in pts[:-1]:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(147, 51, 234, 255), outline=(250, 204, 21, 255), width=2)
            hx, hy = pts[-1]
            d.ellipse((hx - 9, hy - 9, hx + 9, hy + 9), fill=(244, 63, 94, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((hx + 1, hy - 4, hx + 5, hy), fill=(254, 240, 138, 255))

        elif species_key == "eternal_world_koi":
            # Koi Abadi Semesta: radiant rainbow-gold koi with orbiting star sparkles
            cy = 34 + dy
            d.ellipse((6, 6, 58, 58), outline=(254, 240, 138, 220), width=2)
            d.polygon([(18, cy), (4, cy - 14 + dx), (10, cy), (4, cy + 14 - dx)], fill=(250, 204, 21, 255))
            d.ellipse((15, cy - 12, 52, cy + 12), fill=(244, 63, 94, 255), outline=(255, 255, 255, 255), width=2)
            d.ellipse((25, cy - 8, 38, cy + 5), fill=(56, 189, 248, 255))
            d.ellipse((41, cy - 5, 47, cy + 1), fill=(255, 255, 255, 255))
            sx = 32 + int(22 * math.cos(ang))
            sy = 32 + int(22 * math.sin(ang))
            d.ellipse((sx - 3, sy - 3, sx + 3, sy + 3), fill=(254, 240, 138, 255))

        elif species_key == "poseidon_crown":
            # Mahkota Poseidon: golden crown + cyan gems + sparkle
            cy = 34 + dy
            d.polygon([(12, cy + 12), (10, cy - 10), (22, cy), (32, cy - 16), (42, cy), (54, cy - 10), (52, cy + 12)], fill=(234, 179, 8, 255), outline=(254, 240, 138, 255))
            d.rectangle((12, cy + 10, 52, cy + 17), fill=(202, 138, 4, 255))
            d.ellipse((29, cy - 3, 35, cy + 3), fill=(56, 189, 248, 255))
            if f_idx % 2 == 0:
                d.ellipse((48, 10, 54, 16), fill=(255, 255, 255, 255))

        else:
            # Mutiara Void (void_pearl) / fallback: glowing void pearl in shell
            r_glow = 20 + int(round(3 * ph))
            d.ellipse((32 - r_glow, 32 - r_glow, 32 + r_glow, 32 + r_glow), outline=(192, 132, 252, 255), width=3)
            d.chord((12, 22 + dy, 52, 56 + dy), start=0, end=180, fill=(88, 28, 135, 255), outline=(216, 180, 254, 255), width=2)
            d.ellipse((22, 18 + dy, 42, 38 + dy), fill=(233, 213, 255, 255), outline=(168, 85, 247, 255), width=2)
            d.ellipse((26, 22 + dy, 33, 29 + dy), fill=(255, 255, 255, 255))

        frames.append(img.convert("P", palette=Image.Palette.ADAPTIVE))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=150,
        loop=0,
        disposal=2,
        transparency=0,
    )
    return buf.getvalue()
