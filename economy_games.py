from core import *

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
        name="📈 Saham, Mancing & Quest",
        value=(
            "`!stock` / `!trade` — Pasar saham dinamis (fee jual **1,5%**, Jeda Pakai **10 dtk**)\n"
            "`!fish` • `!sellfish` • `!museum` • `!topmuseum` • `!lelang` — Mancing hingga tier Primordial & Secret\n"
            "`!spin` • `!quest` • `!contract` • `!badges` • `!pass` — Misi harian & hadiah rutin"
        ),
        inline=False
    )
    embed.add_field(
        name="💍 Couple & Mini Games",
        value=(
            "`!marry` • `!couple` • `!date` • `!rings` • `!upgradering` • `!divorce`\n"
            "`!coinflip` • `!dice` • `!roulette` • `!slot` • `!blackjack`\n"
            "`!duel` • `!trivia` • `!drop` • `!gamestats [@user]`"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


def _get_user_atm_theme(user_id: int) -> str:
    with get_db() as db:
        r = db.execute("SELECT theme_key FROM user_atm_themes WHERE user_id = ?", (str(user_id),)).fetchone()
    if r and r["theme_key"] in ATM_CARD_THEMES:
        return r["theme_key"]
    return "obsidian"


def _set_user_atm_theme(user_id: int, theme_key: str):
    if theme_key not in ATM_CARD_THEMES:
        return
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO user_atm_themes (user_id, theme_key, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET theme_key = excluded.theme_key, updated_at = excluded.updated_at""",
            (str(user_id), theme_key, now_utc().isoformat()),
        )


def _build_balance_payload(target: discord.User | discord.Member, theme_key: str | None = None):
    acc = get_econ_account(target.id)
    voice_info = get_voice_reward_status(target.id)
    t_key = theme_key if theme_key in ATM_CARD_THEMES else _get_user_atm_theme(target.id)
    th = ATM_CARD_THEMES[t_key]

    embed = make_econ_embed(
        "💳 AETH BANK • QUANTUM ATM CARD",
        (
            f"Pemegang Kartu: **{discord.utils.escape_markdown(target.display_name)}** • Tema: **{th['name']}**\n"
            f"🎧 Voice Sesi Aktif: **{voice_info['accumulated_seconds'] // 60}/30 menit**\n"
            f"🎨 *Beli tema kartu ATM baru di `!shop` → **Kartu ATM**.*"
        ),
        color=ECON_COLOR_PRIMARY,
    )
    embed.set_author(name=target.display_name, icon_url=target.display_avatar.url)
    eq_title = get_user_equipped_title(target.id)
    eq_title_txt = eq_title["label"] if eq_title else ""
    buf = generate_balance_card_png(
        display_name=target.display_name,
        user_id=target.id,
        wallet=int(acc["wallet"]),
        bank=int(acc["bank"]),
        total=int(acc["total"]),
        voice_earned=int(voice_info["daily_earned"]),
        voice_cap=int(VOICE_DAILY_CAP),
        theme_key=t_key,
        title_text=eq_title_txt,
    )
    file = None
    if buf is not None:
        file = discord.File(buf, filename="atm_card.png")
        embed.set_image(url="attachment://atm_card.png")
    else:
        embed.add_field(name="💳 Wallet", value=f"**{format_cash(acc['wallet'])}**", inline=True)
        embed.add_field(name="🏦 Bank", value=f"**{format_cash(acc['bank'])}**", inline=True)
        embed.add_field(name="💎 Total", value=f"**{format_cash(acc['total'])}**", inline=False)
    return embed, file


class BalanceThemeSelect(discord.ui.Select):
    def __init__(self, owner_id: int, current_theme: str, owned_keys: set[str]):
        self.owner_id = owner_id
        opts = [
            discord.SelectOption(
                label=meta["name"],
                value=k,
                description="Tema sudah dimiliki • klik untuk pakai",
                default=(k == current_theme),
                emoji="🎨",
            )
            for k, meta in ATM_CARD_THEMES.items()
            if k in owned_keys
        ]
        super().__init__(placeholder="🎨 Ganti Tema Kartu ATM (Yang Dimiliki)...", options=opts[:25], min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("⛔ Hanya pemilik kartu yang dapat mengganti background ATM ini.", ephemeral=True)
        chosen = self.values[0]
        owned = get_owned_atm_themes(self.owner_id)
        if chosen not in owned:
            return await interaction.response.send_message(
                f"🔒 Tema ini belum kamu miliki. Beli dulu di `!shop` → **Kartu ATM**!",
                ephemeral=True,
            )
        await interaction.response.defer()
        _set_user_atm_theme(self.owner_id, chosen)
        embed, file = await asyncio.to_thread(_build_balance_payload, interaction.user, chosen)
        new_view = BalanceCardView(self.owner_id, chosen)
        if file is not None:
            await interaction.edit_original_response(embed=embed, attachments=[file], view=new_view)
        else:
            await interaction.edit_original_response(embed=embed, view=new_view)


class BalanceCardView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, owner_id: int, current_theme: str):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        owned = get_owned_atm_themes(owner_id)
        # Kosongkan dropdown jika belum beli tema tambahan di !shop
        if len(owned) > 1:
            self.add_item(BalanceThemeSelect(owner_id, current_theme, owned))


@bot.command(name="balance", aliases=["bal"])
async def balance(ctx, member: discord.User = None):
    """Lihat kartu ATM AETH Bank, Wallet, Bank & Total Kekayaan."""
    target = member or ctx.author
    if is_dev_private(ctx.author, target):
        return await send_dev_private_notice(ctx)
    if target.bot:
        return await send_econ_error(ctx, "Akun bot tidak memiliki dompet AETH Cash.")

    t_key = _get_user_atm_theme(target.id)
    embed, file = await asyncio.to_thread(_build_balance_payload, target, t_key)
    send_kw = {"embed": embed}
    if file is not None:
        send_kw["file"] = file
    if target.id == ctx.author.id:
        _bv = BalanceCardView(ctx.author.id, t_key)
        if _bv.children:
            send_kw["view"] = _bv
    await ctx.send(**send_kw)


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
                        "⏳ JEDA PAKAI DAILY",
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
            pre_acc = db.execute(
                "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                (uid,)
            ).fetchone()
            bank_bal = int(pre_acc["bank"]) if pre_acc else 0
            bank_interest = min(BANK_INTEREST_MAX, int(bank_bal * BANK_INTEREST_RATE)) if bank_bal >= 100 else 0

            db.execute(
                """UPDATE economy_accounts
                SET wallet = wallet + ?, bank = bank + ?, updated_at = ?
                WHERE user_id = ?""",
                (reward, bank_interest, now_iso, uid)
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
            if bank_interest > 0:
                _log_econ_tx(
                    db, uid, "bank_interest", bank_interest,
                    int(acc_row["wallet"]), int(acc_row["bank"]),
                    f"Bunga Bank harian ({BANK_INTEREST_RATE * 100:.1f}%)",
                    guild_id=gid, timestamp=now_iso
                )
            _increment_daily_quest_tx(db, uid, "daily_claim", 1, today_jakarta_str(), now_iso)
            add_season_xp(ctx.author.id, 15, db=db)

    embed = make_econ_embed(
        "✦ DAILY REWARD CLAIMED",
        f"Anda menerima **{format_cash(reward)}** ke dalam Wallet.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="🎁 Bonus Dasar", value=format_cash(DAILY_BASE_REWARD), inline=True)
    embed.add_field(name="⚡ Streak Bonus", value=f"+{format_cash(bonus)} (Hari #{streak})", inline=True)
    if ring_bonus > 0 and ring_info:
        embed.add_field(name=f"{get_ring_display_emoji(ring_info['key'])} Efek Cincin (+{ring_info['daily_work_pct']}%)", value=f"+{format_cash(ring_bonus)}", inline=True)
    if bank_interest > 0:
        embed.add_field(name=f"🏦 Bunga Bank (+{BANK_INTEREST_RATE * 100:.1f}%)", value=f"+{format_cash(bank_interest)} ➜ Bank", inline=True)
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
    """Bekerja untuk mendapatkan AETH Cash dengan Jeda Pakai."""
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
                        "⏳ JEDA PAKAI WORK",
                        (
                            f"Sistem kerja sedang dalam Jeda Pakai.\n"
                            f"Anda dapat bekerja kembali dalam **{format_time(remaining)}**."
                        ),
                        color=ECON_COLOR_DARK
                    )
                    return await ctx.send(embed=embed)

            job_title, job_desc = SECURE_RNG.choice(WORK_JOBS)
            base_work = SECURE_RNG.randint(WORK_MIN_REWARD, WORK_MAX_REWARD)
            ring_info = _get_marriage_ring(ctx.author.id, db=db)
            ring_work_bonus = int(base_work * (ring_info.get("daily_work_pct", 0) / 100.0)) if ring_info else 0
            work_boost_row = None
            if ctx.guild is not None:
                work_boost_row = db.execute(
                    """SELECT expires_at FROM shop_purchases
                    WHERE guild_id = ? AND user_id = ? AND item_key = 'work_booster' AND active = 1
                    ORDER BY expires_at DESC LIMIT 1""",
                    (str(ctx.guild.id), uid)
                ).fetchone()
            has_work_booster = bool(work_boost_row and datetime.fromisoformat(work_boost_row["expires_at"]) > now)
            work_booster_bonus = int(base_work * 0.5) if has_work_booster else 0
            reward = base_work + ring_work_bonus + work_booster_bonus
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
            increment_weekly_contract(ctx.author.id, "couple_or_work", 1, db=db)
            add_season_xp(ctx.author.id, 10, db=db)

    embed = make_econ_embed(
        "◈ CONTRACT COMPLETED",
        f"Sebagai **{job_title}**, Anda {job_desc} dan memperoleh **{format_cash(reward)}**.",
        color=ECON_COLOR_ACCENT
    )
    if ring_work_bonus > 0 and ring_info:
        embed.add_field(name=f"{get_ring_display_emoji(ring_info['key'])} Efek Cincin (+{ring_info['daily_work_pct']}%)", value=f"+{format_cash(ring_work_bonus)}", inline=True)
    if work_booster_bonus > 0:
        embed.add_field(name="💼 Work Booster (+50%)", value=f"+{format_cash(work_booster_bonus)}", inline=True)
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc_row['wallet']))}**", inline=True)
    embed.add_field(name="⏱️ Jeda Pakai", value=f"{WORK_COOLDOWN_MINUTES} menit", inline=True)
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
    spawn_bg_task(check_and_log_suspicious_tx(bot, ctx.author.id, member.id, amount, "transfer", ctx.guild))


@bot.command(name="richest", aliases=["rich", "topcash"])
async def richest(ctx):
    """Tampilkan 10 pengguna terkaya di Server dengan Podium 3D."""
    if ctx.guild is None:
        return await ctx.send("Perintah `!richest` hanya dapat digunakan di dalam server.")
    from community import _build_leaderboard_payload, LeaderboardView
    embed, podium_file = await _build_leaderboard_payload(ctx.guild, ctx.author, "cash", "server")
    view = LeaderboardView(ctx.guild, "cash", "server")
    if podium_file:
        return await ctx.send(embed=embed, file=podium_file, view=view)
    await ctx.send(embed=embed, view=view)

@bot.command(name="transactions", aliases=["tx"])
async def transactions(ctx, member: discord.User = None):
    """Lihat 10 riwayat transaksi AETH Cash terakhir."""
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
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
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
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

@bot.group(name="shop", invoke_without_command=True)
async def shop_command(ctx):
    """Buka katalog AETH Cash Shop interaktif."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")

    embed = build_shop_catalog_embed(ctx.guild, ctx.author)
    view = ShopCatalogView(ctx.author.id, ctx.guild.id)
    view.message = await ctx.send(embed=embed, view=view)


@shop_command.command(name="sell", aliases=["jual"])
async def shop_sell_command(ctx):
    """Jual seluruh hasil pancing di tas ke AETH Cash Shop."""
    await _handle_sell_fish_to_shop(ctx)


@shop_command.command(name="tas", aliases=["bag", "ikan"])
async def shop_bag_command(ctx):
    """Buka halaman Tas Ikan di AETH Shop."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")
    embed = build_shop_catalog_embed(ctx.guild, ctx.author, category="fish_bag")
    view = ShopCatalogView(ctx.author.id, ctx.guild.id, category="fish_bag")
    view.message = await ctx.send(embed=embed, view=view)


@shop_command.command(name="joran", aliases=["rod", "rods"])
async def shop_rods_command(ctx):
    """Buka halaman Toko Joran Pancing di AETH Shop."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")
    embed = build_shop_catalog_embed(ctx.guild, ctx.author, category="fish_rods")
    view = ShopCatalogView(ctx.author.id, ctx.guild.id, category="fish_rods")
    sfile = await asyncio.to_thread(build_shop_category_attachment, ctx.author.id, "fish_rods")
    if sfile is not None:
        embed.set_image(url=f"attachment://{sfile.filename}")
        view.message = await ctx.send(embed=embed, file=sfile, view=view)
    else:
        view.message = await ctx.send(embed=embed, view=view)


@shop_command.command(name="umpan", aliases=["bait", "fish"])
async def shop_fish_command(ctx):
    """Buka halaman Umpan & Buff Mancing di AETH Shop."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")
    embed = build_shop_catalog_embed(ctx.guild, ctx.author, category="fish")
    view = ShopCatalogView(ctx.author.id, ctx.guild.id, category="fish")
    view.message = await ctx.send(embed=embed, view=view)


@shop_command.command(name="harga", aliases=["prices", "price"])
async def shop_prices_command(ctx):
    """Buka halaman Daftar Harga Ikan di AETH Shop."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")
    embed = build_shop_catalog_embed(ctx.guild, ctx.author, category="fish_prices")
    view = ShopCatalogView(ctx.author.id, ctx.guild.id, category="fish_prices")
    view.message = await ctx.send(embed=embed, view=view)


@bot.command(name="sellfish", aliases=["jualikan"])
async def sellfish_command(ctx):
    """Shortcut untuk menjual seluruh hasil pancing ke Shop."""
    await _handle_sell_fish_to_shop(ctx)


@bot.command(name="buy")
async def buy_command(ctx, item_key: str = None, durasi: int = None, *, nilai_kustom: str = None):
    """Beli item shop atau lihat panduan beli cincin."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Pembelian shop hanya dapat dilakukan di dalam server.")

    if item_key and item_key.strip().casefold() in MARRIAGE_RINGS:
        rk = item_key.strip().casefold()
        r = MARRIAGE_RINGS[rk]
        return await ctx.send(embed=make_econ_embed(
            f"{get_ring_display_emoji(rk)} CARA BELI {r['name'].upper()}",
            (
                f"Harga: **{format_cash(r['price'])}**\n"
                f"• Lamar pasangan baru: `!marry @pasangan {rk}`\n"
                f"• Upgrade cincin pasangan saat ini: `!upgradering {rk}`"
            ),
            color=ECON_COLOR_ACCENT,
        ))

    if not SHOP_ITEMS:
        embed = build_shop_catalog_embed(ctx.guild, ctx.author)
        view = ShopCatalogView(ctx.author.id, ctx.guild.id)
        return await ctx.send(embed=embed, view=view)

    if item_key is None:
        embed = build_shop_catalog_embed(ctx.guild, ctx.author)
        view = ShopCatalogView(ctx.author.id, ctx.guild.id)
        return await ctx.send(embed=embed, view=view)

    key = item_key.strip().casefold()
    if key not in SHOP_ITEMS:
        valid_keys = ", ".join(f"`{k}`" for k in SHOP_ITEMS)
        return await send_econ_error(ctx, f"Item tidak ditemukan. Gunakan salah satu: {valid_keys}.")

    if SHOP_ITEMS[key].get("consumable"):
        durasi = 1
    elif durasi is None:
        embed = build_shop_catalog_embed(ctx.guild, ctx.author)
        view = ShopCatalogView(ctx.author.id, ctx.guild.id)
        return await ctx.send(embed=embed, view=view)
    elif durasi not in SHOP_DURATIONS:
        return await send_econ_error(ctx, "Durasi tidak valid. Gunakan `1` (durasi 1 jam).")

    if not is_shop_item_enabled(ctx.guild.id, key):
        return await send_econ_error(ctx, f"Item **{SHOP_ITEMS[key]['name']}** sedang dinonaktifkan oleh Admin.")

    if key == "role_color" and nilai_kustom:
        try:
            parse_hex_color(nilai_kustom)
        except ValueError as err:
            return await send_econ_error(ctx, str(err))

    embed = build_confirm_embed(ctx.guild, ctx.author, key, durasi, nilai_kustom)
    view = ShopConfirmView(ctx.author.id, ctx.guild.id, key, durasi, nilai_kustom)
    view.message = await ctx.send(embed=embed, view=view)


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
        (0.32, make_econ_embed("🪙 COINFLIP", f"**{ctx.author.display_name}** melempar koin • Taruhan: **{format_cash(bet)}**\n\n```\n  ╭──────────╮\n  │ 🪙 HEADS │  💨 Terbang ke atas...\n  ╰──────────╯\n```", ECON_COLOR_PRIMARY)),
        (0.38, make_econ_embed("🪙 COINFLIP", f"**{ctx.author.display_name}** melempar koin • Taruhan: **{format_cash(bet)}**\n\n```\n  ╭──────────╮\n  │ 🪙 TAILS │  🌀 Berputar cepat...\n  ╰──────────╯\n```", ECON_COLOR_PRIMARY)),
        (0.45, make_econ_embed("🪙 COINFLIP", f"**{ctx.author.display_name}** melempar koin • Taruhan: **{format_cash(bet)}**\n\n```\n  ╭──────────╮\n  │ 🪙  ...  │  ⏳ Hampir mendarat...\n  ╰──────────╯\n```", ECON_COLOR_PRIMARY)),
    ]
    await _animate_embed_frames(ctx, cf_frames, embed)


@bot.command(name="dice")
async def dice(ctx, angka: str = None, taruhan: str = None):
    """Main Dice: !dice <1-6> <taruhan> (bisa pakai all/half/1k)"""
    spam_err = _check_game_spam(ctx.author.id)
    if spam_err:
        return await send_econ_error(ctx, spam_err)

    if angka is None or taruhan is None or not str(angka).strip() or not str(taruhan).strip():
        return await send_econ_error(ctx, "Format: `!dice <1-6> <taruhan>` (contoh: `!dice 4 500` atau `!dice 6 all`).")

    angka_str = str(angka).strip()
    taruhan_str = str(taruhan).strip()

    # Support swapped order if user puts bet first and 1-6 second
    if angka_str.isdigit() and 1 <= int(angka_str) <= 6:
        angka_val = int(angka_str)
        bet_raw = taruhan_str
    elif taruhan_str.isdigit() and 1 <= int(taruhan_str) <= 6:
        angka_val = int(taruhan_str)
        bet_raw = angka_str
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
    _dice_faces = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}
    r_d1, r_d2, r_d3 = SECURE_RNG.randint(1, 6), SECURE_RNG.randint(1, 6), SECURE_RNG.randint(1, 6)
    dice_frames = [
        (0.30, make_econ_embed("🎲 DICE", f"**{ctx.author.display_name}** mengocok dadu (Tebakan: **{angka}**) | Taruhan: **{format_cash(bet)}**\n\n```\n  🥤 Kocok di cup: [ {_dice_faces[r_d1]} ]\n```", ECON_COLOR_PRIMARY)),
        (0.38, make_econ_embed("🎲 DICE", f"**{ctx.author.display_name}** melempar dadu (Tebakan: **{angka}**) | Taruhan: **{format_cash(bet)}**\n\n```\n  🎲 Menggelinding: [ {_dice_faces[r_d2]} ] ➜ [ {_dice_faces[r_d3]} ]\n```", ECON_COLOR_PRIMARY)),
        (0.46, make_econ_embed("🎲 DICE", f"**{ctx.author.display_name}** (Tebakan: **{angka}**) | Taruhan: **{format_cash(bet)}**\n\n```\n  ⏳ Dadu melambat... [ 🎲 ]\n```", ECON_COLOR_PRIMARY)),
    ]
    await _animate_embed_frames(ctx, dice_frames, embed)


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

        eff_win_prob = (win_prob * (2.0 / 3.0)) if choice == "green" else win_prob
        is_win = SECURE_RNG.random() < eff_win_prob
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
            payout = bet * 3 if choice == "green" else bet * 2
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
        (0.32, make_econ_embed("🎡 ROULETTE", f"**{ctx.author.display_name}** memutar roda ({choice.upper()}) | Taruhan: **{format_cash(bet)}**\n\n`[ 🔴 7 ] ── [ ⚫ 24 ] ── [ 🟢 0 ] ── [ 🔴 19 ]`\n🌀 `Bola meluncur cepat...`", ECON_COLOR_PRIMARY)),
        (0.40, make_econ_embed("🎡 ROULETTE", f"**{ctx.author.display_name}** ({choice.upper()}) | Taruhan: **{format_cash(bet)}**\n\n`[ ⚫ 11 ] ── [ 🔴 32 ] ── [ ⚫ 15 ] ── [ 🔴 9 ]`\n⚪ `Bola memantul di papan...`", ECON_COLOR_PRIMARY)),
        (0.48, make_econ_embed("🎡 ROULETTE", f"**{ctx.author.display_name}** ({choice.upper()}) | Taruhan: **{format_cash(bet)}**\n\n`▶ [ {landed_icon} ... ] ◀`\n⏳ `Roda mulai berhenti...`", ECON_COLOR_PRIMARY)),
    ]
    await _animate_embed_frames(ctx, rl_frames, embed)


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
        ok, _w_after_bet, _, err_msg = atomic_place_bet(ctx.author.id, bet, "Slot", gid)
        if not ok:
            return await send_econ_error(ctx, err_msg)

        # Peluang menang sudah diatur global di get_bet_tier_info(); slot juga turunkan jackpot 3x untuk >500k atau all-in
        _w_before_bet = _w_after_bet + bet
        _is_all_in = (taruhan.strip().casefold() == "all") or (_w_before_bet > 0 and bet >= 10000 and (bet / _w_before_bet) >= 0.90)
        _jackpot_prob = 0.08 if (bet > 500000 or (_is_all_in and bet >= 10000)) else 0.06

        is_win = SECURE_RNG.random() < win_prob
        if is_win:
            if SECURE_RNG.random() < _jackpot_prob:
                sym = "🍉"
                payout = bet * 3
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

    def _slot_machine_box(m0: str, m1: str, m2: str, lever_down: bool = False) -> str:
        return (
            "╔═══════════════╗\n"
            f"║  {m0}  │  {m1}  │  {m2}  ║\n"
            "╚═══════════════╝"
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
        (0.32, make_econ_embed("🎰 ΛΞTHER SLOTS", f"{_slot_machine_box(_pick_diff(), _pick_diff(), _pick_diff(), lever_down=True)}\nTaruhan: **{format_cash(bet)}** • `Memutar reel...`", ECON_COLOR_PRIMARY)),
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
        bet = resolve_bet_amount(ctx.author.id, taruhan)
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

        deal_embed = make_econ_embed(
            "🃏 BLACKJACK • MEMBAGIKAN KARTU",
            f"**{ctx.author.display_name}** memasang taruhan **{format_cash(bet)}**...\n\n```\nDealer: [ 🂠 ] [ 🂠 ]\nKamu  : [ 🂠 ] [ 🂠 ]\n```\n🔄 `Mengocok & membagikan kartu...`",
            color=ECON_COLOR_PRIMARY,
        )
        msg = await _send_with_games_gif(ctx, deal_embed)
        await asyncio.sleep(0.45)

        if bj_hand_value(player_hand) == 21:
            dealer_hand, outcome = bj_resolve_dealer_hand(dealer_up, deck, 21, target_win)
            await msg.edit(embed=view.build_playing_embed())
            view.message = msg
            await view.finalize(None, dealer_hand, outcome, "Natural **21**!")
            return

        await msg.edit(embed=view.build_playing_embed(), view=view)
        view.message = msg
    except Exception:
        _active_games.discard(ctx.author.id)
        raise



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
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, user_id: int, guild_id: int | None, has_claimable: bool):
        super().__init__(timeout=90)
        self.message: discord.Message | None = None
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
    view.message = await ctx.send(embed=embed, view=view)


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
                        if is_win:
                            increment_weekly_contract(uid_stat, "mini_games", 1, db=db)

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
    if is_dev_private(ctx.author, opponent):
        return await send_dev_private_notice(ctx)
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
    reward = SECURE_RNG.randint(1000, 2000)
    _ACTIVE_TRIVIA_CHANNELS.add(ctx.channel.id)

    embed = make_econ_embed(
        "🧠 TRIVIA BERHADIAH",
        f"**{q}**\n\n🎁 Hadiah Tercepat: **{format_cash(reward)}**\n⏳ Waktu: **25 detik**",
        color=ECON_COLOR_PRIMARY
    )
    view = TriviaView(ctx.channel.id, ctx.guild.id, q, opts, ans_idx, reward)
    msg = await ctx.send(embed=embed, view=view)
    view.message = msg


class MarryView(discord.ui.View):
    def __init__(self, proposer: discord.Member, target: discord.Member, guild_id: int, ring_key: str):
        super().__init__(timeout=3600)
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
        await interaction.response.defer()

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
                        return await interaction.edit_original_response(
                            embed=make_econ_embed("❌ GAGAL", "Salah satu dari kalian sudah memiliki pasangan.", ECON_COLOR_ERROR),
                            view=self
                        )
                    _ensure_econ_account_tx(db, p_uid, now_iso)
                    cur = db.execute(
                        "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                        (price, now_iso, p_uid, price)
                    )
                    if cur.rowcount == 0:
                        return await interaction.edit_original_response(
                            embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Wallet {self.proposer.mention} tidak cukup untuk membeli **{get_ring_display_emoji(self.ring_key)} {ring['name']}** ({format_cash(price)}).", ECON_COLOR_ERROR),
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
        av1_bytes = None
        av2_bytes = None
        try:
            av1_bytes = await self.proposer.display_avatar.with_size(256).read()
        except Exception:
            pass
        try:
            av2_bytes = await self.target.display_avatar.with_size(256).read()
        except Exception:
            pass
        marry_gif = await generate_marriage_gif(
            self.proposer.display_name,
            self.target.display_name,
            self.ring_key,
            av1_bytes=av1_bytes,
            av2_bytes=av2_bytes,
        )
        embed = make_econ_embed(
            f"{get_ring_display_emoji(self.ring_key)} SELAMAT MENEMPUH HIDUP BARU!",
            (
                f"{self.proposer.mention} ❤️ {self.target.mention} kini resmi berpasangan!\n\n"
                f"**Cincin:** {get_ring_display_emoji(self.ring_key)} **{ring['name']}**\n"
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
                description=f"{r['art']} • +{r['daily_work_pct']}% Daily/Work"[:100],
                emoji=get_ring_display_emoji(k),
                default=(k == selected_key),
            ))
        super().__init__(placeholder="Pilih cincin pernikahan (10.000 - 150.000.000)...", min_values=1, max_values=1, options=options)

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
        self.done = False
        self.add_item(MarryRingSelect(ring_key))

    def build_embed(self) -> discord.Embed:
        r = MARRIAGE_RINGS[self.ring_key]
        acc = get_econ_account(self.proposer.id)
        saldo_ok = "✅ Saldo Wallet Cukup" if acc["wallet"] >= r["price"] else f"❌ Saldo kurang ({format_cash(acc['wallet'])})"
        return make_econ_embed(
            "💍 PILIH CINCIN LAMARAN",
            (
                f"Melamar: {self.target.mention}\n\n"
                f"**Cincin Dipilih:** {get_ring_display_emoji(self.ring_key)} **{r['name']}**\n"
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
        if self.done:
            return await interaction.response.send_message("Lamaran sudah diproses.", ephemeral=True)
        with get_db() as db:
            if db.execute("SELECT 1 FROM marriages WHERE user_id IN (?, ?)", (str(self.proposer.id), str(self.target.id))).fetchone():
                self.done = True
                for c in self.children:
                    c.disabled = True
                return await interaction.response.edit_message(
                    embed=make_econ_embed("❌ GAGAL", "Salah satu dari kalian sudah keburu memiliki pasangan.", ECON_COLOR_ERROR),
                    view=self
                )
        r = MARRIAGE_RINGS[self.ring_key]
        acc = get_econ_account(self.proposer.id)
        if acc["wallet"] < r["price"]:
            return await interaction.response.send_message(
                f"❌ Wallet tidak cukup! Butuh **{format_cash(r['price'])}** untuk {get_ring_display_emoji(self.ring_key)} **{r['name']}**.",
                ephemeral=True
            )
        self.done = True
        for c in self.children:
            c.disabled = True
        proposal_embed = make_econ_embed(
            f"{get_ring_display_emoji(self.ring_key)} LAMARAN PERNIKAHAN",
            (
                f"{self.proposer.mention} melamar {self.target.mention}!\n\n"
                f"**Cincin:** {get_ring_display_emoji(self.ring_key)} **{r['name']}** (**{format_cash(r['price'])}**)\n"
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
    r_em = get_ring_display_emoji(ring_key)
    embed = make_econ_embed(
        f"{r_em} KATALOG CINCIN • {r['name'].upper()}",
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
        f"{'▶ ' if k == ring_key else ''}{get_ring_display_emoji(k)} **{MARRIAGE_RINGS[k]['name']}** (`{k}`) — {format_cash(MARRIAGE_RINGS[k]['price'])}"
        for k in MARRIAGE_RING_ORDER
    ]
    _chunks = []
    _cur = []
    _cur_len = 0
    for _ln in summary_lines:
        _add = len(_ln) + (1 if _cur else 0)
        if _cur and _cur_len + _add > 950:
            _chunks.append("\n".join(_cur))
            _cur = [_ln]
            _cur_len = len(_ln)
        else:
            _cur.append(_ln)
            _cur_len += _add
    if _cur:
        _chunks.append("\n".join(_cur))
    for _i, _val in enumerate(_chunks, 1):
        _fname = "Daftar Semua Tier Cincin" if len(_chunks) == 1 else f"Daftar Tier Cincin ({_i}/{len(_chunks)})"
        embed.add_field(name=_fname, value=_val, inline=False)
    return embed


class RingShowcaseButton(discord.ui.Button):
    def __init__(self, ring_key: str, active_key: str):
        super().__init__(
            label=ring_key.title(),
            emoji=get_ring_display_emoji(ring_key),
            style=discord.ButtonStyle.primary if ring_key == active_key else discord.ButtonStyle.secondary,
        )
        self.ring_key = ring_key

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        embed = _build_ring_catalog_embed(self.ring_key)
        new_view = RingCatalogView(self.ring_key)
        ring_buf = await asyncio.to_thread(generate_single_ring_png, self.ring_key)
        if ring_buf is not None:
            rfile = discord.File(ring_buf, filename="ring_detail.png")
            embed.set_image(url="attachment://ring_detail.png")
            await interaction.edit_original_response(embed=embed, attachments=[rfile], view=new_view)
        else:
            await interaction.edit_original_response(embed=embed, view=new_view)


class RingCatalogView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, active_key: str = "silver"):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        for k in MARRIAGE_RING_ORDER:
            self.add_item(RingShowcaseButton(k, active_key))


@bot.command(name="rings", aliases=["cincin"])
async def rings_command(ctx):
    """Lihat katalog cincin pernikahan (10.000 - 150.000.000) beserta bentuk & efek spesialnya."""
    default_key = "silver"
    embed = _build_ring_catalog_embed(default_key)
    view = RingCatalogView(default_key)
    ring_buf = await asyncio.to_thread(generate_single_ring_png, default_key)
    if ring_buf is not None:
        rfile = discord.File(ring_buf, filename="ring_detail.png")
        embed.set_image(url="attachment://ring_detail.png")
        await ctx.send(embed=embed, file=rfile, view=view)
    else:
        await ctx.send(embed=embed, view=view)


@bot.command(name="marry", aliases=["nikah", "lamar"])
async def marry_command(ctx, pasangan: discord.Member, kode_cincin: str = None):
    """Lamar member lain dengan pilihan cincin (10.000 - 150.000.000 AETH Cash)."""
    if ctx.guild is None:
        return
    if is_dev_private(ctx.author, pasangan):
        return await send_dev_private_notice(ctx)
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
        valid_codes = ", ".join(f"`{k}`" for k in MARRIAGE_RING_ORDER)
        return await ctx.send(embed=make_econ_embed("❌ CINCIN TIDAK DITEMUKAN", f"Kode cincin: {valid_codes}. Ketik `!rings` untuk melihat detail.", ECON_COLOR_ERROR))

    r = MARRIAGE_RINGS[r_key]
    r_em = get_ring_display_emoji(r_key)
    acc = get_econ_account(ctx.author.id)
    if acc["wallet"] < r["price"]:
        return await ctx.send(embed=make_econ_embed("❌ SALDO TIDAK CUKUP", f"Harga {r_em} **{r['name']}** adalah **{format_cash(r['price'])}**.", ECON_COLOR_ERROR))

    embed = make_econ_embed(
        f"{r_em} LAMARAN PERNIKAHAN",
        (
            f"{ctx.author.mention} melamar {pasangan.mention}!\n\n"
            f"**Cincin:** {r_em} **{r['name']}** (**{format_cash(r['price'])}**)\n"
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
        valid_codes = ", ".join(f"`{k}`" for k in MARRIAGE_RING_ORDER[1:])
        return await ctx.send(embed=make_econ_embed("❌ CINCIN TIDAK DITEMUKAN", f"Kode valid: {valid_codes}. Ketik `!rings` untuk katalog.", ECON_COLOR_ERROR))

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
                return await ctx.send(embed=make_econ_embed("❌ TIDAK BISA DOWNGRADE", f"Cincin saat ini ({get_ring_display_emoji(old_key)} **{old_ring['name']}**) sudah setara atau lebih tinggi.", ECON_COLOR_ERROR))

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
        f"{get_ring_display_emoji(new_key)} CINCIN DI-UPGRADE!",
        (
            f"{ctx.author.mention} meng-upgrade cincin pasangan dengan <@{pid}>!\n\n"
            f"**Cincin Baru:** {get_ring_display_emoji(new_key)} **{new_ring['name']}**\n"
            f"**Bentuk:** `{new_ring['art']}`\n"
            f"**Biaya Selisih:** **{format_cash(diff)}**\n"
            f"**Efek Baru (Berdua):** {_format_ring_effects(new_ring)}"
        ),
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


def _couple_pair_key(u1: int | str, u2: int | str) -> str:
    a, b = sorted((int(u1), int(u2)))
    return f"{a}:{b}"


def _ensure_couple_bank_tx(db, pair_key: str, ts: str):
    db.execute(
        """INSERT OR IGNORE INTO couple_banks (pair_key, balance, last_anniv_days, last_date_at, updated_at)
        VALUES (?, 0, 0, NULL, ?)""",
        (pair_key, ts)
    )


class DivorceConfirmView(discord.ui.View):
    def __init__(self, author_id: int, partner_id: str, guild_id: str | None, ring_name: str, cbal: int):
        super().__init__(timeout=60)
        self.author_id = author_id
        self.partner_id = partner_id
        self.guild_id = guild_id
        self.ring_name = ring_name
        self.cbal = cbal
        self.done = False

    @discord.ui.button(label="💔 Ya, Konfirmasi Cerai", style=discord.ButtonStyle.danger)
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("Hanya pengaju perceraian yang bisa menekan tombol ini.", ephemeral=True)
        if self.done:
            return
        self.done = True
        for c in self.children:
            c.disabled = True
        uid = str(self.author_id)
        now_iso = now_utc().isoformat()
        split_note = ""
        first_id, second_id = sorted([int(uid), int(self.partner_id)])
        async with get_user_lock(first_id):
            async with get_user_lock(second_id):
                with get_db_immediate() as db:
                    row = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
                    if not row or row["partner_id"] != self.partner_id:
                        return await interaction.response.edit_message(
                            embed=make_econ_embed("ℹ️ DIBATALKAN", "Status pernikahan sudah berubah.", ECON_COLOR_DARK),
                            view=self
                        )
                    pid = row["partner_id"]
                    pkey = _couple_pair_key(uid, pid)
                    cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
                    cbal = int(cb["balance"]) if cb else 0
                    if cbal > 0:
                        half_partner = cbal // 2
                        half_self = cbal - half_partner
                        _ensure_econ_account_tx(db, uid, now_iso)
                        _ensure_econ_account_tx(db, pid, now_iso)
                        if half_self > 0:
                            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (half_self, now_iso, uid))
                            acc_u = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                            _log_econ_tx(db, uid, "divorce_split", half_self, int(acc_u["wallet"]), int(acc_u["bank"]), "Pembagian Bank Couple (Cerai)", related_user_id=pid, guild_id=self.guild_id, timestamp=now_iso)
                        if half_partner > 0:
                            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (half_partner, now_iso, pid))
                            acc_p = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (pid,)).fetchone()
                            _log_econ_tx(db, pid, "divorce_split", half_partner, int(acc_p["wallet"]), int(acc_p["bank"]), "Pembagian Bank Couple (Cerai)", related_user_id=uid, guild_id=self.guild_id, timestamp=now_iso)
                        split_note = f"\n\n🏦 Saldo Bank Couple (**{format_cash(cbal)}**) dibagi rata (**{format_cash(half_self)}** / **{format_cash(half_partner)}**) ke Wallet masing-masing."
                    db.execute("DELETE FROM couple_banks WHERE pair_key = ?", (pkey,))
                    db.execute("DELETE FROM marriages WHERE user_id IN (?, ?)", (uid, pid))
        await interaction.response.edit_message(
            embed=make_econ_embed("💔 BERPISAH", f"{interaction.user.mention} dan <@{self.partner_id}> kini resmi berpisah.{split_note}", color=ECON_COLOR_DARK),
            view=self
        )

    @discord.ui.button(label="✖️ Batal", style=discord.ButtonStyle.secondary)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message("Hanya pengaju perceraian yang bisa membatalkan.", ephemeral=True)
        self.done = True
        for c in self.children:
            c.disabled = True
        await interaction.response.edit_message(
            embed=make_econ_embed("💚 DIBATALKAN", "Perceraian dibatalkan. Pernikahan tetap utuh!", ECON_COLOR_SUCCESS),
            view=self
        )


@bot.command(name="divorce", aliases=["cerai"])
async def divorce_command(ctx):
    """Berpisah dari pasangan saat ini dengan konfirmasi (saldo Bank Couple dibagi rata)."""
    uid = str(ctx.author.id)
    with get_db() as db:
        row = db.execute("SELECT partner_id, ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return await ctx.send(embed=make_econ_embed("ℹ️ BELUM BERPASANGAN", "Kamu belum memiliki pasangan.", ECON_COLOR_DARK))
        pid = row["partner_id"]
        r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
        r_name = MARRIAGE_RINGS[r_key]["name"]
        pkey = _couple_pair_key(uid, pid)
        cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
        cbal = int(cb["balance"]) if cb else 0
    gid = str(ctx.guild.id) if ctx.guild else None
    embed = make_econ_embed(
        "⚠️ KONFIRMASI PERCERAIAN",
        (
            f"Kamu yakin ingin berpisah dari <@{pid}>?\n\n"
            f"💍 **Cincin yang hangus (tanpa refund):** **{r_name}**\n"
            f"🏦 **Saldo Bank Couple:** **{format_cash(cbal)}** (akan dibagi rata ke Wallet berdua)\n\n"
            f"Tekan tombol di bawah dalam **60 detik** untuk melanjutkan atau membatalkan."
        ),
        color=ECON_COLOR_ERROR
    )
    await ctx.send(embed=embed, view=DivorceConfirmView(ctx.author.id, pid, gid, r_name, cbal))


@bot.group(name="couple", invoke_without_command=True)
async def couple_command(ctx):
    """Lihat status pernikahan, Anniversary & saldo Bank Couple."""
    uid = str(ctx.author.id)
    now = now_utc()
    now_iso = now.isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    with get_db_immediate() as db:
        row = db.execute("SELECT partner_id, married_at, ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return await ctx.send(embed=make_econ_embed(
                "💍 BELUM BERPASANGAN",
                "Kamu belum menikah. Gunakan `!marry @pasangan` atau lihat katalog cincin dengan `!rings`.",
                ECON_COLOR_DARK
            ))
        pid = row["partner_id"]
        r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
        married_at = datetime.fromisoformat(row["married_at"])
        elapsed = max(timedelta(0), now - married_at)
        days_married = elapsed.days
        hours_rem = elapsed.seconds // 3600

        pkey = _couple_pair_key(uid, pid)
        _ensure_couple_bank_tx(db, pkey, now_iso)
        cb = db.execute("SELECT balance, last_anniv_days, last_date_at FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
        cbal = int(cb["balance"])
        last_anniv = int(cb["last_anniv_days"])

        anniv_claimed = []
        for m_days, m_reward, m_title in COUPLE_ANNIV_MILESTONES:
            if days_married >= m_days and last_anniv < m_days:
                cbal += m_reward
                last_anniv = m_days
                anniv_claimed.append((m_title, m_reward))

        if anniv_claimed:
            db.execute(
                "UPDATE couple_banks SET balance = ?, last_anniv_days = ?, updated_at = ? WHERE pair_key = ?",
                (cbal, last_anniv, now_iso, pkey)
            )
            total_anniv = sum(r for _, r in anniv_claimed)
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "couple_anniversary", total_anniv,
                int(acc["wallet"]), int(acc["bank"]),
                f"Bonus Anniversary ke Bank Couple ({anniv_claimed[-1][0]})",
                related_user_id=pid, guild_id=gid, timestamp=now_iso
            )

    ring = MARRIAGE_RINGS[r_key]
    r_em = get_ring_display_emoji(r_key)
    next_m = next(((d, rew, t) for d, rew, t in COUPLE_ANNIV_MILESTONES if days_married < d), None)
    next_txt = f"**{next_m[2]}** (hadiah **{format_cash(next_m[1])}**, sisa {next_m[0] - days_married} hari)" if next_m else "🏆 Semua milestone Anniversary tercapai!"

    desc_lines = [
        f"💑 **Pasangan:** {ctx.author.mention} ❤️ <@{pid}>",
        f"⏳ **Umur Pernikahan:** **{days_married} hari {hours_rem} jam**",
        f"{r_em} **Cincin Aktif:** **{ring['name']}** (`{r_key}`)",
        f"✨ **Efek Berdua:** {_format_ring_effects(ring)}",
        f"🏦 **Saldo Bank Couple:** **{format_cash(cbal)}**",
        f"🎉 **Anniversary Berikutnya:** {next_txt}",
    ]
    if anniv_claimed:
        bonuses_txt = ", ".join(f"**{t}** (+{format_cash(rew)})" for t, rew in anniv_claimed)
        desc_lines.append(f"\n🎊 **SELAMAT ANNIVERSARY!** Klaim otomatis masuk ke Bank Couple: {bonuses_txt}!")

    embed = make_econ_embed("💑 COUPLE & ANNIVERSARY HUB", "\n".join(desc_lines), color=ECON_COLOR_ACCENT)
    embed.add_field(
        name="Perintah Couple",
        value="`!couple deposit <jumlah>` • `!couple withdraw <jumlah>` • `!date` • `!upgradering <kode>`",
        inline=False
    )
    await ctx.send(embed=embed)


@couple_command.command(name="deposit", aliases=["dep", "nabung"])
async def couple_deposit(ctx, jumlah: str):
    """Nabung AETH Cash dari Wallet ke Bank Couple."""
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            row = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
            if not row:
                return await send_econ_error(ctx, "Kamu belum menikah. Gunakan `!marry @pasangan` terlebih dahulu.")
            pid = row["partner_id"]
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            wallet = int(acc["wallet"])
            try:
                amount = parse_amount(jumlah, wallet)
            except ValueError as err:
                return await send_econ_error(ctx, str(err))
            if amount <= 0 or wallet < amount:
                return await send_econ_error(ctx, f"Saldo Wallet tidak cukup (Wallet: {format_cash(wallet)}).")

            pkey = _couple_pair_key(uid, pid)
            _ensure_couple_bank_tx(db, pkey, now_iso)
            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (amount, now_iso, uid))
            db.execute("UPDATE couple_banks SET balance = balance + ?, updated_at = ? WHERE pair_key = ?", (amount, now_iso, pkey))
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            new_cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
            _log_econ_tx(
                db, uid, "couple_deposit", -amount,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                "Setor ke Bank Couple", related_user_id=pid, guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🏦 SETOR BANK COUPLE BERHASIL",
        f"{ctx.author.mention} menabung **{format_cash(amount)}** ke Bank Couple bersama <@{pid}>.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet Kamu", value=format_cash(int(new_acc["wallet"])), inline=True)
    embed.add_field(name="🏦 Bank Couple", value=f"**{format_cash(int(new_cb['balance']))}**", inline=True)
    await ctx.send(embed=embed)


@couple_command.command(name="withdraw", aliases=["wd", "tarik"])
async def couple_withdraw(ctx, jumlah: str):
    """Tarik AETH Cash dari Bank Couple ke Wallet."""
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            row = db.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (uid,)).fetchone()
            if not row:
                return await send_econ_error(ctx, "Kamu belum menikah.")
            pid = row["partner_id"]
            pkey = _couple_pair_key(uid, pid)
            _ensure_couple_bank_tx(db, pkey, now_iso)
            cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
            cbal = int(cb["balance"])
            try:
                amount = parse_amount(jumlah, cbal)
            except ValueError as err:
                return await send_econ_error(ctx, str(err))
            if amount <= 0 or cbal < amount:
                return await send_econ_error(ctx, f"Saldo Bank Couple tidak cukup (Saldo: {format_cash(cbal)}).")

            _ensure_econ_account_tx(db, uid, now_iso)
            wd_cur = db.execute("UPDATE couple_banks SET balance = balance - ?, updated_at = ? WHERE pair_key = ? AND balance >= ?", (amount, now_iso, pkey, amount))
            if wd_cur.rowcount == 0:
                return await send_econ_error(ctx, "Saldo Bank Couple tidak mencukupi atau baru saja berubah.")
            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (amount, now_iso, uid))
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            new_cb = db.execute("SELECT balance FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
            _log_econ_tx(
                db, uid, "couple_withdraw", amount,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                "Tarik dari Bank Couple", related_user_id=pid, guild_id=gid, timestamp=now_iso
            )

    embed = make_econ_embed(
        "🏦 TARIK BANK COUPLE BERHASIL",
        f"{ctx.author.mention} menarik **{format_cash(amount)}** dari Bank Couple ke Wallet.",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="💳 Wallet Kamu", value=f"**{format_cash(int(new_acc['wallet']))}**", inline=True)
    embed.add_field(name="🏦 Bank Couple", value=format_cash(int(new_cb["balance"])), inline=True)
    await ctx.send(embed=embed)


COUPLE_DATE_SCENARIOS = [
    ("☕ Ngopi Santai di Cyber Cafe", "menikmati latte hangat dan ngobrol santai berdua"),
    ("🎬 Nonton Film Tengah Malam", "nonton film favorit di kursi VIP sambil berbagi popcorn"),
    ("🌃 Jalan Malam di Rooftop Kota", "melihat lampu kota dari atas gedung sambil foto bareng"),
    ("🍜 Kulineran Street Food", "berburu jajanan malam dan ketawa bareng sampai kenyang"),
    ("🎮 Main Arcade Berdua", "adu skor di mesin arcade dan menangin boneka couple"),
]


@bot.command(name="date", aliases=["kencan"])
async def date_command(ctx):
    """Kencan bersama pasangan (Jeda Pakai 12 jam) untuk mengisi Bank Couple!"""
    uid = str(ctx.author.id)
    now = now_utc()
    now_iso = now.isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    with get_db_immediate() as db:
        row = db.execute("SELECT partner_id, ring_key FROM marriages WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            return await send_econ_error(ctx, "Kamu belum menikah. Gunakan `!marry @pasangan` terlebih dahulu.")
        pid = row["partner_id"]
        r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
        ring = MARRIAGE_RINGS[r_key]
        pkey = _couple_pair_key(uid, pid)
        _ensure_couple_bank_tx(db, pkey, now_iso)
        cb = db.execute("SELECT balance, last_date_at FROM couple_banks WHERE pair_key = ?", (pkey,)).fetchone()
        if cb["last_date_at"]:
            last_dt = datetime.fromisoformat(cb["last_date_at"])
            next_dt = last_dt + timedelta(hours=COUPLE_DATE_COOLDOWN_HOURS)
            if now < next_dt:
                rem = int((next_dt - now).total_seconds())
                return await ctx.send(embed=make_econ_embed(
                    "⏳ JEDA PAKAI DATE",
                    f"Kamu dan <@{pid}> baru saja berkencan.\nKencan berikutnya tersedia dalam **{format_time(rem)}**.",
                    color=ECON_COLOR_DARK
                ))

        base_rew = SECURE_RNG.randint(COUPLE_DATE_MIN_REWARD, COUPLE_DATE_MAX_REWARD)
        ring_bonus = int(base_rew * (ring.get("daily_work_pct", 0) / 100.0))
        total_rew = base_rew + ring_bonus
        new_cbal = int(cb["balance"]) + total_rew
        db.execute(
            "UPDATE couple_banks SET balance = ?, last_date_at = ?, updated_at = ? WHERE pair_key = ?",
            (new_cbal, now_iso, now_iso, pkey)
        )
        _ensure_econ_account_tx(db, uid, now_iso)
        acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
        _log_econ_tx(
            db, uid, "couple_date", total_rew,
            int(acc["wallet"]), int(acc["bank"]),
            "Bonus Kencan Couple ke Bank Couple", related_user_id=pid, guild_id=gid, timestamp=now_iso
        )

    place, act = SECURE_RNG.choice(COUPLE_DATE_SCENARIOS)
    embed = make_econ_embed(
        f"💞 COUPLE DATE • {place}",
        (
            f"{ctx.author.mention} dan <@{pid}> {act}!\n\n"
            f"🎁 **Hadiah Kencan:** **+{format_cash(total_rew)}** masuk ke **Bank Couple**!\n"
            f"🏦 **Saldo Bank Couple:** **{format_cash(new_cbal)}**"
        ),
        color=ECON_COLOR_ACCENT
    )
    if ring_bonus > 0:
        embed.add_field(name=f"{get_ring_display_emoji(r_key)} Bonus Cincin (+{ring['daily_work_pct']}%)", value=f"+{format_cash(ring_bonus)}", inline=True)
    embed.add_field(name="⏱️ Jeda Pakai", value=f"{COUPLE_DATE_COOLDOWN_HOURS} jam", inline=True)
    await ctx.send(embed=embed)


SPIN_REWARDS = [
    (30, 1000, "🪙 Receh Hoki"),
    (28, 2500, "💵 Lumayan Banget"),
    (20, 5000, "💰 Rezeki Harian"),
    (12, 10000, "💎 Jackpot Mini"),
    (7, 20000, "🌟 Super Lucky"),
    (3, 50000, "👑 MEGA JACKPOT"),
]


@bot.command(name="spin", aliases=["wheel", "luckywheel"])
async def spin_command(ctx):
    """Putar Roda Hoki Harian gratis (1x per 24 jam) berhadiah hingga 50.000 AETH Cash!"""
    uid = str(ctx.author.id)
    now = now_utc()
    now_iso = now.isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            cd = db.execute(
                "SELECT next_available_at FROM economy_cooldowns WHERE user_id = ? AND command_name = 'spin'",
                (uid,)
            ).fetchone()
            if cd:
                next_at = datetime.fromisoformat(cd["next_available_at"])
                if now < next_at:
                    rem = int((next_at - now).total_seconds())
                    return await ctx.send(embed=make_econ_embed(
                        "⏳ JEDA PAKAI SPIN",
                        f"Roda Hoki harian sudah diputar.\nPutaran berikutnya tersedia dalam **{format_time(rem)}**.",
                        color=ECON_COLOR_DARK
                    ))

            roll = SECURE_RNG.randint(1, 100)
            cum = 0
            won_amt, won_label = SPIN_REWARDS[0][1], SPIN_REWARDS[0][2]
            for weight, amt, label in SPIN_REWARDS:
                cum += weight
                if roll <= cum:
                    won_amt, won_label = amt, label
                    break

            next_avail = (now + timedelta(hours=SPIN_COOLDOWN_HOURS)).isoformat()
            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (won_amt, now_iso, uid))
            acc_row = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            db.execute(
                """INSERT INTO economy_cooldowns (user_id, command_name, last_used_at, next_available_at, streak)
                VALUES (?, 'spin', ?, ?, 1)
                ON CONFLICT(user_id, command_name) DO UPDATE SET
                    last_used_at = excluded.last_used_at,
                    next_available_at = excluded.next_available_at""",
                (uid, now_iso, next_avail)
            )
            _log_econ_tx(
                db, uid, "spin", won_amt,
                int(acc_row["wallet"]), int(acc_row["bank"]),
                f"Roda Hoki Harian ({won_label})",
                guild_id=gid, timestamp=now_iso
            )

    frames = [
        (0.32, make_econ_embed("🎡 RODA HOKI HARIAN", f"**{ctx.author.display_name}** menarik tuas roda...\n\n```\n        ▼\n[ 🪙 1.000 | 💰 5.000 | 💎 15.000 ]\n```\n🌀 `Berputar kencang...`", ECON_COLOR_PRIMARY)),
        (0.40, make_econ_embed("🎡 RODA HOKI HARIAN", f"**{ctx.author.display_name}** memutar roda...\n\n```\n        ▼\n[ 🎁 2.500 | ⚡ 10.000 | 👑 50.000 ]\n```\n⏳ `Putaran melambat...`", ECON_COLOR_PRIMARY)),
        (0.50, make_econ_embed("🎡 RODA HOKI HARIAN", f"**{ctx.author.display_name}** memutar roda...\n\n```\n        ▼\n[ ... | {won_label} | ... ]\n```\n✨ `Hampir berhenti!`", ECON_COLOR_PRIMARY)),
    ]
    final_embed = make_econ_embed(
        f"🎡 RODA HOKI • {won_label}",
        (
            f"Selamat {ctx.author.mention}! Roda berhenti di **{won_label}**!\n\n"
            f"🎁 **Hadiah:** **+{format_cash(won_amt)}** masuk ke Wallet."
        ),
        color=ECON_COLOR_ACCENT
    )
    final_embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc_row['wallet']))}**", inline=True)
    final_embed.add_field(name="⏱️ Jeda Pakai", value=f"{SPIN_COOLDOWN_HOURS} jam", inline=True)
    await _animate_embed_frames(ctx, frames, final_embed, delay=0.45)



# =========================================
# AETH STOCK MARKET (DYNAMIC ACTIVITY-BASED)
# =========================================

def fetch_stock_market_data(guild: discord.Guild = None):
    with get_db() as db:
        ensure_stock_market_seeded(db)
        rows = [dict(r) for r in db.execute("SELECT * FROM stock_market ORDER BY base_price DESC").fetchall()]
        hist_by_sym = {}
        for r in rows:
            sym = r["symbol"]
            hrows = db.execute(
                "SELECT price, activity_score, recorded_at FROM stock_history WHERE symbol = ? ORDER BY id DESC LIMIT 144",
                (sym,)
            ).fetchall()
            hist_by_sym[sym] = [dict(h) for h in reversed(hrows)]
        alert_ch_id = None
        if guild is not None:
            srow = db.execute("SELECT channel_id FROM stock_settings WHERE guild_id = ?", (str(guild.id),)).fetchone()
            if srow:
                alert_ch_id = srow["channel_id"]
    return rows, hist_by_sym, alert_ch_id


def build_stock_market_embed(guild: discord.Guild = None, focus_sym: str = "AETH", rows: list[dict] = None, alert_ch_id: str = None) -> discord.Embed:
    from streak_emojis import get_stock_trend_emoji

    if rows is None:
        rows, _, alert_ch_id = fetch_stock_market_data(guild)

    ticker_lines = []
    for r in rows:
        sym = r["symbol"]
        meta = STOCK_DEFS.get(sym, {})
        emoji = meta.get("emoji", "📊")
        cur_p = int(r["current_price"])
        prev_p = int(r["prev_price"] or cur_p)
        diff = cur_p - prev_p
        pct = (diff / max(1, prev_p)) * 100.0
        if diff > 0:
            t_emo = get_stock_trend_emoji("up")
            pct_str = f"+{pct:.1f}%"
        elif diff < 0:
            t_emo = get_stock_trend_emoji("down")
            pct_str = f"{pct:.1f}%"
        else:
            t_emo = get_stock_trend_emoji("flat")
            pct_str = "0.0%"
        tb = float((r["trend_bias"] if "trend_bias" in r.keys() else 0.0) or 0.0)
        regime_str = "Bullish" if tb > 0.005 else ("Bearish" if tb < -0.005 else "Sideways")
        active_tag = " ◀" if sym == focus_sym else ""
        ticker_lines.append(
            f"{emoji} **`{sym:<5}`**{active_tag} │ **{format_cash(cur_p)}** │ {t_emo} `{pct_str:>6}` │ *{regime_str}*"
        )

    notif_line = f"<#{alert_ch_id}>" if alert_ch_id else "Belum diset (`!stock channel #ch`)"
    embed = make_econ_embed(
        f"📈 ΛΞTHERBØT STOCK EXCHANGE • CHART: {focus_sym}",
        (
            "\n".join(ticker_lines)
            + "\n\n**Trade:** `!trade buy <KODE> <jml>` • `!trade sell <KODE> <jml|all>`\n"
            + f"**Broadcast FOMO:** {notif_line}"
        ),
        color=0x0F172A,
    )
    embed.set_image(url="attachment://stock_market.gif")
    embed.set_footer(text="ΛΞTHERBØT • Live Candlestick + MA5 • Update tiap 10 menit")
    return embed

def _fetch_stock_trade_flow_24h(symbols: list[str]) -> dict[str, dict]:
    """Ambil jumlah transaksi beli/jual riil 24 jam terakhir dari economy_transactions (tanpa ubah schema)."""
    flow: dict[str, dict] = {}
    if not symbols:
        return flow
    try:
        cutoff = (now_utc() - timedelta(hours=24)).isoformat()
        with get_db() as db:
            for sym in symbols:
                pat = f"% {sym} @%"
                tx_rows = db.execute(
                    """SELECT tx_type, COUNT(*) AS cnt, COALESCE(SUM(ABS(amount)), 0) AS vol
                    FROM economy_transactions
                    WHERE created_at >= ? AND tx_type IN ('stock_buy', 'stock_sell') AND description LIKE ?
                    GROUP BY tx_type""",
                    (cutoff, pat),
                ).fetchall()
                b_cnt = s_cnt = b_vol = s_vol = 0
                for tr in tx_rows:
                    if tr["tx_type"] == "stock_buy":
                        b_cnt = int(tr["cnt"] or 0)
                        b_vol = int(tr["vol"] or 0)
                    elif tr["tx_type"] == "stock_sell":
                        s_cnt = int(tr["cnt"] or 0)
                        s_vol = int(tr["vol"] or 0)
                flow[sym] = {
                    "buy_count": b_cnt,
                    "sell_count": s_cnt,
                    "buy_volume": b_vol,
                    "sell_volume": s_vol,
                }
    except Exception:
        return {}
    return flow


async def build_stock_market_payload_async(guild: discord.Guild = None, focus_sym: str = "AETH", layout_mode: str = "desktop"):
    """Async Aether Guard wrapper for Stock Terminal GIF (cached 45s, Semaphore(1) queue)."""
    from streak_emojis import render_stock_market_gif

    def _fetch():
        rows, hist_by_sym, alert_ch_id = fetch_stock_market_data(guild)
        flow_by_sym = _fetch_stock_trade_flow_24h([r["symbol"] for r in rows])
        embed = build_stock_market_embed(guild, focus_sym=focus_sym, rows=rows, alert_ch_id=alert_ch_id)
        return rows, hist_by_sym, flow_by_sym, embed

    rows, hist_by_sym, flow_by_sym, embed = await asyncio.to_thread(_fetch)
    try:
        from aether_guard import make_cache_key, run_guarded_render
        _rows_sig = [
            (
                r.get("symbol"), r.get("name"), r.get("sector"),
                r.get("current_price"), r.get("prev_price"), r.get("open_price"),
                r.get("last_price"), r.get("change_pct"),
            )
            for r in rows
        ]
        _hist_sig = {
            str(sym): hist_by_sym.get(sym, [])
            for sym in sorted(hist_by_sym.keys())
        }
        _ck = make_cache_key(
            f"stock_{layout_mode}",
            focus_sym,
            {"r": _rows_sig, "h": _hist_sig, "f": flow_by_sym},
        )
        gif_buf = await run_guarded_render(
            render_stock_market_gif,
            rows, hist_by_sym,
            cache_key=_ck,
            ttl=45.0,
            focus_sym=focus_sym,
            trade_flow_by_sym=flow_by_sym,
            layout_mode=layout_mode,
        )
    except ImportError:
        gif_buf = await asyncio.to_thread(
            render_stock_market_gif,
            rows, hist_by_sym,
            focus_sym=focus_sym,
            trade_flow_by_sym=flow_by_sym,
            layout_mode=layout_mode,
        )
    file = discord.File(gif_buf, filename="stock_market.gif")
    return embed, file


def _build_portfolio_embed(user: discord.abc.User, page: int = 0, per_page: int = 3) -> tuple[discord.Embed, int]:
    from streak_emojis import get_stock_trend_emoji

    uid = str(user.id)
    with get_db() as db:
        ensure_stock_market_seeded(db)
        rows = db.execute(
            """SELECT p.symbol, p.shares, p.avg_buy_price, m.current_price, m.name
            FROM stock_portfolios p
            JOIN stock_market m ON p.symbol = m.symbol
            WHERE p.user_id = ? AND p.shares > 0
            ORDER BY (p.shares * m.current_price) DESC""",
            (uid,)
        ).fetchall()

    if not rows:
        return (
            make_econ_embed(
                f"💼 PORTOFOLIO • {user.display_name}",
                "Portofolio saham masih kosong.\nMulai investasi dengan `!trade buy AETH 5`!",
                color=ECON_COLOR_DARK,
            ),
            1,
        )

    total_val = 0
    total_cost = 0.0
    for r in rows:
        shares = int(r["shares"])
        total_val += shares * int(r["current_price"])
        total_cost += shares * float(r["avg_buy_price"])

    tot_pnl = int(round(total_val - total_cost))
    tot_pct = ((total_val - total_cost) / max(1.0, total_cost)) * 100.0
    tot_sign = "+" if tot_pnl >= 0 else ""

    total_pages = max(1, (len(rows) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    slice_rows = rows[page * per_page:(page + 1) * per_page]

    embed = make_econ_embed(
        f"💼 PORTOFOLIO SAHAM • {user.display_name}",
        f"**{len(rows)} emiten** aktif • Hal **{page + 1}/{total_pages}** • Jual: `!trade sell <KODE> <jml|all>`",
        color=ECON_COLOR_ACCENT if tot_pnl >= 0 else ECON_COLOR_DANGER,
    )

    for idx, r in enumerate(slice_rows):
        sym = r["symbol"]
        emoji = STOCK_DEFS.get(sym, {}).get("emoji", "📊")
        shares = int(r["shares"])
        avg_p = float(r["avg_buy_price"])
        cur_p = int(r["current_price"])
        val = shares * cur_p
        cost = shares * avg_p
        pnl = int(round(val - cost))
        pnl_pct = ((val - cost) / max(1.0, cost)) * 100.0
        sign = "+" if pnl >= 0 else ""
        t_emo = get_stock_trend_emoji("up" if pnl >= 0 else "down")
        divider = "\n────────────────────────" if idx < len(slice_rows) - 1 else ""
        embed.add_field(
            name=f"{emoji} {sym} — {r['name']} (`{shares}` lembar) {t_emo}",
            value=(
                f"• Avg Beli: `{format_cash(int(round(avg_p)))}`  │  Kini: `{format_cash(cur_p)}`\n"
                f"• Nilai: **{format_cash(val)}**  │  P/L: **{sign}{format_cash(pnl)}** (`{sign}{pnl_pct:.1f}%`)"
                f"{divider}"
            ),
            inline=False,
        )

    embed.add_field(name="💰 Total Nilai Portofolio", value=f"**{format_cash(total_val)}**", inline=True)
    embed.add_field(name="📈 Unrealized P/L", value=f"**{tot_sign}{format_cash(tot_pnl)}** (`{tot_sign}{tot_pct:.1f}%`)", inline=True)
    return embed, total_pages


class PortfolioView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, target_user: discord.abc.User, page: int = 0, total_pages: int = 1):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.target_user = target_user
        self.page = page
        self.total_pages = total_pages
        self._sync_buttons()

    def _sync_buttons(self):
        self.prev_btn.disabled = (self.page <= 0)
        self.next_btn.disabled = (self.page >= self.total_pages - 1)

    @discord.ui.button(label="Prev", style=discord.ButtonStyle.secondary, emoji="◀️")
    async def prev_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = max(0, self.page - 1)
        embed, self.total_pages = _build_portfolio_embed(self.target_user, page=self.page)
        self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Refresh", style=discord.ButtonStyle.primary, emoji="🔄")
    async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed, self.total_pages = _build_portfolio_embed(self.target_user, page=self.page)
        self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Next", style=discord.ButtonStyle.secondary, emoji="▶️")
    async def next_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = min(self.total_pages - 1, self.page + 1)
        embed, self.total_pages = _build_portfolio_embed(self.target_user, page=self.page)
        self._sync_buttons()
        await interaction.response.edit_message(embed=embed, view=self)


class _StockTickerButton(discord.ui.Button):
    def __init__(self, sym: str, emoji: str, active: bool):
        super().__init__(
            label=sym,
            emoji=emoji,
            style=discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary,
            row=0,
        )
        self.sym = sym

    async def callback(self, interaction: discord.Interaction):
        view: StockMarketView = self.view
        await interaction.response.defer()
        view.focus_sym = self.sym
        view._sync_ticker_styles()
        try:
            embed, file = await build_stock_market_payload_async(interaction.guild, self.sym, view.layout_mode)
        except Exception as _q_err:
            if type(_q_err).__name__ in ("RenderQueueFullError", "RenderQueueTimeoutError"):
                return await interaction.followup.send(str(_q_err), ephemeral=True)
            raise
        await interaction.edit_original_response(embed=embed, attachments=[file], view=view)


class StockMarketView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, focus_sym: str = "AETH", layout_mode: str = "desktop"):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.focus_sym = focus_sym
        self.layout_mode = "mobile" if str(layout_mode).lower() == "mobile" else "desktop"
        self._ticker_buttons: list[_StockTickerButton] = []
        for sym, meta in STOCK_DEFS.items():
            btn = _StockTickerButton(sym, meta.get("emoji", "📊"), active=(sym == focus_sym))
            self._ticker_buttons.append(btn)
            self.add_item(btn)
        self._sync_mode_button()

    def _sync_ticker_styles(self):
        for btn in self._ticker_buttons:
            btn.style = discord.ButtonStyle.primary if btn.sym == self.focus_sym else discord.ButtonStyle.secondary

    def _sync_mode_button(self):
        if self.layout_mode == "mobile":
            self.mode_btn.label = "Mode PC"
            self.mode_btn.emoji = "🖥️"
        else:
            self.mode_btn.label = "Mode HP"
            self.mode_btn.emoji = "📱"

    @discord.ui.button(label="Mode HP", style=discord.ButtonStyle.secondary, emoji="📱", row=1)
    async def mode_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        self.layout_mode = "desktop" if self.layout_mode == "mobile" else "mobile"
        self._sync_mode_button()
        try:
            embed, file = await build_stock_market_payload_async(interaction.guild, self.focus_sym, self.layout_mode)
        except Exception as _q_err:
            if type(_q_err).__name__ in ("RenderQueueFullError", "RenderQueueTimeoutError"):
                return await interaction.followup.send(str(_q_err), ephemeral=True)
            raise
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    @discord.ui.button(label="Refresh Harga", style=discord.ButtonStyle.success, emoji="🔄", row=1)
    async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        try:
            embed, file = await build_stock_market_payload_async(interaction.guild, self.focus_sym, self.layout_mode)
        except Exception as _q_err:
            if type(_q_err).__name__ in ("RenderQueueFullError", "RenderQueueTimeoutError"):
                return await interaction.followup.send(str(_q_err), ephemeral=True)
            raise
        await interaction.edit_original_response(embed=embed, attachments=[file], view=self)

    @discord.ui.button(label="Portofolio Saya", style=discord.ButtonStyle.secondary, emoji="💼", row=1)
    async def portfolio_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed, tot_pages = _build_portfolio_embed(interaction.user, page=0)
        await interaction.response.send_message(embed=embed, view=PortfolioView(interaction.user, 0, tot_pages), ephemeral=True)

    @discord.ui.button(label="Top Traders", style=discord.ButtonStyle.secondary, emoji="🏆", row=1)
    async def top_traders_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=_build_stock_top_embed(interaction.guild), ephemeral=True)

    @discord.ui.button(label="Dividen Harian", style=discord.ButtonStyle.primary, emoji="💵", row=1)
    async def dividend_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        gid = interaction.guild.id if interaction.guild else None
        ok, _, msg = claim_daily_stock_dividend(interaction.user.id, guild_id=gid)
        color = ECON_COLOR_ACCENT if ok else ECON_COLOR_GOLD
        title = "💵 DIVIDEN SAHAM HARIAN" if ok else "ℹ️ INFO DIVIDEN SAHAM"
        await interaction.response.send_message(embed=make_econ_embed(title, msg, color=color), ephemeral=True)


@bot.group(name="stock", aliases=["saham", "stocks"], invoke_without_command=True)
async def stock_group(ctx):
    """Lihat bursa saham dinamis AETH Stock Market."""
    try:
        embed, file = await build_stock_market_payload_async(ctx.guild, "AETH")
    except Exception as _q_err:
        if type(_q_err).__name__ in ("RenderQueueFullError", "RenderQueueTimeoutError"):
            return await ctx.send(str(_q_err))
        raise
    _sv = StockMarketView(focus_sym="AETH")
    _sv.message = await ctx.send(embed=embed, file=file, view=_sv)


@stock_group.command(name="chart", aliases=["grafik"])
async def stock_chart(ctx, kode: str = "AETH"):
    """Lihat grafik pergerakan harga saham real-time: !stock chart <KODE>"""
    sym = (kode or "AETH").strip().upper()
    if sym not in STOCK_DEFS:
        valid = ", ".join(f"`{k}`" for k in STOCK_DEFS)
        return await send_econ_error(ctx, f"Kode saham tidak ditemukan. Pilihan: {valid}")

    with get_db() as db:
        ensure_stock_market_seeded(db)
        srow = db.execute(
            "SELECT symbol, name, sector, current_price, prev_price FROM stock_market WHERE symbol = ?",
            (sym,),
        ).fetchone()
        hrows = db.execute(
            "SELECT price FROM stock_history WHERE symbol = ? ORDER BY id DESC LIMIT 24",
            (sym,),
        ).fetchall()

    cur_price = int(srow["current_price"])
    prev_price = int(srow["prev_price"])
    prices = [int(r["price"]) for r in reversed(hrows)] if hrows else [prev_price, cur_price]
    buf = await asyncio.to_thread(
        generate_stock_chart_png,
        sym,
        srow["name"],
        srow["sector"],
        prices,
        cur_price,
        prev_price,
    )
    pct = ((cur_price - prev_price) / max(1, prev_price)) * 100.0
    sign = "+" if pct >= 0 else ""
    emoji = STOCK_DEFS[sym]["emoji"]
    emb = make_econ_embed(
        f"{emoji} GRAFIK SAHAM {sym} • {srow['name']}",
        (
            f"📊 Sektor: **{srow['sector']}**\n"
            f"💵 Harga Saat Ini: **{format_cash(cur_price)}** (`{sign}{pct:.2f}%`)\n"
            f"📈 Sampel Riwayat: **{len(prices)} sesi terakhir**"
        ),
        color=ECON_COLOR_ACCENT if cur_price >= prev_price else ECON_COLOR_DANGER,
    )
    if buf is not None:
        file = discord.File(buf, filename=f"stock_{sym}.png")
        emb.set_image(url=f"attachment://stock_{sym}.png")
        await ctx.send(embed=emb, file=file)
    else:
        await ctx.send(embed=emb)


_STOCK_TRADE_COOLDOWN_SEC = 10.0
_STOCK_SELL_FEE_RATE = 0.015  # Fee bursa 1.5% saat jual (cegah wash-trading/pump gratis)
_STOCK_LAST_TRADE_AT: dict[int, float] = {}


def _check_stock_trade_cd(user_id: int) -> float:
    now_m = time.monotonic()
    last = _STOCK_LAST_TRADE_AT.get(user_id, 0.0)
    rem = _STOCK_TRADE_COOLDOWN_SEC - (now_m - last)
    return rem if rem > 0 else 0.0


def _mark_stock_trade_cd(user_id: int) -> None:
    _STOCK_LAST_TRADE_AT[user_id] = time.monotonic()


@stock_group.command(name="buy", aliases=["beli"])
async def stock_buy(ctx, kode: str = None, jumlah: int = None):
    """Beli lembar saham: !stock buy <KODE> <jumlah>"""
    if not kode or jumlah is None:
        return await send_econ_error(ctx, "Format: `!stock buy <KODE> <jumlah>`\nContoh: `!stock buy AETH 10`")
    sym = kode.strip().upper()
    if sym not in STOCK_DEFS:
        valid = ", ".join(f"`{k}`" for k in STOCK_DEFS)
        return await send_econ_error(ctx, f"Kode saham tidak ditemukan. Pilihan: {valid}")
    if jumlah <= 0 or jumlah > 100000:
        return await send_econ_error(ctx, "Jumlah lembar harus antara `1` sampai `100.000`.")

    cd_rem = _check_stock_trade_cd(ctx.author.id)
    if cd_rem > 0:
        return await ctx.send(embed=make_econ_embed("⏳ JEDA PAKAI BURSA", f"Tunggu **{cd_rem:.1f} detik** lagi sebelum transaksi saham berikutnya.", color=ECON_COLOR_DANGER))
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None
    now_iso = now_utc().isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            ensure_stock_market_seeded(db)
            _ensure_econ_account_tx(db, uid, now_iso)
            srow = db.execute("SELECT current_price, name FROM stock_market WHERE symbol = ?", (sym,)).fetchone()
            price = int(srow["current_price"])
            cost = price * jumlah
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            wallet = int(acc["wallet"])
            if wallet < cost:
                return await send_econ_error(
                    ctx,
                    f"Saldo Wallet tidak cukup! Butuh **{format_cash(cost)}** untuk `{jumlah}` lembar **{sym}** "
                    f"(Wallet: **{format_cash(wallet)}**)."
                )

            existing = db.execute(
                "SELECT shares, avg_buy_price FROM stock_portfolios WHERE user_id = ? AND symbol = ?",
                (uid, sym)
            ).fetchone()
            old_shares = int(existing["shares"]) if existing else 0
            old_avg = float(existing["avg_buy_price"]) if existing else 0.0
            new_shares = old_shares + jumlah
            new_avg = ((old_shares * old_avg) + cost) / new_shares

            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (cost, now_iso, uid))
            db.execute(
                """INSERT INTO stock_portfolios (user_id, symbol, shares, avg_buy_price, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, symbol) DO UPDATE SET
                    shares = excluded.shares,
                    avg_buy_price = excluded.avg_buy_price,
                    updated_at = excluded.updated_at""",
                (uid, sym, new_shares, new_avg, now_iso)
            )
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "stock_buy", -cost,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                f"Beli {jumlah} {sym} @ {price}",
                guild_id=gid, timestamp=now_iso
            )
            increment_weekly_contract(ctx.author.id, "stock_trades", 1, db=db)
            base_p_b = int(STOCK_DEFS[sym]["base_price"])
            buy_impact = min(0.03, jumlah * 0.0010)
            new_market_p = min(int(base_p_b * 12), max(price, int(round(price * (1.0 + buy_impact)))))
            if new_market_p != price:
                db.execute("UPDATE stock_market SET prev_price = ?, current_price = ?, updated_at = ? WHERE symbol = ?", (price, new_market_p, now_iso, sym))
                db.execute("INSERT INTO stock_history (symbol, price, activity_score, recorded_at) VALUES (?, ?, ?, ?)", (sym, new_market_p, round(buy_impact, 4), now_iso))
    _mark_stock_trade_cd(ctx.author.id)

    emoji = STOCK_DEFS[sym]["emoji"]
    impact_line = f"\n📈 Efek Pasar: **{format_cash(price)} → {format_cash(new_market_p)}**" if new_market_p != price else ""
    embed = make_econ_embed(
        f"{emoji} PEMBELIAN SAHAM BERHASIL",
        (
            f"**{ctx.author.display_name}** membeli **{jumlah} lembar {sym}** ({srow['name']})\n"
            f"💵 Harga Eksekusi: **{format_cash(price)}** / lembar\n"
            f"💸 Total Dibayar: **-{format_cash(cost)}**\n"
            f"📦 Total Kepemilikan {sym}: **{new_shares} lembar**{impact_line}"
        ),
        color=ECON_COLOR_ACCENT,
    )
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(new_acc['wallet']))}**", inline=True)
    await ctx.send(embed=embed)


@stock_group.command(name="sell", aliases=["jual"])
async def stock_sell(ctx, kode: str = None, jumlah: str = None):
    """Jual lembar saham: !stock sell <KODE> <jumlah|all>"""
    if not kode or not jumlah:
        return await send_econ_error(ctx, "Format: `!stock sell <KODE> <jumlah|all>`\nContoh: `!stock sell AETH all`")
    sym = kode.strip().upper()
    if sym not in STOCK_DEFS:
        valid = ", ".join(f"`{k}`" for k in STOCK_DEFS)
        return await send_econ_error(ctx, f"Kode saham tidak ditemukan. Pilihan: {valid}")

    cd_rem = _check_stock_trade_cd(ctx.author.id)
    if cd_rem > 0:
        return await ctx.send(embed=make_econ_embed("⏳ JEDA PAKAI BURSA", f"Tunggu **{cd_rem:.1f} detik** lagi sebelum transaksi saham berikutnya.", color=ECON_COLOR_DANGER))
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None
    now_iso = now_utc().isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            ensure_stock_market_seeded(db)
            _ensure_econ_account_tx(db, uid, now_iso)
            port = db.execute(
                "SELECT shares, avg_buy_price FROM stock_portfolios WHERE user_id = ? AND symbol = ?",
                (uid, sym)
            ).fetchone()
            held = int(port["shares"]) if port else 0
            if held <= 0:
                return await send_econ_error(ctx, f"Kamu tidak memiliki saham **{sym}**.")

            raw_qty = jumlah.strip().casefold()
            if raw_qty in {"all", "semua", "max"}:
                qty = held
            elif raw_qty in {"half", "setengah"}:
                qty = max(1, held // 2)
            else:
                try:
                    qty = int(raw_qty)
                except ValueError:
                    return await send_econ_error(ctx, "Jumlah lembar harus berupa angka atau `all`.")

            if qty <= 0 or qty > held:
                return await send_econ_error(ctx, f"Jumlah tidak valid. Kamu hanya punya **{held} lembar {sym}**.")

            srow = db.execute("SELECT current_price, name FROM stock_market WHERE symbol = ?", (sym,)).fetchone()
            price = int(srow["current_price"])
            gross_proceeds = price * qty
            sell_fee = int(round(gross_proceeds * _STOCK_SELL_FEE_RATE))
            proceeds = max(0, gross_proceeds - sell_fee)
            avg_p = float(port["avg_buy_price"])
            pnl = int(round(proceeds - (avg_p * qty)))
            rem_shares = held - qty

            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (proceeds, now_iso, uid))
            if rem_shares <= 0:
                db.execute("DELETE FROM stock_portfolios WHERE user_id = ? AND symbol = ?", (uid, sym))
            else:
                db.execute(
                    "UPDATE stock_portfolios SET shares = ?, updated_at = ? WHERE user_id = ? AND symbol = ?",
                    (rem_shares, now_iso, uid, sym)
                )
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "stock_sell", proceeds,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                f"Jual {qty} {sym} @ {price}",
                guild_id=gid, timestamp=now_iso
            )
            increment_weekly_contract(ctx.author.id, "stock_trades", 1, db=db)
            base_p_s = int(STOCK_DEFS[sym]["base_price"])
            sell_impact = min(0.035, qty * 0.0012)
            min_floor_s = max(250, int(base_p_s * 0.45))
            new_market_p = max(min_floor_s, min(price, int(round(price * (1.0 - sell_impact)))))
            if new_market_p != price:
                db.execute("UPDATE stock_market SET prev_price = ?, current_price = ?, updated_at = ? WHERE symbol = ?", (price, new_market_p, now_iso, sym))
                db.execute("INSERT INTO stock_history (symbol, price, activity_score, recorded_at) VALUES (?, ?, ?, ?)", (sym, new_market_p, round(-sell_impact, 4), now_iso))
    _mark_stock_trade_cd(ctx.author.id)

    emoji = STOCK_DEFS[sym]["emoji"]
    sign = "+" if pnl >= 0 else ""
    impact_line = f"\n📉 Efek Pasar: **{format_cash(price)} → {format_cash(new_market_p)}**" if new_market_p != price else ""
    embed = make_econ_embed(
        f"{emoji} PENJUALAN SAHAM BERHASIL",
        (
            f"**{ctx.author.display_name}** menjual **{qty} lembar {sym}** ({srow['name']})\n"
            f"💵 Harga Eksekusi: **{format_cash(price)}** / lembar\n"
            f"🧾 Fee Bursa (1.5%): **-{format_cash(sell_fee)}**\n"
            f"💰 Dana Bersih: **+{format_cash(proceeds)}**\n"
            f"📊 Realized P/L: **{sign}{format_cash(pnl)}**\n"
            f"📦 Sisa Kepemilikan {sym}: **{rem_shares} lembar**{impact_line}"
        ),
        color=ECON_COLOR_ACCENT if pnl >= 0 else ECON_COLOR_GOLD,
    )
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(new_acc['wallet']))}**", inline=True)
    await ctx.send(embed=embed)


@stock_group.command(name="portfolio", aliases=["porto", "pf", "portofolio"])
async def stock_portfolio(ctx, member: discord.Member = None):
    """Lihat portofolio saham milikmu atau member lain."""
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
    target = member or ctx.author
    embed, tot_pages = _build_portfolio_embed(target, page=0)
    _pv = PortfolioView(target, 0, tot_pages)
    _pv.message = await ctx.send(embed=embed, view=_pv)




def _build_stock_top_embed(guild: discord.Guild = None) -> discord.Embed:
    with get_db() as db:
        ensure_stock_market_seeded(db)
        rows = db.execute(
            """SELECT p.user_id, SUM(p.shares * m.current_price) AS total_val, SUM(p.shares) AS total_shares
            FROM stock_portfolios p
            JOIN stock_market m ON p.symbol = m.symbol
            WHERE p.shares > 0
            GROUP BY p.user_id
            HAVING total_val > 0
            ORDER BY total_val DESC
            LIMIT 25"""
        ).fetchall()

    lines = []
    rank = 0
    dev_uid = int(OWNER_USER_ID)
    for r in rows:
        uid = int(r["user_id"])
        if uid == dev_uid:
            continue
        member = guild.get_member(uid) if guild else None
        if guild is not None and member is None:
            continue
        rank += 1
        name = member.display_name if member else f"User {uid}"
        medal = "🥇" if rank == 1 else ("🥈" if rank == 2 else ("🥉" if rank == 3 else f"`#{rank}`"))
        lines.append(
            f"{medal} **{name}** — **{format_cash(int(r['total_val']))}** (`{int(r['total_shares']):,}` lbr)"
        )
        if rank >= 10:
            break

    desc = "\n".join(lines) if lines else "Belum ada investor aktif yang memiliki portofolio saham."
    embed = make_econ_embed(
        "🏆 TOP TRADERS • PORTFOLIOS",
        desc,
        color=ECON_COLOR_GOLD,
    )
    embed.set_footer(text="Gunakan !stock dividend untuk klaim dividen harian 1.5%!")
    return embed


@stock_group.command(name="top", aliases=["lb", "leaderboard", "sultan"])
async def stock_top(ctx):
    """Lihat peringkat investor saham terbesar di server."""
    await ctx.send(embed=_build_stock_top_embed(ctx.guild))


@stock_group.command(name="dividend", aliases=["dividen", "div"])
async def stock_dividend(ctx):
    """Klaim dividen saham harian 1.5% dari nilai portofoliomu."""
    gid = ctx.guild.id if ctx.guild else None
    ok, _, msg = claim_daily_stock_dividend(ctx.author.id, guild_id=gid)
    embed = make_econ_embed(
        "💵 DIVIDEN SAHAM HARIAN" if ok else "ℹ️ INFO DIVIDEN SAHAM",
        msg,
        color=ECON_COLOR_ACCENT if ok else ECON_COLOR_GOLD,
    )
    await ctx.send(embed=embed)


@stock_group.command(name="channel", aliases=["ch", "notif"])
async def stock_channel(ctx, target: str = None):
    """[Admin] Atur channel broadcast FOMO otomatis untuk pergerakan saham >= 10%."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Pengaturan channel hanya tersedia di server.")
    if not (ctx.author.guild_permissions.administrator or ctx.author.id == int(OWNER_USER_ID)):
        return await send_econ_error(ctx, "Hanya Administrator server yang bisa mengatur channel notifikasi saham.")

    gid = str(ctx.guild.id)
    now_iso = now_utc().isoformat()

    if target is None:
        with get_db() as db:
            row = db.execute("SELECT channel_id FROM stock_settings WHERE guild_id = ?", (gid,)).fetchone()
        ch_str = f"<#{row['channel_id']}>" if row else "Belum diset (fallback ke Update Channel jika ada)"
        return await ctx.send(embed=make_econ_embed(
            "🔔 CHANNEL NOTIFIKASI SAHAM",
            f"Channel aktif: {ch_str}\n\nGunakan `!stock channel #channel` untuk mengatur, atau `!stock channel off` untuk menonaktifkan.",
            color=ECON_COLOR_PRIMARY,
        ))

    if target.strip().casefold() in {"off", "none", "disable", "hapus"}:
        with get_db_immediate() as db:
            db.execute("DELETE FROM stock_settings WHERE guild_id = ?", (gid,))
        return await ctx.send(embed=make_econ_embed(
            "🔕 NOTIFIKASI SAHAM DIMATIKAN",
            "Channel broadcast khusus saham telah dihapus.",
            color=ECON_COLOR_DARK,
        ))

    ch = None
    if ctx.message.channel_mentions:
        ch = ctx.message.channel_mentions[0]
    else:
        cid = target.strip().strip("<#>")
        if cid.isdigit():
            ch = ctx.guild.get_channel(int(cid))
    if ch is None or not isinstance(ch, discord.TextChannel):
        return await send_econ_error(ctx, "Channel tidak valid. Mention text channel, contoh: `!stock channel #market-news`")

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO stock_settings (guild_id, channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
            (gid, str(ch.id), now_iso)
        )
    await ctx.send(embed=make_econ_embed(
        "🔔 CHANNEL SAHAM DISIMPAN",
        f"Broadcast FOMO saham (lonjakan/koreksi >= 10%) akan dikirim ke {ch.mention}!",
        color=ECON_COLOR_ACCENT,
    ))


# =========================================
# FISHING SYSTEM (SKILL, ROD TIERING & SHOP SELL)
# =========================================

def _get_or_create_fish_profile(db, uid: str, now_iso: str) -> dict:
    today_jkt = now_utc().astimezone(JAKARTA).date().isoformat()
    row = db.execute("SELECT * FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
    if row is None:
        max_dur = int(FISH_RODS["basic"]["max_durability"])
        db.execute(
            """INSERT INTO fish_profiles (user_id, rod_key, skill_level, xp, total_caught, last_fish_at, durability, daily_casts, daily_date, updated_at)
            VALUES (?, 'basic', 1, 0, 0, NULL, ?, 0, ?, ?)""",
            (uid, max_dur, today_jkt, now_iso)
        )
        row = db.execute("SELECT * FROM fish_profiles WHERE user_id = ?", (uid,)).fetchone()
    prof = dict(row)
    rk = prof["rod_key"] if prof.get("rod_key") in FISH_RODS else "basic"
    max_dur = int(FISH_RODS[rk]["max_durability"])
    changed = False
    if prof.get("durability") is None:
        prof["durability"] = max_dur
        changed = True
    if prof.get("daily_date") != today_jkt:
        prof["daily_casts"] = 0
        prof["daily_date"] = today_jkt
        changed = True
    if changed:
        db.execute(
            "UPDATE fish_profiles SET durability = ?, daily_casts = ?, daily_date = ?, updated_at = ? WHERE user_id = ?",
            (int(prof["durability"]), int(prof["daily_casts"]), prof["daily_date"], now_iso, uid)
        )
    return prof


_FISH_STREAK: dict[str, tuple[int, float]] = {}  # user_id -> (streak_count, last_ts)
_TRASH_STREAK: dict[str, int] = {}  # user_id -> consecutive trash count
_FISH_STREAK_WINDOW_SEC = 600  # 10 menit
_GOLDEN_HOUR_ANNOUNCED: set[tuple[int, str]] = set()


def _is_extra_buff_active(db, uid: str, item_key: str) -> bool:
    row = db.execute("SELECT active_until FROM shop_extra_items WHERE user_id = ? AND item_key = ?", (str(uid), item_key)).fetchone()
    if not row or not row["active_until"]:
        return False
    try:
        return datetime.fromisoformat(row["active_until"]) > now_utc()
    except Exception:
        return False


def _consume_rod_shield(db, uid: str) -> int:
    """Kurangi 1 charge Asuransi Joran. Return sisa charge (>=0) jika terpakai, -1 jika tidak punya."""
    row = db.execute("SELECT qty FROM shop_extra_items WHERE user_id = ? AND item_key = 'rod_shield'", (str(uid),)).fetchone()
    if not row or int(row["qty"]) <= 0:
        return -1
    rem = int(row["qty"]) - 1
    db.execute("UPDATE shop_extra_items SET qty = ?, updated_at = ? WHERE user_id = ? AND item_key = 'rod_shield'", (rem, now_utc().isoformat(), str(uid)))
    return rem


def _roll_fish_catch(rod_key: str, skill_level: int, bait_key: str = None, sea_weather: dict = None, lucky_surge: bool = False, lucky_potion: bool = False) -> dict:
    rod = FISH_RODS.get(rod_key, FISH_RODS["basic"])
    weights = dict(rod["weights"])
    luck_bonus = min(15, max(0, skill_level - 1))
    if luck_bonus > 0:
        if weights.get("trash", 0) > 0:
            shift = min(weights["trash"], luck_bonus // 2)
            weights["trash"] -= shift
            weights["uncommon"] = weights.get("uncommon", 0) + shift
        if weights.get("rare", 0) > 0:
            weights["rare"] += max(1, luck_bonus // 3)
        if weights.get("mythic", 0) > 0 and skill_level >= 5:
            weights["mythic"] += 1

    if bait_key == "bait_neon":
        if weights.get("trash", 0) > 0:
            weights["trash"] = max(1, int(weights["trash"] * 0.25))
        weights["uncommon"] = int(weights.get("uncommon", 0) * 1.40) + 4
        weights["rare"] = int(weights.get("rare", 0) * 1.40) + 3
        if weights.get("mythic", 0) > 0:
            weights["mythic"] = int(weights.get("mythic", 0) * 1.15) + 1
    elif bait_key == "bait_mythic":
        if weights.get("trash", 0) > 0:
            weights["trash"] = 1
        weights["rare"] = int(weights.get("rare", 0) * 1.50) + 5
        weights["epic"] = int(weights.get("epic", 0) * 1.85) + 4
        weights["mythic"] = int(weights.get("mythic", 0) * 2.75) + 4

    # Efek Cuaca Laut aktif (Epic / Mythic / Kraken Badai)
    if sea_weather:
        ep_m = float(sea_weather.get("epic_mult", 1.0))
        my_m = float(sea_weather.get("mythic_mult", 1.0))
        if ep_m != 1.0 and weights.get("epic", 0) > 0:
            weights["epic"] = max(1, int(round(weights["epic"] * ep_m)))
        if my_m != 1.0 and weights.get("mythic", 0) > 0:
            weights["mythic"] = max(1, int(round(weights["mythic"] * my_m)))

    # Combo / Hot Hand 10x: Lucky Surge (2x Epic & Mythic)
    if lucky_surge:
        if weights.get("epic", 0) > 0:
            weights["epic"] = max(2, int(round(weights["epic"] * 2.0)))
        if weights.get("mythic", 0) > 0:
            weights["mythic"] = max(2, int(round(weights["mythic"] * 2.0)))

    # Ramuan Keberuntungan: +20% Rare/Epic/Mythic selama 30 menit
    if lucky_potion:
        for rk in ("rare", "epic", "mythic"):
            if weights.get(rk, 0) > 0:
                weights[rk] = max(1, int(round(weights[rk] * 1.20)))

    # Kunci persentase tetap untuk tier langka (legendary, divine, transcendent, primordial, secret)
    fixed_tiers = ("legendary", "divine", "transcendent", "primordial", "secret")
    fixed_pcts = {k: float(rod["weights"].get(k, 0.0)) for k in fixed_tiers if float(rod["weights"].get(k, 0.0)) > 0}
    if fixed_pcts:
        total_fixed_pct = min(99.0, sum(fixed_pcts.values()))
        other_sum = sum(w for k, w in weights.items() if k not in fixed_tiers and w > 0)
        if other_sum > 0:
            total_weight = other_sum / max(0.01, 1.0 - (total_fixed_pct / 100.0))
            for fk, fp in fixed_pcts.items():
                weights[fk] = max(0.0001, total_weight * (fp / 100.0))
        else:
            for fk, fp in fixed_pcts.items():
                weights[fk] = fp

    tiers = [k for k, w in weights.items() if w > 0]
    tier_weights = [weights[k] for k in tiers]
    chosen_rarity = SECURE_RNG.choices(tiers, weights=tier_weights, k=1)[0]

    candidates = [(k, v) for k, v in FISH_SPECIES.items() if v["rarity"] == chosen_rarity]
    # Saat Storm Surge, peluang Kraken Badai di tier Epic lebih tinggi
    if sea_weather and sea_weather.get("key") == "storm_surge" and chosen_rarity == "epic":
        c_weights = [2.2 if k == "storm_kraken" else 1.0 for k, _ in candidates]
        fish_key, fish_meta = SECURE_RNG.choices(candidates, weights=c_weights, k=1)[0]
    else:
        fish_key, fish_meta = SECURE_RNG.choice(candidates)
    return {"key": fish_key, **fish_meta}


async def _handle_sell_fish_to_shop(target_ctx_or_interaction, ephemeral: bool = False):
    is_inter = isinstance(target_ctx_or_interaction, discord.Interaction)
    user = target_ctx_or_interaction.user if is_inter else target_ctx_or_interaction.author
    guild = target_ctx_or_interaction.guild
    uid = str(user.id)
    gid = str(guild.id) if guild else None
    now_iso = now_utc().isoformat()

    bonus_val = 0
    async with get_user_lock(user.id):
        with get_db_immediate() as db:
            items, total_qty, base_val = get_user_fish_bag_summary(user.id, db=db)
            if total_qty <= 0 or base_val <= 0:
                msg = "🎣 Tas ikan kamu masih kosong! Ketik `!fish` dulu untuk memancing."
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(msg, ephemeral=True)
                return await send_econ_error(target_ctx_or_interaction, msg)

            fbuffs = get_user_fish_buffs(user.id, db=db)
            codex_stats = get_fish_codex_stats(user.id, db=db)
            sea_w = get_current_sea_weather()
            gh_info = get_golden_hour_info()
            gh_sell_mult = float(gh_info.get("sell_mult", 1.0))
            weather_sell_mult = float(sea_w.get("sell_mult", 1.0)) * gh_sell_mult
            codex_bonus_pct = int(codex_stats.get("bonus_pct", 0))
            eff_base = int(round(base_val * weather_sell_mult))
            codex_bonus_val = int(round(eff_base * (codex_bonus_pct / 100.0))) if codex_bonus_pct > 0 else 0
            if fbuffs["sell_bonus_active"]:
                tax_val = 0
                bonus_val = int(round(eff_base * 0.15)) + codex_bonus_val
                total_val = eff_base + bonus_val
            else:
                tax_val = int(round(eff_base * FISH_SELL_TAX_RATE))
                bonus_val = codex_bonus_val
                total_val = max(1, eff_base - tax_val + codex_bonus_val)

            _ensure_econ_account_tx(db, uid, now_iso)
            db.execute("DELETE FROM fish_inventory WHERE user_id = ?", (uid,))
            db.execute(
                "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                (total_val, now_iso, uid)
            )
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "fish_sell", total_val,
                int(acc["wallet"]), int(acc["bank"]),
                f"Jual {total_qty} hasil pancing ke Shop",
                guild_id=gid, timestamp=now_iso
            )
            sultan_badge_note = ""
            if gh_sell_mult > 1.0 and total_val >= 100000:
                _un_s, _lbl_s, _bon_s = try_unlock_secret_achievement(db, uid, "secret_sultan_combo", now_iso)
                if _un_s:
                    sultan_badge_note = f"\n🏅 **MEDALI RAHASIA TERBUKA!** `{_lbl_s}` (+{format_cash(_bon_s)})"

    from streak_emojis import get_fish_species_emoji
    top_preview = ", ".join(f"{get_fish_species_emoji(it['key'], it['rarity'], it['emoji'])} {it['name']} x{it['qty']}" for it in items[:4])
    if len(items) > 4:
        top_preview += f" (+{len(items) - 4} jenis lainnya)"

    embed = make_econ_embed(
        "🛍️ HASIL PANCING TERJUAL KE SHOP!",
        (
            f"**{user.display_name}** menjual **{total_qty} item** hasil pancing ke **AETH Cash Shop**!\n\n"
            f"📦 Ringkasan: {top_preview}\n"
            f"💰 Total Pendapatan: **+{format_cash(total_val)}**"
            + (f" *(✨ GOLDEN HOUR: 2x!)*" if gh_sell_mult > 1.0 else "")
            + (f" *(Cuaca {sea_w['label']}: x{float(sea_w.get('sell_mult', 1.0)):.2f})*" if float(sea_w.get('sell_mult', 1.0)) > 1.0 else "")
            + (f" *(Bonus Codex +{codex_bonus_pct}%: +{format_cash(codex_bonus_val)})*" if codex_bonus_val > 0 else "")
            + (f" *(Bebas Pajak + Lisensi +15%)*" if fbuffs["sell_bonus_active"] else (f" *(Pajak Pasar -10%: -{format_cash(tax_val)})*" if tax_val > 0 else ""))
            + locals().get("sultan_badge_note", "")
        ),
        color=ECON_COLOR_ACCENT,
    )
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(acc['wallet']))}**", inline=True)
    if is_inter:
        await target_ctx_or_interaction.response.send_message(embed=embed, ephemeral=ephemeral)
    else:
        await target_ctx_or_interaction.send(embed=embed)


def _build_fish_bag_embed(user: discord.abc.User) -> discord.Embed:
    uid = str(user.id)
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        prof = _get_or_create_fish_profile(db, uid, now_iso)
        items, total_qty, total_val = get_user_fish_bag_summary(user.id, db=db)

    from streak_emojis import get_fish_rod_emoji, get_fish_species_emoji
    rod_key = prof["rod_key"] if prof["rod_key"] in FISH_RODS else "basic"
    rod = FISH_RODS[rod_key]
    rod_emo = get_fish_rod_emoji(rod_key, rod["emoji"])
    xp_needed = int(prof["skill_level"]) * 100

    if not items:
        desc = (
            f"Joran: {rod_emo} **{rod['name']}** • Skill Lv.**{prof['skill_level']}** (`{prof['xp']}/{xp_needed} XP`)\n"
            f"{UI_DIVIDER}\n"
            "Tas ikan masih kosong. Ketik `!fish` untuk mulai memancing!"
        )
        return make_econ_embed(f"🎒 TAS IKAN • {user.display_name}", desc, color=ECON_COLOR_DARK)

    lines = []
    for it in items[:15]:
        rarity_label, _ = FISH_RARITY_LABELS.get(it["rarity"], ("🐟", 0))
        f_emo = get_fish_species_emoji(it["key"], it["rarity"], it["emoji"])
        lines.append(
            f"{f_emo} **{it['name']}** `x{it['qty']}` — **{format_cash(it['val'])}** ({rarity_label})"
        )
    if len(items) > 15:
        lines.append(f"*...+{len(items) - 15} jenis tangkapan lainnya*")

    embed = make_econ_embed(
        f"🎒 TAS IKAN • {user.display_name}",
        (
            f"Joran: {rod_emo} **{rod['name']}** • Skill Lv.**{prof['skill_level']}** (`{prof['xp']}/{xp_needed} XP`)\n"
            f"{UI_DIVIDER}\n"
            + "\n".join(lines)
            + f"\n{UI_DIVIDER}\n💡 *Hasil tangkapan bisa dijual lewat `!shop tas`, `!shop sell`, atau `!fish sell`.*"
        ),
        color=ECON_COLOR_PRIMARY,
    )
    max_dur = int(rod["max_durability"])
    cur_dur = int(prof.get("durability") if prof.get("durability") is not None else max_dur)
    d_casts = int(prof.get("daily_casts") or 0)
    embed.add_field(name="📦 Kapasitas Tas", value=f"**{total_qty}/{FISH_BAG_CAPACITY} item**", inline=True)
    embed.add_field(name="🛍️ Nilai Jual Shop", value=f"**{format_cash(total_val)}**", inline=True)
    embed.add_field(name="🔧 Ketahanan Joran & Kuota", value=f"Joran: **{cur_dur}/{max_dur}** • Harian: **{d_casts}/{FISH_DAILY_CAST_LIMIT}x**", inline=True)
    return embed


async def _execute_fish_cast(target_ctx_or_interaction, is_button: bool = False):
    is_inter = isinstance(target_ctx_or_interaction, discord.Interaction)
    user = target_ctx_or_interaction.user if is_inter else target_ctx_or_interaction.author
    uid = str(user.id)
    now = now_utc()
    now_iso = now.isoformat()

    async with get_user_lock(user.id):
        with get_db_immediate() as db:
            prof = _get_or_create_fish_profile(db, uid, now_iso)
            rod_key = prof["rod_key"] if prof["rod_key"] in FISH_RODS else "basic"
            rod = FISH_RODS[rod_key]
            max_dur = int(rod["max_durability"])
            durability = int(prof.get("durability") if prof.get("durability") is not None else max_dur)
            daily_casts = int(prof.get("daily_casts") or 0)

            if FISH_DAILY_CAST_LIMIT > 0 and daily_casts >= FISH_DAILY_CAST_LIMIT:
                lim_embed = make_econ_embed(
                    "🛑 BATAS MANCING HARIAN TERCAPAI!",
                    (
                        f"Kamu sudah memancing **{daily_casts}/{FISH_DAILY_CAST_LIMIT}x** hari ini.\n"
                        "Beli **🎫 Tiket Mancing Extra (+50x)** di `!shop` → kategori **Umpan & Buff** untuk lanjut memancing!"
                    ),
                    color=ECON_COLOR_ERROR,
                )
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(embed=lim_embed, ephemeral=True)
                return await target_ctx_or_interaction.send(embed=lim_embed)

            if prof["last_fish_at"]:
                last_at = datetime.fromisoformat(prof["last_fish_at"])
                elapsed = (now - last_at).total_seconds()
                if elapsed < FISH_COOLDOWN_SECONDS:
                    rem = max(1, int(FISH_COOLDOWN_SECONDS - elapsed))
                    if is_inter:
                        just_locked, strikes, lock_sec = record_user_spam_touch(user.id)
                        if just_locked:
                            return await target_ctx_or_interaction.response.send_message(
                                embed=make_spam_lock_embed(lock_sec, strikes_hit=True),
                                ephemeral=True,
                            )
                        cd_embed = make_econ_embed(
                            "⏳ JEDA PAKAI MEMANCING",
                            f"Tunggu **{format_time(rem)}** lagi sebelum melempar kail berikutnya.",
                            color=ECON_COLOR_DARK,
                        )
                        return await target_ctx_or_interaction.response.send_message(embed=cd_embed, ephemeral=True)
                    cd_embed = make_econ_embed(
                        "⏳ JEDA PAKAI MEMANCING",
                        f"Tunggu **{format_time(rem)}** lagi sebelum melempar kail berikutnya.",
                        color=ECON_COLOR_DARK,
                    )
                    return await target_ctx_or_interaction.send(embed=cd_embed)

            _, cur_bag_qty, cur_bag_val = get_user_fish_bag_summary(user.id, db=db)
            if cur_bag_qty >= FISH_BAG_CAPACITY:
                full_embed = make_econ_embed(
                    "🎒 TAS IKAN PENUH!",
                    f"Tas ikan kamu sudah penuh (**{cur_bag_qty}/{FISH_BAG_CAPACITY} item** senilai **{format_cash(cur_bag_val)}**).\nJual dulu hasil pancingan ke Shop sebelum lanjut memancing!",
                    color=ECON_COLOR_ERROR,
                )
                full_view = FishView(user.id)
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(embed=full_embed, view=full_view, ephemeral=True)
                return await target_ctx_or_interaction.send(embed=full_embed, view=full_view)

            if durability <= 0:
                rep_cost = int(rod["repair_cost"])
                brk_embed = make_econ_embed(
                    "🔧 JORAN RUSAK (KETAHANAN 0)!",
                    (
                        f"**{rod['name']}** milikmu sudah aus (`0/{max_dur}`)!\n"
                        f"Perbaiki dulu lewat tombol **Repair Joran** di bawah atau ketik `!fish repair`.\n"
                        f"💸 Biaya Repair: **{format_cash(rep_cost)}**"
                    ),
                    color=ECON_COLOR_ERROR,
                )
                brk_view = FishView(user.id)
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(embed=brk_embed, view=brk_view, ephemeral=True)
                return await target_ctx_or_interaction.send(embed=brk_embed, view=brk_view)

            skill_level = int(prof["skill_level"])
            xp = int(prof["xp"])
            total_caught = int(prof["total_caught"])

            fbuffs = get_user_fish_buffs(user.id, db=db)
            used_bait = fbuffs["bait_key"]
            bait_rem = fbuffs["bait_uses"]
            sea_weather = get_current_sea_weather()
            xp_mult = (2 if fbuffs["xp_boost_active"] else 1) * float(sea_weather.get("xp_mult", 1.0))

            # Cek peluang zonk & ikan lepas (standar & seimbang di semua joran)
            rod_miss_reduce_map = {
                "pro": 0.01, "mythic": 0.02, "celestial": 0.03, "quantum": 0.04, "sovereign": 0.05,
                "divine_rod": 0.055, "transcendent_rod": 0.06, "primordial_rod": 0.065,
            }
            rod_esc_mult_map = {
                "mythic": 0.85, "celestial": 0.70, "quantum": 0.55, "sovereign": 0.45,
                "divine_rod": 0.38, "transcendent_rod": 0.32, "primordial_rod": 0.25,
            }
            bait_miss_reduce = 0.02 if used_bait == "bait_neon" else (0.04 if used_bait == "bait_mythic" else 0.0)
            rod_miss_reduce = rod_miss_reduce_map.get(rod_key, 0.0)
            miss_chance = max(0.02, 0.08 - min(0.03, (skill_level - 1) * 0.003) - bait_miss_reduce - rod_miss_reduce)
            zonk_reason = None
            catch = None
            if SECURE_RNG.random() < miss_chance:
                zonk_reason = "Kail ditarik arus kencang, tapi tidak ada ikan yang menyambar!"
            else:
                _now_st = _time_mod.time()
                _prev_st, _prev_ts = _FISH_STREAK.get(uid, (0, 0.0))
                _cur_streak = (_prev_st + 1) if (_now_st - _prev_ts <= _FISH_STREAK_WINDOW_SEC) else 1
                _lucky_surge = _cur_streak >= 10
                _FISH_STREAK[uid] = (0 if _lucky_surge else _cur_streak, _now_st)
                _has_lucky_pot = _is_extra_buff_active(db, uid, "lucky_potion")
                catch = _roll_fish_catch(rod_key, skill_level, bait_key=used_bait, sea_weather=sea_weather, lucky_surge=_lucky_surge, lucky_potion=_has_lucky_pot)
                esc_map = {"rare": 0.03, "epic": 0.05, "mythic": 0.08, "legendary": 0.10, "divine": 0.13, "transcendent": 0.16, "primordial": 0.20, "secret": 0.25}
                if catch["rarity"] in esc_map:
                    esc_chance = esc_map[catch["rarity"]] * rod_esc_mult_map.get(rod_key, 1.0) * (0.5 if used_bait else 1.0)
                    if SECURE_RNG.random() < esc_chance:
                        zonk_reason = f"**{catch['name']}** ({FISH_RARITY_LABELS[catch['rarity']][0]}) sempat menyambar, tapi senar tertarik dan ikan berhasil lepas!"
                        catch = None

            _shield_rem = _consume_rod_shield(db, uid)
            if _shield_rem < 0:
                durability = max(0, durability - 1)
            daily_casts += 1

            if used_bait:
                bait_rem = max(0, bait_rem - 1)
                if bait_rem == 0:
                    db.execute("UPDATE fish_shop_buffs SET bait_key = NULL, bait_uses = 0, updated_at = ? WHERE user_id = ?", (now_iso, uid))
                else:
                    db.execute("UPDATE fish_shop_buffs SET bait_uses = ?, updated_at = ? WHERE user_id = ?", (bait_rem, now_iso, uid))

            if zonk_reason is not None:
                gained_xp = max(1, int(round(3 * xp_mult)))
                xp += gained_xp
                leveled_up = False
                while xp >= skill_level * 100:
                    xp -= skill_level * 100
                    skill_level += 1
                    leveled_up = True
                db.execute(
                    """UPDATE fish_profiles
                    SET skill_level = ?, xp = ?, durability = ?, daily_casts = ?, last_fish_at = ?, updated_at = ?
                    WHERE user_id = ?""",
                    (skill_level, xp, durability, daily_casts, now_iso, now_iso, uid)
                )
                bag_qty, bag_val = cur_bag_qty, cur_bag_val
            else:
                gained_xp = max(1, int(round(int(catch["xp"]) * xp_mult)))
                xp += gained_xp
                total_caught += 1
                leveled_up = False
                while xp >= skill_level * 100:
                    xp -= skill_level * 100
                    skill_level += 1
                    leveled_up = True

                db.execute(
                    """UPDATE fish_profiles
                    SET skill_level = ?, xp = ?, total_caught = ?, durability = ?, daily_casts = ?, last_fish_at = ?, updated_at = ?
                    WHERE user_id = ?""",
                    (skill_level, xp, total_caught, durability, daily_casts, now_iso, now_iso, uid)
                )
                db.execute(
                    """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
                    VALUES (?, ?, 1, ?)
                    ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + 1, updated_at = excluded.updated_at""",
                    (uid, catch["key"], now_iso)
                )
                is_new_codex = record_fish_codex_catch(db, uid, catch["key"], now_iso)
                secret_badge_note = ""
                if catch.get("rarity") == "trash":
                    _TRASH_STREAK[uid] = _TRASH_STREAK.get(uid, 0) + 1
                    if _TRASH_STREAK[uid] >= 5:
                        _TRASH_STREAK[uid] = 0
                        _un, _lbl, _bon = try_unlock_secret_achievement(db, uid, "secret_sial_5x", now_iso)
                        if _un:
                            secret_badge_note = f"\n🏅 **MEDALI RAHASIA TERBUKA!** `{_lbl}` (+{format_cash(_bon)})"
                else:
                    _TRASH_STREAK[uid] = 0
                chest_note = ""
                chest_key = None
                if SECURE_RNG.random() < 0.06:
                    c_roll = SECURE_RNG.random()
                    if c_roll < 0.10:
                        chest_key, c_name, c_emoji, c_cash, c_xp, c_bait, c_bait_n, c_rep_full = "chest_cosmic", "Peti Kosmik", "🌌", SECURE_RNG.randint(60000, 120000), 150, "bait_mythic", 2, True
                    elif c_roll < 0.40:
                        chest_key, c_name, c_emoji, c_cash, c_xp, c_bait, c_bait_n, c_rep_full = "chest_gold", "Peti Emas", "💰", SECURE_RNG.randint(15000, 35000), 75, "bait_neon", 2, False
                    else:
                        chest_key, c_name, c_emoji, c_cash, c_xp, c_bait, c_bait_n, c_rep_full = "chest_wood", "Peti Kayu", "🧰", SECURE_RNG.randint(3000, 8000), 25, None, 0, False
                    _ensure_econ_account_tx(db, uid, now_iso)
                    db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (c_cash, now_iso, uid))
                    _c_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(db, uid, "sunken_chest", c_cash, int(_c_acc["wallet"]), int(_c_acc["bank"]), f"Temukan {c_name} saat memancing", timestamp=now_iso)
                    extra_bits = [f"+{format_cash(c_cash)}"]
                    if c_bait:
                        db.execute(
                            """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(user_id) DO UPDATE SET
                                bait_key = excluded.bait_key,
                                bait_uses = CASE WHEN fish_shop_buffs.bait_key = excluded.bait_key THEN fish_shop_buffs.bait_uses + excluded.bait_uses ELSE excluded.bait_uses END,
                                updated_at = excluded.updated_at""",
                            (uid, c_bait, c_bait_n, now_iso),
                        )
                        extra_bits.append(f"+{c_bait_n}x {FISH_SHOP_ITEMS[c_bait]['name']}")
                    xp += c_xp
                    db.execute("UPDATE fish_profiles SET xp = ? WHERE user_id = ?", (xp, uid))
                    extra_bits.append(f"+{c_xp} XP")
                    if c_rep_full:
                        db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (int(rod["max_durability"]), now_iso, uid))
                        extra_bits.append("Repair Full")
                    elif c_name == "Peti Emas":
                        _nd = min(int(rod["max_durability"]), int(durability) + 10)
                        db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (_nd, now_iso, uid))
                        extra_bits.append("+10 Ketahanan Joran")
                    chest_note = f"\n{c_emoji} **HARTA KARUN!** Kamu menarik **{c_name}**: " + " • ".join(extra_bits)
                codex_info = get_fish_codex_stats(user.id, db=db) if is_new_codex else None
                increment_weekly_contract(user.id, "fish_catches", 1, db=db)
                add_season_xp(user.id, 15, db=db)
                tourn_pts_gained = 0
                guild_obj = getattr(target_ctx_or_interaction, "guild", None)
                if guild_obj is not None:
                    trow = db.execute(
                        "SELECT id FROM fishing_tournaments WHERE guild_id = ? AND status = 'active' AND ends_at > ? ORDER BY id DESC LIMIT 1",
                        (str(guild_obj.id), now_iso),
                    ).fetchone()
                    if trow:
                        pts_map = {"trash": 2, "common": 10, "uncommon": 25, "rare": 60, "epic": 140, "mythic": 350, "legendary": 750, "divine": 1400, "transcendent": 2500, "primordial": 4500, "secret": 10000}
                        tourn_pts_gained = int(pts_map.get(catch["rarity"], 10))
                        db.execute(
                            """INSERT INTO fishing_tournament_scores (tournament_id, user_id, score, catches)
                            VALUES (?, ?, ?, 1)
                            ON CONFLICT(tournament_id, user_id) DO UPDATE SET
                                score = score + excluded.score,
                                catches = catches + 1""",
                            (int(trow["id"]), uid, tourn_pts_gained),
                        )
                _, bag_qty, bag_val = get_user_fish_bag_summary(user.id, db=db)

    from streak_emojis import get_fish_rod_emoji, get_fish_species_emoji
    rod_emo = get_fish_rod_emoji(rod_key, rod["emoji"])
    xp_needed = skill_level * 100
    weather_note = f"\n🌊 Cuaca Laut: **{sea_weather['label']}**" if sea_weather["key"] != "calm" else ""
    bait_note = (f"\n🪱 Umpan aktif: **{FISH_SHOP_ITEMS[used_bait]['name']}** (sisa `{bait_rem}x`)" if used_bait else "") + weather_note
    dur_warn = "\n⚠️ **Joran hampir/sudah rusak!** Ketik `!fish repair` atau klik tombol Repair." if durability <= 5 else ""
    tourn_note = f"\n🏆 Turnamen Server: **+{tourn_pts_gained} poin!**" if zonk_reason is None and locals().get("tourn_pts_gained", 0) > 0 else ""
    codex_note = ""
    if zonk_reason is None and locals().get("is_new_codex") and locals().get("codex_info"):
        ci = locals()["codex_info"]
        codex_note = f"\n🆕 **CODEX BARU!** `{ci['count']}/{ci['total']}` spesies ({ci['pct']:.1f}%)"
        if ci["bonus_pct"] > 0 and ci["title"]:
            codex_note += f" • Bonus Jual **+{ci['bonus_pct']}%** (`{ci['title']}`)"
    streak_note = ""
    if zonk_reason is None:
        if locals().get("_lucky_surge"):
            streak_note = "\n🔥 **LUCKY SURGE (10x Streak)!** Peluang Epic & Mythic **2x lipat**!"
        elif locals().get("_cur_streak", 0) >= 3:
            streak_note = f"\n🔥 Streak Mancing: **`{_cur_streak}/10`** *(10x = Lucky Surge!)*"
    _cn = locals().get("chest_note", "") if zonk_reason is None else ""
    _sb = locals().get("secret_badge_note", "") if zonk_reason is None else ""
    lvl_note = bait_note + streak_note + _cn + _sb + codex_note + tourn_note + dur_warn + (f"\n🎉 **SKILL UP!** Fishing Skill naik ke **Level {skill_level}**!" if leveled_up else "")

    if zonk_reason is not None:
        embed = make_econ_embed(
            "💨 ZONK! GAGAL MENANGKAP IKAN",
            (
                f"**{user.display_name}** melempar kail dengan {rod_emo} **{rod['name']}**...\n\n"
                f"{zonk_reason}\n"
                f"✨ Skill XP: **+{gained_xp} XP** (Lv.**{skill_level}** • `{xp}/{xp_needed}`)"
                f"{lvl_note}"
            ),
            color=ECON_COLOR_DANGER,
        )
        embed.add_field(name="🔧 Ketahanan Joran", value=f"**{durability}/{max_dur}**", inline=True)
        embed.add_field(name="⚡ Kuota Hari Ini", value=f"**{daily_casts}/{FISH_DAILY_CAST_LIMIT}x**", inline=True)
        embed.add_field(name="🎒 Isi Tas", value=f"**{bag_qty}/{FISH_BAG_CAPACITY}**", inline=True)
        view = FishView(user.id)
        if is_inter:
            return await target_ctx_or_interaction.response.send_message(embed=embed, view=view)
        return await target_ctx_or_interaction.send(embed=embed, view=view)

    catch_emo = get_fish_species_emoji(catch["key"], catch["rarity"], catch["emoji"])
    rarity_label, rarity_color = FISH_RARITY_LABELS.get(catch["rarity"], ("🐟 Common", ECON_COLOR_PRIMARY))

    embed = make_econ_embed(
        f"{catch_emo} TANGKAPAN BARU • {rarity_label}",
        (
            f"**{user.display_name}** melempar kail dengan {rod_emo} **{rod['name']}**...\n\n"
            f"Dapat: {catch_emo} **{catch['name']}**!\n"
            f"🛍️ Harga Jual di Shop: **{format_cash(catch['price'])}**\n"
            f"✨ Skill XP: **+{gained_xp} XP**{' *(2x Booster!)*' if xp_mult > 1 else ''} (Lv.**{skill_level}** • `{xp}/{xp_needed}`)"
            f"{lvl_note}\n\n"
            f"💡 *Jual tangkapanmu ke Shop lewat tombol di bawah atau `!shop sell` (pajak pasar 10% tanpa Lisensi).*"
        ),
        color=rarity_color,
    )
    embed.add_field(name="🎒 Isi Tas", value=f"**{bag_qty}/{FISH_BAG_CAPACITY}** ({format_cash(bag_val)})", inline=True)
    embed.add_field(name="🔧 Ketahanan Joran", value=f"**{durability}/{max_dur}**", inline=True)
    embed.add_field(name="⚡ Kuota Hari Ini", value=f"**{daily_casts}/{FISH_DAILY_CAST_LIMIT}x**", inline=True)

    catch_file = None
    if catch["rarity"] in ("rare", "epic", "mythic", "legendary", "divine", "transcendent", "primordial", "secret"):
        try:
            from streak_emojis import render_fish_catch_card_png
            card_buf = await asyncio.to_thread(
                render_fish_catch_card_png,
                angler_name=user.display_name,
                fish_name=catch["name"],
                rarity=catch["rarity"],
                sell_price_str=format_cash(catch["price"]),
                rod_name=rod["name"],
                skill_level=skill_level,
                species_key=catch["key"],
            )
            card_buf.seek(0)
            catch_file = discord.File(card_buf, filename="fish_catch.png")
            embed.set_image(url="attachment://fish_catch.png")
        except Exception:
            catch_file = None

    _chest_file = None
    _ck = locals().get("chest_key")
    if _ck:
        _c_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", f"{_ck}.png")
        if os.path.exists(_c_path):
            _chest_file = discord.File(_c_path, filename=f"{_ck}.png")
            embed.set_thumbnail(url=f"attachment://{_ck}.png")

    view = FishView(user.id)
    send_kw = {"embed": embed, "view": view}
    _files = [f for f in (catch_file, _chest_file) if f is not None]
    if len(_files) == 1:
        send_kw["file"] = _files[0]
    elif len(_files) > 1:
        send_kw["files"] = _files
    if is_inter:
        await target_ctx_or_interaction.response.send_message(**send_kw)
    else:
        await target_ctx_or_interaction.send(**send_kw)


async def _handle_repair_fish_rod(target_ctx_or_interaction, ephemeral: bool = False):
    is_inter = isinstance(target_ctx_or_interaction, discord.Interaction)
    user = target_ctx_or_interaction.user if is_inter else target_ctx_or_interaction.author
    guild = target_ctx_or_interaction.guild
    uid = str(user.id)
    gid = str(guild.id) if guild else None
    now_iso = now_utc().isoformat()

    async with get_user_lock(user.id):
        with get_db_immediate() as db:
            prof = _get_or_create_fish_profile(db, uid, now_iso)
            rk = prof["rod_key"] if prof["rod_key"] in FISH_RODS else "basic"
            rod = FISH_RODS[rk]
            max_dur = int(rod["max_durability"])
            cur_dur = int(prof.get("durability") if prof.get("durability") is not None else max_dur)
            if cur_dur >= max_dur:
                msg = f"🔧 **{rod['name']}** kamu masih dalam kondisi prima (`{cur_dur}/{max_dur}`)!"
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(msg, ephemeral=True)
                return await send_econ_error(target_ctx_or_interaction, msg)

            sea_w_rep = get_current_sea_weather()
            rep_mult = float(sea_w_rep.get("repair_mult", 1.0))
            cost = max(1, int(round(int(rod["repair_cost"]) * rep_mult)))
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            wallet = int(acc["wallet"])
            if wallet < cost:
                msg = (
                    f"💸 Saldo Wallet tidak cukup untuk repair **{rod['name']}**!\n"
                    f"Butuh **{format_cash(cost)}** (Wallet: **{format_cash(wallet)}**)."
                )
                if is_inter:
                    return await target_ctx_or_interaction.response.send_message(msg, ephemeral=True)
                return await send_econ_error(target_ctx_or_interaction, msg)

            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (cost, now_iso, uid))
            db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (max_dur, now_iso, uid))
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "fish_rod_repair", -cost,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                f"Repair {rod['name']}",
                guild_id=gid, timestamp=now_iso
            )

    from streak_emojis import get_fish_rod_emoji
    r_emo = get_fish_rod_emoji(rk, rod["emoji"])
    rep_embed = make_econ_embed(
        f"🔧 REPAIR JORAN BERHASIL!",
        (
            f"{r_emo} **{rod['name']}** milik **{user.display_name}** sudah kembali pulih!\n"
            f"🔧 Ketahanan Joran: **{max_dur}/{max_dur}**\n"
            f"💸 Biaya Repair: **-{format_cash(cost)}**" + (f" *(Diskon {sea_w_rep['label']} -{int((1-rep_mult)*100)}%)*" if rep_mult < 1.0 else "") + "\n"
            f"💳 Wallet Sekarang: **{format_cash(int(new_acc['wallet']))}**"
        ),
        color=ECON_COLOR_ACCENT,
    )
    if is_inter:
        await target_ctx_or_interaction.response.send_message(embed=rep_embed, ephemeral=ephemeral)
    else:
        await target_ctx_or_interaction.send(embed=rep_embed)


_FISH_TOUCH_GUARD: dict[int, float] = {}
_FISH_TOUCH_WARNED: dict[int, float] = {}


class FishView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, author_id: int):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Gunakan `!fish` sendiri untuk memancing!", ephemeral=True
            )
            return False
        uid = interaction.user.id
        now_m = time.monotonic()
        last_touch = _FISH_TOUCH_GUARD.get(uid, 0.0)
        if get_user_lock(uid).locked() or (now_m - last_touch) < 1.5:
            _FISH_TOUCH_GUARD[uid] = now_m
            just_locked, strikes, lock_sec = record_user_spam_touch(uid)
            if just_locked:
                await interaction.response.send_message(
                    embed=make_spam_lock_embed(lock_sec, strikes_hit=True),
                    ephemeral=True,
                )
                return False
            if (now_m - _FISH_TOUCH_WARNED.get(uid, 0.0)) >= 2.0:
                _FISH_TOUCH_WARNED[uid] = now_m
                await interaction.response.send_message(
                    "⏳ Tahan sebentar! Jangan spam klik tombol mancing.",
                    ephemeral=True,
                )
            else:
                await interaction.response.defer(ephemeral=True)
            return False
        _FISH_TOUCH_GUARD[uid] = now_m
        return True

    @discord.ui.button(label="Mancing Lagi", style=discord.ButtonStyle.primary, emoji="🎣")
    async def cast_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _execute_fish_cast(interaction, is_button=True)

    @discord.ui.button(label="Tas Ikan", style=discord.ButtonStyle.secondary, emoji="🎒")
    async def bag_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=_build_fish_bag_embed(interaction.user), ephemeral=True)

    @discord.ui.button(label="Jual ke Shop", style=discord.ButtonStyle.success, emoji="🛍️")
    async def sell_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _handle_sell_fish_to_shop(interaction, ephemeral=True)

    @discord.ui.button(label="Repair Joran", style=discord.ButtonStyle.danger, emoji="🔧")
    async def repair_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _handle_repair_fish_rod(interaction, ephemeral=True)

    @discord.ui.button(label="Amankan Rare+", style=discord.ButtonStyle.primary, emoji="🏛️", row=1)
    async def secure_rare_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()
        rare_keys = [k for k, v in FISH_SPECIES.items() if v.get("rarity") in ("rare", "epic", "mythic", "legendary", "divine", "transcendent", "primordial", "secret")]
        moved = 0
        museum_full = False
        skipped = 0
        with get_db_immediate() as db:
            tot_row = db.execute(
                "SELECT COALESCE(SUM(qty), 0) AS total FROM user_fish_museum WHERE user_id = ?",
                (uid,),
            ).fetchone()
            cur_museum = int(tot_row["total"] or 0)
            slots_left = max(0, MUSEUM_MAX_SLOTS - cur_museum)
            if slots_left <= 0:
                museum_full = True
            elif rare_keys:
                ph = ",".join("?" for _ in rare_keys)
                rows = db.execute(
                    f"SELECT fish_key, qty FROM fish_inventory WHERE user_id = ? AND qty > 0 AND fish_key IN ({ph})",
                    [uid] + rare_keys,
                ).fetchall()
                for r in rows:
                    fk, q = r["fish_key"], int(r["qty"])
                    if slots_left <= 0:
                        skipped += q
                        continue
                    take = min(q, slots_left)
                    db.execute(
                        """INSERT INTO user_fish_museum (user_id, fish_key, qty, added_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + excluded.qty, added_at = excluded.added_at""",
                        (uid, fk, take, now_iso),
                    )
                    rem = q - take
                    if rem <= 0:
                        db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fk))
                    else:
                        db.execute(
                            "UPDATE fish_inventory SET qty = ?, updated_at = ? WHERE user_id = ? AND fish_key = ?",
                            (rem, now_iso, uid, fk),
                        )
                    moved += take
                    slots_left -= take
                    skipped += rem
        if museum_full:
            return await interaction.response.send_message(
                f"🏛️ Museum Pribadi sudah penuh (**{MUSEUM_MAX_SLOTS}/{MUSEUM_MAX_SLOTS}**)! Tarik beberapa ikan dulu lewat `!museum`.",
                ephemeral=True,
            )
        if moved <= 0:
            return await interaction.response.send_message("ℹ️ Tidak ada ikan **Rare / Epic / Mythic / Legendary** di tas saat ini.", ephemeral=True)
        extra = f" ({skipped} ikan tersisa di tas karena slot museum penuh **{MUSEUM_MAX_SLOTS}/{MUSEUM_MAX_SLOTS}**)." if skipped > 0 else " Aman dari `!fish sell`."
        await interaction.response.send_message(f"🏛️ Berhasil mengamankan **{moved} ikan langka (Rare+)** dari tas ke **Museum Pribadi**!{extra}", ephemeral=True)


@stock_group.command(name="testalert", aliases=["testnotif", "test"])
async def stock_testalert(ctx):
    """[Admin/Dev] Kirim tes broadcast FOMO saham ke channel yang sudah diset."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Perintah ini hanya tersedia di server.")
    if not (ctx.author.guild_permissions.administrator or ctx.author.id == int(OWNER_USER_ID)):
        return await send_econ_error(ctx, "Hanya Administrator server atau Developer yang bisa mengetes broadcast saham.")

    gid = str(ctx.guild.id)
    with get_db() as db:
        srow = db.execute("SELECT channel_id FROM stock_settings WHERE guild_id = ?", (gid,)).fetchone()
    ch_id = int(srow["channel_id"]) if srow else None
    if ch_id is None:
        uc = get_update_channel_setting(ctx.guild.id)
        if uc and uc["enabled"] and uc["channel_id"]:
            ch_id = int(uc["channel_id"])

    if not ch_id:
        return await send_econ_error(ctx, "Channel broadcast belum diset. Jalankan `!stock channel #channel` dulu.")

    ch = ctx.guild.get_channel(ch_id)
    if ch is None or not isinstance(ch, discord.TextChannel):
        return await send_econ_error(ctx, "Channel broadcast tidak ditemukan atau bukan text channel.")

    from streak_emojis import get_stock_trend_emoji, render_stock_market_gif
    rows, hist_by_sym, _ = fetch_stock_market_data(ctx.guild)
    sample = rows[0] if rows else {"symbol": "AETH", "name": "Aether Core Index", "sector": "Aktivitas Ekonomi & Voice", "current_price": 1000, "prev_price": 900}
    sym = sample["symbol"]
    cur_p = int(sample["current_price"])
    prev_p = int(sample["prev_price"] or cur_p)
    pct = ((cur_p - prev_p) / max(1, prev_p)) * 100.0
    if abs(pct) < 0.1:
        pct = 8.5
        prev_p = max(100, int(cur_p / 1.085))
    is_up = pct >= 0
    t_emo = get_stock_trend_emoji("up" if is_up else "down")
    emoji = STOCK_DEFS.get(sym, {}).get("emoji", "📊")
    headline = f"{t_emo} [TEST] SAHAM {sym} {'MELONJAK' if is_up else 'TURUN'} {pct:+.1f}%!"
    desc = (
        f"{emoji} **{sample['name']}** (`{sym}`) bergerak **{pct:+.1f}%**!\n\n"
        f"💵 Harga Sebelumnya: `{format_cash(prev_p)}`\n"
        f"💰 Harga Sekarang: **{format_cash(cur_p)}** / lembar\n"
        f"🏭 Sektor Pemicu: *{sample['sector']}*\n\n"
        f"⚡ Cek grafik candlestick di `!stock` atau beli/jual via `!trade buy {sym} <jumlah>`!"
    )
    embed = make_econ_embed(headline, desc, color=ECON_COLOR_ACCENT if is_up else ECON_COLOR_DANGER)
    embed.set_image(url="attachment://stock_market.gif")
    try:
        from aether_guard import RenderQueueFullError, run_guarded_render
    except ImportError:
        gif_buf = await asyncio.to_thread(render_stock_market_gif, rows, hist_by_sym, focus_sym=sym)
    else:
        try:
            gif_buf = await run_guarded_render(render_stock_market_gif, rows, hist_by_sym, focus_sym=sym)
        except RenderQueueFullError as _q_err:
            return await ctx.send(str(_q_err))
    try:
        await ch.send(embed=embed, file=discord.File(gif_buf, filename="stock_market.gif"))
    except Exception as err:
        return await send_econ_error(ctx, f"Gagal mengirim ke {ch.mention}: `{err}`\nPastikan bot punya izin Send Messages, Embed Links, dan Attach Files.")

    await ctx.send(embed=make_econ_embed("✅ TES BROADCAST TERKIRIM", f"Tes notifikasi FOMO berhasil dikirim ke {ch.mention}!", color=ECON_COLOR_ACCENT))


@bot.group(name="trade", invoke_without_command=True)
async def trade_group(ctx):
    """Buka bursa saham untuk eksekusi jual/beli (!trade buy/sell)."""
    await stock_group(ctx)


@trade_group.command(name="buy", aliases=["beli"])
async def trade_buy(ctx, symbol: str = None, amount: int = None):
    """Beli saham: !trade buy <SYMBOL> <amount>"""
    await stock_buy(ctx, symbol, amount)


@trade_group.command(name="sell", aliases=["jual"])
async def trade_sell(ctx, symbol: str = None, amount: str = None):
    """Jual saham & hitung profit/loss: !trade sell <SYMBOL> <amount|all>"""
    await stock_sell(ctx, symbol, amount)


@trade_group.command(name="portfolio", aliases=["porto", "pf", "portofolio"])
async def trade_portfolio(ctx, member: discord.Member = None):
    """Lihat portofolio saham & unrealized P/L."""
    await stock_portfolio(ctx, member)


@trade_group.command(name="top", aliases=["lb", "leaderboard", "sultan"])
async def trade_top(ctx):
    """Lihat peringkat investor saham terbesar di server."""
    await stock_top(ctx)


@trade_group.command(name="dividend", aliases=["dividen", "div"])
async def trade_dividend(ctx):
    """Klaim dividen saham harian 1.5% dari nilai portofoliomu."""
    await stock_dividend(ctx)


@bot.group(name="fish", aliases=["mancing", "fishing"], invoke_without_command=True)
async def fish_group(ctx):
    """Memancing ikan dengan sistem Skill, Tiering Rod & Rarity."""
    await _execute_fish_cast(ctx)


@fish_group.command(name="bag", aliases=["tas", "inv", "inventory"])
async def fish_bag(ctx, member: discord.Member = None):
    """Lihat isi tas ikan dan estimasi nilai jualnya di Shop."""
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
    target = member or ctx.author
    await ctx.send(embed=_build_fish_bag_embed(target))


@fish_group.command(name="sell", aliases=["jual"])
async def fish_sell(ctx):
    """Jual seluruh hasil pancing di tas ke Shop."""
    await _handle_sell_fish_to_shop(ctx)


@fish_group.command(name="repair", aliases=["servis", "perbaiki"])
async def fish_repair(ctx):
    """Perbaiki Ketahanan Joran pancing yang aus/rusak."""
    await _handle_repair_fish_rod(ctx)


@fish_group.command(name="rod", aliases=["upgrade", "joran"])
async def fish_rod(ctx, target_rod: str = None):
    """Lihat daftar joran atau upgrade ke tier lebih tinggi: !fish rod [kode]"""
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None
    now_iso = now_utc().isoformat()

    with get_db_immediate() as db:
        prof = _get_or_create_fish_profile(db, uid, now_iso)

    cur_rod_key = prof["rod_key"] if prof["rod_key"] in FISH_RODS else "basic"
    cur_idx = FISH_ROD_ORDER.index(cur_rod_key)

    if target_rod is None:
        from streak_emojis import get_fish_rod_emoji

        def _build_rod_detail_embed(selected_key: str) -> discord.Embed:
            s_idx = FISH_ROD_ORDER.index(selected_key) if selected_key in FISH_ROD_ORDER else 0
            r = FISH_RODS[selected_key]
            r_emo = get_fish_rod_emoji(selected_key, r["emoji"])
            status = "🟢 **SEDANG DIPAKAI**" if selected_key == cur_rod_key else ("✅ **DIMILIKI**" if s_idx <= cur_idx else f"💰 **{format_cash(r['price'])}**")
            wt = r.get("weights", {})
            next_hint = (
                f"\n\nKetik `!fish rod {selected_key}` untuk upgrade ke joran ini!"
                if s_idx > cur_idx
                else ("\n\n👑 Kamu sudah memiliki joran ini!" if s_idx == cur_idx else "")
            )
            e = make_econ_embed(
                f"{r_emo} DETAIL JORAN • {r['name'].upper()}",
                (
                    f"**Kode:** `{selected_key}` | **Status:** {status}\n"
                    f"**Ketahanan Joran:** `{r['max_durability']} cast` • **Biaya Perbaikan:** `{format_cash(r['repair_cost'])}`\n"
                    f"**Drop Rate:** Rare `{wt.get('rare', 0)}%` • Epic `{wt.get('epic', 0)}%` • Mythic `{wt.get('mythic', 0)}%` • Legend `{wt.get('legendary', 0)}%`" + (f" • Divine `{wt.get('divine', 0)}%`" if wt.get('divine', 0) > 0 else "") + (f" • Transc `{wt.get('transcendent', 0)}%`" if wt.get('transcendent', 0) > 0 else "") + (f" • Primord `{wt.get('primordial', 0)}%`" if wt.get('primordial', 0) > 0 else "") + (f" • Secret `{wt.get('secret', 0)}%`" if wt.get('secret', 0) > 0 else "") + "\n"
                    f"*{r['desc']}*{next_hint}"
                ),
                color=ECON_COLOR_PRIMARY,
            )
            summary = [
                f"{'▶ ' if k == selected_key else ''}{get_fish_rod_emoji(k, FISH_RODS[k]['emoji'])} **{FISH_RODS[k]['name']}** (`{k}`) — {'Milikmu' if i <= cur_idx else format_cash(FISH_RODS[k]['price'])}"
                for i, k in enumerate(FISH_ROD_ORDER)
            ]
            _rchunks, _rcur, _rlen = [], [], 0
            for _rl in summary:
                _ra = len(_rl) + (1 if _rcur else 0)
                if _rcur and _rlen + _ra > 950:
                    _rchunks.append("\n".join(_rcur)); _rcur = [_rl]; _rlen = len(_rl)
                else:
                    _rcur.append(_rl); _rlen += _ra
            if _rcur:
                _rchunks.append("\n".join(_rcur))
            for _ri, _rv in enumerate(_rchunks, 1):
                e.add_field(name=("Daftar Tier Joran" if len(_rchunks) == 1 else f"Daftar Tier Joran ({_ri}/{len(_rchunks)})"), value=_rv, inline=False)
            return e

        class _RodCatalogButton(discord.ui.Button):
            def __init__(self, r_key: str, active_key: str):
                r_meta = FISH_RODS[r_key]
                super().__init__(
                    label=r_key.title(),
                    emoji=get_fish_rod_emoji(r_key, r_meta["emoji"]),
                    style=discord.ButtonStyle.primary if r_key == active_key else discord.ButtonStyle.secondary,
                )
                self.r_key = r_key

            async def callback(self, interaction: discord.Interaction):
                await interaction.response.defer()
                new_emb = _build_rod_detail_embed(self.r_key)
                new_view = _RodCatalogView(self.r_key)
                rbuf = await asyncio.to_thread(generate_single_rod_png, self.r_key, cur_rod_key)
                if rbuf is not None:
                    rf = discord.File(rbuf, filename="rod_detail.png")
                    new_emb.set_image(url="attachment://rod_detail.png")
                    await interaction.edit_original_response(embed=new_emb, attachments=[rf], view=new_view)
                else:
                    await interaction.edit_original_response(embed=new_emb, view=new_view)

        class _RodCatalogView(discord.ui.View):
            async def on_timeout(self):
                await disable_view_on_timeout(self)

            def __init__(self, active_key: str):
                super().__init__(timeout=180)
                self.message: discord.Message | None = None
                for k in FISH_ROD_ORDER:
                    self.add_item(_RodCatalogButton(k, active_key))

        emb = _build_rod_detail_embed(cur_rod_key)
        rview = _RodCatalogView(cur_rod_key)
        rod_buf = await asyncio.to_thread(generate_single_rod_png, cur_rod_key, cur_rod_key)
        if rod_buf is not None:
            rod_file = discord.File(rod_buf, filename="rod_detail.png")
            emb.set_image(url="attachment://rod_detail.png")
            return await ctx.send(embed=emb, file=rod_file, view=rview)
        return await ctx.send(embed=emb, view=rview)

    rk = target_rod.strip().casefold()
    if rk in {"next", "upgrade", "up"}:
        if cur_idx + 1 >= len(FISH_ROD_ORDER):
            return await send_econ_error(ctx, f"Kamu sudah memiliki joran tier tertinggi (**{FISH_RODS[FISH_ROD_ORDER[-1]]['name']}**)!")
        rk = FISH_ROD_ORDER[cur_idx + 1]

    if rk not in FISH_RODS:
        valid = ", ".join(f"`{k}`" for k in FISH_ROD_ORDER)
        return await send_econ_error(ctx, f"Kode joran tidak ditemukan. Pilihan: {valid}")

    target_idx = FISH_ROD_ORDER.index(rk)
    if target_idx <= cur_idx:
        return await send_econ_error(ctx, f"Kamu sudah memakai **{FISH_RODS[cur_rod_key]['name']}** (tier setara atau lebih tinggi).")

    rod_info = FISH_RODS[rk]
    price = int(rod_info["price"])

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            wallet = int(acc["wallet"])
            if wallet < price:
                return await send_econ_error(
                    ctx,
                    f"Saldo Wallet tidak cukup untuk membeli {rod_info['emoji']} **{rod_info['name']}**!\n"
                    f"Butuh **{format_cash(price)}** (Wallet: **{format_cash(wallet)}**)."
                )
            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (price, now_iso, uid))
            db.execute("UPDATE fish_profiles SET rod_key = ?, durability = ?, updated_at = ? WHERE user_id = ?", (rk, int(rod_info["max_durability"]), now_iso, uid))
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(
                db, uid, "fish_rod_upgrade", -price,
                int(new_acc["wallet"]), int(new_acc["bank"]),
                f"Upgrade joran ke {rod_info['name']}",
                guild_id=gid, timestamp=now_iso
            )

    from streak_emojis import get_fish_rod_emoji
    up_emo = get_fish_rod_emoji(rk, rod_info["emoji"])
    embed = make_econ_embed(
        f"{up_emo} UPGRADE JORAN BERHASIL!",
        (
            f"**{ctx.author.display_name}** kini menggunakan **{rod_info['name']}**!\n"
            f"💸 Biaya: **-{format_cash(price)}**\n"
            f"✨ Efek: *{rod_info['desc']}*"
        ),
        color=ECON_COLOR_ACCENT,
    )
    embed.add_field(name="💳 Wallet Sekarang", value=f"**{format_cash(int(new_acc['wallet']))}**", inline=True)
    await ctx.send(embed=embed)



def _build_badges_embed(target: discord.abc.User, guild_id: int = None) -> discord.Embed:
    newly = sync_user_achievements(target.id, guild_id=guild_id)
    uid = str(target.id)
    with get_db() as db:
        rows = db.execute(
            "SELECT badge_key, unlocked_at FROM user_achievements WHERE user_id = ?",
            (uid,)
        ).fetchall()
    unlocked_map = {r["badge_key"]: r["unlocked_at"] for r in rows}

    lines = []
    for key, meta in ACHIEVEMENT_DEFS.items():
        if key in unlocked_map:
            lines.append(
                f"✅ {meta['emoji']} **{meta['name']}** — *Terbuka* (`+{format_cash(meta['reward'])}`)\n"
                f"   ╰ {meta['desc']}"
            )
        else:
            lines.append(
                f"🔒 {meta['emoji']} **{meta['name']}** — *Terkunci* (Hadiah `{format_cash(meta['reward'])}`)\n"
                f"   ╰ {meta['desc']}"
            )

    banner = ""
    if newly:
        total_rew = sum(int(x["reward"]) for x in newly)
        names = ", ".join(f"{x['emoji']} **{x['name']}**" for x in newly)
        banner = f"🎉 **BARU TERBUKA!** {names}\n💰 Bonus otomatis masuk Wallet: **+{format_cash(total_rew)}**\n\n"

    embed = make_econ_embed(
        f"🏅 ACHIEVEMENT & BADGES • {target.display_name}",
        banner + "\n\n".join(lines),
        color=ECON_COLOR_GOLD if len(unlocked_map) == len(ACHIEVEMENT_DEFS) else ECON_COLOR_PRIMARY,
    )
    embed.set_footer(text=f"Terbuka: {len(unlocked_map)}/{len(ACHIEVEMENT_DEFS)} Badges")
    return embed


@bot.command(name="badges", aliases=["ach", "achievement", "achievements"])
async def badges_cmd(ctx, member: discord.Member = None):
    """Lihat daftar Achievement & Badges milikmu atau member lain."""
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
    target = member or ctx.author
    gid = ctx.guild.id if ctx.guild else None
    await ctx.send(embed=_build_badges_embed(target, guild_id=gid))


def _build_contract_embed(user: discord.abc.User) -> tuple[discord.Embed, bool]:
    uid = str(user.id)
    wk = get_current_week_key()
    with get_db() as db:
        rows = db.execute(
            "SELECT contract_key, progress, claimed FROM user_contracts WHERE user_id = ? AND week_key = ?",
            (uid, wk)
        ).fetchall()
    prog_map = {r["contract_key"]: (int(r["progress"]), int(r["claimed"])) for r in rows}

    lines = []
    claimable = False
    for ckey, meta in CONTRACT_DEFS.items():
        prog, claimed = prog_map.get(ckey, (0, 0))
        target = int(meta["target"])
        shown_prog = min(prog, target)
        pct = int((shown_prog / target) * 10) if target > 0 else 0
        bar = "▰" * pct + "▱" * (10 - pct)
        if claimed:
            status = "✅ **Diklaim**"
        elif prog >= target:
            status = "🎁 **Siap Diklaim!**"
            claimable = True
        else:
            status = f"⏳ `{shown_prog}/{target}`"
        lines.append(
            f"{meta['emoji']} **{meta['name']}** — {status}\n"
            f"   {bar} (`{shown_prog}/{target}`) • Hadiah: **{format_cash(meta['reward'])}**\n"
            f"   ╰ *{meta['desc']}*"
        )

    embed = make_econ_embed(
        f"📜 WEEKLY HUNTING CONTRACTS • {wk}",
        "\n\n".join(lines),
        color=ECON_COLOR_ACCENT if claimable else ECON_COLOR_PRIMARY,
    )
    embed.set_footer(text="Reset otomatis setiap minggu baru (ISO Week WIB).")
    return embed, claimable


class ContractView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, author_id: int):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Gunakan `!contract` sendiri untuk melihat & mengklaim kontrak mingguanmu.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="🎁 Klaim Hadiah", style=discord.ButtonStyle.success)
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        gid = str(interaction.guild.id) if interaction.guild else None
        wk = get_current_week_key()
        now_iso = now_utc().isoformat()

        total_reward = 0
        claimed_names = []
        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                rows = db.execute(
                    "SELECT contract_key, progress, claimed FROM user_contracts WHERE user_id = ? AND week_key = ?",
                    (uid, wk)
                ).fetchall()
                for r in rows:
                    ckey = r["contract_key"]
                    meta = CONTRACT_DEFS.get(ckey)
                    if not meta:
                        continue
                    if int(r["claimed"]) == 0 and int(r["progress"]) >= int(meta["target"]):
                        rew = int(meta["reward"])
                        total_reward += rew
                        claimed_names.append(f"{meta['emoji']} **{meta['name']}** (+{format_cash(rew)})")
                        db.execute(
                            "UPDATE user_contracts SET claimed = 1, updated_at = ? WHERE user_id = ? AND week_key = ? AND contract_key = ?",
                            (now_iso, uid, wk, ckey)
                        )

                if total_reward > 0:
                    db.execute(
                        "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                        (total_reward, now_iso, uid)
                    )
                    acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(
                        db, uid, "weekly_contract", total_reward,
                        int(acc["wallet"]), int(acc["bank"]),
                        f"Klaim Weekly Contract ({wk})",
                        guild_id=gid, timestamp=now_iso
                    )

        if total_reward <= 0:
            return await interaction.response.send_message(
                "Belum ada kontrak mingguan yang siap diklaim.",
                ephemeral=True,
            )

        embed, _ = _build_contract_embed(interaction.user)
        await interaction.response.edit_message(embed=embed, view=self)
        await interaction.followup.send(
            embed=make_econ_embed(
                "🎉 KONTRAK MINGGUAN DIKLAIM!",
                "\n".join(claimed_names) + f"\n\n💰 Total masuk Wallet: **+{format_cash(total_reward)}**",
                color=ECON_COLOR_ACCENT,
            ),
            ephemeral=True,
        )


@bot.command(name="contract", aliases=["contracts", "weekly", "kontrak"])
async def contract_cmd(ctx):
    """Lihat & klaim misi kontrak mingguan (Weekly Hunting Contracts)."""
    embed, _ = _build_contract_embed(ctx.author)
    _cv = ContractView(ctx.author.id)
    _cv.message = await ctx.send(embed=embed, view=_cv)



# =========================================
# MUSEUM PRIBADI KOLEKSI IKAN LANGKA
# =========================================

MUSEUM_MAX_SLOTS = 25
_MUSEUM_RARITY_ORDER = ["secret", "primordial", "transcendent", "divine", "legendary", "mythic", "epic", "rare", "uncommon", "common", "trash"]


def _get_museum_items(db, uid: str) -> list[dict]:
    rows = db.execute(
        "SELECT fish_key, qty, added_at FROM user_fish_museum WHERE user_id = ? AND qty > 0",
        (str(uid),),
    ).fetchall()
    items = []
    for r in rows:
        fkey = r["fish_key"]
        meta = FISH_SPECIES.get(fkey)
        if not meta:
            continue
        items.append({
            "key": fkey,
            "qty": int(r["qty"]),
            "name": meta["name"],
            "emoji": meta["emoji"],
            "rarity": meta["rarity"],
            "price": int(meta["price"]),
            "added_at": r["added_at"],
        })
    items.sort(
        key=lambda x: (
            _MUSEUM_RARITY_ORDER.index(x["rarity"]) if x["rarity"] in _MUSEUM_RARITY_ORDER else 99,
            -x["price"],
            x["name"],
        )
    )
    return items


def _move_fish_to_museum(uid: str, fish_key: str) -> tuple[bool, str]:
    meta = FISH_SPECIES.get(fish_key)
    if not meta:
        return False, "Jenis ikan tidak valid."
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        row = db.execute(
            "SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?",
            (str(uid), fish_key),
        ).fetchone()
        if not row or int(row["qty"]) < 1:
            return False, f"Kamu tidak punya **{meta['emoji']} {meta['name']}** di Tas Ikan."
        tot_row = db.execute(
            "SELECT COALESCE(SUM(qty), 0) AS total FROM user_fish_museum WHERE user_id = ?",
            (str(uid),),
        ).fetchone()
        if int(tot_row["total"] or 0) >= MUSEUM_MAX_SLOTS:
            return False, f"Museum penuh! Maksimal **{MUSEUM_MAX_SLOTS} ikan** dipajang (tarik salah satu dulu)."
        new_inv = int(row["qty"]) - 1
        if new_inv <= 0:
            db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (str(uid), fish_key))
        else:
            db.execute(
                "UPDATE fish_inventory SET qty = ?, updated_at = ? WHERE user_id = ? AND fish_key = ?",
                (new_inv, now_iso, str(uid), fish_key),
            )
        db.execute(
            """INSERT INTO user_fish_museum (user_id, fish_key, qty, added_at)
               VALUES (?, ?, 1, ?)
               ON CONFLICT(user_id, fish_key) DO UPDATE SET
               qty = user_fish_museum.qty + 1,
               added_at = excluded.added_at""",
            (str(uid), fish_key, now_iso),
        )
    return True, f"🖼️ **{meta['emoji']} {meta['name']}** berhasil dipajang di Museum Pribadimu!"


def _remove_fish_from_museum(uid: str, fish_key: str) -> tuple[bool, str]:
    meta = FISH_SPECIES.get(fish_key)
    if not meta:
        return False, "Jenis ikan tidak valid."
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        row = db.execute(
            "SELECT qty FROM user_fish_museum WHERE user_id = ? AND fish_key = ?",
            (str(uid), fish_key),
        ).fetchone()
        if not row or int(row["qty"]) < 1:
            return False, f"Ikan **{meta['emoji']} {meta['name']}** tidak ada di Museum."
        new_mus = int(row["qty"]) - 1
        if new_mus <= 0:
            db.execute("DELETE FROM user_fish_museum WHERE user_id = ? AND fish_key = ?", (str(uid), fish_key))
        else:
            db.execute(
                "UPDATE user_fish_museum SET qty = ? WHERE user_id = ? AND fish_key = ?",
                (new_mus, str(uid), fish_key),
            )
        db.execute(
            """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
               VALUES (?, ?, 1, ?)
               ON CONFLICT(user_id, fish_key) DO UPDATE SET
               qty = fish_inventory.qty + 1,
               updated_at = excluded.updated_at""",
            (str(uid), fish_key, now_iso),
        )
    return True, f"📦 **{meta['emoji']} {meta['name']}** dikembalikan ke Tas Ikanmu!"


def _build_museum_embed(target_user: discord.abc.User, is_owner: bool = True) -> discord.Embed:
    with get_db() as db:
        items = _get_museum_items(db, str(target_user.id))

    total_qty = sum(it["qty"] for it in items)
    total_val = sum(it["qty"] * it["price"] for it in items)
    unique_cnt = len(items)

    embed = make_econ_embed(
        f"🏛️ MUSEUM IKAN • {discord.utils.escape_markdown(target_user.display_name)}",
        (
            f"{UI_DIVIDER}\n"
            f"🖼️ **Slot Terisi:** `{total_qty}/{MUSEUM_MAX_SLOTS}` ikan (`{unique_cnt}` spesies)\n"
            f"💎 **Total Nilai Koleksi:** `{format_cash(total_val)}`\n"
            f"{UI_DIVIDER}"
        ),
        color=discord.Color.from_rgb(245, 158, 11),
    )
    if target_user.display_avatar:
        embed.set_thumbnail(url=target_user.display_avatar.url)

    if not items:
        hint = (
            "Pilih ikan dari menu **Pajang Ikan dari Tas** di bawah untuk memamerkan tangkapan langkamu!"
            if is_owner else
            "User ini belum memajang ikan di Museum Pribadinya."
        )
        embed.add_field(name="📭 Etalase Masih Kosong", value=hint, inline=False)
    else:
        grouped: dict[str, list[str]] = {}
        for it in items:
            r_label = FISH_RARITY_LABELS.get(it["rarity"], (it["rarity"].title(), 0))[0]
            grouped.setdefault(it["rarity"], []).append(
                f"{it['emoji']} **{it['name']}** `x{it['qty']}` • `{format_cash(it['price'])}`"
            )
        for rkey in _MUSEUM_RARITY_ORDER:
            if rkey in grouped:
                r_label = FISH_RARITY_LABELS.get(rkey, (rkey.title(), 0))[0]
                embed.add_field(
                    name=f"{r_label}",
                    value="\n".join(grouped[rkey][:8]),
                    inline=False,
                )
    embed.set_footer(text="ΛΞTHERBØT • Museum Koleksi Ikan Pribadi")
    return embed


class MuseumDepositSelect(discord.ui.Select):
    def __init__(self, uid: int, bag_items: list[dict]):
        options = []
        for it in bag_items[:25]:
            r_label = FISH_RARITY_LABELS.get(it["rarity"], (it["rarity"], 0))[0]
            options.append(
                discord.SelectOption(
                    label=f"{it['name']} (Tas: x{it['qty']})"[:100],
                    value=it["key"],
                    description=f"{r_label} • Nilai {format_cash(it['price'])}"[:100],
                    emoji=it["emoji"],
                )
            )
        if not options:
            options.append(discord.SelectOption(label="Tas Ikan kosong", value="__empty__"))
        super().__init__(
            placeholder="🖼️ Pilih ikan dari Tas untuk dipajang...",
            min_values=1,
            max_values=1,
            options=options,
            disabled=(len(bag_items) == 0),
            row=0,
        )
        self.owner_id = uid

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("⛔ Ini Museum milik orang lain.", ephemeral=True)
        val = self.values[0]
        if val == "__empty__":
            return await interaction.response.send_message("Tas Ikanmu kosong!", ephemeral=True)
        ok, msg = _move_fish_to_museum(str(self.owner_id), val)
        new_view = FishMuseumView(interaction.user, is_owner=True)
        embed = _build_museum_embed(interaction.user, is_owner=True)
        await interaction.response.edit_message(embed=embed, view=new_view)
        await interaction.followup.send(msg, ephemeral=True)


class MuseumWithdrawSelect(discord.ui.Select):
    def __init__(self, uid: int, museum_items: list[dict]):
        options = []
        for it in museum_items[:25]:
            r_label = FISH_RARITY_LABELS.get(it["rarity"], (it["rarity"], 0))[0]
            options.append(
                discord.SelectOption(
                    label=f"{it['name']} (Museum: x{it['qty']})"[:100],
                    value=it["key"],
                    description=f"{r_label} • Tarik ke Tas Ikan"[:100],
                    emoji=it["emoji"],
                )
            )
        if not options:
            options.append(discord.SelectOption(label="Museum masih kosong", value="__empty__"))
        super().__init__(
            placeholder="📦 Tarik ikan dari Museum ke Tas...",
            min_values=1,
            max_values=1,
            options=options,
            disabled=(len(museum_items) == 0),
            row=1,
        )
        self.owner_id = uid

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("⛔ Ini Museum milik orang lain.", ephemeral=True)
        val = self.values[0]
        if val == "__empty__":
            return await interaction.response.send_message("Museum masih kosong!", ephemeral=True)
        ok, msg = _remove_fish_from_museum(str(self.owner_id), val)
        new_view = FishMuseumView(interaction.user, is_owner=True)
        embed = _build_museum_embed(interaction.user, is_owner=True)
        await interaction.response.edit_message(embed=embed, view=new_view)
        await interaction.followup.send(msg, ephemeral=True)


class FishMuseumView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, target_user: discord.abc.User, is_owner: bool = True):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.target_user = target_user
        self.is_owner = is_owner
        if is_owner:
            with get_db() as db:
                bag_rows = db.execute(
                    "SELECT fish_key, qty FROM fish_inventory WHERE user_id = ? AND qty > 0",
                    (str(target_user.id),),
                ).fetchall()
                museum_items = _get_museum_items(db, str(target_user.id))
            bag_items = []
            for r in bag_rows:
                meta = FISH_SPECIES.get(r["fish_key"])
                if meta:
                    bag_items.append({
                        "key": r["fish_key"],
                        "qty": int(r["qty"]),
                        "name": meta["name"],
                        "emoji": meta["emoji"],
                        "rarity": meta["rarity"],
                        "price": int(meta["price"]),
                    })
            bag_items.sort(
                key=lambda x: (
                    _MUSEUM_RARITY_ORDER.index(x["rarity"]) if x["rarity"] in _MUSEUM_RARITY_ORDER else 99,
                    -x["price"],
                )
            )
            self.add_item(MuseumDepositSelect(target_user.id, bag_items))
            self.add_item(MuseumWithdrawSelect(target_user.id, museum_items))


def _get_museum_likes_count(target_uid: str) -> int:
    with get_db() as db:
        row = db.execute(
            "SELECT COUNT(*) AS cnt FROM user_museum_likes WHERE target_user_id = ?",
            (str(target_uid),),
        ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def _add_museum_like(target_uid: str, liker_uid: str) -> tuple[bool, int]:
    today_str = datetime.now(JAKARTA).strftime("%Y-%m-%d")
    with get_db_immediate() as db:
        exists = db.execute(
            "SELECT 1 FROM user_museum_likes WHERE target_user_id = ? AND liker_user_id = ? AND liked_date = ?",
            (str(target_uid), str(liker_uid), today_str),
        ).fetchone()
        if exists:
            cnt = int(db.execute("SELECT COUNT(*) FROM user_museum_likes WHERE target_user_id = ?", (str(target_uid),)).fetchone()[0] or 0)
            return False, cnt
        db.execute(
            "INSERT INTO user_museum_likes (target_user_id, liker_user_id, liked_date) VALUES (?, ?, ?)",
            (str(target_uid), str(liker_uid), today_str),
        )
        cnt = int(db.execute("SELECT COUNT(*) FROM user_museum_likes WHERE target_user_id = ?", (str(target_uid),)).fetchone()[0] or 0)
    return True, cnt


class MuseumLikeButton(discord.ui.Button):
    def __init__(self, target_user: discord.abc.User, likes_count: int):
        super().__init__(label=f"Apresiasi Museum ({likes_count})", emoji="❤️", style=discord.ButtonStyle.danger, row=2)
        self.target_user = target_user

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id == self.target_user.id:
            return await interaction.response.send_message("⛔ Tidak bisa memberi apresiasi ke museum sendiri.", ephemeral=True)
        added, new_cnt = _add_museum_like(str(self.target_user.id), str(interaction.user.id))
        if not added:
            return await interaction.response.send_message("❤️ Kamu sudah mengapresiasi museum ini hari ini! Coba lagi besok.", ephemeral=True)
        self.label = f"Apresiasi Museum ({new_cnt})"
        await interaction.response.edit_message(view=self.view)
        await interaction.followup.send(f"❤️ Kamu memberi apresiasi ke Museum **{self.target_user.display_name}**!", ephemeral=True)


@bot.command(name="museum", aliases=["pajang", "fishmuseum"])
async def museum_command(ctx, member: discord.Member = None):
    """Lihat & kelola Museum Pribadi koleksi ikan langkamu: !museum [@member]"""
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
    target = member or ctx.author
    is_owner = (target.id == ctx.author.id)
    with get_db() as db:
        items = _get_museum_items(db, str(target.id))
    total_qty = sum(it["qty"] for it in items)
    total_val = sum(it["qty"] * it["price"] for it in items)
    likes_cnt = _get_museum_likes_count(str(target.id))

    embed = _build_museum_embed(target, is_owner=is_owner)
    embed.set_footer(text=f"ΛΞTHERBØT • Museum Koleksi Ikan Pribadi • ❤️ {likes_cnt} Apresiasi")

    card_file = None
    try:
        card_buf = await asyncio.to_thread(
            generate_museum_card_png,
            target.display_name, total_qty, MUSEUM_MAX_SLOTS, total_val, likes_cnt, items
        )
        if card_buf is not None:
            card_file = discord.File(card_buf, filename="museum_card.png")
            embed.set_image(url="attachment://museum_card.png")
    except Exception:
        card_file = None

    if is_owner:
        view = FishMuseumView(target, is_owner=True)
    else:
        view = discord.ui.View(timeout=120)
        view.add_item(MuseumLikeButton(target, likes_cnt))

    if card_file is not None:
        sent = await ctx.send(embed=embed, file=card_file, view=view)
    else:
        sent = await ctx.send(embed=embed, view=view)
    try:
        await sent.add_reaction("❤️")
        with get_db_immediate() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS museum_like_messages (
                    message_id TEXT PRIMARY KEY,
                    target_user_id TEXT NOT NULL
                )"""
            )
            db.execute(
                "INSERT OR REPLACE INTO museum_like_messages (message_id, target_user_id) VALUES (?, ?)",
                (str(sent.id), str(target.id)),
            )
    except (discord.HTTPException, sqlite3.OperationalError):
        pass




@bot.listen("on_raw_reaction_add")
async def _on_museum_love_reaction(payload: discord.RawReactionActionEvent):
    if payload.guild_id is None or (bot.user is not None and payload.user_id == bot.user.id):
        return
    if str(payload.emoji) != "❤️":
        return
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT target_user_id FROM museum_like_messages WHERE message_id = ?",
                (str(payload.message_id),),
            ).fetchone()
    except sqlite3.OperationalError:
        return
    if not row:
        return
    target_uid = str(row["target_user_id"])
    if str(payload.user_id) == target_uid:
        return
    guild = bot.get_guild(int(payload.guild_id))
    if guild is None:
        return
    member = payload.member or guild.get_member(payload.user_id)
    if member is not None and member.bot:
        return
    added, new_cnt = _add_museum_like(target_uid, str(payload.user_id))
    if not added:
        return
    ch = guild.get_channel(int(payload.channel_id))
    if isinstance(ch, discord.TextChannel):
        try:
            msg = await ch.fetch_message(int(payload.message_id))
            if msg.embeds:
                emb = msg.embeds[0].copy()
                emb.set_footer(text=f"ΛΞTHERBØT • Museum Koleksi Ikan Pribadi • ❤️ {new_cnt} Apresiasi")
                await msg.edit(embed=emb)
        except discord.HTTPException:
            pass


@bot.command(name="topmuseum", aliases=["museumtop", "kurator"])
async def topmuseum_command(ctx):
    """Leaderboard Kurator Museum Ikan Terbaik (berdasarkan nilai koleksi + apresiasi)."""
    dev_uid = str(OWNER_USER_ID)
    with get_db() as db:
        rows = db.execute(
            "SELECT user_id, fish_key, qty FROM user_fish_museum WHERE qty > 0 AND user_id != ?",
            (dev_uid,),
        ).fetchall()
        like_rows = db.execute(
            "SELECT target_user_id, COUNT(*) AS cnt FROM user_museum_likes GROUP BY target_user_id"
        ).fetchall()
    likes_map = {str(r["target_user_id"]): int(r["cnt"] or 0) for r in like_rows}
    stats: dict[str, dict] = {}
    for r in rows:
        uid = str(r["user_id"])
        meta = FISH_SPECIES.get(r["fish_key"])
        if not meta:
            continue
        st = stats.setdefault(uid, {"qty": 0, "val": 0, "likes": likes_map.get(uid, 0)})
        st["qty"] += int(r["qty"])
        st["val"] += int(r["qty"]) * int(meta["price"])

    if not stats:
        return await ctx.send(embed=make_econ_embed("🏛️ TOP KURATOR MUSEUM", "Belum ada koleksi ikan yang dipajang di Museum.", ECON_COLOR_DARK))

    ranked = sorted(
        stats.items(),
        key=lambda kv: (kv[1]["val"] + kv[1]["likes"] * 50_000, kv[1]["qty"]),
        reverse=True,
    )[:10]

    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for idx, (uid, st) in enumerate(ranked, 1):
        prefix = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
        lines.append(
            f"{prefix} <@{uid}> — **{format_cash(st['val'])}** (`{st['qty']}` ikan • ❤️ `{st['likes']}`)"
        )
    embed = make_econ_embed(
        "🏛️ LEADERBOARD KURATOR MUSEUM",
        f"{UI_DIVIDER}\n" + "\n".join(lines) + f"\n{UI_DIVIDER}",
        color=discord.Color.from_rgb(245, 158, 11),
    )
    embed.set_footer(text="ΛΞTHERBØT • Ketik !museum @user untuk berkunjung & beri ❤️ Apresiasi")
    await ctx.send(embed=embed)


# =========================================
# SISTEM LELANG IKAN & PASAR GELAP (!lelang)
# =========================================

def _resolve_fish_key(query: str) -> str | None:
    q = (query or "").strip().casefold()
    if not q:
        return None
    if q in FISH_SPECIES:
        return q
    for k, meta in FISH_SPECIES.items():
        if meta["name"].casefold() == q:
            return k
    for k, meta in FISH_SPECIES.items():
        if q in meta["name"].casefold() or q in k:
            return k
    return None


def _build_auction_embed(auc_row) -> discord.Embed:
    meta = FISH_SPECIES.get(auc_row["fish_key"], {"name": auc_row["fish_key"], "emoji": "🐟", "rarity": "common", "price": 0})
    r_label = FISH_RARITY_LABELS.get(meta["rarity"], (meta["rarity"].title(), 0))[0]
    ends_dt = datetime.fromisoformat(auc_row["ends_at"])
    rem_sec = max(0, int((ends_dt - now_utc()).total_seconds()))
    cur_bid = int(auc_row["current_bid"] or 0)
    start_p = int(auc_row["start_price"])
    min_next = max(start_p, int(cur_bid * 1.1)) if cur_bid > 0 else start_p
    bidder_line = f"<@{auc_row['highest_bidder_id']}> (**{format_cash(cur_bid)}**)" if auc_row["highest_bidder_id"] else "*Belum ada penawar*"
    status = auc_row["status"]

    if status == "completed":
        title = f"🔨 LELANG SELESAI • #{auc_row['id']}"
        color = ECON_COLOR_ACCENT
        time_line = "✅ **Status:** Selesai & Diselesaikan"
    else:
        title = f"🔨 LELANG PASAR GELAP • #{auc_row['id']}"
        color = discord.Color.from_rgb(249, 115, 22)
        time_line = f"⏳ **Sisa Waktu:** `{format_time(rem_sec)}`"

    embed = make_econ_embed(
        title,
        (
            f"{UI_DIVIDER}\n"
            f"🎁 **Barang:** {meta['emoji']} **{meta['name']}** ({r_label})\n"
            f"💎 **Harga Estimasi Shop:** `{format_cash(int(meta['price']))}`\n"
            f"👤 **Penjual:** <@{auc_row['seller_id']}>\n"
            f"{UI_DIVIDER}\n"
            f"💰 **Harga Awal:** `{format_cash(start_p)}`\n"
            f"🏆 **Penawar Tertinggi:** {bidder_line}\n"
            f"📈 **Minimal Bid Berikutnya:** `{format_cash(min_next)}`\n"
            f"{time_line}\n"
            f"{UI_DIVIDER}"
        ),
        color=color,
    )
    embed.set_footer(text="ΛΞTHERBØT • Lelang Otomatis (Refund Instan jika tersalip)")
    return embed


class AuctionCustomBidModal(discord.ui.Modal, title="💰 Pasang Bid Custom"):
    nominal = discord.ui.TextInput(label="Nominal Bid (AETH Cash)", placeholder="Contoh: 150000", max_length=20, required=True)

    def __init__(self, auction_id: int):
        super().__init__()
        self.auction_id = auction_id

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.nominal.value.strip().replace(",", "").replace(".", "")
        if not raw.isdigit():
            return await interaction.response.send_message("❌ Masukkan angka bid yang valid.", ephemeral=True)
        await _place_auction_bid(interaction, self.auction_id, int(raw))


async def _place_auction_bid(interaction: discord.Interaction, auction_id: int, bid_amount: int):
    now = now_utc()
    now_iso = now.isoformat()
    uid = str(interaction.user.id)
    with get_db_immediate() as db:
        auc = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (auction_id,)).fetchone()
        if not auc or auc["status"] != "active":
            return await interaction.response.send_message("⚠️ Lelang ini sudah berakhir.", ephemeral=True)
        if datetime.fromisoformat(auc["ends_at"]) <= now:
            return await interaction.response.send_message("⌛ Waktu lelang sudah habis!", ephemeral=True)
        if str(auc["seller_id"]) == uid:
            return await interaction.response.send_message("⛔ Penjual tidak boleh bid lelangnya sendiri.", ephemeral=True)
        if str(auc["highest_bidder_id"] or "") == uid:
            return await interaction.response.send_message("ℹ️ Kamu sudah menjadi penawar tertinggi saat ini!", ephemeral=True)

        cur_bid = int(auc["current_bid"] or 0)
        start_p = int(auc["start_price"])
        min_next = max(start_p, int(cur_bid * 1.1)) if cur_bid > 0 else start_p
        if bid_amount < min_next:
            return await interaction.response.send_message(
                f"❌ Bid minimal adalah **{format_cash(min_next)}**.",
                ephemeral=True,
            )

        _ensure_econ_account_tx(db, uid, now_iso)
        cur_w = db.execute(
            "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
            (bid_amount, now_iso, uid, bid_amount),
        )
        if cur_w.rowcount == 0:
            return await interaction.response.send_message("❌ Saldo Wallet tidak mencukupi untuk bid ini.", ephemeral=True)

        prev_bidder = auc["highest_bidder_id"]
        if prev_bidder and cur_bid > 0:
            _ensure_econ_account_tx(db, str(prev_bidder), now_iso)
            db.execute(
                "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                (cur_bid, now_iso, str(prev_bidder)),
            )

        db.execute(
            "UPDATE fish_auctions SET current_bid = ?, highest_bidder_id = ? WHERE id = ?",
            (bid_amount, uid, auction_id),
        )
        updated_auc = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (auction_id,)).fetchone()

    emb = _build_auction_embed(updated_auc)
    await interaction.response.edit_message(embed=emb, view=AuctionView(auction_id))
    await interaction.followup.send(f"🔨 Bid **{format_cash(bid_amount)}** berhasil dipasang!", ephemeral=True)


async def _handle_auction_action(interaction: discord.Interaction, auction_id: int, action: str):
    with get_db() as db:
        auc = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (auction_id,)).fetchone()
    if not auc:
        return await interaction.response.send_message("Lelang tidak ditemukan.", ephemeral=True)
    is_active = (auc["status"] == "active")
    if action == "quick":
        if not is_active:
            v = AuctionView(auction_id, disabled=True)
            return await interaction.response.edit_message(embed=_build_auction_embed(auc), view=v)
        cur_bid = int(auc["current_bid"] or 0)
        start_p = int(auc["start_price"])
        next_bid = max(start_p, int(cur_bid * 1.1)) if cur_bid > 0 else start_p
        return await _place_auction_bid(interaction, auction_id, next_bid)
    if action == "custom":
        if not is_active:
            return await interaction.response.send_message("⚠️ Lelang ini sudah berakhir.", ephemeral=True)
        return await interaction.response.send_modal(AuctionCustomBidModal(auction_id))
    # refresh
    v = AuctionView(auction_id, disabled=not is_active)
    return await interaction.response.edit_message(embed=_build_auction_embed(auc), view=v)


class AuctionView(discord.ui.View):
    def __init__(self, auction_id: int, disabled: bool = False):
        super().__init__(timeout=None)
        self.auction_id = int(auction_id)
        b_quick = discord.ui.Button(
            label="Bid +10%",
            emoji="🔨",
            style=discord.ButtonStyle.success,
            custom_id=f"aetherbot_auction:quick:{self.auction_id}",
            disabled=disabled,
        )
        b_custom = discord.ui.Button(
            label="Custom Bid",
            emoji="💰",
            style=discord.ButtonStyle.primary,
            custom_id=f"aetherbot_auction:custom:{self.auction_id}",
            disabled=disabled,
        )
        b_refresh = discord.ui.Button(
            label="Refresh",
            emoji="🔄",
            style=discord.ButtonStyle.secondary,
            custom_id=f"aetherbot_auction:refresh:{self.auction_id}",
            disabled=disabled,
        )

        async def _cb_quick(interaction: discord.Interaction):
            await _handle_auction_action(interaction, self.auction_id, "quick")

        async def _cb_custom(interaction: discord.Interaction):
            await _handle_auction_action(interaction, self.auction_id, "custom")

        async def _cb_refresh(interaction: discord.Interaction):
            await _handle_auction_action(interaction, self.auction_id, "refresh")

        b_quick.callback = _cb_quick
        b_custom.callback = _cb_custom
        b_refresh.callback = _cb_refresh
        self.add_item(b_quick)
        self.add_item(b_custom)
        self.add_item(b_refresh)


@bot.listen("on_interaction")
async def _auction_persistent_listener(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return
    cid = str((interaction.data or {}).get("custom_id") or "")
    if not cid.startswith("aetherbot_auction:"):
        return
    if interaction.response.is_done():
        return
    parts = cid.split(":")
    if len(parts) != 3:
        return
    action, raw_id = parts[1], parts[2]
    if action not in {"quick", "custom", "refresh"} or not raw_id.isdigit():
        return
    await _handle_auction_action(interaction, int(raw_id), action)


@tasks.loop(seconds=20)
async def process_fish_auctions():
    now = now_utc()
    now_iso = now.isoformat()
    try:
        with get_db() as db:
            has_due = db.execute(
                "SELECT 1 FROM fish_auctions WHERE status = 'active' AND ends_at <= ? LIMIT 1",
                (now_iso,),
            ).fetchone()
    except sqlite3.OperationalError as err:
        logger.warning("process_fish_auctions read check skipped (SQLite): %s", err)
        return
    if not has_due:
        return

    settled = []
    try:
        with get_db_immediate() as db:
            due = db.execute(
                "SELECT * FROM fish_auctions WHERE status = 'active' AND ends_at <= ?",
                (now_iso,),
            ).fetchall()
            for auc in due:
                aid = int(auc["id"])
                claim = db.execute(
                    "UPDATE fish_auctions SET status = 'completed' WHERE id = ? AND status = 'active'",
                    (aid,),
                )
                if claim.rowcount != 1:
                    continue
                winner_id = auc["highest_bidder_id"]
                bid_amt = int(auc["current_bid"] or 0)
                seller_id = str(auc["seller_id"])
                fkey = auc["fish_key"]
                gid = auc["guild_id"]

                if winner_id and bid_amt > 0:
                    db.execute(
                        """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
                           VALUES (?, ?, 1, ?)
                           ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + 1, updated_at = excluded.updated_at""",
                        (str(winner_id), fkey, now_iso),
                    )
                    _ensure_econ_account_tx(db, seller_id, now_iso)
                    db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (bid_amt, now_iso, seller_id))
                    s_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (seller_id,)).fetchone()
                    _log_econ_tx(db, seller_id, "auction_sell", bid_amt, int(s_acc["wallet"]), int(s_acc["bank"]), f"Hasil lelang #{aid} ({fkey})", guild_id=gid, timestamp=now_iso)
                else:
                    db.execute(
                        """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
                           VALUES (?, ?, 1, ?)
                           ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + 1, updated_at = excluded.updated_at""",
                        (seller_id, fkey, now_iso),
                    )
                updated = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (aid,)).fetchone()
                settled.append(updated)
    except sqlite3.OperationalError as err:
        logger.warning("process_fish_auctions write skipped (SQLite): %s", err)
        return

    for auc in settled:
        try:
            ch = bot.get_channel(int(auc["channel_id"])) or await bot.fetch_channel(int(auc["channel_id"]))
            if ch and auc["message_id"]:
                msg = await ch.fetch_message(int(auc["message_id"]))
                v = AuctionView(int(auc["id"]))
                for c in v.children:
                    c.disabled = True
                await msg.edit(embed=_build_auction_embed(auc), view=v)
            if ch:
                _fmeta = FISH_SPECIES.get(auc["fish_key"], {"name": auc["fish_key"], "emoji": "🐟"})
                _win_id = auc["highest_bidder_id"]
                _win_bid = int(auc["current_bid"] or 0)
                if _win_id and _win_bid > 0:
                    _done_txt = (
                        f"🏁 **LELANG #{auc['id']} SELESAI!**\n"
                        f"{_fmeta['emoji']} **{_fmeta['name']}** dimenangkan oleh <@{_win_id}> "
                        f"dengan harga **{format_cash(_win_bid)}** (Penjual: <@{auc['seller_id']}>)."
                    )
                else:
                    _done_txt = (
                        f"🏁 **LELANG #{auc['id']} SELESAI (TIDAK ADA BID)!**\n"
                        f"{_fmeta['emoji']} **{_fmeta['name']}** dikembalikan ke Tas Ikan penjual <@{auc['seller_id']}>."
                    )
                await ch.send(embed=make_econ_embed("🏁 LELANG SELESAI", _done_txt, color=ECON_COLOR_GOLD))
        except Exception:
            pass



class AuctionCustomStartPriceModal(discord.ui.Modal, title="💰 Set Harga Awal Lelang"):
    harga = discord.ui.TextInput(label="Harga Awal (AETH)", placeholder="Contoh: 500000", max_length=20, required=True)
    durasi = discord.ui.TextInput(label="Durasi Menit (1-1440)", placeholder="10", default="10", max_length=4, required=False)

    def __init__(self, launcher_view: "AuctionCreateLauncherView"):
        super().__init__()
        self.launcher_view = launcher_view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            p = parse_positive_int(self.harga.value)
        except ValueError as err:
            return await interaction.response.send_message(f"❌ {err}", ephemeral=True)
        try:
            d = max(1, min(1440, int((self.durasi.value or "10").strip())))
        except ValueError:
            d = 10
        self.launcher_view.start_price = p
        self.launcher_view.duration_min = d
        await interaction.response.edit_message(embed=self.launcher_view.build_embed(), view=self.launcher_view)


class AuctionCreateLauncherView(discord.ui.View):
    """UI interaktif untuk memilih ikan dari Tas Ikan & mengatur Harga Awal lelang."""
    def __init__(self, author_id: int, bag_items: list[dict]):
        super().__init__(timeout=180)
        self.author_id = int(author_id)
        self.bag_items = bag_items[:25]
        self.selected_fish = (self.bag_items[0].get("key") or self.bag_items[0].get("fish_key")) if self.bag_items else None
        _base = int(FISH_SPECIES.get(self.selected_fish, {}).get("price", 10000)) if self.selected_fish else 10000
        self.start_price = max(1, _base)
        self.duration_min = 10
        self._opening = False
        self._build_items()

    def _build_items(self):
        self.clear_items()
        opts = []
        for it in self.bag_items:
            fk = it.get("key") or it.get("fish_key")
            meta = FISH_SPECIES.get(fk, {"name": fk, "emoji": "🐟", "price": 0})
            opts.append(discord.SelectOption(
                label=f"{meta['name']} (x{it['qty']})"[:100],
                value=fk,
                emoji=meta.get("emoji", "🐟"),
                description=f"Harga NPC: {format_cash(int(meta.get('price', 0)))}"[:100],
                default=(fk == self.selected_fish),
            ))
        sel = discord.ui.Select(placeholder="🐟 Pilih ikan dari Tas Ikan...", options=opts, row=0)

        async def _on_pick(interaction: discord.Interaction):
            self.selected_fish = sel.values[0]
            _b = int(FISH_SPECIES.get(self.selected_fish, {}).get("price", 10000))
            self.start_price = max(1, _b)
            self._build_items()
            await interaction.response.edit_message(embed=self.build_embed(), view=self)

        sel.callback = _on_pick
        self.add_item(sel)

        for mult, lbl in ((1, "Harga Awal 1× NPC"), (2, "2× NPC"), (5, "5× NPC")):
            btn = discord.ui.Button(label=lbl, emoji="🏷️", style=discord.ButtonStyle.secondary, row=1)

            async def _on_preset(interaction: discord.Interaction, _m=mult):
                _b = int(FISH_SPECIES.get(self.selected_fish, {}).get("price", 10000))
                self.start_price = max(1, _b * _m)
                await interaction.response.edit_message(embed=self.build_embed(), view=self)

            btn.callback = _on_preset
            self.add_item(btn)

        b_custom = discord.ui.Button(label="Atur Harga Awal", emoji="💰", style=discord.ButtonStyle.primary, row=1)

        async def _on_custom(interaction: discord.Interaction):
            await interaction.response.send_modal(AuctionCustomStartPriceModal(self))

        b_custom.callback = _on_custom
        self.add_item(b_custom)

        b_open = discord.ui.Button(label="Buka Lelang Sekarang", emoji="🔨", style=discord.ButtonStyle.success, row=2)

        async def _on_open(interaction: discord.Interaction):
            if self._opening:
                return
            if not self.selected_fish:
                return await interaction.response.send_message("Pilih ikan dulu!", ephemeral=True)
            self._opening = True
            fkey = self.selected_fish
            start_p = int(self.start_price)
            dur_m = int(self.duration_min)
            now = now_utc()
            now_iso = now.isoformat()
            ends_iso = (now + timedelta(minutes=dur_m)).isoformat()
            uid = str(interaction.user.id)
            with get_db_immediate() as db:
                row = db.execute("SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fkey)).fetchone()
                if not row or int(row["qty"]) < 1:
                    self._opening = False
                    return await interaction.response.send_message(f"❌ Kamu tidak lagi memiliki **{FISH_SPECIES.get(fkey, {}).get('name', fkey)}**.", ephemeral=True)
                rem = int(row["qty"]) - 1
                if rem <= 0:
                    db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fkey))
                else:
                    db.execute("UPDATE fish_inventory SET qty = ?, updated_at = ? WHERE user_id = ? AND fish_key = ?", (rem, now_iso, uid, fkey))
                _t_ch = _pick_trade_channel(interaction.guild) or interaction.channel
                cur = db.execute(
                    """INSERT INTO fish_auctions (guild_id, channel_id, seller_id, fish_key, start_price, current_bid, ends_at, status, created_at)
                       VALUES (?, ?, ?, ?, ?, 0, ?, 'active', ?)""",
                    (str(interaction.guild.id), str(_t_ch.id), uid, fkey, start_p, ends_iso, now_iso),
                )
                aid = cur.lastrowid
                auc_row = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (aid,)).fetchone()
            for child in self.children:
                child.disabled = True
            msg = await _t_ch.send(embed=_build_auction_embed(auc_row), view=AuctionView(aid))
            with get_db_immediate() as db:
                db.execute("UPDATE fish_auctions SET message_id = ? WHERE id = ?", (str(msg.id), aid))
            await interaction.response.edit_message(
                embed=make_econ_embed("🔨 LELANG DIBUKA", f"Lelang **#{aid}** dibuka di {_t_ch.mention}: {msg.jump_url}", ECON_COLOR_ACCENT),
                view=self,
            )

        b_open.callback = _on_open
        self.add_item(b_open)

    def build_embed(self) -> discord.Embed:
        meta = FISH_SPECIES.get(self.selected_fish, {"name": self.selected_fish, "emoji": "🐟", "price": 0})
        return make_econ_embed(
            "🔨 BUKA LELANG IKAN (PILIH IKAN & HARGA AWAL)",
            (
                f"Ikan terpilih: {meta.get('emoji', '🐟')} **{meta.get('name', self.selected_fish)}**\n"
                f"🏷️ Harga NPC: **{format_cash(int(meta.get('price', 0)))}**\n"
                f"💰 Harga Awal Lelang: **{format_cash(int(self.start_price))}**\n"
                f"⏱️ Durasi: **{self.duration_min} menit**\n\n"
                "Pilih ikan dari dropdown, atur harga awal pakai tombol di bawah, lalu klik **Buka Lelang Sekarang**."
            ),
            color=ECON_COLOR_PRIMARY,
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("⛔ Buka menu lelangmu sendiri dengan `!lelang`.", ephemeral=True)
            return False
        return True


@bot.command(name="lelang", aliases=["auction", "bid"])
async def lelang_command(ctx, ikan: str = None, harga_awal: str = None, durasi_menit: int = 10):
    """Buka lelang ikan langka: !lelang <nama/kode_ikan> <harga_awal> [durasi_menit] atau !lelang list"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Lelang hanya bisa dilakukan di dalam server.")
    if not ikan or ikan.strip().casefold() == "list":
        with get_db() as db:
            rows = db.execute(
                "SELECT * FROM fish_auctions WHERE guild_id = ? AND status = 'active' ORDER BY id DESC LIMIT 10",
                (str(ctx.guild.id),),
            ).fetchall()
        if not rows:
            _bag_items, _, _ = get_user_fish_bag_summary(ctx.author.id)
            _launcher_v = AuctionCreateLauncherView(ctx.author.id, _bag_items) if _bag_items else None
            if _launcher_v:
                return await ctx.send(embed=_launcher_v.build_embed(), view=_launcher_v)
            return await ctx.send(embed=make_econ_embed("🔨 LELANG PASAR GELAP", "Belum ada lelang aktif. Tas ikanmu juga masih kosong (`!fish` dulu).", ECON_COLOR_DARK))
        lines = []
        for r in rows:
            meta = FISH_SPECIES.get(r["fish_key"], {"name": r["fish_key"], "emoji": "🐟"})
            cur_p = int(r["current_bid"] or r["start_price"])
            lines.append(f"• `#{r['id']}` {meta['emoji']} **{meta['name']}** — Bid: **{format_cash(cur_p)}** (Penjual: <@{r['seller_id']}>)")
        return await ctx.send(embed=make_econ_embed("🔨 DAFTAR LELANG AKTIF", f"{UI_DIVIDER}\n" + "\n".join(lines) + f"\n{UI_DIVIDER}", ECON_COLOR_PRIMARY))

    if not harga_awal:
        return await send_econ_error(ctx, "Format: `!lelang <nama/kode_ikan> <harga_awal> [durasi_menit]`")

    fkey = _resolve_fish_key(ikan)
    if not fkey:
        return await send_econ_error(ctx, f"Ikan `{ikan}` tidak ditemukan.")

    try:
        start_p = parse_positive_int(harga_awal)
    except ValueError as err:
        return await send_econ_error(ctx, str(err))

    dur_m = max(1, min(1440, int(durasi_menit or 10)))
    now = now_utc()
    now_iso = now.isoformat()
    ends_iso = (now + timedelta(minutes=dur_m)).isoformat()
    uid = str(ctx.author.id)

    with get_db_immediate() as db:
        row = db.execute("SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fkey)).fetchone()
        if not row or int(row["qty"]) < 1:
            return await send_econ_error(ctx, f"Kamu tidak punya **{FISH_SPECIES[fkey]['name']}** di Tas Ikan.")
        rem = int(row["qty"]) - 1
        if rem <= 0:
            db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fkey))
        else:
            db.execute("UPDATE fish_inventory SET qty = ?, updated_at = ? WHERE user_id = ? AND fish_key = ?", (rem, now_iso, uid, fkey))
        _t_ch = _pick_trade_channel(ctx.guild) or ctx.channel
        cur = db.execute(
            """INSERT INTO fish_auctions (guild_id, channel_id, seller_id, fish_key, start_price, current_bid, ends_at, status, created_at)
               VALUES (?, ?, ?, ?, ?, 0, ?, 'active', ?)""",
            (str(ctx.guild.id), str(_t_ch.id), uid, fkey, start_p, ends_iso, now_iso),
        )
        aid = cur.lastrowid
        auc_row = db.execute("SELECT * FROM fish_auctions WHERE id = ?", (aid,)).fetchone()

    msg = await _t_ch.send(embed=_build_auction_embed(auc_row), view=AuctionView(aid))
    if _t_ch.id != ctx.channel.id:
        await ctx.send(f"🔨 Lelang dibuka di {_t_ch.mention}: {msg.jump_url}")
    with get_db_immediate() as db:
        db.execute("UPDATE fish_auctions SET message_id = ? WHERE id = ?", (str(msg.id), aid))


# =========================================
# SYSTEM TRADER BARANG SESAMA USER (!trade)
# =========================================

_ACTIVE_TRADES: set[int] = set()


def _get_tradable_shop_items(guild_id: int, user_id: int) -> list[dict]:
    rows = get_user_active_inventory(guild_id, user_id)
    items = []
    for r in rows:
        meta = SHOP_ITEMS.get(r["item_key"], {"name": r["item_key"], "emoji": "📦"})
        items.append({
            "purchase_id": int(r["id"]),
            "item_key": r["item_key"],
            "name": meta["name"],
            "emoji": meta["emoji"],
            "expires_at": r["expires_at"],
        })
    return items


def _get_tradable_fish(user_id: int) -> list[dict]:
    with get_db() as db:
        rows = db.execute(
            "SELECT fish_key, qty FROM fish_inventory WHERE user_id = ? AND qty > 0",
            (str(user_id),),
        ).fetchall()
    items = []
    for r in rows:
        meta = FISH_SPECIES.get(r["fish_key"])
        if meta:
            items.append({
                "key": r["fish_key"],
                "qty": int(r["qty"]),
                "name": meta["name"],
                "emoji": meta["emoji"],
                "rarity": meta["rarity"],
                "price": int(meta["price"]),
            })
    items.sort(
        key=lambda x: (
            _MUSEUM_RARITY_ORDER.index(x["rarity"]) if x["rarity"] in _MUSEUM_RARITY_ORDER else 99,
            -x["price"],
        )
    )
    return items


class TradeCashModal(discord.ui.Modal, title="💰 Atur Penawaran AETH Cash"):
    jumlah = discord.ui.TextInput(
        label="Jumlah AETH Cash yang Ditawarkan (0 = hapus)",
        placeholder="Contoh: 10000",
        max_length=20,
        required=True,
    )

    def __init__(self, trade_view: "TradeSessionView", side: str):
        super().__init__()
        self.trade_view = trade_view
        self.side = side

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.jumlah.value.strip().replace(",", "").replace(".", "")
        if not raw.isdigit():
            return await interaction.response.send_message("❌ Masukkan angka yang valid (contoh: `5000` atau `0`).", ephemeral=True)
        amt = int(raw)
        if amt > 0:
            with get_db() as db:
                acc = db.execute("SELECT wallet FROM economy_accounts WHERE user_id = ?", (str(interaction.user.id),)).fetchone()
                wallet = int(acc["wallet"]) if acc else 0
            if amt > wallet:
                return await interaction.response.send_message(
                    f"❌ Wallet tidak cukup! Saldo Wallet kamu: **{format_cash(wallet)}**.",
                    ephemeral=True,
                )
        offer = self.trade_view.offers[self.side]
        offer["cash"] = amt
        self.trade_view.confirmed = {"a": False, "b": False}
        await interaction.response.edit_message(embed=self.trade_view.build_embed(), view=self.trade_view)


class TradeFishSelect(discord.ui.Select):
    def __init__(self, trade_view: "TradeSessionView", side: str, fish_list: list[dict]):
        self.trade_view = trade_view
        self.side = side
        options = [
            discord.SelectOption(label="🔄 Reset Semua Ikan Tawaran", value="__reset__", description="Hapus semua ikan dari penawaranmu")
        ]
        for f in fish_list[:24]:
            options.append(
                discord.SelectOption(
                    label=f"+1 {f['name']} (Punya: x{f['qty']})"[:100],
                    value=f["key"],
                    description=f"Nilai {format_cash(f['price'])}"[:100],
                    emoji=f["emoji"],
                )
            )
        super().__init__(placeholder="🐟 Pilih ikan untuk ditambah ke tawaran...", options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        uid = interaction.user.id
        expected_uid = self.trade_view.user_a.id if self.side == "a" else self.trade_view.user_b.id
        if uid != expected_uid:
            return await interaction.response.send_message("⛔ Pilih menu sesuai sisimu.", ephemeral=True)
        if self.trade_view.finished:
            return await interaction.response.send_message("⚠️ Sesi trade sudah selesai.", ephemeral=True)
        val = self.values[0]
        async with self.trade_view._lock:
            offer = self.trade_view.offers[self.side]
            if val == "__reset__":
                offer["fish"].clear()
                notice = "🔄 Semua ikan di tawaranmu direset."
            else:
                owned_map = {f["key"]: f["qty"] for f in _get_tradable_fish(uid)}
                cur_qty = offer["fish"].get(val, 0)
                if cur_qty + 1 > owned_map.get(val, 0):
                    return await interaction.response.send_message("❌ Jumlah ikan di Tas tidak mencukupi lagi.", ephemeral=True)
                offer["fish"][val] = cur_qty + 1
                meta = FISH_SPECIES.get(val, {"name": val, "emoji": "🐟"})
                notice = f"✅ Ditambahkan: **{meta['emoji']} {meta['name']}** (`x{offer['fish'][val]}`)"
            self.trade_view.confirmed = {"a": False, "b": False}
            if self.trade_view.message is not None:
                try:
                    await self.trade_view.message.edit(embed=self.trade_view.build_embed(), view=self.trade_view)
                except discord.HTTPException:
                    pass
        await interaction.response.edit_message(content=f"{notice}\n*(Panel utama trade sudah diperbarui)*", view=self.view)


class TradeShopItemSelect(discord.ui.Select):
    def __init__(self, trade_view: "TradeSessionView", side: str, shop_list: list[dict]):
        self.trade_view = trade_view
        self.side = side
        options = [
            discord.SelectOption(label="🔄 Reset Item Tawaran", value="__reset__", description="Hapus semua item shop dari penawaranmu")
        ]
        for it in shop_list[:24]:
            options.append(
                discord.SelectOption(
                    label=f"{it['name']} (#{it['purchase_id']})"[:100],
                    value=str(it["purchase_id"]),
                    description="Klik untuk tambah/hapus dari tawaran",
                    emoji=it["emoji"],
                )
            )
        super().__init__(placeholder="🎒 Pilih item shop aktif untuk ditukar...", options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        uid = interaction.user.id
        expected_uid = self.trade_view.user_a.id if self.side == "a" else self.trade_view.user_b.id
        if uid != expected_uid:
            return await interaction.response.send_message("⛔ Pilih menu sesuai sisimu.", ephemeral=True)
        if self.trade_view.finished:
            return await interaction.response.send_message("⚠️ Sesi trade sudah selesai.", ephemeral=True)
        val = self.values[0]
        async with self.trade_view._lock:
            offer = self.trade_view.offers[self.side]
            if val == "__reset__":
                offer["items"].clear()
                notice = "🔄 Semua item shop di tawaranmu direset."
            else:
                pid = int(val)
                if pid in offer["items"]:
                    removed = offer["items"].pop(pid, None)
                    notice = f"➖ Dihapus dari tawaran: **{removed['name']}**"
                else:
                    owned_map = {it["purchase_id"]: it for it in _get_tradable_shop_items(self.trade_view.guild_id, uid)}
                    if pid not in owned_map:
                        return await interaction.response.send_message("❌ Item sudah tidak aktif atau bukan milikmu.", ephemeral=True)
                    offer["items"][pid] = owned_map[pid]
                    notice = f"✅ Ditambahkan: **{owned_map[pid]['emoji']} {owned_map[pid]['name']}**"
            self.trade_view.confirmed = {"a": False, "b": False}
            if self.trade_view.message is not None:
                try:
                    await self.trade_view.message.edit(embed=self.trade_view.build_embed(), view=self.trade_view)
                except discord.HTTPException:
                    pass
        await interaction.response.edit_message(content=f"{notice}\n*(Panel utama trade sudah diperbarui)*", view=self.view)


class TradePickerEphemeralView(discord.ui.View):
    def __init__(self, select_item: discord.ui.Select):
        super().__init__(timeout=60)
        self.add_item(select_item)


class TradeSessionView(discord.ui.View):
    def __init__(self, guild_id: int, user_a: discord.Member, user_b: discord.Member):
        super().__init__(timeout=300)
        self.guild_id = guild_id
        self.user_a = user_a
        self.user_b = user_b
        self.message: discord.Message | None = None
        self._lock = asyncio.Lock()
        self.offers = {
            "a": {"cash": 0, "fish": {}, "items": {}},
            "b": {"cash": 0, "fish": {}, "items": {}},
        }
        self.confirmed = {"a": False, "b": False}
        self.finished = False

    def _side_of(self, uid: int) -> str | None:
        if uid == self.user_a.id:
            return "a"
        if uid == self.user_b.id:
            return "b"
        return None

    def _format_offer(self, side: str) -> str:
        o = self.offers[side]
        lines = []
        if o["cash"] > 0:
            lines.append(f"💵 Cash: **{format_cash(o['cash'])}**")
        for fkey, qty in o["fish"].items():
            meta = FISH_SPECIES.get(fkey, {"name": fkey, "emoji": "🐟"})
            lines.append(f"{meta['emoji']} {meta['name']} `x{qty}`")
        for pid, meta in o["items"].items():
            lines.append(f"{meta['emoji']} {meta['name']} (`#{pid}`)")
        if not lines:
            lines.append("*(Belum ada penawaran)*")
        st = "✅ **Sudah Konfirmasi**" if self.confirmed[side] else "⏳ *Belum Konfirmasi*"
        lines.append(f"\nStatus: {st}")
        return "\n".join(lines)

    def build_embed(self, completed: bool = False, cancelled_by: str | None = None, timed_out: bool = False) -> discord.Embed:
        if completed:
            title = "🤝 TRADE BERHASIL DISELESAIKAN!"
            color = ECON_COLOR_ACCENT
            desc = f"{UI_DIVIDER}\nPertukaran antara **{self.user_a.display_name}** & **{self.user_b.display_name}** sukses dan aman!\n{UI_DIVIDER}"
        elif cancelled_by:
            title = "❌ TRADE DIBATALKAN"
            color = ECON_COLOR_ERROR
            desc = f"{UI_DIVIDER}\nTrade dibatalkan oleh **{cancelled_by}**.\n{UI_DIVIDER}"
        elif timed_out:
            title = "⌛ TRADE KEDALUWARSA"
            color = ECON_COLOR_DARK
            desc = f"{UI_DIVIDER}\nSesi trade habis waktu karena tidak ada aktivitas.\n{UI_DIVIDER}"
        else:
            title = "⚖️ RUANG TRADE SESAMA USER"
            color = ECON_COLOR_PRIMARY
            desc = (
                f"{UI_DIVIDER}\n"
                "Atur **Cash**, **Ikan**, atau **Item Shop** masing-masing lewat tombol di bawah.\n"
                "Jika salah satu mengubah tawaran, konfirmasi otomatis direset.\n"
                f"{UI_DIVIDER}"
            )
        embed = make_econ_embed(title, desc, color=color)
        embed.add_field(
            name=f"📤 Tawaran {self.user_a.display_name}",
            value=self._format_offer("a"),
            inline=True,
        )
        embed.add_field(
            name=f"📥 Tawaran {self.user_b.display_name}",
            value=self._format_offer("b"),
            inline=True,
        )
        embed.set_footer(text="ΛΞTHERBØT • Sistem Trader Aman (Atomic Swap)")
        return embed

    def _cleanup(self):
        self.finished = True
        _ACTIVE_TRADES.discard(self.user_a.id)
        _ACTIVE_TRADES.discard(self.user_b.id)
        for c in self.children:
            c.disabled = True

    async def on_timeout(self):
        if not self.finished:
            self._cleanup()
            if self.message is not None:
                try:
                    await self.message.edit(embed=self.build_embed(timed_out=True), view=self)
                except discord.HTTPException:
                    pass

    def _execute_atomic_swap(self) -> tuple[bool, str]:
        now_iso = now_utc().isoformat()
        uid_a = str(self.user_a.id)
        uid_b = str(self.user_b.id)
        oa = self.offers["a"]
        ob = self.offers["b"]
        if oa["cash"] == 0 and not oa["fish"] and not oa["items"] and ob["cash"] == 0 and not ob["fish"] and not ob["items"]:
            return False, "Kedua pihak belum menawarkan apapun."

        with get_db_immediate() as db:
            _ensure_econ_account_tx(db, uid_a, now_iso)
            _ensure_econ_account_tx(db, uid_b, now_iso)

            # Verify Cash
            acc_a = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid_a,)).fetchone()
            acc_b = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid_b,)).fetchone()
            if int(acc_a["wallet"]) < oa["cash"]:
                return False, f"Saldo Wallet **{self.user_a.display_name}** tidak cukup."
            if int(acc_b["wallet"]) < ob["cash"]:
                return False, f"Saldo Wallet **{self.user_b.display_name}** tidak cukup."

            # Verify Fish
            for side_uid, side_name, side_offer in [(uid_a, self.user_a.display_name, oa), (uid_b, self.user_b.display_name, ob)]:
                for fkey, need_qty in side_offer["fish"].items():
                    row = db.execute("SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (side_uid, fkey)).fetchone()
                    if not row or int(row["qty"]) < need_qty:
                        return False, f"Ikan milik **{side_name}** tidak cukup (`{fkey}`)."

            # Verify Shop Items
            for side_uid, side_name, side_offer in [(uid_a, self.user_a.display_name, oa), (uid_b, self.user_b.display_name, ob)]:
                for pid in side_offer["items"]:
                    row = db.execute(
                        "SELECT id FROM shop_purchases WHERE id = ? AND guild_id = ? AND user_id = ? AND active = 1 AND expires_at > ?",
                        (pid, str(self.guild_id), side_uid, now_iso),
                    ).fetchone()
                    if not row:
                        return False, f"Item shop `#{pid}` milik **{side_name}** sudah kedaluwarsa/tidak ditemukan."

            # Swap Cash
            net_a = ob["cash"] - oa["cash"]
            net_b = oa["cash"] - ob["cash"]
            if net_a != 0:
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (net_a, now_iso, uid_a))
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (net_b, now_iso, uid_b))
                new_a = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid_a,)).fetchone()
                new_b = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid_b,)).fetchone()
                _log_econ_tx(db, uid_a, "trade", net_a, int(new_a["wallet"]), int(new_a["bank"]), f"Trade dengan {self.user_b.display_name}", guild_id=str(self.guild_id), timestamp=now_iso)
                _log_econ_tx(db, uid_b, "trade", net_b, int(new_b["wallet"]), int(new_b["bank"]), f"Trade dengan {self.user_a.display_name}", guild_id=str(self.guild_id), timestamp=now_iso)

            # Swap Fish
            def _transfer_fish(from_uid: str, to_uid: str, fish_dict: dict[str, int]):
                for fkey, qty in fish_dict.items():
                    cur = db.execute("SELECT qty FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (from_uid, fkey)).fetchone()
                    rem = int(cur["qty"]) - qty
                    if rem <= 0:
                        db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (from_uid, fkey))
                    else:
                        db.execute("UPDATE fish_inventory SET qty = ?, updated_at = ? WHERE user_id = ? AND fish_key = ?", (rem, now_iso, from_uid, fkey))
                    db.execute(
                        """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
                           VALUES (?, ?, ?, ?)
                           ON CONFLICT(user_id, fish_key) DO UPDATE SET
                           qty = fish_inventory.qty + excluded.qty,
                           updated_at = excluded.updated_at""",
                        (to_uid, fkey, qty, now_iso),
                    )

            _transfer_fish(uid_a, uid_b, oa["fish"])
            _transfer_fish(uid_b, uid_a, ob["fish"])

            # Swap Shop Items
            for pid in oa["items"]:
                db.execute("UPDATE shop_purchases SET user_id = ?, updated_at = ? WHERE id = ?", (uid_b, now_iso, pid))
            for pid in ob["items"]:
                db.execute("UPDATE shop_purchases SET user_id = ?, updated_at = ? WHERE id = ?", (uid_a, now_iso, pid))

        return True, "OK"

    @discord.ui.button(label="Atur Cash", emoji="💰", style=discord.ButtonStyle.secondary, row=0)
    async def set_cash_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self._side_of(interaction.user.id)
        if not side or self.finished:
            return await interaction.response.send_message("⛔ Kamu bukan peserta trade ini.", ephemeral=True)
        await interaction.response.send_modal(TradeCashModal(self, side))

    @discord.ui.button(label="Pilih Ikan", emoji="🐟", style=discord.ButtonStyle.secondary, row=0)
    async def pick_fish_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self._side_of(interaction.user.id)
        if not side or self.finished:
            return await interaction.response.send_message("⛔ Kamu bukan peserta trade ini.", ephemeral=True)
        fish_list = _get_tradable_fish(interaction.user.id)
        if not fish_list:
            return await interaction.response.send_message("Tas Ikanmu kosong!", ephemeral=True)
        await interaction.response.send_message(
            "Pilih ikan dari Tas Ikanmu:",
            view=TradePickerEphemeralView(TradeFishSelect(self, side, fish_list)),
            ephemeral=True,
        )

    @discord.ui.button(label="Pilih Item Shop", emoji="🎒", style=discord.ButtonStyle.secondary, row=0)
    async def pick_item_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self._side_of(interaction.user.id)
        if not side or self.finished:
            return await interaction.response.send_message("⛔ Kamu bukan peserta trade ini.", ephemeral=True)
        shop_list = _get_tradable_shop_items(self.guild_id, interaction.user.id)
        if not shop_list:
            return await interaction.response.send_message("Kamu tidak punya Item Shop aktif di server ini.", ephemeral=True)
        await interaction.response.send_message(
            "Pilih Item Shop aktifmu:",
            view=TradePickerEphemeralView(TradeShopItemSelect(self, side, shop_list)),
            ephemeral=True,
        )

    @discord.ui.button(label="Konfirmasi Trade", emoji="✅", style=discord.ButtonStyle.success, row=1)
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self._side_of(interaction.user.id)
        if not side or self.finished:
            return await interaction.response.send_message("⛔ Kamu bukan peserta trade ini.", ephemeral=True)
        async with self._lock:
            if self.finished:
                return await interaction.response.send_message("⚠️ Sesi trade sudah selesai.", ephemeral=True)
            if self.confirmed[side]:
                return await interaction.response.send_message(
                    "✅ Kamu sudah konfirmasi! Menunggu lawan trade menekan **Konfirmasi Trade**.",
                    ephemeral=True,
                )
            self.confirmed[side] = True
            if self.confirmed["a"] and self.confirmed["b"]:
                await interaction.response.defer()
                try:
                    ok, msg = await asyncio.to_thread(self._execute_atomic_swap)
                except Exception as exc:
                    logger.exception("Barter _execute_atomic_swap error: %s", exc)
                    ok, msg = False, "Terjadi gangguan database saat menukar item. Silakan coba konfirmasi ulang."
                if not ok:
                    self.confirmed = {"a": False, "b": False}
                    try:
                        await interaction.edit_original_response(embed=self.build_embed(), view=self)
                    except discord.HTTPException:
                        if self.message is not None:
                            try:
                                await self.message.edit(embed=self.build_embed(), view=self)
                            except discord.HTTPException:
                                pass
                    return await interaction.followup.send(f"❌ **BARTER GAGAL** ({self.user_a.mention} × {self.user_b.mention}): {msg}")
                self._cleanup()
                _barter_vol = max(int(self.offers["a"]["cash"]), int(self.offers["b"]["cash"]))
                if _barter_vol > 0:
                    spawn_bg_task(check_and_log_suspicious_tx(
                        bot, self.user_a.id, self.user_b.id, _barter_vol, "barter", interaction.guild,
                        extra_note=f"Ikan A:{len(self.offers['a']['fish'])} B:{len(self.offers['b']['fish'])}"
                    ))
                done_emb = self.build_embed(completed=True)
                try:
                    await interaction.edit_original_response(embed=done_emb, view=self)
                    return await interaction.followup.send(f"✅ **BARTER SELESAI!** {self.user_a.mention} × {self.user_b.mention} telah sepakat dan pertukaran berhasil dilakukan!")
                except discord.HTTPException:
                    if self.message is not None:
                        try:
                            await self.message.edit(embed=done_emb, view=self)
                        except discord.HTTPException:
                            pass
                    return await interaction.followup.send(embed=done_emb)
            await interaction.response.edit_message(embed=self.build_embed(), view=self)
            other = self.user_b if side == "a" else self.user_a
            await interaction.followup.send(f"🤝 **{interaction.user.display_name}** sudah **SETUJU** dengan barter! Menunggu konfirmasi dari {other.mention}.")

    @discord.ui.button(label="Batalkan", emoji="❌", style=discord.ButtonStyle.danger, row=1)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        side = self._side_of(interaction.user.id)
        if not side or self.finished:
            return await interaction.response.send_message("⛔ Kamu bukan peserta trade ini.", ephemeral=True)
        async with self._lock:
            self._cleanup()
            await interaction.response.edit_message(embed=self.build_embed(cancelled_by=interaction.user.display_name), view=self)


class TradeRequestView(discord.ui.View):
    def __init__(self, guild_id: int, user_a: discord.Member, user_b: discord.Member):
        super().__init__(timeout=60)
        self.guild_id = guild_id
        self.user_a = user_a
        self.user_b = user_b
        self.resolved = False

    @discord.ui.button(label="Terima Trade", emoji="✅", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_b.id:
            return await interaction.response.send_message(f"⛔ Hanya {self.user_b.mention} yang bisa menerima trade ini.", ephemeral=True)
        if self.resolved:
            return
        if self.user_a.id in _ACTIVE_TRADES or self.user_b.id in _ACTIVE_TRADES:
            return await interaction.response.send_message(
                "⚠️ Salah satu dari kalian masih memiliki sesi trade aktif yang belum selesai.",
                ephemeral=True,
            )
        self.resolved = True
        _ACTIVE_TRADES.add(self.user_a.id)
        _ACTIVE_TRADES.add(self.user_b.id)
        sess = TradeSessionView(self.guild_id, self.user_a, self.user_b)
        sess.message = interaction.message
        await interaction.response.edit_message(embed=sess.build_embed(), view=sess)

    @discord.ui.button(label="Tolak", emoji="❌", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id not in (self.user_a.id, self.user_b.id):
            return await interaction.response.send_message("⛔ Kamu bukan peserta permintaan trade ini.", ephemeral=True)
        if self.resolved:
            return
        self.resolved = True
        for c in self.children:
            c.disabled = True
        emb = make_econ_embed(
            "❌ PERMINTAAN TRADE DITOLAK",
            f"Trade antara **{self.user_a.display_name}** dan **{self.user_b.display_name}** dibatalkan oleh **{interaction.user.display_name}**.",
            color=ECON_COLOR_ERROR,
        )
        await interaction.response.edit_message(embed=emb, view=self)


@bot.command(name="barter", aliases=["tukar", "trader"])
async def barter_command(ctx, member: discord.Member = None):
    """Sistem Trader sesama user (Cash, Ikan, Item Shop): !barter @member"""
    if member is not None and is_dev_private(ctx.author, member):
        return await send_dev_private_notice(ctx)
    if ctx.guild is None:
        return await send_econ_error(ctx, "Fitur barter/trade hanya bisa digunakan di dalam server.")
    if member is None:
        return await send_econ_error(ctx, "Tag member yang ingin diajak barter! Contoh: `!barter @teman`")
    if member.bot or member.id == ctx.author.id:
        return await send_econ_error(ctx, "Tidak bisa melakukan trade dengan diri sendiri atau bot.")
    if ctx.author.id in _ACTIVE_TRADES or member.id in _ACTIVE_TRADES:
        return await send_econ_error(ctx, "Salah satu dari kalian masih memiliki sesi trade yang aktif.")

    emb = make_econ_embed(
        "⚖️ PERMINTAAN TRADE",
        (
            f"{UI_DIVIDER}\n"
            f"**{ctx.author.display_name}** mengajak {member.mention} untuk **Trade Barang**!\n"
            "*(Bisa tukar AETH Cash, Ikan dari Tas, maupun Item Shop aktif)*\n\n"
            f"Klik **✅ Terima Trade** di bawah untuk membuka ruang trade.\n"
            f"{UI_DIVIDER}"
        ),
        color=ECON_COLOR_PRIMARY,
    )
    _t_ch = _pick_trade_channel(ctx.guild) or ctx.channel
    _t_msg = await _t_ch.send(content=member.mention, embed=emb, view=TradeRequestView(ctx.guild.id, ctx.author, member))
    if _t_ch.id != ctx.channel.id:
        await ctx.send(f"⚖️ Permintaan trade dikirim ke {_t_ch.mention}: {_t_msg.jump_url}")



# =========================================
# REPUTATION, WORLD BOSS RAID & TOURNAMENT
# =========================================

@bot.command(name="rep", aliases=["reputasi"])
async def rep_command(ctx, member: discord.Member = None, *, catatan: str = None):
    """Berikan +1 Reputasi harian ke member lain: !rep @member [catatan]"""
    if member is not None and is_dev_private(ctx.author, member):
        return await send_dev_private_notice(ctx)
    if ctx.guild is None:
        return await send_econ_error(ctx, "Perintah ini hanya bisa digunakan di dalam server.")
    if member is None:
        return await send_econ_error(ctx, "Tag member yang ingin diberi reputasi! Contoh: `!rep @teman baik banget`")
    if member.bot or member.id == ctx.author.id:
        return await send_econ_error(ctx, "Tidak bisa memberikan reputasi kepada diri sendiri atau bot.")

    today_wib = now_utc().astimezone(JAKARTA).strftime("%Y-%m-%d")
    clean_note = " ".join((catatan or "").split()).strip()[:100]
    target_id = str(member.id)
    giver_id = str(ctx.author.id)

    try:
        with get_db_immediate() as db:
            db.execute(
                "INSERT INTO user_reputations (target_user_id, giver_user_id, given_date, note) VALUES (?, ?, ?, ?)",
                (target_id, giver_id, today_wib, clean_note),
            )
            total_rep = int(
                db.execute("SELECT COUNT(*) FROM user_reputations WHERE target_user_id = ?", (target_id,)).fetchone()[0] or 0
            )
            add_season_xp(ctx.author.id, 20, db=db)
    except sqlite3.IntegrityError:
        return await send_econ_error(
            ctx,
            f"Kamu sudah memberikan **+1 Reputasi** ke **{member.display_name}** hari ini. Reset otomatis pukul **00:00 WIB**.",
        )

    note_line = f"\n💬 Catatan: *\"{clean_note}\"*" if clean_note else ""
    emb = make_econ_embed(
        "⭐ REPUTASI DIBERIKAN!",
        (
            f"**{ctx.author.display_name}** memberikan **+1 ⭐ Reputasi** kepada {member.mention}!{note_line}\n\n"
            f"🌟 Total Reputasi **{member.display_name}**: **+{total_rep}**"
        ),
        color=ECON_COLOR_GOLD,
    )
    await ctx.send(embed=emb)


WORLD_BOSS_DEFS = [
    {
        "key": "abyssal_leviathan",
        "name": "Abyssal Leviathan",
        "tier": "MYTHIC RAID",
        "emoji": "🐉",
        "emoji_name": "aether_boss_leviathan",
        "max_hp": 50000,
        "min_pool": 250000,
        "max_pool": 350000,
        "color": 0x0EA5E9,
        "desc": "Naga laut abyssal bersisik obsidian-biru safir dengan sirip petir cyan.",
    },
    {
        "key": "void_kraken",
        "name": "Void Kraken",
        "tier": "TRANSCENDENT RAID",
        "emoji": "🐙",
        "emoji_name": "aether_boss_kraken",
        "max_hp": 70000,
        "min_pool": 400000,
        "max_pool": 550000,
        "color": 0xA855F7,
        "desc": "Kraken kosmik ungu-void bertentakel portal dimensi & rune bintang.",
    },
    {
        "key": "chronos_megalodon",
        "name": "Chronos Megalodon",
        "tier": "PRIMORDIAL RAID",
        "emoji": "🦈",
        "emoji_name": "aether_boss_megalodon",
        "max_hp": 90000,
        "min_pool": 600000,
        "max_pool": 850000,
        "color": 0xF43F5E,
        "desc": "Megalodon purba berzirah emas-magma crimson dengan halo jam kuno.",
    },
]
_ACTIVE_WORLD_BOSSES: dict[int, dict] = {}
_BOSS_SLOT_FINISHED: set[tuple[int, str, int]] = set()
_BOSS_SCHEDULE_HOURS_WIB = (20,)  # 1x sehari jam 20:00 WIB
_BOSS_DURATION_SEC = 900  # 15 menit
_BOSS_MAX_ATK_PER_USER = 3
_BOSS_MAX_ULT_PER_USER = 3
_BOSS_BURST_COOLDOWN_SEC = 300  # 5 menit setelah 3x serang / 3x ulti
_BOSS_ROD_BONUS = {
    "basic": 1.0, "carbon": 1.15, "fiberglass": 1.3, "neon": 1.5,
    "pro": 1.75, "mythic": 2.0, "celestial": 2.3, "quantum": 2.65,
    "sovereign": 3.0, "divine_rod": 3.4, "transcendent_rod": 3.9, "primordial_rod": 4.5,
}


def _now_wib():
    from datetime import timezone, timedelta
    return now_utc().astimezone(timezone(timedelta(hours=7)))


def _hp_bar(cur: int, mx: int, width: int = 16) -> str:
    ratio = max(0.0, min(1.0, cur / max(1, mx)))
    filled = int(round(ratio * width))
    return f"`[{'█' * filled}{'░' * (width - filled)}]` **{cur:,}/{mx:,} HP** ({ratio * 100:.1f}%)"



def _get_boss_artwork_file(boss_key: str):
    """Cari PNG artwork boss di folder assets/."""
    import os
    fname = f"boss_{boss_key}.png"
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for cand in (
        os.path.join(base_dir, "assets", fname),
        os.path.join("/data/app", "assets", fname),
        os.path.join("assets", fname),
        os.path.join(base_dir, fname),
    ):
        if os.path.isfile(cand):
            return discord.File(cand, filename=fname), f"attachment://{fname}"
    return None, None


def _create_boss_payload(guild_id: int, slot_key: tuple[str, int], channel_id: int) -> dict:
    tpl = SECURE_RNG.choice(WORLD_BOSS_DEFS)
    now_ts = _time_mod.time()
    return {
        "guild_id": int(guild_id),
        "channel_id": int(channel_id),
        "slot_key": slot_key,
        "key": tpl["key"],
        "tier": tpl.get("tier", "WORLD RAID"),
        "desc": tpl.get("desc", ""),
        "name": tpl["name"],
        "emoji": tpl["emoji"],
        "emoji_name": tpl.get("emoji_name", ""),
        "max_hp": tpl["max_hp"],
        "hp": tpl["max_hp"],
        "pool": SECURE_RNG.randint(tpl["min_pool"], tpl["max_pool"]),
        "color": tpl["color"],
        "damage": {},
        "names": {},
        "atk_uses": {},
        "ult_uses": {},
        "atk_reset_at": {},
        "ult_reset_at": {},
        "atk_cd": {},
        "ult_cd": {},
        "started_at": now_ts,
        "expires_at": now_ts + _BOSS_DURATION_SEC,
        "defeated": False,
        "expired": False,
        "message_id": None,
        "lock": asyncio.Lock(),
    }


class BossRaidView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=_BOSS_DURATION_SEC + 60)
        self.channel_id = channel_id

    def build_embed(self, boss: dict, last_log: str = "") -> discord.Embed:
        dmg_map: dict[int, int] = boss["damage"]
        sorted_dmg = sorted(dmg_map.items(), key=lambda x: x[1], reverse=True)
        top_lines = []
        for idx, (uid, dmg) in enumerate(sorted_dmg[:5], 1):
            name = boss["names"].get(uid, f"User #{uid}")
            top_lines.append(f"`#{idx}` **{discord.utils.escape_markdown(name)}** — `{dmg:,}` DMG")
        lb_text = "\n".join(top_lines) if top_lines else "*Belum ada serangan — jadilah penyerang pertama!*"

        if boss["defeated"]:
            status_line = "✅ **BOSS TELAH DIKALAHKAN!** *(Event selesai — muncul lagi di jadwal berikutnya)*"
            color = ECON_COLOR_ACCENT
        elif boss.get("expired"):
            status_line = "⏰ **WAKTU HABIS (15 MENIT)!** Boss berhasil kabur — **tidak ada hadiah yang dibagikan.**"
            color = discord.Color.dark_grey()
        else:
            exp_ts = int(boss.get("expires_at", _time_mod.time()))
            status_line = f"⚔️ **SERANGAN SEDANG BERLANGSUNG!** • Berakhir <t:{exp_ts}:R>"
            color = boss["color"]

        log_block = f"\n\n📜 **Log Terakhir:**\n{last_log}" if last_log else ""
        emb = make_econ_embed(
            f"{boss['emoji']} WORLD BOSS RAID • {boss['name'].upper()}",
            (
                f"{status_line}\n"
                f"❤️ HP Boss: {_hp_bar(boss['hp'], boss['max_hp'])}\n"
                f"💰 Hadiah Pool: **{format_cash(boss['pool'])}** (+ Bonus Ikan Langka untuk MVP!)\n\n"
                f"🏆 **Top Damage Contributors:**\n{lb_text}"
                f"{log_block}"
            ),
            color=color,
        )
        emb.set_footer(text=f"Jadwal: 20:00 WIB (15 menit) • {_BOSS_MAX_ATK_PER_USER}x Serang & {_BOSS_MAX_ULT_PER_USER}x Ulti → CD 5 menit • Kalah = tanpa hadiah")
        return emb

    async def _do_attack(self, interaction: discord.Interaction, is_ult: bool):
        boss = _ACTIVE_WORLD_BOSSES.get(self.channel_id)
        if not boss:
            return await interaction.response.send_message("⛔ Event World Boss ini sudah berakhir.", ephemeral=True)

        async with boss["lock"]:
            if boss["defeated"]:
                return await interaction.response.send_message("✅ Boss ini sudah dikalahkan! Tunggu jadwal berikutnya (13:00 / 20:00 WIB).", ephemeral=True)
            if boss.get("expired") or _time_mod.time() >= boss.get("expires_at", 0):
                boss["expired"] = True
                for child in self.children:
                    child.disabled = True
                _ACTIVE_WORLD_BOSSES.pop(self.channel_id, None)
                return await interaction.response.edit_message(embed=self.build_embed(boss), view=self)

            uid = interaction.user.id
            now_ts = _time_mod.time()
            use_key = "ult_uses" if is_ult else "atk_uses"
            rst_key = "ult_reset_at" if is_ult else "atk_reset_at"
            max_uses = _BOSS_MAX_ULT_PER_USER if is_ult else _BOSS_MAX_ATK_PER_USER
            label = "Ultimate" if is_ult else "Serangan"

            reset_at = float(boss[rst_key].get(uid, 0.0))
            if reset_at > 0 and now_ts >= reset_at:
                # Reset otomatis setelah cooldown 5 menit selesai -> bisa 3x lagi!
                boss[use_key][uid] = 0
                boss[rst_key].pop(uid, None)
                reset_at = 0.0

            used = int(boss[use_key].get(uid, 0))
            if used >= max_uses:
                rem = max(1, int(reset_at - now_ts)) if reset_at > now_ts else _BOSS_BURST_COOLDOWN_SEC
                mins, secs = divmod(rem, 60)
                return await interaction.response.send_message(
                    f"⏳ Kuota **{label}** ({max_uses}×) sedang dalam Jeda Pakai! Bisa dipakai **3× lagi** dalam **{mins}m {secs}s** (<t:{int(now_ts + rem)}:R>).",
                    ephemeral=True,
                )

            now_m = _time_mod.monotonic()
            cd_key = "ult_cd" if is_ult else "atk_cd"
            cd_sec = 20.0 if is_ult else 6.0
            last_t = boss[cd_key].get(uid, 0.0)
            if now_m - last_t < cd_sec:
                rem = max(1, int(cd_sec - (now_m - last_t)))
                return await interaction.response.send_message(
                    f"⏳ Tunggu **{rem} detik** sebelum memakai {label} lagi.",
                    ephemeral=True,
                )
            boss[cd_key][uid] = now_m
            new_used = used + 1
            boss[use_key][uid] = new_used
            if new_used >= max_uses:
                boss[rst_key][uid] = now_ts + _BOSS_BURST_COOLDOWN_SEC

            with get_db() as db:
                frow = db.execute("SELECT rod_key, skill_level FROM fish_profiles WHERE user_id = ?", (str(uid),)).fetchone()
            rod_key = frow["rod_key"] if frow and frow["rod_key"] in _BOSS_ROD_BONUS else "basic"
            skill_lvl = int(frow["skill_level"]) if frow else 1
            mult = _BOSS_ROD_BONUS[rod_key] * (1.0 + min(0.8, (skill_lvl - 1) * 0.04))

            base = SECURE_RNG.randint(700, 1150) if is_ult else SECURE_RNG.randint(280, 480)
            boss_w = get_current_sea_weather()
            boss_w_mult = float(boss_w.get("boss_dmg_mult", 1.0))
            bond_bonus = False
            with get_db() as _mdb:
                _mrow = _mdb.execute("SELECT partner_id FROM marriages WHERE user_id = ?", (str(uid),)).fetchone()
                if _mrow and int(_mrow["partner_id"]) in boss["damage"]:
                    bond_bonus = True
            elixir_bonus = False
            with get_db() as _edb:
                if _is_extra_buff_active(_edb, str(uid), "boss_elixir"):
                    elixir_bonus = True
            elixir_mult = 1.20 if elixir_bonus else 1.0
            bond_mult = 1.10 if bond_bonus else 1.0
            is_crit = SECURE_RNG.random() < (0.28 if is_ult else 0.14)
            dmg = int(round(base * mult * boss_w_mult * bond_mult * elixir_mult * (1.65 if is_crit else 1.0)))

            boss["hp"] = max(0, boss["hp"] - dmg)
            boss["damage"][uid] = boss["damage"].get(uid, 0) + dmg
            boss["names"][uid] = interaction.user.display_name
            with get_db_immediate() as _bdb:
                add_season_xp(uid, 25, db=_bdb)
                record_season_boss_hit(_bdb, uid, dmg, now_utc().isoformat())
                if interaction.guild is not None:
                    crow = _bdb.execute("SELECT clan_id FROM clan_members WHERE user_id = ? AND guild_id = ?", (str(uid), str(interaction.guild.id))).fetchone()
                    if crow:
                        _bdb.execute("UPDATE clans SET total_boss_dmg = total_boss_dmg + ? WHERE id = ?", (dmg, int(crow["clan_id"])))

            crit_txt = (" 💥 **CRITICAL!**" if is_crit else "") + (f" 🩸 *(Blood Moon +{int((boss_w_mult-1)*100)}%)*" if boss_w_mult > 1.0 else "") + (" 💞 *(Bond Bonus +10%)*" if bond_bonus else "") + (" 🧪 *(Elixir +20%)*" if elixir_bonus else "")
            act_txt = "🔮 Ultimate" if is_ult else "⚔️ Serangan"
            sisa_atk = max(0, _BOSS_MAX_ATK_PER_USER - boss["atk_uses"].get(uid, 0))
            sisa_ult = max(0, _BOSS_MAX_ULT_PER_USER - boss["ult_uses"].get(uid, 0))
            cd_note = ""
            if sisa_atk == 0 and boss["atk_reset_at"].get(uid, 0) > now_ts:
                cd_note += f" • CD Serang <t:{int(boss['atk_reset_at'][uid])}:R>"
            if sisa_ult == 0 and boss["ult_reset_at"].get(uid, 0) > now_ts:
                cd_note += f" • CD Ulti <t:{int(boss['ult_reset_at'][uid])}:R>"
            last_log = (
                f"**{interaction.user.display_name}** melancarkan {act_txt} sebesar **{dmg:,} DMG**{crit_txt}\n"
                f"*(Sisa kuota: {sisa_atk}/{_BOSS_MAX_ATK_PER_USER} Serang • {sisa_ult}/{_BOSS_MAX_ULT_PER_USER} Ulti{cd_note})*"
            )

            if boss["hp"] <= 0 and not boss.get("rewarded"):
                boss["defeated"] = True
                boss["rewarded"] = True
                for child in self.children:
                    child.disabled = True
                # Tandai slot selesai -> TIDAK akan respawn sampai jadwal berikutnya!
                if boss.get("slot_key"):
                    _BOSS_SLOT_FINISHED.add((boss["guild_id"], boss["slot_key"][0], boss["slot_key"][1]))

                now_iso = now_utc().isoformat()
                gid = str(interaction.guild.id) if interaction.guild else None

                # Validasi ketat: hanya peserta dengan kontribusi damage valid (> 0)
                sorted_dmg = sorted(
                    ((p_uid, int(p_dmg)) for p_uid, p_dmg in boss["damage"].items() if int(p_dmg) > 0),
                    key=lambda x: x[1],
                    reverse=True,
                )
                total_dmg = max(1, sum(d for _, d in sorted_dmg))
                mvp_id = sorted_dmg[0][0] if sorted_dmg else None
                rare_pool = [{"key": k, **v} for k, v in FISH_SPECIES.items() if v.get("rarity") in ("rare", "epic", "mythic")]
                mvp_fish = SECURE_RNG.choice(rare_pool) if rare_pool else None

                # Pembagian adil: 20% rata untuk semua peserta + 80% proporsional damage
                n_fighters = max(1, len(sorted_dmg))
                base_pool = int(boss["pool"] * 0.20)
                dmg_pool = max(0, int(boss["pool"]) - base_pool)
                base_each = max(1000, base_pool // n_fighters)

                reward_lines = []
                with get_db_immediate() as db:
                    record_season_boss_kill(db, [p_uid for p_uid, _ in sorted_dmg], mvp_id, now_iso)
                    _lh_un, _lh_lbl, _lh_bon = try_unlock_secret_achievement(db, uid, "secret_boss_lasthit", now_iso)
                    _paid_uids: set[str] = set()
                    for p_uid, p_dmg in sorted_dmg:
                        p_uid_s = str(p_uid)
                        if p_dmg <= 0 or p_uid_s in _paid_uids:
                            continue
                        _paid_uids.add(p_uid_s)
                        pct = p_dmg / total_dmg
                        share = max(5000, base_each + int(round(dmg_pool * pct)))
                        _ensure_econ_account_tx(db, str(p_uid), now_iso)
                        db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (share, now_iso, str(p_uid)))
                        acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (str(p_uid),)).fetchone()
                        _log_econ_tx(
                            db, str(p_uid), "boss_raid", share,
                            int(acc_r["wallet"]), int(acc_r["bank"]),
                            f"World Boss {boss['name']} ({pct*100:.1f}% DMG)", guild_id=gid, timestamp=now_iso,
                        )
                        if len(reward_lines) < 10:
                            pname = boss["names"].get(p_uid, f"User #{p_uid}")
                            reward_lines.append(f"• **{discord.utils.escape_markdown(pname)}** (`{pct*100:.1f}%`): +{format_cash(share)}")
                    if len(sorted_dmg) > 10:
                        reward_lines.append(f"*...dan {len(sorted_dmg) - 10} peserta lainnya sudah menerima bagian otomatis.*")
                    if mvp_fish and mvp_id is not None:
                        db.execute(
                            """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at)
                            VALUES (?, ?, 1, ?)
                            ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + 1, updated_at = excluded.updated_at""",
                            (str(mvp_id), mvp_fish["key"], now_iso),
                        )

                mvp_name = boss["names"].get(mvp_id, f"User #{mvp_id}")
                loot_line = f"\n🎁 **MVP Bonus ({mvp_name})**: {mvp_fish['emoji']} **{mvp_fish['name']}**!" if mvp_fish else ""
                if locals().get("_lh_un"):
                    loot_line += f"\n🏅 **MEDALI RAHASIA ({interaction.user.display_name})**: `{_lh_lbl}` (+{format_cash(_lh_bon)})!"
                last_log += "\n\n🎉 **HADIAH DIBAGIKAN:**\n" + "\n".join(reward_lines) + loot_line
                _ACTIVE_WORLD_BOSSES.pop(self.channel_id, None)

            await interaction.response.edit_message(embed=self.build_embed(boss, last_log=last_log), view=self)

    @discord.ui.button(label="Serang", emoji="⚔️", style=discord.ButtonStyle.danger)
    async def attack_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._do_attack(interaction, is_ult=False)

    @discord.ui.button(label="Ultimate", emoji="🔮", style=discord.ButtonStyle.primary)
    async def ult_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._do_attack(interaction, is_ult=True)

    @discord.ui.button(label="Refresh", emoji="🔄", style=discord.ButtonStyle.secondary)
    async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        boss = _ACTIVE_WORLD_BOSSES.get(self.channel_id)
        if not boss:
            return await interaction.response.send_message("⛔ Event World Boss ini sudah selesai.", ephemeral=True)
        await interaction.response.edit_message(embed=self.build_embed(boss), view=self)


def _get_event_channel_id(guild_id: int, col: str) -> int | None:
    if col not in ("boss_channel_id", "trade_channel_id"):
        return None
    try:
        with get_db() as db:
            row = db.execute(
                f"SELECT {col} FROM guild_event_channels WHERE guild_id = ?",
                (str(guild_id),),
            ).fetchone()
            if row and row[col]:
                return int(row[col])
    except Exception:
        pass
    return None


def _set_event_channel_id(guild_id: int, col: str, channel_id: int | None):
    if col not in ("boss_channel_id", "trade_channel_id"):
        raise ValueError("Invalid event channel column")
    now_iso = now_utc().isoformat()
    val = str(int(channel_id)) if channel_id is not None else None
    with get_db_immediate() as db:
        db.execute(
            f"""INSERT INTO guild_event_channels (guild_id, {col}, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    {col} = excluded.{col},
                    updated_at = excluded.updated_at""",
            (str(guild_id), val, now_iso),
        )


def _pick_boss_channel(guild: discord.Guild):
    """Pilih channel pengumuman boss/raid/golden hour di server (prioritas boss_channel_id)."""
    cfg_id = _get_event_channel_id(guild.id, "boss_channel_id")
    if cfg_id:
        ch = guild.get_channel(cfg_id)
        if isinstance(ch, discord.TextChannel) and ch.permissions_for(guild.me).send_messages and ch.permissions_for(guild.me).embed_links:
            return ch
    for pref in ("boss", "world-boss", "event", "pengumuman", "announcement", "general", "chat"):
        for ch in guild.text_channels:
            if pref in ch.name.lower() and ch.permissions_for(guild.me).send_messages and ch.permissions_for(guild.me).embed_links:
                return ch
    for ch in guild.text_channels:
        if ch.permissions_for(guild.me).send_messages and ch.permissions_for(guild.me).embed_links:
            return ch
    return None


def _pick_trade_channel(guild: discord.Guild):
    """Pilih channel notifikasi barter/lelang jika sudah diatur admin."""
    cfg_id = _get_event_channel_id(guild.id, "trade_channel_id")
    if cfg_id:
        ch = guild.get_channel(cfg_id)
        if isinstance(ch, discord.TextChannel) and ch.permissions_for(guild.me).send_messages and ch.permissions_for(guild.me).embed_links:
            return ch
    return None


@bot.command(name="setbosschannel", aliases=["setboss", "bosschannel", "bossch"])
@commands.guild_only()
@commands.has_permissions(manage_guild=True)
async def set_boss_channel_cmd(ctx, target: str = None):
    """Atur channel notifikasi World Boss, Invasi Bajak Laut & Golden Hour."""
    if target is None:
        cid = _get_event_channel_id(ctx.guild.id, "boss_channel_id")
        ch = ctx.guild.get_channel(cid) if cid else None
        status = ch.mention if ch else "Otomatis (belum diatur)"
        return await ctx.send(embed=make_econ_embed(
            "👹 Channel Notifikasi Boss & Event",
            f"Saat ini: **{status}**\n\n"
            "• Set ke channel ini: `!setbosschannel here`\n"
            "• Set ke channel lain: `!setbosschannel #nama-channel`\n"
            "• Reset ke otomatis: `!setbosschannel off`\n"
            "*(Berlaku untuk World Boss, Invasi Bajak Laut & Golden Hour.)*",
            color=ECON_COLOR_PRIMARY,
        ))
    low = target.strip().lower()
    if low in ("off", "reset", "none", "auto", "hapus"):
        _set_event_channel_id(ctx.guild.id, "boss_channel_id", None)
        return await ctx.send("✅ Channel notifikasi **Boss / Raid / Golden Hour** direset ke mode **otomatis**.")
    if low in ("here", "sini", "ini"):
        ch = ctx.channel
    else:
        raw_id = target.strip().strip("<#>").strip()
        ch = ctx.guild.get_channel(int(raw_id)) if raw_id.isdigit() else None
    if not isinstance(ch, discord.TextChannel):
        return await send_econ_error(ctx, "Channel teks tidak ditemukan. Contoh: `!setbosschannel #boss` atau `!setbosschannel here`.")
    perms = ch.permissions_for(ctx.guild.me)
    if not (perms.send_messages and perms.embed_links):
        return await send_econ_error(ctx, f"Bot belum punya izin **Send Messages** & **Embed Links** di {ch.mention}.")
    _set_event_channel_id(ctx.guild.id, "boss_channel_id", ch.id)
    return await ctx.send(f"✅ Notifikasi **World Boss, Invasi Bajak Laut & Golden Hour** sekarang diarahkan ke {ch.mention}!")


@bot.command(name="settradechannel", aliases=["settrade", "tradechannel", "tradech", "setbarterchannel"])
@commands.guild_only()
@commands.has_permissions(manage_guild=True)
async def set_trade_channel_cmd(ctx, target: str = None):
    """Atur channel penempatan notifikasi !barter & !lelang."""
    if target is None:
        cid = _get_event_channel_id(ctx.guild.id, "trade_channel_id")
        ch = ctx.guild.get_channel(cid) if cid else None
        status = ch.mention if ch else "Sesuai channel command (belum diatur)"
        return await ctx.send(embed=make_econ_embed(
            "🤝 Channel Notifikasi Trade & Lelang",
            f"Saat ini: **{status}**\n\n"
            "• Set ke channel ini: `!settradechannel here`\n"
            "• Set ke channel lain: `!settradechannel #nama-channel`\n"
            "• Reset ke bebas: `!settradechannel off`\n"
            "*(Jika diatur, permintaan `!barter` & `!lelang` otomatis dikirim ke channel tersebut.)*",
            color=ECON_COLOR_PRIMARY,
        ))
    low = target.strip().lower()
    if low in ("off", "reset", "none", "auto", "hapus"):
        _set_event_channel_id(ctx.guild.id, "trade_channel_id", None)
        return await ctx.send("✅ Channel notifikasi **Trade & Lelang** direset (dikirim di channel tempat command dipakai).")
    if low in ("here", "sini", "ini"):
        ch = ctx.channel
    else:
        raw_id = target.strip().strip("<#>").strip()
        ch = ctx.guild.get_channel(int(raw_id)) if raw_id.isdigit() else None
    if not isinstance(ch, discord.TextChannel):
        return await send_econ_error(ctx, "Channel teks tidak ditemukan. Contoh: `!settradechannel #trade` atau `!settradechannel here`.")
    perms = ch.permissions_for(ctx.guild.me)
    if not (perms.send_messages and perms.embed_links):
        return await send_econ_error(ctx, f"Bot belum punya izin **Send Messages** & **Embed Links** di {ch.mention}.")
    _set_event_channel_id(ctx.guild.id, "trade_channel_id", ch.id)
    return await ctx.send(f"✅ Notifikasi **Trade (`!barter`) & Lelang (`!lelang`)** sekarang diarahkan ke {ch.mention}!")


@tasks.loop(seconds=30)
async def _world_boss_scheduler():
    now_wib = _now_wib()
    now_ts = _time_mod.time()
    date_str = now_wib.strftime("%Y-%m-%d")

    # 1) Tutup event boss yang sudah melewati 30 menit
    for cid, boss in list(_ACTIVE_WORLD_BOSSES.items()):
        if not boss.get("defeated") and now_ts >= boss.get("expires_at", 0):
            boss["expired"] = True
            if boss.get("slot_key"):
                _BOSS_SLOT_FINISHED.add((boss["guild_id"], boss["slot_key"][0], boss["slot_key"][1]))
            _ACTIVE_WORLD_BOSSES.pop(cid, None)
            ch = bot.get_channel(cid)
            if ch and boss.get("message_id"):
                try:
                    msg = await ch.fetch_message(int(boss["message_id"]))
                    v = BossRaidView(cid)
                    for item in v.children:
                        item.disabled = True
                    await msg.edit(embed=v.build_embed(boss), view=v)
                except Exception:
                    pass

    # Rotasi 1 event otomatis per hari (WIB): boss -> golden_hour -> pirate
    today_event = get_daily_event_slot(now_wib)

    # 1b) Cek Event Golden Hour (khusus hari giliran golden_hour, 15 menit, harga jual ikan 2x!)
    gh = get_golden_hour_info()
    if today_event == "golden_hour" and gh["active"]:
        for guild in list(bot.guilds):
            gh_key = (guild.id, gh["date_str"])
            if gh_key in _GOLDEN_HOUR_ANNOUNCED:
                continue
            try:
                if is_server_blacklisted(guild.id):
                    continue
                try:
                    from trial_access import is_guild_access_locked
                    if is_guild_access_locked(guild.id, bot):
                        continue
                except Exception:
                    pass
                ch = _pick_boss_channel(guild)
                if ch is None:
                    continue
                _GOLDEN_HOUR_ANNOUNCED.add(gh_key)
                gh_emb = make_econ_embed(
                    "✨ GOLDEN HOUR TELAH DIMULAI! (15 MENIT)",
                    (
                        "Harga jual semua ikan di `!sellfish` **NAIK 2× LIPAT**!\n"
                        f"⏱️ Berakhir: <t:{gh['end_ts']}:R>\n\n"
                        "Buruan jual hasil pancinganmu sebelum waktu habis!"
                    ),
                    color=0xFACC15,
                )
                await ch.send(content="✨ **EVENT MENDADAK: Golden Hour dimulai!** Harga jual ikan **2× lipat**!", embed=gh_emb)
            except Exception:
                continue

    # 1c) Invasi Bajak Laut (khusus hari giliran pirate, 19:00 WIB)
    if today_event == "pirate" and now_wib.hour in (19,) and now_wib.minute < 10:
        _raid_slot = (date_str, now_wib.hour)
        for guild in list(bot.guilds):
            _rk = (guild.id, _raid_slot)
            if _rk in globals().setdefault("_PIRATE_SLOT_DONE", set()):
                continue
            try:
                if is_server_blacklisted(guild.id):
                    continue
                try:
                    from trial_access import is_guild_access_locked
                    if is_guild_access_locked(guild.id, bot):
                        continue
                except Exception:
                    pass
                ch = _pick_boss_channel(guild)
                if ch is None or ch.id in _ACTIVE_PIRATE_RAIDS:
                    continue
                _PIRATE_SLOT_DONE.add(_rk)
                _pr = {"hp": _PIRATE_RAID_MAX_HP, "expires_at": now_ts + _PIRATE_RAID_DURATION, "hits": {}, "cds": {}, "damage": {}, "names": {}, "defeated": False, "expired": False}
                _ACTIVE_PIRATE_RAIDS[ch.id] = _pr
                _pv = PirateRaidView(ch.id)
                await ch.send(content="🏴‍☠️ **PERINGATAN! Invasi Bajak Laut muncul!** Bertahan dalam 10 menit!", embed=_pv.build_embed(_pr), view=_pv)
            except Exception:
                continue

    # 2) World Boss Raid (khusus hari giliran boss, 20:00 WIB, window 15 menit)
    if today_event != "boss" or now_wib.hour not in _BOSS_SCHEDULE_HOURS_WIB or now_wib.minute >= 15:
        return
    slot_key = (date_str, now_wib.hour)

    for guild in list(bot.guilds):
        try:
            if is_server_blacklisted(guild.id):
                continue
            try:
                from trial_access import is_guild_access_locked
                if is_guild_access_locked(guild.id, bot):
                    continue
            except Exception:
                pass
            full_slot = (guild.id, date_str, now_wib.hour)
            if full_slot in _BOSS_SLOT_FINISHED:
                continue
            # Cek apakah sudah ada boss aktif di guild ini untuk slot ini
            if any(b.get("guild_id") == guild.id and b.get("slot_key") == slot_key for b in _ACTIVE_WORLD_BOSSES.values()):
                continue
            ch = _pick_boss_channel(guild)
            if ch is None:
                continue
            boss = _create_boss_payload(guild.id, slot_key, ch.id)
            _ACTIVE_WORLD_BOSSES[ch.id] = boss
            view = BossRaidView(ch.id)
            emb = view.build_embed(boss)
            b_file, b_url = _get_boss_artwork_file(boss["key"])
            if b_url:
                emb.set_image(url=b_url)
            send_kw = {"content": f"🚨 **PERINGATAN! {boss['emoji']} World Boss `{boss['name']}` Telah Muncul!** (Durasi 30 menit — langsung serang!)", "embed": emb, "view": view}
            if b_file is not None:
                send_kw["file"] = b_file
            msg = await ch.send(**send_kw)
            boss["message_id"] = msg.id
        except Exception:
            continue


@_world_boss_scheduler.before_loop
async def _before_boss_scheduler():
    await bot.wait_until_ready()


@bot.listen("on_ready")
async def _start_world_boss_scheduler():
    if not _world_boss_scheduler.is_running():
        _world_boss_scheduler.start()


@bot.command(name="boss", aliases=["raid", "worldboss"], hidden=True)
@is_developer()
async def boss_command(ctx):
    """[Developer Only] Trigger manual World Boss (event normal berjalan otomatis 13:00 & 20:00 WIB)."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "World Boss Raid hanya bisa dijalankan di server.")
    cid = ctx.channel.id
    now_wib = _now_wib()
    slot_key = (now_wib.strftime("%Y-%m-%d"), now_wib.hour)
    boss = _create_boss_payload(ctx.guild.id, slot_key, cid)
    _ACTIVE_WORLD_BOSSES[cid] = boss
    view = BossRaidView(cid)
    emb = view.build_embed(boss)
    b_file, b_url = _get_boss_artwork_file(boss["key"])
    if b_url:
        emb.set_image(url=b_url)
    send_kw = {"content": f"🚨 **PERINGATAN! {boss['emoji']} World Boss `{boss['name']}` Telah Muncul!** (Durasi 30 menit — langsung serang!)", "embed": emb, "view": view}
    if b_file is not None:
        send_kw["file"] = b_file
    msg = await ctx.send(**send_kw)
    boss["message_id"] = msg.id

@bot.group(name="turnamen", aliases=["tournament"], invoke_without_command=True)
async def turnamen_group(ctx):
    """Lihat klasemen Turnamen Mancing Server atau Hall of Fame juara: !turnamen"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Turnamen hanya tersedia di dalam server.")
    gid = str(ctx.guild.id)
    now_iso = now_utc().isoformat()

    with get_db() as db:
        trow = db.execute(
            "SELECT * FROM fishing_tournaments WHERE guild_id = ? AND status = 'active' AND ends_at > ? ORDER BY id DESC LIMIT 1",
            (gid, now_iso),
        ).fetchone()
        if trow:
            scores = db.execute(
                "SELECT user_id, score, catches FROM fishing_tournament_scores WHERE tournament_id = ? ORDER BY score DESC, catches DESC LIMIT 10",
                (int(trow["id"]),),
            ).fetchall()
            ends_dt = datetime.fromisoformat(trow["ends_at"])
            rem_sec = max(1, int((ends_dt - now_utc()).total_seconds()))
            lines = []
            for idx, r in enumerate(scores, 1):
                uid = int(r["user_id"])
                m = ctx.guild.get_member(uid) or bot.get_user(uid)
                uname = discord.utils.escape_markdown(m.display_name) if m else f"User #{uid}"
                lines.append(f"`#{idx}` **{uname}** — **{int(r['score']):,} poin** ({int(r['catches'])} ikan)")
            lb = "\n".join(lines) if lines else "*Belum ada peserta yang menangkap ikan — ketik `!fish` sekarang!*"
            emb = make_econ_embed(
                "🏆 TURNAMEN MANCING SERVER • LIVE",
                (
                    f"💰 Total Hadiah: **{format_cash(int(trow['prize_pool']))}**\n"
                    f"⏳ Sisa Waktu: **{format_time(rem_sec)}**\n\n"
                    f"📊 **Klasemen Sementara:**\n{lb}\n\n"
                    f"💡 *Setiap tangkapan dari `!fish` otomatis menambah poin sesuai rarity ikan!*"
                ),
                color=ECON_COLOR_GOLD,
            )
            return await ctx.send(embed=emb)

        hof = db.execute("SELECT user_id, wins FROM user_tournament_wins ORDER BY wins DESC LIMIT 10").fetchall()

    hof_lines = []
    for idx, r in enumerate(hof, 1):
        uid = int(r["user_id"])
        m = ctx.guild.get_member(uid) or bot.get_user(uid)
        uname = discord.utils.escape_markdown(m.display_name) if m else f"User #{uid}"
        hof_lines.append(f"`#{idx}` **{uname}** — 🏆 **{int(r['wins'])}x Juara**")
    hof_txt = "\n".join(hof_lines) if hof_lines else "*Belum ada juara turnamen.*"
    emb = make_econ_embed(
        "🎣 TURNAMEN MANCING SERVER",
        (
            "Saat ini belum ada turnamen mancing yang berlangsung.\n"
            "Admin dapat memulai dengan `!turnamen start [menit] [hadiah]`.\n\n"
            f"🏅 **Hall of Fame Juara Turnamen:**\n{hof_txt}"
        ),
        color=ECON_COLOR_PRIMARY,
    )
    await ctx.send(embed=emb)


@turnamen_group.command(name="start", aliases=["mulai"])
async def turnamen_start(ctx, durasi_menit: int = 15, hadiah: int = 50000):
    """[Admin/Dev] Mulai Turnamen Mancing Server: !turnamen start [menit] [hadiah]"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Turnamen hanya bisa dimulai di dalam server.")
    is_admin = ctx.author.guild_permissions.manage_guild or str(ctx.author.id) == OWNER_USER_ID
    if not is_admin:
        return await send_econ_error(ctx, "⛔ Hanya **Admin Server** atau **Developer** yang bisa memulai turnamen.")
    if durasi_menit < 5 or durasi_menit > 180:
        return await send_econ_error(ctx, "Durasi turnamen harus antara `5` sampai `180` menit.")
    if hadiah < 5000 or hadiah > 5000000:
        return await send_econ_error(ctx, "Total Hadiah harus antara `5.000` sampai `5.000.000` AETH Cash.")

    gid = str(ctx.guild.id)
    creator_uid = str(ctx.author.id)
    now = now_utc()
    now_iso = now.isoformat()
    ends_iso = (now + timedelta(minutes=durasi_menit)).isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            existing = db.execute(
                "SELECT id FROM fishing_tournaments WHERE guild_id = ? AND status = 'active' AND ends_at > ?",
                (gid, now_iso),
            ).fetchone()
            if existing:
                return await send_econ_error(ctx, "Masih ada turnamen mancing yang sedang aktif di server ini! Ketik `!turnamen` untuk cek klasemen.")
            _ensure_econ_account_tx(db, creator_uid, now_iso)
            cur = db.execute(
                "UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ? AND wallet >= ?",
                (hadiah, now_iso, creator_uid, hadiah),
            )
            if cur.rowcount == 0:
                acc_cur = db.execute("SELECT wallet FROM economy_accounts WHERE user_id = ?", (creator_uid,)).fetchone()
                cur_w = int(acc_cur["wallet"]) if acc_cur else 0
                return await send_econ_error(
                    ctx,
                    f"Saldo Wallet tidak cukup untuk escrow Total Hadiah! Butuh **{format_cash(hadiah)}** (Wallet: **{format_cash(cur_w)}**).",
                )
            acc_after = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (creator_uid,)).fetchone()
            t_cur = db.execute(
                """INSERT INTO fishing_tournaments (guild_id, channel_id, message_id, prize_pool, ends_at, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?)""",
                (gid, str(ctx.channel.id), f"escrow:{creator_uid}", hadiah, ends_iso, now_iso),
            )
            tid = int(t_cur.lastrowid)
            _log_econ_tx(
                db, creator_uid, "fishing_tournament_escrow", -hadiah,
                int(acc_after["wallet"]), int(acc_after["bank"]),
                f"Escrow Total Hadiah Turnamen Mancing #{tid}",
                guild_id=gid, timestamp=now_iso,
            )

    emb = make_econ_embed(
        "🚨 TURNAMEN MANCING SERVER DIMULAI!",
        (
            f"🎣 Adu cepat & rarity tangkapan ikan selama **{durasi_menit} menit**!\n"
            f"💰 Total Hadiah (Escrow): **{format_cash(hadiah)}** (Juara 1: 60%, Juara 2: 25%, Juara 3: 15%)\n\n"
            "📌 **Poin Rarity:**\n"
            "Common `10` • Uncommon `25` • Rare `60` • Epic `140` • Mythic `350` • Legendary `750`\n\n"
            "Ketik `!fish` atau `/fish cast` sekarang untuk mengumpulkan poin!"
        ),
        color=ECON_COLOR_GOLD,
    )
    await ctx.send(embed=emb)


@turnamen_group.command(name="cancel", aliases=["batal", "stop"])
async def turnamen_cancel(ctx):
    """[Admin/Dev] Batalkan turnamen aktif & kembalikan escrow hadiah ke pembuatnya."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Command ini hanya bisa dipakai di dalam server.")
    is_admin = ctx.author.guild_permissions.manage_guild or str(ctx.author.id) == OWNER_USER_ID
    if not is_admin:
        return await send_econ_error(ctx, "⛔ Hanya **Admin Server** atau **Developer** yang bisa membatalkan turnamen.")
    gid = str(ctx.guild.id)
    now_iso = now_utc().isoformat()
    refunded_info = None
    with get_db_immediate() as db:
        t = db.execute(
            "SELECT * FROM fishing_tournaments WHERE guild_id = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
            (gid,),
        ).fetchone()
        if not t:
            return await send_econ_error(ctx, "Tidak ada turnamen mancing yang sedang aktif di server ini.")
        tid = int(t["id"])
        pool = int(t["prize_pool"])
        upd = db.execute(
            "UPDATE fishing_tournaments SET status = 'cancelled', winner_id = '' WHERE id = ? AND status = 'active'",
            (tid,),
        )
        if upd.rowcount != 1:
            return await send_econ_error(ctx, "Turnamen sudah selesai atau dibatalkan sebelumnya.")
        msg_id = str(t["message_id"] or "")
        if msg_id.startswith("escrow:"):
            esc_uid = msg_id.split(":", 1)[1].strip()
            if esc_uid.isdigit():
                _ensure_econ_account_tx(db, esc_uid, now_iso)
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (pool, now_iso, esc_uid))
                acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (esc_uid,)).fetchone()
                _log_econ_tx(
                    db, esc_uid, "fishing_tournament_refund", pool,
                    int(acc_r["wallet"]), int(acc_r["bank"]),
                    f"Refund Escrow Turnamen Mancing #{tid} (Dibatalkan)",
                    guild_id=gid, timestamp=now_iso,
                )
                refunded_info = (int(esc_uid), pool)
    if refunded_info:
        msg = f"Turnamen dibatalkan. Escrow **{format_cash(refunded_info[1])}** dikembalikan ke <@{refunded_info[0]}>."
    else:
        msg = "Turnamen lama (non-escrow) berhasil dibatalkan."
    await ctx.send(embed=make_econ_embed("🛑 TURNAMEN DIBATALKAN", msg, color=ECON_COLOR_DARK))


@tasks.loop(seconds=20)
async def process_fishing_tournaments():
    now_iso = now_utc().isoformat()
    try:
        with get_db() as db:
            has_due = db.execute(
                "SELECT 1 FROM fishing_tournaments WHERE status = 'active' AND ends_at <= ? LIMIT 1",
                (now_iso,),
            ).fetchone()
    except sqlite3.OperationalError as err:
        logger.warning("process_fishing_tournaments read check skipped (SQLite): %s", err)
        return
    if not has_due:
        return

    settled = []
    try:
        with get_db_immediate() as db:
            due = db.execute(
                "SELECT * FROM fishing_tournaments WHERE status = 'active' AND ends_at <= ?",
                (now_iso,),
            ).fetchall()
            if not due:
                return

            for t in due:
                tid = int(t["id"])
                pool = int(t["prize_pool"])
                scores = db.execute(
                    "SELECT user_id, score, catches FROM fishing_tournament_scores WHERE tournament_id = ? ORDER BY score DESC, catches DESC LIMIT 3",
                    (tid,),
                ).fetchall()
                winner_uid = str(scores[0]["user_id"]) if scores else ""
                # Kunci status secara atomik terlebih dahulu agar tidak pernah terjadi pembayaran ganda
                claim = db.execute(
                    "UPDATE fishing_tournaments SET status = 'finished', winner_id = ? WHERE id = ? AND status = 'active'",
                    (winner_uid, tid),
                )
                if claim.rowcount != 1:
                    continue

                if not scores:
                    msg_id = str(t["message_id"] or "")
                    if msg_id.startswith("escrow:"):
                        esc_uid = msg_id.split(":", 1)[1].strip()
                        if esc_uid.isdigit():
                            _ensure_econ_account_tx(db, esc_uid, now_iso)
                            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (pool, now_iso, esc_uid))
                            acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (esc_uid,)).fetchone()
                            _log_econ_tx(
                                db, esc_uid, "fishing_tournament_refund", pool,
                                int(acc_r["wallet"]), int(acc_r["bank"]),
                                f"Refund Escrow Turnamen Mancing #{tid} (Tanpa Peserta)",
                                guild_id=t["guild_id"], timestamp=now_iso,
                            )
                    settled.append((t["channel_id"], pool, []))
                    continue

                splits = [0.60, 0.25, 0.15] if len(scores) >= 3 else ([0.70, 0.30] if len(scores) == 2 else [1.0])
                winners_info = []
                allocated = 0

                for idx, r in enumerate(scores):
                    uid = str(r["user_id"])
                    reward = (pool - allocated) if idx == len(scores) - 1 else (pool * int(round(splits[idx] * 100))) // 100
                    allocated += reward
                    _ensure_econ_account_tx(db, uid, now_iso)
                    db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (reward, now_iso, uid))
                    acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                    _log_econ_tx(
                        db, uid, "fishing_tournament", reward,
                        int(acc_r["wallet"]), int(acc_r["bank"]),
                        f"Juara #{idx + 1} Turnamen Mancing #{tid}",
                        guild_id=t["guild_id"], timestamp=now_iso,
                    )
                    if idx == 0:
                        db.execute(
                            """INSERT INTO user_tournament_wins (user_id, wins) VALUES (?, 1)
                            ON CONFLICT(user_id) DO UPDATE SET wins = wins + 1""",
                            (uid,),
                        )
                winners_info.append((idx + 1, int(uid), int(r["score"]), int(r["catches"]), reward))

            settled.append((t["channel_id"], pool, winners_info))
    except sqlite3.OperationalError as err:
        logger.warning("process_fishing_tournaments write skipped (SQLite): %s", err)
        return

    for ch_id, pool, winners_info in settled:
        try:
            ch = bot.get_channel(int(ch_id))
            if ch is None:
                continue
            if not winners_info:
                emb = make_econ_embed(
                    "🏁 TURNAMEN MANCING SELESAI",
                    "Turnamen berakhir tanpa ada peserta yang menangkap ikan.",
                    color=ECON_COLOR_DARK,
                )
            else:
                lines = [
                    f"`#{rank}` <@{uid}> — **{score:,} poin** ({catches} ikan) • **+{format_cash(rew)}**"
                    for rank, uid, score, catches, rew in winners_info
                ]
                emb = make_econ_embed(
                    "🏆 HASIL AKHIR TURNAMEN MANCING!",
                    "Selamat kepada para pemenang Turnamen Mancing Server!\n\n" + "\n".join(lines),
                    color=ECON_COLOR_GOLD,
                )
            await ch.send(embed=emb)
        except Exception:
            pass



# =========================================
# CLAN SYSTEM, SEASON PASS & SERVER RECORDS
# =========================================

CLAN_CREATE_COST = 15000
CLAN_MAX_MEMBERS = 15


@bot.group(name="clan", aliases=["klan", "guild"], invoke_without_command=True)
async def clan_group(ctx):
    """Lihat info Clan kamu atau daftar command Clan: !clan"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Fitur Clan hanya tersedia di dalam server.")
    gid = str(ctx.guild.id)
    uid = str(ctx.author.id)

    with get_db() as db:
        cm = db.execute("SELECT clan_id, role FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid)).fetchone()
        if not cm:
            emb = make_econ_embed(
                "🛡️ SISTEM CLAN SERVER",
                (
                    "Kamu belum tergabung dalam Clan di server ini.\n\n"
                    f"• `!clan create <TAG> <Nama>` — Buat Clan baru (biaya **{format_cash(CLAN_CREATE_COST)}**, TAG 2–5 huruf)\n"
                    "• `!clan join <TAG>` — Gabung Clan yang sudah ada\n"
                    "• `!clan top` — Lihat peringkat Clan terkuat di server"
                ),
                color=ECON_COLOR_PRIMARY,
            )
            return await ctx.send(embed=emb)

        clan = db.execute("SELECT * FROM clans WHERE id = ?", (int(cm["clan_id"]),)).fetchone()
        members = db.execute("SELECT user_id, role FROM clan_members WHERE clan_id = ? ORDER BY role DESC", (int(cm["clan_id"]),)).fetchall()

    mem_lines = []
    for r in members[:15]:
        m = ctx.guild.get_member(int(r["user_id"])) or bot.get_user(int(r["user_id"]))
        mname = discord.utils.escape_markdown(m.display_name) if m else f"User #{r['user_id']}"
        crown = "👑 " if r["role"] == "leader" else "• "
        mem_lines.append(f"{crown}**{mname}**")

    emb = make_econ_embed(
        f"🛡️ CLAN [{clan['tag']}] {clan['name']}",
        (
            f"👑 Leader: <@{clan['owner_id']}>\n"
            f"🏦 Brankas Clan: **{format_cash(int(clan['bank_balance']))}**\n"
            f"⚔️ Total World Boss Damage: **{int(clan['total_boss_dmg']):,}**\n"
            f"👥 Anggota (**{len(members)}/{CLAN_MAX_MEMBERS}**):\n" + "\n".join(mem_lines)
        ),
        color=ECON_COLOR_GOLD,
    )
    emb.set_footer(text="Gunakan !clan deposit <jumlah> untuk patungan Brankas Clan")
    await ctx.send(embed=emb)


@clan_group.command(name="create", aliases=["buat"])
async def clan_create(ctx, tag: str = None, *, nama: str = None):
    """Buat Clan baru: !clan create <TAG> <Nama Clan>"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Fitur Clan hanya tersedia di dalam server.")
    if not tag or not nama:
        return await send_econ_error(ctx, "Format: `!clan create <TAG> <Nama Clan>`\nContoh: `!clan create AETH Aether Vanguard`")

    clean_tag = "".join(ch for ch in tag.upper() if ch.isalnum())
    clean_name = " ".join(nama.split()).strip()[:28]
    if len(clean_tag) < 2 or len(clean_tag) > 5:
        return await send_econ_error(ctx, "TAG Clan harus 2–5 huruf/angka.")
    if len(clean_name) < 3:
        return await send_econ_error(ctx, "Nama Clan minimal 3 karakter.")

    gid = str(ctx.guild.id)
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            if db.execute("SELECT 1 FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid)).fetchone():
                return await send_econ_error(ctx, "Kamu sudah tergabung di sebuah Clan! Keluar dulu dengan `!clan leave`.")
            if db.execute("SELECT 1 FROM clans WHERE guild_id = ? AND (UPPER(tag) = ? OR LOWER(name) = ?)", (gid, clean_tag, clean_name.lower())).fetchone():
                return await send_econ_error(ctx, "TAG atau Nama Clan tersebut sudah dipakai di server ini.")

            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            if int(acc["wallet"]) < CLAN_CREATE_COST:
                return await send_econ_error(ctx, f"Saldo Wallet tidak cukup! Biaya buat Clan adalah **{format_cash(CLAN_CREATE_COST)}**.")

            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (CLAN_CREATE_COST, now_iso, uid))
            cur = db.execute(
                "INSERT INTO clans (guild_id, name, tag, owner_id, bank_balance, total_boss_dmg, created_at) VALUES (?, ?, ?, ?, 0, 0, ?)",
                (gid, clean_name, clean_tag, uid, now_iso),
            )
            cid = int(cur.lastrowid)
            db.execute(
                "INSERT INTO clan_members (user_id, guild_id, clan_id, role, joined_at) VALUES (?, ?, ?, 'leader', ?)",
                (uid, gid, cid, now_iso),
            )
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(db, uid, "clan_create", -CLAN_CREATE_COST, int(new_acc["wallet"]), int(new_acc["bank"]), f"Buat Clan [{clean_tag}]", guild_id=gid, timestamp=now_iso)

    await ctx.send(embed=make_econ_embed("🛡️ CLAN BERHASIL DIBUAT!", f"**[{clean_tag}] {clean_name}** kini resmi berdiri! Temanmu bisa gabung dengan `!clan join {clean_tag}`.", color=ECON_COLOR_ACCENT))


@clan_group.command(name="join", aliases=["gabung"])
async def clan_join(ctx, tag: str = None):
    """Gabung Clan: !clan join <TAG>"""
    if ctx.guild is None or not tag:
        return await send_econ_error(ctx, "Format: `!clan join <TAG>`")
    clean_tag = tag.strip().upper()
    gid = str(ctx.guild.id)
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()

    with get_db_immediate() as db:
        if db.execute("SELECT 1 FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid)).fetchone():
            return await send_econ_error(ctx, "Kamu sudah berada di sebuah Clan. Gunakan `!clan leave` dulu.")
        clan = db.execute("SELECT * FROM clans WHERE guild_id = ? AND UPPER(tag) = ?", (gid, clean_tag)).fetchone()
        if not clan:
            return await send_econ_error(ctx, f"Clan dengan TAG `{clean_tag}` tidak ditemukan di server ini.")
        cnt = int(db.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (int(clan["id"]),)).fetchone()[0] or 0)
        if cnt >= CLAN_MAX_MEMBERS:
            return await send_econ_error(ctx, f"Clan **[{clan['tag']}]** sudah penuh (`{cnt}/{CLAN_MAX_MEMBERS}`).")
        db.execute("INSERT INTO clan_members (user_id, guild_id, clan_id, role, joined_at) VALUES (?, ?, ?, 'member', ?)", (uid, gid, int(clan["id"]), now_iso))

    await ctx.send(embed=make_econ_embed("🛡️ BERGABUNG KE CLAN!", f"**{ctx.author.display_name}** resmi bergabung ke **[{clan['tag']}] {clan['name']}**!", color=ECON_COLOR_ACCENT))


@clan_group.command(name="leave", aliases=["keluar"])
async def clan_leave(ctx):
    """Keluar dari Clan saat ini: !clan leave"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Hanya bisa digunakan di server.")
    gid = str(ctx.guild.id)
    uid = str(ctx.author.id)

    with get_db_immediate() as db:
        cm = db.execute("SELECT clan_id, role FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid)).fetchone()
        if not cm:
            return await send_econ_error(ctx, "Kamu belum tergabung di Clan mana pun.")
        cid = int(cm["clan_id"])
        db.execute("DELETE FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid))
        rem = db.execute("SELECT user_id FROM clan_members WHERE clan_id = ? ORDER BY joined_at ASC LIMIT 1", (cid,)).fetchone()
        if not rem:
            db.execute("DELETE FROM clans WHERE id = ?", (cid,))
            msg = "Kamu keluar dan Clan dibubarkan karena tidak ada anggota tersisa."
        elif cm["role"] == "leader":
            db.execute("UPDATE clan_members SET role = 'leader' WHERE user_id = ?", (rem["user_id"],))
            db.execute("UPDATE clans SET owner_id = ? WHERE id = ?", (rem["user_id"], cid))
            msg = f"Kamu keluar dari Clan. Kepemimpinan diserahkan ke <@{rem['user_id']}>."
        else:
            msg = "Kamu berhasil keluar dari Clan."

    await ctx.send(embed=make_econ_embed("🚪 KELUAR CLAN", msg, color=ECON_COLOR_DARK))


@clan_group.command(name="deposit", aliases=["dep", "setor"])
async def clan_deposit(ctx, jumlah: int = None):
    """Setor AETH Cash ke Brankas Clan: !clan deposit <jumlah>"""
    if ctx.guild is None or jumlah is None or jumlah <= 0:
        return await send_econ_error(ctx, "Format: `!clan deposit <jumlah>`")
    if jumlah > 80000:
        return await send_econ_error(ctx, "Maksimal setor Brankas Clan per transaksi adalah **80.000 AETH**.")

    gid = str(ctx.guild.id)
    uid = str(ctx.author.id)
    now_iso = now_utc().isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            cm = db.execute("SELECT clan_id FROM clan_members WHERE user_id = ? AND guild_id = ?", (uid, gid)).fetchone()
            if not cm:
                return await send_econ_error(ctx, "Kamu belum bergabung ke Clan mana pun.")
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            if int(acc["wallet"]) < jumlah:
                return await send_econ_error(ctx, f"Saldo Wallet tidak cukup (Wallet: **{format_cash(int(acc['wallet']))}**).")
            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (jumlah, now_iso, uid))
            db.execute("UPDATE clans SET bank_balance = bank_balance + ? WHERE id = ?", (jumlah, int(cm["clan_id"])))
            c_row = db.execute("SELECT tag, name, bank_balance FROM clans WHERE id = ?", (int(cm["clan_id"]),)).fetchone()
            new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(db, uid, "clan_deposit", -jumlah, int(new_acc["wallet"]), int(new_acc["bank"]), f"Setor Brankas [{c_row['tag']}]", guild_id=gid, timestamp=now_iso)

    await ctx.send(embed=make_econ_embed("🏦 SETOR BRANKAS CLAN", f"**{ctx.author.display_name}** menyetor **{format_cash(jumlah)}** ke **[{c_row['tag']}] {c_row['name']}**.\nTotal Brankas: **{format_cash(int(c_row['bank_balance']))}**", color=ECON_COLOR_ACCENT))


@clan_group.command(name="top", aliases=["lb", "leaderboard"])
async def clan_top(ctx):
    """Lihat peringkat Clan terkuat di server: !clan top"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Hanya bisa digunakan di server.")
    with get_db() as db:
        rows = db.execute(
            "SELECT tag, name, bank_balance, total_boss_dmg FROM clans WHERE guild_id = ? ORDER BY (bank_balance + total_boss_dmg) DESC LIMIT 10",
            (str(ctx.guild.id),),
        ).fetchall()
    if not rows:
        return await ctx.send(embed=make_econ_embed("🏆 TOP CLAN SERVER", "Belum ada Clan yang terbentuk di server ini.", color=ECON_COLOR_PRIMARY))
    lines = [
        f"`#{idx}` **[{r['tag']}] {discord.utils.escape_markdown(r['name'])}** — 🏦 {format_cash(int(r['bank_balance']))} • ⚔️ {int(r['total_boss_dmg']):,} DMG"
        for idx, r in enumerate(rows, 1)
    ]
    await ctx.send(embed=make_econ_embed("🏆 LEADERBOARD CLAN SERVER", "\n".join(lines), color=ECON_COLOR_GOLD))


@bot.group(name="pass", aliases=["seasonpass", "battlepass"], invoke_without_command=True)
async def pass_group(ctx):
    """Lihat progres & hadiah Season Pass Bulanan: !pass"""
    uid = str(ctx.author.id)
    skey = get_current_season_key()
    with get_db() as db:
        row = db.execute("SELECT xp, claimed_tier FROM season_pass_progress WHERE user_id = ? AND season_key = ?", (uid, skey)).fetchone()
    xp = int(row["xp"]) if row else 0
    claimed = int(row["claimed_tier"]) if row else 0
    cur_tier = min(20, xp // SEASON_XP_PER_TIER)
    rem_xp = xp % SEASON_XP_PER_TIER

    unclaimed = [t for t in SEASON_PASS_TIERS if claimed < t["tier"] <= cur_tier]
    next_tiers = [t for t in SEASON_PASS_TIERS if t["tier"] > cur_tier][:5]
    next_txt = "\n".join(f"• **Tier {t['tier']}** (`{t['tier'] * SEASON_XP_PER_TIER} XP`): {t['label']}" for t in next_tiers) or "🎉 Semua 20 Tier Season ini sudah terbuka!"

    emb = make_econ_embed(
        f"🎫 SEASON PASS • EDISI {skey}",
        (
            f"⭐ Tier Saat Ini: **{cur_tier}/20** (`{xp}` Total XP • `{rem_xp}/{SEASON_XP_PER_TIER} XP` ke tier berikut)\n"
            f"🎁 Hadiah Belum Diklaim: **{len(unclaimed)} Tier**\n\n"
            f"📋 **Hadiah Tier Berikutnya:**\n{next_txt}\n\n"
            "💡 *Dapat Season XP dari `!fish`, `!boss`, `!rep`, `!work`, & `!daily`! Ketik `!pass claim` untuk klaim.*"
        ),
        color=ECON_COLOR_GOLD,
    )
    await ctx.send(embed=emb)


@pass_group.command(name="claim", aliases=["klaim"])
async def pass_claim(ctx):
    """Klaim hadiah Season Pass yang sudah terbuka: !pass claim"""
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None
    skey = get_current_season_key()
    now_iso = now_utc().isoformat()

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            row = db.execute("SELECT xp, claimed_tier FROM season_pass_progress WHERE user_id = ? AND season_key = ?", (uid, skey)).fetchone()
            xp = int(row["xp"]) if row else 0
            claimed = int(row["claimed_tier"]) if row else 0
            cur_tier = min(20, xp // SEASON_XP_PER_TIER)
            to_claim = [t for t in SEASON_PASS_TIERS if claimed < t["tier"] <= cur_tier]
            if not to_claim:
                return await send_econ_error(ctx, f"Belum ada tier baru untuk diklaim (Tier saat ini: **{cur_tier}/20**, sudah diklaim: **{claimed}**).")

            total_cash = 0
            extra_items = []
            for t in to_claim:
                if t["type"] == "cash":
                    total_cash += int(t["amount"])
                elif t["type"] in ("bait_neon", "bait_mythic"):
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            bait_uses = CASE
                                WHEN fish_shop_buffs.bait_key = excluded.bait_key THEN COALESCE(fish_shop_buffs.bait_uses, 0) + excluded.bait_uses
                                ELSE excluded.bait_uses
                            END,
                            bait_key = excluded.bait_key,
                            updated_at = excluded.updated_at""",
                        (uid, t["type"], int(t["amount"]), now_iso),
                    )
                    extra_items.append(t["label"])
                elif t["type"] == "xp_boost":
                    exp_iso = (now_utc() + timedelta(hours=int(t["amount"]))).isoformat()
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, xp_boost_until, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            xp_boost_until = excluded.xp_boost_until,
                            updated_at = excluded.updated_at""",
                        (uid, exp_iso, now_iso),
                    )
                    extra_items.append(t["label"])

            if total_cash > 0:
                _ensure_econ_account_tx(db, uid, now_iso)
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (total_cash, now_iso, uid))
                acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(db, uid, "season_pass", total_cash, int(acc_r["wallet"]), int(acc_r["bank"]), f"Season Pass Tier {claimed + 1}-{cur_tier}", guild_id=gid, timestamp=now_iso)

            db.execute("UPDATE season_pass_progress SET claimed_tier = ?, updated_at = ? WHERE user_id = ? AND season_key = ?", (cur_tier, now_iso, uid, skey))

    lines = [f"• Cash: **+{format_cash(total_cash)}**"] if total_cash > 0 else []
    lines.extend(f"• {lbl}" for lbl in extra_items)
    await ctx.send(embed=make_econ_embed(f"🎁 KLAIM SEASON PASS TIER {cur_tier}!", "\n".join(lines), color=ECON_COLOR_ACCENT))


@bot.command(name="records", aliases=["rekor", "halloffame"])
async def records_command(ctx):
    """Lihat Papan Rekor Tertinggi di Server: !records"""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Papan rekor hanya tersedia di dalam server.")
    gid = str(ctx.guild.id)

    with get_db() as db:
        top_rich = db.execute("SELECT user_id, (wallet + bank) AS tot FROM economy_accounts ORDER BY tot DESC LIMIT 1").fetchone()
        top_rep = db.execute("SELECT target_user_id, COUNT(*) AS cnt FROM user_reputations GROUP BY target_user_id ORDER BY cnt DESC LIMIT 1").fetchone()
        top_tourn = db.execute("SELECT user_id, wins FROM user_tournament_wins ORDER BY wins DESC LIMIT 1").fetchone()
        top_mus = db.execute("SELECT target_user_id, COUNT(*) AS cnt FROM user_museum_likes GROUP BY target_user_id ORDER BY cnt DESC LIMIT 1").fetchone()
        top_stk = db.execute("SELECT user1_id, user2_id, best_streak FROM pair_streaks WHERE guild_id = ? ORDER BY best_streak DESC LIMIT 1", (gid,)).fetchone()
        top_clan = db.execute("SELECT tag, name, (bank_balance + total_boss_dmg) AS score FROM clans WHERE guild_id = ? ORDER BY score DESC LIMIT 1", (gid,)).fetchone()

    def _fmt(uid_str):
        if not uid_str:
            return "-"
        m = ctx.guild.get_member(int(uid_str)) or bot.get_user(int(uid_str))
        return discord.utils.escape_markdown(m.display_name) if m else f"User #{uid_str}"

    lines = [
        f"💎 **Sultan Terkaya:** {_fmt(top_rich['user_id']) if top_rich else '-'} ({format_cash(int(top_rich['tot'])) if top_rich else '0'})",
        f"⭐ **Reputasi Tertinggi:** {_fmt(top_rep['target_user_id']) if top_rep else '-'} (`+{int(top_rep['cnt'])}` rep)" if top_rep else "⭐ **Reputasi Tertinggi:** Belum ada",
        f"🏆 **Raja Turnamen Mancing:** {_fmt(top_tourn['user_id']) if top_tourn else '-'} (`{int(top_tourn['wins'])}x` juara)" if top_tourn else "🏆 **Raja Turnamen Mancing:** Belum ada",
        f"🏛️ **Museum Terfavorit:** {_fmt(top_mus['target_user_id']) if top_mus else '-'} (`{int(top_mus['cnt'])}` likes)" if top_mus else "🏛️ **Museum Terfavorit:** Belum ada",
        f"🔥 **Rekor Streak:** {_fmt(top_stk['user1_id'])} & {_fmt(top_stk['user2_id'])} (`{int(top_stk['best_streak'])} hari`)" if top_stk else "🔥 **Rekor Streak:** Belum ada",
        f"🛡️ **Clan Terkuat:** **[{top_clan['tag']}] {discord.utils.escape_markdown(top_clan['name'])}**" if top_clan else "🛡️ **Clan Terkuat:** Belum ada",
    ]
    emb = make_econ_embed(f"🏅 PAPAN REKOR SERVER • {ctx.guild.name}", "\n".join(lines), color=ECON_COLOR_GOLD)
    await ctx.send(embed=emb)


@stock_group.command(name="limit", aliases=["autosell"])
async def stock_limit_set(ctx, kode: str = None, target_harga: int = None, jumlah: str = "all"):
    """Pasang target jual otomatis: !stock limit <KODE> <target_harga> [jumlah|all]"""
    if not kode or target_harga is None:
        return await send_econ_error(ctx, "Format: `!stock limit <KODE> <target_harga> [jumlah|all]`")
    sym = kode.strip().upper()
    if sym not in STOCK_DEFS:
        return await send_econ_error(ctx, f"Kode saham tidak ditemukan. Pilihan: {', '.join(f'`{k}`' for k in STOCK_DEFS)}")
    if target_harga <= 0:
        return await send_econ_error(ctx, "Target harga harus lebih dari 0.")
    uid = str(ctx.author.id)
    gid = str(ctx.guild.id) if ctx.guild else None
    with get_db_immediate() as db:
        port = db.execute("SELECT shares FROM stock_portfolios WHERE user_id = ? AND symbol = ?", (uid, sym)).fetchone()
        held = int(port["shares"]) if port else 0
        if held <= 0:
            return await send_econ_error(ctx, f"Kamu tidak memiliki saham **{sym}**.")
        raw_q = str(jumlah).strip().casefold()
        qty = held if raw_q in ("all", "semua", "max") else (int(raw_q) if raw_q.isdigit() else 0)
        if qty <= 0 or qty > held:
            return await send_econ_error(ctx, f"Jumlah tidak valid. Kamu memiliki **{held} lembar {sym}**.")
        db.execute(
            "INSERT INTO stock_limit_orders (user_id, guild_id, symbol, target_price, shares, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (uid, gid, sym, int(target_harga), qty, now_utc().isoformat()),
        )
    await ctx.send(embed=make_econ_embed("📌 TARGET JUAL OTOMATIS DIPASANG", f"Bot akan otomatis menjual **{qty} lembar {sym}** saat harga menyentuh **{format_cash(int(target_harga))}**.\nLihat order: `!stock limits` • Batal: `!stock cancel <id>`", ECON_COLOR_PRIMARY))


@stock_group.command(name="limits", aliases=["orders"])
async def stock_limit_list(ctx):
    """Lihat daftar order Target Jual Otomatis milikmu."""
    uid = str(ctx.author.id)
    with get_db() as db:
        rows = db.execute("SELECT id, symbol, target_price, shares FROM stock_limit_orders WHERE user_id = ? ORDER BY id DESC", (uid,)).fetchall()
    if not rows:
        return await ctx.send(embed=make_econ_embed("📌 ORDER LIMIT KOSONG", "Belum ada order Target Jual Otomatis aktif.\nPasang dengan `!stock limit <KODE> <target_harga> [jumlah|all]`.", ECON_COLOR_DARK))
    lines = [f"`#{r['id']}` • **{r['symbol']}** — `{r['shares']}` lembar @ **{format_cash(int(r['target_price']))}**" for r in rows]
    await ctx.send(embed=make_econ_embed("📌 DAFTAR TARGET JUAL OTOMATIS", "\n".join(lines), ECON_COLOR_PRIMARY))


@stock_group.command(name="cancel")
async def stock_limit_cancel(ctx, order_id: int):
    """Batalkan order Target Jual Otomatis berdasarkan ID."""
    uid = str(ctx.author.id)
    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM stock_limit_orders WHERE id = ? AND user_id = ?", (int(order_id), uid))
    if cur.rowcount <= 0:
        return await send_econ_error(ctx, f"Order `#{order_id}` tidak ditemukan atau bukan milikmu.")
    await ctx.send(embed=make_econ_embed("✖️ ORDER LIMIT DIBATALKAN", f"Order `#{order_id}` berhasil dihapus.", ECON_COLOR_DARK))


# =========================================
# FISHING CODEX, CUACA LAUT & SEASON LB
# =========================================

def _make_progress_bar(pct: float, width: int = 12) -> str:
    filled = max(0, min(width, int(round((pct / 100.0) * width))))
    return "█" * filled + "░" * (width - filled)


@bot.command(name="codex", aliases=["dex", "fishdex", "koleksiikan"])
async def fish_codex_command(ctx, member: discord.Member = None):
    """Lihat koleksi permanen Fishing Codex (X/58 spesies) dan bonus harga jual."""
    target = member or ctx.author
    stats = get_fish_codex_stats(target.id)
    caught = stats["caught_keys"]
    pct = stats["pct"]
    bar = _make_progress_bar(pct, 14)

    tier_order = [
        ("common", "⚪ Common"),
        ("uncommon", "🟢 Uncommon"),
        ("rare", "🔵 Rare"),
        ("epic", "🟣 Epic"),
        ("mythic", "🟡 Mythic"),
        ("legendary", "🟠 Legendary"),
        ("divine", "✨ Divine"),
        ("transcendent", "🌌 Transcendent"),
        ("primordial", "🔥 Primordial"),
        ("secret", "❓ Secret"),
        ("trash", "🗑️ Trash"),
    ]
    tier_lines = []
    for rk, label in tier_order:
        sp_keys = [k for k, v in FISH_SPECIES.items() if v.get("rarity") == rk]
        if not sp_keys:
            continue
        got = sum(1 for k in sp_keys if k in caught)
        mark = " ✅" if got == len(sp_keys) else ""
        tier_lines.append(f"{label}: **`{got}/{len(sp_keys)}`**{mark}")

    bonus_line = (
        f"🏅 Gelar Aktif: **`{stats['title']}`** • Bonus Jual Ikan: **+{stats['bonus_pct']}%**"
        if stats["title"]
        else "🏅 Gelar Aktif: *(Belum terbuka — capai **25%** untuk +5% bonus jual)*"
    )
    next_line = (
        f"\n🎯 Milestone Berikutnya: **{stats['next_milestone'][0]}%** → +{stats['next_milestone'][1]}% Bonus Jual (`{stats['next_milestone'][2]}`)"
        if stats["next_milestone"]
        else "\n👑 **CODEX LENGKAP 100%!** Kamu telah menaklukkan seluruh samudra!"
    )

    embed = make_econ_embed(
        f"📖 FISHING CODEX • {target.display_name}",
        (
            f"`[{bar}]` **{stats['count']}/{stats['total']}** spesies (**{pct:.1f}%**)\n"
            f"{bonus_line}{next_line}\n\n"
            + "\n".join(tier_lines)
        ),
        color=ECON_COLOR_PRIMARY,
    )
    embed.set_footer(text="Setiap ikan baru yang kamu pancing otomatis tercatat permanen di Codex!")
    class _CodexQuickView(discord.ui.View):
        def __init__(self, owner_id: int):
            super().__init__(timeout=90)
            self.owner_id = owner_id
        @discord.ui.button(label="Mancing", emoji="🎣", style=discord.ButtonStyle.primary)
        async def go_fish(self, interaction: discord.Interaction, button: discord.ui.Button):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message("ℹ️ Ketik `!fish` sendiri ya.", ephemeral=True)
            await _execute_fish_cast(interaction, is_button=True)
        @discord.ui.button(label="Jual Ikan", emoji="🛍️", style=discord.ButtonStyle.success)
        async def go_sell(self, interaction: discord.Interaction, button: discord.ui.Button):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message("ℹ️ Ketik `!sellfish` sendiri ya.", ephemeral=True)
            await _handle_sell_fish_to_shop(interaction, ephemeral=True)
        @discord.ui.button(label="Cuaca Laut", emoji="🌊", style=discord.ButtonStyle.secondary)
        async def go_weather(self, interaction: discord.Interaction, button: discord.ui.Button):
            cw = get_current_sea_weather()
            await interaction.response.send_message(f"🌊 **{cw['label']}** — {cw['desc']}", ephemeral=True)
    await ctx.send(embed=embed, view=_CodexQuickView(ctx.author.id))


@bot.command(name="cuaca", aliases=["weather", "cuacalaut"])
async def sea_weather_command(ctx):
    """Cek kondisi Cuaca Laut saat ini, buff aktif, dan jadwal rotasi berikutnya."""
    cur = get_current_sea_weather()
    rem_sec = int(cur.get("remaining_seconds", 60))
    next_ts = int(now_utc().timestamp()) + rem_sec

    buff_lines = [
        f"• Drop Epic: **`x{float(cur.get('epic_mult', 1.0)):.2f}`**",
        f"• Drop Mythic: **`x{float(cur.get('mythic_mult', 1.0)):.2f}`**",
        f"• Nilai Jual Ikan: **`x{float(cur.get('sell_mult', 1.0)):.2f}`**",
        f"• XP Mancing: **`x{float(cur.get('xp_mult', 1.0)):.2f}`**",
        f"• Biaya Repair Joran: **`x{float(cur.get('repair_mult', 1.0)):.2f}`**" + (" *(Diskon 50%!)*" if float(cur.get('repair_mult', 1.0)) < 1.0 else ""),
        f"• DMG World Boss: **`x{float(cur.get('boss_dmg_mult', 1.0)):.2f}`**",
    ]
    all_modes = "\n".join(f"**{m['label']}** — {m['desc']}" for m in SEA_WEATHER_MODES.values())

    embed = make_econ_embed(
        f"🌊 CUACA LAUT: {cur['label']}",
        (
            f"{cur['desc']}\n"
            f"⏱️ Berganti otomatis: <t:{next_ts}:R>\n\n"
            f"**📊 Pengaruh Aktif Saat Ini:**\n" + "\n".join(buff_lines) + "\n\n"
            f"**🔄 Daftar Rotasi Cuaca (Tiap 2 Jam):**\n{all_modes}"
        ),
        color=0x0EA5E9,
    )
    class _WeatherQuickView(discord.ui.View):
        def __init__(self, owner_id: int):
            super().__init__(timeout=90)
            self.owner_id = owner_id
        @discord.ui.button(label="Mancing Sekarang", emoji="🎣", style=discord.ButtonStyle.primary)
        async def go_fish(self, interaction: discord.Interaction, button: discord.ui.Button):
            await _execute_fish_cast(interaction, is_button=True)
        @discord.ui.button(label="Golden Hour", emoji="✨", style=discord.ButtonStyle.success)
        async def go_gh(self, interaction: discord.Interaction, button: discord.ui.Button):
            gh = get_golden_hour_info()
            if gh["active"]:
                msg = f"🟢 **Golden Hour AKTIF!** Jual ikan **2× lipat**, berakhir <t:{gh['end_ts']}:R>."
            elif int(now_utc().timestamp()) < gh["start_ts"]:
                msg = "🟡 Golden Hour hari ini belum dimulai (muncul acak 15 menit)."
            else:
                msg = "🔴 Golden Hour hari ini sudah selesai. Tunggu besok!"
            await interaction.response.send_message(msg, ephemeral=True)
        @discord.ui.button(label="Repair Joran", emoji="🔧", style=discord.ButtonStyle.secondary)
        async def go_rep(self, interaction: discord.Interaction, button: discord.ui.Button):
            await _handle_repair_fish_rod(interaction, ephemeral=True)
    await ctx.send(embed=embed, view=_WeatherQuickView(ctx.author.id))


class SeasonRewardClaimView(discord.ui.View):
    def __init__(self, prev_season: str):
        super().__init__(timeout=120)
        self.prev_season = prev_season

    @discord.ui.button(label="Cek Codex", emoji="📖", style=discord.ButtonStyle.primary)
    async def check_codex_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cs = get_fish_codex_stats(interaction.user.id)
        t_txt = f" • Gelar `{cs['title']}` (+{cs['bonus_pct']}%)" if cs.get("title") else ""
        await interaction.response.send_message(f"📖 Codex kamu: **{cs['count']}/{cs['total']}** spesies ({cs['pct']:.1f}%){t_txt}", ephemeral=True)

    @discord.ui.button(label="Klaim Hadiah Musim Lalu", emoji="🎁", style=discord.ButtonStyle.success)
    async def claim_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()
        gid = str(interaction.guild.id) if interaction.guild else None
        claimed_msgs = []
        total_gain = 0

        with get_db_immediate() as db:
            for cat, cat_label in (("boss", "World Boss DMG"), ("codex", "Kolektor Ikan"), ("aeth", "Sultan AETH")):
                top3 = get_season_top_rows(db, cat, season_key=self.prev_season, limit=3)
                rank = None
                for idx, row in enumerate(top3, 1):
                    if str(row["user_id"]) == uid:
                        rank = idx
                        break
                if rank is None:
                    continue
                already = db.execute(
                    "SELECT 1 FROM season_reward_claims WHERE season_key = ? AND user_id = ? AND category = ?",
                    (self.prev_season, uid, cat),
                ).fetchone()
                if already:
                    continue
                amt = int(SEASON_TOP3_REWARDS.get(rank, 0))
                if amt <= 0:
                    continue
                _ensure_econ_account_tx(db, uid, now_iso)
                db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (amt, now_iso, uid))
                acc_r = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(
                    db, uid, "season_reward", amt,
                    int(acc_r["wallet"]), int(acc_r["bank"]),
                    f"Hadiah Top #{rank} {cat_label} Musim {self.prev_season}",
                    guild_id=gid, timestamp=now_iso,
                )
                db.execute(
                    "INSERT INTO season_reward_claims (season_key, user_id, category, rank, amount, claimed_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (self.prev_season, uid, cat, rank, amt, now_iso),
                )
                total_gain += amt
                title = SEASON_TITLES.get(cat, {}).get(rank, "")
                claimed_msgs.append(f"• Top **#{rank}** {cat_label} (`{title}`): **+{format_cash(amt)}**")

        if total_gain <= 0:
            return await interaction.response.send_message(
                f"ℹ️ Kamu tidak memiliki hadiah **Top 3 Musim `{self.prev_season}`** yang belum diklaim.",
                ephemeral=True,
            )
        await interaction.response.send_message(
            f"🎉 **SELAMAT!** Kamu berhasil mengklaim hadiah **Musim `{self.prev_season}`**:\n"
            + "\n".join(claimed_msgs)
            + f"\n\n💰 Total diterima: **+{format_cash(total_gain)}**",
            ephemeral=True,
        )


def _format_season_lb_block(bot_obj, rows: list[dict], unit_fn) -> str:
    if not rows:
        return "*Belum ada data di musim ini.*"
    medals = ("🥇", "🥈", "🥉", "4️⃣", "5️⃣")
    lines = []
    for idx, r in enumerate(rows[:5]):
        u_id = int(r["user_id"])
        u_obj = bot_obj.get_user(u_id)
        name = discord.utils.escape_markdown(u_obj.display_name) if u_obj else f"User #{u_id}"
        lines.append(f"{medals[idx]} **{name}** — {unit_fn(r)}")
    return "\n".join(lines)


@bot.command(name="seasonlb", aliases=["lbmusim", "topmusim", "topboss", "claimseason"])
async def season_leaderboard_command(ctx):
    """Lihat Leaderboard Musiman Top 3 (Boss DMG, Codex, Sultan AETH) & klaim hadiah."""
    skey = get_current_season_key()
    prev_skey = get_previous_season_key()
    now_jkt = now_utc().astimezone(JAKARTA)
    if now_jkt.month == 12:
        next_month = now_jkt.replace(year=now_jkt.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        next_month = now_jkt.replace(month=now_jkt.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    reset_ts = int(next_month.timestamp())

    with get_db() as db:
        boss_rows = get_season_top_rows(db, "boss", season_key=skey, limit=5)
        codex_rows = get_season_top_rows(db, "codex", season_key=skey, limit=5)
        aeth_rows = get_season_top_rows(db, "aeth", season_key=skey, limit=5)
        my_titles = get_user_season_titles(ctx.author.id, db=db)

    title_line = " • ".join(f"`{t}`" for t in my_titles) if my_titles else "*Belum ada gelar Top 3 aktif.*"
    embed = make_econ_embed(
        f"🏆 LEADERBOARD MUSIMAN • {skey}",
        (
            f"Reset musim otomatis: <t:{reset_ts}:R>\n"
            f"🏅 Gelar Kamu: {title_line}\n"
            f"🎁 **Hadiah Top 3 (Tiap Kategori):** 🥇 `{format_cash(250000)}` • 🥈 `{format_cash(150000)}` • 🥉 `{format_cash(75000)}`"
        ),
        color=0xF59E0B,
    )
    embed.add_field(
        name="⚔️ Total Damage World Boss",
        value=_format_season_lb_block(bot, boss_rows, lambda r: f"**{int(r['score']):,} DMG** (`{int(r.get('kills_joined',0))}x` kill)"),
        inline=False,
    )
    embed.add_field(
        name="📖 Kolektor Ikan (Codex)",
        value=_format_season_lb_block(bot, codex_rows, lambda r: f"**{int(r['score'])}/{len(FISH_SPECIES)}** spesies"),
        inline=False,
    )
    embed.add_field(
        name="💎 Sultan AETH (Wallet + Bank)",
        value=_format_season_lb_block(bot, aeth_rows, lambda r: f"**{format_cash(int(r['score']))}**"),
        inline=False,
    )
    embed.set_footer(text=f"Musim sebelumnya: {prev_skey} • Klik tombol di bawah untuk klaim hadiah jika kamu Top 3!")
    await ctx.send(embed=embed, view=SeasonRewardClaimView(prev_skey))


@bot.command(name="goldenhour", aliases=["gh"])
async def golden_hour_command(ctx):
    """Cek status event mendadak Golden Hour (harga jual ikan 2x lipat)."""
    gh = get_golden_hour_info()
    if gh["active"]:
        desc = (
            "🟢 **SEDANG BERLANGSUNG!**\n"
            f"Harga jual ikan di `!sellfish` saat ini **2× LIPAT**.\n"
            f"⏱️ Berakhir: <t:{gh['end_ts']}:R>"
        )
        color = 0xFACC15
    elif not gh.get("is_gh_day", True):
        ev_map = {
            "boss": "🐉 **World Boss Raid** (20:00 WIB)",
            "pirate": "🏴‍☠️ **Invasi Bajak Laut** (19:00 WIB)",
        }
        next_in = 1 if gh.get("today_event") == "boss" else 2
        today_lbl = ev_map.get(gh.get("today_event", ""), "Event Harian")
        desc = (
            f"⏸️ **Hari ini bukan jadwal Golden Hour.**\n"
            f"📅 Event otomatis hari ini: {today_lbl}\n"
            f"✨ Golden Hour berikutnya: **{next_in} hari lagi** (durasi 15 menit, harga jual ikan **2×**).\n\n"
            "Rotasi: **World Boss** → **Golden Hour** → **Invasi Bajak Laut**."
        )
        color = ECON_COLOR_DARK
    elif int(now_utc().timestamp()) < gh["start_ts"]:
        desc = (
            "🟡 **Hari ini belum dimulai.**\n"
            "Golden Hour muncul mendadak 1× sehari selama **15 menit** (harga jual ikan **2×**).\n"
            "Pantau notifikasi bot di channel game!"
        )
        color = ECON_COLOR_PRIMARY
    else:
        desc = (
            "🔴 **Golden Hour hari ini sudah selesai.**\n"
            "Tunggu jadwal acak berikutnya besok!"
        )
        color = ECON_COLOR_DARK
    await ctx.send(embed=make_econ_embed("✨ EVENT GOLDEN HOUR", desc, color=color))


# =========================================
# CRAFTING, CRATE (SINK), SECRET BADGES & PIRATE RAID
# =========================================

def _consume_fish_by_rarities(db, uid: str, rarities: tuple[str, ...], need: int) -> bool:
    """Konsumsi `need` ekor ikan dari tas user berdasarkan rarity yang cocok."""
    rows = db.execute("SELECT fish_key, qty FROM fish_inventory WHERE user_id = ? AND qty > 0", (uid,)).fetchall()
    matching = []
    total_have = 0
    for r in rows:
        meta = FISH_SPECIES.get(r["fish_key"])
        if meta and meta.get("rarity") in rarities:
            q = int(r["qty"])
            matching.append((r["fish_key"], q))
            total_have += q
    if total_have < need:
        return False
    rem = need
    for fk, q in matching:
        if rem <= 0:
            break
        take = min(q, rem)
        if q - take <= 0:
            db.execute("DELETE FROM fish_inventory WHERE user_id = ? AND fish_key = ?", (uid, fk))
        else:
            db.execute("UPDATE fish_inventory SET qty = qty - ? WHERE user_id = ? AND fish_key = ?", (take, uid, fk))
        rem -= take
    return True


_CRAFT_RECIPES = {
    "neon": {
        "label": "2x Umpan Neon",
        "rarities": ("common", "uncommon"),
        "need_qty": 5,
        "rar_label": "Common/Uncommon",
        "fee": 3500,
    },
    "mythic": {
        "label": "1x Umpan Mythic",
        "rarities": ("rare",),
        "need_qty": 3,
        "rar_label": "Rare",
        "fee": 12000,
    },
    "repair": {
        "label": "Repair Penuh Instan",
        "rarities": ("trash", "common"),
        "need_qty": 4,
        "rar_label": "Trash/Common",
        "fee": 2500,
    },
}


class CraftView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, owner_id: int):
        super().__init__(timeout=90)
        self.message: discord.Message | None = None
        self.owner_id = owner_id

    async def _do_craft(self, interaction: discord.Interaction, key: str):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("ℹ️ Ketik `!craft` sendiri untuk membuka meja alkimia.", ephemeral=True)
        rec = _CRAFT_RECIPES[key]
        uid = str(interaction.user.id)
        now_iso = now_utc().isoformat()
        gid = str(interaction.guild.id) if interaction.guild else None
        async with get_user_lock(interaction.user.id):
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                if int(acc["wallet"]) < rec["fee"]:
                    return await interaction.response.send_message(f"💸 Wallet kurang! Butuh **{format_cash(rec['fee'])}**.", ephemeral=True)
                if not _consume_fish_by_rarities(db, uid, rec["rarities"], rec["need_qty"]):
                    return await interaction.response.send_message(f"🐟 Bahan kurang! Butuh **{rec['need_qty']} ekor** ikan **{rec['rar_label']}** di tas (`!fish bag`).", ephemeral=True)
                db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (rec["fee"], now_iso, uid))
                new_acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
                _log_econ_tx(db, uid, "fish_craft", -rec["fee"], int(new_acc["wallet"]), int(new_acc["bank"]), f"Craft {rec['label']}", guild_id=gid, timestamp=now_iso)
                if key == "neon":
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at) VALUES (?, 'bait_neon', 2, ?)
                        ON CONFLICT(user_id) DO UPDATE SET bait_key='bait_neon', bait_uses=CASE WHEN fish_shop_buffs.bait_key='bait_neon' THEN fish_shop_buffs.bait_uses+2 ELSE 2 END, updated_at=excluded.updated_at""",
                        (uid, now_iso),
                    )
                elif key == "mythic":
                    db.execute(
                        """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at) VALUES (?, 'bait_mythic', 1, ?)
                        ON CONFLICT(user_id) DO UPDATE SET bait_key='bait_mythic', bait_uses=CASE WHEN fish_shop_buffs.bait_key='bait_mythic' THEN fish_shop_buffs.bait_uses+1 ELSE 1 END, updated_at=excluded.updated_at""",
                        (uid, now_iso),
                    )
                elif key == "repair":
                    prof = _get_or_create_fish_profile(db, uid, now_iso)
                    rk = prof["rod_key"] if prof["rod_key"] in FISH_RODS else "basic"
                    db.execute("UPDATE fish_profiles SET durability = ?, updated_at = ? WHERE user_id = ?", (int(FISH_RODS[rk]["max_durability"]), now_iso, uid))
        await interaction.response.send_message(
            f"⚗️ **BERHASIL CRAFT {rec['label']}!** *(Terpakai: {rec['need_qty']}x {rec['rar_label']} + {format_cash(rec['fee'])})*",
            ephemeral=True,
        )

    @discord.ui.button(label="Umpan Neon ×2", emoji="🪱", style=discord.ButtonStyle.primary)
    async def craft_neon(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._do_craft(interaction, "neon")

    @discord.ui.button(label="Umpan Mythic ×1", emoji="✨", style=discord.ButtonStyle.success)
    async def craft_mythic(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._do_craft(interaction, "mythic")

    @discord.ui.button(label="Repair Full Instan", emoji="🔧", style=discord.ButtonStyle.secondary)
    async def craft_repair(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._do_craft(interaction, "repair")


@bot.command(name="craft", aliases=["alkimia", "racik"])
async def fish_craft_command(ctx):
    """Daur ulang ikan rendah jadi Umpan Langka & Repair Instan (anti-inflasi)."""
    desc = (
        "Olahan hasil pancingan supaya semua tier ikan tetap berguna:\n\n"
        "• **2× Umpan Neon** — `5` ikan Common/Uncommon + `3.500 AETH`\n"
        "• **1× Umpan Mythic** — `3` ikan Rare + `12.000 AETH`\n"
        "• **Repair Full Instan** — `4` ikan Trash/Common + `2.500 AETH`"
    )
    _crv = CraftView(ctx.author.id)
    _crv.message = await ctx.send(embed=make_econ_embed("⚗️ ALKIMIA & CRAFTING LAUT", desc, color=0x06B6D4), view=_crv)


_CRATE_COST = 50000
_CRATE_DAILY_CAP = 10
_CRATE_PITY_MAX = 10


@bot.command(name="crate", aliases=["gacha", "mysterybox", "box"])
async def cosmic_crate_command(ctx):
    """Buka Mystery Box Kosmik (50.000 AETH/roll, maks 10x/hari, Pity 10x)."""
    uid = str(ctx.author.id)
    today = _now_wib().strftime("%Y-%m-%d")
    now_iso = now_utc().isoformat()
    gid = str(ctx.guild.id) if ctx.guild else None

    async with get_user_lock(ctx.author.id):
        with get_db_immediate() as db:
            row = db.execute("SELECT * FROM crate_pity WHERE user_id = ?", (uid,)).fetchone()
            pity = int(row["pity_count"]) if row else 0
            total_pulls = int(row["total_pulls"]) if row else 0
            d_cnt = int(row["daily_count"]) if (row and row["daily_date"] == today) else 0
            if d_cnt >= _CRATE_DAILY_CAP:
                return await send_econ_error(ctx, f"📦 Batas harian tercapai (**{_CRATE_DAILY_CAP}/{_CRATE_DAILY_CAP}** crate hari ini). Coba lagi besok!")
            _ensure_econ_account_tx(db, uid, now_iso)
            acc = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            if int(acc["wallet"]) < _CRATE_COST:
                return await send_econ_error(ctx, f"💸 Wallet tidak cukup! Butuh **{format_cash(_CRATE_COST)}** untuk membuka Cosmic Crate.")

            # Potong tiket
            db.execute("UPDATE economy_accounts SET wallet = wallet - ?, updated_at = ? WHERE user_id = ?", (_CRATE_COST, now_iso, uid))
            new_pity = pity + 1
            forced_rare = new_pity >= _CRATE_PITY_MAX
            roll = SECURE_RNG.random()

            if roll < 0.02:
                tier, color, prize_cash, bait_k, bait_n, grant_fish = "🌟 JACKPOT!", 0xFACC15, 150000, "bait_mythic", 2, False
                new_pity = 0
            elif roll < 0.08:
                tier, color, prize_cash, bait_k, bait_n, grant_fish = "🟣 EPIC DROP", 0xA855F7, 60000, None, 0, True
                new_pity = 0
            elif roll < 0.22 or forced_rare:
                tier, color, prize_cash, bait_k, bait_n, grant_fish = ("🔵 RARE (PITY!)" if forced_rare else "🔵 RARE DROP"), 0x38BDF8, 35000, "bait_mythic", 2, False
                new_pity = 0
            elif roll < 0.50:
                tier, color, prize_cash, bait_k, bait_n, grant_fish = "🟢 UNCOMMON", 0x22C55E, 15000, "bait_neon", 1, False
            else:
                tier, color, prize_cash, bait_k, bait_n, grant_fish = "⚪ COMMON", 0x94A3B8, SECURE_RNG.randint(12000, 22000), None, 0, False

            db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (prize_cash, now_iso, uid))
            rewards_txt = [f"+{format_cash(prize_cash)}"]
            if bait_k:
                db.execute(
                    """INSERT INTO fish_shop_buffs (user_id, bait_key, bait_uses, updated_at) VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET bait_key=excluded.bait_key, bait_uses=CASE WHEN fish_shop_buffs.bait_key=excluded.bait_key THEN fish_shop_buffs.bait_uses+excluded.bait_uses ELSE excluded.bait_uses END, updated_at=excluded.updated_at""",
                    (uid, bait_k, bait_n, now_iso),
                )
                rewards_txt.append(f"+{bait_n}× {FISH_SHOP_ITEMS[bait_k]['name']}")
            if grant_fish:
                pool = [(k, v) for k, v in FISH_SPECIES.items() if v.get("rarity") in ("rare", "epic")]
                fk, fm = SECURE_RNG.choice(pool)
                db.execute(
                    """INSERT INTO fish_inventory (user_id, fish_key, qty, updated_at) VALUES (?, ?, 1, ?)
                    ON CONFLICT(user_id, fish_key) DO UPDATE SET qty = qty + 1, updated_at = excluded.updated_at""",
                    (uid, fk, now_iso),
                )
                rewards_txt.append(f"{fm['emoji']} **{fm['name']}**")

            db.execute(
                """INSERT INTO crate_pity (user_id, pity_count, total_pulls, daily_date, daily_count, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET pity_count=excluded.pity_count, total_pulls=excluded.total_pulls, daily_date=excluded.daily_date, daily_count=excluded.daily_count, updated_at=excluded.updated_at""",
                (uid, new_pity, total_pulls + 1, today, d_cnt + 1, now_iso),
            )
            acc_after = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (uid,)).fetchone()
            _log_econ_tx(db, uid, "cosmic_crate", prize_cash - _CRATE_COST, int(acc_after["wallet"]), int(acc_after["bank"]), f"Cosmic Crate ({tier})", guild_id=gid, timestamp=now_iso)

    emb = make_econ_embed(
        f"📦 COSMIC CRATE • {tier}",
        (
            f"**{ctx.author.display_name}** membuka **Cosmic Crate** (`-{format_cash(_CRATE_COST)}`)\n\n"
            f"🎁 Hadiah: " + " • ".join(rewards_txt) + "\n"
            f"📊 Pity Rare+: **`{new_pity}/{_CRATE_PITY_MAX}`** • Sisa Hari Ini: **`{_CRATE_DAILY_CAP - (d_cnt + 1)}`**\n"
            f"💳 Wallet Sekarang: **{format_cash(int(acc_after['wallet']))}**"
        ),
        color=color,
    )
    class _CrateQuickView(discord.ui.View):
        def __init__(self, owner_id: int, ctx_ref):
            super().__init__(timeout=90)
            self.owner_id = owner_id
            self.ctx_ref = ctx_ref
        @discord.ui.button(label="Buka Lagi (50K)", emoji="📦", style=discord.ButtonStyle.primary)
        async def roll_again(self, interaction: discord.Interaction, button: discord.ui.Button):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message("ℹ️ Ketik `!crate` sendiri untuk membuka box.", ephemeral=True)
            await interaction.response.defer()
            await cosmic_crate_command(self.ctx_ref)
        @discord.ui.button(label="Alkimia / Craft", emoji="⚗️", style=discord.ButtonStyle.secondary)
        async def open_craft(self, interaction: discord.Interaction, button: discord.ui.Button):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message("ℹ️ Ketik `!craft` sendiri ya.", ephemeral=True)
            await interaction.response.send_message("⚗️ Pilih resep craft di bawah:", view=CraftView(interaction.user.id), ephemeral=True)
    await ctx.send(embed=emb, view=_CrateQuickView(ctx.author.id, ctx))


@bot.command(name="medali", aliases=["secrets", "rahasia"])
async def secret_medals_command(ctx, member: discord.Member = None):
    """Lihat koleksi Medali Rahasia (Secret Achievements)."""
    target = member or ctx.author
    with get_db() as db:
        rows = db.execute("SELECT badge_key FROM user_achievements WHERE user_id = ?", (str(target.id),)).fetchall()
    unlocked = {r["badge_key"] for r in rows}
    lines = []
    got = 0
    for bkey, (label, hint, bonus) in SECRET_ACHIEVEMENTS.items():
        if bkey in unlocked:
            got += 1
            lines.append(f"✅ **{label}** — *{hint}* (`+{format_cash(bonus)}`)")
        else:
            lines.append(f"🔒 **`???`** — *Medali tersembunyi, temukan sendiri caranya!*")
    class _MedaliQuickView(discord.ui.View):
        def __init__(self, target_id: int):
            super().__init__(timeout=90)
            self.target_id = target_id
        @discord.ui.button(label="Mancing", emoji="🎣", style=discord.ButtonStyle.primary)
        async def go_fish(self, interaction: discord.Interaction, button: discord.ui.Button):
            await _execute_fish_cast(interaction, is_button=True)
        @discord.ui.button(label="Cek Codex", emoji="📖", style=discord.ButtonStyle.secondary)
        async def go_codex(self, interaction: discord.Interaction, button: discord.ui.Button):
            cs = get_fish_codex_stats(interaction.user.id)
            await interaction.response.send_message(f"📖 Codex kamu: **{cs['count']}/{cs['total']}** spesies ({cs['pct']:.1f}%)", ephemeral=True)
    await ctx.send(embed=make_econ_embed(f"🏅 MEDALI RAHASIA • {target.display_name} ({got}/{len(SECRET_ACHIEVEMENTS)})", "\n".join(lines), color=0xF59E0B), view=_MedaliQuickView(target.id))


# Invasi Bajak Laut (Mini-Raid 10 menit, pool capped 30.000 AETH -> anti-inflasi!)
_ACTIVE_PIRATE_RAIDS: dict[int, dict] = {}
_PIRATE_RAID_MAX_HP = 5000
_PIRATE_RAID_POOL = 30000
_PIRATE_RAID_USER_CAP = 8000
_PIRATE_RAID_DURATION = 600


class PirateRaidView(discord.ui.View):
    def __init__(self, channel_id: int):
        super().__init__(timeout=_PIRATE_RAID_DURATION + 30)
        self.channel_id = channel_id

    def build_embed(self, r: dict, last_log: str = "") -> discord.Embed:
        pct = max(0, min(100, int((r["hp"] / _PIRATE_RAID_MAX_HP) * 100)))
        bar = _make_progress_bar(pct, 12)
        if r.get("defeated"):
            st = "🏆 **BAJAK LAUT BERHASIL DIUSIR!**"
        elif r.get("expired"):
            st = "⏰ **WAKTU HABIS!** Bajak laut kabur — tidak ada hadiah."
        else:
            st = f"⏱️ Berakhir: <t:{int(r['expires_at'])}:R>"
        desc = (
            f"{st}\n"
            f"❤️ HP Armada: `[{bar}]` **`{r['hp']:,}/{_PIRATE_RAID_MAX_HP:,}`** ({pct}%)\n"
            f"💰 Pool Hadiah (Capped): **{format_cash(_PIRATE_RAID_POOL)}** *(maks `{format_cash(_PIRATE_RAID_USER_CAP)}`/orang)*"
        )
        if last_log:
            desc += f"\n\n{last_log}"
        return make_econ_embed("🏴‍☠️ INVASI BAJAK LAUT!", desc, color=0xEF4444)

    @discord.ui.button(label="Pertahankan Kapal!", emoji="🛡️", style=discord.ButtonStyle.danger)
    async def defend_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        r = _ACTIVE_PIRATE_RAIDS.get(self.channel_id)
        if not r or r.get("defeated") or r.get("expired"):
            return await interaction.response.send_message("ℹ️ Event Invasi Bajak Laut sudah selesai.", ephemeral=True)
        now_ts = _time_mod.time()
        if now_ts >= r["expires_at"]:
            r["expired"] = True
            for c in self.children:
                c.disabled = True
            _ACTIVE_PIRATE_RAIDS.pop(self.channel_id, None)
            return await interaction.response.edit_message(embed=self.build_embed(r), view=self)
        uid = interaction.user.id
        used = r["hits"].get(uid, 0)
        if used >= 3:
            return await interaction.response.send_message("🛑 Kuota bertahan kamu sudah habis (**3/3**).", ephemeral=True)
        last_t = r["cds"].get(uid, 0.0)
        if now_ts - last_t < 15:
            return await interaction.response.send_message(f"⏳ Tunggu **{max(1, int(15 - (now_ts - last_t)))} detik**.", ephemeral=True)
        r["cds"][uid] = now_ts
        r["hits"][uid] = used + 1
        dmg = SECURE_RNG.randint(450, 750)
        with get_db() as _pdb:
            if _is_extra_buff_active(_pdb, str(uid), "boss_elixir"):
                dmg = int(round(dmg * 1.20))
        r["hp"] = max(0, r["hp"] - dmg)
        r["damage"][uid] = r["damage"].get(uid, 0) + dmg
        r["names"][uid] = interaction.user.display_name
        log = f"⚔️ **{interaction.user.display_name}** memukul mundur **{dmg:,} DMG** (`{used+1}/3`)"
        if r["hp"] <= 0:
            r["defeated"] = True
            for c in self.children:
                c.disabled = True
            total_d = max(1, sum(r["damage"].values()))
            now_iso = now_utc().isoformat()
            gid = str(interaction.guild.id) if interaction.guild else None
            payouts = []
            with get_db_immediate() as db:
                for p_uid, p_dmg in sorted(r["damage"].items(), key=lambda x: x[1], reverse=True):
                    share = min(_PIRATE_RAID_USER_CAP, max(1000, int(round(_PIRATE_RAID_POOL * (p_dmg / total_d)))))
                    _ensure_econ_account_tx(db, str(p_uid), now_iso)
                    db.execute("UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?", (share, now_iso, str(p_uid)))
                    ar = db.execute("SELECT wallet, bank FROM economy_accounts WHERE user_id = ?", (str(p_uid),)).fetchone()
                    _log_econ_tx(db, str(p_uid), "pirate_raid", share, int(ar["wallet"]), int(ar["bank"]), "Invasi Bajak Laut", guild_id=gid, timestamp=now_iso)
                    if len(payouts) < 8:
                        payouts.append(f"• **{r['names'].get(p_uid, p_uid)}**: +{format_cash(share)}")
            log += "\n\n🎉 **HADIAH DIBAGIKAN:**\n" + "\n".join(payouts)
            _ACTIVE_PIRATE_RAIDS.pop(self.channel_id, None)
        await interaction.response.edit_message(embed=self.build_embed(r, last_log=log), view=self)


@bot.command(name="spawnraid", hidden=True)
@is_developer()
async def spawn_pirate_raid_dev(ctx):
    """[Developer Only] Munculkan event Invasi Bajak Laut di channel ini."""
    if ctx.channel.id in _ACTIVE_PIRATE_RAIDS:
        return await ctx.send("ℹ️ Sudah ada Invasi Bajak Laut aktif di channel ini.")
    now_ts = _time_mod.time()
    r = {"hp": _PIRATE_RAID_MAX_HP, "expires_at": now_ts + _PIRATE_RAID_DURATION, "hits": {}, "cds": {}, "damage": {}, "names": {}, "defeated": False, "expired": False}
    _ACTIVE_PIRATE_RAIDS[ctx.channel.id] = r
    v = PirateRaidView(ctx.channel.id)
    await ctx.send(content="🏴‍☠️ **PERINGATAN! Invasi Bajak Laut muncul!** Bertahan dalam 10 menit!", embed=v.build_embed(r), view=v)


# =========================================
# ALIAS !toko -> !shop TAB ✨ SPESIAL
# =========================================

@bot.command(name="toko", aliases=["shopx", "tokospesial", "flashsale"])
async def toko_spesial_command(ctx):
    """Langsung membuka !shop pada tab ✨ Spesial & Flash Sale."""
    if ctx.guild is None:
        return await send_econ_error(ctx, "Shop hanya tersedia di dalam server.")
    embed = build_shop_catalog_embed(ctx.guild, ctx.author, category="special")
    view = ShopCatalogView(ctx.author.id, ctx.guild.id, category="special")
    view.message = await ctx.send(embed=embed, view=view)
