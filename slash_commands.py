import asyncio
import io
import logging
import discord
from discord import app_commands
from discord.ext import commands

from trial_access import (
    is_guild_access_locked,
    make_locked_server_embed,
    make_request_access_view,
)
from core import (
    spawn_bg_task,
    bot,
    OWNER_USER_ID,
    HELP_SLIDE_CATEGORIES,
    build_help_category_embed,
    HelpCategoryView,
    get_banner_gif_file,
    is_maintenance_mode,
    make_maintenance_embed,
    is_server_blacklisted,
    get_server_blacklist_info,
    make_blacklist_warning_embed,
    is_auto_brand_enabled,
    _apply_guild_brand_text,
    _apply_guild_brand_kwargs,
    is_user_blocked,
    get_user_block_info,
    make_user_blocked_embed,
    SpamAppealLauncherView,
    get_user_spam_lock_remaining,
    record_spam_lock_force_attempt,
    make_spam_lock_embed,
    notify_dev_user_blocked,
    is_full_feature_enabled,
    make_standard_mode_embed,
    STANDARD_ALLOWED_COMMANDS,
)

logger = logging.getLogger("aetherbot")


class _NoopTyping:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False


class _SlashMessage:
    def __init__(self, interaction: discord.Interaction, content: str):
        self.id = interaction.id
        self.author = interaction.user
        self.guild = interaction.guild
        self.channel = interaction.channel
        self.content = content
        self.mentions = []
        self.role_mentions = []
        self.channel_mentions = []
        self.attachments = []
        self.created_at = interaction.created_at

    async def delete(self, *args, **kwargs):
        return None


class _SlashContext:
    def __init__(
        self,
        bot_instance: commands.Bot,
        interaction: discord.Interaction,
        cmd_name: str,
        command_obj: commands.Command | None,
    ):
        self.bot = bot_instance
        self.interaction = interaction
        self.guild = interaction.guild
        self.channel = interaction.channel
        self.author = interaction.user
        self.command = command_obj
        self.invoked_with = cmd_name
        self.prefix = "/"
        self.valid = command_obj is not None
        self.message = _SlashMessage(interaction, f"/{cmd_name}")

    @property
    def permissions(self) -> discord.Permissions:
        if getattr(self.interaction, "permissions", None) is not None:
            return self.interaction.permissions
        if self.guild is not None and isinstance(self.author, discord.Member) and self.channel is not None:
            try:
                return self.channel.permissions_for(self.author)
            except Exception:
                pass
        if isinstance(self.author, discord.Member):
            return self.author.guild_permissions
        return discord.Permissions.none()

    @property
    def bot_permissions(self) -> discord.Permissions:
        if getattr(self.interaction, "app_permissions", None) is not None:
            return self.interaction.app_permissions
        if self.guild is not None and self.guild.me is not None and self.channel is not None:
            try:
                return self.channel.permissions_for(self.guild.me)
            except Exception:
                pass
        return discord.Permissions.none()

    def typing(self):
        return _NoopTyping()

    async def send(self, content=None, **kwargs):
        kwargs.pop("reference", None)
        kwargs.pop("mention_author", None)
        delete_after = kwargs.pop("delete_after", None)

        if self.guild is not None and is_auto_brand_enabled(self.guild.id):
            if isinstance(content, str):
                content = _apply_guild_brand_text(content, self.guild.name)
            _apply_guild_brand_kwargs(kwargs, self.guild)

        if not self.interaction.response.is_done():
            await self.interaction.response.send_message(content=content, **kwargs)
            msg = await self.interaction.original_response()
        else:
            try:
                msg = await self.interaction.followup.send(content=content, wait=True, **kwargs)
            except discord.HTTPException:
                if self.channel is not None:
                    msg = await self.channel.send(content=content, **kwargs)
                else:
                    raise

        if delete_after and msg is not None:
            async def _auto_del():
                await asyncio.sleep(float(delete_after))
                try:
                    await msg.delete()
                except discord.HTTPException:
                    pass
            spawn_bg_task(_auto_del())

        return msg

    async def reply(self, content=None, **kwargs):
        return await self.send(content=content, **kwargs)

    async def invoke(self, cmd, *args, **kwargs):
        return await cmd(self, *args, **kwargs)


async def _run_prefix_command(
    interaction: discord.Interaction,
    qualified_name: str,
    *args,
    defer: bool = True,
    ephemeral_defer: bool = False,
    **kwargs,
):
    if is_maintenance_mode() and interaction.user.id != int(OWNER_USER_ID):
        if not interaction.response.is_done():
            return await interaction.response.send_message(embed=make_maintenance_embed(), ephemeral=True)
        return

    if interaction.guild_id and is_server_blacklisted(interaction.guild_id):
        info = get_server_blacklist_info(interaction.guild_id)
        if not interaction.response.is_done():
            return await interaction.response.send_message(embed=make_blacklist_warning_embed(info), ephemeral=True)
        return

    cmd = bot.get_command(qualified_name)
    if cmd is None:
        msg = f"❌ Perintah `/{qualified_name}` tidak ditemukan."
        if not interaction.response.is_done():
            return await interaction.response.send_message(msg, ephemeral=True)
        return await interaction.followup.send(msg, ephemeral=True)

    ctx = _SlashContext(bot, interaction, qualified_name, cmd)

    try:
        can_run = await cmd.can_run(ctx)
    except commands.CommandError as err:
        msg = f"⛔ Kamu tidak memiliki izin untuk menjalankan `/{qualified_name}` ({err})."
        if not interaction.response.is_done():
            return await interaction.response.send_message(msg, ephemeral=True)
        return await interaction.followup.send(msg, ephemeral=True)

    if not can_run:
        msg = f"⛔ Kamu tidak memiliki izin untuk menjalankan `/{qualified_name}`."
        if not interaction.response.is_done():
            return await interaction.response.send_message(msg, ephemeral=True)
        return await interaction.followup.send(msg, ephemeral=True)

    if defer and not interaction.response.is_done():
        await interaction.response.defer(ephemeral=ephemeral_defer)

    try:
        await cmd(ctx, *args, **kwargs)
    except commands.MissingRequiredArgument:
        await ctx.send("Argumen belum lengkap. Periksa format perintah.")
    except commands.BadArgument as err:
        await ctx.send(f"Format input tidak valid: {err}")
    except commands.CheckFailure:
        await ctx.send("⛔ Akses ditolak untuk perintah ini.")
    except Exception as err:
        logger.exception("Error running slash command /%s", qualified_name)
        await ctx.send(f"⚠️ Terjadi kesalahan saat menjalankan `/{qualified_name}`: {err}")


def setup_slash_commands(bot_instance: commands.Bot):
    tree = bot_instance.tree
    if getattr(tree, "_aetherbot_slash_registered", False):
        return
    tree._aetherbot_slash_registered = True

    async def _global_slash_interaction_check(interaction: discord.Interaction) -> bool:
        if is_maintenance_mode() and interaction.user.id != int(OWNER_USER_ID):
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(embed=make_maintenance_embed(), ephemeral=True)
            except discord.HTTPException:
                pass
            return False
        if is_user_blocked(interaction.user.id):
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(
                        embed=make_user_blocked_embed(get_user_block_info(interaction.user.id)),
                        view=SpamAppealLauncherView(),
                        ephemeral=True,
                    )
            except discord.HTTPException:
                pass
            return False
        spam_rem = get_user_spam_lock_remaining(interaction.user.id)
        if spam_rem > 0:
            just_blocked, attempts, rem = record_spam_lock_force_attempt(interaction.user, interaction.guild)
            try:
                if just_blocked:
                    spawn_bg_task(notify_dev_user_blocked(bot_instance, interaction.user, interaction.guild, is_appeal=False))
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
            return False
        if interaction.guild_id and is_server_blacklisted(interaction.guild_id):
            info = get_server_blacklist_info(interaction.guild_id)
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(embed=make_blacklist_warning_embed(info), ephemeral=True)
            except discord.HTTPException:
                pass
            return False
        if interaction.guild_id and is_guild_access_locked(interaction.guild_id, bot_instance) and interaction.user.id != int(OWNER_USER_ID):
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message(
                        embed=make_locked_server_embed(interaction.guild_id),
                        view=make_request_access_view(interaction.guild_id),
                        ephemeral=True,
                    )
            except discord.HTTPException:
                pass
            return False
        if interaction.guild_id and not is_full_feature_enabled(interaction.guild_id) and interaction.user.id != int(OWNER_USER_ID):
            cmd = interaction.command
            root_name = (cmd.root_parent.name if getattr(cmd, "root_parent", None) else getattr(cmd, "name", "")).casefold()
            if root_name and root_name not in STANDARD_ALLOWED_COMMANDS:
                try:
                    if not interaction.response.is_done():
                        g_name = interaction.guild.name if interaction.guild else "Server Ini"
                        await interaction.response.send_message(embed=make_standard_mode_embed(g_name, root_name), ephemeral=True)
                except discord.HTTPException:
                    pass
                return False
        return True

    tree.interaction_check = _global_slash_interaction_check

    # =========================================
    # CORE, HELP & PROFILE
    # =========================================

    @tree.command(name="help", description="Buka menu bantuan interaktif ΛΞTHERBØT")
    @app_commands.describe(command="Nama command spesifik yang ingin dilihat (opsional)")
    async def slash_help(interaction: discord.Interaction, command: str | None = None):
        if is_maintenance_mode() and interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message(embed=make_maintenance_embed(), ephemeral=True)
        if interaction.guild_id and is_server_blacklisted(interaction.guild_id):
            info = get_server_blacklist_info(interaction.guild_id)
            return await interaction.response.send_message(embed=make_blacklist_warning_embed(info), ephemeral=True)
        if interaction.guild_id and is_guild_access_locked(interaction.guild_id, bot_instance) and interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message(
                embed=make_locked_server_embed(interaction.guild_id),
                view=make_request_access_view(interaction.guild_id),
                ephemeral=True,
            )

        await interaction.response.defer()
        ctx = _SlashContext(bot_instance, interaction, "help", bot_instance.get_command("help"))

        if command:
            target = bot_instance.get_command(command.strip().lstrip("!/"))
            if target is None or target.hidden:
                return await ctx.send(f"❌ Command `{command}` tidak ditemukan.")
            embed = discord.Embed(
                title=f"✦ COMMAND • !{target.qualified_name}",
                description=target.help or target.short_doc or "Tidak ada deskripsi.",
                color=discord.Color.from_rgb(125, 70, 210),
            )
            if target.aliases:
                embed.add_field(
                    name="Alias",
                    value=", ".join(f"`!{a}`" for a in target.aliases),
                    inline=False,
                )
            embed.set_footer(text="ΛΞTHERBØT • COMMAND HELP")
            return await ctx.send(embed=embed)

        first_cat = "overview"
        embed = build_help_category_embed(bot_instance, first_cat, page=0)
        banner = get_banner_gif_file()
        view = HelpCategoryView(bot_instance, ctx, first_cat, page=0)
        if banner:
            embed.set_image(url="attachment://aetherbot_banner.gif")
            view.message = await ctx.send(embed=embed, view=view, file=banner)
        else:
            view.message = await ctx.send(embed=embed, view=view)

    @tree.command(name="menu", description="Buka dashboard interaktif ΛΞTHERBØT dengan tombol cepat")
    async def slash_menu(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "menu")

    @tree.command(name="profile", description="Lihat profil level, pasangan, RPG, dan total voice")
    @app_commands.describe(member="Member yang ingin dilihat profilnya (opsional)")
    async def slash_profile(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "profile", member)

    @tree.command(name="bio", description="Atur bio custom untuk kartu !profile")
    @app_commands.describe(teks="Teks bio (maks 80 karakter, atau 'reset' untuk hapus)")
    async def slash_bio(interaction: discord.Interaction, teks: str | None = None):
        await _run_prefix_command(interaction, "bio", teks=teks)

    @tree.command(name="voicetime", description="Lihat total waktu voice Anda atau member lain")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_voicetime(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "voicetime", member)

    @tree.command(name="leaderboard", description="Lihat podium leaderboard Voice, Cash, RPG, dan Couple")
    async def slash_leaderboard(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "leaderboard")

    @tree.command(name="topstreak", description="Lihat podium Top Streak server")
    async def slash_topstreak(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "topstreak")

    # =========================================
    # ECONOMY & BANK
    # =========================================

    @tree.command(name="economy", description="Lihat panduan lengkap sistem Economy AETH Cash")
    async def slash_economy(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "economy")

    @tree.command(name="balance", description="Cek saldo Wallet dan Bank AETH Cash")
    @app_commands.describe(member="Member yang ingin dicek saldonya (opsional)")
    async def slash_balance(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "balance", member)

    @tree.command(name="daily", description="Klaim bonus harian AETH Cash")
    async def slash_daily(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "daily")

    @tree.command(name="work", description="Bekerja untuk mendapatkan AETH Cash")
    async def slash_work(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "work")

    @tree.command(name="spin", description="Putar Roda Hoki Harian gratis berhadiah AETH Cash")
    async def slash_spin(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "spin")

    @tree.command(name="quest", description="Lihat dan klaim hadiah misi harian")
    async def slash_quest(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "quest")

    @tree.command(name="deposit", description="Simpan AETH Cash dari Wallet ke Bank")
    @app_commands.describe(jumlah="Jumlah AETH Cash atau 'all'")
    async def slash_deposit(interaction: discord.Interaction, jumlah: str):
        await _run_prefix_command(interaction, "deposit", jumlah)

    @tree.command(name="withdraw", description="Tarik AETH Cash dari Bank ke Wallet")
    @app_commands.describe(jumlah="Jumlah AETH Cash atau 'all'")
    async def slash_withdraw(interaction: discord.Interaction, jumlah: str):
        await _run_prefix_command(interaction, "withdraw", jumlah)

    @tree.command(name="send", description="Transfer AETH Cash ke member lain")
    @app_commands.describe(member="Penerima transfer", jumlah="Jumlah AETH Cash")
    async def slash_send(interaction: discord.Interaction, member: discord.Member, jumlah: str):
        await _run_prefix_command(interaction, "send", member, jumlah)

    @tree.command(name="richest", description="Lihat podium leaderboard Top 10 AETH Cash")
    async def slash_richest(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "richest")

    @tree.command(name="transactions", description="Lihat riwayat transaksi AETH Cash")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_transactions(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "transactions", member)

    @tree.command(name="gamestats", description="Lihat statistik menang/kalah Mini Games")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_gamestats(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "gamestats", member)

    # =========================================
    # SHOP
    # =========================================

    @tree.command(name="shop", description="Buka katalog AETH Cash Shop")
    async def slash_shop(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "shop")

    @tree.command(name="sellfish", description="Jual seluruh hasil pancing di tas ke AETH Cash Shop")
    async def slash_sellfish(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "sellfish")

    @tree.command(name="buy", description="Beli item dari AETH Cash Shop")
    @app_commands.describe(
        item_key="Kode item (contoh: voice_booster, work_booster, lucky_charm, spin_ticket)",
        durasi="Durasi aktif (1 = 1 jam)",
        nilai_kustom="Ucapan/input opsional (jika item butuh input)",
    )
    @app_commands.choices(durasi=[
        app_commands.Choice(name="1 Jam", value=1),
    ])
    async def slash_buy(interaction: discord.Interaction, item_key: str, durasi: int, nilai_kustom: str | None = None):
        if nilai_kustom:
            await _run_prefix_command(interaction, "buy", item_key, durasi, nilai_kustom=nilai_kustom)
        else:
            await _run_prefix_command(interaction, "buy", item_key, durasi)

    @tree.command(name="inventory", description="Lihat item shop aktif yang kamu miliki")
    async def slash_inventory(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "inventory")

    # =========================================
    # MINI GAMES & RPG
    # =========================================

    @tree.command(name="coinflip", description="Main lempar koin berhadiah AETH Cash")
    @app_commands.describe(pilihan="Pilih sisi koin", taruhan="Jumlah taruhan (contoh: 100, 1k, all)")
    @app_commands.choices(pilihan=[
        app_commands.Choice(name="Heads", value="heads"),
        app_commands.Choice(name="Tails", value="tails"),
    ])
    async def slash_coinflip(interaction: discord.Interaction, pilihan: str, taruhan: str):
        await _run_prefix_command(interaction, "coinflip", pilihan, taruhan)

    @tree.command(name="dice", description="Tebak angka dadu (1-6) berhadiah AETH Cash")
    @app_commands.describe(angka="Angka tebakan (1 sampai 6)", taruhan="Jumlah taruhan")
    async def slash_dice(interaction: discord.Interaction, angka: app_commands.Range[int, 1, 6], taruhan: str):
        await _run_prefix_command(interaction, "dice", str(angka), taruhan)

    @tree.command(name="roulette", description="Main roulette berhadiah AETH Cash")
    @app_commands.describe(warna="Pilihan taruhan", taruhan="Jumlah taruhan")
    @app_commands.choices(warna=[
        app_commands.Choice(name="Red (Merah)", value="red"),
        app_commands.Choice(name="Black (Hitam)", value="black"),
        app_commands.Choice(name="Green (Hijau)", value="green"),
        app_commands.Choice(name="Even (Genap)", value="even"),
        app_commands.Choice(name="Odd (Ganjil)", value="odd"),
    ])
    async def slash_roulette(interaction: discord.Interaction, warna: str, taruhan: str):
        await _run_prefix_command(interaction, "roulette", warna, taruhan)

    @tree.command(name="slot", description="Putar mesin slot AETH Cash")
    @app_commands.describe(taruhan="Jumlah taruhan")
    async def slash_slot(interaction: discord.Interaction, taruhan: str):
        await _run_prefix_command(interaction, "slot", taruhan)

    @tree.command(name="blackjack", description="Main Blackjack melawan dealer")
    @app_commands.describe(taruhan="Jumlah taruhan")
    async def slash_blackjack(interaction: discord.Interaction, taruhan: str):
        await _run_prefix_command(interaction, "blackjack", taruhan)

    @tree.command(name="duel", description="Tantang member lain duel taruhan AETH Cash")
    @app_commands.describe(opponent="Lawan duel", jumlah="Jumlah taruhan", mode="Mode duel")
    @app_commands.choices(mode=[
        app_commands.Choice(name="Coinflip", value="coinflip"),
        app_commands.Choice(name="Dice", value="dice"),
    ])
    async def slash_duel(interaction: discord.Interaction, opponent: discord.Member, jumlah: str, mode: str = "coinflip"):
        await _run_prefix_command(interaction, "duel", opponent, jumlah, mode)

    @tree.command(name="drop", description="Sebar AETH Cash di channel untuk diklaim tercepat")
    @app_commands.describe(jumlah="Total AETH Cash yang disebar", kuota="Jumlah penerima tercepat (1-20)")
    async def slash_drop(interaction: discord.Interaction, jumlah: str, kuota: app_commands.Range[int, 1, 20] = 1):
        await _run_prefix_command(interaction, "drop", jumlah, kuota)

    @tree.command(name="trivia", description="Jawab kuis trivia berhadiah AETH Cash")
    async def slash_trivia(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "trivia")

    # =========================================
    # COUPLE & STREAK
    # =========================================

    @tree.command(name="rings", description="Lihat katalog cincin pernikahan dan efeknya")
    async def slash_rings(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "rings")

    @tree.command(name="marry", description="Lamar member menjadi pasangan resmi")
    @app_commands.describe(pasangan="Member yang ingin dilamar", kode_cincin="Kode cincin (opsional)")
    @app_commands.choices(kode_cincin=[
        app_commands.Choice(name="Jade Ring", value="jade"),
        app_commands.Choice(name="Rose Ring", value="rose"),
        app_commands.Choice(name="Silver Promise", value="silver"),
        app_commands.Choice(name="Amethyst Cyber", value="amethyst"),
        app_commands.Choice(name="Obsidian Eclipse", value="obsidian"),
        app_commands.Choice(name="Celestial Starlight", value="celestial"),
        app_commands.Choice(name="Eternal Royal Crown", value="eternal"),
        app_commands.Choice(name="Mythic Ring", value="mythic"),
    ])
    async def slash_marry(interaction: discord.Interaction, pasangan: discord.Member, kode_cincin: str | None = None):
        await _run_prefix_command(interaction, "marry", pasangan, kode_cincin)

    @tree.command(name="upgradering", description="Upgrade cincin pernikahan ke tier lebih tinggi")
    @app_commands.describe(kode_cincin="Kode cincin baru")
    @app_commands.choices(kode_cincin=[
        app_commands.Choice(name="Jade Ring", value="jade"),
        app_commands.Choice(name="Rose Ring", value="rose"),
        app_commands.Choice(name="Silver Promise", value="silver"),
        app_commands.Choice(name="Amethyst Cyber", value="amethyst"),
        app_commands.Choice(name="Obsidian Eclipse", value="obsidian"),
        app_commands.Choice(name="Celestial Starlight", value="celestial"),
        app_commands.Choice(name="Eternal Royal Crown", value="eternal"),
        app_commands.Choice(name="Mythic Ring", value="mythic"),
    ])
    async def slash_upgradering(interaction: discord.Interaction, kode_cincin: str):
        await _run_prefix_command(interaction, "upgradering", kode_cincin)

    @tree.command(name="divorce", description="Akhiri status pernikahan saat ini")
    async def slash_divorce(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "divorce")

    @tree.command(name="date", description="Kencan bersama pasangan untuk bonus Bank Couple")
    async def slash_date(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "date")

    couple_group = app_commands.Group(name="couple", description="Status pasangan, Anniversary & Bank Couple")

    @couple_group.command(name="status", description="Lihat status pasangan, anniversary & saldo Bank Couple")
    async def slash_couple_status(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "couple")

    @couple_group.command(name="deposit", description="Nabung AETH Cash ke Bank Couple")
    @app_commands.describe(jumlah="Jumlah AETH Cash atau all/half")
    async def slash_couple_deposit(interaction: discord.Interaction, jumlah: str):
        await _run_prefix_command(interaction, "couple deposit", jumlah)

    @couple_group.command(name="withdraw", description="Tarik AETH Cash dari Bank Couple")
    @app_commands.describe(jumlah="Jumlah AETH Cash atau all/half")
    async def slash_couple_withdraw(interaction: discord.Interaction, jumlah: str):
        await _run_prefix_command(interaction, "couple withdraw", jumlah)

    tree.add_command(couple_group)

    streak_group = app_commands.Group(name="streak", description="Sistem Pair Streak dengan teman atau pasangan")

    @streak_group.command(name="info", description="Lihat streak aktif atau ajak member membuat streak baru")
    @app_commands.describe(partner="Member yang ingin diajak atau dicek streak-nya (opsional)")
    async def slash_streak_info(interaction: discord.Interaction, partner: discord.Member | None = None):
        await _run_prefix_command(interaction, "streak", partner)

    @streak_group.command(name="profil", description="Lihat kartu profil streak animasi bersama partner")
    @app_commands.describe(partner="Partner streak (opsional)")
    async def slash_streak_profil(interaction: discord.Interaction, partner: discord.Member | None = None):
        await _run_prefix_command(interaction, "streak profil", partner)

    @streak_group.command(name="list", description="Lihat daftar semua streak milikmu")
    async def slash_streak_list(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "streak list")

    @streak_group.command(name="top", description="Lihat podium Top Streak server")
    async def slash_streak_top(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "streak top")

    @streak_group.command(name="restore", description="Pulihkan streak yang padam")
    @app_commands.describe(partner="Partner streak")
    async def slash_streak_restore(interaction: discord.Interaction, partner: discord.Member):
        await _run_prefix_command(interaction, "streak restore", partner)

    @streak_group.command(name="putus", description="Hentikan streak dengan partner")
    @app_commands.describe(partner="Partner streak")
    async def slash_streak_putus(interaction: discord.Interaction, partner: discord.Member):
        await _run_prefix_command(interaction, "streak putus", partner)

    tree.add_command(streak_group)

    # =========================================
    # COMMUNITY & UTILITY
    # =========================================

    @tree.command(name="afk", description="Set status AFK dengan alasan")
    @app_commands.describe(alasan="Alasan AFK (opsional)")
    async def slash_afk(interaction: discord.Interaction, alasan: str = "Sedang AFK"):
        await _run_prefix_command(interaction, "afk", alasan=alasan)

    @tree.command(name="suggest", description="Kirim saran, laporan bug, atau masukan developer")
    @app_commands.describe(saran="Kosongkan untuk membuka form modern (kategori & gambar), atau ketik langsung")
    async def slash_suggest(interaction: discord.Interaction, saran: str | None = None):
        if saran is not None and saran.strip():
            return await _run_prefix_command(interaction, "suggest", saran=saran)
        if interaction.guild is None:
            return await interaction.response.send_message(
                "❌ Perintah ini hanya dapat digunakan di dalam server.", ephemeral=True
            )
        from community import SuggestionModal
        await interaction.response.send_modal(SuggestionModal())

    @tree.command(name="poll", description="Buat polling voting di channel")
    @app_commands.describe(pertanyaan="Pertanyaan voting", opsi="Pilihan jawaban dipisahkan tanda | (contoh: Ya | Tidak)")
    async def slash_poll(interaction: discord.Interaction, pertanyaan: str, opsi: str):
        await _run_prefix_command(interaction, "poll", konten=f"{pertanyaan.strip()} | {opsi.strip()}")

    @tree.command(name="pollclose", description="Tutup polling yang sedang berjalan")
    @app_commands.describe(poll_id="ID Poll")
    async def slash_pollclose(interaction: discord.Interaction, poll_id: int):
        await _run_prefix_command(interaction, "pollclose", poll_id)

    @tree.command(name="glist", description="Lihat daftar giveaway aktif di server")
    async def slash_glist(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "glist")

    birthday_group = app_commands.Group(name="birthday", description="Pengingat ulang tahun member")

    @birthday_group.command(name="info", description="Lihat daftar ulang tahun terdekat di server")
    async def slash_birthday_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "birthday")

    @birthday_group.command(name="set", description="Atur tanggal ulang tahunmu (DD-MM)")
    @app_commands.describe(tanggal="Format DD-MM (contoh: 17-08)")
    async def slash_birthday_set(interaction: discord.Interaction, tanggal: str):
        await _run_prefix_command(interaction, "birthday set", tanggal)

    @birthday_group.command(name="remove", description="Hapus data ulang tahunmu")
    async def slash_birthday_remove(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "birthday remove")

    @birthday_group.command(name="channel", description="[Admin] Set channel ucapan ulang tahun")
    @app_commands.describe(channel="Channel ucapan ulang tahun")
    async def slash_birthday_channel(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "birthday channel", channel)

    tree.add_command(birthday_group)

    intro_group = app_commands.Group(name="intro", description="Sistem kartu perkenalan member")

    @intro_group.command(name="isi", description="Isi kartu perkenalan dengan form modern (bisa upload foto)")
    async def slash_intro_isi(interaction: discord.Interaction):
        if interaction.guild is None:
            return await interaction.response.send_message(
                "❌ Perintah ini hanya dapat digunakan di dalam server.", ephemeral=True
            )
        from community import IntroMemberModal
        await interaction.response.send_modal(IntroMemberModal())

    @intro_group.command(name="lihat", description="Lihat kartu intro milikmu atau member lain")
    @app_commands.describe(member="Member yang ingin dilihat (opsional)")
    async def slash_intro_lihat(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "intro lihat", member)

    @intro_group.command(name="set", description="[Admin] Set channel intro member")
    @app_commands.describe(channel="Channel intro")
    async def slash_intro_set(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "intro set", channel)

    @intro_group.command(name="send", description="[Admin] Kirim panel tombol Isi Intro ke channel")
    @app_commands.describe(channel="Channel tujuan (opsional)")
    async def slash_intro_send(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        await _run_prefix_command(interaction, "intro send", channel)

    @intro_group.command(name="auto", description="[Admin] Aktif/nonaktifkan auto intro saat member join")
    @app_commands.choices(mode=[app_commands.Choice(name="ON", value="on"), app_commands.Choice(name="OFF", value="off")])
    async def slash_intro_auto(interaction: discord.Interaction, mode: str):
        await _run_prefix_command(interaction, "intro auto", mode)

    @intro_group.command(name="sticky", description="[Admin] Aktif/nonaktifkan sticky panel intro")
    @app_commands.choices(mode=[app_commands.Choice(name="ON", value="on"), app_commands.Choice(name="OFF", value="off")])
    async def slash_intro_sticky(interaction: discord.Interaction, mode: str):
        await _run_prefix_command(interaction, "intro sticky", mode)

    tree.add_command(intro_group)

    ticket_group = app_commands.Group(name="ticket", description="Perintah di dalam channel ticket")

    @ticket_group.command(name="info", description="Lihat informasi penggunaan ticket")
    async def slash_ticket_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "ticket")

    @ticket_group.command(name="close", description="Tutup ticket saat ini")
    async def slash_ticket_close(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "ticket close")

    @ticket_group.command(name="add", description="Tambahkan member ke ticket ini")
    @app_commands.describe(member="Member yang ditambahkan")
    async def slash_ticket_add(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "ticket add", member)

    @ticket_group.command(name="remove", description="Keluarkan member dari ticket ini")
    @app_commands.describe(member="Member yang dikeluarkan")
    async def slash_ticket_remove(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "ticket remove", member)

    tree.add_command(ticket_group)

    tempvoice_group = app_commands.Group(name="tempvoice", description="Voice channel sementara otomatis")

    @tempvoice_group.command(name="name", description="Ubah nama Temp Voice milikmu")
    @app_commands.describe(nama="Nama voice channel baru")
    async def slash_tv_name(interaction: discord.Interaction, nama: str):
        await _run_prefix_command(interaction, "tempvoice name", nama=nama)

    @tempvoice_group.command(name="limit", description="Atur batas jumlah user di Temp Voice milikmu")
    @app_commands.describe(jumlah="Batas jumlah user (0 = tanpa batas)")
    async def slash_tv_limit(interaction: discord.Interaction, jumlah: app_commands.Range[int, 0, 99]):
        await _run_prefix_command(interaction, "tempvoice limit", jumlah)

    @tempvoice_group.command(name="lock", description="Kunci Temp Voice milikmu")
    async def slash_tv_lock(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "tempvoice lock")

    @tempvoice_group.command(name="unlock", description="Buka kunci Temp Voice milikmu")
    async def slash_tv_unlock(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "tempvoice unlock")

    @tempvoice_group.command(name="setup", description="[Admin] Aktifkan Temp Voice (auto-buat folder jika kosong)")
    @app_commands.describe(channel="Voice channel lobby (opsional, kosongkan untuk auto-buat kategori & lobby)")
    async def slash_tv_setup(interaction: discord.Interaction, channel: discord.VoiceChannel | None = None):
        if channel is not None:
            await _run_prefix_command(interaction, "tempvoice setup", channel)
        else:
            await _run_prefix_command(interaction, "tempvoice setup")

    @tempvoice_group.command(name="off", description="[Admin] Nonaktifkan Temp Voice")
    async def slash_tv_off(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "tempvoice off")

    tree.add_command(tempvoice_group)

    sc_group = app_commands.Group(name="serverconfig", description="[Admin] Smart Server Setup & Bot Control Center")

    @sc_group.command(name="status", description="[Admin] Lihat status konfigurasi channel server")
    async def slash_sc_status(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "serverconfig status")

    @sc_group.command(name="setup", description="[Admin] Setup otomatis semua fitur atau fitur tertentu")
    @app_commands.describe(fitur="all, bot_control, tempvoice, intro, stock, welcome, ticket, boss_event, suggestion, update_ann, birthday")
    async def slash_sc_setup(interaction: discord.Interaction, fitur: str = "all"):
        await _run_prefix_command(interaction, "serverconfig setup", fitur)

    @sc_group.command(name="repair", description="[Admin] Perbaiki hanya konfigurasi channel yang rusak")
    async def slash_sc_repair(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "serverconfig repair")

    tree.add_command(sc_group)

    # =========================================
    # ADMIN & OWNER SERVER COMMANDS
    # =========================================

    voicerole_group = app_commands.Group(
        name="voicerole",
        description="[Admin] Atur label role pada Voice Log (Owner, Head Admin, Admin, dll)",
        default_permissions=discord.Permissions(administrator=True),
    )

    @voicerole_group.command(name="list", description="Lihat daftar label Voice Log di server ini")
    async def slash_vr_list(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "voicerole")

    @voicerole_group.command(name="set", description="Atur label kustom Voice Log untuk member")
    @app_commands.describe(member="Member yang diatur", role_title="Label (contoh: Owner, Head Admin, Admin, VIP)")
    async def slash_vr_set(interaction: discord.Interaction, member: discord.Member, role_title: str):
        await _run_prefix_command(interaction, "voicerole set", str(member.id), *role_title.split())

    @voicerole_group.command(name="owner", description="Tandai member sebagai Owner di Voice Log")
    async def slash_vr_owner(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "voicerole owner", member)

    @voicerole_group.command(name="headadmin", description="Tandai member sebagai Head Admin di Voice Log")
    async def slash_vr_headadmin(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "voicerole headadmin", member)

    @voicerole_group.command(name="admin", description="Tandai member sebagai Admin di Voice Log")
    async def slash_vr_admin(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "voicerole admin", member)

    @voicerole_group.command(name="remove", description="Hapus label khusus Voice Log milik member")
    async def slash_vr_remove(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "voicerole remove", member)

    tree.add_command(voicerole_group)

    lr_group = app_commands.Group(
        name="levelreward",
        description="[Admin] Atur hadiah role otomatis berdasarkan level",
        default_permissions=discord.Permissions(administrator=True),
    )

    @lr_group.command(name="list", description="Lihat daftar level reward saat ini")
    async def slash_lr_list(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "levelreward")

    @lr_group.command(name="set", description="Set role hadiah untuk level tertentu")
    async def slash_lr_set(interaction: discord.Interaction, level: int, role: discord.Role):
        await _run_prefix_command(interaction, "levelreward set", level, role)

    @lr_group.command(name="remove", description="Hapus hadiah role pada level tertentu")
    async def slash_lr_remove(interaction: discord.Interaction, level: int):
        await _run_prefix_command(interaction, "levelreward remove", level)

    tree.add_command(lr_group)

    @tree.command(name="gstart", description="[Admin] Mulai giveaway baru")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(durasi="Durasi (contoh: 10m, 1h, 2d)", pemenang="Jumlah pemenang (1-20)", hadiah="Hadiah giveaway")
    async def slash_gstart(interaction: discord.Interaction, durasi: str, pemenang: app_commands.Range[int, 1, 20], hadiah: str):
        await _run_prefix_command(interaction, "gstart", durasi, pemenang, hadiah=hadiah)

    @tree.command(name="gend", description="[Admin] Akhiri giveaway lebih awal")
    @app_commands.default_permissions(administrator=True)
    async def slash_gend(interaction: discord.Interaction, giveaway_id: str):
        await _run_prefix_command(interaction, "gend", giveaway_id)

    @tree.command(name="greroll", description="[Admin] Kocok ulang pemenang giveaway")
    @app_commands.default_permissions(administrator=True)
    async def slash_greroll(interaction: discord.Interaction, giveaway_id: str):
        await _run_prefix_command(interaction, "greroll", giveaway_id)

    @tree.command(name="autodetect", description="[Dev] Atur auto-moderasi kata toxic")
    @app_commands.default_permissions(administrator=True)
    @app_commands.choices(mode=[
        app_commands.Choice(name="Status", value="status"),
        app_commands.Choice(name="ON", value="on"),
        app_commands.Choice(name="OFF", value="off"),
    ])
    async def slash_autodetect(interaction: discord.Interaction, mode: str = "status"):
        await _run_prefix_command(interaction, "autodetect", mode or "status")

    @tree.command(name="modstats", description="[Dev] Lihat statistik moderasi server")
    @app_commands.default_permissions(administrator=True)
    async def slash_modstats(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "modstats")

    @tree.command(name="strikes", description="[Dev] Lihat jumlah strike toxic member")
    @app_commands.default_permissions(administrator=True)
    async def slash_strikes(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "strikes", member)

    @tree.command(name="modhistory", description="[Dev] Lihat riwayat log moderasi")
    @app_commands.default_permissions(administrator=True)
    async def slash_modhistory(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "modhistory", member)

    @tree.command(name="resetstrike", description="[Dev] Reset strike toxic member")
    @app_commands.default_permissions(administrator=True)
    async def slash_resetstrike(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "resetstrike", member)

    @tree.command(name="buildserver", description="[Admin] Bangun struktur channel/role server otomatis")
    @app_commands.default_permissions(administrator=True)
    async def slash_buildserver(interaction: discord.Interaction, template: str = "komunitas", style: str = "cyber"):
        await _run_prefix_command(interaction, "buildserver", template or "komunitas", style or "cyber")

    @tree.command(name="stylechannels", description="[Admin] Terapkan gaya dekorasi ke nama channel server")
    @app_commands.default_permissions(administrator=True)
    async def slash_stylechannels(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stylechannels")

    ss_group = app_commands.Group(
        name="serverstats",
        description="[Admin] Live counter jumlah member, online, dan voice",
        default_permissions=discord.Permissions(administrator=True),
    )

    @ss_group.command(name="setup", description="Pasang panel live server stats")
    async def slash_ss_setup(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "serverstats setup")

    @ss_group.command(name="off", description="Nonaktifkan live server stats")
    async def slash_ss_off(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "serverstats off")

    tree.add_command(ss_group)

    sg_admin_group = app_commands.Group(
        name="suggestadmin",
        description="[Admin] Kelola kotak saran server",
        default_permissions=discord.Permissions(administrator=True),
    )

    @sg_admin_group.command(name="channel", description="Set channel kotak saran")
    async def slash_sga_ch(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "suggestadmin channel", channel)

    @sg_admin_group.command(name="approve", description="Setujui saran berdasarkan ID")
    async def slash_sga_app(interaction: discord.Interaction, suggestion_id: int, catatan: str = "Disetujui"):
        await _run_prefix_command(interaction, "suggestadmin approve", suggestion_id, catatan=catatan)

    @sg_admin_group.command(name="reject", description="Tolak saran berdasarkan ID")
    async def slash_sga_rej(interaction: discord.Interaction, suggestion_id: int, catatan: str = "Ditolak"):
        await _run_prefix_command(interaction, "suggestadmin reject", suggestion_id, catatan=catatan)

    tree.add_command(sg_admin_group)

    uc_group = app_commands.Group(
        name="updatechannel",
        description="[Admin] Pengaturan channel pengumuman update",
        default_permissions=discord.Permissions(administrator=True),
    )

    @uc_group.command(name="set", description="Set channel pengumuman update")
    async def slash_uc_set(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "updatechannel set", channel)

    @uc_group.command(name="off", description="Nonaktifkan channel pengumuman update")
    async def slash_uc_off(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "updatechannel off")

    @uc_group.command(name="test", description="Kirim tes pengumuman ke update channel")
    async def slash_uc_test(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "updatechannel test")

    tree.add_command(uc_group)

    class _AnnouncementModal(discord.ui.Modal, title="Announcement"):
        def __init__(self, author_can_everyone: bool):
            super().__init__(timeout=600)
            self._author_can_everyone = author_can_everyone

            self.channel_select = discord.ui.ChannelSelect(
                custom_id="aether:ann:channel",
                placeholder="Select a channel",
                channel_types=[discord.ChannelType.text, discord.ChannelType.news],
                min_values=1,
                max_values=1,
                required=True,
            )
            self.add_item(discord.ui.Label(
                text="Channel",
                description="Pilih channel tujuan pengumuman",
                component=self.channel_select,
            ))

            self.message_input = discord.ui.TextInput(
                custom_id="aether:ann:message",
                style=discord.TextStyle.paragraph,
                placeholder="Server emoji: type :emojiname: (contoh :party:)",
                max_length=3500,
                required=False,
            )
            self.add_item(discord.ui.Label(
                text="Message",
                description="Opsional jika menambahkan gambar",
                component=self.message_input,
            ))

            self.image_upload = discord.ui.FileUpload(
                custom_id="aether:ann:image",
                min_values=0,
                max_values=1,
                required=False,
            )
            self.add_item(discord.ui.Label(
                text="Image (optional)",
                description="Pilih gambar dari galeri / file (maks. 20 MB)",
                component=self.image_upload,
            ))

            self.links_input = discord.ui.TextInput(
                custom_id="aether:ann:links",
                style=discord.TextStyle.paragraph,
                placeholder="Baca selengkapnya | https://contoh.com",
                max_length=1500,
                required=False,
            )
            self.add_item(discord.ui.Label(
                text="Link buttons (optional)",
                description="Satu per baris: Judul | https://link (maks. 10)",
                component=self.links_input,
            ))

            self.ping_select = discord.ui.Select(
                custom_id="aether:ann:ping",
                placeholder="No",
                min_values=1,
                max_values=1,
                required=True,
                options=[
                    discord.SelectOption(label="No", value="no", default=True),
                    discord.SelectOption(label="Yes (@everyone)", value="yes"),
                ],
            )
            self.add_item(discord.ui.Label(
                text="Ping @everyone?",
                description="Mention semua member saat pengumuman dikirim",
                component=self.ping_select,
            ))

        async def on_submit(self, interaction: discord.Interaction):
            if interaction.guild is None:
                return await interaction.response.send_message(
                    "❌ Form ini hanya bisa dipakai di dalam server.", ephemeral=True
                )
            await interaction.response.defer(ephemeral=True)

            raw_msg = (self.message_input.value or "").strip()
            uploads = list(self.image_upload.values or [])
            if not raw_msg and not uploads:
                return await interaction.followup.send(
                    "❌ Isi **Message** atau unggah minimal 1 **Image** terlebih dahulu.", ephemeral=True
                )

            picked = self.channel_select.values[0] if self.channel_select.values else None
            if picked is None:
                return await interaction.followup.send("❌ Channel tujuan belum dipilih.", ephemeral=True)
            target_ch = interaction.guild.get_channel(picked.id)
            if target_ch is None:
                try:
                    target_ch = await interaction.guild.fetch_channel(picked.id)
                except discord.HTTPException as err:
                    return await interaction.followup.send(f"❌ Gagal mengakses channel: {err}", ephemeral=True)

            # Parse tombol link (maks. 10, format: Judul | https://link)
            view: discord.ui.View | None = None
            raw_links = (self.links_input.value or "").strip()
            if raw_links:
                link_view = discord.ui.View(timeout=None)
                added = 0
                for line in raw_links.splitlines():
                    line = line.strip()
                    if not line or "|" not in line:
                        continue
                    label_txt, url_txt = line.split("|", 1)
                    label_txt = label_txt.strip()[:80]
                    url_txt = url_txt.strip()
                    if label_txt and url_txt.startswith(("https://", "http://")) and len(url_txt) <= 512:
                        link_view.add_item(discord.ui.Button(label=label_txt, url=url_txt, style=discord.ButtonStyle.link))
                        added += 1
                        if added >= 10:
                            break
                if added > 0:
                    view = link_view

            # Siapkan file gambar (batas 20 MB)
            file_to_send: discord.File | None = None
            if uploads:
                att = uploads[0]
                if getattr(att, "size", 0) > 20 * 1024 * 1024:
                    return await interaction.followup.send(
                        "❌ Ukuran gambar melebihi batas **20 MB**.", ephemeral=True
                    )
                try:
                    img_bytes = await att.read()
                    file_to_send = discord.File(io.BytesIO(img_bytes), filename=att.filename or "image.png")
                except discord.HTTPException as err:
                    return await interaction.followup.send(f"❌ Gagal membaca gambar: {err}", ephemeral=True)

            # Cek izin ping @everyone
            want_ping = bool(self.ping_select.values and self.ping_select.values[0] == "yes")
            do_ping = want_ping and self._author_can_everyone
            content = "@everyone" if do_ping else None
            allowed = discord.AllowedMentions(everyone=True) if do_ping else discord.AllowedMentions.none()

            # Kirim pengumuman
            send_kw: dict = {"allowed_mentions": allowed}
            if content:
                send_kw["content"] = content
            if raw_msg:
                emb = discord.Embed(
                    description=raw_msg,
                    color=discord.Color.from_rgb(138, 92, 246),
                )
                if interaction.guild.icon:
                    emb.set_footer(text=interaction.guild.name, icon_url=interaction.guild.icon.url)
                else:
                    emb.set_footer(text=interaction.guild.name)
                if file_to_send is not None and (file_to_send.filename or "").lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
                    emb.set_image(url=f"attachment://{file_to_send.filename}")
                send_kw["embed"] = emb
            if file_to_send is not None:
                send_kw["file"] = file_to_send
            if view is not None:
                send_kw["view"] = view

            try:
                await target_ch.send(**send_kw)
            except discord.HTTPException as err:
                return await interaction.followup.send(
                    f"❌ Gagal mengirim pengumuman ke {target_ch.mention}: {err}", ephemeral=True
                )

            note = f"✅ Pengumuman berhasil dikirim ke {target_ch.mention}!"
            if want_ping and not do_ping:
                note += "\n⚠️ Ping `@everyone` dilewati karena kamu tidak memiliki izin **Mention Everyone**."
            await interaction.followup.send(note, ephemeral=True)

    @tree.command(name="announce", description="[Admin] Buat pengumuman dengan form modern (pilih channel, gambar, link button)")
    @app_commands.default_permissions(manage_guild=True)
    async def slash_announce(interaction: discord.Interaction):
        if interaction.guild is None:
            return await interaction.response.send_message(
                "❌ Perintah ini hanya bisa digunakan di dalam server.", ephemeral=True
            )
        perms = interaction.permissions
        is_owner = interaction.user.id == int(OWNER_USER_ID)
        if not (is_owner or perms.administrator or perms.manage_guild):
            return await interaction.response.send_message(
                "⛔ Kamu butuh izin **Manage Server** atau **Administrator** untuk menggunakan `/announce`.",
                ephemeral=True,
            )
        can_everyone = is_owner or perms.administrator or perms.mention_everyone
        await interaction.response.send_modal(_AnnouncementModal(author_can_everyone=can_everyone))

    @tree.command(name="announceupdate", description="[Admin] Kirim pengumuman update ke channel update server")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(judul="Judul pengumuman", isi="Isi pengumuman")
    async def slash_announceupdate(interaction: discord.Interaction, judul: str, isi: str):
        await _run_prefix_command(interaction, "announceupdate", pesan=f"{judul.strip()} | {isi.strip()}")

    welcome_group = app_commands.Group(
        name="welcome",
        description="[Admin] Pengaturan sambutan member baru",
        default_permissions=discord.Permissions(administrator=True),
    )

    @welcome_group.command(name="info", description="Lihat status pengaturan welcome")
    async def slash_wc_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "welcome")

    @welcome_group.command(name="channel", description="Set channel welcome")
    async def slash_wc_ch(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "welcome channel", channel)

    @welcome_group.command(name="toggle", description="Aktif/nonaktifkan welcome")
    async def slash_wc_toggle(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "welcome toggle")

    @welcome_group.command(name="image", description="Aktif/nonaktifkan gambar banner welcome")
    async def slash_wc_img(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "welcome image")

    @welcome_group.command(name="message", description="Ubah teks pesan welcome")
    async def slash_wc_msg(interaction: discord.Interaction, message: str):
        await _run_prefix_command(interaction, "welcome message", message=message)

    @welcome_group.command(name="preview", description="Preview tampilan pesan welcome")
    async def slash_wc_prev(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "welcome preview")

    tree.add_command(welcome_group)

    goodbye_group = app_commands.Group(
        name="goodbye",
        description="[Admin] Pengaturan pesan perpisahan member keluar",
        default_permissions=discord.Permissions(administrator=True),
    )

    @goodbye_group.command(name="info", description="Lihat status pengaturan goodbye")
    async def slash_gb_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "goodbye")

    @goodbye_group.command(name="channel", description="Set channel goodbye")
    async def slash_gb_ch(interaction: discord.Interaction, channel: discord.TextChannel):
        await _run_prefix_command(interaction, "goodbye channel", channel)

    @goodbye_group.command(name="toggle", description="Aktif/nonaktifkan goodbye")
    async def slash_gb_toggle(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "goodbye toggle")

    @goodbye_group.command(name="image", description="Aktif/nonaktifkan gambar banner goodbye")
    async def slash_gb_img(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "goodbye image")

    @goodbye_group.command(name="message", description="Ubah teks pesan goodbye")
    async def slash_gb_msg(interaction: discord.Interaction, message: str):
        await _run_prefix_command(interaction, "goodbye message", message=message)

    @goodbye_group.command(name="preview", description="Preview tampilan pesan goodbye")
    async def slash_gb_prev(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "goodbye preview")

    tree.add_command(goodbye_group)

    stock_group = app_commands.Group(name="stock", description="Bursa saham dinamis AETH Stock Market")

    @stock_group.command(name="market", description="Lihat harga saham terkini yang bergerak berdasarkan aktivitas server")
    async def slash_stock_market(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stock")

    @stock_group.command(name="chart", description="Lihat grafik pergerakan harga saham real-time")
    @app_commands.describe(kode="Kode saham yang ingin dilihat grafiknya")
    @app_commands.choices(kode=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_stock_chart(interaction: discord.Interaction, kode: str = "AETH"):
        await _run_prefix_command(interaction, "stock chart", kode)

    @stock_group.command(name="buy", description="Beli lembar saham")
    @app_commands.describe(kode="Kode saham", jumlah="Jumlah lembar saham")
    @app_commands.choices(kode=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_stock_buy(interaction: discord.Interaction, kode: str, jumlah: int):
        await _run_prefix_command(interaction, "stock buy", kode, jumlah)

    @stock_group.command(name="sell", description="Jual lembar saham")
    @app_commands.describe(kode="Kode saham", jumlah="Jumlah lembar atau 'all'")
    @app_commands.choices(kode=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_stock_sell(interaction: discord.Interaction, kode: str, jumlah: str):
        await _run_prefix_command(interaction, "stock sell", kode, jumlah)

    @stock_group.command(name="portfolio", description="Lihat portofolio saham milikmu atau member lain")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_stock_portfolio(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "stock portfolio", member)

    @stock_group.command(name="top", description="Lihat peringkat Top Traders pemilik saham terbesar")
    async def slash_stock_top(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stock top")

    @stock_group.command(name="dividend", description="Klaim dividen saham harian 1.5% dari portofolio")
    async def slash_stock_dividend(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stock dividend")

    @stock_group.command(name="channel", description="[Admin] Atur channel broadcast FOMO saham")
    @app_commands.describe(channel="Channel pengumuman atau kosongkan untuk cek status")
    async def slash_stock_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        if channel is None:
            await _run_prefix_command(interaction, "stock channel")
        else:
            await _run_prefix_command(interaction, "stock channel", str(channel.id))

    @stock_group.command(name="testalert", description="[Admin/Dev] Kirim tes broadcast FOMO saham")
    async def slash_stock_testalert(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stock testalert")

    @stock_group.command(name="limit", description="Pasang Target Jual Otomatis saham")
    @app_commands.describe(kode="Kode saham", target_harga="Harga target jual", jumlah="Jumlah lembar atau 'all'")
    @app_commands.choices(kode=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_stock_limit(interaction: discord.Interaction, kode: str, target_harga: int, jumlah: str = "all"):
        await _run_prefix_command(interaction, "stock limit", kode, target_harga, jumlah)

    @stock_group.command(name="limits", description="Lihat daftar order Target Jual Otomatis milikmu")
    async def slash_stock_limits(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "stock limits")

    @stock_group.command(name="cancel", description="Batalkan order Target Jual Otomatis berdasarkan ID")
    @app_commands.describe(order_id="ID order limit yang ingin dibatalkan")
    async def slash_stock_cancel(interaction: discord.Interaction, order_id: int):
        await _run_prefix_command(interaction, "stock cancel", order_id)

    tree.add_command(stock_group)

    trade_group = app_commands.Group(name="trade", description="Eksekusi jual/beli saham & cek portofolio")

    @trade_group.command(name="buy", description="Beli lembar saham")
    @app_commands.describe(symbol="Kode saham", amount="Jumlah lembar saham")
    @app_commands.choices(symbol=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_trade_buy(interaction: discord.Interaction, symbol: str, amount: int):
        await _run_prefix_command(interaction, "trade buy", symbol, amount)

    @trade_group.command(name="sell", description="Jual lembar saham & hitung profit/loss")
    @app_commands.describe(symbol="Kode saham", amount="Jumlah lembar atau 'all'")
    @app_commands.choices(symbol=[
        app_commands.Choice(name="AETH — Aether Core Index", value="AETH"),
        app_commands.Choice(name="VOX — Vox Voice Corp", value="VOX"),
        app_commands.Choice(name="CHAOS — Chaos Gaming Ltd", value="CHAOS"),
        app_commands.Choice(name="LOVE — Eternal Ring Co.", value="LOVE"),
    ])
    async def slash_trade_sell(interaction: discord.Interaction, symbol: str, amount: str):
        await _run_prefix_command(interaction, "trade sell", symbol, amount)

    @trade_group.command(name="portfolio", description="Lihat portofolio saham & profit/loss")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_trade_portfolio(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "trade portfolio", member)

    @trade_group.command(name="top", description="Lihat peringkat Top Traders pemilik saham terbesar")
    async def slash_trade_top(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "trade top")

    @trade_group.command(name="dividend", description="Klaim dividen saham harian 1.5% dari portofolio")
    async def slash_trade_dividend(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "trade dividend")

    tree.add_command(trade_group)

    @tree.command(name="badges", description="Lihat daftar Achievement & Badges milikmu atau member lain")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_badges(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "badges", member)

    @tree.command(name="contract", description="Lihat & klaim misi kontrak mingguan (Weekly Hunting Contracts)")
    async def slash_contract(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "contract")

    fish_group = app_commands.Group(name="fish", description="Memancing ikan dengan sistem Skill, Tiering Rod & Rarity")

    @fish_group.command(name="cast", description="Lempar kail untuk memancing ikan")
    async def slash_fish_cast(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "fish")

    @fish_group.command(name="bag", description="Lihat tas ikan dan estimasi harga jual di Shop")
    @app_commands.describe(member="Member yang ingin dicek (opsional)")
    async def slash_fish_bag(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "fish bag", member)

    @fish_group.command(name="rod", description="Lihat daftar joran atau beli tier tertentu")
    @app_commands.describe(kode_joran="Kode joran yang ingin dibeli (opsional)")
    @app_commands.choices(kode_joran=[
        app_commands.Choice(name="Carbon Rod (35K)", value="carbon"),
        app_commands.Choice(name="Pro Cyber Rod (125K)", value="pro"),
        app_commands.Choice(name="Mythic Leviathan Rod (450K)", value="mythic"),
        app_commands.Choice(name="Celestial Abyss Rod (1M)", value="celestial"),
        app_commands.Choice(name="Quantum Aether Rod (2.5M)", value="quantum"),
        app_commands.Choice(name="Aether Sovereign Rod (5M)", value="sovereign"),
    ])
    async def slash_fish_rod(interaction: discord.Interaction, kode_joran: str | None = None):
        await _run_prefix_command(interaction, "fish rod", kode_joran)

    @fish_group.command(name="upgrade", description="Upgrade joran pancing ke tier berikutnya")
    async def slash_fish_upgrade(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "fish rod", "upgrade")

    @fish_group.command(name="sell", description="Jual seluruh hasil pancing di tas ke Shop")
    async def slash_fish_sell(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "fish sell")

    @fish_group.command(name="repair", description="Perbaiki Ketahanan Joran pancing yang aus/rusak")
    async def slash_fish_repair(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "fish repair")

    tree.add_command(fish_group)

    @tree.command(name="setprefix", description="Atur custom prefix bot untuk server ini (Admin/Dev)")
    @app_commands.describe(prefix_baru="Prefix baru 1-5 karakter (atau 'reset' untuk kembali ke '!')")
    async def slash_setprefix(interaction: discord.Interaction, prefix_baru: str | None = None):
        await _run_prefix_command(interaction, "setprefix", prefix_baru)

    @tree.command(name="museum", description="Lihat & kelola Museum Pribadi koleksi ikan langka")
    @app_commands.describe(member="Member yang museumnya ingin dilihat (opsional)")
    async def slash_museum(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "museum", member)

    @tree.command(name="barter", description="Ajak member lain untuk barter/trade Cash, Ikan, atau Item Shop")
    @app_commands.describe(member="Member yang ingin diajak barter")
    async def slash_barter(interaction: discord.Interaction, member: discord.Member):
        await _run_prefix_command(interaction, "barter", member)

    @tree.command(name="status", description="Lihat live telemetry bot, ping, uptime, cuaca laut & config server")
    async def slash_status(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "status")

    @tree.command(name="topmuseum", description="Lihat leaderboard kurator museum ikan terbaik")
    async def slash_topmuseum(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "topmuseum")

    @tree.command(name="lelang", description="Lelang ikan langka atau lihat daftar lelang aktif")
    @app_commands.describe(
        ikan="Nama/kode ikan (atau 'list' untuk lihat lelang aktif)",
        harga_awal="Harga awal bid (opsional jika list)",
        durasi_menit="Durasi lelang dalam menit (default 10)",
    )
    async def slash_lelang(
        interaction: discord.Interaction,
        ikan: str = "list",
        harga_awal: str | None = None,
        durasi_menit: int = 10,
    ):
        if ikan.strip().casefold() == "list" or not harga_awal:
            await _run_prefix_command(interaction, "lelang", "list")
        else:
            await _run_prefix_command(interaction, "lelang", ikan, harga_awal, durasi_menit)

    @tree.command(name="audit", description="[Admin/Dev] Lihat log audit transaksi mencurigakan (Anti-Cheat)")
    @app_commands.describe(member="Member yang ingin diaudit (opsional)")
    async def slash_audit(interaction: discord.Interaction, member: discord.Member | None = None):
        await _run_prefix_command(interaction, "audit", member)

    @tree.command(name="rep", description="Berikan +1 Reputasi harian kepada member lain")
    @app_commands.describe(member="Member yang ingin diberi reputasi", catatan="Catatan singkat (opsional)")
    async def slash_rep(interaction: discord.Interaction, member: discord.Member, catatan: str | None = None):
        if catatan:
            await _run_prefix_command(interaction, "rep", member, catatan=catatan)
        else:
            await _run_prefix_command(interaction, "rep", member)

    # World Boss berjalan otomatis oleh sistem setiap jam 13:00 & 20:00 WIB (durasi 30 menit).

    turnamen_group = app_commands.Group(name="turnamen", description="Turnamen Mancing Server berhadiah AETH Cash")

    @turnamen_group.command(name="info", description="Lihat klasemen turnamen mancing aktif atau Hall of Fame")
    async def slash_turnamen_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "turnamen")

    @turnamen_group.command(name="start", description="[Admin/Dev] Mulai Turnamen Mancing Server")
    @app_commands.describe(durasi_menit="Durasi turnamen dalam menit (5-180, default 15)", hadiah="Total Hadiah AETH Cash (default 50000)")
    async def slash_turnamen_start(interaction: discord.Interaction, durasi_menit: int = 15, hadiah: int = 50000):
        await _run_prefix_command(interaction, "turnamen start", durasi_menit, hadiah)

    tree.add_command(turnamen_group)

    clan_group = app_commands.Group(name="clan", description="Sistem Clan / Guild Server AETH")

    @clan_group.command(name="info", description="Lihat info Clan kamu atau cara bergabung")
    async def slash_clan_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "clan")

    @clan_group.command(name="create", description="Buat Clan baru (biaya 15.000 AETH)")
    @app_commands.describe(tag="TAG Clan 2-5 huruf/angka", nama="Nama Clan")
    async def slash_clan_create(interaction: discord.Interaction, tag: str, nama: str):
        await _run_prefix_command(interaction, "clan create", tag, nama=nama)

    @clan_group.command(name="join", description="Gabung ke Clan yang sudah ada")
    @app_commands.describe(tag="TAG Clan yang ingin dimasuki")
    async def slash_clan_join(interaction: discord.Interaction, tag: str):
        await _run_prefix_command(interaction, "clan join", tag)

    @clan_group.command(name="leave", description="Keluar dari Clan saat ini")
    async def slash_clan_leave(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "clan leave")

    @clan_group.command(name="deposit", description="Setor AETH Cash ke Brankas Clan")
    @app_commands.describe(jumlah="Jumlah AETH Cash (maks 80.000)")
    async def slash_clan_deposit(interaction: discord.Interaction, jumlah: int):
        await _run_prefix_command(interaction, "clan deposit", jumlah)

    @clan_group.command(name="top", description="Lihat Leaderboard Clan terkuat di server")
    async def slash_clan_top(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "clan top")

    tree.add_command(clan_group)

    pass_group = app_commands.Group(name="pass", description="Season Pass Bulanan AETH")

    @pass_group.command(name="info", description="Lihat progres & daftar hadiah Season Pass bulan ini")
    async def slash_pass_info(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "pass")

    @pass_group.command(name="claim", description="Klaim hadiah Season Pass yang sudah terbuka")
    async def slash_pass_claim(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "pass claim")

    tree.add_command(pass_group)

    @tree.command(name="records", description="Lihat Papan Rekor tertinggi di server")
    async def slash_records(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "records")

    @tree.command(name="title", description="Lihat & pasang Gelar (Title) dari pencapaianmu ke !profile & Kartu ATM")
    async def slash_title(interaction: discord.Interaction):
        await _run_prefix_command(interaction, "title")

    logger.info("Slash commands registered onto bot.tree")
