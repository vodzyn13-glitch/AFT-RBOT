import os
import io
import math
import json
import difflib
import re
import random
import time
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

import time as _time_mod
BOT_START_TIME = _time_mod.monotonic()
load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
DB_PATH = os.getenv("DB_PATH", "aetherbot.db")
LEVEL_MINUTES = int(os.getenv("LEVEL_MINUTES", "60"))

OWNER_USER_ID = "1512009377677050019"
OWNER_USERNAME = "vodzyn"
OWNER_USER_ID_INT = int(OWNER_USER_ID)
_DEV_IDS_ENV = os.getenv("DEVELOPER_USER_IDS", "").strip()
DEVELOPER_USER_IDS: frozenset[int] = frozenset(
    {OWNER_USER_ID_INT}
    | {int(tok.strip()) for tok in _DEV_IDS_ENV.split(",") if tok.strip().isdigit()}
)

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
DAILY_BASE_REWARD = 2500
DAILY_STREAK_BONUS = 250
DAILY_STREAK_MAX_BONUS = 2500
DAILY_COOLDOWN_HOURS = 24
WORK_MIN_REWARD = 500
WORK_MAX_REWARD = 1250
WORK_COOLDOWN_MINUTES = 5
MIN_BET = 1
VOICE_REWARD_INTERVAL_SECONDS = 1800  # 30 menit
VOICE_REWARD_AMOUNT = 400
VOICE_DAILY_CAP = 6000

BANK_INTEREST_RATE = 0.015  # 1.5% bunga bank harian saat !daily
BANK_INTEREST_MAX = 25000
SPIN_COOLDOWN_HOURS = 24
COUPLE_DATE_COOLDOWN_HOURS = 12
COUPLE_DATE_MIN_REWARD = 1500
COUPLE_DATE_MAX_REWARD = 3500
COUPLE_ANNIV_MILESTONES = [
    (7, 5000, "7 Hari Pernikahan"),
    (30, 20000, "1 Bulan Pernikahan"),
    (100, 75000, "100 Hari Pernikahan"),
    (365, 300000, "1 Tahun Pernikahan"),
]

# Shop Constants (Configurable defaults)
SHOP_DURATIONS = (1,)
SHOP_DURATION_HOURS = 1

SHOP_ITEMS = {
    "voice_booster": {
        "name": "Voice Cash Booster 2x",
        "emoji": "⚡",
        "description": "Pendapatan Voice Reward jadi 2x lipat selama masa aktif.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
        "consumable": False,
    },
    "work_booster": {
        "name": "Work Booster (+50%)",
        "emoji": "💼",
        "description": "Pendapatan !work naik +50% selama masa aktif.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
        "consumable": False,
    },
    "lucky_charm": {
        "name": "Lucky Charm (+5% Game)",
        "emoji": "🍀",
        "description": "Tambah +5% peluang menang di semua mini games selama aktif.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
        "consumable": False,
    },
    "spin_ticket": {
        "name": "Extra Spin Ticket",
        "emoji": "🎟️",
        "description": "Reset Jeda Pakai !spin sekarang agar bisa langsung putar Roda Hoki lagi.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
        "consumable": True,
    },
    "couple_gift": {
        "name": "Couple Gift / Bouquet",
        "emoji": "🌹",
        "description": "Kirim buket romantis ke pasangan + bonus 2.500 ke Bank Couple.",
        "input_label": "Ucapan untuk pasangan (opsional, maks 80 karakter)",
        "input_placeholder": "Contoh: Semangat terus sayang!",
        "requires_input": True,
        "consumable": True,
    },
    "streak_freeze": {
        "name": "Streak Freeze (+1)",
        "emoji": "🧊",
        "description": "Tambah +1 Streak Freeze ke semua Pair Streak aktifmu di server ini.",
        "input_label": "",
        "input_placeholder": "",
        "requires_input": False,
        "consumable": True,
    },
}

DEFAULT_SHOP_PRICES = {
    "couple_gift": {1: 3000, 3: 3000, 7: 3000, 30: 3000},
    "spin_ticket": {1: 5000, 3: 5000, 7: 5000, 30: 5000},
    "streak_freeze": {1: 15000, 3: 15000, 7: 15000, 30: 15000},
    "work_booster": {1: 7500, 3: 18000, 7: 38000, 30: 120000},
    "voice_booster": {1: 10000, 3: 25000, 7: 55000, 30: 175000},
    "lucky_charm": {1: 12000, 3: 30000, 7: 65000, 30: 210000},
}

# Cyber Royal Purple Theme
ECON_COLOR_PRIMARY = discord.Color.from_rgb(88, 28, 165)
ECON_COLOR_ACCENT = discord.Color.from_rgb(124, 58, 237)
ECON_COLOR_DARK = discord.Color.from_rgb(46, 16, 101)
ECON_COLOR_ERROR = discord.Color.from_rgb(190, 24, 93)
ECON_COLOR_DANGER = discord.Color.from_rgb(239, 68, 68)
ECON_COLOR_GOLD = discord.Color.from_rgb(250, 204, 21)

SECURE_RNG = random.SystemRandom()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("aetherbot")

_BG_TASKS: set = set()


def spawn_bg_task(coro, name: str | None = None):
    """Schedule a background asyncio task with a strong reference and exception retrieval."""
    loop = asyncio.get_running_loop()
    task = loop.create_task(coro, name=name) if name else loop.create_task(coro)
    _BG_TASKS.add(task)

    def _on_done(t: asyncio.Task) -> None:
        _BG_TASKS.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.warning("Background task %s failed: %s", t.get_name(), exc)

    task.add_done_callback(_on_done)
    return task

# =========================================
# DATABASE
# =========================================

@contextmanager
def get_db():
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout = 15000")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def get_db_immediate():
    db = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA busy_timeout = 15000")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")
    except Exception:
        try:
            if db.in_transaction:
                db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        db.close()


def init_database():
    with get_db() as db:
        db.execute("PRAGMA journal_mode = WAL")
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

        # Intro Member tables
        db.execute("""CREATE TABLE IF NOT EXISTS intro_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            auto_on_join INTEGER NOT NULL DEFAULT 0,
            sticky_enabled INTEGER NOT NULL DEFAULT 1,
            sticky_message_id TEXT,
            updated_at TEXT NOT NULL
        )""")
        for col_sql in (
            "ALTER TABLE intro_settings ADD COLUMN sticky_enabled INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE intro_settings ADD COLUMN sticky_message_id TEXT",
        ):
            try:
                db.execute(col_sql)
            except sqlite3.OperationalError:
                pass

        db.execute("""CREATE TABLE IF NOT EXISTS member_intros (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            nama TEXT NOT NULL,
            usn_roblox TEXT NOT NULL,
            umur TEXT NOT NULL,
            asal TEXT NOT NULL,
            jenis_kelamin TEXT NOT NULL,
            tujuan TEXT NOT NULL,
            updated_at TEXT NOT NULL,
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

        db.execute("""CREATE TABLE IF NOT EXISTS guild_event_channels (
            guild_id TEXT PRIMARY KEY,
            boss_channel_id TEXT,
            trade_channel_id TEXT,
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
        db.execute("""CREATE TABLE IF NOT EXISTS pair_streaks (
            guild_id TEXT NOT NULL,
            user1_id TEXT NOT NULL,
            user2_id TEXT NOT NULL,
            streak_count INTEGER NOT NULL DEFAULT 0,
            best_streak INTEGER NOT NULL DEFAULT 0,
            user1_last_date TEXT,
            user2_last_date TEXT,
            last_completed_date TEXT,
            freeze_count INTEGER NOT NULL DEFAULT 1,
            relation_label TEXT,
            interaction_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, user1_id, user2_id)
        )""")
        for col_sql in (
            "ALTER TABLE pair_streaks ADD COLUMN relation_label TEXT",
            "ALTER TABLE pair_streaks ADD COLUMN interaction_count INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE pair_streaks ADD COLUMN created_at TEXT",
        ):
            try:
                db.execute(col_sql)
            except sqlite3.OperationalError:
                pass

        db.execute("""CREATE TABLE IF NOT EXISTS marriages (
            user_id TEXT PRIMARY KEY,
            partner_id TEXT NOT NULL,
            married_at TEXT NOT NULL,
            ring_key TEXT NOT NULL DEFAULT 'silver'
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS couple_banks (
            pair_key TEXT PRIMARY KEY,
            balance INTEGER NOT NULL DEFAULT 0,
            last_anniv_days INTEGER NOT NULL DEFAULT 0,
            last_date_at TEXT,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS stock_market (
            symbol TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sector TEXT NOT NULL,
            base_price INTEGER NOT NULL,
            current_price INTEGER NOT NULL,
            prev_price INTEGER NOT NULL,
            last_alert_price INTEGER NOT NULL,
            last_alert_at TEXT,
            trend_bias REAL NOT NULL DEFAULT 0,
            trend_until TEXT,
            updated_at TEXT NOT NULL
        )""")
        sm_cols = {r[1] for r in db.execute("PRAGMA table_info(stock_market)").fetchall()}
        if "trend_bias" not in sm_cols:
            db.execute("ALTER TABLE stock_market ADD COLUMN trend_bias REAL NOT NULL DEFAULT 0")
        if "trend_until" not in sm_cols:
            db.execute("ALTER TABLE stock_market ADD COLUMN trend_until TEXT")

        db.execute("""CREATE TABLE IF NOT EXISTS stock_portfolios (
            user_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            shares INTEGER NOT NULL DEFAULT 0,
            avg_buy_price REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, symbol)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS stock_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS stock_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            price INTEGER NOT NULL,
            activity_score REAL NOT NULL DEFAULT 0,
            recorded_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS fish_profiles (
            user_id TEXT PRIMARY KEY,
            rod_key TEXT NOT NULL DEFAULT 'basic',
            skill_level INTEGER NOT NULL DEFAULT 1,
            xp INTEGER NOT NULL DEFAULT 0,
            total_caught INTEGER NOT NULL DEFAULT 0,
            last_fish_at TEXT,
            durability INTEGER,
            daily_casts INTEGER NOT NULL DEFAULT 0,
            daily_date TEXT,
            updated_at TEXT NOT NULL
        )""")
        for col_def in (
            "durability INTEGER",
            "daily_casts INTEGER NOT NULL DEFAULT 0",
            "daily_date TEXT",
        ):
            try:
                db.execute(f"ALTER TABLE fish_profiles ADD COLUMN {col_def}")
            except sqlite3.OperationalError:
                pass

        db.execute("""CREATE TABLE IF NOT EXISTS user_achievements (
            user_id TEXT NOT NULL,
            badge_key TEXT NOT NULL,
            unlocked_at TEXT NOT NULL,
            PRIMARY KEY (user_id, badge_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS user_contracts (
            user_id TEXT NOT NULL,
            week_key TEXT NOT NULL,
            contract_key TEXT NOT NULL,
            progress INTEGER NOT NULL DEFAULT 0,
            claimed INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, week_key, contract_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS stock_dividend_logs (
            user_id TEXT PRIMARY KEY,
            last_paid_date TEXT NOT NULL,
            last_amount INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS member_bios (
            user_id TEXT PRIMARY KEY,
            bio TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS fish_inventory (
            user_id TEXT NOT NULL,
            fish_key TEXT NOT NULL,
            qty INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, fish_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS user_fish_codex (
            user_id TEXT NOT NULL,
            fish_key TEXT NOT NULL,
            first_caught_at TEXT NOT NULL,
            catch_count INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (user_id, fish_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS season_boss_stats (
            season_key TEXT NOT NULL,
            user_id TEXT NOT NULL,
            total_damage INTEGER NOT NULL DEFAULT 0,
            kills_joined INTEGER NOT NULL DEFAULT 0,
            mvp_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (season_key, user_id)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS season_reward_claims (
            season_key TEXT NOT NULL,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            rank INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            claimed_at TEXT NOT NULL,
            PRIMARY KEY (season_key, user_id, category)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS user_owned_atm_themes (
            user_id TEXT NOT NULL,
            theme_key TEXT NOT NULL,
            purchased_at TEXT NOT NULL,
            PRIMARY KEY (user_id, theme_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS shop_extra_items (
            user_id TEXT NOT NULL,
            item_key TEXT NOT NULL,
            qty INTEGER NOT NULL DEFAULT 0,
            active_until TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, item_key)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS crate_pity (
            user_id TEXT PRIMARY KEY,
            pity_count INTEGER NOT NULL DEFAULT 0,
            total_pulls INTEGER NOT NULL DEFAULT 0,
            daily_date TEXT,
            daily_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS fish_shop_buffs (
            user_id TEXT PRIMARY KEY,
            bait_key TEXT,
            bait_uses INTEGER DEFAULT 0,
            xp_boost_until TEXT,
            sell_bonus_until TEXT,
            updated_at TEXT
        )""")

        # Server Blacklist table
        db.execute("""CREATE TABLE IF NOT EXISTS blacklisted_servers (
            guild_id TEXT PRIMARY KEY,
            guild_name TEXT,
            reason TEXT NOT NULL DEFAULT 'Melanggar ketentuan penggunaan ΛΞTHERBØT',
            blacklisted_by TEXT NOT NULL,
            blacklisted_at TEXT NOT NULL
        )""")

        # Blocked Users (Anti-Spam 5x Force Block + Appeal)
        db.execute("""CREATE TABLE IF NOT EXISTS blocked_users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL DEFAULT '',
            display_name TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            guild_id TEXT NOT NULL DEFAULT '',
            guild_name TEXT NOT NULL DEFAULT '',
            blocked_at TEXT NOT NULL,
            appeal_message TEXT NOT NULL DEFAULT '',
            appealed_at TEXT NOT NULL DEFAULT ''
        )""")

        # Global Bot Settings (Maintenance Mode, etc.)
        db.execute("""CREATE TABLE IF NOT EXISTS bot_global_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")

        # Per-Server Auto Brand Settings (Bot Nickname & Embed Brand = Server Name)
        db.execute("""CREATE TABLE IF NOT EXISTS guild_brand_settings (
            guild_id TEXT PRIMARY KEY,
            auto_brand_enabled INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS guild_feature_settings (
            guild_id TEXT PRIMARY KEY,
            full_feature_enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )""")

        # Custom Prefix per Server
        db.execute("""CREATE TABLE IF NOT EXISTS guild_prefixes (
            guild_id TEXT PRIMARY KEY,
            prefix TEXT NOT NULL DEFAULT '!',
            updated_at TEXT NOT NULL
        )""")

        # Museum Pribadi Koleksi Ikan Langka
        db.execute("""CREATE TABLE IF NOT EXISTS user_fish_museum (
            user_id TEXT NOT NULL,
            fish_key TEXT NOT NULL,
            qty INTEGER NOT NULL DEFAULT 1,
            added_at TEXT NOT NULL,
            PRIMARY KEY (user_id, fish_key)
        )""")

        # Apresiasi / Like Museum
        db.execute("""CREATE TABLE IF NOT EXISTS user_museum_likes (
            target_user_id TEXT NOT NULL,
            liker_user_id TEXT NOT NULL,
            liked_date TEXT NOT NULL,
            PRIMARY KEY (target_user_id, liker_user_id, liked_date)
        )""")

        # Sistem Lelang Ikan (!lelang)
        db.execute("""CREATE TABLE IF NOT EXISTS fish_auctions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT,
            seller_id TEXT NOT NULL,
            fish_key TEXT NOT NULL,
            start_price INTEGER NOT NULL,
            current_bid INTEGER NOT NULL DEFAULT 0,
            highest_bidder_id TEXT,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        )""")

        # Silent Anti-Cheat Audit Log
        db.execute("""CREATE TABLE IF NOT EXISTS suspicious_tx_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            target_id TEXT,
            event_type TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            details TEXT NOT NULL,
            guild_id TEXT,
            created_at TEXT NOT NULL
        )""")

        # Sistem Reputasi Member (!rep)
        db.execute("""CREATE TABLE IF NOT EXISTS user_reputations (
            target_user_id TEXT NOT NULL,
            giver_user_id TEXT NOT NULL,
            given_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (target_user_id, giver_user_id, given_date)
        )""")

        # Turnamen Mancing Server (!turnamen)
        db.execute("""CREATE TABLE IF NOT EXISTS fishing_tournaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            message_id TEXT,
            prize_pool INTEGER NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            winner_id TEXT,
            created_at TEXT NOT NULL
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS fishing_tournament_scores (
            tournament_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            score INTEGER NOT NULL DEFAULT 0,
            catches INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (tournament_id, user_id)
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS user_tournament_wins (
            user_id TEXT PRIMARY KEY,
            wins INTEGER NOT NULL DEFAULT 0
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS user_atm_themes (
            user_id TEXT PRIMARY KEY,
            theme_key TEXT NOT NULL DEFAULT 'obsidian',
            updated_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS clans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            tag TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            bank_balance INTEGER NOT NULL DEFAULT 0,
            total_boss_dmg INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            UNIQUE(guild_id, name),
            UNIQUE(guild_id, tag)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS clan_members (
            user_id TEXT PRIMARY KEY,
            guild_id TEXT NOT NULL,
            clan_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            joined_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS season_pass_progress (
            user_id TEXT NOT NULL,
            season_key TEXT NOT NULL,
            xp INTEGER NOT NULL DEFAULT 0,
            claimed_tier INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, season_key)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS user_equipped_titles (
            user_id TEXT PRIMARY KEY,
            title_key TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS stock_limit_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            guild_id TEXT,
            symbol TEXT NOT NULL,
            target_price INTEGER NOT NULL,
            shares INTEGER NOT NULL,
            created_at TEXT NOT NULL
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

        db.execute("""CREATE TABLE IF NOT EXISTS voice_log_roles (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            role_title TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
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
    with get_db_immediate() as db:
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

    with get_db_immediate() as db:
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

    # New/unconfigured servers default to OFF until enabled by Developer.
    return bool(row["auto_detect_enabled"]) if row else False


def set_update_channel(guild_id, channel_id, enabled=True):
    with get_db_immediate() as db:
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
    with get_db_immediate() as db:
        db.execute("""INSERT INTO moderation_settings
            (guild_id, auto_detect_enabled, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            auto_detect_enabled = excluded.auto_detect_enabled,
            updated_at = excluded.updated_at""",
            (str(guild_id), int(enabled), now_utc().isoformat())
        )


def set_voice_log_role(guild_id: int, user_id: int, role_title: str):
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO voice_log_roles (guild_id, user_id, role_title, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
            role_title = excluded.role_title,
            updated_at = excluded.updated_at""",
            (str(guild_id), str(user_id), role_title.strip()[:24], now_utc().isoformat()),
        )


def remove_voice_log_role(guild_id: int, user_id: int) -> bool:
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM voice_log_roles WHERE guild_id = ? AND user_id = ?",
            (str(guild_id), str(user_id)),
        )
        return cur.rowcount > 0


def get_voice_log_role(guild_id: int, user_id: int) -> str | None:
    with get_db() as db:
        row = db.execute(
            "SELECT role_title FROM voice_log_roles WHERE guild_id = ? AND user_id = ?",
            (str(guild_id), str(user_id)),
        ).fetchone()
        return row["role_title"] if row else None


def list_voice_log_roles(guild_id: int) -> list:
    with get_db() as db:
        return db.execute(
            "SELECT user_id, role_title FROM voice_log_roles WHERE guild_id = ? ORDER BY role_title ASC, updated_at DESC",
            (str(guild_id),),
        ).fetchall()


def is_owner_id(user_id) -> bool:
    try:
        return int(user_id) == OWNER_USER_ID_INT
    except (TypeError, ValueError):
        return False


def is_developer_id(user_id) -> bool:
    try:
        return int(user_id) in DEVELOPER_USER_IDS
    except (TypeError, ValueError):
        return False


def is_owner():
    async def predicate(ctx):
        return is_owner_id(getattr(ctx.author, "id", None))
    return commands.check(predicate)


def is_developer():
    async def predicate(ctx):
        return is_developer_id(getattr(ctx.author, "id", None))
    return commands.check(predicate)


def is_admin_or_owner():
    async def predicate(ctx):
        if ctx.guild is None:
            return False
        if is_owner_id(getattr(ctx.author, "id", None)):
            return True
        perms = getattr(ctx.author, "guild_permissions", None)
        return bool(perms and perms.administrator)
    return commands.check(predicate)


async def developer_denied(ctx):
    await ctx.send("🔒 Akses ditolak. Perintah ini khusus Developer ΛΞTHERBØT.")


# =========================================
# SERVER BLACKLIST SYSTEM (OWNER ONLY)
# =========================================

_BLACKLISTED_GUILDS_CACHE: dict[int, dict] = {}
_BLACKLIST_WARN_COOLDOWN: dict[int, float] = {}
_MAINTENANCE_MODE_CACHE: bool = False
_MAINTENANCE_WARN_COOLDOWN: dict[tuple[int, int], float] = {}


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
        title="🛠️ ΛΞTHERBØT • SEDANG MAINTENANCE",
        description=(
            "Maaf ya, bot sedang dalam **perbaikan & update sistem (Maintenance)** oleh Developer.\n\n"
            "⏳ Untuk sementara waktu, semua perintah dan fitur hanya bisa digunakan oleh Developer. "
            "Silakan coba lagi beberapa saat lagi!"
        ),
        color=discord.Color.from_rgb(235, 165, 50)
    )
    embed.set_footer(text=f"ΛΞTHERBØT Maintenance Mode • @{OWNER_USERNAME}")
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
        load_guild_brand_cache()
        load_guild_feature_cache()
        load_blocked_users_cache()
        load_guild_prefixes_cache()
        load_dev_privacy_cache()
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


SPAM_LOCK_THRESHOLD = 20
SPAM_LOCK_DURATION_SECONDS = 300  # 5 menit
SPAM_FORCE_BLOCK_THRESHOLD = 5
_USER_SPAM_STRIKES: dict[int, int] = {}
_USER_SPAM_LAST_TOUCH: dict[int, float] = {}
_USER_SPAM_LOCK_UNTIL: dict[int, float] = {}
_USER_SPAM_FORCE_ATTEMPTS: dict[int, int] = {}
_USER_SPAM_FORCE_LAST: dict[int, float] = {}
_BLOCKED_USERS_CACHE: dict[int, dict] = {}


def load_blocked_users_cache():
    global _BLOCKED_USERS_CACHE
    try:
        with get_db() as db:
            rows = db.execute(
                "SELECT user_id, username, display_name, reason, guild_id, guild_name, blocked_at, appeal_message, appealed_at FROM blocked_users"
            ).fetchall()
        _BLOCKED_USERS_CACHE = {
            int(r["user_id"]): {
                "user_id": str(r["user_id"]),
                "username": r["username"] or "",
                "display_name": r["display_name"] or "",
                "reason": r["reason"] or "",
                "guild_id": r["guild_id"] or "",
                "guild_name": r["guild_name"] or "",
                "blocked_at": r["blocked_at"] or "",
                "appeal_message": r["appeal_message"] or "",
                "appealed_at": r["appealed_at"] or "",
            }
            for r in rows if str(r["user_id"]).isdigit()
        }
    except Exception:
        _BLOCKED_USERS_CACHE = {}


def is_user_blocked(user_id: int) -> bool:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    if uid == int(OWNER_USER_ID):
        return False
    return uid in _BLOCKED_USERS_CACHE


def get_user_block_info(user_id: int) -> dict | None:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    return _BLOCKED_USERS_CACHE.get(uid)


def block_user_spam(
    user_id: int,
    username: str = "",
    display_name: str = "",
    reason: str = "Memaksa perintah 5x saat menjalani hukuman Anti-Spam.",
    guild_id: str | int = "",
    guild_name: str = "",
) -> dict:
    uid = int(user_id)
    now_iso = datetime.now(JAKARTA).isoformat()
    _USER_SPAM_LOCK_UNTIL.pop(uid, None)
    _USER_SPAM_FORCE_ATTEMPTS.pop(uid, None)
    _USER_SPAM_FORCE_LAST.pop(uid, None)
    _USER_SPAM_STRIKES.pop(uid, None)
    info = {
        "user_id": str(uid),
        "username": str(username or ""),
        "display_name": str(display_name or ""),
        "reason": str(reason or "Memaksa perintah 5x saat menjalani hukuman Anti-Spam."),
        "guild_id": str(guild_id or ""),
        "guild_name": str(guild_name or ""),
        "blocked_at": now_iso,
        "appeal_message": "",
        "appealed_at": "",
    }
    try:
        with get_db_immediate() as db:
            db.execute(
                """INSERT OR REPLACE INTO blocked_users
                   (user_id, username, display_name, reason, guild_id, guild_name, blocked_at, appeal_message, appealed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, '', '')""",
                (
                    info["user_id"],
                    info["username"],
                    info["display_name"],
                    info["reason"],
                    info["guild_id"],
                    info["guild_name"],
                    info["blocked_at"],
                ),
            )
    except Exception:
        logger.exception("Gagal menyimpan blocked_users untuk %s", uid)
    _BLOCKED_USERS_CACHE[uid] = info
    return info


def unblock_user_spam(user_id: int) -> bool:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    existed = uid in _BLOCKED_USERS_CACHE
    _BLOCKED_USERS_CACHE.pop(uid, None)
    _USER_SPAM_LOCK_UNTIL.pop(uid, None)
    _USER_SPAM_FORCE_ATTEMPTS.pop(uid, None)
    _USER_SPAM_FORCE_LAST.pop(uid, None)
    _USER_SPAM_STRIKES.pop(uid, None)
    try:
        with get_db_immediate() as db:
            cur = db.execute("DELETE FROM blocked_users WHERE user_id = ?", (str(uid),))
            existed = existed or (cur.rowcount > 0)
    except Exception:
        logger.exception("Gagal menghapus blocked_users untuk %s", uid)
    return existed


def save_user_appeal(user_id: int, username: str, display_name: str, message: str, guild_name: str = "") -> dict | None:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    now_iso = datetime.now(JAKARTA).isoformat()
    try:
        with get_db_immediate() as db:
            db.execute(
                """UPDATE blocked_users
                   SET username = ?, display_name = ?, appeal_message = ?, appealed_at = ?,
                       guild_name = CASE WHEN ? != '' THEN ? ELSE guild_name END
                   WHERE user_id = ?""",
                (str(username or ""), str(display_name or ""), str(message or ""), now_iso, str(guild_name or ""), str(guild_name or ""), str(uid)),
            )
    except Exception:
        logger.exception("Gagal menyimpan appeal user %s", uid)
    info = _BLOCKED_USERS_CACHE.get(uid)
    if info is not None:
        info["username"] = str(username or info.get("username", ""))
        info["display_name"] = str(display_name or info.get("display_name", ""))
        info["appeal_message"] = str(message or "")
        info["appealed_at"] = now_iso
        if guild_name:
            info["guild_name"] = str(guild_name)
    return info


def get_user_spam_lock_remaining(user_id: int) -> int:
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return 0
    if uid == int(OWNER_USER_ID):
        return 0
    until = _USER_SPAM_LOCK_UNTIL.get(uid, 0.0)
    now_m = time.monotonic()
    if now_m < until:
        return max(1, int(until - now_m))
    if uid in _USER_SPAM_LOCK_UNTIL:
        _USER_SPAM_LOCK_UNTIL.pop(uid, None)
        _USER_SPAM_FORCE_ATTEMPTS.pop(uid, None)
        _USER_SPAM_FORCE_LAST.pop(uid, None)
    return 0


def record_user_spam_touch(user_id: int) -> tuple[bool, int, int]:
    """Catat sentuhan spam saat cooldown. Return (just_locked, strikes, lock_seconds)."""
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False, 0, 0
    if uid == int(OWNER_USER_ID):
        return False, 0, 0
    now_m = time.monotonic()
    if (now_m - _USER_SPAM_LAST_TOUCH.get(uid, 0.0)) > 120.0:
        _USER_SPAM_STRIKES[uid] = 0
    _USER_SPAM_LAST_TOUCH[uid] = now_m
    strikes = _USER_SPAM_STRIKES.get(uid, 0) + 1
    if strikes >= SPAM_LOCK_THRESHOLD:
        _USER_SPAM_STRIKES[uid] = 0
        _USER_SPAM_LOCK_UNTIL[uid] = now_m + SPAM_LOCK_DURATION_SECONDS
        _USER_SPAM_FORCE_ATTEMPTS[uid] = 0
        return True, SPAM_LOCK_THRESHOLD, SPAM_LOCK_DURATION_SECONDS
    _USER_SPAM_STRIKES[uid] = strikes
    return False, strikes, 0


def record_spam_lock_force_attempt(user, guild=None) -> tuple[bool, int, int]:
    """Catat percobaan paksa saat sedang dihukum 5 menit. Return (just_blocked, attempts, remaining_lock_seconds)."""
    try:
        uid = int(getattr(user, "id", user))
    except (TypeError, ValueError):
        return False, 0, 0
    if uid == int(OWNER_USER_ID):
        return False, 0, 0
    rem = get_user_spam_lock_remaining(uid)
    if rem <= 0:
        return False, 0, 0
    now_m = time.monotonic()
    if (now_m - _USER_SPAM_FORCE_LAST.get(uid, 0.0)) < 0.8:
        attempts = _USER_SPAM_FORCE_ATTEMPTS.get(uid, 1)
        return False, attempts, rem
    _USER_SPAM_FORCE_LAST[uid] = now_m
    attempts = _USER_SPAM_FORCE_ATTEMPTS.get(uid, 0) + 1
    if attempts >= SPAM_FORCE_BLOCK_THRESHOLD:
        uname = getattr(user, "name", str(uid))
        dname = getattr(user, "display_name", uname)
        gid = getattr(guild, "id", "") if guild else ""
        gname = getattr(guild, "name", "") if guild else ""
        block_user_spam(
            uid,
            username=uname,
            display_name=dname,
            reason=f"Memaksa perintah {SPAM_FORCE_BLOCK_THRESHOLD}x saat menjalani hukuman Anti-Spam.",
            guild_id=gid,
            guild_name=gname,
        )
        return True, SPAM_FORCE_BLOCK_THRESHOLD, 0
    _USER_SPAM_FORCE_ATTEMPTS[uid] = attempts
    return False, attempts, rem


def make_spam_lock_embed(remaining_seconds: int, strikes_hit: bool = False, force_attempts: int = 0) -> discord.Embed:
    if strikes_hit:
        desc = (
            f"⚠️ **Peringatan Sistem!** Kamu terus mengklik saat masih Jeda Pakai hingga **{SPAM_LOCK_THRESHOLD}x**.\n"
            f"🔒 Aksesmu ke seluruh perintah dan tombol bot dikunci sementara selama **5 menit** (`{format_time(remaining_seconds)}`).\n\n"
            f"⛔ Jangan memaksa perintah selama dihukum! Jika memaksa hingga **{SPAM_FORCE_BLOCK_THRESHOLD}x** sebelum waktu habis, aksesmu akan **DIBLOKIR**."
        )
    else:
        warn_line = ""
        if force_attempts > 0:
            sisa = max(0, SPAM_FORCE_BLOCK_THRESHOLD - force_attempts)
            warn_line = (
                f"\n\n⚠️ **Percobaan paksa saat dihukum:** `{force_attempts}/{SPAM_FORCE_BLOCK_THRESHOLD}` "
                f"(Sisa **{sisa}x** lagi sebelum **DIBLOKIR**!)"
            )
        desc = (
            "⛔ Kamu telah terkena hukuman **Anti-Spam** karena memaksa klik/perintah saat masih Jeda Pakai.\n\n"
            f"⏳ Tunggu Jeda Pakai hukuman selesai: **{format_time(remaining_seconds)}** lagi sebelum bisa memakai perintah bot lagi."
            f"{warn_line}"
        )
    embed = discord.Embed(
        title="🔒 AKSES DIKUNCI SEMENTARA (ANTI-SPAM)",
        description=desc,
        color=discord.Color.from_rgb(220, 38, 38),
    )
    embed.set_footer(text="ΛΞTHERBØT • Sistem Anti-Spam Otomatis (5 Menit)")
    return embed


def make_user_blocked_embed(info: dict | None = None, just_blocked: bool = False) -> discord.Embed:
    reason = (info or {}).get("reason") or f"Memaksa perintah {SPAM_FORCE_BLOCK_THRESHOLD}x saat masih menjalani hukuman Anti-Spam."
    if just_blocked:
        intro = (
            f"🚨 **AKUN DIBLOKIR OTOMATIS!** Kamu sudah memaksa perintah hingga **{SPAM_FORCE_BLOCK_THRESHOLD}x** saat masih dihukum.\n"
            "Notifikasi blokiran telah dikirim ke **DM Developer**.\n\n"
        )
    else:
        intro = "⛔ Akunmu saat ini **DIBLOKIR** dari seluruh akses perintah dan tombol **ΛΞTHERBØT**.\n\n"
    desc = (
        f"{intro}"
        f"**Alasan:** {reason}\n"
        f"{UI_DIVIDER}\n"
        "📩 Ingin membuka blokiran? Klik tombol **Ajukan Banding** di bawah untuk mengirim pesan permohonan ke **DM Developer**."
    )
    embed = discord.Embed(
        title="🚫 AKSES DIBLOKIR • AJUKAN BANDING",
        description=desc,
        color=discord.Color.from_rgb(185, 28, 28),
    )
    embed.set_footer(text="ΛΞTHERBØT Security • Buka blokiran hanya melalui persetujuan Developer")
    return embed


class DevUnblockUserView(discord.ui.View):
    def __init__(self, target_user_id: int | str):
        super().__init__(timeout=None)
        uid_str = str(target_user_id)
        self.add_item(
            discord.ui.Button(
                label="Buka Blokiran User",
                emoji="🔓",
                style=discord.ButtonStyle.success,
                custom_id=f"aether_dev_unblock:{uid_str}",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="Tolak Banding",
                emoji="❌",
                style=discord.ButtonStyle.danger,
                custom_id=f"aether_dev_reject:{uid_str}",
            )
        )


async def notify_dev_user_blocked(
    bot_client,
    user,
    guild=None,
    appeal_message: str = "",
    is_appeal: bool = False,
) -> bool:
    try:
        dev_id = int(OWNER_USER_ID)
        dev_user = bot_client.get_user(dev_id) or await bot_client.fetch_user(dev_id)
        if dev_user is None:
            return False
        uid = getattr(user, "id", 0)
        uname = getattr(user, "name", str(uid))
        dname = getattr(user, "display_name", uname)
        gname = getattr(guild, "name", "") if guild else (get_user_block_info(uid) or {}).get("guild_name") or "DM / Tidak diketahui"
        if is_appeal:
            title = "📩 AJUAN BANDING BLOKIRAN USER"
            color = discord.Color.from_rgb(245, 158, 11)
            msg_body = appeal_message.strip() or "(Tidak ada pesan tambahan)"
        else:
            title = "🚨 USER TERBLOKIR OTOMATIS (ANTI-SPAM)"
            color = discord.Color.from_rgb(220, 38, 38)
            msg_body = (
                appeal_message.strip()
                or f"User memaksa perintah {SPAM_FORCE_BLOCK_THRESHOLD}x saat hukuman 5 menit belum selesai. User diarahkan untuk mengajukan banding."
            )
        embed = discord.Embed(
            title=title,
            description=(
                f"{UI_DIVIDER}\n"
                f"👤 **Nama User:** {dname} (<@{uid}>)\n"
                f"🔖 **Username (USN):** `@{uname}`\n"
                f"🆔 **User ID:** `{uid}`\n"
                f"🌐 **Server:** {gname}\n"
                f"{UI_DIVIDER}\n"
                f"💬 **Pesan:**\n> {msg_body}\n"
                f"{UI_DIVIDER}\n"
                "Klik tombol di bawah untuk **membuka blokiran** atau menolak banding user ini."
            ),
            color=color,
        )
        embed.set_footer(text=f"ΛΞTHERBØT • {datetime.now(JAKARTA).strftime('%d/%m/%Y %H:%M WIB')}")
        await dev_user.send(embed=embed, view=DevUnblockUserView(uid))
        return True
    except Exception:
        logger.exception("Gagal mengirim DM notif blokiran ke Developer")
        return False


class SpamAppealModal(discord.ui.Modal, title="📩 Ajukan Banding Buka Blokiran"):
    pesan = discord.ui.TextInput(
        label="Pesan / Alasan Banding ke Developer",
        style=discord.TextStyle.paragraph,
        placeholder="Contoh: Maaf bang tadi kepencet terus, janji gak spam lagi. Tolong buka blokirannya ya.",
        max_length=500,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if not is_user_blocked(uid):
            return await interaction.response.send_message("✅ Akunmu sudah tidak dalam status blokir.", ephemeral=True)
        gname = interaction.guild.name if interaction.guild else ""
        save_user_appeal(
            uid,
            username=interaction.user.name,
            display_name=interaction.user.display_name,
            message=self.pesan.value,
            guild_name=gname,
        )
        sent = await notify_dev_user_blocked(
            interaction.client,
            interaction.user,
            interaction.guild,
            appeal_message=self.pesan.value,
            is_appeal=True,
        )
        if sent:
            await interaction.response.send_message(
                "📩 **Ajuan banding berhasil dikirim ke DM Developer!** Tunggu Developer meninjau dan membuka blokiranmu.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "⚠️ Ajuan banding tersimpan, namun DM Developer sedang tidak bisa dijangkau. Coba hubungi Developer langsung.",
                ephemeral=True,
            )


class SpamAppealLauncherView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Ajukan Banding",
        emoji="📩",
        style=discord.ButtonStyle.primary,
        custom_id="aether_spam_appeal_open",
    )
    async def open_appeal(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_user_blocked(interaction.user.id):
            return await interaction.response.send_message("✅ Akunmu sudah tidak diblokir! Silakan pakai bot lagi.", ephemeral=True)
        await interaction.response.send_modal(SpamAppealModal())


def setup_spam_block_handlers(bot_instance: commands.Bot):
    if getattr(bot_instance, "_aether_spam_block_handlers_ready", False):
        return
    bot_instance._aether_spam_block_handlers_ready = True
    try:
        bot_instance.add_view(SpamAppealLauncherView())
    except Exception:
        pass

    @bot_instance.listen("on_interaction")
    async def _on_dev_unblock_interaction(interaction: discord.Interaction):
        data = getattr(interaction, "data", None) or {}
        cid = str(data.get("custom_id") or "")
        if not (cid.startswith("aether_dev_unblock:") or cid.startswith("aether_dev_reject:")):
            return
        if interaction.user.id != int(OWNER_USER_ID):
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message("⛔ Hanya Developer yang bisa memproses tombol ini.", ephemeral=True)
            except discord.HTTPException:
                pass
            return
        try:
            target_uid = int(cid.split(":", 1)[1])
        except (ValueError, IndexError):
            return

        if cid.startswith("aether_dev_unblock:"):
            was_blocked = unblock_user_spam(target_uid)
            status_text = (
                f"✅ **BLOKIRAN DIBUKA!** User <@{target_uid}> (`{target_uid}`) kini bisa memakai bot kembali."
                if was_blocked
                else f"ℹ️ User <@{target_uid}> (`{target_uid}`) memang sudah tidak dalam daftar blokir."
            )
            new_color = discord.Color.from_rgb(34, 197, 94)
            new_title = "✅ BLOKIRAN USER DIBUKA OLEH DEVELOPER"
            dm_notice = (
                "✅ **Kabar Baik!** Ajuan bandingmu diterima dan blokiran akunmu di **ΛΞTHERBØT** telah dibuka oleh Developer.\n"
                "Sekarang kamu bisa menggunakan bot kembali. Harap patuhi Jeda Pakai agar tidak terkena hukuman lagi ya!"
            )
        else:
            status_text = f"❌ **BANDING DITOLAK.** User <@{target_uid}> (`{target_uid}`) tetap dalam status blokir."
            new_color = discord.Color.from_rgb(127, 29, 29)
            new_title = "❌ BANDING DITOLAK DEVELOPER"
            dm_notice = (
                "❌ **Ajuan Banding Ditolak.** Blokiran akunmu di **ΛΞTHERBØT** belum dibuka oleh Developer."
            )

        disabled_view = DevUnblockUserView(target_uid)
        for child in disabled_view.children:
            child.disabled = True

        try:
            orig_embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
            if orig_embed is not None:
                updated_embed = discord.Embed(
                    title=new_title,
                    description=f"{orig_embed.description or ''}\n\n{status_text}",
                    color=new_color,
                )
            else:
                updated_embed = discord.Embed(title=new_title, description=status_text, color=new_color)
            if not interaction.response.is_done():
                await interaction.response.edit_message(embed=updated_embed, view=disabled_view)
        except discord.HTTPException:
            pass

        try:
            target_user = bot_instance.get_user(target_uid) or await bot_instance.fetch_user(target_uid)
            if target_user is not None:
                await target_user.send(dm_notice)
        except Exception:
            pass


def _is_appeal_or_dev_unblock_interaction(self_obj, interaction: discord.Interaction) -> bool:
    if isinstance(self_obj, (SpamAppealLauncherView, SpamAppealModal, DevUnblockUserView)):
        return True
    data = getattr(interaction, "data", None) or {}
    cid = str(data.get("custom_id") or "")
    return cid == "aether_spam_appeal_open" or cid.startswith("aether_dev_unblock:") or cid.startswith("aether_dev_reject:")


def _install_ui_blacklist_guard():
    if not getattr(discord.ui.View._scheduled_task, "_aetherbot_bl_wrapped", False):
        _orig_view_task = discord.ui.View._scheduled_task

        async def _guarded_view_task(self, item, interaction: discord.Interaction, *args, **kwargs):
            if _is_appeal_or_dev_unblock_interaction(self, interaction):
                return await _orig_view_task(self, item, interaction, *args, **kwargs)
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
            if is_user_blocked(interaction.user.id):
                binfo = get_user_block_info(interaction.user.id)
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(
                            embed=make_user_blocked_embed(binfo),
                            view=SpamAppealLauncherView(),
                            ephemeral=True,
                        )
                except discord.HTTPException:
                    pass
                return
            spam_rem = get_user_spam_lock_remaining(interaction.user.id)
            if spam_rem > 0:
                just_blocked, attempts, rem = record_spam_lock_force_attempt(interaction.user, interaction.guild)
                try:
                    if just_blocked:
                        spawn_bg_task(notify_dev_user_blocked(interaction.client, interaction.user, interaction.guild, is_appeal=False))
                        if not interaction.response.is_done():
                            await interaction.response.send_message(
                                embed=make_user_blocked_embed(get_user_block_info(interaction.user.id), just_blocked=True),
                                view=SpamAppealLauncherView(),
                                ephemeral=True,
                            )
                    else:
                        if not interaction.response.is_done():
                            await interaction.response.send_message(
                                embed=make_spam_lock_embed(rem, strikes_hit=False, force_attempts=attempts),
                                ephemeral=True,
                            )
                except discord.HTTPException:
                    pass
                return
            return await _orig_view_task(self, item, interaction, *args, **kwargs)

        _guarded_view_task._aetherbot_bl_wrapped = True
        discord.ui.View._scheduled_task = _guarded_view_task

    if not getattr(discord.ui.Modal._scheduled_task, "_aetherbot_bl_wrapped", False):
        _orig_modal_task = discord.ui.Modal._scheduled_task

        async def _guarded_modal_task(self, interaction: discord.Interaction, *args, **kwargs):
            if _is_appeal_or_dev_unblock_interaction(self, interaction):
                return await _orig_modal_task(self, interaction, *args, **kwargs)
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
            if is_user_blocked(interaction.user.id):
                binfo = get_user_block_info(interaction.user.id)
                try:
                    if not interaction.response.is_done():
                        await interaction.response.send_message(
                            embed=make_user_blocked_embed(binfo),
                            view=SpamAppealLauncherView(),
                            ephemeral=True,
                        )
                except discord.HTTPException:
                    pass
                return
            spam_rem = get_user_spam_lock_remaining(interaction.user.id)
            if spam_rem > 0:
                just_blocked, attempts, rem = record_spam_lock_force_attempt(interaction.user, interaction.guild)
                try:
                    if just_blocked:
                        spawn_bg_task(notify_dev_user_blocked(interaction.client, interaction.user, interaction.guild, is_appeal=False))
                        if not interaction.response.is_done():
                            await interaction.response.send_message(
                                embed=make_user_blocked_embed(get_user_block_info(interaction.user.id), just_blocked=True),
                                view=SpamAppealLauncherView(),
                                ephemeral=True,
                            )
                    else:
                        if not interaction.response.is_done():
                            await interaction.response.send_message(
                                embed=make_spam_lock_embed(rem, strikes_hit=False, force_attempts=attempts),
                                ephemeral=True,
                            )
                except discord.HTTPException:
                    pass
                return
            return await _orig_modal_task(self, interaction, *args, **kwargs)

        _guarded_modal_task._aetherbot_bl_wrapped = True
        discord.ui.Modal._scheduled_task = _guarded_modal_task


_install_ui_blacklist_guard()


# =========================================
# PER-SERVER AUTO BRAND (NAMA SERVER)
# =========================================

_GUILD_BRAND_CACHE: dict[int, bool] = {}


def load_guild_brand_cache():
    global _GUILD_BRAND_CACHE
    try:
        with get_db() as db:
            rows = db.execute("SELECT guild_id, auto_brand_enabled FROM guild_brand_settings").fetchall()
        _GUILD_BRAND_CACHE = {
            int(r["guild_id"]): bool(r["auto_brand_enabled"])
            for r in rows if str(r["guild_id"]).isdigit()
        }
    except Exception:
        _GUILD_BRAND_CACHE = {}


def is_auto_brand_enabled(guild_id) -> bool:
    if guild_id is None:
        return False
    try:
        gid = int(guild_id)
    except (TypeError, ValueError):
        return False
    if gid in _GUILD_BRAND_CACHE:
        return _GUILD_BRAND_CACHE[gid]
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT auto_brand_enabled FROM guild_brand_settings WHERE guild_id = ?",
                (str(gid),)
            ).fetchone()
        val = bool(row["auto_brand_enabled"]) if row else False
        _GUILD_BRAND_CACHE[gid] = val
        return val
    except Exception:
        return False


def set_auto_brand(guild_id, enabled: bool):
    gid = int(guild_id)
    val = bool(enabled)
    _GUILD_BRAND_CACHE[gid] = val
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO guild_brand_settings (guild_id, auto_brand_enabled, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            auto_brand_enabled = excluded.auto_brand_enabled,
            updated_at = excluded.updated_at""",
            (str(gid), int(val), now_utc().isoformat())
        )


# =========================================
# PER-SERVER FULL FEATURE / STANDARD MODE
# =========================================

_GUILD_FULL_FEATURE_CACHE: dict[int, bool] = {}

STANDARD_ALLOWED_COMMANDS = {
    # Core, Help, Profile, Voice & Leveling
    "help", "menu", "profile", "leaderboard", "voicetime", "levelreward", "voicerole",
    "settime", "addtime", "setlevel", "resetleaderboard",
    # Server Utilities & Moderation
    "welcome", "goodbye", "intro", "tempvoice", "rolepanel", "afk", "birthday",
    "poll", "pollclose", "suggest", "suggestadmin", "serverstats", "stylechannels",
    "buildserver", "autodetect", "ticket", "ticketadmin", "gstart", "gend", "greroll", "glist",
    "modstats", "strikes", "modhistory", "resetstrike", "announceupdate", "updatechannel", "setprefix", "status", "audit",
    # Developer Controls
    "dev", "devsettings", "devcheck", "dmcontrol", "maintenance", "fullfeature",
    "blacklistserver", "unblacklistserver", "blacklistlist", "remotebots", "syncfire",
}


def load_guild_feature_cache():
    global _GUILD_FULL_FEATURE_CACHE
    try:
        with get_db() as db:
            rows = db.execute("SELECT guild_id, full_feature_enabled FROM guild_feature_settings").fetchall()
        _GUILD_FULL_FEATURE_CACHE = {
            int(r["guild_id"]): bool(r["full_feature_enabled"])
            for r in rows if str(r["guild_id"]).isdigit()
        }
    except Exception:
        _GUILD_FULL_FEATURE_CACHE = {}


def is_full_feature_enabled(guild_id) -> bool:
    if guild_id is None:
        return True
    try:
        gid = int(guild_id)
    except (TypeError, ValueError):
        return True
    if gid in _GUILD_FULL_FEATURE_CACHE:
        return _GUILD_FULL_FEATURE_CACHE[gid]
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT full_feature_enabled FROM guild_feature_settings WHERE guild_id = ?",
                (str(gid),)
            ).fetchone()
        val = bool(row["full_feature_enabled"]) if row else True
        _GUILD_FULL_FEATURE_CACHE[gid] = val
        return val
    except Exception:
        return True


def set_full_feature(guild_id, enabled: bool):
    gid = int(guild_id)
    val = bool(enabled)
    _GUILD_FULL_FEATURE_CACHE[gid] = val
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO guild_feature_settings (guild_id, full_feature_enabled, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            full_feature_enabled = excluded.full_feature_enabled,
            updated_at = excluded.updated_at""",
            (str(gid), int(val), now_utc().isoformat())
        )


_GUILD_PREFIX_CACHE: dict[int, str] = {}


def load_guild_prefixes_cache():
    global _GUILD_PREFIX_CACHE
    try:
        with get_db() as db:
            rows = db.execute("SELECT guild_id, prefix FROM guild_prefixes").fetchall()
        _GUILD_PREFIX_CACHE = {
            int(r["guild_id"]): str(r["prefix"] or "!")
            for r in rows if str(r["guild_id"]).isdigit() and str(r["prefix"] or "").strip()
        }
    except Exception:
        _GUILD_PREFIX_CACHE = {}


def get_guild_prefix(guild_id) -> str:
    if guild_id is None:
        return "!"
    try:
        gid = int(guild_id)
    except (TypeError, ValueError):
        return "!"
    if gid in _GUILD_PREFIX_CACHE:
        return _GUILD_PREFIX_CACHE[gid]
    try:
        with get_db() as db:
            row = db.execute("SELECT prefix FROM guild_prefixes WHERE guild_id = ?", (str(gid),)).fetchone()
        pref = str(row["prefix"]).strip() if row and str(row["prefix"]).strip() else "!"
        _GUILD_PREFIX_CACHE[gid] = pref
        return pref
    except Exception:
        return "!"


def set_guild_prefix(guild_id, prefix: str) -> str:
    gid = int(guild_id)
    pref = (prefix or "!").strip()
    if not pref or pref.casefold() in {"reset", "default"}:
        pref = "!"
    _GUILD_PREFIX_CACHE[gid] = pref
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO guild_prefixes (guild_id, prefix, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            prefix = excluded.prefix,
            updated_at = excluded.updated_at""",
            (str(gid), pref, now_utc().isoformat())
        )
    return pref


def _dynamic_command_prefix(bot_instance, message):
    pref = get_guild_prefix(message.guild.id if getattr(message, "guild", None) else None)
    return commands.when_mentioned_or(pref)(bot_instance, message)


def make_standard_mode_embed(guild_name: str = "Server Ini", cmd_name: str = "") -> discord.Embed:
    cname = (cmd_name or "").strip().lstrip("!/").casefold()
    cmd_display = f"`!{cname}`" if cname else "fitur ini"

    if cname in {"fish", "mancing", "umpan", "tasikan", "jualikan", "fishbag", "fishshop"}:
        title = "🎣 Mancing Terkunci!"
        hook = "Padahal di Full Mode ada ikan Legendary + Quantum Rod yang bisa bikin kamu kaya mendadak loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat mulai mancing & jadi sultan server!"
    elif cname in {"stock", "saham", "market", "porto", "portfolio", "buystock", "sellstock"}:
        title = "📈 Bursa Saham Terkunci!"
        hook = "Padahal di Full Mode kamu bisa trading saham real-time & kejar profit gede tiap jam loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat mulai investasi & jadi sultan server!"
    elif cname in {"shop", "toko", "beli", "buy", "inventory", "inv", "use"}:
        title = "🛒 Shop Terkunci!"
        hook = "Padahal di Full Mode ada XP Booster, Cincin Couple, Joran Sultan, sampai Tas Ikan eksklusif loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat borong item & jadi sultan server!"
    elif cname in {"daily", "work", "bal", "balance", "cash", "pay", "give", "rob", "crime", "bank", "deposit", "withdraw", "richest", "quest", "claim"}:
        title = "💰 Ekonomi Terkunci!"
        hook = "Padahal di Full Mode kamu bisa kerja, nge-rob, nabung di bank, dan jadi orang terkaya di server loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat buka sistem Ekonomi & jadi sultan server!"
    elif cname in {"slot", "slots", "bj", "blackjack", "cf", "coinflip", "roulette", "dice", "suit", "rps", "tebak", "trivia", "duel", "race", "ttt"}:
        title = "🎮 Mini Games Terkunci!"
        hook = "Padahal di Full Mode banyak game seru buat adu hoki & panen AETH bareng member lain loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat main sepuasnya & jadi sultan server!"
    elif cname in {"marry", "nikah", "couple", "divorce", "cerai", "streak", "topstreak"}:
        title = "💍 Couple & Streak Terkunci!"
        hook = "Padahal di Full Mode kamu bisa nikah virtual, pasang cincin, dan adu streak bareng pasangan/bestie loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat buka fitur spesial ini!"
    else:
        title = "🔒 Fitur Full Mode Terkunci!"
        hook = "Padahal di Full Mode kamu bisa akses Mancing Legendary, Bursa Saham, Ekonomi, Shop, Mini Games, & Couple loh!"
        cta = "Upgrade ke **Full Mode (250k/bln)** buat nikmatin semua fitur & jadi sultan server!"

    embed = discord.Embed(
        title=title,
        description=(
            f"Duh, {cmd_display} masih terkunci di Standard Mode 🔒\n"
            f"{hook}\n\n"
            f"{cta}\n\n"
            "Chat Admin buat upgrade ya ✨"
        ),
        color=discord.Color.from_rgb(235, 165, 50)
    )
    embed.set_footer(text=f"{discord.utils.escape_markdown(guild_name)} • Standard Mode • Upgrade ke Full Mode (250k/bln)")
    return embed


def format_guild_brand_name(guild_name: str, max_len: int | None = None) -> str:
    base = " ".join((guild_name or "").strip().split()).upper()
    if not base:
        base = "SERVER"
    if base.endswith(" BOT"):
        full = base
    elif base.endswith("BOT") and len(base) > 3 and not base[-4].isalnum():
        full = base[:-3].rstrip() + " BOT"
    elif base == "BOT":
        full = "BOT"
    else:
        full = f"{base} BOT"

    if max_len is not None and len(full) > max_len:
        suffix = " BOT"
        prefix_max = max(0, max_len - len(suffix))
        trimmed = base[:prefix_max].rstrip()
        full = f"{trimmed}{suffix}" if trimmed else "BOT"
    return full


def _apply_guild_brand_text(val: str | None, guild_name: str) -> str | None:
    if not val or not isinstance(val, str):
        return val
    brand = format_guild_brand_name(guild_name)
    return val.replace("ΛΞTHERBØT", brand).replace("AETHERBOT", brand)


def _brand_embed_for_guild(embed: discord.Embed, guild_name: str) -> discord.Embed:
    if embed is None:
        return embed
    if embed.title:
        embed.title = _apply_guild_brand_text(embed.title, guild_name)
    if embed.description:
        embed.description = _apply_guild_brand_text(embed.description, guild_name)
    if embed.footer and embed.footer.text:
        embed.set_footer(text=_apply_guild_brand_text(embed.footer.text, guild_name), icon_url=embed.footer.icon_url)
    if embed.author and embed.author.name:
        embed.set_author(
            name=_apply_guild_brand_text(embed.author.name, guild_name),
            url=embed.author.url,
            icon_url=embed.author.icon_url,
        )
    for idx, field in enumerate(embed.fields):
        new_name = _apply_guild_brand_text(field.name, guild_name)
        new_val = _apply_guild_brand_text(field.value, guild_name)
        if new_name != field.name or new_val != field.value:
            embed.set_field_at(idx, name=new_name, value=new_val, inline=field.inline)
    return embed


def _apply_guild_brand_kwargs(kwargs: dict, guild: discord.Guild | None):
    if guild is None or not is_auto_brand_enabled(guild.id):
        return
    gname = guild.name
    if "content" in kwargs and isinstance(kwargs["content"], str):
        kwargs["content"] = _apply_guild_brand_text(kwargs["content"], gname)
    if "embed" in kwargs and isinstance(kwargs["embed"], discord.Embed):
        _brand_embed_for_guild(kwargs["embed"], gname)
    if "embeds" in kwargs and kwargs["embeds"]:
        for em in kwargs["embeds"]:
            if isinstance(em, discord.Embed):
                _brand_embed_for_guild(em, gname)


async def sync_bot_guild_nickname(guild: discord.Guild) -> tuple[bool, str]:
    if guild is None:
        return False, "Server tidak valid."
    me = guild.me
    if me is None:
        return False, "Bot tidak ditemukan di server."
    target_nick = format_guild_brand_name(guild.name, max_len=32) if is_auto_brand_enabled(guild.id) else None
    if me.nick == target_nick:
        return True, f"Nickname sudah sesuai (`{target_nick or 'ΛΞTHERBØT'}`)."
    perms = me.guild_permissions
    if not (perms.change_nickname or perms.manage_nicknames or perms.administrator):
        return False, "Bot tidak memiliki izin Change Nickname di server tersebut."
    try:
        await me.edit(nick=target_nick, reason="ΛΞTHERBØT Auto Server Brand")
        return True, f"Nickname diubah menjadi **{target_nick or 'ΛΞTHERBØT'}**."
    except discord.HTTPException as err:
        return False, f"Gagal ubah nickname (`{err}`)."


def _install_guild_brand_wrapper():
    if not getattr(discord.abc.Messageable.send, "_aetherbot_brand_wrapped", False):
        _orig_msg_send = discord.abc.Messageable.send

        async def _branded_send(self, content=None, **kwargs):
            guild = getattr(self, "guild", None)
            if guild is not None and is_auto_brand_enabled(guild.id):
                if isinstance(content, str):
                    content = _apply_guild_brand_text(content, guild.name)
                _apply_guild_brand_kwargs(kwargs, guild)
            return await _orig_msg_send(self, content=content, **kwargs)

        _branded_send._aetherbot_brand_wrapped = True
        discord.abc.Messageable.send = _branded_send

    if not getattr(discord.Message.edit, "_aetherbot_brand_wrapped", False):
        _orig_msg_edit = discord.Message.edit

        async def _branded_msg_edit(self, **kwargs):
            guild = getattr(self, "guild", None)
            _apply_guild_brand_kwargs(kwargs, guild)
            return await _orig_msg_edit(self, **kwargs)

        _branded_msg_edit._aetherbot_brand_wrapped = True
        discord.Message.edit = _branded_msg_edit

    if not getattr(discord.InteractionResponse.send_message, "_aetherbot_brand_wrapped", False):
        _orig_resp_send = discord.InteractionResponse.send_message

        async def _branded_resp_send(self, content=None, **kwargs):
            guild = getattr(getattr(self, "_parent", None), "guild", None)
            if guild is not None and is_auto_brand_enabled(guild.id):
                if isinstance(content, str):
                    content = _apply_guild_brand_text(content, guild.name)
                _apply_guild_brand_kwargs(kwargs, guild)
            return await _orig_resp_send(self, content=content, **kwargs)

        _branded_resp_send._aetherbot_brand_wrapped = True
        discord.InteractionResponse.send_message = _branded_resp_send

    if not getattr(discord.InteractionResponse.edit_message, "_aetherbot_brand_wrapped", False):
        _orig_resp_edit = discord.InteractionResponse.edit_message

        async def _branded_resp_edit(self, **kwargs):
            guild = getattr(getattr(self, "_parent", None), "guild", None)
            _apply_guild_brand_kwargs(kwargs, guild)
            return await _orig_resp_edit(self, **kwargs)

        _branded_resp_edit._aetherbot_brand_wrapped = True
        discord.InteractionResponse.edit_message = _branded_resp_edit


_install_guild_brand_wrapper()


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
    prob, tier, desc = 0.40, "Standar", "40% Menang • 60% Kalah"
    _is_all_in = False
    if user_id is not None and bet >= 10000:
        try:
            with get_db() as _db:
                _row = _db.execute(
                    "SELECT wallet FROM economy_accounts WHERE user_id = ?",
                    (str(user_id),),
                ).fetchone()
            if _row and int(_row["wallet"] or 0) > 0:
                _is_all_in = (bet / int(_row["wallet"])) >= 0.90
        except Exception:
            _is_all_in = False

    _cap = 0.48
    if _is_all_in or bet >= 1000000:
        prob, tier, desc = 0.22, "All-In / High Stake", "22% Menang • 78% Kalah"
        _cap = 0.32
    elif bet > 500000:
        prob, tier, desc = 0.26, "High Roller", "26% Menang • 74% Kalah"
        _cap = 0.36

    if _has_active_perk(guild_id, user_id, "lucky_charm"):
        prob = min(_cap, prob + 0.05)
        desc = f"{desc} (+5% 🍀 Lucky Charm)"
    if user_id is not None:
        _m_ring = _get_marriage_ring(user_id)
        if _m_ring and _m_ring.get("game_win_pct", 0) > 0:
            _gpct = int(_m_ring["game_win_pct"])
            prob = min(_cap, prob + (_gpct / 100.0))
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
        if outcome == "win":
            increment_weekly_contract(user_id, "mini_games", 1, db=db)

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
    with get_db_immediate() as db:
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
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO shop_item_settings (guild_id, item_key, enabled, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, item_key) DO UPDATE SET
                enabled = excluded.enabled,
                updated_at = excluded.updated_at""",
            (str(guild_id), item_key, int(enabled), ts)
        )


def reset_shop_prices(guild_id: int):
    with get_db_immediate() as db:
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
        return False, "Durasi tidak valid. Gunakan 1 (durasi 1 jam).", None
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
                    elif item_key in {"custom_nickname", "voice_booster", "work_booster", "profile_title", "lucky_charm"}:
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
                    await member.edit(nick=new_nick, reason=f"ΛΞTHERBØT Shop: Custom Nickname ({SHOP_DURATION_HOURS} jam)")
                except (discord.Forbidden, discord.HTTPException) as err:
                    return False, f"Gagal mengubah nickname: `{err}`", None

            elif item_key == "voice_booster":
                final_custom_value = "2x Voice Reward"

            elif item_key == "work_booster":
                final_custom_value = "+50% Work Reward"

            elif item_key == "lucky_charm":
                final_custom_value = "+5% Win Rate"

            elif item_key == "spin_ticket":
                final_custom_value = "Reset Jeda Pakai !spin"

            elif item_key == "couple_gift":
                note_txt = (final_custom_value or "Buket cinta spesial untukmu!").strip()[:80]
                final_custom_value = note_txt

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
                        await member.add_roles(vip_role_obj, reason=f"ΛΞTHERBØT Shop: Role VIP ({SHOP_DURATION_HOURS} jam)")
                    except (discord.Forbidden, discord.HTTPException) as err:
                        return False, f"Gagal memberikan Role VIP: `{err}`", None
                resource_id = str(vip_role_obj.id)
                final_custom_value = vip_role_obj.name

            # Potong saldo & simpan ke SQLite secara atomik
            uid = str(member.id)
            gid = str(guild.id)
            base_time = datetime.fromisoformat(existing["expires_at"]) if existing_valid else now
            new_expires_at = base_time + timedelta(hours=SHOP_DURATION_HOURS)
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

                    is_consumable = bool(SHOP_ITEMS[item_key].get("consumable", False))
                    if item_key == "spin_ticket":
                        db.execute(
                            "DELETE FROM economy_cooldowns WHERE user_id = ? AND command_name = 'spin'",
                            (uid,)
                        )
                        _log_econ_tx(
                            db, uid, "shop_purchase", -price, w_after, b_after,
                            "Beli Extra Spin Ticket (Reset Jeda Pakai !spin)",
                            guild_id=gid, timestamp=now_iso
                        )
                    elif item_key == "streak_freeze":
                        cur_s = db.execute(
                            "SELECT COUNT(*) FROM pair_streaks WHERE guild_id = ? AND (user1_id = ? OR user2_id = ?) AND streak_count > 0",
                            (str(gid or ""), uid, uid),
                        ).fetchone()[0]
                        if int(cur_s or 0) <= 0:
                            raise ValueError("Kamu belum memiliki Pair Streak aktif di server ini. Mulai dulu dengan `!streak @pasangan`.")
                        db.execute(
                            "UPDATE pair_streaks SET freeze_count = freeze_count + 1, updated_at = ? WHERE guild_id = ? AND (user1_id = ? OR user2_id = ?) AND streak_count > 0",
                            (now_iso, str(gid or ""), uid, uid),
                        )
                        _log_econ_tx(
                            db, uid, "shop_purchase", -price, w_after, b_after,
                            "Beli Streak Freeze (+1 untuk semua streak aktif di server)",
                            guild_id=gid, timestamp=now_iso
                        )
                    elif item_key == "couple_gift":
                        mar = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
                        if not mar:
                            raise ValueError("Kamu belum menikah. Gunakan !marry @pasangan dulu untuk mengirim Couple Gift.")
                        pid = mar["partner_id"]
                        a, b = sorted((int(uid), int(pid)))
                        pkey = f"{a}:{b}"
                        db.execute(
                            """INSERT OR IGNORE INTO couple_banks (pair_key, balance, last_anniv_days, last_date_at, updated_at)
                            VALUES (?, 0, 0, NULL, ?)""",
                            (pkey, now_iso)
                        )
                        db.execute(
                            "UPDATE couple_banks SET balance = balance + 2500, updated_at = ? WHERE pair_key = ?",
                            (now_iso, pkey)
                        )
                        _log_econ_tx(
                            db, uid, "shop_purchase", -price, w_after, b_after,
                            f"Beli Couple Gift untuk <@{pid}> (+2.500 Bank Couple)",
                            related_user_id=pid, guild_id=gid, timestamp=now_iso
                        )
                    else:
                        action_label = "Perpanjang" if existing_valid else "Beli"
                        _log_econ_tx(
                            db, uid, "shop_purchase", -price, w_after, b_after,
                            f"{action_label} {SHOP_ITEMS[item_key]['name']} ({SHOP_DURATION_HOURS} jam)",
                            guild_id=gid, timestamp=now_iso
                        )

                        if existing_valid:
                            db.execute(
                                """UPDATE shop_purchases
                                SET custom_value = ?, expires_at = ?, updated_at = ?
                                WHERE id = ?""",
                                (final_custom_value, new_expires_iso, now_iso, existing["id"])
                            )
                        elif not is_consumable:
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
        self.message: discord.Message | None = None

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass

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

        is_cons = bool(SHOP_ITEMS.get(self.item_key, {}).get("consumable", False))
        status_label = "BERHASIL DIGUNAKAN" if is_cons else ("DIPERPANJANG" if info["extended"] else "BERHASIL DIBELI")
        if self.item_key == "spin_ticket":
            desc_ok = (
                f"Terima kasih **{discord.utils.escape_markdown(interaction.user.display_name)}**!\n"
                "🎟️ Jeda Pakai `!spin` sudah direset—ketik `!spin` sekarang untuk memutar Roda Hoki!"
            )
        elif self.item_key == "couple_gift":
            desc_ok = (
                f"🌹 **{discord.utils.escape_markdown(interaction.user.display_name)}** mengirim Couple Gift!\n"
                "Bonus **+2.500 AETH** langsung masuk ke **Bank Couple** kalian!"
            )
        else:
            desc_ok = (
                f"Terima kasih **{discord.utils.escape_markdown(interaction.user.display_name)}**!\n"
                f"Item aktif hingga **{format_date(info['expires_at'])}**."
            )
        embed = make_econ_embed(
            f"{info['emoji']} {info['item_name'].upper()} • {status_label}",
            desc_ok,
            color=ECON_COLOR_ACCENT
        )
        if not is_cons:
            embed.add_field(name="⏱️ Durasi", value=f"**+{SHOP_DURATION_HOURS} jam**", inline=True)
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

    is_cons = bool(item.get("consumable", False))
    mode_text = "Sekali Pakai (Langsung Aktif)" if is_cons else ("Perpanjangan Masa Aktif" if is_extend else "Pembelian Baru")
    embed = make_econ_embed(
        "🛒 KONFIRMASI PEMBELIAN SHOP",
        "Periksa detail pesanan Anda sebelum membayar.",
        color=ECON_COLOR_PRIMARY
    )
    embed.add_field(name="📦 Item", value=f"{item['emoji']} **{item['name']}**", inline=True)
    embed.add_field(name="⏱️ Tipe", value="**Sekali Pakai**" if is_cons else f"**{SHOP_DURATION_HOURS} jam** ({mode_text})", inline=True)
    embed.add_field(name="💰 Harga", value=f"**{format_cash(price)}**", inline=True)
    embed.add_field(name="💳 Wallet Anda", value=f"**{format_cash(acc['wallet'])}**", inline=True)
    if custom_input:
        embed.add_field(name="🏷️ Input Kustom", value=f"`{custom_input}`", inline=True)
    return embed


class ShopInputModal(discord.ui.Modal):
    def __init__(self, author_id: int, guild_id: int, item_key: str, duration_days: int):
        item = SHOP_ITEMS[item_key]
        title_suffix = "Sekali Pakai" if item.get("consumable") else f"{SHOP_DURATION_HOURS} Jam"
        super().__init__(title=f"{item['name']} ({title_suffix})"[:45])
        self.author_id = author_id
        self.guild_id = guild_id
        self.item_key = item_key
        self.duration_days = duration_days

        self.value_input = discord.ui.TextInput(
            label=item["input_label"][:45],
            placeholder=item["input_placeholder"][:100],
            required=(item_key != "couple_gift"),
            max_length=80 if item_key == "couple_gift" else 50,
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
        try:
            confirm_view.message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException):
            pass


# =========================================
# AETH STOCK MARKET & FISHING DATA / HELPERS
# =========================================

STOCK_DEFS = {
    "AETH": {
        "name": "Aether Core Index",
        "emoji": "💠",
        "sector": "Aktivitas Ekonomi & Voice",
        "base_price": 1000,
        "volatility": 0.045,
    },
    "VOX": {
        "name": "Vox Voice Corp",
        "emoji": "🎙️",
        "sector": "Traffic Voice Channel",
        "base_price": 600,
        "volatility": 0.050,
    },
    "CHAOS": {
        "name": "Chaos Gaming Ltd",
        "emoji": "🎰",
        "sector": "Volume Mini Games",
        "base_price": 800,
        "volatility": 0.065,
    },
    "LOVE": {
        "name": "Eternal Ring Co.",
        "emoji": "💍",
        "sector": "Couple, Date & Bank",
        "base_price": 1200,
        "volatility": 0.035,
    },
}

STOCK_UPDATE_INTERVAL_MINUTES = 720  # 12 jam sekali
STOCK_ALERT_THRESHOLD_PCT = 6.0
STOCK_ALERT_COOLDOWN_HOURS = 2

FISH_COOLDOWN_SECONDS = 15   # 15 detik
FISH_DAILY_CAST_LIMIT = 100 # 100x mancing per hari (bisa ditambah lewat Tiket Mancing di Shop)
FISH_BAG_CAPACITY = 30      # Kapasitas maksimal tas ikan
FISH_SELL_TAX_RATE = 0.10   # Pajak pasar 10% (bebas pajak jika pakai Lisensi Kolektor)

FISH_RODS = {
    "basic": {
        "name": "Basic Rod",
        "emoji": "🪵",
        "price": 0,
        "max_durability": 50,
        "repair_cost": 1000,
        "desc": "Joran pemula. Sering dapat ikan murah/sampah.",
        "weights": {"trash": 40, "common": 50, "uncommon": 10, "rare": 0, "epic": 0, "mythic": 0},
    },
    "carbon": {
        "name": "Carbon Rod",
        "emoji": "🎣",
        "price": 35000,
        "max_durability": 75,
        "repair_cost": 10000,
        "desc": "Joran karbon ringan. Membuka peluang ikan Rare & Epic.",
        "weights": {"trash": 20, "common": 45, "uncommon": 25, "rare": 9, "epic": 1, "mythic": 0},
    },
    "pro": {
        "name": "Pro Cyber Rod",
        "emoji": "⚡",
        "price": 125000,
        "max_durability": 100,
        "repair_cost": 36000,
        "desc": "Joran bertenaga tinggi. Membuka peluang ikan Mythic (2%).",
        "weights": {"trash": 8, "common": 28, "uncommon": 35, "rare": 20, "epic": 7, "mythic": 2},
    },
    "mythic": {
        "name": "Mythic Leviathan Rod",
        "emoji": "👑",
        "price": 450000,
        "max_durability": 125,
        "repair_cost": 130000,
        "desc": "Bebas sampah & fokus berburu ikan Rare–Mythic (5%).",
        "weights": {"trash": 0, "common": 18, "uncommon": 32, "rare": 30, "epic": 15, "mythic": 5},
    },
    "celestial": {
        "name": "Celestial Abyss Rod",
        "emoji": "🌌",
        "price": 1000000,
        "max_durability": 150,
        "repair_cost": 280000,
        "desc": "Joran laut dalam. Peluang Mythic lebih stabil (8%).",
        "weights": {"trash": 0, "common": 12, "uncommon": 28, "rare": 32, "epic": 20, "mythic": 8},
    },
    "quantum": {
        "name": "Quantum Aether Rod",
        "emoji": "🔱",
        "price": 2500000,
        "max_durability": 180,
        "repair_cost": 700000,
        "desc": "Joran teknologi Aether. Fokus Epic & Mythic tinggi (12%).",
        "weights": {"trash": 0, "common": 8, "uncommon": 22, "rare": 33, "epic": 25, "mythic": 12},
    },
    "sovereign": {
        "name": "Aether Sovereign Rod",
        "emoji": "💎",
        "price": 5000000,
        "max_durability": 220,
        "repair_cost": 1400000,
        "desc": "Joran takhta samudra! Membuka Legendary (1%) & rumor Divine 0.3%.",
        "weights": {"trash": 0, "common": 5, "uncommon": 18, "rare": 33, "epic": 28, "mythic": 16, "legendary": 1.0, "divine": 0.3},
    },
    "divine_rod": {
        "name": "Divine Astral Rod",
        "emoji": "🌟",
        "price": 12000000,
        "max_durability": 240,
        "repair_cost": 3200000,
        "desc": "Joran surgawi. Membuka Divine 1% & rumor ikan Secret 0.005%!",
        "weights": {"trash": 0, "common": 4, "uncommon": 15, "rare": 31, "epic": 30, "mythic": 20, "legendary": 1.5, "divine": 1.0, "secret": 0.005},
    },
    "transcendent_rod": {
        "name": "Transcendent Void Rod",
        "emoji": "🔮",
        "price": 30000000,
        "max_durability": 260,
        "repair_cost": 8000000,
        "desc": "Joran penembus dimensi. Transcendent 1% & Secret 0.012%!",
        "weights": {"trash": 0, "common": 3, "uncommon": 12, "rare": 29, "epic": 32, "mythic": 24, "legendary": 2.0, "divine": 1.5, "transcendent": 1.0, "secret": 0.012},
    },
    "primordial_rod": {
        "name": "Primordial Genesis Rod",
        "emoji": "☄️",
        "price": 75000000,
        "max_durability": 280,
        "repair_cost": 20000000,
        "desc": "Joran puncak penciptaan! Primordial 1% & Secret 0.025% (1/4000).",
        "weights": {"trash": 0, "common": 2, "uncommon": 10, "rare": 26, "epic": 34, "mythic": 28, "legendary": 2.5, "divine": 2.0, "transcendent": 1.5, "primordial": 1.0, "secret": 0.025},
    },
}
FISH_ROD_ORDER = [
    "basic", "carbon", "pro", "mythic", "celestial",
    "quantum", "sovereign", "divine_rod", "transcendent_rod", "primordial_rod",
]

FISH_RARITY_LABELS = {
    "trash": ("🪨 Sampah", 0x64748B),
    "common": ("🐟 Common", 0x22C55E),
    "uncommon": ("💠 Uncommon", 0x3B82F6),
    "rare": ("🔮 Rare", 0xA855F7),
    "epic": ("🔥 Epic", 0xF97316),
    "mythic": ("👑 MYTHIC", 0xFACC15),
    "legendary": ("🌠 LEGENDARY", 0xF43F5E),
    "divine": ("✨ DIVINE", 0x38BDF8),
    "transcendent": ("🌌 TRANSCENDENT", 0xC084FC),
    "primordial": ("☄️ PRIMORDIAL", 0xFB923C),
    "secret": ("❓ SECRET", 0xFFFFFF),
}

FISH_SPECIES = {
    # Trash
    "old_boot": {"name": "Sepatu Bot Lama", "emoji": "🥾", "rarity": "trash", "price": 120, "xp": 5},
    "rusty_can": {"name": "Kaleng Karatan", "emoji": "🥫", "rarity": "trash", "price": 150, "xp": 5},
    "seaweed": {"name": "Rumput Laut Neon", "emoji": "🌿", "rarity": "trash", "price": 200, "xp": 6},
    # Common (5)
    "cyber_catfish": {"name": "Lele Siber", "emoji": "🐟", "rarity": "common", "price": 350, "xp": 12},
    "silver_shrimp": {"name": "Udang Perak", "emoji": "🦐", "rarity": "common", "price": 420, "xp": 13},
    "neon_koi": {"name": "Koi Neon", "emoji": "🐠", "rarity": "common", "price": 500, "xp": 15},
    "pearl_clam": {"name": "Kerang Mutiara", "emoji": "🦪", "rarity": "common", "price": 600, "xp": 16},
    "crystal_crab": {"name": "Kepiting Kristal", "emoji": "🦀", "rarity": "common", "price": 700, "xp": 18},
    # Uncommon (5)
    "purple_puffer": {"name": "Buntal Ungu", "emoji": "🐡", "rarity": "uncommon", "price": 1200, "xp": 25},
    "electric_eel": {"name": "Belut Listrik", "emoji": "⚡", "rarity": "uncommon", "price": 1500, "xp": 28},
    "coral_seahorse": {"name": "Kuda Laut Koral", "emoji": "🐴", "rarity": "uncommon", "price": 1650, "xp": 29},
    "plasma_squid": {"name": "Cumi Plasma", "emoji": "🦑", "rarity": "uncommon", "price": 1800, "xp": 30},
    "blue_lobster": {"name": "Lobster Biru", "emoji": "🦞", "rarity": "uncommon", "price": 2100, "xp": 34},
    # Rare (12)
    "cyber_shark": {"name": "Hiu Siber", "emoji": "🦈", "rarity": "rare", "price": 4500, "xp": 55},
    "emerald_turtle": {"name": "Penyu Zamrud", "emoji": "🐢", "rarity": "rare", "price": 4900, "xp": 58},
    "prism_dolphin": {"name": "Lumba-lumba Prisma", "emoji": "🐬", "rarity": "rare", "price": 5200, "xp": 60},
    "thunder_ray": {"name": "Pari Halilintar", "emoji": "🐟", "rarity": "rare", "price": 5800, "xp": 65},
    "amethyst_octo": {"name": "Gurita Amethyst", "emoji": "🐙", "rarity": "rare", "price": 6500, "xp": 70},
    "neon_seahorse": {"name": "Kuda Laut Neon", "emoji": "🪸", "rarity": "rare", "price": 7500, "xp": 78},
    "sapphire_marlin": {"name": "Marlin Safir", "emoji": "🗡️", "rarity": "rare", "price": 8200, "xp": 84},
    "obsidian_barracuda": {"name": "Barracuda Obsidian", "emoji": "🔪", "rarity": "rare", "price": 8900, "xp": 88},
    "cobalt_manta": {"name": "Manta Kobalt", "emoji": "🪽", "rarity": "rare", "price": 9600, "xp": 92},
    "opal_nautilus": {"name": "Nautilus Opal", "emoji": "🐚", "rarity": "rare", "price": 10500, "xp": 98},
    "crimson_swordfish": {"name": "Ikan Todak Crimson", "emoji": "⚔️", "rarity": "rare", "price": 11400, "xp": 104},
    "aurora_jelly": {"name": "Ubur-ubur Aurora", "emoji": "🪼", "rarity": "rare", "price": 12500, "xp": 110},
    # Epic (12)
    "star_whale": {"name": "Paus Bintang", "emoji": "🐋", "rarity": "epic", "price": 15000, "xp": 120},
    "lava_angler": {"name": "Anglerfish Magma", "emoji": "🏮", "rarity": "epic", "price": 18500, "xp": 135},
    "frost_narwhal": {"name": "Narwhal Es", "emoji": "🦄", "rarity": "epic", "price": 21000, "xp": 145},
    "sea_dragon": {"name": "Naga Laut Mini", "emoji": "🐉", "rarity": "epic", "price": 25000, "xp": 160},
    "crimson_hydra": {"name": "Hydra Samudra", "emoji": "🐍", "rarity": "epic", "price": 28000, "xp": 175},
    "storm_kraken": {"name": "Kraken Badai", "emoji": "⛈️", "rarity": "epic", "price": 32000, "xp": 195},
    "void_ray": {"name": "Pari Void", "emoji": "🦇", "rarity": "epic", "price": 36000, "xp": 215},
    "phantom_shark": {"name": "Hiu Hantu", "emoji": "👻", "rarity": "epic", "price": 41000, "xp": 235},
    "prism_leviathan": {"name": "Leviathan Prisma", "emoji": "🌈", "rarity": "epic", "price": 46000, "xp": 255},
    "emerald_basilisk": {"name": "Basilisk Zamrud", "emoji": "🦎", "rarity": "epic", "price": 51000, "xp": 275},
    "solar_angler": {"name": "Anglerfish Surya", "emoji": "🌞", "rarity": "epic", "price": 57000, "xp": 295},
    "glacial_wyrm": {"name": "Wyrm Glasial", "emoji": "❄️", "rarity": "epic", "price": 64000, "xp": 320},
    # Mythic (5)
    "poseidon_crown": {"name": "Mahkota Poseidon", "emoji": "👑", "rarity": "mythic", "price": 75000, "xp": 350},
    "abyss_leviathan": {"name": "Leviathan Abyss", "emoji": "🌊", "rarity": "mythic", "price": 95000, "xp": 420},
    "void_pearl": {"name": "Mutiara Void", "emoji": "💎", "rarity": "mythic", "price": 120000, "xp": 500},
    "golden_kraken": {"name": "Kraken Emas", "emoji": "🐙", "rarity": "mythic", "price": 145000, "xp": 580},
    "celestial_phoenix_fish": {"name": "Koi Phoenix Kosmik", "emoji": "🔥", "rarity": "mythic", "price": 180000, "xp": 650},
    "eclipse_serpent": {"name": "Ular Laut Gerhana", "emoji": "🐍", "rarity": "mythic", "price": 220000, "xp": 780},
    # Legendary (6)
    "aether_god_whale": {"name": "Paus Dewa Aether", "emoji": "🐳", "rarity": "legendary", "price": 500000, "xp": 1200},
    "neptune_serpent": {"name": "Ular Laut Neptunus", "emoji": "🐍", "rarity": "legendary", "price": 625000, "xp": 1400},
    "chronos_dragon": {"name": "Naga Waktu Chronos", "emoji": "🐲", "rarity": "legendary", "price": 750000, "xp": 1600},
    "eclipse_megalodon": {"name": "Megalodon Gerhana", "emoji": "🦈", "rarity": "legendary", "price": 850000, "xp": 1800},
    "eternal_world_koi": {"name": "Koi Abadi Semesta", "emoji": "✨", "rarity": "legendary", "price": 1000000, "xp": 2000},
    "aether_core_phoenix": {"name": "Phoenix Inti Aether", "emoji": "🦅", "rarity": "legendary", "price": 1250000, "xp": 2500},
    # Divine (6 - Tier 1 di atas Legendary)
    "seraphim_ray": {"name": "Pari Seraphim", "emoji": "✨", "rarity": "divine", "price": 1800000, "xp": 3200},
    "aurelia_jelly": {"name": "Ubur-ubur Aurelia", "emoji": "🪼", "rarity": "divine", "price": 2100000, "xp": 3500},
    "valkyrie_marlin": {"name": "Marlin Valkyrie", "emoji": "⚔️", "rarity": "divine", "price": 2450000, "xp": 3800},
    "solaris_turtle": {"name": "Penyu Solaris", "emoji": "☀️", "rarity": "divine", "price": 2800000, "xp": 4200},
    "zephyr_koi": {"name": "Koi Zephyr Surga", "emoji": "🕊️", "rarity": "divine", "price": 3150000, "xp": 4600},
    "archangel_whale": {"name": "Paus Malaikat", "emoji": "🪽", "rarity": "divine", "price": 3500000, "xp": 5000},
    # Transcendent (6 - Tier 2 di atas Legendary)
    "nebula_leviathan": {"name": "Leviathan Nebula", "emoji": "🌌", "rarity": "transcendent", "price": 4200000, "xp": 6000},
    "pulsar_shark": {"name": "Hiu Pulsar", "emoji": "💫", "rarity": "transcendent", "price": 4900000, "xp": 6500},
    "astral_hydra": {"name": "Hydra Astral", "emoji": "🔮", "rarity": "transcendent", "price": 5600000, "xp": 7200},
    "quasar_kraken": {"name": "Kraken Quasar", "emoji": "🌀", "rarity": "transcendent", "price": 6400000, "xp": 8000},
    "infinity_serpent": {"name": "Ular Infinity", "emoji": "♾️", "rarity": "transcendent", "price": 7200000, "xp": 8800},
    "galaxy_phoenix_koi": {"name": "Koi Galaksi Abadi", "emoji": "🌠", "rarity": "transcendent", "price": 8000000, "xp": 9500},
    # Primordial (6 - Tier 3 di atas Legendary)
    "genesis_megalodon": {"name": "Megalodon Genesis", "emoji": "☄️", "rarity": "primordial", "price": 10000000, "xp": 12000},
    "chaos_behemoth": {"name": "Behemoth Kekacauan", "emoji": "🌋", "rarity": "primordial", "price": 11500000, "xp": 13500},
    "titan_world_turtle": {"name": "Penyu Titan Dunia", "emoji": "🌍", "rarity": "primordial", "price": 13000000, "xp": 15000},
    "eternity_dragon": {"name": "Naga Keabadian", "emoji": "🐉", "rarity": "primordial", "price": 14500000, "xp": 17000},
    "omega_leviathan": {"name": "Leviathan Omega", "emoji": "⚡", "rarity": "primordial", "price": 16000000, "xp": 19000},
    "origin_aether_god": {"name": "Dewa Asal Aether", "emoji": "👑", "rarity": "primordial", "price": 18000000, "xp": 22000},
    # Secret (6 - Ultra Rare, max 50.000.000 AETH)
    "glitch_phantom_koi": {"name": "Koi Glitch Anomali", "emoji": "❓", "rarity": "secret", "price": 30000000, "xp": 35000},
    "null_leviathan": {"name": "Leviathan Null", "emoji": "🌀", "rarity": "secret", "price": 34000000, "xp": 40000},
    "eclipse_void_monarch": {"name": "Raja Void Gerhana", "emoji": "🕳️", "rarity": "secret", "price": 40000000, "xp": 45000},
    "singularity_phoenix": {"name": "Phoenix Singularitas", "emoji": "♾️", "rarity": "secret", "price": 42000000, "xp": 50000},
    "paradox_eternal_koi": {"name": "Koi Paradoks Abadi", "emoji": "🎭", "rarity": "secret", "price": 48000000, "xp": 56000},
    "zero_aether_sovereign": {"name": "Ikan Nol: Penguasa Aether", "emoji": "💠", "rarity": "secret", "price": 50000000, "xp": 60000},
}

def ensure_stock_market_seeded(db=None):
    now_iso = now_utc().isoformat()
    def _seed(conn):
        for sym, meta in STOCK_DEFS.items():
            bp = int(meta["base_price"])
            conn.execute(
                """INSERT OR IGNORE INTO stock_market
                (symbol, name, sector, base_price, current_price, prev_price, last_alert_price, last_alert_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)""",
                (sym, meta["name"], meta["sector"], bp, bp, bp, bp, now_iso)
            )
    if db is not None:
        _seed(db)
    else:
        with get_db_immediate() as _db:
            _seed(_db)


def update_stock_market_prices(force: bool = False) -> list[dict]:
    """Hitung harga saham dinamis berdasarkan aktivitas riil server (bukan acak murni) dan kembalikan alert FOMO."""
    now = now_utc()
    now_iso = now.isoformat()
    cutoff_60m = (now - timedelta(minutes=60)).isoformat()
    alerts = []

    with get_db_immediate() as db:
        ensure_stock_market_seeded(db)
        rows = db.execute("SELECT * FROM stock_market").fetchall()
        if not rows:
            return []

        if not force:
            latest_upd = max(datetime.fromisoformat(r["updated_at"]) for r in rows)
            if (now - latest_upd) < (timedelta(minutes=STOCK_UPDATE_INTERVAL_MINUTES) - timedelta(seconds=30)):
                return []

        # Hitung metrik aktivitas riil dalam 60 menit terakhir
        tx_row = db.execute(
            """SELECT COUNT(*) AS cnt, COALESCE(SUM(ABS(amount)), 0) AS vol
            FROM economy_transactions WHERE created_at >= ?""",
            (cutoff_60m,)
        ).fetchone()
        tx_cnt = int(tx_row["cnt"] or 0)
        tx_vol = int(tx_row["vol"] or 0)

        voice_now = int(db.execute("SELECT COUNT(*) FROM active_voice").fetchone()[0] or 0)
        voice_logs_cnt = int(db.execute(
            "SELECT COUNT(*) FROM voice_logs WHERE left_at >= ?", (cutoff_60m,)
        ).fetchone()[0] or 0)

        games_row = db.execute(
            """SELECT COUNT(*) AS cnt, COALESCE(SUM(ABS(amount)), 0) AS vol
            FROM economy_transactions
            WHERE created_at >= ? AND tx_type IN ('game_win', 'game_loss', 'spin')""",
            (cutoff_60m,)
        ).fetchone()
        games_cnt = int(games_row["cnt"] or 0)
        games_vol = int(games_row["vol"] or 0)

        couple_cnt = int(db.execute(
            """SELECT COUNT(*) FROM economy_transactions
            WHERE created_at >= ? AND tx_type IN ('couple_date', 'couple_deposit', 'couple_anniversary', 'ring_purchase', 'ring_upgrade')""",
            (cutoff_60m,)
        ).fetchone()[0] or 0)
        couple_bank_tot = int(db.execute("SELECT COALESCE(SUM(balance), 0) FROM couple_banks").fetchone()[0] or 0)

        # Tekanan beli investor saat ini
        share_rows = db.execute("SELECT symbol, COALESCE(SUM(shares), 0) AS tot FROM stock_portfolios GROUP BY symbol").fetchall()
        shares_by_sym = {r["symbol"]: int(r["tot"] or 0) for r in share_rows}

        for r in rows:
            sym = r["symbol"]
            base_p = int(r["base_price"])
            cur_p = int(r["current_price"])
            held = shares_by_sym.get(sym, 0)
            # Tekanan beli lebih terasa agar akumulasi saham ikut mengerek harga
            demand_boost = min(0.85, held / 120.0)

            if sym == "AETH":
                score = min(2.2, (tx_cnt / 15.0) * 0.65 + (tx_vol / 60000.0) * 0.50 + (voice_now / 5.0) * 0.40 + demand_boost)
            elif sym == "VOX":
                score = min(2.2, (voice_now / 3.0) * 0.75 + (voice_logs_cnt / 6.0) * 0.55 + demand_boost)
            elif sym == "CHAOS":
                score = min(2.2, (games_cnt / 10.0) * 0.70 + (games_vol / 40000.0) * 0.55 + demand_boost)
            else:  # LOVE
                score = min(2.2, (couple_cnt / 3.0) * 0.65 + (couple_bank_tot / 150000.0) * 0.50 + demand_boost)

            # Target price lebih luas: sepi -> 0.90x base; ramai -> hingga ~5.7x base (tidak macet di 1k-2k)
            target_mult = 0.90 + score * 2.20
            target_p = int(base_p * target_mult)

            # Trend Regime (Bullish / Bearish / Sideways) selama 20-45 menit
            trend_bias = float(r["trend_bias"] or 0.0) if "trend_bias" in r.keys() else 0.0
            trend_until_raw = r["trend_until"] if "trend_until" in r.keys() else None
            need_new_trend = True
            if trend_until_raw:
                try:
                    if now < datetime.fromisoformat(trend_until_raw):
                        need_new_trend = False
                except ValueError:
                    need_new_trend = True
            event_shock = 0.0
            if need_new_trend:
                # Peluang Bull lebih tinggi agar pasar sehat dan punya tren naik yang nyata
                bull_w = 52 + int(min(28, score * 14))
                bear_w = 28 - int(min(12, score * 6))
                side_w = 20
                regime = SECURE_RNG.choices(["bull", "bear", "side"], weights=[bull_w, bear_w, side_w], k=1)[0]
                if regime == "bull":
                    trend_bias = round(SECURE_RNG.uniform(0.025, 0.065), 4)
                    if SECURE_RNG.random() < 0.25:
                        event_shock = SECURE_RNG.uniform(0.08, 0.22)  # Rally / breakout event
                elif regime == "bear":
                    trend_bias = round(SECURE_RNG.uniform(-0.045, -0.015), 4)
                    if SECURE_RNG.random() < 0.15:
                        event_shock = -SECURE_RNG.uniform(0.06, 0.14)  # Koreksi singkat
                else:
                    trend_bias = round(SECURE_RNG.uniform(-0.008, 0.012), 4)
                trend_until_raw = (now + timedelta(minutes=SECURE_RNG.randint(20, 45))).isoformat()

            # Volatility Random Walk + Trend Bias + Tarikan Lembut ke Target (tidak menekan breakout)
            vol = float(STOCK_DEFS.get(sym, {}).get("volatility", 0.055))
            walk_pct = SECURE_RNG.uniform(-vol * 0.85, vol * 1.15)
            activity_pull = max(-0.045, min(0.055, ((target_p - cur_p) / max(1, cur_p)) * 0.10))
            change_pct = max(-0.18, min(0.30, walk_pct + trend_bias + activity_pull + event_shock))

            min_floor = max(250, int(base_p * 0.45))
            max_cap = int(base_p * 12.0)  # batas sehat agar harga tetap realistis namun bisa naik jauh
            new_p = max(min_floor, min(max_cap, int(round(cur_p * (1.0 + change_pct)))))

            last_alert_p = int(r["last_alert_price"] or cur_p)
            pct_from_alert = ((new_p - last_alert_p) / max(1, last_alert_p)) * 100.0
            can_alert = True
            if r["last_alert_at"]:
                last_at = datetime.fromisoformat(r["last_alert_at"])
                if (now - last_at) < timedelta(hours=STOCK_ALERT_COOLDOWN_HOURS):
                    can_alert = False

            new_alert_p = last_alert_p
            new_alert_at = r["last_alert_at"]
            if can_alert and (abs(pct_from_alert) >= STOCK_ALERT_THRESHOLD_PCT or abs(event_shock) >= 0.08):
                new_alert_p = new_p
                new_alert_at = now_iso
                alerts.append({
                    "symbol": sym,
                    "name": r["name"],
                    "sector": r["sector"],
                    "old_price": last_alert_p,
                    "new_price": new_p,
                    "pct": pct_from_alert,
                    "tx_cnt": tx_cnt,
                    "voice_now": voice_now,
                })

            db.execute(
                """UPDATE stock_market
                SET prev_price = ?, current_price = ?, last_alert_price = ?, last_alert_at = ?,
                    trend_bias = ?, trend_until = ?, updated_at = ?
                WHERE symbol = ?""",
                (cur_p, new_p, new_alert_p, new_alert_at, trend_bias, trend_until_raw, now_iso, sym)
            )
            db.execute(
                "INSERT INTO stock_history (symbol, price, activity_score, recorded_at) VALUES (?, ?, ?, ?)",
                (sym, new_p, round(score, 3), now_iso)
            )
    return alerts


ACHIEVEMENT_DEFS = {
    "first_million": {
        "name": "AETH Millionaire",
        "emoji": "💎",
        "desc": "Total kekayaan (Wallet + Bank) mencapai 1.000.000 AETH",
        "reward": 25000,
    },
    "wolf_of_aeth": {
        "name": "Wolf of AETH",
        "emoji": "📈",
        "desc": "Nilai portofolio saham mencapai 100.000+ AETH",
        "reward": 15000,
    },
    "mythic_angler": {
        "name": "Mythic Angler",
        "emoji": "👑",
        "desc": "Mencapai Fishing Skill Level 5+",
        "reward": 20000,
    },
    "master_collector": {
        "name": "Master Angler",
        "emoji": "🐟",
        "desc": "Menangkap total 50+ ikan",
        "reward": 10000,
    },
    "voice_legend": {
        "name": "Voice Legend",
        "emoji": "🎧",
        "desc": "Mencapai Level 25+ di server",
        "reward": 20000,
    },
    "couple_goals": {
        "name": "Couple Goals",
        "emoji": "💍",
        "desc": "Menikah dengan saldo Bank Couple 100.000+ AETH",
        "reward": 15000,
    },
}

CONTRACT_DEFS = {
    "fish_catches": {
        "name": "Pemancing Andal",
        "emoji": "🎣",
        "desc": "Tangkap 10 ikan minggu ini (!fish)",
        "target": 10,
        "reward": 12000,
    },
    "stock_trades": {
        "name": "Trader Aktif",
        "emoji": "📈",
        "desc": "Lakukan 4 transaksi beli/jual saham minggu ini (!trade)",
        "target": 4,
        "reward": 15000,
    },
    "mini_games": {
        "name": "Raja Mini Games",
        "emoji": "🎰",
        "desc": "Menang 5 kali di mini games minggu ini",
        "target": 5,
        "reward": 18000,
    },
    "couple_or_work": {
        "name": "Pekerja Keras",
        "emoji": "💼",
        "desc": "Selesaikan !work sebanyak 8 kali minggu ini",
        "target": 8,
        "reward": 12000,
    },
}


def get_current_week_key() -> str:
    now_wib = now_utc().astimezone(JAKARTA)
    iso = now_wib.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def increment_weekly_contract(user_id: int, contract_key: str, amount: int = 1, db=None):
    if contract_key not in CONTRACT_DEFS or amount <= 0:
        return
    uid = str(user_id)
    wk = get_current_week_key()
    now_iso = now_utc().isoformat()
    def _run(conn):
        conn.execute(
            """INSERT INTO user_contracts (user_id, week_key, contract_key, progress, claimed, updated_at)
            VALUES (?, ?, ?, ?, 0, ?)
            ON CONFLICT(user_id, week_key, contract_key) DO UPDATE SET
                progress = progress + excluded.progress,
                updated_at = excluded.updated_at""",
            (uid, wk, contract_key, int(amount), now_iso)
        )
    if db is not None:
        _run(db)
    else:
        with get_db_immediate() as _db:
            _run(_db)


def sync_user_achievements(user_id: int, guild_id: int = None) -> list[dict]:
    """Cek & buka achievement baru untuk user serta berikan reward AETH Cash."""
    uid = str(user_id)
    now_iso = now_utc().isoformat()
    newly_unlocked = []

    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, now_iso)
        existing = {
            r["badge_key"]
            for r in db.execute("SELECT badge_key FROM user_achievements WHERE user_id = ?", (uid,)).fetchall()
        }

        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        total_cash = int(acc["wallet"]) + int(acc["bank"])

        port_val_row = db.execute(
            """SELECT COALESCE(SUM(p.shares * m.current_price), 0) AS val
            FROM stock_portfolios p
            JOIN stock_market m ON p.symbol = m.symbol
            WHERE p.user_id = ? AND p.shares > 0""",
            (uid,)
        ).fetchone()
        port_val = int(port_val_row["val"] or 0)

        fish_row = db.execute("SELECT skill_level, total_caught FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
        fish_lvl = int(fish_row["skill_level"]) if fish_row else 1
        fish_tot = int(fish_row["total_caught"]) if fish_row else 0

        mrow = db.execute(
            "SELECT level, voice_seconds FROM members WHERE user_id = ?",
            (uid,)
        ).fetchone()
        if mrow:
            lvl_col = int(mrow["level"]) if mrow["level"] is not None else 1
            lvl_calc = calculate_level(int(mrow["voice_seconds"] or 0))
            voice_lvl = max(lvl_col, lvl_calc)
        else:
            voice_lvl = 1

        mar_row = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
        couple_bal = 0
        if mar_row:
            p1, p2 = sorted([uid, str(mar_row["partner_id"])])
            cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (f"{p1}:{p2}",)).fetchone()
            couple_bal = int(cb["balance"]) if cb else 0

        checks = {
            "first_million": total_cash >= 1_000_000,
            "wolf_of_aeth": port_val >= 100_000,
            "mythic_angler": fish_lvl >= 5,
            "master_collector": fish_tot >= 50,
            "voice_legend": voice_lvl >= 25,
            "couple_goals": bool(mar_row and couple_bal >= 100_000),
        }

        for b_key, ok in checks.items():
            if ok and b_key not in existing:
                meta = ACHIEVEMENT_DEFS[b_key]
                rew = int(meta["reward"])
                db.execute(
                    "INSERT INTO user_achievements (user_id, badge_key, unlocked_at) VALUES (?, ?, ?)",
                    (uid, b_key, now_iso)
                )
                db.execute(
                    "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                    (rew, now_iso, uid)
                )
                new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "achievement", rew,
                    int(new_acc["wallet"]), int(new_acc["bank"]),
                    f"Achievement: {meta['name']}",
                    guild_id=str(guild_id) if guild_id else None, timestamp=now_iso
                )
                newly_unlocked.append({"key": b_key, **meta})

    return newly_unlocked


def claim_daily_stock_dividend(user_id: int, guild_id: int = None) -> tuple[bool, int, str]:
    """Klaim dividen saham harian 1.5% dari total nilai portofolio (min 500, maks 50.000)."""
    uid = str(user_id)
    today_str = now_utc().astimezone(JAKARTA).strftime("%Y-%m-%d")
    now_iso = now_utc().isoformat()

    with get_db_immediate() as db:
        ensure_stock_market_seeded(db)
        _ensure_econ_account_tx(db, uid, now_iso)
        port_row = db.execute(
            """SELECT COALESCE(SUM(p.shares * m.current_price), 0) AS val
            FROM stock_portfolios p
            JOIN stock_market m ON p.symbol = m.symbol
            WHERE p.user_id = ? AND p.shares > 0""",
            (uid,)
        ).fetchone()
        port_val = int(port_row["val"] or 0)
        if port_val < 1000:
            return False, 0, "Nilai portofolio minimal **1.000 AETH** untuk menerima dividen harian."

        log_row = db.execute("SELECT last_paid_date FROM stock_dividend_logs WHERE user_id = ?", (uid,)).fetchone()
        if log_row and log_row["last_paid_date"] == today_str:
            return False, 0, "Dividen saham hari ini sudah diklaim. Kembali lagi besok!"

        div_amt = max(500, min(50000, int(round(port_val * 0.015))))
        db.execute(
            "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
            (div_amt, now_iso, uid)
        )
        db.execute(
            """INSERT INTO stock_dividend_logs (user_id, last_paid_date, last_amount, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                last_paid_date = excluded.last_paid_date,
                last_amount = excluded.last_amount,
                updated_at = excluded.updated_at""",
            (uid, today_str, div_amt, now_iso)
        )
        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        _log_econ_tx(
            db, uid, "stock_dividend", div_amt,
            int(acc["wallet"]), int(acc["bank"]),
            f"Dividen Saham Harian 1.5% (Portofolio {port_val})",
            guild_id=str(guild_id) if guild_id else None, timestamp=now_iso
        )
    return True, div_amt, f"Dividen harian **+{format_cash(div_amt)}** (1.5% dari portofolio **{format_cash(port_val)}**) masuk ke Wallet!"


def get_user_bio(user_id: int) -> str:
    with get_db() as db:
        row = db.execute("SELECT bio FROM member_bios WHERE user_id = ?", (str(user_id),)).fetchone()
    return str(row["bio"]) if row and row["bio"] else ""


def set_user_bio(user_id: int, bio: str):
    uid = str(user_id)
    now_iso = now_utc().isoformat()
    clean = " ".join((bio or "").split()).strip()[:80]
    with get_db_immediate() as db:
        if not clean:
            db.execute("DELETE FROM member_bios WHERE user_id = ?", (uid,))
        else:
            db.execute(
                """INSERT INTO member_bios (user_id, bio, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET bio = excluded.bio, updated_at = excluded.updated_at""",
                (uid, clean, now_iso)
            )


def get_user_fish_bag_summary(user_id: int, db=None) -> tuple[list[dict], int, int]:
    uid = str(user_id)
    def _q(conn):
        return conn.execute(
            "SELECT fish_key, qty FROM fish_inventory WHERE user_id = ? AND qty > 0",
            (uid,)
        ).fetchall()
    rows = _q(db) if db is not None else None
    if rows is None:
        with get_db() as _db:
            rows = _q(_db)
    items = []
    total_qty = 0
    total_val = 0
    for r in rows:
        fk = r["fish_key"]
        q = int(r["qty"] or 0)
        sp = FISH_SPECIES.get(fk)
        if not sp or q <= 0:
            continue
        val = q * int(sp["price"])
        total_qty += q
        total_val += val
        items.append({"key": fk, "qty": q, "val": val, **sp})
    items.sort(key=lambda x: x["price"], reverse=True)
    return items, total_qty, total_val


FISH_SHOP_ITEMS = {
    "bait_neon": {
        "name": "Umpan Neon (15x Lempar)",
        "emoji": "🪱",
        "price": 25000,
        "uses": 15,
        "type": "bait",
        "desc": "Kurangi sampah 75%, tekan zonk, & naikkan Uncommon/Rare (+40%).",
    },
    "fish_xp_boost": {
        "name": "Fish XP Booster 2x (1 Jam)",
        "emoji": "✨",
        "price": 35000,
        "hours": 1,
        "type": "xp",
        "desc": "Gandakan (2x) semua Fishing Skill XP dari !fish selama 1 jam.",
    },
    "fish_sell_license": {
        "name": "Lisensi Kolektor +15% (1 Jam)",
        "emoji": "📜",
        "price": 45000,
        "hours": 1,
        "type": "sell",
        "desc": "Bebas pajak pasar 10% + bonus +15% harga jual di Fish Market (1 jam).",
    },
    "fish_quota_ticket": {
        "name": "Tiket Mancing Extra (+50x)",
        "emoji": "🎫",
        "price": 250000,
        "casts": 50,
        "type": "quota",
        "desc": "Tambah +50x kuota mancing harian hari ini (batas normal 100x/hari).",
    },
    "bait_mythic": {
        "name": "Umpan Mythic (10x Lempar)",
        "emoji": "🌟",
        "price": 60000,
        "uses": 10,
        "type": "bait",
        "desc": "Tekan zonk, dongkrak Rare (+50%), Epic (+85%) & Mythic (+175%)!",
    },
}


def get_user_fish_buffs(user_id: int, db=None) -> dict:
    uid = str(user_id)
    now = now_utc()
    def _q(conn):
        return conn.execute("SELECT * FROM fish_shop_buffs WHERE user_id = ?", (uid,)).fetchone()
    row = _q(db) if db is not None else None
    if row is None and db is None:
        with get_db() as _db:
            row = _q(_db)

    bait_key = None
    bait_uses = 0
    xp_active = False
    xp_until = None
    sell_active = False
    sell_until = None

    if row:
        if row["bait_key"] in ("bait_neon", "bait_mythic") and int(row["bait_uses"] or 0) > 0:
            bait_key = row["bait_key"]
            bait_uses = int(row["bait_uses"] or 0)
        if row["xp_boost_until"]:
            try:
                dt = datetime.fromisoformat(row["xp_boost_until"])
                if dt > now:
                    xp_active = True
                    xp_until = dt
            except Exception:
                pass
        if row["sell_bonus_until"]:
            try:
                dt = datetime.fromisoformat(row["sell_bonus_until"])
                if dt > now:
                    sell_active = True
                    sell_until = dt
            except Exception:
                pass

    return {
        "bait_key": bait_key,
        "bait_uses": bait_uses,
        "xp_boost_active": xp_active,
        "xp_boost_until": xp_until,
        "sell_bonus_active": sell_active,
        "sell_bonus_until": sell_until,
    }


def buy_fish_shop_item(user_id: int, item_key: str, guild_id: int = None) -> tuple[bool, str]:
    meta = FISH_SHOP_ITEMS.get(item_key)
    if not meta:
        return False, "Item Fish Market tidak ditemukan."
    uid = str(user_id)
    gid = str(guild_id) if guild_id else None
    price = int(meta["price"])
    now = now_utc()
    now_iso = now.isoformat()

    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, now_iso)
        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        wallet = int(acc["wallet"])
        if wallet < price:
            return False, f"Saldo Wallet tidak cukup! Butuh **{format_cash(price)}** (Wallet: **{format_cash(wallet)}**)."

        db.execute("INSERT OR IGNORE INTO fish_shop_buffs (user_id, updated_at) VALUES (?, ?)", (uid, now_iso))
        cur = db.execute("SELECT * FROM fish_shop_buffs WHERE user_id = ?", (uid,)).fetchone()

        if meta["type"] == "bait":
            add_uses = int(meta["uses"])
            cur_uses = int(cur["bait_uses"] or 0) if cur and cur["bait_key"] == item_key else 0
            new_uses = cur_uses + add_uses
            db.execute(
                "UPDATE fish_shop_buffs SET bait_key = ?, bait_uses = ?, updated_at = ? WHERE user_id = ?",
                (item_key, new_uses, now_iso, uid)
            )
            detail = f"{meta['emoji']} **{meta['name']}** aktif! Total sisa umpan: **{new_uses}x lempar**."
        elif meta["type"] == "quota":
            add_casts = int(meta.get("casts", 50))
            today_jkt = now.astimezone(JAKARTA).date().isoformat()
            db.execute("INSERT OR IGNORE INTO fish_profiles (user_id, updated_at) VALUES (?, ?)", (uid, now_iso))
            _fp = db.execute("SELECT daily_casts, daily_date FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
            _cur_c = int(_fp["daily_casts"] or 0) if (_fp and _fp["daily_date"] == today_jkt) else 0
            if _cur_c <= 0:
                return False, f"Kuota mancing harianmu hari ini masih penuh (**0/{FISH_DAILY_CAST_LIMIT}x** terpakai). Tidak perlu beli tiket dulu!"
            _new_c = max(0, _cur_c - add_casts)
            db.execute(
                "UPDATE fish_profiles SET daily_casts = ?, daily_date = ?, updated_at = ? WHERE user_id = ?",
                (_new_c, today_jkt, now_iso, uid),
            )
            detail = f"{meta['emoji']} **Tiket Mancing Extra (+{add_casts}x)** aktif! Kuota terpakai hari ini: **{_new_c}/{FISH_DAILY_CAST_LIMIT}x**."
        elif meta["type"] == "xp":
            base_dt = now
            if cur and cur["xp_boost_until"]:
                try:
                    prev_dt = datetime.fromisoformat(cur["xp_boost_until"])
                    if prev_dt > now:
                        base_dt = prev_dt
                except Exception:
                    pass
            new_until = (base_dt + timedelta(hours=int(meta["hours"]))).isoformat()
            db.execute(
                "UPDATE fish_shop_buffs SET xp_boost_until = ?, updated_at = ? WHERE user_id = ?",
                (new_until, now_iso, uid)
            )
            detail = f"{meta['emoji']} **Fish XP Booster 2x** aktif (+{int(meta['hours'])} jam) hingga **{format_date(datetime.fromisoformat(new_until))}**!"
        else:
            base_dt = now
            if cur and cur["sell_bonus_until"]:
                try:
                    prev_dt = datetime.fromisoformat(cur["sell_bonus_until"])
                    if prev_dt > now:
                        base_dt = prev_dt
                except Exception:
                    pass
            new_until = (base_dt + timedelta(hours=int(meta["hours"]))).isoformat()
            db.execute(
                "UPDATE fish_shop_buffs SET sell_bonus_until = ?, updated_at = ? WHERE user_id = ?",
                (new_until, now_iso, uid)
            )
            detail = f"{meta['emoji']} **Lisensi Kolektor (+15% Harga Jual)** aktif (+{int(meta['hours'])} jam) hingga **{format_date(datetime.fromisoformat(new_until))}**!"

        db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (price, now_iso, uid))
        new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        _log_econ_tx(
            db, uid, "fish_shop_buy", -price,
            int(new_acc["wallet"]), int(new_acc["bank"]),
            f"Beli {meta['name']}", guild_id=gid, timestamp=now_iso
        )
    return True, f"{detail}\n💸 Biaya: **-{format_cash(price)}** │ 💳 Wallet: **{format_cash(int(new_acc['wallet']))}**"


class _ShopItemSelect(discord.ui.Select):
    def __init__(self, row: int = 0, selected: str | None = None):
        sorted_items = sorted(
            SHOP_ITEMS.items(),
            key=lambda kv: DEFAULT_SHOP_PRICES.get(kv[0], {}).get(1, 0),
        )
        options = [
            discord.SelectOption(
                label=f"{meta['name']} ({format_cash(DEFAULT_SHOP_PRICES.get(key, {}).get(1, 0))})"[:100],
                value=key,
                emoji=meta["emoji"],
                description=meta["description"][:80],
                default=(key == selected),
            )
            for key, meta in sorted_items
        ]
        super().__init__(placeholder="1️⃣ Pilih Item Booster / Eksklusif...", options=options, row=row)

    async def callback(self, interaction: discord.Interaction):
        item_key = self.values[0]
        self.view.selected_item = item_key
        self.view.selected_duration = 1
        meta = SHOP_ITEMS.get(item_key)
        if not meta:
            return await interaction.response.send_message("Item tidak ditemukan.", ephemeral=True)
        if meta.get("requires_input"):
            return await interaction.response.send_modal(ShopInputModal(interaction.user.id, interaction.guild.id, item_key, 1))
        embed = build_confirm_embed(interaction.guild, interaction.user, item_key, 1, None)
        view = ShopConfirmView(interaction.user.id, interaction.guild.id, item_key, 1, None)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        try:
            view.message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException):
            pass


class _ShopFishItemSelect(discord.ui.Select):
    def __init__(self, row: int = 0):
        sorted_fish_items = sorted(FISH_SHOP_ITEMS.items(), key=lambda kv: kv[1]["price"])
        options = [
            discord.SelectOption(
                label=f"{meta['name']} ({format_cash(meta['price'])})",
                value=k,
                emoji=meta["emoji"],
                description=meta["desc"][:95],
            )
            for k, meta in sorted_fish_items
        ]
        super().__init__(placeholder="🪱 Beli Umpan / Fish Booster / Lisensi...", options=options, row=row)

    async def callback(self, interaction: discord.Interaction):
        item_key = self.values[0]
        gid = interaction.guild.id if interaction.guild else None
        async with get_user_lock(interaction.user.id):
            ok, msg = buy_fish_shop_item(interaction.user.id, item_key, guild_id=gid)
        if not ok:
            return await interaction.response.send_message(msg, ephemeral=True)
        view: ShopCatalogView = self.view
        embed = build_shop_catalog_embed(interaction.guild, interaction.user, category=view.category)
        await interaction.response.edit_message(embed=embed, view=view)
        await interaction.followup.send(
            embed=make_econ_embed("🎣 PEMBELIAN FISH MARKET BERHASIL", msg, color=ECON_COLOR_ACCENT),
            ephemeral=True,
        )


async def disable_view_on_timeout(view: discord.ui.View):
    for child in view.children:
        child.disabled = True
    msg = getattr(view, "message", None)
    if msg is not None:
        try:
            await msg.edit(view=view)
        except (discord.NotFound, discord.HTTPException):
            pass


class _ShopRodConfirmView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, author_id: int, rod_key: str, can_buy: bool, catalog_view: "ShopCatalogView | None" = None):
        super().__init__(timeout=90)
        self.message: discord.Message | None = None
        self.author_id = author_id
        self.rod_key = rod_key
        self.catalog_view = catalog_view
        rod_info = FISH_RODS.get(rod_key, {})
        price_str = format_cash(int(rod_info.get("price", 0)))
        self.buy_btn = discord.ui.Button(
            label=f"Beli / Upgrade ({price_str})"[:80],
            style=discord.ButtonStyle.success,
            emoji="✅",
            disabled=(not can_buy),
            row=0,
        )
        self.buy_btn.callback = self._confirm_buy
        self.cancel_btn = discord.ui.Button(
            label="Tutup",
            style=discord.ButtonStyle.secondary,
            emoji="✖️",
            row=0,
        )
        self.cancel_btn.callback = self._cancel
        self.add_item(self.buy_btn)
        self.add_item(self.cancel_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Buka katalog joran Anda sendiri dengan mengetik `!shop`.",
                ephemeral=True,
            )
            return False
        return True

    async def _confirm_buy(self, interaction: discord.Interaction):
        rk = self.rod_key
        if rk not in FISH_RODS:
            return await interaction.response.edit_message(content="Joran tidak ditemukan.", embed=None, view=None)
        uid = str(interaction.user.id)
        gid = str(interaction.guild.id) if interaction.guild else None
        now_iso = now_utc().isoformat()
        rod_info = FISH_RODS[rk]
        price = int(rod_info["price"])

        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                prof = db.execute("SELECT rod_key FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
                cur_rk = prof["rod_key"] if (prof and prof["rod_key"] in FISH_RODS) else "basic"
                if FISH_ROD_ORDER.index(rk) <= FISH_ROD_ORDER.index(cur_rk):
                    self.buy_btn.disabled = True
                    return await interaction.response.edit_message(
                        content=f"⚠️ Kamu sudah memakai **{FISH_RODS[cur_rk]['name']}** (tier setara atau lebih tinggi).",
                        view=self,
                    )
                _ensure_econ_account_tx(db, uid, now_iso)
                acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                wallet = int(acc["wallet"])
                if wallet < price:
                    return await interaction.response.send_message(
                        f"💸 Saldo Wallet tidak cukup untuk **{rod_info['name']}**! Butuh **{format_cash(price)}** (Wallet: **{format_cash(wallet)}**).",
                        ephemeral=True,
                    )
                db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (price, now_iso, uid))
                if prof is None:
                    today_jkt = now_utc().astimezone(JAKARTA).date().isoformat()
                    db.execute(
                        """INSERT INTO fish_profiles (user_id, rod_key, skill_level, xp, total_caught, last_fish_at, durability, daily_casts, daily_date, updated_at)
                        VALUES (?, ?, 1, 0, 0, NULL, ?, 0, ?, ?)""",
                        (uid, rk, int(rod_info["max_durability"]), today_jkt, now_iso)
                    )
                else:
                    db.execute(
                        "UPDATE fish_profiles SET rod_key = ?, durability = ?, updated_at = ? WHERE user_id = ?",
                        (rk, int(rod_info["max_durability"]), now_iso, uid)
                    )
                new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "fish_rod_upgrade", -price,
                    int(new_acc["wallet"]), int(new_acc["bank"]),
                    f"Upgrade joran ke {rod_info['name']} (via Shop)",
                    guild_id=gid, timestamp=now_iso
                )

        self.buy_btn.disabled = True
        self.buy_btn.label = "Sudah Dibeli"
        done_embed = make_econ_embed(
            f"✅ UPGRADE BERHASIL — {rod_info['name'].upper()}",
            (
                f"Berhasil membeli {rod_info['emoji']} **{rod_info['name']}** seharga **-{format_cash(price)}**!\n"
                f"🔧 Ketahanan Joran: **{rod_info['max_durability']}/{rod_info['max_durability']}**\n"
                f"💳 Sisa Wallet: **{format_cash(int(new_acc['wallet']))}**"
            ),
            color=ECON_COLOR_ACCENT,
        )
        await interaction.response.edit_message(embed=done_embed, view=self)

    async def _cancel(self, interaction: discord.Interaction):
        await interaction.response.edit_message(content="Dibatalkan. Tidak ada saldo yang terpotong.", embed=None, attachments=[], view=None)


class _ShopFishRodSelect(discord.ui.Select):
    def __init__(self, row: int = 2, page: int | None = None):
        sorted_rods = sorted((rk for rk in FISH_ROD_ORDER if rk != "basic"), key=lambda rk: FISH_RODS[rk]["price"])
        if page == 0:
            display_rods = sorted_rods[:5]
            ph = "🎣 Pilih joran (1–5) untuk detail & beli..."
        elif page == 1:
            display_rods = sorted_rods[5:]
            ph = "✨ Pilih joran (6–9) untuk detail & beli..."
        else:
            display_rods = sorted_rods
            ph = "🎣 Pilih joran untuk lihat detail & cara beli..."
        options = [
            discord.SelectOption(
                label=f"{FISH_RODS[rk]['name']} ({format_cash(FISH_RODS[rk]['price'])})"[:100],
                value=rk,
                emoji=FISH_RODS[rk]["emoji"],
                description=f"Ketahanan Joran {FISH_RODS[rk]['max_durability']} • {FISH_RODS[rk]['desc']}"[:80],
            )
            for rk in display_rods
        ]
        super().__init__(
            placeholder=ph,
            min_values=1,
            max_values=1,
            options=options,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        rk = self.values[0]
        if rk not in FISH_RODS:
            return await interaction.response.send_message("Joran tidak ditemukan.", ephemeral=True)
        uid = str(interaction.user.id)
        rod_info = FISH_RODS[rk]
        price = int(rod_info["price"])
        tier_idx = FISH_ROD_ORDER.index(rk)

        with get_db() as db:
            prof = db.execute("SELECT rod_key FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
            cur_rk = prof["rod_key"] if (prof and prof["rod_key"] in FISH_RODS) else "basic"
            acc = db.execute("SELECT wallet FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            wallet = int(acc["wallet"]) if acc else 0

        cur_idx = FISH_ROD_ORDER.index(cur_rk)
        already_owned = tier_idx <= cur_idx
        enough_wallet = wallet >= price
        can_buy = (not already_owned) and enough_wallet

        if already_owned:
            status_line = f"✅ **Sudah setara / dimiliki** (Joran saat ini: **{FISH_RODS[cur_rk]['name']}**)"
        elif enough_wallet:
            status_line = f"🟢 **Siap dibeli!** (Wallet kamu: **{format_cash(wallet)}**)"
        else:
            status_line = f"💸 **Wallet kurang** (Wallet: **{format_cash(wallet)}** / Butuh: **{format_cash(price)}**)"

        embed = make_econ_embed(
            f"{rod_info['emoji']} {rod_info['name'].upper()}",
            (
                f"**Kode:** `{rk}` • **Tier:** `{tier_idx}/{len(FISH_ROD_ORDER) - 1}`\n"
                f"**Harga:** **{format_cash(price)}** *(Wallet)*\n"
                f"**Ketahanan Joran Maks:** **{rod_info['max_durability']} tarikan**\n"
                f"**Efek / Deskripsi:** {rod_info['desc']}\n\n"
                f"**Status:** {status_line}\n"
                f"Klik tombol **Beli / Upgrade** di bawah jika yakin ingin membeli."
            ),
            color=ECON_COLOR_GOLD,
        )
        await interaction.response.defer(ephemeral=True)
        confirm_view = _ShopRodConfirmView(interaction.user.id, rk, can_buy=can_buy, catalog_view=self.view)
        rod_buf = await asyncio.to_thread(generate_single_rod_png, rk, cur_rk)
        if rod_buf is not None:
            rfile = discord.File(rod_buf, filename="rod_detail.png")
            embed.set_image(url="attachment://rod_detail.png")
            await interaction.followup.send(embed=embed, file=rfile, view=confirm_view, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, view=confirm_view, ephemeral=True)


class _ShopSellFishButton(discord.ui.Button):
    def __init__(self, label_text: str = "Jual Semua Ikan", row: int = 1, common_only: bool = False):
        super().__init__(
            label=label_text[:80],
            style=discord.ButtonStyle.secondary if common_only else discord.ButtonStyle.success,
            emoji="🧹" if common_only else "💰",
            row=row,
        )
        self.common_only = common_only

    async def callback(self, interaction: discord.Interaction):
        now_iso = now_utc().isoformat()
        uid = str(interaction.user.id)
        gid = str(interaction.guild.id) if interaction.guild else None
        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                items, _, _ = get_user_fish_bag_summary(interaction.user.id, db=db)
                if self.common_only:
                    target_items = [it for it in items if it["rarity"] in ("trash", "common")]
                else:
                    target_items = items
                total_qty = sum(int(it["qty"]) for it in target_items)
                base_val = sum(int(it["val"]) for it in target_items)
                if total_qty <= 0 or base_val <= 0:
                    msg = (
                        "🧹 Tidak ada ikan **Trash / Common** di tasmu."
                        if self.common_only
                        else "🎣 Tas ikan kamu kosong! Ketik `!fish` dulu untuk memancing."
                    )
                    return await interaction.response.send_message(msg, ephemeral=True)

                buffs = get_user_fish_buffs(interaction.user.id, db=db)
                if buffs["sell_bonus_active"]:
                    tax_val = 0
                    bonus_val = int(round(base_val * 0.15))
                    total_val = base_val + bonus_val
                else:
                    tax_val = int(round(base_val * FISH_SELL_TAX_RATE))
                    bonus_val = 0
                    total_val = max(1, base_val - tax_val)

                _ensure_econ_account_tx(db, uid, now_iso)
                if self.common_only:
                    for it in target_items:
                        db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, it["key"]))
                else:
                    db.execute("DELETE FROM fish_inventory WHERE user_id = ?", (uid,))

                db.execute(
                    "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                    (total_val, now_iso, uid)
                )
                acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "fish_sell", total_val,
                    int(acc["wallet"]), int(acc["bank"]),
                    f"Jual {total_qty} hasil pancing ke Shop" + (" (Trash/Common)" if self.common_only else ""),
                    guild_id=gid, timestamp=now_iso
                )

        if bonus_val > 0:
            bonus_note = f" *(Bebas Pajak + Bonus Lisensi +15%: +{format_cash(bonus_val)})*"
        elif tax_val > 0:
            bonus_note = f" *(Pajak Pasar -10%: -{format_cash(tax_val)})*"
        else:
            bonus_note = ""
        view: ShopCatalogView = self.view
        embed = build_shop_catalog_embed(interaction.guild, interaction.user, category=view.category)
        await interaction.response.edit_message(embed=embed, view=view)
        await interaction.followup.send(
            embed=make_econ_embed(
                "🎣 HASIL PANCING TERJUAL KE SHOP!",
                f"**{total_qty} item** hasil tangkapan terjual seharga **+{format_cash(total_val)}**{bonus_note}!\n💳 Wallet sekarang: **{format_cash(int(acc['wallet']))}**",
                color=ECON_COLOR_ACCENT,
            ),
            ephemeral=True,
        )


class _ShopBuyButton(discord.ui.Button):
    def __init__(self, row: int = 3):
        super().__init__(label="Beli / Perpanjang Item", style=discord.ButtonStyle.primary, emoji="🛒", row=row)

    async def callback(self, interaction: discord.Interaction):
        view: ShopCatalogView = self.view
        if not view.selected_item or view.selected_item not in SHOP_ITEMS:
            return await interaction.response.send_message(
                "🛍️ Shop server sedang kosong, belum ada item yang bisa dibeli.",
                ephemeral=True
            )
        if not is_shop_item_enabled(view.guild_id, view.selected_item):
            return await interaction.response.send_message(
                f"⚠️ Item **{SHOP_ITEMS[view.selected_item]['name']}** sedang dinonaktifkan oleh Admin.",
                ephemeral=True
            )
        if not SHOP_ITEMS[view.selected_item].get("requires_input", True):
            confirm_embed = build_confirm_embed(
                interaction.guild, interaction.user, view.selected_item, view.selected_duration, None
            )
            confirm_view = ShopConfirmView(
                view.author_id, view.guild_id, view.selected_item, view.selected_duration, None
            )
            await interaction.response.send_message(embed=confirm_embed, view=confirm_view, ephemeral=True)
            try:
                confirm_view.message = await interaction.original_response()
            except (discord.NotFound, discord.HTTPException):
                pass
            return
        modal = ShopInputModal(view.author_id, view.guild_id, view.selected_item, view.selected_duration)
        await interaction.response.send_modal(modal)


class _ShopRingSelect(discord.ui.Select):
    def __init__(self, row: int = 2, page: int | None = None):
        sorted_rings = sorted(MARRIAGE_RING_ORDER, key=lambda k: MARRIAGE_RINGS[k]["price"])
        if page == 0:
            display_rings = sorted_rings[:7]
            ph = "💍 Pilih cincin (Tier 1–7) untuk detail..."
        elif page == 1:
            display_rings = sorted_rings[7:14]
            ph = "💍 Pilih cincin (Tier 8–14) untuk detail..."
        else:
            display_rings = sorted_rings
            ph = "💍 Pilih cincin untuk lihat detail & cara beli..."
        options = [
            discord.SelectOption(
                label=f"{MARRIAGE_RINGS[k]['name']} ({format_cash(MARRIAGE_RINGS[k]['price'])})",
                value=k,
                emoji=get_ring_display_emoji(k),
                description=_format_ring_effects(MARRIAGE_RINGS[k])[:95],
            )
            for k in display_rings
        ]
        super().__init__(placeholder=ph, options=options, row=row)

    async def callback(self, interaction: discord.Interaction):
        r_key = self.values[0]
        r = MARRIAGE_RINGS[r_key]
        r_em = get_ring_display_emoji(r_key)
        embed = make_econ_embed(
            f"{r_em} {r['name'].upper()}",
            (
                f"**Kode:** `{r_key}` • **Harga:** **{format_cash(r['price'])}**\n"
                f"**Bentuk:** `{r['art']}`\n"
                f"**Efek Aktif (Berdua):** {_format_ring_effects(r)}\n\n"
                f"**Cara Pakai:**\n"
                f"• Lamar pasangan baru: `!marry @pasangan {r_key}`\n"
                f"• Upgrade cincin pasangan: `!upgradering {r_key}`"
            ),
            color=ECON_COLOR_GOLD,
        )
        await interaction.response.defer(ephemeral=True)
        ring_buf = await asyncio.to_thread(generate_single_ring_png, r_key)
        if ring_buf is not None:
            rfile = discord.File(ring_buf, filename="ring_detail.png")
            embed.set_image(url="attachment://ring_detail.png")
            await interaction.followup.send(embed=embed, file=rfile, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, ephemeral=True)


SHOP_CATEGORY_ORDER = ["home", "boosters", "fishing", "rings", "cosmetics", "special", "market"]
SHOP_BUY_CATEGORIES = ["boosters", "fishing", "rings", "cosmetics", "special"]
UI_DIVIDER = "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
SHOP_DIVIDER = UI_DIVIDER


def _resolve_shop_category(category: str, fishing_tab: str = "items", market_tab: str = "bag") -> tuple[str, str, str]:
    """Petakan key kategori lama maupun baru ke (kategori_v2, fishing_tab, market_tab)."""
    cat = (category or "home").strip().lower()
    ft = fishing_tab if fishing_tab in ("items", "rods") else "items"
    mt = market_tab if market_tab in ("bag", "prices") else "bag"
    if cat == "fish":
        return "fishing", "items", mt
    if cat == "fish_rods":
        return "fishing", "rods", mt
    if cat == "atm_themes":
        return "cosmetics", ft, mt
    if cat == "fish_bag":
        return "market", ft, "bag"
    if cat == "fish_prices":
        return "market", ft, "prices"
    if cat in SHOP_CATEGORY_ORDER:
        return cat, ft, mt
    return "home", ft, mt


async def _refresh_shop_view(interaction: discord.Interaction, view: "ShopCatalogView"):
    view.message = interaction.message
    view._rebuild_components()
    embed = build_shop_catalog_embed(
        interaction.guild,
        interaction.user,
        category=view.category,
        fishing_tab=view.fishing_tab,
        market_tab=view.market_tab,
        rings_page=view.rings_page,
        rods_page=view.rods_page,
        prices_page=view.prices_page,
    )
    sfile = await asyncio.to_thread(
        build_shop_category_attachment,
        interaction.user.id,
        view.category,
        view.fishing_tab,
    )
    if sfile is not None:
        embed.set_image(url=f"attachment://{sfile.filename}")
        await interaction.edit_original_response(embed=embed, attachments=[sfile], view=view)
    else:
        await interaction.edit_original_response(embed=embed, attachments=[], view=view)


class _ShopCategorySelect(discord.ui.Select):
    def __init__(self, current_cat: str = "home", row: int = 0):
        cat_options = [
            ("home", "Beranda Shop", "Ringkasan 5 kategori & Pasar Ikan", "🏠"),
            ("boosters", "Booster Ekonomi", "Booster 1 jam & item sekali pakai", "⚡"),
            ("fishing", "Perlengkapan Mancing", "Umpan, booster, tiket & upgrade joran", "🎣"),
            ("rings", "Cincin", "14 cincin pernikahan permanen", "💍"),
            ("cosmetics", "Koleksi & Tampilan", "Tema Kartu ATM & Frame Profil Sultan", "🎨"),
            ("special", "Item Spesial", "Ramuan, Elixir, Asuransi, Flash Sale & Starter", "✨"),
            ("market", "Pasar Ikan", "Jual hasil tangkapan & daftar harga ikan", "🐟"),
        ]
        options = [
            discord.SelectOption(
                label=lbl[:100],
                value=key,
                description=desc[:100],
                emoji=em,
                default=(key == current_cat),
            )
            for key, lbl, desc, em in cat_options
        ]
        super().__init__(
            placeholder="🛒 Pilih Kategori Shop / Pasar Ikan...",
            min_values=1,
            max_values=1,
            options=options[:25],
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        view: ShopCatalogView = self.view
        cat, ft, mt = _resolve_shop_category(self.values[0], view.fishing_tab, view.market_tab)
        view.category = cat
        view.fishing_tab = ft
        view.market_tab = mt
        await _refresh_shop_view(interaction, view)


class _ShopSubTabButton(discord.ui.Button):
    def __init__(self, target_kind: str, target_val: str, label: str, emoji: str, active: bool, row: int = 2):
        super().__init__(
            label=label[:80],
            emoji=emoji,
            style=discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary,
            row=row,
        )
        self.target_kind = target_kind
        self.target_val = target_val

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        view: ShopCatalogView = self.view
        if self.target_kind == "fishing":
            view.category = "fishing"
            view.fishing_tab = self.target_val
        elif self.target_kind == "rods_page":
            view.category = "fishing"
            view.fishing_tab = "rods"
            view.rods_page = int(self.target_val)
        elif self.target_kind == "rings_page":
            view.category = "rings"
            view.rings_page = int(self.target_val)
        elif self.target_kind == "market":
            view.category = "market"
            view.market_tab = self.target_val
        elif self.target_kind == "prices_page":
            view.category = "market"
            view.market_tab = "prices"
            view.prices_page = int(self.target_val)
        await _refresh_shop_view(interaction, view)


class _ShopPageNavButton(discord.ui.Button):
    def __init__(self, direction: int, disabled: bool = False, row: int = 4):
        super().__init__(
            label="Prev" if direction < 0 else "Next",
            emoji="◀️" if direction < 0 else "▶️",
            style=discord.ButtonStyle.secondary,
            disabled=disabled,
            row=row,
        )
        self.direction = direction

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        view: ShopCatalogView = self.view
        cur_idx = SHOP_CATEGORY_ORDER.index(view.category) if view.category in SHOP_CATEGORY_ORDER else 0
        next_idx = (cur_idx + self.direction) % len(SHOP_CATEGORY_ORDER)
        view.category = SHOP_CATEGORY_ORDER[next_idx]
        await _refresh_shop_view(interaction, view)


class _ShopCategoryButton(discord.ui.Button):
    def __init__(self, cat_key: str, label: str, emoji: str, active: bool, row: int = 4):
        super().__init__(
            label=label[:80],
            emoji=emoji,
            style=discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary,
            row=row,
        )
        self.cat_key = cat_key

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        view: ShopCatalogView = self.view
        cat, ft, mt = _resolve_shop_category(self.cat_key, view.fishing_tab, view.market_tab)
        view.category = cat
        view.fishing_tab = ft
        view.market_tab = mt
        await _refresh_shop_view(interaction, view)


class _ShopAtmThemeSelect(discord.ui.Select):
    def __init__(self, author_id: int, row: int = 0):
        owned = get_owned_atm_themes(author_id)
        opts = []
        for k, meta in ATM_CARD_THEMES.items():
            price = int(meta.get("price", 0))
            if k in owned:
                desc = "Sudah dimiliki • Pilih untuk langsung pakai"
                em = "✅"
            else:
                desc = f"Beli permanen • {format_cash(price)}"
                em = "🎨"
            opts.append(discord.SelectOption(label=meta["name"], value=k, description=desc[:100], emoji=em))
        super().__init__(placeholder="🎨 Beli / Pasang Tema Kartu ATM...", options=opts[:25], min_values=1, max_values=1, row=row)

    async def callback(self, interaction: discord.Interaction):
        view: ShopCatalogView = self.view
        chosen = self.values[0]
        meta = ATM_CARD_THEMES.get(chosen)
        if not meta:
            return await interaction.response.send_message("Tema tidak ditemukan.", ephemeral=True)
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()
        gid = str(interaction.guild.id) if interaction.guild else None
        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                owned = get_owned_atm_themes(uid, db=db)
                if chosen in owned:
                    db.execute(
                        """INSERT INTO user_atm_themes (user_id, theme_key, updated_at) VALUES (?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET theme_key=excluded.theme_key, updated_at=excluded.updated_at""",
                        (uid, chosen, now_iso),
                    )
                    msg = f"✅ Tema Kartu ATM **{meta['name']}** langsung dipasang! Cek di `!balance`."
                else:
                    price = int(meta.get("price", 0))
                    _ensure_econ_account_tx(db, uid, now_iso)
                    acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    if int(acc["wallet"]) < price:
                        return await interaction.response.send_message(
                            f"💸 Wallet tidak cukup! Butuh **{format_cash(price)}** (Wallet: **{format_cash(int(acc['wallet']))}**).",
                            ephemeral=True,
                        )
                    db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (price, now_iso, uid))
                    db.execute("INSERT OR IGNORE INTO user_owned_atm_themes (user_id, theme_key, purchased_at) VALUES (?, ?, ?)", (uid, chosen, now_iso))
                    db.execute(
                        """INSERT INTO user_atm_themes (user_id, theme_key, updated_at) VALUES (?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET theme_key=excluded.theme_key, updated_at=excluded.updated_at""",
                        (uid, chosen, now_iso),
                    )
                    na = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(db, uid, "atm_theme_buy", -price, int(na["wallet"]), int(na["bank"]), f"Beli Tema ATM {meta['name']}", guild_id=gid, timestamp=now_iso)
                    msg = f"🎉 **BERHASIL MEMBELI {meta['name']}!** (`-{format_cash(price)}`)\nTema langsung terpasang & muncul di dropdown `!balance`."
        view._rebuild_components()
        embed = build_shop_catalog_embed(interaction.guild, interaction.user, category="cosmetics")
        view.message = interaction.message
        await interaction.response.edit_message(embed=embed, view=view)
        await interaction.followup.send(msg, ephemeral=True)


class _ShopCosmeticSelect(discord.ui.Select):
    def __init__(self, author_id: int, row: int = 1):
        owned = get_owned_atm_themes(author_id)
        with get_db() as db:
            has_sul = db.execute(
                "SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = 'frame_sultan' AND qty > 0",
                (str(author_id),),
            ).fetchone() is not None
        opts = []
        for k, meta in ATM_CARD_THEMES.items():
            price = int(meta.get("price", 0))
            if k in owned:
                desc = "Sudah dimiliki • Pilih untuk langsung pakai"
                em = "✅"
            else:
                desc = f"Tema ATM Permanen • {format_cash(price)}"
                em = "🎨"
            opts.append(discord.SelectOption(label=meta["name"][:100], value=f"atm:{k}", description=desc[:100], emoji=em))
        opts.append(
            discord.SelectOption(
                label="Frame Profil Sultan",
                value="extra:frame_sultan",
                description=("Sudah dimiliki • Animasi emas !profile" if has_sul else "Permanen animasi emas !profile • 2.000.000 AETH")[:100],
                emoji="✅" if has_sul else "👑",
            )
        )
        super().__init__(placeholder="🎨 Beli / Pasang Tema ATM & Frame Sultan...", options=opts[:25], min_values=1, max_values=1, row=row)

    async def callback(self, interaction: discord.Interaction):
        view: ShopCatalogView = self.view
        chosen_raw = self.values[0]
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()
        gid = str(interaction.guild.id) if interaction.guild else None

        if chosen_raw == "extra:frame_sultan":
            cost = 2000000
            label = "👑 Frame Profil Sultan"
            async with get_user_lock(interaction.user.id):
                with get_db_immediate() as db:
                    ex = db.execute(
                        "SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = 'frame_sultan' AND qty > 0",
                        (uid,),
                    ).fetchone()
                    if ex:
                        return await interaction.response.send_message(f"ℹ️ **{label}** sudah pernah kamu miliki/beli!", ephemeral=True)
                    _ensure_econ_account_tx(db, uid, now_iso)
                    acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    if int(acc["wallet"]) < cost:
                        return await interaction.response.send_message(
                            f"💸 Wallet tidak cukup! Butuh **{format_cash(cost)}** (Wallet: **{format_cash(int(acc['wallet']))}**).",
                            ephemeral=True,
                        )
                    db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (cost, now_iso, uid))
                    db.execute(
                        "INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, 'frame_sultan', 1, NULL, ?)",
                        (uid, now_iso),
                    )
                    na = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(db, uid, "shop_extra", -cost, int(na["wallet"]), int(na["bank"]), f"Beli {label}", guild_id=gid, timestamp=now_iso)
            msg = f"🎉 **BERHASIL MEMBELI {label}!** (`-{format_cash(cost)}` • Sisa Wallet: **{format_cash(int(na['wallet']))}**)"
        elif chosen_raw.startswith("atm:"):
            chosen = chosen_raw.split(":", 1)[1]
            meta = ATM_CARD_THEMES.get(chosen)
            if not meta:
                return await interaction.response.send_message("Tema tidak ditemukan.", ephemeral=True)
            async with get_user_lock(interaction.user.id):
                with get_db_immediate() as db:
                    owned = get_owned_atm_themes(uid, db=db)
                    if chosen in owned:
                        db.execute(
                            """INSERT INTO user_atm_themes (user_id, theme_key, updated_at) VALUES (?, ?, ?)
                            ON CONFLICT(user_id) DO UPDATE SET theme_key=excluded.theme_key, updated_at=excluded.updated_at""",
                            (uid, chosen, now_iso),
                        )
                        msg = f"✅ Tema Kartu ATM **{meta['name']}** langsung dipasang! Cek di `!balance`."
                    else:
                        price = int(meta.get("price", 0))
                        _ensure_econ_account_tx(db, uid, now_iso)
                        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                        if int(acc["wallet"]) < price:
                            return await interaction.response.send_message(
                                f"💸 Wallet tidak cukup! Butuh **{format_cash(price)}** (Wallet: **{format_cash(int(acc['wallet']))}**).",
                                ephemeral=True,
                            )
                        db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (price, now_iso, uid))
                        db.execute("INSERT OR IGNORE INTO user_owned_atm_themes (user_id, theme_key, purchased_at) VALUES (?, ?, ?)", (uid, chosen, now_iso))
                        db.execute(
                            """INSERT INTO user_atm_themes (user_id, theme_key, updated_at) VALUES (?, ?, ?)
                            ON CONFLICT(user_id) DO UPDATE SET theme_key=excluded.theme_key, updated_at=excluded.updated_at""",
                            (uid, chosen, now_iso),
                        )
                        na = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                        _log_econ_tx(db, uid, "atm_theme_buy", -price, int(na["wallet"]), int(na["bank"]), f"Beli Tema ATM {meta['name']}", guild_id=gid, timestamp=now_iso)
                        msg = f"🎉 **BERHASIL MEMBELI {meta['name']}!** (`-{format_cash(price)}`)\nTema langsung terpasang & muncul di dropdown `!balance`."
        else:
            return await interaction.response.send_message("Item tidak ditemukan.", ephemeral=True)

        view.message = interaction.message
        view._rebuild_components()
        embed = build_shop_catalog_embed(interaction.guild, interaction.user, category="cosmetics")
        await interaction.response.edit_message(embed=embed, view=view)
        await interaction.followup.send(msg, ephemeral=True)


class _ShopSpecialSelect(discord.ui.Select):
    def __init__(self, author_id: int, row: int = 0):
        fs = get_daily_flash_sale()
        opts = [
            discord.SelectOption(label="Ramuan Keberuntungan (1 Jam)", value="lucky_potion", description="+20% peluang Rare/Epic/Mythic • 25.000 AETH", emoji="🍀"),
            discord.SelectOption(label="Elixir Raid (1 Jam)", value="boss_elixir", description="+20% DMG World Boss & Bajak Laut • 40.000 AETH", emoji="🧪"),
            discord.SelectOption(label="Asuransi Joran (+20x)", value="rod_shield", description="20 tarikan bebas turun Ketahanan Joran • 20.000 AETH", emoji="🛡️"),
            discord.SelectOption(label=f"Flash Sale: {fs['name']}"[:95], value="flash", description=f"Maks 1x/hari • {format_cash(fs['price'])}"[:100], emoji="⚡"),
            discord.SelectOption(label="Starter Pack Pemula", value="starter_pack", description="1x/akun • 10x Umpan Neon + Ramuan Lucky • 15.000 AETH", emoji="🎁"),
        ]
        super().__init__(placeholder="✨ Pilih Item Spesial / Flash Sale...", options=opts, min_values=1, max_values=1, row=row)

    async def callback(self, interaction: discord.Interaction):
        view: ShopCatalogView = self.view
        item_key = self.values[0]
        uid = str(interaction.user.id)
        now_dt = now_utc()
        now_iso = now_dt.isoformat()
        gid = str(interaction.guild.id) if interaction.guild else None
        fs = get_daily_flash_sale()
        prices = {
            "lucky_potion": (25000, "🍀 Ramuan Keberuntungan (1 Jam)"),
            "boss_elixir": (40000, "🧪 Elixir Raid (+20% DMG, 1 Jam)"),
            "rod_shield": (20000, "🛡️ Asuransi Joran (+20 Tarikan)"),
            "flash": (fs["price"], f"⚡ Flash Sale: {fs['name']}"),
            "starter_pack": (15000, "🎁 Starter Pack Pemula"),
            "frame_sultan": (2000000, "👑 Frame Profil Sultan"),
        }
        cost, label = prices[item_key]
        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                if item_key in ("starter_pack", "frame_sultan"):
                    ex = db.execute("SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = ? AND qty > 0", (uid, item_key)).fetchone()
                    if ex:
                        return await interaction.response.send_message(f"ℹ️ **{label}** sudah pernah kamu miliki/beli!", ephemeral=True)
                elif item_key == "flash":
                    ex = db.execute("SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = ?", (uid, fs["key"])).fetchone()
                    if ex:
                        return await interaction.response.send_message("ℹ️ Flash Sale hari ini sudah kamu beli! Tunggu rotasi besok.", ephemeral=True)
                _ensure_econ_account_tx(db, uid, now_iso)
                acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                if int(acc["wallet"]) < cost:
                    return await interaction.response.send_message(f"💸 Wallet tidak cukup! Butuh **{format_cash(cost)}** (Wallet: **{format_cash(int(acc['wallet']))}**).", ephemeral=True)
                db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (cost, now_iso, uid))
                na = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(db, uid, "shop_extra", -cost, int(na["wallet"]), int(na["bank"]), f"Beli {label}", guild_id=gid, timestamp=now_iso)
                if item_key in ("lucky_potion", "boss_elixir"):
                    prev_row = db.execute("SELECT active_until FROM shop_extra_items WHERE user_id = ? AND item_key = ?", (uid, item_key)).fetchone()
                    base_dt = now_dt
                    if prev_row and prev_row["active_until"]:
                        try:
                            prev_dt = datetime.fromisoformat(prev_row["active_until"])
                            if prev_dt > now_dt:
                                base_dt = prev_dt
                        except Exception:
                            pass
                    until_dt = base_dt + timedelta(hours=1)
                    until_iso = until_dt.isoformat()
                    db.execute(
                        """INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, ?, 1, ?, ?)
                        ON CONFLICT(user_id, item_key) DO UPDATE SET active_until=excluded.active_until, updated_at=excluded.updated_at""",
                        (uid, item_key, until_iso, now_iso),
                    )
                elif item_key == "rod_shield":
                    db.execute(
                        """INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, 'rod_shield', 20, NULL, ?)
                        ON CONFLICT(user_id, item_key) DO UPDATE SET qty=shop_extra_items.qty+20, updated_at=excluded.updated_at""",
                        (uid, now_iso),
                    )
                elif item_key == "flash":
                    db.execute("INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, ?, 1, NULL, ?)", (uid, fs["key"], now_iso))
                    bk, bn = fs["bait"]
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at) VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET bait_key=excluded.bait_key, bait_uses=CASE WHEN fish_shop_buffs.bait_key=excluded.bait_key THEN fish_shop_buffs.bait_uses+excluded.bait_uses ELSE excluded.bait_uses END, updated_at=excluded.updated_at""",
                        (uid, bk, bn, now_iso),
                    )
                    if fs["repair"]:
                        frow = db.execute("SELECT rod_key FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
                        rk = frow["rod_key"] if (frow and frow["rod_key"] in FISH_RODS) else "basic"
                        db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (int(FISH_RODS[rk]["max_durability"]), now_iso, uid))
                elif item_key == "starter_pack":
                    db.execute("INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, 'starter_pack', 1, NULL, ?)", (uid, now_iso))
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at) VALUES (?, 'bait_neon', 10, ?)
                        ON CONFLICT(user_id) DO UPDATE SET bait_key='bait_neon', bait_uses=CASE WHEN fish_shop_buffs.bait_key='bait_neon' THEN fish_shop_buffs.bait_uses+10 ELSE 10 END, updated_at=excluded.updated_at""",
                        (uid, now_iso),
                    )
                    prev_row = db.execute("SELECT active_until FROM shop_extra_items WHERE user_id = ? AND item_key = 'lucky_potion'", (uid,)).fetchone()
                    base_dt = now_dt
                    if prev_row and prev_row["active_until"]:
                        try:
                            prev_dt = datetime.fromisoformat(prev_row["active_until"])
                            if prev_dt > now_dt:
                                base_dt = prev_dt
                        except Exception:
                            pass
                    until_dt = base_dt + timedelta(hours=1)
                    until_iso = until_dt.isoformat()
                    db.execute(
                        """INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, 'lucky_potion', 1, ?, ?)
                        ON CONFLICT(user_id, item_key) DO UPDATE SET active_until=excluded.active_until, updated_at=excluded.updated_at""",
                        (uid, until_iso, now_iso),
                    )
                elif item_key == "frame_sultan":
                    db.execute("INSERT INTO shop_extra_items (user_id, item_key, qty, active_until, updated_at) VALUES (?, 'frame_sultan', 1, NULL, ?)", (uid, now_iso))
        view.message = interaction.message
        view._rebuild_components()
        embed = build_shop_catalog_embed(interaction.guild, interaction.user, category="special")
        await interaction.response.edit_message(embed=embed, view=view)
        await interaction.followup.send(
            f"✅ **BERHASIL MEMBELI {label}!** (`-{format_cash(cost)}` • Sisa Wallet: **{format_cash(int(na['wallet']))}**)" + (f"\n⏱️ Aktif hingga: **{format_date(until_dt)}**" if item_key in ("lucky_potion", "boss_elixir", "starter_pack") else ""),
            ephemeral=True,
        )


class ShopCatalogView(discord.ui.View):
    def __init__(
        self,
        author_id: int,
        guild_id: int,
        category: str = "home",
        fishing_tab: str = "items",
        market_tab: str = "bag",
    ):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.guild_id = guild_id
        cat, ft, mt = _resolve_shop_category(category, fishing_tab, market_tab)
        self.category = cat
        self.fishing_tab = ft
        self.market_tab = mt
        self.rings_page = 0
        self.rods_page = 0
        self.prices_page = 0
        self.selected_item = next(iter(SHOP_ITEMS), None)
        self.selected_duration = 1
        self.message: discord.Message | None = None
        self._rebuild_components()

    def _rebuild_components(self):
        self.clear_items()
        if not SHOP_ITEMS:
            self.add_item(_ShopRingSelect(row=0))
            return

        # Row 0: Dropdown kategori utama (Beranda + 5 kategori beli + Pasar Ikan)
        self.add_item(_ShopCategorySelect(current_cat=self.category, row=0))

        if self.category == "home":
            # Row 3 & 4: Akses cepat 5 kategori pembelian + Pasar Ikan (3 + 3 tombol, nyaman di HP)
            for ck, lbl, em, r_idx in [
                ("boosters", "Booster", "⚡", 3),
                ("fishing", "Mancing", "🎣", 3),
                ("rings", "Cincin", "💍", 3),
                ("cosmetics", "Tampilan", "🎨", 4),
                ("special", "Spesial", "✨", 4),
                ("market", "Pasar Ikan", "🐟", 4),
            ]:
                self.add_item(_ShopCategoryButton(ck, lbl, em, active=False, row=r_idx))
            return

        # Row 1: Dropdown item kontekstual
        if self.category == "boosters":
            self.add_item(_ShopItemSelect(row=1, selected=self.selected_item))
        elif self.category == "fishing":
            if self.fishing_tab == "rods":
                self.add_item(_ShopFishRodSelect(row=1, page=self.rods_page))
            else:
                self.add_item(_ShopFishItemSelect(row=1))
            # Row 2: Navigasi internal Perlengkapan Mancing (3 tombol <= 5)
            self.add_item(_ShopSubTabButton("fishing", "items", "Umpan & Buff", "🪱", active=(self.fishing_tab == "items"), row=2))
            self.add_item(_ShopSubTabButton("rods_page", "0", "Joran 1–5", "🎣", active=(self.fishing_tab == "rods" and self.rods_page == 0), row=2))
            self.add_item(_ShopSubTabButton("rods_page", "1", "Joran 6–9", "✨", active=(self.fishing_tab == "rods" and self.rods_page == 1), row=2))
        elif self.category == "rings":
            self.add_item(_ShopRingSelect(row=1, page=self.rings_page))
            # Row 2: Pagination Cincin 7 + 7 (2 tombol <= 5)
            self.add_item(_ShopSubTabButton("rings_page", "0", "Tier 1–7", "1️⃣", active=(self.rings_page == 0), row=2))
            self.add_item(_ShopSubTabButton("rings_page", "1", "Tier 8–14", "2️⃣", active=(self.rings_page == 1), row=2))
        elif self.category == "cosmetics":
            self.add_item(_ShopCosmeticSelect(self.author_id, row=1))
        elif self.category == "special":
            self.add_item(_ShopSpecialSelect(self.author_id, row=1))
        elif self.category == "market":
            # Row 2: Sub-tab Pasar Ikan + tombol aksi / halaman harga (maks 4 tombol <= 5)
            self.add_item(_ShopSubTabButton("market", "bag", "Tas & Jual", "🎒", active=(self.market_tab == "bag"), row=2))
            if self.market_tab == "bag":
                self.add_item(_ShopSubTabButton("prices_page", "0", "Harga Ikan", "🐟", active=False, row=2))
                self.add_item(_ShopSellFishButton("Jual Semua", row=2, common_only=False))
                self.add_item(_ShopSellFishButton("Trash/Common", row=2, common_only=True))
            else:
                self.add_item(_ShopSubTabButton("prices_page", "0", "Com–Rare", "📊", active=(self.prices_page == 0), row=2))
                self.add_item(_ShopSubTabButton("prices_page", "1", "Epic–Leg", "💎", active=(self.prices_page == 1), row=2))
                self.add_item(_ShopSubTabButton("prices_page", "2", "Div–Sec", "👑", active=(self.prices_page == 2), row=2))

        # Row 4: Navigasi ringkas (4 tombol <= 5)
        self.add_item(_ShopCategoryButton("home", "Home", "🏠", active=False, row=4))
        self.add_item(_ShopPageNavButton(-1, row=4))
        self.add_item(_ShopPageNavButton(1, row=4))
        self.add_item(_ShopCategoryButton("market", "Pasar Ikan", "🐟", active=(self.category == "market"), row=4))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Buka katalog Anda sendiri dengan mengetik `!shop`.",
                ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass


def build_shop_catalog_embed(
    guild: discord.Guild,
    member: discord.Member,
    category: str = "home",
    fishing_tab: str = "items",
    market_tab: str = "bag",
    rings_page: int = 0,
    rods_page: int = 0,
    prices_page: int = 0,
) -> discord.Embed:
    category, fishing_tab, market_tab = _resolve_shop_category(category, fishing_tab, market_tab)

    acc = get_econ_account(member.id)
    wallet_val = int(acc.get("wallet", 0))
    bank_val = int(acc.get("bank", 0))
    fish_items, fish_qty, fish_val = get_user_fish_bag_summary(member.id)
    guild_name = discord.utils.escape_markdown(guild.name) if guild else "Server"

    if not SHOP_ITEMS:
        embed = make_econ_embed(
            "💍 ΛΞTHERBØT • AETH RING SHOP",
            (
                f"💳 **Wallet:** `{format_cash(wallet_val)}` │ 🏦 **Bank:** `{format_cash(bank_val)}`\n"
                f"{SHOP_DIVIDER}\n"
                "Pilih cincin untuk melihat detail bonus pernikahan permanen."
            ),
            color=ECON_COLOR_GOLD
        )
        for idx, k in enumerate(sorted(MARRIAGE_RING_ORDER, key=lambda rk: MARRIAGE_RINGS[rk]["price"]), 1):
            r = MARRIAGE_RINGS[k]
            r_em = get_ring_display_emoji(k)
            embed.add_field(
                name=f"Tier {idx} • {r_em} {r['name']} (`{k}`)",
                value=f"💎 **Harga:** {format_cash(r['price'])} • `{r['art']}`\n✨ **Efek:** {_format_ring_effects(r)}",
                inline=False
            )
        embed.set_footer(text="ΛΞTHERBØT • Gunakan !rings untuk katalog visual")
        return embed

    page_num = SHOP_CATEGORY_ORDER.index(category) + 1
    total_pages = len(SHOP_CATEGORY_ORDER)

    cat_meta = {
        "home": ("🛒 ΛΞTHERBØT • SHOP CENTER", ECON_COLOR_ACCENT, "Beranda Shop"),
        "boosters": ("⚡ SHOP • BOOSTER EKONOMI", ECON_COLOR_ACCENT, "Booster Ekonomi"),
        "fishing": (
            "🎣 SHOP • PERLENGKAPAN MANCING (JORAN)" if fishing_tab == "rods" else "🪱 SHOP • PERLENGKAPAN MANCING",
            discord.Color.from_rgb(37, 99, 235) if fishing_tab == "rods" else discord.Color.from_rgb(56, 189, 248),
            "Perlengkapan Mancing",
        ),
        "rings": ("💍 SHOP • CINCIN", ECON_COLOR_GOLD, "Cincin"),
        "cosmetics": ("🎨 SHOP • KOLEKSI & TAMPILAN", discord.Color.from_rgb(250, 204, 21), "Koleksi & Tampilan"),
        "special": ("✨ SHOP • ITEM SPESIAL", discord.Color.from_rgb(245, 158, 11), "Item Spesial"),
        "market": (
            "🐟 PASAR IKAN • HARGA IKAN" if market_tab == "prices" else "🐟 PASAR IKAN • TAS & JUAL",
            discord.Color.from_rgb(14, 165, 233) if market_tab == "prices" else discord.Color.from_rgb(16, 185, 129),
            "Pasar Ikan",
        ),
    }
    title_str, embed_color, tab_label = cat_meta[category]

    header_strip = (
        f"💳 **Wallet:** `{format_cash(wallet_val)}` │ 🏦 **Bank:** `{format_cash(bank_val)}` │ 🎒 **Tas:** `{fish_qty}/{FISH_BAG_CAPACITY}`\n"
        f"{SHOP_DIVIDER}\n"
    )

    if category == "home":
        desc = header_strip + "Pilih kategori di **dropdown** atau **tombol cepat** di bawah. Pembelian cepat juga bisa via `!buy <kode> 1`."
    elif category == "boosters":
        desc = header_strip + "Temporer **1 jam (stacking)** & item **Sekali Pakai**. Pilih di dropdown bawah atau ketik `!buy <kode> 1`."
    elif category == "fishing":
        if fishing_tab == "rods":
            desc = header_strip + "Upgrade joran **Permanen** agar peluang ikan langka & Ketahanan Joran meningkat."
        else:
            desc = header_strip + "Umpan, tiket kuota, serta booster mancing **1 jam (stacking)**."
    elif category == "rings":
        desc = header_strip + "Bonus **Permanen** berdua (`!marry @user <kode>` / `!upgradering <kode>`)."
    elif category == "cosmetics":
        desc = header_strip + "Tema Kartu ATM (`!balance`) & **Frame Profil Sultan** (`!profile`) — **Permanen**."
    elif category == "special":
        desc = header_strip + "Ramuan & Elixir (**1 jam, stacking**), Asuransi Joran, Flash Sale Harian & Starter Pack."
    else:
        if market_tab == "prices":
            desc = header_strip + f"Harga jual dasar **{len(FISH_SPECIES)} jenis ikan** (pajak pasar 10% tanpa Lisensi Kolektor)."
        else:
            desc = header_strip + "Bagian khusus **Pasar Ikan** — jual tangkapanmu atau cek daftar harga pasar."

    embed = make_econ_embed(title_str, desc, color=embed_color)
    try:
        if member.display_avatar:
            embed.set_author(name=f"{member.display_name} • {guild_name}", icon_url=member.display_avatar.url)
    except Exception:
        pass

    if category == "home":
        fs = get_daily_flash_sale()
        fish_rod_upgrades = len([rk for rk in FISH_ROD_ORDER if rk != "basic"])
        embed.add_field(
            name=f"🛍️ Kategori Pembelian (5)\n{SHOP_DIVIDER}",
            value=(
                f"⚡ **Booster Ekonomi** — `{len(SHOP_ITEMS)}` item *(1 jam / sekali pakai)*\n"
                f"🎣 **Perlengkapan Mancing** — `{len(FISH_SHOP_ITEMS)}` umpan & booster • `{fish_rod_upgrades}` upgrade joran\n"
                f"💍 **Cincin** — `{len(MARRIAGE_RING_ORDER)}` cincin pernikahan permanen\n"
                f"🎨 **Koleksi & Tampilan** — `{len(ATM_CARD_THEMES)}` tema ATM + Frame Sultan\n"
                f"✨ **Item Spesial** — `5` item *(Flash Sale: **{fs['name']}**)*"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"🐟 Pasar Ikan (Terpisah)\n{SHOP_DIVIDER}",
            value=(
                f"• **Jual Semua Ikan** / **Trash & Common** — estimasi `{format_cash(fish_val)}` (`{fish_qty}` item)\n"
                f"• **Harga Ikan** — daftar harga `{len(FISH_SPECIES)}` jenis ikan\n"
                "*Shortcut: `!sellfish` • `!shop tas` • `!shop harga`*"
            ),
            inline=False,
        )

    elif category == "boosters":
        sorted_boosters = sorted(
            SHOP_ITEMS.items(),
            key=lambda kv: get_shop_price(guild.id, kv[0], 1),
        )
        temp_lines, cons_lines = [], []
        for key, meta in sorted_boosters:
            enabled = is_shop_item_enabled(guild.id, key)
            st_dot = "🟢" if enabled else "🔴"
            price_txt = format_cash(get_shop_price(guild.id, key, 1))
            own_txt = ""
            if not meta.get("consumable"):
                active_row = get_active_shop_item(guild.id, member.id, key)
                if active_row is not None:
                    try:
                        exp_dt = datetime.fromisoformat(active_row["expires_at"])
                        if exp_dt > now_utc():
                            rem_s = int((exp_dt - now_utc()).total_seconds())
                            own_txt = f" • ✅ `{format_time(max(0, rem_s))}`"
                    except Exception:
                        pass
                temp_lines.append(
                    f"{st_dot} {meta['emoji']} **{meta['name']}** (`{key}`) — **{price_txt}**{own_txt}\n╰ *{meta['description']}*"
                )
            else:
                cons_lines.append(
                    f"{st_dot} {meta['emoji']} **{meta['name']}** (`{key}`) — **{price_txt}**\n╰ *{meta['description']}*"
                )
        if temp_lines:
            embed.add_field(
                name=f"⏱️ Temporer `{SHOP_DURATION_HOURS} jam` (stacking)\n{SHOP_DIVIDER}",
                value="\n".join(temp_lines)[:1024],
                inline=False,
            )
        if cons_lines:
            embed.add_field(
                name=f"🎟️ Sekali Pakai\n{SHOP_DIVIDER}",
                value="\n".join(cons_lines)[:1024],
                inline=False,
            )

    elif category == "fishing":
        if fishing_tab == "items":
            fbuffs = get_user_fish_buffs(member.id)
            buff_lines = []
            if fbuffs["bait_key"]:
                bm = FISH_SHOP_ITEMS[fbuffs["bait_key"]]
                buff_lines.append(f"{bm['emoji']} **{bm['name']}** — sisa `{fbuffs['bait_uses']}x` lempar")
            if fbuffs["xp_boost_active"] and fbuffs["xp_boost_until"]:
                rem_xp = int((fbuffs["xp_boost_until"] - now_utc()).total_seconds())
                buff_lines.append(f"✨ **Fish XP Booster 2x** — sisa `{format_time(max(0, rem_xp))}`")
            if fbuffs["sell_bonus_active"] and fbuffs["sell_bonus_until"]:
                rem_sl = int((fbuffs["sell_bonus_until"] - now_utc()).total_seconds())
                buff_lines.append(f"📜 **Lisensi Kolektor (+15%)** — sisa `{format_time(max(0, rem_sl))}`")
            if buff_lines:
                embed.add_field(name=f"🟢 Buff Mancing Aktif\n{SHOP_DIVIDER}", value=("\n".join(buff_lines))[:1000], inline=False)

            shop_fish_lines = []
            for m in sorted(FISH_SHOP_ITEMS.values(), key=lambda x: x["price"]):
                if m["type"] in ("xp", "sell"):
                    t_lbl = "Temporer 1 jam • stacking"
                else:
                    t_lbl = "Sekali Pakai"
                shop_fish_lines.append(
                    f"{m['emoji']} **{m['name']}** — **{format_cash(m['price'])}** *({t_lbl})*\n╰ *{m['desc']}*"
                )
            embed.add_field(
                name=f"🪱 Umpan, Tiket & Booster ({len(FISH_SHOP_ITEMS)})\n{SHOP_DIVIDER}",
                value="\n\n".join(shop_fish_lines)[:1024],
                inline=False,
            )
        else:
            from streak_emojis import get_fish_rod_emoji
            with get_db() as db:
                prof = db.execute("SELECT rod_key, durability, skill_level FROM fish_profiles WHERE user_id = ?", (str(member.id),)).fetchone()
            cur_rk = prof["rod_key"] if (prof and prof["rod_key"] in FISH_RODS) else "basic"
            cur_rod = FISH_RODS[cur_rk]
            cur_dur = int(prof["durability"]) if (prof and prof["durability"] is not None) else int(cur_rod["max_durability"])
            embed.add_field(
                name=f"🎣 Joran Kamu Saat Ini\n{SHOP_DIVIDER}",
                value=(
                    f"{get_fish_rod_emoji(cur_rk, cur_rod['emoji'])} **{cur_rod['name']}** *(Permanen)* • "
                    f"Ketahanan Joran: **{cur_dur}/{cur_rod['max_durability']}** • "
                    f"Repair: **{format_cash(cur_rod['repair_cost'])}**"
                ),
                inline=False,
            )
            sorted_rods = sorted((rk for rk in FISH_ROD_ORDER if rk != "basic"), key=lambda rk: FISH_RODS[rk]["price"])
            rp = 1 if int(rods_page) == 1 else 0
            page_rods = sorted_rods[5:] if rp == 1 else sorted_rods[:5]
            rod_lines = []
            for rk in page_rods:
                r_meta = FISH_RODS[rk]
                r_emo = get_fish_rod_emoji(rk, r_meta["emoji"])
                owned_tag = " ✅ *(Dipakai)*" if rk == cur_rk else ""
                rod_lines.append(
                    f"{r_emo} **{r_meta['name']}** — **{format_cash(r_meta['price'])}**{owned_tag}\n"
                    f"╰ Ketahanan `{r_meta['max_durability']}` • Repair `{format_cash(r_meta['repair_cost'])}` • *{r_meta['desc']}*"
                )
            range_lbl = "6–9" if rp == 1 else "1–5"
            embed.add_field(
                name=f"🛒 Upgrade Joran ({range_lbl} / {len(sorted_rods)}) • Permanen\n{SHOP_DIVIDER}",
                value="\n".join(rod_lines)[:1024],
                inline=False,
            )

    elif category == "rings":
        sorted_rings = sorted(MARRIAGE_RING_ORDER, key=lambda k: MARRIAGE_RINGS[k]["price"])
        rp = 1 if int(rings_page) == 1 else 0
        start_idx = 7 if rp == 1 else 0
        page_rings = sorted_rings[start_idx:start_idx + 7]
        ring_lines = []
        for idx, k in enumerate(page_rings, start_idx + 1):
            r = MARRIAGE_RINGS[k]
            r_em = get_ring_display_emoji(k)
            ring_lines.append(
                f"`T{idx}` {r_em} **{r['name']}** (`{k}`) — **{format_cash(r['price'])}**\n╰ {_format_ring_effects(r)}"
            )
        tier_lbl = f"Tier {start_idx + 1}–{start_idx + len(page_rings)}"
        embed.add_field(
            name=f"💍 Katalog Cincin ({tier_lbl} / {len(sorted_rings)}) • Permanen\n{SHOP_DIVIDER}",
            value="\n".join(ring_lines)[:1024],
            inline=False,
        )

    elif category == "cosmetics":
        owned = get_owned_atm_themes(member.id)
        with get_db() as _tdb:
            _cur_row = _tdb.execute("SELECT theme_key FROM user_atm_themes WHERE user_id = ?", (str(member.id),)).fetchone()
            _sul_row = _tdb.execute("SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = 'frame_sultan' AND qty > 0", (str(member.id),)).fetchone()
        _cur_k = _cur_row["theme_key"] if (_cur_row and _cur_row["theme_key"] in ATM_CARD_THEMES) else "obsidian"
        _has_sul = _sul_row is not None
        lines = []
        for k, meta in ATM_CARD_THEMES.items():
            price = int(meta.get("price", 0))
            if k == _cur_k:
                st = "✅ **Dipakai**"
            elif k in owned:
                st = "✅ **Dimiliki** *(siap pasang)*"
            else:
                st = f"💎 **{format_cash(price)}** *(Permanen)*"
            lines.append(f"• **{meta['name']}** — {st}")
        embed.add_field(
            name=f"🎨 Tema Kartu ATM ({len(ATM_CARD_THEMES)})\n{SHOP_DIVIDER}",
            value="\n".join(lines)[:1024],
            inline=False,
        )
        embed.add_field(
            name=f"👑 Frame Profil Prestige\n{SHOP_DIVIDER}",
            value=(
                f"• 👑 **Frame Profil Sultan** — "
                + ("✅ **Dimiliki** *(Permanen)*" if _has_sul else f"💎 **{format_cash(2000000)}** *(Permanen • Animasi emas `!profile`)*")
            ),
            inline=False,
        )

    elif category == "special":
        fs = get_daily_flash_sale()
        with get_db() as _sdb:
            _rows = _sdb.execute("SELECT item_key, qty, active_until FROM shop_extra_items WHERE user_id = ?", (str(member.id),)).fetchall()
        _owned_m = {r["item_key"]: dict(r) for r in _rows}
        _shield_q = int(_owned_m.get("rod_shield", {}).get("qty", 0))
        _has_sp = "starter_pack" in _owned_m and int(_owned_m["starter_pack"].get("qty", 0)) > 0
        _has_fs = fs["key"] in _owned_m

        def _rem_note(ikey: str) -> str:
            au = _owned_m.get(ikey, {}).get("active_until")
            if au:
                try:
                    dt = datetime.fromisoformat(au)
                    if dt > now_utc():
                        return f" • ✅ *sisa `{format_time(max(0, int((dt - now_utc()).total_seconds())))}`*"
                except Exception:
                    pass
            return ""

        embed.add_field(
            name=f"🧪 Ramuan & Perlindungan\n{SHOP_DIVIDER}",
            value=(
                f"• 🍀 **Ramuan Keberuntungan** — `{format_cash(25000)}` *(Temporer 1 jam • stacking • +20% Rare/Epic/Mythic)*{_rem_note('lucky_potion')}\n"
                f"• 🧪 **Elixir Raid** — `{format_cash(40000)}` *(Temporer 1 jam • stacking • +20% DMG Boss & Bajak Laut)*{_rem_note('boss_elixir')}\n"
                f"• 🛡️ **Asuransi Joran** — `{format_cash(20000)}` *(Sekali Pakai • +20 tarikan • sisa: **{_shield_q}x**)*"
            ),
            inline=False,
        )
        embed.add_field(
            name=f"⚡ Flash Sale Harian (Maks 1×/hari)\n{SHOP_DIVIDER}",
            value=f"• **{fs['name']}** — **`{format_cash(fs['price'])}`** *(Sekali Pakai)*" + (" ✅ *(Sudah dibeli)*" if _has_fs else ""),
            inline=False,
        )
        embed.add_field(
            name=f"🎁 Starter Pack\n{SHOP_DIVIDER}",
            value=f"• 🎁 **Starter Pack Pemula** — `{format_cash(15000)}` *(1×/akun • 10× Umpan Neon + Ramuan 1 jam)*" + (" ✅ *(Dimiliki)*" if _has_sp else ""),
            inline=False,
        )

    elif category == "market":
        if market_tab == "bag":
            if fish_qty > 0:
                from streak_emojis import get_fish_species_emoji
                bag_lines = [
                    f"• {get_fish_species_emoji(it['key'], it['rarity'], it['emoji'])} **{it['name']}** `x{it['qty']}` — **{format_cash(it['val'])}**"
                    for it in fish_items[:15]
                ]
                if len(fish_items) > 15:
                    bag_lines.append(f"*...+{len(fish_items) - 15} jenis lainnya*")
                bag_val_str = "\n".join(bag_lines)
            else:
                bag_val_str = "Tas ikan kosong. Ketik `!fish` untuk mulai memancing!"

            embed.add_field(
                name=f"🎒 Isi Tas Ikan ({fish_qty}/{FISH_BAG_CAPACITY})\n{SHOP_DIVIDER}",
                value=(
                    f"{bag_val_str}\n{SHOP_DIVIDER}\n"
                    f"💰 **Estimasi Total Jual:** **{format_cash(fish_val)}** (`{fish_qty} item`)\n"
                    f"🏛️ *Pajak jual Fish Market 10% (bebas pajak +15% jika pakai Lisensi Kolektor).*"
                )[:1024],
                inline=False,
            )
        else:
            from streak_emojis import get_fish_species_emoji
            by_rarity: dict[str, list[str]] = {}
            for fk, sp in sorted(FISH_SPECIES.items(), key=lambda kv: kv[1]["price"]):
                rar = sp["rarity"]
                emo = get_fish_species_emoji(fk, rar, sp["emoji"])
                _pr = int(sp["price"])
                if _pr >= 1_000_000:
                    _pr_lbl = f"{_pr / 1_000_000:g}M"
                elif _pr >= 1_000:
                    _pr_lbl = f"{_pr / 1_000:g}K"
                else:
                    _pr_lbl = str(_pr)
                by_rarity.setdefault(rar, []).append(f"• {emo} {sp['name']} — `{_pr_lbl}`")

            pp = max(0, min(2, int(prices_page)))
            if pp == 0:
                rarity_groups = [
                    ("📊 Sampah, Common & Uncommon", ["trash", "common", "uncommon"]),
                    ("💎 Rare", ["rare"]),
                ]
            elif pp == 1:
                rarity_groups = [
                    ("💜 Epic", ["epic"]),
                    ("🔥 Mythic & Legendary", ["mythic", "legendary"]),
                ]
            else:
                rarity_groups = [
                    ("✨ Divine", ["divine"]),
                    ("🌌 Transcendent", ["transcendent"]),
                    ("👑 Primordial", ["primordial"]),
                    ("❓ SECRET", ["secret"]),
                ]
            for idx_g, (g_title, g_rars) in enumerate(rarity_groups):
                g_lines = []
                for rar in g_rars:
                    if rar in by_rarity:
                        r_lbl = FISH_RARITY_LABELS.get(rar, (rar.title(), None))[0]
                        g_lines.append(f"**{r_lbl}**\n" + "\n".join(by_rarity[rar]))
                if g_lines:
                    f_name = f"{g_title}\n{SHOP_DIVIDER}" if idx_g == 0 else g_title
                    embed.add_field(
                        name=f_name,
                        value="\n\n".join(g_lines)[:1024],
                        inline=False,
                    )

    embed.set_footer(text=f"ΛΞTHERBØT • {tab_label} ({page_num}/{total_pages}) • Dropdown kategori di atas")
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
    with get_db_immediate() as db:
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
    with get_db_immediate() as db:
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
        "reward": 750,
    },
    "play_games": {
        "title": "Pemain Aktif",
        "desc": "Mainkan Mini Games atau `!duel` sebanyak 3 kali.",
        "target": 3,
        "reward": 1500,
    },
    "voice_active": {
        "title": "Aktif di Voice",
        "desc": "Dapatkan Voice Reward (30 menit voice aktif) hari ini.",
        "target": 1,
        "reward": 1250,
    },
}


def calculate_level_up_cash(level: int) -> int:
    if level <= 1:
        return 0
    return min(1000 + level * 300, 25000)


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
# COUPLE / MARRIAGE SYSTEM (RING TIERS)
# =========================================

MARRIAGE_RINGS = {
    "copper": {
        "name": "Copper Promise Ring",
        "emoji": "💍",
        "price": 10000,
        "shape": "○ Warm Copper Band",
        "art": "╭──( ○ )──╮  Cincin Tembaga Klasik Sederhana",
        "daily_work_pct": 3,
        "voice_pct": 0,
        "game_win_pct": 0,
    },
    "jade": {
        "name": "Jade Harmony Ring",
        "emoji": "💚",
        "price": 25000,
        "shape": "◇ Jade Leaf Cut",
        "art": "╭──( ◇ )──╮  Cincin Giok Hijau Harmonis",
        "daily_work_pct": 5,
        "voice_pct": 2,
        "game_win_pct": 0,
    },
    "rose": {
        "name": "Rose Quartz Ring",
        "emoji": "🌸",
        "price": 50000,
        "shape": "❀ Blossom Rose Gem",
        "art": "╭─❀( ✿ )❀─╮  Cincin Kuarsa Mawar Romantis",
        "daily_work_pct": 8,
        "voice_pct": 5,
        "game_win_pct": 1,
    },
    "silver": {
        "name": "Silver Promise Ring",
        "emoji": "💍",
        "price": 100000,
        "shape": "◯ Silvery Cyber Band",
        "art": "╭──( ◯ )──╮  Cincin Perak Berukir Neon",
        "daily_work_pct": 10,
        "voice_pct": 8,
        "game_win_pct": 2,
    },
    "amethyst": {
        "name": "Amethyst Cyber Ring",
        "emoji": "🔮",
        "price": 250000,
        "shape": "◈ Amethyst Hex Cut",
        "art": "╭──( ◈ )──╮  Permata Hex Ungu Bercahaya",
        "daily_work_pct": 20,
        "voice_pct": 12,
        "game_win_pct": 3,
    },
    "obsidian": {
        "name": "Obsidian Eclipse Ring",
        "emoji": "🖤",
        "price": 500000,
        "shape": "❖ Twin-Gem Obsidian",
        "art": "╭─◈( ❖ )◈─╮  Cincin Hitam Berlian Ganda",
        "daily_work_pct": 35,
        "voice_pct": 20,
        "game_win_pct": 4,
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
    },
    "mythic": {
        "name": "Mythic Infinity Ring",
        "emoji": "💎",
        "price": 5000000,
        "shape": "∞ Astral Infinity Prism",
        "art": "✧══( ∞ )══✧  Cincin Prisma Tak Terbatas",
        "daily_work_pct": 120,
        "voice_pct": 85,
        "game_win_pct": 12,
    },
    "divine": {
        "name": "Divine Seraphim Ring",
        "emoji": "🕊️",
        "price": 10000000,
        "shape": "✦ Seraphim Light Halo",
        "art": "═✧( 🪽 )✧═  Cincin Sayap Cahaya Surgawi",
        "daily_work_pct": 145,
        "voice_pct": 105,
        "game_win_pct": 14,
    },
    "astral": {
        "name": "Astral Nebula Ring",
        "emoji": "🌌",
        "price": 20000000,
        "shape": "✦ Cosmic Nebula Orbit",
        "art": "✦═( 🌌 )═✦  Cincin Orbit Nebula Kosmik",
        "daily_work_pct": 175,
        "voice_pct": 130,
        "game_win_pct": 16,
    },
    "transcendent": {
        "name": "Transcendent Void Ring",
        "emoji": "🔮",
        "price": 40000000,
        "shape": "◈ Dimensional Void Core",
        "art": "◈══( ⟁ )══◈  Cincin Penembus Dimensi Void",
        "daily_work_pct": 210,
        "voice_pct": 160,
        "game_win_pct": 18,
    },
    "primordial": {
        "name": "Primordial Genesis Ring",
        "emoji": "☄️",
        "price": 75000000,
        "shape": "☄ Genesis Solar Flame",
        "art": "☄═( ✺ )═☄  Cincin Api Penciptaan Purba",
        "daily_work_pct": 250,
        "voice_pct": 195,
        "game_win_pct": 20,
    },
    "sovereign": {
        "name": "Aether Sovereign Ring",
        "emoji": "⚜️",
        "price": 150000000,
        "shape": "⚜ Eternal Aether Crown",
        "art": "♛═✧( ⚜ )✧═♛  Mahkota Tertinggi ΛΞTHERBØT",
        "daily_work_pct": 300,
        "voice_pct": 240,
        "game_win_pct": 22,
    },
}

MARRIAGE_RING_ORDER = [
    "copper",
    "jade",
    "rose",
    "silver",
    "amethyst",
    "obsidian",
    "celestial",
    "eternal",
    "mythic",
    "divine",
    "astral",
    "transcendent",
    "primordial",
    "sovereign",
]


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


def get_ring_display_emoji(ring_key: str) -> str:
    """Ambil emotikon cincin: cincin termurah ('copper' 10rb) memakai emot 💍 biasa, lainnya emot beranimasi."""
    fallback = MARRIAGE_RINGS.get(ring_key, {}).get("emoji", "💍")
    if ring_key == "copper":
        return fallback
    try:
        from streak_emojis import get_ring_emoji
        return get_ring_emoji(ring_key, fallback)
    except Exception:
        return fallback


def _format_ring_effects(ring: dict) -> str:
    parts = [f"+{ring['daily_work_pct']}% Daily & Work"]
    if ring.get("voice_pct", 0) > 0:
        parts.append(f"+{ring['voice_pct']}% Voice Cash")
    if ring.get("game_win_pct", 0) > 0:
        parts.append(f"+{ring['game_win_pct']}% Peluang Game")
    return " • ".join(parts)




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


async def _animate_embed_frames(ctx, frames: list, final_embed: discord.Embed, delay: float = 0.35):
    if not frames:
        return await ctx.send(embed=final_embed)
    first_item = frames[0]
    first_delay, first_embed = first_item if isinstance(first_item, tuple) else (delay, first_item)
    msg = await ctx.send(embed=first_embed)
    prev_delay = first_delay
    for item in frames[1:]:
        cur_delay, frame_embed = item if isinstance(item, tuple) else (delay, item)
        await asyncio.sleep(prev_delay)
        try:
            await msg.edit(embed=frame_embed)
        except discord.HTTPException:
            break
        prev_delay = cur_delay
    await asyncio.sleep(prev_delay)
    try:
        await msg.edit(embed=final_embed)
    except discord.HTTPException:
        await ctx.send(embed=final_embed)
    return msg


RING_GIF_THEMES = {
    "copper": {"bg1": (24, 14, 10), "bg2": (68, 36, 22), "ring": (217, 142, 95), "gem": (251, 191, 146), "glow": (180, 105, 65)},
    "jade": {"bg1": (8, 24, 18), "bg2": (18, 64, 44), "ring": (134, 239, 172), "gem": (52, 211, 153), "glow": (16, 185, 129)},
    "rose": {"bg1": (28, 10, 22), "bg2": (74, 22, 52), "ring": (251, 207, 232), "gem": (244, 114, 182), "glow": (236, 72, 153)},
    "silver": {"bg1": (12, 16, 30), "bg2": (34, 46, 78), "ring": (203, 213, 225), "gem": (125, 211, 252), "glow": (148, 163, 184)},
    "amethyst": {"bg1": (16, 8, 32), "bg2": (56, 20, 96), "ring": (216, 180, 254), "gem": (192, 132, 252), "glow": (168, 85, 247)},
    "obsidian": {"bg1": (10, 8, 16), "bg2": (42, 12, 34), "ring": (161, 161, 170), "gem": (244, 63, 94), "glow": (190, 24, 93)},
    "celestial": {"bg1": (8, 16, 38), "bg2": (24, 44, 98), "ring": (186, 230, 253), "gem": (253, 224, 71), "glow": (56, 189, 248)},
    "eternal": {"bg1": (24, 12, 28), "bg2": (76, 34, 24), "ring": (253, 224, 71), "gem": (244, 114, 182), "glow": (250, 204, 21)},
    "mythic": {"bg1": (14, 8, 34), "bg2": (38, 18, 84), "ring": (165, 243, 252), "gem": (232, 121, 249), "glow": (56, 189, 248)},
    "divine": {"bg1": (10, 20, 38), "bg2": (28, 56, 98), "ring": (224, 242, 254), "gem": (125, 211, 252), "glow": (56, 189, 248)},
    "astral": {"bg1": (14, 8, 38), "bg2": (44, 18, 92), "ring": (196, 181, 253), "gem": (56, 189, 248), "glow": (129, 140, 248)},
    "transcendent": {"bg1": (18, 6, 32), "bg2": (62, 16, 86), "ring": (233, 213, 255), "gem": (192, 132, 252), "glow": (168, 85, 247)},
    "primordial": {"bg1": (28, 10, 10), "bg2": (78, 28, 14), "ring": (254, 215, 170), "gem": (251, 146, 60), "glow": (249, 115, 22)},
    "sovereign": {"bg1": (18, 12, 28), "bg2": (72, 48, 16), "ring": (254, 240, 138), "gem": (250, 204, 21), "glow": (234, 179, 8)},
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

        comp = Image.alpha_composite(static_img, layer).convert("RGB").quantize(colors=224, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=75, loop=0, optimize=False)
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
        ring["art"],
    )
    if buf is None:
        return None
    return discord.File(buf, filename=f"ring-{ring_key}.gif")


def _marry_serif_font(size: int, bold: bool = True):
    from PIL import ImageFont
    candidates = [
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _marry_circle_avatar(avatar_bytes: bytes | None, size: int, fallback_letter: str, accent_rgb: tuple[int, int, int]):
    from PIL import Image, ImageDraw, ImageOps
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
    draw.ellipse((0, 0, size - 1, size - 1), fill=(26, 12, 46, 255))
    f = _marry_serif_font(size // 2, True)
    ch = (fallback_letter or "?")[0].upper()
    bb = draw.textbbox((0, 0), ch, font=f)
    draw.text(((size - (bb[2] - bb[0])) // 2, (size - (bb[3] - bb[1])) // 2 - 4), ch, font=f, fill=accent_rgb + (255,))
    return out


def _draw_gothic_crown(d, cx: int, cy: int, scale: float, silver_col, purple_col, hi_col):
    s = scale
    pts = [
        (cx - int(32 * s), cy + int(12 * s)),
        (cx - int(38 * s), cy - int(10 * s)),
        (cx - int(22 * s), cy + int(2 * s)),
        (cx - int(14 * s), cy - int(18 * s)),
        (cx - int(5 * s), cy - int(2 * s)),
        (cx, cy - int(26 * s)),
        (cx + int(5 * s), cy - int(2 * s)),
        (cx + int(14 * s), cy - int(18 * s)),
        (cx + int(22 * s), cy + int(2 * s)),
        (cx + int(38 * s), cy - int(10 * s)),
        (cx + int(32 * s), cy + int(12 * s)),
    ]
    d.polygon(pts, fill=silver_col + (245,), outline=hi_col + (255,))
    # Inner dark velvet fill + base band
    d.rounded_rectangle((cx - int(32 * s), cy + int(8 * s), cx + int(32 * s), cy + int(15 * s)), radius=int(3 * s), fill=purple_col + (255,), outline=hi_col + (240,), width=1)
    # Crown tip gems
    for gx, gy in [(cx, cy - int(26 * s)), (cx - int(14 * s), cy - int(18 * s)), (cx + int(14 * s), cy - int(18 * s)), (cx - int(38 * s), cy - int(10 * s)), (cx + int(38 * s), cy - int(10 * s))]:
        r = max(2, int(3.2 * s))
        d.ellipse((gx - r, gy - r, gx + r, gy + r), fill=hi_col + (255,))
    # Center jewel
    jr = max(3, int(5 * s))
    d.polygon([(cx, cy - jr + int(2 * s)), (cx + jr, cy + int(2 * s)), (cx, cy + jr + int(2 * s)), (cx - jr, cy + int(2 * s))], fill=purple_col + (255,), outline=hi_col + (255,))


def _draw_beveled_banner(d, cx: int, cy: int, w: int, h: int, fill_col, border_col, hi_col):
    x1, x2 = cx - w // 2, cx + w // 2
    y1, y2 = cy - h // 2, cy + h // 2
    cut = h // 2
    pts = [
        (x1 + cut, y1),
        (x2 - cut, y1),
        (x2, cy),
        (x2 - cut, y2),
        (x1 + cut, y2),
        (x1, cy),
    ]
    d.polygon(pts, fill=fill_col, outline=border_col)
    inner_pts = [
        (x1 + cut + 2, y1 + 3),
        (x2 - cut - 2, y1 + 3),
        (x2 - 4, cy),
        (x2 - cut - 2, y2 - 3),
        (x1 + cut + 2, y2 - 3),
        (x1 + 4, cy),
    ]
    d.polygon(inner_pts, outline=hi_col)


def _draw_4pt_gem(d, cx: int, cy: int, r: int, col, hi_col):
    d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=col, outline=hi_col)
    ir = max(2, r // 2)
    d.polygon([(cx, cy - ir), (cx + ir, cy), (cx, cy + ir), (cx - ir, cy)], fill=hi_col)


def _draw_heart(d, cx: int, cy: int, s: int, col):
    d.ellipse((cx - s, cy - s, cx, cy), fill=col)
    d.ellipse((cx, cy - s, cx + s, cy), fill=col)
    d.polygon([(cx - s, cy - s // 3), (cx + s, cy - s // 3), (cx, cy + s + 1)], fill=col)


def _draw_dark_rose(d, cx: int, cy: int, scale: float, base_col, mid_col, hi_col):
    import math as _m
    for ring_i, (rad, col) in enumerate([(int(34 * scale), base_col), (int(24 * scale), mid_col), (int(14 * scale), hi_col)]):
        petals = 7 - ring_i
        for p in range(petals):
            ang = (p / petals) * 2 * _m.pi + ring_i * 0.5
            px = cx + int(_m.cos(ang) * rad * 0.55)
            py = cy + int(_m.sin(ang) * rad * 0.55)
            pr = int(rad * 0.65)
            d.ellipse((px - pr, py - pr, px + pr, py + pr), fill=col + (235,), outline=hi_col + (110,), width=1)
    d.ellipse((cx - int(6 * scale), cy - int(6 * scale), cx + int(6 * scale), cy + int(6 * scale)), fill=hi_col + (255,))


def _draw_3d_ring(d, cx: int, cy: int, r: int, thick: int, dark_col, mid_col, hi_col):
    d.ellipse((cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2), outline=dark_col + (230,), width=thick + 4)
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=mid_col + (255,), width=thick)
    d.arc((cx - r + 2, cy - r + 2, cx + r - 2, cy + r - 2), start=200, end=340, fill=hi_col + (245,), width=max(2, thick // 3))
    d.arc((cx - r + 2, cy - r + 2, cx + r - 2, cy + r - 2), start=20, end=135, fill=hi_col + (165,), width=max(2, thick // 4))


def _draw_dual_beveled_banner(d, cx: int, cy: int, w: int, h: int, fill_col, left_col, right_col):
    x1, x2 = cx - w // 2, cx + w // 2
    y1, y2 = cy - h // 2, cy + h // 2
    cut = h // 2
    pts = [(x1 + cut, y1), (x2 - cut, y1), (x2, cy), (x2 - cut, y2), (x1 + cut, y2), (x1, cy)]
    d.polygon(pts, fill=fill_col)
    # Left half border (violet) + Right half border (crimson)
    d.line([(cx, y1), (x1 + cut, y1), (x1, cy), (x1 + cut, y2), (cx, y2)], fill=left_col, width=2)
    d.line([(cx, y1), (x2 - cut, y1), (x2, cy), (x2 - cut, y2), (cx, y2)], fill=right_col, width=2)
    # Inner subtle trim
    d.line([(cx, y1 + 3), (x1 + cut + 2, y1 + 3), (x1 + 4, cy), (x1 + cut + 2, y2 - 3), (cx, y2 - 3)], fill=left_col[:3] + (140,), width=1)
    d.line([(cx, y1 + 3), (x2 - cut - 2, y1 + 3), (x2 - 4, cy), (x2 - cut - 2, y2 - 3), (cx, y2 - 3)], fill=right_col[:3] + (140,), width=1)


def _draw_crystal_heart(d, cx: int, cy: int, s: float, left_col, right_col, hi_col):
    # Faceted crystal heart outline + inner crystal facets
    pts = [
        (cx, cy - int(36 * s)),
        (cx - int(22 * s), cy - int(58 * s)),
        (cx - int(52 * s), cy - int(52 * s)),
        (cx - int(66 * s), cy - int(22 * s)),
        (cx - int(56 * s), cy + int(14 * s)),
        (cx, cy + int(62 * s)),
        (cx + int(56 * s), cy + int(14 * s)),
        (cx + int(66 * s), cy - int(22 * s)),
        (cx + int(52 * s), cy - int(52 * s)),
        (cx + int(22 * s), cy - int(58 * s)),
    ]
    d.polygon(pts, fill=(28, 14, 46, 130))
    # Left violet facet + Right crimson facet
    d.polygon([pts[0], pts[1], pts[2], pts[3], pts[4], pts[5]], fill=left_col + (48,), outline=left_col + (220,))
    d.polygon([pts[0], pts[9], pts[8], pts[7], pts[6], pts[5]], fill=right_col + (48,), outline=right_col + (220,))
    # Inner crystal facet lines
    d.line([pts[0], (cx, cy + int(62 * s))], fill=hi_col + (120,), width=1)
    d.line([pts[2], (cx, cy - int(8 * s)), pts[8]], fill=hi_col + (140,), width=1)
    d.line([pts[4], (cx, cy + int(22 * s)), pts[6]], fill=hi_col + (110,), width=1)
    # Satin bow at bottom tip of heart
    by = cy + int(58 * s)
    d.polygon([(cx, by), (cx - int(34 * s), by - int(14 * s)), (cx - int(28 * s), by + int(12 * s))], fill=left_col + (235,), outline=hi_col + (210,))
    d.polygon([(cx, by), (cx + int(34 * s), by - int(14 * s)), (cx + int(28 * s), by + int(12 * s))], fill=right_col + (235,), outline=hi_col + (210,))
    d.line([(cx - int(6 * s), by + int(4 * s)), (cx - int(42 * s), by + int(24 * s))], fill=left_col + (220,), width=4)
    d.line([(cx + int(6 * s), by + int(4 * s)), (cx + int(42 * s), by + int(24 * s))], fill=right_col + (220,), width=4)
    _draw_4pt_gem(d, cx, by, int(8 * s), (190, 60, 185, 255), hi_col + (255,))


def _draw_mini_crown_icon(d, cx: int, cy: int, col):
    pts = [(cx - 7, cy + 4), (cx - 8, cy - 3), (cx - 4, cy), (cx, cy - 5), (cx + 4, cy), (cx + 8, cy - 3), (cx + 7, cy + 4)]
    d.polygon(pts, fill=col)


def _draw_calendar_icon(d, cx: int, cy: int, col):
    d.rounded_rectangle((cx - 9, cy - 8, cx + 9, cy + 9), radius=2, outline=col, width=2)
    d.line([(cx - 9, cy - 3), (cx + 9, cy - 3)], fill=col, width=2)
    d.line([(cx - 4, cy - 10), (cx - 4, cy - 6)], fill=col, width=2)
    d.line([(cx + 4, cy - 10), (cx + 4, cy - 6)], fill=col, width=2)
    for dx in (-4, 0, 4):
        for dy in (1, 5):
            d.point((cx + dx, cy + dy), fill=col)


def _draw_infinity_icon(d, cx: int, cy: int, col):
    d.ellipse((cx - 12, cy - 5, cx, cy + 6), outline=col, width=2)
    d.ellipse((cx, cy - 5, cx + 12, cy + 6), outline=col, width=2)


def get_marry_template_path() -> str | None:
    candidates = [
        os.getenv("MARRY_TEMPLATE_PATH", "").strip(),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "marry_template.png"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "marry_template.png"),
        "assets/marry_template.png",
        "marry_template.png",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _render_marriage_from_template(
    tpl_path: str,
    proposer_name: str,
    target_name: str,
    ring_key: str,
    ring_name: str,
    av1_bytes: bytes | None = None,
    av2_bytes: bytes | None = None,
) -> io.BytesIO | None:
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 960, 540
    base = Image.open(tpl_path).convert("RGBA")
    if base.size != (W, H):
        base = base.resize((W, H), Image.Resampling.LANCZOS)

    # Palet dasar violet x crimson + aksen warna sesuai tier cincin
    theme = RING_GIF_THEMES.get(ring_key, RING_GIF_THEMES["silver"])
    t_gem = theme["gem"]
    t_glow = theme["glow"]
    v_hi = (218, 175, 255)
    c_hi = (255, 175, 210)
    silver_col = (224, 216, 244)
    silver_hi = (253, 250, 255)

    # 1. Avatar bulat presisi di dalam bingkai kiri & kanan template (960x540)
    av_d = 138
    av1_cx, av1_cy = 192, 229
    av2_cx, av2_cy = 770, 229
    av1 = _marry_circle_avatar(av1_bytes, av_d, proposer_name, v_hi)
    av2 = _marry_circle_avatar(av2_bytes, av_d, target_name, c_hi)
    base.paste(av1, (av1_cx - av_d // 2, av1_cy - av_d // 2), av1)
    base.paste(av2, (av2_cx - av_d // 2, av2_cy - av_d // 2), av2)

    ud = ImageDraw.Draw(base)

    def _fit_serif(txt: str, max_w: int, start_sz: int, min_sz: int = 10, bold: bool = True):
        s_txt = (txt or "Member").strip()
        for sz in range(start_sz, min_sz - 1, -1):
            f = _marry_serif_font(sz, bold)
            bb = ud.textbbox((0, 0), s_txt, font=f)
            if (bb[2] - bb[0]) <= max_w:
                return s_txt, f
        f = _marry_serif_font(min_sz, bold)
        trim = s_txt
        while len(trim) > 3:
            cand = trim[:-1] + "…"
            bb = ud.textbbox((0, 0), cand, font=f)
            if (bb[2] - bb[0]) <= max_w:
                return cand, f
            trim = trim[:-1]
        return s_txt, f

    def _glow_text(cx: int, cy: int, text: str, font, fill_col, glow_col):
        bb = ud.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = int(round(cx - tw / 2 - bb[0]))
        ty = int(round(cy - th / 2 - bb[1]))
        for ox, oy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            ud.text((tx + ox, ty + oy), text, font=font, fill=glow_col)
        ud.text((tx, ty), text, font=font, fill=fill_col)
        return tw

    # 2. Top Banner: JUST MARRIED + FOREVER TOGETHER
    jm_f = _marry_serif_font(31, True)
    _glow_text(W // 2, 86, "JUST MARRIED", jm_f, silver_hi + (255,), (160, 52, 220, 185))
    ft_f = _marry_serif_font(12, True)
    ft_w = _glow_text(W // 2, 121, "F O R E V E R   T O G E T H E R", ft_f, silver_col + (248,), (100, 35, 160, 155))
    _draw_4pt_gem(ud, W // 2 - ft_w // 2 - 14, 121, 4, v_hi + (250,), silver_hi + (255,))
    _draw_4pt_gem(ud, W // 2 + ft_w // 2 + 14, 121, 4, c_hi + (250,), silver_hi + (255,))

    # 3. Left & Right Nameplates (auto-fit tanpa potong kasar)
    for n_cx, raw_nm, n_glow, c_col in [
        (av1_cx, proposer_name, (140, 60, 235, 180), v_hi),
        (av2_cx, target_name, (225, 45, 115, 180), c_hi),
    ]:
        nm, nf = _fit_serif(raw_nm, max_w=112, start_sz=17, min_sz=11, bold=True)
        nw = _glow_text(n_cx, 328, nm, nf, silver_hi + (255,), n_glow)
        _draw_4pt_gem(ud, n_cx - nw // 2 - 13, 328, 3, c_col + (255,), silver_hi + (255,))
        _draw_mini_crown_icon(ud, n_cx + nw // 2 + 14, 328, c_col + (248,))

    # 4. Couple Nameplate tengah ("Vodzyn & AetherQueen") dengan auto-fit
    c1_raw = (proposer_name or "Partner 1").strip()
    c2_raw = (target_name or "Partner 2").strip()
    cf = _marry_serif_font(28, True)
    for sz in range(28, 15, -1):
        cand_f = _marry_serif_font(sz, True)
        w1_t = ud.textbbox((0, 0), c1_raw, font=cand_f)[2]
        wa_t = ud.textbbox((0, 0), "  &  ", font=cand_f)[2]
        w2_t = ud.textbbox((0, 0), c2_raw, font=cand_f)[2]
        if w1_t + wa_t + w2_t <= 336:
            cf = cand_f
            break
    b1 = ud.textbbox((0, 0), c1_raw, font=cf)
    ba = ud.textbbox((0, 0), "  &  ", font=cf)
    b2 = ud.textbbox((0, 0), c2_raw, font=cf)
    w1, wa, w2 = b1[2] - b1[0], ba[2] - ba[0], b2[2] - b2[0]
    th_c = max(b1[3] - b1[1], b2[3] - b2[1])
    tot_w = w1 + wa + w2
    sx = (W - tot_w) // 2
    cy_cp = int(round(368 - th_c / 2 - b1[1]))
    ud.text((sx + 1, cy_cp + 1), c1_raw, font=cf, fill=(130, 55, 220, 195))
    ud.text((sx, cy_cp), c1_raw, font=cf, fill=silver_hi + (255,))
    ud.text((sx + w1, cy_cp), "  &  ", font=cf, fill=t_gem + (255,))
    ud.text((sx + w1 + wa + 1, cy_cp + 1), c2_raw, font=cf, fill=(220, 45, 110, 195))
    ud.text((sx + w1 + wa, cy_cp), c2_raw, font=cf, fill=silver_hi + (255,))

    # Subtitle "Eternal Love" di sela antara banner pasangan & info bar
    sf = _marry_serif_font(12, True)
    sw = _glow_text(W // 2, 403, "Eternal Love", sf, silver_col + (248,), (140, 45, 190, 165))
    _draw_heart(ud, W // 2 - sw // 2 - 14, 404, 4, v_hi + (248,))
    _draw_heart(ud, W // 2 + sw // 2 + 14, 404, 4, c_hi + (248,))

    # 5. 3-Column Info Bar (sejajar pembatas template x=375 & x=585, y_center=438)
    info_y = 438
    date_str = now_utc().astimezone(JAKARTA).strftime("%d %b %Y")
    lbl_f = _marry_serif_font(10, False)
    val_f = _marry_serif_font(13, True)

    _draw_calendar_icon(ud, 232, info_y, v_hi + (248,))
    ud.text((252, info_y - 14), "Married Since", font=lbl_f, fill=silver_col + (218,))
    ud.text((252, info_y + 1), date_str, font=val_f, fill=silver_hi + (255,))

    _draw_infinity_icon(ud, 416, info_y, silver_hi + (248,))
    ud.text((440, info_y - 14), "Together Forever", font=lbl_f, fill=silver_col + (218,))
    ud.text((440, info_y + 1), "Until Eternity", font=val_f, fill=silver_hi + (255,))

    _draw_heart(ud, 618, info_y, 7, t_gem + (250,))
    ud.text((636, info_y - 14), "Ring Tier", font=lbl_f, fill=silver_col + (218,))
    rt_txt, rt_f = _fit_serif(ring_name.replace(" Ring", ""), max_w=118, start_sz=13, min_sz=10, bold=True)
    ud.text((636, info_y + 1), rt_txt, font=rt_f, fill=t_gem + (255,))

    # 6. Soft dark backdrop pill agar quote bawah tetap kontras & terbaca tajam
    q_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(q_overlay).rounded_rectangle(
        (292, 466, W - 292, 509), radius=14, fill=(10, 5, 22, 172), outline=t_glow + (95,), width=1
    )
    base = Image.alpha_composite(base, q_overlay)
    ud = ImageDraw.Draw(base)

    qf = _marry_serif_font(12, False)
    _glow_text(W // 2, 479, '"No matter what happens,', qf, silver_hi + (242,), (80, 28, 128, 150))
    qw2 = _glow_text(W // 2 - 6, 496, "I'll always be by your side.\"", qf, silver_hi + (242,), (80, 28, 128, 150))
    _draw_heart(ud, W // 2 + qw2 // 2 + 8, 497, 4, t_gem + (250,))

    # 7. Efek Animasi Premium (Rotating Avatar Auras, Comet Halo Trails, Falling Petals, Tier Sparkles)
    frames = []
    num_frames = 12
    cx, cy = W // 2, 224
    for idx in range(num_frames):
        t = idx / num_frames
        phase = t * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Soft breathing glow halo di belakang hati tengah (mengikuti warna tier cincin)
        glow_l = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_l)
        gr = int(78 + 14 * pulse)
        gd.ellipse((cx - gr, cy - gr, cx + gr, cy + gr), fill=t_glow + (int(28 + 26 * pulse),))
        glow_l = glow_l.filter(ImageFilter.GaussianBlur(24))
        layer = Image.alpha_composite(layer, glow_l)
        d = ImageDraw.Draw(layer)

        # Rotating energy arcs & comet glints di sekeliling avatar kiri & kanan
        for acx, acy, acol, dir_a in [(av1_cx, av1_cy, v_hi, 1), (av2_cx, av2_cy, c_hi, -1)]:
            r_ring = 72
            start_deg = (idx * 30 * dir_a) % 360
            d.arc((acx - r_ring, acy - r_ring, acx + r_ring, acy + r_ring), start=start_deg, end=start_deg + 72, fill=acol + (int(165 + 75 * pulse),), width=3)
            d.arc((acx - r_ring, acy - r_ring, acx + r_ring, acy + r_ring), start=start_deg + 180, end=start_deg + 240, fill=silver_hi + (int(110 + 70 * pulse),), width=2)
            # Orbiting tiny diamond glint on avatar ring
            ang_av = phase * dir_a
            gx_a = acx + int(r_ring * math.cos(ang_av))
            gy_a = acy + int(r_ring * math.sin(ang_av))
            d.polygon([(gx_a, gy_a - 5), (gx_a + 4, gy_a), (gx_a, gy_a + 5), (gx_a - 4, gy_a)], fill=silver_hi + (245,))

        # Dual tilted orbital comet trails around center crystal heart
        for tilt, rx, ry, dir_s, gcol in [(-0.26, 128, 38, 1, v_hi), (0.24, 120, 34, -1, t_gem)]:
            for trail_i in range(6):
                oa = phase * dir_s - trail_i * 0.14 * dir_s
                ohx, ohy = rx * math.cos(oa), ry * math.sin(oa)
                opx = cx + int(ohx * math.cos(tilt) - ohy * math.sin(tilt))
                opy = cy + int(ohx * math.sin(tilt) + ohy * math.cos(tilt))
                alpha_t = max(35, 240 - trail_i * 38)
                rad_t = max(1, 5 - trail_i // 2)
                fill_t = silver_hi + (alpha_t,) if trail_i == 0 else gcol + (alpha_t,)
                d.ellipse((opx - rad_t, opy - rad_t, opx + rad_t, opy + rad_t), fill=fill_t)
                if trail_i == 0:
                    d.ellipse((opx - 8, opy - 8, opx + 8, opy + 8), outline=gcol + (180,), width=1)

        # Falling gothic rose petals di kedua sisi (ungu kiri, merah-pink kanan)
        for pi, (px_b, ph, pcol) in enumerate([
            (58, 0.0, v_hi), (125, 2.3, (168, 85, 247)), (310, 1.1, v_hi),
            (650, 0.6, c_hi), (835, 2.8, (244, 63, 94)), (900, 4.1, c_hi),
        ]):
            prog = (t + ph / (2 * math.pi)) % 1.0
            px = px_b + int(math.sin(phase + pi) * 14)
            py = int(18 + prog * (H - 42))
            d.polygon([(px, py - 5), (px + 5, py), (px + 1, py + 6), (px - 4, py + 2)], fill=pcol + (int(165 + 65 * math.sin(prog * math.pi)),))

        # Twinkling 4-point star flares
        for sx, sy, ph, base_sp in [
            (286, 86, 0.0, 9), (W - 286, 86, 1.6, 9),
            (322, 188, 2.6, 8), (W - 322, 188, 4.2, 8),
            (192, 376, 1.0, 6), (W - 192, 376, 3.2, 6),
            (cx, 134, 2.0, 7),
        ]:
            sp = max(2, int(base_sp * (0.35 + 0.65 * (0.5 + 0.5 * math.sin(phase * 2 + ph)))))
            d.polygon([
                (sx, sy - sp), (sx + 2, sy - 2), (sx + sp, sy), (sx + 2, sy + 2),
                (sx, sy + sp), (sx - 2, sy + 2), (sx - sp, sy), (sx - 2, sy - 2),
            ], fill=silver_hi + (245,))

        comp = Image.alpha_composite(base, layer).convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=72, loop=0, optimize=False)
    buf.seek(0)
    return buf

def _render_marriage_gif_sync(
    proposer_name: str,
    target_name: str,
    ring_key: str,
    ring_name: str,
    av1_bytes: bytes | None = None,
    av2_bytes: bytes | None = None,
) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return None

    tpl_path = get_marry_template_path()
    if tpl_path:
        try:
            return _render_marriage_from_template(
                tpl_path, proposer_name, target_name, ring_key, ring_name, av1_bytes, av2_bytes
            )
        except Exception as err:
            logger.warning("Marry template render failed, fallback ke procedural: %s", err)

    W, H = 880, 495
    # Dual-Tone Royal Gothic Palette: Violet (Left) x Crimson-Rose (Right)
    v_dark = (36, 12, 74)
    v_mid = (138, 52, 245)
    v_hi = (212, 165, 255)
    c_dark = (74, 10, 36)
    c_mid = (232, 36, 98)
    c_hi = (255, 170, 205)
    silver_col = (210, 202, 232)
    silver_hi = (250, 245, 255)

    # 1. Deep Dual-Tone Gothic Cathedral Backdrop
    bg = Image.new("RGBA", (W, H), (8, 4, 16, 255))
    bd = ImageDraw.Draw(bg)
    for x in range(W):
        tx = x / (W - 1)
        r_c = int(12 + 16 * tx)
        g_c = int(5 + 2 * (1 - abs(tx - 0.5) * 2))
        b_c = int(28 - 10 * tx)
        bd.line([(x, 0), (x, H)], fill=(r_c, g_c, b_c, 255))

    # Cathedral pointed arches silhouette in background
    arch_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arch_layer)
    for ax in (130, 310, 570, 750):
        acol = v_mid if ax < W // 2 else c_mid
        ad.arc((ax - 75, 28, ax + 75, 260), start=180, end=360, fill=acol + (42,), width=3)
        ad.line([(ax - 75, 144), (ax - 75, 390)], fill=acol + (32,), width=3)
        ad.line([(ax + 75, 144), (ax + 75, 390)], fill=acol + (32,), width=3)
    bg = Image.alpha_composite(bg, arch_layer)

    # Dual radial ambient spotlights (Violet Left, Crimson Right, Blended Center)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-40, 10, 310, 340), fill=v_mid + (95,))
    gd.ellipse((W - 310, 10, W + 40, 340), fill=c_mid + (95,))
    gd.ellipse((W // 2 - 190, 55, W // 2 + 190, 330), fill=(175, 45, 185, 85))
    gd.ellipse((W // 2 - 310, H - 110, W // 2 + 310, H + 45), fill=(175, 50, 195, 115))
    glow = glow.filter(ImageFilter.GaussianBlur(42))
    bg = Image.alpha_composite(bg, glow)

    # 2. Static Ornate Frame, Chains, Curtains, Crystals, Roses, Ribbons, Stage, Avatars, Banners
    ui = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ud = ImageDraw.Draw(ui)

    # Side velvet curtains + hanging metallic chains
    ud.polygon([(0, 0), (110, 0), (58, 220), (0, 260)], fill=v_dark + (210,), outline=v_mid + (120,))
    ud.polygon([(W, 0), (W - 110, 0), (W - 58, 220), (W, 260)], fill=c_dark + (210,), outline=c_mid + (120,))
    for step in range(8):
        lx, ly = 16 + step * 14, 14 + step * 13
        ud.ellipse((lx - 6, ly - 4, lx + 6, ly + 4), outline=v_hi + (195,), width=2)
        rx_c = W - 16 - step * 14
        ud.ellipse((rx_c - 6, ly - 4, rx_c + 6, ly + 4), outline=c_hi + (195,), width=2)

    # Glowing podium stage at bottom
    ud.ellipse((140, H - 64, W - 140, H + 18), fill=(22, 10, 42, 240), outline=v_hi + (185,), width=2)
    ud.ellipse((210, H - 48, W - 210, H + 8), fill=(32, 12, 52, 245), outline=c_hi + (165,), width=1)
    ud.line([(160, H - 34), (W // 2, H - 34)], fill=v_mid + (215,), width=2)
    ud.line([(W // 2, H - 34), (W - 160, H - 34)], fill=c_mid + (215,), width=2)

    # Flowing dual-tone satin ribbons
    ud.polygon([(0, H - 64), (195, H - 22), (270, H), (0, H)], fill=(86, 26, 155, 220), outline=v_hi + (170,))
    ud.polygon([(W, H - 64), (W - 195, H - 22), (W - 270, H), (W, H)], fill=(148, 18, 62, 220), outline=c_hi + (170,))

    # Amethyst (left) & Ruby-Rose (right) crystal shards
    for pts in [
        [(14, H - 96), (48, H - 170), (74, H - 102), (34, H - 52)],
        [(54, H - 68), (88, H - 134), (112, H - 72), (72, H - 36)],
    ]:
        ud.polygon(pts, fill=(130, 48, 240, 225), outline=v_hi + (225,))
    for pts in [
        [(W - 14, H - 96), (W - 48, H - 170), (W - 74, H - 102), (W - 34, H - 52)],
        [(W - 54, H - 68), (W - 88, H - 134), (W - 112, H - 72), (W - 72, H - 36)],
    ]:
        ud.polygon(pts, fill=(220, 32, 88, 225), outline=c_hi + (225,))

    # Gothic Roses (Purple Left, Crimson Right)
    _draw_dark_rose(ud, 72, H - 66, 1.25, (34, 12, 64), (78, 26, 145), v_hi)
    _draw_dark_rose(ud, 136, H - 36, 0.78, (28, 10, 54), (66, 22, 125), v_hi)
    _draw_dark_rose(ud, W - 72, H - 66, 1.25, (64, 10, 28), (150, 22, 62), c_hi)
    _draw_dark_rose(ud, W - 136, H - 36, 0.78, (54, 8, 24), (125, 18, 52), c_hi)

    # Top Royal Crown + JUST MARRIED + FOREVER TOGETHER
    _draw_dual_beveled_banner(ud, W // 2, 62, 430, 42, (16, 8, 30, 242), v_hi + (235,), c_hi + (235,))
    _draw_gothic_crown(ud, W // 2, 26, 0.96, silver_col, (160, 55, 225), silver_hi)
    jm_txt = "JUST MARRIED"
    jm_f = _marry_serif_font(22, True)
    jb = ud.textbbox((0, 0), jm_txt, font=jm_f)
    jw = jb[2] - jb[0]
    ud.text(((W - jw) // 2, 49), jm_txt, font=jm_f, fill=silver_hi + (255,))
    _draw_heart(ud, (W - jw) // 2 - 22, 62, 6, v_hi + (255,))
    _draw_heart(ud, (W + jw) // 2 + 22, 62, 6, c_hi + (255,))

    sub_txt = "FOREVER  TOGETHER"
    sf = _marry_serif_font(12, True)
    sb = ud.textbbox((0, 0), sub_txt, font=sf)
    sw = sb[2] - sb[0]
    _draw_dual_beveled_banner(ud, W // 2, 88, sw + 70, 20, (14, 7, 26, 230), v_mid + (190,), c_mid + (190,))
    ud.text(((W - sw) // 2, 82), sub_txt, font=sf, fill=silver_col + (245,))

    # Left & Right Avatars with Ornate Dual-Tone Frames, Crowns, Roses & Nameplates
    av_size = 136
    av1_x, av1_y = 84, 126
    av2_x, av2_y = W - 84 - av_size, 126
    av1 = _marry_circle_avatar(av1_bytes, av_size, proposer_name, v_hi)
    av2 = _marry_circle_avatar(av2_bytes, av_size, target_name, c_hi)
    ui.paste(av1, (av1_x, av1_y), av1)
    ui.paste(av2, (av2_x, av2_y), av2)

    nf = _marry_serif_font(17, True)
    for idx_av, (ax, raw_name, m_col, h_col) in enumerate([
        (av1_x, proposer_name, v_mid, v_hi),
        (av2_x, target_name, c_mid, c_hi),
    ]):
        acx = ax + av_size // 2
        acy = av1_y + av_size // 2
        ud.ellipse((ax - 7, av1_y - 7, ax + av_size + 7, av1_y + av_size + 7), outline=h_col + (245,), width=4)
        ud.ellipse((ax - 12, av1_y - 12, ax + av_size + 12, av1_y + av_size + 12), outline=m_col + (210,), width=2)
        _draw_gothic_crown(ud, acx, av1_y - 20, 0.68, h_col, m_col, silver_hi)
        _draw_4pt_gem(ud, ax - 10, acy, 7, m_col + (255,), silver_hi + (255,))
        _draw_4pt_gem(ud, ax + av_size + 10, acy, 7, m_col + (255,), silver_hi + (255,))

        # Accent mini rose on outer bottom edge of avatar
        rose_x = ax + 10 if idx_av == 0 else ax + av_size - 10
        _draw_dark_rose(ud, rose_x, av1_y + av_size - 10, 0.56, v_dark if idx_av == 0 else c_dark, m_col, h_col)

        # Beveled nameplate banner
        nm = raw_name[:13]
        nb = ud.textbbox((0, 0), nm, font=nf)
        nw = nb[2] - nb[0]
        bw = max(nw + 84, 174)
        ny = av1_y + av_size + 28
        _draw_dual_beveled_banner(ud, acx, ny, bw, 34, (14, 8, 28, 242), h_col + (235,), m_col + (235,))
        ud.text((acx - nw // 2, ny - 10), nm, font=nf, fill=silver_hi + (255,))
        _draw_4pt_gem(ud, acx - nw // 2 - 16, ny, 5, m_col + (255,), silver_hi + (255,))
        _draw_mini_crown_icon(ud, acx + nw // 2 + 18, ny, h_col + (245,))

    # Center Crystal Heart + Crown above rings
    _draw_crystal_heart(ud, W // 2, 192, 1.12, v_mid, c_mid, silver_hi)
    _draw_gothic_crown(ud, W // 2, 118, 0.78, silver_col, (175, 52, 215), silver_hi)

    # Couple Nameplate ("VodZyn & Laura")
    c_left = proposer_name[:13]
    c_right = target_name[:13]
    cf = _marry_serif_font(27, True)
    lb = ud.textbbox((0, 0), c_left, font=cf)
    ab = ud.textbbox((0, 0), " & ", font=cf)
    rb = ud.textbbox((0, 0), c_right, font=cf)
    lw, aw, rw = lb[2] - lb[0], ab[2] - ab[0], rb[2] - rb[0]
    tot_cw = lw + aw + rw
    _draw_dual_beveled_banner(ud, W // 2, 314, max(tot_cw + 92, 360), 44, (14, 8, 28, 242), v_hi + (235,), c_hi + (235,))
    cx_start = (W - tot_cw) // 2
    ud.text((cx_start, 298), c_left, font=cf, fill=silver_hi + (255,))
    ud.text((cx_start + lw, 298), " & ", font=cf, fill=(248, 115, 195, 255))
    ud.text((cx_start + lw + aw, 298), c_right, font=cf, fill=silver_hi + (255,))

    # Subtitle "Eternal Love"
    el_txt = "Eternal Love"
    ef = _marry_serif_font(13, True)
    eb = ud.textbbox((0, 0), el_txt, font=ef)
    ew = eb[2] - eb[0]
    ud.text(((W - ew) // 2, 344), el_txt, font=ef, fill=silver_col + (240,))
    _draw_heart(ud, (W - ew) // 2 - 14, 352, 4, v_hi + (245,))
    _draw_heart(ud, (W + ew) // 2 + 14, 352, 4, c_hi + (245,))

    # 3-Column Info Bar (Married Since | Together Forever | Ring Tier)
    info_y = 392
    _draw_dual_beveled_banner(ud, W // 2, info_y, 560, 44, (14, 8, 28, 242), v_hi + (225,), c_hi + (225,))
    ud.line([(W // 2 - 96, info_y - 16), (W // 2 - 96, info_y + 16)], fill=silver_col + (110,), width=1)
    ud.line([(W // 2 + 96, info_y - 16), (W // 2 + 96, info_y + 16)], fill=silver_col + (110,), width=1)

    date_str = now_utc().astimezone(JAKARTA).strftime("%d %b %Y")
    lbl_f = _marry_serif_font(10, False)
    val_f = _marry_serif_font(12, True)

    # Col 1: Married Since
    _draw_calendar_icon(ud, W // 2 - 235, info_y, v_hi + (245,))
    ud.text((W // 2 - 216, info_y - 14), "Married Since", font=lbl_f, fill=silver_col + (210,))
    ud.text((W // 2 - 216, info_y + 1), date_str, font=val_f, fill=silver_hi + (255,))

    # Col 2: Together Forever
    _draw_infinity_icon(ud, W // 2 - 58, info_y, silver_hi + (245,))
    ud.text((W // 2 - 34, info_y - 14), "Together Forever", font=lbl_f, fill=silver_col + (210,))
    ud.text((W // 2 - 34, info_y + 1), "Until Eternity", font=val_f, fill=silver_hi + (255,))

    # Col 3: Ring Tier
    _draw_heart(ud, W // 2 + 126, info_y, 7, c_hi + (250,))
    ud.text((W // 2 + 144, info_y - 14), "Ring Tier", font=lbl_f, fill=silver_col + (210,))
    ud.text((W // 2 + 144, info_y + 1), ring_name.replace(" Ring", "")[:19], font=val_f, fill=silver_hi + (255,))

    # Romantic Quote at Bottom
    qf = _marry_serif_font(12, False)
    q1 = '"No matter what happens,'
    q2 = "I'll always be by your side.\""
    q1b = ud.textbbox((0, 0), q1, font=qf)
    q2b = ud.textbbox((0, 0), q2, font=qf)
    ud.text(((W - (q1b[2] - q1b[0])) // 2, 424), q1, font=qf, fill=silver_col + (235,))
    ud.text(((W - (q2b[2] - q2b[0])) // 2 - 6, 440), q2, font=qf, fill=silver_col + (235,))
    _draw_heart(ud, (W + (q2b[2] - q2b[0])) // 2 + 6, 447, 4, v_hi + (245,))
    _draw_4pt_gem(ud, W // 2, H - 22, 11, (190, 55, 225, 255), silver_hi + (255,))

    static_img = Image.alpha_composite(bg, ui)

    # 3. Animated Layer (Dual Orbital Halos, 3D Interlocking Rings, Falling Petals, Sparkles)
    frames = []
    num_frames = 14
    cx, cy = W // 2, 188

    for idx in range(num_frames):
        t = idx / num_frames
        phase = t * 2 * math.pi
        pulse = 0.5 + 0.5 * math.sin(phase)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Dual tilted orbital halos (Violet & Crimson)
        for tilt, hcol, rx, ry in [(-0.34, v_mid, 108, 32), (0.28, c_mid, 102, 28)]:
            pts_h = []
            for hi in range(37):
                ha = (hi / 36) * 2 * math.pi
                hx, hy = rx * math.cos(ha), ry * math.sin(ha)
                pts_h.append((cx + int(hx * math.cos(tilt) - hy * math.sin(tilt)), cy + int(hx * math.sin(tilt) + hy * math.cos(tilt))))
            d.line(pts_h, fill=hcol + (int(155 + 90 * pulse),), width=3)

        # Interlocking 3D rings (Violet-Silver Left & Crimson-Rose Right)
        _draw_3d_ring(d, cx - 22, cy, 36, 10, (75, 45, 130), (195, 175, 245), silver_hi)
        _draw_3d_ring(d, cx + 22, cy, 36, 10, (125, 22, 65), (242, 115, 165), c_hi)

        # Orbiting sparkles along both halos
        for tilt, rx, ry, dir_s, scol in [(-0.34, 108, 32, 1, v_hi), (0.28, 102, 28, -1, c_hi)]:
            oa = phase * dir_s
            ohx, ohy = rx * math.cos(oa), ry * math.sin(oa)
            opx = cx + int(ohx * math.cos(tilt) - ohy * math.sin(tilt))
            opy = cy + int(ohx * math.sin(tilt) + ohy * math.cos(tilt))
            d.ellipse((opx - 5, opy - 5, opx + 5, opy + 5), fill=silver_hi + (255,))

        # Falling rose petals (purple left, crimson right)
        for pi, (px_b, ph, pcol) in enumerate([
            (180, 0.0, v_mid), (290, 2.1, v_hi), (590, 1.2, c_mid), (710, 3.8, c_hi),
        ]):
            prog = (t + ph / (2 * math.pi)) % 1.0
            px = px_b + int(math.sin(phase + pi) * 14)
            py = int(30 + prog * (H - 70))
            d.polygon([(px, py - 5), (px + 5, py), (px + 1, py + 6), (px - 4, py + 2)], fill=pcol + (210,))

        # Twinkling 4-point star flares
        for sx, sy, ph, base_sp in [
            (72, 92, 0.0, 9), (W - 72, 92, 1.5, 9),
            (290, 140, 2.4, 7), (W - 290, 140, 3.9, 7),
            (175, 360, 0.8, 7), (W - 175, 360, 4.4, 7),
        ]:
            sp = max(3, int(base_sp * (0.45 + 0.55 * math.sin(phase * 2 + ph))))
            d.polygon([(sx, sy - sp), (sx + 2, sy - 2), (sx + sp, sy), (sx + 2, sy + 2), (sx, sy + sp), (sx - 2, sy + 2), (sx - sp, sy), (sx - 2, sy - 2)], fill=silver_hi + (245,))

        comp = Image.alpha_composite(static_img, layer).convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        frames.append(comp)

    buf = io.BytesIO()
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=70, loop=0, optimize=False)
    buf.seek(0)
    return buf

async def generate_marriage_gif(
    proposer_name: str,
    target_name: str,
    ring_key: str,
    av1_bytes: bytes | None = None,
    av2_bytes: bytes | None = None,
) -> discord.File | None:
    ring = MARRIAGE_RINGS.get(ring_key, MARRIAGE_RINGS["silver"])
    buf = await asyncio.to_thread(
        _render_marriage_gif_sync,
        proposer_name,
        target_name,
        ring_key,
        ring["name"],
        av1_bytes,
        av2_bytes,
    )
    if buf is None:
        return None
    return discord.File(buf, filename=f"marry-{ring_key}.gif")

HELP_CATEGORIES = [
    ("overview", "🏠 Help Center", "Halaman utama panduan ΛΞTHERBØT.", []),
    ("profile_social", "👤 Profile & Social", "Profil, level, streak, pernikahan, dan reputasi.", [
        "profile", "bio", "title", "rep", "menu", "voicetime", "leaderboard", "levelreward",
        "badges", "streak", "topstreak", "marry", "couple", "date", "rings", "upgradering", "divorce"
    ]),
    ("economy_trading", "💎 Economy & Trading", "Saldo AETH, harian, bank, saham, quest, dan barter.", [
        "balance", "daily", "work", "spin", "deposit", "withdraw", "send", "richest",
        "quest", "contract", "stock", "trade", "barter", "gamestats", "transactions", "economy"
    ]),
    ("fishing_museum", "🎣 Fishing & Museum", "Mancing, koleksi ikan, cuaca, event, dan crafting.", [
        "fish", "sellfish", "codex", "museum", "topmuseum", "cuaca", "goldenhour", "seasonlb",
        "craft", "records"
    ]),
    ("games_events", "🎮 Mini Games & Events", "Permainan AETH, crate, clan, lelang, dan turnamen.", [
        "crate", "medali", "lelang", "turnamen", "clan", "pass", "coinflip", "dice",
        "roulette", "slot", "blackjack", "duel", "trivia", "drop"
    ]),
    ("shop_inventory", "🛍️ Shop & Inventory", "Toko item, pembelian, tas, dan toko ikan.", [
        "shop", "buy", "inventory", "toko"
    ]),
    ("server_community", "🌐 Server & Community", "Sambutan, voice sementara, polling, AFK, dan saran.", [
        "welcome", "goodbye", "intro", "tempvoice", "rolepanel", "afk", "birthday",
        "poll", "pollclose", "suggest", "donation", "serverstats", "status"
    ]),
    ("admin_mod", "🛡️ Admin & Moderation", "Pengaturan server, moderasi, audit, dan channel event.", [
        "server", "serverconfig", "announce", "buildserver", "stylechannels", "announceupdate", "updatechannel", "ticketadmin",
        "suggestadmin", "donationadmin", "setprefix", "audit", "voicerole", "setbosschannel", "settradechannel"
    ]),
    ("ticket_giveaway", "🎁 Ticket & Giveaway", "Sistem tiket bantuan dan giveaway server.", [
        "ticket", "gstart", "gend", "greroll", "glist"
    ]),
]

HELP_SLIDE_CATEGORIES = [c for c in HELP_CATEGORIES if c[0] != "overview"]
HELP_COMMANDS_PER_PAGE = 6

# Cache pemetaan command -> kategori sekali saat load agar pencarian ringan
_HELP_CMD_TO_CAT: dict[str, str] = {
    name: label
    for _, label, _, names in HELP_SLIDE_CATEGORIES
    for name in names
}

_HELP_CMD_EMOJI: dict[str, str] = {
    "profile": "👤", "bio": "📝", "title": "🏷️", "rep": "🌟", "menu": "🧭",
    "voicetime": "🎙️", "leaderboard": "🏆", "levelreward": "🎖️", "badges": "🏅",
    "streak": "🔥", "topstreak": "👑", "marry": "💍", "couple": "💞", "date": "🌹",
    "rings": "💎", "upgradering": "✨", "divorce": "💔",
    "balance": "🏦", "daily": "💰", "work": "💼", "spin": "🎡", "deposit": "📥",
    "withdraw": "📤", "send": "💸", "richest": "🤑", "quest": "📜", "contract": "📋",
    "stock": "📈", "trade": "🤝", "barter": "🔄", "gamestats": "📊", "transactions": "🧾",
    "economy": "💎",
    "fish": "🎣", "sellfish": "🪙", "codex": "📘", "museum": "🏛️", "topmuseum": "🥇",
    "cuaca": "🌦️", "goldenhour": "🌅", "seasonlb": "📅", "craft": "🛠️", "records": "📌",
    "crate": "📦", "medali": "🥇", "lelang": "🔨", "turnamen": "🏟️", "clan": "🛡️",
    "pass": "🎫", "coinflip": "🪙", "dice": "🎲", "roulette": "🎯", "slot": "🎰",
    "blackjack": "🃏", "duel": "⚔️", "trivia": "🧠", "drop": "🎁",
    "shop": "🛍️", "buy": "🛒", "inventory": "🎒", "toko": "🏪",
    "welcome": "👋", "goodbye": "🚪", "intro": "🪪", "tempvoice": "🔊", "rolepanel": "🎭",
    "afk": "💤", "birthday": "🎂", "poll": "📊", "pollclose": "🔒", "suggest": "💡",
    "serverstats": "📈", "status": "ℹ️",
    "buildserver": "🏗️", "stylechannels": "🎨", "announceupdate": "📢", "updatechannel": "🛠️",
    "ticketadmin": "🎫", "suggestadmin": "📋", "setprefix": "⌨️", "audit": "🔍",
    "voicerole": "🎙️", "autodetect": "🤖", "modstats": "📉", "strikes": "⚠️",
    "modhistory": "🗂️", "resetstrike": "🧹", "setbosschannel": "👹", "settradechannel": "🤝",
    "ticket": "🎫", "gstart": "🎉", "gend": "⏹️", "greroll": "🔁", "glist": "📄",
}

_HELP_SLASH_ONLY_DESC: dict[str, str] = {
    "welcome": "Atur pesan selamat datang member baru.",
    "goodbye": "Atur pesan perpisahan member keluar.",
    "donation": "Dashboard Donation Nexus, leaderboard top donatur, & riwayat donasi.",
    "donationadmin": "[Admin/Owner] Kelola channel, URL support, provider, & antrean Donation Nexus.",
    "announce": "[Admin] Buat pengumuman dengan form modern (pilih channel, gambar, & tombol link).",
    "serverconfig": "[Admin] Setup, cek status, perbaiki, atau reset konfigurasi channel server.",
}


def _get_help_slash_names(bot_instance: commands.Bot) -> set[str]:
    tree = getattr(bot_instance, "tree", None)
    if tree is None:
        return set()
    try:
        return {c.name for c in tree.get_commands()}
    except Exception:
        return set()


def _infer_help_permission(cmd: commands.Command | None) -> str:
    if cmd is None:
        return "Member"
    checks = getattr(cmd, "checks", []) or []
    src_names = " ".join(getattr(ch, "__qualname__", "") + " " + getattr(ch, "__name__", "") for ch in checks).lower()
    doc = (cmd.help or cmd.short_doc or "").lower()
    if "owner" in src_names or "[dev" in doc or "developer" in doc:
        return "Owner / Developer"
    if "admin" in src_names or "[admin" in doc or "administrator" in doc:
        return "Administrator / Manage Server"
    if "mod" in src_names or "manage_guild" in doc:
        return "Moderator / Manage Server"
    return "Semua Member"


def _get_valid_category_commands(bot_instance: commands.Bot, category_key: str) -> list[tuple[str, commands.Command | None, bool]]:
    """Kembalikan daftar (nama, objek_command_prefix_atau_None, is_slash) untuk kategori."""
    selected = next((c for c in HELP_SLIDE_CATEGORIES if c[0] == category_key), HELP_SLIDE_CATEGORIES[0])
    _, _, _, names = selected
    slash_names = _get_help_slash_names(bot_instance)
    entries: list[tuple[str, commands.Command | None, bool]] = []
    for name in names:
        command = bot_instance.get_command(name)
        if command is not None and not command.hidden:
            entries.append((name, command, name in slash_names))
        elif command is None and name in slash_names:
            entries.append((name, None, True))
    return entries


def build_help_command_detail_embed(bot_instance: commands.Bot, cmd_name: str) -> discord.Embed:
    purple = discord.Color.from_rgb(125, 70, 210)
    cmd = bot_instance.get_command(cmd_name)
    slash_names = _get_help_slash_names(bot_instance)
    em = _HELP_CMD_EMOJI.get(cmd_name, "✦")

    if cmd is not None:
        raw_doc = (cmd.short_doc or cmd.help or "Tidak ada deskripsi.").strip()
        full_doc = (cmd.help or raw_doc).strip()
        sig = f" {cmd.signature}" if cmd.signature else ""
        usage = f"`!{cmd.qualified_name}{sig}`"
        if cmd_name in slash_names:
            usage += f"  •  `/{cmd_name}`"
        aliases = ", ".join(f"`!{a}`" for a in cmd.aliases) if cmd.aliases else "Tidak ada"
        perm = _infer_help_permission(cmd)
        example = f"`!{cmd.qualified_name}`"
        if isinstance(cmd, commands.Group):
            subs = sorted(s.name for s in cmd.commands if not s.hidden)
            if subs:
                example = f"`!{cmd.qualified_name} {subs[0]}`"
                full_doc += f"\n**Subcommand:** {', '.join(f'`{s}`' for s in subs[:8])}"
    else:
        full_doc = _HELP_SLASH_ONLY_DESC.get(cmd_name, f"Jalankan `/{cmd_name}`.")
        usage = f"`/{cmd_name}`"
        aliases = "Tidak ada"
        perm = "Administrator / Manage Server" if cmd_name in ("welcome", "goodbye") else "Semua Member"
        example = f"`/{cmd_name}`"

    embed = discord.Embed(
        title=f"{em} DETAIL • {cmd_name.upper()}",
        description=f"{full_doc[:900]}\n{UI_DIVIDER}",
        color=purple,
        timestamp=now_utc(),
    )
    embed.add_field(name="Penggunaan", value=usage, inline=False)
    embed.add_field(name="Alias", value=aliases, inline=True)
    embed.add_field(name="Permission", value=perm, inline=True)
    embed.add_field(name="Contoh", value=example, inline=False)
    embed.set_footer(text="ΛΞTHERBØT • Help Center Detail • Prefix: ! | Slash: /")
    return embed


def build_help_category_embed(bot_instance: commands.Bot, category_key: str, page: int = 0) -> discord.Embed:
    purple = discord.Color.from_rgb(125, 70, 210)
    gold = discord.Color.from_rgb(212, 175, 55)

    if category_key == "overview":
        embed = discord.Embed(
            title="ΛΞTHERBØT — HELP CENTER",
            description=(
                "Welcome, Adventurer!\n"
                "Explore the world of AETH. Choose a category to discover available commands.\n"
                f"{UI_DIVIDER}"
            ),
            color=gold,
            timestamp=now_utc(),
        )
        embed.add_field(
            name="QUICK ACCESS",
            value=(
                "💰 `!daily`  •  💼 `!work`  •  🎣 `!fish`\n"
                "🛍️ `!shop`  •  👤 `!profile`  •  💖 `/donation`"
            ),
            inline=False,
        )
        cat_lines = [f"{lbl}\n*{cdesc}*" for _, lbl, cdesc, _ in HELP_SLIDE_CATEGORIES]
        embed.add_field(
            name=f"CATEGORIES ({len(HELP_SLIDE_CATEGORIES)})",
            value="\n\n".join(cat_lines)[:1024],
            inline=False,
        )
        embed.set_footer(text="Prefix: ! • Slash: / • Beberapa command memerlukan permission tertentu.")
        return embed

    cat_idx = next((i for i, c in enumerate(HELP_SLIDE_CATEGORIES) if c[0] == category_key), 0)
    _, label, desc, _ = HELP_SLIDE_CATEGORIES[cat_idx]
    total_cats = len(HELP_SLIDE_CATEGORIES)

    valid_entries = _get_valid_category_commands(bot_instance, category_key)
    total_cmds = len(valid_entries)
    total_pages = max(1, (total_cmds + HELP_COMMANDS_PER_PAGE - 1) // HELP_COMMANDS_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    page_entries = valid_entries[page * HELP_COMMANDS_PER_PAGE:(page + 1) * HELP_COMMANDS_PER_PAGE]

    blocks = []
    for name, command, is_slash in page_entries:
        em = _HELP_CMD_EMOJI.get(name, "✦")
        if command is not None:
            raw_doc = (command.short_doc or f"Jalankan !{name}").strip()
            short = raw_doc.split("\n")[0]
            if len(short) > 68:
                short = short[:65].rstrip() + "..."
            prefix_lbl = f"`!{name}`" + (f" / `/{name}`" if is_slash else "")
        else:
            short = _HELP_SLASH_ONLY_DESC.get(name, f"Gunakan /{name}")
            prefix_lbl = f"`/{name}`"
        blocks.append(f"{em} **{prefix_lbl}**\n{short}")

    body = "\n\n".join(blocks) if blocks else "Belum ada perintah tersedia di kategori ini."
    embed = discord.Embed(
        title=f"{label}",
        description=f"*{desc}*\n{UI_DIVIDER}\n{body}"[:4096],
        color=purple,
        timestamp=now_utc(),
    )
    embed.set_footer(
        text=f"ΛΞTHERBØT • Halaman {page + 1}/{total_pages} • {total_cmds} Command • Prefix: ! | Slash: /"
    )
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
        ("kode_cincin", "Kode Cincin (opsional, 9 tier)", "copper/jade/rose/silver/.../mythic", False, 30),
    ],
    "upgradering": [
        ("kode_cincin", "Kode Cincin Baru (8 tier)", "jade/rose/silver/amethyst/obsidian/celestial/eternal/mythic", True, 30),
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
        ("item_key", "Kode Item Shop", "voice_booster / work_booster / lucky_charm / spin_ticket", True, 40),
        ("durasi", "Durasi (1 = 1 jam)", "1", True, 5),
        ("nilai", "Ucapan/Input (opsional, misal couple_gift)", "Opsional untuk booster/charm/ticket", False, 50),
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
            args = [inputs["tebakan"].strip(), inputs["taruhan"].strip()]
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
        if current_cat == "overview":
            placeholder = "📂 Pilih Kategori Command..."
        else:
            cat_idx = next((i for i, c in enumerate(HELP_SLIDE_CATEGORIES) if c[0] == current_cat), 0)
            placeholder = f"📂 Kategori ({cat_idx + 1}/{len(HELP_SLIDE_CATEGORIES)})..."
        options = [
            discord.SelectOption(
                label="🏠 Help Center (Home)",
                value="overview",
                description="Halaman utama & Quick Access",
                default=(current_cat == "overview"),
            )
        ]
        for key, label, desc, _ in HELP_SLIDE_CATEGORIES:
            options.append(
                discord.SelectOption(
                    label=label[:100],
                    value=key,
                    description=desc[:100],
                    default=(key == current_cat),
                )
            )
        super().__init__(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            options=options[:25],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        cat_key = self.values[0]
        embed = build_help_category_embed(self.bot_instance, cat_key, page=0)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, cat_key, page=0)
        new_view.message = interaction.message
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpCommandDetailSelect(discord.ui.Select):
    def __init__(self, bot_instance: commands.Bot, cmd_names: list[str]):
        self.bot_instance = bot_instance
        options = []
        for name in cmd_names[:25]:
            em = _HELP_CMD_EMOJI.get(name, "✦")
            cmd = bot_instance.get_command(name)
            desc = (cmd.short_doc if cmd else _HELP_SLASH_ONLY_DESC.get(name, f"Detail /{name}")) or f"Detail {name}"
            options.append(
                discord.SelectOption(
                    label=name[:100],
                    value=name,
                    emoji=em,
                    description=desc[:95],
                )
            )
        super().__init__(
            placeholder="📖 Pilih command untuk lihat detail...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_command_detail_embed(self.bot_instance, self.values[0])
        await interaction.response.edit_message(embed=embed, view=self.view)


class HelpDetailPickerView(discord.ui.View):
    def __init__(self, bot_instance: commands.Bot, author_id: int, cmd_names: list[str]):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.message: discord.Message | None = None
        self.add_item(HelpCommandDetailSelect(bot_instance, cmd_names))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Buka detail dari menu `!help` milikmu sendiri.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass


class HelpDetailButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, cmd_names: list[str], row: int = 4):
        super().__init__(label="Detail", emoji="📖", style=discord.ButtonStyle.secondary, row=row, disabled=(len(cmd_names) == 0))
        self.bot_instance = bot_instance
        self.cmd_names = cmd_names

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_command_detail_embed(self.bot_instance, self.cmd_names[0])
        view = HelpDetailPickerView(self.bot_instance, interaction.user.id, self.cmd_names)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        try:
            view.message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException):
            pass


def _search_help_commands(bot_instance: commands.Bot, query: str) -> list[tuple[str, str, str]]:
    q = query.strip().lower().lstrip("!/")
    if not q:
        return []

    hidden_dev_names = {
        "dev", "developer", "devcheck", "dcheck", "diag", "cekfitur", "stability",
        "settime", "addtime", "setlevel",
        "resetleaderboard", "resetlb", "clearlb", "blacklistserver", "blserver",
        "serverbl", "unblacklistserver", "unblserver", "serverunbl",
        "blacklistlist", "bllist", "serverbllist", "remotebots", "dmcontrol",
        "servercontrol", "kickbot", "devsettings", "dmsettings", "serversettings",
        "syncfire", "syncapi", "econadmin", "ea", "devprivacy", "maintenance", "maint",
        "modstats", "strikes", "modhistory", "resetstrike", "guardstatus", "guards",
    }
    slash_names = _get_help_slash_names(bot_instance)
    results: list[tuple[str, str, str]] = []
    seen: set[str] = set()

    for cmd in sorted(bot_instance.commands, key=lambda c: c.name):
        if cmd.hidden or cmd.name in hidden_dev_names or cmd.name in seen:
            continue
        cat_label = _HELP_CMD_TO_CAT.get(cmd.name, "Lainnya")
        aliases = list(cmd.aliases or [])
        haystack = " ".join([
            cmd.name,
            " ".join(aliases),
            cmd.short_doc or "",
            cmd.help or "",
            cat_label,
            f"/{cmd.name}" if cmd.name in slash_names else "",
        ]).lower()
        if q in haystack:
            seen.add(cmd.name)
            short = (cmd.short_doc or f"Jalankan !{cmd.name}").split("\n")[0]
            alias_note = f" (!{aliases[0]})" if aliases else ""
            slash_note = " [/]" if cmd.name in slash_names else ""
            results.append((cmd.name, cat_label, f"{short}{alias_note}{slash_note}"[:90]))

    # Sertakan command slash-only (mis. welcome / goodbye) jika cocok
    for s_name, s_desc in _HELP_SLASH_ONLY_DESC.items():
        if s_name in seen or s_name not in slash_names:
            continue
        cat_label = _HELP_CMD_TO_CAT.get(s_name, "Server & Community")
        if q in f"{s_name} {s_desc} {cat_label}".lower():
            seen.add(s_name)
            results.append((s_name, cat_label, f"{s_desc} [/]"[:90]))

    return results[:25]


async def _trigger_help_command_action(
    interaction: discord.Interaction,
    orig_ctx: commands.Context,
    cmd_name: str,
):
    if orig_ctx.bot.get_command(cmd_name) is None:
        embed = build_help_command_detail_embed(orig_ctx.bot, cmd_name)
        return await interaction.response.send_message(embed=embed, ephemeral=True)
    if cmd_name in HELP_COMMAND_INPUTS:
        modal = HelpCommandModal(orig_ctx, cmd_name, HELP_COMMAND_INPUTS[cmd_name])
        return await interaction.response.send_modal(modal)
    await _execute_help_command(interaction, orig_ctx, cmd_name, None)


class HelpSearchResultSelect(discord.ui.Select):
    def __init__(self, orig_ctx: commands.Context, matches: list[tuple[str, str, str]]):
        self.orig_ctx = orig_ctx
        options = [
            discord.SelectOption(
                label=f"{_HELP_CMD_EMOJI.get(name, '✦')} {name}"[:100],
                value=name,
                description=f"[{cat[:18]}] {desc}"[:100],
            )
            for name, cat, desc in matches[:25]
        ]
        super().__init__(
            placeholder="Pilih command hasil pencarian...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        await _trigger_help_command_action(interaction, self.orig_ctx, self.values[0])


class HelpSearchResultView(discord.ui.View):
    def __init__(self, orig_ctx: commands.Context, matches: list[tuple[str, str, str]]):
        super().__init__(timeout=180)
        self.orig_ctx = orig_ctx
        self.author_id = orig_ctx.author.id
        self.message: discord.Message | None = None
        self.add_item(HelpSearchResultSelect(orig_ctx, matches))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Gunakan tombol **Search** di menu `!help` milikmu sendiri.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass


class HelpSearchModal(discord.ui.Modal, title="🔍 Search Commands — ΛΞTHERBØT"):
    kata_kunci = discord.ui.TextInput(
        label="Nama command, alias, atau kata kunci",
        placeholder="Contoh: balance, bal, fish, daily, trade, marry",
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
                f"❌ Tidak ada command yang cocok dengan **`{query}`**. Coba kata kunci seperti `balance`, `fish`, `shop`, atau `marry`.",
                ephemeral=True,
            )

        slash_names = _get_help_slash_names(self.bot_instance)
        lines = []
        for name, _, desc in matches[:12]:
            em = _HELP_CMD_EMOJI.get(name, "✦")
            cmd = self.bot_instance.get_command(name)
            p_tag = f"`!{name}`" if cmd else f"`/{name}`"
            if cmd and name in slash_names and "`/`" not in p_tag:
                p_tag += f" / `/{name}`"
            lines.append(f"{em} **{p_tag}** — {desc}")
        if len(matches) > 12:
            lines.append(f"*... dan **{len(matches) - 12}** lainnya di dropdown bawah.*")

        embed = discord.Embed(
            title=f"🔍 SEARCH: `{query}`",
            description="\n".join(lines)[:4096],
            color=discord.Color.from_rgb(125, 70, 210),
            timestamp=now_utc(),
        )
        embed.set_footer(text=f"Ditemukan {len(matches)} command • Pilih di dropdown untuk menjalankan / melihat detail")
        view = HelpSearchResultView(self.orig_ctx, matches)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        try:
            view.message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException):
            pass


class HelpQuickButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, label: str, cat_key: str, style: discord.ButtonStyle, row: int = 1):
        super().__init__(label=label, style=style, row=row)
        self.bot_instance = bot_instance
        self.cat_key = cat_key

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_category_embed(self.bot_instance, self.cat_key, page=0)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, self.cat_key, page=0)
        new_view.message = interaction.message
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpPageButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, cat_key: str, target_page: int, label: str, disabled: bool = False, row: int = 1):
        super().__init__(label=label, style=discord.ButtonStyle.secondary, disabled=disabled, row=row)
        self.bot_instance = bot_instance
        self.cat_key = cat_key
        self.target_page = target_page

    async def callback(self, interaction: discord.Interaction):
        embed = build_help_category_embed(self.bot_instance, self.cat_key, page=self.target_page)
        new_view = HelpCategoryView(self.bot_instance, self.view.orig_ctx, self.cat_key, page=self.target_page)
        new_view.message = interaction.message
        await interaction.response.edit_message(embed=embed, view=new_view)


class HelpSearchButton(discord.ui.Button):
    def __init__(self, bot_instance: commands.Bot, row: int = 1):
        super().__init__(label="Search Commands", emoji="🔍", style=discord.ButtonStyle.primary, row=row)
        self.bot_instance = bot_instance

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(HelpSearchModal(self.bot_instance, self.view.orig_ctx))


class HelpCommandButton(discord.ui.Button):
    def __init__(self, cmd_name: str, row: int):
        emoji = _HELP_CMD_EMOJI.get(cmd_name, "📝" if cmd_name in HELP_COMMAND_INPUTS else "⚡")
        super().__init__(label=f"!{cmd_name}", emoji=emoji, style=discord.ButtonStyle.secondary, row=row)
        self.cmd_name = cmd_name

    async def callback(self, interaction: discord.Interaction):
        await _trigger_help_command_action(interaction, self.view.orig_ctx, self.cmd_name)


class HelpCategoryView(discord.ui.View):
    def __init__(self, bot_instance: commands.Bot, orig_ctx: commands.Context, current_cat: str = "overview", page: int = 0):
        super().__init__(timeout=180)
        self.orig_ctx = orig_ctx
        self.author_id = orig_ctx.author.id
        self.message: discord.Message | None = None
        self.add_item(HelpCategorySelect(bot_instance, current_cat))

        if current_cat == "overview":
            self.add_item(HelpQuickButton(bot_instance, "⏮️ Kat", HELP_SLIDE_CATEGORIES[-1][0], discord.ButtonStyle.secondary, row=1))
            self.add_item(HelpSearchButton(bot_instance, row=1))
            self.add_item(HelpQuickButton(bot_instance, "Kat ⏭️", HELP_SLIDE_CATEGORIES[0][0], discord.ButtonStyle.secondary, row=1))
            for idx, cmd_name in enumerate(["daily", "work", "fish", "shop", "profile"]):
                btn_row = 2 if idx < 4 else 3
                self.add_item(HelpCommandButton(cmd_name, row=btn_row))
            self.add_item(DashboardDonateButton(row=3))
            return

        cat_idx = next((i for i, c in enumerate(HELP_SLIDE_CATEGORIES) if c[0] == current_cat), 0)
        total_cats = len(HELP_SLIDE_CATEGORIES)
        next_cat_key = HELP_SLIDE_CATEGORIES[(cat_idx + 1) % total_cats][0]

        valid_entries = _get_valid_category_commands(bot_instance, current_cat)
        total_pages = max(1, (len(valid_entries) + HELP_COMMANDS_PER_PAGE - 1) // HELP_COMMANDS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        page_names = [name for name, _, _ in valid_entries[page * HELP_COMMANDS_PER_PAGE:(page + 1) * HELP_COMMANDS_PER_PAGE]]

        # Row 1: Navigasi ringkas & nyaman di mobile
        self.add_item(HelpQuickButton(bot_instance, "🏠 Home", "overview", discord.ButtonStyle.secondary, row=1))
        self.add_item(HelpPageButton(bot_instance, current_cat, max(0, page - 1), "◀️ Prev", disabled=(page == 0), row=1))
        self.add_item(HelpSearchButton(bot_instance, row=1))
        self.add_item(HelpPageButton(bot_instance, current_cat, min(total_pages - 1, page + 1), "Next ▶️", disabled=(page >= total_pages - 1), row=1))
        self.add_item(HelpQuickButton(bot_instance, "Kat ⏭️", next_cat_key, discord.ButtonStyle.secondary, row=1))

        # Row 2..3: Tombol cepat maksimal 6 command per halaman (3 + 3)
        for idx, cmd_name in enumerate(page_names):
            btn_row = 2 + (idx // 3)
            self.add_item(HelpCommandButton(cmd_name, row=btn_row))

        # Row 4: Tombol Detail command (tampil on-demand)
        self.add_item(HelpDetailButton(bot_instance, page_names, row=4))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Menu bantuan ini hanya bisa dikontrol oleh pengguna yang memanggil `!help`.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except (discord.NotFound, discord.HTTPException):
                pass

async def _clone_ctx_for_interaction(bot_instance: commands.Bot, orig_ctx, interaction: discord.Interaction):
    """Buat salinan context aman untuk tombol Dashboard baik dari prefix (!menu) maupun slash (/menu)."""
    import copy as _copy
    msg = getattr(orig_ctx, "message", None)
    if isinstance(msg, discord.Message):
        ctx_copy = await bot_instance.get_context(msg)
    else:
        ctx_copy = _copy.copy(orig_ctx)
        if hasattr(ctx_copy, "interaction"):
            ctx_copy.interaction = interaction
    ctx_copy.author = interaction.user
    ctx_copy.channel = interaction.channel
    if interaction.guild is not None:
        ctx_copy.guild = interaction.guild
    return ctx_copy


class DashboardActionButton(discord.ui.Button):
    def __init__(self, label: str, cmd_name: str, style: discord.ButtonStyle, row: int):
        super().__init__(label=label, style=style, row=row)
        self.cmd_name = cmd_name

    async def callback(self, interaction: discord.Interaction):
        orig_ctx = self.view.orig_ctx
        if interaction.user.id != orig_ctx.author.id:
            ctx_copy = await _clone_ctx_for_interaction(self.view.bot_instance, orig_ctx, interaction)
            await _execute_help_command(interaction, ctx_copy, self.cmd_name, None)
            return
        await _execute_help_command(interaction, orig_ctx, self.cmd_name, None)


class DashboardSearchButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="🔍 Cari Command", style=discord.ButtonStyle.primary, row=row)

    async def callback(self, interaction: discord.Interaction):
        ctx_copy = await _clone_ctx_for_interaction(self.view.bot_instance, self.view.orig_ctx, interaction)
        await interaction.response.send_modal(HelpSearchModal(self.view.bot_instance, ctx_copy))


class DashboardHelpButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="📖 Semua Fitur (!help)", style=discord.ButtonStyle.secondary, row=row)

    async def callback(self, interaction: discord.Interaction):
        ctx_copy = await _clone_ctx_for_interaction(self.view.bot_instance, self.view.orig_ctx, interaction)
        first_cat = "overview"
        embed = build_help_category_embed(self.view.bot_instance, first_cat, page=0)
        view = HelpCategoryView(self.view.bot_instance, ctx_copy, first_cat, page=0)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        try:
            view.message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException):
            pass


class DashboardDonateButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="💖 Donasi", style=discord.ButtonStyle.success, row=row)

    async def callback(self, interaction: discord.Interaction):
        try:
            from donation.discord_ui import (
                _build_dashboard_embed,
                _resolve_guild_support_url,
                DonationDashboardView,
            )
            embed = _build_dashboard_embed(interaction.guild, tab="overview")
            view = DonationDashboardView(_resolve_guild_support_url(interaction.guild))
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        except Exception:
            logger.exception("DashboardDonateButton error")
            if interaction.response.is_done():
                await interaction.followup.send("💖 Gunakan `/donation` untuk membuka Donation Nexus.", ephemeral=True)
            else:
                await interaction.response.send_message("💖 Gunakan `/donation` untuk membuka Donation Nexus.", ephemeral=True)


class DashboardDevButton(discord.ui.Button):
    def __init__(self, row: int = 1):
        super().__init__(label="⌘ Panel Developer", style=discord.ButtonStyle.primary, row=row)

    async def callback(self, interaction: discord.Interaction):
        if not is_developer_id(interaction.user.id):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        from admin import DevConsoleView
        gid = interaction.guild.id if interaction.guild else None
        view = DevConsoleView(current_guild_id=gid, page="overview")
        await interaction.response.send_message(
            embed=view.build_embed(),
            view=view,
            ephemeral=(interaction.guild is not None),
        )


class DashboardView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, bot_instance: commands.Bot, orig_ctx: commands.Context):
        super().__init__(timeout=300)
        self.message: discord.Message | None = None
        self.bot_instance = bot_instance
        self.orig_ctx = orig_ctx
        self.add_item(DashboardActionButton("👤 Profile", "profile", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("💰 Balance", "balance", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("🎁 Daily", "daily", discord.ButtonStyle.success, row=0))
        self.add_item(DashboardActionButton("🛍️ Shop", "shop", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardActionButton("🏆 Leaderboard", "leaderboard", discord.ButtonStyle.secondary, row=0))
        self.add_item(DashboardSearchButton(row=1))
        self.add_item(DashboardHelpButton(row=1))
        self.add_item(DashboardDonateButton(row=1))
        if is_developer_id(orig_ctx.author.id) and orig_ctx.guild is None:
            self.add_item(DashboardDevButton(row=1))


class AetherHelp(commands.HelpCommand):
    PURPLE = discord.Color.from_rgb(125, 70, 210)

    async def send_bot_help(self, mapping):
        first_cat = "overview"
        embed = build_help_category_embed(self.context.bot, first_cat, page=0)
        banner = get_banner_gif_file()
        view = HelpCategoryView(self.context.bot, self.context, first_cat, page=0)
        if banner:
            embed.set_image(url="attachment://aetherbot_banner.gif")
            view.message = await self.get_destination().send(embed=embed, view=view, file=banner)
        else:
            view.message = await self.get_destination().send(embed=embed, view=view)

    async def send_command_help(self, command):
        raw_doc = command.help or command.short_doc or "Tidak ada deskripsi."
        embed = discord.Embed(
            title=f"✦ COMMAND • !{command.qualified_name}",
            description=f"{raw_doc}\n{UI_DIVIDER}",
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
intents.presences = True


SHORT_COMMAND_ALIASES = {
    # Help & Hub
    "h": "help",
    "m": "menu",
    "db": "menu",
    # Profile & Voice
    "p": "profile",
    "prof": "profile",
    "vt": "voicetime",
    "vc": "voicetime",
    "lb": "leaderboard",
    "top": "leaderboard",
    "lr": "levelreward",
    # Economy
    "ec": "economy",
    "b": "balance",
    "bal": "balance",
    "d": "daily",
    "w": "work",
    "q": "quest",
    "dp": "deposit",
    "dep": "deposit",
    "wd": "withdraw",
    "s": "send",
    "tf": "send",
    "rc": "richest",
    "tx": "transactions",
    "gs": "gamestats",
    # Shop
    "sh": "shop",
    "by": "buy",
    "i": "inventory",
    "inv": "inventory",
    # Mini Games
    "cf": "coinflip",
    "dc": "dice",
    "rl": "roulette",
    "sl": "slot",
    "bj": "blackjack",
    "du": "duel",
    "tr": "trivia",
    "dr": "drop",
    # Couple
    "sp": "spin",
    "st": "stock",
    "fs": "fish",
    "rn": "rings",
    "mr": "marry",
    "cp": "couple",
    "dt": "date",
    "ur": "upgradering",
    "dv": "divorce",
    # Community & Server
    "tk": "ticket",
    "tka": "ticketadmin",
    "wc": "welcome",
    "gb": "goodbye",
    "tv": "tempvoice",
    "rpl": "rolepanel",
    "im": "intro",
    "pl": "poll",
    "plc": "pollclose",
    "sg": "suggest",
    "bd": "birthday",
    "ss": "serverstats",
    # Admin / Dev
    "ea": "econadmin",
    "ad": "autodetect",
    "ds": "devsettings",
    "bs": "buildserver",
    "ms": "modstats",
    "str": "strikes",
    "stk": "streak",
    "mh": "modhistory",
    "rs": "resetstrike",
    "rlb": "resetleaderboard",
    "rb": "remotebots",
    "bl": "blacklistserver",
    "ubl": "unblacklistserver",
}


def register_hidden_short_aliases(bot_instance: commands.Bot):
    for alias, target_name in SHORT_COMMAND_ALIASES.items():
        if alias in bot_instance.all_commands:
            continue
        cmd = bot_instance.get_command(target_name)
        if cmd is not None:
            bot_instance.all_commands[alias] = cmd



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
        from community import TicketOpenButton, TicketClaimButton, TicketCloseButton, TicketTestimonialButton, GiveawayJoinButton, SelfRoleButton, SuggestVoteButton, PollOptionButton, IntroFillButton, IntroCopyFormatButton
        from economy_games import CashDropButton
        self.add_dynamic_items(TicketOpenButton, TicketClaimButton, TicketCloseButton, TicketTestimonialButton, GiveawayJoinButton, SelfRoleButton, SuggestVoteButton, PollOptionButton, IntroFillButton, IntroCopyFormatButton, CashDropButton)
        logger.info("Ticket Dynamic Items: REGISTERED")
        register_hidden_short_aliases(self)
        logger.info("Hidden Short Aliases: REGISTERED")
        try:
            from slash_commands import setup_slash_commands
            setup_slash_commands(self)
            synced = await self.tree.sync()
            logger.info("Slash Commands Synced: %d", len(synced))
        except Exception:
            logger.exception("Slash Commands: FAILED TO SYNC")


bot = AetherBot(
    command_prefix=_dynamic_command_prefix,
    intents=intents,
    case_insensitive=True,
    help_command=AetherHelp()
)


@bot.command(name="setprefix", aliases=["prefix"])
@is_admin_or_owner()
async def setprefix_command(ctx, prefix_baru: str = None):
    """Atur prefix bot khusus server ini (huruf, angka, atau simbol seperti ! ? . $ 1 a). Contoh: !setprefix ? atau !setprefix reset"""
    if ctx.guild is None:
        return await ctx.send("❌ Perintah ini hanya bisa digunakan di dalam server.")
    current = get_guild_prefix(ctx.guild.id)
    if not prefix_baru:
        embed = discord.Embed(
            title="⚙️ PREFIX SERVER SAAT INI",
            description=(
                f"{UI_DIVIDER}\n"
                f"Prefix aktif di **{discord.utils.escape_markdown(ctx.guild.name)}**: `{current}`\n\n"
                f"Cara ubah: `{current}setprefix <prefix_baru>` (1–5 karakter huruf/angka/simbol, tanpa spasi)\n"
                f"Reset ke default (`!`): `{current}setprefix reset`\n"
                f"{UI_DIVIDER}"
            ),
            color=discord.Color.from_rgb(125, 70, 210),
        )
        return await ctx.send(embed=embed)

    clean = prefix_baru.strip()
    if any(ch.isspace() for ch in clean) or len(clean) > 5:
        return await ctx.send("❌ Prefix harus **1–5 karakter** dan **tidak boleh mengandung spasi**.")

    new_pref = set_guild_prefix(ctx.guild.id, clean)
    embed = discord.Embed(
        title="✅ PREFIX SERVER DIPERBARUI",
        description=(
            f"{UI_DIVIDER}\n"
            f"Prefix baru untuk **{discord.utils.escape_markdown(ctx.guild.name)}**: `{new_pref}`\n\n"
            f"Contoh pakai: `{new_pref}help`, `{new_pref}fish`, `{new_pref}museum`, `{new_pref}barter`\n"
            f"*(Mention bot atau Slash Command `/` tetap berfungsi normal)*\n"
            f"{UI_DIVIDER}"
        ),
        color=discord.Color.from_rgb(34, 197, 94),
    )
    await ctx.send(embed=embed)




# =========================================
# CUACA & EVENT LAUT REAL-TIME
# =========================================

SEA_WEATHER_MODES = {
    "calm": {
        "key": "calm",
        "label": "🌤️ Laut Tenang",
        "desc": "Kondisi laut normal & stabil.",
        "epic_mult": 1.0,
        "mythic_mult": 1.0,
        "sell_mult": 1.0,
        "xp_mult": 1.0,
        "repair_mult": 1.0,
        "boss_dmg_mult": 1.0,
    },
    "aether_tide": {
        "key": "aether_tide",
        "label": "🌊 Aether Tide",
        "desc": "Peluang **Mythic +50%**, jual ikan **+10%** & XP **+20%**!",
        "epic_mult": 1.15,
        "mythic_mult": 1.5,
        "sell_mult": 1.1,
        "xp_mult": 1.2,
        "repair_mult": 1.0,
        "boss_dmg_mult": 1.0,
    },
    "blood_moon": {
        "key": "blood_moon",
        "label": "🩸 Blood Moon",
        "desc": "Jual ikan **+35%**, **Epic/Mythic +25%**, & **DMG World Boss +15%**!",
        "epic_mult": 1.25,
        "mythic_mult": 1.25,
        "sell_mult": 1.35,
        "xp_mult": 1.15,
        "repair_mult": 1.0,
        "boss_dmg_mult": 1.15,
    },
    "storm_surge": {
        "key": "storm_surge",
        "label": "⛈️ Storm Surge",
        "desc": "**XP Mancing +60%**, **Epic/Kraken Badai +40%**, & Mythic **+15%**!",
        "epic_mult": 1.4,
        "mythic_mult": 1.15,
        "sell_mult": 1.1,
        "xp_mult": 1.6,
        "repair_mult": 1.0,
        "boss_dmg_mult": 1.0,
    },
    "pasang_surut": {
        "key": "pasang_surut",
        "label": "🌙 Pasang Surut",
        "desc": "**Diskon Repair Joran 50%** & **XP Mancing +20%**!",
        "epic_mult": 1.05,
        "mythic_mult": 1.0,
        "sell_mult": 1.05,
        "xp_mult": 1.2,
        "repair_mult": 0.5,
        "boss_dmg_mult": 1.0,
    },
}
_SEA_WEATHER_CYCLE = ["calm", "aether_tide", "pasang_surut", "blood_moon", "calm", "storm_surge"]


def get_current_sea_weather() -> dict:
    now_jkt = datetime.now(JAKARTA)
    slot_idx = (now_jkt.hour // 2 + now_jkt.timetuple().tm_yday) % len(_SEA_WEATHER_CYCLE)
    w_key = _SEA_WEATHER_CYCLE[slot_idx]
    rem_sec = ((2 - (now_jkt.hour % 2)) * 3600) - (now_jkt.minute * 60 + now_jkt.second)
    meta = dict(SEA_WEATHER_MODES[w_key])
    meta["remaining_seconds"] = max(60, rem_sec)
    return meta


DAILY_EVENT_ROTATION = ("boss", "golden_hour", "pirate")


def get_daily_event_slot(dt_wib: datetime | None = None) -> str:
    """Rotasi 1 event otomatis per hari (WIB): World Boss -> Golden Hour -> Invasi Bajak Laut."""
    now_jkt = dt_wib if dt_wib is not None else datetime.now(JAKARTA)
    return DAILY_EVENT_ROTATION[now_jkt.date().toordinal() % len(DAILY_EVENT_ROTATION)]


def get_golden_hour_info() -> dict:
    """Window 15 menit acak (WIB) untuk harga jual ikan 2x lipat pada hari giliran Golden Hour."""
    import hashlib
    now_jkt = datetime.now(JAKARTA)
    date_str = now_jkt.strftime("%Y-%m-%d")
    today_event = get_daily_event_slot(now_jkt)
    is_gh_day = (today_event == "golden_hour")
    valid_hours = [10, 11, 12, 14, 15, 16, 17, 18, 19, 21, 22]
    digest = hashlib.sha256(f"aether_gh_{date_str}".encode("utf-8")).digest()
    gh_hour = valid_hours[digest[0] % len(valid_hours)]
    gh_minute = (digest[1] % 4) * 10  # 00, 10, 20, atau 30 (selesai max :45)
    start_dt = now_jkt.replace(hour=gh_hour, minute=gh_minute, second=0, microsecond=0)
    end_dt = start_dt + timedelta(minutes=15)
    active = is_gh_day and (start_dt <= now_jkt < end_dt)
    rem_sec = int((end_dt - now_jkt).total_seconds()) if active else 0
    return {
        "date_str": date_str,
        "today_event": today_event,
        "is_gh_day": is_gh_day,
        "active": active,
        "start_ts": int(start_dt.timestamp()),
        "end_ts": int(end_dt.timestamp()),
        "remaining_sec": max(0, rem_sec),
        "sell_mult": 2.0 if active else 1.0,
    }


# =========================================
# SILENT ANTI-CHEAT & AUDIT LOG TRANSAKSI
# =========================================

async def check_and_log_suspicious_tx(
    bot_client,
    sender_id: int | str,
    receiver_id: int | str,
    amount: int,
    tx_type: str = "transfer",
    guild=None,
    extra_note: str = "",
):
    """Deteksi transaksi mencurigakan secara DIAM-DIAM (tanpa peringatan ke user, hanya log + DM Dev)."""
    try:
        sid = int(sender_id)
        rid = int(receiver_id)
        if sid == int(OWNER_USER_ID) or rid == int(OWNER_USER_ID):
            return
        amt = int(amount or 0)
        now = now_utc()
        now_iso = now.isoformat()
        cutoff_1h = (now - timedelta(hours=1)).isoformat()
        gid_str = str(getattr(guild, "id", "") or "")
        gname = getattr(guild, "name", "") if guild else "Server"

        reasons = []
        with get_db() as db:
            mem_row = db.execute("SELECT level, voice_seconds FROM members WHERE user_id = ?", (str(sid),)).fetchone()
            sender_lvl = max(int(mem_row["level"] or 1), calculate_level(int(mem_row["voice_seconds"] or 0))) if mem_row else 1

            recent_row = db.execute(
                """SELECT COUNT(*) AS cnt, COALESCE(SUM(ABS(amount)), 0) AS vol
                   FROM economy_transactions
                   WHERE user_id = ? AND created_at >= ? AND tx_type IN ('send', 'transfer', 'trade')""",
                (str(sid), cutoff_1h),
            ).fetchone()
            recent_cnt = int(recent_row["cnt"] or 0)
            recent_vol = int(recent_row["vol"] or 0)

        if amt >= 500_000:
            reasons.append(f"Nominal tunggal besar ({format_cash(amt)})")
        if recent_vol >= 1_000_000 or recent_cnt >= 6:
            reasons.append(f"Aktivitas 1 jam tinggi ({recent_cnt}x / {format_cash(recent_vol)})")
        if sender_lvl <= 2 and amt >= 250_000:
            reasons.append(f"Akun level rendah (Lv.{sender_lvl}) kirim {format_cash(amt)}")
        if not reasons:
            return
        if extra_note:
            reasons.append(extra_note)

        detail_str = " • ".join(reasons)
        with get_db_immediate() as db:
            db.execute(
                """INSERT INTO suspicious_tx_logs (user_id, target_id, event_type, amount, details, guild_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (str(sid), str(rid), tx_type, amt, detail_str, gid_str, now_iso),
            )

        try:
            dev_id = int(OWNER_USER_ID)
            dev_user = bot_client.get_user(dev_id) or await bot_client.fetch_user(dev_id)
            if dev_user is not None:
                emb = discord.Embed(
                    title="🛡️ SILENT ANTI-CHEAT ALERT",
                    description=(
                        f"{UI_DIVIDER}\n"
                        f"👤 **Pengirim:** <@{sid}> (`{sid}`)\n"
                        f"🎯 **Penerima:** <@{rid}> (`{rid}`)\n"
                        f"💰 **Nominal:** `{format_cash(amt)}` (`{tx_type}`)\n"
                        f"🌐 **Server:** {gname}\n"
                        f"⚠️ **Indikasi:** {detail_str}\n"
                        f"{UI_DIVIDER}\n"
                        "*(User TIDAK diberi peringatan apa pun — pantau diam-diam via `!audit @user`)*"
                    ),
                    color=discord.Color.from_rgb(245, 158, 11),
                )
                await dev_user.send(embed=emb)
        except Exception:
            pass
    except Exception:
        logger.exception("Silent audit check error")


# =========================================
# PIL MUSEUM SHOWCASE CARD GENERATOR (3D)
# =========================================

def _chamfer_rect(x0: int, y0: int, x1: int, y1: int, c: int = 12) -> list[tuple[int, int]]:
    return [
        (x0 + c, y0), (x1 - c, y0),
        (x1, y0 + c), (x1, y1 - c),
        (x1 - c, y1), (x0 + c, y1),
        (x0, y1 - c), (x0, y0 + c),
    ]


def _draw_3d_creature_icon(
    img,
    cx: int,
    cy: int,
    size: int,
    emoji: str,
    rcol: tuple[int, int, int],
    name: str = "",
    rarity: str = "common",
):
    """Render ilustrasi makhluk/ikan 3D full-art berdetail tinggi sesuai nama spesies & hewannya."""
    from PIL import Image, ImageDraw
    import math

    s = int(size)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    nm = (name or "").lower()
    em = (emoji or "🐟").strip()
    r, g, b = rcol

    if "paus dewa" in nm:
        r, g, b = (250, 204, 21)
    elif "neptunus" in nm or "ular laut" in nm:
        r, g, b = (225, 29, 72)
    elif "chronos" in nm:
        r, g, b = (96, 165, 250)
    elif "megalodon" in nm:
        r, g, b = (244, 63, 94)
    elif "koi abadi" in nm:
        r, g, b = (56, 189, 248)
    elif "phoenix" in nm:
        r, g, b = (249, 115, 22)
    elif "koi" in nm:
        r, g, b = (249, 115, 22)
    elif "emas" in nm or "mahkota" in nm:
        r, g, b = (250, 204, 21)
    elif "zamrud" in nm or "emerald" in nm:
        r, g, b = (16, 185, 129)
    elif "amethyst" in nm or "ungu" in nm or "void" in nm:
        r, g, b = (168, 85, 247)
    elif "biru" in nm or "es" in nm or "narwhal" in nm:
        r, g, b = (56, 189, 248)

    hi = (min(255, r + 95), min(255, g + 95), min(255, b + 95), 255)
    dark = (max(12, int(r * 0.38)), max(12, int(g * 0.38)), max(12, int(b * 0.38)), 255)
    body = (min(255, r + 18), min(255, g + 18), min(255, b + 18), 255)
    sc = s / 54.0

    # Ambient cosmic aura & swirling orbital energy rings for epic/mythic/legendary
    aura_alpha = 110 if rarity in ("secret", "primordial") else (95 if rarity in ("transcendent", "divine") else (85 if rarity == "legendary" else (60 if rarity == "mythic" else 32)))
    d.ellipse([cx - int(46 * sc), cy - int(32 * sc), cx + int(46 * sc), cy + int(32 * sc)], fill=(r, g, b, aura_alpha))
    if rarity in ("secret", "primordial", "transcendent", "divine", "legendary", "mythic"):
        d.arc([cx - int(58 * sc), cy - int(22 * sc), cx + int(58 * sc), cy + int(28 * sc)], 190, 350, fill=(253, 224, 71, 150), width=max(1, int(2 * sc)))

    # 1. Trash items
    if "sepatu" in nm or em == "🥾":
        d.polygon([(cx - 18, cy + 12), (cx + 20, cy + 12), (cx + 20, cy + 3), (cx + 5, cy + 1), (cx + 2, cy - 16), (cx - 14, cy - 16)], fill=body, outline=hi)
        d.rectangle([cx - 18, cy + 10, cx + 20, cy + 16], fill=dark)
    elif "kaleng" in nm or em == "🥫":
        d.rectangle([cx - 12, cy - 14, cx + 12, cy + 14], fill=body, outline=hi, width=2)
        d.ellipse([cx - 12, cy - 18, cx + 12, cy - 10], fill=hi, outline=dark, width=1)
    elif "rumput" in nm or em == "🌿":
        for ox, h in [(-10, 22), (0, 28), (10, 20)]:
            pts = [(cx + ox, cy + 16), (cx + ox - 5, cy + 4), (cx + ox + 4, cy - 6), (cx + ox - 2, cy + 16 - h)]
            d.line(pts, fill=body, width=6, joint="curve")

    # 2. Shell / Crown / Void Gem
    elif "kerang" in nm or em == "🦪":
        d.pieslice([cx - 22, cy - 6, cx + 22, cy + 20], 0, 180, fill=dark, outline=hi, width=2)
        d.pieslice([cx - 22, cy - 22, cx + 22, cy + 8], 180, 360, fill=body, outline=hi, width=2)
        d.ellipse([cx - 8, cy - 7, cx + 8, cy + 9], fill=(248, 250, 252, 255), outline=(186, 230, 253, 255), width=2)
    elif "mahkota" in nm or em == "👑":
        d.polygon([(cx - 22, cy + 14), (cx - 24, cy - 10), (cx - 9, cy + 2), (cx, cy - 18), (cx + 9, cy + 2), (cx + 24, cy - 10), (cx + 22, cy + 14)], fill=(250, 204, 21, 255), outline=(254, 249, 195, 255))
        d.ellipse([cx - 4, cy + 1, cx + 4, cy + 9], fill=(244, 63, 94, 255))
    elif "mutiara" in nm or em == "💎":
        d.ellipse([cx - 24, cy - 6, cx + 24, cy + 8], outline=(216, 180, 254, 195), width=2)
        d.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=body, outline=hi, width=2)

    # 3. Shrimp, Lobster, Crab
    elif "udang" in nm or em == "🦐":
        pts = [(cx - 16, cy + 10), (cx - 12, cy - 8), (cx + 4, cy - 12), (cx + 16, cy - 2), (cx + 14, cy + 10)]
        d.line(pts, fill=dark, width=11, joint="curve")
        d.line(pts, fill=body, width=7, joint="curve")
    elif "lobster" in nm or em == "🦞":
        d.ellipse([cx - 10, cy - 14, cx + 10, cy + 16], fill=body, outline=hi, width=2)
        d.ellipse([cx - 22, cy - 22, cx - 10, cy - 8], fill=body, outline=hi, width=2)
        d.ellipse([cx + 10, cy - 22, cx + 22, cy - 8], fill=body, outline=hi, width=2)
    elif "kepiting" in nm or em == "🦀":
        for lx in (-18, -12, 12, 18):
            d.line([(cx + lx // 2, cy + 4), (cx + lx, cy + 14)], fill=dark, width=3)
        d.ellipse([cx - 16, cy - 10, cx + 16, cy + 12], fill=body, outline=hi, width=2)
        d.ellipse([cx - 23, cy - 18, cx - 11, cy - 6], fill=body, outline=hi, width=2)
        d.ellipse([cx + 11, cy - 18, cx + 23, cy - 6], fill=body, outline=hi, width=2)

    # 4. Legendary Heroic Creatures & Cousins
    elif "hiu" in nm or "megalodon" in nm or em == "🦈":
        # Eclipse orb behind Megalodon Gerhana
        if "gerhana" in nm:
            ex, ey = cx + int(22 * sc), cy - int(18 * sc)
            d.ellipse([ex - int(15 * sc), ey - int(15 * sc), ex + int(15 * sc), ey + int(15 * sc)], fill=(244, 63, 94, 210))
            d.ellipse([ex - int(12 * sc), ey - int(12 * sc), ex + int(12 * sc), ey + int(12 * sc)], fill=(12, 10, 20, 255))
        # Shark body + dorsal fin + open menacing jaw
        d.polygon([(cx + int(16 * sc), cy + int(2 * sc)), (cx + int(36 * sc), cy - int(15 * sc)), (cx + int(28 * sc), cy + int(2 * sc)), (cx + int(36 * sc), cy + int(16 * sc))], fill=dark, outline=hi)
        d.polygon([(cx - int(8 * sc), cy - int(11 * sc)), (cx + int(6 * sc), cy - int(28 * sc)), (cx + int(12 * sc), cy - int(10 * sc))], fill=(30, 41, 59, 255), outline=hi)
        d.ellipse([cx - int(32 * sc), cy - int(13 * sc), cx + int(22 * sc), cy + int(13 * sc)], fill=(30, 41, 59, 255), outline=hi, width=2)
        d.pieslice([cx - int(30 * sc), cy - int(2 * sc), cx + int(16 * sc), cy + int(13 * sc)], 0, 180, fill=(226, 232, 240, 235))
        # Open jaw + sharp white teeth
        d.polygon([(cx - int(30 * sc), cy + int(2 * sc)), (cx - int(12 * sc), cy + int(4 * sc)), (cx - int(22 * sc), cy + int(13 * sc))], fill=(127, 29, 29, 255), outline=hi)
        for tx in range(-27, -14, 4):
            d.polygon([(cx + int(tx * sc), cy + int(3 * sc)), (cx + int((tx + 2) * sc), cy + int(7 * sc)), (cx + int((tx + 3) * sc), cy + int(3 * sc))], fill=(255, 255, 255, 255))
        d.ellipse([cx - int(20 * sc), cy - int(7 * sc), cx - int(14 * sc), cy - int(1 * sc)], fill=(244, 63, 94, 255))

    elif "paus" in nm or em in ("🐳", "🐋"):
        if "dewa" in nm:
            # Golden halo above Paus Dewa Aether
            d.ellipse([cx - int(16 * sc), cy - int(30 * sc), cx + int(16 * sc), cy - int(21 * sc)], outline=(254, 240, 138, 255), width=max(2, int(3 * sc)))
        d.polygon([(cx + int(18 * sc), cy + int(2 * sc)), (cx + int(36 * sc), cy - int(12 * sc)), (cx + int(36 * sc), cy + int(13 * sc))], fill=(202, 138, 4, 255), outline=hi)
        d.ellipse([cx - int(34 * sc), cy - int(15 * sc), cx + int(24 * sc), cy + int(16 * sc)], fill=(254, 243, 199, 255), outline=(250, 204, 21, 255), width=2)
        d.pieslice([cx - int(32 * sc), cy - int(1 * sc), cx + int(20 * sc), cy + int(16 * sc)], 0, 180, fill=(226, 232, 240, 230))
        # Golden pectoral fin & armor sheen
        d.polygon([(cx - int(4 * sc), cy + int(5 * sc)), (cx + int(14 * sc), cy + int(18 * sc)), (cx + int(4 * sc), cy + int(2 * sc))], fill=(250, 204, 21, 255), outline=(254, 249, 195, 255))
        d.ellipse([cx - int(22 * sc), cy - int(5 * sc), cx - int(16 * sc), cy + int(1 * sc)], fill=(250, 204, 21, 255))

    elif "chronos" in nm:
        # Golden Roman clockwork ring behind Naga Waktu Chronos
        d.ellipse([cx - int(28 * sc), cy - int(26 * sc), cx + int(28 * sc), cy + int(26 * sc)], outline=(250, 204, 21, 215), width=max(2, int(2.5 * sc)))
        d.ellipse([cx - int(21 * sc), cy - int(19 * sc), cx + int(21 * sc), cy + int(19 * sc)], outline=(254, 240, 138, 160), width=1)
        pts = [(cx - int(20 * sc), cy + int(14 * sc)), (cx - int(6 * sc), cy - int(8 * sc)), (cx + int(10 * sc), cy + int(10 * sc)), (cx + int(24 * sc), cy - int(12 * sc))]
        d.line(pts, fill=(30, 58, 138, 255), width=max(6, int(13 * sc)), joint="curve")
        d.line(pts, fill=(147, 197, 253, 255), width=max(4, int(8 * sc)), joint="curve")
        d.ellipse([cx - int(28 * sc), cy - int(2 * sc), cx - int(10 * sc), cy + int(14 * sc)], fill=(219, 234, 254, 255), outline=(250, 204, 21, 255), width=2)
        d.polygon([(cx - int(24 * sc), cy - int(2 * sc)), (cx - int(32 * sc), cy - int(15 * sc)), (cx - int(16 * sc), cy - int(1 * sc))], fill=(250, 204, 21, 255))
        d.ellipse([cx - int(23 * sc), cy + int(3 * sc), cx - int(18 * sc), cy + int(8 * sc)], fill=(250, 204, 21, 255))

    elif "naga" in nm or "hydra" in nm or "ular" in nm or "leviathan" in nm or em in ("🐉", "🐲", "🐍", "🌊"):
        pts = [(cx - int(22 * sc), cy + int(14 * sc)), (cx - int(6 * sc), cy - int(10 * sc)), (cx + int(10 * sc), cy + int(10 * sc)), (cx + int(24 * sc), cy - int(10 * sc))]
        d.line(pts, fill=dark, width=max(6, int(13 * sc)), joint="curve")
        d.line(pts, fill=body, width=max(4, int(8 * sc)), joint="curve")
        d.ellipse([cx - int(28 * sc), cy, cx - int(10 * sc), cy + int(16 * sc)], fill=dark, outline=hi, width=2)
        d.polygon([(cx - int(24 * sc), cy), (cx - int(31 * sc), cy - int(13 * sc)), (cx - int(16 * sc), cy + int(2 * sc))], fill=body, outline=hi)
        d.ellipse([cx - int(22 * sc), cy + int(5 * sc), cx - int(17 * sc), cy + int(10 * sc)], fill=(244, 63, 94, 255))

    elif "phoenix" in nm or em == "🦅":
        # Radiant spread-wing Phoenix Inti Aether
        d.polygon([(cx, cy - int(24 * sc)), (cx + int(34 * sc), cy - int(10 * sc)), (cx + int(16 * sc), cy + int(4 * sc)), (cx, cy + int(24 * sc)), (cx - int(16 * sc), cy + int(4 * sc)), (cx - int(34 * sc), cy - int(10 * sc))], fill=(249, 115, 22, 245), outline=(254, 240, 138, 255))
        d.polygon([(cx, cy - int(15 * sc)), (cx + int(22 * sc), cy - int(6 * sc)), (cx + int(10 * sc), cy + int(4 * sc)), (cx, cy + int(15 * sc)), (cx - int(10 * sc), cy + int(4 * sc)), (cx - int(22 * sc), cy - int(6 * sc))], fill=(250, 204, 21, 255))
        d.ellipse([cx - int(6 * sc), cy - int(7 * sc), cx + int(6 * sc), cy + int(5 * sc)], fill=(255, 255, 255, 255))

    elif "koi" in nm:
        # Flowing Red & White Koi Abadi Semesta
        d.polygon([(cx + int(12 * sc), cy), (cx + int(30 * sc), cy - int(16 * sc)), (cx + int(24 * sc), cy), (cx + int(30 * sc), cy + int(16 * sc))], fill=(248, 250, 252, 225), outline=hi)
        d.ellipse([cx - int(26 * sc), cy - int(14 * sc), cx + int(18 * sc), cy + int(14 * sc)], fill=(248, 250, 252, 255), outline=hi, width=2)
        d.ellipse([cx - int(14 * sc), cy - int(10 * sc), cx + int(2 * sc), cy + int(4 * sc)], fill=(225, 29, 72, 240))
        d.ellipse([cx + int(2 * sc), cy - int(6 * sc), cx + int(13 * sc), cy + int(6 * sc)], fill=(225, 29, 72, 230))
        d.ellipse([cx - int(19 * sc), cy - int(4 * sc), cx - int(14 * sc), cy + int(1 * sc)], fill=(15, 23, 42, 255))

    elif "narwhal" in nm or em == "🦄":
        d.polygon([(cx - 18, cy - 2), (cx - 36, cy - 10), (cx - 16, cy + 3)], fill=(186, 230, 253, 255), outline=hi)
        d.polygon([(cx + 12, cy), (cx + 24, cy - 10), (cx + 24, cy + 10)], fill=dark)
        d.ellipse([cx - 18, cy - 11, cx + 15, cy + 11], fill=body, outline=hi, width=2)
    elif "lumba" in nm or em == "🐬":
        d.polygon([(cx - 4, cy - 9), (cx + 4, cy - 21), (cx + 8, cy - 8)], fill=dark)
        d.polygon([(cx + 14, cy + 2), (cx + 25, cy - 8), (cx + 25, cy + 10)], fill=dark)
        d.ellipse([cx - 22, cy - 10, cx + 17, cy + 10], fill=body, outline=hi, width=2)
    elif "penyu" in nm or em == "🐢":
        d.ellipse([cx - 20, cy - 14, cx - 8, cy - 4], fill=(52, 211, 153, 255))
        d.ellipse([cx + 8, cy - 14, cx + 20, cy - 4], fill=(52, 211, 153, 255))
        d.ellipse([cx - 16, cy - 12, cx + 16, cy + 14], fill=dark, outline=hi, width=2)
        d.ellipse([cx - 11, cy - 8, cx + 11, cy + 9], fill=body)
    elif "pari" in nm:
        d.polygon([(cx, cy - 16), (cx + 24, cy), (cx, cy + 14), (cx - 24, cy)], fill=body, outline=hi)
        d.line([(cx, cy + 13), (cx + 4, cy + 24)], fill=dark, width=3)
    elif "buntal" in nm or em == "🐡":
        for ang in range(0, 360, 36):
            rad = math.radians(ang)
            d.line([(cx + int(13 * math.cos(rad)), cy + int(13 * math.sin(rad))), (cx + int(20 * math.cos(rad)), cy + int(20 * math.sin(rad)))], fill=hi, width=2)
        d.ellipse([cx - 15, cy - 15, cx + 15, cy + 15], fill=body, outline=hi, width=2)
    elif "kuda laut" in nm or em == "🐴":
        pts = [(cx - 4, cy - 16), (cx + 6, cy - 8), (cx + 4, cy + 6), (cx - 6, cy + 16), (cx + 2, cy + 18)]
        d.line(pts, fill=dark, width=10, joint="curve")
        d.line(pts, fill=body, width=6, joint="curve")
    elif "belut" in nm or em == "⚡":
        pts = [(cx - 20, cy + 6), (cx - 8, cy - 10), (cx + 6, cy + 8), (cx + 20, cy - 8)]
        d.line(pts, fill=dark, width=10, joint="curve")
        d.line(pts, fill=body, width=6, joint="curve")
    elif "gurita" in nm or "kraken" in nm or em == "🐙":
        for dx in (-15, -7, 0, 7, 15):
            d.line([(cx + dx // 2, cy + 3), (cx + dx, cy + 18)], fill=dark, width=5)
            d.line([(cx + dx // 2, cy + 3), (cx + dx, cy + 16)], fill=body, width=3)
        d.ellipse([cx - 15, cy - 16, cx + 15, cy + 10], fill=body, outline=hi, width=2)
    elif "cumi" in nm or em == "🦑":
        for dx in (-8, -2, 4, 10):
            d.line([(cx + dx // 2, cy + 6), (cx + dx, cy + 20)], fill=dark, width=4)
        d.polygon([(cx, cy - 20), (cx + 14, cy + 4), (cx - 14, cy + 4)], fill=body, outline=hi)
    elif "angler" in nm or em == "🏮":
        d.polygon([(cx + 10, cy), (cx + 22, cy - 10), (cx + 22, cy + 10)], fill=dark)
        d.ellipse([cx - 16, cy - 13, cx + 14, cy + 13], fill=body, outline=hi, width=2)
        d.ellipse([cx - 26, cy - 14, cx - 18, cy - 6], fill=(253, 224, 71, 255))
    else:
        d.polygon([(cx + 11, cy), (cx + 24, cy - 13), (cx + 24, cy + 13)], fill=dark, outline=hi)
        d.ellipse([cx - 20, cy - 13, cx + 15, cy + 13], fill=body, outline=hi, width=2)
        if "lele" in nm:
            d.line([(cx - 19, cy + 2), (cx - 27, cy + 8)], fill=hi, width=2)
            d.line([(cx - 19, cy - 1), (cx - 27, cy - 6)], fill=hi, width=2)

    # Front orbital energy ring & golden sparkles for Legendary/Mythic
    if rarity in ("secret", "primordial", "transcendent", "divine", "legendary", "mythic"):
        d.arc([cx - int(58 * sc), cy - int(22 * sc), cx + int(58 * sc), cy + int(28 * sc)], 5, 175, fill=(254, 240, 138, 235), width=max(1, int(2.5 * sc)))
        for sx, sy in [(cx - int(44 * sc), cy - int(22 * sc)), (cx + int(42 * sc), cy - int(20 * sc)), (cx - int(36 * sc), cy + int(20 * sc))]:
            d.line([(sx - 4, sy), (sx + 4, sy)], fill=(254, 249, 195, 255), width=2)
            d.line([(sx, sy - 4), (sx, sy + 4)], fill=(254, 249, 195, 255), width=2)

    img.alpha_composite(overlay)


def generate_museum_card_png(
    display_name: str,
    total_qty: int,
    max_slots: int,
    total_val: int,
    likes_count: int,
    items: list[dict],
) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    W, H = 960, 520
    img = Image.new("RGBA", (W, H), (8, 10, 20, 255))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(8 + 10 * t), int(10 + 10 * t), int(22 + 22 * t), 255))
    draw.rounded_rectangle([12, 12, W - 12, H - 12], radius=22, outline=(56, 189, 248, 180), width=3)

    f_title = _pil_font(26, bold=True)
    f_sub = _pil_font(15, bold=False)
    f_stat = _pil_font(16, bold=True)
    f_card_t = _pil_font(14, bold=True)
    f_card_s = _pil_font(13, bold=True)

    draw.polygon(_chamfer_rect(26, 20, W - 26, 84, 12), fill=(14, 20, 40, 235), outline=(56, 189, 248, 185), width=2)
    hx, hy = 58, 52
    draw.polygon([(hx, hy - 20), (hx + 18, hy - 10), (hx + 18, hy + 10), (hx, hy + 20), (hx - 18, hy + 10), (hx - 18, hy - 10)], fill=(30, 41, 82, 255), outline=(250, 204, 21, 245), width=2)
    draw.rectangle([hx - 9, hy - 6, hx + 9, hy - 3], fill=(250, 204, 21, 255))
    draw.rectangle([hx - 7, hy - 2, hx - 4, hy + 7], fill=(248, 250, 252, 255))
    draw.rectangle([hx - 1, hy - 2, hx + 2, hy + 7], fill=(248, 250, 252, 255))
    draw.rectangle([hx + 5, hy - 2, hx + 8, hy + 7], fill=(248, 250, 252, 255))
    draw.rectangle([hx - 10, hy + 8, hx + 10, hy + 11], fill=(250, 204, 21, 255))

    clean_name = "".join(ch for ch in (display_name or "Collector") if ord(ch) < 0x10000)[:20]
    draw.text((88, 28), "AETHERBOT // MUSEUM PRIBADI 3D", font=f_sub, fill=(56, 189, 248, 255))
    draw.text((88, 48), clean_name, font=f_title, fill=(248, 250, 252, 255))

    pills = [
        (f"SLOT: {total_qty}/{max_slots}", (56, 189, 248)),
        (f"LIKES: {likes_count}", (244, 63, 94)),
        (f"NILAI: {format_cash(total_val)}", (250, 204, 21)),
    ]
    px = W - 38
    for label, col in reversed(pills):
        bbox = draw.textbbox((0, 0), label, font=f_stat)
        tw = bbox[2] - bbox[0]
        pw = tw + 24
        draw.polygon(_chamfer_rect(px - pw, 33, px, 71, 8), fill=(12, 16, 32, 245), outline=(*col, 230), width=2)
        draw.text((px - pw + 12, 42), label, font=f_stat, fill=(248, 250, 252, 255))
        px -= pw + 10

    draw.line([(34, 92), (W - 34, 92)], fill=(56, 189, 248, 125), width=2)

    rarity_colors = {
        "secret": (255, 255, 255),
        "primordial": (251, 146, 60),
        "transcendent": (192, 132, 252),
        "divine": (56, 189, 248),
        "legendary": (250, 204, 21),
        "mythic": (217, 70, 239),
        "epic": (249, 115, 22),
        "rare": (168, 85, 247),
        "uncommon": (59, 130, 246),
        "common": (34, 197, 94),
        "trash": (100, 116, 139),
    }

    if not items:
        draw.rounded_rectangle([34, 114, W - 34, H - 30], radius=18, fill=(16, 22, 40, 200), outline=(100, 116, 139, 140), width=2)
        draw.text((300, 280), "ETALASE MUSEUM MASIH KOSONG", font=f_stat, fill=(148, 163, 184, 255))
    else:
        top6 = items[:6]
        cols = 3
        cw, ch = 282, 186
        gap_x, gap_y = 22, 18
        start_x, start_y = 35, 108
        name_to_art_key = {
            "paus dewa aether": "aether_god_whale",
            "ular laut neptunus": "neptune_serpent",
            "naga waktu chronos": "chronos_dragon",
            "megalodon gerhana": "eclipse_megalodon",
            "koi abadi semesta": "eternal_world_koi",
            "phoenix inti aether": "aether_core_phoenix",
            "hiu siber": "cyber_shark",
            "penyu zamrud": "emerald_turtle",
            "lumba-lumba prisma": "prism_dolphin",
            "pari halilintar": "thunder_ray",
            "gurita amethyst": "amethyst_octo",
            "kuda laut neon": "neon_seahorse",
            "paus bintang": "star_whale",
            "anglerfish magma": "lava_angler",
            "narwhal es": "frost_narwhal",
            "naga laut mini": "sea_dragon",
            "hydra samudra": "crimson_hydra",
            "kraken badai": "storm_kraken",
            "mahkota poseidon": "poseidon_crown",
            "leviathan abyss": "abyss_leviathan",
            "mutiara void": "void_pearl",
            "kraken emas": "golden_kraken",
            "koi phoenix kosmik": "celestial_phoenix_fish",
            "ular laut gerhana": "eclipse_serpent",
            "pari seraphim": "seraphim_ray",
            "ubur-ubur aurelia": "aurelia_jelly",
            "marlin valkyrie": "valkyrie_marlin",
            "penyu solaris": "solaris_turtle",
            "koi zephyr surga": "zephyr_koi",
            "paus malaikat": "archangel_whale",
            "leviathan nebula": "nebula_leviathan",
            "hiu pulsar": "pulsar_shark",
            "hydra astral": "astral_hydra",
            "kraken quasar": "quasar_kraken",
            "ular infinity": "infinity_serpent",
            "koi galaksi abadi": "galaxy_phoenix_koi",
            "megalodon genesis": "genesis_megalodon",
            "behemoth kekacauan": "chaos_behemoth",
            "penyu titan dunia": "titan_world_turtle",
            "naga keabadian": "eternity_dragon",
            "leviathan omega": "omega_leviathan",
            "dewa asal aether": "origin_aether_god",
            "koi glitch anomali": "glitch_phantom_koi",
            "raja void gerhana": "eclipse_void_monarch",
            "ikan nol: penguasa aether": "zero_aether_sovereign",
        }
        base_dir = os.path.dirname(os.path.abspath(__file__))
        art_dirs = [
            os.path.join(base_dir, "assets"),
            os.path.join("/data/app", "assets"),
            "assets",
            base_dir,
            os.path.join(base_dir, "assets", "legend_fish"),
            os.path.join(base_dir, "assets", "rare_fish"),
            os.path.join(base_dir, "assets", "epic_fish"),
            os.path.join(base_dir, "assets", "mythic_fish"),
        ]

        for idx, it in enumerate(top6):
            r_idx = idx // cols
            c_idx = idx % cols
            x0 = start_x + c_idx * (cw + gap_x)
            y0 = start_y + r_idx * (ch + gap_y)
            rar = it.get("rarity", "common")
            rcol = rarity_colors.get(rar, (56, 189, 248))
            art_key = it.get("key") or name_to_art_key.get((it.get("name") or "").strip().lower(), "")
            art_path = ""
            if art_key:
                for d_path in art_dirs:
                    cand = os.path.join(d_path, f"{art_key}.png")
                    if os.path.isfile(cand):
                        art_path = cand
                        break
            if art_path and os.path.isfile(art_path):
                try:
                    art_im = Image.open(art_path).convert("RGBA").resize((cw, ch), Image.Resampling.LANCZOS)
                    mask = Image.new("L", (cw, ch), 0)
                    ImageDraw.Draw(mask).polygon(_chamfer_rect(0, 0, cw, ch, 12), fill=255)
                    img.paste(art_im, (x0, y0), mask)
                    qty_val = int(it.get("qty", 1))
                    if qty_val != 1:
                        qtxt = f"x{qty_val}"
                        draw.polygon(_chamfer_rect(x0 + cw - 54, y0 + 10, x0 + cw - 10, y0 + 36, 7), fill=(10, 12, 24, 240), outline=(*rcol, 235), width=2)
                        qb = draw.textbbox((0, 0), qtxt, font=f_card_t)
                        draw.text((x0 + cw - 32 - (qb[2] - qb[0]) // 2, y0 + 15), qtxt, font=f_card_t, fill=(248, 250, 252, 255))
                    continue
                except Exception:
                    pass

            # Full-art TCG chamfered card base & glow
            card_ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
            cd = ImageDraw.Draw(card_ov)
            outer_poly = _chamfer_rect(x0, y0, x0 + cw, y0 + ch, 14)
            inner_poly = _chamfer_rect(x0 + 5, y0 + 5, x0 + cw - 5, y0 + ch - 5, 11)

            if rar in ("secret", "primordial", "transcendent", "divine", "legendary"):
                cd.polygon(_chamfer_rect(x0 - 3, y0 - 3, x0 + cw + 3, y0 + ch + 3, 16), outline=(244, 63, 94, 150), width=4)
                cd.polygon(outer_poly, fill=(24, 12, 34, 245), outline=(250, 204, 21, 255), width=3)
                cd.polygon(inner_poly, outline=(244, 63, 94, 195), width=2)
                # Cosmic stardust inside card
                for sx, sy in [(x0 + 40, y0 + 55), (x0 + cw - 45, y0 + 62), (x0 + 65, y0 + 135), (x0 + cw - 70, y0 + 125)]:
                    cd.ellipse([sx - 2, sy - 2, sx + 2, sy + 2], fill=(254, 240, 138, 210))
            elif rar == "mythic":
                cd.polygon(outer_poly, fill=(24, 14, 38, 245), outline=(217, 70, 239, 245), width=3)
                cd.polygon(inner_poly, outline=(250, 204, 21, 150), width=1)
            else:
                cd.polygon(outer_poly, fill=(14, 20, 38, 240), outline=(*rcol, 220), width=2)
                cd.polygon(inner_poly, outline=(255, 255, 255, 45), width=1)
            img.alpha_composite(card_ov)

            # Center hero 3D creature full-art
            _draw_3d_creature_icon(
                img, x0 + cw // 2, y0 + ch // 2 - 2, 74,
                it.get("emoji", "🐟"), rcol,
                name=it.get("name", ""), rarity=rar,
            )

            # Top-left chamfered Name Banner + Top-right Qty Badge
            fname = "".join(ch for ch in it.get("name", "Ikan") if ord(ch) < 0x10000)[:20]
            nb = draw.textbbox((0, 0), fname, font=f_card_t)
            nw = min(cw - 74, (nb[2] - nb[0]) + 24)
            draw.polygon(_chamfer_rect(x0 + 10, y0 + 10, x0 + 10 + nw, y0 + 36, 7), fill=(10, 12, 24, 230), outline=(*rcol, 230), width=2)
            draw.text((x0 + 20, y0 + 15), fname, font=f_card_t, fill=(248, 250, 252, 255))

            qtxt = f"x{it.get('qty', 1)}"
            draw.polygon(_chamfer_rect(x0 + cw - 54, y0 + 10, x0 + cw - 10, y0 + 36, 7), fill=(10, 12, 24, 230), outline=(*rcol, 230), width=2)
            qb = draw.textbbox((0, 0), qtxt, font=f_card_t)
            draw.text((x0 + cw - 32 - (qb[2] - qb[0]) // 2, y0 + 15), qtxt, font=f_card_t, fill=(248, 250, 252, 255))

            # Bottom-left Price Tag with faceted gem icon
            ptxt = format_cash(int(it.get("price", 0)))
            pb = draw.textbbox((0, 0), ptxt, font=f_card_s)
            pw = min(cw - 78, (pb[2] - pb[0]) + 40)
            draw.polygon(_chamfer_rect(x0 + 10, y0 + ch - 36, x0 + 10 + pw, y0 + ch - 10, 7), fill=(10, 12, 24, 235), outline=(*rcol, 230), width=2)
            gx, gy = x0 + 23, y0 + ch - 23
            draw.polygon([(gx, gy - 7), (gx + 6, gy), (gx, gy + 7), (gx - 6, gy)], fill=(*rcol, 255), outline=(255, 255, 255, 220))
            draw.text((x0 + 35, y0 + ch - 30), ptxt, font=f_card_s, fill=(254, 249, 195, 255))

            # Bottom-right Circular Crest Medallion
            mx, my = x0 + cw - 30, y0 + ch - 30
            draw.ellipse([mx - 20, my - 20, mx + 20, my + 20], fill=(12, 14, 26, 245), outline=(*rcol, 255), width=2)
            _draw_3d_creature_icon(img, mx, my, 24, it.get("emoji", "🐟"), rcol, name=it.get("name", ""), rarity="common")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# =========================================
# PIL ATM BANK CARD GENERATOR (!balance)
# =========================================

ATM_CARD_THEMES = {
    "obsidian": {"name": "Obsidian Cyber", "price": 0, "c1": (10, 15, 32), "c2": (24, 38, 72), "accent": (56, 189, 248), "text": (248, 250, 252)},
    "gold": {"name": "Imperial Gold", "price": 75_000, "c1": (18, 16, 14), "c2": (48, 38, 18), "accent": (250, 204, 21), "text": (254, 249, 195)},
    "aurora": {"name": "Aurora Prism", "price": 100_000, "c1": (10, 30, 36), "c2": (36, 20, 68), "accent": (52, 211, 153), "text": (240, 253, 250)},
    "crimson": {"name": "Crimson Syndicate", "price": 150_000, "c1": (24, 10, 18), "c2": (64, 16, 32), "accent": (244, 63, 94), "text": (255, 241, 242)},
    "abyss": {"name": "Abyssal Ocean", "price": 200_000, "c1": (6, 20, 40), "c2": (12, 58, 92), "accent": (34, 211, 238), "text": (236, 254, 255)},
    "galaxy": {"name": "Cosmic Nebula", "price": 350_000, "c1": (18, 10, 42), "c2": (58, 22, 92), "accent": (192, 132, 252), "text": (250, 245, 255)},
    "holo_mythic": {"name": "Mythic Holographic", "price": 1_000_000, "c1": (24, 12, 46), "c2": (16, 56, 86), "accent": (232, 121, 249), "text": (250, 245, 255)},
    "sovereign_gold": {"name": "Sovereign Gold", "price": 3_000_000, "c1": (14, 12, 10), "c2": (62, 44, 12), "accent": (253, 224, 71), "text": (254, 249, 195)},
}


def get_owned_atm_themes(user_id: int | str, db=None) -> set[str]:
    uid = str(user_id)
    def _q(conn):
        rows = conn.execute("SELECT theme_key FROM user_owned_atm_themes WHERE user_id = ?", (uid,)).fetchall()
        return {"obsidian"} | {r["theme_key"] for r in rows if r["theme_key"] in ATM_CARD_THEMES}
    if db is not None:
        return _q(db)
    with get_db() as _db:
        return _q(_db)


def get_daily_flash_sale() -> dict:
    import hashlib
    today = now_utc().astimezone(JAKARTA).strftime("%Y-%m-%d")
    d = hashlib.sha256(f"aether_fs_{today}".encode()).digest()[0] % 2
    if d == 0:
        return {"key": f"flash_{today}", "name": "2× Umpan Mythic (Diskon 25%)", "price": 28000, "bait": ("bait_mythic", 2), "repair": False}
    return {"key": f"flash_{today}", "name": "Repair Full + 2× Umpan Neon", "price": 18000, "bait": ("bait_neon", 2), "repair": True}


def generate_balance_card_png(
    display_name: str,
    user_id: int | str,
    wallet: int,
    bank: int,
    total: int,
    voice_earned: int,
    voice_cap: int,
    theme_key: str = "obsidian",
    title_text: str = "",
) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    th = ATM_CARD_THEMES.get(theme_key, ATM_CARD_THEMES["obsidian"])
    c1, c2, acc, txt = th["c1"], th["c2"], th["accent"], th["text"]

    W, H = 860, 496
    img = Image.new("RGBA", (W, H), (8, 12, 24, 255))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        t = y / H
        r = int(c1[0] + (c2[0] - c1[0]) * t)
        g = int(c1[1] + (c2[1] - c1[1]) * t)
        b = int(c1[2] + (c2[2] - c1[2]) * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([W - 340, -140, W + 120, 320], fill=(*acc, 36))
    od.ellipse([-120, H - 240, 260, H + 120], fill=(*acc, 24))
    for gx in range(40, W, 60):
        od.line([(gx, 0), (gx - 90, H)], fill=(*acc, 16), width=2)
    img.alpha_composite(ov)

    draw.rounded_rectangle([14, 14, W - 14, H - 14], radius=28, outline=(*acc, 210), width=3)
    draw.rounded_rectangle([22, 22, W - 22, H - 22], radius=22, outline=(255, 255, 255, 35), width=1)

    def _fit_text(label: str, max_w: int, start_sz: int, min_sz: int = 12, bold: bool = True):
        s_txt = str(label or "")
        for sz in range(start_sz, min_sz - 1, -1):
            fn = _pil_font(sz, bold=bold)
            if draw.textlength(s_txt, font=fn) <= max_w:
                return s_txt, fn
        fn = _pil_font(min_sz, bold=bold)
        while len(s_txt) > 3 and draw.textlength(s_txt + "...", font=fn) > max_w:
            s_txt = s_txt[:-1]
        return (s_txt + "..." if s_txt != str(label or "") else s_txt), fn

    def _compact_amount(val: int) -> str:
        n = abs(int(val))
        sign = "-" if int(val) < 0 else ""
        for div, suf in ((10**15, "Qa"), (10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K")):
            if n >= div:
                v = n / div
                s = f"{v:.2f}".rstrip("0").rstrip(".")
                return f"{sign}{s}{suf}"
        return f"{int(val):,}".replace(",", ".")

    def _fit_amount(val: int, max_w: int, start_sz: int, min_sz: int = 15):
        full_str = f"{int(val):,}".replace(",", ".")
        for sz in range(start_sz, min_sz - 1, -1):
            fn = _pil_font(sz, bold=True)
            if draw.textlength(full_str, font=fn) <= max_w:
                return full_str, fn
        comp_str = _compact_amount(val)
        for sz in range(start_sz, min_sz - 1, -1):
            fn = _pil_font(sz, bold=True)
            if draw.textlength(comp_str, font=fn) <= max_w:
                return comp_str, fn
        return comp_str, _pil_font(min_sz, bold=True)

    f_sub = _pil_font(13, bold=False)
    f_sub_b = _pil_font(13, bold=True)
    f_num = _pil_font(22, bold=True)
    f_lbl = _pil_font(14, bold=False)

    # Header
    brand_txt, f_brand = _fit_text("AETH BANK // PLATINUM QUANTUM CARD", W - 260, 21, 14, bold=True)
    draw.text((46, 40), brand_txt, font=f_brand, fill=(*txt, 255))
    tier = "SOVEREIGN" if total >= 5_000_000 else ("DIAMOND" if total >= 1_000_000 else ("GOLD" if total >= 250_000 else "STANDARD"))
    tier_txt = f"TIER: {tier}"
    tw_tier = int(draw.textlength(tier_txt, font=f_sub_b))
    pill_w = max(136, tw_tier + 28)
    pill_x0 = W - 44 - pill_w
    _ov_tier = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(_ov_tier).rounded_rectangle([pill_x0, 35, W - 44, 71], radius=12, fill=(*acc, 60), outline=(*acc, 225), width=2)
    img.alpha_composite(_ov_tier)
    draw = ImageDraw.Draw(img)
    draw.text((pill_x0 + (pill_w - tw_tier) // 2, 44), tier_txt, font=f_sub_b, fill=(*txt, 255))

    # Chip + contactless + masked card number
    cx0, cy0 = 48, 92
    draw.rounded_rectangle([cx0, cy0, cx0 + 70, cy0 + 50], radius=10, fill=(234, 179, 8, 255), outline=(254, 240, 138, 255), width=2)
    draw.line([(cx0 + 23, cy0), (cx0 + 23, cy0 + 50)], fill=(161, 98, 7, 255), width=2)
    draw.line([(cx0 + 47, cy0), (cx0 + 47, cy0 + 50)], fill=(161, 98, 7, 255), width=2)
    draw.line([(cx0, cy0 + 25), (cx0 + 70, cy0 + 25)], fill=(161, 98, 7, 255), width=2)
    for r_arc in (12, 22, 32):
        draw.arc([cx0 + 80, cy0 + 25 - r_arc // 2, cx0 + 80 + r_arc, cy0 + 25 + r_arc // 2], 300, 60, fill=(*acc, 220), width=2)

    uid_str = str(user_id).zfill(8)
    card_no = f"4829   ••••   ••••   {uid_str[-4:]}"
    draw.text((178, 104), card_no, font=f_num, fill=(*txt, 235))

    # Row 1: Full-width TOTAL WEALTH box
    tx0, ty0, tw_box, th_box = 46, 162, W - 92, 86
    _ov_tbox = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(_ov_tbox).rounded_rectangle([tx0, ty0, tx0 + tw_box, ty0 + th_box], radius=16, fill=(10, 14, 26, 175), outline=(*acc, 195), width=2)
    img.alpha_composite(_ov_tbox)
    draw = ImageDraw.Draw(img)
    draw.text((tx0 + 20, ty0 + 14), "TOTAL WEALTH", font=f_sub_b, fill=(*acc, 255))
    unit_t = "AETH CASH"
    ut_w = int(draw.textlength(unit_t, font=f_sub))
    draw.text((tx0 + tw_box - 20 - ut_w, ty0 + 14), unit_t, font=f_sub, fill=(*txt, 170))
    total_str, f_total = _fit_amount(total, tw_box - 40, start_sz=34, min_sz=18)
    draw.text((tx0 + 20, ty0 + 36), total_str, font=f_total, fill=(*txt, 255))

    # Row 2: Two wide columns (WALLET & BANK VAULT)
    gap = 16
    col_w = (W - 92 - gap) // 2
    sub_boxes = [
        ("WALLET", wallet, 46, 262, col_w),
        ("BANK VAULT", bank, 46 + col_w + gap, 262, col_w),
    ]
    for lbl, val, bx, by, bw in sub_boxes:
        _ov_sbox = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(_ov_sbox).rounded_rectangle([bx, by, bx + bw, by + 84], radius=16, fill=(10, 14, 26, 165), outline=(*acc, 155), width=2)
        img.alpha_composite(_ov_sbox)
        draw = ImageDraw.Draw(img)
        draw.text((bx + 20, by + 13), lbl, font=f_sub_b, fill=(*acc, 255))
        unit_s = "AETH"
        us_w = int(draw.textlength(unit_s, font=f_sub))
        draw.text((bx + bw - 20 - us_w, by + 13), unit_s, font=f_sub, fill=(*txt, 170))
        val_str, f_val = _fit_amount(val, bw - 40, start_sz=28, min_sz=15)
        draw.text((bx + 20, by + 37), val_str, font=f_val, fill=(*txt, 255))

    # Voice reward progress bar
    vr_txt, f_vr = _fit_text(
        f"VOICE REWARD HARI INI: {format_cash(voice_earned)} / {format_cash(voice_cap)}",
        W - 92, 14, 11, bold=False
    )
    draw.text((46, 366), vr_txt, font=f_vr, fill=(*txt, 220))
    bar_x0, bar_y0, bar_x1, bar_y1 = 46, 392, W - 46, 412
    draw.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=10, fill=(10, 14, 26, 210), outline=(*acc, 120), width=1)
    pct = max(0.0, min(1.0, voice_earned / max(1, voice_cap)))
    fill_w = int((bar_x1 - bar_x0) * pct)
    if fill_w > 12:
        draw.rounded_rectangle([bar_x0 + 2, bar_y0 + 2, bar_x0 + fill_w - 2, bar_y1 - 2], radius=8, fill=(*acc, 235))

    # Footer: Theme right-aligned, Cardholder & Title auto-fitted so they never overlap
    theme_lbl, f_theme = _fit_text(f"THEME: {th['name'].upper()}", 230, 13, 10, bold=True)
    theme_w = int(draw.textlength(theme_lbl, font=f_theme))
    theme_x = W - 46 - theme_w
    left_max_w = max(240, theme_x - 46 - 24)

    draw.text((46, 428), "CARDHOLDER", font=f_sub, fill=(*acc, 220))
    if title_text:
        raw_title = "".join(ch for ch in str(title_text) if ord(ch) < 0x10000).strip().upper()
        if raw_title:
            px0 = 152
            pill_max_w = max(80, theme_x - px0 - 20)
            clean_title, f_title = _fit_text(raw_title, pill_max_w - 20, 12, 10, bold=True)
            tw = int(draw.textlength(clean_title, font=f_title)) + 20
            _ov_tpill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(_ov_tpill).rounded_rectangle([px0, 424, px0 + tw, 445], radius=8, fill=(*acc, 65), outline=(*acc, 220), width=1)
            img.alpha_composite(_ov_tpill)
            draw = ImageDraw.Draw(img)
            draw.text((px0 + 10, 428), clean_title, font=f_title, fill=(*txt, 255))

    clean_name_raw = "".join(ch for ch in (display_name or "MEMBER") if ord(ch) < 0x10000).strip().upper() or "MEMBER"
    clean_name, f_big = _fit_text(clean_name_raw, left_max_w, 26, 15, bold=True)
    draw.text((46, 448), clean_name, font=f_big, fill=(*txt, 255))
    draw.text((theme_x, 454), theme_lbl, font=f_theme, fill=(*txt, 175))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def generate_stock_chart_png(
    symbol: str,
    name: str,
    sector: str,
    prices: list[int],
    cur_price: int,
    prev_price: int,
) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    W, H = 860, 420
    img = Image.new("RGBA", (W, H), (10, 15, 28, 255))
    draw = ImageDraw.Draw(img)

    is_up = cur_price >= prev_price
    line_col = (34, 197, 94) if is_up else (244, 63, 94)
    pct = ((cur_price - prev_price) / max(1, prev_price)) * 100.0
    sign = "+" if pct >= 0 else ""

    draw.rounded_rectangle([12, 12, W - 12, H - 12], radius=20, outline=(*line_col, 170), width=3)
    f_title = _pil_font(24, bold=True)
    f_sub = _pil_font(15, bold=False)
    f_big = _pil_font(26, bold=True)

    draw.text((34, 30), f"{symbol} • {name} ({sector})", font=f_sub, fill=(148, 163, 184, 255))
    draw.text((34, 54), f"AETH STOCK CHART", font=f_title, fill=(248, 250, 252, 255))
    draw.text((W - 290, 36), f"{format_cash(cur_price)}", font=f_big, fill=(*line_col, 255))
    draw.text((W - 290, 68), f"{sign}{pct:.2f}% vs sesi lalu", font=f_sub, fill=(*line_col, 255))

    # Plot area
    px0, py0, px1, py1 = 56, 112, W - 40, H - 48
    draw.rounded_rectangle([px0, py0, px1, py1], radius=12, fill=(15, 22, 40, 230), outline=(51, 65, 85, 160), width=1)
    for gy in range(py0 + 35, py1, 45):
        draw.line([(px0 + 10, gy), (px1 - 10, gy)], fill=(51, 65, 85, 80), width=1)

    pts_list = list(prices) if len(prices) >= 2 else [prev_price, cur_price]
    mn, mx = min(pts_list), max(pts_list)
    span = max(1, mx - mn)

    coords = []
    n = len(pts_list)
    for idx, val in enumerate(pts_list):
        x = px0 + 24 + int((idx / max(1, n - 1)) * (px1 - px0 - 48))
        y = py1 - 24 - int(((val - mn) / span) * (py1 - py0 - 48))
        coords.append((x, y))

    # Shaded polygon under curve
    poly_pts = [(coords[0][0], py1 - 8)] + coords + [(coords[-1][0], py1 - 8)]
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.polygon(poly_pts, fill=(*line_col, 42))
    od.line(coords, fill=(*line_col, 255), width=4, joint="curve")
    for x, y in coords:
        od.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(248, 250, 252, 255), outline=(*line_col, 255), width=2)
    img.alpha_composite(overlay)

    draw.text((px0 + 12, py0 + 8), f"High: {format_cash(mx)}", font=f_sub, fill=(148, 163, 184, 255))
    draw.text((px0 + 12, py1 - 24), f"Low: {format_cash(mn)}", font=f_sub, fill=(148, 163, 184, 255))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


@bot.command(name="status", aliases=["botinfo", "ping"])
async def status_command(ctx):
    """Lihat status sistem real-time, ping, cuaca laut & konfigurasi server."""
    uptime_sec = max(1, int(_time_mod.monotonic() - BOT_START_TIME))
    latency_ms = max(1, round((bot.latency or 0.0) * 1000))
    weather = get_current_sea_weather()

    with get_db() as db:
        tx_cnt = int(db.execute("SELECT COUNT(*) FROM economy_transactions").fetchone()[0] or 0)
        mus_cnt = int(db.execute("SELECT COALESCE(SUM(qty), 0) FROM user_fish_museum").fetchone()[0] or 0)
        auc_cnt = int(db.execute("SELECT COUNT(*) FROM fish_auctions WHERE status = 'active'").fetchone()[0] or 0)

    total_guilds = len(bot.guilds)
    total_members = sum((g.member_count or 0) for g in bot.guilds)
    srv_pref = get_guild_prefix(ctx.guild.id if ctx.guild else None)
    srv_mode = "Full Mode" if is_full_feature_enabled(ctx.guild.id if ctx.guild else None) else "Standard Mode"
    srv_brand = "ON" if (ctx.guild and is_auto_brand_enabled(ctx.guild.id)) else "OFF"

    embed = discord.Embed(
        title="⚡ ΛΞTHERBØT • LIVE SYSTEM TELEMETRY",
        description=(
            f"{UI_DIVIDER}\n"
            f"📡 **API Ping:** `{latency_ms} ms` • ⏱️ **Uptime:** `{format_time(uptime_sec)}`\n"
            f"🌐 **Jaringan:** `{total_guilds}` Server • `{total_members:,}` Member\n"
            f"💎 **Statistik:** `{tx_cnt:,}` Transaksi • `{mus_cnt}` Ikan Museum • `{auc_cnt}` Lelang Aktif\n"
            f"{UI_DIVIDER}\n"
            f"🌊 **Cuaca Laut Global:** {weather['label']}\n"
            f"└ {weather['desc']} *(Ganti dalam {format_time(weather['remaining_seconds'])})*\n"
            f"{UI_DIVIDER}\n"
            f"⚙️ **Config Server Ini:** Prefix `{srv_pref}` • Mode **{srv_mode}** • Auto-Brand **{srv_brand}**\n"
            f"{UI_DIVIDER}"
        ),
        color=discord.Color.from_rgb(56, 189, 248),
    )
    embed.set_footer(text="ΛΞTHERBØT • Modern Telemetry Engine")
    await ctx.send(embed=embed)


@bot.command(name="audit", aliases=["txaudit", "anticheat"])
@is_admin_or_owner()
async def audit_command(ctx, member: discord.Member = None):
    """[Admin/Dev] Lihat log audit transaksi mencurigakan (Anti-Cheat)."""
    with get_db() as db:
        if member is not None:
            rows = db.execute(
                """SELECT user_id, target_id, event_type, amount, details, created_at
                   FROM suspicious_tx_logs
                   WHERE user_id = ? OR target_id = ?
                   ORDER BY id DESC LIMIT 12""",
                (str(member.id), str(member.id)),
            ).fetchall()
            title = f"🛡️ AUDIT LOG • {member.display_name}"
        else:
            gid = str(ctx.guild.id) if ctx.guild else ""
            rows = db.execute(
                """SELECT user_id, target_id, event_type, amount, details, created_at
                   FROM suspicious_tx_logs
                   WHERE guild_id = ? OR ? = ''
                   ORDER BY id DESC LIMIT 12""",
                (gid, gid),
            ).fetchall()
            title = "🛡️ AUDIT LOG TRANSAKSI SERVER"

    if not rows:
        return await ctx.send(embed=discord.Embed(
            title=title,
            description=f"{UI_DIVIDER}\n✅ Tidak ada aktivitas transaksi mencurigakan yang tercatat.\n{UI_DIVIDER}",
            color=discord.Color.from_rgb(34, 197, 94),
        ))

    lines = []
    for r in rows:
        lines.append(
            f"• <@{r['user_id']}> ➜ <@{r['target_id']}> | **{format_cash(int(r['amount']))}** (`{r['event_type']}`)\n"
            f"  └ *{r['details']}*"
        )
    embed = discord.Embed(
        title=title,
        description=f"{UI_DIVIDER}\n" + "\n".join(lines) + f"\n{UI_DIVIDER}",
        color=discord.Color.from_rgb(245, 158, 11),
    )
    await ctx.send(embed=embed)


@bot.check
async def global_server_blacklist_check(ctx):
    if is_maintenance_mode() and ctx.author.id != int(OWNER_USER_ID):
        raise commands.CheckFailure("MAINTENANCE_MODE")
    if is_user_blocked(ctx.author.id):
        raise commands.CheckFailure("USER_BLOCKED")
    spam_rem = get_user_spam_lock_remaining(ctx.author.id)
    if spam_rem > 0:
        raise commands.CheckFailure(f"SPAM_LOCKED:{spam_rem}")
    if ctx.guild is None:
        return True
    if is_server_blacklisted(ctx.guild.id):
        # Izinkan hanya Developer/Owner menjalankan kontrol owner di server yang diblacklist
        if ctx.author.id == int(OWNER_USER_ID) and ctx.command and ctx.command.name in {
            "unblacklistserver", "blacklistlist", "blacklistserver", "dev", "remotebots"
        }:
            return True
        raise commands.CheckFailure("SERVER_BLACKLISTED")
    if not is_full_feature_enabled(ctx.guild.id) and ctx.author.id != int(OWNER_USER_ID):
        cmd_name = ctx.command.name.casefold() if ctx.command else ""
        if cmd_name not in STANDARD_ALLOWED_COMMANDS:
            raise commands.CheckFailure("STANDARD_MODE_ONLY")
    return True





# =========================================
# SEASON PASS DEFINITIONS & HELPERS
# =========================================

SEASON_XP_PER_TIER = 100
SEASON_PASS_TIERS = [
    {"tier": 1,  "type": "cash", "amount": 3000,  "label": "3.000 AETH"},
    {"tier": 2,  "type": "bait_neon", "amount": 2, "label": "2x Umpan Neon"},
    {"tier": 3,  "type": "cash", "amount": 5000,  "label": "5.000 AETH"},
    {"tier": 4,  "type": "xp_boost", "amount": 1, "label": "1x Fishing XP Booster (1 Jam)"},
    {"tier": 5,  "type": "cash", "amount": 8000,  "label": "8.000 AETH"},
    {"tier": 6,  "type": "bait_neon", "amount": 3, "label": "3x Umpan Neon"},
    {"tier": 7,  "type": "cash", "amount": 10000, "label": "10.000 AETH"},
    {"tier": 8,  "type": "bait_mythic", "amount": 1, "label": "1x Umpan Mythic"},
    {"tier": 9,  "type": "cash", "amount": 12000, "label": "12.000 AETH"},
    {"tier": 10, "type": "cash", "amount": 18000, "label": "18.000 AETH"},
    {"tier": 11, "type": "xp_boost", "amount": 1, "label": "1x Fishing XP Booster (1 Jam)"},
    {"tier": 12, "type": "cash", "amount": 15000, "label": "15.000 AETH"},
    {"tier": 13, "type": "bait_mythic", "amount": 2, "label": "2x Umpan Mythic"},
    {"tier": 14, "type": "cash", "amount": 20000, "label": "20.000 AETH"},
    {"tier": 15, "type": "cash", "amount": 25000, "label": "25.000 AETH"},
    {"tier": 16, "type": "bait_neon", "amount": 4, "label": "4x Umpan Neon"},
    {"tier": 17, "type": "cash", "amount": 30000, "label": "30.000 AETH"},
    {"tier": 18, "type": "bait_mythic", "amount": 2, "label": "2x Umpan Mythic"},
    {"tier": 19, "type": "cash", "amount": 35000, "label": "35.000 AETH"},
    {"tier": 20, "type": "cash", "amount": 50000, "label": "50.000 AETH (Grand Tier 20)"},
]


def get_current_season_key() -> str:
    return now_utc().astimezone(JAKARTA).strftime("%Y-%m")


def get_previous_season_key() -> str:
    now_jkt = now_utc().astimezone(JAKARTA)
    first_of_month = now_jkt.replace(day=1)
    prev_last = first_of_month - timedelta(days=1)
    return prev_last.strftime("%Y-%m")


CODEX_MILESTONES = [
    (100, 25, "Dewa Samudra"),
    (75, 15, "Master Pemburu Ikan"),
    (50, 10, "Penjelajah Samudra"),
    (25, 5, "Pemancing Pemula"),
]

SEASON_TOP3_REWARDS = {
    1: 250000,
    2: 150000,
    3: 75000,
}

SEASON_TITLES = {
    "boss": {1: "👑 Boss Slayer", 2: "⚔️ Raid Captain", 3: "🛡️ Vanguard"},
    "codex": {1: "📖 Grand Collector", 2: "🐟 Master Angler", 3: "🎣 Ocean Scout"},
    "aeth": {1: "💎 Emperor of AETH", 2: "🪙 Grand Tycoon", 3: "✨ High Roller"},
}


def record_fish_codex_catch(db, user_id: int | str, fish_key: str, now_iso: str) -> bool:
    """Catat spesies ikan ke Fishing Codex permanen. Return True jika spesies BARU."""
    uid = str(user_id)
    existing = db.execute(
        "SELECT 1 FROM user_fish_codex WHERE user_id = ? AND fish_key = ?",
        (uid, fish_key),
    ).fetchone()
    if existing:
        db.execute(
            "UPDATE user_fish_codex SET catch_count = catch_count + 1 WHERE user_id = ? AND fish_key = ?",
            (uid, fish_key),
        )
        return False
    db.execute(
        "INSERT INTO user_fish_codex (user_id, fish_key, first_caught_at, catch_count) VALUES (?, ?, ?, 1)",
        (uid, fish_key, now_iso),
    )
    return True


def get_fish_codex_stats(user_id: int | str, db=None) -> dict:
    uid = str(user_id)
    total = max(1, len(FISH_SPECIES))
    def _q(conn):
        rows = conn.execute(
            "SELECT fish_key FROM user_fish_codex WHERE user_id = ?",
            (uid,),
        ).fetchall()
        return {r["fish_key"] for r in rows if r["fish_key"] in FISH_SPECIES}
    if db is not None:
        caught_keys = _q(db)
    else:
        with get_db() as _db:
            caught_keys = _q(_db)
    count = len(caught_keys)
    pct = (count / total) * 100.0
    bonus_pct = 0
    title = None
    for req_pct, b_pct, t_name in CODEX_MILESTONES:
        if pct >= req_pct:
            bonus_pct = b_pct
            title = t_name
            break
    next_ms = None
    for req_pct, b_pct, t_name in reversed(CODEX_MILESTONES):
        if pct < req_pct:
            next_ms = (req_pct, b_pct, t_name)
            break
    return {
        "count": count,
        "total": total,
        "pct": pct,
        "bonus_pct": bonus_pct,
        "title": title,
        "next_milestone": next_ms,
        "caught_keys": caught_keys,
    }


def record_season_boss_hit(db, user_id: int | str, dmg: int, now_iso: str):
    if dmg <= 0:
        return
    skey = get_current_season_key()
    db.execute(
        """INSERT INTO season_boss_stats (season_key, user_id, total_damage, kills_joined, mvp_count, updated_at)
        VALUES (?, ?, ?, 0, 0, ?)
        ON CONFLICT(season_key, user_id) DO UPDATE SET
            total_damage = total_damage + excluded.total_damage,
            updated_at = excluded.updated_at""",
        (skey, str(user_id), int(dmg), now_iso),
    )


def record_season_boss_kill(db, participant_uids: list, mvp_uid, now_iso: str):
    skey = get_current_season_key()
    for p_uid in participant_uids:
        is_mvp = 1 if str(p_uid) == str(mvp_uid) else 0
        db.execute(
            """INSERT INTO season_boss_stats (season_key, user_id, total_damage, kills_joined, mvp_count, updated_at)
            VALUES (?, ?, 0, 1, ?, ?)
            ON CONFLICT(season_key, user_id) DO UPDATE SET
                kills_joined = kills_joined + 1,
                mvp_count = mvp_count + excluded.mvp_count,
                updated_at = excluded.updated_at""",
            (skey, str(p_uid), is_mvp, now_iso),
        )


def get_season_top_rows(db, category: str, season_key: str = None, limit: int = 5) -> list[dict]:
    skey = season_key or get_current_season_key()
    if category == "boss":
        rows = db.execute(
            """SELECT user_id, total_damage AS score, kills_joined, mvp_count
            FROM season_boss_stats
            WHERE season_key = ? AND total_damage > 0
            ORDER BY total_damage DESC LIMIT ?""",
            (skey, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    elif category == "codex":
        rows = db.execute(
            """SELECT user_id, COUNT(*) AS score
            FROM user_fish_codex
            GROUP BY user_id
            ORDER BY score DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    elif category == "aeth":
        rows = db.execute(
            """SELECT user_id, (wallet + bank) AS score
            FROM economy_accounts
            WHERE (wallet + bank) > 0
            ORDER BY score DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    return []


def get_user_season_titles(user_id: int | str, db=None) -> list[str]:
    uid = str(user_id)
    def _q(conn):
        titles = []
        skey = get_current_season_key()
        for cat in ("boss", "codex", "aeth"):
            top3 = get_season_top_rows(conn, cat, season_key=skey, limit=3)
            for idx, row in enumerate(top3, 1):
                if str(row["user_id"]) == uid:
                    t = SEASON_TITLES.get(cat, {}).get(idx)
                    if t:
                        titles.append(t)
                    break
        return titles
    if db is not None:
        return _q(db)
    with get_db() as _db:
        return _q(_db)


SECRET_ACHIEVEMENTS = {
    "secret_sial_5x": ("😵 Si Paling Sial", "Tarik sampah (Trash) 5x beruntun saat memancing.", 2500),
    "secret_sultan_combo": ("🤑 Sultan Dadakan", "Jual ikan senilai ≥100.000 AETH saat Golden Hour.", 10000),
    "secret_boss_lasthit": ("🗡️ Penyelamat Terakhir", "Memberikan pukulan terakhir (Last-Hit) ke World Boss.", 15000),
}


def try_unlock_secret_achievement(db, user_id: int | str, badge_key: str, now_iso: str) -> tuple[bool, str, int]:
    """Unlock secret badge sekali seumur hidup. Return (unlocked_now, label, bonus_aeth)."""
    if badge_key not in SECRET_ACHIEVEMENTS:
        return (False, "", 0)
    uid = str(user_id)
    exists = db.execute(
        "SELECT 1 FROM user_achievements WHERE user_id = ? AND badge_key = ?",
        (uid, badge_key),
    ).fetchone()
    if exists:
        return (False, "", 0)
    label, _, bonus = SECRET_ACHIEVEMENTS[badge_key]
    db.execute(
        "INSERT INTO user_achievements (user_id, badge_key, unlocked_at) VALUES (?, ?, ?)",
        (uid, badge_key, now_iso),
    )
    if bonus > 0:
        _ensure_econ_account_tx(db, uid, now_iso)
        db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (bonus, now_iso, uid))
        acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        _log_econ_tx(db, uid, "secret_badge", bonus, int(acc_r["wallet"]), int(acc_r["bank"]), f"Secret Badge: {label}", timestamp=now_iso)
    return (True, label, bonus)


def add_season_xp(user_id: int, amount: int, db=None):
    if amount <= 0:
        return
    uid = str(user_id)
    skey = get_current_season_key()
    now_iso = now_utc().isoformat()
    def _run(conn):
        conn.execute(
            """INSERT INTO season_pass_progress (user_id, season_key, xp, claimed_tier, updated_at)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(user_id, season_key) DO UPDATE SET
                xp = xp + excluded.xp,
                updated_at = excluded.updated_at""",
            (uid, skey, int(amount), now_iso),
        )
    if db is not None:
        _run(db)
    else:
        with get_db_immediate() as _db:
            _run(_db)



def credit_balance(user_id, amount: int, description: str = "Bonus", guild_id=None) -> int:
    amt = int(amount)
    if amt <= 0:
        return 0
    uid = str(user_id)
    gid = str(guild_id) if guild_id is not None else None
    ts = now_utc().isoformat()
    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, ts)
        row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        new_wallet = int(row["wallet"]) + amt
        bank_val = int(row["bank"])
        db.execute(
            "UPDATE economy_accounts SET wallet = ?, updated_at = ? WHERE user_id = ?",
            (new_wallet, ts, uid),
        )
        _log_econ_tx(db, uid, "credit", amt, new_wallet, bank_val, description, guild_id=gid, timestamp=ts)
    return new_wallet


def debit_balance(user_id, amount: int, description: str = "Pembayaran", guild_id=None) -> tuple[bool, str]:
    amt = int(amount)
    if amt <= 0:
        return True, ""
    uid = str(user_id)
    gid = str(guild_id) if guild_id is not None else None
    ts = now_utc().isoformat()
    with get_db_immediate() as db:
        _ensure_econ_account_tx(db, uid, ts)
        row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        cur_wallet = int(row["wallet"])
        bank_val = int(row["bank"])
        if cur_wallet < amt:
            return False, f"Saldo wallet kamu saat ini {format_cash(cur_wallet)}."
        new_wallet = cur_wallet - amt
        db.execute(
            "UPDATE economy_accounts SET wallet = ?, updated_at = ? WHERE user_id = ?",
            (new_wallet, ts, uid),
        )
        _log_econ_tx(db, uid, "debit", -amt, new_wallet, bank_val, description, guild_id=gid, timestamp=ts)
    return True, ""



# =========================================
# ACHIEVEMENT TITLES (EQUIPPED TITLE SYSTEM)
# =========================================

ACHIEVEMENT_TITLES = {
    "cyber_citizen": {
        "label": "Cyber Citizen",
        "emoji": "💠",
        "req": "Terbuka otomatis untuk semua member",
        "color": (56, 189, 248),
    },
    "raja_samudra": {
        "label": "Raja Samudra",
        "emoji": "🌊",
        "req": "Total tangkapan >= 100 atau Fishing Skill Lv.10+",
        "color": (34, 211, 238),
    },
    "kolektor_mythic": {
        "label": "Kolektor Mythic",
        "emoji": "🏛️",
        "req": "Miliki ikan Mythic atau Legendary di Museum / Tas",
        "color": (192, 132, 252),
    },
    "boss_slayer": {
        "label": "Boss Slayer",
        "emoji": "⚔️",
        "req": "Menang Turnamen Mancing minimal 1x atau punya 3+ Badge",
        "color": (251, 146, 60),
    },
    "sultan_aeth": {
        "label": "Sultan AETH",
        "emoji": "💎",
        "req": "Total kekayaan >= 1.000.000 AETH",
        "color": (52, 211, 153),
    },
    "aeth_sovereign": {
        "label": "AETH Sovereign",
        "emoji": "👑",
        "req": "Total kekayaan >= 5.000.000 AETH",
        "color": (253, 224, 71),
    },
    "trusted_legend": {
        "label": "Trusted Legend",
        "emoji": "⭐",
        "req": "Kumpulkan minimal 10 Reputasi (!rep)",
        "color": (250, 204, 21),
    },
    "vanguard_clan": {
        "label": "Vanguard Clan",
        "emoji": "🛡️",
        "req": "Tergabung di dalam sebuah Clan",
        "color": (129, 140, 248),
    },
    "season_champion": {
        "label": "Season Champion",
        "emoji": "🔥",
        "req": "Klaim hingga Tier 10 Season Pass",
        "color": (244, 114, 182),
    },
}


def get_user_unlocked_titles(user_id: int) -> list[str]:
    uid = str(user_id)
    unlocked = ["cyber_citizen"]
    with get_db() as db:
        fp = db.execute("SELECT skill_level, total_caught FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
        if fp and (int(fp["total_caught"] or 0) >= 100 or int(fp["skill_level"] or 1) >= 10):
            unlocked.append("raja_samudra")

        rare_keys = [k for k, v in FISH_SPECIES.items() if v.get("rarity") in ("mythic", "legendary", "divine", "transcendent", "primordial", "secret")]
        if rare_keys:
            ph = ",".join("?" for _ in rare_keys)
            has_mus = db.execute(f"SELECT 1 FROM user_fish_museum WHERE user_id = ? AND fish_key IN ({ph}) LIMIT 1", [uid] + rare_keys).fetchone()
            has_inv = db.execute(f"SELECT 1 FROM fish_inventory WHERE user_id = ? AND qty > 0 AND fish_key IN ({ph}) LIMIT 1", [uid] + rare_keys).fetchone()
            if has_mus or has_inv:
                unlocked.append("kolektor_mythic")

        win_row = db.execute("SELECT wins FROM user_tournament_wins WHERE user_id = ?", (uid,)).fetchone()
        badge_cnt = int(db.execute("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", (uid,)).fetchone()[0] or 0)
        if (win_row and int(win_row["wins"] or 0) >= 1) or badge_cnt >= 3:
            unlocked.append("boss_slayer")

        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        total_wealth = (int(acc["wallet"] or 0) + int(acc["bank"] or 0)) if acc else 0
        if total_wealth >= 1_000_000:
            unlocked.append("sultan_aeth")
        if total_wealth >= 5_000_000:
            unlocked.append("aeth_sovereign")

        rep_cnt = int(db.execute("SELECT COUNT(*) FROM user_reputations WHERE target_user_id = ?", (uid,)).fetchone()[0] or 0)
        if rep_cnt >= 10:
            unlocked.append("trusted_legend")

        in_clan = db.execute("SELECT 1 FROM clan_members WHERE user_id = ? LIMIT 1", (uid,)).fetchone()
        if in_clan:
            unlocked.append("vanguard_clan")

        sp = db.execute("SELECT MAX(claimed_tier) FROM season_pass_progress WHERE user_id = ?", (uid,)).fetchone()
        if sp and int(sp[0] or 0) >= 10:
            unlocked.append("season_champion")

    return unlocked


def get_user_equipped_title(user_id: int) -> dict | None:
    uid = str(user_id)
    with get_db() as db:
        row = db.execute("SELECT title_key FROM user_equipped_titles WHERE user_id = ?", (uid,)).fetchone()
    if not row:
        return None
    tkey = str(row["title_key"])
    if tkey not in ACHIEVEMENT_TITLES:
        return None
    return {"key": tkey, **ACHIEVEMENT_TITLES[tkey]}


def set_user_equipped_title(user_id: int, title_key: str | None):
    uid = str(user_id)
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        if not title_key:
            db.execute("DELETE FROM user_equipped_titles WHERE user_id = ?", (uid,))
        else:
            db.execute(
                """INSERT INTO user_equipped_titles (user_id, title_key, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET title_key = excluded.title_key, updated_at = excluded.updated_at""",
                (uid, str(title_key), now_iso),
            )


# =========================================
# VISUAL SHOWCASE PNG: FISHING RODS & RINGS
# =========================================

def generate_rods_showcase_png(cur_rod_key: str = "basic") -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    def _fit_text(draw_obj, text: str, max_w: int, start_size: int, min_size: int = 10, bold: bool = True):
        sz = start_size
        while sz > min_size:
            fnt = _pil_font(sz, bold=bold)
            bb = draw_obj.textbbox((0, 0), text, font=fnt)
            if (bb[2] - bb[0]) <= max_w:
                return fnt
            sz -= 1
        return _pil_font(min_size, bold=bold)

    rods_list = list(FISH_ROD_ORDER)
    n_rods = len(rods_list)
    cols = 5 if n_rods >= 9 else 4
    rows = (n_rods + cols - 1) // cols

    card_w, card_h = 276, 286
    gap_x, gap_y = 16, 18
    pad_x, header_h, pad_b = 24, 114, 24

    W = pad_x * 2 + cols * card_w + (cols - 1) * gap_x
    H = header_h + rows * card_h + (rows - 1) * gap_y + pad_b

    img = Image.new("RGBA", (W, H), (7, 10, 24, 255))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        t = y / max(1, H)
        draw.line([(0, y), (W, y)], fill=(int(8 + 16 * t), int(12 + 10 * t), int(28 + 34 * t), 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([W - 440, -140, W + 140, 340], fill=(56, 189, 248, 32))
    od.ellipse([-140, H - 300, 380, H + 120], fill=(168, 85, 247, 28))
    img.alpha_composite(ov)

    f_hdr = _pil_font(28, bold=True)
    f_sub = _pil_font(15, bold=False)
    f_meta = _pil_font(13, bold=True)
    f_tiny = _pil_font(12, bold=False)
    f_rate = _pil_font(11, bold=False)

    draw.rounded_rectangle([pad_x, 18, W - pad_x, 92], radius=16, fill=(14, 20, 44, 230), outline=(56, 189, 248, 195), width=2)
    draw.text((pad_x + 22, 28), "AETHERBOT // FISHING ROD TIER SHOWCASE", font=f_hdr, fill=(240, 249, 255, 255))
    draw.text((pad_x + 24, 62), f"Perbandingan {n_rods} Tier Joran Pancing  •  Gunakan !fish rod <kode> untuk upgrade", font=f_sub, fill=(148, 163, 184, 255))

    cur_idx = rods_list.index(cur_rod_key) if cur_rod_key in rods_list else 0
    tier_colors = [
        (148, 163, 184),  # basic
        (56, 189, 248),   # carbon
        (96, 165, 250),   # pro
        (192, 132, 252),  # mythic
        (232, 121, 249),  # celestial
        (45, 212, 191),   # quantum
        (253, 224, 71),   # sovereign
        (125, 211, 252),  # divine_rod
        (167, 139, 250),  # transcendent_rod
        (251, 146, 60),   # primordial_rod
    ]

    for idx, rk in enumerate(rods_list):
        rinfo = FISH_RODS[rk]
        col_i = idx % cols
        row_i = idx // cols
        x0 = pad_x + col_i * (card_w + gap_x)
        y0 = header_h + row_i * (card_h + gap_y)

        # Center last incomplete row if any
        items_in_row = min(cols, n_rods - row_i * cols)
        if items_in_row < cols:
            row_w = items_in_row * card_w + (items_in_row - 1) * gap_x
            x0 = (W - row_w) // 2 + col_i * (card_w + gap_x)

        acc = tier_colors[idx % len(tier_colors)]
        is_current = (rk == cur_rod_key)
        is_owned = (idx <= cur_idx)
        border_a = 255 if is_current else (205 if is_owned else 140)
        bw = 3 if is_current else 2

        draw.rounded_rectangle([x0, y0, x0 + card_w, y0 + card_h], radius=16, fill=(15, 23, 42, 232), outline=(*acc, border_a), width=bw)
        pill_bg = (int(12 + acc[0] * 0.16), int(16 + acc[1] * 0.16), int(30 + acc[2] * 0.16), 255)
        draw.rounded_rectangle([x0 + 8, y0 + 8, x0 + card_w - 8, y0 + 38], radius=9, fill=pill_bg, outline=(*acc, 160), width=1)

        badge_prefix = "DIPAKAI" if is_current else ("DIMILIKI" if is_owned else f"TIER {idx + 1}")
        short_code = rk.replace("_rod", "").upper()
        badge_txt = f"{badge_prefix} • {short_code}"
        f_badge = _fit_text(draw, badge_txt, card_w - 30, 13, min_size=10, bold=True)
        bb_b = draw.textbbox((0, 0), badge_txt, font=f_badge)
        draw.text((x0 + (card_w - (bb_b[2] - bb_b[0])) // 2, y0 + 15), badge_txt, font=f_badge, fill=(*acc, 255))

        # Rod thumbnail left, auto-fitted name + price right
        _rd_art = _load_rod_artwork(rk)
        thumb_area_w = 56
        text_x = x0 + 14 + thumb_area_w + 10
        text_max_w = (x0 + card_w - 14) - text_x

        if _rd_art is not None:
            _th_h = 70
            _th_w = min(thumb_area_w, int(_th_h * _rd_art.width / max(1, _rd_art.height)))
            _th = _rd_art.resize((_th_w, _th_h), Image.Resampling.LANCZOS)
            _mask = Image.new("L", _th.size, 0)
            ImageDraw.Draw(_mask).rounded_rectangle([0, 0, _th.width - 1, _th.height - 1], radius=8, fill=255)
            img.paste(_th, (x0 + 14 + (thumb_area_w - _th_w) // 2, y0 + 48), _mask)
        else:
            cx, cy = x0 + 14 + thumb_area_w // 2, y0 + 82
            draw.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=(*acc, 42), outline=(*acc, 210), width=2)
            draw.line([(cx - 10, cy + 12), (cx + 10, cy - 12)], fill=(*acc, 255), width=4)

        rname = "".join(ch for ch in rinfo["name"] if ord(ch) < 0x10000).strip()
        f_rname = _fit_text(draw, rname, text_max_w, 17, min_size=11, bold=True)
        draw.text((text_x, y0 + 58), rname, font=f_rname, fill=(248, 250, 252, 255))

        price_str = "GRATIS" if int(rinfo["price"]) == 0 else format_cash(int(rinfo["price"]))
        f_price = _fit_text(draw, price_str, text_max_w, 13, min_size=10, bold=True)
        draw.text((text_x, y0 + 86), price_str, font=f_price, fill=(52, 211, 153, 255))

        draw.line([(x0 + 14, y0 + 126), (x0 + card_w - 14, y0 + 126)], fill=(*acc, 85), width=1)
        draw.text((x0 + 16, y0 + 134), f"Ketahanan   : {rinfo['max_durability']} cast", font=f_tiny, fill=(226, 232, 240, 255))
        draw.text((x0 + 16, y0 + 153), f"Repair      : {format_cash(int(rinfo['repair_cost']))}", font=f_tiny, fill=(226, 232, 240, 255))

        wt = rinfo.get("weights", {})
        box_y0, box_y1 = y0 + 178, y0 + card_h - 12
        draw.rounded_rectangle([x0 + 12, box_y0, x0 + card_w - 12, box_y1], radius=10, fill=(9, 13, 28, 220), outline=(*acc, 95), width=1)

        col_l = x0 + 22
        col_r = x0 + card_w // 2 + 8
        draw.text((col_l, box_y0 + 10), f"Rare   : {wt.get('rare', 0)}%", font=f_rate, fill=(125, 211, 252, 255))
        draw.text((col_r, box_y0 + 10), f"Epic   : {wt.get('epic', 0)}%", font=f_rate, fill=(192, 132, 252, 255))
        draw.text((col_l, box_y0 + 28), f"Mythic : {wt.get('mythic', 0)}%", font=f_rate, fill=(244, 114, 182, 255))
        draw.text((col_r, box_y0 + 28), f"Legend : {wt.get('legendary', 0)}%", font=f_rate, fill=(253, 224, 71, 255))
        draw.text((col_l, box_y0 + 46), f"Divine : {wt.get('divine', 0)}%", font=f_rate, fill=(147, 197, 253, 255))
        draw.text((col_r, box_y0 + 46), f"Transc : {wt.get('transcendent', 0)}%", font=f_rate, fill=(196, 181, 253, 255))
        draw.text((col_l, box_y0 + 64), f"Primor : {wt.get('primordial', 0)}%", font=f_rate, fill=(253, 186, 116, 255))
        sec_val = wt.get("secret", 0)
        draw.text((col_r, box_y0 + 64), f"Secret : {sec_val}%" if sec_val else f"Trash  : {wt.get('trash', 0)}%", font=f_rate, fill=(240, 171, 252, 255) if sec_val else (148, 163, 184, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf

def generate_rings_showcase_png(active_key: str = "silver") -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None

    rings = list(MARRIAGE_RING_ORDER)
    n = len(rings)
    cols = 4
    rows = (n + cols - 1) // cols
    card_w, card_h = 256, 200
    gap_x, gap_y = 18, 18
    W = 22 * 2 + cols * card_w + (cols - 1) * gap_x
    H = 114 + rows * card_h + (rows - 1) * gap_y + 24

    img = Image.new("RGBA", (W, H), (14, 8, 24, 255))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        r = int(16 + 24 * t)
        g = int(8 + 10 * t)
        b = int(28 + 30 * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([W - 420, -140, W + 120, 320], fill=(244, 114, 182, 34))
    od.ellipse([-140, H - 280, 340, H + 100], fill=(168, 85, 247, 30))
    img.alpha_composite(ov)

    f_hdr = _pil_font(28, bold=True)
    f_sub = _pil_font(15, bold=False)
    f_name = _pil_font(17, bold=True)
    f_meta = _pil_font(13, bold=True)
    f_tiny = _pil_font(12, bold=False)

    draw.rounded_rectangle([22, 18, W - 22, 92], radius=16, fill=(28, 14, 42, 225), outline=(244, 114, 182, 200), width=2)
    draw.text((44, 30), "AETHERBOT // WEDDING RING COLLECTION", font=f_hdr, fill=(253, 242, 248, 255))
    draw.text((46, 63), f"{n} Tier Cincin Pernikahan  •  Gunakan !marry @user <kode> atau !upgradering <kode>", font=f_sub, fill=(216, 180, 254, 255))

    palette = [
        (217, 119, 6), (52, 211, 153), (244, 114, 182), (203, 213, 225),
        (192, 132, 252), (56, 189, 248), (250, 204, 21), (251, 113, 133),
        (34, 211, 238), (232, 121, 249), (253, 224, 71), (129, 140, 248),
    ]

    for idx, rk in enumerate(rings):
        info = MARRIAGE_RINGS[rk]
        col_i = idx % cols
        row_i = idx // cols
        x0 = 22 + col_i * (card_w + gap_x)
        y0 = 112 + row_i * (card_h + gap_y)
        acc = palette[idx % len(palette)]
        is_active = (rk == active_key)

        draw.rounded_rectangle([x0, y0, x0 + card_w, y0 + card_h], radius=15, fill=(22, 14, 36, 230), outline=(*acc, 255 if is_active else 155), width=3 if is_active else 2)
        draw.rounded_rectangle([x0 + 8, y0 + 8, x0 + card_w - 8, y0 + 36], radius=9, fill=(*acc, 48))
        tag = "PILIHAN" if is_active else f"TIER {idx + 1}"
        draw.text((x0 + 16, y0 + 14), f"{tag}  •  {rk.upper()}", font=f_meta, fill=(*acc, 255))

        # Custom ring thumbnail if available, fallback geometric emblem
        _r_art = _load_ring_artwork(rk)
        if _r_art is not None:
            _th_sz = 46
            _th = _r_art.resize((_th_sz, int(_th_sz * _r_art.height / _r_art.width)), Image.Resampling.LANCZOS)
            _th = _th.crop((0, 0, _th_sz, min(_th_sz + 8, _th.height)))
            _mask = Image.new("L", _th.size, 0)
            ImageDraw.Draw(_mask).rounded_rectangle([0, 0, _th.width, _th.height], radius=8, fill=255)
            img.paste(_th, (x0 + 12, y0 + 46), _mask)
        else:
            cx, cy = x0 + 36, y0 + 74
            draw.ellipse([cx - 16, cy - 10, cx + 16, cy + 20], outline=(*acc, 255), width=4)
            draw.polygon([(cx, cy - 22), (cx - 9, cy - 11), (cx + 9, cy - 11)], fill=(255, 255, 255, 240), outline=(*acc, 255))

        rname = "".join(ch for ch in info["name"].replace(" Ring", "") if ord(ch) < 0x10000)[:20]
        draw.text((x0 + 62, y0 + 54), rname, font=f_name, fill=(255, 247, 252, 255))
        draw.text((x0 + 62, y0 + 78), format_cash(int(info["price"])), font=f_meta, fill=(253, 224, 71, 255))

        draw.rounded_rectangle([x0 + 14, y0 + 108, x0 + card_w - 14, y0 + card_h - 14], radius=10, fill=(12, 8, 22, 215), outline=(*acc, 95), width=1)
        draw.text((x0 + 24, y0 + 118), f"Daily/Work Bonus : +{info.get('daily_work_pct', 0)}%", font=f_tiny, fill=(134, 239, 172, 255))
        draw.text((x0 + 24, y0 + 139), f"Voice Reward     : +{info.get('voice_pct', 0)}%", font=f_tiny, fill=(125, 211, 252, 255))
        draw.text((x0 + 24, y0 + 160), f"Game Win Bonus   : +{info.get('game_win_pct', 0)}%", font=f_tiny, fill=(249, 168, 212, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


def _load_rod_artwork(rod_key: str):
    """Cari file PNG joran custom di folder flat maupun assets/rods/."""
    import os
    fname = f"rod_{str(rod_key).strip().lower()}.png"
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "assets", fname),
        os.path.join(base_dir, "assets", "rods", fname),
        os.path.join(base_dir, fname),
        os.path.join("/data/app", "assets", fname),
        os.path.join("/data/app", "assets", "rods", fname),
        os.path.join("/data/app", fname),
        os.path.join("assets", fname),
        os.path.join("assets", "rods", fname),
        fname,
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                from PIL import Image
                return Image.open(p).convert("RGBA")
            except Exception:
                continue
    return None


def generate_single_rod_png(rod_key: str, cur_rod_key: str = "basic") -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if rod_key not in FISH_RODS:
        rod_key = "basic"
    rinfo = FISH_RODS[rod_key]
    idx = FISH_ROD_ORDER.index(rod_key) if rod_key in FISH_ROD_ORDER else 0
    cur_idx = FISH_ROD_ORDER.index(cur_rod_key) if cur_rod_key in FISH_ROD_ORDER else 0

    tier_colors = [
        (148, 163, 184),
        (56, 189, 248),
        (96, 165, 250),
        (192, 132, 252),
        (232, 121, 249),
        (45, 212, 191),
        (253, 224, 71),
    ]
    acc = tier_colors[idx % len(tier_colors)]

    W, H = 860, 420
    img = Image.new("RGBA", (W, H), (8, 11, 26, 255))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(8 + 16 * t), int(12 + 12 * t), int(28 + 30 * t), 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([20, 30, 380, 390], fill=(*acc, 42))
    od.ellipse([W - 300, -100, W + 120, 260], fill=(*acc, 28))
    img.alpha_composite(ov)

    f_badge = _pil_font(15, bold=True)
    f_title = _pil_font(34, bold=True)
    f_price = _pil_font(22, bold=True)
    f_stat = _pil_font(16, bold=True)
    f_sub = _pil_font(14, bold=False)

    draw.rounded_rectangle([18, 18, W - 18, H - 18], radius=22, fill=(14, 21, 42, 215), outline=(*acc, 225), width=3)

    draw.rounded_rectangle([38, 38, 316, H - 38], radius=18, fill=(9, 14, 30, 225), outline=(*acc, 160), width=2)
    rod_art = _load_rod_artwork(rod_key)
    if rod_art is not None:
        inner_w, inner_h = 266, 326
        scale = min(inner_w / rod_art.width, inner_h / rod_art.height)
        nw, nh = int(rod_art.width * scale), int(rod_art.height * scale)
        art_resized = rod_art.resize((nw, nh), Image.Resampling.LANCZOS)
        mask = Image.new("L", (nw, nh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw, nh], radius=14, fill=255)
        px = 38 + (278 - nw) // 2
        py = 38 + (344 - nh) // 2
        img.paste(art_resized, (px, py), mask)
    else:
        cx, cy = 177, 200
        for rad, alpha in [(96, 26), (72, 42), (52, 62)]:
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(*acc, alpha), outline=(*acc, min(255, alpha + 90)), width=2)
        draw.line([(cx - 56, cy + 78), (cx + 52, cy - 82)], fill=(*acc, 255), width=10)
        draw.line([(cx - 56, cy + 78), (cx - 26, cy + 32)], fill=(241, 245, 249, 235), width=14)
        draw.ellipse([cx - 32, cy + 28, cx - 2, cy + 58], fill=(30, 41, 59, 255), outline=(253, 224, 71, 240), width=3)
        draw.line([(cx + 52, cy - 82), (cx + 72, cy + 16)], fill=(224, 242, 254, 220), width=2)
        draw.arc([cx + 56, cy + 10, cx + 80, cy + 40], 0, 190, fill=(248, 250, 252, 245), width=3)
        for sx, sy, sr in [(cx + 78, cy - 68, 7), (cx - 72, cy - 42, 5), (cx + 68, cy + 74, 5)]:
            draw.line([(sx - sr, sy), (sx + sr, sy)], fill=(255, 255, 255, 220), width=2)
            draw.line([(sx, sy - sr), (sx, sy + sr)], fill=(255, 255, 255, 220), width=2)
        draw.text((cx - 54, H - 72), f"TIER {idx + 1} / {len(FISH_ROD_ORDER)}", font=f_badge, fill=(*acc, 255))

    rx = 348
    status = "DIPAKAI" if rod_key == cur_rod_key else ("DIMILIKI" if idx <= cur_idx else "TERSEDIA")
    draw.rounded_rectangle([rx, 42, rx + 210, 74], radius=10, fill=(*acc, 48), outline=(*acc, 180), width=1)
    draw.text((rx + 14, 49), f"{status}  •  {rod_key.upper()}", font=f_badge, fill=(*acc, 255))

    rname = "".join(ch for ch in rinfo["name"] if ord(ch) < 0x10000)[:22]
    draw.text((rx, 90), rname, font=f_title, fill=(248, 250, 252, 255))
    price_str = "GRATIS" if int(rinfo["price"]) == 0 else format_cash(int(rinfo["price"]))
    draw.text((rx, 138), price_str, font=f_price, fill=(52, 211, 153, 255))

    draw.line([(rx, 176), (W - 42, 176)], fill=(*acc, 95), width=2)
    draw.text((rx, 190), f"Ketahanan  : {rinfo['max_durability']} cast", font=f_stat, fill=(226, 232, 240, 255))
    draw.text((rx + 235, 190), f"Repair : {format_cash(int(rinfo['repair_cost']))}", font=f_stat, fill=(226, 232, 240, 255))

    wt = rinfo.get("weights", {})
    stats = [
        ("RARE", f"{wt.get('rare', 0)}%", (125, 211, 252)),
        ("EPIC", f"{wt.get('epic', 0)}%", (192, 132, 252)),
        ("MYTHIC", f"{wt.get('mythic', 0)}%", (232, 121, 249)),
        ("LEGEND", f"{wt.get('legendary', 0)}%", (253, 224, 71)),
    ]
    box_w = 108
    for i, (lbl, val, col) in enumerate(stats):
        bx = rx + i * (box_w + 10)
        draw.rounded_rectangle([bx, 232, bx + box_w, 300], radius=12, fill=(10, 15, 32, 225), outline=(*col, 150), width=2)
        draw.text((bx + 12, 242), lbl, font=f_sub, fill=(148, 163, 184, 255))
        draw.text((bx + 12, 265), val, font=f_stat, fill=(*col, 255))

    desc = "".join(ch for ch in str(rinfo.get("desc", "")) if ord(ch) < 0x10000)[:58]
    draw.text((rx, 318), desc, font=f_sub, fill=(203, 213, 225, 255))
    draw.rounded_rectangle([rx, 350, W - 42, 386], radius=10, fill=(10, 15, 32, 215), outline=(*acc, 80), width=1)
    draw.text((rx + 14, 359), f"Upgrade: !fish rod {rod_key}  •  Trash rate: {wt.get('trash', 0)}%", font=f_sub, fill=(148, 163, 184, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


def _load_ring_artwork(ring_key: str):
    """Cari file PNG cincin custom di folder flat maupun assets/rings/."""
    import os
    fname = f"ring_{str(ring_key).strip().lower()}.png"
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "assets", fname),
        os.path.join(base_dir, "assets", "rings", fname),
        os.path.join(base_dir, fname),
        os.path.join("/data/app", "assets", fname),
        os.path.join("/data/app", "assets", "rings", fname),
        os.path.join("/data/app", fname),
        os.path.join("assets", fname),
        os.path.join("assets", "rings", fname),
        fname,
    ]
    for p in candidates:
        if os.path.isfile(p):
            try:
                from PIL import Image
                return Image.open(p).convert("RGBA")
            except Exception:
                continue
    return None


def generate_single_ring_png(ring_key: str) -> io.BytesIO | None:
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    if ring_key not in MARRIAGE_RINGS:
        ring_key = "silver"
    info = MARRIAGE_RINGS[ring_key]
    idx = MARRIAGE_RING_ORDER.index(ring_key) if ring_key in MARRIAGE_RING_ORDER else 0

    palette = [
        (217, 119, 6), (52, 211, 153), (244, 114, 182), (203, 213, 225),
        (192, 132, 252), (56, 189, 248), (250, 204, 21), (251, 113, 133),
        (34, 211, 238), (232, 121, 249), (253, 224, 71), (129, 140, 248),
    ]
    acc = palette[idx % len(palette)]

    W, H = 860, 420
    img = Image.new("RGBA", (W, H), (14, 8, 24, 255))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(16 + 24 * t), int(8 + 10 * t), int(28 + 30 * t), 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([20, 30, 380, 390], fill=(*acc, 44))
    od.ellipse([W - 300, -100, W + 120, 260], fill=(*acc, 28))
    img.alpha_composite(ov)

    f_badge = _pil_font(15, bold=True)
    f_title = _pil_font(34, bold=True)
    f_price = _pil_font(22, bold=True)
    f_stat = _pil_font(17, bold=True)
    f_sub = _pil_font(14, bold=False)

    draw.rounded_rectangle([18, 18, W - 18, H - 18], radius=22, fill=(24, 14, 38, 220), outline=(*acc, 225), width=3)

    draw.rounded_rectangle([38, 38, 316, H - 38], radius=18, fill=(14, 8, 24, 230), outline=(*acc, 160), width=2)
    art = _load_ring_artwork(ring_key)
    if art is not None:
        inner_w, inner_h = 266, 304
        scale = min(inner_w / art.width, inner_h / art.height)
        nw, nh = int(art.width * scale), int(art.height * scale)
        art_resized = art.resize((nw, nh), Image.Resampling.LANCZOS)
        mask = Image.new("L", (nw, nh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw, nh], radius=14, fill=255)
        px = 38 + (278 - nw) // 2
        py = 44 + (304 - nh) // 2
        img.paste(art_resized, (px, py), mask)
        draw.text((124, H - 66), f"TIER {idx + 1} / {len(MARRIAGE_RING_ORDER)}", font=f_badge, fill=(*acc, 255))
    else:
        cx, cy = 177, 212
        for rad, alpha in [(98, 26), (74, 42), (54, 58)]:
            draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(*acc, alpha))
        draw.ellipse([cx - 58, cy - 30, cx + 58, cy + 74], outline=(*acc, 255), width=14)
        draw.ellipse([cx - 48, cy - 20, cx + 48, cy + 64], outline=(255, 255, 255, 110), width=2)
        gem_pts = [(cx, cy - 82), (cx - 32, cy - 46), (cx - 18, cy - 22), (cx + 18, cy - 22), (cx + 32, cy - 46)]
        draw.polygon(gem_pts, fill=(255, 255, 255, 245), outline=(*acc, 255))
        draw.polygon([(cx, cy - 82), (cx - 14, cy - 46), (cx + 14, cy - 46)], fill=(*acc, 110))
        draw.line([(cx - 32, cy - 46), (cx + 32, cy - 46)], fill=(*acc, 220), width=2)
        for sx, sy, sr in [(cx + 68, cy - 64, 9), (cx - 72, cy - 38, 6), (cx + 66, cy + 56, 6)]:
            draw.line([(sx - sr, sy), (sx + sr, sy)], fill=(255, 255, 255, 235), width=2)
            draw.line([(sx, sy - sr), (sx, sy + sr)], fill=(255, 255, 255, 235), width=2)
        draw.text((cx - 56, H - 72), f"TIER {idx + 1} / {len(MARRIAGE_RING_ORDER)}", font=f_badge, fill=(*acc, 255))

    rx = 348
    draw.rounded_rectangle([rx, 42, rx + 210, 74], radius=10, fill=(*acc, 48), outline=(*acc, 180), width=1)
    draw.text((rx + 14, 49), f"CINCIN  •  {ring_key.upper()}", font=f_badge, fill=(*acc, 255))

    rname = "".join(ch for ch in info["name"] if ord(ch) < 0x10000)[:22]
    draw.text((rx, 90), rname, font=f_title, fill=(255, 247, 252, 255))
    draw.text((rx, 138), format_cash(int(info["price"])), font=f_price, fill=(253, 224, 71, 255))

    draw.line([(rx, 176), (W - 42, 176)], fill=(*acc, 95), width=2)
    shape_txt = "".join(ch for ch in str(info.get("shape") or info.get("art") or "") if ord(ch) < 0x10000)[:48]
    draw.text((rx, 190), f"Desain : {shape_txt}", font=f_sub, fill=(233, 213, 255, 255))

    bonuses = [
        ("DAILY / WORK", f"+{info.get('daily_work_pct', 0)}%", (134, 239, 172)),
        ("VOICE REWARD", f"+{info.get('voice_pct', 0)}%", (125, 211, 252)),
        ("GAME WIN", f"+{info.get('game_win_pct', 0)}%", (249, 168, 212)),
    ]
    bw = 148
    for i, (lbl, val, col) in enumerate(bonuses):
        bx = rx + i * (bw + 12)
        draw.rounded_rectangle([bx, 232, bx + bw, 312], radius=12, fill=(12, 8, 22, 225), outline=(*col, 165), width=2)
        draw.text((bx + 14, 244), lbl, font=f_sub, fill=(216, 180, 254, 255))
        draw.text((bx + 14, 270), val, font=f_title, fill=(*col, 255))

    draw.rounded_rectangle([rx, 336, W - 42, 384], radius=10, fill=(12, 8, 22, 220), outline=(*acc, 90), width=1)
    draw.text((rx + 14, 351), f"!marry @pasangan {ring_key}   •   !upgradering {ring_key}", font=f_sub, fill=(233, 213, 255, 255))

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf


def build_shop_category_attachment(user_id: int, category: str, fishing_tab: str = "items") -> discord.File | None:
    if category == "rings":
        rbuf = generate_rings_showcase_png("silver")
        if rbuf is not None:
            return discord.File(rbuf, filename="rings_showcase.png")
    elif category == "fish_rods" or (category == "fishing" and fishing_tab == "rods"):
        cur_rod_key = "basic"
        try:
            with get_db() as db:
                row = db.execute("SELECT rod_key FROM fish_profiles WHERE user_id = ?", (str(user_id),)).fetchone()
                if row and row["rod_key"] in FISH_RODS:
                    cur_rod_key = row["rod_key"]
        except Exception:
            pass
        rbuf = generate_rods_showcase_png(cur_rod_key)
        if rbuf is not None:
            return discord.File(rbuf, filename="rods_showcase.png")
    return None



# =========================================
# DEVELOPER PRIVACY / STEALTH MODE
# =========================================

_DEV_PRIVACY_CACHE: bool = True


def load_dev_privacy_cache():
    global _DEV_PRIVACY_CACHE
    try:
        with get_db() as db:
            row = db.execute("SELECT value FROM bot_global_settings WHERE key = 'dev_privacy_mode'").fetchone()
            if row is not None:
                _DEV_PRIVACY_CACHE = (str(row["value"]) != "0")
    except Exception:
        pass


def is_dev_privacy_enabled() -> bool:
    return bool(_DEV_PRIVACY_CACHE)


def set_dev_privacy_enabled(enabled: bool):
    global _DEV_PRIVACY_CACHE
    _DEV_PRIVACY_CACHE = bool(enabled)
    with get_db_immediate() as db:
        db.execute(
            "INSERT INTO bot_global_settings (key, value) VALUES ('dev_privacy_mode', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            ("1" if enabled else "0",),
        )


_DEV_PEEK_COOLDOWN: dict[int, float] = {}


async def _send_dev_peek_alert(viewer_label: str, viewer_id: int):
    try:
        owner = bot.get_user(int(OWNER_USER_ID))
        if owner is None:
            owner = await bot.fetch_user(int(OWNER_USER_ID))
        if owner is None:
            return
        emb = discord.Embed(
            title="👁️ LOG INTIPAN AKUN DEV",
            description=f"**{viewer_label}** (`{viewer_id}`) baru saja mencoba melihat profil/saldo/koleksimu.\n🔒 Status: **Diblokir oleh Dev Privacy Mode**.",
            color=0x334155,
            timestamp=now_utc(),
        )
        await owner.send(embed=emb)
    except Exception:
        pass


def is_dev_private(viewer, target) -> bool:
    if not _DEV_PRIVACY_CACHE or target is None:
        return False
    try:
        target_id = int(target.id) if hasattr(target, "id") else int(target)
        viewer_id = int(viewer.id) if hasattr(viewer, "id") else int(viewer)
        dev_id = int(OWNER_USER_ID)
    except (TypeError, ValueError):
        return False
    if target_id == dev_id and viewer_id != dev_id:
        try:
            now_m = time.monotonic()
            if now_m - _DEV_PEEK_COOLDOWN.get(viewer_id, 0.0) >= 30.0:
                _DEV_PEEK_COOLDOWN[viewer_id] = now_m
                v_label = str(getattr(viewer, "display_name", None) or viewer)
                spawn_bg_task(_send_dev_peek_alert(v_label, viewer_id))
        except Exception:
            pass
        return True
    return False


def make_dev_private_embed() -> discord.Embed:
    return discord.Embed(
        title="🔒 DATA DILINDUNGI",
        description="Informasi akun Developer bersifat **privat** dan tidak dapat diakses.",
        color=0x1E293B,
    )



def process_stock_limit_orders() -> list[dict]:
    """Eksekusi otomatis order limit jual saham yang target harganya sudah tercapai."""
    executed = []
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        orders = db.execute(
            """SELECT o.id, o.user_id, o.guild_id, o.symbol, o.target_price, o.shares, m.current_price
            FROM stock_limit_orders o
            JOIN stock_market m ON m.symbol = o.symbol
            WHERE m.current_price >= o.target_price"""
        ).fetchall()
        for o in orders:
            oid = int(o["id"])
            uid = str(o["user_id"])
            gid = o["guild_id"]
            sym = o["symbol"]
            req_shares = int(o["shares"])
            cur_p = int(o["current_price"])

            port = db.execute("SELECT shares, avg_buy_price FROM stock_portfolios WHERE user_id = ? AND symbol = ?", (uid, sym)).fetchone()
            held = int(port["shares"]) if port else 0
            sell_qty = min(req_shares, held)
            if sell_qty <= 0:
                db.execute("DELETE FROM stock_limit_orders WHERE id = ?", (oid,))
                continue

            gross_proceeds = cur_p * sell_qty
            sell_fee = int(round(gross_proceeds * 0.015))
            proceeds = max(0, gross_proceeds - sell_fee)
            rem = held - sell_qty
            _ensure_econ_account_tx(db, uid, now_iso)
            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (proceeds, now_iso, uid))
            if rem <= 0:
                db.execute("DELETE FROM stock_portfolios WHERE user_id = ? AND symbol = ?", (uid, sym))
            else:
                db.execute("UPDATE stock_portfolios SET shares = ?, updated_at = ? WHERE user_id = ? AND symbol = ?", (rem, now_iso, uid, sym))
            db.execute("DELETE FROM stock_limit_orders WHERE id = ?", (oid,))
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(db, uid, "stock_sell", proceeds, int(acc["wallet"]), int(acc["bank"]), f"Target Jual Otomatis {sell_qty} {sym} @ {cur_p} (Fee 1.5%: {sell_fee})", guild_id=gid, timestamp=now_iso)
            executed.append({"user_id": uid, "symbol": sym, "shares": sell_qty, "price": cur_p, "fee": sell_fee, "proceeds": proceeds})
    return executed




async def send_dev_private_notice(target):
    emb = make_dev_private_embed()
    if isinstance(target, discord.Interaction):
        if target.response.is_done():
            return await target.followup.send(embed=emb, ephemeral=True)
        return await target.response.send_message(embed=emb, ephemeral=True)
    # Prefix command: send via DM so only the caller sees it; fallback auto-delete 5s
    if getattr(target, "guild", None) is not None:
        try:
            await target.author.send(embed=emb)
            try:
                await target.message.delete()
            except Exception:
                pass
            return
        except Exception:
            pass
    return await target.send(embed=emb, delete_after=5)


__all__ = [
    _k for _k in list(globals().keys())
    if not _k.startswith("__")
    ]
