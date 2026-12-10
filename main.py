import os
import sqlite3
import logging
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

# Owner identity: both checks must match.
OWNER_USER_ID = "1512009377677050019"
OWNER_USERNAME = "vodzyn"

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN belum diatur!")
if LEVEL_MINUTES <= 0:
    raise ValueError("LEVEL_MINUTES harus lebih dari 0!")
if not OWNER_USER_ID.isdigit():
    raise RuntimeError("OWNER_USER_ID harus berupa Discord User ID numerik!")

db_directory = os.path.dirname(DB_PATH)
if db_directory:
    os.makedirs(db_directory, exist_ok=True)

SECONDS_PER_LEVEL = LEVEL_MINUTES * 60
JAKARTA = ZoneInfo("Asia/Jakarta")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("afterbot")


# =========================================
# DATABASE
# Existing tables/data are preserved.
# No DROP, ALTER, or destructive migration.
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
# HELPERS
# =========================================

def now_utc():
    return datetime.now(timezone.utc)


def calculate_level(seconds):
    # Level 1 at 0 minutes; +1 level per configured interval.
    return 1 + max(0, int(seconds)) // SECONDS_PER_LEVEL


def format_time(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours} jam {minutes} menit {secs} detik"


def format_date(date):
    return date.astimezone(JAKARTA).strftime("%d/%m/%Y %H:%M:%S WIB")


def ensure_member(user_id):
    with get_db() as db:
        db.execute("""
        INSERT OR IGNORE INTO members (user_id, level, voice_seconds)
        VALUES (?, 1, 0)
        """, (str(user_id),))


def get_active_session(user_id, guild_id):
    with get_db() as db:
        return db.execute("""
        SELECT channel_id, joined_at FROM active_voice
        WHERE user_id = ? AND guild_id = ?
        """, (str(user_id), str(guild_id))).fetchone()


def get_voice_total(user_id, guild_id):
    with get_db() as db:
        member = db.execute("""
        SELECT voice_seconds FROM members WHERE user_id = ?
        """, (str(user_id),)).fetchone()
        active = db.execute("""
        SELECT joined_at FROM active_voice
        WHERE user_id = ? AND guild_id = ?
        """, (str(user_id), str(guild_id))).fetchone()

    total = int(member["voice_seconds"]) if member else 0
    if active:
        joined = datetime.fromisoformat(active["joined_at"])
        total += max(0, int((now_utc() - joined).total_seconds()))
    return total


def set_member_total_seconds(user_id, guild_id, target_seconds):
    """Set total time while preserving elapsed time in a currently active session."""
    target_seconds = max(0, int(target_seconds))
    active = get_active_session(user_id, guild_id)
    live_elapsed = 0

    if active:
        joined = datetime.fromisoformat(active["joined_at"])
        live_elapsed = max(0, int((now_utc() - joined).total_seconds()))

    saved_seconds = max(0, target_seconds - live_elapsed)
    level = calculate_level(max(target_seconds, live_elapsed))

    with get_db() as db:
        db.execute("""
        INSERT INTO members (user_id, level, voice_seconds)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            level = excluded.level,
            voice_seconds = excluded.voice_seconds
        """, (str(user_id), level, saved_seconds))


def is_developer():
    async def predicate(ctx):
        return (
            ctx.author.id == int(OWNER_USER_ID)
            and getattr(ctx.author, "name", "").casefold() == OWNER_USERNAME.casefold()
        )
    return commands.check(predicate)


async def developer_denied(ctx):
    await ctx.send("🔒 Akses ditolak. Perintah ini khusus Developer AFTΞRBOT.")


# =========================================
# DISCORD BOT
# =========================================

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.voice_states = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


# =========================================
# ANNOUNCEMENTS & VOICE LOGGER
# =========================================

async def announce_level_up(channel, member, level):
    if channel is None:
        return
    try:
        me = channel.guild.me
        if me is None or not channel.permissions_for(me).send_messages:
            return

        embed = discord.Embed(
            title="✨ LEVEL UP!",
            description=(
                f"Selamat {member.mention}!\n\n"
                f"Kamu berhasil mencapai **LEVEL {level}**!\n\n"
                "Terus aktif bersama AFTΞRBOT!"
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
        logger.warning("Level announcement error: %s", error)


async def send_voice_log(channel, member, status, timestamp, duration=None):
    if channel is None:
        return
    try:
        me = channel.guild.me
        if me is None or not channel.permissions_for(me).send_messages:
            return

        joined = status == "JOIN"
        embed = discord.Embed(
            title="🎧 MEMBER JOINED VOICE" if joined else "🎧 MEMBER LEFT VOICE",
            color=discord.Color.green() if joined else discord.Color.red(),
            timestamp=timestamp
        )
        embed.set_author(
            name=member.display_name,
            icon_url=member.display_avatar.url
        )
        embed.add_field(name="👤 Member", value=member.mention, inline=True)
        embed.add_field(name="🔊 Voice Channel", value=channel.mention, inline=True)
        embed.add_field(name="🕒 Waktu", value=format_date(timestamp), inline=False)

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
        logger.warning("Voice logger error: %s", error)


# =========================================
# LEVEL CHECKER
# =========================================

@tasks.loop(seconds=30)
async def check_levels():
    with get_db() as db:
        rows = db.execute("""
        SELECT user_id, guild_id, channel_id, joined_at FROM active_voice
        """).fetchall()

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None:
            continue

        member = guild.get_member(int(row["user_id"]))
        channel = guild.get_channel(int(row["channel_id"]))
        if member is None or member.bot:
            continue

        total = get_voice_total(member.id, guild.id)
        new_level = calculate_level(total)

        with get_db() as db:
            data = db.execute("""
            SELECT level FROM members WHERE user_id = ?
            """, (str(member.id),)).fetchone()
            old_level = int(data["level"]) if data else 1
            db.execute("""
            INSERT INTO members (user_id, level, voice_seconds)
            VALUES (?, ?, 0)
            ON CONFLICT(user_id) DO UPDATE SET level = excluded.level
            """, (str(member.id), new_level))

        for level in range(old_level + 1, new_level + 1):
            await announce_level_up(channel, member, level)


@check_levels.before_loop
async def before_check_levels():
    await bot.wait_until_ready()


# =========================================
# RECONCILE VOICE SESSIONS AFTER RESTART
# Count the saved active session once, update its level from the
# member's cumulative total, then restart the live timer if still connected.
# =========================================

async def reconcile_active_voice():
    now = now_utc()
    with get_db() as db:
        rows = db.execute("""
        SELECT user_id, guild_id, channel_id, joined_at FROM active_voice
        """).fetchall()

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None:
            continue

        member = guild.get_member(int(row["user_id"]))
        if member is None or member.bot:
            continue

        actual_channel = member.voice.channel if member.voice else None
        joined = datetime.fromisoformat(row["joined_at"])
        elapsed = max(0, int((now - joined).total_seconds()))

        with get_db() as db:
            data = db.execute("""
            SELECT level, voice_seconds FROM members WHERE user_id = ?
            """, (str(member.id),)).fetchone()

            old_level = int(data["level"]) if data else 1
            saved_seconds = int(data["voice_seconds"]) if data else 0
            total_seconds = saved_seconds + elapsed
            new_level = calculate_level(total_seconds)

            db.execute("""
            INSERT INTO members (user_id, level, voice_seconds)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                level = excluded.level,
                voice_seconds = excluded.voice_seconds
            """, (str(member.id), new_level, total_seconds))

            if actual_channel is not None:
                # Keep the active session, but start its timer from reconnect time.
                db.execute("""
                UPDATE active_voice
                SET channel_id = ?, joined_at = ?
                WHERE user_id = ? AND guild_id = ?
                """, (
                    str(actual_channel.id), now.isoformat(),
                    str(member.id), str(guild.id)
                ))
            else:
                # Session ended while the bot was offline.
                db.execute("""
                INSERT INTO voice_logs
                (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    str(member.id), str(guild.id), row["channel_id"],
                    row["joined_at"], now.isoformat(), elapsed
                ))
                db.execute("""
                DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?
                """, (str(member.id), str(guild.id)))

        # Announce any level thresholds crossed while the bot was offline.
        announcement_channel = actual_channel or guild.get_channel(int(row["channel_id"]))
        for level in range(old_level + 1, new_level + 1):
            await announce_level_up(announcement_channel, member, level)


# =========================================
# BOT READY
# =========================================

@bot.event
async def on_ready():
    if not getattr(bot, "_reconciled", False):
        await reconcile_active_voice()
        bot._reconciled = True

    if not check_levels.is_running():
        check_levels.start()

    logger.info("================================")
    logger.info("AFTΞRBOT ONLINE")
    logger.info("Voice Logger: ACTIVE")
    logger.info("Level System: ACTIVE")
    logger.info("Database: CONNECTED")
    logger.info("================================")


# =========================================
# VOICE STATE TRACKER
# =========================================

@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot or before.channel == after.channel:
        return

    now = now_utc()

    # LEAVE / MOVE FROM OLD CHANNEL
    if before.channel is not None:
        duration = 0
        old_level = 1
        new_level = 1

        with get_db() as db:
            row = db.execute("""
            SELECT joined_at FROM active_voice
            WHERE user_id = ? AND guild_id = ?
            """, (str(member.id), str(member.guild.id))).fetchone()

            if row:
                joined = datetime.fromisoformat(row["joined_at"])
                duration = max(0, int((now - joined).total_seconds()))

                data = db.execute("""
                SELECT level, voice_seconds FROM members WHERE user_id = ?
                """, (str(member.id),)).fetchone()

                old_level = int(data["level"]) if data else 1
                old_seconds = int(data["voice_seconds"]) if data else 0
                total_seconds = old_seconds + duration
                new_level = calculate_level(total_seconds)

                db.execute("""
                INSERT INTO members (user_id, level, voice_seconds)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    level = excluded.level,
                    voice_seconds = excluded.voice_seconds
                """, (str(member.id), new_level, total_seconds))

                db.execute("""
                INSERT INTO voice_logs
                (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    str(member.id), str(member.guild.id),
                    str(before.channel.id), row["joined_at"],
                    now.isoformat(), duration
                ))

            db.execute("""
            DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?
            """, (str(member.id), str(member.guild.id)))

        await send_voice_log(before.channel, member, "LEAVE", now, duration)

        for level in range(old_level + 1, new_level + 1):
            await announce_level_up(before.channel, member, level)

    # JOIN NEW CHANNEL
    if after.channel is not None:
        with get_db() as db:
            db.execute("""
            INSERT OR IGNORE INTO members (user_id, level, voice_seconds)
            VALUES (?, 1, 0)
            """, (str(member.id),))
            db.execute("""
            INSERT OR REPLACE INTO active_voice
            (user_id, guild_id, channel_id, joined_at)
            VALUES (?, ?, ?, ?)
            """, (
                str(member.id), str(member.guild.id),
                str(after.channel.id), now.isoformat()
            ))

        await send_voice_log(after.channel, member, "JOIN", now)


# =========================================
# PUBLIC COMMANDS
# =========================================

@bot.command(name="profile")
async def profile(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya bisa digunakan di server.")

    member = member or ctx.author
    ensure_member(member.id)
    total = get_voice_total(member.id, ctx.guild.id)
    level = calculate_level(total)

    embed = discord.Embed(
        title="✦ AFTΞRBOT PROFILE",
        description=f"Member: **{discord.utils.escape_markdown(member.display_name)}**",
        color=discord.Color.blurple()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="🏆 Level", value=f"**{level}**", inline=True)
    embed.add_field(name="🎧 Total Voice", value=format_time(total), inline=True)
    embed.add_field(
        name="📈 Level System",
        value=f"1 level / {LEVEL_MINUTES} menit",
        inline=False
    )
    embed.set_footer(text="AFTΞRBOT • MEMBER PROFILE")
    await ctx.send(embed=embed)


@bot.command(name="leaderboard")
async def leaderboard(ctx):
    if ctx.guild is None:
        return

    with get_db() as db:
        rows = db.execute("SELECT user_id FROM members").fetchall()

    ranking = []
    for row in rows:
        member = ctx.guild.get_member(int(row["user_id"]))
        if member is None or member.bot:
            continue
        total = get_voice_total(member.id, ctx.guild.id)
        ranking.append((member, calculate_level(total), total))

    ranking.sort(key=lambda item: (item[1], item[2]), reverse=True)
    ranking = ranking[:10]

    if not ranking:
        return await ctx.send("Belum ada data leaderboard.")

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for index, (member, level, total) in enumerate(ranking, start=1):
        rank = medals[index - 1] if index <= 3 else f"`#{index}`"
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


@bot.command(name="voicetime")
async def voicetime(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return
    member = member or ctx.author
    total = get_voice_total(member.id, ctx.guild.id)

    embed = discord.Embed(
        title="🎧 VOICE ACTIVITY",
        description=(
            f"**{discord.utils.escape_markdown(member.display_name)}** telah "
            f"menghabiskan waktu **{format_time(total)}** di Voice Channel."
        ),
        color=discord.Color.teal()
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text="AFTΞRBOT • VOICE TRACKER")
    await ctx.send(embed=embed)


# =========================================
# PRIVATE DEVELOPER CONSOLE
# All developer commands require BOTH exact owner ID and username.
# =========================================

@bot.command(name="Developer", aliases=["developer", "dev"])
@is_developer()
async def developer_console(ctx):
    embed = discord.Embed(
        title="⌘ AFTΞRBOT • DEVELOPER CONSOLE",
        description=(
            f"Selamat datang, **{OWNER_USERNAME}**.\n"
            "Akses developer berhasil diverifikasi."
        ),
        color=discord.Color.dark_purple(),
        timestamp=now_utc()
    )
    embed.add_field(
        name="⏱️ Time & Level Control",
        value=(
            "`!settime <jam>` — atur total jam akun owner\n"
            "`!addtime <jam>` — tambahkan jam akun owner\n"
            "`!setlevel <level>` — atur level akun owner"
        ),
        inline=False
    )
    embed.add_field(
        name="🛡️ Access",
        value="Owner-only • Discord User ID + username verification",
        inline=False
    )
    embed.set_footer(text="AFTΞRBOT • PRIVATE DEVELOPER CONSOLE")
    await ctx.send(embed=embed)


@bot.command(name="settime")
@is_developer()
async def settime(ctx, hours: float):
    if ctx.guild is None:
        return await ctx.send("Gunakan perintah ini di server tempat bot aktif.")
    if hours < 0 or hours > 1000000:
        return await ctx.send("Masukkan jumlah jam antara 0 sampai 1.000.000.")

    target_seconds = int(hours * 3600)
    set_member_total_seconds(ctx.author.id, ctx.guild.id, target_seconds)
    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)
    level = calculate_level(actual_total)

    await ctx.send(
        f"🔐 **Developer Time Updated**\n"
        f"Owner: **{OWNER_USERNAME}**\n"
        f"Total waktu: **{format_time(actual_total)}**\n"
        f"Level tersinkronisasi: **{level}**"
    )
    logger.warning(
        "OWNER SETTIME | user_id=%s | hours=%s | guild_id=%s",
        ctx.author.id, hours, ctx.guild.id
    )


@bot.command(name="addtime")
@is_developer()
async def addtime(ctx, hours: float):
    if ctx.guild is None:
        return await ctx.send("Gunakan perintah ini di server tempat bot aktif.")
    if hours < 0 or hours > 1000000:
        return await ctx.send("Masukkan jumlah jam positif yang valid.")

    current = get_voice_total(ctx.author.id, ctx.guild.id)
    target = current + int(hours * 3600)
    set_member_total_seconds(ctx.author.id, ctx.guild.id, target)
    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)
    level = calculate_level(actual_total)

    await ctx.send(
        f"🔐 Berhasil menambahkan **{hours:g} jam**.\n"
        f"Total voice: **{format_time(actual_total)}**\n"
        f"Level sekarang: **{level}**"
    )
    logger.warning(
        "OWNER ADDTIME | user_id=%s | hours=%s | guild_id=%s",
        ctx.author.id, hours, ctx.guild.id
    )


@bot.command(name="setlevel")
@is_developer()
async def setlevel(ctx, level: int):
    if ctx.guild is None:
        return await ctx.send("Gunakan perintah ini di server tempat bot aktif.")
    if level < 1 or level > 1000000:
        return await ctx.send("Level harus antara 1 sampai 1.000.000.")

    target_seconds = (level - 1) * SECONDS_PER_LEVEL
    set_member_total_seconds(ctx.author.id, ctx.guild.id, target_seconds)
    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)
    actual_level = calculate_level(actual_total)

    await ctx.send(
        f"🔐 **Developer Level Updated**\n"
        f"Level owner: **{actual_level}**\n"
        f"Total waktu tersinkronisasi: **{format_time(actual_total)}**"
    )
    logger.warning(
        "OWNER SETLEVEL | user_id=%s | level=%s | guild_id=%s",
        ctx.author.id, level, ctx.guild.id
    )


# Local handlers cover argument/input errors only.
# CheckFailure is handled once by the global handler below.
@settime.error
@addtime.error
@setlevel.error
@developer_console.error
async def developer_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("Format perintah belum lengkap. Ketik `!Developer` untuk panduan.")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("Format angka tidak valid. Contoh: `!settime 100`.")
    else:
        logger.exception("Developer command error: %s", error)
        await ctx.send("Terjadi kesalahan saat menjalankan perintah developer.")


# =========================================
# COMMAND ERROR HANDLER
# =========================================

@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return
    if isinstance(error, commands.CheckFailure):
        if ctx.command and ctx.command.name in {
            "Developer", "settime", "addtime", "setlevel"
        }:
            await developer_denied(ctx)
        return
    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send("Argumen belum lengkap. Periksa format perintah.")
    if isinstance(error, commands.BadArgument):
        return await ctx.send("Format input tidak valid.")
    logger.exception("Unhandled command error: %s", error)
    await ctx.send("Terjadi kesalahan saat menjalankan perintah.")


# =========================================
# START AFTΞRBOT
# =========================================

if __name__ == "__main__":
    init_database()

    print("================================")
    print("       AFTΞRBOT SYSTEM READY")
    print("================================")
    print("Database : OK (existing data preserved)")
    print("Voice Log: OK")
    print("Level    : OK")
    print("Developer: OWNER ONLY")
    print("================================")

    bot.run(TOKEN)
