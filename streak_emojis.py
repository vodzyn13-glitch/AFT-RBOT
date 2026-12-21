import asyncio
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
    "divine": {
        "emoji_name": "aether_ring_divine",
        "fallback": "🕊️",
        "band": (186, 230, 253),
        "band_hi": (240, 249, 255),
        "gem": (56, 189, 248),
        "core": (255, 255, 255),
        "level": 4,
    },
    "astral": {
        "emoji_name": "aether_ring_astral",
        "fallback": "🌌",
        "band": (165, 180, 252),
        "band_hi": (224, 231, 255),
        "gem": (129, 140, 248),
        "core": (255, 255, 255),
        "level": 4,
    },
    "transcendent": {
        "emoji_name": "aether_ring_trans",
        "fallback": "🔮",
        "band": (216, 180, 254),
        "band_hi": (245, 208, 254),
        "gem": (192, 132, 252),
        "core": (255, 255, 255),
        "level": 4,
    },
    "primordial": {
        "emoji_name": "aether_ring_primor",
        "fallback": "☄️",
        "band": (253, 186, 116),
        "band_hi": (255, 237, 213),
        "gem": (249, 115, 22),
        "core": (255, 255, 255),
        "level": 4,
    },
    "sovereign": {
        "emoji_name": "aether_ring_sov",
        "fallback": "⚜️",
        "band": (253, 224, 71),
        "band_hi": (254, 249, 195),
        "gem": (255, 255, 255),
        "core": (250, 204, 21),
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
    "divine_rod": {"emoji_name": "aether_rod_divine", "fallback": "✨"},
    "transcendent_rod": {"emoji_name": "aether_rod_transcendent", "fallback": "🌠"},
    "primordial_rod": {"emoji_name": "aether_rod_primordial", "fallback": "☄️"},
}

FISH_TIER_EMOJI_SPECS = {
    "trash": {"emoji_name": "aether_fish_trash", "fallback": "🥾"},
    "common": {"emoji_name": "aether_fish_common", "fallback": "🐟"},
    "uncommon": {"emoji_name": "aether_fish_uncommon", "fallback": "💠"},
    "rare": {"emoji_name": "aether_fish_rare", "fallback": "🦈"},
    "epic": {"emoji_name": "aether_fish_epic", "fallback": "🐋"},
    "mythic": {"emoji_name": "aether_fish_mythic", "fallback": "💎"},
    "legendary": {"emoji_name": "aether_fish_legendary", "fallback": "🌠"},
    "divine": {"emoji_name": "aether_fish_divine", "fallback": "✨"},
    "transcendent": {"emoji_name": "aether_fish_transcendent", "fallback": "🌌"},
    "primordial": {"emoji_name": "aether_fish_primordial", "fallback": "☄️"},
    "secret": {"emoji_name": "aether_fish_secret", "fallback": "❓"},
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
    "neon_seahorse": {"emoji_name": "aether_sp_neon_seahorse", "fallback": "🪸"},
    "sapphire_marlin": {"emoji_name": "aether_sp_sapphire_marlin", "fallback": "🗡️"},
    "obsidian_barracuda": {"emoji_name": "aether_sp_obsidian_barracuda", "fallback": "🔪"},
    "cobalt_manta": {"emoji_name": "aether_sp_cobalt_manta", "fallback": "🪽"},
    "opal_nautilus": {"emoji_name": "aether_sp_opal_nautilus", "fallback": "🐚"},
    "crimson_swordfish": {"emoji_name": "aether_sp_crimson_swordfish", "fallback": "⚔️"},
    "aurora_jelly": {"emoji_name": "aether_sp_aurora_jelly", "fallback": "🪼"},
    # Epic
    "star_whale": {"emoji_name": "aether_sp_whale", "fallback": "🐋"},
    "lava_angler": {"emoji_name": "aether_sp_angler", "fallback": "🏮"},
    "frost_narwhal": {"emoji_name": "aether_sp_narwhal", "fallback": "🦄"},
    "sea_dragon": {"emoji_name": "aether_sp_dragon", "fallback": "🐉"},
    "crimson_hydra": {"emoji_name": "aether_sp_hydra", "fallback": "🐍"},
    "storm_kraken": {"emoji_name": "aether_sp_storm_kraken", "fallback": "⛈️"},
    "void_ray": {"emoji_name": "aether_sp_void_ray", "fallback": "🦇"},
    "phantom_shark": {"emoji_name": "aether_sp_phantom_shark", "fallback": "👻"},
    "prism_leviathan": {"emoji_name": "aether_sp_prism_leviathan", "fallback": "🌈"},
    "emerald_basilisk": {"emoji_name": "aether_sp_emerald_basilisk", "fallback": "🦎"},
    "solar_angler": {"emoji_name": "aether_sp_solar_angler", "fallback": "🌞"},
    "glacial_wyrm": {"emoji_name": "aether_sp_glacial_wyrm", "fallback": "❄️"},
    # Mythic
    "poseidon_crown": {"emoji_name": "aether_sp_crown", "fallback": "👑"},
    "abyss_leviathan": {"emoji_name": "aether_sp_leviathan", "fallback": "🌊"},
    "void_pearl": {"emoji_name": "aether_sp_pearl", "fallback": "💎"},
    "golden_kraken": {"emoji_name": "aether_sp_kraken", "fallback": "🐙"},
    "celestial_phoenix_fish": {"emoji_name": "aether_sp_phoenix_koi", "fallback": "🔥"},
    "eclipse_serpent": {"emoji_name": "aether_sp_eclipse_serpent", "fallback": "🐍"},
    "boss_abyssal_leviathan": {"emoji_name": "aether_boss_leviathan", "fallback": "🐉"},
    "boss_void_kraken": {"emoji_name": "aether_boss_kraken", "fallback": "🐙"},
    "boss_chronos_megalodon": {"emoji_name": "aether_boss_megalodon", "fallback": "🦈"},
    # Legendary (6)
    "aether_god_whale": {"emoji_name": "aether_sp_god_whale", "fallback": "🐳"},
    "neptune_serpent": {"emoji_name": "aether_sp_neptune_serp", "fallback": "🐍"},
    "chronos_dragon": {"emoji_name": "aether_sp_chronos_dragon", "fallback": "🐲"},
    "eclipse_megalodon": {"emoji_name": "aether_sp_eclipse_mega", "fallback": "🦈"},
    "eternal_world_koi": {"emoji_name": "aether_sp_eternal_koi", "fallback": "✨"},
    "aether_core_phoenix": {"emoji_name": "aether_sp_core_phoenix", "fallback": "🦅"},
    # Divine (6)
    "seraphim_ray": {"emoji_name": "aether_sp_seraphim_ray", "fallback": "🪽"},
    "aurelia_jelly": {"emoji_name": "aether_sp_aurelia_jelly", "fallback": "🪼"},
    "valkyrie_marlin": {"emoji_name": "aether_sp_valkyrie_marlin", "fallback": "🗡️"},
    "solaris_turtle": {"emoji_name": "aether_sp_solaris_turtle", "fallback": "🐢"},
    "zephyr_koi": {"emoji_name": "aether_sp_zephyr_koi", "fallback": "✨"},
    "archangel_whale": {"emoji_name": "aether_sp_archangel_whale", "fallback": "🐋"},
    # Transcendent (6)
    "nebula_leviathan": {"emoji_name": "aether_sp_nebula_lev", "fallback": "🌌"},
    "pulsar_shark": {"emoji_name": "aether_sp_pulsar_shark", "fallback": "🦈"},
    "astral_hydra": {"emoji_name": "aether_sp_astral_hydra", "fallback": "🐍"},
    "quasar_kraken": {"emoji_name": "aether_sp_quasar_kraken", "fallback": "🐙"},
    "infinity_serpent": {"emoji_name": "aether_sp_infinity_serp", "fallback": "♾️"},
    "galaxy_phoenix_koi": {"emoji_name": "aether_sp_galaxy_koi", "fallback": "🌠"},
    # Primordial (6)
    "genesis_megalodon": {"emoji_name": "aether_sp_genesis_mega", "fallback": "☄️"},
    "chaos_behemoth": {"emoji_name": "aether_sp_chaos_behem", "fallback": "🔥"},
    "titan_world_turtle": {"emoji_name": "aether_sp_titan_turtle", "fallback": "🌍"},
    "eternity_dragon": {"emoji_name": "aether_sp_eternity_drag", "fallback": "🐉"},
    "omega_leviathan": {"emoji_name": "aether_sp_omega_lev", "fallback": "⚡"},
    "origin_aether_god": {"emoji_name": "aether_sp_origin_god", "fallback": "👑"},
    # Secret (6)
    "glitch_phantom_koi": {"emoji_name": "aether_sp_glitch_koi", "fallback": "❓"},
    "null_leviathan": {"emoji_name": "aether_sp_null_lev", "fallback": "🌀"},
    "eclipse_void_monarch": {"emoji_name": "aether_sp_void_monarch", "fallback": "🌑"},
    "singularity_phoenix": {"emoji_name": "aether_sp_sing_phoenix", "fallback": "♾️"},
    "paradox_eternal_koi": {"emoji_name": "aether_sp_paradox_koi", "fallback": "🎭"},
    "zero_aether_sovereign": {"emoji_name": "aether_sp_zero_sov", "fallback": "🕳️"},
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
            gif_bytes = await asyncio.to_thread(render_frozen_fire_emoji_gif) if name == "aether_fire_frozen" else await asyncio.to_thread(render_fire_emoji_gif, *colors)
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
            gif_bytes = await asyncio.to_thread(render_ring_emoji_gif, r_key)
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
            gif_bytes = await asyncio.to_thread(render_stock_emoji_gif, s_key)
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
            gif_bytes = await asyncio.to_thread(render_fish_rod_emoji_gif, fr_key)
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
            gif_bytes = await asyncio.to_thread(render_fish_tier_emoji_gif, ft_key)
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
            gif_bytes = await asyncio.to_thread(render_fish_species_emoji_gif, sp_key)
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
    """Kartu profil streak dengan upgrade otomatis, soft glass shimmer, neon bloom, progress bar milestone & auto-fit text."""
    try:
        from streak_card_luxury import render_luxury_streak_card_gif_sync
        return render_luxury_streak_card_gif_sync(
            name1=name1, name2=name2,
            av1_bytes=av1_bytes, av2_bytes=av2_bytes,
            count=count, tier_name=tier_name,
            relation_label=relation_label, created_str=created_str,
            interactions=interactions, lv1=lv1, lv2=lv2,
            cash1=cash1, cash2=cash2, is_frozen=is_frozen,
        )
    except Exception:
        pass
    W, H = 760, 382
    if is_frozen:
        outer_rgb, mid_rgb, core_rgb = FIRE_EMOJI_SPECS["aether_fire_frozen"]
    else:
        _, outer_rgb, mid_rgb, core_rgb = _tier_colors_for_count(count)

    # Tier & Next Milestone calculation
    milestones = [
        (3, "KUNING"),
        (10, "ORANYE"),
        (30, "MERAH"),
        (100, "PINK"),
        (200, "UNGU"),
        (365, "IMMORTAL"),
    ]
    if count >= 365:
        tier_lvl, prev_m, next_m, next_lbl = 7, 365, 365, "IMMORTAL"
    elif count >= 200:
        tier_lvl, prev_m, next_m, next_lbl = 6, 200, 365, "IMMORTAL"
    elif count >= 100:
        tier_lvl, prev_m, next_m, next_lbl = 5, 100, 200, "UNGU"
    elif count >= 30:
        tier_lvl, prev_m, next_m, next_lbl = 4, 30, 100, "PINK"
    elif count >= 10:
        tier_lvl, prev_m, next_m, next_lbl = 3, 10, 30, "MERAH"
    elif count >= 3:
        tier_lvl, prev_m, next_m, next_lbl = 2, 3, 10, "ORANYE"
    else:
        tier_lvl, prev_m, next_m, next_lbl = 1, 0, 3, "KUNING"

    if next_m > prev_m:
        prog_ratio = max(0.0, min(1.0, (count - prev_m) / float(next_m - prev_m)))
    else:
        prog_ratio = 1.0

    gold_rgb = (255, 220, 95)
    accent_rgb = gold_rgb if tier_lvl >= 7 else core_rgb

    def _fit_text(draw_obj: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 9, bold: bool = True):
        txt = str(text or "")
        for sz in range(start_sz, min_sz - 1, -1):
            fnt = _load_pil_font(sz, bold=bold)
            bb = draw_obj.textbbox((0, 0), txt, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return txt, fnt, bb[2] - bb[0], bb[3] - bb[1]
        fnt = _load_pil_font(min_sz, bold=bold)
        trimmed = txt
        while len(trimmed) > 2:
            cand = trimmed + "…"
            bb = draw_obj.textbbox((0, 0), cand, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return cand, fnt, bb[2] - bb[0], bb[3] - bb[1]
            trimmed = trimmed[:-1]
        bb = draw_obj.textbbox((0, 0), trimmed, font=fnt)
        return trimmed, fnt, bb[2] - bb[0], bb[3] - bb[1]

    # Rounded card interior mask (for clipping soft glass sweep cleanly)
    card_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle((14, 14, W - 14, H - 14), radius=22, fill=255)

    # 1. Background gradient + subtle cyber grid
    bg = Image.new("RGBA", (W, H), (8, 6, 18, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(8 + outer_rgb[0] * 0.10 * (1 - t)),
            int(6 + outer_rgb[1] * 0.08 * t),
            int(22 + outer_rgb[2] * 0.12 * (1 - t)),
            255,
        ))
    grid_alpha = 9 + tier_lvl * 3
    for gx in range(0, W, 38):
        bdraw.line([(gx, 0), (gx, H)], fill=(*mid_rgb, grid_alpha), width=1)
    for gy in range(0, H, 32):
        bdraw.line([(0, gy), (W, gy)], fill=(*mid_rgb, grid_alpha), width=1)

    # 2. Ambient glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 175, 6, W // 2 + 175, 258), fill=(*mid_rgb, min(160, 75 + tier_lvl * 12)))
    gd.ellipse((W // 2 - 98, 42, W // 2 + 98, 218), fill=(*core_rgb, 55 + tier_lvl * 7))
    gd.ellipse((42, 42, 222, 222), fill=(*outer_rgb, 58 + tier_lvl * 8))
    gd.ellipse((W - 222, 42, W - 42, 222), fill=(*outer_rgb, 58 + tier_lvl * 8))
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    bg = Image.alpha_composite(bg, glow)

    # 3. Progressive Outer Box Frame (upgrades per tier!)
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    box_w = 2 if tier_lvl <= 2 else (3 if tier_lvl <= 5 else 4)
    ud.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, fill=(10, 8, 24, 178), outline=(*mid_rgb, 150 + tier_lvl * 14), width=box_w)

    if tier_lvl >= 2:
        ud.rounded_rectangle((18, 18, W - 18, H - 18), radius=19, outline=(*core_rgb, 65 + tier_lvl * 12), width=1)
    if tier_lvl >= 5:
        ud.rounded_rectangle((23, 23, W - 23, H - 23), radius=15, outline=(*gold_rgb, 85 if tier_lvl == 7 else 48), width=1)

    c_len = 18 + tier_lvl * 3
    for (cx0, cy0, dx, dy) in [(12, 12, 1, 1), (W - 12, 12, -1, 1), (12, H - 12, 1, -1), (W - 12, H - 12, -1, -1)]:
        c_col = gold_rgb if tier_lvl >= 7 else core_rgb
        ud.line([(cx0, cy0 + dy * c_len), (cx0, cy0), (cx0 + dx * c_len, cy0)], fill=(*c_col, 240), width=2 + (1 if tier_lvl >= 4 else 0))
        if tier_lvl >= 5:
            ox, oy = cx0 + dx * 12, cy0 + dy * 12
            ud.polygon([(ox, oy - 5), (ox + 5, oy), (ox, oy + 5), (ox - 5, oy)], fill=(*c_col, 235))

    if is_frozen:
        for ix in range(36, W - 36, 34):
            ih = 10 + ((ix * 7) % 12)
            ud.polygon([(ix - 5, 13), (ix + 5, 13), (ix, 13 + ih)], fill=(185, 240, 255, 175))

    # Top header pill
    top_txt = f"AETHERBOT  •  ❄ BEKU ({tier_name})" if is_frozen else f"AETHERBOT  •  {tier_name}"
    top_txt, tf, tw, _ = _fit_text(ud, top_txt, W - 120, 13, 10, bold=True)
    pill_outline = gold_rgb if tier_lvl >= 7 else mid_rgb
    ud.rounded_rectangle(((W - tw) // 2 - 20, 17, (W + tw) // 2 + 20, 39), radius=11, fill=(20, 14, 42, 225), outline=(*pill_outline, 200), width=1)
    ud.text(((W - tw) // 2, 21), top_txt, font=tf, fill=(*accent_rgb, 255))

    # 4. Avatars (Left & Right) + Auto-Fit Nameplates
    av_size = 114
    av1_x, av1_y = 68, 72
    av2_x, av2_y = W - 68 - av_size, 72
    av1 = _circle_avatar(av1_bytes, av_size, name1, mid_rgb)
    av2 = _circle_avatar(av2_bytes, av_size, name2, mid_rgb)
    ui.paste(av1, (av1_x, av1_y), av1)
    ui.paste(av2, (av2_x, av2_y), av2)

    for ax, raw_name in [(av1_x, name1), (av2_x, name2)]:
        nm, nf, nw, _ = _fit_text(ud, raw_name, 148, 15, 11, bold=True)
        half_w = max(nw // 2 + 14, 56)
        cx_av = ax + av_size // 2
        ud.rounded_rectangle((cx_av - half_w, 202, cx_av + half_w, 230), radius=12, fill=(18, 14, 38, 228), outline=(*pill_outline, 175), width=1)
        ud.text((cx_av - nw // 2, 207), nm, font=nf, fill=(248, 248, 255, 255))

    # 5. Center Day Counter with subtle shadow/stroke for crisp contrast
    day_txt = f"{count} HARI"
    day_txt, df, dw, _ = _fit_text(ud, day_txt, 220, 29, 20, bold=True)
    day_x = (W - dw) // 2
    day_y = 194
    # Soft glow behind day count
    day_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dgd = ImageDraw.Draw(day_glow)
    dgd.text((day_x, day_y), day_txt, font=df, fill=(*mid_rgb, 180))
    day_glow = day_glow.filter(ImageFilter.GaussianBlur(5))
    ui = Image.alpha_composite(ui, day_glow)
    ud = ImageDraw.Draw(ui)
    ud.text((day_x + 1, day_y + 2), day_txt, font=df, fill=(5, 4, 12, 210))
    ud.text((day_x, day_y), day_txt, font=df, fill=(255, 255, 255, 255))

    if is_frozen:
        rel_txt = f"❄ {relation_label.upper()} • BEKU ❄" if relation_label else "❄ BEKU • CHAT UNTUK CAIRKAN ❄"
        rel_txt, rf, rw, _ = _fit_text(ud, rel_txt, 300, 12, 9, bold=True)
        ud.rounded_rectangle(((W - rw) // 2 - 14, 232, (W + rw) // 2 + 14, 256), radius=10, fill=(35, 145, 210, 105), outline=(185, 245, 255, 235), width=1)
        ud.text(((W - rw) // 2, 237), rel_txt, font=rf, fill=(225, 250, 255, 255))
    elif relation_label:
        rel_txt = f"✦ {relation_label.upper()} ✦"
        rel_txt, rf, rw, _ = _fit_text(ud, rel_txt, 260, 13, 10, bold=True)
        ud.rounded_rectangle(((W - rw) // 2 - 14, 232, (W + rw) // 2 + 14, 256), radius=10, fill=(*outer_rgb, 90), outline=(*core_rgb, 225), width=1)
        ud.text(((W - rw) // 2, 237), rel_txt, font=rf, fill=(*core_rgb, 255))
    else:
        sub_txt = "TERBUKA HARI KE-3" if count < 3 else "PILIH STATUS (!streak)"
        sf = _load_pil_font(11, True)
        sb = ud.textbbox((0, 0), sub_txt, font=sf)
        ud.text(((W - (sb[2] - sb[0])) // 2, 238), sub_txt, font=sf, fill=(*core_rgb, 195))

    # 5b. Milestone Progress Bar (next fire evolution tier!)
    pb_x1, pb_x2 = 64, W - 64
    pb_y1, pb_y2 = 280, 290
    if is_frozen:
        pb_label = f"PROGRESS TERTAHAN • {count} / {next_m} HARI"
    elif tier_lvl >= 7:
        pb_label = f"MAX TIER • IMMORTAL ({count} HARI)"
    else:
        pb_label = f"MENUJU {next_lbl} • {count} / {next_m} HARI ({int(round(prog_ratio * 100))}%)"
    pbf = _load_pil_font(10, True)
    pbb = ud.textbbox((0, 0), pb_label, font=pbf)
    ud.text(((W - (pbb[2] - pbb[0])) // 2, 264), pb_label, font=pbf, fill=(*(accent_rgb if not is_frozen else (185, 245, 255)), 230))
    ud.rounded_rectangle((pb_x1, pb_y1, pb_x2, pb_y2), radius=5, fill=(18, 16, 38, 235), outline=(*mid_rgb, 130), width=1)
    fill_w = int((pb_x2 - pb_x1 - 4) * prog_ratio)
    if fill_w > 6:
        ud.rounded_rectangle((pb_x1 + 2, pb_y1 + 2, pb_x1 + 2 + fill_w, pb_y2 - 2), radius=4, fill=(*mid_rgb, 240))
        ud.rounded_rectangle((pb_x1 + 2, pb_y1 + 2, pb_x1 + 2 + fill_w, pb_y1 + 5), radius=2, fill=(*accent_rgb, 235))

    # 5c. Bottom 4-column info bar (Auto-fit text so numbers never overflow!)
    bar_y1, bar_y2 = 304, 356
    stat_items = [
        ("DIBUAT", created_str),
        ("INTERAKSI", f"{interactions:,} Chat".replace(",", ".")),
        ("LEVEL", f"Lv.{lv1}  ×  Lv.{lv2}"),
        ("AETH CASH", f"{_compact_num(cash1)}  ×  {_compact_num(cash2)}"),
    ]
    box_w = 166
    gap = 12
    start_x = (W - (box_w * 4 + gap * 3)) // 2
    lbl_f = _load_pil_font(10, True)
    for bi, (s_lbl, s_val) in enumerate(stat_items):
        bx1 = start_x + bi * (box_w + gap)
        bx2 = bx1 + box_w
        ud.rounded_rectangle((bx1, bar_y1, bx2, bar_y2), radius=10, fill=(16, 14, 36, 228), outline=(*mid_rgb, 120), width=1)
        lb = ud.textbbox((0, 0), s_lbl, font=lbl_f)
        ud.text((bx1 + (box_w - (lb[2] - lb[0])) // 2, bar_y1 + 8), s_lbl, font=lbl_f, fill=(165, 175, 200, 230))
        fit_val, val_f, vw, _ = _fit_text(ud, s_val, box_w - 14, 13, 9, bold=True)
        ud.text((bx1 + (box_w - vw) // 2, bar_y1 + 26), fit_val, font=val_f, fill=(255, 255, 255, 255))

    # 6. Dynamic Animated Layers: Masked Soft Glass Sweep (behind UI!) + Neon Bloom Energy Layer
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

        # Masked soft glass shimmer behind UI (Tier 3+)
        base_frame = bg.copy()
        if tier_lvl >= 3:
            sweep_raw = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sweep_raw)
            sx = int(-140 + t * (W + 280))
            shimmer_col = gold_rgb if tier_lvl == 7 else core_rgb
            sd.polygon([(sx - 28, H), (sx + 48, 0), (sx + 92, 0), (sx + 16, H)], fill=(*shimmer_col, 24 + tier_lvl * 4))
            sd.polygon([(sx + 2, H), (sx + 70, 0), (sx + 82, 0), (sx + 14, H)], fill=(255, 255, 255, 28 + tier_lvl * 3))
            sweep_blur = sweep_raw.filter(ImageFilter.GaussianBlur(14))
            sweep_clipped = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sweep_clipped.paste(sweep_blur, (0, 0), card_mask)
            base_frame = Image.alpha_composite(base_frame, sweep_clipped)

        # Compose static UI on top of clipped glass shimmer
        frame_rgba = Image.alpha_composite(base_frame, ui)

        # Neon energy layer (duplicated into soft bloom under crisp foreground)
        energy_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ed = ImageDraw.Draw(energy_layer)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Animated outer box pulse (Tier 4+)
        if tier_lvl >= 4:
            d.rounded_rectangle((12, 12, W - 12, H - 12), radius=24, outline=(*accent_rgb, int(70 + 110 * pulse)), width=2)

        # Energy Beams (wave pulse for Tier 5+ / couple glow!)
        l_start_x, l_end_x = av1_x + av_size + 10, cx - 56
        r_start_x, r_end_x = cx + 56, av2_x - 10
        beam_y = av1_y + av_size // 2
        beam_alpha = int(140 + 105 * pulse)

        def _draw_beam(draw_obj, x0, x1, y0, col, width, wave_amp=0.0):
            if wave_amp <= 0.0:
                draw_obj.line([(x0, y0), (x1, y0)], fill=col, width=width)
                return
            pts = []
            steps = 12
            for si in range(steps + 1):
                st = si / steps
                px = x0 + (x1 - x0) * st
                env = math.sin(st * math.pi)
                py = y0 + math.sin(ang * 2 + st * math.pi * 2) * wave_amp * env
                pts.append((px, py))
            draw_obj.line(pts, fill=col, width=width)

        if tier_lvl >= 5:
            _draw_beam(ed, l_start_x, l_end_x, beam_y - 6, (*mid_rgb, beam_alpha), 3, wave_amp=3.2)
            _draw_beam(ed, l_start_x, l_end_x, beam_y + 6, (*mid_rgb, beam_alpha), 3, wave_amp=-3.2)
            _draw_beam(ed, r_start_x, r_end_x, beam_y - 6, (*mid_rgb, beam_alpha), 3, wave_amp=3.2)
            _draw_beam(ed, r_start_x, r_end_x, beam_y + 6, (*mid_rgb, beam_alpha), 3, wave_amp=-3.2)
        if tier_lvl >= 7:
            _draw_beam(ed, l_start_x, l_end_x, beam_y, (*gold_rgb, 240), 4, wave_amp=1.5)
            _draw_beam(ed, r_start_x, r_end_x, beam_y, (*gold_rgb, 240), 4, wave_amp=1.5)
        else:
            bw = 2 + (1 if tier_lvl >= 3 else 0)
            wa = 2.0 if (relation_label and not is_frozen) else 0.0
            _draw_beam(ed, l_start_x, l_end_x, beam_y, (*mid_rgb, beam_alpha), bw, wave_amp=wa)
            _draw_beam(ed, r_start_x, r_end_x, beam_y, (*mid_rgb, beam_alpha), bw, wave_amp=wa)

        # Traveling glowing energy orbs along beams
        if tier_lvl >= 2:
            orb_n = 3 if tier_lvl >= 7 else (2 if tier_lvl >= 4 else 1)
            for oi in range(orb_n):
                ot = (t + oi / orb_n) % 1.0
                orb_l = int(l_start_x + (l_end_x - l_start_x) * ot)
                orb_r = int(r_end_x - (r_end_x - r_start_x) * ot)
                ocol = gold_rgb if (tier_lvl == 7 and oi % 2 == 0) else core_rgb
                orad = 5 if tier_lvl >= 6 else 4
                ed.ellipse((orb_l - orad, beam_y - orad, orb_l + orad, beam_y + orad), fill=(*ocol, 250))
                ed.ellipse((orb_r - orad, beam_y - orad, orb_r + orad, beam_y + orad), fill=(*ocol, 250))

        # Animated progress bar spark dot
        if not is_frozen and fill_w > 12:
            spark_x = pb_x1 + 2 + int(fill_w * ((t * 1.0) % 1.0))
            ed.ellipse((spark_x - 4, pb_y1 + 1, spark_x + 4, pb_y2 - 1), fill=(255, 255, 255, 220))

        # Progressive Avatar Frames
        for ax, ay in [(av1_x, av1_y), (av2_x, av2_y)]:
            ed.ellipse((ax - 4, ay - 4, ax + av_size + 4, ay + av_size + 4), outline=(*mid_rgb, int(175 + 75 * pulse)), width=4 if tier_lvl >= 3 else 3)
            if tier_lvl >= 2:
                deg = (t * 360) % 360
                for off in (0, 180):
                    ed.arc((ax - 9, ay - 9, ax + av_size + 9, ay + av_size + 9), start=(deg + off) % 360, end=(deg + off + 70) % 360, fill=(*core_rgb, 215), width=2)
            if tier_lvl >= 5:
                deg2 = (-t * 360) % 360
                ring3_col = gold_rgb if tier_lvl == 7 else mid_rgb
                for off in (45, 135, 225, 315):
                    ed.arc((ax - 15, ay - 15, ax + av_size + 15, ay + av_size + 15), start=(deg2 + off) % 360, end=(deg2 + off + 45) % 360, fill=(*ring3_col, 205), width=2)

        # Center Rotating Reactor Rings
        if tier_lvl >= 2:
            r1 = 56
            deg_cw = (t * 360) % 360
            for off in (0, 120, 240):
                ed.arc((cx - r1, cy_center - r1, cx + r1, cy_center + r1), start=(deg_cw + off) % 360, end=(deg_cw + off + 55) % 360, fill=(*core_rgb, 200), width=2)
        if tier_lvl >= 4:
            r2 = 66
            deg_ccw = (-t * 360) % 360
            for off in (40, 160, 280):
                ed.arc((cx - r2, cy_center - r2, cx + r2, cy_center + r2), start=(deg_ccw + off) % 360, end=(deg_ccw + off + 45) % 360, fill=(*mid_rgb, 185), width=2)
        if tier_lvl >= 7:
            r3 = 74
            for off in (0, 90, 180, 270):
                ed.arc((cx - r3, cy_center - r3, cx + r3, cy_center + r3), start=(deg_cw * 2 + off) % 360, end=(deg_cw * 2 + off + 35) % 360, fill=(*gold_rgb, 220), width=2)

        # Composite soft Neon Bloom under sharp energy strokes
        bloom = energy_layer.filter(ImageFilter.GaussianBlur(4))
        frame_rgba = Image.alpha_composite(frame_rgba, bloom)
        frame_rgba = Image.alpha_composite(frame_rgba, energy_layer)

        # Center Flame (Frozen Ice Flame vs Active Tier Flame)
        f_scale = 0.95 + min(0.19, tier_lvl * 0.025)
        flame_base_y = 174 if tier_lvl >= 7 else 170
        if is_frozen:
            _draw_frozen_flame(d, cx, flame_base_y, f_scale, sway1, pulse)
        else:
            _draw_flame(d, cx, flame_base_y, f_scale, outer_rgb, mid_rgb, core_rgb, sway1, sway2, pulse, side_licks=(tier_lvl >= 3))

        # Immortal Crown floating cleanly above flame tip & below top header pill
        if tier_lvl >= 7:
            cy_c = 55 - int(2 * pulse)
            crown_pts = [(cx - 16, cy_c + 7), (cx - 13, cy_c - 4), (cx - 5, cy_c + 2), (cx, cy_c - 8), (cx + 5, cy_c + 2), (cx + 13, cy_c - 4), (cx + 16, cy_c + 7)]
            d.polygon(crown_pts, fill=(255, 225, 95, 250), outline=(255, 255, 215, 255))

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
                ey = int(132 - prog * (52 + tier_lvl * 3))
                ex = int(cx + bx_off + math.sin(ang + phase) * 6)
                er = 3 if prog < 0.65 else 2
                ea = int(245 * (1.0 - prog))
                d.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(*core_rgb, ea))

        comp = Image.alpha_composite(frame_rgba, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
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
    _render_args = (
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
    try:
        from aether_guard import hash_bytes, make_cache_key, run_guarded_render
        _ck = make_cache_key(
            "streak_card",
            f"{user1.id}_{user2.id}",
            {
                "n1": user1.display_name, "n2": user2.display_name,
                "av1": hash_bytes(av1_bytes), "av2": hash_bytes(av2_bytes),
                "c": count, "t": tier_name, "r": relation_label,
                "cr": created_str, "ix": interactions,
                "l1": lv1, "l2": lv2, "m1": cash1, "m2": cash2,
                "fr": bool(is_frozen),
            },
        )
        buf = await run_guarded_render(render_streak_card_gif_sync, *_render_args, cache_key=_ck, ttl=180.0)
    except ImportError:
        buf = await asyncio.to_thread(render_streak_card_gif_sync, *_render_args)
    if buf is None:
        return None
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
    accent_rgb: tuple[int, int, int] = (251, 146, 60),
    highest_count: int = 0,
    your_rank_text: str = "—",
    your_rank_label: str = "YOUR RANK",
) -> io.BytesIO:
    """Render Podium 3D Inferno Flame animasi penuh (tanpa template PNG lama)."""
    norm_podium = []
    for e in podium_entries:
        c = int(e.get("count", 0))
        norm_podium.append({
            **e,
            "val_text": e.get("val_text") or f"{c:,}".replace(",", "."),
            "meta": e.get("meta") or (e.get("relation") or f"TIER {_tier_colors_for_count(c)[0]}"),
            "color": e.get("color") or _tier_colors_for_count(c)[2],
        })
    norm_list = []
    for item in list_entries:
        c = int(item.get("count", 0))
        norm_list.append({
            **item,
            "val_text": item.get("val_text") or f"{c:,}".replace(",", "."),
            "meta": item.get("meta") or (item.get("relation") or f"TIER {_tier_colors_for_count(c)[0]}"),
            "color": item.get("color") or _tier_colors_for_count(c)[2],
        })
    return render_universal_podium_gif_sync(
        title=title,
        subtitle=subtitle,
        mode="streak",
        podium_entries=norm_podium,
        list_entries=norm_list,
        accent_rgb=(251, 146, 60),
        highest_text=f"{int(highest_count):,}".replace(",", "."),
        highest_label="HIGHEST",
        your_rank_text=your_rank_text,
        your_rank_label=your_rank_label,
    )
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


def _podium_fit_text(draw_obj: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 9, bold: bool = True):
    txt = str(text or "")
    for sz in range(start_sz, min_sz - 1, -1):
        fnt = _load_pil_font(sz, bold=bold)
        bb = draw_obj.textbbox((0, 0), txt, font=fnt)
        if (bb[2] - bb[0]) <= max_w:
            return txt, fnt, bb[2] - bb[0], bb[3] - bb[1]
    fnt = _load_pil_font(min_sz, bold=bold)
    trimmed = txt
    while len(trimmed) > 2:
        cand = trimmed + "…"
        bb = draw_obj.textbbox((0, 0), cand, font=fnt)
        if (bb[2] - bb[0]) <= max_w:
            return cand, fnt, bb[2] - bb[0], bb[3] - bb[1]
        trimmed = trimmed[:-1]
    bb = draw_obj.textbbox((0, 0), trimmed, font=fnt)
    return trimmed, fnt, bb[2] - bb[0], bb[3] - bb[1]


def _podium_parse_num(val_text: str) -> float:
    import re
    s = str(val_text or "").upper().replace(",", "").replace(" ", "")
    if not s:
        return 0.0
    # Handle voice format like "142j35m" or "12h30m"
    m_v = re.match(r"(\d+)[JH](\d+)M", s)
    if m_v:
        return float(m_v.group(1)) * 60.0 + float(m_v.group(2))
    m_s = re.match(r"([\d.]+)([KMBTQ]?)", s.replace(".", "") if s.count(".") > 1 else s)
    if not m_s:
        return 0.0
    try:
        n = float(m_s.group(1))
    except Exception:
        return 0.0
    mult = {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12, "Q": 1e15}.get(m_s.group(2), 1)
    return n * mult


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
    """Render GIF podium 3D cyber-modern dengan tema visual unik per kategori (Voice, Cash, Clan, Museum, Streak, Couple)."""
    mode_key = (mode or "voice").lower().strip()
    theme_map = {
        "voice": {
            "primary": (56, 189, 248),
            "secondary": (45, 212, 191),
            "bg_top": (8, 16, 30),
            "bg_bot": (7, 10, 20),
            "tag": "VOICE ARENA",
        },
        "cash": {
            "primary": (250, 204, 21),
            "secondary": (245, 158, 11),
            "bg_top": (24, 18, 9),
            "bg_bot": (10, 9, 14),
            "tag": "GOLD VAULT",
        },
        "economy": {
            "primary": (250, 204, 21),
            "secondary": (245, 158, 11),
            "bg_top": (24, 18, 9),
            "bg_bot": (10, 9, 14),
            "tag": "GOLD VAULT",
        },
        "clan": {
            "primary": (52, 211, 153),
            "secondary": (16, 185, 129),
            "bg_top": (8, 22, 18),
            "bg_bot": (7, 11, 16),
            "tag": "CLAN CITADEL",
        },
        "museum": {
            "primary": (168, 85, 247),
            "secondary": (56, 189, 248),
            "bg_top": (18, 12, 32),
            "bg_bot": (8, 9, 20),
            "tag": "GRAND GALLERY",
        },
        "streak": {
            "primary": (251, 146, 60),
            "secondary": (244, 63, 94),
            "bg_top": (28, 12, 16),
            "bg_bot": (10, 7, 18),
            "tag": "INFERNO STAGE",
        },
        "couple": {
            "primary": (244, 114, 182),
            "secondary": (192, 132, 252),
            "bg_top": (26, 10, 26),
            "bg_bot": (10, 8, 20),
            "tag": "CELESTIAL DUO",
        },
    }
    th = theme_map.get(mode_key, {
        "primary": accent_rgb,
        "secondary": (168, 85, 247),
        "bg_top": (12, 14, 28),
        "bg_bot": (8, 9, 18),
        "tag": "HALL OF FAME",
    })
    pri = th["primary"]
    sec = th["secondary"]
    gold_rgb = (255, 215, 80)

    W = 780
    list_rows = list_entries[:7]
    podium_area_h = 392
    list_h = (len(list_rows) * 56 + 24) if list_rows else 22
    H = podium_area_h + list_h

    # Outer card mask for clipping glass shimmer cleanly
    card_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle((12, 12, W - 12, H - 12), radius=22, fill=255)

    # 1. Theme Gradient Background + subtle cyber grid
    bg = Image.new("RGBA", (W, H), (*th["bg_bot"], 255))
    bdraw = ImageDraw.Draw(bg)
    bt, bb = th["bg_top"], th["bg_bot"]
    for y in range(H):
        t = y / max(1, H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(bt[0] * (1 - t) + bb[0] * t),
            int(bt[1] * (1 - t) + bb[1] * t),
            int(bt[2] * (1 - t) + bb[2] * t),
            255,
        ))
    grid_step = 38 if mode_key != "clan" else 44
    grid_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gld = ImageDraw.Draw(grid_layer)
    for gx in range(0, W, grid_step):
        gld.line([(gx, 0), (gx, H)], fill=(*pri, 18), width=1)
    for gy in range(0, H, grid_step):
        gld.line([(0, gy), (W, gy)], fill=(*pri, 18), width=1)
    bg = Image.alpha_composite(bg, grid_layer)

    # Ambient central spotlight glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W // 2 - 220, 40, W // 2 + 220, 340), fill=(*pri, 52))
    gd.ellipse((W // 2 - 120, 95, W // 2 + 120, 275), fill=(*sec, 40))
    glow = glow.filter(ImageFilter.GaussianBlur(44))
    bg = Image.alpha_composite(bg, glow)

    # Museum static spotlight beams from ceiling
    if mode_key == "museum":
        spots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        spd = ImageDraw.Draw(spots)
        for sx, sw, sa in [(152, 74, 24), (W // 2, 92, 34), (W - 152, 74, 24)]:
            spd.polygon([(sx - 18, 86), (sx + 18, 86), (sx + sw, 368), (sx - sw, 368)], fill=(*pri, sa))
        spots = spots.filter(ImageFilter.GaussianBlur(10))
        bg = Image.alpha_composite(bg, spots)

    # 2. Static UI frame + header + HUD stat pills
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((10, 10, W - 10, H - 10), radius=22, outline=(*pri, 145), width=2)
    ud.rounded_rectangle((16, 16, W - 16, H - 16), radius=17, outline=(*sec, 55), width=1)
    # Corner accents
    for (cx0, cy0, dx, dy) in [(10, 10, 1, 1), (W - 10, 10, -1, 1), (10, H - 10, 1, -1), (W - 10, H - 10, -1, -1)]:
        ud.line([(cx0, cy0 + dy * 24), (cx0, cy0), (cx0 + dx * 24, cy0)], fill=(*(gold_rgb if mode_key in ("cash", "economy") else pri), 235), width=3)

    # Top-right stat pills (computed first so title fits cleanly)
    f_stat_lbl = _load_pil_font(9, True)
    pill_y1, pill_y2 = 22, 68
    rk_pill_w = 104
    rk_x2 = W - 28
    rk_x1 = rk_x2 - rk_pill_w
    hi_pill_w = 148
    hi_x2 = rk_x1 - 10
    hi_x1 = hi_x2 - hi_pill_w

    ud.rounded_rectangle((hi_x1, pill_y1, hi_x2, pill_y2), radius=11, fill=(14, 16, 28, 225), outline=(*pri, 160), width=1)
    h_val, f_hv, hvw, _ = _podium_fit_text(ud, str(highest_text), hi_pill_w - 16, 19, 12, True)
    ud.text((hi_x1 + (hi_pill_w - hvw) // 2, pill_y1 + 6), h_val, font=f_hv, fill=(255, 255, 255, 255))
    hlb = ud.textbbox((0, 0), highest_label.upper(), font=f_stat_lbl)
    ud.text((hi_x1 + (hi_pill_w - (hlb[2] - hlb[0])) // 2, pill_y1 + 30), highest_label.upper(), font=f_stat_lbl, fill=(*pri, 220))

    ud.rounded_rectangle((rk_x1, pill_y1, rk_x2, pill_y2), radius=11, fill=(14, 16, 28, 225), outline=(*gold_rgb, 185), width=1)
    r_val, f_rv, rvw, _ = _podium_fit_text(ud, str(your_rank_text), rk_pill_w - 14, 19, 12, True)
    ud.text((rk_x1 + (rk_pill_w - rvw) // 2, pill_y1 + 6), r_val, font=f_rv, fill=(*gold_rgb, 255))
    rlb = ud.textbbox((0, 0), your_rank_label.upper(), font=f_stat_lbl)
    ud.text((rk_x1 + (rk_pill_w - (rlb[2] - rlb[0])) // 2, pill_y1 + 30), your_rank_label.upper(), font=f_stat_lbl, fill=(200, 208, 225, 225))

    # Left Title + Theme tag pill
    f_sub = _load_pil_font(10, True)
    sub_str = f"{th['tag']}  •  {subtitle.upper()}"
    sub_str, f_sub, _, _ = _podium_fit_text(ud, sub_str, hi_x1 - 48, 10, 8, True)
    ud.text((30, 24), sub_str, font=f_sub, fill=(*pri, 235))
    t_str, f_title, _, _ = _podium_fit_text(ud, title, hi_x1 - 48, 27, 18, True)
    ud.text((30, 40), t_str, font=f_title, fill=(248, 250, 255, 255))

    # 3. Smooth 3D Rounded Gradient Podium Blocks (#2 Left, #1 Center, #3 Right)
    podium_bottom_y = 368
    slots = [
        (1, 152, 278, 204, "2", (185, 205, 230), (148, 163, 184), (36, 48, 76), (14, 18, 30)),
        (0, W // 2, 240, 224, "1", gold_rgb, gold_rgb, (int(pri[0] * 0.30 + 24), int(pri[1] * 0.25 + 22), int(pri[2] * 0.32 + 30)), (16, 16, 28)),
        (2, W - 152, 294, 204, "3", (235, 165, 110), (205, 127, 72), (58, 38, 32), (18, 14, 22)),
    ]

    podium_rects = []
    avatar_spots = []
    f_pair = _load_pil_font(14, True)
    f_meta = _load_pil_font(10, True)
    f_podium_num = _load_pil_font(48, True)
    badge_spots = []

    for entry_idx, cx, by, bw, num_str, num_col, top_col, c_top, c_bot in slots:
        bx1, bx2 = cx - bw // 2, cx + bw // 2
        bh = podium_bottom_y - by

        # Build smooth rounded vertical gradient block (NO two-tone glitch!)
        block = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        bld = ImageDraw.Draw(block)
        for ry in range(bh):
            p = ry / max(1, bh - 1)
            rc = int(c_top[0] * (1 - p) + c_bot[0] * p)
            gc = int(c_top[1] * (1 - p) + c_bot[1] * p)
            bc = int(c_top[2] * (1 - p) + c_bot[2] * p)
            bld.line([(0, ry), (bw, ry)], fill=(rc, gc, bc, 255))
        # Subtle inner vertical gloss highlight
        gloss_ov = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ImageDraw.Draw(gloss_ov).polygon([(bw // 6, 0), (bw // 2, 0), (bw // 3, bh), (0, bh)], fill=(255, 255, 255, 18))
        block = Image.alpha_composite(block, gloss_ov)
        bmask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(bmask).rounded_rectangle((0, 0, bw, bh), radius=14, fill=255)
        ui.paste(block, (bx1, by), bmask)

        # Glowing border & neon top cap
        ud.rounded_rectangle((bx1, by, bx2, podium_bottom_y), radius=14, outline=(*top_col, 160 if entry_idx == 0 else 115), width=2)
        ud.line([(bx1 + 10, by + 1), (bx2 - 10, by + 1)], fill=(*top_col, 255), width=4 if entry_idx == 0 else 3)

        nb = ud.textbbox((0, 0), num_str, font=f_podium_num)
        nw_p, nh_p = nb[2] - nb[0], nb[3] - nb[1]
        ud.text((cx - nw_p // 2 + 1, by + (bh - nh_p) // 2 - 4), num_str, font=f_podium_num, fill=(0, 0, 0, 120))
        ud.text((cx - nw_p // 2, by + (bh - nh_p) // 2 - 6), num_str, font=f_podium_num, fill=(*num_col, 225))
        podium_rects.append((bx1, by, bx2, podium_bottom_y, entry_idx, cx, top_col))

        if entry_idx >= len(podium_entries):
            continue
        entry = podium_entries[entry_idx]
        ring_col = entry.get("color", pri)
        av_s = 60 if entry_idx == 0 else 50
        av_y = by - 140 if entry_idx == 0 else by - 126

        if mode_key in ("couple", "streak"):
            av_s = 50 if entry_idx == 0 else 44
            overlap = 10
            av1_x = cx - av_s + overlap // 2
            av2_x = cx - overlap // 2
            av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), ring_col)
            av2 = _circle_avatar(entry.get("av2"), av_s, entry.get("name2", "?"), ring_col)
            ui.paste(av1, (av1_x, av_y), av1)
            ui.paste(av2, (av2_x, av_y), av2)
            avatar_spots.append((av1_x, av_y, av_s, top_col, entry_idx))
            avatar_spots.append((av2_x, av_y, av_s, sec if entry_idx == 0 else ring_col, entry_idx))
            display_name = f"{entry.get('name1', 'User')[:9]} & {entry.get('name2', 'Partner')[:9]}"
        else:
            ax = cx - av_s // 2
            av1 = _circle_avatar(entry.get("av1"), av_s, entry.get("name1", "?"), ring_col)
            ui.paste(av1, (ax, av_y), av1)
            avatar_spots.append((ax, av_y, av_s, top_col, entry_idx))
            display_name = entry.get("name1", "User")

        dn, f_dn, dnw, _ = _podium_fit_text(ud, display_name, bw - 18, 14, 10, True)
        ud.text((cx - dnw // 2, av_y + av_s + 8), dn, font=f_dn, fill=(248, 250, 255, 255))

        val_str = str(entry.get("val_text", "0"))
        vs, f_vs, vsw, _ = _podium_fit_text(ud, val_str, bw - 34, 21 if entry_idx == 0 else 19, 13, True)
        day_y = av_y + av_s + 27
        total_w = 22 + vsw
        ud.text((cx - total_w // 2 + 22, day_y), vs, font=f_vs, fill=(255, 255, 255, 255))
        badge_spots.append((cx - total_w // 2 + 9, day_y + 12, ring_col))

        meta = (entry.get("meta") or "").upper()
        ms, f_ms, msw, _ = _podium_fit_text(ud, meta, bw - 16, 10, 8, True)
        ud.text((cx - msw // 2, day_y + 26), ms, font=f_ms, fill=(175, 185, 210, 235))

    # 4. Sleek #04–#10 List Rows with left rank accent bar & relative progress bar vs #1
    top_num = _podium_parse_num(podium_entries[0].get("val_text", "0")) if podium_entries else 0.0
    y_pos = podium_area_h - 4
    row_badge_spots = []
    f_row_num = _load_pil_font(15, True)
    for r_idx, item in enumerate(list_rows):
        r_col = item.get("color", pri)
        ud.rounded_rectangle((28, y_pos, W - 28, y_pos + 48), radius=11, fill=(16, 19, 32, 232), outline=(*pri, 55), width=1)
        # Left rank accent stripe
        ud.rounded_rectangle((28, y_pos + 8, 33, y_pos + 40), radius=2, fill=(*r_col, 240))
        rank_num = str(item.get("rank", f"{r_idx + 4:02d}")).lstrip("#").zfill(2)
        ud.text((46, y_pos + 14), rank_num, font=f_row_num, fill=(*pri, 235))

        lbl_txt, f_lbl, _, _ = _podium_fit_text(ud, item.get("label", "-"), 360, 14, 10, True)
        ud.text((84, y_pos + 7), lbl_txt, font=f_lbl, fill=(248, 250, 255, 255))

        meta_txt, f_mtxt, _, _ = _podium_fit_text(ud, (item.get("meta") or "").upper(), 340, 10, 8, True)
        ud.text((84, y_pos + 26), meta_txt, font=f_mtxt, fill=(150, 162, 190, 225))

        val_str, f_val, vdw, _ = _podium_fit_text(ud, str(item.get("val_text", "0")), 170, 16, 11, True)
        ud.text((W - 46 - vdw, y_pos + 13), val_str, font=f_val, fill=(255, 255, 255, 255))
        row_badge_spots.append((W - 46 - vdw - 16, y_pos + 24, r_col))

        # Relative mini progress bar along bottom edge of row
        row_num = _podium_parse_num(item.get("val_text", "0"))
        if top_num > 0 and row_num > 0:
            ratio = max(0.06, min(1.0, row_num / top_num))
            bar_w = int((W - 140) * ratio)
            ud.line([(84, y_pos + 45), (84 + bar_w, y_pos + 45)], fill=(*r_col, 150), width=2)
        y_pos += 56

    # 5. Dynamic Animated Frames (14 frames, distinct per-mode stage FX + neon bloom + crown #1!)
    FRAMES = 14
    frames: list[Image.Image] = []
    cx1 = W // 2
    for f in range(FRAMES):
        t = f / FRAMES
        ang = 2 * math.pi * t
        pulse = 0.5 + 0.5 * math.sin(ang)

        # Clipped soft glass shimmer behind UI
        base_frame = bg.copy()
        shimmer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shimmer)
        sx = int(-160 + t * (W + 320))
        sd.polygon([(sx - 30, H), (sx + 60, 0), (sx + 100, 0), (sx + 10, H)], fill=(*pri, 26))
        sd.polygon([(sx + 8, H), (sx + 82, 0), (sx + 92, 0), (sx + 18, H)], fill=(255, 255, 255, 24))
        shimmer = shimmer.filter(ImageFilter.GaussianBlur(14))
        shim_clip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shim_clip.paste(shimmer, (0, 0), card_mask)
        base_frame = Image.alpha_composite(base_frame, shim_clip)

        # Mode-specific animated backdrop FX (BEHIND podium blocks & avatars!)
        fx_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fx_layer)
        if mode_key == "voice":
            # Pulsing audio equalizer bars behind podium
            for bi in range(18):
                bx = 48 + bi * 39
                bh_eq = int(18 + 68 * (0.5 + 0.5 * math.sin(ang * 2 + bi * 0.7)))
                fd.rounded_rectangle((bx, 366 - bh_eq, bx + 18, 366), radius=4, fill=(*pri, 42))
                fd.rounded_rectangle((bx, 366 - bh_eq, bx + 18, 366 - bh_eq + 5), radius=2, fill=(*sec, 110))
        elif mode_key in ("cash", "economy"):
            # Floating gold diamond dust sparkles
            for gi in range(16):
                prog = (t + gi * 0.19) % 1.0
                gx = 46 + ((gi * 53) % (W - 92))
                gy = int(350 - prog * 270)
                ga = int(190 * (1.0 - abs(prog - 0.5) * 1.4))
                r = 3 + (gi % 3)
                fd.polygon([(gx, gy - r), (gx + r, gy), (gx, gy + r), (gx - r, gy)], fill=(*gold_rgb, max(40, ga)))
        elif mode_key == "streak":
            # Blazing Inferno Stage embers & rising fire aura behind #1
            for ei in range(20):
                prog = (t + ei * 0.13) % 1.0
                ex = int(cx1 - 150 + ((ei * 37) % 300) + math.sin(ang + ei) * 10)
                ey = int(360 - prog * 270)
                ea = int(225 * (1.0 - prog))
                er = 3 if prog < 0.6 else 2
                ecol = gold_rgb if ei % 3 == 0 else (pri if ei % 2 == 0 else sec)
                fd.ellipse((ex - er, ey - er, ex + er, ey + er), fill=(*ecol, ea))
        elif mode_key == "couple":
            # Soft dreamy aurora sparkle stars
            for ci in range(14):
                sx_c = 54 + ((ci * 59) % (W - 108))
                sy_c = 90 + ((ci * 41) % 240)
                sp_r = int(2 + 4 * (0.5 + 0.5 * math.sin(ang * 2 + ci)))
                col_c = pri if ci % 2 == 0 else sec
                fd.polygon([(sx_c, sy_c - sp_r), (sx_c + 1, sy_c - 1), (sx_c + sp_r, sy_c), (sx_c + 1, sy_c + 1), (sx_c, sy_c + sp_r), (sx_c - 1, sy_c + 1), (sx_c - sp_r, sy_c), (sx_c - 1, sy_c - 1)], fill=(*col_c, 210))
        elif mode_key == "museum":
            # Rising translucent gallery bubbles
            for mi in range(12):
                prog = (t + mi * 0.21) % 1.0
                mx = 60 + ((mi * 61) % (W - 120))
                my = int(365 - prog * 280)
                mr = 4 + (mi % 4)
                fd.ellipse((mx - mr, my - mr, mx + mr, my + mr), outline=(*sec, int(130 * (1.0 - prog))), width=2)
        elif mode_key == "clan":
            # Tactical emerald energy chevrons pulsing behind #1
            cy_ch = 155 - int(8 * pulse)
            for off in (0, 22, 44):
                fd.line([(cx1 - 75, cy_ch + off + 18), (cx1, cy_ch + off), (cx1 + 75, cy_ch + off + 18)], fill=(*pri, 55 + (44 - off)), width=3)

        frame_rgba = Image.alpha_composite(base_frame, fx_layer)
        frame_rgba = Image.alpha_composite(frame_rgba, ui)

        # Neon energy layer (avatar rings + rotating #1 halo + floating crown)
        energy = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ed = ImageDraw.Draw(energy)
        for ax, ay, av_s, tcol, e_idx in avatar_spots:
            ed.ellipse((ax - 3, ay - 3, ax + av_s + 3, ay + av_s + 3), outline=(*tcol, int(185 + 65 * pulse)), width=3)
            if e_idx == 0:
                deg = (t * 360) % 360
                for off in (0, 180):
                    ed.arc((ax - 9, ay - 9, ax + av_s + 9, ay + av_s + 9), start=(deg + off) % 360, end=(deg + off + 65) % 360, fill=(*gold_rgb, 235), width=2)
            elif e_idx == 1:
                deg2 = (-t * 360) % 360
                ed.arc((ax - 8, ay - 8, ax + av_s + 8, ay + av_s + 8), start=deg2, end=(deg2 + 95) % 360, fill=(210, 225, 245, 215), width=2)

        bloom = energy.filter(ImageFilter.GaussianBlur(4))
        frame_rgba = Image.alpha_composite(frame_rgba, bloom)
        frame_rgba = Image.alpha_composite(frame_rgba, energy)

        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fgd = ImageDraw.Draw(fg)
        # Distinct Rank Crests: #1 Gold Crown, #2 Silver Star Tiara, #3 Bronze Diamond Pin
        if len(podium_entries) >= 1:
            cy_cr = 84 - int(3 * pulse)
            crown_pts = [(cx1 - 15, cy_cr + 7), (cx1 - 12, cy_cr - 4), (cx1 - 5, cy_cr + 2), (cx1, cy_cr - 8), (cx1 + 5, cy_cr + 2), (cx1 + 12, cy_cr - 4), (cx1 + 15, cy_cr + 7)]
            fgd.polygon(crown_pts, fill=(*gold_rgb, 250), outline=(255, 255, 215, 255))
        if len(podium_entries) >= 2:
            # #2 Silver Winged Star Tiara above left podium avatar (cx=152, by=278, av_y=152)
            cx2, cy2 = 152, 136 - int(2 * pulse)
            silver_col = (210, 225, 245, 250)
            silver_hi = (245, 250, 255, 255)
            # Small sleek wings left & right
            fgd.polygon([(cx2 - 6, cy2 + 2), (cx2 - 20, cy2 - 3), (cx2 - 15, cy2 + 5)], fill=(185, 205, 230, 230))
            fgd.polygon([(cx2 + 6, cy2 + 2), (cx2 + 20, cy2 - 3), (cx2 + 15, cy2 + 5)], fill=(185, 205, 230, 230))
            # Center 4-point silver star gem
            fgd.polygon([(cx2, cy2 - 9), (cx2 + 3, cy2 - 2), (cx2 + 9, cy2), (cx2 + 3, cy2 + 3), (cx2, cy2 + 9), (cx2 - 3, cy2 + 3), (cx2 - 9, cy2), (cx2 - 3, cy2 - 2)], fill=silver_col, outline=silver_hi)
        if len(podium_entries) >= 3:
            # #3 Bronze Diamond Crest above right podium avatar (cx=W-152, by=294, av_y=168)
            cx3, cy3 = W - 152, 155
            bronze_col = (215, 135, 80, 245)
            bronze_hi = (250, 205, 165, 255)
            fgd.polygon([(cx3, cy3 - 7), (cx3 + 7, cy3), (cx3, cy3 + 7), (cx3 - 7, cy3)], fill=bronze_col, outline=bronze_hi)

        for bx, by_c, bcol in badge_spots:
            _draw_podium_badge_icon(fgd, bx, by_c, mode_key, bcol, pulse)
        for bx, by_c, bcol in row_badge_spots:
            _draw_podium_badge_icon(fgd, bx, by_c, mode_key, bcol, pulse)

        comp = Image.alpha_composite(frame_rgba, fg).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=65, loop=0, optimize=True)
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
            elif mode == "clan":
                podium_entries.append({
                    "name1": str(item.get("label") or f"Clan #{idx}"),
                    "av1": None,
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

    def _render_best():
        try:
            from leaderboard_podium_luxury import render_legendary_podium_gif_sync
            return render_legendary_podium_gif_sync(
                mode=mode,
                podium_entries=podium_entries,
                highest_text=highest_text,
                highest_label=highest_label,
                your_rank_text=your_rank_text,
                your_rank_label=your_rank_label,
            )
        except Exception as _lux_err:
            print(f"[LUXURY PODIUM FALLBACK] {_lux_err}")
            return render_universal_podium_gif_sync(
                title, subtitle, mode, podium_entries, list_entries,
                accent_rgb, highest_text, highest_label, your_rank_text, your_rank_label,
            )

    try:
        from aether_guard import hash_bytes, make_cache_key, run_guarded_render
        _p_sig = [
            (
                e.get("name1"), e.get("name2"), e.get("val_text"), e.get("meta"),
                e.get("color"), hash_bytes(e.get("av1")), hash_bytes(e.get("av2")),
            )
            for e in podium_entries
        ]
        _l_sig = [
            (e.get("rank"), e.get("label"), e.get("meta"), e.get("val_text"), e.get("color"))
            for e in list_entries
        ]
        _ck = make_cache_key(
            f"podium_{mode}",
            guild.id if guild else "global",
            {
                "title": title, "sub": subtitle, "accent": accent_rgb,
                "p": _p_sig, "l": _l_sig,
                "hi": highest_text, "hl": highest_label,
                "yr": your_rank_text, "yl": your_rank_label,
            },
        )
        buf = await run_guarded_render(_render_best, cache_key=_ck, ttl=120.0)
    except ImportError:
        buf = await asyncio.to_thread(_render_best)
    if buf is None:
        return None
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
    trade_flow_by_sym: dict[str, dict] | None = None,
    layout_mode: str = "desktop",
) -> io.BytesIO:
    """Render Pro Financial Trading Terminal animated GIF via modular stock_terminal_engine."""
    try:
        from stock_terminal_engine import render_stock_terminal_gif
        return render_stock_terminal_gif(
            market_rows,
            history_by_sym,
            focus_sym=focus_sym,
            trade_flow_by_sym=trade_flow_by_sym,
            layout_mode=layout_mode,
        )
    except Exception:
        pass
    W, H = 880, 496
    bg = (9, 13, 24)
    card_bg = (15, 22, 38)
    grid_c = (28, 39, 62)
    txt_main = (241, 245, 249)
    txt_dim = (148, 163, 184)
    bull_c = (34, 197, 94)
    bear_c = (244, 63, 94)
    cyan_c = (56, 189, 248)
    gold_c = (250, 204, 21)
    purple_c = (192, 132, 252)

    def _fit_s(draw_obj: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 9, bold: bool = True):
        txt = str(text or "")
        for sz in range(start_sz, min_sz - 1, -1):
            fnt = _load_pil_font(sz, bold=bold)
            bb = draw_obj.textbbox((0, 0), txt, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return txt, fnt, bb[2] - bb[0]
        fnt = _load_pil_font(min_sz, bold=bold)
        bb = draw_obj.textbbox((0, 0), txt, font=fnt)
        return txt, fnt, bb[2] - bb[0]

    def _fmt_k(val: float) -> str:
        v = int(round(val))
        return f"{v:,}".replace(",", ".")

    f_title = _load_pil_font(19, bold=True)
    f_sym = _load_pil_font(15, bold=True)
    f_sm = _load_pil_font(11, bold=False)
    f_sm_b = _load_pil_font(11, bold=True)

    rows_by_sym = {r["symbol"]: dict(r) for r in market_rows}
    if focus_sym not in rows_by_sym and market_rows:
        focus_sym = market_rows[0]["symbol"]
    focus_row = rows_by_sym[focus_sym]

    candles = _build_candles_from_history(focus_row, history_by_sym.get(focus_sym, []), count=18)
    all_hi = max(c[1] for c in candles)
    all_lo = min(c[2] for c in candles)
    last_cl = int(candles[-1][3])
    pad_y = max(20, int((all_hi - all_lo) * 0.16))
    y_max = all_hi + pad_y
    y_min = max(10, all_lo - pad_y)
    y_span = max(1, y_max - y_min)

    # Support & Resistance levels (from 85% / 15% of recent price range)
    res_lvl = int(all_lo + (all_hi - all_lo) * 0.88)
    sup_lvl = int(all_lo + (all_hi - all_lo) * 0.12)

    # Real candle sentiment (% bullish candles in window)
    bull_n = sum(1 for c in candles if c[3] >= c[0])
    sent_pct = int(round((bull_n / max(1, len(candles))) * 100))

    cx0, cy0, cx1, cy1 = 26, 136, 774, 434
    cw = cx1 - cx0
    ch = cy1 - cy0
    vol_h = 46
    price_h = ch - vol_h - 32

    def _py(val: float) -> int:
        ratio = (val - y_min) / y_span
        return int(cy0 + 26 + price_h - ratio * price_h)

    base = Image.new("RGBA", (W, H), (*bg, 255))
    bd = ImageDraw.Draw(base)

    # Header bar
    hdr_txt = "AETH STOCK EXCHANGE"
    bd.text((26, 16), hdr_txt, font=f_title, fill=txt_main)
    hb = bd.textbbox((0, 0), hdr_txt, font=f_title)
    tag_f = _load_pil_font(10, True)
    tag_txt = "PRO TERMINAL • M10"
    tb = bd.textbbox((0, 0), tag_txt, font=tag_f)
    px0 = 26 + (hb[2] - hb[0]) + 14
    px1 = px0 + (tb[2] - tb[0]) + 20
    bd.rounded_rectangle((px0, 17, px1, 38), radius=6, fill=(20, 34, 58, 255), outline=cyan_c, width=1)
    bd.text((px0 + 10, 22), tag_txt, font=tag_f, fill=cyan_c)

    # 4 Auto-Fit Ticker Cards
    ordered_syms = [r["symbol"] for r in market_rows][:4]
    card_w = 198
    gap = 12
    for idx, sym in enumerate(ordered_syms):
        r = rows_by_sym[sym]
        cur_p = int(r["current_price"])
        prev_p = int(r["prev_price"] or cur_p)
        pct = ((cur_p - prev_p) / max(1, prev_p)) * 100.0
        is_up = cur_p >= prev_p
        is_focus = (sym == focus_sym)

        x0 = 26 + idx * (card_w + gap)
        y0, x1, y1 = 50, x0 + card_w, 120
        border_c = cyan_c if is_focus else (38, 50, 76)
        bd.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=card_bg, outline=border_c, width=2 if is_focus else 1)
        if is_focus:
            bd.line([(x0 + 10, y0 + 1), (x1 - 10, y0 + 1)], fill=cyan_c, width=2)

        badge_c = bull_c if is_up else bear_c
        sign = "+" if pct > 0 else ""
        bd.text((x0 + 12, y0 + 8), sym, font=f_sym, fill=cyan_c if is_focus else txt_main)

        # Auto-fit price text so it NEVER touches the mini sparkline on right
        p_txt, p_fnt, _ = _fit_s(bd, f"{_fmt_k(cur_p)} AETH", card_w - 84, 14, 10, True)
        bd.text((x0 + 12, y0 + 30), p_txt, font=p_fnt, fill=txt_main)
        bd.text((x0 + 12, y0 + 50), f"{'▲' if is_up else '▼'} {sign}{pct:.1f}%", font=f_sm_b, fill=badge_c)

        # Mini sparkline on right side of card
        mini_c = _build_candles_from_history(r, history_by_sym.get(sym, []), count=8)
        m_hi = max(c[3] for c in mini_c)
        m_lo = min(c[3] for c in mini_c)
        m_sp = max(1, m_hi - m_lo)
        pts = []
        for mi, mc in enumerate(mini_c):
            mx = x1 - 62 + int((mi / max(1, len(mini_c) - 1)) * 50)
            my = y0 + 46 - int(((mc[3] - m_lo) / m_sp) * 26)
            pts.append((mx, my))
        if len(pts) >= 2:
            bd.line(pts, fill=badge_c, width=2)

    # Chart Panel
    bd.rounded_rectangle((cx0, cy0, cx1, cy1), radius=12, fill=(12, 18, 34, 255), outline=(36, 48, 76, 255), width=1)
    # Horizontal grid + Auto-fit Y-axis labels
    for g in range(5):
        gy = cy0 + 26 + int((g / 4.0) * price_h)
        bd.line([(cx0 + 6, gy), (cx1 - 6, gy)], fill=grid_c, width=1)
        g_val = int(y_max - (g / 4.0) * y_span)
        gl_txt, gl_fnt, _ = _fit_s(bd, _fmt_k(g_val), 88, 11, 9, False)
        bd.text((cx1 + 10, gy - 6), gl_txt, font=gl_fnt, fill=txt_dim)

    # Dashed Support & Resistance Lines
    def _dashed_h(y_val, col, lbl):
        yp = _py(y_val)
        for dx in range(cx0 + 10, cx1 - 36, 12):
            bd.line([(dx, yp), (min(dx + 6, cx1 - 36), yp)], fill=col, width=1)
        bd.rounded_rectangle((cx1 - 32, yp - 8, cx1 - 6, yp + 8), radius=4, fill=(12, 18, 34, 255), outline=col, width=1)
        bd.text((cx1 - 23, yp - 5), lbl, font=_load_pil_font(10, True), fill=col)

    _dashed_h(res_lvl, bear_c, "R")
    _dashed_h(sup_lvl, bull_c, "S")

    # Chart top header + Pro legend
    info_txt = f"{focus_sym} — {focus_row['name']}  •  H: {_fmt_k(all_hi)}  L: {_fmt_k(all_lo)}"
    info_txt, info_fnt, _ = _fit_s(bd, info_txt, 430, 11, 9, True)
    bd.text((cx0 + 14, cy0 + 8), info_txt, font=info_fnt, fill=txt_main)

    leg_x = cx1 - 238
    for l_lbl, l_col in [("PRICE", gold_c), ("MA5", purple_c), ("R / S", cyan_c), ("VOL", bull_c)]:
        bd.ellipse((leg_x, cy0 + 11, leg_x + 6, cy0 + 17), fill=l_col)
        bd.text((leg_x + 9, cy0 + 8), l_lbl, font=_load_pil_font(10, True), fill=txt_dim)
        leg_x += 58

    # Candlesticks + Volume + Trend Area
    n = len(candles)
    step_x = (cw - 62) / max(1, n)
    bar_w = max(9, int(step_x * 0.54))
    line_pts = []
    candle_draw = []

    for i, (op, hi, lo, cl, sc) in enumerate(candles):
        mx = int(cx0 + 20 + i * step_x + step_x * 0.4)
        c_col = bull_c if cl >= op else bear_c
        line_pts.append((mx, _py(cl)))
        candle_draw.append((mx, op, hi, lo, cl, sc, c_col))

    # Subtle translucent area fill under close trendline
    if len(line_pts) >= 2:
        area_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(area_ov)
        base_y_area = cy0 + 26 + price_h
        poly = [(line_pts[0][0], base_y_area)] + line_pts + [(line_pts[-1][0], base_y_area)]
        ad.polygon(poly, fill=(56, 189, 248, 22))
        base = Image.alpha_composite(base, area_ov)
        bd = ImageDraw.Draw(base)

    for mx, op, hi, lo, cl, sc, c_col in candle_draw:
        bd.line([(mx, _py(hi)), (mx, _py(lo))], fill=c_col, width=2)
        by0 = _py(max(op, cl))
        by1 = _py(min(op, cl))
        if by1 - by0 < 4:
            by1 = by0 + 4
        bd.rectangle((mx - bar_w // 2, by0, mx + bar_w // 2, by1), fill=c_col)
        vh = max(4, min(vol_h - 4, int((sc / 1.5) * (vol_h - 6))))
        vy0 = cy1 - 6 - vh
        bd.rectangle((mx - bar_w // 2, vy0, mx + bar_w // 2, cy1 - 6), fill=(36, 99, 68, 220) if cl >= op else (120, 42, 54, 220))

    # MA5 Moving Average line
    closes_only = [c[3] for c in candles]
    ma_pts = []
    for i in range(len(closes_only)):
        win = closes_only[max(0, i - 4):i + 1]
        ma_pts.append((line_pts[i][0], _py(sum(win) / len(win))))
    if len(ma_pts) >= 2:
        bd.line(ma_pts, fill=purple_c, width=2)

    if len(line_pts) >= 2:
        bd.line(line_pts, fill=gold_c, width=2)

    # X-axis time labels
    for tx, tlbl in [(cx0 + 18, "-3h"), (cx0 + cw // 3, "-2h"), (cx0 + (cw * 2) // 3, "-1h"), (cx1 - 44, "Now")]:
        bd.text((tx, cy1 + 4), tlbl, font=f_sm, fill=txt_dim)

    # Footer + Market Sentiment Meter (Bull vs Bear)
    bd.text((26, 464), "Update tiap 10 menit • Fee jual 1.5% • Jeda Pakai 10 dtk • Klik ticker untuk ganti grafik", font=f_sm, fill=txt_dim)
    sm_x1, sm_x2 = 626, W - 26
    sm_y1, sm_y2 = 465, 477
    bd.text((sm_x1 - 74, 464), "SENTIMEN", font=_load_pil_font(10, True), fill=txt_dim)
    bd.rounded_rectangle((sm_x1, sm_y1, sm_x2, sm_y2), radius=5, fill=bear_c)
    bull_w = int((sm_x2 - sm_x1) * (sent_pct / 100.0))
    if bull_w > 4:
        bd.rounded_rectangle((sm_x1, sm_y1, sm_x1 + bull_w, sm_y2), radius=5, fill=bull_c)
    s_lbl = f"BULL {sent_pct}%" if sent_pct >= 50 else f"BEAR {100 - sent_pct}%"
    bd.text((sm_x2 - 58, 449), s_lbl, font=_load_pil_font(10, True), fill=bull_c if sent_pct >= 50 else bear_c)

    # 6 smooth animated frames (LIVE radar pulse + current price line & marker glow)
    frames = []
    last_mx, last_my = line_pts[-1]
    cp_txt, cp_fnt, _ = _fit_s(bd, _fmt_k(last_cl), 82, 11, 9, True)
    for f_idx in range(6):
        ang = (f_idx / 6.0) * math.pi * 2
        pulse = 0.5 + 0.5 * math.sin(ang)
        fr = base.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)

        # Pulsing LIVE badge top-right
        lx0, ly0, lx1, ly1 = W - 114, 16, W - 26, 39
        d.rounded_rectangle((lx0, ly0, lx1, ly1), radius=11, fill=(14, 52, 46, 255), outline=(52, 211, 153, int(140 + 110 * pulse)), width=1)
        dot_r = 3 + (1 if pulse > 0.5 else 0)
        d.ellipse((lx0 + 14 - dot_r, 27 - dot_r, lx0 + 14 + dot_r, 27 + dot_r), fill=(74, 222, 128, 255))
        d.text((lx0 + 25, 21), "LIVE", font=_load_pil_font(11, True), fill=(240, 253, 244, 255))

        # Horizontal dashed current price guide + right Y-axis pill
        for dx in range(cx0 + 8, cx1 - 2, 10):
            d.line([(dx, last_my), (min(dx + 5, cx1 - 2), last_my)], fill=(56, 189, 248, 170), width=1)
        d.rounded_rectangle((cx1 + 4, last_my - 11, W - 10, last_my + 11), radius=5, fill=(14, 165, 233, 255))
        d.text((cx1 + 10, last_my - 6), cp_txt, font=cp_fnt, fill=(8, 12, 24, 255))

        # Glowing radar ring on latest candle close
        pr = int(6 + 5 * pulse)
        d.ellipse((last_mx - pr, last_my - pr, last_mx + pr, last_my + pr), outline=(56, 189, 248, int(220 * (1.0 - 0.5 * pulse))), width=2)
        d.ellipse((last_mx - 4, last_my - 4, last_mx + 4, last_my + 4), fill=(255, 255, 255, 255), outline=cyan_c, width=2)

        comp = Image.alpha_composite(fr, ov).convert("P", palette=Image.Palette.ADAPTIVE, colors=224)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=140, loop=0, optimize=True)
    buf.seek(0)
    return buf

def _fit_text_in_box(
    draw_obj: ImageDraw.ImageDraw,
    text: str,
    max_w: int,
    start_size: int = 24,
    min_size: int = 12,
    bold: bool = True,
):
    txt = str(text or "").strip() or "-"
    for sz in range(start_size, min_size - 1, -1):
        font = _load_pil_font(sz, bold=bold)
        bbox = draw_obj.textbbox((0, 0), txt, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return txt, font
    font = _load_pil_font(min_size, bold=bold)
    trimmed = txt
    while len(trimmed) > 3:
        cand = trimmed[:-1] + "…"
        bbox = draw_obj.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return cand, font
        trimmed = trimmed[:-1]
    return txt, font



def _draw_faceted_diamond(
    d: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    bezel_col=(217, 119, 6, 255),
    gold_hi=(254, 240, 138, 255),
    gem_dark=(88, 28, 135, 255),
    gem_mid=(168, 85, 247, 255),
    gem_hi=(233, 213, 255, 255),
    s: int = 2,
) -> None:
    """Draw a beveled metallic gold bezel holding a faceted amethyst-violet diamond jewel."""
    outer = [(cx, cy - ry - 3 * s), (cx + rx + 3 * s, cy), (cx, cy + ry + 3 * s), (cx - rx - 3 * s, cy)]
    d.polygon(outer, fill=bezel_col, outline=gold_hi, width=max(1, s))
    inner = [(cx, cy - ry), (cx + rx, cy), (cx, cy + ry), (cx - rx, cy)]
    d.polygon(inner, fill=gem_dark)
    # 4 faceted triangles for convincing crystal depth
    d.polygon([(cx, cy - ry), (cx + rx, cy), (cx, cy)], fill=gem_mid)
    d.polygon([(cx, cy - ry), (cx, cy), (cx - rx, cy)], fill=gem_hi)
    d.polygon([(cx, cy + ry), (cx - rx, cy), (cx, cy)], fill=(126, 34, 206, 255))
    d.polygon([(cx, cy + ry), (cx, cy), (cx + rx, cy)], fill=(76, 29, 149, 255))
    # Tiny crisp white facet glint
    d.polygon(
        [(cx - rx * 0.45, cy - ry * 0.15), (cx - rx * 0.12, cy - ry * 0.55), (cx, cy - ry * 0.1)],
        fill=(255, 255, 255, 215),
    )
    d.line(inner + [inner[0]], fill=(254, 249, 195, 235), width=max(1, s))


def _build_sultan_imperial_static_frame(W: int, H: int, scale: float) -> Image.Image:
    """
    STRICT BORDER-ONLY Royal Imperial Cyber Gold-Violet frame (2x supersampled -> LANCZOS).
    Preserves 100% of the card interior untouched via strict perimeter geometry:
      - Outer thin Dark Royal Gold metallic rim
      - Subtle Champagne Gold hairline highlight
      - Inner thin Electric Violet line
      - 4 compact symmetrical corner brackets + small filigree + tiny diamond gemstones
    Zero center crowns, zero side wings, zero chains, zero interior overlap.
    """
    ss = 2
    sw, sh = W * ss, H * ss
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    sc = scale * ss

    dark_royal_gold = (161, 98, 7, 255)
    royal_gold = (217, 119, 6, 255)
    bright_gold = (250, 204, 21, 255)
    champagne = (254, 243, 199, 235)
    electric_violet = (168, 85, 247, 225)
    violet_hi = (216, 180, 254, 185)

    # 1. Outer thin metallic Dark Royal Gold frame
    d.rounded_rectangle((1 * ss, 1 * ss, sw - 2 * ss, sh - 2 * ss), radius=int(16 * sc), outline=dark_royal_gold, width=max(2, int(4.5 * ss)))
    d.rounded_rectangle((2 * ss, 2 * ss, sw - 3 * ss, sh - 3 * ss), radius=int(15 * sc), outline=royal_gold, width=max(1, int(2.6 * ss)))
    # 2. Subtle Champagne Gold highlight hairline
    d.rounded_rectangle((3 * ss, 3 * ss, sw - 4 * ss, sh - 4 * ss), radius=int(14 * sc), outline=champagne, width=max(1, int(1.2 * ss)))
    # 3. Thin Electric Violet inner line (cyber gold-violet signature)
    in_p = max(5, int(6.5 * ss))
    d.rounded_rectangle((in_p, in_p, sw - in_p - 1, sh - in_p - 1), radius=int(12 * sc), outline=electric_violet, width=max(1, int(1.6 * ss)))

    # 4. Compact symmetrical Royal Corner Brackets + tiny filigree + small diamond gemstones
    arm = int(42 * sc)
    inner_arm = int(26 * sc)
    for (kx, ky, dx, dy) in ((3 * ss, 3 * ss, 1, 1), (sw - 4 * ss, 3 * ss, -1, 1), (3 * ss, sh - 4 * ss, 1, -1), (sw - 4 * ss, sh - 4 * ss, -1, -1)):
        # Crisp thin L-bracket outer gold
        d.line([(kx, ky), (kx + dx * arm, ky)], fill=bright_gold, width=max(2, int(2.8 * ss)))
        d.line([(kx, ky), (kx, ky + dy * arm)], fill=bright_gold, width=max(2, int(2.8 * ss)))
        # Inner champagne parallel filigree line
        d.line([(kx + dx * int(6 * sc), ky + dy * int(5 * sc)), (kx + dx * inner_arm, ky + dy * int(5 * sc))], fill=champagne, width=max(1, int(1.1 * ss)))
        d.line([(kx + dx * int(5 * sc), ky + dy * int(6 * sc)), (kx + dx * int(5 * sc), ky + dy * inner_arm)], fill=champagne, width=max(1, int(1.1 * ss)))
        # Tiny geometric filigree flourish tucked cleanly in corner
        d.line([(kx + dx * inner_arm, ky + dy * int(5 * sc)), (kx + dx * (inner_arm + int(7 * sc)), ky + dy * int(2 * sc))], fill=violet_hi, width=max(1, ss))
        d.line([(kx + dx * int(5 * sc), ky + dy * inner_arm), (kx + dx * int(2 * sc), ky + dy * (inner_arm + int(7 * sc)))], fill=violet_hi, width=max(1, ss))
        # Small faceted royal diamond gemstone strictly inside the corner
        _draw_faceted_diamond(d, kx + dx * int(10 * sc), ky + dy * int(10 * sc), 5.5 * sc, 5.5 * sc, s=ss)

    return layer.resize((W, H), Image.Resampling.LANCZOS)


def _perimeter_point(t: float, x0: int, y0: int, x1: int, y1: int) -> tuple[float, float]:
    """Map normalized t in [0, 1) smoothly clockwise along rectangle perimeter."""
    w = max(1, x1 - x0)
    h = max(1, y1 - y0)
    perim = 2.0 * (w + h)
    dist = (t % 1.0) * perim
    if dist < w:
        return x0 + dist, float(y0)
    dist -= w
    if dist < h:
        return float(x1), y0 + dist
    dist -= h
    if dist < w:
        return x1 - dist, float(y1)
    dist -= w
    return float(x0), y1 - dist


def _draw_y_center(
    draw_obj: ImageDraw.ImageDraw,
    x: int,
    y_center: int,
    text: str,
    font,
    fill,
    shadow: bool = True,
):
    bbox = draw_obj.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    y = int(round(y_center - th / 2 - bbox[1]))
    if shadow:
        draw_obj.text((x + 1, y + 2), text, font=font, fill=(0, 0, 0, 175))
    draw_obj.text((x, y), text, font=font, fill=fill)


def _draw_xy_center(
    draw_obj: ImageDraw.ImageDraw,
    x_center: int,
    y_center: int,
    text: str,
    font,
    fill,
    shadow: bool = True,
):
    bbox = draw_obj.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = int(round(x_center - tw / 2 - bbox[0]))
    y = int(round(y_center - th / 2 - bbox[1]))
    if shadow:
        draw_obj.text((x + 1, y + 2), text, font=font, fill=(0, 0, 0, 175))
    draw_obj.text((x, y), text, font=font, fill=fill)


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
    is_sultan: bool = False,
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

        # 1. Avatar bulat di frame kiri (center 214, 324, diameter 224)
        av_size = 224
        av = _circle_avatar(avatar_bytes, av_size, display_name or 'M', (168, 85, 247))
        img.paste(av, (214 - av_size // 2, 324 - av_size // 2), av)

        # 2. Level number tepat di kanan teks LEVEL & kiri ikon crown (x=242..300, y_center=491)
        lvl_txt, f_lvl = _fit_text_in_box(d, str(level), max_w=58, start_size=36, min_size=18, bold=True)
        _draw_y_center(d, 242, 491, lvl_txt, f_lvl, (255, 255, 255, 255))

        # 3. Pill bawah kiri (Title / Fish Skill) — tepat di tengah pill sebelah kanan ikon bintang
        sub_pill = title_str if title_str else f"Fish Lv.{fish_level}"
        p_txt, f_pill = _fit_text_in_box(d, sub_pill, max_w=138, start_size=20, min_size=12, bold=True)
        _draw_xy_center(d, 228, 557, p_txt, f_pill, (235, 240, 248, 255))

        # 4. Nama Display — besar & pas di area header tanpa menabrak rambut karakter
        name_txt, f_name = _fit_text_in_box(d, display_name or "Member", max_w=310, start_size=50, min_size=22, bold=True)
        _draw_y_center(d, 405, 275, name_txt, f_name, (255, 255, 255, 255))

        # 5. Nama Server tepat sejajar tengah ikon Discord (y_center=331)
        srv_txt, f_srv = _fit_text_in_box(d, (server_name or "SERVER").upper(), max_w=270, start_size=23, min_size=13, bold=True)
        _draw_y_center(d, 462, 331, srv_txt, f_srv, (226, 232, 240, 255))

        # 6. Bio box (x=416..816, y_center=388)
        clean_bio = bio_text.strip() if bio_text and bio_text.strip() else "Always active with AETHERBOT"
        bio_quoted = f'"{clean_bio}"'
        bio_fit, f_bio = _fit_text_in_box(d, bio_quoted, max_w=400, start_size=23, min_size=13, bold=True)
        _draw_y_center(d, 416, 388, bio_fit, f_bio, (241, 245, 249, 255))

        # 7. Box 1: Total AETH Cash (ikon headset di kiri)
        _draw_y_center(d, 464, 470, "TOTAL AETH CASH:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        cash_fit, f_cash = _fit_text_in_box(d, total_cash_str, max_w=246, start_size=26, min_size=14, bold=True)
        _draw_y_center(d, 416, 516, cash_fit, f_cash, (74, 222, 128, 255))

        # 8. Box 2: Total Voice Time (ikon jam di kiri)
        _draw_y_center(d, 754, 470, "TOTAL VOICE TIME:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        voice_fit, f_voice = _fit_text_in_box(d, total_voice_str, max_w=246, start_size=26, min_size=14, bold=True)
        _draw_y_center(d, 706, 516, voice_fit, f_voice, (103, 232, 249, 255))

        # 9. Box 3: Partner Status
        _draw_y_center(d, 998, 470, "PARTNER STATUS:", _load_pil_font(15, bold=True), (203, 213, 225, 255))
        part_val = partner_str if partner_str else "Single"
        part_fit, f_part = _fit_text_in_box(d, part_val, max_w=228, start_size=27, min_size=14, bold=True)
        _draw_y_center(d, 998, 516, part_fit, f_part, (244, 114, 182, 255))

        # 10. Status label (sejajar dot status di x=416..436)
        _draw_y_center(d, 446, 603, st_lbl, _load_pil_font(20, bold=True), st_col)

        # 11. Tanggal gabung sejajar persis dengan 'Member Sejak' (y_center=603)
        join_fit, f_join = _fit_text_in_box(d, joined_str, max_w=225, start_size=21, min_size=13, bold=True)
        _draw_y_center(d, 726, 603, join_fit, f_join, (248, 250, 252, 255))

        # 12. Bottom-right server pill (kanan ikon crown)
        bsrv_fit, f_bsrv = _fit_text_in_box(d, (server_name or "SERVER").upper(), max_w=180, start_size=20, min_size=11, bold=True)
        _draw_xy_center(d, 1138, 603, bsrv_fit, f_bsrv, (235, 240, 248, 255))
        return img, st_col

    # Fallback jika profile_template.png tidak ditemukan
    W, H = 860, 320
    img = Image.new("RGBA", (W, H), (10, 15, 28, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, W - 16, H - 16), radius=18, fill=(17, 24, 42, 245), outline=(124, 58, 237, 180), width=2)
    av = _circle_avatar(avatar_bytes, 128, display_name or 'M', (168, 85, 247))
    img.paste(av, (52, 56), av)
    d.text((220, 40), (display_name or "Member")[:24], font=_load_pil_font(28, bold=True), fill=(248, 250, 252, 255))
    d.text((220, 82), f'"{bio_text or "AETHERBOT MEMBER"}"'[:45], font=_load_pil_font(15), fill=(56, 189, 248, 255))
    d.text((220, 130), f"Level {level}  •  {total_cash_str}  •  {total_voice_str}", font=_load_pil_font(16, bold=True), fill=(226, 232, 240, 255))
    return img, st_col


def render_profile_card_png(**kwargs) -> io.BytesIO:
    img, st_col = _render_profile_base_image(**kwargs)
    d = ImageDraw.Draw(img)
    if img.size == (1280, 720):
        d.ellipse((416, 603 - 10, 436, 603 + 10), fill=st_col)
        d.rounded_rectangle((6, 6, 1274, 714), radius=20, outline=(168, 85, 247, 220), width=4)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    buf.seek(0)
    return buf


def render_profile_card_gif(**kwargs) -> io.BytesIO:
    """Render kartu profil beranimasi (rotating neon avatar ring, pulsing outer border, sparkles & status glow)."""
    # Exclusive AAA Royal Fantasy Sultan Profile Card (1536×864 master + 16-frame seamless GIF)
    if bool(kwargs.get("is_sultan", False)):
        try:
            import sultan_profile_aaa as _saaa
            if _saaa.assets_available():
                return _saaa.render_sultan_profile_gif(
                    display_name=kwargs.get("display_name", "Unknown"),
                    level=kwargs.get("level", 1),
                    progress_pct=kwargs.get("progress_pct", 0.0),
                    total_voice_str=kwargs.get("total_voice_str", "0 jam 0 menit"),
                    total_cash_str=kwargs.get("total_cash_str", "0 AETH Cash"),
                    title_str=kwargs.get("title_str", ""),
                    partner_str=kwargs.get("partner_str", "Belum Ada"),
                    fish_level=kwargs.get("fish_level", 1),
                    avatar_bytes=kwargs.get("avatar_bytes", None),
                    server_name=kwargs.get("server_name", "AETHER SQUAD"),
                    bio_text=kwargs.get("bio_text", ""),
                    status_str=kwargs.get("status_str", "online"),
                    joined_str=kwargs.get("joined_str", "-"),
                    n_frames=10,
                    duration_ms=130,
                    gif_size=(800, 450),
                    load_font_fn=_load_pil_font,
                )
        except Exception:
            pass

    base_rgba, st_col = _render_profile_base_image(**kwargs)
    # Resize ke 1024x576 agar ukuran GIF ringan & upload Discord super cepat tapi tetap tajam
    scale = 1024 / 1280.0 if base_rgba.size == (1280, 720) else 1.0
    if scale != 1.0:
        base_rgba = base_rgba.resize((1024, 576), Image.Resampling.LANCZOS)

    W, H = base_rgba.size
    cx = int(round(214 * scale))
    cy = int(round(324 * scale))
    r_in = int(round(115 * scale))
    r_out = int(round(124 * scale))
    st_x = int(round(426 * scale))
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

    # Buat palet 256 warna bersama yang memberi bobot ekstra pada warna asli avatar (& emas untuk Sultan!)
    av_crop = base_rgba.crop((max(0, cx - r_in), max(0, cy - r_in), min(W, cx + r_in), min(H, cy + r_in))).convert("RGB")
    pal_canvas = base_rgba.convert("RGB").copy()
    pal_canvas.paste(av_crop.resize((320, 320), Image.Resampling.BILINEAR), (0, 0))
    if bool(kwargs.get("is_sultan", False)):
        _pd = ImageDraw.Draw(pal_canvas)
        _gold_swatches = [
            (250, 204, 21), (245, 158, 11), (254, 243, 199), (255, 251, 235),
            (217, 119, 6), (180, 83, 9), (120, 53, 15), (234, 179, 8),
            (168, 85, 247), (233, 213, 255), (126, 34, 206), (88, 28, 135),
        ]
        for _i, _gc in enumerate(_gold_swatches):
            _pd.rectangle((0, 320 + _i * 20, 320, 320 + (_i + 1) * 20), fill=_gc)
    shared_palette = pal_canvas.quantize(colors=256, method=Image.Quantize.MEDIANCUT)

    frames = []
    is_sultan = bool(kwargs.get("is_sultan", False))
    sultan_sparkles = [
        (int(365 * scale), int(235 * scale), 0.0),
        (int(760 * scale), int(250 * scale), 1.1),
        (int(640 * scale), int(165 * scale), 2.2),
        (int(345 * scale), int(445 * scale), 3.3),
        (int(1190 * scale), int(160 * scale), 4.4),
        (int(860 * scale), int(380 * scale), 0.7),
        (int(95 * scale), int(190 * scale), 1.8),
        (int(325 * scale), int(205 * scale), 2.9),
        (int(585 * scale), int(218 * scale), 4.0),
        (int(1235 * scale), int(340 * scale), 5.1),
        (int(1220 * scale), int(640 * scale), 0.4),
        (int(60 * scale), int(630 * scale), 3.6),
    ]
    sultan_static_frame = _build_sultan_imperial_static_frame(W, H, scale) if is_sultan else None
    n_frames = 12 if is_sultan else 8
    for f_idx in range(n_frames):
        fr = base_rgba.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)

        t = f_idx / n_frames
        ang = t * 360.0
        pulse = 0.5 + 0.5 * math.sin(t * math.pi * 2)

        if is_sultan:
            # 1a. Composite pre-rendered sculpted Imperial Gold frame + ornaments
            if sultan_static_frame is not None:
                fr = Image.alpha_composite(fr, sultan_static_frame)

            # Subtle violet-gold breathing glow strictly hugging perimeter
            od.rounded_rectangle(
                (2, 2, W - 3, H - 3),
                radius=max(8, int(15 * scale)),
                outline=(250, 204, 21, int(55 + 65 * pulse)),
                width=max(1, int(2.5 * scale)),
            )
            od.rounded_rectangle(
                (max(5, int(6.5 * scale)), max(5, int(6.5 * scale)), W - max(6, int(7.5 * scale)), H - max(6, int(7.5 * scale))),
                radius=max(6, int(12 * scale)),
                outline=(192, 132, 252, int(60 + 85 * (1.0 - pulse))),
                width=max(1, int(1.6 * scale)),
            )

            # 1b. Continuous clockwise Golden Laser Shimmer + trailing stardust particles
            for beam_offset in (0.0, 0.5):
                for step_i in range(18):
                    bt = (t + beam_offset - step_i * 0.008) % 1.0
                    bx, by = _perimeter_point(bt, 4, 4, W - 5, H - 5)
                    falloff = 1.0 - (step_i / 18.0)
                    ba = int(235 * (falloff ** 1.5))
                    br = max(2, int((2.6 if step_i < 4 else 1.8) * max(0.85, scale)))
                    bc = (255, 251, 235, ba) if step_i < 5 else (250, 204, 21, ba)
                    od.ellipse((bx - br, by - br, bx + br, by + br), fill=bc)
                # Subtle particle sparks trailing behind head
                hx, hy = _perimeter_point((t + beam_offset - 0.03) % 1.0, 8, 8, W - 9, H - 9)
                pr = max(1, int(2 * max(0.8, scale)))
                od.ellipse((hx - pr, hy - pr, hx + pr, hy + pr), fill=(254, 240, 138, int(140 + 95 * pulse)))

            # 1c. Alternating star-flare sparkle on the 4 small corner diamond gemstones only
            jewel_pts = [
                (int(13 * scale), int(13 * scale), 0.0),
                (W - int(13 * scale), int(13 * scale), 1.6),
                (int(13 * scale), H - int(13 * scale), 3.1),
                (W - int(13 * scale), H - int(13 * scale), 4.7),
            ]
            for jx, jy, jph in jewel_pts:
                jp = 0.5 + 0.5 * math.sin(t * math.pi * 2 + jph)
                jsz = int((4 + 6 * jp) * max(0.7, scale))
                ja = int(115 + 140 * jp)
                od.line([(jx - jsz, jy), (jx + jsz, jy)], fill=(255, 251, 235, ja), width=max(1, int(1.6 * scale)))
                od.line([(jx, jy - jsz), (jx, jy + jsz)], fill=(255, 251, 235, ja), width=max(1, int(1.6 * scale)))
                od.ellipse((jx - 2, jy - 2, jx + 2, jy + 2), fill=(255, 255, 255, ja))

            # 1d. Upgraded chamfered ★ SULTAN ★ banner flanked by twin mini-diamonds
            px1, py1, px2, py2 = int(404 * scale), int(203 * scale), int(564 * scale), int(236 * scale)
            ch = int(10 * scale)
            b_poly = [
                (px1 + ch, py1), (px2 - ch, py1),
                (px2, (py1 + py2) // 2),
                (px2 - ch, py2), (px1 + ch, py2),
                (px1, (py1 + py2) // 2),
            ]
            od.polygon([(x, y) for x, y in b_poly], fill=(32, 20, 6, 244), outline=(250, 204, 21, int(215 + 40 * pulse)))
            od.line(b_poly + [b_poly[0]], fill=(254, 240, 138, int(205 + 50 * pulse)), width=2)
            gx = px1 + int((px2 - px1) * ((t * 1.35) % 1.0))
            if px1 + 10 < gx < px2 - 10:
                od.line([(gx - 6, py2 - 3), (gx + 8, py1 + 3)], fill=(255, 251, 235, 115), width=5)
            f_sul = _load_pil_font(max(12, int(16 * scale)), bold=True)
            _draw_xy_center(od, (px1 + px2) // 2, (py1 + py2) // 2, "★ SULTAN ★", f_sul, (254, 243, 199, 255))

            # 1e. Animated golden divider shimmer beneath stat boxes
            y_div = int(558 * scale)
            x_d1, x_d2 = int(406 * scale), int(1236 * scale)
            od.line([(x_d1, y_div), (x_d2, y_div)], fill=(245, 158, 11, 135), width=2)
            dx_sh = x_d1 + int((x_d2 - x_d1) * t)
            od.line([(max(x_d1, dx_sh - 55), y_div), (min(x_d2, dx_sh + 55), y_div)], fill=(255, 251, 235, 235), width=3)

            # 2. Triple counter-rotating gold halo arcs around avatar
            if scale != 1.0:
                od.arc((cx - r_in, cy - r_in, cx + r_in, cy + r_in), start=ang, end=ang + 125, fill=(250, 204, 21, 250), width=5)
                od.arc((cx - r_in, cy - r_in, cx + r_in, cy + r_in), start=ang + 180, end=ang + 305, fill=(254, 240, 138, 240), width=4)
                od.arc((cx - r_out, cy - r_out, cx + r_out, cy + r_out), start=-ang, end=-ang + 110, fill=(245, 158, 11, 220), width=4)
                od.arc((cx - r_out, cy - r_out, cx + r_out, cy + r_out), start=-ang + 180, end=-ang + 250, fill=(255, 251, 235, 215), width=3)

                # 3. Pulsing status dot glow
                glow_r = st_r + int(3 + 3 * pulse)
                od.ellipse((st_x - glow_r, st_y - glow_r, st_x + glow_r, st_y + glow_r), fill=(st_col[0], st_col[1], st_col[2], int(80 + 70 * pulse)))
                od.ellipse((st_x - st_r, st_y - st_r, st_x + st_r, st_y + st_r), fill=st_col)
        else:
            # 1. Efek border luar neon berdenyut + sudut glow (Normal)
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

        # 4. Sparkle twinkles (gold stardust for Sultan, white for Normal)
        _sp_list = sultan_sparkles if is_sultan else sparkles
        for sx, sy, ph in _sp_list:
            sp = 0.5 + 0.5 * math.sin(t * math.pi * 2 + ph)
            sz = int((5 + 6 * sp) if is_sultan else (4 + 5 * sp))
            sa = int((110 + 145 * sp) if is_sultan else (90 + 165 * sp))
            _sp_col = (254, 240, 138, sa) if is_sultan else (233, 213, 255, sa)
            od.line([(sx - sz, sy), (sx + sz, sy)], fill=_sp_col, width=2)
            od.line([(sx, sy - sz), (sx, sy + sz)], fill=_sp_col, width=2)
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
    frames.clear()
    try:
        from aether_guard import trim_memory as _ag_trim
        _ag_trim()
    except Exception:
        pass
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
    """Render kartu tangkapan langka (Rare → Secret) 800x264 PNG dengan neon aura, grid cyber, bintang tier & auto-fit."""
    import os
    W, H = 800, 264
    palette = {
        "rare": ((168, 85, 247), (192, 132, 252), "RARE CATCH", 1),
        "epic": ((249, 115, 22), (251, 146, 60), "EPIC CATCH", 2),
        "mythic": ((250, 204, 21), (254, 240, 138), "MYTHIC CATCH", 3),
        "legendary": ((244, 63, 94), (254, 205, 211), "LEGENDARY CATCH", 4),
        "divine": ((56, 189, 248), (224, 242, 254), "DIVINE CATCH", 5),
        "transcendent": ((192, 132, 252), (244, 114, 182), "TRANSCENDENT", 6),
        "primordial": ((251, 146, 60), (254, 240, 138), "PRIMORDIAL CATCH", 7),
        "secret": ((255, 255, 255), (34, 211, 238), "SECRET ANOMALY", 8),
    }
    pri, sec, tag, tier_n = palette.get(rarity, ((56, 189, 248), (186, 230, 253), "SPECIAL CATCH", 1))

    def _fit_c(draw_obj: ImageDraw.ImageDraw, text: str, max_w: int, start_sz: int, min_sz: int = 10, bold: bool = True):
        txt = str(text or "")
        for sz in range(start_sz, min_sz - 1, -1):
            fnt = _load_pil_font(sz, bold=bold)
            bb = draw_obj.textbbox((0, 0), txt, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return txt, fnt, bb[2] - bb[0]
        fnt = _load_pil_font(min_sz, bold=bold)
        trimmed = txt
        while len(trimmed) > 2:
            cand = trimmed + "…"
            bb = draw_obj.textbbox((0, 0), cand, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return cand, fnt, bb[2] - bb[0]
            trimmed = trimmed[:-1]
        bb = draw_obj.textbbox((0, 0), trimmed, font=fnt)
        return trimmed, fnt, bb[2] - bb[0]

    # 1. Dark atmospheric gradient background
    bg = Image.new("RGBA", (W, H), (8, 12, 24, 255))
    bdraw = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / max(1, H - 1)
        bdraw.line([(0, y), (W, y)], fill=(
            int(8 + pri[0] * 0.08 * (1 - t)),
            int(12 + pri[1] * 0.06 * t),
            int(24 + pri[2] * 0.10 * (1 - t)),
            255,
        ))

    # Subtle alpha-blended cyber grid
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for gx in range(0, W, 36):
        gd.line([(gx, 0), (gx, H)], fill=(*pri, 16), width=1)
    for gy in range(0, H, 36):
        gd.line([(0, gy), (W, gy)], fill=(*pri, 16), width=1)
    bg = Image.alpha_composite(bg, grid)

    # Ambient rarity spotlight glow behind fish showcase & right edge
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gld = ImageDraw.Draw(glow)
    gld.ellipse((8, 18, 256, H - 18), fill=(*pri, min(140, 58 + tier_n * 10)))
    gld.ellipse((W - 220, -40, W + 60, 180), fill=(*sec, 42 + tier_n * 4))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    bg = Image.alpha_composite(bg, glow)

    # 2. Card Frame + holographic double-glitch border for SECRET
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ui)
    if rarity == "secret":
        d.rounded_rectangle((9, 10, W - 13, H - 12), radius=20, outline=(34, 211, 238, 210), width=2)
        d.rounded_rectangle((13, 12, W - 9, H - 10), radius=20, outline=(244, 63, 94, 200), width=2)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=20, fill=(13, 18, 34, 185), outline=(*pri, 215), width=3)
    if tier_n >= 4:
        d.rounded_rectangle((18, 18, W - 18, H - 18), radius=15, outline=(*sec, 95), width=1)

    # Corner HUD brackets
    for (cx0, cy0, dx, dy) in [(12, 12, 1, 1), (W - 12, 12, -1, 1), (12, H - 12, 1, -1), (W - 12, H - 12, -1, -1)]:
        d.line([(cx0, cy0 + dy * 22), (cx0, cy0), (cx0 + dx * 22, cy0)], fill=(*sec, 245), width=3)

    # 3. Artwork PNG museum OR animated species emoji showcase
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

    text_x = 324
    if art_path:
        try:
            cw, ch = 266, 196
            ax0, ay0 = 30, 34
            art_im = Image.open(art_path).convert("RGBA").resize((cw, ch), Image.Resampling.LANCZOS)
            c = 14
            poly = [(c, 0), (cw - c, 0), (cw, c), (cw, ch - c), (cw - c, ch), (c, ch), (0, ch - c), (0, c)]
            mask = Image.new("L", (cw, ch), 0)
            ImageDraw.Draw(mask).polygon(poly, fill=255)
            ui.paste(art_im, (ax0, ay0), mask)
            d.rounded_rectangle((ax0 - 2, ay0 - 2, ax0 + cw + 2, ay0 + ch + 2), radius=14, outline=(*pri, 210), width=2)
        except Exception:
            art_path = ""

    if not art_path:
        text_x = 204
        cx_s, cy_s = 112, H // 2
        # Multi-ring neon showcase frame around fish icon
        d.ellipse((cx_s - 72, cy_s - 72, cx_s + 72, cy_s + 72), outline=(*sec, 95), width=2)
        d.ellipse((cx_s - 62, cy_s - 62, cx_s + 62, cy_s + 62), fill=(10, 15, 28, 240), outline=(*pri, 240), width=3)
        if species_key:
            try:
                sp_gif = render_fish_species_emoji_gif(species_key, size=64)
                sp_im = Image.open(io.BytesIO(sp_gif)).convert("RGBA").resize((100, 100), Image.Resampling.NEAREST)
                ui.paste(sp_im, (cx_s - 50, cy_s - 50), sp_im)
            except Exception:
                av = _circle_avatar(avatar_bytes, 104, angler_name, pri)
                ui.paste(av, (cx_s - 52, cy_s - 52), av)
        else:
            av = _circle_avatar(avatar_bytes, 104, angler_name, pri)
            ui.paste(av, (cx_s - 52, cy_s - 52), av)

    # Tier star flares (Mythic+)
    if tier_n >= 3:
        for sx, sy, sr in [(W - 44, 48, 8), (W - 76, 84, 5), (text_x - 16, 48, 5)]:
            if tier_n >= 5 or sr >= 7:
                d.polygon([(sx, sy - sr), (sx + 2, sy - 2), (sx + sr, sy), (sx + 2, sy + 2), (sx, sy + sr), (sx - 2, sy + 2), (sx - sr, sy), (sx - 2, sy - 2)], fill=(*sec, 235))

    # 4. Crisp Auto-Fit Text Content
    max_tw = W - text_x - 36
    f_badge = _load_pil_font(12, bold=True)
    tb = d.textbbox((0, 0), tag, font=f_badge)
    bw_p = (tb[2] - tb[0]) + 28
    d.rounded_rectangle((text_x, 38, text_x + bw_p, 66), radius=12, fill=(*pri, 255))
    badge_txt_col = (10, 14, 24, 255) if rarity in ("mythic", "divine", "primordial", "secret") else (255, 255, 255, 255)
    d.text((text_x + 14, 45), tag, font=f_badge, fill=badge_txt_col)

    # Rarity stars pill right beside badge for high tiers
    if tier_n >= 4:
        star_txt = "★" * min(5, tier_n - 3)
        d.text((text_x + bw_p + 12, 44), star_txt, font=_load_pil_font(14, True), fill=(254, 240, 138, 255))

    fn_txt, f_fn, _ = _fit_c(d, fish_name, max_tw, 30, 18, bold=True)
    d.text((text_x + 1, 80), fn_txt, font=f_fn, fill=(0, 0, 0, 160))
    d.text((text_x, 78), fn_txt, font=f_fn, fill=(248, 250, 252, 255))

    # Price highlight bar
    val_txt, f_val, _ = _fit_c(d, f"Nilai Jual Shop: {sell_price_str}", max_tw - 18, 17, 12, bold=True)
    d.rounded_rectangle((text_x, 122, text_x + min(max_tw, 360), 156), radius=9, fill=(16, 42, 34, 220), outline=(74, 222, 128, 165), width=1)
    d.text((text_x + 12, 129), val_txt, font=f_val, fill=(74, 222, 128, 255))

    info1, f_i1, _ = _fit_c(d, f"Pemancing: {angler_name}  •  {rod_name}", max_tw, 13, 10, bold=False)
    d.text((text_x, 172), info1, font=f_i1, fill=(203, 213, 225, 255))
    info2, f_i2, _ = _fit_c(d, f"Fishing Skill Lv.{skill_level}  •  Pajang di !museum atau jual di !shop sell", max_tw, 12, 10, bold=False)
    d.text((text_x, 198), info2, font=f_i2, fill=(148, 163, 184, 230))

    final = Image.alpha_composite(bg, ui)
    buf = io.BytesIO()
    final.convert("RGB").save(buf, format="PNG")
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
        "divine_rod": ((2, 132, 199, 255), (56, 189, 248, 255), (254, 249, 195, 255)),
        "transcendent_rod": ((126, 34, 206, 255), (192, 132, 252, 255), (244, 114, 182, 255)),
        "primordial_rod": ((194, 65, 12, 255), (251, 146, 60, 255), (254, 240, 138, 255)),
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
        if rod_key in ("pro", "mythic", "celestial", "quantum", "sovereign", "divine_rod", "transcendent_rod", "primordial_rod"):
            sx = 44 + int(4 * math.cos(f_idx))
            sy = 12 + int(4 * math.sin(f_idx))
            d.line([(sx - 5, sy), (sx + 5, sy)], fill=spark_c, width=2)
            d.line([(sx, sy - 5), (sx, sy + 5)], fill=spark_c, width=2)
        if rod_key in ("mythic", "celestial", "quantum", "sovereign", "divine_rod", "transcendent_rod", "primordial_rod"):
            if rod_key == "mythic":
                ring_c = (250, 204, 21, 220)
            elif rod_key in ("celestial", "transcendent_rod"):
                ring_c = (192, 132, 252, 235)
            elif rod_key == "divine_rod":
                ring_c = (56, 189, 248, 245)
            elif rod_key == "primordial_rod":
                ring_c = (251, 146, 60, 245)
            else:
                ring_c = (34, 211, 238, 240)
            d.ellipse((39, 7, 49, 17), outline=ring_c, width=2)
        if rod_key in ("quantum", "sovereign", "divine_rod", "transcendent_rod", "primordial_rod"):
            d.ellipse((35, 3, 53, 21), outline=spark_c, width=1)
        if rod_key == "divine_rod":
            # Seraphic winged cross halo at rod tip
            d.polygon([(38, 12), (28, 6 + bob_y // 2), (34, 15)], fill=(224, 242, 254, 220))
            d.polygon([(50, 12), (60, 6 + bob_y // 2), (54, 15)], fill=(224, 242, 254, 220))
            d.ellipse((36, 1, 52, 6), outline=(254, 240, 138, 235), width=2)
        elif rod_key == "transcendent_rod":
            # Orbiting cosmic nebula dots & diagonal ring
            ox = 44 + int(11 * math.cos(f_idx * 1.05))
            oy = 12 + int(7 * math.sin(f_idx * 1.05))
            d.ellipse((ox - 3, oy - 3, ox + 3, oy + 3), fill=(244, 114, 182, 255))
            ox2 = 44 - int(11 * math.cos(f_idx * 1.05))
            oy2 = 12 - int(7 * math.sin(f_idx * 1.05))
            d.ellipse((ox2 - 2, oy2 - 2, ox2 + 2, oy2 + 2), fill=(56, 189, 248, 255))
            d.arc((30, 4, 58, 20), start=20, end=210, fill=(216, 180, 254, 235), width=2)
        elif rod_key == "primordial_rod":
            # Fiery meteor crown & pulsing solar aura
            r_out = 13 + int(2 * phase)
            d.ellipse((44 - r_out, 12 - r_out, 44 + r_out, 12 + r_out), outline=(239, 68, 68, 220), width=2)
            d.polygon([(38, 7), (41, 1), (44, 6), (47, 1), (50, 7)], fill=(250, 204, 21, 255))
            mx = 18 + int(18 * ((f_idx % 6) / 6.0))
            my = 16 + int(12 * ((f_idx % 6) / 6.0))
            d.ellipse((mx - 2, my - 2, mx + 2, my + 2), fill=(254, 215, 170, 235))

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
        "divine": ((2, 132, 199, 255), (56, 189, 248, 255), (254, 249, 195, 255)),
        "transcendent": ((107, 33, 168, 255), (192, 132, 252, 255), (249, 168, 212, 255)),
        "primordial": ((154, 52, 18, 255), (251, 146, 60, 255), (254, 240, 138, 255)),
        "secret": ((15, 23, 42, 255), (255, 255, 255, 255), (34, 211, 238, 255)),
    }
    dark_c, main_c, hi_c = palettes.get(rarity, palettes["common"])

    frames = []
    for f_idx in range(6):
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        phase = math.sin((f_idx / 6.0) * math.pi * 2)
        dy = int(round(3 * phase))
        tail_wag = int(round(4 * math.cos((f_idx / 6.0) * math.pi * 2)))

        if rarity == "divine":
            # Celestial winged diamond + golden halo
            flap = int(round(3 * phase))
            d.polygon([(22, 32 + dy), (4, 18 - flap), (10, 38 + dy)], fill=(224, 242, 254, 230))
            d.polygon([(42, 32 + dy), (60, 18 - flap), (54, 38 + dy)], fill=(224, 242, 254, 230))
            d.ellipse((20, 5 + dy, 44, 13 + dy), outline=(254, 240, 138, 255), width=2)
            d.polygon([(32, 14 + dy), (48, 32 + dy), (32, 52 + dy), (16, 32 + dy)], fill=dark_c, outline=main_c, width=2)
            d.polygon([(32, 21 + dy), (41, 32 + dy), (32, 45 + dy), (23, 32 + dy)], fill=hi_c)
        elif rarity == "transcendent":
            # Cosmic galaxy swirl ring + star core
            d.ellipse((8, 12, 56, 52), outline=main_c, width=2)
            d.arc((10, 16, 54, 48), start=(f_idx * 40) % 360, end=(f_idx * 40 + 210) % 360, fill=hi_c, width=3)
            d.polygon([(32, 10 + dy), (38, 26 + dy), (54, 32 + dy), (38, 38 + dy), (32, 54 + dy), (26, 38 + dy), (10, 32 + dy), (26, 26 + dy)], fill=dark_c, outline=hi_c, width=2)
            d.ellipse((26, 26 + dy, 38, 38 + dy), fill=(255, 255, 255, 255))
        elif rarity == "primordial":
            # Blazing meteor sun core + flame crown
            r_glow = 21 + int(3 * phase)
            d.ellipse((32 - r_glow, 32 - r_glow, 32 + r_glow, 32 + r_glow), outline=(239, 68, 68, 240), width=3)
            for k in range(8):
                ka = (k / 8.0) * math.pi * 2 + (f_idx * 0.25)
                x1, y1 = 32 + int(16 * math.cos(ka)), 32 + int(16 * math.sin(ka))
                x2, y2 = 32 + int(27 * math.cos(ka)), 32 + int(27 * math.sin(ka))
                d.line([(x1, y1), (x2, y2)], fill=hi_c, width=3)
            d.ellipse((18, 18, 46, 46), fill=dark_c, outline=main_c, width=3)
            d.ellipse((24, 24, 40, 40), fill=(254, 240, 138, 255))
        elif rarity == "secret":
            # Glitch eclipse anomaly with cyan/magenta shift
            gx = 2 if f_idx % 2 == 0 else -2
            d.ellipse((8 + gx, 8, 56 + gx, 56), outline=(34, 211, 238, 240), width=2)
            d.ellipse((8 - gx, 8, 56 - gx, 56), outline=(244, 63, 94, 220), width=2)
            d.ellipse((12, 12, 52, 52), fill=(9, 13, 24, 255), outline=(255, 255, 255, 255), width=3)
            # Bold white '?' mark
            d.arc((24, 18 + dy, 40, 32 + dy), start=190, end=45, fill=(255, 255, 255, 255), width=4)
            d.line([(32, 31 + dy), (32, 39 + dy)], fill=(255, 255, 255, 255), width=4)
            d.ellipse((29, 43 + dy, 35, 49 + dy), fill=(34, 211, 238, 255))
        elif rarity in ("mythic", "legendary"):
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

        # --- DIVINE (6) ---
        elif species_key == "seraphim_ray":
            cy = 34 + dy
            wing = int(round(6 * ph))
            d.ellipse((18, 4 + dy, 46, 12 + dy), outline=(254, 240, 138, 255), width=2)
            d.polygon([(32, cy - 12), (4, cy - 6 - wing), (20, cy + 12)], fill=(224, 242, 254, 255), outline=(56, 189, 248, 255))
            d.polygon([(32, cy - 12), (60, cy - 6 - wing), (44, cy + 12)], fill=(224, 242, 254, 255), outline=(56, 189, 248, 255))
            d.line([(32, cy + 10), (32 + dx, 58)], fill=(56, 189, 248, 255), width=3)
            d.ellipse((24, cy - 9, 40, cy + 9), fill=(56, 189, 248, 255), outline=(254, 249, 195, 255), width=2)
            d.ellipse((27, cy - 4, 31, cy), fill=(255, 255, 255, 255))
            d.ellipse((33, cy - 4, 37, cy), fill=(255, 255, 255, 255))

        elif species_key == "aurelia_jelly":
            cy = 24 + dy
            d.chord((14, cy - 14, 50, cy + 18), start=180, end=0, fill=(56, 189, 248, 235), outline=(254, 240, 138, 255), width=2)
            d.chord((20, cy - 9, 44, cy + 14), start=180, end=0, fill=(224, 242, 254, 230))
            for tx in (20, 27, 37, 44):
                sw = int(round(4 * math.sin(ang + tx * 0.2)))
                d.line([(tx, cy + 10), (tx + sw, cy + 28)], fill=(254, 240, 138, 240), width=2)
            d.ellipse((28, cy - 4, 36, cy + 4), fill=(255, 255, 255, 240))

        elif species_key == "valkyrie_marlin":
            cy = 34 + dy
            d.polygon([(18, cy), (4, cy - 11 + dx), (10, cy), (4, cy + 11 - dx)], fill=(250, 204, 21, 255))
            d.ellipse((15, cy - 10, 46, cy + 10), fill=(14, 165, 233, 255), outline=(254, 249, 195, 255), width=2)
            d.polygon([(22, cy - 10), (30, cy - 23), (38, cy - 10)], fill=(250, 204, 21, 255))
            d.polygon([(44, cy - 3), (61, cy), (44, cy + 3)], fill=(254, 249, 195, 255))
            d.ellipse((37, cy - 5, 42, cy), fill=(255, 255, 255, 255))

        elif species_key == "solaris_turtle":
            cy = 34 + dy
            d.ellipse((6, 8, 58, 56), outline=(254, 240, 138, 220), width=2)
            d.ellipse((14, cy - 12, 46, cy + 12), fill=(2, 132, 199, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((22, cy - 7, 38, cy + 7), fill=(250, 204, 21, 255))
            d.ellipse((43, cy - 5, 55, cy + 6), fill=(186, 230, 253, 255), outline=(254, 240, 138, 255), width=1)
            d.polygon([(18, cy + 10), (14, cy + 19), (25, cy + 12)], fill=(56, 189, 248, 255))
            d.polygon([(38, cy + 10), (42, cy + 19), (32, cy + 12)], fill=(56, 189, 248, 255))

        elif species_key == "zephyr_koi":
            cy = 34 + dy
            d.ellipse((18, 5 + dy, 46, 12 + dy), outline=(254, 249, 195, 235), width=2)
            d.polygon([(18, cy), (4, cy - 13 + dx), (9, cy), (4, cy + 13 - dx)], fill=(254, 240, 138, 255))
            d.ellipse((15, cy - 11, 52, cy + 11), fill=(224, 242, 254, 255), outline=(56, 189, 248, 255), width=2)
            d.ellipse((24, cy - 7, 36, cy + 4), fill=(250, 204, 21, 255))
            d.ellipse((42, cy - 4, 47, cy + 1), fill=(14, 165, 233, 255))

        elif species_key == "archangel_whale":
            cy = 36 + dy
            flap = int(round(5 * ph))
            d.ellipse((16, 4 + dy, 48, 12 + dy), outline=(254, 240, 138, 255), width=2)
            d.polygon([(26, cy - 10), (6, cy - 20 - flap), (18, cy - 4)], fill=(255, 255, 255, 240))
            d.polygon([(38, cy - 10), (58, cy - 20 - flap), (46, cy - 4)], fill=(255, 255, 255, 240))
            d.ellipse((10, cy - 11, 54, cy + 13), fill=(56, 189, 248, 255), outline=(254, 249, 195, 255), width=2)
            d.ellipse((41, cy - 4, 47, cy + 2), fill=(255, 255, 255, 255))

        # --- TRANSCENDENT (6) ---
        elif species_key == "nebula_leviathan":
            d.ellipse((6, 10, 58, 54), outline=(192, 132, 252, 220), width=2)
            pts = [(10 + i * 9, 34 + int(round(7 * math.sin(ang + i * 0.9)))) for i in range(6)]
            for px, py in pts[:-1]:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(126, 34, 206, 255), outline=(244, 114, 182, 255), width=2)
            hx, hy = pts[-1]
            d.ellipse((hx - 8, hy - 8, hx + 8, hy + 8), fill=(56, 189, 248, 255), outline=(255, 255, 255, 255), width=2)
            d.ellipse((hx + 1, hy - 3, hx + 5, hy + 1), fill=(254, 240, 138, 255))

        elif species_key == "pulsar_shark":
            cy = 34 + dy
            d.ellipse((7, 7, 57, 57), outline=(244, 114, 182, 230), width=2)
            d.polygon([(14, cy), (4, cy - 12 + dx), (4, cy + 12 + dx)], fill=(126, 34, 206, 255))
            d.polygon([(26, cy - 11), (34, cy - 24), (42, cy - 11)], fill=(232, 121, 249, 255))
            d.ellipse((12, cy - 11, 54, cy + 11), fill=(88, 28, 135, 255), outline=(56, 189, 248, 255), width=2)
            d.ellipse((42, cy - 4, 48, cy + 2), fill=(34, 211, 238, 255))

        elif species_key == "astral_hydra":
            cy = 36 + dy
            for hx_off, hy_off in [(-14, -10), (0, -17), (14, -10)]:
                hx = 32 + hx_off + int(2 * math.sin(ang + hx_off))
                hy = cy + hy_off
                d.line([(32, cy + 12), (hx, hy)], fill=(168, 85, 247, 255), width=4)
                d.ellipse((hx - 6, hy - 6, hx + 6, hy + 6), fill=(192, 132, 252, 255), outline=(255, 255, 255, 255), width=1)
                d.ellipse((hx - 2, hy - 2, hx + 2, hy + 2), fill=(34, 211, 238, 255))
            d.ellipse((18, cy + 2, 46, cy + 20), fill=(88, 28, 135, 255), outline=(244, 114, 182, 255), width=2)

        elif species_key == "quasar_kraken":
            cy = 25 + dy
            d.ellipse((12, cy - 15, 52, cy + 15), fill=(147, 51, 234, 255), outline=(56, 189, 248, 255), width=2)
            for tx in (18, 27, 37, 46):
                sw = int(round(5 * math.sin(ang + tx * 0.25)))
                d.line([(tx, cy + 12), (tx + sw, cy + 29)], fill=(232, 121, 249, 255), width=3)
            d.ellipse((22, cy - 3, 28, cy + 3), fill=(254, 240, 138, 255))
            d.ellipse((36, cy - 3, 42, cy + 3), fill=(254, 240, 138, 255))

        elif species_key == "infinity_serpent":
            # Figure-8 cosmic infinity loop serpent
            d.arc((8, 18, 34, 46), start=0, end=360, fill=(192, 132, 252, 255), width=4)
            d.arc((30, 18, 56, 46), start=0, end=360, fill=(56, 189, 248, 255), width=4)
            ox = 32 + int(20 * math.cos(ang))
            oy = 32 + int(10 * math.sin(2 * ang))
            d.ellipse((ox - 5, oy - 5, ox + 5, oy + 5), fill=(244, 114, 182, 255), outline=(255, 255, 255, 255), width=1)

        elif species_key == "galaxy_phoenix_koi":
            cy = 34 + dy
            flap = int(round(6 * ph))
            d.ellipse((6, 6, 58, 58), outline=(192, 132, 252, 235), width=2)
            d.polygon([(26, cy), (6, cy - 14 - flap), (16, cy + 8)], fill=(244, 114, 182, 255))
            d.polygon([(38, cy), (58, cy - 14 - flap), (48, cy + 8)], fill=(56, 189, 248, 255))
            d.ellipse((18, cy - 11, 46, cy + 11), fill=(126, 34, 206, 255), outline=(255, 255, 255, 255), width=2)
            d.ellipse((28, cy - 4, 36, cy + 4), fill=(254, 240, 138, 255))

        # --- PRIMORDIAL (6) ---
        elif species_key == "genesis_megalodon":
            cy = 35 + dy
            d.ellipse((6, 6, 58, 58), outline=(251, 146, 60, 245), width=3)
            d.polygon([(14, cy), (3, cy - 14 + dx), (3, cy + 14 + dx)], fill=(154, 52, 18, 255))
            d.polygon([(25, cy - 12), (35, cy - 26), (43, cy - 12)], fill=(239, 68, 68, 255))
            d.ellipse((12, cy - 12, 54, cy + 12), fill=(30, 41, 59, 255), outline=(251, 146, 60, 255), width=2)
            d.ellipse((42, cy - 5, 48, cy + 1), fill=(254, 240, 138, 255))
            d.line((38, cy + 6, 51, cy + 6), fill=(251, 146, 60, 255), width=2)

        elif species_key == "chaos_behemoth":
            cy = 36 + dy
            d.ellipse((8, 8, 56, 56), outline=(239, 68, 68, 240), width=2)
            d.polygon([(14, cy + 12), (10, cy - 10), (24, cy - 20), (40, cy - 20), (54, cy - 10), (50, cy + 12)], fill=(124, 45, 18, 255), outline=(251, 146, 60, 255), width=2)
            d.polygon([(18, cy - 16), (12, cy - 28), (25, cy - 20)], fill=(254, 240, 138, 255))
            d.polygon([(46, cy - 16), (52, cy - 28), (39, cy - 20)], fill=(254, 240, 138, 255))
            d.ellipse((21, cy - 7, 29, cy + 1), fill=(254, 240, 138, 255))
            d.ellipse((35, cy - 7, 43, cy + 1), fill=(254, 240, 138, 255))

        elif species_key == "titan_world_turtle":
            cy = 36 + dy
            d.ellipse((14, cy - 16, 48, cy + 14), fill=(22, 163, 74, 255), outline=(251, 146, 60, 255), width=2)
            d.ellipse((20, cy - 10, 42, cy + 8), fill=(14, 165, 233, 255))
            d.polygon([(26, cy - 16), (32, cy - 26), (38, cy - 16)], fill=(250, 204, 21, 255))
            d.ellipse((44, cy - 4, 56, cy + 8), fill=(180, 83, 9, 255), outline=(254, 240, 138, 255), width=1)

        elif species_key == "eternity_dragon":
            d.ellipse((6, 6, 58, 58), outline=(250, 204, 21, 235), width=2)
            pts = [(10 + i * 9, 34 + int(round(7 * math.sin(ang + i * 0.9)))) for i in range(6)]
            for px, py in pts[:-1]:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(234, 88, 12, 255), outline=(254, 240, 138, 255), width=2)
            hx, hy = pts[-1]
            d.ellipse((hx - 9, hy - 9, hx + 9, hy + 9), fill=(239, 68, 68, 255), outline=(254, 240, 138, 255), width=2)
            d.ellipse((hx + 1, hy - 4, hx + 5, hy), fill=(255, 255, 255, 255))

        elif species_key == "omega_leviathan":
            cy = 34 + dy
            d.ellipse((5, 5, 59, 59), outline=(251, 146, 60, 250), width=3)
            # Stylized Omega ring + lightning fin
            d.arc((16, 16, 48, 48), start=130, end=50, fill=(254, 240, 138, 255), width=5)
            d.line([(16, 46), (26, 46)], fill=(254, 240, 138, 255), width=4)
            d.line([(38, 46), (48, 46)], fill=(254, 240, 138, 255), width=4)
            d.ellipse((26, 26, 38, 38), fill=(239, 68, 68, 255), outline=(255, 255, 255, 255), width=2)

        elif species_key == "origin_aether_god":
            cy = 35 + dy
            r_glow = 24 + int(2 * ph)
            d.ellipse((32 - r_glow, 32 - r_glow, 32 + r_glow, 32 + r_glow), outline=(250, 204, 21, 255), width=3)
            d.polygon([(14, cy + 10), (12, cy - 8), (22, cy), (32, cy - 18), (42, cy), (52, cy - 8), (50, cy + 10)], fill=(251, 146, 60, 255), outline=(254, 249, 195, 255), width=2)
            d.ellipse((24, cy - 2, 40, cy + 14), fill=(254, 240, 138, 255), outline=(239, 68, 68, 255), width=2)
            d.ellipse((29, cy + 3, 35, cy + 9), fill=(255, 255, 255, 255))

        # --- SECRET (3) ---
        elif species_key == "glitch_phantom_koi":
            cy = 34 + dy
            gx = 3 if f_idx % 2 == 0 else -3
            # Cyan/Magenta ghost offset koi silhouette
            d.ellipse((15 + gx, cy - 11, 51 + gx, cy + 11), outline=(34, 211, 238, 240), width=2)
            d.ellipse((15 - gx, cy - 11, 51 - gx, cy + 11), outline=(244, 63, 94, 220), width=2)
            d.polygon([(18, cy), (5, cy - 12 + dx), (5, cy + 12 - dx)], fill=(255, 255, 255, 255))
            d.ellipse((15, cy - 10, 50, cy + 10), fill=(15, 23, 42, 255), outline=(255, 255, 255, 255), width=2)
            d.line([(20, cy - 2), (44, cy - 2)], fill=(34, 211, 238, 255), width=2)
            d.ellipse((40, cy - 5, 45, cy), fill=(255, 255, 255, 255))

        elif species_key == "eclipse_void_monarch":
            cy = 34 + dy
            d.ellipse((6, 6, 58, 58), outline=(255, 255, 255, 245), width=3)
            d.ellipse((12, 12, 52, 52), fill=(9, 13, 24, 255), outline=(192, 132, 252, 255), width=2)
            # Floating sovereign crown above eclipse
            d.polygon([(20, 22 + dy), (18, 10 + dy), (26, 17 + dy), (32, 7 + dy), (38, 17 + dy), (46, 10 + dy), (44, 22 + dy)], fill=(250, 204, 21, 255))
            d.ellipse((25, cy - 4, 39, cy + 6), fill=(255, 255, 255, 255))
            d.ellipse((28, cy - 2, 36, cy + 4), fill=(9, 13, 24, 255))

        elif species_key == "zero_aether_sovereign":
            gx = 2 if f_idx % 2 == 0 else -2
            # Singularity void core with double orbital rings & crown
            d.ellipse((4 + gx, 4, 60 + gx, 60), outline=(34, 211, 238, 245), width=2)
            d.ellipse((8 - gx, 8, 56 - gx, 56), outline=(255, 255, 255, 255), width=2)
            d.ellipse((15, 15, 49, 49), fill=(5, 7, 15, 255), outline=(250, 204, 21, 255), width=2)
            # Glowing "0" singularity emblem inside
            d.ellipse((24, 21 + dy // 2, 40, 43 + dy // 2), outline=(255, 255, 255, 255), width=4)
            d.line([(24, 43 + dy // 2), (40, 21 + dy // 2)], fill=(34, 211, 238, 255), width=2)
            ox = 32 + int(24 * math.cos(ang))
            oy = 32 + int(24 * math.sin(ang))
            d.ellipse((ox - 3, oy - 3, ox + 3, oy + 3), fill=(254, 240, 138, 255))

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
