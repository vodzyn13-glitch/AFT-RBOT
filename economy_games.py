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
        name="🎮 Mini Games",
        value=(
            "`!coinflip <heads|tails> <taruhan>` • `!dice <1-6> <taruhan>`\n"
            "`!roulette <red|black|green|even|odd> <taruhan>` • `!slot <taruhan>`\n"
            "`!blackjack <taruhan>` • `!gamestats [@user]`"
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
    """Tampilkan 10 pengguna terkaya (Server & Global) dengan Podium 3D."""
    from community import _build_leaderboard_payload, LeaderboardView
    embed, podium_file = await _build_leaderboard_payload(ctx.guild, ctx.author, "cash", "global")
    view = LeaderboardView(ctx.guild, "cash", "global")
    if podium_file:
        return await ctx.send(embed=embed, file=podium_file, view=view)
    await ctx.send(embed=embed, view=view)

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
                description=f"{r['shape']} • +{r['daily_work_pct']}% Daily/Work, +{r['rpg_atk']} ATK",
                emoji=get_ring_display_emoji(k),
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
        r = MARRIAGE_RINGS[self.ring_key]
        acc = get_econ_account(self.proposer.id)
        if acc["wallet"] < r["price"]:
            return await interaction.response.send_message(
                f"❌ Wallet tidak cukup! Butuh **{format_cash(r['price'])}** untuk {get_ring_display_emoji(self.ring_key)} **{r['name']}**.",
                ephemeral=True
            )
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
    embed.add_field(name="Daftar Semua Tier Cincin", value="\n".join(summary_lines), inline=False)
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
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)
    default_key = "silver"
    embed = _build_ring_catalog_embed(default_key)
    view = RingCatalogView(default_key)
    await ctx.send(embed=embed, view=view)


@bot.command(name="marry", aliases=["couple"])
async def marry_command(ctx, pasangan: discord.Member, kode_cincin: str = None):
    """Lamar member lain dengan pilihan cincin (100.000 - 1.000.000 AETH Cash)."""
    if ctx.guild is None:
        return
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)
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
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)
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
