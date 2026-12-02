
import os
import sqlite3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from contextlib import contextmanager

import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

# =========================================
# AFTΞRBOT CONFIGURATION
# =========================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
DB_PATH = os.getenv("DB_PATH", "afterbot.db")
LEVEL_MINUTES = int(os.getenv("LEVEL_MINUTES", "60"))

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN belum diatur!")

if LEVEL_MINUTES <= 0:
    raise ValueError("LEVEL_MINUTES harus lebih dari 0!")

db_directory = os.path.dirname(DB_PATH)
if db_directory:
    os.makedirs(db_directory, exist_ok=True)

SECONDS_PER_LEVEL = LEVEL_MINUTES * 60
JAKARTA = ZoneInfo("Asia/Jakarta")


# =========================================
# DATABASE
# =========================================

@contextmanager
def get_db():
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row

    try:
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA journal_mode = WAL")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_database():
    with get_db() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS members (
            user_id TEXT PRIMARY KEY,
            level INTEGER DEFAULT 1,
            voice_seconds INTEGER DEFAULT 0
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS voice_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            guild_id TEXT,
            channel_id TEXT,
            joined_at TEXT,
            left_at TEXT,
            duration_seconds INTEGER
        )
        """)

        db.execute("""
        CREATE TABLE IF NOT EXISTS active_voice (
            user_id TEXT,
            guild_id TEXT,
            channel_id TEXT,
            joined_at TEXT,
            PRIMARY KEY (user_id, guild_id)
        )
        """)


# =========================================
# HELPER
# =========================================

def now_utc():
    return datetime.now(timezone.utc)


def calculate_level(seconds):
    return 1 + max(0, seconds) // SECONDS_PER_LEVEL


def format_time(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    return f"{hours} jam {minutes} menit {secs} detik"


def format_date(date):
    return date.astimezone(JAKARTA).strftime(
        "%d/%m/%Y %H:%M:%S WIB"
    )


def ensure_member(user_id):
    with get_db() as db:
        db.execute("""
        INSERT OR IGNORE INTO members
        (user_id, level, voice_seconds)
        VALUES (?, 1, 0)
        """, (str(user_id),))


def get_voice_total(user_id, guild_id):
    with get_db() as db:
        member = db.execute("""
        SELECT voice_seconds FROM members
        WHERE user_id = ?
        """, (str(user_id),)).fetchone()

        active = db.execute("""
        SELECT joined_at FROM active_voice
        WHERE user_id = ? AND guild_id = ?
        """, (str(user_id), str(guild_id))).fetchone()

    total = member["voice_seconds"] if member else 0

    if active:
        joined = datetime.fromisoformat(active["joined_at"])
        total += max(
            0,
            int((now_utc() - joined).total_seconds())
        )

    return total


# =========================================
# DISCORD BOT
# =========================================

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.voice_states = True
intents.message_content = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)


# =========================================
# LEVEL UP ANNOUNCEMENT
# =========================================

async def announce_level_up(channel, member, level):
    if channel is None:
        return

    try:
        permissions = channel.permissions_for(
            channel.guild.me
        )

        if not permissions.send_messages:
            return

        embed = discord.Embed(
            title="✨ LEVEL UP!",
            description=(
                f"Selamat {member.mention}!\n\n"
                f"Kamu berhasil mencapai "
                f"**LEVEL {level}**!\n\n"
                f"Terus aktif bersama AFTΞRBOT!"
            ),
            color=discord.Color.gold(),
            timestamp=now_utc()
        )

        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="AFTΞRBOT • LEVEL SYSTEM")

        await channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions(users=True)
        )

    except discord.HTTPException as error:
        print("Level announcement error:", error)


# =========================================
# VOICE LOGGER
# =========================================

async def send_voice_log(
    channel,
    member,
    status,
    timestamp,
    duration=None
):
    if channel is None:
        return

    try:
        permissions = channel.permissions_for(
            channel.guild.me
        )

        if not permissions.send_messages:
            return

        joined = status == "JOIN"

        color = (
            discord.Color.green()
            if joined
            else discord.Color.red()
        )

        title = (
            "🎧 MEMBER JOINED VOICE"
            if joined
            else "🎧 MEMBER LEFT VOICE"
        )

        embed = discord.Embed(
            title=title,
            color=color,
            timestamp=timestamp
        )

        embed.set_author(
            name=member.display_name,
            icon_url=member.display_avatar.url
        )

        embed.add_field(
            name="👤 Member",
            value=member.mention,
            inline=True
        )

        embed.add_field(
            name="🔊 Voice Channel",
            value=channel.mention,
            inline=True
        )

        embed.add_field(
            name="🕒 Waktu",
            value=format_date(timestamp),
            inline=False
        )

        if duration is not None:
            embed.add_field(
                name="⏱️ Durasi Voice",
                value=format_time(duration),
                inline=False
            )

        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="AFTΞRBOT • VOICE LOGGER")

        await channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    except discord.HTTPException as error:
        print("Voice logger error:", error)


# =========================================
# LEVEL CHECKER
# =========================================

@tasks.loop(seconds=30)
async def check_levels():
    with get_db() as db:
        rows = db.execute("""
        SELECT user_id, guild_id, channel_id, joined_at
        FROM active_voice
        """).fetchall()

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))

        if guild is None:
            continue

        member = guild.get_member(int(row["user_id"]))

        channel = guild.get_channel(
            int(row["channel_id"])
        )

        if member is None or member.bot:
            continue

        joined = datetime.fromisoformat(row["joined_at"])

        elapsed = max(
            0,
            int((now_utc() - joined).total_seconds())
        )

        with get_db() as db:
            data = db.execute("""
            SELECT level, voice_seconds
            FROM members
            WHERE user_id = ?
            """, (str(member.id),)).fetchone()

            if data is None:
                old_level = 1
                saved_seconds = 0

                db.execute("""
                INSERT INTO members
                (user_id, level, voice_seconds)
                VALUES (?, 1, 0)
                """, (str(member.id),))
            else:
                old_level = data["level"]
                saved_seconds = data["voice_seconds"]

            new_level = calculate_level(
                saved_seconds + elapsed
            )

            if new_level > old_level:
                db.execute("""
                UPDATE members
                SET level = ?
                WHERE user_id = ?
                """, (new_level, str(member.id)))

        for level in range(old_level + 1, new_level + 1):
            await announce_level_up(channel, member, level)


@check_levels.before_loop
async def before_check_levels():
    await bot.wait_until_ready()


# =========================================
# BOT READY
# =========================================

@bot.event
async def on_ready():
    if not getattr(bot, "_reconciled", False):
        with get_db() as db:
            db.execute("DELETE FROM active_voice")

            for guild in bot.guilds:
                for channel in guild.voice_channels:
                    for member in channel.members:
                        if member.bot:
                            continue

                        db.execute("""
                        INSERT OR REPLACE INTO active_voice
                        (user_id, guild_id, channel_id, joined_at)
                        VALUES (?, ?, ?, ?)
                        """, (
                            str(member.id),
                            str(guild.id),
                            str(channel.id),
                            now_utc().isoformat()
                        ))

                        db.execute("""
                        INSERT OR IGNORE INTO members
                        (user_id, level, voice_seconds)
                        VALUES (?, 1, 0)
                        """, (str(member.id),))

        bot._reconciled = True

    if not check_levels.is_running():
        check_levels.start()

    print("================================")
    print("       AFTΞRBOT ONLINE!")
    print("================================")
    print("Status      : Connected")
    print("Voice Logger: ACTIVE")
    print("Level System: ACTIVE")
    print("Database    : CONNECTED")
    print("================================")


# =========================================
# VOICE STATE TRACKER
# =========================================

@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot:
        return

    if before.channel == after.channel:
        return

    now = now_utc()

    # MEMBER LEAVE / MOVE

    if before.channel is not None:
        duration = 0
        old_level = 1
        new_level = 1

        with get_db() as db:
            row = db.execute("""
            SELECT joined_at FROM active_voice
            WHERE user_id = ? AND guild_id = ?
            """, (
                str(member.id),
                str(member.guild.id)
            )).fetchone()

            if row:
                joined = datetime.fromisoformat(row["joined_at"])

                duration = max(
                    0,
                    int((now - joined).total_seconds())
                )

                data = db.execute("""
                SELECT level, voice_seconds
                FROM members
                WHERE user_id = ?
                """, (str(member.id),)).fetchone()

                if data:
                    old_level = data["level"]
                    old_seconds = data["voice_seconds"]
                else:
                    old_seconds = 0

                total_seconds = old_seconds + duration

                new_level = calculate_level(total_seconds)

                db.execute("""
                INSERT INTO members
                (user_id, level, voice_seconds)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    level = excluded.level,
                    voice_seconds = excluded.voice_seconds
                """, (
                    str(member.id),
                    new_level,
                    total_seconds
                ))

                db.execute("""
                INSERT INTO voice_logs
                (user_id, guild_id, channel_id,
                 joined_at, left_at, duration_seconds)
                VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    str(member.id),
                    str(member.guild.id),
                    str(before.channel.id),
                    row["joined_at"],
                    now.isoformat(),
                    duration
                ))

            db.execute("""
            DELETE FROM active_voice
            WHERE user_id = ? AND guild_id = ?
            """, (
                str(member.id),
                str(member.guild.id)
            ))

        await send_voice_log(
            before.channel,
            member,
            "LEAVE",
            now,
            duration
        )

        for level in range(old_level + 1, new_level + 1):
            await announce_level_up(
                before.channel,
                member,
                level
            )

    # MEMBER JOIN

    if after.channel is not None:
        with get_db() as db:
            db.execute("""
            INSERT OR IGNORE INTO members
            (user_id, level, voice_seconds)
            VALUES (?, 1, 0)
            """, (str(member.id),))

            db.execute("""
            INSERT OR REPLACE INTO active_voice
            (user_id, guild_id, channel_id, joined_at)
            VALUES (?, ?, ?, ?)
            """, (
                str(member.id),
                str(member.guild.id),
                str(after.channel.id),
                now.isoformat()
            ))

        await send_voice_log(
            after.channel,
            member,
            "JOIN",
            now
        )


# =========================================
# COMMAND: !PROFILE
# =========================================

@bot.command(name="profile")
async def profile(ctx, member: discord.Member = None):
    member = member or ctx.author

    ensure_member(member.id)

    total = get_voice_total(member.id, ctx.guild.id)
    level = calculate_level(total)

    embed = discord.Embed(
        title="✦ AFTΞRBOT PROFILE",
        description=f"Member: **{member.display_name}**",
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(url=member.display_avatar.url)

    embed.add_field(
        name="🏆 Level",
        value=f"**{level}**",
        inline=True
    )

    embed.add_field(
        name="🎧 Total Voice",
        value=format_time(total),
        inline=True
    )

    embed.add_field(
        name="📈 Level System",
        value=f"1 level / {LEVEL_MINUTES} menit",
        inline=False
    )

    embed.set_footer(text="AFTΞRBOT • MEMBER PROFILE")

    await ctx.send(embed=embed)


# =========================================
# COMMAND: !LEADERBOARD
# =========================================

@bot.command(name="leaderboard")
async def leaderboard(ctx):
    if ctx.guild is None:
        return

    with get_db() as db:
        rows = db.execute("""
        SELECT user_id
        FROM members
        """).fetchall()

    ranking = []

    for row in rows:
        member = ctx.guild.get_member(int(row["user_id"]))

        if member is None:
            continue

        total = get_voice_total(member.id, ctx.guild.id)
        level = calculate_level(total)

        ranking.append((member, level, total))

    ranking.sort(
        key=lambda x: (x[1], x[2]),
        reverse=True
    )

    ranking = ranking[:10]

    if not ranking:
        await ctx.send("Belum ada data leaderboard.")
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = []

    for index, (member, level, total) in enumerate(
        ranking,
        start=1
    ):
        rank = (
            medals[index - 1]
            if index <= 3
            else f"`#{index}`"
        )

        lines.append(
            f"{rank} **{discord.utils.escape_markdown(member.display_name)}**\n"
            f"　└ Level **{level}** • {format_time(total)}"
        )

    embed = discord.Embed(
        title="🏆 AFTΞRBOT LEADERBOARD",
        description="\n\n".join(lines),
        color=discord.Color.gold()
    )

    embed.set_footer(text="TOP 10 • AFTΞRBOT")

    await ctx.send(embed=embed)


# =========================================
# COMMAND: !VOICETIME
# =========================================

@bot.command(name="voicetime")
async def voicetime(ctx, member: discord.Member = None):
    member = member or ctx.author

    total = get_voice_total(member.id, ctx.guild.id)

    embed = discord.Embed(
        title="🎧 VOICE ACTIVITY",
        description=(
            f"**{member.display_name}** telah menghabiskan "
            f"waktu **{format_time(total)}** di Voice Channel."
        ),
        color=discord.Color.teal()
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text="AFTΞRBOT • VOICE TRACKER")

    await ctx.send(embed=embed)


# =========================================
# START AFTΞRBOT
# =========================================

if __name__ == "__main__":
    init_database()

    print("================================")
    print("       AFTΞRBOT SYSTEM READY")
    print("================================")
    print("Database : OK")
    print("Voice Log: OK")
    print("Level    : OK")
    print("Commands : OK")
    print("================================")

    bot.run(TOKEN)
