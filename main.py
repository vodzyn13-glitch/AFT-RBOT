
import os
import re
import random
import sqlite3
import logging
import unicodedata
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

OWNER_USER_ID = "1512009377677050019"
OWNER_USERNAME = "vodzyn"

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN belum diatur!")
if LEVEL_MINUTES <= 0:
    raise ValueError("LEVEL_MINUTES harus lebih dari 0!")
if not OWNER_USER_ID.isdigit():
    raise RuntimeError("OWNER_USER_ID harus numerik!")

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True) if os.path.dirname(DB_PATH) else None
SECONDS_PER_LEVEL = LEVEL_MINUTES * 60
JAKARTA = ZoneInfo("Asia/Jakarta")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("afterbot")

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
        db.execute("""CREATE TABLE IF NOT EXISTS members (
            user_id TEXT PRIMARY KEY,
            level INTEGER DEFAULT 1,
            voice_seconds INTEGER DEFAULT 0
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS voice_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            guild_id TEXT,
            channel_id TEXT,
            joined_at TEXT,
            left_at TEXT,
            duration_seconds INTEGER
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS active_voice (
            user_id TEXT,
            guild_id TEXT,
            channel_id TEXT,
            joined_at TEXT,
            PRIMARY KEY (user_id, guild_id)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS moderation_strikes (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            strikes INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT,
            PRIMARY KEY (guild_id, user_id)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS moderation_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            strike INTEGER NOT NULL,
            matched_word TEXT,
            message_content TEXT,
            created_at TEXT NOT NULL,
            action TEXT NOT NULL
        )""")

        # Auto Detect settings, separated by server.
        # Default enabled = 1 preserves previous moderation behavior.
        db.execute("""CREATE TABLE IF NOT EXISTS moderation_settings (
            guild_id TEXT PRIMARY KEY,
            auto_detect_enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT
        )""")


# =========================================
# HELPERS
# =========================================

def now_utc():
    return datetime.now(timezone.utc)


def calculate_level(seconds):
    return 1 + (int(seconds) // SECONDS_PER_LEVEL)


def format_time(seconds):
    seconds = int(seconds)
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{sign}{hours} jam {minutes} menit {secs} detik"


def format_date(date):
    return date.astimezone(JAKARTA).strftime("%d/%m/%Y %H:%M:%S WIB")


def ensure_member(user_id):
    with get_db() as db:
        db.execute(
            "INSERT OR IGNORE INTO members (user_id, level, voice_seconds) VALUES (?, 1, 0)",
            (str(user_id),)
        )


def get_active_session(user_id, guild_id):
    with get_db() as db:
        return db.execute(
            "SELECT channel_id, joined_at FROM active_voice WHERE user_id = ? AND guild_id = ?",
            (str(user_id), str(guild_id))
        ).fetchone()


def get_voice_total(user_id, guild_id):
    with get_db() as db:
        member = db.execute(
            "SELECT voice_seconds FROM members WHERE user_id = ?",
            (str(user_id),)
        ).fetchone()

        active = db.execute(
            "SELECT joined_at FROM active_voice WHERE user_id = ? AND guild_id = ?",
            (str(user_id), str(guild_id))
        ).fetchone()

    total = int(member["voice_seconds"]) if member else 0

    if active:
        joined = datetime.fromisoformat(active["joined_at"])
        total += max(0, int((now_utc() - joined).total_seconds()))

    return total


def set_member_total_seconds(user_id, guild_id, target_seconds):
    target_seconds = int(target_seconds)
    active = get_active_session(user_id, guild_id)
    live_elapsed = 0

    if active:
        joined = datetime.fromisoformat(active["joined_at"])
        live_elapsed = max(0, int((now_utc() - joined).total_seconds()))

    saved_seconds = target_seconds - live_elapsed
    level = calculate_level(target_seconds)

    with get_db() as db:
        db.execute("""INSERT INTO members (user_id, level, voice_seconds)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
            level = excluded.level,
            voice_seconds = excluded.voice_seconds""",
            (str(user_id), level, saved_seconds)
        )


def is_auto_detect_enabled(guild_id):
    with get_db() as db:
        row = db.execute(
            "SELECT auto_detect_enabled FROM moderation_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()

    # Existing servers default to ON.
    return bool(row["auto_detect_enabled"]) if row else True


def set_auto_detect(guild_id, enabled):
    with get_db() as db:
        db.execute("""INSERT INTO moderation_settings
            (guild_id, auto_detect_enabled, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            auto_detect_enabled = excluded.auto_detect_enabled,
            updated_at = excluded.updated_at""",
            (str(guild_id), int(enabled), now_utc().isoformat())
        )


def is_developer():
    async def predicate(ctx):
        return ctx.author.id == int(OWNER_USER_ID)
    return commands.check(predicate)


async def developer_denied(ctx):
    await ctx.send("🔒 Akses ditolak. Perintah ini khusus Developer AFTΞRBOT.")


# =========================================
# AUTO MODERATION
# =========================================

TOXIC_WORDS = {
    "paok", "anj", "anjing", "babi", "asu", "kontol", "tolol", "goblok",
    "poke", "memek", "bujang", "lapet", "koncet", "hencet", "lendir",
    "bangsat", "bajingan", "brengsek", "kampret", "keparat", "ngentot",
    "jembut", "itil", "pepek", "kimak", "ngentod", "fuck", "fucking",
    "shit", "bitch", "asshole", "idiot", "stupid"
}

LEET_MAP = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a",
    "5": "s", "7": "t", "@": "a", "$": "s"
})


def normalize_word(word):
    word = unicodedata.normalize("NFKC", word).casefold().translate(LEET_MAP)
    return re.sub(r"[^a-z]", "", word)


NORMALIZED_TOXIC_WORDS = {
    normalize_word(word) for word in TOXIC_WORDS
}


def detect_toxic_word(content):
    normalized = unicodedata.normalize("NFKC", content).casefold()
    tokens = re.findall(r"[a-zA-Z0-9@$]+", normalized)

    for token in tokens:
        candidate = normalize_word(token)
        if candidate in NORMALIZED_TOXIC_WORDS:
            return candidate

    return None


def get_strike_and_increment(guild_id, user_id):
    with get_db() as db:
        db.execute("""INSERT OR IGNORE INTO moderation_strikes
            (guild_id, user_id, strikes, updated_at)
            VALUES (?, ?, 0, ?)""",
            (str(guild_id), str(user_id), now_utc().isoformat())
        )

        db.execute("""UPDATE moderation_strikes
            SET strikes = strikes + 1, updated_at = ?
            WHERE guild_id = ? AND user_id = ?""",
            (now_utc().isoformat(), str(guild_id), str(user_id))
        )

        row = db.execute(
            "SELECT strikes FROM moderation_strikes WHERE guild_id = ? AND user_id = ?",
            (str(guild_id), str(user_id))
        ).fetchone()

        return int(row["strikes"])


def record_moderation(guild_id, user_id, strike, matched_word, content, action):
    with get_db() as db:
        db.execute("""INSERT INTO moderation_logs
            (guild_id, user_id, strike, matched_word, message_content, created_at, action)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                str(guild_id), str(user_id), strike, matched_word,
                content[:1500], now_utc().isoformat(), action
            )
        )


async def send_moderation_dm(member, strike, penalty_level=0,
                              penalty_minutes=0, kicked=False):
    if kicked:
        message = (
            "**AFTΞRBOT**\n"
            "⚠️ **PELANGGARAN MAKSIMUM!**\n"
            f"Hei, {member.mention}!\n\n"
            "Kamu telah mencapai batas 10 pelanggaran karena perilaku toxic.\n"
            "Sesuai aturan server, akses kamu ke server telah dicabut secara otomatis.\n\n"
            "— AFTΞRBOT Moderation System"
        )
    else:
        message = (
            "**AFTΞRBOT**\n"
            "⚠️ **PERINGATAN SISTEM!**\n"
            f"Hei, {member.mention}!\n"
            "Perilaku toxic tidak diperbolehkan di server ini.\n"
            "Pesan kamu terdeteksi mengandung kata-kata yang melanggar aturan komunitas.\n\n"
            f"**Hukuman pelanggaran ke-{strike}:**\n"
            f"Level: **-{penalty_level}**\n"
            f"Voice Time: **-{penalty_minutes} menit**\n"
            f"Total pelanggaran: **{strike}/10**\n\n"
            "Jaga ucapan dan hormati sesama member.\n\n"
            "— AFTΞRBOT Moderation System"
        )

    try:
        await member.send(
            message,
            allowed_mentions=discord.AllowedMentions.none()
        )
        return True
    except (discord.Forbidden, discord.HTTPException) as error:
        logger.warning("Moderation DM failed for %s: %s", member.id, error)
        return False


async def apply_toxic_punishment(message, matched_word):
    member = message.author
    guild = message.guild

    try:
        await message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException) as error:
        logger.warning(
            "Could not delete toxic message in guild %s: %s",
            guild.id, error
        )

    strike = get_strike_and_increment(guild.id, member.id)

    if strike >= 10:
        action = "kick_failed_check_permissions_and_role_hierarchy"

        try:
            me = guild.me
            if me is None or not me.guild_permissions.kick_members:
                raise RuntimeError("Bot lacks Kick Members permission")

            await guild.kick(
                member,
                reason="AFTΞRBOT Auto Moderation: reached 10 toxic-language strikes"
            )
            action = "kicked"
            await send_moderation_dm(member, strike, kicked=True)

        except (discord.Forbidden, discord.HTTPException, RuntimeError) as error:
            logger.error(
                "AUTO KICK failed for %s in guild %s: %s",
                member.id, guild.id, error
            )

        record_moderation(
            guild.id, member.id, strike, matched_word,
            message.content, action
        )
        return

    penalty_level = strike
    penalty_minutes = strike * 60
    current_total = get_voice_total(member.id, guild.id)
    penalty_seconds = penalty_minutes * 60

    set_member_total_seconds(
        member.id, guild.id, current_total - penalty_seconds
    )

    record_moderation(
        guild.id, member.id, strike, matched_word,
        message.content, "penalized"
    )

    await send_moderation_dm(
        member, strike, penalty_level, penalty_minutes
    )


# =========================================
# DISCORD BOT
# =========================================
class AFTΞRHelp(commands.HelpCommand):
    PURPLE = discord.Color.from_rgb(125, 70, 210)

    async def send_bot_help(self, mapping):
        embed = discord.Embed(
            title="✦ AFTΞRBOT • COMMAND CENTER",
            description=(
                "Selamat datang di pusat bantuan AFTΞRBOT.\n"
                "Gunakan prefix `!` untuk menjalankan perintah."
            ),
            color=self.PURPLE
        )

        categories = [
            ("👋 WELCOME & GOODBYE", ["welcome", "goodbye"]),
            ("📊 PROFIL & AKTIVITAS", ["profile", "leaderboard", "voicetime"]),
            ("🛡️ MODERASI", [
                "autodetect", "modstats", "strikes",
                "modhistory", "resetstrike"
            ]),
            ("⚙️ DEVELOPER CONSOLE", [
    "dev", "settime", "addtime", "setlevel"
]),
        ]

        for title, names in categories:
            lines = []

            for name in names:
                command = self.context.bot.get_command(name)
                if command is None or command.hidden:
                    continue

                if isinstance(command, commands.Group):
                    lines.append(f"`!{command.name}` — Pengaturan {command.name.title()}")
                    for subcommand in command.commands:
                        if not subcommand.hidden:
                            lines.append(f"`!{command.name} {subcommand.name}`")
                else:
                    lines.append(
                        f"`!{command.name}` — {command.short_doc or 'Jalankan perintah'}"
                    )

            if lines:
                embed.add_field(
                    name=title,
                    value="\n".join(lines),
                    inline=False
                )

        embed.add_field(
            name="❔ BANTUAN",
            value="`!help` — Tampilkan menu bantuan",
            inline=False
        )

        embed.set_footer(text="AFTΞRBOT • SYSTEM HELP")
        await self.get_destination().send(embed=embed)

    async def send_command_help(self, command):
        embed = discord.Embed(
            title=f"✦ COMMAND • !{command.qualified_name}",
            description=command.help or command.short_doc or "Tidak ada deskripsi.",
            color=self.PURPLE
        )
        embed.set_footer(text="AFTΞRBOT • COMMAND HELP")
        await self.get_destination().send(embed=embed)


intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.voice_states = True
intents.message_content = True


class AfterBot(commands.Bot):
    async def setup_hook(self):
        try:
            await self.load_extension("bot.welcome_system")
            logger.info("Welcome & Goodbye System: LOADED")
        except Exception:
            logger.exception("Welcome & Goodbye System: FAILED TO LOAD")
            raise


bot = AfterBot(
    command_prefix="!",
    intents=intents,
    case_insensitive=True,
    help_command=AFTΞRHelp()
                    )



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
        logger.warning("Voice logger error: %s", error)


# =========================================
# LEVEL CHECKER
# =========================================

@tasks.loop(seconds=30)
async def check_levels():
    with get_db() as db:
        rows = db.execute(
            "SELECT user_id, guild_id, channel_id, joined_at FROM active_voice"
        ).fetchall()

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
            data = db.execute(
                "SELECT level FROM members WHERE user_id = ?",
                (str(member.id),)
            ).fetchone()

            old_level = int(data["level"]) if data else 1

            db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                VALUES (?, ?, 0)
                ON CONFLICT(user_id) DO UPDATE SET level = excluded.level""",
                (str(member.id), new_level)
            )

        if new_level > old_level and new_level >= 1:
            await announce_level_up(channel, member, new_level)


@check_levels.before_loop
async def before_check_levels():
    await bot.wait_until_ready()


# =========================================
# RECONCILE VOICE SESSIONS AFTER RESTART
# =========================================

async def reconcile_active_voice():
    now = now_utc()

    with get_db() as db:
        rows = db.execute(
            "SELECT user_id, guild_id, channel_id, joined_at FROM active_voice"
        ).fetchall()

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
            data = db.execute(
                "SELECT level, voice_seconds FROM members WHERE user_id = ?",
                (str(member.id),)
            ).fetchone()

            old_level = int(data["level"]) if data else 1
            saved_seconds = int(data["voice_seconds"]) if data else 0
            total_seconds = saved_seconds + elapsed
            new_level = calculate_level(total_seconds)

            db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                level = excluded.level,
                voice_seconds = excluded.voice_seconds""",
                (str(member.id), new_level, total_seconds)
            )

            if actual_channel is not None:
                db.execute("""UPDATE active_voice
                    SET channel_id = ?, joined_at = ?
                    WHERE user_id = ? AND guild_id = ?""",
                    (
                        str(actual_channel.id), now.isoformat(),
                        str(member.id), str(guild.id)
                    )
                )
            else:
                db.execute("""INSERT INTO voice_logs
                    (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(member.id), str(guild.id), row["channel_id"],
                        row["joined_at"], now.isoformat(), elapsed
                    )
                )

                db.execute(
                    "DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?",
                    (str(member.id), str(guild.id))
                )

        announcement_channel = actual_channel or guild.get_channel(
            int(row["channel_id"])
        )

        if new_level > old_level and new_level >= 1:
            await announce_level_up(
                announcement_channel, member, new_level
            )


# =========================================
# BOT READY + MESSAGE MODERATION
# =========================================

@bot.event
async def on_ready():
    if not getattr(bot, "_reconciled", False):
        await reconcile_active_voice()
        bot._reconciled = True

    if not check_levels.is_running():
        check_levels.start()

    logger.info("================================")
    logger.info(
        "AFTΞRBOT ONLINE | Voice Logger: ACTIVE | "
        "Level System: ACTIVE | Auto Moderation: CONFIGURABLE"
    )
    logger.info("================================")


@bot.event
async def on_message(message):
    if message.author.bot or message.guild is None:
        await bot.process_commands(message)
        return

    # Auto Detect OFF: commands tetap berjalan normal.
    if not is_auto_detect_enabled(message.guild.id):
        await bot.process_commands(message)
        return

    # Periksa pesan sebelum menjalankan command.
    matched_word = detect_toxic_word(message.content)

    if matched_word:
        await apply_toxic_punishment(message, matched_word)
        return

    await bot.process_commands(message)

# =========================================
# AUTO DETECT CONTROL
# =========================================

@bot.command(name="autodetect")
@commands.has_permissions(administrator=True)
async def autodetect(ctx, mode: str = "status"):
    if ctx.guild is None:
        return await ctx.send(
            "Perintah ini hanya bisa digunakan di dalam server."
        )

    mode = mode.casefold()

    if mode == "on":
        set_auto_detect(ctx.guild.id, True)
        return await ctx.send(
            "🟢 **AFTΞRBOT AUTO DETECT: ON**\n"
            "Deteksi kata toxic dan sistem hukumannya aktif kembali."
        )

    if mode == "off":
        set_auto_detect(ctx.guild.id, False)
        return await ctx.send(
            "🔴 **AFTΞRBOT AUTO DETECT: OFF**\n"
            "Deteksi kata toxic otomatis dinonaktifkan.\n"
            "Strike baru dan hukuman otomatis tidak akan diberikan."
        )

    if mode == "status":
        enabled = is_auto_detect_enabled(ctx.guild.id)
        status = "🟢 AKTIF" if enabled else "🔴 NONAKTIF"

        return await ctx.send(
            f"🛡️ **AFTΞRBOT AUTO DETECT STATUS**\n"
            f"Status: **{status}**\n\n"
            "`!autodetect on` — aktifkan\n"
            "`!autodetect off` — nonaktifkan\n"
            "`!autodetect status` — cek status"
        )

    await ctx.send(
        "Format salah.\n"
        "Gunakan `!autodetect on`, `!autodetect off`, "
        "atau `!autodetect status`."
    )


# =========================================
# VOICE STATE TRACKER
# =========================================

@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot or before.channel == after.channel:
        return

    now = now_utc()

    if before.channel is not None:
        duration = 0
        old_level = 1
        new_level = 1

        with get_db() as db:
            row = db.execute(
                "SELECT joined_at FROM active_voice WHERE user_id = ? AND guild_id = ?",
                (str(member.id), str(member.guild.id))
            ).fetchone()

            if row:
                joined = datetime.fromisoformat(row["joined_at"])
                duration = max(0, int((now - joined).total_seconds()))

                data = db.execute(
                    "SELECT level, voice_seconds FROM members WHERE user_id = ?",
                    (str(member.id),)
                ).fetchone()

                old_level = int(data["level"]) if data else 1
                old_seconds = int(data["voice_seconds"]) if data else 0
                total_seconds = old_seconds + duration
                new_level = calculate_level(total_seconds)

                db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                    level = excluded.level,
                    voice_seconds = excluded.voice_seconds""",
                    (str(member.id), new_level, total_seconds)
                )

                db.execute("""INSERT INTO voice_logs
                    (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(member.id), str(member.guild.id),
                        str(before.channel.id), row["joined_at"],
                        now.isoformat(), duration
                    )
                )

            db.execute(
                "DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?",
                (str(member.id), str(member.guild.id))
            )

        await send_voice_log(before.channel, member, "LEAVE", now, duration)

        if new_level > old_level and new_level >= 1:
            await announce_level_up(before.channel, member, new_level)

    if after.channel is not None:
        with get_db() as db:
            db.execute(
                "INSERT OR IGNORE INTO members (user_id, level, voice_seconds) VALUES (?, 1, 0)",
                (str(member.id),)
            )

            db.execute("""INSERT OR REPLACE INTO active_voice
                (user_id, guild_id, channel_id, joined_at)
                VALUES (?, ?, ?, ?)""",
                (
                    str(member.id), str(member.guild.id),
                    str(after.channel.id), now.isoformat()
                )
            )

        await send_voice_log(after.channel, member, "JOIN", now)


# =========================================
# PUBLIC COMMANDS
# =========================================

@bot.command(name="profile")
async def profile(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return await ctx.send(
            "Perintah ini hanya bisa digunakan di server."
        )

    member = member or ctx.author
    ensure_member(member.id)
    total = get_voice_total(member.id, ctx.guild.id)
    level = calculate_level(total)

    embed = discord.Embed(
        title="✦ AFTΞRBOT PROFILE",
        description=(
            f"Member: **{discord.utils.escape_markdown(member.display_name)}**"
        ),
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="🏆 Level", value=f"**{level}**", inline=True)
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

    ranking.sort(
        key=lambda item: (item[1], item[2]),
        reverse=True
    )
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
            f"**{discord.utils.escape_markdown(member.display_name)}** "
            f"memiliki saldo Voice Time **{format_time(total)}**."
        ),
        color=discord.Color.teal()
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text="AFTΞRBOT • VOICE TRACKER")

    await ctx.send(embed=embed)


# =========================================
# OWNER-ONLY MODERATION COMMANDS
# =========================================

@bot.command(name="modstats")
@is_developer()
async def modstats(ctx):
    with get_db() as db:
        total = db.execute(
            "SELECT COUNT(*) AS n FROM moderation_logs"
        ).fetchone()["n"]

        kicked = db.execute(
            "SELECT COUNT(*) AS n FROM moderation_logs WHERE action = 'kicked'"
        ).fetchone()["n"]

        offenders = db.execute(
            "SELECT COUNT(*) AS n FROM moderation_strikes WHERE strikes > 0"
        ).fetchone()["n"]

    await ctx.send(
        f"🛡️ **AFTΞRBOT MODERATION STATS**\n"
        f"Total catatan pelanggaran: **{total}**\n"
        f"Member dengan strike: **{offenders}**\n"
        f"Berhasil di-kick: **{kicked}**"
    )


@bot.command(name="strikes")
@is_developer()
async def strikes(ctx, member: discord.Member):
    with get_db() as db:
        row = db.execute(
            "SELECT strikes FROM moderation_strikes WHERE guild_id = ? AND user_id = ?",
            (str(ctx.guild.id), str(member.id))
        ).fetchone()

    count = int(row["strikes"]) if row else 0

    await ctx.send(
        f"🛡️ **{discord.utils.escape_markdown(member.display_name)}** "
        f"memiliki **{count}/10** strike."
    )


@bot.command(name="modhistory")
@is_developer()
async def modhistory(ctx, member: discord.Member):
    with get_db() as db:
        rows = db.execute("""SELECT strike, matched_word, created_at, action
            FROM moderation_logs
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC LIMIT 10""",
            (str(ctx.guild.id), str(member.id))
        ).fetchall()

    if not rows:
        return await ctx.send(
            "Member ini belum memiliki riwayat moderasi."
        )

    lines = [
        f"**#{r['strike']}** • `{r['matched_word']}` • "
        f"{r['action']} • "
        f"{format_date(datetime.fromisoformat(r['created_at']))}"
        for r in rows
    ]

    await ctx.send(
        "🛡️ **MODERATION HISTORY**\n" + "\n".join(lines)
    )


@bot.command(name="resetstrike")
@is_developer()
async def resetstrike(ctx, member: discord.Member):
    with get_db() as db:
        db.execute("""INSERT INTO moderation_strikes
            (guild_id, user_id, strikes, updated_at)
            VALUES (?, ?, 0, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
            strikes = 0, updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(member.id), now_utc().isoformat())
        )

    await ctx.send(
        f"✅ Strike **{discord.utils.escape_markdown(member.display_name)}** "
        "berhasil direset menjadi **0/10**."
    )


# =========================================
# PRIVATE DEVELOPER CONSOLE
# =========================================

@bot.command(name="dev", aliases=["developer"])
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
        name="🛡️ Moderation Control",
        value=(
            "`!modstats` — statistik moderasi\n"
            "`!strikes @user` — jumlah strike\n"
            "`!modhistory @user` — riwayat pelanggaran\n"
            "`!resetstrike @user` — reset strike"
        ),
        inline=False
    )

    embed.add_field(
        name="🔐 Access",
        value="Owner-only • Discord User ID verification",
        inline=False
    )

    embed.set_footer(text="AFTΞRBOT • PRIVATE DEVELOPER CONSOLE")

    await ctx.send(embed=embed)


@bot.command(name="settime")
@is_developer()
async def settime(ctx, hours: float):
    if ctx.guild is None:
        return await ctx.send(
            "Gunakan perintah ini di server tempat bot aktif."
        )

    if hours < 0 or hours > 1000000:
        return await ctx.send(
            "Masukkan jumlah jam antara 0 sampai 1.000.000."
        )

    set_member_total_seconds(
        ctx.author.id, ctx.guild.id, int(hours * 3600)
    )

    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)

    await ctx.send(
        f"🔐 **Developer Time Updated**\n"
        f"Owner: **{OWNER_USERNAME}**\n"
        f"Total waktu: **{format_time(actual_total)}**\n"
        f"Level tersinkronisasi: **{calculate_level(actual_total)}**"
    )

    logger.warning(
        "OWNER SETTIME | user_id=%s | hours=%s | guild_id=%s",
        ctx.author.id, hours, ctx.guild.id
    )


@bot.command(name="addtime")
@is_developer()
async def addtime(ctx, hours: float):
    if ctx.guild is None:
        return await ctx.send(
            "Gunakan perintah ini di server tempat bot aktif."
        )

    if hours < 0 or hours > 1000000:
        return await ctx.send(
            "Masukkan jumlah jam positif yang valid."
        )

    current = get_voice_total(ctx.author.id, ctx.guild.id)

    set_member_total_seconds(
        ctx.author.id,
        ctx.guild.id,
        current + int(hours * 3600)
    )

    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)

    await ctx.send(
        f"🔐 Berhasil menambahkan **{hours:g} jam**.\n"
        f"Total voice: **{format_time(actual_total)}**\n"
        f"Level sekarang: **{calculate_level(actual_total)}**"
    )

    logger.warning(
        "OWNER ADDTIME | user_id=%s | hours=%s | guild_id=%s",
        ctx.author.id, hours, ctx.guild.id
    )


@bot.command(name="setlevel")
@is_developer()
async def setlevel(ctx, level: int):
    if ctx.guild is None:
        return await ctx.send(
            "Gunakan perintah ini di server tempat bot aktif."
        )

    if level < 1 or level > 1000000:
        return await ctx.send(
            "Level harus antara 1 sampai 1.000.000."
        )

    set_member_total_seconds(
        ctx.author.id,
        ctx.guild.id,
        (level - 1) * SECONDS_PER_LEVEL
    )

    actual_total = get_voice_total(ctx.author.id, ctx.guild.id)

    await ctx.send(
        f"🔐 **Developer Level Updated**\n"
        f"Level owner: **{calculate_level(actual_total)}**\n"
        f"Total waktu tersinkronisasi: **{format_time(actual_total)}**"
    )

    logger.warning(
        "OWNER SETLEVEL | user_id=%s | level=%s | guild_id=%s",
        ctx.author.id, level, ctx.guild.id
    )


# =========================================
# ERROR HANDLERS
# =========================================

@settime.error
@addtime.error
@setlevel.error
@developer_console.error
@modstats.error
@strikes.error
@modhistory.error
@resetstrike.error
async def developer_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "Format perintah belum lengkap. Ketik `!dev` untuk panduan."
        )

    elif isinstance(error, commands.BadArgument):
        await ctx.send(
            "Format input tidak valid. Periksa mention member dan angka."
        )

    else:
        logger.exception("Developer command error: %s", error)
        await ctx.send(
            "Terjadi kesalahan saat menjalankan perintah developer."
        )


@autodetect.error
async def autodetect_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        return await ctx.send(
            "🔒 Hanya administrator server yang bisa mengatur Auto Detect."
        )

    logger.exception("Auto Detect command error: %s", error)
    await ctx.send(
        "Terjadi kesalahan saat mengatur Auto Detect."
    )


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.CheckFailure):
        if ctx.command and ctx.command.name.casefold() in {
            "dev", "settime", "addtime", "setlevel",
            "modstats", "strikes", "modhistory", "resetstrike"
        }:
            await developer_denied(ctx)
        return

    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send(
            "Argumen belum lengkap. Periksa format perintah."
        )

    if isinstance(error, commands.BadArgument):
        return await ctx.send(
            "Format input tidak valid."
        )

    logger.exception("Unhandled command error: %s", error)
    await ctx.send(
        "Terjadi kesalahan saat menjalankan perintah."
    )


# =========================================
# START AFTΞRBOT
# =========================================

if __name__ == "__main__":
    init_database()

    print("================================")
    print("       AFTΞRBOT SYSTEM READY")
    print("================================")
    print("Database  : OK (existing data preserved)")
    print("Voice Log : OK")
    print("Level     : OK (negative balance enabled)")
    print("Moderation: OK")
    print("AutoDetect: CONFIGURABLE")
    print("Developer : OWNER ID ONLY")
    print("================================")

    bot.run(TOKEN)
