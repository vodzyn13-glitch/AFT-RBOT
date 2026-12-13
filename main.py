import os
import io
import math
import json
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
# ΛΞTHERBØT CONFIGURATION
# =========================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
DB_PATH = os.getenv("DB_PATH", "aetherbot.db")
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
CURRENCY_NAME = "AETH Cash"
CURRENCY_SYMBOL = "AETH"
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

# Shop Constants (Configurable defaults)
SHOP_DURATIONS = (1, 3, 7, 30)

SHOP_ITEMS = {
    "custom_role": {
        "name": "Custom Role",
        "emoji": "👑",
        "description": "Role eksklusif pribadi dengan nama kustom di server ini.",
        "input_label": "Nama Role (maks 50 karakter)",
        "input_placeholder": "Contoh: Cyber Phantom",
        "requires_input": True,
    },
    "role_color": {
        "name": "Role Color",
        "emoji": "🎨",
        "description": "Role warna hex kustom (#RRGGBB) untuk tampilan nama Anda.",
        "input_label": "Kode Warna Hex (#RRGGBB)",
        "input_placeholder": "Contoh: #7C3AED",
        "requires_input": True,
    },
    "private_voice": {
        "name": "Private Voice Channel",
        "emoji": "🔊",
        "description": "Voice channel pribadi khusus Anda & Admin server.",
        "input_label": "Nama Voice Channel (maks 50 karakter)",
        "input_placeholder": "Contoh: VIP Lounge",
        "requires_input": True,
    },
    "private_text": {
        "name": "Private Text Channel",
        "emoji": "💬",
        "description": "Text channel pribadi khusus Anda & Admin server.",
        "input_label": "Nama Text Channel (maks 50 karakter)",
        "input_placeholder": "Contoh: cyber-vault",
        "requires_input": True,
    },
    "custom_nickname": {
        "name": "Custom Nickname",
        "emoji": "🪪",
        "description": "Ubah nickname Anda di server ini selama masa aktif.",
        "input_label": "Nickname Baru (maks 32 karakter)",
        "input_placeholder": "Contoh: ⚡ CyberAce",
        "requires_input": True,
    },
    "voice_booster": {
        "name": "Voice Cash Booster 2x",
        "emoji": "⚡",
        "description": "Pendapatan Voice Reward jadi 2x lipat (200 AETH / 30 menit).",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
    },
    "profile_title": {
        "name": "Custom Profile Title",
        "emoji": "🏷️",
        "description": "Pasang gelar/status custom yang tampil di kartu !profile.",
        "input_label": "Gelar Profile (maks 40 karakter)",
        "input_placeholder": "Contoh: Sultan AETH",
        "requires_input": True,
    },
    "lucky_charm": {
        "name": "Lucky Charm (+5% Game)",
        "emoji": "🍀",
        "description": "Tambah +5% peluang menang di semua mini games selama aktif.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
    },
    "vip_role": {
        "name": "Role VIP / Priority",
        "emoji": "🎟️",
        "description": "Dapatkan Role VIP eksklusif server selama masa aktif.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
    },
}

DEFAULT_SHOP_PRICES = {
    "custom_role": {1: 5000, 3: 12500, 7: 25000, 30: 75000},
    "role_color": {1: 2500, 3: 6500, 7: 13000, 30: 40000},
    "private_voice": {1: 15000, 3: 37500, 7: 75000, 30: 225000},
    "private_text": {1: 10000, 3: 25000, 7: 50000, 30: 150000},
    "custom_nickname": {1: 2000, 3: 5000, 7: 10000, 30: 30000},
    "voice_booster": {1: 3000, 3: 7500, 7: 15000, 30: 45000},
    "profile_title": {1: 1500, 3: 4000, 7: 8000, 30: 25000},
    "lucky_charm": {1: 4000, 3: 10000, 7: 20000, 30: 60000},
    "vip_role": {1: 6000, 3: 15000, 7: 30000, 30: 90000},
}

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
logger = logging.getLogger("aetherbot")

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

        # Shop tables
        db.execute("""CREATE TABLE IF NOT EXISTS shop_prices (
            guild_id TEXT NOT NULL,
            item_key TEXT NOT NULL,
            duration_days INTEGER NOT NULL,
            price INTEGER NOT NULL CHECK (price >= 0),
            updated_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, item_key, duration_days)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS shop_item_settings (
            guild_id TEXT NOT NULL,
            item_key TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, item_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS shop_purchases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            item_key TEXT NOT NULL,
            resource_id TEXT,
            previous_value TEXT,
            custom_value TEXT,
            expires_at TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE INDEX IF NOT EXISTS idx_shop_active_exp
            ON shop_purchases (active, expires_at)""")

        # Level Rewards tables
        db.execute("""CREATE TABLE IF NOT EXISTS level_role_rewards (
            guild_id TEXT NOT NULL,
            level INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, level)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS level_cash_claims (
            user_id TEXT NOT NULL,
            level INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            claimed_at TEXT NOT NULL,
            PRIMARY KEY (user_id, level)
        )""")

        # Daily Quests table
        db.execute("""CREATE TABLE IF NOT EXISTS daily_quests (
            user_id TEXT NOT NULL,
            quest_date TEXT NOT NULL,
            quest_key TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            target INTEGER NOT NULL,
            reward INTEGER NOT NULL,
            claimed INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, quest_date, quest_key)
        )""")

        # Ticket System tables
        db.execute("""CREATE TABLE IF NOT EXISTS ticket_configs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            label TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT 'Klik tombol di bawah untuk membuka ticket.',
            category_id TEXT,
            handler_user_ids TEXT NOT NULL DEFAULT '',
            handler_role_ids TEXT NOT NULL DEFAULT '',
            welcome_note TEXT NOT NULL DEFAULT 'Silakan jelaskan pesanan atau keperluan Anda. Petugas terkait akan segera merespons.',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(guild_id, label)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            config_id INTEGER NOT NULL,
            channel_id TEXT NOT NULL,
            opener_id TEXT NOT NULL,
            claimed_by TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            closed_at TEXT,
            closed_by TEXT
        )""")

        db.execute("""CREATE INDEX IF NOT EXISTS idx_tickets_guild_status
            ON tickets (guild_id, status, opener_id)""")

        # Safe migration for ticket order form
        try:
            db.execute("ALTER TABLE ticket_configs ADD COLUMN form_enabled INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        # Giveaway tables
        db.execute("""CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT,
            host_id TEXT NOT NULL,
            prize TEXT NOT NULL,
            winner_count INTEGER NOT NULL DEFAULT 1,
            ends_at TEXT NOT NULL,
            ended INTEGER NOT NULL DEFAULT 0,
            winner_ids TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS giveaway_entries (
            giveaway_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            joined_at TEXT NOT NULL,
            PRIMARY KEY (giveaway_id, user_id)
        )""")

        # Temp Voice tables
        db.execute("""CREATE TABLE IF NOT EXISTS tempvoice_settings (
            guild_id TEXT PRIMARY KEY,
            lobby_channel_id TEXT,
            category_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS tempvoice_channels (
            channel_id TEXT PRIMARY KEY,
            guild_id TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")

        # Self-Role Panel tables
        db.execute("""CREATE TABLE IF NOT EXISTS role_panels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS role_panel_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            label TEXT NOT NULL,
            UNIQUE(panel_id, role_id)
        )""")

        # Ticket transcript & testimonial settings + reviewed flag
        try:
            db.execute("ALTER TABLE tickets ADD COLUMN reviewed INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        db.execute("""CREATE TABLE IF NOT EXISTS ticket_guild_settings (
            guild_id TEXT PRIMARY KEY,
            transcript_channel_id TEXT,
            testimonial_channel_id TEXT,
            updated_at TEXT NOT NULL
        )""")

        # AFK System table
        db.execute("""CREATE TABLE IF NOT EXISTS afk_users (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT 'AFK',
            since TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        )""")

        # Live Server Stats table
        db.execute("""CREATE TABLE IF NOT EXISTS server_stats_settings (
            guild_id TEXT PRIMARY KEY,
            category_id TEXT,
            members_channel_id TEXT,
            online_channel_id TEXT,
            voice_channel_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )""")

        # Suggestion Box tables
        db.execute("""CREATE TABLE IF NOT EXISTS suggestion_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT,
            author_id TEXT NOT NULL,
            content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS suggestion_votes (
            suggestion_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            vote INTEGER NOT NULL,
            PRIMARY KEY (suggestion_id, user_id)
        )""")

        # Birthday System tables
        db.execute("""CREATE TABLE IF NOT EXISTS birthday_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            reward_cash INTEGER NOT NULL DEFAULT 500,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS birthdays (
            user_id TEXT PRIMARY KEY,
            day INTEGER NOT NULL,
            month INTEGER NOT NULL,
            last_celebrated_year INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS birthday_guild_logs (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            year INTEGER NOT NULL,
            PRIMARY KEY (guild_id, user_id, year)
        )""")

        # Poll System tables
        db.execute("""CREATE TABLE IF NOT EXISTS polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT,
            author_id TEXT NOT NULL,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            closed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS poll_votes (
            poll_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            option_idx INTEGER NOT NULL,
            PRIMARY KEY (poll_id, user_id)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS shop_guild_settings (
            guild_id TEXT PRIMARY KEY,
            vip_role_id TEXT,
            updated_at TEXT NOT NULL
        )""")

        # Channel Style Backups table
        db.execute("""CREATE TABLE IF NOT EXISTS channel_style_backups (
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            old_name TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, channel_id)
        )""")

        # Cash Drop tables
        db.execute("""CREATE TABLE IF NOT EXISTS cash_drops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            sender_id TEXT NOT NULL,
            total_amount INTEGER NOT NULL,
            max_claims INTEGER NOT NULL,
            claimed_count INTEGER NOT NULL DEFAULT 0,
            remaining_amount INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS cash_drop_claims (
            drop_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            amount INTEGER NOT NULL,
            claimed_at TEXT NOT NULL,
            PRIMARY KEY (drop_id, user_id)
        )""")

        # Marriage / Couple table
        db.execute("""CREATE TABLE IF NOT EXISTS marriages (
            user_id TEXT PRIMARY KEY,
            partner_id TEXT NOT NULL,
            married_at TEXT NOT NULL,
            ring_key TEXT NOT NULL DEFAULT 'silver'
        )""")

        # Server Blacklist table
        db.execute("""CREATE TABLE IF NOT EXISTS blacklisted_servers (
            guild_id TEXT PRIMARY KEY,
            guild_name TEXT,
            reason TEXT NOT NULL DEFAULT 'Melanggar ketentuan penggunaan ΛΞTHERBØT',
            blacklisted_by TEXT NOT NULL,
            blacklisted_at TEXT NOT NULL
        )""")

        # Global Bot Settings (Maintenance Mode, etc.)
        db.execute("""CREATE TABLE IF NOT EXISTS bot_global_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")
        try:
            db.execute("ALTER TABLE marriages ADD COLUMN ring_key TEXT NOT NULL DEFAULT 'silver'")
        except sqlite3.OperationalError:
            pass

        # RPG, Weapon, Item & Pet tables
        db.execute("""CREATE TABLE IF NOT EXISTS rpg_profiles (
            user_id TEXT PRIMARY KEY,
            rpg_level INTEGER NOT NULL DEFAULT 1,
            xp INTEGER NOT NULL DEFAULT 0,
            equipped_weapon TEXT,
            equipped_armor TEXT,
            equipped_pet TEXT,
            wins INTEGER NOT NULL DEFAULT 0,
            losses INTEGER NOT NULL DEFAULT 0,
            monsters_slain INTEGER NOT NULL DEFAULT 0,
            last_battle_at TEXT,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS rpg_inventory (
            user_id TEXT NOT NULL,
            item_key TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (user_id, item_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS rpg_pets (
            user_id TEXT NOT NULL,
            pet_key TEXT NOT NULL,
            pet_name TEXT NOT NULL,
            pet_level INTEGER NOT NULL DEFAULT 1,
            pet_xp INTEGER NOT NULL DEFAULT 0,
            hunger INTEGER NOT NULL DEFAULT 100,
            PRIMARY KEY (user_id, pet_key)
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
    await ctx.send("🔒 Akses ditolak. Perintah ini khusus Developer ΛΞTHERBØT.")


# =========================================
# SERVER BLACKLIST SYSTEM (OWNER ONLY)
# =========================================

_BLACKLISTED_GUILDS_CACHE: dict[int, dict] = {}
_BLACKLIST_WARN_COOLDOWN: dict[int, float] = {}
_MAINTENANCE_MODE_CACHE: bool = False
_MAINTENANCE_WARN_COOLDOWN: dict[int, float] = {}


def is_maintenance_mode() -> bool:
    return _MAINTENANCE_MODE_CACHE


def set_maintenance_mode(enabled: bool):
    global _MAINTENANCE_MODE_CACHE
    _MAINTENANCE_MODE_CACHE = bool(enabled)
    with get_db_immediate() as db:
        db.execute(
            "INSERT INTO bot_global_settings (key, value) VALUES ('maintenance_mode', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("1" if enabled else "0",)
        )


def make_maintenance_embed() -> discord.Embed:
    embed = discord.Embed(
        title="🛠️ ΛΞTHERBØT • MAINTENANCE MODE",
        description=(
            "Bot sedang dalam **Mode Pemeliharaan (Maintenance)** oleh Developer.\n"
            "Sementara waktu hanya Developer yang dapat mengakses perintah dan interaksi."
        ),
        color=discord.Color.from_rgb(235, 165, 50)
    )
    embed.set_footer(text=f"ΛΞTHERBØT System • @{OWNER_USERNAME}")
    return embed


def load_blacklisted_guilds_cache():
    global _BLACKLISTED_GUILDS_CACHE
    try:
        with get_db() as db:
            rows = db.execute("SELECT guild_id, guild_name, reason, blacklisted_by, blacklisted_at FROM blacklisted_servers").fetchall()
        _BLACKLISTED_GUILDS_CACHE = {
            int(r["guild_id"]): {
                "guild_id": str(r["guild_id"]),
                "guild_name": r["guild_name"] or "Unknown Server",
                "reason": r["reason"] or "Melanggar ketentuan penggunaan ΛΞTHERBØT",
                "blacklisted_by": r["blacklisted_by"],
                "blacklisted_at": r["blacklisted_at"],
            }
            for r in rows if str(r["guild_id"]).isdigit()
        }
        m_row = None
        with get_db() as db:
            m_row = db.execute("SELECT value FROM bot_global_settings WHERE key = 'maintenance_mode'").fetchone()
        global _MAINTENANCE_MODE_CACHE
        _MAINTENANCE_MODE_CACHE = bool(m_row and str(m_row["value"]) == "1")
    except Exception:
        _BLACKLISTED_GUILDS_CACHE = {}


def is_server_blacklisted(guild_id) -> bool:
    if guild_id is None:
        return False
    try:
        gid = int(guild_id)
    except (TypeError, ValueError):
        return False
    return gid in _BLACKLISTED_GUILDS_CACHE


def get_server_blacklist_info(guild_id) -> dict | None:
    if guild_id is None:
        return None
    try:
        gid = int(guild_id)
    except (TypeError, ValueError):
        return None
    return _BLACKLISTED_GUILDS_CACHE.get(gid)


def make_blacklist_warning_embed(info: dict | None = None) -> discord.Embed:
    reason = (info or {}).get("reason") or "Melanggar ketentuan penggunaan ΛΞTHERBØT."
    embed = discord.Embed(
        title="🚫 AKSES DITOLAK • SERVER DIBLACKLIST",
        description=(
            "Server ini telah masuk ke dalam **Daftar Blacklist Sistem ΛΞTHERBØT**.\n"
            "Seluruh perintah, tombol interaksi, sistem level, voice reward, dan fitur otomatis **dihentikan & diblokir** di server ini.\n\n"
            f"**Alasan:** {reason}"
        ),
        color=discord.Color.from_rgb(200, 35, 65)
    )
    embed.set_footer(text=f"ΛΞTHERBØT Security System • Hubungi Developer (@{OWNER_USERNAME}) jika diperlukan")
    return embed


def _install_ui_blacklist_guard():
    if not getattr(discord.ui.View._scheduled_task, "_aetherbot_bl_wrapped", False):
        _orig_view_task = discord.ui.View._scheduled_task

        async def _guarded_view_task(self, item, interaction: discord.Interaction):
            if interaction.guild_id and is_server_blacklisted(interaction.guild_id):
                info = get_server_blacklist_info(interaction.guild_id)
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(embed=make_blacklist_warning_embed(info), ephemeral=True)
                except discord.HTTPException:
                    pass
                return
            if is_maintenance_mode() and interaction.user.id != int(OWNER_USER_ID):
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(embed=make_maintenance_embed(), ephemeral=True)
                except discord.HTTPException:
                    pass
                return
            return await _orig_view_task(self, item, interaction)

        _guarded_view_task._aetherbot_bl_wrapped = True
        discord.ui.View._scheduled_task = _guarded_view_task

    if not getattr(discord.ui.Modal._scheduled_task, "_aetherbot_bl_wrapped", False):
        _orig_modal_task = discord.ui.Modal._scheduled_task

        async def _guarded_modal_task(self, interaction: discord.Interaction):
            if interaction.guild_id and is_server_blacklisted(interaction.guild_id):
                info = get_server_blacklist_info(interaction.guild_id)
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(embed=make_blacklist_warning_embed(info), ephemeral=True)
                except discord.HTTPException:
                    pass
                return
            if is_maintenance_mode() and interaction.user.id != int(OWNER_USER_ID):
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(embed=make_maintenance_embed(), ephemeral=True)
                except discord.HTTPException:
                    pass
                return
            return await _orig_modal_task(self, interaction)

        _guarded_modal_task._aetherbot_bl_wrapped = True
        discord.ui.Modal._scheduled_task = _guarded_modal_task


_install_ui_blacklist_guard()


# =========================================
# ECONOMY CORE & SECURITY
# =========================================

_user_econ_locks: dict[int, asyncio.Lock] = {}
_active_games: set[int] = set()
_game_cooldowns: dict[int, datetime] = {}
_active_shop_purchases: set[tuple[int, int]] = set()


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


def resolve_bet_amount(user_id: int, raw: str) -> int:
    if raw is None:
        raise ValueError("Masukkan jumlah taruhan (contoh: `100`, `1k`, atau `all`).")
    s = raw.strip().casefold()
    if s in {"all", "max", "semua"}:
        with get_db() as db:
            _ensure_econ_account_tx(db, str(user_id), now_utc().isoformat())
            row = db.execute("SELECT wallet FROM economy_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
            wallet = int(row["wallet"]) if row else 0
        if wallet < MIN_BET:
            raise ValueError(f"Saldo wallet tidak mencukupi untuk taruhan minimal ({format_cash(MIN_BET)}).")
        return wallet
    if s in {"half", "setengah", "50%"}:
        with get_db() as db:
            _ensure_econ_account_tx(db, str(user_id), now_utc().isoformat())
            row = db.execute("SELECT wallet FROM economy_accounts WHERE user_id = ?", (str(user_id),)).fetchone()
            wallet = int(row["wallet"]) if row else 0
        half = wallet // 2
        if half < MIN_BET:
            raise ValueError(f"Setengah saldo wallet kurang dari taruhan minimal ({format_cash(MIN_BET)}).")
        return half
    if s.endswith("k") and len(s) > 1:
        num_part = s[:-1].replace(",", ".")
        try:
            val = int(float(num_part) * 1000)
            if val > 0:
                return val
        except ValueError:
            pass
    if s.endswith("m") and len(s) > 1:
        num_part = s[:-1].replace(",", ".")
        try:
            val = int(float(num_part) * 1_000_000)
            if val > 0:
                return val
        except ValueError:
            pass
    return parse_positive_int(raw)


def parse_non_negative_int(raw: str) -> int:
    token = raw.strip().replace(".", "").replace(",", "")
    if not token.isdigit():
        raise ValueError("Jumlah harus berupa angka bulat non-negatif (0 atau lebih).")
    return int(token)


def _has_active_perk(guild_id: int | None, user_id: int | None, item_key: str) -> bool:
    if not guild_id or not user_id:
        return False
    row = get_active_shop_item(guild_id, user_id, item_key)
    if not row:
        return False
    try:
        return datetime.fromisoformat(row["expires_at"]) > now_utc()
    except Exception:
        return False


def get_bet_tier_info(bet: int, user_id: int = None, guild_id: int = None) -> tuple[float, str, str]:
    if bet < 3000:
        prob, tier, desc = 0.40, "Tier 1 (< 3.000)", "40% Menang • 60% Kalah"
    elif bet < 10000:
        prob, tier, desc = 0.25, "Tier 2 (3.000 - 9.999)", "25% Menang • 75% Kalah"
    else:
        prob, tier, desc = 0.05, "Tier 3 (≥ 10.000)", "5% Menang • 95% Kalah"

    if _has_active_perk(guild_id, user_id, "lucky_charm"):
        prob = min(0.95, prob + 0.05)
        desc = f"{desc} (+5% 🍀 Lucky Charm)"
    if user_id is not None:
        _m_ring = _get_marriage_ring(user_id)
        if _m_ring and _m_ring.get("game_win_pct", 0) > 0:
            _gpct = int(_m_ring["game_win_pct"])
            prob = min(0.95, prob + (_gpct / 100.0))
            desc = f"{desc} (+{_gpct}% {_m_ring['emoji']} Ring)"
    return prob, tier, desc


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
        _increment_daily_quest_tx(db, uid, "play_games", 1, today_jakarta_str(), ts)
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
    embed.set_footer(text="ΛΞTHERBØT Economy System")
    return embed


async def send_econ_error(ctx, message: str):
    embed = make_econ_embed(
        "⚠️ TRANSAKSI GAGAL",
        message,
        color=ECON_COLOR_ERROR
    )
    await ctx.send(embed=embed)


# =========================================
# SHOP HELPERS & EXPIRATION ENGINE
# =========================================

def get_shop_price(guild_id: int, item_key: str, duration_days: int) -> int:
    with get_db() as db:
        row = db.execute(
            "SELECT price FROM shop_prices WHERE guild_id = ? AND item_key = ? AND duration_days = ?",
            (str(guild_id), item_key, int(duration_days))
        ).fetchone()
    if row is not None:
        return int(row["price"])
    return int(DEFAULT_SHOP_PRICES[item_key][int(duration_days)])


def set_shop_price(guild_id: int, item_key: str, duration_days: int, price: int):
    ts = now_utc().isoformat()
    with get_db() as db:
        db.execute(
            """INSERT INTO shop_prices (guild_id, item_key, duration_days, price, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, item_key, duration_days) DO UPDATE SET
                price = excluded.price,
                updated_at = excluded.updated_at""",
            (str(guild_id), item_key, int(duration_days), int(price), ts)
        )


def is_shop_item_enabled(guild_id: int, item_key: str) -> bool:
    with get_db() as db:
        row = db.execute(
            "SELECT enabled FROM shop_item_settings WHERE guild_id = ? AND item_key = ?",
            (str(guild_id), item_key)
        ).fetchone()
    return bool(row["enabled"]) if row is not None else True


def set_shop_item_enabled(guild_id: int, item_key: str, enabled: bool):
    ts = now_utc().isoformat()
    with get_db() as db:
        db.execute(
            """INSERT INTO shop_item_settings (guild_id, item_key, enabled, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, item_key) DO UPDATE SET
                enabled = excluded.enabled,
                updated_at = excluded.updated_at""",
            (str(guild_id), item_key, int(enabled), ts)
        )


def reset_shop_prices(guild_id: int):
    with get_db() as db:
        db.execute("DELETE FROM shop_prices WHERE guild_id = ?", (str(guild_id),))


def get_active_shop_item(guild_id: int, user_id: int, item_key: str):
    with get_db() as db:
        return db.execute(
            """SELECT * FROM shop_purchases
            WHERE guild_id = ? AND user_id = ? AND item_key = ? AND active = 1
            ORDER BY id DESC LIMIT 1""",
            (str(guild_id), str(user_id), item_key)
        ).fetchone()


def get_user_active_inventory(guild_id: int, user_id: int):
    with get_db() as db:
        return db.execute(
            """SELECT * FROM shop_purchases
            WHERE guild_id = ? AND user_id = ? AND active = 1
            ORDER BY expires_at ASC""",
            (str(guild_id), str(user_id))
        ).fetchall()


def parse_hex_color(raw: str) -> discord.Color:
    cleaned = raw.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError("Format warna hex tidak valid. Gunakan format `#RRGGBB`, contoh: `#7C3AED`.")
    return discord.Color(int(cleaned, 16))


def sanitize_channel_name(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\-\_\s]", "", raw).strip().lower()
    cleaned = re.sub(r"\s+", "-", cleaned)
    return cleaned[:50] or "private-room"


def _build_private_overwrites(guild: discord.Guild, member: discord.Member, is_voice: bool) -> dict:
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(
            view_channel=False,
            connect=False if is_voice else None,
            send_messages=False if not is_voice else None,
        ),
        member: discord.PermissionOverwrite(
            view_channel=True,
            connect=True if is_voice else None,
            speak=True if is_voice else None,
            stream=True if is_voice else None,
            send_messages=True if not is_voice else None,
            read_message_history=True if not is_voice else None,
            attach_files=True if not is_voice else None,
        ),
    }
    if guild.me:
        overwrites[guild.me] = discord.PermissionOverwrite(
            view_channel=True,
            manage_channels=True,
            connect=True if is_voice else None,
            send_messages=True if not is_voice else None,
        )
    for role in guild.roles:
        if role.permissions.administrator:
            overwrites[role] = discord.PermissionOverwrite(
                view_channel=True,
                connect=True if is_voice else None,
                send_messages=True if not is_voice else None,
            )
    return overwrites


async def _cleanup_expired_discord_resource(guild: discord.Guild, row) -> None:
    item_key = row["item_key"]
    resource_id = row["resource_id"]
    user_id = int(row["user_id"])
    previous_value = row["previous_value"]

    try:
        if item_key in {"custom_role", "role_color"} and resource_id:
            role = guild.get_role(int(resource_id))
            if role is not None:
                await role.delete(reason="ΛΞTHERBØT Shop: Masa aktif item habis")

        elif item_key in {"private_voice", "private_text"} and resource_id:
            ch = guild.get_channel(int(resource_id))
            if ch is not None:
                await ch.delete(reason="ΛΞTHERBØT Shop: Masa aktif channel habis")

        elif item_key == "custom_nickname":
            member = guild.get_member(user_id)
            if member is not None:
                restore_nick = previous_value if previous_value not in (None, "") else None
                if member.nick != restore_nick:
                    await member.edit(nick=restore_nick, reason="ΛΞTHERBØT Shop: Masa aktif nickname habis")

        elif item_key == "vip_role" and resource_id:
            member = guild.get_member(user_id)
            role = guild.get_role(int(resource_id))
            if member is not None and role is not None and role in member.roles:
                await member.remove_roles(role, reason="ΛΞTHERBØT Shop: Masa aktif VIP habis")
    except (discord.Forbidden, discord.NotFound, discord.HTTPException) as err:
        logger.warning(
            "Shop expiry cleanup partial/failed (guild=%s, purchase_id=%s, item=%s): %s",
            guild.id, row["id"], item_key, err
        )


async def execute_shop_purchase(
    guild: discord.Guild,
    member: discord.Member,
    item_key: str,
    duration_days: int,
    custom_input: str = None,
) -> tuple[bool, str, dict | None]:
    """
    Eksekusi pembelian / perpanjangan item shop secara aman dan atomik.
    Saldo hanya dipotong setelah aksi Discord berhasil; jika pencatatan gagal,
    aksi Discord dan saldo akan di-rollback otomatis.
    """
    if item_key not in SHOP_ITEMS:
        return False, "Item shop tidak valid.", None
    if duration_days not in SHOP_DURATIONS:
        return False, "Durasi tidak valid. Pilih 1, 3, 7, atau 30 hari.", None
    if not is_shop_item_enabled(guild.id, item_key):
        return False, f"Item **{SHOP_ITEMS[item_key]['name']}** sedang dinonaktifkan oleh Admin.", None

    lock_key = (guild.id, member.id)
    if lock_key in _active_shop_purchases:
        return False, "Pembelian Anda sebelumnya masih diproses. Tunggu sebentar.", None

    _active_shop_purchases.add(lock_key)
    try:
        async with get_user_lock(member.id):
            price = get_shop_price(guild.id, item_key, duration_days)
            acc = get_econ_account(member.id)
            if acc["wallet"] < price:
                return False, (
                    f"Saldo Wallet tidak cukup.\n"
                    f"Harga: **{format_cash(price)}** • Wallet Anda: **{format_cash(acc['wallet'])}**"
                ), None

            now = now_utc()
            now_iso = now.isoformat()
            existing = get_active_shop_item(guild.id, member.id, item_key)
            existing_valid = False
            existing_resource_obj = None

            if existing is not None:
                exp_dt = datetime.fromisoformat(existing["expires_at"])
                if exp_dt > now:
                    if item_key in {"custom_role", "role_color"} and existing["resource_id"]:
                        existing_resource_obj = guild.get_role(int(existing["resource_id"]))
                        existing_valid = existing_resource_obj is not None
                    elif item_key in {"private_voice", "private_text"} and existing["resource_id"]:
                        existing_resource_obj = guild.get_channel(int(existing["resource_id"]))
                        existing_valid = existing_resource_obj is not None
                    elif item_key in {"custom_nickname", "voice_booster", "profile_title", "lucky_charm"}:
                        existing_valid = True
                    elif item_key == "vip_role" and existing["resource_id"]:
                        existing_resource_obj = guild.get_role(int(existing["resource_id"]))
                        existing_valid = existing_resource_obj is not None

            created_resource = None  # Untuk rollback jika DB gagal
            resource_id = existing["resource_id"] if existing_valid else None
            previous_value = existing["previous_value"] if existing_valid else None
            final_custom_value = (custom_input or "").strip()

            # Validasi input & eksekusi aksi Discord
            me = guild.me
            if me is None:
                return False, "Bot tidak dapat mengakses data server.", None

            if item_key == "custom_role":
                if not me.guild_permissions.manage_roles:
                    return False, "Bot tidak memiliki izin **Manage Roles** di server ini.", None
                if not existing_valid:
                    role_name = (final_custom_value or f"VIP • {member.display_name}")[:50]
                    final_custom_value = role_name
                    try:
                        role = await guild.create_role(
                            name=role_name,
                            permissions=discord.Permissions.none(),
                            color=ECON_COLOR_ACCENT,
                            hoist=False,
                            mentionable=False,
                            reason=f"ΛΞTHERBØT Shop: Custom Role oleh {member}"
                        )
                        created_resource = role
                        await member.add_roles(role, reason="ΛΞTHERBØT Shop: Custom Role")
                        resource_id = str(role.id)
                    except (discord.Forbidden, discord.HTTPException) as err:
                        if created_resource is not None:
                            try:
                                await created_resource.delete()
                            except discord.HTTPException:
                                pass
                        return False, f"Gagal membuat Custom Role: `{err}`", None
                else:
                    if final_custom_value and existing_resource_obj is not None:
                        role_name = final_custom_value[:50]
                        final_custom_value = role_name
                        try:
                            await existing_resource_obj.edit(name=role_name, reason="ΛΞTHERBØT Shop: Update Custom Role")
                        except (discord.Forbidden, discord.HTTPException):
                            pass
                    else:
                        final_custom_value = existing["custom_value"]

            elif item_key == "role_color":
                if not me.guild_permissions.manage_roles:
                    return False, "Bot tidak memiliki izin **Manage Roles** di server ini.", None
                try:
                    color_obj = parse_hex_color(final_custom_value or "#7C3AED")
                except ValueError as err:
                    return False, str(err), None
                final_custom_value = f"#{color_obj.value:06X}"

                if not existing_valid:
                    try:
                        role = await guild.create_role(
                            name=f"🎨 {member.display_name[:35]}",
                            permissions=discord.Permissions.none(),
                            color=color_obj,
                            hoist=False,
                            mentionable=False,
                            reason=f"ΛΞTHERBØT Shop: Role Color oleh {member}"
                        )
                        created_resource = role
                        await member.add_roles(role, reason="ΛΞTHERBØT Shop: Role Color")
                        resource_id = str(role.id)
                    except (discord.Forbidden, discord.HTTPException) as err:
                        if created_resource is not None:
                            try:
                                await created_resource.delete()
                            except discord.HTTPException:
                                pass
                        return False, f"Gagal membuat Role Color: `{err}`", None
                else:
                    try:
                        await existing_resource_obj.edit(color=color_obj, reason="ΛΞTHERBØT Shop: Update Role Color")
                    except (discord.Forbidden, discord.HTTPException) as err:
                        return False, f"Gagal memperbarui Role Color: `{err}`", None

            elif item_key == "private_voice":
                if not me.guild_permissions.manage_channels:
                    return False, "Bot tidak memiliki izin **Manage Channels** di server ini.", None
                if not existing_valid:
                    ch_name = (final_custom_value or f"🔒 {member.display_name[:30]}")[:50]
                    final_custom_value = ch_name
                    overwrites = _build_private_overwrites(guild, member, is_voice=True)
                    try:
                        channel = await guild.create_voice_channel(
                            name=ch_name,
                            overwrites=overwrites,
                            reason=f"ΛΞTHERBØT Shop: Private Voice oleh {member}"
                        )
                        created_resource = channel
                        resource_id = str(channel.id)
                    except (discord.Forbidden, discord.HTTPException) as err:
                        return False, f"Gagal membuat Private Voice Channel: `{err}`", None
                else:
                    if final_custom_value and existing_resource_obj is not None:
                        final_custom_value = final_custom_value[:50]
                        try:
                            await existing_resource_obj.edit(name=final_custom_value, reason="ΛΞTHERBØT Shop: Rename Private Voice")
                        except (discord.Forbidden, discord.HTTPException):
                            pass
                    else:
                        final_custom_value = existing["custom_value"]

            elif item_key == "private_text":
                if not me.guild_permissions.manage_channels:
                    return False, "Bot tidak memiliki izin **Manage Channels** di server ini.", None
                if not existing_valid:
                    ch_name = sanitize_channel_name(final_custom_value or f"private-{member.name}")
                    final_custom_value = ch_name
                    overwrites = _build_private_overwrites(guild, member, is_voice=False)
                    try:
                        channel = await guild.create_text_channel(
                            name=ch_name,
                            overwrites=overwrites,
                            reason=f"ΛΞTHERBØT Shop: Private Text oleh {member}"
                        )
                        created_resource = channel
                        resource_id = str(channel.id)
                    except (discord.Forbidden, discord.HTTPException) as err:
                        return False, f"Gagal membuat Private Text Channel: `{err}`", None
                else:
                    if final_custom_value and existing_resource_obj is not None:
                        ch_name = sanitize_channel_name(final_custom_value)
                        final_custom_value = ch_name
                        try:
                            await existing_resource_obj.edit(name=ch_name, reason="ΛΞTHERBØT Shop: Rename Private Text")
                        except (discord.Forbidden, discord.HTTPException):
                            pass
                    else:
                        final_custom_value = existing["custom_value"]

            elif item_key == "custom_nickname":
                if not me.guild_permissions.manage_nicknames:
                    return False, "Bot tidak memiliki izin **Manage Nicknames** di server ini.", None
                if member.id == guild.owner_id:
                    return False, "Bot tidak dapat mengubah nickname Owner server (batasan izin Discord).", None
                if member.top_role >= me.top_role:
                    return False, "Posisi role Anda lebih tinggi/setara dengan role bot sehingga nickname tidak dapat diubah.", None

                new_nick = (final_custom_value or member.display_name)[:32]
                if not new_nick:
                    return False, "Nickname baru tidak boleh kosong.", None
                final_custom_value = new_nick

                if not existing_valid:
                    previous_value = member.nick or ""
                try:
                    await member.edit(nick=new_nick, reason=f"ΛΞTHERBØT Shop: Custom Nickname ({duration_days} hari)")
                except (discord.Forbidden, discord.HTTPException) as err:
                    return False, f"Gagal mengubah nickname: `{err}`", None

            elif item_key == "voice_booster":
                final_custom_value = "2x Voice Reward"

            elif item_key == "lucky_charm":
                final_custom_value = "+5% Win Rate"

            elif item_key == "profile_title":
                title_val = (final_custom_value or (existing["custom_value"] if existing_valid else "")).strip()[:40]
                if not title_val:
                    return False, "Masukkan gelar/title profile Anda (maks 40 karakter).", None
                final_custom_value = title_val

            elif item_key == "vip_role":
                if not me.guild_permissions.manage_roles:
                    return False, "Bot tidak memiliki izin **Manage Roles** di server ini.", None
                with get_db() as db:
                    s_cfg = db.execute(
                        "SELECT vip_role_id FROM shop_guild_settings WHERE guild_id = ?",
                        (str(guild.id),)
                    ).fetchone()
                vip_rid = s_cfg["vip_role_id"] if s_cfg else None
                if not vip_rid:
                    return False, "Role VIP belum diatur oleh Admin server (`!shopadmin setvip @Role`).", None
                vip_role_obj = guild.get_role(int(vip_rid))
                if vip_role_obj is None:
                    return False, "Role VIP yang diatur Admin sudah tidak ditemukan di server.", None
                if vip_role_obj >= me.top_role:
                    return False, "Posisi role bot harus berada **di atas** Role VIP agar dapat memberikannya.", None
                if vip_role_obj not in member.roles:
                    try:
                        await member.add_roles(vip_role_obj, reason=f"ΛΞTHERBØT Shop: Role VIP ({duration_days} hari)")
                    except (discord.Forbidden, discord.HTTPException) as err:
                        return False, f"Gagal memberikan Role VIP: `{err}`", None
                resource_id = str(vip_role_obj.id)
                final_custom_value = vip_role_obj.name

            # Potong saldo & simpan ke SQLite secara atomik
            uid = str(member.id)
            gid = str(guild.id)
            base_time = datetime.fromisoformat(existing["expires_at"]) if existing_valid else now
            new_expires_at = base_time + timedelta(days=duration_days)
            new_expires_iso = new_expires_at.isoformat()

            try:
                with get_db_immediate() as db:
                    _ensure_econ_account_tx(db, uid, now_iso)
                    cur = db.execute(
                        """UPDATE economy_accounts
                        SET wallet = wallet - ?, updated_at = ?
                        WHERE user_id = ? AND wallet >= ?""",
                        (price, now_iso, uid, price)
                    )
                    if cur.rowcount == 0:
                        raise ValueError("Saldo Wallet tidak mencukupi saat konfirmasi akhir.")

                    after_acc = db.execute(
                        "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                        (uid,)
                    ).fetchone()
                    w_after = int(after_acc["wallet"])
                    b_after = int(after_acc["bank"])

                    action_label = "Perpanjang" if existing_valid else "Beli"
                    _log_econ_tx(
                        db, uid, "shop_purchase", -price, w_after, b_after,
                        f"{action_label} {SHOP_ITEMS[item_key]['name']} ({duration_days} hari)",
                        guild_id=gid, timestamp=now_iso
                    )

                    if existing_valid:
                        db.execute(
                            """UPDATE shop_purchases
                            SET custom_value = ?, expires_at = ?, updated_at = ?
                            WHERE id = ?""",
                            (final_custom_value, new_expires_iso, now_iso, existing["id"])
                        )
                    else:
                        # Nonaktifkan sisa record lama jika resource sudah hilang manual
                        db.execute(
                            """UPDATE shop_purchases SET active = 0, updated_at = ?
                            WHERE guild_id = ? AND user_id = ? AND item_key = ? AND active = 1""",
                            (now_iso, gid, uid, item_key)
                        )
                        db.execute(
                            """INSERT INTO shop_purchases
                            (guild_id, user_id, item_key, resource_id, previous_value, custom_value, expires_at, active, created_at, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                            (gid, uid, item_key, resource_id, previous_value, final_custom_value, new_expires_iso, now_iso, now_iso)
                        )
            except Exception as db_err:
                # Rollback resource Discord yang baru dibuat agar tidak ada item gratis atau saldo hilang
                if created_resource is not None:
                    try:
                        await created_resource.delete(reason="ΛΞTHERBØT Shop: Rollback kegagalan transaksi")
                    except discord.HTTPException:
                        pass
                return False, f"Transaksi dibatalkan secara aman: `{db_err}`", None

            return True, "", {
                "item_name": SHOP_ITEMS[item_key]["name"],
                "emoji": SHOP_ITEMS[item_key]["emoji"],
                "duration_days": duration_days,
                "price": price,
                "wallet_after": w_after,
                "expires_at": new_expires_at,
                "extended": existing_valid,
                "custom_value": final_custom_value,
                "resource_id": resource_id,
            }
    finally:
        _active_shop_purchases.discard(lock_key)


# =========================================
# SHOP DISCORD UI (CATALOG, MODAL, CONFIRM)
# =========================================

class ShopConfirmView(discord.ui.View):
    def __init__(
        self,
        author_id: int,
        guild_id: int,
        item_key: str,
        duration_days: int,
        custom_input: str | None,
    ):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.guild_id = guild_id
        self.item_key = item_key
        self.duration_days = duration_days
        self.custom_input = custom_input
        self.done = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Ini bukan konfirmasi pembelian milik Anda.",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Konfirmasi & Bayar", style=discord.ButtonStyle.success, emoji="✅")
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            return
        self.done = True
        for child in self.children:
            child.disabled = True
        await interaction.response.defer()

        ok, err_msg, info = await execute_shop_purchase(
            interaction.guild,
            interaction.user,
            self.item_key,
            self.duration_days,
            self.custom_input,
        )
        if not ok:
            embed = make_econ_embed("⚠️ PEMBELIAN GAGAL", err_msg, color=ECON_COLOR_ERROR)
            await interaction.edit_original_response(embed=embed, view=self)
            return

        status_label = "DIPERPANJANG" if info["extended"] else "BERHASIL DIBELI"
        embed = make_econ_embed(
            f"{info['emoji']} {info['item_name'].upper()} • {status_label}",
            (
                f"Terima kasih **{discord.utils.escape_markdown(interaction.user.display_name)}**!\n"
                f"Item aktif hingga **{format_date(info['expires_at'])}**."
            ),
            color=ECON_COLOR_ACCENT
        )
        embed.add_field(name="⏱️ Durasi", value=f"**+{info['duration_days']} hari**", inline=True)
        embed.add_field(name="💸 Total Bayar", value=f"**{format_cash(info['price'])}**", inline=True)
        embed.add_field(name="💳 Wallet Tersisa", value=f"**{format_cash(info['wallet_after'])}**", inline=False)
        if info["custom_value"]:
            embed.add_field(name="🏷️ Konfigurasi", value=f"`{info['custom_value']}`", inline=False)
        await interaction.edit_original_response(embed=embed, view=self)

    @discord.ui.button(label="Batal", style=discord.ButtonStyle.danger, emoji="✖️")
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.done:
            return
        self.done = True
        for child in self.children:
            child.disabled = True
        embed = make_econ_embed(
            "✖️ PEMBELIAN DIBATALKAN",
            "Transaksi dibatalkan. Saldo Wallet Anda tidak dipotong.",
            color=ECON_COLOR_DARK
        )
        await interaction.response.edit_message(embed=embed, view=self)


def build_confirm_embed(guild: discord.Guild, member: discord.Member, item_key: str, duration_days: int, custom_input: str | None) -> discord.Embed:
    item = SHOP_ITEMS[item_key]
    price = get_shop_price(guild.id, item_key, duration_days)
    acc = get_econ_account(member.id)
    existing = get_active_shop_item(guild.id, member.id, item_key)
    is_extend = False
    if existing is not None and datetime.fromisoformat(existing["expires_at"]) > now_utc():
        is_extend = True

    mode_text = "Perpanjangan Masa Aktif" if is_extend else "Pembelian Baru"
    embed = make_econ_embed(
        "🛒 KONFIRMASI PEMBELIAN SHOP",
        f"Periksa detail pesanan Anda sebelum membayar.",
        color=ECON_COLOR_PRIMARY
    )
    embed.add_field(name="📦 Item", value=f"{item['emoji']} **{item['name']}**", inline=True)
    embed.add_field(name="⏱️ Durasi", value=f"**{duration_days} hari** ({mode_text})", inline=True)
    embed.add_field(name="💰 Harga", value=f"**{format_cash(price)}**", inline=True)
    embed.add_field(name="💳 Wallet Anda", value=f"**{format_cash(acc['wallet'])}**", inline=True)
    if custom_input:
        embed.add_field(name="🏷️ Input Kustom", value=f"`{custom_input}`", inline=True)
    return embed


class ShopInputModal(discord.ui.Modal):
    def __init__(self, author_id: int, guild_id: int, item_key: str, duration_days: int):
        item = SHOP_ITEMS[item_key]
        super().__init__(title=f"{item['name']} ({duration_days} Hari)")
        self.author_id = author_id
        self.guild_id = guild_id
        self.item_key = item_key
        self.duration_days = duration_days

        self.value_input = discord.ui.TextInput(
            label=item["input_label"],
            placeholder=item["input_placeholder"],
            required=True,
            max_length=50,
        )
        self.add_item(self.value_input)

    async def on_submit(self, interaction: discord.Interaction):
        val = self.value_input.value.strip()
        if self.item_key == "role_color":
            try:
                parse_hex_color(val)
            except ValueError as err:
                return await interaction.response.send_message(f"⚠️ {err}", ephemeral=True)

        confirm_embed = build_confirm_embed(
            interaction.guild, interaction.user, self.item_key, self.duration_days, val
        )
        confirm_view = ShopConfirmView(
            self.author_id, self.guild_id, self.item_key, self.duration_days, val
        )
        await interaction.response.send_message(embed=confirm_embed, view=confirm_view, ephemeral=True)


class ShopCatalogView(discord.ui.View):
    def __init__(self, author_id: int, guild_id: int):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.guild_id = guild_id
        self.selected_item = "custom_role"
        self.selected_duration = 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Buka katalog Anda sendiri dengan mengetik `!shop`.",
                ephemeral=True
            )
            return False
        return True

    @discord.ui.select(
        placeholder="1. Pilih Item Shop...",
        options=[
            discord.SelectOption(
                label=meta["name"],
                value=key,
                emoji=meta["emoji"],
                description=meta["description"][:80]
            )
            for key, meta in SHOP_ITEMS.items()
        ]
    )
    async def select_item(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.selected_item = select.values[0]
        await interaction.response.defer()

    @discord.ui.select(
        placeholder="2. Pilih Masa Aktif...",
        options=[
            discord.SelectOption(label="1 Hari", value="1", emoji="⏱️"),
            discord.SelectOption(label="3 Hari", value="3", emoji="⏱️"),
            discord.SelectOption(label="7 Hari", value="7", emoji="⏱️"),
            discord.SelectOption(label="30 Hari", value="30", emoji="⏱️"),
        ]
    )
    async def select_duration(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.selected_duration = int(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(label="Beli / Perpanjang", style=discord.ButtonStyle.primary, emoji="🛒")
    async def buy_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_shop_item_enabled(self.guild_id, self.selected_item):
            return await interaction.response.send_message(
                f"⚠️ Item **{SHOP_ITEMS[self.selected_item]['name']}** sedang dinonaktifkan oleh Admin.",
                ephemeral=True
            )
        if not SHOP_ITEMS[self.selected_item].get("requires_input", True):
            confirm_embed = build_confirm_embed(
                interaction.guild, interaction.user, self.selected_item, self.selected_duration, None
            )
            confirm_view = ShopConfirmView(
                self.author_id, self.guild_id, self.selected_item, self.selected_duration, None
            )
            return await interaction.response.send_message(embed=confirm_embed, view=confirm_view, ephemeral=True)
        modal = ShopInputModal(self.author_id, self.guild_id, self.selected_item, self.selected_duration)
        await interaction.response.send_modal(modal)


def build_shop_catalog_embed(guild: discord.Guild, member: discord.Member) -> discord.Embed:
    acc = get_econ_account(member.id)
    embed = make_econ_embed(
        "✦ ΛΞTHERBØT • AETH CASH SHOP",
        (
            f"Pilih item dan durasi melalui menu di bawah atau gunakan `!buy <item> <hari> <nama/warna>`.\n"
            f"Wallet Anda: **{format_cash(acc['wallet'])}** • Berlaku khusus di **{discord.utils.escape_markdown(guild.name)}**"
        ),
        color=ECON_COLOR_PRIMARY
    )

    for key, meta in SHOP_ITEMS.items():
        enabled = is_shop_item_enabled(guild.id, key)
        status_tag = "" if enabled else " *(Nonaktif)*"
        prices = [
            f"`{d}h`: {format_cash(get_shop_price(guild.id, key, d))}"
            for d in SHOP_DURATIONS
        ]
        embed.add_field(
            name=f"{meta['emoji']} {meta['name']}{status_tag} (`{key}`)",
            value=f"{meta['description']}\n" + " • ".join(prices),
            inline=False
        )

    return embed


# =========================================
# SHOP EXPIRATION BACKGROUND TASK
# =========================================

@tasks.loop(seconds=60)
async def process_shop_expirations():
    now_iso = now_utc().isoformat()
    with get_db() as db:
        expired_rows = db.execute(
            """SELECT * FROM shop_purchases
            WHERE active = 1 AND expires_at <= ?""",
            (now_iso,)
        ).fetchall()

    for row in expired_rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is not None:
            await _cleanup_expired_discord_resource(guild, row)

        with get_db_immediate() as db:
            db.execute(
                "UPDATE shop_purchases SET active = 0, updated_at = ? WHERE id = ? AND active = 1",
                (now_iso, row["id"])
            )


@process_shop_expirations.before_loop
async def before_process_shop_expirations():
    await bot.wait_until_ready()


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
            "**ΛΞTHERBØT**\n"
            "⚠️ **PELANGGARAN MAKSIMUM!**\n"
            f"Hei, {member.mention}!\n\n"
            "Kamu telah mencapai batas 10 pelanggaran karena perilaku toxic.\n"
            "Sesuai aturan server, akses kamu ke server telah dicabut secara otomatis.\n\n"
            "— ΛΞTHERBØT Moderation System"
        )
    else:
        message = (
            "**ΛΞTHERBØT**\n"
            "⚠️ **PERINGATAN SISTEM!**\n"
            f"Hei, {member.mention}!\n"
            "Perilaku toxic tidak diperbolehkan di server ini.\n"
            "Pesan kamu terdeteksi mengandung kata-kata yang melanggar aturan komunitas.\n\n"
            f"**Hukuman pelanggaran ke-{strike}:**\n"
            f"Level: **-{penalty_level}**\n"
            f"Voice Time: **-{penalty_minutes} menit**\n"
            f"Total pelanggaran: **{strike}/10**\n\n"
            "Jaga ucapan dan hormati sesama member.\n\n"
            "— ΛΞTHERBØT Moderation System"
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
                reason="ΛΞTHERBØT Auto Moderation: reached 10 toxic-language strikes"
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
# DAILY QUEST & LEVEL REWARD HELPERS
# =========================================

DAILY_QUEST_DEFS = {
    "daily_claim": {
        "title": "Klaim Bonus Harian",
        "desc": "Gunakan command `!daily` hari ini.",
        "target": 1,
        "reward": 150,
    },
    "play_games": {
        "title": "Pemain Aktif",
        "desc": "Mainkan Mini Games atau `!duel` sebanyak 3 kali.",
        "target": 3,
        "reward": 300,
    },
    "voice_active": {
        "title": "Aktif di Voice",
        "desc": "Dapatkan Voice Reward (30 menit voice aktif) hari ini.",
        "target": 1,
        "reward": 250,
    },
}


def calculate_level_up_cash(level: int) -> int:
    if level <= 1:
        return 0
    return min(200 + level * 50, 5000)


def _ensure_daily_quests_tx(db, user_id: str, quest_date: str, ts: str):
    for qkey, qdef in DAILY_QUEST_DEFS.items():
        db.execute(
            """INSERT OR IGNORE INTO daily_quests
            (user_id, quest_date, quest_key, progress, target, reward, claimed, updated_at)
            VALUES (?, ?, ?, 0, ?, ?, 0, ?)""",
            (str(user_id), quest_date, qkey, qdef["target"], qdef["reward"], ts)
        )


def _increment_daily_quest_tx(
    db,
    user_id: str,
    quest_key: str,
    amount: int = 1,
    quest_date: str = None,
    ts: str = None,
):
    if quest_key not in DAILY_QUEST_DEFS or amount <= 0:
        return
    qdate = quest_date or today_jakarta_str()
    now_iso = ts or now_utc().isoformat()
    uid = str(user_id)
    _ensure_daily_quests_tx(db, uid, qdate, now_iso)
    db.execute(
        """UPDATE daily_quests
        SET progress = MIN(target, progress + ?), updated_at = ?
        WHERE user_id = ? AND quest_date = ? AND quest_key = ?""",
        (int(amount), now_iso, uid, qdate, quest_key)
    )


def get_user_daily_quests(user_id: int) -> list[dict]:
    qdate = today_jakarta_str()
    now_iso = now_utc().isoformat()
    uid = str(user_id)
    with get_db_immediate() as db:
        _ensure_daily_quests_tx(db, uid, qdate, now_iso)
        rows = db.execute(
            """SELECT quest_key, progress, target, reward, claimed
            FROM daily_quests
            WHERE user_id = ? AND quest_date = ?""",
            (uid, qdate)
        ).fetchall()

    by_key = {r["quest_key"]: dict(r) for r in rows}
    result = []
    for qkey, qdef in DAILY_QUEST_DEFS.items():
        row = by_key.get(qkey, {})
        result.append({
            "key": qkey,
            "title": qdef["title"],
            "desc": qdef["desc"],
            "progress": int(row.get("progress", 0)),
            "target": int(row.get("target", qdef["target"])),
            "reward": int(row.get("reward", qdef["reward"])),
            "claimed": bool(row.get("claimed", 0)),
        })
    return result


# =========================================
# DISCORD BOT
# =========================================

def get_banner_gif_file() -> discord.File | None:
    candidates = [
        os.getenv("BANNER_GIF_PATH", "").strip(),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "aetherbot_banner.gif"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "aetherbot_banner.gif"),
        "assets/aetherbot_banner.gif",
        "aetherbot_banner.gif",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return discord.File(path, filename="aetherbot_banner.gif")
    return None


def get_games_gif_file() -> discord.File | None:
    candidates = [
        os.getenv("GAMES_GIF_PATH", "").strip(),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "aetherbot_games.gif"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "aetherbot_games.gif"),
        "assets/aetherbot_games.gif",
        "aetherbot_games.gif",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return discord.File(path, filename="aetherbot_games.gif")
    return get_banner_gif_file()


async def _send_with_games_gif(ctx, embed: discord.Embed, **kwargs):
    return await ctx.send(embed=embed, **kwargs)


async def _animate_embed_frames(ctx, frames: list[discord.Embed], final_embed: discord.Embed, delay: float = 0.35):
    if not frames:
        return await ctx.send(embed=final_embed)
    msg = await ctx.send(embed=frames[0])
    for frame in frames[1:]:
        await asyncio.sleep(delay)
        try:
            await msg.edit(embed=frame)
        except discord.HTTPException:
            break
    await asyncio.sleep(delay)
    try:
        await msg.edit(embed=final_embed)
    except discord.HTTPException:
        await ctx.send(embed=final_embed)
    return msg


RING_GIF_THEMES = {
    "silver": {"bg1": (12, 16, 30), "bg2": (34, 46, 78), "ring": (203, 213, 225), "gem": (125, 211, 252), "glow": (148, 163, 184)},
    "amethyst": {"bg1": (16, 8, 32), "bg2": (56, 20, 96), "ring": (216, 180, 254), "gem": (192, 132, 252), "glow": (168, 85, 247)},
    "obsidian": {"bg1": (10, 8, 16), "bg2": (42, 12, 34), "ring": (161, 161, 170), "gem": (244, 63, 94), "glow": (190, 24, 93)},
    "celestial": {"bg1": (8, 16, 38), "bg2": (24, 44, 98), "ring": (186, 230, 253), "gem": (253, 224, 71), "glow": (56, 189, 248)},
    "eternal": {"bg1": (24, 12, 28), "bg2": (76, 34, 24), "ring": (253, 224, 71), "gem": (244, 114, 182), "glow": (250, 204, 21)},
}


def _pil_font(size: int, bold: bool = False):
    from PIL import ImageFont
    path = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    )
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _render_ring_gif_sync(ring_key: str, ring_name: str, price_text: str, shape_text: str) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return None

    W, H = 640, 220
    theme = RING_GIF_THEMES.get(ring_key, RING_GIF_THEMES["silver"])
    bg1, bg2 = theme["bg1"], theme["bg2"]
    ring_col, gem_col, glow_col = theme["ring"], theme["gem"], theme["glow"]

    base = Image.new("RGBA", (W, H), bg1 + (255,))
    bd = ImageDraw.Draw(base)
    for x in range(W):
        t = x / (W - 1)
        bd.line([(x, 0), (x, H)], fill=(
            int(bg1[0] + (bg2[0] - bg1[0]) * t),
            int(bg1[1] + (bg2[1] - bg1[1]) * t),
            int(bg1[2] + (bg2[2] - bg1[2]) * t),
            255,
        ))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((28, 18, 208, 198), fill=glow_col + (120,))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    base = Image.alpha_composite(base, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((14, 14, W - 14, H - 14), radius=18, fill=(10, 8, 22, 165), outline=glow_col + (120,), width=2)
    ud.text((232, 34), "A E T H E R   J E W E L R Y", font=_pil_font(12, True), fill=gem_col + (230,))
    ud.text((232, 58), ring_name[:28], font=_pil_font(26, True), fill=(255, 255, 255, 255))
    ud.text((232, 98), shape_text[:36], font=_pil_font(15, False), fill=ring_col + (225,))
    ud.text((232, 134), price_text, font=_pil_font(20, True), fill=gem_col + (255,))
    ud.text((232, 172), "EFEK AKTIF UNTUK KEDUA PASANGAN", font=_pil_font(12, True), fill=(200, 190, 225, 190))
    static_img = Image.alpha_composite(base, ui)

    cx, cy, r_outer = 118, 118, 52
    frames = []
    num_frames = 14
    for idx in range(num_frames):
        phase = (idx / num_frames) * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        d.ellipse((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), outline=ring_col + (245,), width=11)
        d.ellipse((cx - r_outer + 5, cy - r_outer + 5, cx + r_outer - 5, cy + r_outer - 5), outline=(255, 255, 255, int(90 + 90 * pulse)), width=2)

        ang = phase
        hx = cx + int(r_outer * math.cos(ang))
        hy = cy + int(r_outer * math.sin(ang))
        d.ellipse((hx - 6, hy - 6, hx + 6, hy + 6), fill=(255, 255, 255, 220))

        gx, gy = cx, cy - r_outer - 2
        gs = 14 + int(3 * pulse)
        d.polygon([(gx, gy - gs), (gx + gs, gy), (gx, gy + gs), (gx - gs, gy)], fill=gem_col + (255,), outline=(255, 255, 255, 230))

        for sp in range(4):
            sa = phase + sp * (math.pi / 2)
            sx = cx + int((r_outer + 20) * math.cos(sa))
            sy = cy + int((r_outer + 20) * math.sin(sa))
            sr = 2 + (idx + sp) % 3
            d.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(255, 255, 255, int(130 + 120 * pulse)))

        ca = int(140 + 115 * pulse)
        d.line([(10, 28), (10, 10), (28, 10)], fill=gem_col + (ca,), width=3)
        d.line([(W - 28, H - 10), (W - 10, H - 10), (W - 10, H - 28)], fill=gem_col + (ca,), width=3)

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=128)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=75, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def generate_ring_showcase_gif(ring_key: str) -> discord.File | None:
    ring = MARRIAGE_RINGS.get(ring_key)
    if not ring:
        return None
    buf = await asyncio.to_thread(
        _render_ring_gif_sync,
        ring_key,
        ring["name"],
        format_cash(ring["price"]),
        ring["shape"],
    )
    if buf is None:
        return None
    return discord.File(buf, filename=f"ring-{ring_key}.gif")


def _render_marriage_gif_sync(proposer_name: str, target_name: str, ring_key: str, ring_name: str) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return None

    W, H = 720, 260
    theme = RING_GIF_THEMES.get(ring_key, RING_GIF_THEMES["silver"])
    gem_col, ring_col = theme["gem"], theme["ring"]

    bg = Image.new("RGBA", (W, H), (18, 6, 30, 255))
    bd = ImageDraw.Draw(bg)
    for x in range(W):
        t = x / (W - 1)
        bd.line([(x, 0), (x, H)], fill=(
            int(20 + 46 * t),
            int(6 + 10 * t),
            int(34 + 34 * (1 - t)),
            255,
        ))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((180, -10, 540, 270), fill=(219, 39, 119, 105))
    gd.ellipse((240, 20, 480, 240), fill=gem_col + (75,))
    glow = glow.filter(ImageFilter.GaussianBlur(40))
    bg = Image.alpha_composite(bg, glow)

    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)
    ud.rounded_rectangle((14, 14, W - 14, H - 14), radius=20, fill=(14, 6, 26, 165), outline=(244, 114, 182, 140), width=2)

    tag = "JUST MARRIED  •  AETHERBOT"
    tf = _pil_font(13, True)
    tb = ud.textbbox((0, 0), tag, font=tf)
    ud.text(((W - (tb[2] - tb[0])) // 2, 28), tag, font=tf, fill=(252, 231, 243, 240))

    couple = f"{proposer_name[:16]}  &  {target_name[:16]}"
    cf = _pil_font(28, True)
    cb = ud.textbbox((0, 0), couple, font=cf)
    ud.text(((W - (cb[2] - cb[0])) // 2, 168), couple, font=cf, fill=(255, 255, 255, 255))

    rf = _pil_font(15, True)
    rb = ud.textbbox((0, 0), ring_name, font=rf)
    ud.text(((W - (rb[2] - rb[0])) // 2, 212), ring_name, font=rf, fill=gem_col + (245,))
    static_img = Image.alpha_composite(bg, ui)

    frames = []
    num_frames = 16
    for idx in range(num_frames):
        phase = (idx / num_frames) * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        cy = 104
        r = 36
        offset = 20 - int(4 * pulse)
        d.ellipse((W // 2 - offset - r, cy - r, W // 2 - offset + r, cy + r), outline=ring_col + (245,), width=8)
        d.ellipse((W // 2 + offset - r, cy - r, W // 2 + offset + r, cy + r), outline=gem_col + (245,), width=8)

        gs = 9 + int(4 * pulse)
        gx, gy = W // 2, cy - r + 4
        d.polygon([(gx, gy - gs), (gx + gs, gy), (gx, gy + gs), (gx - gs, gy)], fill=(255, 255, 255, 240))

        for p in range(10):
            px = 60 + p * 66 + int(10 * math.sin(phase + p))
            py = int(H - 24 - ((idx * 14 + p * 23) % (H - 48)))
            pr = 2 + (p % 3)
            p_col = (244, 114, 182, 210) if p % 2 == 0 else (253, 224, 71, 210)
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=p_col)

        comp = Image.alpha_composite(static_img, layer).convert("P", palette=Image.Palette.ADAPTIVE, colors=128)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=75, loop=0, optimize=True)
    buf.seek(0)
    return buf


async def generate_marriage_gif(proposer_name: str, target_name: str, ring_key: str) -> discord.File | None:
    ring = MARRIAGE_RINGS.get(ring_key, MARRIAGE_RINGS["silver"])
    buf = await asyncio.to_thread(
        _render_marriage_gif_sync,
        proposer_name,
        target_name,
        ring_key,
        ring["name"],
    )
    if buf is None:
        return None
    return discord.File(buf, filename=f"marry-{ring_key}.gif")


HELP_CATEGORIES = [
    ("overview", "🏠 Overview", "Ringkasan semua kategori fitur ΛΞTHERBØT.", []),
    ("economy", "💎 Economy & Quest", "Saldo AETH Cash global, quest harian, transfer, dan leaderboard.", [
        "economy", "balance", "daily", "work", "quest",
        "deposit", "withdraw", "send", "richest",
        "gamestats", "transactions"
    ]),
    ("games", "🎮 Mini Games, RPG & War", "Mini games, trivia, cash drop, pet, battle monster & PvP war.", [
        "coinflip", "dice", "roulette", "slot", "blackjack", "duel",
        "trivia", "drop", "rpg", "pet", "battle", "war"
    ]),
    ("shop", "🛍️ AETH Shop", "Toko item eksklusif berjangka waktu dan manajemen inventaris.", [
        "shop", "buy", "inventory", "shopadmin"
    ]),
    ("level_ticket", "📊 Profil, Couple, Ticket & Giveaway", "Statistik voice, couple, cincin nikah, level reward, ticket, dan giveaway.", [
        "menu", "profile", "leaderboard", "voicetime", "levelreward", "rings", "marry", "upgradering", "divorce",
        "ticket", "ticketadmin", "gstart", "gend", "greroll", "glist"
    ]),
    ("server", "👋 Welcome, Voice, Role, Poll & Ulang Tahun", "Sambutan, temp voice, self-role, AFK, poll, birthday, saran, stats & moderasi.", [
        "welcome", "goodbye", "tempvoice", "rolepanel", "afk", "birthday",
        "poll", "pollclose", "suggest", "suggestadmin", "serverstats", "stylechannels",
        "autodetect", "modstats", "strikes", "modhistory", "resetstrike", "updatechannel"
    ]),
    ("admin_dev", "⚙️ Admin & Developer", "Pengaturan ekonomi admin, broadcast update, blacklist & remote control server.", [
        "econadmin", "announceupdate", "dev", "settime", "addtime", "setlevel",
        "blacklistserver", "unblacklistserver", "blacklistlist", "remotebots"
    ]),
]


def build_help_category_embed(bot_instance: commands.Bot, category_key: str) -> discord.Embed:
    purple = discord.Color.from_rgb(125, 70, 210)
    if category_key == "overview":
        embed = discord.Embed(
            title="✦ ΛΞTHERBØT • COMMAND CENTER",
            description=(
                "Selamat datang di pusat bantuan **ΛΞTHERBØT**.\n"
                "Pilih kategori pada **dropdown di bawah** untuk melihat daftar command lengkapnya.\n"
                "Gunakan `!help <command>` untuk detail satu perintah."
            ),
            color=purple,
            timestamp=now_utc()
        )
        for key, label, desc, cmds in HELP_CATEGORIES:
            if key == "overview":
                continue
            preview = ", ".join(f"`!{c}`" for c in cmds[:5])
            if len(cmds) > 5:
                preview += f" (+{len(cmds) - 5} lainnya)"
            embed.add_field(name=label, value=f"{desc}\n{preview}", inline=False)
        embed.set_footer(text="ΛΞTHERBØT • INTERACTIVE HELP")
        return embed

    selected = next((c for c in HELP_CATEGORIES if c[0] == category_key), HELP_CATEGORIES[0])
    _, label, desc, names = selected
    embed = discord.Embed(
        title=f"✦ {label}",
        description=desc,
        color=purple,
        timestamp=now_utc()
    )

    lines = []
    for name in names:
        command = bot_instance.get_command(name)
        if command is None or command.hidden:
            continue
        if isinstance(command, commands.Group):
            lines.append(f"`!{command.name}` — {command.short_doc or f'Pengaturan {command.name.title()}'}")
            for subcommand in sorted(command.commands, key=lambda c: c.name):
                if not subcommand.hidden:
                    lines.append(
                        f"  ↳ `!{command.name} {subcommand.name}` — {subcommand.short_doc or 'Subcommand'}"
                    )
        else:
            lines.append(f"`!{command.name}` — {command.short_doc or 'Jalankan perintah'}")

    chunk = ""
    part = 1
    for line in lines:
        if len(chunk) + len(line) + 1 > 1000:
            embed.add_field(
                name="Daftar Perintah" if part == 1 else f"Daftar Perintah ({part})",
                value=chunk,
                inline=False
            )
            chunk = line
            part += 1
        else:
            chunk = f"{chunk}\n{line}" if chunk else line
    if chunk:
        embed.add_field(
            name="Daftar Perintah" if part == 1 else f"Daftar Perintah ({part})",
            value=chunk,
            inline=False
        )

    embed.set_footer(text="ΛΞTHERBØT • INTERACTIVE HELP")
    return embed


# Konfigurasi input Modal untuk command yang membutuhkan argumen
HELP_COMMAND_INPUTS = {
    "deposit": [
        ("jumlah", "Jumlah AETH Cash (atau 'all')", "Contoh: 1000 atau all", True, 30),
    ],
    "withdraw": [
        ("jumlah", "Jumlah AETH Cash (atau 'all')", "Contoh: 1000 atau all", True, 30),
    ],
    "send": [
        ("penerima", "Penerima (@username atau User ID)", "Contoh: @vodzyn atau 123456789", True, 60),
        ("jumlah", "Jumlah AETH Cash", "Contoh: 500", True, 30),
    ],
    "coinflip": [
        ("pilihan", "Pilih Sisi (heads atau tails)", "heads / tails", True, 10),
        ("taruhan", "Jumlah Taruhan", "Contoh: 100", True, 30),
    ],
    "dice": [
        ("tebakan", "Tebak Angka Dadu (1 sampai 6)", "1 - 6", True, 5),
        ("taruhan", "Jumlah Taruhan", "Contoh: 100", True, 30),
    ],
    "roulette": [
        ("pilihan", "Pilihan (red/black/green/even/odd)", "red / black / green / even / odd", True, 15),
        ("taruhan", "Jumlah Taruhan", "Contoh: 100", True, 30),
    ],
    "slot": [
        ("taruhan", "Jumlah Taruhan", "Contoh: 100", True, 30),
    ],
    "blackjack": [
        ("taruhan", "Jumlah Taruhan", "Contoh: 100", True, 30),
    ],
    "duel": [
        ("lawan", "Lawan Duel (@username atau User ID)", "Contoh: @teman", True, 60),
        ("taruhan", "Jumlah Taruhan", "Contoh: 500", True, 30),
        ("mode", "Mode (coinflip atau dice)", "coinflip", False, 15),
    ],
    "drop": [
        ("jumlah", "Total AETH Cash yang Dijatuhkan", "Contoh: 5000", True, 30),
        ("kuota", "Jumlah Penerima Tercepat (1 - 20)", "5", False, 5),
    ],
    "marry": [
        ("pasangan", "Target Pasangan (@username atau User ID)", "Contoh: @pasangan", True, 60),
        ("kode_cincin", "Kode Cincin (opsional: silver/amethyst/obsidian/celestial/eternal)", "Kosongkan untuk pilih lewat menu", False, 30),
    ],
    "upgradering": [
        ("kode_cincin", "Kode Cincin Baru (amethyst/obsidian/celestial/eternal)", "Contoh: obsidian", True, 30),
    ],
    "war": [
        ("lawan", "Lawan War (@username atau User ID)", "Contoh: @teman", True, 60),
        ("taruhan", "Taruhan (0 untuk duel gratis)", "0", False, 30),
    ],
    "blacklistserver": [
        ("guild_id", "Server ID (kosongkan untuk server ini)", "Contoh: 123456789012345678", False, 30),
        ("alasan", "Alasan Blacklist", "Melanggar ketentuan penggunaan ΛΞTHERBØT", False, 150),
    ],
    "unblacklistserver": [
        ("guild_id", "Server ID yang akan dibuka blokirnya", "Contoh: 123456789012345678", False, 30),
    ],
    "remotebots": [
        ("guild_id", "Server ID (kosongkan untuk pilih dari menu)", "Contoh: 123456789012345678", False, 30),
    ],
    "buy": [
        ("item_key", "Kode Item Shop", "custom_role / voice_booster / lucky_charm / vip_role", True, 40),
        ("durasi", "Durasi Hari (1, 3, 7, atau 30)", "1 / 3 / 7 / 30", True, 5),
        ("nilai", "Nama/Warna/Title (jika item butuh input)", "Opsional untuk booster/charm/vip", False, 50),
    ],
    "gstart": [
        ("durasi", "Durasi (contoh: 10m, 1h, 2d)", "1h", True, 15),
        ("pemenang", "Jumlah Pemenang (1 - 20)", "1", True, 5),
        ("hadiah", "Hadiah Giveaway", "Contoh: 5.000 AETH Cash", True, 150),
    ],
    "gend": [
        ("giveaway_id", "ID Giveaway atau Message ID", "Contoh: 1", True, 30),
    ],
    "greroll": [
        ("giveaway_id", "ID Giveaway atau Message ID", "Contoh: 1", True, 30),
    ],
    "afk": [
        ("alasan", "Alasan AFK (Opsional)", "Sedang AFK", False, 150),
    ],
    "poll": [
        ("pertanyaan", "Pertanyaan Voting", "Contoh: Jam mabar malam ini?", True, 180),
        ("opsi", "Pilihan Jawaban (pisahkan dengan | )", "Contoh: 19.00 | 20.00 | 21.00", True, 300),
    ],
    "pollclose": [
        ("poll_id", "ID Poll", "Contoh: 1", True, 15),
    ],
    "suggest": [
        ("saran", "Isi Saran untuk Server", "Tulis ide atau saran Anda...", True, 500),
    ],
    "resetstrike": [
        ("member", "Target Member (@username atau User ID)", "Contoh: @user", True, 60),
    ],
    "announceupdate": [
        ("judul", "Judul Pengumuman Update", "Contoh: ΛΞTHERBØT v2.5 Update", True, 150),
        ("isi", "Isi Pengumuman Update", "Tulis detail pembaruan...", True, 1500),
    ],
    "settime": [
        ("hours", "Total Jam Voice (angka/desimal)", "Contoh: 2.5", True, 15),
    ],
    "addtime": [
        ("hours", "Tambahan Jam Voice (angka/desimal)", "Contoh: 1.5", True, 15),
    ],
    "setlevel": [
        ("level", "Level Baru", "Contoh: 5", True, 10),
    ],
}


async def _execute_help_command(
    interaction: discord.Interaction,
    orig_ctx: commands.Context,
    cmd_name: str,
    inputs: dict[str, str] | None = None
):
    cmd = orig_ctx.bot.get_command(cmd_name)
    if cmd is None:
        return await interaction.response.send_message(
            f"❌ Command `!{cmd_name}` tidak ditemukan.",
            ephemeral=True
        )

    try:
        can_run = await cmd.can_run(orig_ctx)
    except commands.CommandError as err:
        return await interaction.response.send_message(
            f"⛔ Kamu tidak memiliki izin untuk menjalankan `!{cmd_name}` ({err}).",
            ephemeral=True
        )
    if not can_run:
        return await interaction.response.send_message(
            f"⛔ Kamu tidak memiliki izin untuk menjalankan `!{cmd_name}`.",
            ephemeral=True
        )

    inputs = inputs or {}
    args = []
    kwargs = {}

    try:
        if cmd_name in {"deposit", "withdraw"}:
            args = [inputs["jumlah"]]
        elif cmd_name == "send":
            target = await commands.UserConverter().convert(orig_ctx, inputs["penerima"])
            args = [target, inputs["jumlah"]]
        elif cmd_name == "coinflip":
            args = [inputs["pilihan"], inputs["taruhan"]]
        elif cmd_name == "dice":
            args = [int(inputs["tebakan"]), inputs["taruhan"]]
        elif cmd_name == "roulette":
            args = [inputs["pilihan"], inputs["taruhan"]]
        elif cmd_name in {"slot", "blackjack"}:
            args = [inputs["taruhan"]]
        elif cmd_name == "duel":
            opp = await commands.MemberConverter().convert(orig_ctx, inputs["lawan"])
            mode = (inputs.get("mode") or "coinflip").strip() or "coinflip"
            args = [opp, inputs["taruhan"], mode]
        elif cmd_name == "drop":
            kuota = int((inputs.get("kuota") or "1").strip() or "1")
            args = [inputs["jumlah"], kuota]
        elif cmd_name == "marry":
            target = await commands.MemberConverter().convert(orig_ctx, inputs["pasangan"])
            args = [target]
            ring_code = (inputs.get("kode_cincin") or "").strip()
            if ring_code:
                kwargs["kode_cincin"] = ring_code
        elif cmd_name == "upgradering":
            args = [inputs["kode_cincin"].strip()]
        elif cmd_name == "blacklistserver":
            gid = (inputs.get("guild_id") or "").strip() or None
            alasan = (inputs.get("alasan") or "").strip() or "Melanggar ketentuan penggunaan ΛΞTHERBØT"
            args = [gid]
            kwargs["alasan"] = alasan
        elif cmd_name == "unblacklistserver":
            gid = (inputs.get("guild_id") or "").strip() or None
            args = [gid]
        elif cmd_name == "remotebots":
            gid = (inputs.get("guild_id") or "").strip() or None
            args = [gid]
        elif cmd_name == "war":
            opp = await commands.MemberConverter().convert(orig_ctx, inputs["lawan"])
            bet_raw = (inputs.get("taruhan") or "0").strip() or "0"
            args = [opp, bet_raw]
        elif cmd_name == "buy":
            dur = int(inputs["durasi"])
            val = (inputs.get("nilai") or "").strip()
            args = [inputs["item_key"], dur]
            if val:
                kwargs["nilai_kustom"] = val
        elif cmd_name == "gstart":
            args = [inputs["durasi"], int(inputs["pemenang"])]
            kwargs["hadiah"] = inputs["hadiah"]
        elif cmd_name in {"gend", "greroll"}:
            args = [inputs["giveaway_id"]]
        elif cmd_name == "afk":
            alasan = (inputs.get("alasan") or "").strip() or "Sedang AFK"
            kwargs["alasan"] = alasan
        elif cmd_name == "poll":
            konten = f"{inputs['pertanyaan'].strip()} | {inputs['opsi'].strip()}"
            kwargs["konten"] = konten
        elif cmd_name == "pollclose":
            args = [int(inputs["poll_id"])]
        elif cmd_name == "suggest":
            kwargs["saran"] = inputs["saran"]
        elif cmd_name == "resetstrike":
            member = await commands.MemberConverter().convert(orig_ctx, inputs["member"])
            args = [member]
        elif cmd_name == "announceupdate":
            kwargs["pesan"] = f"{inputs['judul'].strip()} | {inputs['isi'].strip()}"
        elif cmd_name in {"settime", "addtime"}:
            args = [float(inputs["hours"].replace(",", "."))]
        elif cmd_name == "setlevel":
            args = [int(inputs["level"])]
    except ValueError:
        return await interaction.response.send_message(
            "❌ Format angka pada input tidak valid. Silakan coba lagi.",
            ephemeral=True
        )
    except commands.BadArgument as err:
        return await interaction.response.send_message(
            f"❌ Input tidak ditemukan atau tidak valid: {err}",
            ephemeral=True
        )

    await interaction.response.send_message(
        f"⚡ Menjalankan `!{cmd_name}`...",
        ephemeral=True
    )
    try:
        await orig_ctx.invoke(cmd, *args, **kwargs)
    except commands.CommandError as err:
        await orig_ctx.send(f"⚠️ Gagal menjalankan `!{cmd_name}`: {err}")
    except Exception as err:
        logger.exception("Error executing help command %s", cmd_name)
        await orig_ctx.send(f"⚠️ Terjadi kesalahan saat menjalankan `!{cmd_name}`: {err}")


class HelpCommandModal(discord.ui.Modal):
    def __init__(self, orig_ctx: commands.Context, cmd_name: str, field_defs: list[tuple]):
        super().__init__(title=f"Jalankan !{cmd_name}"[:45])
        self.orig_ctx = orig_ctx
        self.cmd_name = cmd_name
        self.field_inputs: dict[str, discord.ui.TextInput] = {}

        for key, label, placeholder, required, max_len in field_defs[:5]:
            style = discord.TextStyle.paragraph if max_len > 200 else discord.TextStyle.short
            ti = discord.ui.TextInput(
                label=label[:45],
                placeholder=placeholder[:100],
                required=required,
                max_length=max_len,
                style=style,
            )
            self.field_inputs[key] = ti
            self.add_item(ti)

    async def on_submit(self, interaction: discord.Interaction):
        values = {k: ti.value for k, ti in self.field_inputs.items()}
        await _execute_help_command(interaction, self.orig_ctx, self.cmd_name, values)


class HelpCategorySelect(discord.ui.Select):
    def __init__(self, bot_instance: commands.Bot, current_cat: str = "overview"):
        self.bot_instance = bot_instance
        options = [
            discord.SelectOption(
                label=label,
                value=key,
                description=desc[:100],
                default=(key == current_cat)
            )
            for key, label, desc, _ in HELP_CATEGORIES
        ]
        super().__init__(
            placeholder="1. Pilih kategori command ΛΞTHERBØT...",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        cat_key = self.values[0]
        embed = build_help_category_embed(self.bot_instance, cat_key)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, cat_key)
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpCommandSelect(discord.ui.Select):
    def __init__(self, bot_instance: commands.Bot, category_key: str):
        self.bot_instance = bot_instance
        selected = next((c for c in HELP_CATEGORIES if c[0] == category_key), None)
        names = selected[3] if selected else []

        options = []
        for name in names[:25]:
            cmd = bot_instance.get_command(name)
            if cmd is None or cmd.hidden:
                continue
            needs_input = name in HELP_COMMAND_INPUTS
            emoji = "📝" if needs_input else "⚡"
            desc = (cmd.short_doc or f"Jalankan !{name}")[:95]
            options.append(
                discord.SelectOption(
                    label=f"!{name}",
                    value=name,
                    emoji=emoji,
                    description=desc
                )
            )

        if not options:
            options = [
                discord.SelectOption(
                    label="Pilih kategori di atas terlebih dahulu",
                    value="__none__",
                    emoji="📌",
                    description="Daftar perintah akan muncul sesuai kategori yang dipilih."
                )
            ]

        super().__init__(
            placeholder="2. Klik perintah untuk langsung dijalankan...",
            min_values=1,
            max_values=1,
            options=options,
            disabled=(len(names) == 0),
            row=1
        )

    async def callback(self, interaction: discord.Interaction):
        cmd_name = self.values[0]
        if cmd_name == "__none__":
            return await interaction.response.defer()

        if cmd_name in HELP_COMMAND_INPUTS:
            modal = HelpCommandModal(self.view.orig_ctx, cmd_name, HELP_COMMAND_INPUTS[cmd_name])
            return await interaction.response.send_modal(modal)

        await _execute_help_command(interaction, self.view.orig_ctx, cmd_name, None)


def _search_help_commands(bot_instance: commands.Bot, query: str) -> list[tuple[str, str, str]]:
    q = query.strip().lower().lstrip("!")
    if not q:
        return []
    cmd_to_cat = {}
    for _, label, _, names in HELP_CATEGORIES:
        for n in names:
            cmd_to_cat[n] = label

    results = []
    seen = set()
    for cmd in sorted(bot_instance.commands, key=lambda c: c.name):
        if cmd.hidden or cmd.name in seen:
            continue
        cat_label = cmd_to_cat.get(cmd.name, "Lainnya")
        haystack = " ".join([
            cmd.name,
            " ".join(cmd.aliases or []),
            cmd.short_doc or "",
            cmd.help or "",
            cat_label,
        ]).lower()
        if q in haystack:
            seen.add(cmd.name)
            results.append((cmd.name, cat_label, (cmd.short_doc or f"Jalankan !{cmd.name}")[:90]))
    return results[:25]


class BattleDifficultyButton(discord.ui.Button):
    def __init__(self, orig_ctx: commands.Context, diff_key: str, label: str, style: discord.ButtonStyle):
        super().__init__(label=label, style=style)
        self.orig_ctx = orig_ctx
        self.diff_key = diff_key

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.orig_ctx.author.id:
            return await interaction.response.send_message(
                "Tombol battle ini hanya untuk pengguna yang memanggilnya.",
                ephemeral=True
            )
        cmd = self.orig_ctx.bot.get_command("battle")
        if cmd is None:
            return await interaction.response.send_message("❌ Command `!battle` tidak ditemukan.", ephemeral=True)
        await interaction.response.send_message(
            f"⚔️ Memulai `!battle {self.diff_key}`...",
            ephemeral=True
        )
        try:
            await self.orig_ctx.invoke(cmd, kesulitan=self.diff_key)
        except Exception as err:
            logger.exception("Error executing battle %s", self.diff_key)
            await self.orig_ctx.send(f"⚠️ Gagal menjalankan `!battle {self.diff_key}`: {err}")


class BattleDifficultyView(discord.ui.View):
    def __init__(self, orig_ctx: commands.Context):
        super().__init__(timeout=120)
        self.add_item(BattleDifficultyButton(orig_ctx, "easy", "🟢 Easy", discord.ButtonStyle.success))
        self.add_item(BattleDifficultyButton(orig_ctx, "medium", "🟡 Medium", discord.ButtonStyle.primary))
        self.add_item(BattleDifficultyButton(orig_ctx, "hard", "🔴 Hard", discord.ButtonStyle.danger))
        self.add_item(BattleDifficultyButton(orig_ctx, "boss", "👑 Boss", discord.ButtonStyle.secondary))


async def _trigger_help_command_action(
    interaction: discord.Interaction,
    orig_ctx: commands.Context,
    cmd_name: str,
):
    if cmd_name == "battle":
        embed = discord.Embed(
            title="⚔️ PILIH TINGKATAN BATTLE",
            description=(
                "Klik salah satu tingkatan monster di bawah untuk langsung bertarung:\n"
                "• **🟢 Easy** — Monster pemula (HP ~110–130)\n"
                "• **🟡 Medium** — Monster menengah (HP ~240–280)\n"
                "• **🔴 Hard** — Monster berat (HP ~480–540)\n"
                "• **👑 Boss** — Void Leviathan (HP 950)"
            ),
            color=discord.Color.from_rgb(125, 70, 210),
        )
        return await interaction.response.send_message(embed=embed, view=BattleDifficultyView(orig_ctx), ephemeral=True)

    if cmd_name in HELP_COMMAND_INPUTS:
        modal = HelpCommandModal(orig_ctx, cmd_name, HELP_COMMAND_INPUTS[cmd_name])
        return await interaction.response.send_modal(modal)

    await _execute_help_command(interaction, orig_ctx, cmd_name, None)


class HelpSearchResultSelect(discord.ui.Select):
    def __init__(self, orig_ctx: commands.Context, matches: list[tuple[str, str, str]]):
        self.orig_ctx = orig_ctx
        options = [
            discord.SelectOption(
                label=f"!{name}",
                value=name,
                emoji="⚔️" if name == "battle" else ("📝" if name in HELP_COMMAND_INPUTS else "⚡"),
                description=f"[{cat[:22]}] {desc}"[:100]
            )
            for name, cat, desc in matches[:25]
        ]
        super().__init__(
            placeholder="Pilih command hasil pencarian untuk dijalankan...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        await _trigger_help_command_action(interaction, self.orig_ctx, self.values[0])


class HelpSearchResultView(discord.ui.View):
    def __init__(self, orig_ctx: commands.Context, matches: list[tuple[str, str, str]]):
        super().__init__(timeout=180)
        self.orig_ctx = orig_ctx
        self.add_item(HelpSearchResultSelect(orig_ctx, matches))


class HelpSearchModal(discord.ui.Modal, title="🔍 Cari Fitur & Command ΛΞTHERBØT"):
    kata_kunci = discord.ui.TextInput(
        label="Kata kunci (nama command / fitur)",
        placeholder="Contoh: shop, voice, daily, marry, ban, ticket",
        required=True,
        max_length=50,
        style=discord.TextStyle.short,
    )

    def __init__(self, bot_instance: commands.Bot, orig_ctx: commands.Context):
        super().__init__()
        self.bot_instance = bot_instance
        self.orig_ctx = orig_ctx

    async def on_submit(self, interaction: discord.Interaction):
        query = self.kata_kunci.value.strip()
        matches = _search_help_commands(self.bot_instance, query)
        if not matches:
            return await interaction.response.send_message(
                f"❌ Tidak ada command yang cocok dengan **`{query}`**. Coba kata kunci lain seperti `shop`, `voice`, `daily`, atau `rpg`.",
                ephemeral=True
            )

        lines = [f"`!{name}` — {desc}" for name, _, desc in matches[:15]]
        if len(matches) > 15:
            lines.append(f"... dan **{len(matches) - 15}** command lainnya di dropdown bawah.")

        embed = discord.Embed(
            title=f"🔍 HASIL PENCARIAN: `{query}`",
            description="\n".join(lines),
            color=discord.Color.from_rgb(125, 70, 210),
            timestamp=now_utc()
        )
        embed.set_footer(text=f"Ditemukan {len(matches)} command • Pilih di dropdown untuk langsung jalankan")
        view = HelpSearchResultView(self.orig_ctx, matches)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class HelpQuickButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, label: str, cat_key: str, style: discord.ButtonStyle, row: int = 1):
        super().__init__(label=label, style=style, row=row)
        self.bot_instance = bot_instance
        self.cat_key = cat_key

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_category_embed(self.bot_instance, self.cat_key)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, self.cat_key, page=0)
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpPageButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, cat_key: str, target_page: int, label: str, disabled: bool = False, row: int = 1):
        super().__init__(label=label, style=discord.ButtonStyle.secondary, disabled=disabled, row=row)
        self.bot_instance = bot_instance
        self.cat_key = cat_key
        self.target_page = target_page

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_category_embed(self.bot_instance, self.cat_key)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, self.cat_key, page=self.target_page)
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpSearchButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, row: int = 1):
        super().__init__(label="🔍 Cari Command", style=discord.ButtonStyle.primary, row=row)
        self.bot_instance = bot_instance

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(HelpSearchModal(self.bot_instance, self.view.orig_ctx))


class HelpCommandButton(discord.ui.Button):
    def __init__(self, cmd_name: str, row: int):
        emoji = "⚔️" if cmd_name == "battle" else ("📝" if cmd_name in HELP_COMMAND_INPUTS else "⚡")
        style = discord.ButtonStyle.primary if cmd_name == "battle" else discord.ButtonStyle.secondary
        super().__init__(label=f"!{cmd_name}", emoji=emoji, style=style, row=row)
        self.cmd_name = cmd_name

    async def callback(self, interaction: discord.Interaction):
        await _trigger_help_command_action(interaction, self.view.orig_ctx, self.cmd_name)


class HelpCategoryView(discord.ui.View):
    def __init__(self, bot_instance: commands.Bot, orig_ctx: commands.Context, current_cat: str = "overview", page: int = 0):
        super().__init__(timeout=180)
        self.orig_ctx = orig_ctx
        self.author_id = orig_ctx.author.id
        self.add_item(HelpCategorySelect(bot_instance, current_cat))

        if current_cat == "overview":
            self.add_item(HelpSearchButton(bot_instance, row=1))
            self.add_item(HelpQuickButton(bot_instance, "💎 Economy", "economy", discord.ButtonStyle.secondary, row=1))
            self.add_item(HelpQuickButton(bot_instance, "🎮 Games & RPG", "games", discord.ButtonStyle.secondary, row=1))
            self.add_item(HelpQuickButton(bot_instance, "🛍️ Shop", "shop", discord.ButtonStyle.secondary, row=1))
            self.add_item(HelpQuickButton(bot_instance, "📊 Profil & Ticket", "level_ticket", discord.ButtonStyle.secondary, row=2))
            self.add_item(HelpQuickButton(bot_instance, "👋 Server & Mod", "server", discord.ButtonStyle.secondary, row=2))
            self.add_item(HelpQuickButton(bot_instance, "⚙️ Admin & Dev", "admin_dev", discord.ButtonStyle.secondary, row=2))
        else:
            selected = next((c for c in HELP_CATEGORIES if c[0] == current_cat), None)
            raw_names = selected[3] if selected else []
            valid_names = [
                n for n in raw_names
                if (cmd := bot_instance.get_command(n)) is not None and not cmd.hidden
            ]
            per_page = 15
            total_pages = max(1, (len(valid_names) + per_page - 1) // per_page)
            page = max(0, min(page, total_pages - 1))
            page_names = valid_names[page * per_page:(page + 1) * per_page]

            self.add_item(HelpQuickButton(bot_instance, "🏠 Overview", "overview", discord.ButtonStyle.secondary, row=1))
            self.add_item(HelpSearchButton(bot_instance, row=1))
            if total_pages > 1:
                self.add_item(HelpPageButton(bot_instance, current_cat, page - 1, "◀️ Prev", disabled=(page == 0), row=1))
                self.add_item(HelpPageButton(bot_instance, current_cat, page + 1, f"Next ({page + 1}/{total_pages}) ▶️", disabled=(page >= total_pages - 1), row=1))

            for idx, cmd_name in enumerate(page_names):
                btn_row = 2 + (idx // 5)
                self.add_item(HelpCommandButton(cmd_name, row=btn_row))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Menu bantuan ini hanya bisa dikontrol oleh pengguna yang memanggil `!help`.",
                ephemeral=True
            )
            return False
        return True


class DashboardActionButton(discord.ui.Button):
    def __init__(self, label: str, cmd_name: str, style: discord.ButtonStyle, row: int):
        super().__init__(label=label, style=style, row=row)
        self.cmd_name = cmd_name

    async def callback(self, interaction: discord.Interaction):
        orig_ctx = self.view.orig_ctx
        if interaction.user.id != orig_ctx.author.id:
            # Allow any member clicking the dashboard to run the command under their own context
            ctx_copy = await self.view.bot_instance.get_context(orig_ctx.message)
            ctx_copy.author = interaction.user
            ctx_copy.channel = interaction.channel
            await _execute_help_command(interaction, ctx_copy, self.cmd_name, None)
            return
        await _execute_help_command(interaction, orig_ctx, self.cmd_name, None)


class DashboardSearchButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="🔍 Cari Command", style=discord.ButtonStyle.primary, row=row)

    async def callback(self, interaction: discord.Interaction):
        ctx_copy = await self.view.bot_instance.get_context(self.view.orig_ctx.message)
        ctx_copy.author = interaction.user
        ctx_copy.channel = interaction.channel
        await interaction.response.send_modal(HelpSearchModal(self.view.bot_instance, ctx_copy))


class DashboardHelpButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="📖 Semua Fitur (!help)", style=discord.ButtonStyle.secondary, row=row)

    async def callback(self, interaction: discord.Interaction):
        ctx_copy = await self.view.bot_instance.get_context(self.view.orig_ctx.message)
        ctx_copy.author = interaction.user
        ctx_copy.channel = interaction.channel
        embed = build_help_category_embed(self.view.bot_instance, "overview")
        view = HelpCategoryView(self.view.bot_instance, ctx_copy, "overview")
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class DashboardView(discord.ui.View):
    def __init__(self, bot_instance: commands.Bot, orig_ctx: commands.Context):
        super().__init__(timeout=300)
        self.bot_instance = bot_instance
        self.orig_ctx = orig_ctx
        self.add_item(DashboardActionButton("👤 Profile", "profile", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("💰 Balance", "balance", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("🎁 Daily", "daily", discord.ButtonStyle.success, row=0))
        self.add_item(DashboardActionButton("🛍️ Shop", "shop", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("🏆 Leaderboard", "leaderboard", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardSearchButton(row=1))
        self.add_item(DashboardHelpButton(row=1))


class AetherHelp(commands.HelpCommand):
    PURPLE = discord.Color.from_rgb(125, 70, 210)

    async def send_bot_help(self, mapping):
        embed = build_help_category_embed(self.context.bot, "overview")
        banner = get_banner_gif_file()
        view = HelpCategoryView(self.context.bot, self.context, "overview")
        if banner:
            embed.set_image(url="attachment://aetherbot_banner.gif")
            await self.get_destination().send(embed=embed, view=view, file=banner)
        else:
            await self.get_destination().send(embed=embed, view=view)

    async def send_command_help(self, command):
        embed = discord.Embed(
            title=f"✦ COMMAND • !{command.qualified_name}",
            description=command.help or command.short_doc or "Tidak ada deskripsi.",
            color=self.PURPLE
        )
        if command.aliases:
            embed.add_field(
                name="Alias",
                value=", ".join(f"`!{a}`" for a in command.aliases),
                inline=False
            )
        embed.set_footer(text="ΛΞTHERBØT • COMMAND HELP")
        await self.get_destination().send(embed=embed)


intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.voice_states = True
intents.message_content = True


class AetherBot(commands.Bot):
    async def setup_hook(self):
        try:
            try:
                await self.load_extension("bot.welcome_system")
            except (commands.ExtensionNotFound, ModuleNotFoundError):
                await self.load_extension("welcome_system")
            logger.info("Welcome & Goodbye System: LOADED")
        except Exception:
            logger.exception("Welcome & Goodbye System: FAILED TO LOAD")
            raise
        self.add_dynamic_items(TicketOpenButton, TicketClaimButton, TicketCloseButton, TicketTestimonialButton, GiveawayJoinButton, SelfRoleButton, SuggestVoteButton, PollOptionButton, CashDropButton)
        logger.info("Ticket Dynamic Items: REGISTERED")


bot = AetherBot(
    command_prefix="!",
    intents=intents,
    case_insensitive=True,
    help_command=AetherHelp()
)


@bot.check
async def global_server_blacklist_check(ctx):
    if is_maintenance_mode() and ctx.author.id != int(OWNER_USER_ID):
        raise commands.CheckFailure("MAINTENANCE_MODE")
    if ctx.guild is None:
        return True
    if not is_server_blacklisted(ctx.guild.id):
        return True
    # Izinkan hanya Developer/Owner menjalankan kontrol owner di server yang diblacklist
    if ctx.author.id == int(OWNER_USER_ID) and ctx.command and ctx.command.name in {
        "unblacklistserver", "blacklistlist", "blacklistserver", "dev", "remotebots"
    }:
        return True
    raise commands.CheckFailure("SERVER_BLACKLISTED")


# =========================================
# ANNOUNCEMENTS & VOICE LOGGER
# =========================================

async def announce_level_up(channel, member, level, cash_bonus: int = 0, unlocked_roles: list[discord.Role] = None):
    if channel is None:
        return

    try:
        me = channel.guild.me
        if me is None or not channel.permissions_for(me).send_messages:
            return

        desc_lines = [
            f"Selamat {member.mention}!",
            "",
            f"Kamu berhasil mencapai **LEVEL {level}**!",
        ]
        if cash_bonus > 0:
            desc_lines.append(f"💎 Bonus Level-Up: **+{format_cash(cash_bonus)}**")
        if unlocked_roles:
            roles_str = ", ".join(r.mention for r in unlocked_roles)
            desc_lines.append(f"🏅 Role Baru Terbuka: {roles_str}")
        desc_lines.extend(["", "Terus aktif bersama ΛΞTHERBØT!"])

        embed = discord.Embed(
            title="✨ LEVEL UP!",
            description="\n".join(desc_lines),
            color=discord.Color.gold(),
            timestamp=now_utc()
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="ΛΞTHERBØT • LEVEL SYSTEM")

        banner = get_banner_gif_file()
        if banner:
            embed.set_image(url="attachment://aetherbot_banner.gif")
            await channel.send(
                embed=embed,
                file=banner,
                allowed_mentions=discord.AllowedMentions(users=True)
            )
        else:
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
        embed.set_footer(text="ΛΞTHERBØT • VOICE LOGGER")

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
        if guild is None or is_server_blacklisted(guild.id):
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
            now_iso = now_utc().isoformat()
            uid = str(member.id)
            gid = str(guild.id)
            cash_bonus = 0

            async with get_user_lock(member.id):
                with get_db_immediate() as db:
                    _ensure_econ_account_tx(db, uid, now_iso)
                    for lvl in range(old_level + 1, new_level + 1):
                        reward_amt = calculate_level_up_cash(lvl)
                        if reward_amt <= 0:
                            continue
                        cur = db.execute(
                            """INSERT OR IGNORE INTO level_cash_claims
                            (user_id, level, amount, claimed_at)
                            VALUES (?, ?, ?, ?)""",
                            (uid, lvl, reward_amt, now_iso)
                        )
                        if cur.rowcount > 0:
                            cash_bonus += reward_amt

                    if cash_bonus > 0:
                        db.execute(
                            """UPDATE economy_accounts
                            SET wallet = wallet + ?, updated_at = ?
                            WHERE user_id = ?""",
                            (cash_bonus, now_iso, uid)
                        )
                        acc_row = db.execute(
                            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                            (uid,)
                        ).fetchone()
                        _log_econ_tx(
                            db, uid, "level_up", cash_bonus,
                            int(acc_row["wallet"]), int(acc_row["bank"]),
                            f"Bonus naik ke Level {new_level}",
                            guild_id=gid, timestamp=now_iso
                        )

                    role_rows = db.execute(
                        """SELECT role_id FROM level_role_rewards
                        WHERE guild_id = ? AND level <= ?
                        ORDER BY level ASC""",
                        (gid, new_level)
                    ).fetchall()

            unlocked_roles = []
            me = guild.me
            if me and me.guild_permissions.manage_roles:
                for rr in role_rows:
                    role = guild.get_role(int(rr["role_id"]))
                    if role and role < me.top_role and role not in member.roles:
                        try:
                            await member.add_roles(role, reason=f"ΛΞTHERBØT Level {new_level} Reward")
                            unlocked_roles.append(role)
                        except discord.HTTPException:
                            pass

            await announce_level_up(
                channel, member, new_level,
                cash_bonus=cash_bonus,
                unlocked_roles=unlocked_roles
            )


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
        if is_server_blacklisted(guild.id):
            continue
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
                    has_booster = _has_active_perk(int(gid), int(uid), "voice_booster")
                    mult = 2 if has_booster else 1
                    ring_info = _get_marriage_ring(int(uid), db=db)
                    ring_voice_mult = 1.0 + (ring_info.get("voice_pct", 0) / 100.0 if ring_info else 0.0)
                    potential = int(chunks * VOICE_REWARD_AMOUNT * mult * ring_voice_mult)
                    effective_cap = int(VOICE_DAILY_CAP * mult * ring_voice_mult)
                    remaining_cap = max(0, effective_cap - daily_earned)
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
                    _increment_daily_quest_tx(db, uid, "voice_active", 1, today_str, now_iso)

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
        if guild is None or is_server_blacklisted(guild.id):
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
    load_blacklisted_guilds_cache()
    if not getattr(bot, "_reconciled", False):
        await reconcile_active_voice()
        await reconcile_tempvoice()
        bot._reconciled = True

    if not check_levels.is_running():
        check_levels.start()

    if not process_voice_rewards.is_running():
        process_voice_rewards.start()

    if not process_shop_expirations.is_running():
        process_shop_expirations.start()

    if not process_giveaways.is_running():
        process_giveaways.start()

    if not process_server_stats.is_running():
        process_server_stats.start()

    if not process_birthdays.is_running():
        process_birthdays.start()

    logger.info("================================")
    logger.info(
        "ΛΞTHERBØT ONLINE | Voice Logger: ACTIVE | "
        "Level System: ACTIVE | Economy & Shop: ACTIVE | Auto Moderation: CONFIGURABLE"
    )
    logger.info("================================")


@bot.event
async def on_message(message):
    if message.author.bot or message.guild is None:
        await bot.process_commands(message)
        return

    if is_server_blacklisted(message.guild.id):
        content_stripped = (message.content or "").strip()
        is_cmd_attempt = content_stripped.startswith("!") or (
            bot.user is not None and (
                content_stripped.startswith(f"<@{bot.user.id}>")
                or content_stripped.startswith(f"<@!{bot.user.id}>")
            )
        )
        if is_cmd_attempt:
            if message.author.id == int(OWNER_USER_ID):
                lower_cmd = content_stripped.lower()
                if any(lower_cmd.startswith(p) for p in ("!unblacklistserver", "!unblserver", "!serverunbl", "!blacklistlist", "!bllist", "!serverbllist", "!dev", "!developer", "!dmcontrol", "!remotebots")):
                    await bot.process_commands(message)
                    return
            now_ts = time.monotonic()
            last_warn = _BLACKLIST_WARN_COOLDOWN.get(message.channel.id, 0.0)
            if now_ts - last_warn >= 4.0:
                _BLACKLIST_WARN_COOLDOWN[message.channel.id] = now_ts
                try:
                    await message.channel.send(embed=make_blacklist_warning_embed(get_server_blacklist_info(message.guild.id)))
                except discord.HTTPException:
                    pass
        return

    if is_maintenance_mode() and message.author.id != int(OWNER_USER_ID):
        content_stripped = (message.content or "").strip()
        is_cmd_attempt = content_stripped.startswith("!") or (
            bot.user is not None and (
                content_stripped.startswith(f"<@{bot.user.id}>")
                or content_stripped.startswith(f"<@!{bot.user.id}>")
            )
        )
        if is_cmd_attempt:
            now_ts = time.monotonic()
            last_warn = _MAINTENANCE_WARN_COOLDOWN.get(message.channel.id, 0.0)
            if now_ts - last_warn >= 4.0:
                _MAINTENANCE_WARN_COOLDOWN[message.channel.id] = now_ts
                try:
                    await message.channel.send(embed=make_maintenance_embed())
                except discord.HTTPException:
                    pass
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

    await handle_afk_on_message(message)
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
            "🟢 **ΛΞTHERBØT AUTO DETECT: ON**\n"
            "Deteksi kata toxic dan sistem hukumannya aktif kembali."
        )

    if mode == "off":
        set_auto_detect(ctx.guild.id, False)
        return await ctx.send(
            "🔴 **ΛΞTHERBØT AUTO DETECT: OFF**\n"
            "Deteksi kata toxic otomatis dinonaktifkan.\n"
            "Strike baru dan hukuman otomatis tidak akan diberikan."
        )

    if mode == "status":
        enabled = is_auto_detect_enabled(ctx.guild.id)
        status = "🟢 AKTIF" if enabled else "🔴 NONAKTIF"

        return await ctx.send(
            f"🛡️ **ΛΞTHERBØT AUTO DETECT STATUS**\n"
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
    if member.guild and is_server_blacklisted(member.guild.id):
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

    await handle_tempvoice_update(member, before, after)


# =========================================
# PUBLIC COMMANDS
# =========================================

@bot.command(name="menu", aliases=["dashboard", "hub"])
async def menu_dashboard(ctx):
    """Buka dashboard interaktif ΛΞTHERBØT dengan tombol cepat."""
    embed = discord.Embed(
        title="✦ ΛΞTHERBØT • MEMBER DASHBOARD",
        description=(
            "Gunakan tombol di bawah untuk akses cepat ke fitur utama tanpa mengetik perintah satu per satu.\n"
            "Klik **🔍 Cari Command** untuk mencari fitur apa pun secara instan."
        ),
        color=ECON_COLOR_ACCENT,
        timestamp=now_utc()
    )
    embed.set_footer(text="ΛΞTHERBØT • INTERACTIVE HUB")
    banner = get_banner_gif_file()
    view = DashboardView(bot, ctx)
    if banner:
        embed.set_image(url="attachment://aetherbot_banner.gif")
        await ctx.send(embed=embed, view=view, file=banner)
    else:
        await ctx.send(embed=embed, view=view)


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

    title_item = get_active_shop_item(ctx.guild.id, member.id, "profile_title")
    title_line = ""
    if title_item and title_item["custom_value"]:
        try:
            if datetime.fromisoformat(title_item["expires_at"]) > now_utc():
                title_line = f"\n🏷️ Title: **{discord.utils.escape_markdown(title_item['custom_value'])}**"
        except Exception:
            pass

    embed = discord.Embed(
        title="✦ ΛΞTHERBØT PROFILE",
        description=(
            f"Member: **{discord.utils.escape_markdown(member.display_name)}**{title_line}"
        ),
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    with get_db() as db:
        mar_row = db.execute("SELECT partner_id, married_at, ring_key FROM marriages WHERE user_id = ?", (str(member.id),)).fetchone()
        rpg_row = db.execute("SELECT rpg_level, equipped_weapon, equipped_pet FROM rpg_profiles WHERE user_id = ?", (str(member.id),)).fetchone()

    embed.add_field(name="🏆 Level", value=f"**{level}**", inline=True)
    if mar_row:
        r_key = mar_row["ring_key"] if "ring_key" in mar_row.keys() and mar_row["ring_key"] in MARRIAGE_RINGS else "silver"
        r_obj = MARRIAGE_RINGS[r_key]
        embed.add_field(
            name="💍 Pasangan",
            value=f"<@{mar_row['partner_id']}>\n{r_obj['emoji']} **{r_obj['name']}** (`{r_obj['shape']}`)",
            inline=True
        )
    if rpg_row:
        pet_txt = RPG_PETS[rpg_row["equipped_pet"]]["name"] if rpg_row["equipped_pet"] in RPG_PETS else "-"
        embed.add_field(name="⚔️ RPG", value=f"Lv.{rpg_row['rpg_level']} • {pet_txt}", inline=True)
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
    embed.set_footer(text="ΛΞTHERBØT • MEMBER PROFILE")

    await ctx.send(embed=embed)


def _build_leaderboard_embed(guild: discord.Guild, author: discord.abc.User, tab: str = "voice") -> discord.Embed:
    medals = ["🥇", "🥈", "🥉"]

    if tab == "cash":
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
                (str(author.id),)
            ).fetchone()

        if not rows:
            return make_econ_embed("💎 LEADERBOARD • AETH CASH", "Belum ada data kekayaan AETH Cash.", ECON_COLOR_PRIMARY)

        lines = []
        for idx, row in enumerate(rows, start=1):
            uid = int(row["user_id"])
            user = guild.get_member(uid) or bot.get_user(uid)
            name = discord.utils.escape_markdown(user.display_name) if user else f"User #{uid}"
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{name}** — **{format_cash(int(row['total']))}**\n"
                f"　└ Wallet: {format_cash(int(row['wallet']))} • Bank: {format_cash(int(row['bank']))}"
            )
        author_total = int(author_row["total"]) if author_row else 0
        embed = make_econ_embed("💎 LEADERBOARD • TOP 10 AETH CASH", "\n\n".join(lines), ECON_COLOR_PRIMARY)
        embed.add_field(name="◈ Total Kekayaanmu", value=f"**{format_cash(author_total)}**", inline=False)
        embed.set_footer(text="ΛΞTHERBØT • GLOBAL CASH LEADERBOARD")
        return embed

    if tab == "rpg":
        with get_db() as db:
            rows = db.execute(
                """SELECT user_id, rpg_level, xp, wins, monsters_slain
                FROM rpg_profiles
                ORDER BY rpg_level DESC, xp DESC, monsters_slain DESC
                LIMIT 10"""
            ).fetchall()

        if not rows:
            return make_econ_embed("⚔️ LEADERBOARD • RPG POWER", "Belum ada data petualang RPG.", ECON_COLOR_ACCENT)

        lines = []
        for idx, row in enumerate(rows, start=1):
            uid = int(row["user_id"])
            user = guild.get_member(uid) or bot.get_user(uid)
            name = discord.utils.escape_markdown(user.display_name) if user else f"User #{uid}"
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{name}** — **Lv.{int(row['rpg_level'])}**\n"
                f"　└ Monster: **{int(row['monsters_slain'])}** • Menang: **{int(row['wins'])}**"
            )
        embed = make_econ_embed("⚔️ LEADERBOARD • TOP 10 RPG", "\n\n".join(lines), ECON_COLOR_ACCENT)
        embed.set_footer(text="ΛΞTHERBØT • RPG LEADERBOARD")
        return embed

    if tab == "couple":
        with get_db() as db:
            rows = db.execute("SELECT user_id, partner_id, married_at, ring_key FROM marriages").fetchall()

        seen_pairs = set()
        couples = []
        for row in rows:
            u1, u2 = int(row["user_id"]), int(row["partner_id"])
            pair = tuple(sorted((u1, u2)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
            ring = MARRIAGE_RINGS[r_key]
            couples.append((pair[0], pair[1], ring, row["married_at"]))

        couples.sort(key=lambda item: (item[2]["price"], item[3]), reverse=True)
        couples = couples[:10]
        if not couples:
            return make_econ_embed("💑 LEADERBOARD • TOP COUPLE", "Belum ada pasangan menikah di server ini.", ECON_COLOR_ACCENT)

        lines = []
        for idx, (u1, u2, ring, _) in enumerate(couples, start=1):
            m1 = guild.get_member(u1) or bot.get_user(u1)
            m2 = guild.get_member(u2) or bot.get_user(u2)
            n1 = discord.utils.escape_markdown(m1.display_name) if m1 else f"User #{u1}"
            n2 = discord.utils.escape_markdown(m2.display_name) if m2 else f"User #{u2}"
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{n1}** ❤️ **{n2}**\n"
                f"　└ {ring['emoji']} {ring['name']}"
            )
        embed = make_econ_embed("💑 LEADERBOARD • TOP COUPLE", "\n\n".join(lines), ECON_COLOR_ACCENT)
        embed.set_footer(text="ΛΞTHERBØT • COUPLE LEADERBOARD")
        return embed

    # Default: voice
    with get_db() as db:
        rows = db.execute("SELECT user_id FROM members").fetchall()

    ranking = []
    for row in rows:
        member = guild.get_member(int(row["user_id"]))
        if member is None or member.bot:
            continue
        total = get_voice_total(member.id, guild.id)
        ranking.append((member, calculate_level(total), total))

    ranking.sort(key=lambda item: (item[1], item[2]), reverse=True)
    author_rank = next((idx for idx, item in enumerate(ranking, start=1) if item[0].id == author.id), None)
    top_ranking = ranking[:10]

    if not top_ranking:
        return discord.Embed(
            title="🎙️ LEADERBOARD • VOICE ACTIVITY",
            description="Belum ada data voice leaderboard di server ini.",
            color=discord.Color.gold()
        )

    lines = []
    for index, (member, level, total) in enumerate(top_ranking, start=1):
        rank = medals[index - 1] if index <= 3 else f"`#{index}`"
        lines.append(
            f"{rank} **{discord.utils.escape_markdown(member.display_name)}**\n"
            f"　└ Level **{level}** • {format_time(total)}"
        )

    embed = discord.Embed(
        title="🎙️ LEADERBOARD • TOP 10 VOICE",
        description="\n\n".join(lines),
        color=discord.Color.gold()
    )
    if author_rank is not None:
        my_total = get_voice_total(author.id, guild.id)
        embed.add_field(
            name="◈ Peringkatmu",
            value=f"Rank **#{author_rank}** • Level **{calculate_level(my_total)}** ({format_time(my_total)})",
            inline=False
        )
    embed.set_footer(text="TOP 10 VOICE • ΛΞTHERBØT")
    return embed


class LeaderboardTabButton(discord.ui.Button):
    def __init__(self, tab_key: str, label: str, emoji: str, active_tab: str, guild: discord.Guild):
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.primary if tab_key == active_tab else discord.ButtonStyle.secondary,
        )
        self.tab_key = tab_key
        self.guild = guild

    async def callback(self, interaction: discord.Interaction):
        embed = _build_leaderboard_embed(self.guild, interaction.user, self.tab_key)
        new_view = LeaderboardView(self.guild, self.tab_key)
        await interaction.response.edit_message(embed=embed, view=new_view)


class LeaderboardView(discord.ui.View):
    def __init__(self, guild: discord.Guild, active_tab: str = "voice"):
        super().__init__(timeout=180)
        tabs = [
            ("voice", "Voice", "🎙️"),
            ("cash", "AETH Cash", "💎"),
            ("rpg", "RPG", "⚔️"),
            ("couple", "Couple", "💑"),
        ]
        for key, label, emoji in tabs:
            self.add_item(LeaderboardTabButton(key, label, emoji, active_tab, guild))


@bot.command(name="leaderboard", aliases=["lb", "top"])
async def leaderboard(ctx):
    """Tampilkan leaderboard interaktif (Voice, AETH Cash, RPG, Couple)."""
    if ctx.guild is None:
        return

    embed = _build_leaderboard_embed(ctx.guild, ctx.author, "voice")
    view = LeaderboardView(ctx.guild, "voice")
    await ctx.send(embed=embed, view=view)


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
    embed.set_footer(text="ΛΞTHERBØT • VOICE TRACKER")

    await ctx.send(embed=embed)


# =========================================
# ECONOMY COMMANDS
# =========================================

@bot.command(name="economy", aliases=["econ"])
async def economy_menu(ctx):
    """Tampilkan pusat informasi dan panduan AETH Cash."""
    embed = make_econ_embed(
        "✦ ΛΞTHERBØT • AETH CASH ECONOMY",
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
        name="🛍️ AETH Cash Shop",
        value=(
            "`!shop` — Buka katalog eksklusif\n"
            "`!buy <item> <1|3|7|30> <nama/warna>` — Beli langsung\n"
            "`!inventory` — Lihat item aktif & masa berlaku"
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
        return await send_econ_error(ctx, "Akun bot tidak memiliki dompet AETH Cash.")

    acc = get_econ_account(target.id)
    voice_info = get_voice_reward_status(target.id)
    bar = format_progress_bar(voice_info["daily_earned"], VOICE_DAILY_CAP)

    embed = make_econ_embed(
        "◈ AETH CASH • ACCOUNT STATUS",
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
    """Klaim bonus harian AETH Cash."""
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
            base_daily = DAILY_BASE_REWARD + bonus
            ring_info = _get_marriage_ring(ctx.author.id, db=db)
            ring_bonus = int(base_daily * (ring_info.get("daily_work_pct", 0) / 100.0)) if ring_info else 0
            reward = base_daily + ring_bonus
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
            _increment_daily_quest_tx(db, uid, "daily_claim", 1, today_jakarta_str(), now_iso)

    embed = make_econ_embed(
        "✦ DAILY REWARD CLAIMED",
        f"Anda menerima **{format_cash(reward)}** ke dalam Wallet.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="🎁 Bonus Dasar", value=format_cash(DAILY_BASE_REWARD), inline=True)
    embed.add_field(name="⚡ Streak Bonus", value=f"+{format_cash(bonus)} (Hari #{streak})", inline=True)
    if ring_bonus > 0 and ring_info:
        embed.add_field(name=f"{ring_info['emoji']} Efek Cincin (+{ring_info['daily_work_pct']}%)", value=f"+{format_cash(ring_bonus)}", inline=True)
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
    """Bekerja untuk mendapatkan AETH Cash dengan cooldown."""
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
            base_work = SECURE_RNG.randint(WORK_MIN_REWARD, WORK_MAX_REWARD)
            ring_info = _get_marriage_ring(ctx.author.id, db=db)
            ring_work_bonus = int(base_work * (ring_info.get("daily_work_pct", 0) / 100.0)) if ring_info else 0
            reward = base_work + ring_work_bonus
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
    if ring_work_bonus > 0 and ring_info:
        embed.add_field(name=f"{ring_info['emoji']} Efek Cincin (+{ring_info['daily_work_pct']}%)", value=f"+{format_cash(ring_work_bonus)}", inline=True)
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc_row['wallet']))}**", inline=True)
    embed.add_field(name="⏱️ Cooldown", value=f"{WORK_COOLDOWN_MINUTES} menit", inline=True)
    await ctx.send(embed=embed)


@bot.command(name="deposit", aliases=["dep"])
async def deposit(ctx, jumlah: str):
    """Simpan AETH Cash dari Wallet ke Bank."""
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
    """Tarik AETH Cash dari Bank ke Wallet."""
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
    """Transfer AETH Cash dari Wallet ke pengguna lain."""
    if member.bot:
        return await send_econ_error(ctx, "Tidak dapat mengirim AETH Cash ke akun bot.")
    if member.id == ctx.author.id:
        return await send_econ_error(ctx, "Tidak dapat mengirim AETH Cash ke diri sendiri.")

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
            "Belum ada data kekayaan AETH Cash.",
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
        "💎 ΛΞTHERBØT • GLOBAL RICHEST",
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
    """Lihat 10 riwayat transaksi AETH Cash terakhir."""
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
        "🎮 ΛΞTHERBØT • GAME STATISTICS",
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
# SHOP COMMANDS
# =========================================

@bot.command(name="shop")
async def shop_command(ctx):
    """Buka katalog AETH Cash Shop interaktif."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")

    embed = build_shop_catalog_embed(ctx.guild, ctx.author)
    view = ShopCatalogView(ctx.author.id, ctx.guild.id)
    await ctx.send(embed=embed, view=view)


@bot.command(name="buy")
async def buy_command(ctx, item_key: str = None, durasi: int = None, *, nilai_kustom: str = None):
    """Beli item shop: !buy <item_key> <1|3|7|30> [nama/warna]"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Pembelian shop hanya dapat dilakukan di dalam server.")

    if item_key is None or durasi is None:
        embed = build_shop_catalog_embed(ctx.guild, ctx.author)
        view = ShopCatalogView(ctx.author.id, ctx.guild.id)
        return await ctx.send(embed=embed, view=view)

    key = item_key.strip().casefold()
    if key not in SHOP_ITEMS:
        valid_keys = ", ".join(f"`{k}`" for k in SHOP_ITEMS)
        return await send_econ_error(ctx, f"Item tidak ditemukan. Gunakan salah satu: {valid_keys}.")

    if durasi not in SHOP_DURATIONS:
        return await send_econ_error(ctx, "Durasi tidak valid. Pilih `1`, `3`, `7`, atau `30` hari.")

    if not is_shop_item_enabled(ctx.guild.id, key):
        return await send_econ_error(ctx, f"Item **{SHOP_ITEMS[key]['name']}** sedang dinonaktifkan oleh Admin.")

    if key == "role_color" and nilai_kustom:
        try:
            parse_hex_color(nilai_kustom)
        except ValueError as err:
            return await send_econ_error(ctx, str(err))

    embed = build_confirm_embed(ctx.guild, ctx.author, key, durasi, nilai_kustom)
    view = ShopConfirmView(ctx.author.id, ctx.guild.id, key, durasi, nilai_kustom)
    await ctx.send(embed=embed, view=view)


@bot.command(name="inventory", aliases=["inv"])
async def inventory_command(ctx):
    """Lihat daftar item shop aktif yang Anda miliki di server ini."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Inventory shop hanya berlaku per server.")

    rows = get_user_active_inventory(ctx.guild.id, ctx.author.id)
    if not rows:
        embed = make_econ_embed(
            "🎒 INVENTORY • KOSONG",
            "Anda belum memiliki item aktif di server ini. Ketik `!shop` untuk melihat katalog.",
            color=ECON_COLOR_DARK
        )
        return await ctx.send(embed=embed)

    now = now_utc()
    embed = make_econ_embed(
        "🎒 ΛΞTHERBØT • INVENTORY",
        f"Item aktif milik **{discord.utils.escape_markdown(ctx.author.display_name)}** di **{discord.utils.escape_markdown(ctx.guild.name)}**:",
        color=ECON_COLOR_PRIMARY
    )
    embed.set_author(name=ctx.author.display_name, icon_url=ctx.author.display_avatar.url)

    for row in rows:
        meta = SHOP_ITEMS.get(row["item_key"], {"name": row["item_key"], "emoji": "📦"})
        exp_dt = datetime.fromisoformat(row["expires_at"])
        rem_sec = max(0, int((exp_dt - now).total_seconds()))
        detail = f"Konfigurasi: `{row['custom_value']}`\n" if row["custom_value"] else ""
        embed.add_field(
            name=f"{meta['emoji']} {meta['name']}",
            value=(
                f"{detail}"
                f"Sisa Waktu: **{format_time(rem_sec)}**\n"
                f"Kedaluwarsa: `{format_date(exp_dt)}`"
            ),
            inline=False
        )

    await ctx.send(embed=embed)


@bot.group(name="shopadmin", invoke_without_command=True)
@is_admin_or_owner()
async def shopadmin(ctx):
    """Panel administrasi AETH Cash Shop (Administrator / Owner)."""
    embed = make_econ_embed(
        "🔐 SHOP ADMIN CONSOLE",
        (
            "Pengaturan harga, status item, dan kepemilikan shop:\n\n"
            "`!shopadmin setprice <item> <1|3|7|30> <harga>`\n"
            "`!shopadmin toggle <item> <on|off>`\n"
            "`!shopadmin resetprices`\n"
            "`!shopadmin active [@user]`\n"
            "`!shopadmin revoke <id_pembelian>`\n\n"
            "Item keys: `custom_role`, `role_color`, `private_voice`, `private_text`, `custom_nickname`"
        ),
        color=ECON_COLOR_DARK
    )
    await ctx.send(embed=embed)


@shopadmin.command(name="setprice")
@is_admin_or_owner()
async def shopadmin_setprice(ctx, item_key: str, durasi: int, harga: str):
    """Ubah harga item shop untuk durasi tertentu."""
    key = item_key.strip().casefold()
    if key not in SHOP_ITEMS:
        return await send_econ_error(ctx, "Item key tidak valid.")
    if durasi not in SHOP_DURATIONS:
        return await send_econ_error(ctx, "Durasi harus `1`, `3`, `7`, atau `30`.")

    try:
        new_price = parse_non_negative_int(harga)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    old_price = get_shop_price(ctx.guild.id, key, durasi)
    set_shop_price(ctx.guild.id, key, durasi, new_price)

    embed = make_econ_embed(
        "🔐 SHOP • HARGA DIPERBARUI",
        f"Harga **{SHOP_ITEMS[key]['name']} ({durasi} hari)** diperbarui.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="Sebelumnya", value=format_cash(old_price), inline=True)
    embed.add_field(name="Sekarang", value=f"**{format_cash(new_price)}**", inline=True)
    await ctx.send(embed=embed)


@shopadmin.command(name="toggle")
@is_admin_or_owner()
async def shopadmin_toggle(ctx, item_key: str, mode: str):
    """Aktifkan atau nonaktifkan item shop."""
    key = item_key.strip().casefold()
    if key not in SHOP_ITEMS:
        return await send_econ_error(ctx, "Item key tidak valid.")

    m = mode.strip().casefold()
    if m not in {"on", "off"}:
        return await send_econ_error(ctx, "Gunakan `on` atau `off`.")

    enabled = m == "on"
    set_shop_item_enabled(ctx.guild.id, key, enabled)
    embed = make_econ_embed(
        "🔐 SHOP • STATUS ITEM",
        f"Item **{SHOP_ITEMS[key]['name']}** sekarang **{'AKTIF' if enabled else 'NONAKTIF'}**.",
        color=ECON_COLOR_ACCENT if enabled else ECON_COLOR_DARK
    )
    await ctx.send(embed=embed)


@shopadmin.command(name="resetprices")
@is_admin_or_owner()
async def shopadmin_resetprices(ctx):
    """Kembalikan seluruh harga shop ke harga default."""
    reset_shop_prices(ctx.guild.id)
    embed = make_econ_embed(
        "🔐 SHOP • HARGA DIRESET",
        "Seluruh harga item shop di server ini dikembalikan ke pengaturan default.",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


@shopadmin.command(name="active")
@is_admin_or_owner()
async def shopadmin_active(ctx, member: discord.Member = None):
    """Lihat daftar item shop aktif di server ini."""
    with get_db() as db:
        if member is not None:
            rows = db.execute(
                """SELECT * FROM shop_purchases
                WHERE guild_id = ? AND user_id = ? AND active = 1
                ORDER BY expires_at ASC LIMIT 15""",
                (str(ctx.guild.id), str(member.id))
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT * FROM shop_purchases
                WHERE guild_id = ? AND active = 1
                ORDER BY expires_at ASC LIMIT 15""",
                (str(ctx.guild.id),)
            ).fetchall()

    if not rows:
        embed = make_econ_embed("🔐 SHOP • ACTIVE ITEMS", "Tidak ada item shop aktif.", color=ECON_COLOR_DARK)
        return await ctx.send(embed=embed)

    lines = []
    for r in rows:
        meta = SHOP_ITEMS.get(r["item_key"], {"name": r["item_key"], "emoji": "📦"})
        exp_str = format_date(datetime.fromisoformat(r["expires_at"]))
        lines.append(
            f"`ID #{r['id']}` • {meta['emoji']} **{meta['name']}** — <@{r['user_id']}>\n"
            f"　└ Kedaluwarsa: `{exp_str}`"
        )

    embed = make_econ_embed("🔐 SHOP • ACTIVE ITEMS", "\n".join(lines), color=ECON_COLOR_PRIMARY)
    await ctx.send(embed=embed)


@shopadmin.command(name="setvip")
@commands.has_permissions(administrator=True)
async def shopadmin_setvip(ctx, role: discord.Role):
    """Atur Role VIP yang diberikan saat member membeli item vip_role (Admin)."""
    if role.is_default() or role.managed:
        return await ctx.send(embed=make_econ_embed("❌ ROLE TIDAK VALID", "Pilih role biasa yang dapat dikelola bot.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO shop_guild_settings (guild_id, vip_role_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                vip_role_id = excluded.vip_role_id,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(role.id), now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "✅ ROLE VIP DIATUR",
        f"Pembeli item **Role VIP (`vip_role`)** sekarang akan otomatis mendapatkan role {role.mention}.",
        color=ECON_COLOR_ACCENT
    ))


@shopadmin.command(name="revoke")
@is_admin_or_owner()
async def shopadmin_revoke(ctx, purchase_id: int):
    """Cabut dan hapus item shop aktif berdasarkan ID."""
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM shop_purchases WHERE id = ? AND guild_id = ? AND active = 1",
            (int(purchase_id), str(ctx.guild.id))
        ).fetchone()

    if row is None:
        return await send_econ_error(ctx, f"Item aktif dengan ID `#{purchase_id}` tidak ditemukan di server ini.")

    await _cleanup_expired_discord_resource(ctx.guild, row)
    with get_db_immediate() as db:
        db.execute(
            "UPDATE shop_purchases SET active = 0, updated_at = ? WHERE id = ?",
            (now_utc().isoformat(), int(purchase_id))
        )

    embed = make_econ_embed(
        "🔐 SHOP • ITEM DICABUT",
        f"Item `#{purchase_id}` ({SHOP_ITEMS.get(row['item_key'], {}).get('name', row['item_key'])}) milik <@{row['user_id']}> telah dicabut.",
        color=ECON_COLOR_ACCENT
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
async def coinflip(ctx, pilihan: str = None, taruhan: str = None):
    """Main Coinflip: !coinflip <heads|tails> <taruhan> (bisa pakai all/half/1k)"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if not pilihan:
        return await send_econ_error(ctx, "Format: `!coinflip <heads|tails> <taruhan>` (contoh: `!cf h 500` atau `!cf all`).")

    side_map = {
        "heads": "heads", "head": "heads", "h": "heads", "kepala": "heads",
        "tails": "tails", "tail": "tails", "t": "tails", "ekor": "tails",
    }
    p_low = pilihan.strip().casefold()
    if taruhan is None:
        # Format: !cf 500 or !cf all (default heads)
        if p_low in side_map:
            return await send_econ_error(ctx, "Masukkan jumlah taruhan. Contoh: `!cf heads 500` atau `!cf h all`.")
        choice = "heads"
        bet_raw = pilihan
    elif p_low in side_map:
        choice = side_map[p_low]
        bet_raw = taruhan
    elif taruhan.strip().casefold() in side_map:
        choice = side_map[taruhan.strip().casefold()]
        bet_raw = pilihan
    else:
        return await send_econ_error(ctx, "Pilih sisi koin yang valid: `heads` (`h`) atau `tails` (`t`).")

    try:
        bet = resolve_bet_amount(ctx.author.id, bet_raw)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet, ctx.author.id, ctx.guild.id if ctx.guild else None)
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
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    cf_frames = [
        make_econ_embed("🪙 COINFLIP", f"**{ctx.author.display_name}** melempar koin dengan taruhan **{format_cash(bet)}**...\n\n🔄 `Koin berputar di udara...`", ECON_COLOR_PRIMARY),
    ]
    await _animate_embed_frames(ctx, cf_frames, embed, delay=0.35)


@bot.command(name="dice")
async def dice(ctx, angka: str = None, taruhan: str = None):
    """Main Dice: !dice <1-6> <taruhan> (bisa pakai all/half/1k)"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if not angka or not taruhan:
        return await send_econ_error(ctx, "Format: `!dice <1-6> <taruhan>` (contoh: `!dice 4 500` atau `!dice 6 all`).")

    # Support swapped order if user puts bet first and 1-6 second
    if angka.strip().isdigit() and 1 <= int(angka.strip()) <= 6:
        angka_val = int(angka.strip())
        bet_raw = taruhan
    elif taruhan.strip().isdigit() and 1 <= int(taruhan.strip()) <= 6:
        angka_val = int(taruhan.strip())
        bet_raw = angka
    else:
        return await send_econ_error(ctx, "Tebakan dadu harus antara angka **1** sampai **6**.")
    angka = angka_val

    try:
        bet = resolve_bet_amount(ctx.author.id, bet_raw)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet, ctx.author.id, ctx.guild.id if ctx.guild else None)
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
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    r_d1 = SECURE_RNG.randint(1, 6)
    dice_frames = [
        make_econ_embed("🎲 DICE", f"**{ctx.author.display_name}** mengocok dadu (Tebakan: **{angka}**) | Taruhan: **{format_cash(bet)}**\n\n🎲 `[ {r_d1} ]` `Menggulir...`", ECON_COLOR_PRIMARY),
    ]
    await _animate_embed_frames(ctx, dice_frames, embed, delay=0.35)


ROULETTE_RED = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}
ROULETTE_BLACK = {n for n in range(1, 37) if n not in ROULETTE_RED}


@bot.command(name="roulette", aliases=["rl"])
async def roulette(ctx, warna: str = None, taruhan: str = None):
    """Main Roulette: !roulette <red|black|green|even|odd> <taruhan>"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if not warna or not taruhan:
        return await send_econ_error(ctx, "Format: `!roulette <red|black|green|even|odd> <taruhan>` (contoh: `!rl red 500` atau `!rl even all`).")

    color_map = {
        "red": "red", "merah": "red", "r": "red",
        "black": "black", "hitam": "black", "b": "black",
        "green": "green", "hijau": "green", "g": "green",
        "even": "even", "genap": "even",
        "odd": "odd", "ganjil": "odd",
    }
    w_low = warna.strip().casefold()
    t_low = taruhan.strip().casefold()
    if w_low in color_map:
        choice = color_map[w_low]
        bet_raw = taruhan
    elif t_low in color_map:
        choice = color_map[t_low]
        bet_raw = warna
    else:
        return await send_econ_error(ctx, "Pilih pilihan roulette yang valid: `red`, `black`, `green`, `even`, atau `odd`.")

    try:
        bet = resolve_bet_amount(ctx.author.id, bet_raw)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet, ctx.author.id, ctx.guild.id if ctx.guild else None)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Roulette", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        if choice in {"even", "odd"}:
            want_even = (choice == "even") if is_win else (choice == "odd")
            pool = [n for n in range(1, 37) if (n % 2 == 0) == want_even]
            landed_num = SECURE_RNG.choice(pool)
            landed_color = "red" if landed_num in ROULETTE_RED else "black"
            landed_icon = "🔴" if landed_color == "red" else "⚫"
        else:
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
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)
    rl_frames = [
        make_econ_embed("🎡 ROULETTE", f"**{ctx.author.display_name}** memutar roda ({choice.upper()}) | Taruhan: **{format_cash(bet)}**\n\n🔴 `7` ➜ ⚫ `24` ➜ 🟢 `0` ➜ `{landed_icon} ...`", ECON_COLOR_PRIMARY),
    ]
    await _animate_embed_frames(ctx, rl_frames, embed, delay=0.4)


SLOT_SYMBOLS = ["🍒", "🍋", "🍇", "🍉", "🥕"]


@bot.command(name="slot", aliases=["slots"])
async def slot(ctx, taruhan: str = None):
    """Main Slot Machine: !slot <taruhan> (bisa pakai all/half/1k)"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if not taruhan:
        return await send_econ_error(ctx, "Format: `!slot <taruhan>` (contoh: `!slot 500` atau `!slot all`).")

    try:
        bet = resolve_bet_amount(ctx.author.id, taruhan)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    win_prob, tier_label, odds_text = get_bet_tier_info(bet, ctx.author.id, ctx.guild.id if ctx.guild else None)
    gid = ctx.guild.id if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        ok, _, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Slot", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        is_win = SECURE_RNG.random() < win_prob
        if is_win:
            if SECURE_RNG.random() < 0.15:
                sym = "🍉"
                payout = int(bet * 2.4)
            else:
                sym = SECURE_RNG.choice(["🍒", "🍋", "🍇", "🥕"])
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

    def _pick_diff(exclude=None):
        pool = [s for s in SLOT_SYMBOLS if s != exclude]
        return SECURE_RNG.choice(pool)

    def _neighbor_syms(center_sym: str) -> tuple[str, str]:
        idx = SLOT_SYMBOLS.index(center_sym) if center_sym in SLOT_SYMBOLS else 0
        top_s = SLOT_SYMBOLS[(idx - 1) % len(SLOT_SYMBOLS)]
        bot_s = SLOT_SYMBOLS[(idx + 1) % len(SLOT_SYMBOLS)]
        return top_s, bot_s

    def _slot_machine_box(m0: str, m1: str, m2: str, lever_down: bool = False) -> str:
        t0, b0 = _neighbor_syms(m0)
        t1, b1 = _neighbor_syms(m1)
        t2, b2 = _neighbor_syms(m2)
        if lever_down:
            r1_tail, r2_tail, r3_tail = "   ┃", "   ┃", "  🔴━┛"
        else:
            r1_tail, r2_tail, r3_tail = "  🔴", "   ┃", "  ━┛"
        return (
            "╔═══ 🎰 ΛΞTHER SLOTS ═══╗\n"
            f"┃   {t0}  │  {t1}  │  {t2}   ┃{r1_tail}\n"
            f"▶   {m0}  │  {m1}  │  {m2}   ◀{r2_tail}\n"
            f"┃   {b0}  │  {b1}  │  {b2}   ┃{r3_tail}\n"
            "╚═══════════════════════╝"
        )

    title = "🎰 ΛΞTHER SLOTS • MENANG! 🎉" if is_win else "🎰 ΛΞTHER SLOTS • KALAH 💀"
    color = ECON_COLOR_ACCENT if is_win else ECON_COLOR_ERROR
    status_line = (
        f"🎉 **STATUS: MENANG!** • Hadiah: **+{format_cash(payout)}**"
        if is_win else
        f"💀 **STATUS: KALAH!** • Kehilangan: **-{format_cash(bet)}**"
    )
    embed = make_econ_embed(
        title,
        (
            f"{_slot_machine_box(reels[0], reels[1], reels[2], lever_down=False)}\n"
            f"{status_line}\n"
            f"Taruhan: **{format_cash(bet)}**"
        ),
        color=color
    )
    embed.add_field(name="💳 Wallet", value=f"**{format_cash(wallet_after)}**", inline=True)

    # Animasi tuas ditarik & reel berputar makin cepat lalu berhenti Reel 1 -> Reel 2 -> Reel 3
    spin_steps = [
        (0.32, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(_pick_diff(), _pick_diff(), _pick_diff(), lever_down=True)}\nTaruhan: **{format_cash(bet)}** • `Menarik tuas & memutar reel...`", ECON_COLOR_PRIMARY)),
        (0.22, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(_pick_diff(), _pick_diff(), _pick_diff(), lever_down=False)}\nTaruhan: **{format_cash(bet)}** • `Putaran semakin cepat...`", ECON_COLOR_PRIMARY)),
        (0.28, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(reels[0], _pick_diff(), _pick_diff(), lever_down=False)}\nTaruhan: **{format_cash(bet)}** • `Reel 1 terkunci! Memutar Reel 2...`", ECON_COLOR_ACCENT)),
        (0.18, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(reels[0], _pick_diff(reels[1]), _pick_diff(), lever_down=False)}\nTaruhan: **{format_cash(bet)}** • `Reel 2 semakin cepat...`", ECON_COLOR_ACCENT)),
        (0.26, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(reels[0], reels[1], _pick_diff(reels[2]), lever_down=False)}\nTaruhan: **{format_cash(bet)}** • `Reel 2 terkunci! Memutar Reel 3...`", ECON_COLOR_ACCENT)),
        (0.16, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(reels[0], reels[1], _pick_diff(reels[2]), lever_down=False)}\nTaruhan: **{format_cash(bet)}** • `Reel 3 hampir berhenti...`", ECON_COLOR_ACCENT)),
    ]
    msg = await ctx.send(embed=spin_steps[0][1])
    for wait_s, frame_embed in spin_steps[1:]:
        await asyncio.sleep(wait_s)
        try:
            await msg.edit(embed=frame_embed)
        except discord.HTTPException:
            break
    await asyncio.sleep(0.15)
    try:
        await msg.edit(embed=embed)
    except discord.HTTPException:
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
            f"Taruhan: **{format_cash(self.bet)}**",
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

    win_prob, tier_label, odds_text = get_bet_tier_info(bet, ctx.author.id, ctx.guild.id if ctx.guild else None)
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
            msg = await _send_with_games_gif(ctx, view.build_playing_embed())
            view.message = msg
            await view.finalize(None, dealer_hand, outcome, "Natural **21**!")
            return

        msg = await _send_with_games_gif(ctx, view.build_playing_embed(), view=view)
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
    """Panel admin ekonomi AETH Cash."""
    embed = make_econ_embed(
        "🔐 ECONOMY ADMIN CONSOLE",
        (
            "Perintah manajemen saldo AETH Cash (khusus Administrator & Owner):\n\n"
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
    """Tambahkan AETH Cash ke Wallet pengguna."""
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
    """Kurangi AETH Cash dari Wallet pengguna."""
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
    embed.set_footer(text="ΛΞTHERBØT • UPDATE ANNOUNCEMENT")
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
    """Atur channel tujuan pengumuman update ΛΞTHERBØT."""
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
        f"Pengumuman update ΛΞTHERBØT akan dikirim ke {target.mention}.",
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
        "ΛΞTHERBØT • SYSTEM UPDATE TEST",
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
        title = raw_title.strip() or "ΛΞTHERBØT SYSTEM UPDATE"
        body = raw_body.strip()
    else:
        title = "ΛΞTHERBØT SYSTEM UPDATE"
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
        if guild is None or is_server_blacklisted(guild.id):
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
        f"🛡️ **ΛΞTHERBØT MODERATION STATS**\n"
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

class DevBroadcastModal(discord.ui.Modal, title="📢 Broadcast Update ke Semua Server"):
    judul = discord.ui.TextInput(label="Judul Pengumuman", placeholder="ΛΞTHERBØT SYSTEM UPDATE", required=True, max_length=100)
    isi = discord.ui.TextInput(label="Isi Pengumuman", placeholder="Tulis pesan update untuk semua server aktif...", style=discord.TextStyle.paragraph, required=True, max_length=1500)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        rows = get_all_enabled_update_channels()
        if not rows:
            return await interaction.response.send_message(
                embed=make_econ_embed("❌ BELUM ADA CHANNEL UPDATE", "Belum ada server yang mengatur `!updatechannel set #channel`.", ECON_COLOR_ERROR),
                ephemeral=True
            )
        embed = build_update_embed(self.judul.value.strip(), self.isi.value.strip(), author=interaction.user)
        sent_count = 0
        failed_count = 0
        for row in rows:
            guild = bot.get_guild(int(row["guild_id"]))
            if guild is None or is_server_blacklisted(guild.id):
                failed_count += 1
                continue
            ch = guild.get_channel(int(row["channel_id"]))
            if ch is None:
                failed_count += 1
                continue
            try:
                await ch.send(embed=embed)
                sent_count += 1
            except discord.HTTPException:
                failed_count += 1

        await interaction.response.send_message(
            embed=make_econ_embed(
                "📢 BROADCAST SELESAI",
                f"Terkirim ke **{sent_count}** server aktif (gagal/lewati: **{failed_count}**).",
                ECON_COLOR_ACCENT
            ),
            ephemeral=True
        )


class DevTimeLevelModal(discord.ui.Modal, title="⏱️ Atur Jam / Level Owner (DM Ready)"):
    server_id = discord.ui.TextInput(label="Server ID Target", placeholder="Masukkan Server ID numerik", required=True, max_length=30)
    mode = discord.ui.TextInput(label="Mode (settime / addtime / setlevel)", placeholder="settime / addtime / setlevel", required=True, max_length=20)
    nilai = discord.ui.TextInput(label="Nilai (Jam atau Level)", placeholder="Contoh: 100", required=True, max_length=20)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        gid_raw = self.server_id.value.strip()
        if not gid_raw.isdigit() or bot.get_guild(int(gid_raw)) is None:
            return await interaction.response.send_message("❌ Server ID tidak valid atau bot tidak berada di server itu.", ephemeral=True)
        gid = int(gid_raw)
        mode_val = self.mode.value.strip().lower()
        try:
            num = float(self.nilai.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Nilai harus berupa angka.", ephemeral=True)

        if mode_val == "settime":
            if num < 0 or num > 1000000:
                return await interaction.response.send_message("❌ Jam harus 0 - 1.000.000.", ephemeral=True)
            set_member_total_seconds(interaction.user.id, gid, int(num * 3600))
        elif mode_val == "addtime":
            if num < 0 or num > 1000000:
                return await interaction.response.send_message("❌ Jam harus positif.", ephemeral=True)
            cur = get_voice_total(interaction.user.id, gid)
            set_member_total_seconds(interaction.user.id, gid, cur + int(num * 3600))
        elif mode_val == "setlevel":
            lvl = int(num)
            if lvl < 1 or lvl > 1000000:
                return await interaction.response.send_message("❌ Level harus 1 - 1.000.000.", ephemeral=True)
            set_member_total_seconds(interaction.user.id, gid, (lvl - 1) * SECONDS_PER_LEVEL)
        else:
            return await interaction.response.send_message("❌ Mode harus `settime`, `addtime`, atau `setlevel`.", ephemeral=True)

        actual = get_voice_total(interaction.user.id, gid)
        g_name = bot.get_guild(gid).name
        await interaction.response.send_message(
            embed=make_econ_embed(
                "🔐 DEVELOPER TIME/LEVEL UPDATED",
                f"**Server:** {g_name} (`{gid}`)\n**Total Voice:** {format_time(actual)}\n**Level:** `{calculate_level(actual)}`",
                ECON_COLOR_ACCENT
            ),
            ephemeral=True
        )


class DevConsoleView(discord.ui.View):
    def __init__(self, current_guild_id: int | None = None):
        super().__init__(timeout=300)
        self.current_guild_id = current_guild_id
        self._sync_buttons()

    def _sync_buttons(self):
        self.clear_items()

        btn_remote = discord.ui.Button(label="🎛️ Kontrol Server & Bot", style=discord.ButtonStyle.primary, row=0)
        btn_remote.callback = self._on_remote
        self.add_item(btn_remote)

        btn_bl = discord.ui.Button(label="🚫 Daftar Blacklist", style=discord.ButtonStyle.secondary, row=0)
        btn_bl.callback = self._on_blacklist_list
        self.add_item(btn_bl)

        btn_bcast = discord.ui.Button(label="📢 Broadcast Update", style=discord.ButtonStyle.success, row=0)
        btn_bcast.callback = self._on_broadcast
        self.add_item(btn_bcast)

        m_on = is_maintenance_mode()
        btn_maint = discord.ui.Button(
            label="🛠️ Maintenance: ON" if m_on else "🛠️ Maintenance: OFF",
            style=discord.ButtonStyle.danger if m_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_maint.callback = self._on_toggle_maintenance
        self.add_item(btn_maint)

        btn_time = discord.ui.Button(label="⏱️ Atur Jam / Level", style=discord.ButtonStyle.secondary, row=1)
        btn_time.callback = self._on_time_level
        self.add_item(btn_time)

        btn_stats = discord.ui.Button(label="📊 Status Sistem", style=discord.ButtonStyle.secondary, row=1)
        btn_stats.callback = self._on_sys_stats
        self.add_item(btn_stats)

    def build_embed(self) -> discord.Embed:
        m_txt = "🔴 **ON** (Hanya Developer yang bisa akses)" if is_maintenance_mode() else "🟢 **OFF** (Normal)"
        bl_count = len(_BLACKLISTED_GUILDS_CACHE)
        embed = discord.Embed(
            title="⌘ ΛΞTHERBØT • DEVELOPER CONSOLE",
            description=(
                f"Selamat datang, **{OWNER_USERNAME}**.\n"
                f"Akses Developer terverifikasi (`OWNER_USER_ID` only — aktif di **DM & Server**).\n\n"
                f"• **Total Server:** `{len(bot.guilds)}` • **Server Blacklist:** `{bl_count}`\n"
                f"• **Maintenance Mode:** {m_txt}\n"
                f"• **Ping:** `{round(bot.latency * 1000)} ms`"
            ),
            color=discord.Color.dark_purple(),
            timestamp=now_utc()
        )
        embed.add_field(
            name="🎛️ Kontrol Cepat via Tombol (DM Ready)",
            value=(
                "• **Kontrol Server & Bot** — pilih server, kick bot 1-per-1, atau blacklist\n"
                "• **Broadcast Update** — kirim pengumuman ke semua server aktif\n"
                "• **Maintenance Mode** — hentikan sementara akses user di semua server\n"
                "• **Atur Jam / Level** — ubah jam voice/level owner di server mana pun"
            ),
            inline=False
        )
        embed.add_field(
            name="⌨️ Perintah Teks Developer",
            value=(
                "`!dmcontrol [server_id]` • `!blacklistserver <id> [alasan]` • `!unblacklistserver <id>`\n"
                "`!settime <jam>` • `!addtime <jam>` • `!setlevel <level>` • `!announceupdate <Judul | Isi>`"
            ),
            inline=False
        )
        embed.set_footer(text="ΛΞTHERBØT • PRIVATE DEVELOPER CONSOLE (OWNER ONLY)")
        return embed

    async def _on_remote(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
        if not guilds:
            return await interaction.response.send_message("Bot belum berada di server mana pun.", ephemeral=True)
        embed = make_econ_embed(
            "🎛️ REMOTE SERVER & BOT CONTROL",
            f"Pilih server dari dropdown di bawah (**{len(guilds)} server** tersedia):",
            ECON_COLOR_ACCENT
        )
        await interaction.response.send_message(embed=embed, view=RemoteServerSelectView(guilds), ephemeral=(interaction.guild is not None))

    async def _on_blacklist_list(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        load_blacklisted_guilds_cache()
        if not _BLACKLISTED_GUILDS_CACHE:
            txt = "Belum ada server yang diblacklist."
        else:
            txt = "\n".join(f"• **{v['guild_name']}** (`{k}`) — {v['reason']}" for k, v in list(_BLACKLISTED_GUILDS_CACHE.items())[:20])
        await interaction.response.send_message(
            embed=make_econ_embed(f"🚫 DAFTAR BLACKLIST SERVER ({len(_BLACKLISTED_GUILDS_CACHE)})", txt, ECON_COLOR_DARK),
            ephemeral=(interaction.guild is not None)
        )

    async def _on_broadcast(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        await interaction.response.send_modal(DevBroadcastModal())

    async def _on_toggle_maintenance(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        set_maintenance_mode(not is_maintenance_mode())
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_time_level(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        modal = DevTimeLevelModal()
        if self.current_guild_id is not None:
            modal.server_id.default = str(self.current_guild_id)
        await interaction.response.send_modal(modal)

    async def _on_sys_stats(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        with get_db() as db:
            econ_cnt = db.execute("SELECT COUNT(*) AS c FROM economy_accounts").fetchone()["c"]
            mar_cnt = db.execute("SELECT COUNT(*) AS c FROM marriages").fetchone()["c"] // 2
        srv_lines = []
        for g in sorted(bot.guilds, key=lambda x: x.member_count or 0, reverse=True)[:15]:
            st = "🚫" if is_server_blacklisted(g.id) else "🟢"
            srv_lines.append(f"{st} **{g.name}** (`{g.id}`) — `{g.member_count}` member")
        await interaction.response.send_message(
            embed=make_econ_embed(
                "📊 STATUS SISTEM ΛΞTHERBØT",
                (
                    f"**Akun Ekonomi:** `{econ_cnt}` • **Pasangan Menikah:** `{mar_cnt}`\n"
                    f"**Maintenance Mode:** `{'ON' if is_maintenance_mode() else 'OFF'}` • **Ping:** `{round(bot.latency * 1000)} ms`\n\n"
                    f"**Daftar Server ({len(bot.guilds)}):**\n" + ("\n".join(srv_lines) if srv_lines else "-")
                ),
                ECON_COLOR_PRIMARY
            ),
            ephemeral=(interaction.guild is not None)
        )


@bot.command(name="dev", aliases=["developer"])
@is_developer()
async def developer_console(ctx):
    """[Owner] Panel kontrol Developer interaktif (berfungsi di DM & Server, khusus Owner)."""
    view = DevConsoleView(ctx.guild.id if ctx.guild else None)
    await ctx.send(embed=view.build_embed(), view=view)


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
        if str(error) in ('SERVER_BLACKLISTED', 'MAINTENANCE_MODE'):
            return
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


@shopadmin.error
@shopadmin_setprice.error
@shopadmin_toggle.error
@shopadmin_resetprices.error
@shopadmin_active.error
@shopadmin_revoke.error
async def shopadmin_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return await send_econ_error(
            ctx,
            "🔒 Hanya Administrator server atau Owner bot yang dapat mengelola Shop."
        )
    if isinstance(error, commands.MissingRequiredArgument):
        return await send_econ_error(
            ctx,
            "Format perintah belum lengkap. Ketik `!shopadmin` untuk panduan."
        )
    if isinstance(error, commands.BadArgument):
        return await send_econ_error(
            ctx,
            "Format input tidak valid. Periksa item key, durasi, atau angka."
        )
    logger.exception("ShopAdmin command error: %s", error)
    await send_econ_error(ctx, "Terjadi kesalahan saat menjalankan perintah Shop Admin.")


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



# =========================================
# DAILY QUEST SYSTEM
# =========================================

def build_quest_embed(member: discord.abc.User, quests: list[dict]) -> discord.Embed:
    embed = make_econ_embed(
        "📜 DAILY QUESTS",
        f"Misi harian untuk {member.mention} (reset setiap **00:00 WIB**).",
        color=ECON_COLOR_ACCENT
    )
    claimable_total = 0
    for q in quests:
        prog = q["progress"]
        tgt = q["target"]
        filled = int((prog / tgt) * 8) if tgt > 0 else 0
        bar = "█" * filled + "░" * (8 - filled)
        if q["claimed"]:
            status = "✅ Sudah Diklaim"
        elif prog >= tgt:
            status = "🎁 **Siap Diklaim!**"
            claimable_total += q["reward"]
        else:
            status = "⏳ Dalam Progres"

        embed.add_field(
            name=f"{q['title']} — +{format_cash(q['reward'])}",
            value=f"{q['desc']}\n`[{bar}]` **{prog}/{tgt}** • {status}",
            inline=False
        )

    if claimable_total > 0:
        embed.add_field(
            name="💎 Total Siap Diklaim",
            value=f"**{format_cash(claimable_total)}**",
            inline=False
        )
    embed.set_thumbnail(url=member.display_avatar.url)
    return embed


class QuestClaimView(discord.ui.View):
    def __init__(self, user_id: int, guild_id: int | None, has_claimable: bool):
        super().__init__(timeout=90)
        self.user_id = user_id
        self.guild_id = guild_id
        if not has_claimable:
            self.claim_btn.disabled = True

    @discord.ui.button(label="🎁 Klaim Semua Hadiah", style=discord.ButtonStyle.success)
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message(
                "Tombol klaim ini hanya untuk pemilik misi.",
                ephemeral=True
            )

        qdate = today_jakarta_str()
        now_iso = now_utc().isoformat()
        uid = str(self.user_id)
        gid = str(self.guild_id) if self.guild_id else None

        async with get_user_lock(self.user_id):
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                _ensure_daily_quests_tx(db, uid, qdate, now_iso)
                rows = db.execute(
                    """SELECT quest_key, reward FROM daily_quests
                    WHERE user_id = ? AND quest_date = ? AND progress >= target AND claimed = 0""",
                    (uid, qdate)
                ).fetchall()

                if not rows:
                    return await interaction.response.send_message(
                        "Belum ada misi yang siap diklaim.",
                        ephemeral=True
                    )

                total_reward = sum(int(r["reward"]) for r in rows)
                db.execute(
                    """UPDATE daily_quests
                    SET claimed = 1, updated_at = ?
                    WHERE user_id = ? AND quest_date = ? AND progress >= target AND claimed = 0""",
                    (now_iso, uid, qdate)
                )
                db.execute(
                    """UPDATE economy_accounts
                    SET wallet = wallet + ?, updated_at = ?
                    WHERE user_id = ?""",
                    (total_reward, now_iso, uid)
                )
                acc_row = db.execute(
                    "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                    (uid,)
                ).fetchone()
                _log_econ_tx(
                    db, uid, "quest_reward", total_reward,
                    int(acc_row["wallet"]), int(acc_row["bank"]),
                    f"Klaim {len(rows)} misi harian ({qdate})",
                    guild_id=gid, timestamp=now_iso
                )

        button.disabled = True
        quests = get_user_daily_quests(self.user_id)
        embed = build_quest_embed(interaction.user, quests)
        embed.add_field(
            name="✅ Klaim Berhasil",
            value=f"Anda menerima **+{format_cash(total_reward)}**! Wallet: **{format_cash(int(acc_row['wallet']))}**",
            inline=False
        )
        await interaction.response.edit_message(embed=embed, view=self)


@bot.command(name="quest", aliases=["quests", "misi"])
async def quest_command(ctx):
    '''Lihat progres misi harian dan klaim hadiah AETH Cash.'''
    quests = get_user_daily_quests(ctx.author.id)
    has_claimable = any((q["progress"] >= q["target"] and not q["claimed"]) for q in quests)
    embed = build_quest_embed(ctx.author, quests)
    view = QuestClaimView(ctx.author.id, ctx.guild.id if ctx.guild else None, has_claimable)
    await ctx.send(embed=embed, view=view)


# =========================================
# PVP DUEL MINI GAME
# =========================================

_ACTIVE_DUELS: set[int] = set()


class DuelView(discord.ui.View):
    def __init__(
        self,
        challenger: discord.Member,
        opponent: discord.Member,
        bet: int,
        mode: str,
        guild_id: int
    ):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.mode = mode
        self.guild_id = guild_id
        self.finished = False
        self.message: discord.Message | None = None

    def _cleanup_active(self):
        _ACTIVE_DUELS.discard(self.challenger.id)

    async def on_timeout(self):
        self._cleanup_active()
        if self.finished:
            return
        self.finished = True
        for child in self.children:
            child.disabled = True
        if self.message:
            try:
                embed = make_econ_embed(
                    "⚔️ DUEL KEDALUWARSA",
                    f"Tantangan duel dari {self.challenger.mention} ke {self.opponent.mention} tidak dijawab tepat waktu.",
                    color=ECON_COLOR_DARK
                )
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass

    @discord.ui.button(label="⚔️ Terima Duel", style=discord.ButtonStyle.success)
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message(
                f"Hanya {self.opponent.mention} yang bisa menerima duel ini.",
                ephemeral=True
            )
        if self.finished:
            return await interaction.response.send_message("Duel ini sudah selesai.", ephemeral=True)

        self.finished = True
        self._cleanup_active()
        for child in self.children:
            child.disabled = True

        first_id, second_id = sorted([self.challenger.id, self.opponent.id])
        now_iso = now_utc().isoformat()
        gid = str(self.guild_id)
        qdate = today_jakarta_str()

        async with get_user_lock(first_id):
            async with get_user_lock(second_id):
                with get_db_immediate() as db:
                    c_uid = str(self.challenger.id)
                    o_uid = str(self.opponent.id)
                    _ensure_econ_account_tx(db, c_uid, now_iso)
                    _ensure_econ_account_tx(db, o_uid, now_iso)

                    c_row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (c_uid,)).fetchone()
                    o_row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (o_uid,)).fetchone()

                    if int(c_row["wallet"]) < self.bet:
                        embed = make_econ_embed(
                            "❌ DUEL DIBATALKAN",
                            f"Saldo Wallet {self.challenger.mention} tidak cukup lagi untuk taruhan **{format_cash(self.bet)}**.",
                            color=ECON_COLOR_ERROR
                        )
                        return await interaction.response.edit_message(embed=embed, view=self)

                    if int(o_row["wallet"]) < self.bet:
                        embed = make_econ_embed(
                            "❌ DUEL DIBATALKAN",
                            f"Saldo Wallet {self.opponent.mention} tidak cukup untuk taruhan **{format_cash(self.bet)}**.",
                            color=ECON_COLOR_ERROR
                        )
                        return await interaction.response.edit_message(embed=embed, view=self)

                    # Potong taruhan kedua pemain
                    db.execute(
                        "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?",
                        (self.bet, now_iso, c_uid)
                    )
                    db.execute(
                        "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?",
                        (self.bet, now_iso, o_uid)
                    )

                    # Jalankan RNG adil 50/50
                    if self.mode == "dice":
                        c_roll = SECURE_RNG.randint(1, 6)
                        o_roll = SECURE_RNG.randint(1, 6)
                        while c_roll == o_roll:
                            c_roll = SECURE_RNG.randint(1, 6)
                            o_roll = SECURE_RNG.randint(1, 6)
                        winner = self.challenger if c_roll > o_roll else self.opponent
                        loser = self.opponent if winner.id == self.challenger.id else self.challenger
                        detail_text = (
                            f"🎲 {self.challenger.display_name}: **{c_roll}**\n"
                            f"🎲 {self.opponent.display_name}: **{o_roll}**"
                        )
                    else:
                        winner = SECURE_RNG.choice([self.challenger, self.opponent])
                        loser = self.opponent if winner.id == self.challenger.id else self.challenger
                        coin_side = SECURE_RNG.choice(["Heads", "Tails"])
                        detail_text = f"🪙 Koin mendarat di sisi **{coin_side}** untuk **{winner.display_name}**!"

                    pot = self.bet * 2
                    w_uid = str(winner.id)
                    l_uid = str(loser.id)

                    db.execute(
                        "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                        (pot, now_iso, w_uid)
                    )
                    w_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (w_uid,)).fetchone()
                    l_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (l_uid,)).fetchone()

                    _log_econ_tx(
                        db, w_uid, "duel_win", self.bet,
                        int(w_acc["wallet"]), int(w_acc["bank"]),
                        f"Menang duel ({self.mode}) vs {loser.display_name}",
                        related_user_id=l_uid, guild_id=gid, timestamp=now_iso
                    )
                    _log_econ_tx(
                        db, l_uid, "duel_loss", -self.bet,
                        int(l_acc["wallet"]), int(l_acc["bank"]),
                        f"Kalah duel ({self.mode}) vs {winner.display_name}",
                        related_user_id=w_uid, guild_id=gid, timestamp=now_iso
                    )

                    # Update stats & daily quest
                    for uid_stat, is_win in ((w_uid, True), (l_uid, False)):
                        db.execute(
                            """INSERT INTO economy_game_stats
                            (user_id, game_name, games_played, wins, losses, pushes, total_wagered, total_won, biggest_win, updated_at)
                            VALUES (?, 'duel', 1, ?, ?, 0, ?, ?, ?, ?)
                            ON CONFLICT(user_id, game_name) DO UPDATE SET
                                games_played = games_played + 1,
                                wins = wins + excluded.wins,
                                losses = losses + excluded.losses,
                                total_wagered = total_wagered + excluded.total_wagered,
                                total_won = total_won + excluded.total_won,
                                biggest_win = MAX(biggest_win, excluded.biggest_win),
                                updated_at = excluded.updated_at""",
                            (
                                uid_stat,
                                1 if is_win else 0,
                                0 if is_win else 1,
                                self.bet,
                                pot if is_win else 0,
                                self.bet if is_win else 0,
                                now_iso
                            )
                        )
                        _increment_daily_quest_tx(db, uid_stat, "play_games", 1, qdate, now_iso)

        embed = make_econ_embed(
            f"⚔️ HASIL DUEL • {self.mode.upper()}",
            f"{detail_text}\n\n🏆 Pemenang: {winner.mention} (**+{format_cash(self.bet)}** profit | Total pot **{format_cash(pot)}**)",
            color=ECON_COLOR_ACCENT
        )
        embed.add_field(name=f"💳 Wallet {winner.display_name}", value=format_cash(int(w_acc["wallet"])), inline=True)
        embed.add_field(name=f"💳 Wallet {loser.display_name}", value=format_cash(int(l_acc["wallet"])), inline=True)
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="❌ Tolak / Batal", style=discord.ButtonStyle.danger)
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            return await interaction.response.send_message(
                "Hanya peserta duel yang dapat membatalkan.",
                ephemeral=True
            )
        if self.finished:
            return await interaction.response.send_message("Duel ini sudah selesai.", ephemeral=True)
        self.finished = True
        self._cleanup_active()
        for child in self.children:
            child.disabled = True
        embed = make_econ_embed(
            "❌ DUEL DITOLAK",
            f"{interaction.user.mention} membatalkan/menolak tantangan duel.",
            color=ECON_COLOR_DARK
        )
        await interaction.response.edit_message(embed=embed, view=self)


@bot.command(name="duel", aliases=["pvp"])
async def duel_command(ctx, opponent: discord.Member, jumlah: str, mode: str = "coinflip"):
    '''Tantang member lain duel PvP (coinflip atau dice).'''
    if ctx.guild is None:
        return await ctx.send("Duel hanya bisa dilakukan di dalam server.")
    if opponent.bot:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK VALID", "Kamu tidak bisa menantang bot.", ECON_COLOR_ERROR))
    if opponent.id == ctx.author.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK VALID", "Kamu tidak bisa duel dengan diri sendiri.", ECON_COLOR_ERROR))

    if ctx.author.id in _ACTIVE_DUELS:
        return await ctx.send(embed=make_econ_embed("⏳ DUEL AKTIF", "Selesaikan atau tunggu tantangan duelmu sebelumnya selesai.", ECON_COLOR_DARK))

    mode_clean = mode.strip().casefold()
    if mode_clean in {"cf", "coin", "coinflip"}:
        mode_clean = "coinflip"
    elif mode_clean in {"dadu", "dice"}:
        mode_clean = "dice"
    else:
        return await ctx.send(embed=make_econ_embed("❌ MODE TIDAK VALID", "Pilih mode `coinflip` atau `dice`.\nContoh: `!duel @user 1000 dice`", ECON_COLOR_ERROR))

    c_acc = get_econ_account(ctx.author.id)
    try:
        bet = parse_amount(jumlah, c_acc["wallet"])
    except ValueError as err:
        return await ctx.send(embed=make_econ_embed("❌ INPUT TIDAK VALID", str(err), ECON_COLOR_ERROR))

    if bet < MIN_BET:
        return await ctx.send(embed=make_econ_embed("❌ TARUHAN TERLALU KECIL", f"Taruhan minimal adalah {format_cash(MIN_BET)}.", ECON_COLOR_ERROR))
    if c_acc["wallet"] < bet:
        return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Wallet kamu hanya **{format_cash(c_acc['wallet'])}**.", ECON_COLOR_ERROR))

    o_acc = get_econ_account(opponent.id)
    if o_acc["wallet"] < bet:
        return await ctx.send(embed=make_econ_embed("❌ SALDO LAWAN TIDAK CUKUP", f"Wallet {opponent.display_name} hanya **{format_cash(o_acc['wallet'])}**.", ECON_COLOR_ERROR))

    _ACTIVE_DUELS.add(ctx.author.id)
    embed = make_econ_embed(
        f"⚔️ TANTANGAN DUEL • {mode_clean.upper()}",
        (
            f"{ctx.author.mention} menantang {opponent.mention}!\n\n"
            f"💰 Taruhan: **{format_cash(bet)}** per orang (Total Pot: **{format_cash(bet * 2)}**)\n"
            f"⚖️ Peluang: **50% / 50% Adil**\n\n"
            f"{opponent.mention}, klik **Terima Duel** dalam 60 detik untuk bertarung!"
        ),
        color=ECON_COLOR_PRIMARY
    )
    view = DuelView(ctx.author, opponent, bet, mode_clean, ctx.guild.id)
    msg = await ctx.send(content=opponent.mention, embed=embed, view=view)
    view.message = msg


# =========================================
# LEVEL REWARDS COMMANDS
# =========================================

@bot.group(name="levelreward", aliases=["lr"], invoke_without_command=True)
async def levelreward(ctx):
    '''Lihat bonus AETH Cash dan auto-role per level.'''
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya tersedia di server.")

    with get_db() as db:
        rows = db.execute(
            "SELECT level, role_id FROM level_role_rewards WHERE guild_id = ? ORDER BY level ASC",
            (str(ctx.guild.id),)
        ).fetchall()

    embed = make_econ_embed(
        "✨ LEVEL REWARDS",
        (
            "Setiap naik level dari aktivitas voice, kamu otomatis mendapatkan **AETH Cash**!\n"
            "• Rumus Bonus: `200 + (Level × 50)` AETH Cash (maksimal `5.000` per level)\n"
            "• Contoh: Lv.2 = `300`, Lv.5 = `450`, Lv.10 = `700`"
        ),
        color=ECON_COLOR_ACCENT
    )

    if rows:
        role_lines = []
        for r in rows:
            role = ctx.guild.get_role(int(r["role_id"]))
            role_txt = role.mention if role else f"`Role tidak ditemukan ({r['role_id']})`"
            role_lines.append(f"• **Level {r['level']}** → {role_txt}")
        embed.add_field(name="🏅 Auto-Role Server Ini", value="\n".join(role_lines), inline=False)
    else:
        embed.add_field(
            name="🏅 Auto-Role Server Ini",
            value="Belum ada auto-role yang diatur.\nAdmin bisa menambahkannya dengan `!levelreward set <level> <@role>`.",
            inline=False
        )
    await ctx.send(embed=embed)


@levelreward.command(name="set")
@commands.has_permissions(administrator=True)
async def levelreward_set(ctx, level: int, role: discord.Role):
    '''Atur auto-role untuk level tertentu (Admin).'''
    if level < 2 or level > 500:
        return await ctx.send(embed=make_econ_embed("❌ LEVEL TIDAK VALID", "Level harus antara `2` sampai `500`.", ECON_COLOR_ERROR))
    if role.is_default() or role.managed:
        return await ctx.send(embed=make_econ_embed("❌ ROLE TIDAK VALID", "Pilih role biasa yang dapat dikelola bot.", ECON_COLOR_ERROR))

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO level_role_rewards (guild_id, level, role_id, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, level) DO UPDATE SET
                role_id = excluded.role_id,
                created_at = excluded.created_at""",
            (str(ctx.guild.id), level, str(role.id), now_iso)
        )

    embed = make_econ_embed(
        "✅ AUTO-ROLE TERSIMPAN",
        f"Member yang mencapai **Level {level}** akan otomatis mendapatkan role {role.mention}.",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


@levelreward.command(name="remove", aliases=["del", "hapus"])
@commands.has_permissions(administrator=True)
async def levelreward_remove(ctx, level: int):
    '''Hapus auto-role pada level tertentu (Admin).'''
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM level_role_rewards WHERE guild_id = ? AND level = ?",
            (str(ctx.guild.id), level)
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Tidak ada auto-role di **Level {level}**.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ AUTO-ROLE DIHAPUS", f"Auto-role untuk **Level {level}** telah dihapus.", ECON_COLOR_ACCENT))


# =========================================
# TICKET SYSTEM (CONFIGURABLE HANDLERS)
# =========================================

def _parse_id_csv(raw: str) -> list[int]:
    if not raw:
        return []
    return [int(x) for x in raw.split(",") if x.strip().isdigit()]


def _format_id_csv(ids: list[int]) -> str:
    seen = []
    for i in ids:
        if i not in seen:
            seen.append(i)
    return ",".join(str(i) for i in seen)


def _get_ticket_config(config_id: int) -> dict | None:
    with get_db() as db:
        row = db.execute("SELECT * FROM ticket_configs WHERE id = ?", (config_id,)).fetchone()
    return dict(row) if row else None


def _is_ticket_handler(member: discord.Member, config: dict | None) -> bool:
    if member.guild_permissions.administrator:
        return True
    if not config:
        return False
    h_users = _parse_id_csv(config.get("handler_user_ids", ""))
    if member.id in h_users:
        return True
    h_roles = set(_parse_id_csv(config.get("handler_role_ids", "")))
    return any(r.id in h_roles for r in member.roles)


def _format_handler_mentions(guild: discord.Guild, config: dict) -> str:
    mentions = []
    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        m = guild.get_member(uid)
        mentions.append(m.mention if m else f"<@{uid}>")
    for rid in _parse_id_csv(config.get("handler_role_ids", "")):
        r = guild.get_role(rid)
        mentions.append(r.mention if r else f"<@&{rid}>")
    return " ".join(mentions) if mentions else "Server Admin"



def _get_ticket_guild_settings(guild_id: int) -> dict:
    with get_db() as db:
        row = db.execute(
            "SELECT transcript_channel_id, testimonial_channel_id FROM ticket_guild_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()
    if not row:
        return {"transcript_channel_id": None, "testimonial_channel_id": None}
    return dict(row)


class TicketTestimonialModal(discord.ui.Modal, title="⭐ Kirim Testimoni Order"):
    def __init__(self, guild_id: int, ticket_id: int):
        super().__init__()
        self.guild_id = guild_id
        self.ticket_id = ticket_id
        self.rating_input = discord.ui.TextInput(
            label="Rating (1 sampai 5)",
            placeholder="Contoh: 5",
            required=True,
            max_length=1
        )
        self.review_input = discord.ui.TextInput(
            label="Testimoni / Ulasan Anda",
            style=discord.TextStyle.paragraph,
            placeholder="Pelayanan cepat dan amanah...",
            required=True,
            max_length=500
        )
        self.add_item(self.rating_input)
        self.add_item(self.review_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw_rating = self.rating_input.value.strip()
        if not raw_rating.isdigit() or not (1 <= int(raw_rating) <= 5):
            return await interaction.response.send_message(
                "Rating harus berupa angka `1` sampai `5`.",
                ephemeral=True
            )
        rating = int(raw_rating)
        stars = "⭐" * rating + "☆" * (5 - rating)
        guild = bot.get_guild(self.guild_id)
        if guild is None:
            return await interaction.response.send_message("Server tidak ditemukan.", ephemeral=True)

        g_settings = _get_ticket_guild_settings(self.guild_id)
        testi_ch_id = g_settings.get("testimonial_channel_id")
        if not testi_ch_id:
            return await interaction.response.send_message("Channel testimoni belum diatur oleh admin.", ephemeral=True)
        testi_ch = guild.get_channel(int(testi_ch_id))
        if testi_ch is None:
            return await interaction.response.send_message("Channel testimoni tidak ditemukan.", ephemeral=True)

        with get_db_immediate() as db:
            t_row = db.execute("SELECT reviewed, config_id FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
            if t_row and int(t_row["reviewed"]) == 1:
                return await interaction.response.send_message("Kamu sudah mengirim testimoni untuk ticket ini.", ephemeral=True)
            db.execute("UPDATE tickets SET reviewed = 1 WHERE id = ?", (self.ticket_id,))

        cfg = _get_ticket_config(int(t_row["config_id"])) if t_row else None
        cat_label = cfg["label"] if cfg else "Order"

        embed = make_econ_embed(
            f"⭐ TESTIMONI BARU • {cat_label.upper()}",
            f"**Rating:** {stars} (`{rating}/5`)\n\n> {self.review_input.value.strip()}",
            color=ECON_COLOR_ACCENT
        )
        embed.add_field(name="Pembeli", value=interaction.user.mention, inline=True)
        embed.add_field(name="Ticket", value=f"`#{self.ticket_id}`", inline=True)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text="ΛΞTHERBØT • Verified Customer Review")

        await testi_ch.send(embed=embed)
        await interaction.response.send_message("✅ Terima kasih! Testimoni kamu sudah dikirim.", ephemeral=True)


class TicketTestimonialButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:review:(?P<guild_id>\d+):(?P<ticket_id>\d+)"
):
    def __init__(self, guild_id: int, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="⭐ Beri Testimoni",
                style=discord.ButtonStyle.primary,
                custom_id=f"aetherbot_ticket:review:{guild_id}:{ticket_id}"
            )
        )
        self.guild_id = guild_id
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("guild_id")), int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        with get_db() as db:
            t_row = db.execute("SELECT reviewed FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if t_row and int(t_row["reviewed"]) == 1:
            return await interaction.response.send_message("Kamu sudah mengirim testimoni untuk ticket ini.", ephemeral=True)
        await interaction.response.send_modal(TicketTestimonialModal(self.guild_id, self.ticket_id))


async def _finalize_close_ticket(guild: discord.Guild, channel: discord.TextChannel, closer: discord.Member, t_row: dict):
    ticket_id = int(t_row["id"])
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE tickets SET status = 'closed', closed_at = ?, closed_by = ? WHERE id = ?",
            (now_iso, str(closer.id), ticket_id)
        )

    g_settings = _get_ticket_guild_settings(guild.id)
    trans_ch_id = g_settings.get("transcript_channel_id")
    testi_ch_id = g_settings.get("testimonial_channel_id")

    if trans_ch_id:
        trans_ch = guild.get_channel(int(trans_ch_id))
        if trans_ch is not None:
            try:
                lines = [
                    f"=== ΛΞTHERBØT TICKET TRANSCRIPT #{ticket_id} ===",
                    f"Server   : {guild.name}",
                    f"Channel  : #{channel.name}",
                    f"Opener   : {t_row['opener_id']}",
                    f"Claimed  : {t_row.get('claimed_by') or '-'}",
                    f"ClosedBy : {closer} ({closer.id})",
                    "=" * 48,
                    ""
                ]
                msg_count = 0
                async for m in channel.history(limit=500, oldest_first=True):
                    ts_str = m.created_at.astimezone(JAKARTA).strftime("%Y-%m-%d %H:%M:%S")
                    content = m.content or ("[Embed/Attachment]" if (m.embeds or m.attachments) else "")
                    lines.append(f"[{ts_str}] {m.author.display_name} (@{m.author.name}): {content}")
                    for att in m.attachments:
                        lines.append(f"    [Attachment] {att.url}")
                    msg_count += 1

                buf = io.BytesIO("\n".join(lines).encode("utf-8"))
                buf.seek(0)
                t_embed = make_econ_embed(
                    f"📄 TRANSCRIPT TICKET #{ticket_id}",
                    (
                        f"• **Pembuka:** <@{t_row['opener_id']}>\n"
                        f"• **Ditutup oleh:** {closer.mention}\n"
                        f"• **Total Pesan:** {msg_count} pesan"
                    ),
                    color=ECON_COLOR_PRIMARY
                )
                await trans_ch.send(
                    embed=t_embed,
                    file=discord.File(buf, filename=f"transcript-ticket-{ticket_id}.txt")
                )
            except Exception:
                logger.exception("Failed saving transcript for ticket #%s", ticket_id)

    if testi_ch_id:
        opener = guild.get_member(int(t_row["opener_id"]))
        if opener and not opener.bot:
            try:
                dm_embed = make_econ_embed(
                    f"⭐ TERIMA KASIH • TICKET #{ticket_id}",
                    (
                        f"Ticket kamu di **{guild.name}** telah selesai.\n"
                        "Jika berkenan, klik tombol di bawah untuk memberikan rating & testimoni!"
                    ),
                    color=ECON_COLOR_ACCENT
                )
                dm_view = discord.ui.View(timeout=None)
                dm_view.add_item(TicketTestimonialButton(guild.id, ticket_id))
                await opener.send(embed=dm_embed, view=dm_view)
            except (discord.Forbidden, discord.HTTPException):
                pass

    await asyncio.sleep(5)
    try:
        await channel.delete(reason=f"Ticket #{ticket_id} ditutup oleh {closer}")
    except discord.HTTPException:
        pass


class TicketCloseButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:close:(?P<ticket_id>\d+)"
):
    def __init__(self, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="🔒 Tutup Ticket",
                style=discord.ButtonStyle.danger,
                custom_id=f"aetherbot_ticket:close:{ticket_id}"
            )
        )
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            t_row = db.execute("SELECT * FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if not t_row:
            return await interaction.response.send_message("Data ticket tidak ditemukan.", ephemeral=True)

        config = _get_ticket_config(int(t_row["config_id"]))
        is_opener = interaction.user.id == int(t_row["opener_id"])
        if not (is_opener or _is_ticket_handler(interaction.user, config)):
            return await interaction.response.send_message(
                "Hanya pembuat ticket, petugas handler, atau Admin yang bisa menutup ticket ini.",
                ephemeral=True
            )

        await interaction.response.send_message(
            embed=make_econ_embed(
                "🔒 TICKET DITUTUP",
                f"Ticket ditutup oleh {interaction.user.mention}. Menyimpan transcript & menghapus channel dalam **5 detik**...",
                color=ECON_COLOR_ERROR
            )
        )
        await _finalize_close_ticket(interaction.guild, interaction.channel, interaction.user, dict(t_row))


class TicketClaimButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:claim:(?P<ticket_id>\d+)"
):
    def __init__(self, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="✋ Ambil Ticket",
                style=discord.ButtonStyle.primary,
                custom_id=f"aetherbot_ticket:claim:{ticket_id}"
            )
        )
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            t_row = db.execute("SELECT * FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if not t_row:
            return await interaction.response.send_message("Data ticket tidak ditemukan.", ephemeral=True)

        config = _get_ticket_config(int(t_row["config_id"]))
        if not _is_ticket_handler(interaction.user, config):
            return await interaction.response.send_message(
                "Hanya petugas handler yang ditunjuk atau Admin yang bisa mengambil ticket ini.",
                ephemeral=True
            )

        with get_db_immediate() as db:
            db.execute(
                "UPDATE tickets SET claimed_by = ? WHERE id = ?",
                (str(interaction.user.id), self.ticket_id)
            )

        await interaction.response.send_message(
            embed=make_econ_embed(
                "✋ TICKET DIAMBIL",
                f"Ticket ini sekarang ditangani oleh {interaction.user.mention}.",
                color=ECON_COLOR_ACCENT
            )
        )


class TicketOpenButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:open:(?P<config_id>\d+)"
):
    def __init__(self, config_id: int, label: str = "Buat Ticket"):
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji="🎫",
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_ticket:open:{config_id}"
            )
        )
        self.config_id = config_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("config_id")), label=item.label or "Buat Ticket")

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        guild = interaction.guild
        config = _get_ticket_config(self.config_id)
        if not config or int(config["guild_id"]) != guild.id:
            return await interaction.response.send_message(
                "Konfigurasi ticket ini sudah tidak tersedia.",
                ephemeral=True
            )

        if int(config.get("form_enabled", 0)) == 1:
            return await interaction.response.send_modal(TicketOrderModal(config))

        await interaction.response.defer(ephemeral=True)
        await _create_ticket_channel(interaction, config, order_details=None)


class TicketOrderModal(discord.ui.Modal):
    def __init__(self, config: dict):
        super().__init__(title=f"Form Order • {config['label']}"[:45])
        self.config = config
        self.account_input = discord.ui.TextInput(
            label="Username / Nama Akun",
            placeholder="Contoh: @username_roblox (Display Name)",
            required=True,
            max_length=100
        )
        self.amount_input = discord.ui.TextInput(
            label="Jumlah / Item yang Dipesan",
            placeholder="Contoh: 500 Robux / Paket 1 Bulan",
            required=True,
            max_length=120
        )
        self.payment_input = discord.ui.TextInput(
            label="Metode Pembayaran",
            placeholder="Contoh: QRIS / DANA / GoPay / BCA",
            required=True,
            max_length=80
        )
        self.notes_input = discord.ui.TextInput(
            label="Catatan Tambahan (Opsional)",
            style=discord.TextStyle.paragraph,
            placeholder="Tambahkan catatan jika ada...",
            required=False,
            max_length=400
        )
        self.add_item(self.account_input)
        self.add_item(self.amount_input)
        self.add_item(self.payment_input)
        self.add_item(self.notes_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        details = {
            "akun": self.account_input.value.strip(),
            "jumlah": self.amount_input.value.strip(),
            "metode": self.payment_input.value.strip(),
            "catatan": self.notes_input.value.strip() or "-",
        }
        await _create_ticket_channel(interaction, self.config, order_details=details)


async def _create_ticket_channel(interaction: discord.Interaction, config: dict, order_details: dict | None = None):
    guild = interaction.guild
    member = interaction.user
    config_id = int(config["id"])

    # Cek apakah user masih punya ticket open untuk config ini
    with get_db() as db:
        existing_rows = db.execute(
            """SELECT id, channel_id FROM tickets
            WHERE guild_id = ? AND config_id = ? AND opener_id = ? AND status = 'open'""",
            (str(guild.id), config_id, str(member.id))
        ).fetchall()

    for er in existing_rows:
        ch = guild.get_channel(int(er["channel_id"]))
        if ch is not None:
            return await interaction.followup.send(
                f"Kamu sudah memiliki ticket aktif untuk kategori ini: {ch.mention}",
                ephemeral=True
            )
        with get_db_immediate() as db:
            db.execute("UPDATE tickets SET status = 'closed' WHERE id = ?", (er["id"],))

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True,
            read_message_history=True, attach_files=True, embed_links=True
        ),
        member: discord.PermissionOverwrite(
            view_channel=True, send_messages=True,
            read_message_history=True, attach_files=True, embed_links=True
        ),
    }

    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        h_member = guild.get_member(uid)
        if h_member:
            overwrites[h_member] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True,
                embed_links=True, manage_messages=True
            )

    for rid in _parse_id_csv(config.get("handler_role_ids", "")):
        h_role = guild.get_role(rid)
        if h_role:
            overwrites[h_role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True,
                embed_links=True, manage_messages=True
            )

    category = None
    if config.get("category_id"):
        cat = guild.get_channel(int(config["category_id"]))
        if isinstance(cat, discord.CategoryChannel):
            category = cat

    slug = re.sub(r"[^a-z0-9]+", "-", config["label"].casefold()).strip("-")[:18] or "ticket"
    user_slug = re.sub(r"[^a-z0-9]+", "-", member.name.casefold()).strip("-")[:14] or "user"
    ch_name = f"ticket-{slug}-{user_slug}"

    try:
        ticket_ch = await guild.create_text_channel(
            name=ch_name,
            category=category,
            overwrites=overwrites,
            reason=f"ΛΞTHERBØT Ticket ({config['label']}) oleh {member}"
        )
    except discord.HTTPException as err:
        return await interaction.followup.send(
            f"Gagal membuat channel ticket (pastikan bot punya izin Manage Channels): {err}",
            ephemeral=True
        )

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO tickets
            (guild_id, config_id, channel_id, opener_id, status, created_at)
            VALUES (?, ?, ?, ?, 'open', ?)""",
            (str(guild.id), config_id, str(ticket_ch.id), str(member.id), now_iso)
        )
        ticket_id = cur.lastrowid

    handler_mentions = _format_handler_mentions(guild, config)
    embed = make_econ_embed(
        f"🎫 TICKET #{ticket_id} • {config['label'].upper()}",
        (
            f"Halo {member.mention}!\n\n"
            f"{config['welcome_note']}\n\n"
            f"**Petugas Terkait:** {handler_mentions}"
        ),
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="Pembuka Ticket", value=member.mention, inline=True)
    embed.add_field(name="Kategori", value=config["label"], inline=True)

    if order_details:
        embed.add_field(
            name="📋 Detail Form Order",
            value=(
                f"• **Username / Akun:** `{order_details['akun']}`\n"
                f"• **Pesanan:** `{order_details['jumlah']}`\n"
                f"• **Pembayaran:** `{order_details['metode']}`\n"
                f"• **Catatan:** {order_details['catatan']}"
            ),
            inline=False
        )

    embed.set_footer(text="ΛΞTHERBØT • Ticket System")

    ctrl_view = discord.ui.View(timeout=None)
    ctrl_view.add_item(TicketClaimButton(ticket_id))
    ctrl_view.add_item(TicketCloseButton(ticket_id))

    await ticket_ch.send(
        content=f"{member.mention} {handler_mentions}".strip(),
        embed=embed,
        view=ctrl_view,
        allowed_mentions=discord.AllowedMentions(users=True, roles=True)
    )

    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        h_member = guild.get_member(uid)
        if h_member and not h_member.bot and h_member.id != member.id:
            try:
                dm_desc = (
                    f"**Pembuka:** {member.mention} (`{member.display_name}`)\n"
                    f"**Server:** {guild.name}\n"
                    f"**Channel:** {ticket_ch.mention}"
                )
                if order_details:
                    dm_desc += (
                        f"\n**Akun:** `{order_details['akun']}`\n"
                        f"**Pesanan:** `{order_details['jumlah']}` ({order_details['metode']})"
                    )
                dm_embed = make_econ_embed(
                    f"🔔 TICKET BARU #{ticket_id} • {config['label'].upper()}",
                    dm_desc,
                    color=ECON_COLOR_ACCENT
                )
                await h_member.send(embed=dm_embed)
            except (discord.Forbidden, discord.HTTPException):
                pass

    await interaction.followup.send(
        f"✅ Ticket kamu berhasil dibuat: {ticket_ch.mention}",
        ephemeral=True
    )


@bot.group(name="ticketadmin", aliases=["tadmin"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def ticketadmin(ctx):
    '''Pengaturan Ticket System & siapa petugas handler-nya (Admin).'''
    if ctx.guild is None:
        return
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM ticket_configs WHERE guild_id = ? ORDER BY id ASC",
            (str(ctx.guild.id),)
        ).fetchall()

    embed = make_econ_embed(
        "🎫 ΛΞTHERBØT TICKET ADMIN",
        "Atur kategori ticket dan siapa saja (User/Role) yang otomatis masuk ke channel privat ticket.",
        color=ECON_COLOR_PRIMARY
    )
    if rows:
        for r in rows:
            cfg = dict(r)
            handlers = _format_handler_mentions(ctx.guild, cfg)
            cat_txt = f"<#{cfg['category_id']}>" if cfg["category_id"] else "Tidak ada"
            embed.add_field(
                name=f"ID `{cfg['id']}` — {cfg['label']}",
                value=f"• **Handler Privat:** {handlers}\n• **Category:** {cat_txt}",
                inline=False
            )
    else:
        embed.add_field(
            name="Belum Ada Kategori Ticket",
            value="Buat kategori dulu dengan `!ticketadmin create Order Robux`",
            inline=False
        )

    embed.add_field(
        name="Cara Setup Cepat",
        value=(
            "1. `!ticketadmin create <nama>` — Buat tombol ticket\n"
            "2. `!ticketadmin sethandler <id> @user/@role ...` — Set siapa yang masuk channel privat\n"
            "3. `!ticketadmin category <id> <#category/none>` — (Opsional) Set folder kategori\n"
            "4. `!ticketadmin note <id> <pesan>` — (Opsional) Pesan sambutan di dalam ticket\n"
            "5. `!ticketadmin panel [#channel] [id...]` — Kirim panel tombol ticket\n"
            "6. `!ticketadmin announce <id> [#channel] <judul> | <isi>` — Kirim pengumuman + tombol ticket\n"
            "• Tambahan: `addhandler`, `removehandler`, `delete`"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@ticketadmin.command(name="create")
@commands.has_permissions(administrator=True)
async def ticketadmin_create(ctx, *, label: str):
    '''Buat kategori tombol ticket baru.'''
    clean_label = label.strip()[:40]
    if not clean_label:
        return await ctx.send(embed=make_econ_embed("❌ LABEL KOSONG", "Masukkan nama ticket.", ECON_COLOR_ERROR))

    now_iso = now_utc().isoformat()
    try:
        with get_db_immediate() as db:
            cur = db.execute(
                """INSERT INTO ticket_configs (guild_id, label, created_at, updated_at)
                VALUES (?, ?, ?, ?)""",
                (str(ctx.guild.id), clean_label, now_iso, now_iso)
            )
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return await ctx.send(embed=make_econ_embed("❌ SUDAH ADA", f"Kategori `{clean_label}` sudah ada di server ini.", ECON_COLOR_ERROR))

    await ctx.send(embed=make_econ_embed(
        "✅ KATEGORI TICKET DIBUAT",
        (
            f"ID: **`{new_id}`** | Label: **{clean_label}**\n\n"
            f"Langkah berikutnya, atur petugasnya:\n"
            f"`!ticketadmin sethandler {new_id} @Seller @RoleStaff`"
        ),
        color=ECON_COLOR_ACCENT
    ))


def _extract_mentions_from_ctx(ctx) -> tuple[list[int], list[int]]:
    u_ids = [m.id for m in ctx.message.mentions]
    r_ids = [r.id for r in ctx.message.role_mentions if not r.is_default()]
    return u_ids, r_ids


@ticketadmin.command(name="sethandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_sethandler(ctx, config_id: int, *, targets: str = ""):
    '''Setel user/role yang mendapat akses privat pada ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed(
            "❌ MENTION PETUGAS",
            "Mention minimal satu `@user` atau `@role`.\nContoh: `!ticketadmin sethandler 1 @SellerRobux @Staff`",
            ECON_COLOR_ERROR
        ))

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """UPDATE ticket_configs
            SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ?
            WHERE id = ?""",
            (_format_id_csv(u_ids), _format_id_csv(r_ids), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER TICKET DIPERBARUI",
        f"Ticket **{updated['label']}** (`ID {config_id}`) sekarang privat bersama:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="addhandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_addhandler(ctx, config_id: int, *, targets: str = ""):
    '''Tambahkan user/role ke daftar handler ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed("❌ MENTION PETUGAS", "Mention `@user` atau `@role` yang ingin ditambahkan.", ECON_COLOR_ERROR))

    merged_u = _parse_id_csv(cfg["handler_user_ids"]) + u_ids
    merged_r = _parse_id_csv(cfg["handler_role_ids"]) + r_ids
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ? WHERE id = ?",
            (_format_id_csv(merged_u), _format_id_csv(merged_r), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER DITAMBAHKAN",
        f"Handler aktif untuk **{updated['label']}**:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="removehandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_removehandler(ctx, config_id: int, *, targets: str = ""):
    '''Hapus user/role dari daftar handler ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed("❌ MENTION PETUGAS", "Mention `@user` atau `@role` yang ingin dihapus.", ECON_COLOR_ERROR))

    rem_u = [x for x in _parse_id_csv(cfg["handler_user_ids"]) if x not in set(u_ids)]
    rem_r = [x for x in _parse_id_csv(cfg["handler_role_ids"]) if x not in set(r_ids)]
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ? WHERE id = ?",
            (_format_id_csv(rem_u), _format_id_csv(rem_r), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER DIHAPUS",
        f"Handler tersisa untuk **{updated['label']}**:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="category")
@commands.has_permissions(administrator=True)
async def ticketadmin_category(ctx, config_id: int, category: discord.CategoryChannel | None = None):
    '''Atur folder Category Discord tempat channel ticket dibuat.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    cat_id = str(category.id) if category else None
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET category_id = ?, updated_at = ? WHERE id = ?",
            (cat_id, now_utc().isoformat(), config_id)
        )
    cat_name = category.name if category else "Tidak ada (Top-level)"
    await ctx.send(embed=make_econ_embed(
        "✅ CATEGORY DIPERBARUI",
        f"Ticket **{cfg['label']}** akan dibuat di kategori: **{cat_name}**.",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="note")
@commands.has_permissions(administrator=True)
async def ticketadmin_note(ctx, config_id: int, *, pesan: str):
    '''Atur pesan sambutan di dalam channel ticket saat dibuka.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET welcome_note = ?, updated_at = ? WHERE id = ?",
            (pesan[:1000], now_utc().isoformat(), config_id)
        )
    await ctx.send(embed=make_econ_embed("✅ PESAN SAMBUTAN DISIMPAN", f"Pesan di dalam ticket **{cfg['label']}** telah diperbarui.", color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="panel")
@commands.has_permissions(administrator=True)
async def ticketadmin_panel(ctx, channel: discord.TextChannel = None, *config_ids: int):
    '''Kirim panel tombol ticket ke channel.'''
    target_ch = channel or ctx.channel
    with get_db() as db:
        if config_ids:
            placeholders = ",".join("?" for _ in config_ids)
            rows = db.execute(
                f"SELECT * FROM ticket_configs WHERE guild_id = ? AND id IN ({placeholders}) ORDER BY id ASC",
                (str(ctx.guild.id), *config_ids)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM ticket_configs WHERE guild_id = ? ORDER BY id ASC LIMIT 5",
                (str(ctx.guild.id),)
            ).fetchall()

    if not rows:
        return await ctx.send(embed=make_econ_embed(
            "❌ BELUM ADA KATEGORI TICKET",
            "Buat dulu dengan `!ticketadmin create <nama>`.",
            ECON_COLOR_ERROR
        ))

    view = discord.ui.View(timeout=None)
    desc_lines = ["Klik tombol di bawah sesuai keperluan Anda untuk membuka **channel privat** bersama petugas terkait:\n"]
    for r in rows[:5]:
        cfg = dict(r)
        handlers = _format_handler_mentions(ctx.guild, cfg)
        desc_lines.append(f"• **{cfg['label']}** — Dilayani oleh: {handlers}")
        view.add_item(TicketOpenButton(int(cfg["id"]), cfg["label"]))

    embed = make_econ_embed(
        "🎫 TICKET CENTER • ORDER & SUPPORT",
        "\n".join(desc_lines),
        color=ECON_COLOR_ACCENT
    )
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
    embed.set_footer(text="ΛΞTHERBØT • Ticket System")

    await target_ch.send(embed=embed, view=view)
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ PANEL TERKIRIM", f"Panel ticket berhasil dikirim ke {target_ch.mention}.", color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="announce", aliases=["post"])
@commands.has_permissions(administrator=True)
async def ticketadmin_announce(
    ctx,
    config_id: int,
    channel: discord.TextChannel | None = None,
    *,
    konten: str
):
    """Kirim pengumuman custom (misal Update Robux) dengan tombol buka ticket di bawahnya."""
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    target_ch = channel or ctx.channel
    if "|" in konten:
        raw_title, raw_body = konten.split("|", 1)
        title = raw_title.strip()[:256] or f"📢 {cfg['label'].upper()}"
        body = raw_body.strip()
    else:
        lines = konten.strip().splitlines()
        if len(lines) > 1:
            title = lines[0].strip()[:256]
            body = "\n".join(lines[1:]).strip()
        else:
            title = f"📢 {cfg['label'].upper()}"
            body = konten.strip()

    if not body:
        return await ctx.send(embed=make_econ_embed("❌ ISI KOSONG", "Masukkan isi pengumuman setelah judul.", ECON_COLOR_ERROR))

    embed = make_econ_embed(title, body[:4000], color=ECON_COLOR_ACCENT)
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
    embed.set_footer(text=f"ΛΞTHERBØT • Klik tombol di bawah untuk {cfg['label']}")

    view = discord.ui.View(timeout=None)
    view.add_item(TicketOpenButton(int(cfg["id"]), cfg["label"]))

    await target_ch.send(embed=embed, view=view)
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed(
            "✅ PENGUMUMAN + TOMBOL TICKET TERKIRIM",
            f"Berhasil dikirim ke {target_ch.mention} dengan tombol **{cfg['label']}**.",
            color=ECON_COLOR_ACCENT
        ))


@ticketadmin.command(name="form")
@commands.has_permissions(administrator=True)
async def ticketadmin_form(ctx, config_id: int, mode: str = "toggle"):
    """Aktifkan atau nonaktifkan Form Order Popup saat tombol ticket diklik."""
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    m = mode.strip().casefold()
    if m in {"on", "1", "aktif", "enable"}:
        val = 1
    elif m in {"off", "0", "nonaktif", "disable"}:
        val = 0
    else:
        val = 0 if int(cfg.get("form_enabled", 0)) == 1 else 1

    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET form_enabled = ?, updated_at = ? WHERE id = ?",
            (val, now_utc().isoformat(), config_id)
        )
    status_txt = "**AKTIF** (muncul popup Form Order)" if val else "**NONAKTIF** (langsung buka channel)"
    await ctx.send(embed=make_econ_embed(
        "✅ FORM ORDER TICKET DIPERBARUI",
        f"Form Order untuk **{cfg['label']}** (`ID {config_id}`) sekarang {status_txt}.",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="transcript")
@commands.has_permissions(administrator=True)
async def ticketadmin_transcript(ctx, channel: discord.TextChannel | None = None):
    """Atur channel arsip transcript (.txt) saat ticket ditutup (kosongkan untuk nonaktif)."""
    ch_id = str(channel.id) if channel else None
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO ticket_guild_settings (guild_id, transcript_channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                transcript_channel_id = excluded.transcript_channel_id,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_iso)
        )
    msg = f"Transcript ticket akan dikirim ke {channel.mention}." if channel else "Arsip transcript ticket dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ TRANSCRIPT TICKET", msg, color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="testimoni", aliases=["testimonial", "review"])
@commands.has_permissions(administrator=True)
async def ticketadmin_testimoni(ctx, channel: discord.TextChannel | None = None):
    """Atur channel testimoni pembeli setelah ticket selesai (kosongkan untuk nonaktif)."""
    ch_id = str(channel.id) if channel else None
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO ticket_guild_settings (guild_id, testimonial_channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                testimonial_channel_id = excluded.testimonial_channel_id,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_iso)
        )
    msg = f"Testimoni pembeli akan dikirim ke {channel.mention}." if channel else "Fitur testimoni ticket dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ TESTIMONI TICKET", msg, color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="delete", aliases=["hapus"])
@commands.has_permissions(administrator=True)
async def ticketadmin_delete(ctx, config_id: int):
    '''Hapus kategori ticket berdasarkan ID.'''
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM ticket_configs WHERE guild_id = ? AND id = ?",
            (str(ctx.guild.id), config_id)
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ KATEGORI DIHAPUS", f"Ticket ID `{config_id}` telah dihapus.", ECON_COLOR_ACCENT))


@bot.group(name="ticket", invoke_without_command=True)
async def ticket_cmd(ctx):
    '''Perintah untuk mengelola channel ticket yang sedang dibuka.'''
    await ctx.send(embed=make_econ_embed(
        "🎫 TICKET COMMANDS",
        (
            "`!ticket close` — Tutup channel ticket ini\n"
            "`!ticket add @user` — Tambah orang ke channel ticket ini\n"
            "`!ticket remove @user` — Keluarkan orang dari channel ticket ini\n\n"
            "Admin: gunakan `!ticketadmin` untuk mengatur panel & petugas."
        ),
        color=ECON_COLOR_PRIMARY
    ))


def _get_open_ticket_by_channel(channel_id: int) -> dict | None:
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM tickets WHERE channel_id = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
            (str(channel_id),)
        ).fetchone()
    return dict(row) if row else None


@ticket_cmd.command(name="close")
async def ticket_close(ctx):
    '''Tutup channel ticket yang sedang aktif.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))

    config = _get_ticket_config(int(t_row["config_id"]))
    is_opener = ctx.author.id == int(t_row["opener_id"])
    if not (is_opener or _is_ticket_handler(ctx.author, config)):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya pembuat ticket, petugas handler, atau Admin yang bisa menutup ticket ini.", ECON_COLOR_ERROR))

    await ctx.send(embed=make_econ_embed("🔒 TICKET DITUTUP", f"Ticket ditutup oleh {ctx.author.mention}. Menyimpan transcript & menghapus channel dalam **5 detik**...", color=ECON_COLOR_ERROR))
    await _finalize_close_ticket(ctx.guild, ctx.channel, ctx.author, t_row)


@ticket_cmd.command(name="add")
async def ticket_add(ctx, member: discord.Member):
    '''Tambahkan member ke dalam channel ticket ini.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))
    config = _get_ticket_config(int(t_row["config_id"]))
    if not _is_ticket_handler(ctx.author, config):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya petugas handler atau Admin yang bisa menambah member ke ticket.", ECON_COLOR_ERROR))

    await ctx.channel.set_permissions(
        member, view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True
    )
    await ctx.send(embed=make_econ_embed("✅ MEMBER DITAMBAHKAN", f"{member.mention} sekarang dapat mengakses channel ticket ini.", color=ECON_COLOR_ACCENT))


@ticket_cmd.command(name="remove")
async def ticket_remove(ctx, member: discord.Member):
    '''Keluarkan member dari channel ticket ini.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))
    config = _get_ticket_config(int(t_row["config_id"]))
    if not _is_ticket_handler(ctx.author, config):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya petugas handler atau Admin yang bisa mengeluarkan member dari ticket.", ECON_COLOR_ERROR))

    await ctx.channel.set_permissions(member, overwrite=None)
    await ctx.send(embed=make_econ_embed("✅ MEMBER DIKELUARKAN", f"{member.mention} telah dikeluarkan dari channel ticket ini.", color=ECON_COLOR_ACCENT))




# =========================================
# GIVEAWAY SYSTEM
# =========================================

def parse_duration_seconds(raw: str) -> int:
    token = raw.strip().casefold()
    match = re.fullmatch(r"(\d+)\s*([smhd]|detik|menit|jam|hari)", token)
    if not match:
        raise ValueError("Format durasi tidak valid. Contoh: `30s`, `10m`, `2h`, `1d`.")
    val = int(match.group(1))
    unit = match.group(2)
    mult = {
        "s": 1, "detik": 1,
        "m": 60, "menit": 60,
        "h": 3600, "jam": 3600,
        "d": 86400, "hari": 86400,
    }[unit]
    total = val * mult
    if total < 10 or total > 30 * 86400:
        raise ValueError("Durasi giveaway harus antara `10 detik` sampai `30 hari`.")
    return total


def _build_giveaway_embed(
    prize: str,
    host_id: int,
    winner_count: int,
    ends_at: datetime,
    entry_count: int,
    ended: bool = False,
    winner_ids: list[int] = None
) -> discord.Embed:
    ts_unix = int(ends_at.timestamp())
    if not ended:
        embed = make_econ_embed(
            f"🎉 GIVEAWAY • {prize}",
            (
                f"Klik tombol **🎉 Ikut Giveaway** di bawah untuk berpartisipasi!\n\n"
                f"• **Hadiah:** {prize}\n"
                f"• **Jumlah Pemenang:** {winner_count} orang\n"
                f"• **Host:** <@{host_id}>\n"
                f"• **Berakhir:** <t:{ts_unix}:R> (<t:{ts_unix}:f>)\n"
                f"• **Total Peserta:** **{entry_count}**"
            ),
            color=ECON_COLOR_ACCENT
        )
    else:
        winners_txt = ", ".join(f"<@{w}>" for w in (winner_ids or [])) if winner_ids else "Tidak ada peserta"
        embed = make_econ_embed(
            f"🏁 GIVEAWAY SELESAI • {prize}",
            (
                f"• **Hadiah:** {prize}\n"
                f"• **Pemenang:** {winners_txt}\n"
                f"• **Host:** <@{host_id}>\n"
                f"• **Total Peserta:** **{entry_count}**"
            ),
            color=ECON_COLOR_DARK
        )
    embed.set_footer(text="ΛΞTHERBØT • Giveaway System")
    return embed


class GiveawayJoinButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_giveaway:join:(?P<giveaway_id>\d+)"
):
    def __init__(self, giveaway_id: int):
        super().__init__(
            discord.ui.Button(
                label="🎉 Ikut Giveaway",
                style=discord.ButtonStyle.success,
                custom_id=f"aetherbot_giveaway:join:{giveaway_id}"
            )
        )
        self.giveaway_id = giveaway_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("giveaway_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            g_row = db.execute("SELECT * FROM giveaways WHERE id = ?", (self.giveaway_id,)).fetchone()
        if not g_row:
            return await interaction.response.send_message("Giveaway tidak ditemukan.", ephemeral=True)
        if int(g_row["ended"]) == 1:
            return await interaction.response.send_message("Giveaway ini sudah berakhir.", ephemeral=True)

        now_iso = now_utc().isoformat()
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            exists = db.execute(
                "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                (self.giveaway_id, uid)
            ).fetchone()
            if exists:
                db.execute(
                    "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                    (self.giveaway_id, uid)
                )
                joined = False
            else:
                db.execute(
                    "INSERT INTO giveaway_entries (giveaway_id, user_id, joined_at) VALUES (?, ?, ?)",
                    (self.giveaway_id, uid, now_iso)
                )
                joined = True
            count_row = db.execute(
                "SELECT COUNT(*) AS cnt FROM giveaway_entries WHERE giveaway_id = ?",
                (self.giveaway_id,)
            ).fetchone()
            entry_count = int(count_row["cnt"])

        ends_at = datetime.fromisoformat(g_row["ends_at"])
        embed = _build_giveaway_embed(
            g_row["prize"], int(g_row["host_id"]), int(g_row["winner_count"]),
            ends_at, entry_count, ended=False
        )
        try:
            await interaction.message.edit(embed=embed)
        except discord.HTTPException:
            pass

        msg = "✅ Kamu berhasil terdaftar di giveaway ini!" if joined else "ℹ️ Kamu keluar dari giveaway ini."
        await interaction.response.send_message(msg, ephemeral=True)


async def _finalize_giveaway(g_row) -> list[int]:
    gid_db = int(g_row["id"])
    with get_db_immediate() as db:
        fresh = db.execute("SELECT * FROM giveaways WHERE id = ?", (gid_db,)).fetchone()
        if not fresh or int(fresh["ended"]) == 1:
            return []
        entries = db.execute(
            "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
            (gid_db,)
        ).fetchall()
        pool = [int(e["user_id"]) for e in entries]
        w_count = min(int(fresh["winner_count"]), len(pool))
        winners = SECURE_RNG.sample(pool, w_count) if w_count > 0 else []
        winners_csv = ",".join(str(w) for w in winners)
        db.execute(
            "UPDATE giveaways SET ended = 1, winner_ids = ? WHERE id = ?",
            (winners_csv, gid_db)
        )

    guild = bot.get_guild(int(g_row["guild_id"]))
    if guild is None:
        return winners
    ch = guild.get_channel(int(g_row["channel_id"]))
    if ch is None:
        return winners

    ends_at = datetime.fromisoformat(g_row["ends_at"])
    embed = _build_giveaway_embed(
        g_row["prize"], int(g_row["host_id"]), int(g_row["winner_count"]),
        ends_at, len(pool), ended=True, winner_ids=winners
    )

    if g_row["message_id"]:
        try:
            msg = await ch.fetch_message(int(g_row["message_id"]))
            view = discord.ui.View(timeout=None)
            btn = discord.ui.Button(label="🎉 Giveaway Selesai", style=discord.ButtonStyle.secondary, disabled=True)
            view.add_item(btn)
            await msg.edit(embed=embed, view=view)
        except discord.HTTPException:
            pass

    if winners:
        mentions = ", ".join(f"<@{w}>" for w in winners)
        await ch.send(
            content=f"🎉 Selamat kepada {mentions}! Kamu memenangkan **{g_row['prize']}**!",
            allowed_mentions=discord.AllowedMentions(users=True)
        )
    else:
        await ch.send(f"🏁 Giveaway **{g_row['prize']}** berakhir tanpa peserta.")
    return winners


@tasks.loop(seconds=15)
async def process_giveaways():
    now_iso = now_utc().isoformat()
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM giveaways WHERE ended = 0 AND ends_at <= ?",
            (now_iso,)
        ).fetchall()
    for row in rows:
        if is_server_blacklisted(row["guild_id"]):
            continue
        try:
            await _finalize_giveaway(row)
        except Exception:
            logger.exception("Error finalizing giveaway #%s", row["id"])


@process_giveaways.before_loop
async def before_process_giveaways():
    await bot.wait_until_ready()


@bot.command(name="gstart")
@commands.has_permissions(manage_guild=True)
async def gstart_command(ctx, durasi: str, pemenang: int, *, hadiah: str):
    """Mulai giveaway baru. Contoh: !gstart 1h 1 5000 AETH Cash"""
    if ctx.guild is None:
        return
    try:
        secs = parse_duration_seconds(durasi)
    except ValueError as err:
        return await ctx.send(embed=make_econ_embed("❌ DURASI TIDAK VALID", str(err), ECON_COLOR_ERROR))

    if pemenang < 1 or pemenang > 20:
        return await ctx.send(embed=make_econ_embed("❌ JUMLAH PEMENANG TIDAK VALID", "Jumlah pemenang harus `1` sampai `20`.", ECON_COLOR_ERROR))

    prize = hadiah.strip()[:200]
    if not prize:
        return await ctx.send(embed=make_econ_embed("❌ HADIAH KOSONG", "Masukkan nama hadiah giveaway.", ECON_COLOR_ERROR))

    now = now_utc()
    ends_at = now + timedelta(seconds=secs)
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO giveaways
            (guild_id, channel_id, host_id, prize, winner_count, ends_at, ended, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
            (str(ctx.guild.id), str(ctx.channel.id), str(ctx.author.id), prize, pemenang, ends_at.isoformat(), now.isoformat())
        )
        gw_id = cur.lastrowid

    embed = _build_giveaway_embed(prize, ctx.author.id, pemenang, ends_at, 0, ended=False)
    view = discord.ui.View(timeout=None)
    view.add_item(GiveawayJoinButton(gw_id))
    msg = await ctx.send(embed=embed, view=view)

    with get_db_immediate() as db:
        db.execute("UPDATE giveaways SET message_id = ? WHERE id = ?", (str(msg.id), gw_id))


def _find_giveaway_row(guild_id: int, ident: str):
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM giveaways WHERE guild_id = ? AND (id = ? OR message_id = ?) ORDER BY id DESC LIMIT 1",
            (str(guild_id), int(ident) if ident.isdigit() else -1, ident)
        ).fetchone()
    return row


@bot.command(name="gend")
@commands.has_permissions(manage_guild=True)
async def gend_command(ctx, giveaway_id: str):
    """Akhiri giveaway lebih awal (pakai ID atau Message ID)."""
    row = _find_giveaway_row(ctx.guild.id, giveaway_id)
    if not row:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Giveaway tidak ditemukan.", ECON_COLOR_ERROR))
    if int(row["ended"]) == 1:
        return await ctx.send(embed=make_econ_embed("ℹ️ SUDAH SELESAI", "Giveaway ini sudah berakhir.", ECON_COLOR_DARK))
    await _finalize_giveaway(row)


@bot.command(name="greroll")
@commands.has_permissions(manage_guild=True)
async def greroll_command(ctx, giveaway_id: str):
    """Acak ulang pemenang giveaway yang sudah selesai."""
    row = _find_giveaway_row(ctx.guild.id, giveaway_id)
    if not row:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Giveaway tidak ditemukan.", ECON_COLOR_ERROR))
    if int(row["ended"]) == 0:
        return await ctx.send(embed=make_econ_embed("⏳ BELUM SELESAI", "Giveaway belum berakhir. Gunakan `!gend` dulu jika ingin mengakhiri.", ECON_COLOR_DARK))

    with get_db() as db:
        entries = db.execute("SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?", (int(row["id"]),)).fetchall()
    pool = [int(e["user_id"]) for e in entries]
    if not pool:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK ADA PESERTA", "Tidak ada peserta pada giveaway ini.", ECON_COLOR_ERROR))

    w_count = min(int(row["winner_count"]), len(pool))
    winners = SECURE_RNG.sample(pool, w_count)
    mentions = ", ".join(f"<@{w}>" for w in winners)
    await ctx.send(
        content=f"🔄 **REROLL GIVEAWAY ({row['prize']})** — Pemenang baru: {mentions}!",
        allowed_mentions=discord.AllowedMentions(users=True)
    )


@bot.command(name="glist")
async def glist_command(ctx):
    """Lihat daftar giveaway aktif di server ini."""
    if ctx.guild is None:
        return
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM giveaways WHERE guild_id = ? AND ended = 0 ORDER BY ends_at ASC LIMIT 10",
            (str(ctx.guild.id),)
        ).fetchall()
    embed = make_econ_embed("🎉 GIVEAWAY AKTIF", None, color=ECON_COLOR_ACCENT)
    if not rows:
        embed.description = "Tidak ada giveaway yang sedang berlangsung saat ini."
    else:
        lines = []
        for r in rows:
            ts_u = int(datetime.fromisoformat(r["ends_at"]).timestamp())
            lines.append(f"• **ID `{r['id']}`** — {r['prize']} ({r['winner_count']} pemenang) • Berakhir <t:{ts_u}:R> di <#{r['channel_id']}>")
        embed.description = "\n".join(lines)
    await ctx.send(embed=embed)


# =========================================
# TEMP VOICE SYSTEM (JOIN-TO-CREATE)
# =========================================

async def reconcile_tempvoice():
    with get_db() as db:
        rows = db.execute("SELECT channel_id, guild_id FROM tempvoice_channels").fetchall()
    for r in rows:
        guild = bot.get_guild(int(r["guild_id"]))
        if guild is None:
            continue
        ch = guild.get_channel(int(r["channel_id"]))
        if ch is None or len(ch.members) == 0:
            if ch is not None:
                try:
                    await ch.delete(reason="ΛΞTHERBØT Temp Voice cleanup after restart")
                except discord.HTTPException:
                    pass
            with get_db_immediate() as db:
                db.execute("DELETE FROM tempvoice_channels WHERE channel_id = ?", (r["channel_id"],))


async def handle_tempvoice_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.bot or before.channel == after.channel:
        return

    guild = member.guild

    # 1. Cek jika member meninggalkan temp voice channel yang kosong
    if before.channel is not None:
        with get_db() as db:
            is_tv = db.execute(
                "SELECT 1 FROM tempvoice_channels WHERE channel_id = ?",
                (str(before.channel.id),)
            ).fetchone()
        if is_tv and len(before.channel.members) == 0:
            try:
                await before.channel.delete(reason="ΛΞTHERBØT Temp Voice kosong")
            except discord.HTTPException:
                pass
            with get_db_immediate() as db:
                db.execute("DELETE FROM tempvoice_channels WHERE channel_id = ?", (str(before.channel.id),))

    # 2. Cek jika member masuk ke lobby Join-to-Create
    if after.channel is not None:
        with get_db() as db:
            cfg = db.execute(
                "SELECT lobby_channel_id, category_id, enabled FROM tempvoice_settings WHERE guild_id = ?",
                (str(guild.id),)
            ).fetchone()
        if cfg and int(cfg["enabled"]) == 1 and cfg["lobby_channel_id"] == str(after.channel.id):
            category = after.channel.category
            if cfg["category_id"]:
                cat = guild.get_channel(int(cfg["category_id"]))
                if isinstance(cat, discord.CategoryChannel):
                    category = cat

            overwrites = dict(after.channel.overwrites)
            overwrites[member] = discord.PermissionOverwrite(
                view_channel=True, connect=True, speak=True,
                manage_channels=True, move_members=True,
                mute_members=True, deafen_members=True
            )
            try:
                new_vc = await guild.create_voice_channel(
                    name=f"🔊 {member.display_name[:25]}",
                    category=category,
                    overwrites=overwrites,
                    reason=f"ΛΞTHERBØT Temp Voice untuk {member}"
                )
                with get_db_immediate() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO tempvoice_channels (channel_id, guild_id, owner_id, created_at) VALUES (?, ?, ?, ?)",
                        (str(new_vc.id), str(guild.id), str(member.id), now_utc().isoformat())
                    )
                await member.move_to(new_vc, reason="Masuk ke Temp Voice pribadi")
            except discord.HTTPException:
                pass


def _get_owned_tempvoice(ctx) -> discord.VoiceChannel | None:
    if not ctx.author.voice or not ctx.author.voice.channel:
        return None
    vc = ctx.author.voice.channel
    with get_db() as db:
        row = db.execute(
            "SELECT owner_id FROM tempvoice_channels WHERE channel_id = ?",
            (str(vc.id),)
        ).fetchone()
    if not row or int(row["owner_id"]) != ctx.author.id:
        return None
    return vc


@bot.group(name="tempvoice", aliases=["tv"], invoke_without_command=True)
async def tempvoice_cmd(ctx):
    """Pengaturan dan kontrol Temp Voice (Join-to-Create)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT * FROM tempvoice_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    lobby_txt = f"<#{cfg['lobby_channel_id']}>" if (cfg and cfg["lobby_channel_id"] and int(cfg["enabled"]) == 1) else "Belum diatur / Nonaktif"
    embed = make_econ_embed(
        "🔊 TEMP VOICE SYSTEM",
        f"**Lobby Join-to-Create:** {lobby_txt}",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="Kontrol Pemilik Room",
        value=(
            "`!tv name <nama>` — Ganti nama room voice kamu\n"
            "`!tv limit <angka>` — Atur batas user (`0` = tanpa batas)\n"
            "`!tv lock` / `!tv unlock` — Kunci / buka akses masuk room"
        ),
        inline=False
    )
    embed.add_field(
        name="Setup Admin",
        value=(
            "`!tv setup <#voice_channel>` — Set channel lobby Join-to-Create\n"
            "`!tv off` — Nonaktifkan Temp Voice"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@tempvoice_cmd.command(name="setup")
@commands.has_permissions(administrator=True)
async def tempvoice_setup(ctx, channel: discord.VoiceChannel):
    """Set channel lobby Join-to-Create (Admin)."""
    cat_id = str(channel.category.id) if channel.category else None
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO tempvoice_settings (guild_id, lobby_channel_id, category_id, enabled, updated_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                lobby_channel_id = excluded.lobby_channel_id,
                category_id = excluded.category_id,
                enabled = 1,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(channel.id), cat_id, now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "✅ TEMP VOICE AKTIF",
        f"Member yang masuk ke {channel.mention} akan otomatis dibuatkan room voice pribadi.",
        color=ECON_COLOR_ACCENT
    ))


@tempvoice_cmd.command(name="off")
@commands.has_permissions(administrator=True)
async def tempvoice_off(ctx):
    """Nonaktifkan Temp Voice di server ini (Admin)."""
    with get_db_immediate() as db:
        db.execute(
            "UPDATE tempvoice_settings SET enabled = 0, updated_at = ? WHERE guild_id = ?",
            (now_utc().isoformat(), str(ctx.guild.id))
        )
    await ctx.send(embed=make_econ_embed("✅ TEMP VOICE NONAKTIF", "Fitur Temp Voice dimatikan.", color=ECON_COLOR_DARK))


@tempvoice_cmd.command(name="name", aliases=["rename"])
async def tempvoice_name(ctx, *, nama: str):
    """Ganti nama Temp Voice milikmu."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    clean_name = nama.strip()[:40]
    await vc.edit(name=clean_name)
    await ctx.send(embed=make_econ_embed("✅ NAMA DIUBAH", f"Nama room diubah menjadi **{clean_name}**.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="limit")
async def tempvoice_limit(ctx, jumlah: int):
    """Atur batas user di Temp Voice milikmu (0-99)."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    if jumlah < 0 or jumlah > 99:
        return await ctx.send(embed=make_econ_embed("❌ BATAS TIDAK VALID", "Masukkan angka `0` sampai `99`.", ECON_COLOR_ERROR))
    await vc.edit(user_limit=jumlah)
    txt = "Tanpa batas" if jumlah == 0 else f"**{jumlah} orang**"
    await ctx.send(embed=make_econ_embed("✅ LIMIT DIATUR", f"Batas anggota room diatur menjadi {txt}.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="lock")
async def tempvoice_lock(ctx):
    """Kunci Temp Voice milikmu agar orang lain tidak bisa masuk."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    await vc.set_permissions(ctx.guild.default_role, connect=False)
    await ctx.send(embed=make_econ_embed("🔒 ROOM DIKUNCI", "Room voice kamu sekarang dikunci untuk member lain.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="unlock")
async def tempvoice_unlock(ctx):
    """Buka kunci Temp Voice milikmu."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    await vc.set_permissions(ctx.guild.default_role, connect=True)
    await ctx.send(embed=make_econ_embed("🔓 ROOM DIBUKA", "Room voice kamu sekarang terbuka kembali.", color=ECON_COLOR_ACCENT))


# =========================================
# SELF-ROLE PANEL SYSTEM
# =========================================

class SelfRoleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_selfrole:toggle:(?P<role_id>\d+)"
):
    def __init__(self, role_id: int, label: str = "Role"):
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_selfrole:toggle:{role_id}"
            )
        )
        self.role_id = role_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("role_id")), label=item.label or "Role")

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        guild = interaction.guild
        member = interaction.user
        role = guild.get_role(self.role_id)
        if role is None:
            return await interaction.response.send_message("Role ini sudah tidak tersedia.", ephemeral=True)

        me = guild.me
        if not me or not me.guild_permissions.manage_roles or role >= me.top_role:
            return await interaction.response.send_message(
                "Bot tidak memiliki izin Manage Roles atau posisi role bot berada di bawah role ini.",
                ephemeral=True
            )

        try:
            if role in member.roles:
                await member.remove_roles(role, reason="ΛΞTHERBØT Self-Role Panel")
                await interaction.response.send_message(f"➖ Role {role.mention} dilepas.", ephemeral=True)
            else:
                await member.add_roles(role, reason="ΛΞTHERBØT Self-Role Panel")
                await interaction.response.send_message(f"➕ Role {role.mention} ditambahkan!", ephemeral=True)
        except discord.HTTPException as err:
            await interaction.response.send_message(f"Gagal mengubah role: {err}", ephemeral=True)


@bot.group(name="rolepanel", aliases=["rp"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def rolepanel_cmd(ctx):
    """Kelola panel Self-Role dengan tombol (Admin)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        panels = db.execute(
            "SELECT * FROM role_panels WHERE guild_id = ? ORDER BY id ASC",
            (str(ctx.guild.id),)
        ).fetchall()
    embed = make_econ_embed(
        "🎭 SELF-ROLE PANEL",
        "Buat panel tombol agar member bisa memilih role sendiri (misal notifikasi Update Robux atau role Game).",
        color=ECON_COLOR_PRIMARY
    )
    if panels:
        for p in panels:
            with get_db() as db:
                items = db.execute("SELECT role_id, label FROM role_panel_items WHERE panel_id = ?", (p["id"],)).fetchall()
            roles_txt = ", ".join(f"<@&{it['role_id']}>" for it in items) if items else "Belum ada role"
            embed.add_field(name=f"ID `{p['id']}` — {p['title']}", value=roles_txt, inline=False)
    else:
        embed.add_field(name="Belum Ada Panel", value="Buat dulu dengan `!rolepanel create <judul>`", inline=False)

    embed.add_field(
        name="Cara Setup",
        value=(
            "1. `!rolepanel create <judul>` — Buat panel baru\n"
            "2. `!rolepanel add <id> <@role> [label]` — Tambah tombol role\n"
            "3. `!rolepanel send <id> [#channel]` — Kirim panel ke channel\n"
            "• Lainnya: `!rolepanel remove <id> <@role>`, `!rolepanel delete <id>`"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@rolepanel_cmd.command(name="create")
@commands.has_permissions(administrator=True)
async def rolepanel_create(ctx, *, judul: str):
    """Buat panel Self-Role baru."""
    title = judul.strip()[:100]
    with get_db_immediate() as db:
        cur = db.execute(
            "INSERT INTO role_panels (guild_id, title, description, created_at) VALUES (?, ?, ?, ?)",
            (str(ctx.guild.id), title, "Klik tombol di bawah untuk mengambil atau melepas role:", now_utc().isoformat())
        )
        pid = cur.lastrowid
    await ctx.send(embed=make_econ_embed(
        "✅ PANEL ROLE DIBUAT",
        f"ID: **`{pid}`** | Judul: **{title}**\nTambahkan role dengan `!rolepanel add {pid} @Role`.",
        color=ECON_COLOR_ACCENT
    ))


@rolepanel_cmd.command(name="add")
@commands.has_permissions(administrator=True)
async def rolepanel_add(ctx, panel_id: int, role: discord.Role, *, label: str = None):
    """Tambahkan tombol role ke panel."""
    with get_db() as db:
        p = db.execute("SELECT * FROM role_panels WHERE id = ? AND guild_id = ?", (panel_id, str(ctx.guild.id))).fetchone()
        cnt = db.execute("SELECT COUNT(*) AS c FROM role_panel_items WHERE panel_id = ?", (panel_id,)).fetchone()
    if not p:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Panel ID `{panel_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    if role.is_default() or role.managed:
        return await ctx.send(embed=make_econ_embed("❌ ROLE TIDAK VALID", "Pilih role biasa yang dapat dikelola bot.", ECON_COLOR_ERROR))
    if cnt and int(cnt["c"]) >= 25:
        return await ctx.send(embed=make_econ_embed("❌ PENUH", "Maksimal 25 tombol role per panel.", ECON_COLOR_ERROR))

    btn_label = (label or role.name).strip()[:80]
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO role_panel_items (panel_id, role_id, label)
            VALUES (?, ?, ?)
            ON CONFLICT(panel_id, role_id) DO UPDATE SET label = excluded.label""",
            (panel_id, str(role.id), btn_label)
        )
    await ctx.send(embed=make_econ_embed("✅ ROLE DITAMBAHKAN", f"Tombol **{btn_label}** ({role.mention}) ditambahkan ke Panel `{panel_id}`.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="remove")
@commands.has_permissions(administrator=True)
async def rolepanel_remove(ctx, panel_id: int, role: discord.Role):
    """Hapus role dari panel."""
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM role_panel_items WHERE panel_id = ? AND role_id = ?",
            (panel_id, str(role.id))
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Role tidak ada di panel tersebut.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ ROLE DIHAPUS", f"{role.mention} dihapus dari Panel `{panel_id}`.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="send")
@commands.has_permissions(administrator=True)
async def rolepanel_send(ctx, panel_id: int, channel: discord.TextChannel = None):
    """Kirim panel Self-Role ke channel."""
    target_ch = channel or ctx.channel
    with get_db() as db:
        p = db.execute("SELECT * FROM role_panels WHERE id = ? AND guild_id = ?", (panel_id, str(ctx.guild.id))).fetchone()
        items = db.execute("SELECT * FROM role_panel_items WHERE panel_id = ? ORDER BY id ASC", (panel_id,)).fetchall()
    if not p:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Panel ID `{panel_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    if not items:
        return await ctx.send(embed=make_econ_embed("❌ PANEL KOSONG", f"Tambahkan role dulu dengan `!rolepanel add {panel_id} @Role`.", ECON_COLOR_ERROR))

    view = discord.ui.View(timeout=None)
    desc_lines = [p["description"], ""]
    for it in items[:25]:
        desc_lines.append(f"• <@&{it['role_id']}> — **{it['label']}**")
        view.add_item(SelfRoleButton(int(it["role_id"]), it["label"]))

    embed = make_econ_embed(f"🎭 {p['title']}", "\n".join(desc_lines), color=ECON_COLOR_ACCENT)
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
    embed.set_footer(text="ΛΞTHERBØT • Self-Role System")
    await target_ch.send(embed=embed, view=view)
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ PANEL TERKIRIM", f"Panel role dikirim ke {target_ch.mention}.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="delete", aliases=["hapus"])
@commands.has_permissions(administrator=True)
async def rolepanel_delete(ctx, panel_id: int):
    """Hapus panel Self-Role."""
    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM role_panels WHERE id = ? AND guild_id = ?", (panel_id, str(ctx.guild.id)))
        if cur.rowcount > 0:
            db.execute("DELETE FROM role_panel_items WHERE panel_id = ?", (panel_id,))
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Panel ID `{panel_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ PANEL DIHAPUS", f"Panel ID `{panel_id}` telah dihapus.", color=ECON_COLOR_ACCENT))




# =========================================
# AFK SYSTEM
# =========================================

async def handle_afk_on_message(message: discord.Message):
    if message.author.bot or message.guild is None:
        return

    gid = str(message.guild.id)
    uid = str(message.author.id)
    is_afk_cmd = message.content.strip().casefold().startswith("!afk")

    if not is_afk_cmd:
        with get_db() as db:
            row = db.execute(
                "SELECT since FROM afk_users WHERE guild_id = ? AND user_id = ?",
                (gid, uid)
            ).fetchone()
        if row:
            with get_db_immediate() as db:
                db.execute(
                    "DELETE FROM afk_users WHERE guild_id = ? AND user_id = ?",
                    (gid, uid)
                )
            elapsed = max(1, int((now_utc() - datetime.fromisoformat(row["since"])).total_seconds()))
            try:
                await message.channel.send(
                    f"👋 Selamat datang kembali {message.author.mention}! Status AFK dicabut (durasi: **{format_time(elapsed)}**).",
                    delete_after=8
                )
            except discord.HTTPException:
                pass

    if message.mentions:
        afk_notices = []
        seen_ids = set()
        for m in message.mentions:
            if m.bot or m.id == message.author.id or m.id in seen_ids:
                continue
            seen_ids.add(m.id)
            with get_db() as db:
                row = db.execute(
                    "SELECT reason, since FROM afk_users WHERE guild_id = ? AND user_id = ?",
                    (gid, str(m.id))
                ).fetchone()
            if row:
                elapsed = max(1, int((now_utc() - datetime.fromisoformat(row["since"])).total_seconds()))
                afk_notices.append(f"💤 **{m.display_name}** sedang AFK ({format_time(elapsed)} lalu) — *{row['reason']}*")
        if afk_notices:
            try:
                await message.reply("\n".join(afk_notices), mention_author=False, delete_after=12)
            except discord.HTTPException:
                pass


@bot.command(name="afk")
async def afk_command(ctx, *, alasan: str = "Sedang AFK"):
    """Pasang status AFK di server ini."""
    if ctx.guild is None:
        return
    clean_reason = alasan.strip()[:150] or "Sedang AFK"
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO afk_users (guild_id, user_id, reason, since)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                reason = excluded.reason,
                since = excluded.since""",
            (str(ctx.guild.id), str(ctx.author.id), clean_reason, now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "💤 STATUS AFK AKTIF",
        f"{ctx.author.mention} sekarang AFK.\n**Alasan:** {clean_reason}",
        color=ECON_COLOR_DARK
    ))


# =========================================
# LIVE SERVER STATS SYSTEM
# =========================================

async def _update_guild_server_stats(guild: discord.Guild, cfg: dict):
    total_members = guild.member_count or len(guild.members)
    online_count = sum(1 for m in guild.members if m.status != discord.Status.offline)
    voice_count = sum(len([m for m in vc.members if not m.bot]) for vc in guild.voice_channels)

    targets = [
        (cfg.get("members_channel_id"), f"👥 Members: {total_members:,}"),
        (cfg.get("online_channel_id"), f"🟢 Online: {online_count:,}"),
        (cfg.get("voice_channel_id"), f"🔊 In Voice: {voice_count:,}"),
    ]
    for ch_id, desired_name in targets:
        if not ch_id:
            continue
        ch = guild.get_channel(int(ch_id))
        if ch and ch.name != desired_name:
            try:
                await ch.edit(name=desired_name, reason="ΛΞTHERBØT Live Server Stats")
            except discord.HTTPException:
                pass


@tasks.loop(minutes=10)
async def process_server_stats():
    with get_db() as db:
        rows = db.execute("SELECT * FROM server_stats_settings WHERE enabled = 1").fetchall()
    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None:
            continue
        try:
            await _update_guild_server_stats(guild, dict(row))
        except Exception:
            logger.exception("Error updating server stats for guild %s", row["guild_id"])


@process_server_stats.before_loop
async def before_process_server_stats():
    await bot.wait_until_ready()


@bot.group(name="serverstats", aliases=["sstats"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def serverstats_cmd(ctx):
    """Kelola Live Server Stats di atas daftar channel (Admin)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT * FROM server_stats_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    status = "✅ Aktif" if (cfg and int(cfg["enabled"]) == 1) else "❌ Nonaktif / Belum Setup"
    embed = make_econ_embed(
        "📊 LIVE SERVER STATS",
        (
            f"**Status:** {status}\n"
            "Menampilkan jumlah Members, Online, dan In Voice secara otomatis (update tiap 10 menit).\n\n"
            "`!serverstats setup` — Buat channel stats otomatis\n"
            "`!serverstats off` — Hentikan pembaruan & hapus channel stats"
        ),
        color=ECON_COLOR_PRIMARY
    )
    await ctx.send(embed=embed)


@serverstats_cmd.command(name="setup")
@commands.has_permissions(administrator=True)
async def serverstats_setup(ctx):
    """Buat kategori & 3 channel Live Server Stats (Admin)."""
    overwrites = {
        ctx.guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=True),
        ctx.guild.me: discord.PermissionOverwrite(manage_channels=True, connect=True, view_channel=True),
    }
    try:
        cat = await ctx.guild.create_category("📊 SERVER STATS", position=0, overwrites=overwrites)
        ch_mem = await ctx.guild.create_voice_channel("👥 Members: ...", category=cat, overwrites=overwrites)
        ch_on = await ctx.guild.create_voice_channel("🟢 Online: ...", category=cat, overwrites=overwrites)
        ch_vc = await ctx.guild.create_voice_channel("🔊 In Voice: ...", category=cat, overwrites=overwrites)
    except discord.HTTPException as err:
        return await ctx.send(embed=make_econ_embed("❌ GAGAL MEMBUAT CHANNEL", f"Pastikan bot punya izin Manage Channels: {err}", ECON_COLOR_ERROR))

    cfg = {
        "guild_id": str(ctx.guild.id),
        "category_id": str(cat.id),
        "members_channel_id": str(ch_mem.id),
        "online_channel_id": str(ch_on.id),
        "voice_channel_id": str(ch_vc.id),
    }
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO server_stats_settings
            (guild_id, category_id, members_channel_id, online_channel_id, voice_channel_id, enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                category_id = excluded.category_id,
                members_channel_id = excluded.members_channel_id,
                online_channel_id = excluded.online_channel_id,
                voice_channel_id = excluded.voice_channel_id,
                enabled = 1,
                updated_at = excluded.updated_at""",
            (cfg["guild_id"], cfg["category_id"], cfg["members_channel_id"], cfg["online_channel_id"], cfg["voice_channel_id"], now_utc().isoformat())
        )
    await _update_guild_server_stats(ctx.guild, cfg)
    await ctx.send(embed=make_econ_embed("✅ SERVER STATS AKTIF", "Channel statistik server berhasil dibuat dan akan diperbarui otomatis.", color=ECON_COLOR_ACCENT))


@serverstats_cmd.command(name="off", aliases=["reset"])
@commands.has_permissions(administrator=True)
async def serverstats_off(ctx):
    """Matikan & hapus channel Live Server Stats (Admin)."""
    with get_db() as db:
        cfg = db.execute("SELECT * FROM server_stats_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    if cfg:
        for key in ("members_channel_id", "online_channel_id", "voice_channel_id", "category_id"):
            cid = cfg[key]
            if cid:
                ch = ctx.guild.get_channel(int(cid))
                if ch:
                    try:
                        await ch.delete(reason="ΛΞTHERBØT Server Stats dimatikan")
                    except discord.HTTPException:
                        pass
        with get_db_immediate() as db:
            db.execute("UPDATE server_stats_settings SET enabled = 0, updated_at = ? WHERE guild_id = ?", (now_utc().isoformat(), str(ctx.guild.id)))
    await ctx.send(embed=make_econ_embed("✅ SERVER STATS DINONAKTIFKAN", "Channel statistik server telah dihapus.", color=ECON_COLOR_DARK))


# =========================================
# SUGGESTION BOX SYSTEM
# =========================================

def _build_suggestion_embed(s_row: dict, up_count: int, down_count: int, author_obj: discord.abc.User | None = None, note: str | None = None) -> discord.Embed:
    status_map = {
        "pending": ("⏳ Menunggu Review", ECON_COLOR_PRIMARY),
        "approved": ("✅ Diterima", ECON_COLOR_ACCENT),
        "rejected": ("❌ Ditolak", ECON_COLOR_ERROR),
    }
    status_txt, color = status_map.get(s_row["status"], ("⏳ Menunggu Review", ECON_COLOR_PRIMARY))
    embed = make_econ_embed(
        f"💡 SARAN #{s_row['id']}",
        f"> {s_row['content']}",
        color=color
    )
    embed.add_field(name="Pengirim", value=f"<@{s_row['author_id']}>", inline=True)
    embed.add_field(name="Status", value=status_txt, inline=True)
    embed.add_field(name="Voting", value=f"👍 **{up_count}**  |  👎 **{down_count}**", inline=True)
    if note:
        embed.add_field(name="Catatan Admin", value=note, inline=False)
    if author_obj:
        embed.set_thumbnail(url=author_obj.display_avatar.url)
    embed.set_footer(text="ΛΞTHERBØT • Suggestion System")
    return embed


class SuggestVoteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_suggest:vote:(?P<suggestion_id>\d+):(?P<vote_type>up|down)"
):
    def __init__(self, suggestion_id: int, vote_type: str):
        super().__init__(
            discord.ui.Button(
                label="👍 Setuju" if vote_type == "up" else "👎 Tidak",
                style=discord.ButtonStyle.success if vote_type == "up" else discord.ButtonStyle.danger,
                custom_id=f"aetherbot_suggest:vote:{suggestion_id}:{vote_type}"
            )
        )
        self.suggestion_id = suggestion_id
        self.vote_type = vote_type

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("suggestion_id")), match.group("vote_type"))

    async def callback(self, interaction: discord.Interaction):
        val = 1 if self.vote_type == "up" else -1
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            s_row = db.execute("SELECT * FROM suggestions WHERE id = ?", (self.suggestion_id,)).fetchone()
            if not s_row:
                return await interaction.response.send_message("Saran tidak ditemukan.", ephemeral=True)
            existing = db.execute(
                "SELECT vote FROM suggestion_votes WHERE suggestion_id = ? AND user_id = ?",
                (self.suggestion_id, uid)
            ).fetchone()
            if existing and int(existing["vote"]) == val:
                db.execute(
                    "DELETE FROM suggestion_votes WHERE suggestion_id = ? AND user_id = ?",
                    (self.suggestion_id, uid)
                )
            else:
                db.execute(
                    """INSERT INTO suggestion_votes (suggestion_id, user_id, vote)
                    VALUES (?, ?, ?)
                    ON CONFLICT(suggestion_id, user_id) DO UPDATE SET vote = excluded.vote""",
                    (self.suggestion_id, uid, val)
                )
            up_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = 1", (self.suggestion_id,)).fetchone()["c"]
            down_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = -1", (self.suggestion_id,)).fetchone()["c"]

        author_obj = interaction.guild.get_member(int(s_row["author_id"])) if interaction.guild else None
        embed = _build_suggestion_embed(dict(s_row), int(up_c), int(down_c), author_obj=author_obj)
        await interaction.response.edit_message(embed=embed)


@bot.command(name="suggest", aliases=["saran"])
async def suggest_command(ctx, *, saran: str):
    """Kirim ide atau saran untuk server."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT channel_id FROM suggestion_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    if not cfg or not cfg["channel_id"]:
        return await ctx.send(embed=make_econ_embed("❌ BELUM DIATUR", "Admin belum mengatur channel saran dengan `!suggestadmin channel #channel`.", ECON_COLOR_ERROR))

    target_ch = ctx.guild.get_channel(int(cfg["channel_id"]))
    if target_ch is None:
        return await ctx.send(embed=make_econ_embed("❌ CHANNEL TIDAK DITEMUKAN", "Channel saran tidak ditemukan.", ECON_COLOR_ERROR))

    clean_saran = saran.strip()[:1000]
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO suggestions (guild_id, channel_id, author_id, content, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)""",
            (str(ctx.guild.id), str(target_ch.id), str(ctx.author.id), clean_saran, now_utc().isoformat())
        )
        sid = cur.lastrowid
        s_row = dict(db.execute("SELECT * FROM suggestions WHERE id = ?", (sid,)).fetchone())

    embed = _build_suggestion_embed(s_row, 0, 0, author_obj=ctx.author)
    view = discord.ui.View(timeout=None)
    view.add_item(SuggestVoteButton(sid, "up"))
    view.add_item(SuggestVoteButton(sid, "down"))
    msg = await target_ch.send(embed=embed, view=view)

    with get_db_immediate() as db:
        db.execute("UPDATE suggestions SET message_id = ? WHERE id = ?", (str(msg.id), sid))

    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ SARAN TERKIRIM", f"Saran `#`{sid} berhasil dikirim ke {target_ch.mention}!", color=ECON_COLOR_ACCENT))


@bot.group(name="suggestadmin", invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def suggestadmin_cmd(ctx):
    """Pengaturan Suggestion Box (Admin)."""
    await ctx.send(embed=make_econ_embed(
        "💡 SUGGESTION ADMIN",
        (
            "`!suggestadmin channel #channel` — Atur channel saran\n"
            "`!suggestadmin approve <id> [catatan]` — Terima saran\n"
            "`!suggestadmin reject <id> [catatan]` — Tolak saran"
        ),
        color=ECON_COLOR_PRIMARY
    ))


@suggestadmin_cmd.command(name="channel")
@commands.has_permissions(administrator=True)
async def suggestadmin_channel(ctx, channel: discord.TextChannel):
    """Atur channel tujuan saran."""
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO suggestion_settings (guild_id, channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(channel.id), now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed("✅ CHANNEL SARAN DIATUR", f"Semua `!suggest` akan dikirim ke {channel.mention}.", color=ECON_COLOR_ACCENT))


async def _update_suggestion_status(ctx, suggestion_id: int, new_status: str, note: str | None):
    with get_db_immediate() as db:
        s_row = db.execute("SELECT * FROM suggestions WHERE id = ? AND guild_id = ?", (suggestion_id, str(ctx.guild.id))).fetchone()
        if not s_row:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Saran `#{suggestion_id}` tidak ditemukan.", ECON_COLOR_ERROR))
        db.execute("UPDATE suggestions SET status = ? WHERE id = ?", (new_status, suggestion_id))
        updated = dict(db.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone())
        up_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = 1", (suggestion_id,)).fetchone()["c"]
        down_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = -1", (suggestion_id,)).fetchone()["c"]

    ch = ctx.guild.get_channel(int(updated["channel_id"]))
    if ch and updated["message_id"]:
        try:
            msg = await ch.fetch_message(int(updated["message_id"]))
            author_obj = ctx.guild.get_member(int(updated["author_id"]))
            embed = _build_suggestion_embed(updated, int(up_c), int(down_c), author_obj=author_obj, note=note)
            await msg.edit(embed=embed)
        except discord.HTTPException:
            pass
    await ctx.send(embed=make_econ_embed("✅ STATUS SARAN DIPERBARUI", f"Saran `#{suggestion_id}` ditandai sebagai **{new_status.upper()}**.", color=ECON_COLOR_ACCENT))


@suggestadmin_cmd.command(name="approve")
@commands.has_permissions(administrator=True)
async def suggestadmin_approve(ctx, suggestion_id: int, *, catatan: str = None):
    """Tandai saran sebagai Diterima."""
    await _update_suggestion_status(ctx, suggestion_id, "approved", catatan)


@suggestadmin_cmd.command(name="reject")
@commands.has_permissions(administrator=True)
async def suggestadmin_reject(ctx, suggestion_id: int, *, catatan: str = None):
    """Tandai saran sebagai Ditolak."""
    await _update_suggestion_status(ctx, suggestion_id, "rejected", catatan)




# =========================================
# BIRTHDAY SYSTEM
# =========================================

MONTH_NAMES_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}
BIRTHDAY_DEFAULT_CASH = 500


@tasks.loop(minutes=15)
async def process_birthdays():
    now_jkt = now_utc().astimezone(JAKARTA)
    day = now_jkt.day
    month = now_jkt.month
    year = now_jkt.year
    now_iso = now_utc().isoformat()

    with get_db() as db:
        bday_rows = db.execute(
            "SELECT user_id, last_celebrated_year FROM birthdays WHERE day = ? AND month = ?",
            (day, month)
        ).fetchall()
        guild_cfgs = db.execute(
            "SELECT guild_id, channel_id, reward_cash FROM birthday_settings WHERE channel_id IS NOT NULL"
        ).fetchall()

    if not bday_rows:
        return

    for b_row in bday_rows:
        uid_int = int(b_row["user_id"])
        uid = str(uid_int)
        reward_granted = False

        if int(b_row["last_celebrated_year"]) < year:
            async with get_user_lock(uid_int):
                with get_db_immediate() as db:
                    fresh = db.execute(
                        "SELECT last_celebrated_year FROM birthdays WHERE user_id = ?",
                        (uid,)
                    ).fetchone()
                    if fresh and int(fresh["last_celebrated_year"]) < year:
                        _ensure_econ_account_tx(db, uid, now_iso)
                        db.execute(
                            "UPDATE birthdays SET last_celebrated_year = ?, updated_at = ? WHERE user_id = ?",
                            (year, now_iso, uid)
                        )
                        db.execute(
                            "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                            (BIRTHDAY_DEFAULT_CASH, now_iso, uid)
                        )
                        acc_row = db.execute(
                            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                            (uid,)
                        ).fetchone()
                        _log_econ_tx(
                            db, uid, "birthday_reward", BIRTHDAY_DEFAULT_CASH,
                            int(acc_row["wallet"]), int(acc_row["bank"]),
                            f"Hadiah ulang tahun ({day:02d}-{month:02d}-{year})",
                            timestamp=now_iso
                        )
                        reward_granted = True

        for gcfg in guild_cfgs:
            guild = bot.get_guild(int(gcfg["guild_id"]))
            if guild is None or is_server_blacklisted(guild.id):
                continue
            member = guild.get_member(uid_int)
            if member is None or member.bot:
                continue
            ch = guild.get_channel(int(gcfg["channel_id"]))
            if ch is None:
                continue

            with get_db_immediate() as db:
                cur = db.execute(
                    "INSERT OR IGNORE INTO birthday_guild_logs (guild_id, user_id, year) VALUES (?, ?, ?)",
                    (str(guild.id), uid, year)
                )
                if cur.rowcount == 0:
                    continue

            embed = make_econ_embed(
                "🎂 SELAMAT ULANG TAHUN!",
                (
                    f"Hari ini adalah hari spesial untuk {member.mention}!\n\n"
                    f"Semoga panjang umur, sehat selalu, dan makin betah di **{guild.name}**!\n"
                    + (f"🎁 Hadiah Ulang Tahun: **+{format_cash(BIRTHDAY_DEFAULT_CASH)}** telah masuk ke Wallet!" if reward_granted else "")
                ),
                color=ECON_COLOR_ACCENT
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text="ΛΞTHERBØT • Birthday System")
            try:
                await ch.send(
                    content=member.mention,
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(users=True)
                )
            except discord.HTTPException:
                pass


@process_birthdays.before_loop
async def before_process_birthdays():
    await bot.wait_until_ready()


@bot.group(name="birthday", aliases=["bday", "ultah"], invoke_without_command=True)
async def birthday_cmd(ctx):
    """Lihat daftar ulang tahun member di server ini."""
    if ctx.guild is None:
        return
    with get_db() as db:
        mine = db.execute("SELECT day, month FROM birthdays WHERE user_id = ?", (str(ctx.author.id),)).fetchone()
        all_rows = db.execute("SELECT user_id, day, month FROM birthdays ORDER BY month ASC, day ASC").fetchall()
        cfg = db.execute("SELECT channel_id FROM birthday_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()

    my_txt = f"**{mine['day']:02d} {MONTH_NAMES_ID[mine['month']]}**" if mine else "Belum diatur (`!birthday set DD-MM`)"
    ch_txt = f"<#{cfg['channel_id']}>" if (cfg and cfg["channel_id"]) else "Belum diatur Admin"

    server_bdays = []
    for r in all_rows:
        m = ctx.guild.get_member(int(r["user_id"]))
        if m and not m.bot:
            server_bdays.append(f"• **{r['day']:02d} {MONTH_NAMES_ID[r['month']]}** — {m.display_name}")

    embed = make_econ_embed(
        "🎂 BIRTHDAY SYSTEM",
        (
            f"**Ulang Tahun Kamu:** {my_txt}\n"
            f"**Channel Ucapan:** {ch_txt}\n"
            f"**Hadiah Otomatis:** {format_cash(BIRTHDAY_DEFAULT_CASH)}"
        ),
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="Daftar Ulang Tahun Server",
        value="\n".join(server_bdays[:15]) if server_bdays else "Belum ada member yang mendaftarkan ulang tahun.",
        inline=False
    )
    embed.add_field(
        name="Command",
        value=(
            "`!birthday set DD-MM` — Simpan tanggal lahirmu (contoh: `!birthday set 15-08`)\n"
            "`!birthday remove` — Hapus data ulang tahunmu\n"
            "`!birthday channel #channel` — Atur channel ucapan (Admin)"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@birthday_cmd.command(name="set")
async def birthday_set(ctx, tanggal: str):
    """Simpan tanggal ulang tahunmu dengan format DD-MM (contoh: 15-08)."""
    clean = tanggal.strip().replace("/", "-")
    match = re.fullmatch(r"(\d{1,2})-(\d{1,2})", clean)
    if not match:
        return await ctx.send(embed=make_econ_embed("❌ FORMAT SALAH", "Gunakan format `DD-MM`.\nContoh: `!birthday set 15-08`", ECON_COLOR_ERROR))

    day, month = int(match.group(1)), int(match.group(2))
    try:
        datetime(2024, month, day)  # 2024 kabisat agar 29-02 valid
    except ValueError:
        return await ctx.send(embed=make_econ_embed("❌ TANGGAL TIDAK VALID", "Tanggal atau bulan tidak valid.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO birthdays (user_id, day, month, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                day = excluded.day,
                month = excluded.month,
                updated_at = excluded.updated_at""",
            (str(ctx.author.id), day, month, now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "🎂 TANGGAL LAHIR DISIMPAN",
        f"Ulang tahunmu disimpan pada **{day:02d} {MONTH_NAMES_ID[month]}**!",
        color=ECON_COLOR_ACCENT
    ))


@birthday_cmd.command(name="remove", aliases=["hapus"])
async def birthday_remove(ctx):
    """Hapus tanggal ulang tahunmu dari bot."""
    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM birthdays WHERE user_id = ?", (str(ctx.author.id),))
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK ADA DATA", "Kamu belum menyimpan tanggal ulang tahun.", ECON_COLOR_DARK))
    await ctx.send(embed=make_econ_embed("✅ DATA DIHAPUS", "Tanggal ulang tahunmu telah dihapus.", color=ECON_COLOR_ACCENT))


@birthday_cmd.command(name="channel")
@commands.has_permissions(administrator=True)
async def birthday_channel(ctx, channel: discord.TextChannel | None = None):
    """Atur channel ucapan ulang tahun (Admin)."""
    ch_id = str(channel.id) if channel else None
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO birthday_settings (guild_id, channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_utc().isoformat())
        )
    msg = f"Ucapan ulang tahun otomatis dikirim ke {channel.mention}." if channel else "Channel ucapan ulang tahun dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ BIRTHDAY CHANNEL", msg, color=ECON_COLOR_ACCENT))


# =========================================
# POLL / VOTING SYSTEM
# =========================================

def _build_poll_embed(poll_row: dict, vote_counts: dict[int, int]) -> discord.Embed:
    options = json.loads(poll_row["options_json"])
    total_votes = sum(vote_counts.values())
    is_closed = int(poll_row["closed"]) == 1

    lines = []
    for idx, opt in enumerate(options):
        cnt = vote_counts.get(idx, 0)
        pct = (cnt / total_votes * 100) if total_votes > 0 else 0.0
        filled = int(round((pct / 100) * 10))
        bar = "█" * filled + "░" * (10 - filled)
        lines.append(f"**{idx + 1}. {opt}**\n`[{bar}]` **{pct:.0f}%** ({cnt} suara)")

    status_txt = "🔒 Voting Ditutup" if is_closed else "🟢 Voting Terbuka"
    embed = make_econ_embed(
        f"📊 POLL #{poll_row['id']} • {poll_row['question']}",
        "\n\n".join(lines),
        color=ECON_COLOR_DARK if is_closed else ECON_COLOR_ACCENT
    )
    embed.add_field(name="Total Pemilih", value=f"**{total_votes}** orang", inline=True)
    embed.add_field(name="Status", value=status_txt, inline=True)
    embed.add_field(name="Pembuat", value=f"<@{poll_row['author_id']}>", inline=True)
    embed.set_footer(text="ΛΞTHERBØT • Poll System (Klik tombol di bawah untuk memilih)")
    return embed


class PollOptionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_poll:vote:(?P<poll_id>\d+):(?P<option_idx>\d+)"
):
    def __init__(self, poll_id: int, option_idx: int, label: str = "Opsi"):
        super().__init__(
            discord.ui.Button(
                label=f"{option_idx + 1}. {label}"[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_poll:vote:{poll_id}:{option_idx}"
            )
        )
        self.poll_id = poll_id
        self.option_idx = option_idx

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("poll_id")), int(match.group("option_idx")), label=item.label or "Opsi")

    async def callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            p_row = db.execute("SELECT * FROM polls WHERE id = ?", (self.poll_id,)).fetchone()
            if not p_row:
                return await interaction.response.send_message("Polling tidak ditemukan.", ephemeral=True)
            if int(p_row["closed"]) == 1:
                return await interaction.response.send_message("Polling ini sudah ditutup.", ephemeral=True)

            existing = db.execute(
                "SELECT option_idx FROM poll_votes WHERE poll_id = ? AND user_id = ?",
                (self.poll_id, uid)
            ).fetchone()
            if existing and int(existing["option_idx"]) == self.option_idx:
                db.execute(
                    "DELETE FROM poll_votes WHERE poll_id = ? AND user_id = ?",
                    (self.poll_id, uid)
                )
            else:
                db.execute(
                    """INSERT INTO poll_votes (poll_id, user_id, option_idx)
                    VALUES (?, ?, ?)
                    ON CONFLICT(poll_id, user_id) DO UPDATE SET option_idx = excluded.option_idx""",
                    (self.poll_id, uid, self.option_idx)
                )

            rows = db.execute(
                "SELECT option_idx, COUNT(*) AS c FROM poll_votes WHERE poll_id = ? GROUP BY option_idx",
                (self.poll_id,)
            ).fetchall()
            counts = {int(r["option_idx"]): int(r["c"]) for r in rows}

        embed = _build_poll_embed(dict(p_row), counts)
        await interaction.response.edit_message(embed=embed)


@bot.command(name="poll")
async def poll_command(ctx, *, konten: str):
    """Buat voting cepat. Format: !poll Pertanyaan | Opsi 1 | Opsi 2 ..."""
    if ctx.guild is None:
        return
    parts = [p.strip() for p in konten.split("|") if p.strip()]
    if len(parts) < 3:
        return await ctx.send(embed=make_econ_embed(
            "❌ FORMAT POLL SALAH",
            "Minimal masukkan **pertanyaan** dan **2 pilihan** dipisah tanda `|`.\nContoh: `!poll Jam mabar? | 19.00 | 20.00 | 21.00`",
            ECON_COLOR_ERROR
        ))

    question = parts[0][:200]
    options = [o[:70] for o in parts[1:9]]

    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO polls (guild_id, channel_id, author_id, question, options_json, closed, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)""",
            (str(ctx.guild.id), str(ctx.channel.id), str(ctx.author.id), question, json.dumps(options), now_utc().isoformat())
        )
        pid = cur.lastrowid
        p_row = dict(db.execute("SELECT * FROM polls WHERE id = ?", (pid,)).fetchone())

    embed = _build_poll_embed(p_row, {})
    view = discord.ui.View(timeout=None)
    for idx, opt in enumerate(options):
        view.add_item(PollOptionButton(pid, idx, opt))

    msg = await ctx.send(embed=embed, view=view)
    with get_db_immediate() as db:
        db.execute("UPDATE polls SET message_id = ? WHERE id = ?", (str(msg.id), pid))


@bot.command(name="pollclose")
async def pollclose_command(ctx, poll_id: int):
    """Tutup polling berdasarkan ID (Pembuat poll atau Admin)."""
    with get_db_immediate() as db:
        p_row = db.execute("SELECT * FROM polls WHERE id = ? AND guild_id = ?", (poll_id, str(ctx.guild.id))).fetchone()
        if not p_row:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Poll `#{poll_id}` tidak ditemukan.", ECON_COLOR_ERROR))
        if int(p_row["author_id"]) != ctx.author.id and not ctx.author.guild_permissions.administrator:
            return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya pembuat poll atau Admin yang bisa menutup poll ini.", ECON_COLOR_ERROR))
        db.execute("UPDATE polls SET closed = 1 WHERE id = ?", (poll_id,))
        updated = dict(db.execute("SELECT * FROM polls WHERE id = ?", (poll_id,)).fetchone())
        rows = db.execute(
            "SELECT option_idx, COUNT(*) AS c FROM poll_votes WHERE poll_id = ? GROUP BY option_idx",
            (poll_id,)
        ).fetchall()
        counts = {int(r["option_idx"]): int(r["c"]) for r in rows}

    ch = ctx.guild.get_channel(int(updated["channel_id"]))
    if ch and updated["message_id"]:
        try:
            msg = await ch.fetch_message(int(updated["message_id"]))
            embed = _build_poll_embed(updated, counts)
            await msg.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
    await ctx.send(embed=make_econ_embed("🔒 POLL DITUTUP", f"Poll `#{poll_id}` telah ditutup.", color=ECON_COLOR_DARK))




# =========================================
# SERVER CHANNEL & CATEGORY STYLER
# =========================================

def _to_unicode_font(text: str, style: str) -> str:
    maps = {
        "sans_bold": (0x1D5D4, 0x1D5EE, 0x1D7EC),
        "sans_italic_bold": (0x1D63C, 0x1D656, 0x1D7EC),
        "serif_bold": (0x1D400, 0x1D41A, 0x1D7CE),
        "mono": (0x1D670, 0x1D68A, 0x1D7F6),
        "sans": (0x1D5A0, 0x1D5BA, 0x1D7E2),
    }
    if style not in maps:
        return text
    up_base, lo_base, dig_base = maps[style]
    out = []
    for ch in text:
        o = ord(ch)
        if 65 <= o <= 90:
            out.append(chr(up_base + (o - 65)))
        elif 97 <= o <= 122:
            out.append(chr(lo_base + (o - 97)))
        elif 48 <= o <= 57:
            out.append(chr(dig_base + (o - 48)))
        else:
            out.append(ch)
    return "".join(out)


def _extract_core_channel_name(raw_name: str) -> str:
    norm = unicodedata.normalize("NFKC", raw_name)
    cleaned = re.sub(r"[^\w\s\-]", " ", norm, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    return cleaned if cleaned else raw_name.strip()


def _pick_channel_emoji(core_name: str, is_voice: bool = False, is_category: bool = False) -> str:
    low = core_name.casefold()
    rules = [
        (("welcome", "selamat", "masuk"), "👋"),
        (("goodbye", "keluar", "leave"), "🚪"),
        (("rule", "peraturan", "tata"), "📜"),
        (("announce", "pengumuman", "update", "info", "berita"), "📢"),
        (("robux", "shop", "store", "toko", "order", "beli", "jajan", "price"), "🛒"),
        (("ticket", "tiket", "cs", "bantuan", "support"), "🎫"),
        (("testi", "review", "ulasan", "rating"), "⭐"),
        (("giveaway", "ga", "hadiah", "drop"), "🎉"),
        (("rank", "level", "leader", "top", "stats", "stat"), "📈"),
        (("econ", "cash", "aeth", "bank", "daily", "work", "uang", "rich"), "💎"),
        (("game", "mini", "slot", "dice", "blackjack", "duel", "casino", "mabar"), "🎮"),
        (("music", "lagu", "radio", "song"), "🎵"),
        (("mod", "log", "admin", "staff", "ban", "strike", "audit"), "🛡️"),
        (("suggest", "saran", "ide"), "💡"),
        (("bday", "birthday", "ultah", "ulang"), "🎂"),
        (("poll", "vote", "voting"), "📊"),
        (("afk", "tidur", "sleep"), "💤"),
        (("meme", "funny", "hiburan", "clips"), "😂"),
        (("media", "foto", "galeri", "art", "gambar"), "🖼️"),
        (("chat", "general", "umum", "lounge", "obrol", "nongkrong"), "💬"),
    ]
    for keywords, emoji in rules:
        if any(k in low for k in keywords):
            return emoji
    if is_category:
        return "⚡"
    if is_voice:
        return "🔊"
    return "📌"


CHANNEL_STYLE_PRESETS = {
    "cyber": {
        "name": "⚡ Cyber Royal (ΛΞTHERBØT)",
        "desc": "Kategori 「 ⚡ 𝗡𝗔𝗠𝗔 」 & Channel │-💬・nama-channel",
        "event_emoji": None,
    },
    "minimal": {
        "name": "✦ Clean Minimalist",
        "desc": "Kategori ━━・ 𝐍𝐀𝐌𝐀 ・━━ & Channel ┃💬・nama-channel",
        "event_emoji": None,
    },
    "royal": {
        "name": "👑 Royal Italic",
        "desc": "Kategori ✦ 𝙉𝘼𝙈𝘼 ✦ & Channel ✧・💬・nama-channel",
        "event_emoji": None,
    },
    "brackets": {
        "name": "💠 Tech Brackets",
        "desc": "Kategori 【 ⚡ 𝙽𝙰𝙼𝙰 】 & Channel 〔💬〕nama-channel",
        "event_emoji": None,
    },
    "natal": {
        "name": "🎄 Event Natal / Christmas",
        "desc": "Kategori ❄️ 🎄 𝗡𝗔𝗠𝗔 🎄 ❄️ & Channel 🎄・💬・nama-channel",
        "event_emoji": ("🎄", "❄️"),
    },
    "halloween": {
        "name": "🎃 Event Halloween",
        "desc": "Kategori 🕸️ 🎃 𝗡𝗔𝗠𝗔 🎃 🕸️ & Channel 🎃・💬・nama-channel",
        "event_emoji": ("🎃", "🕸️"),
    },
    "ramadan": {
        "name": "🌙 Event Ramadhan / Lebaran",
        "desc": "Kategori ✨ 🌙 𝗡𝗔𝗠𝗔 🌙 ✨ & Channel 🌙・💬・nama-channel",
        "event_emoji": ("🌙", "✨"),
    },
    "valentine": {
        "name": "💘 Event Valentine",
        "desc": "Kategori 💕 💘 𝗡𝗔𝗠𝗔 💘 💕 & Channel 💘・💬・nama-channel",
        "event_emoji": ("💘", "💕"),
    },
    "newyear": {
        "name": "🎆 Event Tahun Baru",
        "desc": "Kategori ✨ 🎆 𝗡𝗔𝗠𝗔 🎆 ✨ & Channel 🎆・💬・nama-channel",
        "event_emoji": ("🎆", "✨"),
    },
    "imlek": {
        "name": "🧧 Event Imlek / Lunar",
        "desc": "Kategori 🏮 🧧 𝗡𝗔𝗠𝗔 🧧 🏮 & Channel 🧧・💬・nama-channel",
        "event_emoji": ("🧧", "🏮"),
    },
    "kemerdekaan": {
        "name": "🇮🇩 Event 17 Agustus",
        "desc": "Kategori 🇮🇩 🔥 𝗡𝗔𝗠𝗔 🔥 🇮🇩 & Channel 🇮🇩・💬・nama-channel",
        "event_emoji": ("🇮🇩", "🔥"),
    },
}

CHANNEL_STYLE_SCOPES = {
    "all": ("🌐 Semua (Kategori & Channel)", "Mengubah nama kategori dan semua channel."),
    "channels": ("💬 Channel Saja (Kategori Tetap)", "Hanya mengubah channel teks & voice, kategori tidak disentuh."),
    "categories": ("📁 Kategori Saja", "Hanya mengubah nama kategori."),
}


def _format_styled_name(ch: discord.abc.GuildChannel, preset_key: str) -> str:
    is_cat = isinstance(ch, discord.CategoryChannel)
    is_voice = isinstance(ch, (discord.VoiceChannel, discord.StageChannel))
    core = _extract_core_channel_name(ch.name)
    emoji = _pick_channel_emoji(core, is_voice=is_voice, is_category=is_cat)
    meta = CHANNEL_STYLE_PRESETS[preset_key]
    ev_pair = meta.get("event_emoji")

    if is_cat:
        upper_core = core.replace("-", " ").upper()
        if ev_pair:
            ev_main, ev_side = ev_pair
            styled = f"{ev_side} {ev_main} {_to_unicode_font(upper_core, 'sans_bold')} {ev_main} {ev_side}"
        elif preset_key == "cyber":
            styled = f"「 {emoji} {_to_unicode_font(upper_core, 'sans_bold')} 」"
        elif preset_key == "minimal":
            styled = f"━━・ {_to_unicode_font(upper_core, 'serif_bold')} ・━━"
        elif preset_key == "royal":
            styled = f"✦ {_to_unicode_font(upper_core, 'sans_italic_bold')} ✦"
        else:
            styled = f"【 {emoji} {_to_unicode_font(upper_core, 'mono')} 】"
        return styled[:100]

    if is_voice:
        title_core = core.replace("-", " ").title()
        if ev_pair:
            ev_main, _ = ev_pair
            styled = f"{ev_main}・{emoji}・{title_core}"
        elif preset_key == "cyber":
            styled = f"│-{emoji}・{title_core}"
        elif preset_key == "minimal":
            styled = f"┃{emoji}・{title_core}"
        elif preset_key == "royal":
            styled = f"✧・{emoji}・{_to_unicode_font(title_core, 'sans')}"
        else:
            styled = f"〔{emoji}〕{title_core}"
        return styled[:100]

    slug_core = re.sub(r"\s+", "-", core.casefold()).strip("-") or core.casefold()
    if ev_pair:
        ev_main, _ = ev_pair
        styled = f"{ev_main}・{emoji}・{slug_core}"
    elif preset_key == "cyber":
        styled = f"│-{emoji}・{slug_core}"
    elif preset_key == "minimal":
        styled = f"┃{emoji}・{slug_core}"
    elif preset_key == "royal":
        styled = f"✧・{emoji}・{slug_core}"
    else:
        styled = f"〔{emoji}〕{slug_core}"
    return styled[:100]


def _get_protected_channel_ids(guild_id: int) -> set[int]:
    protected: set[int] = set()
    with get_db() as db:
        s_row = db.execute(
            "SELECT category_id, members_channel_id, online_channel_id, voice_channel_id FROM server_stats_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()
        if s_row:
            for col in ("category_id", "members_channel_id", "online_channel_id", "voice_channel_id"):
                if s_row[col]:
                    protected.add(int(s_row[col]))
        tv_rows = db.execute(
            "SELECT channel_id FROM tempvoice_channels WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchall()
        for r in tv_rows:
            protected.add(int(r["channel_id"]))
    return protected


def _format_styled_guild_name(guild_name: str, preset_key: str) -> str:
    core = _extract_core_channel_name(guild_name).upper()
    meta = CHANNEL_STYLE_PRESETS[preset_key]
    ev_pair = meta.get("event_emoji")
    if ev_pair:
        ev_main, ev_side = ev_pair
        styled = f"{ev_main} {_to_unicode_font(core, 'sans_bold')} {ev_side}"
    elif preset_key == "cyber":
        styled = f"⚡ {_to_unicode_font(core, 'sans_bold')}"
    elif preset_key == "minimal":
        styled = f"✦ {_to_unicode_font(core, 'serif_bold')} ✦"
    elif preset_key == "royal":
        styled = f"👑 {_to_unicode_font(core, 'sans_italic_bold')}"
    else:
        styled = f"【 {_to_unicode_font(core, 'mono')} 】"
    return styled[:100]


def _should_style_channel(ch: discord.abc.GuildChannel, scope_key: str) -> bool:
    is_cat = isinstance(ch, discord.CategoryChannel)
    if scope_key == "channels" and is_cat:
        return False
    if scope_key == "categories" and not is_cat:
        return False
    return True


def _build_styler_preview_embed(
    guild: discord.Guild,
    preset_key: str,
    scope_key: str = "all",
    include_guild_name: bool = False
) -> discord.Embed:
    meta = CHANNEL_STYLE_PRESETS[preset_key]
    scope_name, _ = CHANNEL_STYLE_SCOPES[scope_key]
    protected = _get_protected_channel_ids(guild.id)

    cat_previews = []
    ch_previews = []
    for ch in sorted(guild.channels, key=lambda c: c.position):
        if ch.id in protected or not _should_style_channel(ch, scope_key):
            continue
        new_name = _format_styled_name(ch, preset_key)
        if isinstance(ch, discord.CategoryChannel) and len(cat_previews) < 5:
            cat_previews.append(f"`{ch.name}` → **{new_name}**")
        elif not isinstance(ch, discord.CategoryChannel) and len(ch_previews) < 8:
            ch_previews.append(f"`{ch.name}` → **{new_name}**")

    guild_preview_line = ""
    if include_guild_name:
        new_gname = _format_styled_guild_name(guild.name, preset_key)
        guild_preview_line = f"\n• **Preview Nama Server:** `{guild.name}` → **{new_gname}**"

    embed = make_econ_embed(
        "🎨 SERVER CHANNEL & EVENT STYLER",
        (
            f"**Tema Dipilih:** {meta['name']}\n"
            f"**Target:** {scope_name}\n"
            f"**Ikut Ubah Nama Server:** {'✅ YA' if include_guild_name else '❌ TIDAK'}"
            f"{guild_preview_line}\n"
            f"*{meta['desc']}*\n\n"
            "• **Tidak menghapus** server, channel, atau kategori apa pun.\n"
            "• **Aman berganti-ganti event**: Bisa pindah tema kapan saja tanpa menumpuk simbol.\n"
            "• **Backup otomatis**: Kembalikan nama awal kapan saja lewat **Undo**."
        ),
        color=ECON_COLOR_ACCENT
    )
    if scope_key != "channels":
        embed.add_field(
            name="📁 Contoh Kategori",
            value="\n".join(cat_previews) if cat_previews else "Tidak ada kategori.",
            inline=False
        )
    if scope_key != "categories":
        embed.add_field(
            name="💬 Contoh Channel",
            value="\n".join(ch_previews) if ch_previews else "Tidak ada channel.",
            inline=False
        )
    return embed


class ChannelStylerSelect(discord.ui.Select):
    def __init__(self, current_preset: str = "cyber"):
        options = [
            discord.SelectOption(
                label=meta["name"],
                value=key,
                description=meta["desc"][:100],
                default=(key == current_preset)
            )
            for key, meta in CHANNEL_STYLE_PRESETS.items()
        ]
        super().__init__(
            placeholder="1. Pilih tema permanen atau tema event...",
            min_values=1,
            max_values=1,
            options=options,
            row=0
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.preset_key = self.values[0]
        for opt in self.options:
            opt.default = (opt.value == self.view.preset_key)
        embed = _build_styler_preview_embed(
            interaction.guild, self.view.preset_key, self.view.scope_key, self.view.include_guild_name
        )
        await interaction.response.edit_message(embed=embed, view=self.view)


class ChannelStylerScopeSelect(discord.ui.Select):
    def __init__(self, current_scope: str = "all"):
        options = [
            discord.SelectOption(
                label=label,
                value=key,
                description=desc[:100],
                default=(key == current_scope)
            )
            for key, (label, desc) in CHANNEL_STYLE_SCOPES.items()
        ]
        super().__init__(
            placeholder="2. Pilih target (Semua / Channel Saja / Kategori Saja)...",
            min_values=1,
            max_values=1,
            options=options,
            row=1
        )

    async def callback(self, interaction: discord.Interaction):
        self.view.scope_key = self.values[0]
        for opt in self.options:
            opt.default = (opt.value == self.view.scope_key)
        embed = _build_styler_preview_embed(
            interaction.guild, self.view.preset_key, self.view.scope_key, self.view.include_guild_name
        )
        await interaction.response.edit_message(embed=embed, view=self.view)


class ChannelStylerView(discord.ui.View):
    def __init__(
        self,
        author_id: int,
        preset_key: str = "cyber",
        scope_key: str = "all",
        include_guild_name: bool = False
    ):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.preset_key = preset_key
        self.scope_key = scope_key
        self.include_guild_name = include_guild_name
        self.busy = False
        self.add_item(ChannelStylerSelect(preset_key))
        self.add_item(ChannelStylerScopeSelect(scope_key))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Menu ini hanya untuk Admin yang membukanya.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="✅ Terapkan ke Server", style=discord.ButtonStyle.success, row=2)
    async def apply_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.busy:
            return await interaction.response.send_message("Proses update sedang berjalan...", ephemeral=True)
        guild = interaction.guild
        me = guild.me
        if not me or not me.guild_permissions.manage_channels:
            return await interaction.response.send_message(
                "❌ Bot tidak memiliki izin **Manage Channels**.",
                ephemeral=True
            )
        if self.include_guild_name and not me.guild_permissions.manage_guild:
            return await interaction.response.send_message(
                "❌ Bot membutuhkan izin **Manage Server** untuk mengubah nama server.",
                ephemeral=True
            )

        self.busy = True
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed(
                "⏳ MEMPERBARUI TAMPILAN SERVER...",
                "Sedang memperbarui tampilan server secara bertahap (aman dari rate limit Discord). Mohon tunggu...",
                color=ECON_COLOR_PRIMARY
            ),
            view=self
        )

        protected = _get_protected_channel_ids(guild.id)
        now_iso = now_utc().isoformat()
        updated_count = 0
        skipped_count = 0
        guild_name_updated = False

        with get_db_immediate() as db:
            db.execute("DELETE FROM channel_style_backups WHERE guild_id = ?", (str(guild.id),))
            if self.include_guild_name:
                db.execute(
                    "INSERT INTO channel_style_backups (guild_id, channel_id, old_name, saved_at) VALUES (?, ?, ?, ?)",
                    (str(guild.id), "__GUILD_NAME__", guild.name, now_iso)
                )
            for ch in guild.channels:
                if ch.id in protected or not _should_style_channel(ch, self.scope_key):
                    continue
                db.execute(
                    "INSERT INTO channel_style_backups (guild_id, channel_id, old_name, saved_at) VALUES (?, ?, ?, ?)",
                    (str(guild.id), str(ch.id), ch.name, now_iso)
                )

        if self.include_guild_name:
            new_gname = _format_styled_guild_name(guild.name, self.preset_key)
            if guild.name != new_gname:
                try:
                    await guild.edit(name=new_gname, reason=f"ΛΞTHERBØT Server Styler ({self.preset_key})")
                    guild_name_updated = True
                except discord.HTTPException:
                    pass

        ordered = sorted(guild.channels, key=lambda c: (0 if isinstance(c, discord.CategoryChannel) else 1, c.position))
        for ch in ordered:
            if ch.id in protected or not _should_style_channel(ch, self.scope_key):
                skipped_count += 1
                continue
            new_name = _format_styled_name(ch, self.preset_key)
            if ch.name == new_name:
                skipped_count += 1
                continue
            try:
                await ch.edit(name=new_name, reason=f"ΛΞTHERBØT Channel Styler ({self.preset_key})")
                updated_count += 1
                await asyncio.sleep(0.55)
            except discord.HTTPException:
                skipped_count += 1

        scope_name, _ = CHANNEL_STYLE_SCOPES[self.scope_key]
        gname_txt = f"\n• **Nama Server:** Diperbarui menjadi **{guild.name}**" if guild_name_updated else ""
        result_embed = make_econ_embed(
            "✅ TAMPILAN SERVER DIPERBARUI",
            (
                f"**Tema:** {CHANNEL_STYLE_PRESETS[self.preset_key]['name']}\n"
                f"**Target:** {scope_name}{gname_txt}\n"
                f"• **Channel/Kategori Diperbarui:** `{updated_count}`\n"
                f"• **Dilewati (Sama / Dilindungi):** `{skipped_count}`\n\n"
                "Jika ingin mengembalikan nama sebelumnya, jalankan `!stylechannels undo`."
            ),
            color=ECON_COLOR_ACCENT
        )
        await interaction.edit_original_response(embed=result_embed, view=None)

    @discord.ui.button(label="🏷️ Nama Server: OFF", style=discord.ButtonStyle.secondary, row=2)
    async def toggle_guild_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.busy:
            return await interaction.response.send_message("Proses sedang berjalan...", ephemeral=True)
        self.include_guild_name = not self.include_guild_name
        button.label = "🏷️ Nama Server: ON" if self.include_guild_name else "🏷️ Nama Server: OFF"
        button.style = discord.ButtonStyle.primary if self.include_guild_name else discord.ButtonStyle.secondary
        embed = _build_styler_preview_embed(
            interaction.guild, self.preset_key, self.scope_key, self.include_guild_name
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="↩️ Undo", style=discord.ButtonStyle.danger, row=2)
    async def undo_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.busy:
            return await interaction.response.send_message("Proses sedang berjalan...", ephemeral=True)
        guild = interaction.guild
        with get_db() as db:
            backups = db.execute(
                "SELECT channel_id, old_name FROM channel_style_backups WHERE guild_id = ?",
                (str(guild.id),)
            ).fetchall()
        if not backups:
            return await interaction.response.send_message(
                "Belum ada backup nama channel sebelumnya di server ini.",
                ephemeral=True
            )

        self.busy = True
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("⏳ MENGEMBALIKAN NAMA SERVER...", "Sedang memulihkan nama dari backup...", color=ECON_COLOR_PRIMARY),
            view=self
        )

        restored = 0
        guild_restored = False
        for b in backups:
            if b["channel_id"] == "__GUILD_NAME__":
                if guild.name != b["old_name"]:
                    try:
                        await guild.edit(name=b["old_name"], reason="ΛΞTHERBØT Server Styler Undo")
                        guild_restored = True
                    except discord.HTTPException:
                        pass
                continue
            ch = guild.get_channel(int(b["channel_id"]))
            if ch and ch.name != b["old_name"]:
                try:
                    await ch.edit(name=b["old_name"], reason="ΛΞTHERBØT Channel Styler Undo")
                    restored += 1
                    await asyncio.sleep(0.55)
                except discord.HTTPException:
                    pass

        extra_txt = " (termasuk nama server)" if guild_restored else ""
        await interaction.edit_original_response(
            embed=make_econ_embed(
                "↩️ NAMA SERVER DIPULIHKAN",
                f"Berhasil mengembalikan **{restored}** kategori/channel{extra_txt} ke nama sebelumnya.",
                color=ECON_COLOR_ACCENT
            ),
            view=None
        )


@bot.group(name="stylechannels", aliases=["stylech", "rapikanchannel"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def stylechannels_cmd(ctx):
    """Perbarui gaya font & tema event seluruh kategori/channel/server tanpa menghapusnya (Admin)."""
    if ctx.guild is None:
        return
    embed = _build_styler_preview_embed(ctx.guild, "cyber", "all", False)
    view = ChannelStylerView(ctx.author.id, "cyber", "all", False)
    await ctx.send(embed=embed, view=view)


@stylechannels_cmd.command(name="undo", aliases=["restore"])
@commands.has_permissions(administrator=True)
async def stylechannels_undo(ctx):
    """Kembalikan nama server/kategori/channel ke backup terakhir sebelum di-style (Admin)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        backups = db.execute(
            "SELECT channel_id, old_name FROM channel_style_backups WHERE guild_id = ?",
            (str(ctx.guild.id),)
        ).fetchall()
    if not backups:
        return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK ADA BACKUP", "Belum ada backup nama channel tersimpan.", ECON_COLOR_DARK))

    msg = await ctx.send(embed=make_econ_embed("⏳ MEMULIHKAN NAMA SERVER...", "Mohon tunggu sebentar...", ECON_COLOR_PRIMARY))
    restored = 0
    guild_restored = False
    for b in backups:
        if b["channel_id"] == "__GUILD_NAME__":
            if ctx.guild.name != b["old_name"]:
                try:
                    await ctx.guild.edit(name=b["old_name"], reason="ΛΞTHERBØT Server Styler Undo")
                    guild_restored = True
                except discord.HTTPException:
                    pass
            continue
        ch = ctx.guild.get_channel(int(b["channel_id"]))
        if ch and ch.name != b["old_name"]:
            try:
                await ch.edit(name=b["old_name"], reason="ΛΞTHERBØT Channel Styler Undo")
                restored += 1
                await asyncio.sleep(0.55)
            except discord.HTTPException:
                pass
    extra_txt = " (termasuk nama server)" if guild_restored else ""
    await msg.edit(embed=make_econ_embed(
        "↩️ NAMA SERVER DIPULIHKAN",
        f"Berhasil mengembalikan **{restored}** kategori/channel{extra_txt} ke nama sebelumnya.",
        color=ECON_COLOR_ACCENT
    ))



# =========================================
# CASH DROP (AMPLOP REBUTAN)
# =========================================

class CashDropButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_drop:claim:(?P<drop_id>\d+)"
):
    def __init__(self, drop_id: int):
        super().__init__(
            discord.ui.Button(
                label="💰 Rebut Cepat!",
                style=discord.ButtonStyle.success,
                custom_id=f"aetherbot_drop:claim:{drop_id}"
            )
        )
        self.drop_id = drop_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("drop_id")))

    async def callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()

        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                d_row = db.execute("SELECT * FROM cash_drops WHERE id = ?", (self.drop_id,)).fetchone()
                if not d_row:
                    return await interaction.response.send_message("Drop ini tidak ditemukan.", ephemeral=True)
                if int(d_row["sender_id"]) == interaction.user.id:
                    return await interaction.response.send_message("Kamu tidak bisa merebut drop milikmu sendiri!", ephemeral=True)
                if int(d_row["claimed_count"]) >= int(d_row["max_claims"]) or int(d_row["remaining_amount"]) <= 0:
                    return await interaction.response.send_message("Yah, amplop ini sudah habis direbut orang lain!", ephemeral=True)

                already = db.execute(
                    "SELECT 1 FROM cash_drop_claims WHERE drop_id = ? AND user_id = ?",
                    (self.drop_id, uid)
                ).fetchone()
                if already:
                    return await interaction.response.send_message("Kamu sudah mengambil bagian dari amplop ini!", ephemeral=True)

                slots_left = int(d_row["max_claims"]) - int(d_row["claimed_count"])
                rem = int(d_row["remaining_amount"])
                if slots_left <= 1:
                    share = rem
                else:
                    avg = rem // slots_left
                    low = max(1, int(avg * 0.6))
                    high = max(low, min(rem - (slots_left - 1), int(avg * 1.4)))
                    share = SECURE_RNG.randint(low, high)

                _ensure_econ_account_tx(db, uid, now_iso)
                db.execute(
                    "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                    (share, now_iso, uid)
                )
                acc_row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "cash_drop_claim", share,
                    int(acc_row["wallet"]), int(acc_row["bank"]),
                    f"Rebut Cash Drop #{self.drop_id}",
                    related_user_id=d_row["sender_id"], guild_id=d_row["guild_id"], timestamp=now_iso
                )
                db.execute(
                    "INSERT INTO cash_drop_claims (drop_id, user_id, amount, claimed_at) VALUES (?, ?, ?, ?)",
                    (self.drop_id, uid, share, now_iso)
                )
                new_claimed = int(d_row["claimed_count"]) + 1
                new_rem = rem - share
                db.execute(
                    "UPDATE cash_drops SET claimed_count = ?, remaining_amount = ? WHERE id = ?",
                    (new_claimed, new_rem, self.drop_id)
                )
                claims = db.execute(
                    "SELECT user_id, amount FROM cash_drop_claims WHERE drop_id = ?",
                    (self.drop_id,)
                ).fetchall()

        finished = new_claimed >= int(d_row["max_claims"]) or new_rem <= 0
        winners_lines = [f"• <@{c['user_id']}>: **+{format_cash(int(c['amount']))}**" for c in claims]
        embed = make_econ_embed(
            "🧧 AMPLOP REBUTAN HABIS!" if finished else "🧧 CASH DROP • REBUT CEPAT!",
            (
                f"Dari: <@{d_row['sender_id']}>\n"
                f"Total Hadiah: **{format_cash(int(d_row['total_amount']))}** ({new_claimed}/{d_row['max_claims']} penerima)\n\n"
                + "\n".join(winners_lines)
            ),
            color=ECON_COLOR_DARK if finished else ECON_COLOR_ACCENT
        )
        if finished:
            view = discord.ui.View(timeout=None)
            view.add_item(discord.ui.Button(label="🧧 Amplop Habis", style=discord.ButtonStyle.secondary, disabled=True))
            await interaction.response.edit_message(embed=embed, view=view)
        else:
            await interaction.response.edit_message(embed=embed)
        await interaction.followup.send(f"💰 Kamu berhasil merebut **{format_cash(share)}**!", ephemeral=True)


@bot.command(name="drop")
async def drop_command(ctx, jumlah: str, kuota: int = 1):
    """Jatuhkan amplop AETH Cash di chat untuk direbut cepat. Contoh: !drop 5000 5"""
    if ctx.guild is None:
        return
    if kuota < 1 or kuota > 20:
        return await ctx.send(embed=make_econ_embed("❌ KUOTA TIDAK VALID", "Kuota penerima harus `1` sampai `20` orang.", ECON_COLOR_ERROR))

    acc = get_econ_account(ctx.author.id)
    try:
        amount = parse_amount(jumlah, acc["wallet"])
    except ValueError as err:
        return await ctx.send(embed=make_econ_embed("❌ INPUT TIDAK VALID", str(err), ECON_COLOR_ERROR))

    if amount < max(100, kuota * 10):
        return await ctx.send(embed=make_econ_embed("❌ JUMLAH TERLALU KECIL", f"Minimal drop adalah **{format_cash(max(100, kuota * 10))}**.", ECON_COLOR_ERROR))

    now_iso = now_utc().isoformat()
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id)

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            cur = db.execute(
                "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                (amount, now_iso, uid, amount)
            )
            if cur.rowcount == 0:
                return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Wallet kamu tidak cukup untuk drop **{format_cash(amount)}**.", ECON_COLOR_ERROR))
            acc_after = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "cash_drop_send", -amount,
                int(acc_after["wallet"]), int(acc_after["bank"]),
                f"Drop {amount} AETH Cash untuk {kuota} orang",
                guild_id=gid, timestamp=now_iso
            )
            cur_drop = db.execute(
                """INSERT INTO cash_drops
                (guild_id, channel_id, sender_id, total_amount, max_claims, claimed_count, remaining_amount, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)""",
                (gid, str(ctx.channel.id), uid, amount, kuota, amount, now_iso)
            )
            drop_id = cur_drop.lastrowid

    embed = make_econ_embed(
        "🧧 CASH DROP • REBUT CEPAT!",
        (
            f"{ctx.author.mention} menjatuhkan **{format_cash(amount)}**!\n"
            f"Klik tombol di bawah untuk merebutnya (**{kuota} orang tercepat**)."
        ),
        color=ECON_COLOR_ACCENT
    )
    view = discord.ui.View(timeout=None)
    view.add_item(CashDropButton(drop_id))
    await ctx.send(embed=embed, view=view)


# =========================================
# TRIVIA BERHADIAH
# =========================================

TRIVIA_QUESTIONS = [
    ("Apa planet terbesar di tata surya kita?", ["Jupiter", "Saturnus", "Neptunus", "Mars"], 0),
    ("Mata uang resmi negara Jepang adalah...", ["Yuan", "Won", "Yen", "Baht"], 2),
    ("Dalam game Roblox, mata uang premiumnya disebut...", ["V-Bucks", "Robux", "Diamonds", "Coins"], 1),
    ("Berapa jumlah provinsi di Indonesia saat ini?", ["34", "36", "38", "40"], 2),
    ("Siapa pencipta karakter Mario Bros?", ["Hideo Kojima", "Shigeru Miyamoto", "Gabe Newell", "Notch"], 1),
    ("Gunung tertinggi di Indonesia adalah...", ["Semeru", "Rinjani", "Puncak Jaya", "Kerinci"], 2),
    ("Bahasa pemrograman utama yang digunakan oleh ΛΞTHERBØT adalah...", ["Java", "Python", "C++", "Ruby"], 1),
    ("Berapa hasil dari 15 × 12?", ["160", "170", "180", "190"], 2),
    ("Apa kepanjangan dari CPU?", ["Central Processing Unit", "Computer Personal Unit", "Central Power Unit", "Core Program Unit"], 0),
    ("Negara dengan julukan Negeri Tirai Bambu adalah...", ["Jepang", "Korea Selatan", "Tiongkok", "Thailand"], 2),
    ("Game Minecraft awalnya dibuat oleh...", ["Notch", "Roblox Corp", "Valve", "Epic Games"], 0),
    ("Samudra terluas di dunia adalah...", ["Atlantik", "Hindia", "Pasifik", "Arktik"], 2),
    ("Berapa hari dalam tahun kabisat?", ["364", "365", "366", "367"], 2),
    ("Simbol kimia untuk emas adalah...", ["Ag", "Au", "Fe", "Cu"], 1),
    ("Ibukota negara Australia adalah...", ["Sydney", "Melbourne", "Canberra", "Perth"], 2),
]

_ACTIVE_TRIVIA_CHANNELS: set[int] = set()


class TriviaView(discord.ui.View):
    def __init__(self, channel_id: int, guild_id: int, question: str, options: list[str], correct_idx: int, reward: int):
        super().__init__(timeout=25)
        self.channel_id = channel_id
        self.guild_id = guild_id
        self.question = question
        self.options = options
        self.correct_idx = correct_idx
        self.reward = reward
        self.answered_users: set[int] = set()
        self.solved = False
        self.message: discord.Message | None = None

        labels = ["A", "B", "C", "D"]
        for i, opt in enumerate(options):
            btn = discord.ui.Button(label=f"{labels[i]}. {opt}"[:80], style=discord.ButtonStyle.secondary, custom_id=f"trivia_opt_{i}")
            btn.callback = self._make_callback(i)
            self.add_item(btn)

    def _make_callback(self, idx: int):
        async def cb(interaction: discord.Interaction):
            if self.solved:
                return await interaction.response.send_message("Pertanyaan ini sudah terjawab!", ephemeral=True)
            if interaction.user.id in self.answered_users:
                return await interaction.response.send_message("Kamu sudah mencoba menjawab pertanyaan ini!", ephemeral=True)

            self.answered_users.add(interaction.user.id)
            if idx != self.correct_idx:
                return await interaction.response.send_message("❌ Jawaban salah! Coba lagi lain kali.", ephemeral=True)

            self.solved = True
            _ACTIVE_TRIVIA_CHANNELS.discard(self.channel_id)
            for child in self.children:
                child.disabled = True

            now_iso = now_utc().isoformat()
            uid = str(interaction.user.id)
            async with get_user_lock(interaction.user.id):
                with get_db_immediate() as db:
                    _ensure_econ_account_tx(db, uid, now_iso)
                    db.execute(
                        "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                        (self.reward, now_iso, uid)
                    )
                    acc_row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(
                        db, uid, "trivia_win", self.reward,
                        int(acc_row["wallet"]), int(acc_row["bank"]),
                        "Menang Trivia Berhadiah",
                        guild_id=str(self.guild_id), timestamp=now_iso
                    )

            embed = make_econ_embed(
                "🧠 TRIVIA TERJAWAB!",
                (
                    f"**Pertanyaan:** {self.question}\n"
                    f"**Jawaban Benar:** `{self.options[self.correct_idx]}`\n\n"
                    f"🏆 Pemenang: {interaction.user.mention} (**+{format_cash(self.reward)}**)"
                ),
                color=ECON_COLOR_ACCENT
            )
            await interaction.response.edit_message(embed=embed, view=self)
        return cb

    async def on_timeout(self):
        _ACTIVE_TRIVIA_CHANNELS.discard(self.channel_id)
        if self.solved:
            return
        self.solved = True
        for child in self.children:
            child.disabled = True
        if self.message:
            try:
                embed = make_econ_embed(
                    "⏳ WAKTU TRIVIA HABIS",
                    f"**Pertanyaan:** {self.question}\n**Jawaban Benar:** `{self.options[self.correct_idx]}`",
                    color=ECON_COLOR_DARK
                )
                await self.message.edit(embed=embed, view=self)
            except discord.HTTPException:
                pass


@bot.command(name="trivia", aliases=["tebak"])
async def trivia_command(ctx):
    """Mainkan trivia berhadiah AETH Cash di channel ini."""
    if ctx.guild is None:
        return
    if ctx.channel.id in _ACTIVE_TRIVIA_CHANNELS:
        return await ctx.send(embed=make_econ_embed("⏳ TRIVIA AKTIF", "Masih ada pertanyaan trivia yang belum selesai di channel ini.", ECON_COLOR_DARK))

    q, opts, ans_idx = SECURE_RNG.choice(TRIVIA_QUESTIONS)
    reward = SECURE_RNG.randint(300, 650)
    _ACTIVE_TRIVIA_CHANNELS.add(ctx.channel.id)

    embed = make_econ_embed(
        "🧠 TRIVIA BERHADIAH",
        f"**{q}**\n\n🎁 Hadiah Tercepat: **{format_cash(reward)}**\n⏳ Waktu: **25 detik**",
        color=ECON_COLOR_PRIMARY
    )
    view = TriviaView(ctx.channel.id, ctx.guild.id, q, opts, ans_idx, reward)
    msg = await ctx.send(embed=embed, view=view)
    view.message = msg


# =========================================
# COUPLE / MARRIAGE SYSTEM (RING TIERS)
# =========================================

MARRIAGE_RINGS = {
    "silver": {
        "name": "Silver Promise Ring",
        "emoji": "💍",
        "price": 100000,
        "shape": "◯ Silvery Cyber Band",
        "art": "╭──( ◯ )──╮  Cincin Perak Berukir Neon",
        "daily_work_pct": 10,
        "voice_pct": 0,
        "game_win_pct": 0,
        "rpg_atk": 5,
        "rpg_def": 5,
        "rpg_hp": 0,
        "rpg_crit": 0,
    },
    "amethyst": {
        "name": "Amethyst Cyber Ring",
        "emoji": "🔮",
        "price": 250000,
        "shape": "◈ Amethyst Hex Cut",
        "art": "╭──( ◈ )──╮  Permata Hex Ungu Bercahaya",
        "daily_work_pct": 20,
        "voice_pct": 10,
        "game_win_pct": 0,
        "rpg_atk": 12,
        "rpg_def": 10,
        "rpg_hp": 0,
        "rpg_crit": 0,
    },
    "obsidian": {
        "name": "Obsidian Eclipse Ring",
        "emoji": "🖤",
        "price": 500000,
        "shape": "❖ Twin-Gem Obsidian",
        "art": "╭─◈( ❖ )◈─╮  Cincin Hitam Berlian Ganda",
        "daily_work_pct": 35,
        "voice_pct": 20,
        "game_win_pct": 3,
        "rpg_atk": 22,
        "rpg_def": 18,
        "rpg_hp": 40,
        "rpg_crit": 0,
    },
    "celestial": {
        "name": "Celestial Starlight Ring",
        "emoji": "✨",
        "price": 750000,
        "shape": "✦ Crown Starlight Halo",
        "art": "╭✧─( ✦ )─✧╮  Cincin Bintang Bertahta Safir",
        "daily_work_pct": 50,
        "voice_pct": 35,
        "game_win_pct": 5,
        "rpg_atk": 35,
        "rpg_def": 28,
        "rpg_hp": 80,
        "rpg_crit": 5,
    },
    "eternal": {
        "name": "Eternal Royal Crown Ring",
        "emoji": "👑",
        "price": 1000000,
        "shape": "♛ Royal Sovereign Crown",
        "art": "══✦( ♛ )✦══  Mahkota Berlian Abadi AFTERHOURS",
        "daily_work_pct": 75,
        "voice_pct": 50,
        "game_win_pct": 8,
        "rpg_atk": 55,
        "rpg_def": 45,
        "rpg_hp": 150,
        "rpg_crit": 10,
    },
}

MARRIAGE_RING_ORDER = ["silver", "amethyst", "obsidian", "celestial", "eternal"]


def _get_marriage_ring(user_id: int, db=None) -> dict | None:
    if user_id is None:
        return None
    uid = str(user_id)
    if db is not None:
        row = db.execute("SELECT ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
    else:
        with get_db() as _db:
            row = _db.execute("SELECT ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return None
    r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
    return {"key": r_key, **MARRIAGE_RINGS[r_key]}


def _format_ring_effects(ring: dict) -> str:
    parts = [f"+{ring['daily_work_pct']}% Daily & Work"]
    if ring.get("voice_pct", 0) > 0:
        parts.append(f"+{ring['voice_pct']}% Voice Cash")
    if ring.get("game_win_pct", 0) > 0:
        parts.append(f"+{ring['game_win_pct']}% Peluang Game")
    rpg_bits = []
    if ring.get("rpg_atk", 0):
        rpg_bits.append(f"+{ring['rpg_atk']} ATK")
    if ring.get("rpg_def", 0):
        rpg_bits.append(f"+{ring['rpg_def']} DEF")
    if ring.get("rpg_hp", 0):
        rpg_bits.append(f"+{ring['rpg_hp']} HP")
    if ring.get("rpg_crit", 0):
        rpg_bits.append(f"+{ring['rpg_crit']}% CRIT")
    if rpg_bits:
        parts.append("RPG: " + ", ".join(rpg_bits))
    return " • ".join(parts)


class MarryView(discord.ui.View):
    def __init__(self, proposer: discord.Member, target: discord.Member, guild_id: int, ring_key: str):
        super().__init__(timeout=90)
        self.proposer = proposer
        self.target = target
        self.guild_id = guild_id
        self.ring_key = ring_key if ring_key in MARRIAGE_RINGS else "silver"
        self.done = False

    @discord.ui.button(label="💍 Terima Lamaran", style=discord.ButtonStyle.success)
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target.id:
            return await interaction.response.send_message(f"Hanya {self.target.mention} yang bisa menjawab.", ephemeral=True)
        if self.done:
            return
        self.done = True
        for c in self.children:
            c.disabled = True

        ring = MARRIAGE_RINGS[self.ring_key]
        price = ring["price"]
        first_id, second_id = sorted([self.proposer.id, self.target.id])
        now_iso = now_utc().isoformat()
        async with get_user_lock(first_id):
            async with get_user_lock(second_id):
                with get_db_immediate() as db:
                    p_uid = str(self.proposer.id)
                    t_uid = str(self.target.id)
                    if db.execute("SELECT 1 FROM marriages WHERE user_id IN (?, ?)", (p_uid, t_uid)).fetchone():
                        return await interaction.response.edit_message(
                            embed=make_econ_embed("❌ GAGAL", "Salah satu dari kalian sudah memiliki pasangan.", ECON_COLOR_ERROR),
                            view=self
                        )
                    _ensure_econ_account_tx(db, p_uid, now_iso)
                    cur = db.execute(
                        "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                        (price, now_iso, p_uid, price)
                    )
                    if cur.rowcount == 0:
                        return await interaction.response.edit_message(
                            embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Wallet {self.proposer.mention} tidak cukup untuk membeli **{ring['emoji']} {ring['name']}** ({format_cash(price)}).", ECON_COLOR_ERROR),
                            view=self
                        )
                    acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (p_uid,)).fetchone()
                    _log_econ_tx(
                        db, p_uid, "marriage_fee", -price,
                        int(acc["wallet"]), int(acc["bank"]),
                        f"Menikah dengan {self.target.display_name} ({ring['name']})",
                        related_user_id=t_uid, guild_id=str(self.guild_id), timestamp=now_iso
                    )
                    db.execute("INSERT INTO marriages (user_id, partner_id, married_at, ring_key) VALUES (?, ?, ?, ?)", (p_uid, t_uid, now_iso, self.ring_key))
                    db.execute("INSERT INTO marriages (user_id, partner_id, married_at, ring_key) VALUES (?, ?, ?, ?)", (t_uid, p_uid, now_iso, self.ring_key))

        await interaction.response.defer()
        marry_gif = await generate_marriage_gif(
            self.proposer.display_name,
            self.target.display_name,
            self.ring_key,
        )
        embed = make_econ_embed(
            f"{ring['emoji']} SELAMAT MENEMPUH HIDUP BARU!",
            (
                f"{self.proposer.mention} ❤️ {self.target.mention} kini resmi berpasangan!\n\n"
                f"**Cincin:** {ring['emoji']} **{ring['name']}**\n"
                f"**Bentuk:** `{ring['art']}`\n"
                f"**Efek Aktif (Untuk Berdua):** {_format_ring_effects(ring)}\n\n"
                f"Status pasangan & cincin sekarang tampil di `!profile`."
            ),
            color=ECON_COLOR_ACCENT
        )
        if marry_gif is not None:
            embed.set_image(url=f"attachment://{marry_gif.filename}")
            await interaction.edit_original_response(embed=embed, view=self, attachments=[marry_gif])
        else:
            await interaction.edit_original_response(embed=embed, view=self)

    @discord.ui.button(label="💔 Tolak", style=discord.ButtonStyle.danger)
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.proposer.id, self.target.id):
            return await interaction.response.send_message("Tidak dapat menekan tombol ini.", ephemeral=True)
        self.done = True
        for c in self.children:
            c.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("💔 LAMARAN DITOLAK", f"{interaction.user.mention} menolak/membatalkan lamaran.", ECON_COLOR_DARK),
            view=self
        )


class MarryRingSelect(discord.ui.Select):
    def __init__(self, selected_key: str):
        options = []
        for k in MARRIAGE_RING_ORDER:
            r = MARRIAGE_RINGS[k]
            options.append(discord.SelectOption(
                label=f"{r['name']} ({format_cash(r['price'])})",
                value=k,
                description=f"{r['shape']} • +{r['daily_work_pct']}% Daily/Work, +{r['rpg_atk']} ATK",
                emoji=r["emoji"],
                default=(k == selected_key),
            ))
        super().__init__(placeholder="Pilih cincin pernikahan (100.000 - 1.000.000)...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        view: MarryRingPickerView = self.view
        if interaction.user.id != view.proposer.id:
            return await interaction.response.send_message("Hanya pengirim lamaran yang dapat memilih cincin.", ephemeral=True)
        view.ring_key = self.values[0]
        for opt in self.options:
            opt.default = (opt.value == view.ring_key)
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class MarryRingPickerView(discord.ui.View):
    def __init__(self, proposer: discord.Member, target: discord.Member, guild_id: int, ring_key: str = "silver"):
        super().__init__(timeout=90)
        self.proposer = proposer
        self.target = target
        self.guild_id = guild_id
        self.ring_key = ring_key
        self.add_item(MarryRingSelect(ring_key))

    def build_embed(self) -> discord.Embed:
        r = MARRIAGE_RINGS[self.ring_key]
        acc = get_econ_account(self.proposer.id)
        saldo_ok = "✅ Saldo Wallet Cukup" if acc["wallet"] >= r["price"] else f"❌ Saldo kurang ({format_cash(acc['wallet'])})"
        return make_econ_embed(
            "💍 PILIH CINCIN LAMARAN",
            (
                f"Melamar: {self.target.mention}\n\n"
                f"**Cincin Dipilih:** {r['emoji']} **{r['name']}**\n"
                f"**Bentuk:** `{r['art']}`\n"
                f"**Harga:** **{format_cash(r['price'])}** ({saldo_ok})\n"
                f"**Efek Spesial (Berdua):** {_format_ring_effects(r)}\n\n"
                f"Pilih tier cincin lewat dropdown di bawah lalu tekan **Kirim Lamaran**."
            ),
            color=ECON_COLOR_PRIMARY
        )

    @discord.ui.button(label="💌 Kirim Lamaran", style=discord.ButtonStyle.success, row=1)
    async def send_proposal_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.proposer.id:
            return await interaction.response.send_message("Hanya pengirim lamaran yang dapat menekan tombol ini.", ephemeral=True)
        r = MARRIAGE_RINGS[self.ring_key]
        acc = get_econ_account(self.proposer.id)
        if acc["wallet"] < r["price"]:
            return await interaction.response.send_message(
                f"❌ Wallet tidak cukup! Butuh **{format_cash(r['price'])}** untuk {r['emoji']} **{r['name']}**.",
                ephemeral=True
            )
        for c in self.children:
            c.disabled = True
        proposal_embed = make_econ_embed(
            f"{r['emoji']} LAMARAN PERNIKAHAN",
            (
                f"{self.proposer.mention} melamar {self.target.mention}!\n\n"
                f"**Cincin:** {r['emoji']} **{r['name']}** (**{format_cash(r['price'])}**)\n"
                f"**Bentuk:** `{r['art']}`\n"
                f"**Efek Spesial (Berdua):** {_format_ring_effects(r)}\n\n"
                f"{self.target.mention}, apakah kamu menerimanya?"
            ),
            color=ECON_COLOR_ACCENT
        )
        await interaction.response.edit_message(content=self.target.mention, embed=proposal_embed, view=MarryView(self.proposer, self.target, self.guild_id, self.ring_key))

    @discord.ui.button(label="✖️ Batal", style=discord.ButtonStyle.secondary, row=1)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.proposer.id:
            return await interaction.response.send_message("Hanya pengirim lamaran yang dapat membatalkan.", ephemeral=True)
        for c in self.children:
            c.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("ℹ️ DIBATALKAN", "Pemilihan cincin lamaran dibatalkan.", ECON_COLOR_DARK),
            view=self
        )


def _build_ring_catalog_embed(ring_key: str) -> discord.Embed:
    r = MARRIAGE_RINGS.get(ring_key, MARRIAGE_RINGS["silver"])
    embed = make_econ_embed(
        f"{r['emoji']} KATALOG CINCIN • {r['name'].upper()}",
        (
            f"**Kode:** `{ring_key}` | **Harga:** **{format_cash(r['price'])}**\n"
            f"**Bentuk:** `{r['art']}`\n"
            f"**Efek Aktif (Berdua):** {_format_ring_effects(r)}\n\n"
            f"Klik tombol di bawah untuk melihat animasi cincin lainnya.\n"
            f"Gunakan `!marry @pasangan {ring_key}` atau `!upgradering {ring_key}`."
        ),
        color=ECON_COLOR_ACCENT
    )
    summary_lines = [
        f"{'▶ ' if k == ring_key else ''}{MARRIAGE_RINGS[k]['emoji']} **{MARRIAGE_RINGS[k]['name']}** (`{k}`) — {format_cash(MARRIAGE_RINGS[k]['price'])}"
        for k in MARRIAGE_RING_ORDER
    ]
    embed.add_field(name="Daftar Semua Tier Cincin", value="\n".join(summary_lines), inline=False)
    return embed


class RingShowcaseButton(discord.ui.Button):
    def __init__(self, ring_key: str, active_key: str):
        r = MARRIAGE_RINGS[ring_key]
        super().__init__(
            label=ring_key.title(),
            emoji=r["emoji"],
            style=discord.ButtonStyle.primary if ring_key == active_key else discord.ButtonStyle.secondary,
        )
        self.ring_key = ring_key

    async def callback(self, interaction: discord.Interaction):
        embed = _build_ring_catalog_embed(self.ring_key)
        new_view = RingCatalogView(self.ring_key)
        await interaction.response.edit_message(embed=embed, view=new_view)


class RingCatalogView(discord.ui.View):
    def __init__(self, active_key: str = "silver"):
        super().__init__(timeout=180)
        for k in MARRIAGE_RING_ORDER:
            self.add_item(RingShowcaseButton(k, active_key))


@bot.command(name="rings", aliases=["cincin"])
async def rings_command(ctx):
    """Lihat katalog cincin pernikahan (100.000 - 1.000.000) beserta bentuk & efek spesialnya."""
    default_key = "silver"
    embed = _build_ring_catalog_embed(default_key)
    view = RingCatalogView(default_key)
    await ctx.send(embed=embed, view=view)


@bot.command(name="marry", aliases=["couple"])
async def marry_command(ctx, pasangan: discord.Member, kode_cincin: str = None):
    """Lamar member lain dengan pilihan cincin (100.000 - 1.000.000 AETH Cash)."""
    if ctx.guild is None:
        return
    if pasangan.bot or pasangan.id == ctx.author.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK VALID", "Pilih member manusia lain untuk dilamar.", ECON_COLOR_ERROR))

    with get_db() as db:
        if db.execute("SELECT 1 FROM marriages WHERE user_id = ?", (str(ctx.author.id),)).fetchone():
            return await ctx.send(embed=make_econ_embed("❌ SUDAH BERPASANGAN", "Kamu sudah punya pasangan. Gunakan `!upgradering` untuk upgrade cincin atau `!divorce` untuk berpisah.", ECON_COLOR_ERROR))
        if db.execute("SELECT 1 FROM marriages WHERE user_id = ?", (str(pasangan.id),)).fetchone():
            return await ctx.send(embed=make_econ_embed("❌ SUDAH BERPASANGAN", f"{pasangan.display_name} sudah memiliki pasangan.", ECON_COLOR_ERROR))

    if kode_cincin is None:
        picker = MarryRingPickerView(ctx.author, pasangan, ctx.guild.id, "silver")
        return await ctx.send(embed=picker.build_embed(), view=picker)

    r_key = kode_cincin.lower().strip()
    if r_key not in MARRIAGE_RINGS:
        return await ctx.send(embed=make_econ_embed("❌ CINCIN TIDAK DITEMUKAN", "Kode cincin: `silver`, `amethyst`, `obsidian`, `celestial`, `eternal`. Ketik `!rings` untuk melihat detail.", ECON_COLOR_ERROR))

    r = MARRIAGE_RINGS[r_key]
    acc = get_econ_account(ctx.author.id)
    if acc["wallet"] < r["price"]:
        return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Harga {r['emoji']} **{r['name']}** adalah **{format_cash(r['price'])}**.", ECON_COLOR_ERROR))

    embed = make_econ_embed(
        f"{r['emoji']} LAMARAN PERNIKAHAN",
        (
            f"{ctx.author.mention} melamar {pasangan.mention}!\n\n"
            f"**Cincin:** {r['emoji']} **{r['name']}** (**{format_cash(r['price'])}**)\n"
            f"**Bentuk:** `{r['art']}`\n"
            f"**Efek Spesial (Berdua):** {_format_ring_effects(r)}\n\n"
            f"{pasangan.mention}, apakah kamu menerimanya?"
        ),
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(content=pasangan.mention, embed=embed, view=MarryView(ctx.author, pasangan, ctx.guild.id, r_key))


@bot.command(name="upgradering", aliases=["upgradecincin"])
async def upgrade_ring_command(ctx, kode_cincin: str):
    """Upgrade cincin pernikahanmu ke tier lebih tinggi dengan membayar selisih harga."""
    if ctx.guild is None:
        return
    new_key = kode_cincin.lower().strip()
    if new_key not in MARRIAGE_RINGS:
        return await ctx.send(embed=make_econ_embed("❌ CINCIN TIDAK DITEMUKAN", "Kode valid: `amethyst`, `obsidian`, `celestial`, `eternal`. Ketik `!rings` untuk katalog.", ECON_COLOR_ERROR))

    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()
    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            row = db.execute("SELECT partner_id, ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
            if not row:
                return await ctx.send(embed=make_econ_embed("❌ BELUM BERPASANGAN", "Kamu belum menikah. Gunakan `!marry @pasangan` dulu.", ECON_COLOR_ERROR))
            old_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
            old_ring = MARRIAGE_RINGS[old_key]
            new_ring = MARRIAGE_RINGS[new_key]
            diff = new_ring["price"] - old_ring["price"]
            if diff <= 0:
                return await ctx.send(embed=make_econ_embed("❌ TIDAK BISA DOWNGRADE", f"Cincin saat ini ({old_ring['emoji']} **{old_ring['name']}**) sudah setara atau lebih tinggi.", ECON_COLOR_ERROR))

            _ensure_econ_account_tx(db, uid, now_iso)
            cur = db.execute(
                "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                (diff, now_iso, uid, diff)
            )
            if cur.rowcount == 0:
                return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Biaya upgrade selisih adalah **{format_cash(diff)}**.", ECON_COLOR_ERROR))

            pid = row["partner_id"]
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "ring_upgrade", -diff,
                int(acc["wallet"]), int(acc["bank"]),
                f"Upgrade cincin nikah ke {new_ring['name']}",
                related_user_id=pid, guild_id=str(ctx.guild.id), timestamp=now_iso
            )
            db.execute("UPDATE marriages SET ring_key = ? WHERE user_id IN (?, ?)", (new_key, uid, pid))

    embed = make_econ_embed(
        f"{new_ring['emoji']} CINCIN DI-UPGRADE!",
        (
            f"{ctx.author.mention} meng-upgrade cincin pasangan dengan <@{pid}>!\n\n"
            f"**Cincin Baru:** {new_ring['emoji']} **{new_ring['name']}**\n"
            f"**Bentuk:** `{new_ring['art']}`\n"
            f"**Biaya Selisih:** **{format_cash(diff)}**\n"
            f"**Efek Baru (Berdua):** {_format_ring_effects(new_ring)}"
        ),
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


@bot.command(name="divorce")
async def divorce_command(ctx):
    """Berpisah dari pasangan saat ini."""
    uid = str(ctx.author.id)
    with get_db_immediate() as db:
        row = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return await ctx.send(embed=make_econ_embed("ℹ️ BELUM BERPASANGAN", "Kamu belum memiliki pasangan.", ECON_COLOR_DARK))
        pid = row["partner_id"]
        db.execute("DELETE FROM marriages WHERE user_id IN (?, ?)", (uid, pid))
    await ctx.send(embed=make_econ_embed("💔 BERPISAH", f"{ctx.author.mention} dan <@{pid}> kini resmi berpisah.", color=ECON_COLOR_DARK))


# =========================================
# RPG SYSTEM: WEAPON, ARMOR, PET, MONSTER & WAR
# =========================================

RPG_WEAPONS = {
    "cyber_blade": {"name": "⚔️ Cyber Blade", "price": 25000, "atk": 15, "crit": 5},
    "plasma_katana": {"name": "⚡ Plasma Katana", "price": 75000, "atk": 35, "crit": 12},
    "void_scythe": {"name": "🔮 Void Scythe", "price": 200000, "atk": 70, "crit": 18},
    "excalibur": {"name": "👑 Excalibur AFTERHOURS", "price": 500000, "atk": 130, "crit": 25},
}

RPG_ARMORS = {
    "cyber_vest": {"name": "🛡️ Cyber Vest", "price": 20000, "def": 12, "hp": 40},
    "titanium_aegis": {"name": "💠 Titanium Aegis", "price": 85000, "def": 30, "hp": 110},
    "obsidian_plate": {"name": "🖤 Obsidian Sovereign", "price": 250000, "def": 60, "hp": 240},
}

RPG_CONSUMABLES = {
    "hp_potion": {"name": "🧪 Hyper Potion", "price": 3500, "desc": "Menambah +35% ATK & +50 HP saat battle berikutnya."},
    "pet_food": {"name": "🍖 Royal Pet Treat", "price": 2500, "desc": "Memberi makan pet (+40 Hunger & +60 Pet XP)."},
}

RPG_PETS = {
    "cyber_wolf": {"name": "🐺 Cyber Wolf", "price": 35000, "atk": 12, "def": 5, "skill": "Shadow Bite"},
    "neon_griffin": {"name": "🦅 Neon Griffin", "price": 120000, "atk": 28, "def": 14, "skill": "Sky Dive"},
    "void_dragon": {"name": "🐉 Void Dragon", "price": 350000, "atk": 55, "def": 28, "skill": "Abyssal Flame"},
}

RPG_MONSTERS = {
    "easy": [
        {"name": "Cyber Slime", "hp": 110, "atk": 14, "def": 4, "cash": (450, 900), "xp": 35},
        {"name": "Neon Rat", "hp": 130, "atk": 17, "def": 5, "cash": (550, 1050), "xp": 45},
    ],
    "medium": [
        {"name": "Shadow Stalker", "hp": 240, "atk": 32, "def": 14, "cash": (1400, 2600), "xp": 90},
        {"name": "Rogue Android", "hp": 280, "atk": 38, "def": 18, "cash": (1700, 3000), "xp": 110},
    ],
    "hard": [
        {"name": "Mecha Golem", "hp": 480, "atk": 64, "def": 32, "cash": (4000, 7500), "xp": 220},
        {"name": "Crimson Wyvern", "hp": 540, "atk": 72, "def": 36, "cash": (4500, 8500), "xp": 250},
    ],
    "boss": [
        {"name": "👑 Void Leviathan [BOSS]", "hp": 950, "atk": 115, "def": 55, "cash": (10000, 20000), "xp": 500},
    ],
}


def _ensure_rpg_profile(user_id: int) -> dict:
    uid = str(user_id)
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "INSERT OR IGNORE INTO rpg_profiles (user_id, updated_at) VALUES (?, ?)",
            (uid, now_iso)
        )
        row = db.execute("SELECT * FROM rpg_profiles WHERE user_id = ?", (uid,)).fetchone()
    return dict(row)


def _compute_combat_stats(user_id: int) -> dict:
    prof = _ensure_rpg_profile(user_id)
    lvl = int(prof["rpg_level"])
    hp = 100 + (lvl - 1) * 18
    atk = 15 + (lvl - 1) * 4
    defense = 5 + (lvl - 1) * 2
    crit = 8

    w_key = prof.get("equipped_weapon")
    if w_key in RPG_WEAPONS:
        atk += RPG_WEAPONS[w_key]["atk"]
        crit += RPG_WEAPONS[w_key]["crit"]

    a_key = prof.get("equipped_armor")
    if a_key in RPG_ARMORS:
        defense += RPG_ARMORS[a_key]["def"]
        hp += RPG_ARMORS[a_key]["hp"]

    p_key = prof.get("equipped_pet")
    pet_data = None
    if p_key in RPG_PETS:
        with get_db() as db:
            p_row = db.execute(
                "SELECT * FROM rpg_pets WHERE user_id = ? AND pet_key = ?",
                (str(user_id), p_key)
            ).fetchone()
        if p_row:
            pet_data = dict(p_row)
            plvl = int(p_row["pet_level"])
            scale = 1 + (plvl - 1) * 0.15
            atk += int(RPG_PETS[p_key]["atk"] * scale)
            defense += int(RPG_PETS[p_key]["def"] * scale)

    ring_data = _get_marriage_ring(user_id)
    if ring_data:
        atk += int(ring_data.get("rpg_atk", 0))
        defense += int(ring_data.get("rpg_def", 0))
        hp += int(ring_data.get("rpg_hp", 0))
        crit += int(ring_data.get("rpg_crit", 0))

    return {
        "profile": prof,
        "level": lvl,
        "hp": hp,
        "atk": atk,
        "def": defense,
        "crit": min(60, crit),
        "pet": pet_data,
        "ring": ring_data,
    }


def _simulate_rpg_fight(name1: str, s1: dict, name2: str, s2: dict) -> tuple[int, list[str]]:
    hp1, hp2 = s1["hp"], s2["hp"]
    logs = []
    for rnd in range(1, 13):
        # Player 1 attacks
        is_crit1 = SECURE_RNG.randint(1, 100) <= s1["crit"]
        dmg1 = max(5, int((s1["atk"] * (1.5 if is_crit1 else 1.0)) - s2["def"] * 0.45 + SECURE_RNG.randint(-3, 6)))
        hp2 = max(0, hp2 - dmg1)
        crit_tag1 = " 💥CRIT!" if is_crit1 else ""
        if hp2 <= 0:
            logs.append(f"R{rnd}: **{name1}** menyerang `{dmg1}`{crit_tag1} → **{name2}** tumbang!")
            return 1, logs[-6:]

        # Player 2 attacks
        is_crit2 = SECURE_RNG.randint(1, 100) <= s2["crit"]
        dmg2 = max(5, int((s2["atk"] * (1.5 if is_crit2 else 1.0)) - s1["def"] * 0.45 + SECURE_RNG.randint(-3, 6)))
        hp1 = max(0, hp1 - dmg2)
        crit_tag2 = " 💥CRIT!" if is_crit2 else ""
        logs.append(f"R{rnd}: {name1} `-{dmg1}`{crit_tag1} | {name2} `-{dmg2}`{crit_tag2} (HP: {hp1} vs {hp2})")
        if hp1 <= 0:
            return 2, logs[-6:]

    winner = 1 if hp1 >= hp2 else 2
    return winner, logs[-6:]


@bot.group(name="rpg", invoke_without_command=True)
async def rpg_cmd(ctx):
    """Lihat status RPG, Weapon, Armor, Pet & toko perlengkapan tempur."""
    stats = _compute_combat_stats(ctx.author.id)
    prof = stats["profile"]
    w_name = RPG_WEAPONS[prof["equipped_weapon"]]["name"] if prof["equipped_weapon"] in RPG_WEAPONS else "Tidak ada"
    a_name = RPG_ARMORS[prof["equipped_armor"]]["name"] if prof["equipped_armor"] in RPG_ARMORS else "Tidak ada"
    p_name = (
        f"{RPG_PETS[prof['equipped_pet']]['name']} (Lv.{stats['pet']['pet_level']})"
        if (prof["equipped_pet"] in RPG_PETS and stats["pet"]) else "Tidak ada"
    )

    embed = make_econ_embed(
        f"⚔️ RPG PROFILE • {ctx.author.display_name}",
        (
            f"**Level RPG:** `{stats['level']}` (XP: `{prof['xp']}/{stats['level'] * 100}`)\n"
            f"**Stats:** ❤️ HP `{stats['hp']}` • ⚔️ ATK `{stats['atk']}` • 🛡️ DEF `{stats['def']}` • 💥 CRIT `{stats['crit']}%`\n"
            f"**Rekor:** 🏆 `{prof['wins']}` Menang / 💀 `{prof['losses']}` Kalah • 👾 Monster: `{prof['monsters_slain']}`"
        ),
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="Weapon", value=w_name, inline=True)
    embed.add_field(name="Armor", value=a_name, inline=True)
    embed.add_field(name="Pet Aktif", value=p_name, inline=True)
    if stats.get("ring"):
        rg = stats["ring"]
        embed.add_field(name=f"{rg['emoji']} Buff Cincin", value=f"{rg['name']} (+{rg['rpg_atk']} ATK / +{rg['rpg_def']} DEF)", inline=False)
    embed.add_field(
        name="Command RPG & War",
        value=(
            "`!rpg shop` — Katalog Weapon, Armor & Item (High-Tier)\n"
            "`!rpg buy <kode_item>` — Beli weapon/armor/item\n"
            "`!rpg equip <kode_item>` — Pasang weapon/armor\n"
            "`!pet` — Lihat & adopsi Pet untuk battle/war\n"
            "`!battle [easy/medium/hard/boss]` — Lawan Monster berhadiah AETH Cash\n"
            "`!war @user [taruhan]` — Duel RPG + Pet antar member!"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@rpg_cmd.command(name="shop")
async def rpg_shop(ctx):
    """Lihat katalog Weapon, Armor, dan Item RPG."""
    acc = get_econ_account(ctx.author.id)
    embed = make_econ_embed(
        "⚒️ ΛΞTHERBØT RPG ARMORY",
        f"Wallet kamu: **{format_cash(acc['wallet'])}**\nBeli dengan `!rpg buy <kode>`",
        color=ECON_COLOR_PRIMARY
    )
    w_lines = [f"• `{k}` — {v['name']} (**+{v['atk']} ATK, +{v['crit']}% CRIT**) — **{format_cash(v['price'])}**" for k, v in RPG_WEAPONS.items()]
    a_lines = [f"• `{k}` — {v['name']} (**+{v['def']} DEF, +{v['hp']} HP**) — **{format_cash(v['price'])}**" for k, v in RPG_ARMORS.items()]
    c_lines = [f"• `{k}` — {v['name']} ({v['desc']}) — **{format_cash(v['price'])}**" for k, v in RPG_CONSUMABLES.items()]
    embed.add_field(name="⚔️ Weapons", value="\n".join(w_lines), inline=False)
    embed.add_field(name="🛡️ Armor", value="\n".join(a_lines), inline=False)
    embed.add_field(name="🎒 Consumables", value="\n".join(c_lines), inline=False)
    await ctx.send(embed=embed)


@rpg_cmd.command(name="buy")
async def rpg_buy(ctx, item_key: str):
    """Beli Weapon, Armor, atau Item RPG."""
    key = item_key.strip().casefold()
    item = RPG_WEAPONS.get(key) or RPG_ARMORS.get(key) or RPG_CONSUMABLES.get(key)
    if not item:
        return await ctx.send(embed=make_econ_embed("❌ ITEM TIDAK ADA", "Cek kode item di `!rpg shop`.", ECON_COLOR_ERROR))

    price = int(item["price"])
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()
    _ensure_rpg_profile(ctx.author.id)

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            if key in RPG_WEAPONS or key in RPG_ARMORS:
                owned = db.execute("SELECT 1 FROM rpg_inventory WHERE user_id = ? AND item_key = ?", (uid, key)).fetchone()
                if owned:
                    return await ctx.send(embed=make_econ_embed("ℹ️ SUDAH DIMILIKI", f"Kamu sudah memiliki {item['name']}. Pasang dengan `!rpg equip {key}`.", ECON_COLOR_DARK))

            _ensure_econ_account_tx(db, uid, now_iso)
            cur = db.execute(
                "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                (price, now_iso, uid, price)
            )
            if cur.rowcount == 0:
                return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Harga {item['name']} adalah **{format_cash(price)}**.", ECON_COLOR_ERROR))

            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "rpg_buy", -price,
                int(acc["wallet"]), int(acc["bank"]),
                f"Beli RPG Item {item['name']}",
                guild_id=str(ctx.guild.id) if ctx.guild else None, timestamp=now_iso
            )
            db.execute(
                """INSERT INTO rpg_inventory (user_id, item_key, quantity)
                VALUES (?, ?, 1)
                ON CONFLICT(user_id, item_key) DO UPDATE SET quantity = quantity + 1""",
                (uid, key)
            )
            if key in RPG_WEAPONS:
                db.execute("UPDATE rpg_profiles SET equipped_weapon = ?, updated_at = ? WHERE user_id = ?", (key, now_iso, uid))
            elif key in RPG_ARMORS:
                db.execute("UPDATE rpg_profiles SET equipped_armor = ?, updated_at = ? WHERE user_id = ?", (key, now_iso, uid))

    await ctx.send(embed=make_econ_embed(
        "✅ PEMBELIAN RPG BERHASIL",
        f"Kamu membeli **{item['name']}** seharga **{format_cash(price)}**!",
        color=ECON_COLOR_ACCENT
    ))


@rpg_cmd.command(name="equip")
async def rpg_equip(ctx, item_key: str):
    """Pasang Weapon atau Armor yang sudah kamu miliki."""
    key = item_key.strip().casefold()
    uid = str(ctx.author.id)
    _ensure_rpg_profile(ctx.author.id)
    with get_db_immediate() as db:
        owned = db.execute("SELECT 1 FROM rpg_inventory WHERE user_id = ? AND item_key = ?", (uid, key)).fetchone()
        if not owned:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK DIMILIKI", "Kamu belum memiliki item ini.", ECON_COLOR_ERROR))
        if key in RPG_WEAPONS:
            db.execute("UPDATE rpg_profiles SET equipped_weapon = ?, updated_at = ? WHERE user_id = ?", (key, now_utc().isoformat(), uid))
            name = RPG_WEAPONS[key]["name"]
        elif key in RPG_ARMORS:
            db.execute("UPDATE rpg_profiles SET equipped_armor = ?, updated_at = ? WHERE user_id = ?", (key, now_utc().isoformat(), uid))
            name = RPG_ARMORS[key]["name"]
        else:
            return await ctx.send(embed=make_econ_embed("❌ BUKAN GEAR", "Item ini tidak bisa di-equip.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ GEAR DIPASANG", f"**{name}** sekarang terpasang di karaktermu!", color=ECON_COLOR_ACCENT))


@bot.group(name="pet", invoke_without_command=True)
async def pet_cmd(ctx):
    """Lihat pet milikmu dan daftar pet yang bisa diadopsi."""
    _ensure_rpg_profile(ctx.author.id)
    uid = str(ctx.author.id)
    with get_db() as db:
        pets = db.execute("SELECT * FROM rpg_pets WHERE user_id = ?", (uid,)).fetchall()
        prof = db.execute("SELECT equipped_pet FROM rpg_profiles WHERE user_id = ?", (uid,)).fetchone()
    eq_pet = prof["equipped_pet"] if prof else None

    embed = make_econ_embed("🐾 ΛΞTHERBØT PET SYSTEM", "Pet ikut bertarung di `!battle` dan `!war` serta memberi bonus stat!", color=ECON_COLOR_ACCENT)
    if pets:
        p_lines = []
        for p in pets:
            tag = " *(Aktif)*" if p["pet_key"] == eq_pet else ""
            p_lines.append(f"• `{p['pet_key']}` — **{p['pet_name']}**{tag} • Lv.`{p['pet_level']}` (XP `{p['pet_xp']}/{p['pet_level'] * 100}`) • Hunger `{p['hunger']}%`")
        embed.add_field(name="Pet Kamu", value="\n".join(p_lines), inline=False)
    else:
        embed.add_field(name="Pet Kamu", value="Belum punya pet. Adopsi di bawah!", inline=False)

    shop_lines = [f"• `{k}` — {v['name']} (+{v['atk']} ATK, +{v['def']} DEF, Skill: *{v['skill']}*) — **{format_cash(v['price'])}**" for k, v in RPG_PETS.items()]
    embed.add_field(name="🏪 Adopsi Pet (High-Tier)", value="\n".join(shop_lines), inline=False)
    embed.add_field(
        name="Command Pet",
        value="`!pet buy <kode>` • `!pet equip <kode>` • `!pet feed` (pakai `pet_food`)",
        inline=False
    )
    await ctx.send(embed=embed)


@pet_cmd.command(name="buy")
async def pet_buy(ctx, pet_key: str):
    """Adopsi pet baru dengan AETH Cash."""
    key = pet_key.strip().casefold()
    if key not in RPG_PETS:
        return await ctx.send(embed=make_econ_embed("❌ PET TIDAK ADA", "Cek kode pet di `!pet`.", ECON_COLOR_ERROR))

    pmeta = RPG_PETS[key]
    price = int(pmeta["price"])
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()
    _ensure_rpg_profile(ctx.author.id)

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            if db.execute("SELECT 1 FROM rpg_pets WHERE user_id = ? AND pet_key = ?", (uid, key)).fetchone():
                return await ctx.send(embed=make_econ_embed("ℹ️ SUDAH PUNYA", f"Kamu sudah memiliki {pmeta['name']}.", ECON_COLOR_DARK))
            _ensure_econ_account_tx(db, uid, now_iso)
            cur = db.execute(
                "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                (price, now_iso, uid, price)
            )
            if cur.rowcount == 0:
                return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Harga {pmeta['name']} adalah **{format_cash(price)}**.", ECON_COLOR_ERROR))
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(db, uid, "pet_buy", -price, int(acc["wallet"]), int(acc["bank"]), f"Adopsi {pmeta['name']}", timestamp=now_iso)
            db.execute(
                "INSERT INTO rpg_pets (user_id, pet_key, pet_name, pet_level, pet_xp, hunger) VALUES (?, ?, ?, 1, 0, 100)",
                (uid, key, pmeta["name"])
            )
            db.execute("UPDATE rpg_profiles SET equipped_pet = ?, updated_at = ? WHERE user_id = ?", (key, now_iso, uid))

    await ctx.send(embed=make_econ_embed("🐾 ADOPSI BERHASIL", f"Selamat! **{pmeta['name']}** kini menjadi pet aktifmu!", color=ECON_COLOR_ACCENT))


@pet_cmd.command(name="equip")
async def pet_equip(ctx, pet_key: str):
    """Pilih pet aktif untuk bertarung."""
    key = pet_key.strip().casefold()
    uid = str(ctx.author.id)
    with get_db_immediate() as db:
        row = db.execute("SELECT pet_name FROM rpg_pets WHERE user_id = ? AND pet_key = ?", (uid, key)).fetchone()
        if not row:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK PUNYA", "Kamu belum mengadopsi pet ini.", ECON_COLOR_ERROR))
        db.execute("UPDATE rpg_profiles SET equipped_pet = ?, updated_at = ? WHERE user_id = ?", (key, now_utc().isoformat(), uid))
    await ctx.send(embed=make_econ_embed("🐾 PET AKTIF DIPILIH", f"**{row['pet_name']}** siap menemanimu bertarung!", color=ECON_COLOR_ACCENT))


@pet_cmd.command(name="feed")
async def pet_feed(ctx):
    """Beri makan pet aktif menggunakan Royal Pet Treat (pet_food) untuk menaikkan levelnya."""
    uid = str(ctx.author.id)
    _ensure_rpg_profile(ctx.author.id)
    with get_db_immediate() as db:
        prof = db.execute("SELECT equipped_pet FROM rpg_profiles WHERE user_id = ?", (uid,)).fetchone()
        if not prof or not prof["equipped_pet"]:
            return await ctx.send(embed=make_econ_embed("❌ BELUM ADA PET AKTIF", "Adopsi/pasang pet dulu lewat `!pet`.", ECON_COLOR_ERROR))
        food = db.execute("SELECT quantity FROM rpg_inventory WHERE user_id = ? AND item_key = 'pet_food'", (uid,)).fetchone()
        if not food or int(food["quantity"]) <= 0:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK ADA MAKANAN", "Beli `pet_food` dulu di `!rpg buy pet_food`.", ECON_COLOR_ERROR))
        db.execute("UPDATE rpg_inventory SET quantity = quantity - 1 WHERE user_id = ? AND item_key = 'pet_food'", (uid,))
        p = db.execute("SELECT * FROM rpg_pets WHERE user_id = ? AND pet_key = ?", (uid, prof["equipped_pet"])).fetchone()
        new_hunger = min(100, int(p["hunger"]) + 40)
        new_xp = int(p["pet_xp"]) + 60
        new_lvl = int(p["pet_level"])
        leveled = False
        while new_xp >= new_lvl * 100:
            new_xp -= new_lvl * 100
            new_lvl += 1
            leveled = True
        db.execute(
            "UPDATE rpg_pets SET hunger = ?, pet_xp = ?, pet_level = ? WHERE user_id = ? AND pet_key = ?",
            (new_hunger, new_xp, new_lvl, uid, prof["equipped_pet"])
        )
    extra = f"\n🎉 **LEVEL UP!** Pet kamu naik ke **Level {new_lvl}**!" if leveled else ""
    await ctx.send(embed=make_econ_embed("🍖 PET DIBERI MAKAN", f"**{p['pet_name']}** kenyang (`{new_hunger}%`) dan mendapat `+60 XP`!{extra}", color=ECON_COLOR_ACCENT))


@bot.command(name="battle", aliases=["hunt"])
async def battle_command(ctx, kesulitan: str = "easy"):
    """Lawan monster untuk mendapatkan AETH Cash dan RPG XP (easy/medium/hard/boss)."""
    diff = kesulitan.strip().casefold()
    if diff not in RPG_MONSTERS:
        return await ctx.send(embed=make_econ_embed("❌ KESULITAN TIDAK VALID", "Pilih: `easy`, `medium`, `hard`, atau `boss`.", ECON_COLOR_ERROR))

    stats = _compute_combat_stats(ctx.author.id)
    prof = stats["profile"]
    now = now_utc()
    if prof["last_battle_at"]:
        elapsed = (now - datetime.fromisoformat(prof["last_battle_at"])).total_seconds()
        if elapsed < 30:
            return await ctx.send(embed=make_econ_embed("⏳ COOLDOWN BATTLE", f"Tunggu **{int(30 - elapsed)} detik** lagi sebelum bertarung kembali.", ECON_COLOR_DARK))

    # Cek apakah punya hp_potion untuk dipakai otomatis jika ada
    used_potion = False
    uid = str(ctx.author.id)
    with get_db_immediate() as db:
        pot = db.execute("SELECT quantity FROM rpg_inventory WHERE user_id = ? AND item_key = 'hp_potion'", (uid,)).fetchone()
        if pot and int(pot["quantity"]) > 0 and diff in {"hard", "boss"}:
            db.execute("UPDATE rpg_inventory SET quantity = quantity - 1 WHERE user_id = ? AND item_key = 'hp_potion'", (uid,))
            stats["hp"] += 50
            stats["atk"] = int(stats["atk"] * 1.35)
            used_potion = True

    monster = SECURE_RNG.choice(RPG_MONSTERS[diff])
    m_stats = {"hp": monster["hp"], "atk": monster["atk"], "def": monster["def"], "crit": 10}
    winner, logs = _simulate_rpg_fight(ctx.author.display_name, stats, monster["name"], m_stats)

    now_iso = now.isoformat()
    if winner == 1:
        cash_reward = SECURE_RNG.randint(monster["cash"][0], monster["cash"][1])
        xp_gain = monster["xp"]
        new_xp = int(prof["xp"]) + xp_gain
        new_lvl = int(prof["rpg_level"])
        leveled = False
        while new_xp >= new_lvl * 100:
            new_xp -= new_lvl * 100
            new_lvl += 1
            leveled = True

        async with get_user_lock(ctx.author.id):
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (cash_reward, now_iso, uid))
                acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "rpg_battle_win", cash_reward,
                    int(acc["wallet"]), int(acc["bank"]),
                    f"Kalahkan {monster['name']} ({diff})",
                    guild_id=str(ctx.guild.id) if ctx.guild else None, timestamp=now_iso
                )
                db.execute(
                    """UPDATE rpg_profiles
                    SET rpg_level = ?, xp = ?, wins = wins + 1, monsters_slain = monsters_slain + 1, last_battle_at = ?, updated_at = ?
                    WHERE user_id = ?""",
                    (new_lvl, new_xp, now_iso, now_iso, uid)
                )
        pot_txt = "\n🧪 *Hyper Potion otomatis terpakai (+35% ATK, +50 HP)!*" if used_potion else ""
        lvl_txt = f"\n🎉 **RPG LEVEL UP!** Naik ke **Level {new_lvl}**!" if leveled else ""
        embed = make_econ_embed(
            f"⚔️ MENANG VS {monster['name'].upper()}",
            "\n".join(logs) + f"\n\n🏆 Hadiah: **+{format_cash(cash_reward)}** & **+{xp_gain} RPG XP**{pot_txt}{lvl_txt}",
            color=ECON_COLOR_ACCENT
        )
    else:
        with get_db_immediate() as db:
            db.execute(
                "UPDATE rpg_profiles SET losses = losses + 1, last_battle_at = ?, updated_at = ? WHERE user_id = ?",
                (now_iso, now_iso, uid)
            )
        embed = make_econ_embed(
            f"💀 KALAH VS {monster['name'].upper()}",
            "\n".join(logs) + "\n\nTingkatkan Weapon, Armor, dan Pet kamu di `!rpg shop` & `!pet`!",
            color=ECON_COLOR_ERROR
        )
    await _send_with_games_gif(ctx, embed)


class WarChallengeView(discord.ui.View):
    def __init__(self, challenger: discord.Member, opponent: discord.Member, bet: int, guild_id: int):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent
        self.bet = bet
        self.guild_id = guild_id
        self.done = False

    @discord.ui.button(label="⚔️ Terima War", style=discord.ButtonStyle.success)
    async def accept_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.opponent.id:
            return await interaction.response.send_message(f"Hanya {self.opponent.mention} yang bisa menerima war ini.", ephemeral=True)
        if self.done:
            return
        self.done = True
        for c in self.children:
            c.disabled = True

        s1 = _compute_combat_stats(self.challenger.id)
        s2 = _compute_combat_stats(self.opponent.id)
        win_idx, logs = _simulate_rpg_fight(self.challenger.display_name, s1, self.opponent.display_name, s2)
        winner = self.challenger if win_idx == 1 else self.opponent
        loser = self.opponent if win_idx == 1 else self.challenger

        now_iso = now_utc().isoformat()
        w_uid = str(winner.id)
        l_uid = str(loser.id)

        if self.bet > 0:
            first_id, second_id = sorted([self.challenger.id, self.opponent.id])
            async with get_user_lock(first_id):
                async with get_user_lock(second_id):
                    with get_db_immediate() as db:
                        _ensure_econ_account_tx(db, w_uid, now_iso)
                        _ensure_econ_account_tx(db, l_uid, now_iso)
                        w_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (w_uid,)).fetchone()
                        l_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (l_uid,)).fetchone()
                        if int(w_acc["wallet"]) < self.bet or int(l_acc["wallet"]) < self.bet:
                            return await interaction.response.edit_message(
                                embed=make_econ_embed("❌ WAR DIBATALKAN", "Saldo salah satu pemain tidak mencukupi.", ECON_COLOR_ERROR),
                                view=self
                            )
                        db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (self.bet, now_iso, l_uid))
                        db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (self.bet, now_iso, w_uid))
                        w_after = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (w_uid,)).fetchone()
                        l_after = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (l_uid,)).fetchone()
                        _log_econ_tx(db, w_uid, "rpg_war_win", self.bet, int(w_after["wallet"]), int(w_after["bank"]), f"Menang RPG War vs {loser.display_name}", related_user_id=l_uid, guild_id=str(self.guild_id), timestamp=now_iso)
                        _log_econ_tx(db, l_uid, "rpg_war_loss", -self.bet, int(l_after["wallet"]), int(l_after["bank"]), f"Kalah RPG War vs {winner.display_name}", related_user_id=w_uid, guild_id=str(self.guild_id), timestamp=now_iso)

        with get_db_immediate() as db:
            db.execute("UPDATE rpg_profiles SET wins = wins + 1, updated_at = ? WHERE user_id = ?", (now_iso, w_uid))
            db.execute("UPDATE rpg_profiles SET losses = losses + 1, updated_at = ? WHERE user_id = ?", (now_iso, l_uid))

        bet_txt = f" (**+{format_cash(self.bet)}**)" if self.bet > 0 else " (Mode Glory)"
        embed = make_econ_embed(
            "⚔️ HASIL RPG & PET WAR",
            "\n".join(logs) + f"\n\n🏆 Pemenang: {winner.mention}{bet_txt}",
            color=ECON_COLOR_ACCENT
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="❌ Tolak", style=discord.ButtonStyle.danger)
    async def decline_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.challenger.id, self.opponent.id):
            return await interaction.response.send_message("Tidak bisa menekan tombol ini.", ephemeral=True)
        self.done = True
        for c in self.children:
            c.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("❌ WAR DITOLAK", f"{interaction.user.mention} menolak/membatalkan tantangan war.", ECON_COLOR_DARK),
            view=self
        )


@bot.command(name="war")
async def war_command(ctx, lawan: discord.Member, taruhan: str = "0"):
    """Ajak member lain bertarung RPG + Weapon + Pet! Contoh: !war @user 5000"""
    if ctx.guild is None:
        return
    if lawan.bot or lawan.id == ctx.author.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK VALID", "Pilih member manusia lain untuk diajak war.", ECON_COLOR_ERROR))

    try:
        bet = parse_non_negative_int(taruhan)
    except ValueError as err:
        return await ctx.send(embed=make_econ_embed("❌ TARUHAN TIDAK VALID", str(err), ECON_COLOR_ERROR))

    if bet > 0:
        if get_econ_account(ctx.author.id)["wallet"] < bet:
            return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", "Saldo Wallet kamu tidak cukup.", ECON_COLOR_ERROR))
        if get_econ_account(lawan.id)["wallet"] < bet:
            return await ctx.send(embed=make_econ_embed("❌ SALDO LAWAN TIDAK CUKUP", f"Saldo Wallet {lawan.display_name} tidak cukup.", ECON_COLOR_ERROR))

    s1 = _compute_combat_stats(ctx.author.id)
    s2 = _compute_combat_stats(lawan.id)
    bet_info = f"Taruhan: **{format_cash(bet)}**" if bet > 0 else "Mode: **Gratis (Glory)**"
    embed = make_econ_embed(
        "⚔️ TANTANGAN RPG & PET WAR",
        (
            f"{ctx.author.mention} (Lv.{s1['level']} • ATK `{s1['atk']}` • DEF `{s1['def']}`) "
            f"menantang {lawan.mention} (Lv.{s2['level']} • ATK `{s2['atk']}` • DEF `{s2['def']}`)!\n\n"
            f"{bet_info}"
        ),
        color=ECON_COLOR_PRIMARY
    )
    await ctx.send(content=lawan.mention, embed=embed, view=WarChallengeView(ctx.author, lawan, bet, ctx.guild.id))





# =========================================
# SERVER BLACKLIST COMMANDS (OWNER ONLY)
# =========================================

@bot.command(name="blacklistserver", aliases=["blserver", "serverbl"])
@is_developer()
async def blacklist_server_command(ctx, guild_id: str = None, *, alasan: str = "Melanggar ketentuan penggunaan ΛΞTHERBØT"):
    """[Owner] Blacklist server agar bot tidak bisa digunakan & semua sistem berhenti di server tersebut."""
    target_gid = None
    if guild_id is not None and guild_id.isdigit():
        target_gid = int(guild_id)
    elif guild_id is not None:
        # Jika argumen pertama bukan angka dan dijalankan di dalam server, anggap sebagai alasan untuk server ini
        if ctx.guild is None:
            return await ctx.send(embed=make_econ_embed("❌ ID TIDAK VALID", "Masukkan Server ID numerik yang valid.", ECON_COLOR_ERROR))
        target_gid = ctx.guild.id
        alasan = f"{guild_id} {alasan}".strip() if alasan != "Melanggar ketentuan penggunaan ΛΞTHERBØT" else guild_id
    elif ctx.guild is not None:
        target_gid = ctx.guild.id
    else:
        return await ctx.send(embed=make_econ_embed("❌ ID DIPERLUKAN", "Gunakan `!blacklistserver <guild_id> [alasan]`.", ECON_COLOR_ERROR))

    guild_obj = bot.get_guild(target_gid)
    g_name = guild_obj.name if guild_obj else f"Server ({target_gid})"
    now_iso = now_utc().isoformat()

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO blacklisted_servers (guild_id, guild_name, reason, blacklisted_by, blacklisted_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                guild_name = excluded.guild_name,
                reason = excluded.reason,
                blacklisted_by = excluded.blacklisted_by,
                blacklisted_at = excluded.blacklisted_at""",
            (str(target_gid), g_name, alasan.strip(), str(ctx.author.id), now_iso)
        )
        # Hentikan sesi active_voice yang sedang berjalan di server tersebut
        db.execute("DELETE FROM active_voice WHERE guild_id = ?", (str(target_gid),))

    load_blacklisted_guilds_cache()

    embed = make_econ_embed(
        "🚫 SERVER BERHASIL DIBLACKLIST",
        (
            f"**Server:** `{g_name}` (`{target_gid}`)\n"
            f"**Alasan:** {alasan.strip()}\n\n"
            "Semua perintah, interaksi tombol/menu, sistem level, voice reward, dan fitur otomatis di server tersebut kini **dihentikan total**."
        ),
        color=discord.Color.from_rgb(200, 35, 65)
    )
    await ctx.send(embed=embed)


@bot.command(name="unblacklistserver", aliases=["unblserver", "serverunbl"])
@is_developer()
async def unblacklist_server_command(ctx, guild_id: str = None):
    """[Owner] Hapus server dari daftar blacklist agar bot bisa digunakan kembali."""
    if guild_id is not None and guild_id.isdigit():
        target_gid = int(guild_id)
    elif guild_id is None and ctx.guild is not None:
        target_gid = ctx.guild.id
    else:
        return await ctx.send(embed=make_econ_embed("❌ ID TIDAK VALID", "Gunakan `!unblacklistserver <guild_id>`.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM blacklisted_servers WHERE guild_id = ?", (str(target_gid),))
    load_blacklisted_guilds_cache()

    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK DITEMUKAN", f"Server `{target_gid}` tidak ada di dalam daftar blacklist.", ECON_COLOR_DARK))

    guild_obj = bot.get_guild(target_gid)
    g_name = guild_obj.name if guild_obj else f"Server ({target_gid})"
    await ctx.send(embed=make_econ_embed(
        "✅ BLACKLIST DIBUKA",
        f"Server **{g_name}** (`{target_gid}`) telah dihapus dari blacklist. Semua fitur ΛΞTHERBØT aktif kembali.",
        color=ECON_COLOR_ACCENT
    ))


@bot.command(name="blacklistlist", aliases=["bllist", "serverbllist"])
@is_developer()
async def blacklist_list_command(ctx):
    """[Owner] Lihat daftar seluruh server yang sedang diblacklist."""
    load_blacklisted_guilds_cache()
    if not _BLACKLISTED_GUILDS_CACHE:
        return await ctx.send(embed=make_econ_embed("📋 DAFTAR BLACKLIST SERVER", "Belum ada server yang diblacklist.", ECON_COLOR_DARK))

    lines = []
    for gid, info in _BLACKLISTED_GUILDS_CACHE.items():
        lines.append(f"• **{info['guild_name']}** (`{gid}`)\n  Alasan: {info['reason']}")

    await ctx.send(embed=make_econ_embed(
        f"🚫 DAFTAR BLACKLIST SERVER ({len(lines)})",
        "\n".join(lines[:20]),
        color=discord.Color.from_rgb(200, 35, 65)
    ))




# =========================================
# REMOTE SERVER & BOT CONTROL (DM / OWNER)
# =========================================

def _can_kick_target(guild: discord.Guild, target: discord.Member) -> tuple[bool, str]:
    me = guild.me
    if me is None:
        return False, "Bot tidak ditemukan di server"
    if target.id == me.id:
        return False, "Diri sendiri (ΛΞTHERBØT)"
    if target.id == int(OWNER_USER_ID):
        return False, "Owner Bot"
    if target.id == guild.owner_id:
        return False, "Owner Server"
    if not me.guild_permissions.kick_members and not me.guild_permissions.administrator:
        return False, "Tanpa izin Kick Members"
    if me.top_role <= target.top_role:
        return False, f"Role setara/lebih tinggi ({target.top_role.name})"
    return True, "Siap di-kick"


class RemoteTargetSelect(discord.ui.Select):
    def __init__(self, guild: discord.Guild, page_items: list[discord.Member], selected_ids: set[int]):
        options = []
        for m in page_items[:25]:
            ok, reason = _can_kick_target(guild, m)
            tag = "🤖" if m.bot else "👤"
            status = "✅ Siap Kick" if ok else f"🔒 {reason[:40]}"
            label = f"{tag} {m.display_name}"[:95]
            desc = f"@{m.name} • ID:{m.id} • {status}"[:100]
            options.append(discord.SelectOption(
                label=label,
                value=str(m.id),
                description=desc,
                default=(m.id in selected_ids),
            ))
        if not options:
            options = [discord.SelectOption(label="Tidak ada anggota di halaman ini", value="none", default=False)]
            disabled = True
            max_vals = 1
        else:
            disabled = False
            max_vals = min(len(options), 10)

        super().__init__(
            placeholder="Pilih 1 atau beberapa bot/anggota untuk di-kick...",
            min_values=1,
            max_values=max_vals,
            options=options,
            disabled=disabled,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        view: RemoteBotControlView = self.view
        chosen = {int(v) for v in self.values if v.isdigit()}
        view.selected_ids = chosen
        view._refresh_components()
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class RemoteConfirmLeaveView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=45)
        self.guild = guild

    @discord.ui.button(label="✅ Ya, Keluarkan ΛΞTHERBØT", style=discord.ButtonStyle.danger)
    async def confirm_leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        g_name = self.guild.name
        g_id = self.guild.id
        for c in self.children:
            c.disabled = True
        try:
            await self.guild.leave()
            msg = f"🚪 **ΛΞTHERBØT** berhasil keluar dari server **{g_name}** (`{g_id}`)."
            col = ECON_COLOR_ACCENT
        except Exception as err:
            msg = f"❌ Gagal keluar dari **{g_name}** (`{g_id}`): `{err}`"
            col = ECON_COLOR_ERROR
        await interaction.response.edit_message(embed=make_econ_embed("🚪 STATUS KELUAR SERVER", msg, col), view=self)

    @discord.ui.button(label="✖️ Batal", style=discord.ButtonStyle.secondary)
    async def cancel_leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        for c in self.children:
            c.disabled = True
        await interaction.response.edit_message(embed=make_econ_embed("ℹ️ DIBATALKAN", "ΛΞTHERBØT tetap berada di server.", ECON_COLOR_DARK), view=self)


class RemoteBotControlView(discord.ui.View):
    def __init__(self, guild: discord.Guild, bots_only: bool = True, page: int = 0):
        super().__init__(timeout=180)
        self.guild = guild
        self.bots_only = bots_only
        self.page = page
        self.per_page = 10
        self.selected_ids: set[int] = set()
        self.last_action_note: str = ""
        self._refresh_components()

    def _get_filtered_members(self) -> list[discord.Member]:
        me_id = bot.user.id if bot.user else 0
        items = []
        for m in self.guild.members:
            if m.id == me_id:
                continue
            if self.bots_only and not m.bot:
                continue
            items.append(m)
        items.sort(key=lambda m: (not m.bot, m.display_name.lower()))
        return items

    def _get_page_slice(self) -> tuple[list[discord.Member], int, int]:
        items = self._get_filtered_members()
        total_pages = max(1, (len(items) + self.per_page - 1) // self.per_page)
        self.page = max(0, min(self.page, total_pages - 1))
        start = self.page * self.per_page
        return items[start:start + self.per_page], total_pages, len(items)

    def _refresh_components(self):
        self.clear_items()
        page_items, total_pages, _ = self._get_page_slice()
        self.add_item(RemoteTargetSelect(self.guild, page_items, self.selected_ids))

        # Row 1: Kick, Prev, Next, Filter
        kick_btn = discord.ui.Button(
            label=f"👢 Kick Terpilih ({len(self.selected_ids)})",
            style=discord.ButtonStyle.danger,
            disabled=(len(self.selected_ids) == 0),
            row=1,
        )
        kick_btn.callback = self._on_kick_selected
        self.add_item(kick_btn)

        prev_btn = discord.ui.Button(label="◀️ Prev", style=discord.ButtonStyle.secondary, disabled=(self.page <= 0), row=1)
        prev_btn.callback = self._on_prev
        self.add_item(prev_btn)

        next_btn = discord.ui.Button(label="▶️ Next", style=discord.ButtonStyle.secondary, disabled=(self.page >= total_pages - 1), row=1)
        next_btn.callback = self._on_next
        self.add_item(next_btn)

        mode_label = "🤖 Filter: Bot Saja" if self.bots_only else "👥 Filter: Semua Member"
        mode_btn = discord.ui.Button(label=mode_label, style=discord.ButtonStyle.primary, row=1)
        mode_btn.callback = self._on_toggle_mode
        self.add_item(mode_btn)

        # Row 2: Blacklist Toggle, Leave Server, Refresh
        bl_active = is_server_blacklisted(self.guild.id)
        bl_btn = discord.ui.Button(
            label="✅ Buka Blacklist" if bl_active else "🚫 Blacklist Server",
            style=discord.ButtonStyle.success if bl_active else discord.ButtonStyle.secondary,
            row=2,
        )
        bl_btn.callback = self._on_toggle_blacklist
        self.add_item(bl_btn)

        leave_btn = discord.ui.Button(label="🚪 Keluarkan ΛΞTHERBØT", style=discord.ButtonStyle.danger, row=2)
        leave_btn.callback = self._on_leave_prompt
        self.add_item(leave_btn)

        refresh_btn = discord.ui.Button(label="🔄 Refresh", style=discord.ButtonStyle.secondary, row=2)
        refresh_btn.callback = self._on_refresh
        self.add_item(refresh_btn)

    def build_embed(self) -> discord.Embed:
        page_items, total_pages, total_count = self._get_page_slice()
        me = self.guild.me
        has_kick = bool(me and (me.guild_permissions.kick_members or me.guild_permissions.administrator))
        bl_status = "🚫 DIBLACKLIST" if is_server_blacklisted(self.guild.id) else "🟢 AKTIF"
        perm_txt = "✅ Punya Izin Kick" if has_kick else "❌ Tidak Punya Izin Kick"

        lines = []
        start_idx = self.page * self.per_page
        for idx, m in enumerate(page_items, start_idx + 1):
            ok, reason = _can_kick_target(self.guild, m)
            icon = "🤖" if m.bot else "👤"
            mark = "✅" if ok else "🔒"
            sel = " **[DIPILIH]**" if m.id in self.selected_ids else ""
            lines.append(f"`{idx}.` {icon} **{m.display_name}** (`@{m.name}` • `{m.id}`) — {mark} {reason}{sel}")

        body = "\n".join(lines) if lines else "_Tidak ada bot/anggota yang cocok dengan filter ini._"
        note = f"\n\n**Hasil Aksi Terakhir:**\n{self.last_action_note}" if self.last_action_note else ""

        embed = make_econ_embed(
            f"🎛️ REMOTE CONTROL • {self.guild.name}",
            (
                f"**Server ID:** `{self.guild.id}` • **Status:** {bl_status}\n"
                f"**Izin ΛΞTHERBØT:** {perm_txt} • **Total ({'Bot' if self.bots_only else 'Member'}):** `{total_count}`\n\n"
                f"**Daftar 1-per-1 (Hal {self.page + 1}/{total_pages}):**\n{body}{note}"
            ),
            color=ECON_COLOR_PRIMARY,
        )
        embed.set_footer(text="Pilih nama lewat dropdown di bawah, lalu tekan Kick Terpilih")
        return embed

    async def _on_prev(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        self.page = max(0, self.page - 1)
        self.selected_ids.clear()
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_next(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        self.page += 1
        self.selected_ids.clear()
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_mode(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        self.bots_only = not self.bots_only
        self.page = 0
        self.selected_ids.clear()
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_refresh(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        self.last_action_note = ""
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_blacklist(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        gid_str = str(self.guild.id)
        now_iso = now_utc().isoformat()
        if is_server_blacklisted(self.guild.id):
            with get_db_immediate() as db:
                db.execute("DELETE FROM blacklisted_servers WHERE guild_id = ?", (gid_str,))
            self.last_action_note = "✅ Server dihapus dari Blacklist."
        else:
            with get_db_immediate() as db:
                db.execute(
                    """INSERT INTO blacklisted_servers (guild_id, guild_name, reason, blacklisted_by, blacklisted_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET guild_name = excluded.guild_name, blacklisted_at = excluded.blacklisted_at""",
                    (gid_str, self.guild.name, "Diblacklist via Remote DM Control", str(OWNER_USER_ID), now_iso)
                )
                db.execute("DELETE FROM active_voice WHERE guild_id = ?", (gid_str,))
            self.last_action_note = "🚫 Server dimasukkan ke Blacklist (semua sistem & perintah dihentikan)."
        load_blacklisted_guilds_cache()
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_leave_prompt(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        await interaction.response.send_message(
            embed=make_econ_embed(
                "⚠️ KONFIRMASI KELUAR SERVER",
                f"Yakin ingin mengeluarkan **ΛΞTHERBØT** dari server **{self.guild.name}** (`{self.guild.id}`)?",
                ECON_COLOR_ERROR
            ),
            view=RemoteConfirmLeaveView(self.guild),
            ephemeral=True,
        )

    async def _on_kick_selected(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        if not self.selected_ids:
            return await interaction.response.send_message("Pilih minimal 1 target di dropdown.", ephemeral=True)

        await interaction.response.defer()
        results = []
        for tid in list(self.selected_ids):
            target = self.guild.get_member(tid)
            if target is None:
                results.append(f"• `{tid}`: sudah tidak ada di server")
                continue
            ok, reason = _can_kick_target(self.guild, target)
            if not ok:
                results.append(f"• **{target.display_name}**: gagal ({reason})")
                continue
            try:
                await target.kick(reason=f"Remote Kick by Owner (@{OWNER_USERNAME})")
                results.append(f"• **{target.display_name}**: ✅ berhasil di-kick")
            except discord.HTTPException as err:
                results.append(f"• **{target.display_name}**: ❌ gagal (`{err}`)")

        self.selected_ids.clear()
        self.last_action_note = "\n".join(results)
        self._refresh_components()
        await interaction.edit_original_response(embed=self.build_embed(), view=self)


class RemoteServerSelect(discord.ui.Select):
    def __init__(self, guilds: list[discord.Guild]):
        options = []
        for g in guilds[:25]:
            me = g.me
            kick_ok = bool(me and (me.guild_permissions.kick_members or me.guild_permissions.administrator))
            bl = "🚫 BL" if is_server_blacklisted(g.id) else "🟢"
            bot_cnt = sum(1 for m in g.members if m.bot and (bot.user is None or m.id != bot.user.id))
            options.append(discord.SelectOption(
                label=f"{g.name}"[:100],
                value=str(g.id),
                description=f"{bl} • ID:{g.id} • {bot_cnt} bot • {'Kick OK' if kick_ok else 'No Kick'}"[:100],
            ))
        super().__init__(placeholder="Pilih server yang ingin dikendalikan dari DM...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        gid = int(self.values[0])
        guild = bot.get_guild(gid)
        if guild is None:
            return await interaction.response.send_message("❌ Bot sudah tidak berada di server tersebut.", ephemeral=True)
        if not guild.chunked:
            try:
                await guild.chunk(cache=True)
            except Exception:
                pass
        view = RemoteBotControlView(guild, bots_only=True, page=0)
        await interaction.response.edit_message(embed=view.build_embed(), view=view)


class RemoteServerSelectView(discord.ui.View):
    def __init__(self, guilds: list[discord.Guild]):
        super().__init__(timeout=120)
        self.add_item(RemoteServerSelect(guilds))


@bot.command(name="remotebots", aliases=["dmcontrol", "servercontrol", "kickbot"])
@is_developer()
async def remote_bots_command(ctx, guild_id: str = None):
    """[Owner] Panel interaktif via DM/Server untuk memilih & meng-kick bot/member satu per satu di server target."""
    target_guild = None
    if guild_id is not None:
        if not guild_id.isdigit():
            return await ctx.send(embed=make_econ_embed("❌ ID TIDAK VALID", "Masukkan Server ID numerik yang valid, atau kosongkan untuk memilih dari daftar.", ECON_COLOR_ERROR))
        target_guild = bot.get_guild(int(guild_id))
        if target_guild is None:
            return await ctx.send(embed=make_econ_embed("❌ SERVER TIDAK DITEMUKAN", f"ΛΞTHERBØT tidak berada di server `{guild_id}`.", ECON_COLOR_ERROR))
    elif ctx.guild is not None:
        target_guild = ctx.guild

    if target_guild is None:
        guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
        if not guilds:
            return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK ADA SERVER", "ΛΞTHERBØT belum tergabung di server mana pun.", ECON_COLOR_DARK))
        embed = make_econ_embed(
            "🎛️ REMOTE DM SERVER CONTROL",
            (
                f"Bot saat ini berada di **{len(guilds)} server**.\n"
                "Pilih server dari dropdown di bawah untuk melihat daftar bot/anggota **1 per 1** dan memilih mana yang ingin di-kick."
            ),
            color=ECON_COLOR_ACCENT,
        )
        return await ctx.send(embed=embed, view=RemoteServerSelectView(guilds))

    if not target_guild.chunked:
        try:
            await target_guild.chunk(cache=True)
        except Exception:
            pass
    view = RemoteBotControlView(target_guild, bots_only=True, page=0)
    await ctx.send(embed=view.build_embed(), view=view)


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
# START ΛΞTHERBØT
# =========================================

if __name__ == "__main__":
    init_database()
    load_blacklisted_guilds_cache()

    print("================================")
    print("       ΛΞTHERBØT SYSTEM READY")
    print("================================")
    print("Database  : OK (existing data preserved)")
    print("Voice Log : OK")
    print("Level     : OK (negative balance enabled)")
    print("Economy   : OK (AETH Cash Global)")
    print("Shop      : OK (5 Items + Auto Expiry)")
    print("Extras    : OK (Quest, Duel, LevelReward, Ticket, Giveaway, TempVoice, RolePanel, AFK, Stats, Suggest, Birthday, Poll, Drop, Trivia, Couple, RPG/Pet/War)")
    print("Moderation: OK")
    print("AutoDetect: CONFIGURABLE")
    print("Developer : OWNER ID ONLY")
    print("================================")

    bot.run(TOKEN)
