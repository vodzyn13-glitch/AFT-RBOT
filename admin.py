from core import *


# =========================================
# CENTRALIZED AUTHORIZATION GUARD (DEV / OWNER)
# =========================================

async def _ensure_dev_interaction(interaction: discord.Interaction, owner_only: bool = False) -> bool:
    """Re-verify numeric Owner/Developer ID on every interactive View/Modal callback."""
    uid = getattr(getattr(interaction, "user", None), "id", None)
    ok = is_owner_id(uid) if owner_only else is_developer_id(uid)
    if not ok:
        msg = (
            "🔒 Akses ditolak. Fitur ini khusus Owner ΛΞTHERBØT."
            if owner_only
            else "🔒 Akses ditolak. Fitur ini khusus Developer ΛΞTHERBØT."
        )
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass
        return False
    return True

# =========================================
# ADMIN ECONOMY COMMANDS
# =========================================

@bot.group(name="econadmin", invoke_without_command=True, hidden=True)
@is_developer()
async def econadmin(ctx):
    """Panel admin ekonomi AETH Cash."""
    embed = make_econ_embed(
        "🔐 ECONOMY ADMIN CONSOLE",
        (
            "Perintah manajemen saldo AETH Cash (khusus Developer):\n\n"
            "`!econadmin panel` — tampilkan panel ini\n"
            "`!econadmin add @user <jumlah>` (alias: `addmoney`)\n"
            "`!econadmin remove @user <jumlah>` (alias: `removemoney`)\n"
            "`!econadmin set @user <jumlah>` (alias: `setbalance`)"
        ),
        color=ECON_COLOR_DARK
    )
    await ctx.send(embed=embed)


@econadmin.command(name="panel", hidden=True)
@is_developer()
async def econadmin_panel(ctx):
    """Panel admin ekonomi AETH Cash (terpusat)."""
    return await econadmin.callback(ctx)


@econadmin.command(name="add", hidden=True)
@is_developer()
async def econadmin_add(ctx, member: discord.Member, jumlah: str):
    """Alias terpusat untuk !econadmin addmoney."""
    return await econadmin_addmoney.callback(ctx, member, jumlah)


@econadmin.command(name="remove", hidden=True)
@is_developer()
async def econadmin_remove(ctx, member: discord.Member, jumlah: str):
    """Alias terpusat untuk !econadmin removemoney."""
    return await econadmin_removemoney.callback(ctx, member, jumlah)


@econadmin.command(name="set", hidden=True)
@is_developer()
async def econadmin_set(ctx, member: discord.Member, jumlah: str):
    """Alias terpusat untuk !econadmin setbalance."""
    return await econadmin_setbalance.callback(ctx, member, jumlah)


@econadmin.command(name="addmoney", hidden=True)
@is_developer()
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
    gid = str(ctx.guild.id) if ctx.guild else None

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


@econadmin.command(name="removemoney", hidden=True)
@is_developer()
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
    gid = str(ctx.guild.id) if ctx.guild else None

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


@econadmin.command(name="setbalance", hidden=True)
@is_developer()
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
    gid = str(ctx.guild.id) if ctx.guild else None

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
    if ctx.guild is None:
        return await ctx.send("❌ Perintah ini harus dijalankan di dalam server, bukan di DM.")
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
            "`!announceupdate <Judul | Isi>` — kirim pengumuman khusus server ini (Admin/Owner)"
        ),
        color=ECON_COLOR_PRIMARY
    )
    await ctx.send(embed=embed)


@updatechannel.command(name="set")
@is_admin_or_owner()
async def updatechannel_set(ctx, channel: discord.TextChannel = None):
    """Atur channel tujuan pengumuman update ΛΞTHERBØT."""
    if ctx.guild is None:
        return await ctx.send("❌ Perintah ini harus dijalankan di dalam server, bukan di DM.")
    target = channel or ctx.channel
    me = ctx.guild.me
    if me is None or not target.permissions_for(me).send_messages or not target.permissions_for(me).embed_links:
        msg = f"Bot tidak memiliki izin **Send Messages** / **Embed Links** di {target.mention}."
        try:
            return await send_econ_error(ctx, msg)
        except discord.Forbidden:
            return await ctx.send(f"❌ {msg}")

    set_update_channel(ctx.guild.id, target.id, enabled=True)
    embed = make_econ_embed(
        "📢 CHANNEL UPDATE DIATUR",
        f"Pengumuman update ΛΞTHERBØT akan dikirim ke {target.mention}.",
        color=ECON_COLOR_ACCENT
    )
    try:
        await ctx.send(embed=embed)
    except discord.Forbidden:
        await ctx.send(f"📢 Channel pengumuman update diatur ke {target.mention} (izin Embed Links tidak aktif di channel ini).")


@updatechannel.command(name="off")
@is_admin_or_owner()
async def updatechannel_off(ctx):
    """Nonaktifkan pengumuman update di server ini."""
    if ctx.guild is None:
        return await ctx.send("❌ Perintah ini harus dijalankan di dalam server, bukan di DM.")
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
    if ctx.guild is None:
        return await ctx.send("❌ Perintah ini harus dijalankan di dalam server, bukan di DM.")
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


@bot.command(name="announceupdate", aliases=["announce", "pengumuman"])
@is_admin_or_owner()
async def announceupdate(ctx, *, pesan: str):
    """Kirim pengumuman khusus di server ini saja (per-server, tidak terkirim ke server lain)."""
    if ctx.guild is None:
        return await send_econ_error(
            ctx,
            "Perintah `!announceupdate` hanya untuk pengumuman **per server**.\n"
            "Silakan jalankan perintah ini di dalam server tujuan."
        )

    if "|" in pesan:
        raw_title, raw_body = pesan.split("|", 1)
        title = raw_title.strip() or f"PENGUMUMAN • {ctx.guild.name}"
        body = raw_body.strip()
    else:
        title = f"PENGUMUMAN • {ctx.guild.name}"
        body = pesan.strip()

    if not body:
        return await send_econ_error(ctx, "Isi pengumuman tidak boleh kosong.")

    setting = get_update_channel_setting(ctx.guild.id)
    if not setting or not setting["enabled"] or not setting["channel_id"]:
        return await send_econ_error(
            ctx,
            "Channel pengumuman server ini belum diatur atau nonaktif. Gunakan `!updatechannel set #channel` terlebih dahulu."
        )

    channel = ctx.guild.get_channel(int(setting["channel_id"]))
    if channel is None:
        return await send_econ_error(
            ctx,
            "Channel pengumuman yang tersimpan tidak ditemukan. Atur ulang dengan `!updatechannel set #channel`."
        )

    embed = build_update_embed(title, body, author=ctx.author)
    try:
        await channel.send(embed=embed)
    except discord.HTTPException as err:
        return await send_econ_error(ctx, f"Gagal mengirim pengumuman ke {channel.mention}: `{err}`")

    summary = make_econ_embed(
        "📢 PENGUMUMAN SERVER TERKIRIM",
        f"Pengumuman berhasil dikirim ke {channel.mention} (khusus server **{ctx.guild.name}**).",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=summary)


# =========================================
# OWNER-ONLY MODERATION COMMANDS
# =========================================

@bot.command(name="modstats", hidden=True)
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


@bot.command(name="strikes", hidden=True)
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


@bot.command(name="modhistory", hidden=True)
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


@bot.command(name="resetstrike", hidden=True)
@is_developer()
async def resetstrike(ctx, member: discord.Member):
    with get_db_immediate() as db:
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


class DevServerInspectView(discord.ui.View):
    def __init__(self, guild_id: int):
        super().__init__(timeout=180)
        self.guild_id = guild_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    @discord.ui.button(label="🔗 Buat Invite Darurat (1 Jam)", style=discord.ButtonStyle.primary, row=0)
    async def make_invite(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        guild = bot.get_guild(self.guild_id)
        if guild is None:
            return await interaction.response.send_message("❌ Server tidak ditemukan.", ephemeral=True)
        target_ch = next(
            (c for c in guild.text_channels if c.permissions_for(guild.me).create_instant_invite),
            None,
        )
        if target_ch is None:
            return await interaction.response.send_message("❌ Bot tidak punya izin `Create Instant Invite` di server ini.", ephemeral=True)
        try:
            inv = await target_ch.create_invite(max_age=3600, max_uses=1, reason="Developer Emergency Inspect")
            await interaction.response.send_message(f"🔗 Invite darurat **{guild.name}** (1x pakai, 1 jam):\n{inv.url}", ephemeral=(interaction.guild is not None))
        except Exception as err:
            await interaction.response.send_message(f"❌ Gagal membuat invite: `{err}`", ephemeral=True)

    @discord.ui.button(label="🛡️ Toggle Auto-Detect", style=discord.ButtonStyle.secondary, row=0)
    async def toggle_ad(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        new_st = not is_auto_detect_enabled(self.guild_id)
        set_auto_detect(self.guild_id, new_st)
        lbl = "🟢 AKTIF" if new_st else "🔴 NONAKTIF"
        await interaction.response.send_message(f"🛡️ Auto-Detect untuk server `{self.guild_id}` diubah menjadi **{lbl}**.", ephemeral=(interaction.guild is not None))


class DevServerInspectModal(discord.ui.Modal, title="🔍 Inspeksi Detail Server"):
    server_id = discord.ui.TextInput(
        label="Server ID",
        placeholder="Masukkan ID server numerik",
        max_length=24,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        try:
            gid = int(self.server_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Server ID harus berupa angka.", ephemeral=True)
        guild = bot.get_guild(gid)
        if guild is None:
            return await interaction.response.send_message(f"❌ Bot tidak berada di server `{gid}`.", ephemeral=True)

        owner_str = f"{guild.owner} (`{guild.owner_id}`)" if guild.owner else f"`{guild.owner_id}`"
        pref = get_guild_prefix(gid)
        mode_str = "✨ Full Mode" if is_full_feature_enabled(gid) else "⚪ Standard Mode"
        ad_str = "🟢 ON" if is_auto_detect_enabled(gid) else "🔴 OFF"
        bl_str = "🚫 BLACKLISTED" if is_server_blacklisted(gid) else "🟢 Aman"
        up_row = get_update_channel_setting(gid)
        up_ch = f"<#{up_row['channel_id']}> ({'ON' if up_row['enabled'] else 'OFF'})" if up_row and up_row["channel_id"] else "Belum diatur"

        embed = discord.Embed(
            title=f"🔍 SNAPSHOT SERVER • {guild.name}",
            description=(
                f"{UI_DIVIDER}\n"
                f"• **Server ID:** `{guild.id}`\n"
                f"• **Owner:** {owner_str}\n"
                f"• **Total Member:** `{guild.member_count}`\n"
                f"• **Channel Teks / Voice:** `{len(guild.text_channels)}` / `{len(guild.voice_channels)}`\n"
                f"• **Prefix Aktif:** `{pref}`\n"
                f"• **Mode Fitur:** {mode_str}\n"
                f"• **Auto-Detect Toxic:** {ad_str}\n"
                f"• **Status Blacklist:** {bl_str}\n"
                f"• **Channel Update:** {up_ch}\n"
                f"{UI_DIVIDER}"
            ),
            color=discord.Color.from_rgb(56, 189, 248),
            timestamp=now_utc(),
        )
        await interaction.response.send_message(embed=embed, view=DevServerInspectView(gid), ephemeral=(interaction.guild is not None))


class DevSendMessageModal(discord.ui.Modal, title="✉️ Kirim Pesan Atas Nama Bot"):
    channel_id = discord.ui.TextInput(
        label="Channel ID Tujuan",
        placeholder="Masukkan ID channel teks tujuan",
        max_length=24,
        required=True,
    )
    pesan = discord.ui.TextInput(
        label="Isi Pesan",
        style=discord.TextStyle.paragraph,
        placeholder="Tulis pesan yang ingin dikirim bot ke channel tersebut...",
        max_length=1800,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        try:
            cid = int(self.channel_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Channel ID harus berupa angka.", ephemeral=True)
        ch = bot.get_channel(cid)
        if ch is None:
            try:
                ch = await bot.fetch_channel(cid)
            except Exception:
                ch = None
        if ch is None or not hasattr(ch, "send"):
            return await interaction.response.send_message(f"❌ Channel `{cid}` tidak ditemukan atau tidak bisa dikirimi pesan.", ephemeral=True)
        try:
            await ch.send(self.pesan.value.strip())
            g_name = getattr(getattr(ch, "guild", None), "name", "DM")
            await interaction.response.send_message(f"✅ Pesan berhasil dikirim ke **#{getattr(ch, 'name', cid)}** ({g_name}).", ephemeral=(interaction.guild is not None))
        except Exception as err:
            await interaction.response.send_message(f"❌ Gagal mengirim pesan: `{err}`", ephemeral=True)


class DevLeaveConfirmView(discord.ui.View):
    def __init__(self, guild_id: int, guild_name: str):
        super().__init__(timeout=60)
        self.guild_id = guild_id
        self.guild_name = guild_name

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    @discord.ui.button(label="✅ Ya, Keluar dari Server", style=discord.ButtonStyle.danger, row=0)
    async def confirm_leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        guild = bot.get_guild(self.guild_id)
        if guild is None:
            return await interaction.response.edit_message(content="❌ Bot sudah tidak berada di server itu.", view=None)
        await guild.leave()
        await interaction.response.edit_message(content=f"🚪 Bot berhasil keluar dari **{self.guild_name}** (`{self.guild_id}`).", view=None)

    @discord.ui.button(label="✖️ Batal", style=discord.ButtonStyle.secondary, row=0)
    async def cancel_leave(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.edit_message(content="Dibatalkan.", view=None)


class DevLeaveGuildModal(discord.ui.Modal, title="🚪 Keluar dari Server (Leave Guild)"):
    server_id = discord.ui.TextInput(
        label="Server ID Target",
        placeholder="Masukkan ID server yang ingin ditinggalkan bot",
        max_length=24,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        try:
            gid = int(self.server_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ Server ID harus berupa angka.", ephemeral=True)
        guild = bot.get_guild(gid)
        if guild is None:
            return await interaction.response.send_message(f"❌ Bot tidak berada di server `{gid}`.", ephemeral=True)
        await interaction.response.send_message(
            f"⚠️ Yakin ingin menyuruh ΛΞTHERBØT keluar dari **{guild.name}** (`{gid}`, `{guild.member_count}` member)?",
            view=DevLeaveConfirmView(gid, guild.name),
            ephemeral=(interaction.guild is not None),
        )


class DevUserQuickFixView(discord.ui.View):
    def __init__(self, target_user_id: int):
        super().__init__(timeout=180)
        self.target_user_id = int(target_user_id)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    @discord.ui.button(label="🎣 Reset CD Fish", style=discord.ButtonStyle.secondary, row=0)
    async def reset_fish_cd(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        uid = str(self.target_user_id)
        with get_db_immediate() as db:
            db.execute("UPDATE fish_profiles SET last_fish_at = NULL, updated_at = ? WHERE user_id = ?", (now_utc().isoformat(), uid))
        await interaction.response.send_message(f"✅ Jeda Pakai mancing untuk `{uid}` berhasil direset.", ephemeral=(interaction.guild is not None))

    @discord.ui.button(label="🎁 Reset CD Daily", style=discord.ButtonStyle.secondary, row=0)
    async def reset_daily_cd(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        uid = str(self.target_user_id)
        with get_db_immediate() as db:
            db.execute("DELETE FROM economy_cooldowns WHERE user_id = ? AND command_name = 'daily'", (uid,))
        await interaction.response.send_message(f"✅ Jeda Pakai `!daily` untuk `{uid}` berhasil direset.", ephemeral=(interaction.guild is not None))

    @discord.ui.button(label="🔧 Full Ketahanan Joran", style=discord.ButtonStyle.success, row=0)
    async def fix_rod_dur(self, interaction: discord.Interaction, button: discord.ui.Button):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        uid = str(self.target_user_id)
        with get_db_immediate() as db:
            fp = db.execute("SELECT rod_key FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
            if not fp:
                return await interaction.response.send_message(f"ℹ️ User `{uid}` belum memiliki profil mancing.", ephemeral=True)
            rk = fp["rod_key"] if fp["rod_key"] in FISH_RODS else "basic"
            max_dur = int(FISH_RODS[rk]["max_durability"])
            db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (max_dur, now_utc().isoformat(), uid))
        await interaction.response.send_message(f"✅ Ketahanan Joran **{FISH_RODS[rk]['name']}** milik `{uid}` dipulihkan ke `{max_dur}/{max_dur}`.", ephemeral=(interaction.guild is not None))


class DevServerListView(discord.ui.View):
    PER_PAGE = 8

    def __init__(self, page: int = 0):
        super().__init__(timeout=180)
        self.page = max(0, int(page))
        self._sync_nav()

    def _guilds_sorted(self):
        return sorted(bot.guilds, key=lambda g: g.member_count or 0, reverse=True)

    def _sync_nav(self):
        self.clear_items()
        guilds = self._guilds_sorted()
        total_pages = max(1, (len(guilds) + self.PER_PAGE - 1) // self.PER_PAGE)
        self.page = max(0, min(self.page, total_pages - 1))

        prev_btn = discord.ui.Button(label="◀️ Prev", style=discord.ButtonStyle.secondary, disabled=(self.page <= 0), row=0)
        prev_btn.callback = self._on_prev
        self.add_item(prev_btn)

        next_btn = discord.ui.Button(label="▶️ Next", style=discord.ButtonStyle.secondary, disabled=(self.page >= total_pages - 1), row=0)
        next_btn.callback = self._on_next
        self.add_item(next_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    async def _on_prev(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        self.page -= 1
        self._sync_nav()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_next(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        self.page += 1
        self._sync_nav()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    def build_embed(self) -> discord.Embed:
        guilds = self._guilds_sorted()
        total_pages = max(1, (len(guilds) + self.PER_PAGE - 1) // self.PER_PAGE)
        start = self.page * self.PER_PAGE
        chunk = guilds[start:start + self.PER_PAGE]
        lines = []
        for idx, g in enumerate(chunk, start=start + 1):
            bl = "🚫" if is_server_blacklisted(g.id) else "🟢"
            mode = "Full" if is_full_feature_enabled(g.id) else "Std"
            pref = get_guild_prefix(g.id)
            lines.append(
                f"{bl} **`#{idx}` {discord.utils.escape_markdown(g.name)}**\n"
                f"　└ ID: `{g.id}` • Member: `{g.member_count}` • Prefix: `{pref}` • Mode: **{mode}**"
            )
        embed = discord.Embed(
            title=f"📋 DAFTAR SERVER ΛΞTHERBØT ({len(guilds)})",
            description=(f"{UI_DIVIDER}\n" + ("\n".join(lines) if lines else "Tidak ada server.") + f"\n{UI_DIVIDER}"),
            color=discord.Color.from_rgb(56, 189, 248),
            timestamp=now_utc(),
        )
        embed.set_footer(text=f"Halaman {self.page + 1}/{total_pages} • Diurutkan berdasarkan jumlah member")
        return embed


class DevUserLookupModal(discord.ui.Modal, title="🔎 Remote Lookup Data Member"):
    user_id = discord.ui.TextInput(
        label="User ID Member",
        placeholder="Masukkan Discord User ID",
        max_length=24,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        try:
            uid_int = int(self.user_id.value.strip())
        except ValueError:
            return await interaction.response.send_message("❌ User ID harus berupa angka.", ephemeral=True)
        uid = str(uid_int)
        with get_db() as db:
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            fp = db.execute("SELECT rod_key, skill_level, total_caught, durability FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
            mus_rows = db.execute("SELECT fish_key, qty FROM user_fish_museum WHERE user_id = ? AND qty > 0", (uid,)).fetchall()
            clan_row = db.execute("SELECT c.tag, c.name FROM clan_members cm JOIN clans c ON c.id = cm.clan_id WHERE cm.user_id = ? LIMIT 1", (uid,)).fetchone()
            streak_cnt = int(db.execute("SELECT COUNT(*) FROM pair_streaks WHERE (user1_id = ? OR user2_id = ?) AND streak_count > 0", (uid, uid)).fetchone()[0] or 0)
            rep_cnt = int(db.execute("SELECT COUNT(*) FROM user_reputations WHERE target_user_id = ?", (uid,)).fetchone()[0] or 0)
            bag_cnt = int(db.execute("SELECT COALESCE(SUM(qty), 0) FROM fish_inventory WHERE user_id = ? AND qty > 0", (uid,)).fetchone()[0] or 0)

        w = int(acc["wallet"] or 0) if acc else 0
        b = int(acc["bank"] or 0) if acc else 0
        mus_qty = sum(int(r["qty"] or 0) for r in mus_rows)
        mus_val = sum(int(FISH_SPECIES.get(r["fish_key"], {}).get("price", 0)) * int(r["qty"] or 0) for r in mus_rows)
        eq_t = get_user_equipped_title(uid_int)
        t_str = f"{eq_t['emoji']} {eq_t['label']}" if eq_t else "Tidak ada"
        clan_str = f"[{clan_row['tag']}] {clan_row['name']}" if clan_row else "Tidak ada"
        rod_str = f"{fp['rod_key']} (Lv.{fp['skill_level']} • {fp['total_caught']} ikan • Ketahanan {fp['durability']})" if fp else "Belum mancing"

        usr = bot.get_user(uid_int)
        uname = str(usr) if usr else f"User #{uid}"
        embed = discord.Embed(
            title=f"🔎 REMOTE LOOKUP • {uname}",
            description=(
                f"{UI_DIVIDER}\n"
                f"• **User ID:** `{uid}`\n"
                f"• **Wallet:** **{format_cash(w)}** | **Bank:** **{format_cash(b)}**\n"
                f"• **Total Kekayaan:** **{format_cash(w + b)}**\n"
                f"• **Mancing:** `{rod_str}`\n"
                f"• **Tas Ikan:** `{bag_cnt}` ekor | **Museum:** `{mus_qty}` ikan ({format_cash(mus_val)})\n"
                f"• **Clan:** {clan_str} | **Gelar:** {t_str}\n"
                f"• **Streak Aktif:** `{streak_cnt}` pasangan | **Reputasi:** `+{rep_cnt}`\n"
                f"{UI_DIVIDER}"
            ),
            color=discord.Color.from_rgb(168, 85, 247),
            timestamp=now_utc(),
        )
        await interaction.response.send_message(embed=embed, view=DevUserQuickFixView(uid_int), ephemeral=(interaction.guild is not None))


class DevGlobalBroadcastModal(discord.ui.Modal, title="📢 Broadcast Global ΛΞTHERBØT"):
    judul = discord.ui.TextInput(
        label="Judul Pengumuman",
        placeholder="Contoh: Update Sistem & Maintenance",
        max_length=100,
        required=True,
    )
    isi = discord.ui.TextInput(
        label="Isi Pengumuman",
        style=discord.TextStyle.paragraph,
        placeholder="Tulis isi pengumuman yang akan dikirim ke semua server...",
        max_length=1800,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer.", ephemeral=True)
        await interaction.response.defer(ephemeral=(interaction.guild is not None))

        rows = get_all_enabled_update_channels()
        if not rows:
            return await interaction.followup.send("Belum ada server yang mengaktifkan channel update (`!updatechannel set`).", ephemeral=(interaction.guild is not None))

        embed = discord.Embed(
            title=f"📢 {self.judul.value.strip()}",
            description=f"{self.isi.value.strip()}\n{UI_DIVIDER}",
            color=discord.Color.from_rgb(139, 92, 246),
            timestamp=now_utc(),
        )
        embed.set_footer(text=f"ΛΞTHERBØT • GLOBAL BROADCAST • Oleh {OWNER_USERNAME}")

        sent_ok = 0
        sent_fail = 0
        for row in rows:
            gid = int(row["guild_id"])
            cid = int(row["channel_id"])
            if is_server_blacklisted(gid):
                continue
            guild = bot.get_guild(gid)
            if guild is None:
                sent_fail += 1
                continue
            ch = guild.get_channel(cid)
            if ch is None:
                sent_fail += 1
                continue
            try:
                await ch.send(embed=embed)
                sent_ok += 1
            except Exception:
                sent_fail += 1

        report = make_econ_embed(
            "📢 BROADCAST GLOBAL SELESAI",
            f"✅ Terkirim: **{sent_ok} server**\n⚠️ Gagal / tidak ada akses: **{sent_fail} server**",
            ECON_COLOR_PRIMARY,
        )
        await interaction.followup.send(embed=report, ephemeral=(interaction.guild is not None))


class DevConsoleView(discord.ui.View):
    def __init__(self, current_guild_id: int | None = None, page: str = "overview"):
        super().__init__(timeout=300)
        self.current_guild_id = current_guild_id
        self.page = page if page in ("overview", "server", "system", "shortcuts") else "overview"
        self._sync_buttons()

    def _make_page_btn(self, page_key: str, label: str, row: int = 0):
        btn = discord.ui.Button(
            label=label,
            style=discord.ButtonStyle.primary if self.page == page_key else discord.ButtonStyle.secondary,
            row=row,
        )
        async def _cb(interaction: discord.Interaction):
            if int(interaction.user.id) != int(OWNER_USER_ID):
                return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
            self.page = page_key
            self._sync_buttons()
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
        btn.callback = _cb
        return btn

    def _sync_buttons(self):
        self.clear_items()
        # Row 0: Navigasi Kategori / Halaman
        self.add_item(self._make_page_btn("overview", "🏠 Overview", row=0))
        self.add_item(self._make_page_btn("server", "🌐 Server & Aman", row=0))
        self.add_item(self._make_page_btn("system", "🛠️ Kontrol & Sistem", row=0))
        self.add_item(self._make_page_btn("shortcuts", "⌨️ Shortcut", row=0))

        # Row 1-2: Tombol Aksi Sesuai Halaman Aktif
        if self.page == "overview":
            btn_stability = discord.ui.Button(label="🛡️ Stability & Backup", style=discord.ButtonStyle.success, row=1)
            btn_stability.callback = self._on_stability_check
            self.add_item(btn_stability)

            btn_stats = discord.ui.Button(label="📊 Status Sistem", style=discord.ButtonStyle.secondary, row=1)
            btn_stats.callback = self._on_sys_stats
            self.add_item(btn_stats)

            btn_srvlist = discord.ui.Button(label="📋 Daftar Server", style=discord.ButtonStyle.primary, row=1)
            btn_srvlist.callback = self._on_server_list
            self.add_item(btn_srvlist)

        elif self.page == "server":
            btn_remote = discord.ui.Button(label="🎛️ Kontrol Server & Bot", style=discord.ButtonStyle.primary, row=1)
            btn_remote.callback = self._on_remote
            self.add_item(btn_remote)

            btn_settings = discord.ui.Button(label="⚙️ Pengaturan Server (DM)", style=discord.ButtonStyle.primary, row=1)
            btn_settings.callback = self._on_dev_settings
            self.add_item(btn_settings)

            btn_bl = discord.ui.Button(label="🚫 Daftar Blacklist", style=discord.ButtonStyle.secondary, row=2)
            btn_bl.callback = self._on_blacklist_list
            self.add_item(btn_bl)

            m_on = is_maintenance_mode()
            btn_maint = discord.ui.Button(
                label="🛠️ Maintenance: ON" if m_on else "🛠️ Maintenance: OFF",
                style=discord.ButtonStyle.danger if m_on else discord.ButtonStyle.secondary,
                row=2,
            )
            btn_maint.callback = self._on_toggle_maintenance
            self.add_item(btn_maint)

            btn_bcast = discord.ui.Button(label="📢 Broadcast Global", style=discord.ButtonStyle.success, row=2)
            btn_bcast.callback = self._on_global_broadcast
            self.add_item(btn_bcast)

            btn_inspect = discord.ui.Button(label="🔍 Inspeksi Server", style=discord.ButtonStyle.secondary, row=1)
            btn_inspect.callback = self._on_inspect_server
            self.add_item(btn_inspect)

            btn_sendmsg = discord.ui.Button(label="✉️ Kirim Pesan Bot", style=discord.ButtonStyle.secondary, row=1)
            btn_sendmsg.callback = self._on_send_bot_msg
            self.add_item(btn_sendmsg)

            btn_leave = discord.ui.Button(label="🚪 Keluar Server", style=discord.ButtonStyle.danger, row=2)
            btn_leave.callback = self._on_leave_guild
            self.add_item(btn_leave)

        elif self.page == "system":
            dp_on = is_dev_privacy_enabled()
            btn_priv = discord.ui.Button(
                label="🔒 Dev Privacy: ON" if dp_on else "🔓 Dev Privacy: OFF",
                style=discord.ButtonStyle.success if dp_on else discord.ButtonStyle.secondary,
                row=1,
            )
            btn_priv.callback = self._on_toggle_dev_privacy
            self.add_item(btn_priv)

            btn_time = discord.ui.Button(label="⏱️ Atur Jam / Level", style=discord.ButtonStyle.secondary, row=1)
            btn_time.callback = self._on_time_level
            self.add_item(btn_time)

            btn_syncslash = discord.ui.Button(label="🔄 Sync Slash Cmd", style=discord.ButtonStyle.primary, row=1)
            btn_syncslash.callback = self._on_sync_slash
            self.add_item(btn_syncslash)

            btn_sync = discord.ui.Button(label="🔥 Sync Emoji Api & Cincin", style=discord.ButtonStyle.secondary, row=2)
            btn_sync.callback = self._on_sync_emojis
            self.add_item(btn_sync)

            btn_stability = discord.ui.Button(label="🛡️ Stability & Backup", style=discord.ButtonStyle.success, row=2)
            btn_stability.callback = self._on_stability_check
            self.add_item(btn_stability)

            btn_lookup = discord.ui.Button(label="🔎 Lookup User ID", style=discord.ButtonStyle.primary, row=2)
            btn_lookup.callback = self._on_user_lookup
            self.add_item(btn_lookup)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    async def _on_server_list(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        v = DevServerListView(page=0)
        await interaction.response.send_message(embed=v.build_embed(), view=v, ephemeral=(interaction.guild is not None))

    async def _on_sync_slash(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.defer(ephemeral=(interaction.guild is not None))
        try:
            synced = await bot.tree.sync()
            await interaction.followup.send(f"✅ Sinkronisasi selesai: **{len(synced)}** Slash Command aktif.", ephemeral=(interaction.guild is not None))
        except Exception as err:
            await interaction.followup.send(f"❌ Gagal sync slash command: `{err}`", ephemeral=(interaction.guild is not None))

    async def _on_inspect_server(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.send_modal(DevServerInspectModal())

    async def _on_send_bot_msg(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.send_modal(DevSendMessageModal())

    async def _on_leave_guild(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.send_modal(DevLeaveGuildModal())

    async def _on_user_lookup(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak.", ephemeral=True)
        await interaction.response.send_modal(DevUserLookupModal())

    async def _on_global_broadcast(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        await interaction.response.send_modal(DevGlobalBroadcastModal())

    async def _on_toggle_dev_privacy(self, interaction: discord.Interaction):
        if int(interaction.user.id) != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        set_dev_privacy_enabled(not is_dev_privacy_enabled())
        self._sync_buttons()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    def build_embed(self) -> discord.Embed:
        m_txt = "🔴 **ON** (Terkunci)" if is_maintenance_mode() else "🟢 **OFF** (Normal)"
        dp_txt = "🔒 **ON** (Privat)" if is_dev_privacy_enabled() else "🔓 **OFF** (Publik)"
        bl_count = len(_BLACKLISTED_GUILDS_CACHE)
        page_titles = {
            "overview": "⌘ DEVELOPER CONSOLE • OVERVIEW",
            "server": "⌘ DEVELOPER CONSOLE • SERVER & KEAMANAN",
            "system": "⌘ DEVELOPER CONSOLE • KONTROL & SISTEM",
            "shortcuts": "⌘ DEVELOPER CONSOLE • SHORTCUT PERINTAH",
        }

        if self.page == "overview":
            desc = (
                f"Selamat datang, **{OWNER_USERNAME}**.\n"
                f"Panel khusus Developer (`OWNER_USER_ID` only — aktif di **DM & Server**).\n"
                f"{UI_DIVIDER}\n"
                f"**📡 RINGKASAN STATUS BOT**\n"
                f"• **Total Server:** `{len(bot.guilds)}` server\n"
                f"• **Server Blacklist:** `{bl_count}` server\n"
                f"• **Maintenance Mode:** {m_txt}\n"
                f"• **Dev Privacy Mode:** {dp_txt}\n"
                f"• **Latensi / Ping:** `{round(bot.latency * 1000)} ms`\n"
                f"{UI_DIVIDER}\n"
                f"Pilih kategori di baris tombol paling atas untuk berpindah halaman."
            )
            embed = discord.Embed(title=page_titles[self.page], description=desc, color=discord.Color.dark_purple(), timestamp=now_utc())
            embed.set_footer(text="Halaman 1/4 • Overview • PRIVATE DEVELOPER CONSOLE")
            return embed

        if self.page == "server":
            desc = (
                f"Kelola server, akses bot, blacklist, dan mode maintenance langsung dari DM.\n"
                f"{UI_DIVIDER}\n"
                f"• **🎛️ Kontrol Server & Bot** — remote kontrol / kick bot / manajemen server\n"
                f"• **⚙️ Pengaturan Server (DM)** — ubah mode Full Feature & setting server\n"
                f"• **🚫 Daftar Blacklist** — lihat `{bl_count}` server yang diblokir\n"
                f"• **🛠️ Maintenance Mode** — saat ini {m_txt}\n"
                f"• **📢 Broadcast Global** — kirim pengumuman ke semua channel update server\n"
                f"{UI_DIVIDER}"
            )
            embed = discord.Embed(title=page_titles[self.page], description=desc, color=discord.Color.from_rgb(88, 101, 242), timestamp=now_utc())
            embed.set_footer(text="Halaman 2/4 • Server & Keamanan • PRIVATE DEVELOPER CONSOLE")
            return embed

        if self.page == "system":
            desc = (
                f"Atur privasi akun Developer, jam voice/level, sinkronisasi emoji, dan audit sistem.\n"
                f"{UI_DIVIDER}\n"
                f"• **🔒 Dev Privacy Mode** — saat ini {dp_txt}\n"
                f"• **⏱️ Atur Jam / Level** — set manual durasi voice & level member\n"
                f"• **🔥 Sync Emoji Api & Cincin** — sinkron ulang custom application emoji\n"
                f"• **🛡️ Stability & Backup** — cek kesehatan modul, SQLite & backup DB\n"
                f"{UI_DIVIDER}"
            )
            embed = discord.Embed(title=page_titles[self.page], description=desc, color=discord.Color.from_rgb(16, 185, 129), timestamp=now_utc())
            embed.set_footer(text="Halaman 3/4 • Kontrol & Sistem • PRIVATE DEVELOPER CONSOLE")
            return embed

        desc = (
            f"Daftar perintah rahasia Developer (dikelompokkan per kategori).\n"
            f"{UI_DIVIDER}\n"
            f"**🌐 Server & Keamanan**\n"
            f"`!dmcontrol [id]` • `!devsettings [id]` • `!fullfeature` • `!blacklistserver <id>` • `!unblacklistserver <id>`\n"
            f"{UI_DIVIDER}\n"
            f"**🛠️ Privasi, Waktu & Level**\n"
            f"`!devprivacy [on/off]` • `!econadmin` • `!settime` • `!addtime` • `!setlevel [@user] <lvl>`\n"
            f"{UI_DIVIDER}\n"
            f"**📊 Diagnostik & Sistem**\n"
            f"`!dev` • `!devcheck` • `!syncfire` • `!resetleaderboard` • `!announceupdate`\n"
            f"{UI_DIVIDER}"
        )
        embed = discord.Embed(title=page_titles[self.page], description=desc, color=discord.Color.from_rgb(168, 85, 247), timestamp=now_utc())
        embed.set_footer(text="Halaman 4/4 • Shortcut Perintah • PRIVATE DEVELOPER CONSOLE")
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


    async def _on_dev_settings(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
        if not guilds:
            return await interaction.response.send_message("Bot belum berada di server mana pun.", ephemeral=True)
        default_guild = bot.get_guild(self.current_guild_id) if self.current_guild_id else guilds[0]
        if default_guild is None:
            default_guild = guilds[0]
        view = DevSettingsView(interaction.user.id, default_guild)
        await interaction.response.send_message(embed=view.build_embed(), view=view, ephemeral=(interaction.guild is not None))



    async def _on_stability_check(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        await interaction.response.defer(ephemeral=(interaction.guild is not None))
        from dev_diagnostics import run_full_diagnostics, DevDiagnosticView
        pages = await run_full_diagnostics(bot, interaction.guild, auto_backup=True)
        dview = DevDiagnosticView(bot, interaction.user.id, pages)
        await interaction.followup.send(embed=pages[0], view=dview, ephemeral=(interaction.guild is not None))

    async def _on_sync_emojis(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        await interaction.response.defer(ephemeral=(interaction.guild is not None))
        from streak_emojis import sync_streak_application_emojis
        synced = await sync_streak_application_emojis(bot, force=True)
        await interaction.followup.send(
            f"✅ **Sinkronisasi Emoji Selesai!** `{len(synced)}` emotikon animasi (Api Streak + Api Beku + Cincin Nikah) aktif.",
            ephemeral=(interaction.guild is not None),
        )


@bot.group(name="dev", aliases=["developer"], invoke_without_command=True, hidden=True)
@is_developer()
async def developer_console(ctx):
    """[Developer Private] Panel kontrol Developer terpusat."""
    view = DevConsoleView(ctx.guild.id if ctx.guild else None)
    embed = view.build_embed()
    if ctx.guild is not None:
        try:
            await ctx.author.send(embed=embed, view=view)
            await ctx.send("📩 Panel Developer dikirim ke DM kamu.", delete_after=8)
            return
        except discord.Forbidden:
            return await ctx.send("🔒 DM tertutup. Jalankan `!dev` langsung di DM bot untuk menjaga privasi.", delete_after=10)
    await ctx.send(embed=embed, view=view)


@bot.command(name="settime", hidden=True)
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


@bot.command(name="addtime", hidden=True)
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


@bot.command(name="setlevel", hidden=True)
@is_developer()
async def setlevel(ctx, target_or_level: str, level_arg: int = None):
    if ctx.guild is None:
        return await ctx.send(
            "Gunakan perintah ini di server tempat bot aktif."
        )

    if level_arg is None:
        target = ctx.author
        try:
            level = int(target_or_level)
        except ValueError:
            return await ctx.send("Format: `!setlevel <level>` atau `!setlevel @member <level>`")
    else:
        level = int(level_arg)
        try:
            target = await commands.MemberConverter().convert(ctx, target_or_level)
        except commands.BadArgument:
            clean_id = target_or_level.strip("<@!> ")
            if clean_id.isdigit():
                target = ctx.guild.get_member(int(clean_id))
                if target is None:
                    return await ctx.send("❌ Member dengan ID tersebut tidak ditemukan di server ini.")
            else:
                return await ctx.send("❌ Member tidak ditemukan. Contoh: `!setlevel @user 25`")

    if level < 1 or level > 1000000:
        return await ctx.send(
            "Level harus antara 1 sampai 1.000.000."
        )

    set_member_total_seconds(
        target.id,
        ctx.guild.id,
        (level - 1) * SECONDS_PER_LEVEL
    )

    actual_total = get_voice_total(target.id, ctx.guild.id)

    await ctx.send(
        f"🔐 **Developer Level Updated**\n"
        f"Target: {target.mention}\n"
        f"Level sekarang: **{calculate_level(actual_total)}**\n"
        f"Total waktu tersinkronisasi: **{format_time(actual_total)}**"
    )

    logger.warning(
        "OWNER SETLEVEL | actor_id=%s | target_id=%s | level=%s | guild_id=%s",
        ctx.author.id, target.id, level, ctx.guild.id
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
        if str(error) == 'MAINTENANCE_MODE':
            try:
                await ctx.send(embed=make_maintenance_embed())
            except Exception:
                pass
            return
        if str(error) == 'SERVER_BLACKLISTED':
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


@bot.command(name="maintenance", aliases=["maint"], hidden=True)
@is_developer()
async def toggle_maintenance_cmd(ctx, mode: str = None):
    """[Developer] Aktifkan/matikan Mode Maintenance: !maintenance [on|off]"""
    if mode is None:
        new_state = not is_maintenance_mode()
    else:
        m = mode.strip().casefold()
        if m in {"on", "1", "true", "aktif", "nyala"}:
            new_state = True
        elif m in {"off", "0", "false", "mati", "nonaktif"}:
            new_state = False
        else:
            return await ctx.send("Gunakan `!maintenance on` atau `!maintenance off` (atau `!maintenance` untuk toggle).")
    set_maintenance_mode(new_state)
    await ctx.send(
        embed=make_econ_embed(
            "🛠️ MAINTENANCE MODE",
            f"Status Maintenance Global sekarang: **{'🔴 ON (Hanya Developer)' if new_state else '🟢 OFF (Normal)'}**.",
            ECON_COLOR_ACCENT if not new_state else ECON_COLOR_DANGER,
        )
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
        return await send_econ_error(
            ctx,
            "🔒 Hanya Administrator server atau Owner bot yang dapat mengirim pengumuman update."
        )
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
            "🔒 Akses ditolak. Perintah ini khusus Developer ΛΞTHERBØT."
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
# SERVER BLACKLIST COMMANDS (OWNER ONLY)
# =========================================

@bot.command(name="blacklistserver", aliases=["blserver", "serverbl"], hidden=True)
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


@bot.command(name="unblacklistserver", aliases=["unblserver", "serverunbl"], hidden=True)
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


@bot.command(name="blacklistlist", aliases=["bllist", "serverbllist"], hidden=True)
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

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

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

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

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

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)


def _execute_leaderboard_reset(category: str) -> str:
    with get_db_immediate() as db:
        if category == "voice":
            db.execute("DELETE FROM members")
            db.execute("DELETE FROM voice_logs")
            db.execute("DELETE FROM active_voice")
            return "Seluruh data **Voice & Level** (`members`, `voice_logs`, `active_voice`) telah direset."
        if category == "cash":
            db.execute("DELETE FROM economy_accounts")
            db.execute("DELETE FROM economy_transactions")
            db.execute("DELETE FROM economy_cooldowns")
            db.execute("DELETE FROM economy_voice_rewards")
            db.execute("DELETE FROM economy_game_stats")
            return "Seluruh data **AETH Cash & Ekonomi** telah direset."
        if category == "couple":
            db.execute("DELETE FROM marriages")
            return "Seluruh data **Couple / Pernikahan** telah direset."
        if category == "all":
            db.execute("DELETE FROM members")
            db.execute("DELETE FROM voice_logs")
            db.execute("DELETE FROM active_voice")
            db.execute("DELETE FROM economy_accounts")
            db.execute("DELETE FROM economy_transactions")
            db.execute("DELETE FROM economy_cooldowns")
            db.execute("DELETE FROM economy_voice_rewards")
            db.execute("DELETE FROM economy_game_stats")
            db.execute("DELETE FROM marriages")
            return "Seluruh data **SEMUA LEADERBOARD** (Voice, AETH Cash, Couple) telah direset bersih."
    return "Kategori tidak dikenal."


class ResetLeaderboardConfirmView(discord.ui.View):
    def __init__(self, author_id: int, category: str, label: str):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.category = category
        self.label = label

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=True)



    @discord.ui.button(label="✅ Ya, Reset Permanen", style=discord.ButtonStyle.danger)
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_owner_id(interaction.user.id) or interaction.user.id != self.author_id:
            return await interaction.response.send_message("🔒 Hanya Owner ΛΞTHERBØT yang bisa menekan tombol ini.", ephemeral=True)
        summary = _execute_leaderboard_reset(self.category)
        for child in self.children:
            child.disabled = True
        embed = make_econ_embed(
            "🗑️ LEADERBOARD DIRESET",
            summary,
            color=ECON_COLOR_ACCENT,
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="❌ Batal", style=discord.ButtonStyle.secondary)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_owner_id(interaction.user.id) or interaction.user.id != self.author_id:
            return await interaction.response.send_message("🔒 Hanya Owner ΛΞTHERBØT yang bisa menekan tombol ini.", ephemeral=True)
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("❎ RESET DIBATALKAN", "Tidak ada data leaderboard yang dihapus.", ECON_COLOR_DARK),
            view=self,
        )


class ResetLeaderboardMenuButton(discord.ui.Button):
    def __init__(self, author_id: int, category: str, label: str, emoji: str, style: discord.ButtonStyle, row: int = 0):
        super().__init__(label=label, emoji=emoji, style=style, row=row)
        self.author_id = author_id
        self.category = category
        self.cat_label = label

    async def callback(self, interaction: discord.Interaction):
        if not is_owner_id(interaction.user.id) or interaction.user.id != self.author_id:
            return await interaction.response.send_message("🔒 Khusus Owner ΛΞTHERBØT.", ephemeral=True)
        embed = make_econ_embed(
            f"⚠️ KONFIRMASI RESET • {self.cat_label.upper()}",
            f"Yakin ingin menghapus permanen data **{self.cat_label}**?\nTindakan ini tidak dapat dibatalkan!",
            color=ECON_COLOR_ERROR,
        )
        await interaction.response.edit_message(
            embed=embed,
            view=ResetLeaderboardConfirmView(self.author_id, self.category, self.cat_label),
        )


class ResetLeaderboardMenuView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=120)
        self.add_item(ResetLeaderboardMenuButton(author_id, "voice", "Voice & Level", "🎙️", discord.ButtonStyle.secondary, row=0))
        self.add_item(ResetLeaderboardMenuButton(author_id, "cash", "AETH Cash", "💎", discord.ButtonStyle.secondary, row=0))
        self.add_item(ResetLeaderboardMenuButton(author_id, "couple", "Couple", "💑", discord.ButtonStyle.secondary, row=0))
        self.add_item(ResetLeaderboardMenuButton(author_id, "all", "Reset Semua Leaderboard", "🔥", discord.ButtonStyle.danger, row=1))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=True)


@bot.command(name="resetleaderboard", aliases=["resetlb", "clearlb"], hidden=True)
@is_owner()
async def reset_leaderboard_command(ctx):
    """[Developer] Reset data leaderboard (Voice, AETH Cash, Couple, atau Semua)."""
    embed = make_econ_embed(
        "🔐 DEVELOPER • RESET LEADERBOARD",
        (
            "Pilih kategori leaderboard yang ingin direset permanen.\n"
            "Setiap pilihan akan meminta **konfirmasi ulang** sebelum data dihapus."
        ),
        color=ECON_COLOR_DARK,
    )
    await ctx.send(embed=embed, view=ResetLeaderboardMenuView(ctx.author.id))


@bot.command(name="remotebots", aliases=["dmcontrol", "servercontrol", "kickbot"], hidden=True)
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


# =========================================
# DEVELOPER DM SERVER SETTINGS (ON/OFF)
# =========================================

def _get_welcome_flags(guild_id: int) -> tuple[bool, bool]:
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT welcome_enabled, goodbye_enabled FROM welcome_settings WHERE guild_id = ?",
                (str(guild_id),)
            ).fetchone()
        if not row:
            return True, True
        return bool(row["welcome_enabled"]), bool(row["goodbye_enabled"])
    except Exception:
        return True, True


def _set_welcome_flag(guild_id: int, column: str, enabled: bool):
    if column not in {"welcome_enabled", "goodbye_enabled"}:
        return
    with get_db_immediate() as db:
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
        db.execute("INSERT OR IGNORE INTO welcome_settings (guild_id) VALUES (?)", (str(guild_id),))
        db.execute(f"UPDATE welcome_settings SET {column} = ? WHERE guild_id = ?", (int(enabled), str(guild_id)))


class DevSettingsServerSelect(discord.ui.Select):
    def __init__(self, parent_view: "DevSettingsView", guilds: list[discord.Guild], selected_guild_id: int):
        self.parent_view = parent_view
        options = []
        for g in guilds[:25]:
            ad_txt = "AD:ON" if is_auto_detect_enabled(g.id) else "AD:OFF"
            br_txt = "🏷️ON" if is_auto_brand_enabled(g.id) else "🏷️OFF"
            bl_txt = "🚫 BL" if is_server_blacklisted(g.id) else "🟢"
            options.append(discord.SelectOption(
                label=g.name[:100],
                value=str(g.id),
                description=f"{bl_txt} • {ad_txt} • {br_txt} • ID:{g.id}"[:100],
                default=(g.id == selected_guild_id),
            ))
        super().__init__(
            placeholder="Pilih server yang ingin diatur...",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=True)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != int(OWNER_USER_ID):
            return await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
        gid = int(self.values[0])
        guild = bot.get_guild(gid)
        if guild is None:
            return await interaction.response.send_message("❌ Bot sudah tidak berada di server tersebut.", ephemeral=True)
        self.parent_view.guild = guild
        self.parent_view.last_action_note = f"📌 Beralih ke server **{guild.name}**."
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class DevSettingsView(discord.ui.View):
    def __init__(self, author_id: int, guild: discord.Guild):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.guild = guild
        self.last_action_note = ""
        self._refresh_components()

    def _refresh_components(self):
        self.clear_items()
        guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
        if guilds:
            # Pastikan server terpilih tetap ada di dropdown jika >25 server
            top_guilds = guilds[:25]
            if all(g.id != self.guild.id for g in top_guilds):
                top_guilds = [self.guild] + guilds[:24]
            self.add_item(DevSettingsServerSelect(self, top_guilds, self.guild.id))

        ad_on = is_auto_detect_enabled(self.guild.id)
        br_on = is_auto_brand_enabled(self.guild.id)
        wc_on, gb_on = _get_welcome_flags(self.guild.id)
        bl_on = is_server_blacklisted(self.guild.id)
        maint_on = is_maintenance_mode()

        btn_ad = discord.ui.Button(
            label=f"🛡️ Auto Detect: {'ON' if ad_on else 'OFF'}",
            style=discord.ButtonStyle.success if ad_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_ad.callback = self._on_toggle_autodetect
        self.add_item(btn_ad)

        btn_br = discord.ui.Button(
            label=f"🏷️ Nama Server: {'ON' if br_on else 'OFF'}",
            style=discord.ButtonStyle.success if br_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_br.callback = self._on_toggle_autobrand
        self.add_item(btn_br)

        btn_wc = discord.ui.Button(
            label=f"👋 Welcome: {'ON' if wc_on else 'OFF'}",
            style=discord.ButtonStyle.success if wc_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_wc.callback = self._on_toggle_welcome
        self.add_item(btn_wc)

        btn_gb = discord.ui.Button(
            label=f"🚪 Goodbye: {'ON' if gb_on else 'OFF'}",
            style=discord.ButtonStyle.success if gb_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_gb.callback = self._on_toggle_goodbye
        self.add_item(btn_gb)

        btn_bl = discord.ui.Button(
            label=f"🚫 Blacklist: {'ON' if bl_on else 'OFF'}",
            style=discord.ButtonStyle.danger if bl_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_bl.callback = self._on_toggle_blacklist
        self.add_item(btn_bl)

        btn_remote = discord.ui.Button(
            label="🤖 Kontrol Bot Server Ini",
            style=discord.ButtonStyle.primary,
            row=2,
        )
        btn_remote.callback = self._on_open_remote
        self.add_item(btn_remote)

        ff_on = is_full_feature_enabled(self.guild.id)
        btn_ff = discord.ui.Button(
            label=f"✨ Full Fitur: {'ON' if ff_on else 'OFF (Standard)'}",
            style=discord.ButtonStyle.success if ff_on else discord.ButtonStyle.secondary,
            row=2,
        )
        btn_ff.callback = self._on_toggle_full_feature
        self.add_item(btn_ff)

        btn_maint = discord.ui.Button(
            label=f"🛠️ Maintenance Global: {'ON' if maint_on else 'OFF'}",
            style=discord.ButtonStyle.danger if maint_on else discord.ButtonStyle.secondary,
            row=2,
        )
        btn_maint.callback = self._on_toggle_maintenance
        self.add_item(btn_maint)

        btn_refresh = discord.ui.Button(
            label="🔄 Refresh",
            style=discord.ButtonStyle.secondary,
            row=2,
        )
        btn_refresh.callback = self._on_refresh
        self.add_item(btn_refresh)

    def build_embed(self) -> discord.Embed:
        ad_on = is_auto_detect_enabled(self.guild.id)
        br_on = is_auto_brand_enabled(self.guild.id)
        wc_on, gb_on = _get_welcome_flags(self.guild.id)
        ff_on = is_full_feature_enabled(self.guild.id)
        bl_on = is_server_blacklisted(self.guild.id)
        maint_on = is_maintenance_mode()

        desc = (
            f"Pilih server dari dropdown di atas, lalu klik tombol di bawah untuk **ON / OFF** fitur secara langsung dari DM.\n\n"
            f"{UI_DIVIDER}\n"
            f"**Server Terpilih:** {self.guild.name} (`{self.guild.id}`)\n"
            f"**Total Member:** `{self.guild.member_count or 0}` • **Total Server Bot:** `{len(bot.guilds)}`\n"
            f"{UI_DIVIDER}\n"
            f"• ✨ **Mode Fitur Server:** {'🟢 **ON (Full Feature)**' if ff_on else '🟡 **OFF (Standard Mode Only)**'}\n"
            f"• 🛡️ **Auto Detect (Anti-Spam/Link/Toxic):** {'🟢 **ON**' if ad_on else '⚫ **OFF**'}\n"
            f"• 🏷️ **Auto Nama Server (Nickname & Pesan):** {'🟢 **ON**' if br_on else '⚫ **OFF**'}\n"
            f"• 👋 **Welcome Message:** {'🟢 **ON**' if wc_on else '⚫ **OFF**'}\n"
            f"• 🚪 **Goodbye Message:** {'🟢 **ON**' if gb_on else '⚫ **OFF**'}\n"
            f"• 🚫 **Blacklist Server:** {'🔴 **ON (Diblokir)**' if bl_on else '🟢 **OFF (Aman)**'}\n"
            f"• 🛠️ **Maintenance Global:** {'🔴 **ON**' if maint_on else '🟢 **OFF**'}"
        )
        if self.last_action_note:
            desc += f"\n\n**Log Aksi Terakhir:**\n{self.last_action_note}"

        embed = make_econ_embed("⚙️ DEVELOPER SETTINGS • REMOTE SERVER", desc, ECON_COLOR_ACCENT)
        embed.set_footer(text="ΛΞTHERBØT • Khusus Developer (DM & Server Ready)")
        return embed

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _ensure_dev_interaction(interaction, owner_only=False)

    async def _check_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != int(OWNER_USER_ID):
            await interaction.response.send_message("🔒 Akses ditolak. Khusus Developer ΛΞTHERBØT.", ephemeral=True)
            return False
        return True

    async def _on_toggle_autodetect(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        new_state = not is_auto_detect_enabled(self.guild.id)
        set_auto_detect(self.guild.id, new_state)
        self.last_action_note = f"🛡️ **Auto Detect** di **{self.guild.name}** diubah menjadi **{'ON' if new_state else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_autobrand(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        new_state = not is_auto_brand_enabled(self.guild.id)
        set_auto_brand(self.guild.id, new_state)
        ok, nick_note = await sync_bot_guild_nickname(self.guild)
        self.last_action_note = (
            f"🏷️ **Auto Nama Server** di **{self.guild.name}** diubah menjadi **{'ON' if new_state else 'OFF'}**.\n"
            f"{'✅' if ok else '⚠️'} {nick_note}"
        )
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_welcome(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        wc_on, _ = _get_welcome_flags(self.guild.id)
        new_state = not wc_on
        _set_welcome_flag(self.guild.id, "welcome_enabled", new_state)
        self.last_action_note = f"👋 **Welcome Message** di **{self.guild.name}** diubah menjadi **{'ON' if new_state else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_goodbye(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        _, gb_on = _get_welcome_flags(self.guild.id)
        new_state = not gb_on
        _set_welcome_flag(self.guild.id, "goodbye_enabled", new_state)
        self.last_action_note = f"🚪 **Goodbye Message** di **{self.guild.name}** diubah menjadi **{'ON' if new_state else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_blacklist(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        gid_str = str(self.guild.id)
        now_iso = now_utc().isoformat()
        if is_server_blacklisted(self.guild.id):
            with get_db_immediate() as db:
                db.execute("DELETE FROM blacklisted_servers WHERE guild_id = ?", (gid_str,))
            self.last_action_note = f"🟢 **{self.guild.name}** dihapus dari Blacklist."
        else:
            with get_db_immediate() as db:
                db.execute(
                    """INSERT INTO blacklisted_servers (guild_id, guild_name, reason, blacklisted_by, blacklisted_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET guild_name = excluded.guild_name, blacklisted_at = excluded.blacklisted_at""",
                    (gid_str, self.guild.name, "Diblacklist via Developer DM Settings", str(OWNER_USER_ID), now_iso)
                )
                db.execute("DELETE FROM active_voice WHERE guild_id = ?", (gid_str,))
            self.last_action_note = f"🚫 **{self.guild.name}** dimasukkan ke Blacklist."
        load_blacklisted_guilds_cache()
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_full_feature(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        new_state = not is_full_feature_enabled(self.guild.id)
        set_full_feature(self.guild.id, new_state)
        mode_lbl = "ON (Full Feature)" if new_state else "OFF (Standard Mode)"
        self.last_action_note = f"✨ **Full Fitur** di **{self.guild.name}** diubah menjadi **{mode_lbl}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_maintenance(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        new_state = not is_maintenance_mode()
        set_maintenance_mode(new_state)
        self.last_action_note = f"🛠️ **Maintenance Global** diubah menjadi **{'ON' if new_state else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_open_remote(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        if not self.guild.chunked:
            try:
                await self.guild.chunk(cache=True)
            except Exception:
                pass
        view = RemoteBotControlView(self.guild, bots_only=True, page=0)
        await interaction.response.send_message(embed=view.build_embed(), view=view, ephemeral=(interaction.guild is not None))

    async def _on_refresh(self, interaction: discord.Interaction):
        if not await self._check_owner(interaction):
            return
        self.last_action_note = "🔄 Status diperbarui."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)


@bot.command(name="fullfeature", aliases=["modefitur", "standardmode"], hidden=True)
@is_developer()
async def fullfeature_cmd(ctx, status: str = None, guild_id: str = None):
    """[Developer] Atur mode Full Feature ON/OFF (Standard Mode) per server."""
    target_guild = ctx.guild
    if guild_id and guild_id.isdigit():
        target_guild = bot.get_guild(int(guild_id))
    elif status and status.isdigit() and guild_id is None:
        target_guild = bot.get_guild(int(status))
        status = None

    if target_guild is None:
        return await send_econ_error(ctx, "Server target tidak ditemukan. Jalankan di server atau sertakan Server ID.")

    cur = is_full_feature_enabled(target_guild.id)
    if status is None:
        new_state = not cur
    else:
        arg = status.strip().lower()
        if arg in {"on", "1", "true", "full", "enable"}:
            new_state = True
        elif arg in {"off", "0", "false", "standard", "std", "disable"}:
            new_state = False
        else:
            return await send_econ_error(ctx, "Gunakan `!fullfeature on` (Full Feature) atau `!fullfeature off` (Standard Mode).")

    set_full_feature(target_guild.id, new_state)
    mode_txt = "🟢 **ON (Full Feature)** — Semua fitur aktif." if new_state else "🟡 **OFF (Standard Mode)** — Hanya fitur dasar (Voice, Profile, Moderasi, Utilitas)."
    await ctx.send(embed=make_econ_embed(
        f"✨ MODE FITUR • {target_guild.name}",
        f"Status server **{target_guild.name}** (`{target_guild.id}`):\n{mode_txt}",
        ECON_COLOR_ACCENT if new_state else ECON_COLOR_GOLD,
    ))


@bot.command(name="devsettings", aliases=["dmsettings", "serversettings"], hidden=True)
@is_developer()
async def dev_settings_command(ctx, guild_id: str = None):
    """[Developer] Pengaturan fitur per-server (Auto Detect, Welcome, Goodbye, Blacklist) dari DM atau Server."""
    target_guild = None
    if guild_id is not None:
        if not guild_id.isdigit():
            return await ctx.send(embed=make_econ_embed("❌ ID TIDAK VALID", "Masukkan Server ID numerik yang valid, atau kosongkan untuk memilih dari dropdown.", ECON_COLOR_ERROR))
        target_guild = bot.get_guild(int(guild_id))
        if target_guild is None:
            return await ctx.send(embed=make_econ_embed("❌ SERVER TIDAK DITEMUKAN", f"ΛΞTHERBØT tidak berada di server `{guild_id}`.", ECON_COLOR_ERROR))
    elif ctx.guild is not None:
        target_guild = ctx.guild
    else:
        guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
        if not guilds:
            return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK ADA SERVER", "ΛΞTHERBØT belum tergabung di server mana pun.", ECON_COLOR_DARK))
        target_guild = guilds[0]

    view = DevSettingsView(ctx.author.id, target_guild)
    await ctx.send(embed=view.build_embed(), view=view)


# =========================================
# SERVER BUILDER (TEMPLATE + FONT STYLES)
# =========================================

_SB_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)

_SB_BOLD_SERIF_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙",
)

BUILD_FONT_STYLES = {
    "cyber": {
        "name": "Cyber Neon (Futuristik)",
        "emoji": "⚡",
        "desc": "╭◈・ɢᴀʏᴀ-ᴄʏʙᴇʀ (Small Caps + Garis HUD)",
        "cat_prefix": "╭◈・",
        "cat_suffix": "・◈╮",
        "ch_prefix": "◈・",
        "transform": "small_caps",
    },
    "minimal": {
        "name": "Minimalis Modern",
        "emoji": "✨",
        "desc": "│・obrolan-santai (Rapi, bersih & ringan)",
        "cat_prefix": "╭─ ",
        "cat_suffix": "",
        "ch_prefix": "│・",
        "transform": "lower",
    },
    "luxury": {
        "name": "Luxury Royal / Clan VIP",
        "emoji": "⚜️",
        "desc": "❖┃𝐆𝐀𝐘𝐀-𝐑𝐎𝐘𝐀𝐋 (Bold Serif + Simbol VIP)",
        "cat_prefix": "❖┃",
        "cat_suffix": "┃❖",
        "ch_prefix": "❖・",
        "transform": "bold_serif",
    },
    "cute": {
        "name": "Soft / Bucin / Aesthetic",
        "emoji": "🌸",
        "desc": "୨୧・ᴏʙʀᴏʟᴀɴ・♡ (Manis & estetik)",
        "cat_prefix": "୨୧・",
        "cat_suffix": "・୨୧",
        "ch_prefix": "♡・",
        "transform": "small_caps",
    },
    "clean": {
        "name": "Clean Pro (Standar Rapi)",
        "emoji": "📌",
        "desc": "📌・general-chat (Standar profesional)",
        "cat_prefix": "━━ ",
        "cat_suffix": " ━━",
        "ch_prefix": "",
        "transform": "lower",
    },
    "brutal_gold": {
        "name": "Brutal Gold (VIP Crown)",
        "emoji": "👑",
        "desc": "👑・RULES ★★★★★ & ・📩｜SHARE-LINK (Gaya Clan Gold)",
        "cat_prefix": "👑・",
        "cat_suffix": " ★★★★★",
        "ch_leading": "・",
        "ch_prefix": "｜",
        "transform": "upper",
    },
    "aetherbot": {
        "name": "ΛΞTHERBØT Official (Luxury RPG)",
        "emoji": "⚡",
        "desc": "「⚡」𝗜𝗡𝗙𝗢 ✦ & 「-🔥-」│𝗽𝗮𝗶𝗿-𝘀𝘁𝗿𝗲𝗮𝗸 (Tema Resmi Bot)",
        "cat_prefix": "「⚡」",
        "cat_suffix": " ✦",
        "ch_leading": "「-",
        "ch_prefix": "-」│",
        "transform": "bold_serif",
    },
}

SERVER_BUILD_TEMPLATES = {
    "aetherbot": {
        "name": "ΛΞTHERBØT Official Hub",
        "emoji": "⚡",
        "desc": "7 kategori, 31 channel: Ekonomi, Saham, Mancing, Boss, Streak, Clan, Couple & Leaderboard.",
        "categories": [
            {
                "name": "{SERVER} INFO",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome"),
                    ("text", "📜", "rules"),
                    ("text", "📢", "announcements"),
                    ("text", "🆕", "server-updates"),
                    ("text", "🎭", "ambil-role"),
                    ("text", "📘", "panduan-bot"),
                ],
            },
            {
                "name": "KOMUNITAS",
                "readonly": False,
                "channels": [
                    ("text", "💬", "general-chat"),
                    ("text", "📸", "sharing-foto"),
                    ("text", "😂", "meme-santuy"),
                    ("text", "💡", "saran-fitur"),
                    ("text", "🤖", "bot-commands"),
                ],
            },
            {
                "name": "AETH ECONOMY",
                "readonly": False,
                "channels": [
                    ("text", "💰", "bank-kerja"),
                    ("text", "📈", "trading-saham"),
                    ("text", "🤝", "pasar-barter"),
                    ("text", "🛒", "toko-item"),
                    ("text", "🏛️", "museum-ikan"),
                ],
            },
            {
                "name": "MINIGAME & EVENT",
                "readonly": False,
                "channels": [
                    ("text", "🎣", "mancing-ikan"),
                    ("text", "👹", "event-boss"),
                    ("text", "⚔️", "duel-arena"),
                    ("text", "🎰", "kasino-mini"),
                    ("text", "🎉", "giveaway-drop"),
                ],
            },
            {
                "name": "SOSIAL & COUPLE",
                "readonly": False,
                "channels": [
                    ("text", "🔥", "pair-streak"),
                    ("text", "💑", "nikah-couple"),
                    ("text", "🛡️", "clan-hq"),
                    ("text", "💌", "confess-area"),
                ],
            },
            {
                "name": "LEADERBOARD",
                "readonly": True,
                "channels": [
                    ("text", "👑", "hall-of-fame"),
                    ("text", "🏆", "top-voice-cash"),
                    ("text", "🔥", "top-streak-clan"),
                ],
            },
            {
                "name": "VOICE LOUNGE",
                "readonly": False,
                "channels": [
                    ("voice", "🔊", "Lobby Voice"),
                    ("voice", "🎮", "Mabar Voice"),
                    ("voice", "🌙", "Chill & AFK"),
                ],
            },
        ],
    },
    "gaming": {
        "name": "Gaming & Esports Hub",
        "emoji": "🎮",
        "desc": "5 kategori, 21 channel: Info, Lobby, Game Rooms, Turnamen & Voice Squad.",
        "categories": [
            {
                "name": "{SERVER} INFO",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome"),
                    ("text", "📜", "rules"),
                    ("text", "📢", "announcements"),
                    ("text", "🎭", "ambil-role"),
                    ("text", "🆕", "server-updates"),
                ],
            },
            {
                "name": "MAIN LOBBY",
                "readonly": False,
                "channels": [
                    ("text", "💬", "general-chat"),
                    ("text", "🎮", "cari-mabar"),
                    ("text", "🎬", "clips-highlight"),
                    ("text", "😂", "meme-gaming"),
                    ("text", "🤖", "bot-commands"),
                ],
            },
            {
                "name": "GAME ROOMS",
                "readonly": False,
                "channels": [
                    ("text", "🔫", "valorant-fps"),
                    ("text", "⚔️", "mobile-legends"),
                    ("text", "🧱", "roblox-squad"),
                    ("text", "⛏️", "minecraft-world"),
                ],
            },
            {
                "name": "TOURNAMENT & EVENT",
                "readonly": False,
                "channels": [
                    ("text", "🏆", "info-turnamen"),
                    ("text", "📝", "daftar-tim"),
                    ("text", "🎉", "giveaway"),
                ],
            },
            {
                "name": "VOICE SQUAD",
                "readonly": False,
                "channels": [
                    ("voice", "🔊", "Lobby Santai"),
                    ("voice", "🎮", "Duo Queue"),
                    ("voice", "⚔️", "Squad 5v5"),
                    ("voice", "🏆", "Tournament VC"),
                    ("voice", "💤", "AFK Room"),
                ],
            },
        ],
    },
    "komunitas": {
        "name": "Komunitas & Hangout",
        "emoji": "🌐",
        "desc": "5 kategori, 22 channel: Info, Intro, Obrolan, Event/Games & Hangout VC.",
        "categories": [
            {
                "name": "PUSAT INFO {SERVER}",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome-goodbye"),
                    ("text", "📜", "peraturan-server"),
                    ("text", "📢", "pengumuman"),
                    ("text", "🎭", "self-role"),
                    ("text", "🏆", "level-rewards"),
                ],
            },
            {
                "name": "PERKENALAN & PROFIL",
                "readonly": False,
                "channels": [
                    ("text", "⚜️", "intro-member"),
                    ("text", "🪪", "cek-profil"),
                    ("text", "🎂", "ulang-tahun"),
                ],
            },
            {
                "name": "AREA OBROLAN",
                "readonly": False,
                "channels": [
                    ("text", "💬", "obrolan-utama"),
                    ("text", "🖼️", "media-meme"),
                    ("text", "🎵", "share-musik"),
                    ("text", "💡", "kotak-saran"),
                    ("text", "🤖", "cmd-bot"),
                ],
            },
            {
                "name": "EVENT & GAMES",
                "readonly": False,
                "channels": [
                    ("text", "🎉", "giveaway-event"),
                    ("text", "🎰", "mini-games"),
                    ("text", "⚔️", "rpg-arena"),
                    ("text", "💎", "trivia-drop"),
                ],
            },
            {
                "name": "HANGOUT VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "☕", "Ngobrol Santai"),
                    ("voice", "🎵", "Music Lounge"),
                    ("voice", "🎮", "Mabar Bareng"),
                    ("voice", "🎤", "Karaoke Room"),
                    ("voice", "💤", "AFK"),
                ],
            },
        ],
    },
    "bucin": {
        "name": "Server Bucin / Couple Sanctuary",
        "emoji": "💕",
        "desc": "5 kategori, 20 channel: Sanctuary, Couple Match, Love/Curhat, Games & Sleep Call.",
        "categories": [
            {
                "name": "{SERVER} SANCTUARY",
                "readonly": True,
                "channels": [
                    ("text", "💌", "welcome-sweet"),
                    ("text", "📜", "aturan-cinta"),
                    ("text", "📢", "pengumuman"),
                    ("text", "🎭", "pilih-role"),
                ],
            },
            {
                "name": "COUPLE & MATCH",
                "readonly": False,
                "channels": [
                    ("text", "⚜️", "intro-jomblo"),
                    ("text", "💘", "cari-pasangan"),
                    ("text", "💍", "info-couple-ring"),
                    ("text", "🏆", "couple-leaderboard"),
                ],
            },
            {
                "name": "LOVE & CURHAT",
                "readonly": False,
                "channels": [
                    ("text", "💕", "bucin-chat"),
                    ("text", "💭", "curhat-deep-talk"),
                    ("text", "✨", "quotes-cinta"),
                    ("text", "📸", "pap-galeri"),
                ],
            },
            {
                "name": "FUN & GAMES",
                "readonly": False,
                "channels": [
                    ("text", "🎁", "couple-games"),
                    ("text", "💎", "gacha-cincin"),
                    ("text", "🤖", "bot-cmd"),
                ],
            },
            {
                "name": "COUPLE VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🎙️", "Deep Talk"),
                    ("voice", "🎶", "Karaoke Malam"),
                    ("voice", "🌙", "Sleep Call"),
                    ("voice", "💞", "Private Duo"),
                    ("voice", "☕", "Chill Music"),
                ],
            },
        ],
    },
    "roblox": {
        "name": "Clan Roblox / Crew HQ",
        "emoji": "🧱",
        "desc": "5 kategori, 21 channel: Clan Info, Rekrutmen/Intro, Markas, Event & Raid VC.",
        "categories": [
            {
                "name": "CLAN {SERVER}",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome-clan"),
                    ("text", "📜", "rules-clan"),
                    ("text", "📢", "clan-updates"),
                    ("text", "🎭", "divisi-role"),
                ],
            },
            {
                "name": "REKRUTMEN & INTRO",
                "readonly": False,
                "channels": [
                    ("text", "⚜️", "intro-member"),
                    ("text", "🪪", "verifikasi-usn"),
                    ("text", "🎖️", "daftar-divisi"),
                ],
            },
            {
                "name": "MARKAS & AKTIVITAS",
                "readonly": False,
                "channels": [
                    ("text", "💬", "markas-chat"),
                    ("text", "⚔️", "info-raid-war"),
                    ("text", "🤝", "trade-showcase"),
                    ("text", "📸", "screenshot-epic"),
                    ("text", "🤖", "bot-panel"),
                ],
            },
            {
                "name": "EVENT & RANK",
                "readonly": False,
                "channels": [
                    ("text", "🎉", "clan-giveaway"),
                    ("text", "🏆", "leaderboard-clan"),
                    ("text", "🔥", "turnamen-clan"),
                ],
            },
            {
                "name": "SQUAD & RAID VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🛡️", "Briefing Clan"),
                    ("voice", "⚔️", "Raid Squad 1"),
                    ("voice", "🔥", "Raid Squad 2"),
                    ("voice", "🎯", "Training Room"),
                    ("voice", "💤", "AFK Clan"),
                ],
            },
        ],
    },
    "botcontrol": {
        "name": "Server Control Bot & Dev HQ",
        "emoji": "🤖",
        "desc": "5 kategori, 18 channel: System Status, Dev Lab, Support, Audit & Dev VC.",
        "categories": [
            {
                "name": "{SERVER} SYSTEM",
                "readonly": True,
                "channels": [
                    ("text", "📡", "system-status"),
                    ("text", "📢", "update-feed"),
                    ("text", "📜", "bot-logs"),
                ],
            },
            {
                "name": "DEVELOPER LAB",
                "readonly": False,
                "channels": [
                    ("text", "⚙️", "dev-console"),
                    ("text", "🎛️", "remote-control"),
                    ("text", "🧪", "bot-testing"),
                    ("text", "💡", "feature-ideas"),
                ],
            },
            {
                "name": "SUPPORT & TICKET",
                "readonly": False,
                "channels": [
                    ("text", "🎫", "ticket-support"),
                    ("text", "🐛", "bug-report"),
                    ("text", "📖", "faq-panduan"),
                    ("text", "⭐", "testimoni"),
                ],
            },
            {
                "name": "MONITOR & AUDIT",
                "readonly": False,
                "channels": [
                    ("text", "🛡️", "moderation-alerts"),
                    ("text", "💎", "economy-monitor"),
                    ("text", "📊", "audit-logs"),
                ],
            },
            {
                "name": "DEV VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🖥️", "Dev Workspace"),
                    ("voice", "🔊", "Bot Test VC"),
                    ("voice", "🎙️", "Meeting Room"),
                ],
            },
        ],
    },
    "store": {
        "name": "Toko / Jasa / Middleman",
        "emoji": "🛒",
        "desc": "5 kategori, 19 channel: Store Info, Katalog, Order Ticket, Testi & CS VC.",
        "categories": [
            {
                "name": "{SERVER} STORE",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome-store"),
                    ("text", "📢", "info-toko"),
                    ("text", "🛡️", "aturan-transaksi"),
                    ("text", "🟢", "status-admin"),
                ],
            },
            {
                "name": "KATALOG & HARGA",
                "readonly": False,
                "channels": [
                    ("text", "💎", "pricelist-katalog"),
                    ("text", "🔥", "promo-diskon"),
                    ("text", "📦", "stok-ready"),
                    ("text", "👑", "paket-vip"),
                ],
            },
            {
                "name": "ORDER & TRANSAKSI",
                "readonly": False,
                "channels": [
                    ("text", "🎫", "order-ticket"),
                    ("text", "📋", "cara-order"),
                    ("text", "⏳", "antrian-proses"),
                    ("text", "🧾", "bukti-transfer"),
                ],
            },
            {
                "name": "KOMUNITAS & TESTI",
                "readonly": False,
                "channels": [
                    ("text", "⭐", "testimoni-buyer"),
                    ("text", "💬", "chat-buyer"),
                    ("text", "❓", "tanya-admin"),
                    ("text", "🎉", "giveaway-buyer"),
                ],
            },
            {
                "name": "SUPPORT VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🛎️", "CS Voice"),
                    ("voice", "🤝", "Middleman VC"),
                    ("voice", "☕", "Waiting Room"),
                ],
            },
        ],
    },
    "aesthetic": {
        "name": "Aesthetic / Chill & Study",
        "emoji": "🎨",
        "desc": "5 kategori, 18 channel: Space Info, Cozy Lounge, Creative/Study, Games & Lo-Fi VC.",
        "categories": [
            {
                "name": "{SERVER} SPACE",
                "readonly": True,
                "channels": [
                    ("text", "🌙", "welcome"),
                    ("text", "📜", "guidelines"),
                    ("text", "📢", "announcements"),
                    ("text", "🎭", "self-roles"),
                ],
            },
            {
                "name": "COZY LOUNGE",
                "readonly": False,
                "channels": [
                    ("text", "☕", "cozy-lounge"),
                    ("text", "🌌", "late-night-talk"),
                    ("text", "⚜️", "intro-member"),
                ],
            },
            {
                "name": "CREATIVE & STUDY",
                "readonly": False,
                "channels": [
                    ("text", "🎨", "karya-galeri"),
                    ("text", "📚", "study-log"),
                    ("text", "🎵", "playlist-share"),
                    ("text", "🎬", "rekomendasi-film"),
                ],
            },
            {
                "name": "CHILL GAMES",
                "readonly": False,
                "channels": [
                    ("text", "🎮", "bot-games"),
                    ("text", "✨", "quotes-harian"),
                    ("text", "📊", "polling-seru"),
                ],
            },
            {
                "name": "LO-FI VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🎧", "Lo-Fi Study"),
                    ("voice", "🌙", "Midnight Chill"),
                    ("voice", "🎵", "Music Café"),
                    ("voice", "💤", "AFK"),
                ],
            },
        ],
    },
    "clan_chaos": {
        "name": "Clan & Nongkrong (Chaos Style)",
        "emoji": "🔥",
        "desc": "6 kategori, 22 channel: Staff Private, Info Rules, Welcome/Intro, Yapping, Share/Mabar & Voice.",
        "categories": [
            {
                "name": "SISTEM & STAFF",
                "readonly": True,
                "private": True,
                "channels": [
                    ("text", "🤖", "bot-control"),
                    ("text", "🛡️", "mod-log"),
                    ("text", "📩", "saran-report"),
                ],
            },
            {
                "name": "INFO & RULES",
                "readonly": True,
                "channels": [
                    ("text", "📜", "rules-clan"),
                    ("text", "📢", "pengumuman"),
                    ("text", "🖥️", "interface"),
                    ("text", "🎭", "req-role"),
                ],
            },
            {
                "name": "WELCOME & MEMBER",
                "readonly": False,
                "channels": [
                    ("text", "👋", "welcome"),
                    ("text", "🚪", "goodbye"),
                    ("text", "⚜️", "intro-member"),
                ],
            },
            {
                "name": "YAPPING & NONGKRONG",
                "readonly": False,
                "channels": [
                    ("text", "💬", "typing-santai"),
                    ("text", "🔥", "typing-with-brondong"),
                    ("text", "😂", "meme-clip"),
                    ("text", "👾", "bot-spam"),
                ],
            },
            {
                "name": "SHARE & MABAR",
                "readonly": False,
                "channels": [
                    ("text", "🎮", "share-link-mabar"),
                    ("text", "🤝", "cari-tim"),
                    ("text", "🎬", "share-video-foto"),
                    ("text", "🎵", "code-musik"),
                    ("text", "🔗", "share-link-undangan"),
                ],
            },
            {
                "name": "VOICE & TEMPVOICE",
                "readonly": False,
                "channels": [
                    ("voice", "☕", "Lounge Santai"),
                    ("voice", "➕", "Creator Channel"),
                    ("voice", "🔥", "INDIKOS {SERVER}"),
                ],
            },
        ],
    },
    "esports": {
        "name": "Esports & Tournament",
        "emoji": "🏆",
        "desc": "5 kategori, 18 channel: Info & Bracket, Pendaftaran Tim, Scrim & Match, Komunitas & Voice.",
        "categories": [
            {
                "name": "TOURNAMENT INFO",
                "readonly": True,
                "channels": [
                    ("text", "🏆", "welcome-arena"),
                    ("text", "📜", "rules-turnamen"),
                    ("text", "📢", "jadwal-bracket"),
                    ("text", "🥇", "hall-of-fame"),
                ],
            },
            {
                "name": "REGISTRASI & TIM",
                "readonly": False,
                "channels": [
                    ("text", "📝", "daftar-tim"),
                    ("text", "🤝", "cari-roster"),
                    ("text", "🎫", "protes-panitia"),
                ],
            },
            {
                "name": "SCRIM & MATCH",
                "readonly": False,
                "channels": [
                    ("text", "⚔️", "cari-scrim"),
                    ("text", "📸", "hasil-match"),
                    ("text", "🎥", "highlight-mvp"),
                ],
            },
            {
                "name": "KOMUNITAS ARENA",
                "readonly": False,
                "channels": [
                    ("text", "💬", "chat-pemain"),
                    ("text", "👾", "bot-commands"),
                    ("text", "📊", "voting-mvp"),
                ],
            },
            {
                "name": "MATCH VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🎙️", "Caster Booth"),
                    ("voice", "🔵", "Team A Comms"),
                    ("voice", "🔴", "Team B Comms"),
                    ("voice", "☕", "Lobby Penonton"),
                ],
            },
        ],
    },
    "creator": {
        "name": "Content Creator & Streamer",
        "emoji": "🎥",
        "desc": "5 kategori, 18 channel: Live Alert, Komunitas Fans, Karya & Clip, VIP & Voice Stage.",
        "categories": [
            {
                "name": "{SERVER} HQ",
                "readonly": True,
                "channels": [
                    ("text", "👋", "welcome-fans"),
                    ("text", "📜", "rules-komunitas"),
                    ("text", "🔴", "live-notifikasi"),
                    ("text", "📢", "pengumuman"),
                ],
            },
            {
                "name": "FANBASE & CHAT",
                "readonly": False,
                "channels": [
                    ("text", "💬", "obrolan-umum"),
                    ("text", "⚜️", "intro-member"),
                    ("text", "😂", "meme-receh"),
                    ("text", "👾", "bot-spam"),
                ],
            },
            {
                "name": "KARYA & CLIP",
                "readonly": False,
                "channels": [
                    ("text", "🎬", "clip-terbaik"),
                    ("text", "🎨", "fanart-galeri"),
                    ("text", "💡", "ide-konten"),
                ],
            },
            {
                "name": "VIP & EVENT",
                "readonly": False,
                "channels": [
                    ("text", "🎉", "giveaway-fans"),
                    ("text", "🎮", "mabar-bareng"),
                    ("text", "⭐", "vip-lounge"),
                ],
            },
            {
                "name": "STAGE & VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🎙️", "Podcast & QnA"),
                    ("voice", "🎮", "Mabar Stream"),
                    ("voice", "☕", "Nongkrong Fans"),
                ],
            },
        ],
    },
    "rp_fantasy": {
        "name": "Roleplay & Fantasy Realm",
        "emoji": "🐉",
        "desc": "5 kategori, 17 channel: Lore & Rules, Karakter, Guild & Quest, Tavern & Voice.",
        "categories": [
            {
                "name": "GERBANG KERAJAAN",
                "readonly": True,
                "channels": [
                    ("text", "🏰", "gerbang-selamat-datang"),
                    ("text", "📜", "hukum-kerajaan"),
                    ("text", "🗺️", "lore-dunia"),
                    ("text", "🎭", "pilih-ras-role"),
                ],
            },
            {
                "name": "KARAKTER & GUILD",
                "readonly": False,
                "channels": [
                    ("text", "🪪", "biodata-karakter"),
                    ("text", "🛡️", "pendaftaran-guild"),
                    ("text", "📌", "papan-quest"),
                ],
            },
            {
                "name": "ARENA ROLEPLAY",
                "readonly": False,
                "channels": [
                    ("text", "🍺", "tavern-kota"),
                    ("text", "🌲", "hutan-terlarang"),
                    ("text", "⚔️", "arena-duel"),
                ],
            },
            {
                "name": "OOC & KOMUNITAS",
                "readonly": False,
                "channels": [
                    ("text", "💬", "ooc-chat"),
                    ("text", "🎨", "ilustrasi-oc"),
                    ("text", "👾", "bot-ekonomi"),
                ],
            },
            {
                "name": "TAVERN VOICE",
                "readonly": False,
                "channels": [
                    ("voice", "🍻", "Tavern Umum"),
                    ("voice", "🐉", "Dungeon Raid"),
                    ("voice", "🔥", "Api Unggun"),
                ],
            },
        ],
    },
}


def _apply_build_font(text: str, transform: str, is_text_channel: bool = False) -> str:
    clean = " ".join(text.strip().split())
    if transform == "small_caps":
        styled = clean.translate(_SB_SMALL_CAPS_MAP)
    elif transform == "bold_serif":
        styled = clean.translate(_SB_BOLD_SERIF_MAP)
    elif transform == "lower":
        styled = clean.lower()
    elif transform == "upper":
        styled = clean.upper()
    else:
        styled = clean
    if is_text_channel:
        styled = styled.replace(" ", "-")
    return styled


def _format_build_category(raw_name: str, guild_name: str, style_key: str) -> str:
    st = BUILD_FONT_STYLES[style_key]
    server_tag = guild_name.strip().upper()[:18] or "SERVER"
    resolved = raw_name.replace("{SERVER}", server_tag)
    body = _apply_build_font(resolved, st["transform"], is_text_channel=False)
    return f"{st['cat_prefix']}{body}{st['cat_suffix']}"[:100]


def _format_build_channel(emoji: str, slug: str, style_key: str, is_voice: bool) -> str:
    st = BUILD_FONT_STYLES[style_key]
    body = _apply_build_font(slug, st["transform"], is_text_channel=not is_voice)
    lead = st.get("ch_leading", "")
    if st["ch_prefix"]:
        return f"{lead}{emoji}{st['ch_prefix']}{body}"[:100]
    return f"{lead}{emoji}・{body}"[:100]


class ServerBuilderTemplateSelect(discord.ui.Select):
    def __init__(self, parent_view: "ServerBuilderView"):
        self.parent_view = parent_view
        options = [
            discord.SelectOption(
                label=f"{v['emoji']} {v['name']}"[:100],
                value=k,
                description=v["desc"][:100],
                default=(k == parent_view.template_key),
            )
            for k, v in SERVER_BUILD_TEMPLATES.items()
        ]
        super().__init__(placeholder="🏗️ Pilih template kebutuhan server...", min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        self.parent_view.template_key = self.values[0]
        self.parent_view.last_note = ""
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class ServerBuilderStyleSelect(discord.ui.Select):
    def __init__(self, parent_view: "ServerBuilderView"):
        self.parent_view = parent_view
        options = [
            discord.SelectOption(
                label=f"{v['emoji']} {v['name']}"[:100],
                value=k,
                description=v["desc"][:100],
                default=(k == parent_view.style_key),
            )
            for k, v in BUILD_FONT_STYLES.items()
        ]
        super().__init__(placeholder="🎨 Pilih gaya font & simbol tampilan...", min_values=1, max_values=1, options=options, row=1)

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        self.parent_view.style_key = self.values[0]
        self.parent_view.last_note = ""
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class ServerBuilderResetConfirmView(discord.ui.View):
    def __init__(self, parent_view: "ServerBuilderView"):
        super().__init__(timeout=60)
        self.parent_view = parent_view

    @discord.ui.button(label="⚠️ Ya, Hapus Channel Lama & Bangun Ulang", style=discord.ButtonStyle.danger)
    async def confirm_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        await interaction.response.edit_message(
            embed=make_econ_embed("⏳ MEMBANGUN ULANG SERVER...", "Menghapus struktur lama & membuat kategori/channel baru. Mohon tunggu...", ECON_COLOR_ACCENT),
            view=None,
        )
        summary = await self.parent_view._execute_build(interaction.guild, reset_existing=True, protect_channel_id=interaction.channel_id)
        try:
            await interaction.followup.send(embed=make_econ_embed("✅ SERVER SELESAI DIBANGUN ULANG", summary, ECON_COLOR_ACCENT), ephemeral=True)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="Batal", style=discord.ButtonStyle.secondary)
    async def cancel_reset(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(embed=make_econ_embed("❎ DIBATALKAN", "Reset & build ulang dibatalkan. Channel lama tetap aman.", ECON_COLOR_DARK), view=None)


class ServerBuilderView(discord.ui.View):
    def __init__(self, guild: discord.Guild, template_key: str = "komunitas", style_key: str = "cyber"):
        super().__init__(timeout=180)
        self.guild = guild
        self.template_key = template_key if template_key in SERVER_BUILD_TEMPLATES else "komunitas"
        self.style_key = style_key if style_key in BUILD_FONT_STYLES else "cyber"
        self.readonly_info = True
        self.last_note = ""
        self._refresh_components()

    def _refresh_components(self):
        self.clear_items()
        self.add_item(ServerBuilderTemplateSelect(self))
        self.add_item(ServerBuilderStyleSelect(self))

        btn_build = discord.ui.Button(label="🚀 Bangun Server (Tambah)", style=discord.ButtonStyle.success, row=2)
        btn_build.callback = self._on_build_append
        self.add_item(btn_build)

        btn_rebuild = discord.ui.Button(label="⚠️ Reset & Bangun Ulang", style=discord.ButtonStyle.danger, row=2)
        btn_rebuild.callback = self._on_build_reset_prompt
        self.add_item(btn_rebuild)

        btn_ro = discord.ui.Button(
            label=f"🔐 Kunci Info Read-Only: {'ON' if self.readonly_info else 'OFF'}",
            style=discord.ButtonStyle.primary if self.readonly_info else discord.ButtonStyle.secondary,
            row=2,
        )
        btn_ro.callback = self._on_toggle_readonly
        self.add_item(btn_ro)

    def build_embed(self) -> discord.Embed:
        tpl = SERVER_BUILD_TEMPLATES[self.template_key]
        st = BUILD_FONT_STYLES[self.style_key]

        preview_lines = []
        for cat in tpl["categories"]:
            cat_title = _format_build_category(cat["name"], self.guild.name, self.style_key)
            if cat.get("private"):
                lock_tag = " *(Private Staff)*"
            elif cat["readonly"] and self.readonly_info:
                lock_tag = " *(Read-Only)*"
            else:
                lock_tag = ""
            preview_lines.append(f"**📁 {cat_title}**{lock_tag}")
            for ch_type, emoji, slug in cat["channels"]:
                is_vc = (ch_type == "voice")
                slug_resolved = slug.replace("{SERVER}", self.guild.name)
                ch_name = _format_build_channel(emoji, slug_resolved, self.style_key, is_vc)
                icon = "🔊" if is_vc else "#"
                preview_lines.append(f"  `{icon}` `{ch_name}`")

        desc = (
            f"Sesuaikan tampilan dan struktur **{self.guild.name}** secara otomatis:\n"
            f"• **Template:** {tpl['emoji']} **{tpl['name']}**\n"
            f"• **Gaya Font:** {st['emoji']} **{st['name']}**\n"
            f"• **Kunci Kategori Info:** {'🟢 **ON**' if self.readonly_info else '⚫ **OFF**'}\n\n"
            "**Preview Struktur Kategori & Channel:**\n"
            + "\n".join(preview_lines)
        )
        if self.last_note:
            desc += f"\n\n{self.last_note}"

        embed = make_econ_embed(f"🏗️ SERVER BUILDER • {self.guild.name.upper()}", desc[:3900], color=ECON_COLOR_ACCENT)
        embed.set_footer(text="ΛΞTHERBØT • Pastikan bot memiliki izin Manage Channels")
        return embed

    async def _execute_build(self, guild: discord.Guild, reset_existing: bool = False, protect_channel_id: int | None = None) -> str:
        me = guild.me
        if me is None or not (me.guild_permissions.manage_channels or me.guild_permissions.administrator):
            return "❌ Bot tidak memiliki izin **Manage Channels** di server ini."

        tpl = SERVER_BUILD_TEMPLATES[self.template_key]
        deleted_cnt = 0
        if reset_existing:
            for ch in list(guild.channels):
                if protect_channel_id and ch.id == protect_channel_id:
                    continue
                try:
                    await ch.delete(reason="ΛΞTHERBØT Server Builder Reset & Rebuild")
                    deleted_cnt += 1
                except discord.HTTPException:
                    pass

        created_cats = 0
        created_chs = 0
        skipped_chs = 0
        failed_notes = []

        existing_cats = {c.name.casefold(): c for c in guild.categories}

        for cat_cfg in tpl["categories"]:
            cat_name = _format_build_category(cat_cfg["name"], guild.name, self.style_key)
            category = existing_cats.get(cat_name.casefold())
            overwrites = discord.utils.MISSING
            if cat_cfg.get("private"):
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, embed_links=True, manage_channels=True),
                }
            elif cat_cfg["readonly"] and self.readonly_info:
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(send_messages=False, add_reactions=True),
                    guild.me: discord.PermissionOverwrite(send_messages=True, embed_links=True, manage_channels=True),
                }
            if category is None:
                try:
                    category = await guild.create_category(name=cat_name, overwrites=overwrites, reason="ΛΞTHERBØT Server Builder")
                    existing_cats[cat_name.casefold()] = category
                    created_cats += 1
                except discord.Forbidden:
                    try:
                        category = await guild.create_category(name=cat_name, reason="ΛΞTHERBØT Server Builder")
                        existing_cats[cat_name.casefold()] = category
                        created_cats += 1
                    except discord.HTTPException as err:
                        failed_notes.append(f"Kategori `{cat_name}`: {err}")
                        continue
                except discord.HTTPException as err:
                    failed_notes.append(f"Kategori `{cat_name}`: {err}")
                    continue

            existing_in_cat = {c.name.casefold() for c in category.channels}
            for ch_type, emoji, slug in cat_cfg["channels"]:
                is_vc = (ch_type == "voice")
                slug_resolved = slug.replace("{SERVER}", guild.name)
                ch_name = _format_build_channel(emoji, slug_resolved, self.style_key, is_vc)
                if ch_name.casefold() in existing_in_cat:
                    skipped_chs += 1
                    continue
                try:
                    if is_vc:
                        await guild.create_voice_channel(name=ch_name, category=category, reason="ΛΞTHERBØT Server Builder")
                    else:
                        try:
                            await guild.create_text_channel(name=ch_name, category=category, overwrites=overwrites, reason="ΛΞTHERBØT Server Builder")
                        except discord.Forbidden:
                            await guild.create_text_channel(name=ch_name, category=category, reason="ΛΞTHERBØT Server Builder")
                    created_chs += 1
                except discord.HTTPException as err:
                    failed_notes.append(f"`{ch_name}`: {err}")

        parts = [f"📁 Kategori baru: **{created_cats}**", f"💬/🔊 Channel baru: **{created_chs}**"]
        if skipped_chs:
            parts.append(f"⏭️ Dilewati (sudah ada): **{skipped_chs}**")
        if reset_existing:
            parts.append(f"🗑️ Channel lama dihapus: **{deleted_cnt}**")
        if failed_notes:
            parts.append("⚠️ Gagal sebagian: " + " | ".join(failed_notes[:3]))
        return "\n".join(parts)

    async def _on_build_append(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        await interaction.response.defer()
        summary = await self._execute_build(self.guild, reset_existing=False)
        self.last_note = f"✅ **Build Selesai!**\n{summary}"
        self._refresh_components()
        await interaction.edit_original_response(embed=self.build_embed(), view=self)

    async def _on_build_reset_prompt(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        embed = make_econ_embed(
            "⚠️ KONFIRMASI RESET & BANGUN ULANG",
            (
                f"Tindakan ini akan **menghapus channel & kategori lama** di **{self.guild.name}** "
                f"(kecuali channel ini) lalu membangun ulang dengan template **{SERVER_BUILD_TEMPLATES[self.template_key]['name']}**.\n\n"
                "Lanjutkan?"
            ),
            color=ECON_COLOR_ERROR,
        )
        await interaction.response.send_message(embed=embed, view=ServerBuilderResetConfirmView(self), ephemeral=True)

    async def _on_toggle_readonly(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        self.readonly_info = not self.readonly_info
        self.last_note = f"🔐 Kunci kategori Info diubah menjadi **{'ON' if self.readonly_info else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)


@bot.command(name="buildserver", aliases=["serverbuild", "serversetup"])
@is_admin_or_owner()
async def build_server_cmd(ctx, template: str = "komunitas", style: str = "cyber"):
    """[Admin / Developer] Bangun kategori & channel server otomatis sesuai template dan gaya font."""
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya bisa dijalankan di dalam server.")
    t_key = template.casefold()
    s_key = style.casefold()
    view = ServerBuilderView(ctx.guild, template_key=t_key, style_key=s_key)
    await ctx.send(embed=view.build_embed(), view=view)


# =========================================
# VOICE LOG ROLE LABELS (OWNER / HEAD ADMIN / ADMIN)
# =========================================

def _parse_voicerole_args(ctx, args: tuple[str, ...]) -> tuple[discord.Member | None, str]:
    """Ekstrak target member & gelar bebas urutan (mendukung !voicerole set Head Admin @user, !voicerole @user Head Admin, dll)."""
    target = ctx.message.mentions[0] if ctx.message.mentions else None
    remaining_words: list[str] = []
    for tok in args:
        clean_tok = tok.strip()
        if not clean_tok:
            continue
        if target is not None and (clean_tok == f"<@{target.id}>" or clean_tok == f"<@!{target.id}>"):
            continue
        if target is None and clean_tok.isdigit() and ctx.guild:
            m = ctx.guild.get_member(int(clean_tok))
            if m is not None:
                target = m
                continue
        remaining_words.append(clean_tok)
    return target, " ".join(remaining_words).strip()[:24]


@bot.group(name="voicerole", aliases=["vrole", "voicelogrole"], invoke_without_command=True)
@is_admin_or_owner()
async def voicerole_cmd(ctx, *args: str):
    """Atur label khusus Voice Log (Owner, Head Admin, Admin, dll.) untuk member di server."""
    if ctx.guild is None:
        return

    # Jika user langsung ketik: !voicerole @user Head Admin  (atau !voicerole Owner @user)
    if args:
        target, clean_title = _parse_voicerole_args(ctx, args)
        if target is not None and clean_title:
            set_voice_log_role(ctx.guild.id, target.id, clean_title)
            ico = "👑" if "owner" in clean_title.lower() else "🛡️"
            return await ctx.send(embed=make_econ_embed(
                "✅ VOICE LOG ROLE DISIMPAN",
                f"{target.mention} sekarang akan tampil sebagai {ico} **{clean_title.upper()}** saat masuk/keluar voice channel.",
                ECON_COLOR_ACCENT,
            ))
        if target is not None and not clean_title:
            cur = get_voice_log_role(ctx.guild.id, target.id) or "Member"
            return await ctx.send(embed=make_econ_embed(
                "🎧 CEK VOICE LOG ROLE",
                f"Status {target.mention} saat ini: **{cur}**.\nUntuk ubah, ketik `!voicerole {target.mention} Owner` atau `!voicerole remove {target.mention}`.",
                ECON_COLOR_PRIMARY,
            ))
        return await send_econ_error(
            ctx,
            "Format belum lengkap. Contoh:\n"
            "• `!voicerole @user Head Admin`\n"
            "• `!voicerole set Head Admin @user`\n"
            "• `!voicerole owner @user` / `headadmin @user` / `admin @user`\n"
            "• `!voicerole remove @user`"
        )

    rows = list_voice_log_roles(ctx.guild.id)
    if not rows:
        desc = (
            "Belum ada label khusus Voice Log yang diatur di server ini.\n\n"
            "**Cara Pakai (bebas urutan & tanpa tanda kutip):**\n"
            "• `!voicerole @user Owner`\n"
            "• `!voicerole @user Head Admin`\n"
            "• `!voicerole set Head Admin @user`\n"
            "• `!voicerole owner @user` • `!voicerole headadmin @user` • `!voicerole admin @user`\n"
            "• `!voicerole remove @user` — Kembalikan menjadi **Member**"
        )
    else:
        lines = []
        for r in rows:
            title = r["role_title"]
            ico = "👑" if "owner" in title.lower() else "🛡️"
            lines.append(f"{ico} **{title}** — <@{r['user_id']}>")
        desc = (
            "\n".join(lines)
            + "\n\n**Contoh:** `!voicerole @user Head Admin` • `!voicerole set Owner @user` • `!voicerole remove @user`"
        )
    await ctx.send(embed=make_econ_embed(f"🎧 DAFTAR ROLE VOICE LOG • {ctx.guild.name}", desc, ECON_COLOR_ACCENT))


@voicerole_cmd.command(name="set")
@is_admin_or_owner()
async def voicerole_set(ctx, *args: str):
    """Set label kustom Voice Log (contoh: !voicerole set Head Admin @user atau !voicerole set @user Head Admin)."""
    if ctx.guild is None:
        return
    target, clean_title = _parse_voicerole_args(ctx, args)
    if target is None or not clean_title:
        return await send_econ_error(
            ctx,
            "Sebutkan user & gelarnya! Contoh:\n`!voicerole set Head Admin @user` atau `!voicerole set @user Owner`."
        )
    set_voice_log_role(ctx.guild.id, target.id, clean_title)
    ico = "👑" if "owner" in clean_title.lower() else "🛡️"
    await ctx.send(embed=make_econ_embed(
        "✅ VOICE LOG ROLE DISIMPAN",
        f"{target.mention} sekarang akan tampil sebagai {ico} **{clean_title.upper()}** saat masuk/keluar voice channel.",
        ECON_COLOR_ACCENT,
    ))


@voicerole_cmd.command(name="owner")
@is_admin_or_owner()
async def voicerole_owner(ctx, member: discord.Member):
    """Shortcut set member sebagai Owner di Voice Log."""
    if ctx.guild is None:
        return
    set_voice_log_role(ctx.guild.id, member.id, "Owner")
    await ctx.send(embed=make_econ_embed(
        "👑 VOICE LOG ROLE DISIMPAN",
        f"{member.mention} sekarang akan tampil sebagai **👑 OWNER** di Voice Log.",
        ECON_COLOR_ACCENT,
    ))


@voicerole_cmd.command(name="headadmin", aliases=["ha"])
@is_admin_or_owner()
async def voicerole_headadmin(ctx, member: discord.Member):
    """Shortcut set member sebagai Head Admin di Voice Log."""
    if ctx.guild is None:
        return
    set_voice_log_role(ctx.guild.id, member.id, "Head Admin")
    await ctx.send(embed=make_econ_embed(
        "🛡️ VOICE LOG ROLE DISIMPAN",
        f"{member.mention} sekarang akan tampil sebagai **🛡️ HEAD ADMIN** di Voice Log.",
        ECON_COLOR_ACCENT,
    ))


@voicerole_cmd.command(name="admin")
@is_admin_or_owner()
async def voicerole_admin(ctx, member: discord.Member):
    """Shortcut set member sebagai Admin di Voice Log."""
    if ctx.guild is None:
        return
    set_voice_log_role(ctx.guild.id, member.id, "Admin")
    await ctx.send(embed=make_econ_embed(
        "🛡️ VOICE LOG ROLE DISIMPAN",
        f"{member.mention} sekarang akan tampil sebagai **🛡️ ADMIN** di Voice Log.",
        ECON_COLOR_ACCENT,
    ))


@voicerole_cmd.command(name="remove", aliases=["del", "hapus", "reset"])
@is_admin_or_owner()
async def voicerole_remove(ctx, member: discord.Member):
    """Hapus label khusus Voice Log dan kembalikan menjadi Member biasa."""
    if ctx.guild is None:
        return
    removed = remove_voice_log_role(ctx.guild.id, member.id)
    if not removed:
        return await send_econ_error(ctx, f"{member.mention} memang belum memiliki label khusus Voice Log.")
    await ctx.send(embed=make_econ_embed(
        "✅ VOICE LOG ROLE DIHAPUS",
        f"{member.mention} dikembalikan menjadi **👤 Member** di Voice Log.",
        ECON_COLOR_DARK,
    ))


@bot.command(name="devprivacy", hidden=True)
async def devprivacy_command(ctx, mode: str = "status"):
    """Toggle mode privasi akun Developer (on/off/status)."""
    if int(ctx.author.id) != int(OWNER_USER_ID):
        return
    m = (mode or "status").strip().casefold()
    if m in ("on", "enable", "aktif", "1"):
        set_dev_privacy_enabled(True)
        return await ctx.send(embed=make_econ_embed("🔒 DEV PRIVACY: ON", "Data profil, saldo, koleksi, dan interaksi langsungmu sekarang disembunyikan dari member lain.", ECON_COLOR_PRIMARY))
    if m in ("off", "disable", "nonaktif", "0"):
        set_dev_privacy_enabled(False)
        return await ctx.send(embed=make_econ_embed("🔓 DEV PRIVACY: OFF", "Data akunmu sekarang dapat dilihat seperti member biasa.", ECON_COLOR_DARK))
    status_txt = "🟢 **AKTIF (Privat)**" if is_dev_privacy_enabled() else "⚪ **NONAKTIF (Publik)**"
    await ctx.send(embed=make_econ_embed("🔒 STATUS DEV PRIVACY", f"Mode saat ini: {status_txt}\nGunakan `!devprivacy on` atau `!devprivacy off`.", ECON_COLOR_PRIMARY))


_SPAWN_FISH_RARITY_ORDER = ("secret", "primordial", "transcendent", "divine", "legendary", "mythic", "epic", "rare", "uncommon", "common", "trash")


def _spawn_fish_to_dev_bag(user_id: int, fish_key: str, qty: int) -> tuple[int, int]:
    """Tambahkan ikan ke fish_inventory milik Developer. Mengembalikan (qty_ikan_itu, total_tas)."""
    uid = str(user_id)
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(user_id, fish_key) DO UPDATE SET
                   qty = fish_inventory.qty + excluded.qty,
                   updated_at = excluded.updated_at""",
            (uid, fish_key, qty, now_iso),
        )
        row = db.execute(
            "SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?",
            (uid, fish_key),
        ).fetchone()
        bag_row = db.execute(
            "SELECT COALESCE(SUM(qty), 0) AS total_qty FROM fish_inventory WHERE user_id = ? AND qty > 0",
            (uid,),
        ).fetchone()
    new_qty = int(row["qty"] if row else qty)
    bag_total = int(bag_row["total_qty"] if bag_row else new_qty)
    return new_qty, bag_total


def _get_dev_fish_bag_total(user_id: int) -> int:
    with get_db() as db:
        row = db.execute(
            "SELECT COALESCE(SUM(qty), 0) AS total_qty FROM fish_inventory WHERE user_id = ? AND qty > 0",
            (str(user_id),),
        ).fetchone()
    return int(row["total_qty"] if row else 0)


class _DevSpawnFishQtyModal(discord.ui.Modal, title="Atur Jumlah Spawn Ikan"):
    qty_input = discord.ui.TextInput(
        label="Jumlah (1 - 999)",
        placeholder="Contoh: 25",
        min_length=1,
        max_length=3,
        required=True,
    )

    def __init__(self, parent_view: "DevSpawnFishView"):
        super().__init__()
        self.parent_view = parent_view
        self.qty_input.default = str(parent_view.qty)

    async def on_submit(self, interaction: discord.Interaction):
        if not await _ensure_dev_interaction(interaction):
            return
        raw = (self.qty_input.value or "").strip()
        if not raw.isdigit():
            return await interaction.response.send_message(
                "❌ Masukkan angka bulat antara **1** sampai **999**.",
                ephemeral=True,
            )
        val = int(raw)
        if val < 1 or val > 999:
            return await interaction.response.send_message(
                "❌ Jumlah spawn harus di antara **1** sampai **999**.",
                ephemeral=True,
            )
        self.parent_view.qty = val
        self.parent_view.last_note = f"🔢 Jumlah spawn diubah menjadi **{val}x**."
        self.parent_view._rebuild()
        await interaction.response.edit_message(
            embed=self.parent_view.build_embed(),
            view=self.parent_view,
        )


class DevSpawnFishView(discord.ui.View):
    def __init__(self, author_id: int, rarity: str = "legendary", qty: int = 1):
        super().__init__(timeout=300)
        self.author_id = int(author_id)
        self.rarity = rarity if rarity in FISH_RARITY_LABELS else "legendary"
        self.qty = max(1, min(999, int(qty)))
        self.last_note = ""
        self._rebuild()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "❌ Panel `!spawnfish` ini hanya bisa digunakan oleh Developer yang memanggilnya.",
                ephemeral=True,
            )
            return False
        return True

    def _species_for_rarity(self, rarity: str) -> list[tuple[str, dict]]:
        return sorted(
            ((fk, sp) for fk, sp in FISH_SPECIES.items() if str(sp.get("rarity", "common")).lower() == rarity),
            key=lambda kv: (int(kv[1].get("price", 0)), kv[0]),
            reverse=True,
        )

    def build_embed(self) -> discord.Embed:
        r_label, r_color = FISH_RARITY_LABELS.get(self.rarity, (self.rarity.upper(), ECON_COLOR_PRIMARY))
        bag_total = _get_dev_fish_bag_total(self.author_id)
        species = self._species_for_rarity(self.rarity)

        lines = []
        for fk, sp in species:
            emo = sp.get("emoji", "🐟")
            price = int(sp.get("price", 0))
            lines.append(f"{emo} **{sp['name']}** (`{fk}`) — `{price:,} AETH`")

        desc_parts = [
            "Pilih **rarity** di dropdown, atur **jumlah**, lalu klik **tombol ikan** untuk langsung masuk ke tas pribadimu.",
            f"📦 **Tas Kamu:** `{bag_total}/{FISH_BAG_CAPACITY}` item *(dev spawn bebas melewati batas tas)*",
            f"🔢 **Jumlah per Klik:** **{self.qty}x**",
        ]
        if self.last_note:
            desc_parts.append(f"\n{self.last_note}")
        desc_parts.append(f"\n**{r_label} ({len(species)} ikan):**\n" + ("\n".join(lines) or "-"))
        desc_parts.append("\nℹ️ Ketik `!spawnfish <key/nama> [jumlah]` kalau mau spawn cepat lewat teks.")

        return make_econ_embed("🛠️ DEV SPAWN FISH PANEL", "\n".join(desc_parts), r_color)

    def _rebuild(self):
        self.clear_items()

        # Row 0: Dropdown pilihan rarity
        options = []
        available_rarities = [r for r in _SPAWN_FISH_RARITY_ORDER if self._species_for_rarity(r)]
        for r in sorted({str(sp.get("rarity", "common")).lower() for sp in FISH_SPECIES.values()}):
            if r not in available_rarities:
                available_rarities.append(r)

        for r in available_rarities:
            r_label, _ = FISH_RARITY_LABELS.get(r, (r.title(), ECON_COLOR_PRIMARY))
            cnt = len(self._species_for_rarity(r))
            options.append(
                discord.SelectOption(
                    label=f"{r_label} ({cnt} ikan)"[:100],
                    value=r,
                    default=(r == self.rarity),
                )
            )
        rarity_select = discord.ui.Select(
            placeholder="Pilih rarity ikan...",
            options=options[:25],
            row=0,
        )
        rarity_select.callback = self._on_select_rarity
        self.add_item(rarity_select)

        # Row 1: Preset jumlah spawn + tombol Custom
        for preset in (1, 2, 5, 10):
            btn = discord.ui.Button(
                label=f"{preset}x",
                style=discord.ButtonStyle.primary if self.qty == preset else discord.ButtonStyle.secondary,
                row=1,
            )
            btn.callback = self._make_qty_cb(preset)
            self.add_item(btn)

        custom_btn = discord.ui.Button(
            label=f"Custom ({self.qty}x)" if self.qty not in (1, 2, 5, 10) else "Custom",
            style=discord.ButtonStyle.primary if self.qty not in (1, 2, 5, 10) else discord.ButtonStyle.secondary,
            emoji="✏️",
            row=1,
        )
        custom_btn.callback = self._on_custom_qty
        self.add_item(custom_btn)

        # Row 2 & 3: Tombol pilihan ikan sesuai rarity aktif (maks 10 tombol)
        for idx, (fk, sp) in enumerate(self._species_for_rarity(self.rarity)[:10]):
            btn = discord.ui.Button(
                label=str(sp.get("name", fk))[:80],
                emoji=sp.get("emoji") or "🐟",
                style=discord.ButtonStyle.success,
                row=2 if idx < 5 else 3,
            )
            btn.callback = self._make_spawn_cb(fk)
            self.add_item(btn)

        # Row 4: Utilitas
        refresh_btn = discord.ui.Button(label="Refresh", emoji="🔄", style=discord.ButtonStyle.secondary, row=4)
        refresh_btn.callback = self._on_refresh
        self.add_item(refresh_btn)

        close_btn = discord.ui.Button(label="Tutup", emoji="✖️", style=discord.ButtonStyle.danger, row=4)
        close_btn.callback = self._on_close
        self.add_item(close_btn)

    def _make_qty_cb(self, preset: int):
        async def _cb(interaction: discord.Interaction):
            self.qty = preset
            self.last_note = f"🔢 Jumlah spawn diubah menjadi **{preset}x**."
            self._rebuild()
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
        return _cb

    def _make_spawn_cb(self, fish_key: str):
        async def _cb(interaction: discord.Interaction):
            sp = FISH_SPECIES.get(fish_key)
            if not sp:
                return await interaction.response.send_message(
                    f"❌ Ikan `{fish_key}` tidak ditemukan.", ephemeral=True
                )
            new_qty, bag_total = _spawn_fish_to_dev_bag(self.author_id, fish_key, self.qty)
            val_total = int(sp.get("price", 0)) * self.qty
            emo = sp.get("emoji", "🐟")
            self.last_note = (
                f"✅ Berhasil spawn **{self.qty}x {emo} {sp['name']}** (`{fish_key}`) "
                f"→ total ikan ini: **{new_qty}x** • nilai: `{val_total:,} AETH` • tas: `{bag_total}/{FISH_BAG_CAPACITY}`"
            )
            self._rebuild()
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
        return _cb

    async def _on_select_rarity(self, interaction: discord.Interaction):
        chosen = interaction.data.get("values", ["legendary"])[0]
        self.rarity = chosen if chosen in FISH_RARITY_LABELS else "legendary"
        self.last_note = ""
        self._rebuild()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_custom_qty(self, interaction: discord.Interaction):
        await interaction.response.send_modal(_DevSpawnFishQtyModal(self))

    async def _on_refresh(self, interaction: discord.Interaction):
        self._rebuild()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_close(self, interaction: discord.Interaction):
        for item in self.children:
            item.disabled = True
        self.stop()
        await interaction.response.edit_message(view=self)


@bot.command(name="spawnfish", aliases=["devfish", "addfish", "spawnikan"], hidden=True)
@is_developer()
async def spawnfish_command(ctx, *, raw_args: str = ""):
    """[DEV] Spawn ikan langsung ke tas pribadi Developer (fish_inventory)."""
    try:
        parts = (raw_args or "").strip().split()
        qty = 1
        if len(parts) >= 2 and parts[-1].lstrip("-").isdigit():
            qty = int(parts[-1])
            fish_query = " ".join(parts[:-1])
        elif len(parts) >= 2 and parts[0].lstrip("-").isdigit():
            qty = int(parts[0])
            fish_query = " ".join(parts[1:])
        else:
            fish_query = " ".join(parts)

        if not fish_query:
            view = DevSpawnFishView(ctx.author.id)
            return await ctx.send(embed=view.build_embed(), view=view)

        q_low = str(fish_query).strip().lower()
        q_slug = q_low.replace(" ", "_").replace("-", "_")
        matched_key = None
        if q_low in FISH_SPECIES:
            matched_key = q_low
        elif q_slug in FISH_SPECIES:
            matched_key = q_slug
        else:
            for fk, sp in FISH_SPECIES.items():
                nm = str(sp.get("name", "")).lower()
                if q_low == nm or q_low in fk.lower() or q_slug in fk.lower() or q_low in nm:
                    matched_key = fk
                    break

        if not matched_key:
            return await send_econ_error(
                ctx,
                f"Ikan `{fish_query}` tidak ditemukan. Ketik `!spawnfish` untuk membuka panel tombol pilihan ikan.",
            )

        if qty < 1 or qty > 999:
            return await send_econ_error(ctx, "Jumlah spawn harus di antara **1** sampai **999**.")

        sp = FISH_SPECIES[matched_key]
        new_qty, bag_total = _spawn_fish_to_dev_bag(ctx.author.id, matched_key, qty)

        val_total = int(sp.get("price", 0)) * qty
        emo = sp.get("emoji", "🐟")
        rar_lbl = str(sp.get("rarity", "common")).upper()
        desc = (
            f"Berhasil spawn **{qty}x {emo} {sp['name']}** (`{matched_key}`) ke tas pribadimu.\n\n"
            f"🏷️ **Rarity:** `{rar_lbl}`\n"
            f"📦 **Total Ikan Ini:** `{new_qty}x`\n"
            f"🎒 **Total Isi Tas:** `{bag_total}/{FISH_BAG_CAPACITY}`\n"
            f"💰 **Estimasi Nilai Spawn:** `{val_total:,} AETH`\n"
            f"ℹ️ Cek di `!fish bag` atau pindahkan ke museum seperti biasa."
        )
        await ctx.send(embed=make_econ_embed("🛠️ DEV FISH SPAWNED", desc, ECON_COLOR_ACCENT))
    except Exception as exc:
        logger.exception("spawnfish_command failed: %s", exc)
        await ctx.send(f"❌ Error `!spawnfish`: `{type(exc).__name__}: {exc}`")



@bot.command(name="guardstatus", aliases=["aetherguard", "ramguard", "resmon"], hidden=True)
@is_developer()
async def guardstatus_command(ctx):
    """[Developer Private] Monitoring ringan ΛΞTHERBØT AETHER GUARD (RAM, CPU, queue, cache, tasks)."""
    try:
        from aether_guard import get_resource_snapshot
        snap = get_resource_snapshot()
    except Exception as exc:
        logger.exception("guardstatus error: %s", exc)
        return await ctx.send("❌ AETHER GUARD tidak tersedia saat ini.")

    status = snap["status"]
    if status == "CRITICAL":
        color, badge = 0xEF4444, "🔴 CRITICAL (Near OOM)"
    elif status == "WARNING":
        color, badge = 0xF59E0B, "🟡 WARNING (High RAM)"
    else:
        color, badge = 0x10B981, "🟢 HEALTHY"

    up_s = int(snap["uptime_s"])
    h, rem = divmod(up_s, 3600)
    m, s = divmod(rem, 60)
    uptime_str = f"{h}j {m}m {s}d" if h else (f"{m}m {s}d" if m else f"{s}d")

    hits = snap["cache_hits"]
    misses = snap["cache_misses"]
    total_c = hits + misses
    hit_pct = (hits / total_c * 100.0) if total_c > 0 else 0.0

    ram_pct = (snap["ram_mb"] / snap["ram_limit_mb"] * 100.0) if snap["ram_limit_mb"] > 0 else 0.0
    embed = discord.Embed(
        title="🛡️ ΛΞTHERBØT AETHER GUARD",
        description=f"Status: **{badge}** • Uptime: `{uptime_str}`",
        color=color,
    )
    embed.add_field(
        name="🧠 Memory (FadeHost 256 MB)",
        value=(
            f"Current RSS: **{snap['ram_mb']:.1f} MB** (`{ram_pct:.1f}%`)\n"
            f"Peak (VmHWM): **{snap['peak_ram_mb']:.1f} MB**\n"
            f"Limit: `{snap['ram_limit_mb']:.0f} MB`"
        ),
        inline=True,
    )
    embed.add_field(
        name="⚙️ CPU & Tasks",
        value=(
            f"CPU Time: **{snap['cpu_time_s']:.2f}s**\n"
            f"Load (1m): `{snap['load_1m']:.2f}`\n"
            f"Active Tasks: **{snap['active_tasks']}**"
        ),
        inline=True,
    )
    embed.add_field(
        name="🎨 Render Queue (Sem=1)",
        value=(
            f"Active: **{snap['queue_active']}** | Wait: **{snap['queue_waiting']}/{snap['queue_max_wait']}** (max `{snap.get('queue_max_depth', 0)}`)\n"
            f"Rendered: `{snap['queue_total']}` | Coalesced: **{snap.get('single_flight_hits', 0)}**\n"
            f"Rejected: `{snap['queue_rejected']}` | Cancelled: `{snap.get('queue_cancelled', 0)}`"
        ),
        inline=True,
    )
    embed.add_field(
        name="💾 Smart Image Cache",
        value=(
            f"Entries: **{snap['cache_entries']}/{snap['cache_max_entries']}**\n"
            f"Bytes: **{snap['cache_mb']:.2f} MB** / `12.00 MB`\n"
            f"Hit Rate: **{hit_pct:.1f}%** (`{hits}` hit / `{misses}` miss)"
        ),
        inline=True,
    )
    embed.add_field(
        name="⚡ Latency Breakdown (Queue / Render / Upload)",
        value=(
            f"Queue Wait: last **{snap.get('queue_wait_last_ms', 0.0):.0f} ms** | avg `{snap.get('queue_wait_avg_ms', 0.0):.0f} ms` | max `{snap.get('queue_wait_max_ms', 0.0):.0f} ms`\n"
            f"Render (`{snap.get('render_last_tag', '-')}`): last **{snap.get('render_last_ms', 0.0):.0f} ms** | avg `{snap.get('render_avg_ms', 0.0):.0f} ms` | max `{snap.get('render_max_ms', 0.0):.0f} ms`\n"
            f"Discord Upload (`{snap.get('upload_count', 0)}×`, fail `{snap.get('upload_failures', 0)}`): last **{snap.get('upload_last_ms', 0.0):.0f} ms** (`{snap.get('upload_last_kb', 0.0):.0f} KB`) | avg `{snap.get('upload_avg_ms', 0.0):.0f} ms` (`{snap.get('upload_avg_kb', 0.0):.0f} KB`) | max `{snap.get('upload_max_ms', 0.0):.0f} ms`"
        ),
        inline=False,
    )
    embed.set_footer(text="ΛΞTHERBØT AETHER GUARD • Adaptive Resource Protection System")
    await ctx.send(embed=embed)


# =========================================
# CONSOLIDATED COMMAND ARCHITECTURE (V2.4)
# =========================================

# --- A. DEVELOPER CONTROL (!dev <subcommand>, PRIVATE ONLY) ---

@developer_console.command(name="system", hidden=True)
@is_developer()
async def dev_system_sub(ctx, action: str = None, arg1: str = None, arg2: str = None):
    """[Developer] Subcommand terpusat untuk maintenance & fullfeature."""
    act = (action or "").casefold()
    if act in ("maintenance", "maint"):
        return await toggle_maintenance_cmd.callback(ctx, arg1)
    if act in ("fullfeature", "modefitur", "standardmode", "feature"):
        return await fullfeature_cmd.callback(ctx, arg1, arg2)
    embed = make_econ_embed(
        "🛠️ DEV SYSTEM",
        (
            "`!dev system maintenance [on|off]`\n"
            "`!dev system fullfeature [on|off|status] [guild_id]`\n"
            "Alias lama: `!maintenance`, `!fullfeature`"
        ),
        color=ECON_COLOR_DARK,
    )
    await ctx.send(embed=embed)


@developer_console.command(name="settings", hidden=True)
@is_developer()
async def dev_settings_sub(ctx, target: str = None, mode: str = "status"):
    """[Developer] Subcommand terpusat untuk devsettings & devprivacy."""
    act = (target or "").casefold()
    if act in ("privacy", "devprivacy"):
        return await devprivacy_command.callback(ctx, mode)
    return await dev_settings_command.callback(ctx, target)


@developer_console.command(name="diagnostics", aliases=["diag"], hidden=True)
@is_developer()
async def dev_diagnostics_sub(ctx, target: str = "status"):
    """[Developer] Subcommand terpusat untuk guardstatus & devcheck (eksternal)."""
    act = (target or "status").casefold()
    if act in ("check", "devcheck"):
        ext_cmd = bot.get_command("devcheck")
        if ext_cmd is None:
            return await ctx.send("ℹ️ Modul eksternal `dev_diagnostics.py` (`!devcheck`) tidak dimuat pada instance ini.")
        return await ext_cmd.callback(ctx)
    if act in ("guard", "guardstatus", "ram", "resmon", "status"):
        return await guardstatus_command.callback(ctx)
    return await ctx.send(
        "Gunakan: `!dev diagnostics status` | `!dev diagnostics guard` | `!dev diagnostics check`"
    )


@developer_console.command(name="voice", hidden=True)
@is_developer()
async def dev_voice_sub(ctx, action: str = None, arg1: str = None, arg2: str = None):
    """[Developer] Subcommand terpusat untuk settime, addtime, dan setlevel."""
    act = (action or "").casefold()
    if act in ("settime", "set"):
        if arg1 is None:
            return await ctx.send("Gunakan: `!dev voice settime <jam>`")
        return await settime.callback(ctx, float(arg1))
    if act in ("addtime", "add"):
        if arg1 is None:
            return await ctx.send("Gunakan: `!dev voice addtime <jam>`")
        return await addtime.callback(ctx, float(arg1))
    if act in ("setlevel", "level"):
        if arg1 is None:
            return await ctx.send("Gunakan: `!dev voice setlevel [@user] <level>`")
        lvl_arg = int(arg2) if (arg2 is not None and arg2.isdigit()) else None
        return await setlevel.callback(ctx, arg1, lvl_arg)
    await ctx.send(
        "Gunakan:\n"
        "`!dev voice settime <jam>`\n"
        "`!dev voice addtime <jam>`\n"
        "`!dev voice setlevel [@user] <level>`"
    )


@developer_console.command(name="fish", hidden=True)
@is_developer()
async def dev_fish_sub(ctx, *, raw_args: str = ""):
    """[Developer] Subcommand terpusat untuk spawnfish."""
    return await spawnfish_command.callback(ctx, raw_args=raw_args)


@developer_console.command(name="updates", aliases=["update"], hidden=True)
@is_developer()
async def dev_updates_sub(ctx, action: str = "status", *, arg: str = ""):
    """[Developer] Subcommand terpusat untuk updatechannel & announceupdate."""
    act = (action or "status").casefold()
    if act in ("status", "channel", "updatechannel"):
        return await updatechannel.callback(ctx)
    if act == "set":
        ch = ctx.message.channel_mentions[0] if ctx.message.channel_mentions else None
        return await updatechannel_set.callback(ctx, ch)
    if act == "off":
        return await updatechannel_off.callback(ctx)
    if act == "test":
        return await updatechannel_test.callback(ctx)
    if act in ("announce", "announceupdate", "pengumuman"):
        if not arg.strip():
            return await ctx.send("Gunakan: `!dev updates announce <Judul | Isi>`")
        return await announceupdate.callback(ctx, pesan=arg.strip())
    await ctx.send(
        "Gunakan:\n"
        "`!dev updates status` | `set [#channel]` | `off` | `test`\n"
        "`!dev updates announce <Judul | Isi>`"
    )


@developer_console.command(name="leaderboard", aliases=["lb", "resetlb"], hidden=True)
@is_owner()
async def dev_leaderboard_sub(ctx):
    """[Owner Only] Subcommand terpusat untuk resetleaderboard."""
    return await reset_leaderboard_command.callback(ctx)


@developer_console.command(name="remote", hidden=True)
@is_developer()
async def dev_remote_sub(ctx, guild_id: str = None):
    """[Developer] Subcommand terpusat untuk remotebots."""
    return await remote_bots_command.callback(ctx, guild_id)


# Attach safe, non-leaking error handler to !dev group & subcommands
@developer_console.error
@dev_system_sub.error
@dev_settings_sub.error
@dev_diagnostics_sub.error
@dev_voice_sub.error
@dev_fish_sub.error
@dev_updates_sub.error
@dev_leaderboard_sub.error
@dev_remote_sub.error
async def dev_group_error_handler(ctx, error):
    return await developer_command_error(ctx, error)


# --- B. SERVER MANAGEMENT (!server <subcommand>) ---

@bot.group(name="server", invoke_without_command=True)
@is_admin_or_owner()
async def server_management_group(ctx):
    """Panel manajemen server terpusat."""
    lines = [
        "`!server build [template] [style]` — bangun struktur server otomatis",
        "`!server style [undo]` — rapikan styling nama channel",
        "`!server voicerole <aksi>` — atur label Voice Log (`set`, `owner`, `headadmin`, `admin`, `remove`)",
        "`!server config <aksi>` — integrasi konfigurasi server (`status`, `setup`, `repair`, `reset`)",
    ]
    if is_developer_id(ctx.author.id):
        lines.append("`!server blacklist <add|remove|list>` — *(Developer Only)*")
    embed = make_econ_embed(
        "🏛️ SERVER MANAGEMENT",
        "\n".join(lines),
        color=ECON_COLOR_PRIMARY,
    )
    await ctx.send(embed=embed)


@server_management_group.command(name="build")
@is_admin_or_owner()
async def server_build_sub(ctx, template: str = "komunitas", style: str = "cyber"):
    """Delegasi ke buildserver."""
    return await build_server_cmd.callback(ctx, template, style)


@server_management_group.command(name="style")
@is_admin_or_owner()
async def server_style_sub(ctx, action: str = None):
    """Delegasi ke stylechannels atau undo."""
    if (action or "").casefold() in ("undo", "restore"):
        return await stylechannels_undo.callback(ctx)
    return await stylechannels_cmd.callback(ctx)


@server_management_group.command(name="blacklist", hidden=True)
@is_developer()
async def server_blacklist_sub(ctx, action: str = "list", guild_id: str = None, *, alasan: str = "Melanggar ketentuan penggunaan ΛΞTHERBØT"):
    """[Developer Only] Delegasi ke blacklistserver, unblacklistserver, blacklistlist."""
    act = (action or "list").casefold()
    if act in ("add", "ban", "block"):
        return await blacklist_server_command.callback(ctx, guild_id, alasan=alasan)
    if act in ("remove", "unban", "unblock", "del", "hapus"):
        return await unblacklist_server_command.callback(ctx, guild_id)
    if act in ("list", "status"):
        return await blacklist_list_command.callback(ctx)
    await ctx.send("Gunakan: `!server blacklist <add|remove|list> [guild_id] [alasan]`")


@server_management_group.command(name="voicerole", aliases=["vrole"])
@is_admin_or_owner()
async def server_voicerole_sub(ctx, *args: str):
    """Delegasi ke voicerole."""
    if not args:
        return await voicerole_cmd.callback(ctx)
    first = args[0].casefold()
    rest = args[1:]
    if first == "set":
        return await voicerole_set.callback(ctx, *rest)
    if first == "owner" and ctx.message.mentions:
        return await voicerole_owner.callback(ctx, ctx.message.mentions[0])
    if first in ("headadmin", "ha") and ctx.message.mentions:
        return await voicerole_headadmin.callback(ctx, ctx.message.mentions[0])
    if first == "admin" and ctx.message.mentions:
        return await voicerole_admin.callback(ctx, ctx.message.mentions[0])
    if first in ("remove", "del", "hapus", "reset") and ctx.message.mentions:
        return await voicerole_remove.callback(ctx, ctx.message.mentions[0])
    return await voicerole_cmd.callback(ctx, *args)


@server_management_group.command(name="config")
@is_admin_or_owner()
async def server_config_sub(ctx, action: str = "status", fitur: str = "all"):
    """Integrasi ke smart_setup `serverconfig`."""
    sc_group = bot.get_command("serverconfig")
    if sc_group is None:
        return await ctx.send("ℹ️ Modul konfigurasi server (`!serverconfig`) tidak tersedia.")
    act = (action or "status").casefold()
    sub = sc_group.get_command(act) if hasattr(sc_group, "get_command") else None
    if sub is not None:
        if act == "setup":
            return await sub.callback(ctx, fitur)
        return await sub.callback(ctx)
    return await sc_group.callback(ctx)


@server_management_group.error
@server_blacklist_sub.error
async def server_group_error_handler(ctx, error):
    if isinstance(error, commands.CheckFailure):
        return
    logger.exception("Server command error: %s", error)
    await ctx.send("Terjadi kesalahan saat menjalankan perintah manajemen server.")


# --- C. MODERATION MANAGEMENT (!mod <subcommand>, DEVELOPER PRIVATE) ---

@bot.group(name="mod", invoke_without_command=True, hidden=True)
@is_developer()
async def mod_group(ctx):
    """Panel manajemen moderasi terpusat (Developer)."""
    return await mod_panel_sub.callback(ctx)


@mod_group.command(name="panel", hidden=True)
@is_developer()
async def mod_panel_sub(ctx):
    """Tampilkan ringkasan dan panduan moderasi."""
    embed = make_econ_embed(
        "🛡️ MODERATION MANAGEMENT",
        (
            "`!mod stats` — statistik moderasi server (alias: `!modstats`)\n"
            "`!mod strikes @user` — cek jumlah strike (alias: `!strikes`)\n"
            "`!mod history @user` — riwayat pelanggaran (alias: `!modhistory`)\n"
            "`!mod reset @user` — reset strike member (alias: `!resetstrike`)\n"
            "`!mod autodetect [on|off|status]` — auto-moderasi toxic (alias: `!autodetect`)"
        ),
        color=ECON_COLOR_DARK,
    )
    await ctx.send(embed=embed)


@mod_group.command(name="stats", hidden=True)
@is_developer()
async def mod_stats_sub(ctx):
    """Delegasi ke modstats."""
    return await modstats.callback(ctx)


@mod_group.command(name="strikes", hidden=True)
@is_developer()
async def mod_strikes_sub(ctx, member: discord.Member):
    """Delegasi ke strikes."""
    return await strikes.callback(ctx, member)


@mod_group.command(name="history", hidden=True)
@is_developer()
async def mod_history_sub(ctx, member: discord.Member):
    """Delegasi ke modhistory."""
    return await modhistory.callback(ctx, member)


@mod_group.command(name="reset", hidden=True)
@is_developer()
async def mod_reset_sub(ctx, member: discord.Member):
    """Delegasi ke resetstrike."""
    return await resetstrike.callback(ctx, member)


@mod_group.command(name="autodetect", hidden=True)
@is_developer()
async def mod_autodetect_sub(ctx, mode: str = "status"):
    """[Developer] Delegasi ke command autodetect (events.py)."""
    ext_cmd = bot.get_command("autodetect")
    if ext_cmd is None:
        return await ctx.send("ℹ️ Command `autodetect` tidak tersedia pada instance ini.")
    return await ext_cmd.callback(ctx, mode)


@mod_group.error
@mod_panel_sub.error
@mod_stats_sub.error
@mod_strikes_sub.error
@mod_history_sub.error
@mod_reset_sub.error
@mod_autodetect_sub.error
async def mod_group_error_handler(ctx, error):
    return await developer_command_error(ctx, error)
