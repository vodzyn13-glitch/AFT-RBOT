
import io
import os
import sqlite3

import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

DB_PATH = os.getenv("DB_PATH", "afterbot.db")
WIDTH, HEIGHT = 1000, 500


def db():
    return sqlite3.connect(DB_PATH)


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


async def make_card(member, welcome=True):
    image = Image.new("RGB", (WIDTH, HEIGHT), (10, 8, 20))
    draw = ImageDraw.Draw(image)

    # Dark purple gradient
    for x in range(WIDTH):
        shade = int(18 + 20 * x / WIDTH)
        draw.line(
            (x, 0, x, HEIGHT),
            fill=(shade, 8, min(shade + 35, 255))
        )

    # Purple glow
    glow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse(
        (45, 45, 455, 455),
        fill=(130, 35, 255, 110)
    )
    glow = glow.filter(ImageFilter.GaussianBlur(75))
    image = Image.alpha_composite(image.convert("RGBA"), glow)
    draw = ImageDraw.Draw(image)

    # Neon border
    draw.rounded_rectangle(
        (18, 18, WIDTH - 18, HEIGHT - 18),
        radius=30,
        outline=(150, 65, 255),
        width=3
    )

    # Member avatar
    try:
        avatar_bytes = await member.display_avatar.read()
        avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
        avatar = ImageOps.fit(avatar, (230, 230))
    except Exception:
        avatar = Image.new(
            "RGBA", (230, 230), (80, 40, 120, 255)
        )

    mask = Image.new("L", (230, 230), 0)
    ImageDraw.Draw(mask).ellipse(
        (0, 0, 229, 229),
        fill=255
    )

    avatar_layer = Image.new(
        "RGBA", image.size, (0, 0, 0, 0)
    )
    avatar_layer.paste(avatar, (105, 135), mask)

    draw.ellipse(
        (96, 126, 344, 374),
        outline=(190, 100, 255),
        width=9
    )

    image = Image.alpha_composite(image, avatar_layer)
    draw = ImageDraw.Draw(image)

    # Card text
    title = "WELCOME" if welcome else "GOODBYE"
    subtitle = (
        "A NEW MEMBER HAS ARRIVED"
        if welcome else
        "A MEMBER HAS LEFT"
    )

    draw.text(
        (410, 130),
        title,
        font=font(64, True),
        fill=(220, 180, 255)
    )

    draw.text(
        (415, 215),
        subtitle,
        font=font(20, True),
        fill=(190, 160, 220)
    )

    draw.text(
        (415, 275),
        member.display_name[:28],
        font=font(36, True),
        fill=(255, 255, 255)
    )

    draw.text(
        (415, 350),
        member.guild.name[:35],
        font=font(22),
        fill=(180, 160, 210)
    )

    draw.text(
        (415, 415),
        "A F T E R B O T  •  COMMUNITY",
        font=font(17, True),
        fill=(160, 100, 230)
    )

    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG")
    output.seek(0)

    return output


class WelcomeSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        init_welcome_db()

    async def send_member_card(self, member, welcome):
        settings = get_settings(member.guild.id)

        enabled_key = (
            "welcome_enabled" if welcome else "goodbye_enabled"
        )
        channel_key = (
            "welcome_channel" if welcome else "goodbye_channel"
        )
        image_key = (
            "welcome_image" if welcome else "goodbye_image"
        )
        message_key = (
            "welcome_message" if welcome else "goodbye_message"
        )

        if not settings[enabled_key]:
            return

        channel_id = settings[channel_key]
        if not channel_id:
            return

        channel = member.guild.get_channel(int(channel_id))
        if channel is None:
            return

        try:
            message = settings[message_key].format(
                mention=member.mention if welcome else member.display_name,
                username=member.display_name,
                user=member.display_name,
                server=member.guild.name,
                member_count=member.guild.member_count or 0
            )
        except (KeyError, ValueError):
            message = (
                f"Selamat datang {member.mention}!"
                if welcome else
                f"Sampai jumpa {member.display_name}!"
            )

        file = None

        if settings[image_key]:
            try:
                card = await make_card(member, welcome)
                filename = (
                    "afterbot-welcome.png"
                    if welcome else
                    "afterbot-goodbye.png"
                )
                file = discord.File(card, filename=filename)
            except Exception:
                file = None

        try:
            await channel.send(
                content=message,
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
        await ctx.send(
            "**AFTERBOT WELCOME SETTINGS**\n"
            "`!welcome channel #channel`\n"
            "`!welcome toggle`\n"
            "`!welcome image`\n"
            "`!welcome message teks...`\n"
            "`!welcome preview`"
        )

    @welcome.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def welcome_channel(
        self, ctx, channel: discord.TextChannel
    ):
        update_setting(
            ctx.guild.id,
            "welcome_channel_id",
            str(channel.id)
        )
        await ctx.send(
            f"Welcome channel disetel ke {channel.mention}"
        )

    @welcome.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def welcome_toggle(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["welcome_enabled"] else 1

        update_setting(
            ctx.guild.id,
            "welcome_enabled",
            value
        )
        await ctx.send(
            f"Welcome {'aktif' if value else 'nonaktif'}."
        )

    @welcome.command(name="image")
    @commands.has_permissions(administrator=True)
    async def welcome_image(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["welcome_image"] else 1

        update_setting(
            ctx.guild.id,
            "welcome_image",
            value
        )
        await ctx.send(
            f"Gambar Welcome {'aktif' if value else 'nonaktif'}."
        )

    @welcome.command(name="message")
    @commands.has_permissions(administrator=True)
    async def welcome_message(self, ctx, *, message: str):
        update_setting(
            ctx.guild.id,
            "welcome_message",
            message
        )
        await ctx.send(
            "Pesan Welcome berhasil diperbarui."
        )

    @welcome.command(name="preview")
    @commands.has_permissions(administrator=True)
    async def welcome_preview(self, ctx):
        card = await make_card(ctx.author, True)
        await ctx.send(
            file=discord.File(
                card,
                filename="welcome-preview.png"
            )
        )

    @commands.group(name="goodbye", invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def goodbye(self, ctx):
        await ctx.send(
            "**AFTERBOT GOODBYE SETTINGS**\n"
            "`!goodbye channel #channel`\n"
            "`!goodbye toggle`\n"
            "`!goodbye image`\n"
            "`!goodbye message teks...`\n"
            "`!goodbye preview`"
        )

    @goodbye.command(name="channel")
    @commands.has_permissions(administrator=True)
    async def goodbye_channel(
        self, ctx, channel: discord.TextChannel
    ):
        update_setting(
            ctx.guild.id,
            "goodbye_channel_id",
            str(channel.id)
        )
        await ctx.send(
            f"Goodbye channel disetel ke {channel.mention}"
        )

    @goodbye.command(name="toggle")
    @commands.has_permissions(administrator=True)
    async def goodbye_toggle(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["goodbye_enabled"] else 1

        update_setting(
            ctx.guild.id,
            "goodbye_enabled",
            value
        )
        await ctx.send(
            f"Goodbye {'aktif' if value else 'nonaktif'}."
        )

    @goodbye.command(name="image")
    @commands.has_permissions(administrator=True)
    async def goodbye_image(self, ctx):
        settings = get_settings(ctx.guild.id)
        value = 0 if settings["goodbye_image"] else 1

        update_setting(
            ctx.guild.id,
            "goodbye_image",
            value
        )
        await ctx.send(
            f"Gambar Goodbye {'aktif' if value else 'nonaktif'}."
        )

    @goodbye.command(name="message")
    @commands.has_permissions(administrator=True)
    async def goodbye_message(self, ctx, *, message: str):
        update_setting(
            ctx.guild.id,
            "goodbye_message",
            message
        )
        await ctx.send(
            "Pesan Goodbye berhasil diperbarui."
        )

    @goodbye.command(name="preview")
    @commands.has_permissions(administrator=True)
    async def goodbye_preview(self, ctx):
        card = await make_card(ctx.author, False)
        await ctx.send(
            file=discord.File(
                card,
                filename="goodbye-preview.png"
            )
        )


async def setup(bot):
    await bot.add_cog(WelcomeSystem(bot))
