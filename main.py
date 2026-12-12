import os
import re
import random
import asyncio
import sqlite3
import logging
import unicodedata
from datetime import datetime, timezone, timedelta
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

# Economy Constants
CURRENCY_NAME = "AFTH Cash"
CURRENCY_SYMBOL = "AFTH"
DAILY_BASE_REWARD = 500
DAILY_STREAK_BONUS = 50
DAILY_STREAK_MAX_BONUS = 500
DAILY_COOLDOWN_HOURS = 24
WORK_MIN_REWARD = 120
WORK_MAX_REWARD = 300
WORK_COOLDOWN_MINUTES = 30
MIN_BET = 10
VOICE_REWARD_INTERVAL_SECONDS = 1800  # 30 menit
VOICE_REWARD_AMOUNT = 100
VOICE_DAILY_CAP = 1500

# Cyber Royal Purple Theme
ECON_COLOR_PRIMARY = discord.Color.from_rgb(88, 28, 165)
ECON_COLOR_ACCENT = discord.Color.from_rgb(124, 58, 237)
ECON_COLOR_DARK = discord.Color.from_rgb(46, 16, 101)
ECON_COLOR_ERROR = discord.Color.from_rgb(190, 24, 93)

SECURE_RNG = random.SystemRandom()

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


@contextmanager
def get_db_immediate():
    db = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")
    except Exception:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        db.close()


def init_database():
    with get_db() as db:
        # Existing tables (preserved)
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

        # Economy tables (safe additive migration)
        db.execute("""CREATE TABLE IF NOT EXISTS economy_accounts (
            user_id TEXT PRIMARY KEY,
            wallet INTEGER NOT NULL DEFAULT 0 CHECK (wallet >= 0),
            bank INTEGER NOT NULL DEFAULT 0 CHECK (bank >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS economy_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            tx_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            wallet_after INTEGER NOT NULL,
            bank_after INTEGER NOT NULL,
            related_user_id TEXT,
            guild_id TEXT,
            description TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE INDEX IF NOT EXISTS idx_econ_tx_user
            ON economy_transactions (user_id, id DESC)""")

        db.execute("""CREATE TABLE IF NOT EXISTS economy_cooldowns (
            user_id TEXT NOT NULL,
            command_name TEXT NOT NULL,
            last_used_at TEXT NOT NULL,
            next_available_at TEXT NOT NULL,
            streak INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, command_name)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS economy_voice_rewards (
            user_id TEXT PRIMARY KEY,
            accumulated_seconds INTEGER NOT NULL DEFAULT 0,
            daily_date TEXT NOT NULL,
            daily_earned INTEGER NOT NULL DEFAULT 0,
            total_earned INTEGER NOT NULL DEFAULT 0,
            last_tick_at TEXT,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS economy_game_stats (
            user_id TEXT NOT NULL,
            game_name TEXT NOT NULL,
            games_played INTEGER NOT NULL DEFAULT 0,
            wins INTEGER NOT NULL DEFAULT 0,
            losses INTEGER NOT NULL DEFAULT 0,
            pushes INTEGER NOT NULL DEFAULT 0,
            total_wagered INTEGER NOT NULL DEFAULT 0,
            total_won INTEGER NOT NULL DEFAULT 0,
            biggest_win INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, game_name)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS update_announcement_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT
        )""")


# =========================================
# HELPERS
# =========================================

def now_utc():
    return datetime.now(timezone.utc)


def today_jakarta_str():
    return now_utc().astimezone(JAKARTA).strftime("%Y-%m-%d")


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


def format_cash(amount: int) -> str:
    return f"{int(amount):,} {CURRENCY_NAME}".replace(",", ".")


def format_progress_bar(current: int, maximum: int, length: int = 10) -> str:
    if maximum <= 0:
        return "▱" * length
    ratio = max(0.0, min(1.0, current / maximum))
    filled = int(round(ratio * length))
    return "▰" * filled + "▱" * (length - filled)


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


def set_update_channel(guild_id, channel_id, enabled=True):
    with get_db() as db:
        db.execute("""INSERT INTO update_announcement_settings
            (guild_id, channel_id, enabled, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            channel_id = excluded.channel_id,
            enabled = excluded.enabled,
            updated_at = excluded.updated_at""",
            (str(guild_id), str(channel_id) if channel_id else None, int(enabled), now_utc().isoformat())
        )


def get_update_channel_setting(guild_id):
    with get_db() as db:
        return db.execute(
            "SELECT channel_id, enabled FROM update_announcement_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()


def get_all_enabled_update_channels():
    with get_db() as db:
        return db.execute(
            "SELECT guild_id, channel_id FROM update_announcement_settings WHERE enabled = 1 AND channel_id IS NOT NULL"
        ).fetchall()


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


def is_admin_or_owner():
    async def predicate(ctx):
        if ctx.guild is None:
            return False
        return ctx.author.guild_permissions.administrator or ctx.author.id == int(OWNER_USER_ID)
    return commands.check(predicate)


async def developer_denied(ctx):
    await ctx.send("🔒 Akses ditolak. Perintah ini khusus Developer AFTΞRBOT.")


# =========================================
# ECONOMY CORE & SECURITY
# =========================================

_user_econ_locks: dict[int, asyncio.Lock] = {}
_active_games: set[int] = set()
_game_cooldowns: dict[int, datetime] = {}


def get_user_lock(user_id: int) -> asyncio.Lock:
    uid = int(user_id)
    lock = _user_econ_locks.get(uid)
    if lock is None:
        lock = asyncio.Lock()
        _user_econ_locks[uid] = lock
    return lock


def _ensure_econ_account_tx(db, user_id: str, timestamp: str):
    db.execute(
        """INSERT OR IGNORE INTO economy_accounts
        (user_id, wallet, bank, created_at, updated_at)
        VALUES (?, 0, 0, ?, ?)""",
        (str(user_id), timestamp, timestamp)
    )


def _log_econ_tx(
    db,
    user_id: str,
    tx_type: str,
    amount: int,
    wallet_after: int,
    bank_after: int,
    description: str,
    related_user_id: str = None,
    guild_id: str = None,
    timestamp: str = None,
):
    ts = timestamp or now_utc().isoformat()
    db.execute(
        """INSERT INTO economy_transactions
        (user_id, tx_type, amount, wallet_after, bank_after, related_user_id, guild_id, description, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            str(user_id), tx_type, int(amount),
            int(wallet_after), int(bank_after),
            str(related_user_id) if related_user_id else None,
            str(guild_id) if guild_id else None,
            description[:300], ts
        )
    )


def get_econ_account(user_id: int) -> dict:
    ts = now_utc().isoformat()
    uid = str(user_id)
    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, ts)
        row = db.execute(
            "SELECT user_id, wallet, bank, created_at, updated_at FROM economy_accounts WHERE user_id = ?",
            (uid,)
        ).fetchone()
    return {
        "user_id": row["user_id"],
        "wallet": int(row["wallet"]),
        "bank": int(row["bank"]),
        "total": int(row["wallet"]) + int(row["bank"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_voice_reward_status(user_id: int) -> dict:
    uid = str(user_id)
    today = today_jakarta_str()
    with get_db() as db:
        row = db.execute(
            "SELECT accumulated_seconds, daily_date, daily_earned, total_earned FROM economy_voice_rewards WHERE user_id = ?",
            (uid,)
        ).fetchone()

    if not row:
        return {
            "accumulated_seconds": 0,
            "daily_earned": 0,
            "total_earned": 0,
        }

    daily_earned = int(row["daily_earned"]) if row["daily_date"] == today else 0
    return {
        "accumulated_seconds": int(row["accumulated_seconds"]),
        "daily_earned": daily_earned,
        "total_earned": int(row["total_earned"]),
    }


def parse_amount(raw: str, max_available: int) -> int:
    token = raw.strip().casefold().replace(".", "").replace(",", "")
    if token in {"all", "semua", "max"}:
        return int(max_available)
    if not token.isdigit():
        raise ValueError("Jumlah harus berupa angka bulat positif atau `all`.")
    val = int(token)
    if val <= 0:
        raise ValueError("Jumlah harus lebih dari 0.")
    return val


def parse_positive_int(raw: str) -> int:
    token = raw.strip().replace(".", "").replace(",", "")
    if not token.isdigit():
        raise ValueError("Jumlah harus berupa angka bulat positif.")
    val = int(token)
    if val <= 0:
        raise ValueError("Jumlah harus lebih dari 0.")
    return val


def parse_non_negative_int(raw: str) -> int:
    token = raw.strip().replace(".", "").replace(",", "")
    if not token.isdigit():
        raise ValueError("Jumlah harus berupa angka bulat non-negatif (0 atau lebih).")
    return int(token)


def get_bet_tier_info(bet: int) -> tuple[float, str, str]:
    if bet < 3000:
        return 0.40, "Tier 1 (< 3.000)", "40% Menang • 60% Kalah"
    if bet < 10000:
        return 0.25, "Tier 2 (3.000 - 9.999)", "25% Menang • 75% Kalah"
    return 0.05, "Tier 3 (≥ 10.000)", "5% Menang • 95% Kalah"


def atomic_place_bet(user_id: int, bet: int, game_name: str, guild_id: int = None) -> tuple[bool, int, int, str]:
    if bet < MIN_BET:
        return False, 0, 0, f"Taruhan minimal adalah {format_cash(MIN_BET)}."

    ts = now_utc().isoformat()
    uid = str(user_id)
    gid = str(guild_id) if guild_id else None

    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, ts)
        cur = db.execute(
            """UPDATE economy_accounts
            SET wallet = wallet - ?, updated_at = ?
            WHERE user_id = ? AND wallet >= ?""",
            (bet, ts, uid, bet)
        )
        if cur.rowcount == 0:
            row = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            return False, int(row["wallet"]), int(row["bank"]), (
                f"Saldo Wallet tidak cukup. Wallet kamu saat ini: **{format_cash(int(row['wallet']))}**."
            )

        row = db.execute(
            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
            (uid,)
        ).fetchone()
        wallet_after = int(row["wallet"])
        bank_after = int(row["bank"])

        _log_econ_tx(
            db, uid, "game_bet", -bet, wallet_after, bank_after,
            f"Taruhan {game_name}", guild_id=gid, timestamp=ts
        )
        return True, wallet_after, bank_after, ""


def atomic_settle_game(
    user_id: int,
    game_name: str,
    bet: int,
    payout: int,
    outcome: str,
    guild_id: int = None,
) -> tuple[int, int]:
    ts = now_utc().isoformat()
    uid = str(user_id)
    gid = str(guild_id) if guild_id else None
    payout = max(0, int(payout))

    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, ts)
        if payout > 0:
            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet + ?, updated_at = ?
                WHERE user_id = ?""",
                (payout, ts, uid)
            )

        row = db.execute(
            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
            (uid,)
        ).fetchone()
        wallet_after = int(row["wallet"])
        bank_after = int(row["bank"])

        if payout > 0:
            tx_type = "game_push" if outcome == "push" else "game_win"
            desc = f"Pengembalian {game_name} (Seri)" if outcome == "push" else f"Kemenangan {game_name}"
            _log_econ_tx(
                db, uid, tx_type, payout, wallet_after, bank_after,
                desc, guild_id=gid, timestamp=ts
            )

        win_inc = 1 if outcome == "win" else 0
        loss_inc = 1 if outcome == "loss" else 0
        push_inc = 1 if outcome == "push" else 0
        net_win = max(0, payout - bet) if outcome == "win" else 0

        db.execute(
            """INSERT INTO economy_game_stats
            (user_id, game_name, games_played, wins, losses, pushes, total_wagered, total_won, biggest_win, updated_at)
            VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, game_name) DO UPDATE SET
                games_played = games_played + 1,
                wins = wins + excluded.wins,
                losses = losses + excluded.losses,
                pushes = pushes + excluded.pushes,
                total_wagered = total_wagered + excluded.total_wagered,
                total_won = total_won + excluded.total_won,
                biggest_win = MAX(biggest_win, excluded.biggest_win),
                updated_at = excluded.updated_at""",
            (uid, game_name, win_inc, loss_inc, push_inc, bet, payout, net_win, ts)
        )

    return wallet_after, bank_after


def make_econ_embed(title: str, description: str = None, color=ECON_COLOR_PRIMARY) -> discord.Embed:
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=now_utc()
    )
    if bot.user and bot.user.display_avatar:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    embed.set_footer(text="AFTΞRBOT Economy System")
    return embed


async def send_econ_error(ctx, message: str):
    embed = make_econ_embed(
        "⚠️ TRANSAKSI GAGAL",
        message,
        color=ECON_COLOR_ERROR
    )
    await ctx.send(embed=embed)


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
            ("💎 ECONOMY", [
                "economy", "balance", "daily", "work",
                "deposit", "withdraw", "send", "richest",
                "gamestats", "transactions"
            ]),
            ("🎮 MINI GAMES", [
                "coinflip", "dice", "roulette", "slot", "blackjack"
            ]),
            ("🔐 ECONOMY ADMIN", ["econadmin"]),
            ("📢 PENGUMUMAN UPDATE", ["updatechannel", "announceupdate"]),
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
                            lines.append(
                                f"`!{command.name} {subcommand.name}` — {subcommand.short_doc or 'Subcommand'}"
                            )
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
# VOICE REWARD TASK (ISOLATED FROM VOICE TIME / LEVEL)
# =========================================

@tasks.loop(seconds=30)
async def process_voice_rewards():
    now = now_utc()
    now_iso = now.isoformat()
    today_str = now.astimezone(JAKARTA).strftime("%Y-%m-%d")

    eligible_members: dict[int, int] = {}

    for guild in bot.guilds:
        afk_channel_id = guild.afk_channel.id if guild.afk_channel else None

        for channel in guild.voice_channels:
            if afk_channel_id is not None and channel.id == afk_channel_id:
                continue

            humans = [m for m in channel.members if not m.bot]
            if len(humans) < 2:
                continue

            for member in humans:
                vs = member.voice
                if vs is None:
                    continue
                if vs.deaf or vs.self_deaf:
                    continue
                eligible_members[member.id] = guild.id

    for user_id, guild_id in eligible_members.items():
        async with get_user_lock(user_id):
            uid = str(user_id)
            gid = str(guild_id)
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                row = db.execute(
                    """SELECT accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at
                    FROM economy_voice_rewards WHERE user_id = ?""",
                    (uid,)
                ).fetchone()

                if row is None:
                    accumulated = 0
                    daily_date = today_str
                    daily_earned = 0
                    total_earned = 0
                    delta = 30
                else:
                    accumulated = int(row["accumulated_seconds"])
                    daily_date = row["daily_date"]
                    daily_earned = int(row["daily_earned"])
                    total_earned = int(row["total_earned"])

                    if daily_date != today_str:
                        daily_date = today_str
                        daily_earned = 0

                    last_tick_raw = row["last_tick_at"]
                    if last_tick_raw:
                        last_tick = datetime.fromisoformat(last_tick_raw)
                        raw_delta = int((now - last_tick).total_seconds())
                        if raw_delta < 15:
                            continue
                        delta = 30 if raw_delta > 90 else min(45, raw_delta)
                    else:
                        delta = 30

                if daily_earned >= VOICE_DAILY_CAP:
                    db.execute(
                        """INSERT INTO economy_voice_rewards
                        (user_id, accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            daily_date = excluded.daily_date,
                            daily_earned = excluded.daily_earned,
                            last_tick_at = excluded.last_tick_at,
                            updated_at = excluded.updated_at""",
                        (uid, accumulated, daily_date, daily_earned, total_earned, now_iso, now_iso)
                    )
                    continue

                accumulated += delta
                reward_given = 0

                if accumulated >= VOICE_REWARD_INTERVAL_SECONDS:
                    chunks = accumulated // VOICE_REWARD_INTERVAL_SECONDS
                    accumulated = accumulated % VOICE_REWARD_INTERVAL_SECONDS
                    potential = chunks * VOICE_REWARD_AMOUNT
                    remaining_cap = max(0, VOICE_DAILY_CAP - daily_earned)
                    reward_given = min(potential, remaining_cap)

                if reward_given > 0:
                    daily_earned += reward_given
                    total_earned += reward_given

                    db.execute(
                        """UPDATE economy_accounts
                        SET wallet = wallet + ?, updated_at = ?
                        WHERE user_id = ?""",
                        (reward_given, now_iso, uid)
                    )
                    acc_row = db.execute(
                        "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                        (uid,)
                    ).fetchone()
                    _log_econ_tx(
                        db, uid, "voice_reward", reward_given,
                        int(acc_row["wallet"]), int(acc_row["bank"]),
                        f"Reward aktivitas voice 30 menit ({daily_earned}/{VOICE_DAILY_CAP} hari ini)",
                        guild_id=gid, timestamp=now_iso
                    )

                db.execute(
                    """INSERT INTO economy_voice_rewards
                    (user_id, accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        accumulated_seconds = excluded.accumulated_seconds,
                        daily_date = excluded.daily_date,
                        daily_earned = excluded.daily_earned,
                        total_earned = excluded.total_earned,
                        last_tick_at = excluded.last_tick_at,
                        updated_at = excluded.updated_at""",
                    (uid, accumulated, daily_date, daily_earned, total_earned, now_iso, now_iso)
                )


@process_voice_rewards.before_loop
async def before_process_voice_rewards():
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

    if not process_voice_rewards.is_running():
        process_voice_rewards.start()

    logger.info("================================")
    logger.info(
        "AFTΞRBOT ONLINE | Voice Logger: ACTIVE | "
        "Level System: ACTIVE | Economy: ACTIVE | Auto Moderation: CONFIGURABLE"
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
# ECONOMY COMMANDS
# =========================================

@bot.command(name="economy", aliases=["econ"])
async def economy_menu(ctx):
    """Tampilkan pusat informasi dan panduan AFTH Cash."""
    embed = make_econ_embed(
        "✦ AFTΞRBOT • AFTH CASH ECONOMY",
        (
            f"Sistem ekonomi global berbasis **Discord User ID**.\n"
            f"Saldo **{CURRENCY_NAME}** Anda tersinkronisasi di semua server."
        ),
        color=ECON_COLOR_PRIMARY
    )
    embed.add_field(
        name="💳 Perbankan & Saldo",
        value=(
            "`!balance [@user]` — Cek Wallet, Bank & Total Kekayaan\n"
            "`!deposit <jumlah|all>` — Simpan ke Bank\n"
            "`!withdraw <jumlah|all>` — Tarik ke Wallet\n"
            "`!send @user <jumlah>` — Transfer ke pengguna lain\n"
            "`!transactions` — Riwayat transaksi terakhir\n"
            "`!richest` — Peringkat kekayaan global"
        ),
        inline=False
    )
    embed.add_field(
        name="⚡ Sumber Penghasilan",
        value=(
            f"`!daily` — Bonus harian **{format_cash(DAILY_BASE_REWARD)}** (+streak)\n"
            f"`!work` — Kerja tiap {WORK_COOLDOWN_MINUTES} menit (**{WORK_MIN_REWARD}–{WORK_MAX_REWARD}**)\n"
            f"🎧 **Voice Reward** — **{format_cash(VOICE_REWARD_AMOUNT)}** / 30 menit "
            f"(maks **{format_cash(VOICE_DAILY_CAP)}**/hari, min 2 user manusia, non-AFK & non-deaf)"
        ),
        inline=False
    )
    embed.add_field(
        name="🎮 Mini Games & Peluang Transparan",
        value=(
            "`!coinflip <heads|tails> <taruhan>` • `!dice <1-6> <taruhan>`\n"
            "`!roulette <red|black|green> <taruhan>` • `!slot <taruhan>`\n"
            "`!blackjack <taruhan>` • `!gamestats [@user]`\n"
            "• Taruhan `< 3.000` : **40% Menang** / 60% Kalah\n"
            "• Taruhan `3.000–9.999` : **25% Menang** / 75% Kalah\n"
            "• Taruhan `≥ 10.000` : **5% Menang** / 95% Kalah"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@bot.command(name="balance", aliases=["bal"])
async def balance(ctx, member: discord.User = None):
    """Lihat saldo Wallet, Bank, dan Total Kekayaan."""
    target = member or ctx.author
    if target.bot:
        return await send_econ_error(ctx, "Akun bot tidak memiliki dompet AFTH Cash.")

    acc = get_econ_account(target.id)
    voice_info = get_voice_reward_status(target.id)
    bar = format_progress_bar(voice_info["daily_earned"], VOICE_DAILY_CAP)

    embed = make_econ_embed(
        "◈ AFTH CASH • ACCOUNT STATUS",
        f"Pemilik Akun: **{discord.utils.escape_markdown(target.display_name)}**",
        color=ECON_COLOR_PRIMARY
    )
    embed.set_author(name=target.display_name, icon_url=target.display_avatar.url)
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(acc['wallet'])}**", inline=True)
    embed.add_field(name="🏦 Bank", value=f"**{format_cash(acc['bank'])}**", inline=True)
    embed.add_field(name="💎 Total Kekayaan", value=f"**{format_cash(acc['total'])}**", inline=False)
    embed.add_field(
        name="🎧 Voice Reward Hari Ini",
        value=(
            f"`{bar}` **{format_cash(voice_info['daily_earned'])}** / {format_cash(VOICE_DAILY_CAP)}\n"
            f"Progres sesi aktif: **{voice_info['accumulated_seconds'] // 60}/30 menit**"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@bot.command(name="daily")
async def daily(ctx):
    """Klaim bonus harian AFTH Cash."""
    now = now_utc()
    now_iso = now.isoformat()
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            cd = db.execute(
                "SELECT last_used_at, next_available_at, streak FROM economy_cooldowns WHERE user_id = ? AND command_name = 'daily'",
                (uid,)
            ).fetchone()

            if cd is not None:
                next_at = datetime.fromisoformat(cd["next_available_at"])
                if now < next_at:
                    remaining = int((next_at - now).total_seconds())
                    embed = make_econ_embed(
                        "⏳ DAILY COOLDOWN",
                        (
                            f"Bonus harian sudah diklaim.\n"
                            f"Klaim berikutnya tersedia dalam **{format_time(remaining)}**."
                        ),
                        color=ECON_COLOR_DARK
                    )
                    return await ctx.send(embed=embed)

                last_used = datetime.fromisoformat(cd["last_used_at"])
                streak = int(cd["streak"]) + 1 if (now - last_used) <= timedelta(hours=48) else 1
            else:
                streak = 1

            bonus = min(DAILY_STREAK_MAX_BONUS, max(0, streak - 1) * DAILY_STREAK_BONUS)
            reward = DAILY_BASE_REWARD + bonus
            next_available = (now + timedelta(hours=DAILY_COOLDOWN_HOURS)).isoformat()

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet + ?, updated_at = ?
                WHERE user_id = ?""",
                (reward, now_iso, uid)
            )
            acc_row = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()

            db.execute(
                """INSERT INTO economy_cooldowns
                (user_id, command_name, last_used_at, next_available_at, streak)
                VALUES (?, 'daily', ?, ?, ?)
                ON CONFLICT(user_id, command_name) DO UPDATE SET
                    last_used_at = excluded.last_used_at,
                    next_available_at = excluded.next_available_at,
                    streak = excluded.streak""",
                (uid, now_iso, next_available, streak)
            )

            _log_econ_tx(
                db, uid, "daily", reward,
                int(acc_row["wallet"]), int(acc_row["bank"]),
                f"Daily reward (Streak hari ke-{streak})",
                guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "✦ DAILY REWARD CLAIMED",
        f"Anda menerima **{format_cash(reward)}** ke dalam Wallet.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="🎁 Bonus Dasar", value=format_cash(DAILY_BASE_REWARD), inline=True)
    embed.add_field(name="⚡ Streak Bonus", value=f"+{format_cash(bonus)} (Hari #{streak})", inline=True)
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc_row['wallet']))}**", inline=False)
    await ctx.send(embed=embed)


WORK_JOBS = [
    ("Data Courier", "mengirim paket terenkripsi melintasi Cyber Grid"),
    ("Security Auditor", "menutup celah protokol jaringan server"),
    ("Synth Analyst", "mengkalibrasi node neural untuk AFTΞRNET"),
    ("Grid Technician", "memperbaiki jalur transmisi energi sektor pusat"),
    ("Quantum Broker", "menyelesaikan kliring aset digital berkecepatan tinggi"),
]


@bot.command(name="work")
async def work(ctx):
    """Bekerja untuk mendapatkan AFTH Cash dengan cooldown."""
    now = now_utc()
    now_iso = now.isoformat()
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            cd = db.execute(
                "SELECT next_available_at FROM economy_cooldowns WHERE user_id = ? AND command_name = 'work'",
                (uid,)
            ).fetchone()

            if cd is not None:
                next_at = datetime.fromisoformat(cd["next_available_at"])
                if now < next_at:
                    remaining = int((next_at - now).total_seconds())
                    embed = make_econ_embed(
                        "⏳ WORK COOLDOWN",
                        (
                            f"Sistem kerja sedang cooldown.\n"
                            f"Anda dapat bekerja kembali dalam **{format_time(remaining)}**."
                        ),
                        color=ECON_COLOR_DARK
                    )
                    return await ctx.send(embed=embed)

            job_title, job_desc = SECURE_RNG.choice(WORK_JOBS)
            reward = SECURE_RNG.randint(WORK_MIN_REWARD, WORK_MAX_REWARD)
            next_available = (now + timedelta(minutes=WORK_COOLDOWN_MINUTES)).isoformat()

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet + ?, updated_at = ?
                WHERE user_id = ?""",
                (reward, now_iso, uid)
            )
            acc_row = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()

            db.execute(
                """INSERT INTO economy_cooldowns
                (user_id, command_name, last_used_at, next_available_at, streak)
                VALUES (?, 'work', ?, ?, 0)
                ON CONFLICT(user_id, command_name) DO UPDATE SET
                    last_used_at = excluded.last_used_at,
                    next_available_at = excluded.next_available_at""",
                (uid, now_iso, next_available)
            )

            _log_econ_tx(
                db, uid, "work", reward,
                int(acc_row["wallet"]), int(acc_row["bank"]),
                f"Work: {job_title}", guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "◈ CONTRACT COMPLETED",
        f"Sebagai **{job_title}**, Anda {job_desc} dan memperoleh **{format_cash(reward)}**.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc_row['wallet']))}**", inline=True)
    embed.add_field(name="⏱️ Cooldown", value=f"{WORK_COOLDOWN_MINUTES} menit", inline=True)
    await ctx.send(embed=embed)


@bot.command(name="deposit", aliases=["dep"])
async def deposit(ctx, jumlah: str):
    """Simpan AFTH Cash dari Wallet ke Bank."""
    now_iso = now_utc().isoformat()
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            row = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            wallet = int(row["wallet"])

            try:
                amount = parse_amount(jumlah, wallet)
            except ValueError as err:
                return await send_econ_error(ctx, str(err))

            if amount <= 0 or wallet < amount:
                return await send_econ_error(
                    ctx,
                    f"Saldo Wallet tidak mencukupi. Wallet Anda: **{format_cash(wallet)}**."
                )

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet - ?, bank = bank + ?, updated_at = ?
                WHERE user_id = ? AND wallet >= ?""",
                (amount, amount, now_iso, uid, amount)
            )
            after = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            _log_econ_tx(
                db, uid, "deposit", amount,
                int(after["wallet"]), int(after["bank"]),
                "Setor ke Bank", guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🏦 DEPOSIT BERHASIL",
        f"Berhasil menyimpan **{format_cash(amount)}** ke Bank.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet", value=format_cash(int(after["wallet"])), inline=True)
    embed.add_field(name="🏦 Bank", value=format_cash(int(after["bank"])), inline=True)
    await ctx.send(embed=embed)


@bot.command(name="withdraw", aliases=["wd"])
async def withdraw(ctx, jumlah: str):
    """Tarik AFTH Cash dari Bank ke Wallet."""
    now_iso = now_utc().isoformat()
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            row = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            bank = int(row["bank"])

            try:
                amount = parse_amount(jumlah, bank)
            except ValueError as err:
                return await send_econ_error(ctx, str(err))

            if amount <= 0 or bank < amount:
                return await send_econ_error(
                    ctx,
                    f"Saldo Bank tidak mencukupi. Bank Anda: **{format_cash(bank)}**."
                )

            db.execute(
                """UPDATE economy_accounts
                SET bank = bank - ?, wallet = wallet + ?, updated_at = ?
                WHERE user_id = ? AND bank >= ?""",
                (amount, amount, now_iso, uid, amount)
            )
            after = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            _log_econ_tx(
                db, uid, "withdraw", amount,
                int(after["wallet"]), int(after["bank"]),
                "Penarikan dari Bank", guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "💳 WITHDRAW BERHASIL",
        f"Berhasil menarik **{format_cash(amount)}** ke Wallet.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet", value=format_cash(int(after["wallet"])), inline=True)
    embed.add_field(name="🏦 Bank", value=format_cash(int(after["bank"])), inline=True)
    await ctx.send(embed=embed)


@bot.command(name="send", aliases=["transfer", "pay"])
async def send_money(ctx, member: discord.Member, jumlah: str):
    """Transfer AFTH Cash dari Wallet ke pengguna lain."""
    if member.bot:
        return await send_econ_error(ctx, "Tidak dapat mengirim AFTH Cash ke akun bot.")
    if member.id == ctx.author.id:
        return await send_econ_error(ctx, "Tidak dapat mengirim AFTH Cash ke diri sendiri.")

    try:
        amount = parse_positive_int(jumlah)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    now_iso = now_utc().isoformat()
    sender_id = str(ctx.author.id)
    receiver_id = str(member.id)
    gid = str(ctx.guild.id) if ctx.guild else None

    first_id, second_id = sorted([ctx.author.id, member.id])
    async with get_user_lock(first_id):
        async with get_user_lock(second_id):
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, sender_id, now_iso)
                _ensure_econ_account_tx(db, receiver_id, now_iso)

                cur = db.execute(
                    """UPDATE economy_accounts
                    SET wallet = wallet - ?, updated_at = ?
                    WHERE user_id = ? AND wallet >= ?""",
                    (amount, now_iso, sender_id, amount)
                )
                if cur.rowcount == 0:
                    s_row = db.execute(
                        "SELECT wallet FROM economy_accounts WHERE user_id = ?",
                        (sender_id,)
                    ).fetchone()
                    return await send_econ_error(
                        ctx,
                        f"Saldo Wallet tidak cukup. Wallet Anda: **{format_cash(int(s_row['wallet']))}**."
                    )

                db.execute(
                    """UPDATE economy_accounts
                    SET wallet = wallet + ?, updated_at = ?
                    WHERE user_id = ?""",
                    (amount, now_iso, receiver_id)
                )

                s_after = db.execute(
                    "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                    (sender_id,)
                ).fetchone()
                r_after = db.execute(
                    "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                    (receiver_id,)
                ).fetchone()

                _log_econ_tx(
                    db, sender_id, "send_out", -amount,
                    int(s_after["wallet"]), int(s_after["bank"]),
                    f"Transfer ke {member.display_name}",
                    related_user_id=receiver_id, guild_id=gid, timestamp=now_iso
                )
                _log_econ_tx(
                    db, receiver_id, "send_in", amount,
                    int(r_after["wallet"]), int(r_after["bank"]),
                    f"Transfer dari {ctx.author.display_name}",
                    related_user_id=sender_id, guild_id=gid, timestamp=now_iso
                )

    embed = make_econ_embed(
        "✦ TRANSFER BERHASIL",
        f"**{discord.utils.escape_markdown(ctx.author.display_name)}** mengirim **{format_cash(amount)}** ke **{discord.utils.escape_markdown(member.display_name)}**.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet Pengirim", value=format_cash(int(s_after["wallet"])), inline=True)
    embed.add_field(name="📥 Diterima Oleh", value=member.mention, inline=True)
    await ctx.send(embed=embed)


@bot.command(name="richest", aliases=["rich", "topcash"])
async def richest(ctx):
    """Tampilkan 10 pengguna terkaya secara global."""
    with get_db() as db:
        rows = db.execute(
            """SELECT user_id, wallet, bank, (wallet + bank) AS total
            FROM economy_accounts
            WHERE (wallet + bank) > 0
            ORDER BY total DESC, wallet DESC
            LIMIT 10"""
        ).fetchall()

        author_row = db.execute(
            "SELECT (wallet + bank) AS total FROM economy_accounts WHERE user_id = ?",
            (str(ctx.author.id),)
        ).fetchone()

    if not rows:
        embed = make_econ_embed(
            "💎 GLOBAL RICHEST",
            "Belum ada data kekayaan AFTH Cash.",
            color=ECON_COLOR_PRIMARY
        )
        return await ctx.send(embed=embed)

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for idx, row in enumerate(rows, start=1):
        uid = int(row["user_id"])
        user = bot.get_user(uid) or (ctx.guild.get_member(uid) if ctx.guild else None)
        name = discord.utils.escape_markdown(user.display_name) if user else f"User #{uid}"
        rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
        lines.append(
            f"{rank_icon} **{name}** — **{format_cash(int(row['total']))}**\n"
            f"　└ Wallet: {format_cash(int(row['wallet']))} • Bank: {format_cash(int(row['bank']))}"
        )

    author_total = int(author_row["total"]) if author_row else 0
    embed = make_econ_embed(
        "💎 AFTΞRBOT • GLOBAL RICHEST",
        "\n\n".join(lines),
        color=ECON_COLOR_PRIMARY
    )
    embed.add_field(
        name="◈ Total Kekayaan Anda",
        value=f"**{format_cash(author_total)}**",
        inline=False
    )
    await ctx.send(embed=embed)


@bot.command(name="transactions", aliases=["tx"])
async def transactions(ctx, member: discord.User = None):
    """Lihat 10 riwayat transaksi AFTH Cash terakhir."""
    target = member or ctx.author
    if target.bot:
        return await send_econ_error(ctx, "Akun bot tidak memiliki riwayat transaksi.")

    with get_db() as db:
        rows = db.execute(
            """SELECT tx_type, amount, wallet_after, bank_after, description, created_at
            FROM economy_transactions
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 10""",
            (str(target.id),)
        ).fetchall()

    if not rows:
        embed = make_econ_embed(
            "📜 RIWAYAT TRANSAKSI",
            f"**{discord.utils.escape_markdown(target.display_name)}** belum memiliki riwayat transaksi.",
            color=ECON_COLOR_DARK
        )
        return await ctx.send(embed=embed)

    lines = []
    for r in rows:
        amt = int(r["amount"])
        sign = "+" if amt >= 0 else "-"
        dt_str = format_date(datetime.fromisoformat(r["created_at"]))
        lines.append(
            f"`{sign}{format_cash(abs(amt))}` • {r['description']}\n"
            f"　└ Wallet: {format_cash(int(r['wallet_after']))} • `{dt_str}`"
        )

    embed = make_econ_embed(
        "📜 RIWAYAT TRANSAKSI",
        "\n".join(lines),
        color=ECON_COLOR_PRIMARY
    )
    embed.set_author(name=target.display_name, icon_url=target.display_avatar.url)
    await ctx.send(embed=embed)


@bot.command(name="gamestats")
async def gamestats(ctx, member: discord.User = None):
    """Tampilkan statistik mini games pengguna."""
    target = member or ctx.author
    if target.bot:
        return await send_econ_error(ctx, "Akun bot tidak memiliki statistik permainan.")

    with get_db() as db:
        rows = db.execute(
            """SELECT game_name, games_played, wins, losses, pushes, total_wagered, total_won, biggest_win
            FROM economy_game_stats
            WHERE user_id = ?
            ORDER BY games_played DESC""",
            (str(target.id),)
        ).fetchall()

    if not rows:
        embed = make_econ_embed(
            "🎮 GAME STATISTICS",
            f"**{discord.utils.escape_markdown(target.display_name)}** belum pernah memainkan mini game.",
            color=ECON_COLOR_DARK
        )
        return await ctx.send(embed=embed)

    total_played = sum(int(r["games_played"]) for r in rows)
    total_wins = sum(int(r["wins"]) for r in rows)
    total_losses = sum(int(r["losses"]) for r in rows)
    total_wagered = sum(int(r["total_wagered"]) for r in rows)
    total_won = sum(int(r["total_won"]) for r in rows)
    net = total_won - total_wagered
    winrate = (total_wins / total_played * 100) if total_played > 0 else 0.0

    embed = make_econ_embed(
        "🎮 AFTΞRBOT • GAME STATISTICS",
        f"Pemain: **{discord.utils.escape_markdown(target.display_name)}**",
        color=ECON_COLOR_PRIMARY
    )
    embed.set_author(name=target.display_name, icon_url=target.display_avatar.url)
    embed.add_field(
        name="📊 Ringkasan Global",
        value=(
            f"Main: **{total_played}** • Menang: **{total_wins}** • Kalah: **{total_losses}** ({winrate:.1f}%)\n"
            f"Total Taruhan: **{format_cash(total_wagered)}**\n"
            f"Net Profit: **{'+' if net >= 0 else ''}{format_cash(net)}**"
        ),
        inline=False
    )

    for r in rows:
        g_played = int(r["games_played"])
        g_wins = int(r["wins"])
        g_losses = int(r["losses"])
        g_wr = (g_wins / g_played * 100) if g_played > 0 else 0.0
        embed.add_field(
            name=f"◈ {r['game_name'].title()}",
            value=(
                f"Main: **{g_played}** ({g_wins}W / {g_losses}L • {g_wr:.1f}%)\n"
                f"Taruhan: {format_cash(int(r['total_wagered']))}\n"
                f"Max Profit: {format_cash(int(r['biggest_win']))}"
            ),
            inline=True
        )

    await ctx.send(embed=embed)


# =========================================
# MINI GAMES (WITH TRANSPARENT TIERED ODDS)
# =========================================

def _check_game_spam(user_id: int) -> str | None:
    if user_id in _active_games:
        return "Anda masih memiliki sesi game yang aktif. Selesaikan terlebih dahulu."
    now = now_utc()
    last = _game_cooldowns.get(user_id)
    if last is not None:
        elapsed = (now - last).total_seconds()
        if elapsed < 2.0:
            return f"Tunggu {2.0 - elapsed:.1f} detik sebelum bermain lagi."
    _game_cooldowns[user_id] = now
    return None


@bot.command(name="coinflip", aliases=["cf"])
async def coinflip(ctx, pilihan: str, taruhan: str):
    """Main Coinflip: !coinflip <heads|tails> <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    side_map = {
        "heads": "heads", "head": "heads", "h": "heads", "kepala": "heads",
        "tails": "tails", "tail": "tails", "t": "tails", "ekor": "tails",
    }
    choice = side_map.get(pilihan.strip().casefold())
    if choice is None:
        return await send_econ_error(ctx, "Pilih sisi koin yang valid: `heads` atau `tails`.")

    try:
        bet = parse_positive_int(taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Coinflip", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        landed = choice if is_win else ("tails" if choice == "heads" else "heads")
        payout = bet * 2 if is_win else 0
        outcome = "win" if is_win else "loss"
        wallet_after, _ = atomic_settle_game(ctx.author.id, "coinflip", bet, payout, outcome, gid)

    title = "🪙 COINFLIP • MENANG!" if is_win else "🪙 COINFLIP • KALAH"
    color = ECON_COLOR_ACCENT if is_win else ECON_COLOR_ERROR
    embed = make_econ_embed(
        title,
        (
            f"Pilihan Anda: **{choice.upper()}** | Hasil Koin: **{landed.upper()}**\n"
            f"Taruhan: **{format_cash(bet)}**\n"
            f"{'Hadiah: **+' + format_cash(payout) + '**' if is_win else 'Anda kehilangan taruhan.'}"
        ),
        color=color
    )
    embed.add_field(name="⚖️ Sistem Peluang", value=f"{tier_label}\n`{odds_text}`", inline=True)
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    await ctx.send(embed=embed)


@bot.command(name="dice")
async def dice(ctx, angka: int, taruhan: str):
    """Main Dice: !dice <1-6> <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if angka < 1 or angka > 6:
        return await send_econ_error(ctx, "Tebakan dadu harus antara angka **1** sampai **6**.")

    try:
        bet = parse_positive_int(taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Dice", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        rolled = angka if is_win else SECURE_RNG.choice([n for n in range(1, 7) if n != angka])
        payout = bet * 2 if is_win else 0
        outcome = "win" if is_win else "loss"
        wallet_after, _ = atomic_settle_game(ctx.author.id, "dice", bet, payout, outcome, gid)

    title = "🎲 DICE • TEPAT!" if is_win else "🎲 DICE • MELESET"
    color = ECON_COLOR_ACCENT if is_win else ECON_COLOR_ERROR
    embed = make_econ_embed(
        title,
        (
            f"Tebakan: **{angka}** | Dadu Keluar: **{rolled}**\n"
            f"Taruhan: **{format_cash(bet)}**\n"
            f"{'Hadiah (2x): **+' + format_cash(payout) + '**' if is_win else 'Anda kehilangan taruhan.'}"
        ),
        color=color
    )
    embed.add_field(name="⚖️ Sistem Peluang", value=f"{tier_label}\n`{odds_text}`", inline=True)
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    await ctx.send(embed=embed)


ROULETTE_RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
ROULETTE_BLACK = {n for n in range(1, 37) if n not in ROULETTE_RED}


@bot.command(name="roulette", aliases=["rl"])
async def roulette(ctx, warna: str, taruhan: str):
    """Main Roulette: !roulette <red|black|green> <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    color_map = {
        "red": "red", "merah": "red", "r": "red",
        "black": "black", "hitam": "black", "b": "black",
        "green": "green", "hijau": "green", "g": "green",
    }
    choice = color_map.get(warna.strip().casefold())
    if choice is None:
        return await send_econ_error(ctx, "Pilih warna roulette yang valid: `red`, `black`, atau `green`.")

    try:
        bet = parse_positive_int(taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Roulette", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        if is_win:
            landed_color = choice
        else:
            other_colors = [c for c in ("red", "black", "green") if c != choice]
            landed_color = SECURE_RNG.choice(other_colors)

        if landed_color == "green":
            landed_num = 0
            landed_icon = "🟢"
        elif landed_color == "red":
            landed_num = SECURE_RNG.choice(list(ROULETTE_RED))
            landed_icon = "🔴"
        else:
            landed_num = SECURE_RNG.choice(list(ROULETTE_BLACK))
            landed_icon = "⚫"

        if is_win:
            payout = int(bet * 2.4) if choice == "green" else bet * 2
        else:
            payout = 0

        outcome = "win" if is_win else "loss"
        wallet_after, _ = atomic_settle_game(ctx.author.id, "roulette", bet, payout, outcome, gid)

    title = "🎡 ROULETTE • MENANG!" if is_win else "🎡 ROULETTE • KALAH"
    color = ECON_COLOR_ACCENT if is_win else ECON_COLOR_ERROR
    embed = make_econ_embed(
        title,
        (
            f"Pilihan: **{choice.upper()}** | Hasil Roda: {landed_icon} **{landed_num} ({landed_color.upper()})**\n"
            f"Taruhan: **{format_cash(bet)}**\n"
            f"{'Hadiah: **+' + format_cash(payout) + '**' if is_win else 'Anda kehilangan taruhan.'}"
        ),
        color=color
    )
    embed.add_field(name="⚖️ Sistem Peluang", value=f"{tier_label}\n`{odds_text}`", inline=True)
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    await ctx.send(embed=embed)


SLOT_SYMBOLS = ["🔮", "⚡", "🪙", "🍇", "💎"]


@bot.command(name="slot", aliases=["slots"])
async def slot(ctx, taruhan: str):
    """Main Slot Machine: !slot <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    try:
        bet = parse_positive_int(taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Slot", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        if is_win:
            if SECURE_RNG.random() < 0.15:
                sym = "💎"
                payout = int(bet * 2.4)
            else:
                sym = SECURE_RNG.choice(["🔮", "⚡", "🪙", "🍇"])
                payout = bet * 2
            reels = [sym, sym, sym]
        else:
            while True:
                reels = [SECURE_RNG.choice(SLOT_SYMBOLS) for _ in range(3)]
                if len(set(reels)) >= 2:
                    break
            payout = 0

        outcome = "win" if is_win else "loss"
        wallet_after, _ = atomic_settle_game(ctx.author.id, "slot", bet, payout, outcome, gid)

    title = "🎰 CYBER SLOT • JACKPOT!" if is_win else "🎰 CYBER SLOT • BELUM BERUNTUNG"
    color = ECON_COLOR_ACCENT if is_win else ECON_COLOR_ERROR
    embed = make_econ_embed(
        title,
        (
            f"╔═══════════════╗\n"
            f"║  {reels[0]}  │  {reels[1]}  │  {reels[2]}  ║\n"
            f"╚═══════════════╝\n"
            f"Taruhan: **{format_cash(bet)}**\n"
            f"{'Hadiah: **+' + format_cash(payout) + '**' if is_win else 'Kombinasi belum cocok.'}"
        ),
        color=color
    )
    embed.add_field(name="⚖️ Sistem Peluang", value=f"{tier_label}\n`{odds_text}`", inline=True)
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    await ctx.send(embed=embed)


# --- Blackjack Helpers & Interactive View ---

SUITS = ["♠", "♥", "♦", "♣"]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def bj_card_str(card: tuple[str, str]) -> str:
    return f"`{card[0]}{card[1]}`"


def bj_hand_value(hand: list[tuple[str, str]]) -> int:
    total = 0
    aces = 0
    for rank, _ in hand:
        if rank == "A":
            total += 11
            aces += 1
        elif rank in {"K", "Q", "J"}:
            total += 10
        else:
            total += int(rank)
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total


def bj_build_deck() -> list[tuple[str, str]]:
    deck = [(r, s) for s in SUITS for r in RANKS]
    SECURE_RNG.shuffle(deck)
    return deck


def bj_resolve_dealer_hand(
    dealer_up: tuple[str, str],
    deck: list[tuple[str, str]],
    player_total: int,
    target_win: bool,
) -> tuple[list[tuple[str, str]], str]:
    best_win_hand = None
    best_loss_hand = None
    best_push_hand = None

    for _ in range(120):
        sample_deck = deck[:]
        SECURE_RNG.shuffle(sample_deck)
        hand = [dealer_up, sample_deck.pop()]
        while bj_hand_value(hand) < 17 and sample_deck:
            hand.append(sample_deck.pop())
        d_val = bj_hand_value(hand)

        if d_val > 21 or d_val < player_total:
            best_win_hand = hand
            if target_win:
                break
        elif d_val > player_total:
            best_loss_hand = hand
            if not target_win:
                break
        else:
            best_push_hand = hand

    if target_win:
        chosen = best_win_hand or best_push_hand or best_loss_hand
    else:
        chosen = best_loss_hand or best_push_hand or best_win_hand

    if chosen is None:
        chosen = [dealer_up, deck.pop()]
        while bj_hand_value(chosen) < 17 and deck:
            chosen.append(deck.pop())

    d_val = bj_hand_value(chosen)
    if d_val > 21 or d_val < player_total:
        return chosen, "win"
    if d_val > player_total:
        return chosen, "loss"
    return chosen, "push"


class BlackjackView(discord.ui.View):
    def __init__(
        self,
        author_id: int,
        guild_id: int | None,
        bet: int,
        win_prob: float,
        tier_label: str,
        odds_text: str,
        target_win: bool,
        deck: list[tuple[str, str]],
        player_hand: list[tuple[str, str]],
        dealer_up: tuple[str, str],
    ):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.guild_id = guild_id
        self.bet = bet
        self.win_prob = win_prob
        self.tier_label = tier_label
        self.odds_text = odds_text
        self.target_win = target_win
        self.deck = deck
        self.player_hand = player_hand
        self.dealer_up = dealer_up
        self.finished = False
        self.message: discord.Message | None = None

    def build_playing_embed(self) -> discord.Embed:
        p_val = bj_hand_value(self.player_hand)
        p_cards = " ".join(bj_card_str(c) for c in self.player_hand)
        embed = make_econ_embed(
            "🃏 BLACKJACK • IN PROGRESS",
            (
                f"Taruhan: **{format_cash(self.bet)}**\n"
                f"Mode Dek: **House-Weighted** (`{self.tier_label}` • `{self.odds_text}`)"
            ),
            color=ECON_COLOR_PRIMARY
        )
        embed.add_field(name=f"🎴 Kartu Anda ({p_val})", value=p_cards, inline=False)
        embed.add_field(name="🎩 Kartu Dealer", value=f"{bj_card_str(self.dealer_up)} `??`", inline=False)
        return embed

    async def finalize(self, interaction: discord.Interaction | None, dealer_hand: list[tuple[str, str]], outcome: str, reason: str):
        if self.finished:
            return
        self.finished = True
        for item in self.children:
            item.disabled = True

        try:
            async with get_user_lock(self.author_id):
                if outcome == "win":
                    payout = self.bet * 2
                    title = "🃏 BLACKJACK • MENANG!"
                    color = ECON_COLOR_ACCENT
                elif outcome == "push":
                    payout = self.bet
                    title = "🃏 BLACKJACK • SERI (PUSH)"
                    color = ECON_COLOR_DARK
                else:
                    payout = 0
                    title = "🃏 BLACKJACK • KALAH"
                    color = ECON_COLOR_ERROR

                wallet_after, _ = atomic_settle_game(
                    self.author_id, "blackjack", self.bet, payout, outcome, self.guild_id
                )
        finally:
            _active_games.discard(self.author_id)

        p_val = bj_hand_value(self.player_hand)
        d_val = bj_hand_value(dealer_hand)
        p_cards = " ".join(bj_card_str(c) for c in self.player_hand)
        d_cards = " ".join(bj_card_str(c) for c in dealer_hand)

        payout_line = (
            f"Hadiah: **+{format_cash(payout)}**" if outcome == "win"
            else (f"Taruhan dikembalikan: **{format_cash(payout)}**" if outcome == "push" else "Anda kehilangan taruhan.")
        )

        embed = make_econ_embed(
            title,
            f"{reason}\nTaruhan: **{format_cash(self.bet)}** • {payout_line}",
            color=color
        )
        embed.add_field(name=f"🎴 Kartu Anda ({p_val})", value=p_cards, inline=True)
        embed.add_field(name=f"🎩 Kartu Dealer ({d_val})", value=d_cards, inline=True)
        embed.add_field(
            name="⚖️ Sistem Peluang (House-Weighted)",
            value=f"{self.tier_label} (`{self.odds_text}`)",
            inline=False
        )
        embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=False)

        if interaction is not None:
            await interaction.response.edit_message(embed=embed, view=self)
        elif self.message is not None:
            await self.message.edit(embed=embed, view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Ini bukan sesi Blackjack milik Anda.",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary, emoji="🃏")
    async def hit_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            return
        self.player_hand.append(self.deck.pop())
        p_val = bj_hand_value(self.player_hand)
        if p_val > 21:
            dealer_hand = [self.dealer_up, self.deck.pop()]
            await self.finalize(interaction, dealer_hand, "loss", f"Bust! Total kartu Anda **{p_val}** (> 21).")
        elif p_val == 21:
            dealer_hand, outcome = bj_resolve_dealer_hand(self.dealer_up, self.deck, p_val, self.target_win)
            await self.finalize(interaction, dealer_hand, outcome, "Anda mencapai **21**!")
        else:
            await interaction.response.edit_message(embed=self.build_playing_embed(), view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary, emoji="✋")
    async def stand_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.finished:
            return
        p_val = bj_hand_value(self.player_hand)
        dealer_hand, outcome = bj_resolve_dealer_hand(self.dealer_up, self.deck, p_val, self.target_win)
        d_val = bj_hand_value(dealer_hand)
        if outcome == "win":
            reason = "Dealer bust!" if d_val > 21 else f"Anda unggul **{p_val}** vs **{d_val}**."
        elif outcome == "push":
            reason = f"Skor seri **{p_val}** vs **{d_val}**."
        else:
            reason = f"Dealer unggul **{d_val}** vs **{p_val}**."
        await self.finalize(interaction, dealer_hand, outcome, reason)

    async def on_timeout(self):
        if self.finished:
            return
        p_val = bj_hand_value(self.player_hand)
        dealer_hand, outcome = bj_resolve_dealer_hand(self.dealer_up, self.deck, p_val, self.target_win)
        await self.finalize(None, dealer_hand, outcome, "Waktu habis — otomatis **Stand**.")


@bot.command(name="blackjack", aliases=["bj"])
async def blackjack(ctx, taruhan: str):
    """Main Blackjack (Hit/Stand): !blackjack <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    try:
        bet = parse_positive_int(taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        if ctx.author.id in _active_games:
            return await send_econ_error(ctx, "Anda masih memiliki sesi game yang aktif.")
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Blackjack", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)
        _active_games.add(ctx.author.id)

    try:
        target_win = SECURE_RNG.random() < win_prob
        deck = bj_build_deck()
        player_hand = [deck.pop(), deck.pop()]
        if not target_win and bj_hand_value(player_hand) == 21:
            deck.insert(0, player_hand.pop())
            player_hand.append(deck.pop())

        dealer_up = deck.pop()

        view = BlackjackView(
            author_id=ctx.author.id,
            guild_id=gid,
            bet=bet,
            win_prob=win_prob,
            tier_label=tier_label,
            odds_text=odds_text,
            target_win=target_win,
            deck=deck,
            player_hand=player_hand,
            dealer_up=dealer_up,
        )

        if bj_hand_value(player_hand) == 21:
            dealer_hand, outcome = bj_resolve_dealer_hand(dealer_up, deck, 21, target_win)
            msg = await ctx.send(embed=view.build_playing_embed())
            view.message = msg
            await view.finalize(None, dealer_hand, outcome, "Natural **21**!")
            return

        msg = await ctx.send(embed=view.build_playing_embed(), view=view)
        view.message = msg
    except Exception:
        _active_games.discard(ctx.author.id)
        raise


# =========================================
# ADMIN ECONOMY COMMANDS
# =========================================

@bot.group(name="econadmin", invoke_without_command=True)
@is_admin_or_owner()
async def econadmin(ctx):
    """Panel admin ekonomi AFTH Cash."""
    embed = make_econ_embed(
        "🔐 ECONOMY ADMIN CONSOLE",
        (
            "Perintah manajemen saldo AFTH Cash (khusus Administrator & Owner):\n\n"
            "`!econadmin addmoney @user <jumlah>`\n"
            "`!econadmin removemoney @user <jumlah>`\n"
            "`!econadmin setbalance @user <jumlah>`"
        ),
        color=ECON_COLOR_DARK
    )
    await ctx.send(embed=embed)


@econadmin.command(name="addmoney")
@is_admin_or_owner()
async def econadmin_addmoney(ctx, member: discord.Member, jumlah: str):
    """Tambahkan AFTH Cash ke Wallet pengguna."""
    if member.bot:
        return await send_econ_error(ctx, "Tidak dapat mengubah saldo akun bot.")

    try:
        amount = parse_positive_int(jumlah)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    now_iso = now_utc().isoformat()
    uid = str(member.id)
    admin_id = str(ctx.author.id)
    gid = str(ctx.guild.id)

    async with get_user_lock(member.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            before = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_before, b_before = int(before["wallet"]), int(before["bank"])

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet + ?, updated_at = ?
                WHERE user_id = ?""",
                (amount, now_iso, uid)
            )
            after = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_after, b_after = int(after["wallet"]), int(after["bank"])

            _log_econ_tx(
                db, uid, "admin_add", amount, w_after, b_after,
                f"Admin addmoney oleh {ctx.author.display_name} ({admin_id})",
                related_user_id=admin_id, guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🔐 ADMIN • ADD MONEY",
        f"Admin {ctx.author.mention} menambahkan **{format_cash(amount)}** ke {member.mention}.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="📊 Sebelum",
        value=f"Wallet: {format_cash(w_before)}\nBank: {format_cash(b_before)}",
        inline=True
    )
    embed.add_field(
        name="📈 Sesudah",
        value=f"Wallet: **{format_cash(w_after)}**\nBank: {format_cash(b_after)}",
        inline=True
    )
    await ctx.send(embed=embed)


@econadmin.command(name="removemoney")
@is_admin_or_owner()
async def econadmin_removemoney(ctx, member: discord.Member, jumlah: str):
    """Kurangi AFTH Cash dari Wallet pengguna."""
    if member.bot:
        return await send_econ_error(ctx, "Tidak dapat mengubah saldo akun bot.")

    try:
        amount = parse_positive_int(jumlah)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    now_iso = now_utc().isoformat()
    uid = str(member.id)
    admin_id = str(ctx.author.id)
    gid = str(ctx.guild.id)

    async with get_user_lock(member.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            before = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_before, b_before = int(before["wallet"]), int(before["bank"])

            if w_before < amount:
                return await send_econ_error(
                    ctx,
                    f"Saldo Wallet {member.mention} hanya **{format_cash(w_before)}** (tidak bisa negatif)."
                )

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet - ?, updated_at = ?
                WHERE user_id = ? AND wallet >= ?""",
                (amount, now_iso, uid, amount)
            )
            after = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_after, b_after = int(after["wallet"]), int(after["bank"])

            _log_econ_tx(
                db, uid, "admin_remove", -amount, w_after, b_after,
                f"Admin removemoney oleh {ctx.author.display_name} ({admin_id})",
                related_user_id=admin_id, guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🔐 ADMIN • REMOVE MONEY",
        f"Admin {ctx.author.mention} mengurangi **{format_cash(amount)}** dari {member.mention}.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="📊 Sebelum",
        value=f"Wallet: {format_cash(w_before)}\nBank: {format_cash(b_before)}",
        inline=True
    )
    embed.add_field(
        name="📈 Sesudah",
        value=f"Wallet: **{format_cash(w_after)}**\nBank: {format_cash(b_after)}",
        inline=True
    )
    await ctx.send(embed=embed)


@econadmin.command(name="setbalance")
@is_admin_or_owner()
async def econadmin_setbalance(ctx, member: discord.Member, jumlah: str):
    """Atur saldo Wallet pengguna secara langsung."""
    if member.bot:
        return await send_econ_error(ctx, "Tidak dapat mengubah saldo akun bot.")

    try:
        target_wallet = parse_non_negative_int(jumlah)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    now_iso = now_utc().isoformat()
    uid = str(member.id)
    admin_id = str(ctx.author.id)
    gid = str(ctx.guild.id)

    async with get_user_lock(member.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            before = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_before, b_before = int(before["wallet"]), int(before["bank"])
            delta = target_wallet - w_before

            db.execute(
                """UPDATE economy_accounts
                SET wallet = ?, updated_at = ?
                WHERE user_id = ?""",
                (target_wallet, now_iso, uid)
            )
            after = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            w_after, b_after = int(after["wallet"]), int(after["bank"])

            _log_econ_tx(
                db, uid, "admin_set", delta, w_after, b_after,
                f"Admin setbalance ({w_before} -> {w_after}) oleh {ctx.author.display_name} ({admin_id})",
                related_user_id=admin_id, guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🔐 ADMIN • SET BALANCE",
        f"Admin {ctx.author.mention} mengatur Wallet {member.mention} menjadi **{format_cash(w_after)}**.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="📊 Sebelum",
        value=f"Wallet: {format_cash(w_before)}\nBank: {format_cash(b_before)}",
        inline=True
    )
    embed.add_field(
        name="📈 Sesudah",
        value=f"Wallet: **{format_cash(w_after)}**\nBank: {format_cash(b_after)}",
        inline=True
    )
    await ctx.send(embed=embed)


# =========================================
# UPDATE ANNOUNCEMENT SYSTEM
# =========================================

def build_update_embed(title: str, body: str, author: discord.User = None) -> discord.Embed:
    embed = make_econ_embed(
        f"📢 {title}",
        body,
        color=ECON_COLOR_ACCENT
    )
    if author is not None:
        embed.set_author(name=f"Update oleh {author.display_name}", icon_url=author.display_avatar.url)
    embed.set_footer(text="AFTΞRBOT • UPDATE ANNOUNCEMENT")
    return embed


@bot.group(name="updatechannel", aliases=["upchan"], invoke_without_command=True)
@is_admin_or_owner()
async def updatechannel(ctx):
    """Lihat status channel pengumuman update server."""
    setting = get_update_channel_setting(ctx.guild.id)
    if setting and setting["enabled"] and setting["channel_id"]:
        ch = ctx.guild.get_channel(int(setting["channel_id"]))
        ch_text = ch.mention if ch else f"`#{setting['channel_id']}` (tidak ditemukan)"
        status_text = f"🟢 AKTIF di {ch_text}"
    else:
        status_text = "🔴 NONAKTIF / belum diatur"

    embed = make_econ_embed(
        "📢 PENGATURAN CHANNEL UPDATE",
        (
            f"Status: **{status_text}**\n\n"
            "`!updatechannel set [#channel]` — atur channel pengumuman\n"
            "`!updatechannel off` — nonaktifkan pengumuman update\n"
            "`!updatechannel test` — kirim tes pengumuman ke channel\n"
            "`!announceupdate <Judul | Isi>` — kirim update ke semua server (Owner)"
        ),
        color=ECON_COLOR_PRIMARY
    )
    await ctx.send(embed=embed)


@updatechannel.command(name="set")
@is_admin_or_owner()
async def updatechannel_set(ctx, channel: discord.TextChannel = None):
    """Atur channel tujuan pengumuman update AFTΞRBOT."""
    target = channel or ctx.channel
    me = ctx.guild.me
    if me is None or not target.permissions_for(me).send_messages or not target.permissions_for(me).embed_links:
        return await send_econ_error(
            ctx,
            f"Bot tidak memiliki izin **Send Messages** / **Embed Links** di {target.mention}."
        )

    set_update_channel(ctx.guild.id, target.id, enabled=True)
    embed = make_econ_embed(
        "📢 CHANNEL UPDATE DIATUR",
        f"Pengumuman update AFTΞRBOT akan dikirim ke {target.mention}.",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


@updatechannel.command(name="off")
@is_admin_or_owner()
async def updatechannel_off(ctx):
    """Nonaktifkan pengumuman update di server ini."""
    setting = get_update_channel_setting(ctx.guild.id)
    ch_id = setting["channel_id"] if setting else None
    set_update_channel(ctx.guild.id, ch_id, enabled=False)

    embed = make_econ_embed(
        "🔴 PENGUMUMAN UPDATE NONAKTIF",
        "Server ini tidak akan menerima broadcast pengumuman update.",
        color=ECON_COLOR_DARK
    )
    await ctx.send(embed=embed)


@updatechannel.command(name="test")
@is_admin_or_owner()
async def updatechannel_test(ctx):
    """Kirim tes pengumuman update ke channel yang diatur."""
    setting = get_update_channel_setting(ctx.guild.id)
    if not setting or not setting["enabled"] or not setting["channel_id"]:
        return await send_econ_error(
            ctx,
            "Channel update belum diatur atau nonaktif. Gunakan `!updatechannel set #channel` terlebih dahulu."
        )

    target = ctx.guild.get_channel(int(setting["channel_id"]))
    if target is None:
        return await send_econ_error(
            ctx,
            "Channel update yang tersimpan tidak ditemukan. Silakan atur ulang dengan `!updatechannel set #channel`."
        )

    test_embed = build_update_embed(
        "AFTΞRBOT • SYSTEM UPDATE TEST",
        "Ini adalah pesan uji coba pengumuman update di channel yang telah dikonfigurasi.",
        author=ctx.author
    )
    try:
        await target.send(embed=test_embed)
    except discord.HTTPException as err:
        return await send_econ_error(ctx, f"Gagal mengirim ke {target.mention}: `{err}`")

    confirm = make_econ_embed(
        "✅ TES PENGUMUMAN TERKIRIM",
        f"Pesan uji coba berhasil dikirim ke {target.mention}.",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=confirm)


@bot.command(name="announceupdate", aliases=["broadcastupdate"])
@is_developer()
async def announceupdate(ctx, *, pesan: str):
    """Kirim pengumuman update ke semua channel update yang aktif (Owner-only)."""
    if "|" in pesan:
        raw_title, raw_body = pesan.split("|", 1)
        title = raw_title.strip() or "AFTΞRBOT SYSTEM UPDATE"
        body = raw_body.strip()
    else:
        title = "AFTΞRBOT SYSTEM UPDATE"
        body = pesan.strip()

    if not body:
        return await send_econ_error(ctx, "Isi pengumuman tidak boleh kosong.")

    rows = get_all_enabled_update_channels()
    if not rows:
        return await send_econ_error(
            ctx,
            "Belum ada server yang mengatur channel pengumuman update (`!updatechannel set #channel`)."
        )

    embed = build_update_embed(title, body, author=ctx.author)
    sent_count = 0
    failed_count = 0

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None:
            failed_count += 1
            continue
        channel = guild.get_channel(int(row["channel_id"]))
        if channel is None:
            failed_count += 1
            continue
        try:
            await channel.send(embed=embed)
            sent_count += 1
        except discord.HTTPException as err:
            logger.warning("Failed update announcement in guild %s: %s", guild.id, err)
            failed_count += 1

    summary = make_econ_embed(
        "📢 BROADCAST UPDATE SELESAI",
        (
            f"Terkirim ke **{sent_count}** server"
            + (f" • Gagal: **{failed_count}**" if failed_count else "")
        ),
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=summary)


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
        name="📢 Update Broadcast",
        value=(
            "`!updatechannel set [#channel]` — atur channel update\n"
            "`!announceupdate <Judul | Isi>` — kirim update ke semua server"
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


@updatechannel.error
@updatechannel_set.error
@updatechannel_off.error
@updatechannel_test.error
async def updatechannel_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return await send_econ_error(
            ctx,
            "🔒 Hanya Administrator server atau Owner bot yang dapat mengatur channel update."
        )
    if isinstance(error, commands.BadArgument):
        return await send_econ_error(
            ctx,
            "Channel tidak valid. Gunakan format `!updatechannel set #channel`."
        )
    logger.exception("UpdateChannel command error: %s", error)
    await send_econ_error(ctx, "Terjadi kesalahan saat mengatur channel update.")


@announceupdate.error
async def announceupdate_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return await developer_denied(ctx)
    if isinstance(error, commands.MissingRequiredArgument):
        return await send_econ_error(
            ctx,
            "Gunakan format `!announceupdate <Judul | Isi pengumuman>` atau `!announceupdate <Isi pengumuman>`."
        )
    logger.exception("AnnounceUpdate command error: %s", error)
    await send_econ_error(ctx, "Terjadi kesalahan saat mengirim pengumuman update.")


@econadmin.error
@econadmin_addmoney.error
@econadmin_removemoney.error
@econadmin_setbalance.error
async def econadmin_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return await send_econ_error(
            ctx,
            "🔒 Akses ditolak. Perintah ini hanya untuk Administrator server atau Owner bot."
        )

    if isinstance(error, commands.MissingRequiredArgument):
        return await send_econ_error(
            ctx,
            "Format perintah belum lengkap. Ketik `!econadmin` untuk melihat panduan."
        )

    if isinstance(error, commands.BadArgument):
        return await send_econ_error(
            ctx,
            "Format input tidak valid. Pastikan mention `@user` dan jumlah angka benar."
        )

    logger.exception("EconAdmin command error: %s", error)
    await send_econ_error(ctx, "Terjadi kesalahan saat menjalankan perintah admin economy.")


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
            "modstats", "strikes", "modhistory", "resetstrike",
            "announceupdate"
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
    print("Economy   : OK (AFTH Cash Global)")
    print("Moderation: OK")
    print("AutoDetect: CONFIGURABLE")
    print("Developer : OWNER ID ONLY")
    print("================================")

    bot.run(TOKEN)
