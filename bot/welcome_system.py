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
    db_dir = os.path.dirname(DB_PATH)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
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
    # Theme palette
    if welcome:
        bg_left = (8, 6, 18)
        bg_right = (32, 12, 62)
        glow_primary = (138, 43, 226, 145)
        glow_secondary = (168, 85, 247, 70)
        accent = (192, 132, 252)
        accent_bright = (233, 213, 255)
        ring_outer = (168, 85, 247, 255)
        ring_inner = (216, 180, 254, 255)
        pill_bg = (88, 28, 135, 200)
        pill_border = (168, 85, 247, 230)
        title_text = "WELCOME"
        tag_text = "SYSTEM // NEW ARRIVAL"
        badge_text = f"MEMBER #{member_count:,}" if member_count else "NEW MEMBER"
    else:
        bg_left = (10, 6, 16)
        bg_right = (44, 10, 36)
        glow_primary = (190, 24, 93, 135)
        glow_secondary = (126, 34, 206, 70)
        accent = (244, 114, 182)
        accent_bright = (252, 231, 243)
        ring_outer = (219, 39, 119, 255)
        ring_inner = (249, 168, 212, 255)
        pill_bg = (131, 24, 67, 200)
        pill_border = (244, 114, 182, 230)
        title_text = "GOODBYE"
        tag_text = "SYSTEM // DEPARTURE"
        badge_text = f"MEMBERS: {member_count:,}" if member_count else "MEMBER LEFT"

    # Base gradient background
    base = Image.new("RGBA", (WIDTH, HEIGHT), bg_left + (255,))
    base_draw = ImageDraw.Draw(base)
    for x in range(WIDTH):
        t = x / (WIDTH - 1)
        r = int(bg_left[0] + (bg_right[0] - bg_left[0]) * t)
        g = int(bg_left[1] + (bg_right[1] - bg_left[1]) * t)
        b = int(bg_left[2] + (bg_right[2] - bg_left[2]) * t)
        base_draw.line([(x, 0), (x, HEIGHT)], fill=(r, g, b, 255))

    # Subtle cyber grid
    grid_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid_layer)
    grid_color = (160, 100, 255, 18) if welcome else (220, 90, 160, 18)
    for gx in range(0, WIDTH, 40):
        gd.line([(gx, 0), (gx, HEIGHT)], fill=grid_color, width=1)
    for gy in range(0, HEIGHT, 40):
        gd.line([(0, gy), (WIDTH, gy)], fill=grid_color, width=1)
    base = Image.alpha_composite(base, grid_layer)

    # Ambient glows
    glow_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gl = ImageDraw.Draw(glow_layer)
    gl.ellipse((45, 55, 435, 445), fill=glow_primary)
    gl.ellipse((680, -40, 1060, 340), fill=glow_secondary)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(75))
    base = Image.alpha_composite(base, glow_layer)

    # Glassmorphic inner panel
    panel_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel_layer)
    pd.rounded_rectangle(
        (28, 28, WIDTH - 28, HEIGHT - 28),
        radius=26,
        fill=(14, 10, 28, 178),
        outline=(accent[0], accent[1], accent[2], 95),
        width=2
    )
    for idx in range(4):
        bx = WIDTH - 140 + idx * 18
        pd.line([(bx, 48), (bx + 10, 48)], fill=(accent[0], accent[1], accent[2], 180), width=4)

    _draw_hud_corners(pd, (22, 22, WIDTH - 22, HEIGHT - 22), length=28, color=(accent[0], accent[1], accent[2], 235), width=4)
    base = Image.alpha_composite(base, panel_layer)

    # Avatar halo + circular avatar
    avatar_size = 216
    avatar_x, avatar_y = 95, 112
    cx = avatar_x + avatar_size // 2

    halo_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo_layer)
    hd.ellipse(
        (avatar_x - 16, avatar_y - 16, avatar_x + avatar_size + 16, avatar_y + avatar_size + 16),
        outline=ring_outer,
        width=10
    )
    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(10))
    base = Image.alpha_composite(base, halo_layer)

    if avatar_bytes:
        try:
            avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            avatar = ImageOps.fit(avatar, (avatar_size, avatar_size), method=Image.Resampling.LANCZOS)
        except Exception:
            avatar = Image.new("RGBA", (avatar_size, avatar_size), (70, 35, 115, 255))
    else:
        avatar = Image.new("RGBA", (avatar_size, avatar_size), (70, 35, 115, 255))

    mask = Image.new("L", (avatar_size, avatar_size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, avatar_size - 1, avatar_size - 1), fill=255)

    avatar_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    avatar_layer.paste(avatar, (avatar_x, avatar_y), mask)
    ad = ImageDraw.Draw(avatar_layer)
    ad.ellipse(
        (avatar_x - 5, avatar_y - 5, avatar_x + avatar_size + 5, avatar_y + avatar_size + 5),
        outline=ring_inner,
        width=4
    )
    ad.ellipse(
        (avatar_x - 13, avatar_y - 13, avatar_x + avatar_size + 13, avatar_y + avatar_size + 13),
        outline=(accent[0], accent[1], accent[2], 140),
        width=2
    )
    base = Image.alpha_composite(base, avatar_layer)

    # Member badge pill below avatar
    ui_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ui_layer)

    badge_font = font(17, True)
    bb = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = bb[2] - bb[0]
    bh = bb[3] - bb[1]
    pad_x, pad_y = 18, 9
    pill_w = bw + pad_x * 2
    pill_h = bh + pad_y * 2
    px1 = cx - pill_w // 2
    py1 = avatar_y + avatar_size + 28
    draw.rounded_rectangle(
        (px1, py1, px1 + pill_w, py1 + pill_h),
        radius=pill_h // 2,
        fill=pill_bg,
        outline=pill_border,
        width=2
    )
    draw.text((px1 + pad_x, py1 + pad_y - 2), badge_text, font=badge_font, fill=(255, 255, 255, 255))

    # Right column text
    rx = 375

    # System tag pill
    tag_font = font(15, True)
    tb = draw.textbbox((0, 0), tag_text, font=tag_font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    t_pad_x, t_pad_y = 14, 7
    draw.rounded_rectangle(
        (rx, 82, rx + tw + t_pad_x * 2, 82 + th + t_pad_y * 2),
        radius=14,
        fill=(accent[0], accent[1], accent[2], 38),
        outline=(accent[0], accent[1], accent[2], 170),
        width=1
    )
    draw.text((rx + t_pad_x, 82 + t_pad_y - 2), tag_text, font=tag_font, fill=accent_bright + (255,))

    # Big Title with soft shadow
    title_font = font(66, True)
    draw.text((rx + 3, 128 + 3), title_text, font=title_font, fill=(0, 0, 0, 140))
    draw.text((rx, 128), title_text, font=title_font, fill=accent_bright + (255,))

    # Display name & handle
    clean_display = (display_name or "Member")[:24]
    name_font = font(34, True)
    draw.text((rx + 2, 212 + 2), clean_display, font=name_font, fill=(0, 0, 0, 120))
    draw.text((rx, 212), clean_display, font=name_font, fill=(255, 255, 255, 255))

    clean_user = f"@{username[:28]}" if username else ""
    if clean_user:
        draw.text((rx, 256), clean_user, font=font(20, False), fill=(185, 165, 220, 235))

    # Accent divider
    div_y = 304
    draw.line([(rx, div_y), (WIDTH - 70, div_y)], fill=(accent[0], accent[1], accent[2], 95), width=2)
    draw.ellipse((rx - 3, div_y - 3, rx + 5, div_y + 5), fill=accent_bright + (255,))

    # Server info
    clean_guild = (guild_name or "Discord Server")[:34]
    draw.text((rx, 326), f"SERVER  :  {clean_guild}", font=font(20, True), fill=(225, 210, 245, 245))
    status_line = "STATUS  :  Welcome to the community!" if welcome else "STATUS  :  See you next time!"
    draw.text((rx, 360), status_line, font=font(18, False), fill=(185, 165, 220, 225))

    # Footer
    footer_brand = " ".join(list((brand_name or "AETHERBOT")[:20]))
    draw.text(
        (rx, 420),
        f"{footer_brand}   •   C O M M U N I T Y   S Y S T E M",
        font=font(15, True),
        fill=(accent[0], accent[1], accent[2], 210)
    )

    static_card = Image.alpha_composite(base, ui_layer)

    # Animated 24-frame Cyber-Neon Motion HUD (seamless loop)
    num_frames = 24
    frames = []
    cy = avatar_y + avatar_size // 2
    neon_cyan = (56, 189, 248) if welcome else (251, 113, 133)
    particles = [
        (78, 88, 3, 0.0), (140, 410, 2, 0.9), (265, 72, 4, 1.8), (330, 430, 3, 2.5),
        (420, 65, 2, 0.4), (510, 445, 3, 3.1), (600, 95, 4, 1.2), (690, 415, 2, 4.0),
        (775, 75, 3, 2.1), (860, 435, 4, 5.0), (920, 140, 2, 3.6), (945, 360, 3, 0.7),
        (465, 285, 2, 4.6), (825, 255, 3, 1.5),
    ]

    for idx in range(num_frames):
        t = idx / num_frames
        phase = t * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)

        anim_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        ad_anim = ImageDraw.Draw(anim_layer)

        # 1. Floating neon particles drifting upward seamlessly
        for px0, py0, rad, p_off in particles:
            dy = int((t * 48 + p_off * 12) % 48)
            py = py0 - dy
            p_alpha = int(85 + 155 * (0.5 + 0.5 * math.sin(phase + p_off)))
            p_col = neon_cyan if int(p_off * 10) % 2 == 0 else accent_bright
            ad_anim.ellipse((px0 - rad, py - rad, px0 + rad, py + rad), fill=p_col + (p_alpha,))

        # 2. Sweeping soft holographic light beam across glass panel
        beam_x = int(35 + (WIDTH - 70) * t)
        for offset, alpha in ((-18, 12), (-10, 22), (0, 42), (10, 22), (18, 12)):
            bx = beam_x + offset
            if 34 < bx < WIDTH - 34:
                ad_anim.line([(bx, 34), (bx, HEIGHT - 34)], fill=accent_bright + (alpha,), width=5)

        # 3. Rotating dual cyber-arcs around avatar
        rot_deg = idx * (360 / num_frames)
        outer_box = (avatar_x - 16, avatar_y - 16, avatar_x + avatar_size + 16, avatar_y + avatar_size + 16)
        ad_anim.arc(outer_box, start=rot_deg, end=rot_deg + 115, fill=neon_cyan + (235,), width=4)
        ad_anim.arc(outer_box, start=rot_deg + 180, end=rot_deg + 295, fill=ring_outer[:3] + (235,), width=4)

        inner_box = (avatar_x - 9, avatar_y - 9, avatar_x + avatar_size + 9, avatar_y + avatar_size + 9)
        rev_deg = -rot_deg
        ad_anim.arc(inner_box, start=rev_deg, end=rev_deg + 75, fill=accent_bright + (210,), width=3)
        ad_anim.arc(inner_box, start=rev_deg + 180, end=rev_deg + 255, fill=accent_bright + (210,), width=3)

        # Orbiting glowing dot on outer avatar ring
        orb_rad = (avatar_size // 2) + 16
        ox = int(cx + orb_rad * math.cos(math.radians(rot_deg)))
        oy = int(cy + orb_rad * math.sin(math.radians(rot_deg)))
        ad_anim.ellipse((ox - 5, oy - 5, ox + 5, oy + 5), fill=(255, 255, 255, 245), outline=neon_cyan + (255,), width=2)

        # 4. Pulsing HUD corners
        corner_alpha = int(150 + 105 * pulse)
        _draw_hud_corners(
            ad_anim,
            (22, 22, WIDTH - 22, HEIGHT - 22),
            length=28,
            color=accent + (corner_alpha,),
            width=4,
        )

        # 5. Animated top-right cyber equalizer bars
        for b_idx in range(6):
            bx = WIDTH - 154 + b_idx * 16
            bar_h = int(6 + 14 * (0.5 + 0.5 * math.sin(phase + b_idx * 0.9)))
            b_col = neon_cyan if b_idx % 2 == 0 else accent_bright
            ad_anim.line([(bx, 56), (bx, 56 - bar_h)], fill=b_col + (230,), width=6)

        # 6. Travelling energy comet along divider line
        div_span = (WIDTH - 70) - rx
        dot_x = int(rx + div_span * pulse)
        ad_anim.line([(max(rx, dot_x - 42), div_y), (min(WIDTH - 70, dot_x + 42), div_y)], fill=neon_cyan + (190,), width=4)
        ad_anim.ellipse((dot_x - 5, div_y - 5, dot_x + 5, div_y + 5), fill=(255, 255, 255, 245))

        composed = Image.alpha_composite(static_card, anim_layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=256)
        frames.append(composed)

    output = io.BytesIO()
    frames[0].save(
        output,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=65,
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
        try:
            from core import is_server_blacklisted
            if is_server_blacklisted(member.guild.id):
                return
        except Exception:
            pass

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
