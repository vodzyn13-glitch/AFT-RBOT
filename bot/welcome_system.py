import asyncio
import io
import math
import os
import sqlite3

import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

DB_PATH = os.getenv("DB_PATH", "aetherbot.db")
WIDTH, HEIGHT = 1000, 500

COLOR_WELCOME = discord.Color.from_rgb(124, 58, 237)
COLOR_GOODBYE = discord.Color.from_rgb(190, 24, 93)
COLOR_PRIMARY = discord.Color.from_rgb(88, 28, 165)


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.execute("PRAGMA busy_timeout = 30000")
    return con


def init_welcome_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS welcome_settings (
                guild_id TEXT PRIMARY KEY,
                welcome_channel_id TEXT,
                goodbye_channel_id TEXT,
                welcome_enabled INTEGER DEFAULT 1,
                goodbye_enabled INTEGER DEFAULT 1,
                welcome_image INTEGER DEFAULT 1,
                goodbye_image INTEGER DEFAULT 1,
                welcome_message TEXT DEFAULT 'Selamat datang {mention} di {server}!',
                goodbye_message TEXT DEFAULT 'Sampai jumpa {username}!'
            )
        """)


def get_settings(guild_id):
    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO welcome_settings (guild_id) VALUES (?)",
            (str(guild_id),)
        )
        row = con.execute(
            "SELECT * FROM welcome_settings WHERE guild_id=?",
            (str(guild_id),)
        ).fetchone()

    return {
        "welcome_channel": row[1],
        "goodbye_channel": row[2],
        "welcome_enabled": row[3],
        "goodbye_enabled": row[4],
        "welcome_image": row[5],
        "goodbye_image": row[6],
        "welcome_message": row[7],
        "goodbye_message": row[8],
    }


def update_setting(guild_id, column, value):
    allowed = {
        "welcome_channel_id", "goodbye_channel_id",
        "welcome_enabled", "goodbye_enabled",
        "welcome_image", "goodbye_image",
        "welcome_message", "goodbye_message"
    }

    if column not in allowed:
        return

    with db() as con:
        con.execute(
            "INSERT OR IGNORE INTO welcome_settings (guild_id) VALUES (?)",
            (str(guild_id),)
        )
        con.execute(
            f"UPDATE welcome_settings SET {column}=? WHERE guild_id=?",
            (value, str(guild_id))
        )


def font(size, bold=False):
    path = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    )

    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _draw_hud_corners(draw, box, length=26, color=(190, 120, 255, 230), width=4):
    x1, y1, x2, y2 = box
    # Top-left
    draw.line([(x1, y1 + length), (x1, y1), (x1 + length, y1)], fill=color, width=width)
    # Top-right
    draw.line([(x2 - length, y1), (x2, y1), (x2, y1 + length)], fill=color, width=width)
    # Bottom-left
    draw.line([(x1, y2 - length), (x1, y2), (x1 + length, y2)], fill=color, width=width)
    # Bottom-right
    draw.line([(x2 - length, y2), (x2, y2), (x2, y2 - length)], fill=color, width=width)


def _render_card_image(avatar_bytes, display_name, username, guild_name, member_count, welcome=True, brand_name=None):
    from PIL import ImageChops

    # AI Cyber Command Center Palette (Deep Black, Dark Purple, Electric Violet, Neon Cyan)
    if welcome:
        bg_left = (5, 4, 13)
        bg_right = (24, 9, 48)
        glow_primary = (138, 43, 226, 145)
        glow_secondary = (56, 189, 248, 85)
        accent = (192, 132, 252)
        accent_bright = (238, 224, 255)
        neon_cyan = (56, 189, 248)
        ring_outer = (168, 85, 247, 255)
        ring_inner = (56, 189, 248, 255)
        pill_bg = (32, 14, 62, 215)
        pill_border = (56, 189, 248, 230)
        title_text = "WELCOME"
        tag_text = "SYSTEM // NEW ARRIVAL"
        status_dot_col = (74, 222, 128)
        status_txt = "MEMBER VERIFIED • ONLINE"
        badge_text = f"MEMBER #{member_count:,}" if member_count else "NEW MEMBER"
    else:
        bg_left = (6, 4, 12)
        bg_right = (38, 8, 34)
        glow_primary = (190, 24, 93, 135)
        glow_secondary = (138, 43, 226, 75)
        accent = (244, 114, 182)
        accent_bright = (252, 231, 243)
        neon_cyan = (56, 189, 248)
        ring_outer = (219, 39, 119, 255)
        ring_inner = (249, 168, 212, 255)
        pill_bg = (68, 14, 44, 215)
        pill_border = (244, 114, 182, 230)
        title_text = "GOODBYE"
        tag_text = "SYSTEM // DEPARTURE"
        status_dot_col = (244, 114, 182)
        status_txt = "SESSION CLOSED • OFFLINE"
        badge_text = f"MEMBERS: {member_count:,}" if member_count else "MEMBER LEFT"

    # 1. Deep Black -> Dark Purple gradient background
    base = Image.new("RGBA", (WIDTH, HEIGHT), bg_left + (255,))
    base_draw = ImageDraw.Draw(base)
    for x in range(WIDTH):
        t = x / (WIDTH - 1)
        r = int(bg_left[0] + (bg_right[0] - bg_left[0]) * t)
        g = int(bg_left[1] + (bg_right[1] - bg_left[1]) * t)
        b = int(bg_left[2] + (bg_right[2] - bg_left[2]) * t)
        base_draw.line([(x, 0), (x, HEIGHT)], fill=(r, g, b, 255))

    # 2. Cyber grid + subtle circuit lines
    grid_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid_layer)
    grid_color = (140, 82, 255, 18) if welcome else (215, 75, 150, 18)
    for gx in range(0, WIDTH, 40):
        gd.line([(gx, 0), (gx, HEIGHT)], fill=grid_color, width=1)
    for gy in range(0, HEIGHT, 40):
        gd.line([(0, gy), (WIDTH, gy)], fill=grid_color, width=1)
    # Subtle circuit traces
    gd.line([(360, 48), (620, 48), (645, 70), (WIDTH - 50, 70)], fill=neon_cyan + (38,), width=2)
    gd.line([(360, HEIGHT - 48), (680, HEIGHT - 48), (705, HEIGHT - 68), (WIDTH - 50, HEIGHT - 68)], fill=accent + (38,), width=2)
    base = Image.alpha_composite(base, grid_layer)

    # 3. Ambient cyan-violet glows
    glow_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gl = ImageDraw.Draw(glow_layer)
    gl.ellipse((35, 50, 415, 430), fill=glow_primary)
    gl.ellipse((660, -50, 1050, 320), fill=glow_secondary)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(70))
    base = Image.alpha_composite(base, glow_layer)

    # 4. Command Center HUD Frame
    panel_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel_layer)
    pd.rounded_rectangle(
        (24, 24, WIDTH - 24, HEIGHT - 24),
        radius=22,
        fill=(8, 6, 18, 192),
        outline=accent + (105,),
        width=2,
    )
    _draw_hud_corners(pd, (18, 18, WIDTH - 18, HEIGHT - 18), length=28, color=neon_cyan + (235,), width=3)
    base = Image.alpha_composite(base, panel_layer)

    # 5. Holographic Circular Avatar Frame (Left)
    avatar_size = 212
    avatar_x, avatar_y = 88, 106
    cx = avatar_x + avatar_size // 2
    cy = avatar_y + avatar_size // 2

    halo_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo_layer)
    hd.ellipse(
        (avatar_x - 18, avatar_y - 18, avatar_x + avatar_size + 18, avatar_y + avatar_size + 18),
        outline=ring_outer,
        width=10,
    )
    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(10))
    base = Image.alpha_composite(base, halo_layer)

    if avatar_bytes:
        try:
            avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            avatar = ImageOps.fit(avatar, (avatar_size, avatar_size), method=Image.Resampling.LANCZOS)
        except Exception:
            avatar = Image.new("RGBA", (avatar_size, avatar_size), (45, 22, 85, 255))
    else:
        avatar = Image.new("RGBA", (avatar_size, avatar_size), (45, 22, 85, 255))

    mask = Image.new("L", (avatar_size, avatar_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)

    avatar_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    avatar_layer.paste(avatar, (avatar_x, avatar_y), mask)
    ad = ImageDraw.Draw(avatar_layer)
    ad.ellipse(
        (avatar_x - 4, avatar_y - 4, avatar_x + avatar_size + 4, avatar_y + avatar_size + 4),
        outline=ring_inner,
        width=3,
    )
    base = Image.alpha_composite(base, avatar_layer)

    # 6. UI Text & HUD Panels (Right)
    ui_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ui_layer)

    # Member badge pill below avatar
    badge_font = font(16, True)
    bb = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = 18, 9
    pill_w, pill_h = bw + pad_x * 2, bh + pad_y * 2
    px1 = cx - pill_w // 2
    py1 = avatar_y + avatar_size + 32
    draw.rounded_rectangle(
        (px1, py1, px1 + pill_w, py1 + pill_h),
        radius=pill_h // 2,
        fill=pill_bg,
        outline=pill_border,
        width=2,
    )
    draw.text((px1 + pad_x, py1 + pad_y - 2), badge_text, font=badge_font, fill=(255, 255, 255, 255))

    rx = 365

    # Top tag pill + brand tag
    tag_font = font(14, True)
    tb = draw.textbbox((0, 0), tag_text, font=tag_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.rounded_rectangle(
        (rx, 66, rx + tw + 26, 66 + th + 14),
        radius=12,
        fill=(18, 12, 38, 210),
        outline=neon_cyan + (185,),
        width=1,
    )
    draw.text((rx + 13, 66 + 6), tag_text, font=tag_font, fill=neon_cyan + (255,))

    # Big Title (WELCOME / GOODBYE)
    title_font = font(68, True)
    draw.text((rx + 3, 110 + 3), title_text, font=title_font, fill=(0, 0, 0, 165))
    draw.text((rx, 110), title_text, font=title_font, fill=accent_bright + (255,))

    # Display name & handle
    clean_display = (display_name or "Member")[:24]
    name_font = font(34, True)
    draw.text((rx + 2, 196 + 2), clean_display, font=name_font, fill=(0, 0, 0, 140))
    draw.text((rx, 196), clean_display, font=name_font, fill=(255, 255, 255, 255))

    clean_user = f"@{username[:28]}" if username else ""
    if clean_user:
        draw.text((rx, 240), clean_user, font=font(19, False), fill=(185, 175, 230, 235))

    # Holographic divider
    div_y = 286
    draw.line([(rx, div_y), (WIDTH - 56, div_y)], fill=accent + (110,), width=2)
    draw.ellipse((rx - 3, div_y - 3, rx + 5, div_y + 5), fill=neon_cyan + (255,))

    # Server HUD Panel
    clean_guild = (guild_name or "Discord Server")[:30]
    draw.rounded_rectangle(
        (rx, 306, WIDTH - 56, 348),
        radius=10,
        fill=(15, 11, 32, 200),
        outline=accent + (100,),
        width=1,
    )
    draw.text((rx + 14, 316), f"SERVER  //  {clean_guild.upper()}", font=font(17, True), fill=(230, 220, 255, 245))

    # System Status Panel (with blinking dot slot)
    draw.rounded_rectangle(
        (rx, 360, WIDTH - 56, 404),
        radius=10,
        fill=(12, 10, 28, 215),
        outline=neon_cyan + (140,),
        width=1,
    )
    draw.text((rx + 14, 372), "STATUS", font=font(15, True), fill=(180, 175, 215, 230))
    draw.text((rx + 116, 372), status_txt, font=font(16, True), fill=neon_cyan + (255,))

    # Footer
    footer_brand = brand_name or "ΛΞTHERBØT"
    draw.text(
        (rx, 424),
        f"{footer_brand}  •  ADVANCED DISCORD SYSTEM",
        font=font(14, True),
        fill=accent + (210,),
    )

    static_card = Image.alpha_composite(base, ui_layer)

    # Title mask for neon light sweep across WELCOME / GOODBYE
    title_mask = Image.new("L", (WIDTH, HEIGHT), 0)
    tmd = ImageDraw.Draw(title_mask)
    tmd.rounded_rectangle((rx - 6, 106, rx + 440, 188), radius=14, fill=255)
    title_mask = title_mask.filter(ImageFilter.GaussianBlur(8))

    # 20-frame seamless AI Cyber Command Center loop
    num_frames = 20
    rgba_frames = []
    particles = [
        (45, 75, 2, 0.2, True), (62, 415, 3, 1.4, False), (285, 65, 2, 2.6, True),
        (320, 425, 2, 3.8, False), (430, 58, 2, 1.1, True), (540, 442, 3, 4.7, True),
        (640, 62, 2, 2.2, False), (745, 438, 2, 5.3, True), (845, 72, 3, 0.7, False),
        (915, 410, 2, 3.3, True), (935, 165, 2, 1.9, True), (495, 265, 2, 4.1, False),
    ]
    dot_x, dot_y = rx + 92, 382

    for idx in range(num_frames):
        t = idx / num_frames
        phase = t * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)

        # Neon light sweep across WELCOME / GOODBYE
        sweep_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        swd = ImageDraw.Draw(sweep_layer)
        sweep_x = int((rx - 40) + 520 * t)
        for off, col in ((-16, accent + (65,)), (0, neon_cyan + (140,)), (14, accent_bright + (95,))):
            sx = sweep_x + off
            swd.polygon([(sx - 18, 100), (sx + 10, 100), (sx - 24, 194), (sx - 52, 194)], fill=col)
        sweep_layer = sweep_layer.filter(ImageFilter.GaussianBlur(6))
        sr, sg, sb, sa = sweep_layer.split()
        sa = ImageChops.multiply(sa, title_mask)
        sweep_layer = Image.merge("RGBA", (sr, sg, sb, sa))

        anim_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        ad_anim = ImageDraw.Draw(anim_layer)

        # 1. Floating digital particles
        for px0, py0, rad, p_off, is_cyan in particles:
            dy = int((t * 32 + p_off * 10) % 32)
            py = py0 - dy
            pa = int(75 + 170 * (0.5 + 0.5 * math.sin(phase + p_off)))
            pcol = neon_cyan if is_cyan else accent_bright
            ad_anim.ellipse((px0 - rad, py - rad, px0 + rad, py + rad), fill=pcol + (pa,))

        # 2. Holographic scanline moving across right command area
        scan_x = int(rx + ((WIDTH - 56) - rx) * t)
        ad_anim.line([(scan_x, 54), (scan_x, HEIGHT - 54)], fill=neon_cyan + (60,), width=2)
        ad_anim.line([(scan_x + 5, 54), (scan_x + 5, HEIGHT - 54)], fill=accent + (32,), width=1)

        # 3. Rotating dual cyber-arcs around member avatar
        rot_deg = idx * (360 / num_frames)
        outer_box = (avatar_x - 16, avatar_y - 16, avatar_x + avatar_size + 16, avatar_y + avatar_size + 16)
        ad_anim.arc(outer_box, start=rot_deg, end=rot_deg + 95, fill=neon_cyan + (235,), width=4)
        ad_anim.arc(outer_box, start=rot_deg + 180, end=rot_deg + 275, fill=ring_outer[:3] + (235,), width=4)

        inner_box = (avatar_x - 9, avatar_y - 9, avatar_x + avatar_size + 9, avatar_y + avatar_size + 9)
        rev_deg = -rot_deg
        ad_anim.arc(inner_box, start=rev_deg, end=rev_deg + 65, fill=accent_bright + (200,), width=2)
        ad_anim.arc(inner_box, start=rev_deg + 180, end=rev_deg + 245, fill=neon_cyan + (200,), width=2)

        orb_rad = (avatar_size // 2) + 16
        for ang_off in (0, 180):
            ang = math.radians(rot_deg + ang_off)
            ox = int(cx + orb_rad * math.cos(ang))
            oy = int(cy + orb_rad * math.sin(ang))
            ad_anim.ellipse((ox - 4, oy - 4, ox + 4, oy + 4), fill=(255, 255, 255, 245), outline=neon_cyan + (255,), width=2)

        # 4. Soft blinking status dot on STATUS panel
        dot_a = int(80 + 175 * pulse)
        dot_r = int(5 + 3 * pulse)
        ad_anim.ellipse((dot_x - dot_r - 3, dot_y - dot_r - 3, dot_x + dot_r + 3, dot_y + dot_r + 3), fill=status_dot_col + (int(dot_a * 0.4),))
        ad_anim.ellipse((dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r), fill=status_dot_col + (dot_a,))

        # 5. Animated diagonal status bars (top-right & inside status panel)
        active_bar = idx % 8
        for b_i in range(4):
            bx_top = WIDTH - 122 + b_i * 15
            b_alpha = 235 if (active_bar // 2) == b_i else 55
            ad_anim.line([(bx_top, 78), (bx_top + 7, 66)], fill=neon_cyan + (b_alpha,), width=4)

            bx_st = WIDTH - 122 + b_i * 14
            ad_anim.line([(bx_st, 389), (bx_st + 7, 375)], fill=neon_cyan + (b_alpha,), width=4)

        # 6. Moving HUD rail pulse + divider comet
        rail_x = int(rx + ((WIDTH - 70) - rx) * pulse)
        ad_anim.line([(max(rx, rail_x - 40), div_y), (min(WIDTH - 56, rail_x + 40), div_y)], fill=neon_cyan + (200,), width=3)
        ad_anim.ellipse((rail_x - 4, div_y - 4, rail_x + 4, div_y + 4), fill=(255, 255, 255, 245))

        composed = Image.alpha_composite(static_card, sweep_layer)
        composed = Image.alpha_composite(composed, anim_layer)
        rgba_frames.append(composed.convert("RGB"))

    shared_pal = rgba_frames[0].quantize(colors=192, method=Image.Quantize.MEDIANCUT)
    pal_frames = [f.quantize(palette=shared_pal, dither=Image.Dither.NONE) for f in rgba_frames]

    output = io.BytesIO()
    pal_frames[0].save(
        output,
        format="GIF",
        save_all=True,
        append_images=pal_frames[1:],
        duration=70,
        loop=0,
        optimize=True,
    )
    output.seek(0)
    return output


async def make_card(member, welcome=True):
    avatar_bytes = None
    try:
        avatar_bytes = await member.display_avatar.read()
    except Exception:
        avatar_bytes = None

    brand_name = None
    try:
        from core import is_auto_brand_enabled, format_guild_brand_name
        if is_auto_brand_enabled(member.guild.id):
            brand_name = format_guild_brand_name(member.guild.name)
    except Exception:
        brand_name = None

    return await asyncio.to_thread(
        _render_card_image,
        avatar_bytes=avatar_bytes,
        display_name=member.display_name,
        username=member.name,
        guild_name=member.guild.name,
        member_count=member.guild.member_count or 0,
        welcome=welcome,
        brand_name=brand_name,
    )


def build_member_embed(member, message, welcome=True, filename=None):
    embed = discord.Embed(
        title="✦ WELCOME TO THE SERVER" if welcome else "✦ GOODBYE FROM THE SERVER",
        description=message,
        color=COLOR_WELCOME if welcome else COLOR_GOODBYE,
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(
        name="Member",
        value=f"{member.display_name}\n`@{member.name}`",
        inline=True,
    )
    embed.add_field(
        name="Server",
        value=member.guild.name,
        inline=True,
    )
    embed.add_field(
        name="Total Member",
        value=f"**#{member.guild.member_count or 0:,}**",
        inline=True,
    )
    if member.guild.icon:
        embed.set_thumbnail(url=member.guild.icon.url)
    if filename:
        embed.set_image(url=f"attachment://{filename}")
    embed.set_footer(text="ΛΞTHERBØT • Welcome & Goodbye System")
    return embed


class WelcomeSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        init_welcome_db()

    def _format_message(self, template, member, welcome):
        try:
            return template.format(
                mention=member.mention if welcome else member.display_name,
                username=member.display_name,
                user=member.display_name,
                server=member.guild.name,
                member_count=member.guild.member_count or 0
            )
        except (KeyError, ValueError):
            return (
                f"Selamat datang {member.mention}!"
                if welcome else
                f"Sampai jumpa {member.display_name}!"
            )

    async def send_member_card(self, member, welcome):
        settings = get_settings(member.guild.id)

        enabled_key = "welcome_enabled" if welcome else "goodbye_enabled"
        channel_key = "welcome_channel" if welcome else "goodbye_channel"
        image_key = "welcome_image" if welcome else "goodbye_image"
        message_key = "welcome_message" if welcome else "goodbye_message"

        if not settings[enabled_key]:
            return

        channel_id = settings[channel_key]
        if not channel_id:
            return

        channel = member.guild.get_channel(int(channel_id))
        if channel is None:
            return

        message = self._format_message(settings[message_key], member, welcome)

        file = None
        filename = None
        if settings[image_key]:
            try:
                card = await make_card(member, welcome)
                filename = "aetherbot-welcome.gif" if welcome else "aetherbot-goodbye.gif"
                file = discord.File(card, filename=filename)
            except Exception:
                file = None
                filename = None

        embed = build_member_embed(member, message, welcome=welcome, filename=filename)
        mention_content = member.mention if welcome else None

        try:
            await channel.send(
                content=mention_content,
                embed=embed,
                file=file,
                allowed_mentions=discord.AllowedMentions(users=True)
            )
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self.send_member_card(member, True)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self.send_member_card(member, False)

    @commands.group(name="welcome", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def welcome(self, ctx):
        settings = get_settings(ctx.guild.id)
        ch_id = settings["welcome_channel"]
        ch_text = f"<#{ch_id}>" if ch_id else "Belum diatur"
        embed = discord.Embed(
            title="⚙️ ΛΞTHERBØT WELCOME SETTINGS",
            color=COLOR_WELCOME,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Channel", value=ch_text, inline=True)
        embed.add_field(name="Status", value="Aktif" if settings["welcome_enabled"] else "Nonaktif", inline=True)
        embed.add_field(name="Gambar", value="Aktif" if settings["welcome_image"] else "Nonaktif", inline=True)
        embed.add_field(name="Pesan Saat Ini", value=f"```{settings['welcome_message']}```", inline=False)
        embed.add_field(
            name="Daftar Command",
            value=(
                "`!welcome channel #channel` — Atur channel welcome\n"
                "`!welcome toggle` — Aktif/nonaktifkan welcome\n"
                "`!welcome image` — Aktif/nonaktifkan banner gambar\n"
                "`!welcome message <teks>` — Ubah pesan (`{mention}`, `{username}`, `{server}`, `{member_count}`)\n"
                "`!welcome preview` — Lihat preview tampilan welcome"
            ),
            inline=False,
        )
        embed.set_footer(text="ΛΞTHERBØT • Welcome & Goodbye System")
        await ctx.send(embed=embed)

    @welcome.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def welcome_channel(self, ctx, channel: discord.TextChannel):
        update_setting(ctx.guild.id, "welcome_channel_id", str(channel.id))
        embed = discord.Embed(
            description=f"✅ Welcome channel disetel ke {channel.mention}",
            color=COLOR_WELCOME
        )
        await ctx.send(embed=embed)

    @welcome.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def welcome_toggle(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["welcome_enabled"] else 1
        update_setting(ctx.guild.id, "welcome_enabled", value)
        embed = discord.Embed(
            description=f"✅ Welcome sekarang **{'aktif' if value else 'nonaktif'}**.",
            color=COLOR_WELCOME
        )
        await ctx.send(embed=embed)

    @welcome.command(name="image")
    @commands.has_permissions(administrator=True)
    async def welcome_image(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["welcome_image"] else 1
        update_setting(ctx.guild.id, "welcome_image", value)
        embed = discord.Embed(
            description=f"✅ Gambar Welcome sekarang **{'aktif' if value else 'nonaktif'}**.",
            color=COLOR_WELCOME
        )
        await ctx.send(embed=embed)

    @welcome.command(name="message")
    @commands.has_permissions(administrator=True)
    async def welcome_message(self, ctx, *, message: str):
        update_setting(ctx.guild.id, "welcome_message", message)
        embed = discord.Embed(
            description="✅ Pesan Welcome berhasil diperbarui.",
            color=COLOR_WELCOME
        )
        await ctx.send(embed=embed)

    @welcome.command(name="preview")
    @commands.has_permissions(administrator=True)
    async def welcome_preview(self, ctx):
        settings = get_settings(ctx.guild.id)
        message = self._format_message(settings["welcome_message"], ctx.author, True)
        filename = None
        file = None
        if settings["welcome_image"]:
            card = await make_card(ctx.author, True)
            filename = "welcome-preview.gif"
            file = discord.File(card, filename=filename)
        embed = build_member_embed(ctx.author, message, welcome=True, filename=filename)
        await ctx.send(embed=embed, file=file)

    @commands.group(name="goodbye", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def goodbye(self, ctx):
        settings = get_settings(ctx.guild.id)
        ch_id = settings["goodbye_channel"]
        ch_text = f"<#{ch_id}>" if ch_id else "Belum diatur"
        embed = discord.Embed(
            title="⚙️ ΛΞTHERBØT GOODBYE SETTINGS",
            color=COLOR_GOODBYE,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="Channel", value=ch_text, inline=True)
        embed.add_field(name="Status", value="Aktif" if settings["goodbye_enabled"] else "Nonaktif", inline=True)
        embed.add_field(name="Gambar", value="Aktif" if settings["goodbye_image"] else "Nonaktif", inline=True)
        embed.add_field(name="Pesan Saat Ini", value=f"```{settings['goodbye_message']}```", inline=False)
        embed.add_field(
            name="Daftar Command",
            value=(
                "`!goodbye channel #channel` — Atur channel goodbye\n"
                "`!goodbye toggle` — Aktif/nonaktifkan goodbye\n"
                "`!goodbye image` — Aktif/nonaktifkan banner gambar\n"
                "`!goodbye message <teks>` — Ubah pesan (`{username}`, `{server}`, `{member_count}`)\n"
                "`!goodbye preview` — Lihat preview tampilan goodbye"
            ),
            inline=False,
        )
        embed.set_footer(text="ΛΞTHERBØT • Welcome & Goodbye System")
        await ctx.send(embed=embed)

    @goodbye.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def goodbye_channel(self, ctx, channel: discord.TextChannel):
        update_setting(ctx.guild.id, "goodbye_channel_id", str(channel.id))
        embed = discord.Embed(
            description=f"✅ Goodbye channel disetel ke {channel.mention}",
            color=COLOR_GOODBYE
        )
        await ctx.send(embed=embed)

    @goodbye.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def goodbye_toggle(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["goodbye_enabled"] else 1
        update_setting(ctx.guild.id, "goodbye_enabled", value)
        embed = discord.Embed(
            description=f"✅ Goodbye sekarang **{'aktif' if value else 'nonaktif'}**.",
            color=COLOR_GOODBYE
        )
        await ctx.send(embed=embed)

    @goodbye.command(name="image")
    @commands.has_permissions(administrator=True)
    async def goodbye_image(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["goodbye_image"] else 1
        update_setting(ctx.guild.id, "goodbye_image", value)
        embed = discord.Embed(
            description=f"✅ Gambar Goodbye sekarang **{'aktif' if value else 'nonaktif'}**.",
            color=COLOR_GOODBYE
        )
        await ctx.send(embed=embed)

    @goodbye.command(name="message")
    @commands.has_permissions(administrator=True)
    async def goodbye_message(self, ctx, *, message: str):
        update_setting(ctx.guild.id, "goodbye_message", message)
        embed = discord.Embed(
            description="✅ Pesan Goodbye berhasil diperbarui.",
            color=COLOR_GOODBYE
        )
        await ctx.send(embed=embed)

    @goodbye.command(name="preview")
    @commands.has_permissions(administrator=True)
    async def goodbye_preview(self, ctx):
        settings = get_settings(ctx.guild.id)
        message = self._format_message(settings["goodbye_message"], ctx.author, False)
        filename = None
        file = None
        if settings["goodbye_image"]:
            card = await make_card(ctx.author, False)
            filename = "goodbye-preview.gif"
            file = discord.File(card, filename=filename)
        embed = build_member_embed(ctx.author, message, welcome=False, filename=filename)
        await ctx.send(embed=embed, file=file)


async def setup(bot):
    await bot.add_cog(WelcomeSystem(bot))
