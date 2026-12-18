import asyncio
import datetime
import logging
import time
from typing import Optional

import discord
from discord.ext import commands, tasks

from core import (
    OWNER_USER_ID,
    get_db,
    get_db_immediate,
    is_developer,
)

TRANSIENT_NET_ERRORS = (discord.HTTPException, OSError, asyncio.TimeoutError)

logger = logging.getLogger("aetherbot.trial_access")

# In-memory cache: {guild_id_int: dict(status, expires_at, trial_days, expired_notified, updated_at, note)}
_ACCESS_CACHE: dict[int, dict] = {}
_LOCKED_WARN_COOLDOWN: dict[tuple[int, int], float] = {}
_REQUEST_ACCESS_COOLDOWN: dict[tuple[int, int], float] = {}
_REQUEST_COOLDOWN_SEC = 300.0  # 5 menit per user per server


# =========================================
# DATABASE SCHEMA & HELPERS
# =========================================

def init_trial_access_db() -> None:
    """Buat tabel guild_access, guild_join_logs, dan guild_access_requests jika belum ada."""
    db = get_db()
    try:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_access (
                guild_id TEXT PRIMARY KEY,
                guild_name TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                expires_at REAL DEFAULT NULL,
                trial_days INTEGER DEFAULT 0,
                expired_notified INTEGER NOT NULL DEFAULT 0,
                updated_by TEXT DEFAULT '',
                updated_at REAL NOT NULL DEFAULT 0,
                note TEXT DEFAULT ''
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_join_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                guild_name TEXT NOT NULL,
                member_count INTEGER DEFAULT 0,
                owner_id TEXT DEFAULT '',
                owner_name TEXT DEFAULT '',
                inviter_id TEXT DEFAULT '',
                inviter_name TEXT DEFAULT '',
                joined_at REAL NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS guild_access_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                guild_name TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_name TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                requested_at REAL NOT NULL
            )
            """
        )
        db.commit()
    finally:
        db.close()
    load_guild_access_cache()


def load_guild_access_cache() -> None:
    _ACCESS_CACHE.clear()
    db = get_db()
    try:
        rows = db.execute(
            "SELECT guild_id, guild_name, status, expires_at, trial_days, expired_notified, updated_by, updated_at, note FROM guild_access"
        ).fetchall()
    finally:
        db.close()
    for r in rows:
        try:
            gid = int(r[0])
        except (TypeError, ValueError):
            continue
        _ACCESS_CACHE[gid] = {
            "guild_id": gid,
            "guild_name": r[1] or "",
            "status": (r[2] or "open").lower(),
            "expires_at": float(r[3]) if r[3] is not None else None,
            "trial_days": int(r[4] or 0),
            "expired_notified": int(r[5] or 0),
            "updated_by": r[6] or "",
            "updated_at": float(r[7] or 0),
            "note": r[8] or "",
        }


def get_guild_access_record(guild_id: int) -> dict:
    """Ambil status akses server. Server lama yg belum ada di DB default 'open'."""
    gid = int(guild_id)
    rec = _ACCESS_CACHE.get(gid)
    if rec is None:
        return {
            "guild_id": gid,
            "guild_name": "",
            "status": "open",
            "expires_at": None,
            "trial_days": 0,
            "expired_notified": 0,
            "updated_by": "",
            "updated_at": 0.0,
            "note": "default_existing",
        }
    return rec


def set_guild_access(
    guild_id: int,
    status: str,
    guild_name: str = "",
    trial_days: int = 0,
    expires_at: Optional[float] = None,
    updated_by: str = "",
    note: str = "",
    expired_notified: int = 0,
) -> dict:
    gid = int(guild_id)
    now = time.time()
    status_norm = str(status).strip().lower()
    if status_norm not in ("open", "trial", "locked"):
        status_norm = "locked"
    if not guild_name and gid in _ACCESS_CACHE:
        guild_name = _ACCESS_CACHE[gid].get("guild_name", "")

    db = get_db_immediate()
    try:
        db.execute(
            """
            INSERT INTO guild_access (guild_id, guild_name, status, expires_at, trial_days, expired_notified, updated_by, updated_at, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                guild_name = CASE WHEN excluded.guild_name != '' THEN excluded.guild_name ELSE guild_access.guild_name END,
                status = excluded.status,
                expires_at = excluded.expires_at,
                trial_days = excluded.trial_days,
                expired_notified = excluded.expired_notified,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at,
                note = excluded.note
            """,
            (
                str(gid),
                guild_name,
                status_norm,
                expires_at,
                int(trial_days),
                int(expired_notified),
                str(updated_by or OWNER_USER_ID),
                now,
                note,
            ),
        )
    finally:
        db.close()

    rec = {
        "guild_id": gid,
        "guild_name": guild_name,
        "status": status_norm,
        "expires_at": expires_at,
        "trial_days": int(trial_days),
        "expired_notified": int(expired_notified),
        "updated_by": str(updated_by or OWNER_USER_ID),
        "updated_at": now,
        "note": note,
    }
    _ACCESS_CACHE[gid] = rec
    return rec


def start_guild_trial(guild_id: int, days: int, guild_name: str = "", updated_by: str = "") -> dict:
    days_int = max(1, int(days))
    expires_at = time.time() + (days_int * 86400)
    return set_guild_access(
        guild_id=guild_id,
        status="trial",
        guild_name=guild_name,
        trial_days=days_int,
        expires_at=expires_at,
        updated_by=updated_by or str(OWNER_USER_ID),
        note=f"Trial {days_int} hari aktif",
        expired_notified=0,
    )


def log_guild_join(
    guild_id: int,
    guild_name: str,
    member_count: int,
    owner_id: str,
    owner_name: str,
    inviter_id: str,
    inviter_name: str,
) -> int:
    now = time.time()
    db = get_db_immediate()
    try:
        cur = db.execute(
            """
            INSERT INTO guild_join_logs (guild_id, guild_name, member_count, owner_id, owner_name, inviter_id, inviter_name, joined_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(guild_id),
                guild_name,
                int(member_count),
                str(owner_id),
                owner_name,
                str(inviter_id),
                inviter_name,
                now,
            ),
        )
        return int(cur.lastrowid or 0)
    finally:
        db.close()


def get_recent_join_logs(limit: int = 10) -> list[dict]:
    db = get_db()
    try:
        rows = db.execute(
            """
            SELECT id, guild_id, guild_name, member_count, owner_id, owner_name, inviter_id, inviter_name, joined_at
            FROM guild_join_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    finally:
        db.close()
    return [
        {
            "id": r[0],
            "guild_id": r[1],
            "guild_name": r[2],
            "member_count": r[3],
            "owner_id": r[4],
            "owner_name": r[5],
            "inviter_id": r[6],
            "inviter_name": r[7],
            "joined_at": r[8],
        }
        for r in rows
    ]


def log_access_request(guild_id: int, guild_name: str, user_id: int, user_name: str, is_admin: bool) -> None:
    db = get_db_immediate()
    try:
        db.execute(
            """
            INSERT INTO guild_access_requests (guild_id, guild_name, user_id, user_name, is_admin, requested_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (str(guild_id), guild_name, str(user_id), user_name, 1 if is_admin else 0, time.time()),
        )
    finally:
        db.close()


def is_guild_access_locked(guild_id: Optional[int], bot: Optional[commands.Bot] = None) -> bool:
    """Return True jika server terkunci (dimatikan dev atau trial sudah habis)."""
    if guild_id is None:
        return False
    rec = get_guild_access_record(guild_id)
    st = rec["status"]
    if st == "locked":
        return True
    if st == "trial":
        exp = rec.get("expires_at")
        if exp is not None and time.time() >= float(exp):
            # Auto-lock seketika
            set_guild_access(
                guild_id=guild_id,
                status="locked",
                guild_name=rec.get("guild_name", ""),
                trial_days=rec.get("trial_days", 0),
                expires_at=exp,
                updated_by="system_auto_expire",
                note="Masa trial habis otomatis",
                expired_notified=rec.get("expired_notified", 0),
            )
            return True
    return False


# =========================================
# FORMATTING & EMBEDS
# =========================================

def _fmt_ts(ts: Optional[float]) -> str:
    if not ts:
        return "-"
    return f"<t:{int(ts)}:F> (<t:{int(ts)}:R>)"


def _status_badge(rec: dict) -> str:
    st = rec.get("status", "open")
    if st == "open":
        return "🟢 **AKTIF (Full Access)**"
    if st == "trial":
        exp = rec.get("expires_at")
        if exp and time.time() < float(exp):
            return f"🟡 **TRIAL AKTIF** ({rec.get('trial_days', 0)} hari • habis {_fmt_ts(exp)})"
        return "🔴 **TERKUNCI (Trial Habis)**"
    note = rec.get("note", "")
    if note:
        return f"🔴 **TERKUNCI** ({note})"
    return "🔴 **TERKUNCI**"


def make_locked_server_embed(guild_id: int) -> discord.Embed:
    rec = get_guild_access_record(guild_id)
    is_expired = rec.get("note", "").lower().startswith("masa trial habis")
    title = "⏰ Masa Trial Server Telah Berakhir" if is_expired else "🔒 Akses Bot Server Terkunci"
    desc = (
        "Masa uji coba (**trial**) bot di server ini telah habis sehingga semua fitur otomatis dikunci.\n\n"
        if is_expired
        else "Bot di server ini sedang berada dalam mode **Terkunci** (menunggu aktivasi dari Developer).\n\n"
    )
    desc += (
        "Tekan tombol **📩 Minta Akses** di bawah untuk mengirim permintaan langsung ke DM Developer "
        "agar akses trial atau penuh dapat diaktifkan."
    )
    em = discord.Embed(title=title, description=desc, color=discord.Color.red())
    em.add_field(name="🆔 ID Server", value=f"`{guild_id}`", inline=True)
    em.add_field(name="📌 Status", value="Terkunci", inline=True)
    em.set_footer(text="ΛΞTHERBØT • Sistem Kontrol Akses Server")
    return em


def make_request_access_view(guild_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="Minta Akses ke Developer",
            style=discord.ButtonStyle.primary,
            emoji="📩",
            custom_id=f"aetherbot_req_access:{int(guild_id)}",
        )
    )
    return view


def make_trial_control_embed(guild_id: int, bot: commands.Bot, header: str = "🎛️ Panel Kontrol Trial & Akses Server") -> discord.Embed:
    guild = bot.get_guild(int(guild_id))
    rec = get_guild_access_record(guild_id)
    gname = guild.name if guild else (rec.get("guild_name") or f"Server {guild_id}")
    members = guild.member_count if guild else "-"
    owner_txt = f"{guild.owner} (`{guild.owner_id}`)" if (guild and guild.owner) else (str(guild.owner_id) if guild and guild.owner_id else "-")

    color = (
        discord.Color.green()
        if rec["status"] == "open"
        else discord.Color.gold()
        if rec["status"] == "trial" and (rec.get("expires_at") or 0) > time.time()
        else discord.Color.red()
    )
    em = discord.Embed(
        title=header,
        description=f"Kelola izin akses & masa trial khusus Developer untuk server **{gname}**.",
        color=color,
    )
    em.add_field(name="🏠 Server", value=f"**{gname}**\nID: `{guild_id}`", inline=True)
    em.add_field(name="👥 Member", value=str(members), inline=True)
    em.add_field(name="👑 Owner Server", value=owner_txt, inline=False)
    em.add_field(name="📊 Status Akses", value=_status_badge(rec), inline=False)
    if rec.get("updated_at"):
        em.add_field(name="🕒 Terakhir Diubah", value=_fmt_ts(rec.get("updated_at")), inline=True)
    em.set_footer(text="ΛΞTHERBØT • Khusus Developer (OWNER_USER_ID) • Persisten setelah restart")
    return em


def make_trial_control_view(guild_id: int, bot: commands.Bot, page: int = 0) -> discord.ui.View:
    """View persisten khusus Developer dengan dropdown pilih server + tombol 1/3/7 hari + ON/OFF."""
    gid = int(guild_id)
    rec = get_guild_access_record(gid)
    is_active = rec["status"] == "open" or (
        rec["status"] == "trial" and (rec.get("expires_at") or 0) > time.time()
    )

    view = discord.ui.View(timeout=None)

    # Row 0: Dropdown pilih server (paginated 25 per halaman)
    guilds = sorted(list(bot.guilds), key=lambda g: (g.name or "").lower())
    per_page = 25
    total_pages = max(1, (len(guilds) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = guilds[page * per_page : (page + 1) * per_page]

    if chunk:
        options = []
        for g in chunk:
            r = get_guild_access_record(g.id)
            tag = "🟢" if r["status"] == "open" else ("🟡" if r["status"] == "trial" and (r.get("expires_at") or 0) > time.time() else "🔴")
            options.append(
                discord.SelectOption(
                    label=f"{g.name[:80]}",
                    value=str(g.id),
                    description=f"ID: {g.id} • {g.member_count or 0} member",
                    emoji=tag,
                    default=(g.id == gid),
                )
            )
        view.add_item(
            discord.ui.Select(
                placeholder=f"Pilih server ({page + 1}/{total_pages}) — total {len(guilds)} server",
                options=options,
                custom_id=f"aetherbot_trial:select:{page}",
                row=0,
            )
        )

    # Row 1: Trial 1 / 3 / 7 Hari
    view.add_item(
        discord.ui.Button(
            label="Trial 1 Hari",
            style=discord.ButtonStyle.primary,
            emoji="⏱️",
            custom_id=f"aetherbot_trial:set1:{gid}:{page}",
            row=1,
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Trial 3 Hari",
            style=discord.ButtonStyle.primary,
            emoji="📅",
            custom_id=f"aetherbot_trial:set3:{gid}:{page}",
            row=1,
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Trial 7 Hari",
            style=discord.ButtonStyle.primary,
            emoji="🗓️",
            custom_id=f"aetherbot_trial:set7:{gid}:{page}",
            row=1,
        )
    )

    # Row 2: ON/OFF toggle, Full Access, Kunci Sekarang
    view.add_item(
        discord.ui.Button(
            label="Matikan (OFF)" if is_active else "Aktifkan (ON)",
            style=discord.ButtonStyle.danger if is_active else discord.ButtonStyle.success,
            emoji="⛔" if is_active else "✅",
            custom_id=f"aetherbot_trial:toggle:{gid}:{page}",
            row=2,
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Full Access",
            style=discord.ButtonStyle.success,
            emoji="🔓",
            custom_id=f"aetherbot_trial:open:{gid}:{page}",
            row=2,
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Kunci Server",
            style=discord.ButtonStyle.danger,
            emoji="🔒",
            custom_id=f"aetherbot_trial:lock:{gid}:{page}",
            row=2,
        )
    )

    # Row 3: Laporan Join, Refresh, Pagination (jika >1 halaman)
    view.add_item(
        discord.ui.Button(
            label="Laporan Join",
            style=discord.ButtonStyle.secondary,
            emoji="📋",
            custom_id=f"aetherbot_trial:logs:{gid}:{page}",
            row=3,
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Refresh",
            style=discord.ButtonStyle.secondary,
            emoji="🔄",
            custom_id=f"aetherbot_trial:refresh:{gid}:{page}",
            row=3,
        )
    )
    if total_pages > 1:
        view.add_item(
            discord.ui.Button(
                label="◀️ Prev",
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_trial:page:{gid}:{max(0, page - 1)}",
                disabled=(page <= 0),
                row=3,
            )
        )
        view.add_item(
            discord.ui.Button(
                label="Next ▶️",
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_trial:page:{gid}:{min(total_pages - 1, page + 1)}",
                disabled=(page >= total_pages - 1),
                row=3,
            )
        )
    return view


def make_join_logs_embed(limit: int = 10) -> discord.Embed:
    logs = get_recent_join_logs(limit)
    em = discord.Embed(
        title="📋 Laporan Bot Masuk Server Terbaru",
        color=discord.Color.blurple(),
    )
    if not logs:
        em.description = "Belum ada catatan server masuk."
        return em
    lines = []
    for row in logs:
        inv_txt = f"{row['inviter_name']} (`{row['inviter_id']}`)" if row["inviter_id"] else "Tidak terdeteksi"
        lines.append(
            f"**#{row['id']} • {row['guild_name']}** (`{row['guild_id']}`)\n"
            f"↳ Pengundang: {inv_txt} • Member: `{row['member_count']}`\n"
            f"↳ Waktu: <t:{int(row['joined_at'])}:f> (<t:{int(row['joined_at'])}:R>)"
        )
    desc = "\n\n".join(lines)
    if len(desc) > 4000:
        desc = desc[:3990] + "…"
    em.description = desc
    em.set_footer(text=f"Menampilkan {len(logs)} laporan terakhir")
    return em


async def _get_owner_user(bot: commands.Bot) -> Optional[discord.User]:
    oid = int(OWNER_USER_ID)
    owner = bot.get_user(oid)
    if owner is None:
        try:
            owner = await bot.fetch_user(oid)
        except Exception:
            return None
    return owner


async def send_dev_guild_join_report(bot: commands.Bot, guild: discord.Guild) -> None:
    """Ambil pengundang via audit log, catat ke DB, kunci default server baru, lalu DM developer."""
    inviter_id = ""
    inviter_name = "Tidak terdeteksi (izin audit log tidak aktif)"

    try:
        me = guild.me
        if me and me.guild_permissions.view_audit_log:
            async for entry in guild.audit_logs(limit=10, action=discord.AuditLogAction.bot_add):
                if entry.target and entry.target.id == (bot.user.id if bot.user else 0):
                    inviter_id = str(entry.user.id)
                    inviter_name = f"{entry.user} ({entry.user.name})"
                    break
    except Exception as exc:
        logger.debug("Audit log lookup failed on guild %s: %s", guild.id, exc)

    owner_id = str(guild.owner_id or "")
    owner_name = str(guild.owner) if guild.owner else "Tidak diketahui"
    if not inviter_id and owner_id:
        inviter_id = owner_id
        inviter_name = f"{owner_name} (fallback Owner Server)"

    log_id = log_guild_join(
        guild_id=guild.id,
        guild_name=guild.name,
        member_count=int(guild.member_count or 0),
        owner_id=owner_id,
        owner_name=owner_name,
        inviter_id=inviter_id,
        inviter_name=inviter_name,
    )

    # Server baru default terkunci sampai Developer mengaktifkan Trial 1/3/7 Hari atau Full Access di DM
    set_guild_access(
        guild_id=guild.id,
        status="locked",
        guild_name=guild.name,
        trial_days=0,
        expires_at=None,
        updated_by="system_on_join",
        note="Menunggu aktivasi trial / akses dari Developer",
        expired_notified=0,
    )

    owner = await _get_owner_user(bot)
    if owner is None:
        return

    em = discord.Embed(
        title=f"🚨 Bot Masuk Server Baru (#{log_id})",
        description=(
            f"ΛΞTHERBØT baru saja ditambahkan ke **{guild.name}**.\n"
            f"Status default: **🔴 TERKUNCI** (pilih Trial 1/3/7 hari atau Full Access di bawah)."
        ),
        color=discord.Color.blue(),
    )
    em.add_field(name="🏠 Nama Server", value=f"**{guild.name}**", inline=True)
    em.add_field(name="🆔 ID Server", value=f"`{guild.id}`", inline=True)
    em.add_field(name="👥 Jumlah Member", value=f"`{guild.member_count or 0}`", inline=True)
    em.add_field(name="👤 Pengundang Bot", value=f"{inviter_name}\nID: `{inviter_id or '-'}`", inline=False)
    em.add_field(name="👑 Owner Server", value=f"{owner_name}\nID: `{owner_id or '-'}`", inline=False)
    em.add_field(name="🕒 Waktu Masuk", value=_fmt_ts(time.time()), inline=False)
    em.set_footer(text=f"Laporan tersimpan di DB (Log #{log_id}) • Gunakan tombol di bawah untuk kontrol")
    if guild.icon:
        em.set_thumbnail(url=guild.icon.url)

    try:
        await owner.send(embed=em, view=make_trial_control_view(guild.id, bot, page=0))
    except TRANSIENT_NET_ERRORS + (discord.Forbidden,):
        logger.warning("Gagal mengirim DM laporan guild join ke developer.")


async def handle_locked_prefix_attempt(message: discord.Message, bot: commands.Bot) -> None:
    """Kirim embed terkunci + tombol Minta Akses (rate-limited)."""
    now = time.monotonic()
    key = (message.channel.id, message.author.id)
    if now - _LOCKED_WARN_COOLDOWN.get(key, 0.0) < 4.0:
        return
    _LOCKED_WARN_COOLDOWN[key] = now
    try:
        await message.channel.send(
            embed=make_locked_server_embed(message.guild.id),
            view=make_request_access_view(message.guild.id),
        )
    except TRANSIENT_NET_ERRORS + (discord.Forbidden,):
        pass


# =========================================
# PERSISTENT INTERACTION LISTENER & LOOP
# =========================================

def setup_trial_access(bot: commands.Bot) -> None:
    init_trial_access_db()

    @tasks.loop(seconds=30)
    async def _trial_expiry_watcher():
        now = time.time()
        expired_items = []
        for gid, rec in list(_ACCESS_CACHE.items()):
            if rec.get("status") == "trial" and rec.get("expires_at") is not None:
                if now >= float(rec["expires_at"]) and not rec.get("expired_notified"):
                    expired_items.append((gid, rec))
        for gid, rec in expired_items:
            guild = bot.get_guild(gid)
            gname = guild.name if guild else (rec.get("guild_name") or f"Server {gid}")
            set_guild_access(
                guild_id=gid,
                status="locked",
                guild_name=gname,
                trial_days=rec.get("trial_days", 0),
                expires_at=rec.get("expires_at"),
                updated_by="system_auto_expire",
                note="Masa trial habis otomatis",
                expired_notified=1,
            )
            owner = await _get_owner_user(bot)
            if owner:
                em = discord.Embed(
                    title="⏰ Trial Server Habis — Otomatis Terkunci",
                    description=(
                        f"Masa trial **{rec.get('trial_days', 0)} hari** untuk server **{gname}** (`{gid}`) "
                        f"telah berakhir.\nSemua fitur bot di server tersebut **otomatis dikunci**."
                    ),
                    color=discord.Color.red(),
                )
                em.add_field(name="🕒 Berakhir Pada", value=_fmt_ts(rec.get("expires_at")), inline=False)
                em.set_footer(text="Pilih tombol di bawah untuk memperpanjang trial atau membuka penuh.")
                try:
                    await owner.send(embed=em, view=make_trial_control_view(gid, bot, page=0))
                except Exception:
                    pass

    @_trial_expiry_watcher.before_loop
    async def _before_watcher():
        await bot.wait_until_ready()

    if not getattr(bot, "_trial_access_configured", False):
        bot._trial_access_configured = True

        @bot.listen("on_ready")
        async def _start_trial_watcher():
            if not _trial_expiry_watcher.is_running():
                _trial_expiry_watcher.start()

        @bot.listen("on_interaction")
        async def _trial_interaction_listener(interaction: discord.Interaction):
            if interaction.type != discord.InteractionType.component:
                return
            cid = (interaction.data or {}).get("custom_id", "")
            if not cid:
                return

            # 1) Tombol "Minta Akses" dari user/admin di server yang terkunci
            if cid.startswith("aetherbot_req_access:"):
                try:
                    gid = int(cid.split(":", 1)[1])
                except (ValueError, IndexError):
                    return
                now_m = time.monotonic()
                cd_key = (gid, interaction.user.id)
                rem = _REQUEST_COOLDOWN_SEC - (now_m - _REQUEST_ACCESS_COOLDOWN.get(cd_key, 0.0))
                if rem > 0 and interaction.user.id != int(OWNER_USER_ID):
                    mins = int(rem // 60)
                    secs = int(rem % 60)
                    await interaction.response.send_message(
                        f"⏳ Kamu baru saja mengirim permintaan akses. Tunggu **{mins}m {secs}s** lagi ya.",
                        ephemeral=True,
                    )
                    return
                _REQUEST_ACCESS_COOLDOWN[cd_key] = now_m

                guild = bot.get_guild(gid)
                gname = guild.name if guild else f"Server {gid}"
                is_admin = bool(
                    isinstance(interaction.user, discord.Member)
                    and (interaction.user.guild_permissions.administrator or interaction.user.id == (guild.owner_id if guild else 0))
                )
                log_access_request(gid, gname, interaction.user.id, str(interaction.user), is_admin)

                owner = await _get_owner_user(bot)
                if owner:
                    role_label = "👑 Admin / Owner Server" if is_admin else "👤 Member Server"
                    em = discord.Embed(
                        title="📩 Permintaan Akses Bot Masuk!",
                        description=f"Ada permintaan aktivasi / perpanjangan akses dari server **{gname}**.",
                        color=discord.Color.gold(),
                    )
                    em.add_field(name="🏠 Server", value=f"**{gname}**\nID: `{gid}`", inline=True)
                    em.add_field(name="🙋 Pemohon", value=f"{interaction.user} (`{interaction.user.id}`)\n{role_label}", inline=True)
                    em.add_field(name="📊 Status Saat Ini", value=_status_badge(get_guild_access_record(gid)), inline=False)
                    em.add_field(name="🕒 Waktu", value=_fmt_ts(time.time()), inline=False)
                    em.set_footer(text="Pilih tombol di bawah untuk mengaktifkan trial / akses langsung.")
                    try:
                        await owner.send(embed=em, view=make_trial_control_view(gid, bot, page=0))
                    except Exception:
                        pass

                await interaction.response.send_message(
                    "✅ Permintaan akses sudah dikirim langsung ke **DM Developer**. Tunggu konfirmasi ya!",
                    ephemeral=True,
                )
                return

            # 2) Kontrol Trial Khusus Developer (hanya OWNER_USER_ID)
            if not cid.startswith("aetherbot_trial:"):
                return
            if interaction.user.id != int(OWNER_USER_ID):
                await interaction.response.send_message(
                    "⛔ Khusus **Developer** (`OWNER_USER_ID`).",
                    ephemeral=True,
                )
                return

            parts = cid.split(":")
            action = parts[1] if len(parts) > 1 else ""

            if action == "select":
                page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
                values = (interaction.data or {}).get("values") or []
                if not values:
                    return
                gid = int(values[0])
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot),
                    view=make_trial_control_view(gid, bot, page=page),
                )
                return

            gid = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            guild = bot.get_guild(gid)
            gname = guild.name if guild else ""

            if action == "page":
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "set1":
                start_guild_trial(gid, 1, guild_name=gname)
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header="⏱️ Trial 1 Hari Diaktifkan"),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "set3":
                start_guild_trial(gid, 3, guild_name=gname)
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header="📅 Trial 3 Hari Diaktifkan"),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "set7":
                start_guild_trial(gid, 7, guild_name=gname)
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header="🗓️ Trial 7 Hari Diaktifkan"),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "open":
                set_guild_access(gid, "open", guild_name=gname, trial_days=0, expires_at=None, note="Full Access (permanen)")
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header="🔓 Full Access Permanen Diaktifkan"),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "lock":
                set_guild_access(gid, "locked", guild_name=gname, trial_days=0, expires_at=None, note="Dimatikan Developer")
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header="🔒 Akses Server Dikunci"),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "toggle":
                rec = get_guild_access_record(gid)
                currently_on = rec["status"] == "open" or (
                    rec["status"] == "trial" and (rec.get("expires_at") or 0) > time.time()
                )
                if currently_on:
                    set_guild_access(gid, "locked", guild_name=gname, trial_days=0, expires_at=None, note="Dimatikan (OFF) Developer")
                    hdr = "⛔ Akses Server Dimatikan (OFF)"
                else:
                    set_guild_access(gid, "open", guild_name=gname, trial_days=0, expires_at=None, note="Diaktifkan (ON) Developer")
                    hdr = "✅ Akses Server Diaktifkan (ON)"
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot, header=hdr),
                    view=make_trial_control_view(gid, bot, page=page),
                )
            elif action == "logs":
                await interaction.response.send_message(
                    embed=make_join_logs_embed(10),
                    ephemeral=True,
                )
            elif action == "refresh":
                await interaction.response.edit_message(
                    embed=make_trial_control_embed(gid, bot),
                    view=make_trial_control_view(gid, bot, page=page),
                )

        # Command khusus Developer: !trialpanel / !servertrial / !trial / !akses
        @bot.command(name="trialpanel", aliases=["servertrial", "trial", "akses", "joinlogs"], hidden=True)
        @is_developer()
        async def trial_panel_cmd(ctx: commands.Context, guild_id: Optional[int] = None):
            """Panel kontrol Trial & Akses Server khusus Developer (dikirim ke DM)."""
            target_gid = guild_id
            if target_gid is None:
                if ctx.guild is not None:
                    target_gid = ctx.guild.id
                elif bot.guilds:
                    target_gid = bot.guilds[0].id
                else:
                    return await ctx.send("Bot belum berada di server mana pun.")

            em = make_trial_control_embed(target_gid, bot)
            view = make_trial_control_view(target_gid, bot, page=0)

            if ctx.invoked_with.lower() == "joinlogs":
                em = make_join_logs_embed(10)

            if isinstance(ctx.channel, discord.DMChannel):
                await ctx.send(embed=em, view=view)
            else:
                owner = await _get_owner_user(bot)
                if owner is None:
                    return await ctx.send("Tidak bisa mengirim DM ke Developer.")
                try:
                    await owner.send(embed=em, view=view)
                    try:
                        await ctx.message.add_reaction("📨")
                    except Exception:
                        pass
                except discord.Forbidden:
                    await ctx.send("DM Developer tertutup. Buka DM terlebih dahulu.")
