import ast
import importlib
import inspect
import os
import sqlite3
import traceback
from datetime import datetime, timezone

import discord
from discord.ext import commands

CORE_MODULES = [
    "main",
    "core",
    "community",
    "economy_games",
    "admin",
    "events",
    "welcome_system",
    "dev_diagnostics",
]

REQUIRED_ASSETS = [
    "aetherbot_banner.gif",
    "aetherbot_games.gif",
]

REQUIRED_TABLES = [
    "members",
    "economy_accounts",
    "rpg_profiles",
    "role_panels",
    "guild_brand_settings",
    "intro_settings",
    "member_intros",
]


def _analyze_exception(err: Exception) -> str:
    """Menerjemahkan exception Python/Discord menjadi alasan bug yang jelas & solusi cepat."""
    err_type = type(err).__name__
    msg = str(err)

    if isinstance(err, ModuleNotFoundError):
        return f"Modul/library tidak ditemukan (`{msg}`). Cek nama file atau install dependency."
    if isinstance(err, ImportError):
        return f"Gagal import simbol/variabel (`{msg}`). Pastikan sudah diekspor di modul asal (`__all__`)."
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


async def run_full_diagnostics(bot: commands.Bot, guild: discord.Guild | None) -> list[discord.Embed]:
    """Menjalankan audit menyeluruh terhadap modul, database, intent, permission, aset, dan command."""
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

    # 3. Cek Modul & Audit Kode Statis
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

    # 4. Cek Database SQLite
    try:
        core_mod = importlib.import_module("core")
        if hasattr(core_mod, "get_db"):
            with core_mod.get_db() as db:
                rows = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                existing_tables = {r[0] for r in rows}
            missing_tables = [t for t in REQUIRED_TABLES if t not in existing_tables]
            if missing_tables:
                bug_items.append(
                    f"❌ **[Database] Tabel Hilang:** `{', '.join(missing_tables)}` — "
                    "Alasan: `init_database()` belum membuat tabel tersebut atau file DB korup."
                )
            else:
                ok_items.append(f"✅ **Database SQLite:** {len(existing_tables)} tabel aktif & sehat")
        else:
            warn_items.append("⚠️ **[Database]** Fungsi `get_db()` tidak ditemukan di `core.py`.")
    except Exception as e:
        bug_items.append(f"❌ **[Database Error]** Alasan: {_analyze_exception(e)}")

    # 5. Cek Izin Bot di Server Saat Ini
    if guild is not None:
        perms = guild.me.guild_permissions
        perm_checks = [
            ("Administrator / Manage Channels", perms.manage_channels or perms.administrator, "`!buildserver`, `!tempvoice`, `!ticket` gagal buat channel."),
            ("Manage Roles", perms.manage_roles or perms.administrator, "`!rolepanel`, `!levelreward`, dan permission channel gagal diatur."),
            ("Send Messages & Embed Links", (perms.send_messages and perms.embed_links) or perms.administrator, "Bot tidak bisa kirim balasan embed."),
            ("Attach Files", perms.attach_files or perms.administrator, "Banner GIF (`!menu`, `!help`, `!welcome`) tidak akan terkirim."),
            ("Manage Messages", perms.manage_messages or perms.administrator, "Moderasi hapus pesan / auto-clean gagal."),
        ]
        for pname, has_perm, reason in perm_checks:
            if has_perm:
                ok_items.append(f"✅ **Permission `{pname}`:** Diizinkan di `{guild.name}`")
            else:
                bug_items.append(f"❌ **[Permission `{pname}` Kurang]** — Alasan: {reason}")
    else:
        warn_items.append("⚠️ **[Permission Server]** Dicek lewat DM, izin role server dilewati.")

    # 6. Audit Seluruh Command & Subcommand Terdaftar
    all_cmds = sorted(bot.commands, key=lambda c: c.qualified_name)
    healthy_cmds = 0
    for cmd in all_cmds:
        try:
            if not cmd.enabled:
                warn_items.append(f"⚠️ **`!{cmd.qualified_name}`** — Status `disabled=True` (dinonaktifkan).")
                continue
            if cmd.callback is None or not inspect.iscoroutinefunction(cmd.callback):
                bug_items.append(
                    f"❌ **`!{cmd.qualified_name}`** — Alasan: Callback bukan `async def` atau kosong (`None`)."
                )
                continue
            if isinstance(cmd, commands.Group) and len(cmd.commands) == 0:
                warn_items.append(
                    f"⚠️ **`!{cmd.qualified_name}`** — Group command tidak memiliki subcommand aktif."
                )
                continue
            healthy_cmds += 1
        except Exception as e:
            bug_items.append(f"❌ **`!{cmd.qualified_name}`** — Alasan: {_analyze_exception(e)}")

    ok_items.append(f"✅ **Total Command Sehat:** `{healthy_cmds}/{len(all_cmds)}` command aktif siap pakai")

    # 7. Bangun Halaman Embed
    purple = discord.Color.from_rgb(125, 70, 210)
    red = discord.Color.from_rgb(235, 70, 90)
    green = discord.Color.from_rgb(55, 210, 140)
    now_str = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")

    status_color = red if bug_items else green
    status_badge = f"🔴 DITEMUKAN {len(bug_items)} BUG / MASALAH" if bug_items else "🟢 SEMUA SISTEM NORMAL & SEHAT"

    summary_embed = discord.Embed(
        title="🛠️ ΛΞTHERBØT • DEV DIAGNOSTIC CENTER",
        description=(
            f"**Status Keseluruhan:** {status_badge}\n"
            f"• **Bug / Error Kritis:** `{len(bug_items)}`\n"
            f"• **Peringatan:** `{len(warn_items)}`\n"
            f"• **Komponen Sehat:** `{len(ok_items)}` (`{healthy_cmds}/{len(all_cmds)}` command)\n"
            f"• **Waktu Scan:** `{now_str}`"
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
            name="🎉 Hasil Audit Bug",
            value="Tidak ada bug sintaks, import error, missing intent, atau broken callback yang terdeteksi.",
            inline=False,
        )

    if warn_items:
        summary_embed.add_field(
            name="⚠️ Peringatan",
            value=_chunk_lines(warn_items)[0],
            inline=False,
        )

    pages: list[discord.Embed] = [summary_embed]

    # Halaman detail bug jika bug banyak
    if len(_chunk_lines(bug_items)) > 2:
        for chunk in _chunk_lines(bug_items)[2:]:
            emb = discord.Embed(
                title="🐛 DETAIL BUG LANJUTAN",
                description=chunk,
                color=red,
            )
            pages.append(emb)

    # Halaman detail komponen sehat
    ok_chunks = _chunk_lines(ok_items, max_chars=1800)
    for idx, chunk in enumerate(ok_chunks, start=1):
        emb = discord.Embed(
            title=f"✅ KOMPONEN & FITUR SEHAT ({idx}/{len(ok_chunks)})",
            description=chunk,
            color=purple,
        )
        pages.append(emb)

    total_p = len(pages)
    for i, p in enumerate(pages, start=1):
        p.set_footer(text=f"ΛΞTHERBØT DEV DIAGNOSTICS • Halaman {i}/{total_p} • Khusus Developer")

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

    @discord.ui.button(label="🔄 Re-Scan Semua Fitur", style=discord.ButtonStyle.primary)
    async def rescan_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        new_pages = await run_full_diagnostics(self.bot, interaction.guild)
        self.pages = new_pages
        self.index = 0
        self._sync_buttons()
        await interaction.edit_original_response(embed=self.pages[0], view=self)


def setup_dev_diagnostics(bot: commands.Bot, owner_user_id: int | str):
    """Mendaftarkan perintah khusus Developer: !devcheck (dengan alias aman otomatis)."""
    if bot.get_command("devcheck"):
        return

    safe_aliases = [
        al for al in ("dcheck", "diag", "cekfitur")
        if bot.get_command(al) is None
    ]

    @bot.command(
        name="devcheck",
        aliases=safe_aliases,
        help="Audit menyeluruh seluruh modul, intent, database, aset, dan command ΛΞTHERBØT beserta penyebab bug (khusus Developer)."
    )
    async def devcheck_cmd(ctx: commands.Context):
        if int(ctx.author.id) != int(owner_user_id):
            raise commands.CheckFailure("Developer only")

        loading = await ctx.send("🔍 **Memindai seluruh modul, database, intent, permission, dan command ΛΞTHERBØT...**")
        try:
            pages = await run_full_diagnostics(bot, ctx.guild)
            view = DevDiagnosticView(bot, ctx.author.id, pages)
            await loading.edit(content=None, embed=pages[0], view=view)
        except Exception as e:
            tb = traceback.format_exc(limit=3)
            await loading.edit(
                content=f"💥 **Gagal menjalankan diagnostik!**\n**Alasan:** {_analyze_exception(e)}\n```py\n{tb}\n```"
    )
