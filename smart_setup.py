"""
ΛΞTHERBØT Smart Server Setup, Channel Identity Registry & Persistent Control Center.

Prinsip arsitektur:
- Channel ID adalah identitas utama (bukan nama channel/kategori).
- Setup bersifat idempotent & dilindungi per-guild asyncio.Lock.
- Tidak menghapus channel manual dan tidak mengubah skema tabel lama.
- Semua persistent view memakai timeout=None dan custom_id stabil & unik.
"""

from __future__ import annotations
import re

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import discord
from discord.ext import commands

from core import (
    ECON_COLOR_ACCENT,
    ECON_COLOR_DARK,
    ECON_COLOR_ERROR,
    ECON_COLOR_PRIMARY,
    bot,
    get_db,
    get_db_immediate,
    logger,
    make_econ_embed,
    now_utc,
)

# =========================================
# KONSTANTA & CACHE
# =========================================

MGMT_CATEGORY_NAME = "⚙️ SERVER MANAGEMENT"
CONTROL_CHANNEL_NAME = "🔐・bot-control"
TV_CATEGORY_NAME = "🔊 TEMP VOICE"
TV_LOBBY_NAME = "➕ Join to Create"
TV_PANEL_CHANNEL_NAME = "🎛️・voice-control"
TV_LEGEND_FILENAME = "tempvoice_legend.jpg"
TV_LEGEND_IMAGE_PATH = Path(__file__).resolve().parent / "assets" / TV_LEGEND_FILENAME

_LOG = logging.getLogger(__name__)
_REGISTRY_CACHE: dict[str, dict[str, dict[str, Any]]] = {}
_SETUP_LOCKS: dict[int, asyncio.Lock] = {}

VOICE_REGIONS = [
    ("Auto", None),
    ("Singapore", "singapore"),
    ("Hong Kong", "hongkong"),
    ("Japan", "japan"),
    ("Sydney", "sydney"),
    ("US West", "us-west"),
    ("US East", "us-east"),
    ("Europe", "europe"),
]

# Pemetaan fitur -> (label, kategori default, nama channel default, tipe)
SMART_FEATURES: dict[str, tuple[str, str, str, str]] = {
    "bot_control": ("Bot Control Center", MGMT_CATEGORY_NAME, CONTROL_CHANNEL_NAME, "text"),
    "tempvoice": ("TempVoice (Join-to-Create)", TV_CATEGORY_NAME, TV_LOBBY_NAME, "voice"),
    "intro": ("Intro Member", "💬 COMMUNITY", "🪪・intro", "text"),
    "stock": ("Info Saham AETH", "💎 ECONOMY", "📈・saham-aeth", "text"),
    "welcome": ("Welcome & Goodbye", "👋 WELCOME", "👋・welcome", "text"),
    "ticket": ("Ticket Log & Testimoni", "🎫 SUPPORT", "🗂️・ticket-log", "text"),
    "boss_event": ("Boss & Trade Event", "🎮 EVENTS", "🐉・world-boss", "text"),
    "suggestion": ("Kotak Saran", "💬 COMMUNITY", "💡・saran", "text"),
    "update_ann": ("Update Bot", "📢 INFO", "📢・update-bot", "text"),
    "birthday": ("Ulang Tahun", "💬 COMMUNITY", "🎂・ulang-tahun", "text"),
}

SETUP_ALL_ORDER = [
    "bot_control",
    "tempvoice",
    "intro",
    "stock",
    "welcome",
    "ticket",
    "boss_event",
    "suggestion",
    "update_ann",
    "birthday",
]


def _get_setup_lock(guild_id: int) -> asyncio.Lock:
    lock = _SETUP_LOCKS.get(guild_id)
    if lock is None:
        lock = asyncio.Lock()
        _SETUP_LOCKS[guild_id] = lock
    return lock


def invalidate_registry_cache(guild_id: int | str):
    _REGISTRY_CACHE.pop(str(guild_id), None)


# =========================================
# DATABASE (ADDITIVE — ZERO SCHEMA BREAK)
# =========================================

def init_smart_setup_tables():
    with get_db_immediate() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS server_channel_registry (
                guild_id TEXT NOT NULL,
                role_key TEXT NOT NULL,
                channel_id TEXT,
                category_id TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                meta_json TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, role_key)
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS server_control_panels (
                guild_id TEXT NOT NULL,
                panel_kind TEXT NOT NULL,
                channel_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, panel_kind)
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS tempvoice_room_state (
                channel_id TEXT PRIMARY KEY,
                guild_id TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                locked INTEGER NOT NULL DEFAULT 0,
                chat_locked INTEGER NOT NULL DEFAULT 0,
                trusted_json TEXT NOT NULL DEFAULT '[]',
                blocked_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            )"""
        )


def _get_registry_map(guild_id: int | str) -> dict[str, dict[str, Any]]:
    gid = str(guild_id)
    if gid in _REGISTRY_CACHE:
        return _REGISTRY_CACHE[gid]
    init_smart_setup_tables()
    with get_db() as db:
        rows = db.execute(
            "SELECT role_key, channel_id, category_id, status, meta_json, updated_at FROM server_channel_registry WHERE guild_id = ?",
            (gid,),
        ).fetchall()
    data = {r["role_key"]: dict(r) for r in rows}
    _REGISTRY_CACHE[gid] = data
    return data


def _save_registry_entry(
    guild_id: int | str,
    role_key: str,
    channel_id: int | str | None,
    category_id: int | str | None,
    status: str = "active",
    meta: dict[str, Any] | None = None,
):
    init_smart_setup_tables()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO server_channel_registry (guild_id, role_key, channel_id, category_id, status, meta_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, role_key) DO UPDATE SET
                channel_id = excluded.channel_id,
                category_id = excluded.category_id,
                status = excluded.status,
                meta_json = excluded.meta_json,
                updated_at = excluded.updated_at""",
            (
                str(guild_id),
                role_key,
                str(channel_id) if channel_id else None,
                str(category_id) if category_id else None,
                status,
                json.dumps(meta or {}),
                now_utc().isoformat(),
            ),
        )
    invalidate_registry_cache(guild_id)


def _get_legacy_channel_id(guild_id: int, role_key: str) -> str | None:
    """Baca channel_id lama dari tabel fitur eksisting agar server lama tetap terdeteksi."""
    gid = str(guild_id)
    try:
        with get_db() as db:
            if role_key == "tempvoice":
                r = db.execute("SELECT lobby_channel_id FROM tempvoice_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["lobby_channel_id"] if r and r["lobby_channel_id"] else None
            if role_key == "intro":
                r = db.execute("SELECT channel_id FROM intro_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["channel_id"] if r and r["channel_id"] else None
            if role_key == "stock":
                r = db.execute("SELECT channel_id FROM stock_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["channel_id"] if r and r["channel_id"] else None
            if role_key == "welcome":
                r = db.execute("SELECT welcome_channel_id FROM welcome_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["welcome_channel_id"] if r and r["welcome_channel_id"] else None
            if role_key == "ticket":
                r = db.execute("SELECT transcript_channel_id FROM ticket_guild_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["transcript_channel_id"] if r and r["transcript_channel_id"] else None
            if role_key == "boss_event":
                r = db.execute("SELECT boss_channel_id FROM guild_event_channels WHERE guild_id = ?", (gid,)).fetchone()
                return r["boss_channel_id"] if r and r["boss_channel_id"] else None
            if role_key == "suggestion":
                r = db.execute("SELECT channel_id FROM suggestion_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["channel_id"] if r and r["channel_id"] else None
            if role_key == "update_ann":
                r = db.execute("SELECT channel_id FROM update_announcement_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["channel_id"] if r and r["channel_id"] else None
            if role_key == "birthday":
                r = db.execute("SELECT channel_id FROM birthday_settings WHERE guild_id = ?", (gid,)).fetchone()
                return r["channel_id"] if r and r["channel_id"] else None
    except Exception:
        return None
    return None


def _sync_legacy_table(guild_id: int, role_key: str, channel_id: int, category_id: int | None):
    """Hubungkan Channel ID ke tabel fitur eksisting tanpa mengubah data lain."""
    gid = str(guild_id)
    cid = str(channel_id)
    cat_id = str(category_id) if category_id else None
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        if role_key == "tempvoice":
            db.execute(
                """INSERT INTO tempvoice_settings (guild_id, lobby_channel_id, category_id, enabled, updated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    lobby_channel_id = excluded.lobby_channel_id,
                    category_id = excluded.category_id,
                    enabled = 1,
                    updated_at = excluded.updated_at""",
                (gid, cid, cat_id, now_iso),
            )
        elif role_key == "intro":
            db.execute(
                """INSERT INTO intro_settings (guild_id, channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "stock":
            db.execute(
                """INSERT INTO stock_settings (guild_id, channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "welcome":
            db.execute(
                """CREATE TABLE IF NOT EXISTS welcome_settings (
                    guild_id TEXT PRIMARY KEY,
                    welcome_channel_id TEXT,
                    goodbye_channel_id TEXT,
                    welcome_enabled INTEGER DEFAULT 1,
                    goodbye_enabled INTEGER DEFAULT 1,
                    welcome_image INTEGER DEFAULT 1,
                    goodbye_image INTEGER DEFAULT 1,
                    welcome_message TEXT DEFAULT 'Selamat datang {mention} di {server}!',
                    goodbye_message TEXT DEFAULT 'Sampai jumpa {username}!'
                )"""
            )
            db.execute("INSERT OR IGNORE INTO welcome_settings (guild_id) VALUES (?)", (gid,))
            db.execute("UPDATE welcome_settings SET welcome_channel_id = COALESCE(welcome_channel_id, ?), goodbye_channel_id = COALESCE(goodbye_channel_id, ?) WHERE guild_id = ?", (cid, cid, gid))
        elif role_key == "ticket":
            db.execute(
                """INSERT INTO ticket_guild_settings (guild_id, transcript_channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET transcript_channel_id = excluded.transcript_channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "boss_event":
            db.execute(
                """INSERT INTO guild_event_channels (guild_id, boss_channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET boss_channel_id = excluded.boss_channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "suggestion":
            db.execute(
                """INSERT INTO suggestion_settings (guild_id, channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "update_ann":
            db.execute(
                """INSERT INTO update_announcement_settings (guild_id, channel_id, enabled, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, enabled = 1, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )
        elif role_key == "birthday":
            db.execute(
                """INSERT INTO birthday_settings (guild_id, channel_id, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
                (gid, cid, now_iso),
            )


# =========================================
# PEMERIKSAAN & SETUP IDEMPOTENT
# =========================================

def _resolve_existing_channel(guild: discord.Guild, role_key: str) -> discord.abc.GuildChannel | None:
    """Resolve channel berdasarkan Channel ID (prioritas registry -> tabel lama)."""
    reg = _get_registry_map(guild.id).get(role_key)
    cid = reg["channel_id"] if reg and reg.get("channel_id") else _get_legacy_channel_id(guild.id, role_key)
    if not cid:
        return None
    try:
        return guild.get_channel(int(cid))
    except (ValueError, TypeError):
        return None


def _resolve_panel_channel(guild: discord.Guild, panel_kind: str) -> discord.TextChannel | None:
    """Resolve channel panel permanen berdasarkan channel_id tersimpan di server_control_panels."""
    init_smart_setup_tables()
    with get_db() as db:
        row = db.execute(
            "SELECT channel_id FROM server_control_panels WHERE guild_id = ? AND panel_kind = ?",
            (str(guild.id), panel_kind),
        ).fetchone()
    if not row or not row["channel_id"]:
        return None
    try:
        ch = guild.get_channel(int(row["channel_id"]))
        return ch if isinstance(ch, discord.TextChannel) else None
    except (ValueError, TypeError):
        return None


def _verify_tv_owner_from_db(channel_id: int, user_id: int) -> tuple[bool, int | None, str | None]:
    """Validasi ulang pemilik TempVoice langsung dari SQLite saat aksi/modal dieksekusi."""
    with get_db() as db:
        row = db.execute("SELECT owner_id FROM tempvoice_channels WHERE channel_id = ?", (str(channel_id),)).fetchone()
    if row is None:
        return False, None, "Voice channel ini bukan Temp Voice atau sudah dihapus."
    db_owner_id = int(row["owner_id"])
    if user_id != db_owner_id:
        return False, db_owner_id, "Hanya pemilik room saat ini yang bisa memakai kontrol ini."
    return True, db_owner_id, None


def inspect_guild_config(guild: discord.Guild) -> dict[str, dict[str, Any]]:
    """Audit kondisi seluruh fitur yang didukung berdasarkan Channel ID aktual."""
    report: dict[str, dict[str, Any]] = {}
    reg_map = _get_registry_map(guild.id)
    me = guild.me
    for rk, (label, _, _, ch_type) in SMART_FEATURES.items():
        reg = reg_map.get(rk)
        cid = (reg["channel_id"] if reg and reg.get("channel_id") else None) or _get_legacy_channel_id(guild.id, rk)
        if not cid:
            report[rk] = {"label": label, "status": "UNSET", "channel_id": None, "note": "Belum dikonfigurasi"}
            continue
        ch = None
        try:
            ch = guild.get_channel(int(cid))
        except (ValueError, TypeError):
            ch = None
        if ch is None:
            report[rk] = {"label": label, "status": "MISSING", "channel_id": cid, "note": "Channel terhapus / tidak ditemukan"}
            continue
        if me is not None:
            perms = ch.permissions_for(me)
            need_ok = perms.view_channel and (perms.send_messages if ch_type == "text" else perms.connect)
            if not need_ok:
                report[rk] = {"label": label, "status": "NO_PERM", "channel_id": str(ch.id), "note": "Izin bot kurang"}
                continue
        if rk == "tempvoice":
            tv_panel = _resolve_panel_channel(guild, "tempvoice_panel")
            if tv_panel is None:
                report[rk] = {
                    "label": label,
                    "status": "MISSING",
                    "channel_id": str(ch.id),
                    "note": f"Lobby {ch.mention} ada, panel voice-control hilang/terhapus",
                }
                continue
        report[rk] = {"label": label, "status": "OK", "channel_id": str(ch.id), "note": ch.mention}
    return report


def build_control_panel_embed(guild: discord.Guild) -> discord.Embed:
    report = inspect_guild_config(guild)
    ok_lines, warn_lines, unset_lines = [], [], []
    for rk in SETUP_ALL_ORDER:
        info = report[rk]
        st = info["status"]
        if st == "OK":
            ok_lines.append(f"🟢 **{info['label']}** — {info['note']}")
        elif st in ("MISSING", "NO_PERM"):
            warn_lines.append(f"🟠 **{info['label']}** — {info['note']}")
        else:
            unset_lines.append(f"⚪ {info['label']}")

    emb = make_econ_embed(
        "⚙️ ΛΞTHERBØT • BOT CONTROL CENTER",
        (
            f"Server: **{discord.utils.escape_markdown(guild.name)}**\n"
            f"Identitas channel memakai **Channel ID** — aman ganti nama, emoji, atau urutan."
        ),
        color=ECON_COLOR_ACCENT,
    )
    emb.add_field(
        name=f"Aktif ({len(ok_lines)})",
        value=("\n".join(ok_lines) or "Belum ada fitur aktif.")[:1024],
        inline=False,
    )
    if warn_lines:
        emb.add_field(
            name=f"Perlu Perbaikan ({len(warn_lines)})",
            value="\n".join(warn_lines)[:1024],
            inline=False,
        )
    if unset_lines:
        emb.add_field(
            name=f"Belum Dikonfigurasi ({len(unset_lines)})",
            value="\n".join(unset_lines)[:1024],
            inline=False,
        )
    emb.add_field(
        name="Command Admin",
        value="`!serverconfig status` • `!serverconfig setup [fitur]` • `!serverconfig repair` • `/serverconfig`",
        inline=False,
    )
    emb.set_footer(text="Panel permanen (tahan restart) • Respons tombol bersifat pribadi (ephemeral)")
    return emb


def _validate_overwrites(role_key: str, overwrites: Any) -> dict[discord.Role | discord.Member, discord.PermissionOverwrite]:
    """Pastikan overwrites selalu bertipe dict[Role|Member, PermissionOverwrite] sebelum dikirim ke Discord API."""
    if not isinstance(overwrites, dict):
        _LOG.error("SmartSetup invalid overwrites container for role_key=%s: type=%s", role_key, type(overwrites).__name__)
        raise TypeError(f"overwrites untuk '{role_key}' harus dict, dapat {type(overwrites).__name__}")
    for target, ow in overwrites.items():
        if not isinstance(ow, discord.PermissionOverwrite):
            _LOG.error(
                "SmartSetup invalid PermissionOverwrite for role_key=%s target=%r ow_type=%s",
                role_key, target, type(ow).__name__,
            )
            raise TypeError(f"PermissionOverwrite tidak valid untuk '{role_key}': {type(ow).__name__}")
    return overwrites


async def _ensure_category(guild: discord.Guild, cat_name: str, private_admin: bool = False, preferred_cat_id: int | str | None = None) -> discord.CategoryChannel:
    if preferred_cat_id:
        try:
            saved_cat = guild.get_channel(int(preferred_cat_id))
            if isinstance(saved_cat, discord.CategoryChannel):
                return saved_cat
        except (ValueError, TypeError):
            pass
    existing = discord.utils.get(guild.categories, name=cat_name)
    if existing is not None:
        return existing
    overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {}
    if private_admin:
        overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False, send_messages=False)
        if guild.me is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, embed_links=True,
                manage_messages=True, read_message_history=True,
            )
        for role in guild.roles:
            if role.permissions.administrator and not role.is_default():
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
    if overwrites:
        return await guild.create_category(
            cat_name,
            overwrites=_validate_overwrites(f"category:{cat_name}", overwrites),
            reason="ΛΞTHERBØT Smart Server Setup",
        )
    return await guild.create_category(cat_name, reason="ΛΞTHERBØT Smart Server Setup")


async def _ensure_persistent_panel(
    guild: discord.Guild,
    panel_kind: str,
    channel: discord.TextChannel,
    embed: discord.Embed,
    view: discord.ui.View | None = None,
    image_path: Path | None = None,
    image_filename: str | None = None,
) -> bool:
    """Kirim atau perbarui 1 pesan panel permanen tanpa duplikasi."""
    init_smart_setup_tables()
    use_img = image_path is not None and image_path.is_file() and bool(image_filename)
    with get_db() as db:
        row = db.execute(
            "SELECT channel_id, message_id FROM server_control_panels WHERE guild_id = ? AND panel_kind = ?",
            (str(guild.id), panel_kind),
        ).fetchone()
    if row is not None and str(row["channel_id"]) == str(channel.id):
        try:
            msg = await channel.fetch_message(int(row["message_id"]))
            edit_kw: dict[str, Any] = {"embed": embed}
            if view is not None:
                edit_kw["view"] = view
            if use_img:
                edit_kw["attachments"] = [discord.File(str(image_path), filename=image_filename)]
            await msg.edit(**edit_kw)
            return True
        except (discord.NotFound, discord.HTTPException):
            pass
    send_kw: dict[str, Any] = {"embed": embed}
    if view is not None:
        send_kw["view"] = view
    if use_img:
        send_kw["file"] = discord.File(str(image_path), filename=image_filename)
    msg = await channel.send(**send_kw)
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO server_control_panels (guild_id, panel_kind, channel_id, message_id, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, panel_kind) DO UPDATE SET
                channel_id = excluded.channel_id,
                message_id = excluded.message_id,
                updated_at = excluded.updated_at""",
            (str(guild.id), panel_kind, str(channel.id), str(msg.id), now_utc().isoformat()),
        )
    return True


def build_feature_starter_embed(role_key: str, guild: discord.Guild) -> discord.Embed | None:
    """Embed sambutan/panduan singkat agar channel fitur hasil auto-setup tidak kosong."""
    templates: dict[str, tuple[str, str]] = {
        "suggestion": (
            "💡 KOTAK SARAN SERVER",
            (
                "Punya ide, masukan, atau request fitur untuk server? Kirim langsung di sini!\n\n"
                "**Cara Pakai:**\n"
                "• `!suggest <ide kamu>` atau `/suggest` (alias: `!saran`)\n"
                "• Member lain bisa langsung **vote 👍 / 👎** lewat tombol pada setiap saran.\n\n"
                "*Admin: `!suggestadmin approve <id>` atau `!suggestadmin reject <id>`.*"
            ),
        ),
        "birthday": (
            "🎂 KALENDER ULANG TAHUN",
            (
                "Simpan tanggal lahir kamu supaya bot otomatis merayakan saat harinya tiba!\n\n"
                "**Cara Pakai:**\n"
                "• `!birthday set DD-MM` *(contoh: `!birthday set 15-08`, alias: `!ultah`)*\n"
                "• `!birthday` — lihat daftar ulang tahun member\n"
                "• `!birthday remove` — hapus data ulang tahunmu"
            ),
        ),
        "ticket": (
            "🗂️ ARSIP & LOG TICKET",
            (
                "Channel ini digunakan untuk menyimpan **log, transkrip, dan riwayat ticket** server.\n\n"
                "**Setup Panel Order / Support (Admin):**\n"
                "• Buat kategori ticket: `!ticketadmin create <nama>`\n"
                "• Kirim tombol buka ticket: `!ticketadmin panel #channel`"
            ),
        ),
        "stock": (
            "📈 PASAR SAHAM AETH",
            (
                "Notifikasi pergerakan harga dan info pasar saham **AETH** dikirim otomatis di channel ini.\n\n"
                "**Command Utama:**\n"
                "• `!stock` / `/stock` — harga & tren terbaru\n"
                "• `!stock chart` — grafik pergerakan saham\n"
                "• `!stock buy <jumlah>` | `!stock sell <jumlah>`\n"
                "• `!stock portfolio` | `!stock limit`"
            ),
        ),
        "boss_event": (
            "🐉 WORLD BOSS & EVENT",
            (
                "Pengumuman otomatis **World Boss**, **Turnamen**, dan **Event** server akan muncul di channel ini.\n\n"
                "**Command Terkait:**\n"
                "• `!boss` — cek status World Boss aktif\n"
                "• `!turnamen` — info turnamen memancing\n"
                "• `!goldenhour` & `!cuaca` — cek bonus & cuaca laut"
            ),
        ),
        "welcome": (
            "👋 SELAMAT DATANG & SAMPAI JUMPA",
            (
                "Channel ini otomatis menyambut member baru yang bergabung "
                "dan memberi salam perpisahan saat member keluar dari server."
            ),
        ),
        "update_ann": (
            "📢 PENGUMUMAN UPDATE BOT",
            (
                "Channel ini akan menerima pengumuman otomatis setiap ada "
                "pembaruan fitur, perbaikan bug, atau informasi penting **ΛΞTHERBØT**."
            ),
        ),
    }
    tpl = templates.get(role_key)
    if tpl is None:
        return None
    title, desc = tpl
    emb = make_econ_embed(title, desc, color=ECON_COLOR_ACCENT)
    if guild.icon:
        emb.set_thumbnail(url=guild.icon.url)
    emb.set_footer(text="ΛΞTHERBØT • Panduan Channel")
    return emb


async def _ensure_feature_starter_message(
    guild: discord.Guild,
    role_key: str,
    channel: discord.abc.GuildChannel,
    is_new: bool = False,
) -> None:
    """Kirim panel interaktif / pesan panduan awal agar channel hasil auto-setup tidak kosong."""
    if not isinstance(channel, discord.TextChannel):
        return
    try:
        if role_key == "intro":
            from community import refresh_sticky_intro_panel
            await refresh_sticky_intro_panel(guild, channel, force=is_new)
            return
        starter_embed = build_feature_starter_embed(role_key, guild)
        if starter_embed is not None:
            await _ensure_persistent_panel(guild, f"guide_{role_key}", channel, starter_embed, view=None)
    except discord.HTTPException as err:
        _LOG.warning("Gagal mengirim pesan awal untuk fitur %s di channel %s: %s", role_key, channel.id, err)


async def setup_feature(guild: discord.Guild, role_key: str) -> tuple[bool, str]:
    """Setup 1 fitur secara idempotent berdasarkan Channel ID (tidak duplikat)."""
    if role_key not in SMART_FEATURES:
        return False, f"Fitur `{role_key}` tidak dikenal."
    me = guild.me
    if me is None or not me.guild_permissions.manage_channels:
        return False, "Bot butuh izin **Manage Channels** untuk menjalankan Smart Setup."

    label, cat_name, ch_name, ch_type = SMART_FEATURES[role_key]
    prev_reg = _get_registry_map(guild.id).get(role_key)
    resolved_ch_id: int | str | None = prev_reg["channel_id"] if prev_reg and prev_reg.get("channel_id") else _get_legacy_channel_id(guild.id, role_key)
    resolved_cat_id: int | str | None = prev_reg["category_id"] if prev_reg and prev_reg.get("category_id") else None
    existing_ch = _resolve_existing_channel(guild, role_key)
    try:
        if existing_ch is not None:
            resolved_ch_id = existing_ch.id
            resolved_cat_id = existing_ch.category_id
            _save_registry_entry(guild.id, role_key, existing_ch.id, resolved_cat_id, status="active")
            _sync_legacy_table(guild.id, role_key, existing_ch.id, resolved_cat_id)
            if role_key == "bot_control" and isinstance(existing_ch, discord.TextChannel):
                await _ensure_persistent_panel(guild, "bot_control", existing_ch, build_control_panel_embed(guild), BotControlPanelView())
            elif role_key == "tempvoice":
                cat_obj = existing_ch.category if isinstance(existing_ch.category, discord.CategoryChannel) else None
                panel_ch = _resolve_panel_channel(guild, "tempvoice_panel")
                if panel_ch is None and cat_obj is not None:
                    panel_ch = discord.utils.get(cat_obj.text_channels, name=TV_PANEL_CHANNEL_NAME)
                if panel_ch is None:
                    target_cat = cat_obj or await _ensure_category(guild, cat_name, preferred_cat_id=resolved_cat_id)
                    panel_ch = await guild.create_text_channel(TV_PANEL_CHANNEL_NAME, category=target_cat, reason="ΛΞTHERBØT TempVoice Panel")
                await _ensure_persistent_panel(guild, "tempvoice_panel", panel_ch, build_tempvoice_panel_embed(), TempVoiceControlView(), image_path=TV_LEGEND_IMAGE_PATH, image_filename=TV_LEGEND_FILENAME)
            elif role_key == "suggestion" and isinstance(existing_ch, discord.TextChannel):
                await _ensure_persistent_panel(guild, "suggestion_panel", existing_ch, build_suggestion_panel_embed(), SuggestionPanelView())
            elif role_key == "birthday" and isinstance(existing_ch, discord.TextChannel):
                await _ensure_persistent_panel(guild, "birthday_panel", existing_ch, build_birthday_panel_embed(), BirthdayPanelView())
            else:
                await _ensure_feature_starter_message(guild, role_key, existing_ch, is_new=False)
            return True, f"♻️ **{label}** sudah aktif di {existing_ch.mention} (terhubung via Channel ID)."

        cat = await _ensure_category(guild, cat_name, private_admin=(role_key == "bot_control"), preferred_cat_id=resolved_cat_id)
        resolved_cat_id = cat.id
        if ch_type == "voice":
            new_ch = await guild.create_voice_channel(ch_name, category=cat, reason="ΛΞTHERBØT Smart Server Setup")
        else:
            if role_key == "bot_control":
                overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {}
                overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False, send_messages=False)
                overwrites[me] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, embed_links=True,
                    manage_messages=True, read_message_history=True,
                )
                for role in guild.roles:
                    if role.permissions.administrator and not role.is_default():
                        overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
                new_ch = await guild.create_text_channel(
                    ch_name,
                    category=cat,
                    overwrites=_validate_overwrites(role_key, overwrites),
                    reason="ΛΞTHERBØT Smart Server Setup",
                )
            else:
                new_ch = await guild.create_text_channel(
                    ch_name,
                    category=cat,
                    reason="ΛΞTHERBØT Smart Server Setup",
                )

        resolved_ch_id = new_ch.id
        _save_registry_entry(guild.id, role_key, new_ch.id, cat.id, status="active")
        _sync_legacy_table(guild.id, role_key, new_ch.id, cat.id)

        if role_key == "bot_control" and isinstance(new_ch, discord.TextChannel):
            await _ensure_persistent_panel(guild, "bot_control", new_ch, build_control_panel_embed(guild), BotControlPanelView())
        elif role_key == "tempvoice":
            panel_ch = _resolve_panel_channel(guild, "tempvoice_panel")
            if panel_ch is None:
                panel_ch = discord.utils.get(cat.text_channels, name=TV_PANEL_CHANNEL_NAME)
            if panel_ch is None:
                panel_ch = await guild.create_text_channel(TV_PANEL_CHANNEL_NAME, category=cat, reason="ΛΞTHERBØT TempVoice Panel")
            await _ensure_persistent_panel(guild, "tempvoice_panel", panel_ch, build_tempvoice_panel_embed(), TempVoiceControlView(), image_path=TV_LEGEND_IMAGE_PATH, image_filename=TV_LEGEND_FILENAME)
        elif role_key == "suggestion" and isinstance(new_ch, discord.TextChannel):
            await _ensure_persistent_panel(guild, "suggestion_panel", new_ch, build_suggestion_panel_embed(), SuggestionPanelView())
        elif role_key == "birthday" and isinstance(new_ch, discord.TextChannel):
            await _ensure_persistent_panel(guild, "birthday_panel", new_ch, build_birthday_panel_embed(), BirthdayPanelView())
        else:
            await _ensure_feature_starter_message(guild, role_key, new_ch, is_new=True)

        return True, f"✅ **{label}** berhasil dibuat & terhubung: {new_ch.mention}"
    except discord.HTTPException as err:
        _save_registry_entry(guild.id, role_key, resolved_ch_id, resolved_cat_id, status="error", meta={"error": str(err)[:120]})
        return False, f"❌ Gagal setup **{label}**: {err}"


async def setup_all_features(guild: discord.Guild) -> list[str]:
    async with _get_setup_lock(guild.id):
        notes = []
        for rk in SETUP_ALL_ORDER:
            _, msg = await setup_feature(guild, rk)
            notes.append(msg)
        # Perbarui panel control center di akhir
        ctrl_ch = _resolve_existing_channel(guild, "bot_control")
        if isinstance(ctrl_ch, discord.TextChannel):
            try:
                await _ensure_persistent_panel(guild, "bot_control", ctrl_ch, build_control_panel_embed(guild), BotControlPanelView())
            except discord.HTTPException:
                pass
        return notes


async def repair_guild_config(guild: discord.Guild) -> list[str]:
    async with _get_setup_lock(guild.id):
        report = inspect_guild_config(guild)
        notes = []
        for rk, info in report.items():
            if info["status"] in ("MISSING",):
                _, msg = await setup_feature(guild, rk)
                notes.append(f"🔧 {msg}")
            elif info["status"] == "NO_PERM":
                notes.append(f"⚠️ **{info['label']}** — bot kehilangan izin di <#{info['channel_id']}> (perlu diperbaiki manual oleh Admin).")
        if not notes:
            notes.append("✅ Semua konfigurasi yang aktif sehat — tidak ada yang perlu diperbaiki.")
        ctrl_ch = _resolve_existing_channel(guild, "bot_control")
        if isinstance(ctrl_ch, discord.TextChannel):
            try:
                await _ensure_persistent_panel(guild, "bot_control", ctrl_ch, build_control_panel_embed(guild), BotControlPanelView())
            except discord.HTTPException:
                pass
        return notes


# =========================================
# TEMPVOICE PERSISTENT CONTROL PANEL
# =========================================

def build_tempvoice_panel_embed() -> discord.Embed:
    emb = make_econ_embed(
        "TempVoice Interface",
        "Gunakan panel ini untuk mengatur room voice pribadimu di **`➕ Join to Create`**.",
        color=ECON_COLOR_ACCENT,
    )
    if TV_LEGEND_IMAGE_PATH.is_file():
        emb.set_image(url=f"attachment://{TV_LEGEND_FILENAME}")
    emb.set_footer(text="Tekan tombol di bawah untuk mengatur room • Respons bersifat pribadi (ephemeral)")
    return emb


def _get_tv_room_and_owner(interaction: discord.Interaction) -> tuple[discord.VoiceChannel | None, int | None, str | None]:
    member = interaction.user
    if not isinstance(member, discord.Member) or not member.voice or not member.voice.channel:
        return None, None, "Kamu harus masuk ke **Temp Voice** terlebih dahulu."
    vc = member.voice.channel
    with get_db() as db:
        row = db.execute("SELECT owner_id FROM tempvoice_channels WHERE channel_id = ?", (str(vc.id),)).fetchone()
    if row is None:
        return None, None, "Voice channel ini adalah **channel manual**, bukan Temp Voice."
    return vc, int(row["owner_id"]), None


def _get_tv_state(channel_id: int) -> dict[str, Any]:
    init_smart_setup_tables()
    with get_db() as db:
        row = db.execute("SELECT * FROM tempvoice_room_state WHERE channel_id = ?", (str(channel_id),)).fetchone()
    if row is None:
        return {"locked": 0, "chat_locked": 0, "trusted": [], "blocked": []}
    return {
        "locked": int(row["locked"]),
        "chat_locked": int(row["chat_locked"]),
        "trusted": json.loads(row["trusted_json"] or "[]"),
        "blocked": json.loads(row["blocked_json"] or "[]"),
    }


def _save_tv_state(channel_id: int, guild_id: int, owner_id: int, state: dict[str, Any]):
    init_smart_setup_tables()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO tempvoice_room_state (channel_id, guild_id, owner_id, locked, chat_locked, trusted_json, blocked_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                owner_id = excluded.owner_id,
                locked = excluded.locked,
                chat_locked = excluded.chat_locked,
                trusted_json = excluded.trusted_json,
                blocked_json = excluded.blocked_json,
                updated_at = excluded.updated_at""",
            (
                str(channel_id),
                str(guild_id),
                str(owner_id),
                int(state.get("locked", 0)),
                int(state.get("chat_locked", 0)),
                json.dumps(list(set(state.get("trusted", [])))),
                json.dumps(list(set(state.get("blocked", [])))),
                now_utc().isoformat(),
            ),
        )


class _TVTextModal(discord.ui.Modal):
    def __init__(self, mode: str, vc_id: int, guild_id: int, owner_id: int):
        titles = {
            "name": "Ganti Nama TempVoice",
            "limit": "Atur Limit Anggota (0–99)",
            "trust": "Trust Member (ID / @mention)",
            "untrust": "Untrust Member (ID / @mention)",
            "block": "Block Member (ID / @mention)",
            "unblock": "Unblock Member (ID / @mention)",
            "invite": "Undang Member (ID / @mention)",
            "kick": "Kick Member (ID / @mention)",
            "transfer": "Transfer Kepemilikan (ID / @mention)",
        }
        super().__init__(title=titles[mode][:45])
        self.mode = mode
        self.vc_id = vc_id
        self.guild_id = guild_id
        self.owner_id = owner_id
        self.field = discord.ui.TextInput(label="Input", max_length=60, required=True)
        self.add_item(self.field)

    async def on_submit(self, interaction: discord.Interaction):
        guild = interaction.guild
        vc = guild.get_channel(self.vc_id) if guild else None
        if not isinstance(vc, discord.VoiceChannel):
            return await interaction.response.send_message("❌ Room sudah tidak ada.", ephemeral=True)
        is_owner, db_owner_id, auth_err = _verify_tv_owner_from_db(vc.id, interaction.user.id)
        if not is_owner:
            return await interaction.response.send_message(f"⛔ {auth_err}", ephemeral=True)
        raw = self.field.value.strip()
        try:
            if self.mode == "name":
                await vc.edit(name=raw[:32], reason=f"TempVoice NAME by {interaction.user}")
                return await interaction.response.send_message(f"✅ Nama room diubah ke **{raw[:32]}**.", ephemeral=True)
            if self.mode == "limit":
                lim = max(0, min(99, int(raw)))
                await vc.edit(user_limit=lim, reason=f"TempVoice LIMIT by {interaction.user}")
                return await interaction.response.send_message(f"✅ Limit room diatur ke **{lim}**.", ephemeral=True)

            digits = "".join(ch for ch in raw if ch.isdigit())
            target = guild.get_member(int(digits)) if digits else None
            if target is None:
                return await interaction.response.send_message("❌ Member tidak ditemukan. Masukkan `@mention` atau User ID yang valid.", ephemeral=True)
            state = _get_tv_state(vc.id)
            if self.mode == "trust":
                await vc.set_permissions(target, view_channel=True, connect=True, speak=True)
                state["trusted"].append(target.id)
                _save_tv_state(vc.id, guild.id, db_owner_id, state)
                return await interaction.response.send_message(f"✅ **{target.display_name}** diberi akses (**TRUST**).", ephemeral=True)
            if self.mode == "untrust":
                await vc.set_permissions(target, overwrite=None)
                state["trusted"] = [x for x in state["trusted"] if x != target.id]
                _save_tv_state(vc.id, guild.id, db_owner_id, state)
                return await interaction.response.send_message(f"✅ Akses khusus **{target.display_name}** dicabut (**UNTRUST**).", ephemeral=True)
            if self.mode == "block":
                if target.id == db_owner_id:
                    return await interaction.response.send_message("⛔ Tidak bisa memblokir dirimu sendiri.", ephemeral=True)
                await vc.set_permissions(target, connect=False, view_channel=False)
                if target.voice and target.voice.channel and target.voice.channel.id == vc.id:
                    await target.move_to(None, reason="Blocked from TempVoice")
                state["blocked"].append(target.id)
                _save_tv_state(vc.id, guild.id, db_owner_id, state)
                return await interaction.response.send_message(f"🚫 **{target.display_name}** diblokir dari room.", ephemeral=True)
            if self.mode == "unblock":
                await vc.set_permissions(target, overwrite=None)
                state["blocked"] = [x for x in state["blocked"] if x != target.id]
                _save_tv_state(vc.id, guild.id, db_owner_id, state)
                return await interaction.response.send_message(f"✅ Blokir **{target.display_name}** dibuka.", ephemeral=True)
            if self.mode == "invite":
                await vc.set_permissions(target, view_channel=True, connect=True)
                try:
                    await target.send(f"📩 **{interaction.user.display_name}** mengundangmu ke TempVoice **{vc.name}** di **{guild.name}**!")
                except discord.HTTPException:
                    pass
                return await interaction.response.send_message(f"📩 Akses & undangan dikirim ke **{target.display_name}**.", ephemeral=True)
            if self.mode == "kick":
                if target.id == db_owner_id:
                    return await interaction.response.send_message("⛔ Tidak bisa kick pemilik room.", ephemeral=True)
                if target.voice and target.voice.channel and target.voice.channel.id == vc.id:
                    await target.move_to(None, reason=f"TempVoice KICK by {interaction.user}")
                    return await interaction.response.send_message(f"👢 **{target.display_name}** dikeluarkan dari room.", ephemeral=True)
                return await interaction.response.send_message("ℹ️ Member tersebut tidak sedang berada di room.", ephemeral=True)
            if self.mode == "transfer":
                if target.bot:
                    return await interaction.response.send_message("⛔ Tidak bisa transfer kepemilikan ke bot.", ephemeral=True)
                with get_db_immediate() as db:
                    db.execute("UPDATE tempvoice_channels SET owner_id = ? WHERE channel_id = ?", (str(target.id), str(vc.id)))
                _save_tv_state(vc.id, guild.id, target.id, state)
                await vc.set_permissions(target, view_channel=True, connect=True, speak=True, manage_channels=True, move_members=True)
                return await interaction.response.send_message(f"👑 Kepemilikan room dipindahkan ke **{target.display_name}**.", ephemeral=True)
        except (ValueError, discord.HTTPException) as err:
            return await interaction.response.send_message(f"❌ Gagal: {err}", ephemeral=True)


class _TVDeleteConfirmView(discord.ui.View):
    def __init__(self, vc_id: int, owner_id: int):
        super().__init__(timeout=45)
        self.vc_id = vc_id
        self.owner_id = owner_id

    @discord.ui.button(label="Ya, Hapus Room", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        is_owner, db_owner_id, auth_err = _verify_tv_owner_from_db(self.vc_id, interaction.user.id)
        if not is_owner:
            return await interaction.response.send_message(f"⛔ {auth_err}", ephemeral=True)
        vc = interaction.guild.get_channel(self.vc_id) if interaction.guild else None
        if not isinstance(vc, discord.VoiceChannel):
            return await interaction.response.edit_message(content="ℹ️ Room sudah terhapus.", view=None)
        if any(m.id != db_owner_id for m in vc.members):
            return await interaction.response.edit_message(content="⛔ Room masih berisi anggota lain — tidak dihapus.", view=None)
        await vc.delete(reason=f"TempVoice DELETE by {interaction.user}")
        with get_db_immediate() as db:
            db.execute("DELETE FROM tempvoice_channels WHERE channel_id = ?", (str(vc.id),))
            db.execute("DELETE FROM tempvoice_room_state WHERE channel_id = ?", (str(vc.id),))
        await interaction.response.edit_message(content="✅ Room berhasil dihapus.", view=None)


class _TVRegionSelectView(discord.ui.View):
    def __init__(self, vc_id: int, owner_id: int):
        super().__init__(timeout=60)
        self.vc_id = vc_id
        self.owner_id = owner_id
        sel = discord.ui.Select(
            placeholder="Pilih region voice...",
            options=[discord.SelectOption(label=lbl, value=val or "auto") for lbl, val in VOICE_REGIONS],
        )

        async def _cb(interaction: discord.Interaction):
            is_owner, _db_owner_id, auth_err = _verify_tv_owner_from_db(self.vc_id, interaction.user.id)
            if not is_owner:
                return await interaction.response.send_message(f"⛔ {auth_err}", ephemeral=True)
            vc = interaction.guild.get_channel(self.vc_id) if interaction.guild else None
            if not isinstance(vc, discord.VoiceChannel):
                return await interaction.response.edit_message(content="Room sudah tidak ada.", view=None)
            chosen = sel.values[0]
            await vc.edit(rtc_region=None if chosen == "auto" else chosen)
            await interaction.response.edit_message(content=f"✅ Region diubah ke **{chosen}**.", view=None)

        sel.callback = _cb
        self.add_item(sel)


class TempVoiceControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def _require_owner(self, interaction: discord.Interaction) -> discord.VoiceChannel | None:
        vc, owner_id, err = _get_tv_room_and_owner(interaction)
        if err:
            await interaction.response.send_message(f"❌ {err}", ephemeral=True)
            return None
        if interaction.user.id != owner_id:
            await interaction.response.send_message("⛔ Hanya pemilik room yang bisa memakai tombol ini.", ephemeral=True)
            return None
        return vc

    @discord.ui.button(emoji="✏️", style=discord.ButtonStyle.secondary, custom_id="aether:tv:name", row=0)
    async def btn_name(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("name", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="👥", style=discord.ButtonStyle.secondary, custom_id="aether:tv:limit", row=0)
    async def btn_limit(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("limit", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="🔒", style=discord.ButtonStyle.secondary, custom_id="aether:tv:privacy", row=0)
    async def btn_privacy(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if not vc:
            return
        state = _get_tv_state(vc.id)
        new_lock = 0 if state["locked"] else 1
        await vc.set_permissions(interaction.guild.default_role, connect=(not bool(new_lock)))
        state["locked"] = new_lock
        _save_tv_state(vc.id, interaction.guild.id, interaction.user.id, state)
        await interaction.response.send_message("🔒 Room **dikunci**." if new_lock else "🔓 Room **dibuka**.", ephemeral=True)

    @discord.ui.button(emoji="💬", style=discord.ButtonStyle.secondary, custom_id="aether:tv:chat", row=0)
    async def btn_chat(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if not vc:
            return
        state = _get_tv_state(vc.id)
        new_cl = 0 if state["chat_locked"] else 1
        await vc.set_permissions(interaction.guild.default_role, send_messages=(not bool(new_cl)))
        state["chat_locked"] = new_cl
        _save_tv_state(vc.id, interaction.guild.id, interaction.user.id, state)
        await interaction.response.send_message("🔇 Chat room **dimatikan**." if new_cl else "💬 Chat room **diaktifkan**.", ephemeral=True)

    @discord.ui.button(emoji="👑", style=discord.ButtonStyle.primary, custom_id="aether:tv:claim", row=0)
    async def btn_claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc, owner_id, err = _get_tv_room_and_owner(interaction)
        if err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        if owner_id == interaction.user.id:
            return await interaction.response.send_message("ℹ️ Kamu sudah menjadi pemilik room ini.", ephemeral=True)
        if any(m.id == owner_id for m in vc.members):
            return await interaction.response.send_message("⛔ Pemilik room masih ada di dalam channel — tidak bisa CLAIM.", ephemeral=True)
        state = _get_tv_state(vc.id)
        with get_db_immediate() as db:
            db.execute("UPDATE tempvoice_channels SET owner_id = ? WHERE channel_id = ?", (str(interaction.user.id), str(vc.id)))
        _save_tv_state(vc.id, interaction.guild.id, interaction.user.id, state)
        await vc.set_permissions(interaction.user, view_channel=True, connect=True, speak=True, manage_channels=True, move_members=True)
        await interaction.response.send_message(f"👑 Kamu berhasil mengambil alih kepemilikan **{vc.name}**!", ephemeral=True)

    @discord.ui.button(emoji="✅", style=discord.ButtonStyle.secondary, custom_id="aether:tv:trust", row=1)
    async def btn_trust(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("trust", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="➖", style=discord.ButtonStyle.secondary, custom_id="aether:tv:untrust", row=1)
    async def btn_untrust(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("untrust", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="🚫", style=discord.ButtonStyle.secondary, custom_id="aether:tv:block", row=1)
    async def btn_block(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("block", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="♻️", style=discord.ButtonStyle.secondary, custom_id="aether:tv:unblock", row=1)
    async def btn_unblock(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("unblock", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="🔁", style=discord.ButtonStyle.secondary, custom_id="aether:tv:transfer", row=1)
    async def btn_transfer(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("transfer", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="📩", style=discord.ButtonStyle.secondary, custom_id="aether:tv:invite", row=2)
    async def btn_invite(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("invite", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="👢", style=discord.ButtonStyle.secondary, custom_id="aether:tv:kick", row=2)
    async def btn_kick(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_modal(_TVTextModal("kick", vc.id, interaction.guild.id, interaction.user.id))

    @discord.ui.button(emoji="🌐", style=discord.ButtonStyle.secondary, custom_id="aether:tv:region", row=2)
    async def btn_region(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_message("Pilih region voice untuk room ini:", view=_TVRegionSelectView(vc.id, interaction.user.id), ephemeral=True)

    @discord.ui.button(emoji="🗑️", style=discord.ButtonStyle.danger, custom_id="aether:tv:delete", row=2)
    async def btn_delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = await self._require_owner(interaction)
        if vc:
            await interaction.response.send_message(
                f"Yakin ingin menghapus **{vc.name}**? *(Hanya berjalan jika tidak ada anggota lain di room.)*",
                view=_TVDeleteConfirmView(vc.id, interaction.user.id),
                ephemeral=True,
            )


# =========================================
# BOT CONTROL CENTER PERSISTENT VIEW
# =========================================

class _ControlFeatureSelect(discord.ui.Select):
    def __init__(self):
        opts = [
            discord.SelectOption(label=lbl[:100], value=rk, description=f"Setup / hubungkan {lbl}"[:100])
            for rk, (lbl, _, _, _) in SMART_FEATURES.items()
        ]
        super().__init__(
            placeholder="🔧 Setup per Fitur...",
            options=opts[:25],
            min_values=1,
            max_values=1,
            custom_id="aether:sc:feature_pick",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("⛔ Hanya **Administrator** yang dapat mengatur server.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        async with _get_setup_lock(interaction.guild.id):
            _, msg = await setup_feature(interaction.guild, self.values[0])
        ctrl_ch = _resolve_existing_channel(interaction.guild, "bot_control")
        if isinstance(ctrl_ch, discord.TextChannel):
            try:
                await _ensure_persistent_panel(interaction.guild, "bot_control", ctrl_ch, build_control_panel_embed(interaction.guild), BotControlPanelView())
            except discord.HTTPException:
                pass
        await interaction.followup.send(msg, ephemeral=True)


class BotControlPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(_ControlFeatureSelect())

    @discord.ui.button(label="Status", emoji="📊", style=discord.ButtonStyle.secondary, custom_id="aether:sc:status", row=1)
    async def btn_status(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("⛔ Khusus **Administrator**.", ephemeral=True)
        await interaction.response.send_message(embed=build_control_panel_embed(interaction.guild), ephemeral=True)

    @discord.ui.button(label="Setup All", emoji="⚡", style=discord.ButtonStyle.success, custom_id="aether:sc:setup_all", row=1)
    async def btn_setup_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("⛔ Khusus **Administrator**.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        notes = await setup_all_features(interaction.guild)
        await interaction.followup.send("\n".join(notes)[:1950], ephemeral=True)

    @discord.ui.button(label="Repair", emoji="🛠️", style=discord.ButtonStyle.primary, custom_id="aether:sc:repair", row=1)
    async def btn_repair(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("⛔ Khusus **Administrator**.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        notes = await repair_guild_config(interaction.guild)
        await interaction.followup.send("\n".join(notes)[:1950], ephemeral=True)

    @discord.ui.button(label="Refresh Panel", emoji="🔄", style=discord.ButtonStyle.secondary, custom_id="aether:sc:refresh", row=1)
    async def btn_refresh(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message("⛔ Khusus **Administrator**.", ephemeral=True)
        await interaction.response.edit_message(embed=build_control_panel_embed(interaction.guild), view=self)


# =========================================
# PERSISTENT PANELS: SUGGESTION & BIRTHDAY
# =========================================

def build_suggestion_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="💡 KOTAK SARAN SERVER",
        description=(
            "Punya ide, masukan, atau laporan bug? Klik tombol di bawah untuk langsung mengisi **form saran** tanpa perlu mengetik command!\n\n"
            "• Member lain tetap bisa **vote 👍 / 👎** langsung pada setiap saran.\n"
            "• Command manual tetap tersedia: `/suggest` atau `!suggest`."
        ),
        color=ECON_COLOR_PRIMARY,
        timestamp=now_utc(),
    ).set_footer(text="ΛΞTHERBØT • Persistent Suggestion Panel")


class SuggestionPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Kirim Saran",
        emoji="💡",
        style=discord.ButtonStyle.primary,
        custom_id="aetherbot_suggest:panel:open",
    )
    async def open_suggest_modal(self, interaction: discord.Interaction, button: discord.ui.Button):
        try:
            from community import SuggestionModal
            await interaction.response.send_modal(SuggestionModal())
        except Exception:
            logger.exception("SuggestionPanelView modal error")
            msg = "💡 Gunakan `/suggest` untuk membuka form saran."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)


def build_birthday_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="🎂 KALENDER ULANG TAHUN",
        description=(
            "Simpan tanggal lahirmu supaya bot otomatis merayakan saat harinya tiba!\n"
            "Klik tombol di bawah — **tidak perlu mengetik perintah manual**.\n\n"
            "• **Atur Ulang Tahun** — isi form tanggal (`DD-MM`, contoh `15-08`).\n"
            "• **Daftar Ultah** — lihat ulang tahun terdekat di server ini.\n"
            "• **Hapus Data** — hapus tanggal ulang tahun milikmu sendiri."
        ),
        color=ECON_COLOR_ACCENT,
        timestamp=now_utc(),
    ).set_footer(text="ΛΞTHERBØT • Persistent Birthday Panel")


MONTH_NAMES_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}


class BirthdayInputModal(discord.ui.Modal, title="🎂 Atur Tanggal Ulang Tahun"):
    tanggal_input = discord.ui.TextInput(
        label="Tanggal Lahir (DD-MM)",
        placeholder="Contoh: 15-08",
        min_length=3,
        max_length=5,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        clean = (self.tanggal_input.value or "").strip().replace("/", "-")
        match = re.fullmatch(r"(\d{1,2})-(\d{1,2})", clean)
        if not match:
            return await interaction.response.send_message(
                embed=make_econ_embed("❌ FORMAT SALAH", "Gunakan format `DD-MM`.\nContoh: `15-08`", ECON_COLOR_ERROR),
                ephemeral=True,
            )
        day, month = int(match.group(1)), int(match.group(2))
        try:
            datetime(2024, month, day)  # 2024 kabisat agar 29-02 valid
        except ValueError:
            return await interaction.response.send_message(
                embed=make_econ_embed("❌ TANGGAL TIDAK VALID", "Tanggal atau bulan tidak valid.", ECON_COLOR_ERROR),
                ephemeral=True,
            )
        with get_db_immediate() as db:
            db.execute(
                """INSERT INTO birthdays (user_id, day, month, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    day = excluded.day,
                    month = excluded.month,
                    updated_at = excluded.updated_at""",
                (str(interaction.user.id), day, month, now_utc().isoformat()),
            )
        await interaction.response.send_message(
            embed=make_econ_embed(
                "🎂 TANGGAL LAHIR DISIMPAN",
                f"Ulang tahunmu disimpan pada **{day:02d} {MONTH_NAMES_ID[month]}**!",
                color=ECON_COLOR_ACCENT,
            ),
            ephemeral=True,
        )


class BirthdayPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Atur Ulang Tahun",
        emoji="🎂",
        style=discord.ButtonStyle.success,
        custom_id="aetherbot_birthday:panel:set",
        row=0,
    )
    async def set_birthday_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(BirthdayInputModal())

    @discord.ui.button(
        label="Daftar Ultah",
        emoji="📅",
        style=discord.ButtonStyle.primary,
        custom_id="aetherbot_birthday:panel:list",
        row=0,
    )
    async def list_birthday_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        with get_db() as db:
            rows = db.execute(
                "SELECT user_id, day, month FROM birthdays ORDER BY month ASC, day ASC"
            ).fetchall()
        entries = []
        for r in rows:
            uid = int(r["user_id"])
            if guild is not None:
                m = guild.get_member(uid)
                if m is None:
                    continue
                name = discord.utils.escape_markdown(m.display_name)
            else:
                if uid != interaction.user.id:
                    continue
                name = discord.utils.escape_markdown(interaction.user.display_name)
            entries.append(f"• **{r['day']:02d} {MONTH_NAMES_ID[int(r['month'])]}** — {name}")
        desc = "\n".join(entries[:20]) if entries else "Belum ada member yang menyimpan tanggal ulang tahun."
        await interaction.response.send_message(
            embed=make_econ_embed("📅 DAFTAR ULANG TAHUN", desc, color=ECON_COLOR_PRIMARY),
            ephemeral=True,
        )

    @discord.ui.button(
        label="Hapus Data",
        emoji="🗑️",
        style=discord.ButtonStyle.danger,
        custom_id="aetherbot_birthday:panel:remove",
        row=0,
    )
    async def remove_birthday_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        with get_db_immediate() as db:
            cur = db.execute("DELETE FROM birthdays WHERE user_id = ?", (str(interaction.user.id),))
        if cur.rowcount == 0:
            return await interaction.response.send_message(
                embed=make_econ_embed("ℹ️ TIDAK ADA DATA", "Kamu belum menyimpan tanggal ulang tahun.", ECON_COLOR_DARK),
                ephemeral=True,
            )
        await interaction.response.send_message(
            embed=make_econ_embed("✅ DATA DIHAPUS", "Tanggal ulang tahunmu telah dihapus.", color=ECON_COLOR_ACCENT),
            ephemeral=True,
        )


def register_smart_setup_views(bot_instance: commands.Bot):
    bot_instance.add_view(BotControlPanelView())
    bot_instance.add_view(TempVoiceControlView())
    bot_instance.add_view(SuggestionPanelView())
    bot_instance.add_view(BirthdayPanelView())


# =========================================
# COMMANDS: !serverconfig (status/setup/repair/reset)
# =========================================

class _ResetRegistryConfirmView(discord.ui.View):
    def __init__(self, author_id: int, guild_id: int):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.guild_id = guild_id

    @discord.ui.button(label="Konfirmasi Reset Registry", style=discord.ButtonStyle.danger, emoji="⚠️")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("⛔ Hanya admin pemanggil.", ephemeral=True)
        with get_db_immediate() as db:
            db.execute("DELETE FROM server_channel_registry WHERE guild_id = ?", (str(self.guild_id),))
            db.execute("DELETE FROM server_control_panels WHERE guild_id = ?", (str(self.guild_id),))
        invalidate_registry_cache(self.guild_id)
        await interaction.response.edit_message(
            content="✅ Registry Smart Setup direset. Channel Discord & tabel lama **tidak dihapus**.",
            view=None,
        )


@bot.group(name="serverconfig", aliases=["sc", "smartsetup"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def serverconfig_group(ctx):
    """Tampilkan status & panel Smart Server Setup (Admin)."""
    if ctx.guild is None:
        return await ctx.send("Hanya tersedia di server.")
    await ctx.send(embed=build_control_panel_embed(ctx.guild), view=BotControlPanelView())


@serverconfig_group.command(name="status")
@commands.has_permissions(administrator=True)
async def serverconfig_status(ctx):
    """Lihat status konfigurasi seluruh channel fitur."""
    if ctx.guild is None:
        return await ctx.send("Hanya tersedia di server.")
    await ctx.send(embed=build_control_panel_embed(ctx.guild), view=BotControlPanelView())


@serverconfig_group.command(name="setup")
@commands.has_permissions(administrator=True)
async def serverconfig_setup(ctx, fitur: str = "all"):
    """Setup otomatis semua fitur (`all`) atau fitur spesifik."""
    if ctx.guild is None:
        return await ctx.send("Hanya tersedia di server.")
    key = fitur.strip().lower()
    if key == "all":
        msg = await ctx.send("⏳ Menjalankan **Smart Server Setup (All)**...")
        notes = await setup_all_features(ctx.guild)
        return await msg.edit(content=None, embed=make_econ_embed("⚡ SMART SETUP SELESAI", "\n".join(notes)[:3900], color=ECON_COLOR_ACCENT))
    async with _get_setup_lock(ctx.guild.id):
        ok, res = await setup_feature(ctx.guild, key)
    await ctx.send(embed=make_econ_embed("✅ SMART SETUP" if ok else "⚠️ SMART SETUP", res, color=ECON_COLOR_ACCENT if ok else ECON_COLOR_ERROR))


@serverconfig_group.command(name="repair")
@commands.has_permissions(administrator=True)
async def serverconfig_repair(ctx):
    """Deteksi & perbaiki hanya konfigurasi channel yang rusak/terhapus."""
    if ctx.guild is None:
        return await ctx.send("Hanya tersedia di server.")
    notes = await repair_guild_config(ctx.guild)
    await ctx.send(embed=make_econ_embed("🛠️ SMART REPAIR", "\n".join(notes)[:3900], color=ECON_COLOR_DARK))


@serverconfig_group.command(name="reset")
@commands.has_permissions(administrator=True)
async def serverconfig_reset(ctx):
    """Reset catatan registry Smart Setup (dengan konfirmasi, tidak menghapus channel)."""
    if ctx.guild is None:
        return await ctx.send("Hanya tersedia di server.")
    await ctx.send(
        "⚠️ Reset **registry Smart Setup** server ini? *(Channel Discord dan konfigurasi tabel lama tetap aman.)*",
        view=_ResetRegistryConfirmView(ctx.author.id, ctx.guild.id),
    )
