import ast
import importlib
import inspect
import os
import traceback
from datetime import datetime
import discord
from discord.ext import commands

# Daftar modul aktual di proyek ΛΞTHERBØT kamu
CORE_MODULES = [
    "main",
    "core",
    "community",
    "economy_games",
    "admin",
    "events",
    "welcome_system",
]

REQUIRED_ASSETS = [
    "aetherbot_banner.gif",
]


def _analyze_exception(err: Exception) -> str:
    """Menerjemahkan error Python/Discord menjadi alasan bug yang jelas & solusi cepat."""
    err_type = type(err).__name__
    msg = str(err)

    if isinstance(err, ModuleNotFoundError):
        return f"Modul/library tidak ditemukan (`{msg}`). Cek nama file atau `pip install`."
    if isinstance(err, ImportError):
        return f"Gagal import simbol/variabel (`{msg}`). Pastikan fungsi/variabel sudah diekspor di modul asal."
    if isinstance(err, SyntaxError):
        return f"Kesalahan sintaks Python di baris {err.lineno}: `{err.msg}`."
    if isinstance(err, NameError):
        return f"Variabel/fungsi belum didefinisikan (`{msg}`). Biasanya lupa import atau typo nama."
    if isinstance(err, AttributeError):
        if "NoneType" in msg and "items" in msg:
            return "Parameter `overwrites=None` dikirim ke Discord API (seharusnya `discord.utils.MISSING`)."
        return f"Atribut/method tidak ada (`{msg}`). Cek versi `discord.py` atau tipe objek."
    if isinstance(err, discord.Forbidden):
        return "Bot kekurangan izin Discord (`Missing Permissions`). Cek role & permission bot di server."
    if isinstance(err, discord.HTTPException):
        return f"Gagal kirim ke API Discord (HTTP {err.status}): `{err.text}` (cek ukuran file/embed)."
    if isinstance(err, TypeError):
        return f"Argumen fungsi tidak cocok (`{msg}`). Periksa parameter command/view."

    return f"`{err_type}`: {msg}"


def _static_code_audit(filepath: str) -> list[str]:
    """Memindai potensi bug tersembunyi di dalam kode sumber tanpa menjalankannya."""
    issues = []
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

    if "overwrites=None" in source:
        issues.append("Ditemukan `overwrites=None` (berisiko crash `AttributeError` saat buat channel/kategori).")

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            issues.append(f"Baris {node.lineno}: `except:` polos tanpa tipe error (bisa menutupi bug asli).")

    return issues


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
                "❌ Panel diagnostik ini khusus Developer yang memanggil perintah.", ephemeral=True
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


async def run_full_diagnostics(bot: commands.Bot, guild: discord.Guild | None) -> list[discord.Embed]:
    """Menjalankan audit menyeluruh pada modul, command, intent, permission, dan aset."""
    ok_items: list[str] = []
    bug_items: list[str] = []
    warn_items: list[str] = []

    # 1. Cek Intents & Sistem Inti
    if not bot.intents.message_content:
        bug_items.append(
            "**[Intent] Message Content OFF** → Prefix `!` tidak akan terbaca. "
            "Aktifkan `Message Content Intent` di Discord Developer Portal & `core.py`."
        )
    else:
        ok_items.append("**[Intent]** Message Content aktif")

    if not bot.intents.members:
        bug_items.append(
            "**[Intent] Server Members OFF** → Fitur **Welcome, Goodbye, Auto-Sambut Intro & Level Role** "
            "tidak akan terpicu saat member join/leave."
        )
    else:
        ok_items.append("**[Intent]** Server Members aktif")

    # 2. Cek Aset & File
    for asset in REQUIRED_ASSETS:
        if os.path.exists(asset) and os.path.getsize(asset) > 0:
            size_kb = os.path.getsize(asset) / 1024
            ok_items.append(f"**[Aset]** `{asset}` siap ({size_kb:.1f} KB)")
        else:
            bug_items.append(
                f"**[Aset] `{asset}` Hilang/Kosong** → `!menu`, `!help`, dan notif Level Up akan gagal kirim banner."
            )

    # 3. Cek Import & Static Audit tiap Modul
    for mod_name in CORE_MODULES:
        py_file = f"{mod_name}.py"
        if not os.path.exists(py_file):
            warn_items.append(f"**[Modul]** `{py_file}` tidak ditemukan di direktori.")
            continue

        static_issues = _static_code_audit(py_file)
        for iss in static_issues:
            bug_items.append(f"**[Code Audit `{py_file}`]** {iss}")

        try:
            mod = importlib.import_module(mod_name)
            if mod_name == "core" and not hasattr(mod, "_active_games"):
                bug_items.append(
                    "**[Modul `core.py`]** Variabel `_active_games` tidak ditemukan → "
                    "Mini games (`!duel`, `!blackjack`, dll.) akan crash `NameError`/`ImportError`."
                )
            else:
                ok_items.append(f"**[Modul]** `{py_file}` valid & ter-load")
        except Exception as e:
            bug_items.append(f"**[Modul `{py_file}` Gagal Load]** Alasan: {_analyze_exception(e)}")

    # 4. Cek Seluruh Perintah Terdaftar
    all_cmds = sorted(bot.commands, key=lambda c: c.qualified_name)
    healthy_cmds = 0

    for cmd in all_cmds:
        try:
            if not cmd.enabled:
                warn_items.append(f"**[`!{cmd.qualified_name}`]** Status `disabled=True` (sengaja dimatikan).")
                continue
            if cmd.callback is None:
                bug_items.append(f"**[`!{cmd.qualified_name}`]** Callback kosong (`None`) → Command tidak akan merespons.")
                continue
            if not inspect.iscoroutinefunction(cmd.callback):
                bug_items.append(
                    f"**[`!{cmd.qualified_name}`]** Fungsi bukan `async def` → Akan error `TypeError: object NoneType can't be used in 'await'`."
                )
                continue
            if isinstance(cmd, commands.Group) and len(cmd.commands) == 0:
                warn_items.append(f"**[`!{cmd.qualified_name}`]** Group command tidak memiliki subcommand terdaftar.")
                continue

            healthy_cmds += 1
        except Exception as e:
            bug_items.append(f"**[`!{cmd.qualified_name}`]** Rusak: {_analyze_exception(e)}")

    # 5. Cek Permission Bot di Server Aktif
    if guild and guild.me:
        perms = guild.me.guild_permissions
        critical_perms = {
            "manage_channels": "Fitur `!buildserver`, `!tempvoice`, `!stylechannels` akan gagal `Forbidden`.",
            "manage_roles": "Fitur `!rolepanel`, `!levelreward`, `!shop` (Custom Role) akan gagal `Forbidden`.",
            "embed_links": "Semua tampilan menu & dashboard embed tidak akan muncul.",
            "attach_files": "Banner GIF (`!menu`, `!help`) dan kartu animasi `!welcome` gagal terkirim.",
            "manage_messages": "Auto-moderasi (`!autodetect`) dan pembersihan pesan akan gagal.",
        }
        for perm_name, reason in critical_perms.items():
            if not getattr(perms, perm_name, False):
                bug_items.append(f"**[Permission `{perm_name}` OFF]** {reason}")
            else:
                ok_items.append(f"**[Perm]** `{perm_name}` OK")

    # Susun Embed Laporan Multi-Halaman
    timestamp = datetime.now().strftime("%d %b %Y • %H:%M:%S")
    status_badge = "🟢 ALL SYSTEMS HEALTHY" if not bug_items else f"🔴 {len(bug_items)} BUG TERDETEKSI"

    pages: list[discord.Embed] = []

    # Halaman 1: Ringkasan & Daftar Bug + Penyebabnya
    summary = discord.Embed(
        title="🛡️ ΛΞTHERBØT // DEV SYSTEM DIAGNOSTICS",
        description=(
            f"**Status Keseluruhan:** {status_badge}\n"
            f"• **Command Aktif & Valid:** `{healthy_cmds}/{len(all_cmds)}`\n"
            f"• **Bug / Error Ditemukan:** `{len(bug_items)}`\n"
            f"• **Peringatan Ringan:** `{len(warn_items)}`\n"
            f"• **Latensi Gateway:** `{round(bot.latency * 1000)} ms`"
        ),
        color=0x00F5D4 if not bug_items else 0xFF2A6D,
    )

    if bug_items:
        bug_text = "\n\n".join(bug_items[:8])
        summary.add_field(
            name="🐞 Daftar Fitur Bermasalah & Penyebab Bug",
            value=bug_text[:1024],
            inline=False,
        )
    else:
        summary.add_field(
            name="✅ Tidak Ada Bug Terdeteksi",
            value="Seluruh modul, intent, aset banner, permission, dan command callback lolos pemeriksaan.",
            inline=False,
        )

    if warn_items:
        summary.add_field(
            name="⚠️ Catatan / Peringatan",
            value="\n".join(warn_items[:5])[:1024],
            inline=False,
        )

    summary.set_footer(text=f"ΛΞTHERBØT Dev Console • Slide 1/2 • {timestamp}")
    pages.append(summary)

    # Halaman 2: Checklist Komponen Sehat
    healthy_embed = discord.Embed(
        title="📋 CHECKLIST KOMPONEN & COMMAND SEHAT",
        description="\n".join(ok_items[:20]) if ok_items else "Belum ada komponen lolos.",
        color=0x7B2CBF,
    )
    cmd_names = ", ".join(f"`!{c.qualified_name}`" for c in all_cmds[:35])
    if len(all_cmds) > 35:
        cmd_names += f" ... (+{len(all_cmds) - 35} lainnya)"
    healthy_embed.add_field(
        name=f"⚡ Daftar Command Terdaftar ({len(all_cmds)})",
        value=cmd_names or "Tidak ada command.",
        inline=False,
    )
    healthy_embed.set_footer(text=f"ΛΞTHERBØT Dev Console • Slide 2/2 • {timestamp}")
    pages.append(healthy_embed)

    return pages


def setup_dev_diagnostics(bot: commands.Bot, dev_check_fn=None):
    """Mendaftarkan perintah khusus Developer: !devcheck (!dc)"""

    @bot.command(name="devcheck", aliases=["dc", "diag", "cekfitur"])
    async def devcheck_cmd(ctx: commands.Context):
        # Memakai fungsi cek developer dari core.py jika tersedia, atau fallback ke app_info owner
        is_dev = False
        if callable(dev_check_fn):
            try:
                res = dev_check_fn(ctx.author)
                is_dev = await res if inspect.isawaitable(res) else bool(res)
            except TypeError:
                res = dev_check_fn(ctx.author.id)
                is_dev = await res if inspect.isawaitable(res) else bool(res)
        else:
            is_dev = await bot.is_owner(ctx.author)

        if not is_dev:
            raise commands.CheckFailure("Developer only")

        loading = await ctx.send("🔍 **Memindai seluruh modul, intent, permission, dan command ΛΞTHERBØT...**")
        try:
            pages = await run_full_diagnostics(bot, ctx.guild)
            view = DevDiagnosticView(bot, ctx.author.id, pages)
            await loading.edit(content=None, embed=pages[0], view=view)
        except Exception as e:
            tb = traceback.format_exc(limit=3)
            await loading.edit(
                content=f"💥 **Gagal menjalankan diagnostik!**\n**Alasan:** {_analyze_exception(e)}\n```py\n{tb}\n```"
            )
