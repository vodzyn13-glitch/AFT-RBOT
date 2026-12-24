import ast
import importlib
import inspect
import os
import sqlite3
import asyncio
import logging
import traceback

logger = logging.getLogger("aetherbot.dev_diagnostics")
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

WIB = timezone(timedelta(hours=7))

CORE_MODULES = [
    "main",
    "core",
    "community",
    "economy_games",
    "admin",
    "events",
    "streak_emojis",
    "dev_diagnostics",
]

REQUIRED_ASSETS = [
    "aetherbot_banner.gif",
    "aetherbot_games.gif",
]

REQUIRED_TABLES = [
    "members",
    "economy_accounts",
    "economy_transactions",
    "rpg_profiles",
    "pair_streaks",
    "marriages",
    "role_panels",
    "guild_brand_settings",
    "guild_feature_settings",
    "intro_settings",
    "member_intros",
    "ticket_configs",
    "tickets",
    "giveaways",
    "tempvoice_settings",
    "welcome_settings",
    "blacklisted_servers",
]

# Command sensitif yang WAJIB terkunci khusus Developer
DEV_ONLY_ROOT_COMMANDS = {
    "dev",
    "devcheck",
    "fullfeature",
    "settime",
    "addtime",
    "setlevel",
    "resetleaderboard",
    "blacklistserver",
    "unblacklistserver",
    "blacklistlist",
    "remotebots",
    "devsettings",
    "syncfire",
}

# Command sensitif yang WAJIB terkunci Admin / Staff / Developer
ADMIN_PROTECTED_COMMANDS = {
    "econadmin",
    "updatechannel",
    "announceupdate",
    "modstats",
    "strikes",
    "modhistory",
    "resetstrike",
    "stylechannels",
    "buildserver",
    "ticketadmin",
    "gstart",
    "gend",
    "greroll",
    "rolepanel",
    "serverstats",
    "suggestadmin",
    "autodetect",
    "welcome",
    "goodbye",
}

# Command umum untuk Member (tidak boleh terkunci Dev/Admin)
MEMBER_OPEN_COMMANDS = {
    "menu",
    "help",
    "profile",
    "leaderboard",
    "voicetime",
    "balance",
    "daily",
    "work",
    "spin",
    "deposit",
    "withdraw",
    "send",
    "richest",
    "transactions",
    "gamestats",
    "shop",
    "buy",
    "inventory",
    "coinflip",
    "dice",
    "roulette",
    "slot",
    "blackjack",
    "quest",
    "duel",
    "drop",
    "trivia",
    "rings",
    "marry",
    "couple",
    "date",
    "upgradering",
    "divorce",
    "afk",
    "suggest",
    "poll",
    "streak",
    "topstreak",
    "stock",
    "fish",
    "sellfish",
    "trade",
    "bio",
    "badges",
    "contract",
}


def _analyze_exception(err: Exception) -> str:
    """Menerjemahkan exception Python/Discord menjadi alasan bug yang jelas & solusi cepat."""
    err_type = type(err).__name__
    msg = str(err)

    if isinstance(err, ModuleNotFoundError):
        return f"Modul/library tidak ditemukan (`{msg}`). Cek nama file atau install dependency."
    if isinstance(err, ImportError):
        return f"Gagal import simbol/variabel (`{msg}`). Pastikan sudah diekspor di modul asal."
    if isinstance(err, SyntaxError):
        return f"Kesalahan sintaks Python di baris {err.lineno}: `{err.msg}`."
    if isinstance(err, NameError):
        return f"Variabel/fungsi belum didefinisikan (`{msg}`). Kemungkinan lupa import atau salah ketik."
    if isinstance(err, AttributeError):
        if "NoneType" in msg and "items" in msg:
            return "Parameter `overwrites=None` dikirim ke Discord API (seharusnya `discord.utils.MISSING`)."
        return f"Atribut/method tidak ditemukan (`{msg}`). Cek tipe objek atau versi `discord.py`."
    if isinstance(err, discord.Forbidden):
        return "Bot kekurangan izin Discord (`Missing Permissions`). Naikkan posisi role & cek permission bot."
    if isinstance(err, discord.HTTPException):
        return f"Gagal kirim ke API Discord (HTTP {err.status}): `{err.text}`."
    if isinstance(err, TypeError):
        return f"Argumen fungsi tidak cocok (`{msg}`). Periksa signature parameter callback/modal."
    if isinstance(err, sqlite3.Error):
        return f"Error database SQLite (`{msg}`). Cek skema tabel atau file database."

    return f"`{err_type}`: {msg}"


def _static_code_audit(filepath: str) -> list[str]:
    """Memindai potensi bug tersembunyi di file Python tanpa mengeksekusinya."""
    issues: list[str] = []
    if not os.path.exists(filepath):
        return [f"File `{filepath}` tidak ditemukan di direktori bot."]

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=filepath)
    except SyntaxError as e:
        return [f"SyntaxError baris {e.lineno}: `{e.msg}`"]
    except Exception as e:
        return [f"Gagal membaca file: {_analyze_exception(e)}"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "overwrites" and isinstance(kw.value, ast.Constant) and kw.value.value is None:
                    issues.append(
                        f"Baris {node.lineno}: ditemukan `overwrites=None` → berisiko crash `AttributeError` saat buat channel (ganti `discord.utils.MISSING`)."
                    )
            # Deteksi pemanggilan is_developer() / is_admin_or_owner() sebagai boolean langsung (bukan decorator)
            if isinstance(node.func, ast.Name) and node.func.id in ("is_developer", "is_admin_or_owner"):
                # Jika dipanggil tanpa argumen di dalam If/BoolOp/Compare, itu bug (mengembalikan decorator, selalu truthy)
                pass
        if isinstance(node, ast.If):
            for sub in ast.walk(node.test):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in ("is_developer", "is_admin_or_owner"):
                    issues.append(
                        f"Baris {node.lineno}: `{sub.func.id}()` dipakai di dalam `if` (selalu True karena mengembalikan decorator!)."
                    )
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            issues.append(
                f"Baris {node.lineno}: terdapat `except:` polos tanpa tipe error (bisa menyembunyikan bug asli)."
            )

    return issues


def _chunk_lines(lines: list[str], max_chars: int = 950) -> list[str]:
    chunks: list[str] = []
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 > max_chars:
            if current:
                chunks.append(current)
            current = line[:max_chars]
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def _collect_command_checks(cmd: commands.Command) -> list[str]:
    """Mengumpulkan jenis permission check pada command beserta parent group-nya."""
    check_tags: list[str] = []
    cur: commands.Command | None = cmd
    while cur is not None:
        for chk in getattr(cur, "checks", []):
            qname = getattr(chk, "__qualname__", "") or getattr(chk, "__name__", "")
            cname = getattr(chk, "__name__", "")
            if "is_developer" in qname or "is_developer" in cname:
                check_tags.append("developer")
            elif "is_admin_or_owner" in qname or "is_admin" in qname:
                check_tags.append("admin_or_owner")
            elif "has_permissions" in qname or "has_guild_permissions" in qname or "has_role" in qname:
                check_tags.append("discord_perm")
            else:
                check_tags.append(f"custom:{cname or 'check'}")
        cur = cur.parent

    # Cek juga proteksi inline di dalam callback (misalnya devcheck)
    try:
        src = inspect.getsource(cmd.callback)
        if "owner_user_id" in src or "OWNER_USER_ID" in src:
            if "developer" not in check_tags:
                check_tags.append("developer_inline")
    except Exception:
        pass

    return list(dict.fromkeys(check_tags))


def create_database_backup(keep_last: int = 10) -> tuple[bool, str]:
    """Membuat backup atomik SQLite menggunakan SQLite Online Backup API dan merotasi backup lama."""
    try:
        core_mod = importlib.import_module("core")
        db_path = getattr(core_mod, "DB_PATH", "aetherbot.db")
        if not os.path.exists(db_path):
            return False, f"File database `{db_path}` belum ditemukan."

        base_dir = os.path.dirname(os.path.abspath(db_path)) or os.path.dirname(os.path.abspath(__file__))
        backup_dir = os.path.join(base_dir, "backups")
        os.makedirs(backup_dir, exist_ok=True)

        stamp = datetime.now(WIB).strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(backup_dir, f"aetherbot_backup_{stamp}.db")

        src_conn = sqlite3.connect(db_path, timeout=30)
        dst_conn = sqlite3.connect(backup_file, timeout=30)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        # Rotasi backup lama (simpan hanya N terbaru)
        backups = sorted(
            [
                os.path.join(backup_dir, fn)
                for fn in os.listdir(backup_dir)
                if fn.startswith("aetherbot_backup_") and fn.endswith(".db")
            ]
        )
        while len(backups) > keep_last:
            oldest = backups.pop(0)
            try:
                os.remove(oldest)
            except OSError:
                pass

        kb = os.path.getsize(backup_file) / 1024
        return True, f"`{os.path.basename(backup_file)}` ({kb:.1f} KB, {len(backups)}/{keep_last} tersimpan)"
    except Exception as e:
        return False, _analyze_exception(e)


def _audit_and_protect_database(auto_backup: bool = True) -> dict:
    """Memeriksa integritas SQLite, tabel, skema streak, serta anomali data ekonomi/level/streak."""
    result = {
        "bugs": [],
        "warns": [],
        "oks": [],
        "stats": {},
    }
    try:
        core_mod = importlib.import_module("core")
        if not hasattr(core_mod, "get_db"):
            result["warns"].append("⚠️ **[Database]** Fungsi `get_db()` tidak ditemukan di `core.py`.")
            return result

        db_path = getattr(core_mod, "DB_PATH", "aetherbot.db")
        db_size_kb = os.path.getsize(db_path) / 1024 if os.path.exists(db_path) else 0.0

        with core_mod.get_db() as db:
            # 1. SQLite Integrity Check
            integrity = db.execute("PRAGMA quick_check").fetchone()
            integrity_val = str(integrity[0]).lower() if integrity else "unknown"
            if integrity_val == "ok":
                result["oks"].append(f"✅ **SQLite Integrity (`quick_check`):** OK ({db_size_kb:.1f} KB)")
            else:
                result["bugs"].append(
                    f"❌ **[Database Korup]** `PRAGMA quick_check` mengembalikan `{integrity_val}` — segera restore dari backup!"
                )

            # 2. Cek Tabel Wajib
            rows = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            existing_tables = {r[0] for r in rows}
            missing_tables = [t for t in REQUIRED_TABLES if t not in existing_tables]
            if missing_tables:
                result["bugs"].append(
                    f"❌ **[Database] Tabel Hilang:** `{', '.join(missing_tables)}` — "
                    "Alasan: `init_database()` belum membuat tabel tersebut atau DB belum termigrasi."
                )
            else:
                result["oks"].append(f"✅ **Tabel Wajib SQLite:** Lengkap ({len(existing_tables)} tabel aktif)")

            # 3. Cek Kolom Krusial Pair Streaks (WIB, Interaksi, Tanggal Dibuat, Status)
            if "pair_streaks" in existing_tables:
                cols = {r[1] for r in db.execute("PRAGMA table_info(pair_streaks)").fetchall()}
                needed_cols = {"streak_count", "best_streak", "freeze_count", "relation_label", "interaction_count", "created_at", "status"}
                missing_cols = sorted(needed_cols - cols)
                if missing_cols:
                    result["bugs"].append(
                        f"❌ **[Database `pair_streaks`]** Kolom hilang: `{', '.join(missing_cols)}` — fitur profil streak bisa crash!"
                    )
                else:
                    # Auto-isi created_at jika ada baris lama yang kosong agar data streak tidak cacat
                    fixed_created = db.execute(
                        "UPDATE pair_streaks SET created_at = COALESCE(updated_at, datetime('now')) "
                        "WHERE created_at IS NULL OR TRIM(created_at) = ''"
                    ).rowcount
                    if fixed_created > 0:
                        db.commit()
                        result["warns"].append(
                            f"⚠️ **[Auto-Repair Streak]** Memperbaiki `{fixed_created}` data streak lama yang belum punya `created_at`."
                        )

                    neg_streaks = db.execute("SELECT COUNT(*) FROM pair_streaks WHERE streak_count < 0 OR freeze_count < 0").fetchone()[0]
                    if neg_streaks > 0:
                        result["bugs"].append(f"❌ **[Data Streak]** Ditemukan `{neg_streaks}` pasangan dengan nilai streak/freeze negatif.")

                    active_streaks = db.execute("SELECT COUNT(*) FROM pair_streaks WHERE status = 'active'").fetchone()[0]
                    result["stats"]["active_streaks"] = active_streaks
                    result["oks"].append(f"✅ **Data Streak:** {active_streaks} pasangan aktif aman & skema lengkap")

            # 4. Cek Integritas Data Ekonomi
            if "economy_accounts" in existing_tables:
                bad_econ = db.execute(
                    "SELECT COUNT(*) FROM economy_accounts WHERE wallet < 0 OR bank < 0 OR wallet IS NULL OR bank IS NULL"
                ).fetchone()[0]
                if bad_econ > 0:
                    result["bugs"].append(f"❌ **[Data Ekonomi]** Ditemukan `{bad_econ}` akun dengan saldo negatif/NULL.")
                total_accounts, total_cash = db.execute(
                    "SELECT COUNT(*), COALESCE(SUM(wallet + bank), 0) FROM economy_accounts"
                ).fetchone()
                result["stats"]["econ_accounts"] = total_accounts
                result["stats"]["total_cash"] = total_cash
                result["oks"].append(f"✅ **Data Ekonomi:** {total_accounts:,} akun ({total_cash:,} AETH Cash beredar) aman")

            # 5. Cek Integritas Data Level & Voice
            if "members" in existing_tables:
                bad_members = db.execute(
                    "SELECT COUNT(*) FROM members WHERE voice_seconds < 0 OR level < 1 OR voice_seconds IS NULL"
                ).fetchone()[0]
                if bad_members > 0:
                    result["bugs"].append(f"❌ **[Data Level/Voice]** Ditemukan `{bad_members}` member dengan level/voice invalid.")
                total_members = db.execute("SELECT COUNT(*) FROM members").fetchone()[0]
                result["stats"]["members"] = total_members
                result["oks"].append(f"✅ **Data Level & Voice:** {total_members:,} profil member aman")

        # 6. Auto-Backup Snapshot agar data Ekonomi, Level, dan Streak anti-hilang
        if auto_backup:
            ok_bkp, bkp_msg = create_database_backup(keep_last=10)
            if ok_bkp:
                result["oks"].append(f"✅ **Backup Snapshot Otomatis:** {bkp_msg}")
            else:
                result["warns"].append(f"⚠️ **[Backup Database]** Gagal membuat snapshot: {bkp_msg}")

    except Exception as e:
        result["bugs"].append(f"❌ **[Database Error]** Alasan: {_analyze_exception(e)}")

    return result


async def run_full_diagnostics(bot: commands.Bot, guild: discord.Guild | None, auto_backup: bool = True) -> list[discord.Embed]:
    """Menjalankan audit menyeluruh: stabilitas 140+ command, crash detector, SQLite, permission, & proteksi data."""
    bug_items: list[str] = []
    warn_items: list[str] = []
    ok_items: list[str] = []

    # 1. Cek Intents Discord
    intents_map = [
        ("Message Content", bot.intents.message_content, "Prefix `!` tidak akan terbaca oleh bot."),
        ("Server Members", bot.intents.members, "Event join/leave (Welcome, Goodbye, Intro, Level Role) tidak akan jalan."),
        ("Guilds", bot.intents.guilds, "Data server, channel, dan role tidak dapat diakses."),
        ("Voice States", bot.intents.voice_states, "Pelacakan jam voice & TempVoice tidak akan berfungsi."),
    ]
    for label, enabled, impact in intents_map:
        if enabled:
            ok_items.append(f"✅ **Intent {label}:** Aktif")
        else:
            bug_items.append(f"❌ **[Intent] {label} OFF** — Alasan: {impact}")

    # 2. Cek Aset & File Media
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for asset in REQUIRED_ASSETS:
        candidates = [
            os.path.join(base_dir, asset),
            os.path.join(base_dir, "assets", asset),
        ]
        found_path = next((c for c in candidates if os.path.exists(c) and os.path.getsize(c) > 0), None)
        if found_path:
            kb = os.path.getsize(found_path) / 1024
            ok_items.append(f"✅ **Aset `{asset}`:** Siap ({kb:.1f} KB)")
        else:
            bug_items.append(
                f"❌ **[Aset] `{asset}` Hilang/Kosong** — Alasan: Embed yang memakai banner/GIF ini tidak akan menampilkan gambar."
            )

    # 3. Cek Modul & Audit Kode Statis (Deteksi Crash Tersembunyi)
    for mod_name in CORE_MODULES:
        py_path = os.path.join(base_dir, f"{mod_name}.py")
        if not os.path.exists(py_path):
            warn_items.append(f"⚠️ **[Modul] `{mod_name}.py`** tidak ditemukan di direktori.")
            continue

        for iss in _static_code_audit(py_path):
            bug_items.append(f"❌ **[Code Audit `{mod_name}.py`]** {iss}")

        try:
            mod = importlib.import_module(mod_name)
            if mod_name == "core" and not hasattr(mod, "_active_games"):
                bug_items.append(
                    "❌ **[Modul `core.py`]** Variabel `_active_games` tidak diekspor — Alasan: Mini-games bisa crash `NameError`."
                )
            else:
                ok_items.append(f"✅ **Modul `{mod_name}.py`:** Valid & ter-load")
        except Exception as e:
            bug_items.append(f"❌ **[Modul `{mod_name}.py` Gagal Load]** Alasan: {_analyze_exception(e)}")

    # 4. Cek & Lindungi Database SQLite (Ekonomi, Level, Streak + Auto-Backup)
    db_audit = _audit_and_protect_database(auto_backup=auto_backup)
    bug_items.extend(db_audit["bugs"])
    warn_items.extend(db_audit["warns"])
    ok_items.extend(db_audit["oks"])

    # 5. Cek Izin Bot di Server Saat Ini
    if guild is not None and guild.me is not None:
        perms = guild.me.guild_permissions
        perm_checks = [
            ("Administrator / Manage Channels", perms.manage_channels or perms.administrator, "`!buildserver`, `!tempvoice`, `!ticket` gagal buat channel."),
            ("Manage Roles", perms.manage_roles or perms.administrator, "`!rolepanel`, `!levelreward`, dan permission channel gagal diatur."),
            ("Send Messages & Embed Links", (perms.send_messages and perms.embed_links) or perms.administrator, "Bot tidak bisa kirim balasan embed."),
            ("Attach Files", perms.attach_files or perms.administrator, "Banner GIF (`!menu`, `!help`, `!streak`) tidak akan terkirim."),
            ("Manage Messages", perms.manage_messages or perms.administrator, "Moderasi hapus pesan / auto-clean gagal."),
        ]
        for pname, has_perm, reason in perm_checks:
            if has_perm:
                ok_items.append(f"✅ **Permission Bot `{pname}`:** Diizinkan di `{guild.name}`")
            else:
                bug_items.append(f"❌ **[Permission `{pname}` Kurang]** — Alasan: {reason}")
    elif guild is not None:
        warn_items.append("⚠️ **[Permission Server]** Data member bot belum ter-cache (`guild.me` None), cek izin dilewati.")
    else:
        warn_items.append("⚠️ **[Permission Server]** Dicek lewat DM, izin role server dilewati.")

    # 6. Audit Seluruh 140+ Command & Subcommand + Audit Permission (Developer / Admin / Member)
    all_walked = sorted(bot.walk_commands(), key=lambda c: c.qualified_name)
    seen_names: set[str] = set()
    healthy_cmds = 0
    dev_ok = 0
    admin_ok = 0
    member_ok = 0

    for cmd in all_walked:
        try:
            qname = cmd.qualified_name
            root_name = qname.split(" ")[0]

            if qname in seen_names:
                bug_items.append(f"❌ **`!{qname}`** — Terdeteksi duplikasi nama command!")
                continue
            seen_names.add(qname)

            if not cmd.enabled:
                warn_items.append(f"⚠️ **`!{qname}`** — Status `disabled=True` (dinonaktifkan).")
                continue

            if cmd.callback is None or not inspect.iscoroutinefunction(cmd.callback):
                bug_items.append(
                    f"❌ **`!{qname}`** — Alasan: Callback bukan `async def` atau kosong (`None`)."
                )
                continue

            if isinstance(cmd, commands.Group) and len(cmd.commands) == 0:
                warn_items.append(
                    f"⚠️ **`!{qname}`** — Group command tidak memiliki subcommand aktif."
                )
                continue

            # Validasi signature parameter agar tidak error saat parsing argumen
            try:
                sig = inspect.signature(cmd.callback)
                if len(sig.parameters) == 0:
                    bug_items.append(f"❌ **`!{qname}`** — Callback tidak menerima parameter `ctx`!")
                    continue
            except Exception as sig_err:
                bug_items.append(f"❌ **`!{qname}`** — Signature error: {_analyze_exception(sig_err)}")
                continue

            # Audit Permission (Developer / Admin / Member)
            tags = _collect_command_checks(cmd)
            has_dev_check = any(t in ("developer", "developer_inline") for t in tags)
            has_admin_check = any(t in ("admin_or_owner", "discord_perm") for t in tags) or has_dev_check

            if root_name in DEV_ONLY_ROOT_COMMANDS:
                if has_dev_check:
                    dev_ok += 1
                else:
                    bug_items.append(
                        f"❌ **[Permission Bocor] `!{qname}`** — Harusnya khusus Developer, tapi tidak punya check `@is_developer()`!"
                    )
            elif root_name in ADMIN_PROTECTED_COMMANDS or qname in ("levelreward set", "levelreward remove", "intro set", "intro send", "intro auto", "intro sticky", "tempvoice setup", "tempvoice off"):
                if has_admin_check:
                    admin_ok += 1
                else:
                    bug_items.append(
                        f"❌ **[Permission Bocor] `!{qname}`** — Command Admin tidak punya check permission (bisa dipakai member biasa)!"
                    )
            elif root_name in MEMBER_OPEN_COMMANDS:
                # Subcommand seperti `intro set` berada di admin, tapi `streak`, `balance`, dll harus terbuka untuk member
                if has_dev_check or has_admin_check:
                    warn_items.append(
                        f"⚠️ **[Permission Ketat] `!{qname}`** — Command member memiliki check `{', '.join(tags)}`."
                    )
                else:
                    member_ok += 1

            healthy_cmds += 1
        except Exception as e:
            bug_items.append(f"❌ **`!{cmd.qualified_name}`** — Alasan: {_analyze_exception(e)}")

    top_count = len(bot.commands)
    ok_items.append(
        f"✅ **Total Command & Subcommand Sehat:** `{healthy_cmds}/{len(all_walked)}` aktif (`{top_count}` root command)"
    )
    ok_items.append(
        f"✅ **Audit Permission:** Developer (`{dev_ok}` terkunci), Admin (`{admin_ok}` terkunci), Member (`{member_ok}` terbuka)"
    )

    # 7. Bangun Halaman Embed
    purple = discord.Color.from_rgb(125, 70, 210)
    red = discord.Color.from_rgb(235, 70, 90)
    green = discord.Color.from_rgb(55, 210, 140)
    now_str = datetime.now(WIB).strftime("%d %b %Y • %H:%M:%S WIB")

    status_color = red if bug_items else green
    status_badge = f"🔴 DITEMUKAN {len(bug_items)} BUG / MASALAH" if bug_items else "🟢 SEMUA SISTEM STABIL & AMAN"

    stats = db_audit.get("stats", {})
    data_summary = (
        f"• **Ekonomi:** `{stats.get('econ_accounts', 0):,}` akun (`{stats.get('total_cash', 0):,}` AETH Cash)\n"
        f"• **Member Level:** `{stats.get('members', 0):,}` profil\n"
        f"• **Pair Streak:** `{stats.get('active_streaks', 0):,}` pasangan aktif"
    )

    summary_embed = discord.Embed(
        title="🛠️ ΛΞTHERBØT • SYSTEM STABILITY & DEV CHECK",
        description=(
            f"**Status Keseluruhan:** {status_badge}\n"
            f"• **Bug / Error Kritis:** `{len(bug_items)}`\n"
            f"• **Peringatan:** `{len(warn_items)}`\n"
            f"• **Total Command Diperiksa:** `{healthy_cmds}/{len(all_walked)}` (termasuk subcommand)\n"
            f"• **Waktu Audit:** `{now_str}`\n\n"
            f"**🛡️ Ringkasan Proteksi Data:**\n{data_summary}"
        ),
        color=status_color,
    )

    if bug_items:
        for idx, chunk in enumerate(_chunk_lines(bug_items)[:2], start=1):
            summary_embed.add_field(
                name=f"🐛 Daftar Bug & Alasan ({idx})" if idx > 1 else "🐛 Daftar Bug & Alasan",
                value=chunk,
                inline=False,
            )
    else:
        summary_embed.add_field(
            name="🎉 Hasil Audit Stabilitas",
            value=(
                "Semua 140+ command & subcommand, database SQLite, permission (Developer/Admin/Member), "
                "dan snapshot backup ekonomi/level/streak dalam kondisi **100% aman**."
            ),
            inline=False,
        )

    if warn_items:
        summary_embed.add_field(
            name="⚠️ Peringatan",
            value=_chunk_lines(warn_items)[0],
            inline=False,
        )

    pages: list[discord.Embed] = [summary_embed]

    if len(_chunk_lines(bug_items)) > 2:
        for chunk in _chunk_lines(bug_items)[2:]:
            emb = discord.Embed(
                title="🐛 DETAIL BUG LANJUTAN",
                description=chunk,
                color=red,
            )
            pages.append(emb)

    ok_chunks = _chunk_lines(ok_items, max_chars=1800)
    for idx, chunk in enumerate(ok_chunks, start=1):
        emb = discord.Embed(
            title=f"✅ KOMPONEN, DATABASE & PERMISSION SEHAT ({idx}/{len(ok_chunks)})",
            description=chunk,
            color=purple,
        )
        pages.append(emb)

    total_p = len(pages)
    for i, p in enumerate(pages, start=1):
        p.set_footer(text=f"ΛΞTHERBØT SYSTEM STABILITY • Halaman {i}/{total_p} • Khusus Developer")

    return pages


class DevDiagnosticView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int, pages: list[discord.Embed]):
        super().__init__(timeout=180)
        self.bot = bot
        self.author_id = author_id
        self.pages = pages
        self.index = 0
        self._sync_buttons()

    def _sync_buttons(self):
        self.prev_btn.disabled = self.index <= 0
        self.next_btn.disabled = self.index >= len(self.pages) - 1

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "🔒 Panel diagnostik ini khusus Developer yang memanggilnya.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="◀️ Prev", style=discord.ButtonStyle.secondary)
    async def prev_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.index = max(0, self.index - 1)
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="Next ▶️", style=discord.ButtonStyle.secondary)
    async def next_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.index = min(len(self.pages) - 1, self.index + 1)
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="🔄 Re-Scan & Backup", style=discord.ButtonStyle.primary)
    async def rescan_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        new_pages = await run_full_diagnostics(self.bot, interaction.guild, auto_backup=True)
        self.pages = new_pages
        self.index = 0
        self._sync_buttons()
        await interaction.edit_original_response(embed=self.pages[0], view=self)

    @discord.ui.button(label="💾 Backup DB Sekarang", style=discord.ButtonStyle.success)
    async def backup_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        ok, msg = create_database_backup(keep_last=10)
        if ok:
            await interaction.response.send_message(
                f"✅ **Backup Database Berhasil!**\nSnapshot aman tersimpan: {msg}",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"❌ **Backup Gagal:** {msg}",
                ephemeral=True,
            )




def run_deep_bug_audit_sync() -> dict:
    """Audit mendalam untuk menangkap bug tersembunyi / silent error yang sering terlewat:
    - AST syntax check semua .py (termasuk modul luxury baru)
    - Bare except / except: pass yang menelan error diam-diam
    - Pemakaian locals().get(...) berisiko
    - Integritas semua PNG & template luxury Streak + 6 Podium
    - Kecocokan FISH_SPECIES vs FISH_SPECIES_EMOJI_SPECS + duplikat emoji_name
    - Cek tabel kritis SQLite & PRAGMA integrity_check (read-only)
    - Import smoke-test streak_card_luxury & leaderboard_podium_luxury
    """
    import ast
    import glob
    import re
    import sqlite3

    base_dir = os.path.dirname(os.path.abspath(__file__))
    report: dict = {
        "py_ok": 0,
        "py_errors": [],
        "silent_excepts": [],
        "locals_get": [],
        "asset_missing": [],
        "asset_corrupt": [],
        "asset_total": 0,
        "fish_missing_emoji": [],
        "fish_dup_emoji": [],
        "db_path": None,
        "db_integrity": "SKIP",
        "db_missing_tables": [],
        "render_smoke": [],
    }

    # 1. Scan all .py files (AST syntax + silent except + locals().get)
    py_files = sorted(glob.glob(os.path.join(base_dir, "*.py")))
    for fp in py_files:
        fn = os.path.basename(fp)
        try:
            text = open(fp, "r", encoding="utf-8", errors="replace").read()
            tree = ast.parse(text, filename=fn)
            report["py_ok"] += 1
        except SyntaxError as e:
            report["py_errors"].append(f"`{fn}:{e.lineno}` {e.msg}")
            continue
        except Exception as e:
            report["py_errors"].append(f"`{fn}` {e}")
            continue

        # Detect bare except or `except ...: pass`
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                is_bare = node.type is None
                only_pass = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
                if is_bare or only_pass:
                    report["silent_excepts"].append(f"`{fn}:{node.lineno}`" + (" (bare)" if is_bare else " (pass)"))

        # Detect risky locals().get(...)
        if fn != "dev_diagnostics.py":
            for idx, line in enumerate(text.splitlines(), start=1):
                if "locals().get(" in line and not line.strip().startswith("#"):
                    report["locals_get"].append(f"`{fn}:{idx}`")

    # 2. Required luxury template assets
    required_assets = [
        "assets/streak_template_luxury.png",
        "assets/podium_themes/podium_voice.png",
        "assets/podium_themes/podium_cash.png",
        "assets/podium_themes/podium_couple.png",
        "assets/podium_themes/podium_clan.png",
        "assets/podium_themes/podium_museum.png",
        "assets/podium_themes/podium_streak.png",
    ]
    for rel in required_assets:
        full = os.path.join(base_dir, rel)
        if not os.path.isfile(full):
            report["asset_missing"].append(f"`{rel}`")

    # 3. Verify all PNGs inside assets/
    try:
        from PIL import Image
        pngs = sorted(glob.glob(os.path.join(base_dir, "assets", "**", "*.png"), recursive=True))
        report["asset_total"] = len(pngs)
        for pf in pngs:
            try:
                if os.path.getsize(pf) == 0:
                    report["asset_corrupt"].append(f"`{os.path.relpath(pf, base_dir)}` (0 byte)")
                    continue
                with Image.open(pf) as im:
                    im.verify()
            except Exception as e:
                report["asset_corrupt"].append(f"`{os.path.relpath(pf, base_dir)}` ({str(e)[:40]})")
    except Exception as e:
        report["asset_corrupt"].append(f"PIL check gagal: {e}")

    # 4. Cross-check FISH_SPECIES vs FISH_SPECIES_EMOJI_SPECS (static text scan — safe in runtime)
    try:
        core_path = os.path.join(base_dir, "core.py")
        se_path = os.path.join(base_dir, "streak_emojis.py")
        if os.path.isfile(core_path) and os.path.isfile(se_path):
            core_txt = open(core_path, "r", encoding="utf-8", errors="replace").read()
            se_txt = open(se_path, "r", encoding="utf-8", errors="replace").read()
            fs_m = re.search(r"FISH_SPECIES\s*[:=].*?\{(.+?)\n\}", core_txt, re.S)
            if fs_m:
                fish_keys = re.findall(r'^    "([a-z0-9_]+)"\s*:', fs_m.group(1), re.M)
                spec_m = re.search(r"FISH_SPECIES_EMOJI_SPECS\s*[:=].*?\{(.+?)\n\}", se_txt, re.S)
                spec_block = spec_m.group(1) if spec_m else se_txt
                spec_keys = set(re.findall(r'"([a-z0-9_]+)"\s*:', spec_block))
                for fk in fish_keys:
                    if fk not in spec_keys:
                        report["fish_missing_emoji"].append(fk)
                em_names = re.findall(r'"emoji_name"\s*:\s*"([^"]+)"', spec_block)
                seen = set()
                for en in em_names:
                    if en in seen:
                        report["fish_dup_emoji"].append(en)
                    seen.add(en)
    except Exception:
        pass

    # 5. Read-only SQLite critical tables & integrity_check
    db_candidates = [
        os.path.join(base_dir, "bot_data.db"),
        os.path.join(base_dir, "aetherbot.db"),
        os.path.join(base_dir, "database.db"),
    ] + sorted(glob.glob(os.path.join(base_dir, "*.db")))
    db_file = next((d for d in db_candidates if os.path.isfile(d)), None)
    if db_file:
        report["db_path"] = os.path.basename(db_file)
        try:
            conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
            cur = conn.cursor()
            res = cur.execute("PRAGMA integrity_check").fetchone()
            report["db_integrity"] = res[0] if res else "UNKNOWN"
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            req_tables = [
                "members", "economy_accounts", "marriages", "clans", "clan_members",
                "pair_streaks", "user_fish_museum", "user_museum_likes",
                "guild_event_channels", "stock_settings",
            ]
            report["db_missing_tables"] = [t for t in req_tables if t not in tables]
            conn.close()
        except Exception as e:
            report["db_integrity"] = f"ERROR: {e}"

    # 6. Import & template smoke-test for luxury card engines
    for mod_name, fn_name in (
        ("streak_card_luxury", "render_luxury_streak_card_gif_sync"),
        ("leaderboard_podium_luxury", "render_legendary_podium_gif_sync"),
    ):
        try:
            m = __import__(mod_name)
            ok = callable(getattr(m, fn_name, None))
            report["render_smoke"].append(f"`{mod_name}`: {'🟢 SIAP' if ok else '🔴 FUNGSI HILANG'}")
        except Exception as e:
            report["render_smoke"].append(f"`{mod_name}`: 🔴 {str(e)[:48]}")

    return report


def _build_deep_bug_embeds(report: dict) -> list[discord.Embed]:
    crit_cnt = len(report["py_errors"]) + len(report["asset_missing"]) + len(report["asset_corrupt"]) + len(report["db_missing_tables"])
    warn_cnt = len(report["fish_missing_emoji"]) + len(report["fish_dup_emoji"]) + len(report["locals_get"])
    color = discord.Color.red() if crit_cnt else (discord.Color.gold() if warn_cnt else discord.Color.green())
    status_lbl = "🔴 ADA ISU KRITIS" if crit_cnt else ("🟡 ADA PERINGATAN" if warn_cnt else "🟢 BERSIH TOTAL")

    e1 = discord.Embed(
        title=f"🕵️ DEEP BUG & SILENT ERROR AUDIT — {status_lbl}",
        description=(
            f"Memindai bug tersembunyi yang sering tidak terbaca saat bot jalan normal.\n"
            f"• Modul `.py` lolos syntax: **`{report['py_ok']}`** | Error: **`{len(report['py_errors'])}`**\n"
            f"• Total PNG diperiksa: **`{report['asset_total']}`** | Missing: **`{len(report['asset_missing'])}`** | Corrupt: **`{len(report['asset_corrupt'])}`**\n"
            f"• Silent `except` (`bare`/`pass`): **`{len(report['silent_excepts'])}`** lokasi\n"
            f"• `locals().get(...)` berisiko: **`{len(report['locals_get'])}`** lokasi"
        ),
        color=color,
    )
    e1.add_field(
        name="🎨 Luxury Render Engines",
        value="\n".join(report["render_smoke"]) or "Tidak ada data",
        inline=False,
    )
    db_line = (
        f"File: `{report['db_path']}` • Integrity: **`{report['db_integrity']}`**"
        if report["db_path"] else "Tidak ada file `.db` ditemukan di root bot."
    )
    if report["db_missing_tables"]:
        db_line += "\n🔴 Tabel hilang: " + ", ".join(f"`{t}`" for t in report["db_missing_tables"])
    e1.add_field(name="🗄️ SQLite Read-Only Check", value=db_line, inline=False)

    if report["py_errors"]:
        e1.add_field(name="🔴 Syntax Error", value="\n".join(report["py_errors"][:8]), inline=False)
    if report["asset_missing"] or report["asset_corrupt"]:
        bad = report["asset_missing"] + report["asset_corrupt"]
        e1.add_field(name="🔴 Asset Hilang / Rusak", value="\n".join(bad[:10]), inline=False)
    if report["fish_missing_emoji"] or report["fish_dup_emoji"]:
        fmsg = []
        if report["fish_missing_emoji"]:
            fmsg.append("Missing emoji: " + ", ".join(f"`{x}`" for x in report["fish_missing_emoji"][:10]))
        if report["fish_dup_emoji"]:
            fmsg.append("Duplikat emoji: " + ", ".join(f"`{x}`" for x in report["fish_dup_emoji"][:10]))
        e1.add_field(name="🟡 Fish Spec Check", value="\n".join(fmsg), inline=False)
    e1.set_footer(text="ΛΞTHERBØT • !deepcheck (Developer Only • Read-Only)")

    e2 = discord.Embed(
        title="🔎 DETAIL KODE: SILENT EXCEPT & LOCALS().GET",
        color=discord.Color.orange(),
    )
    if report["locals_get"]:
        e2.add_field(
            name=f"⚠️ `locals().get(...)` ({len(report['locals_get'])})",
            value=", ".join(report["locals_get"][:20]) + (" ..." if len(report["locals_get"]) > 20 else ""),
            inline=False,
        )
    else:
        e2.add_field(name="⚠️ `locals().get(...)`", value="🟢 Tidak ditemukan.", inline=False)

    if report["silent_excepts"]:
        e2.add_field(
            name=f"🔇 Silent `except` (`bare`/`pass`) ({len(report['silent_excepts'])})",
            value=", ".join(report["silent_excepts"][:24]) + (f" ... (+{len(report['silent_excepts'])-24} lagi)" if len(report["silent_excepts"]) > 24 else ""),
            inline=False,
        )
    else:
        e2.add_field(name="🔇 Silent `except`", value="🟢 Tidak ditemukan.", inline=False)
    e2.set_footer(text="Halaman 2/2 • Gunakan tombol Sebelumnya/Berikutnya")
    return [e1, e2]


def setup_dev_diagnostics(bot: commands.Bot, owner_user_id: int | str):
    """Mendaftarkan perintah khusus Developer: !devcheck (dengan alias aman otomatis)."""
    if bot.get_command("devcheck"):
        return

    safe_aliases = [
        al for al in ("dcheck", "diag", "cekfitur", "stability")
        if bot.get_command(al) is None
    ]

    @bot.command(
        name="devcheck",
        hidden=True,
        aliases=safe_aliases,
        help="Audit stabilitas 140+ command, deteksi crash, integritas SQLite, permission Dev/Admin/Member, dan backup otomatis."
    )
    async def devcheck_cmd(ctx: commands.Context):
        if int(ctx.author.id) != int(owner_user_id):
            raise commands.CheckFailure("Developer only")

        loading = await ctx.send(
            "🛠️ **Menjalankan System Stability Audit (`!devcheck`)...**\n"
            "Memeriksa 140+ command, deteksi crash kode, database SQLite, permission, dan membuat backup snapshot..."
        )
        try:
            pages = await run_full_diagnostics(bot, ctx.guild, auto_backup=True)
            view = DevDiagnosticView(bot, ctx.author.id, pages)
            await loading.edit(content=None, embed=pages[0], view=view)
        except Exception:
            logger.exception("Unhandled error while running !devcheck")
            await loading.edit(
                content="💥 **Gagal menjalankan diagnostik.** Detail error telah dicatat di log internal."
            )

    deep_aliases = [
        al for al in ("bugcheck", "auditbot", "ceksilent", "scanbug")
        if bot.get_command(al) is None
    ]

    @bot.command(
        name="deepcheck",
        hidden=True,
        aliases=deep_aliases,
        help="[Developer] Pindai bug tersembunyi: silent except, locals().get, template luxury, PNG korup, duplikat ikan, & SQLite."
    )
    async def deepcheck_cmd(ctx: commands.Context):
        if int(ctx.author.id) != int(owner_user_id):
            raise commands.CheckFailure("Developer only")
        loading = await ctx.send("🕵️ **Menjalankan Deep Bug & Silent Error Audit (`!deepcheck`)...**")
        try:
            report = await asyncio.to_thread(run_deep_bug_audit_sync)
            pages = _build_deep_bug_embeds(report)
            view = DevDiagnosticView(bot, ctx.author.id, pages)
            await loading.edit(content=None, embed=pages[0], view=view)
        except Exception:
            logger.exception("Unhandled error while running !deepcheck")
            await loading.edit(
                content="💥 **Gagal menjalankan deepcheck.** Detail error telah dicatat di log internal."
            )
