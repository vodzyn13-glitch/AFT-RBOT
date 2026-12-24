from core import *

# =========================================
# PUBLIC COMMANDS
# =========================================

@bot.command(name="menu", aliases=["dashboard", "hub"])
async def menu_dashboard(ctx):
    """Buka dashboard interaktif ΛΞTHERBØT dengan tombol cepat."""
    embed = discord.Embed(
        title="✦ ΛΞTHERBØT • MEMBER DASHBOARD",
        description=(
            "Gunakan tombol di bawah untuk akses cepat ke fitur utama tanpa mengetik perintah satu per satu.\n"
            "Klik **🔍 Cari Command** untuk mencari fitur apa pun secara instan."
        ),
        color=ECON_COLOR_ACCENT,
        timestamp=now_utc()
    )
    embed.set_footer(text="ΛΞTHERBØT • INTERACTIVE HUB")
    banner = get_banner_gif_file()
    view = DashboardView(bot, ctx)
    if banner:
        embed.set_image(url="attachment://aetherbot_banner.gif")
        await ctx.send(embed=embed, view=view, file=banner)
    else:
        await ctx.send(embed=embed, view=view)


class _ProfileBioModal(discord.ui.Modal, title="Edit Bio Profil"):
    bio_input = discord.ui.TextInput(
        label="Bio Custom (maks 80 karakter)",
        placeholder="Contoh: Always active with AETHERBOT",
        max_length=80,
        required=False,
    )

    def __init__(self, current_bio: str = ""):
        super().__init__()
        if current_bio:
            self.bio_input.default = current_bio[:80]

    async def on_submit(self, interaction: discord.Interaction):
        new_bio = (self.bio_input.value or "").strip()
        set_user_bio(interaction.user.id, new_bio)
        msg = (
            f"✅ Bio profil diperbarui menjadi:\n> \"{new_bio}\""
            if new_bio else
            "✅ Bio profil direset ke default."
        )
        await interaction.response.send_message(msg, ephemeral=True)


class ProfileView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, target_id: int):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        self.target_id = target_id

    @discord.ui.button(label="Edit Bio", style=discord.ButtonStyle.primary, emoji="✏️")
    async def edit_bio_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.target_id:
            return await interaction.response.send_message(
                "Kamu hanya bisa mengedit bio milikmu sendiri! Ketik `!profile` atau `!bio <teks>`.",
                ephemeral=True,
            )
        cur_bio = get_user_bio(interaction.user.id)
        await interaction.response.send_modal(_ProfileBioModal(cur_bio))


@bot.command(name="bio", aliases=["setbio"])
async def bio_command(ctx, *, teks: str = None):
    """Atur bio custom untuk ditampilkan di kartu !profile."""
    if teks is None:
        cur = get_user_bio(ctx.author.id)
        if cur:
            return await ctx.send(f"📝 Bio kamu saat ini: `\"{cur}\"`\nUbah dengan `!bio <teks>` atau reset dengan `!bio reset`.")
        return await ctx.send("📝 Kamu belum mengatur bio custom. Ketik `!bio <teks>` (maks 80 karakter) untuk mengaturnya!")

    if teks.strip().casefold() in {"reset", "clear", "hapus", "off"}:
        set_user_bio(ctx.author.id, "")
        return await ctx.send("✅ Bio profil kamu sudah direset ke default.")

    clean = " ".join(teks.split()).strip()[:80]
    set_user_bio(ctx.author.id, clean)
    await ctx.send(f"✅ Bio profil diperbarui! Cek tampilan barunya dengan `!profile`.\n> \"{clean}\"")


@bot.command(name="profile")
async def profile(ctx, member: discord.Member = None):
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya bisa digunakan di server.")

    member = member or ctx.author
    if is_dev_private(ctx.author, member):
        return await send_dev_private_notice(ctx)
    ensure_member(member.id)
    total = get_voice_total(member.id, ctx.guild.id)
    level = calculate_level(total)

    title_item = get_active_shop_item(ctx.guild.id, member.id, "profile_title")
    eq_title = get_user_equipped_title(member.id)
    title_line = ""
    clean_title = ""
    if title_item and title_item["custom_value"]:
        try:
            if datetime.fromisoformat(title_item["expires_at"]) > now_utc():
                clean_title = str(title_item["custom_value"])
                title_line = f"\n🏷️ Title: **{discord.utils.escape_markdown(clean_title)}**"
        except Exception:
            pass
    if not clean_title and eq_title:
        clean_title = eq_title["label"]
        title_line = f"\n{eq_title['emoji']} Gelar: **{discord.utils.escape_markdown(eq_title['label'])}**"
    elif eq_title and clean_title != eq_title["label"]:
        title_line += f" • {eq_title['emoji']} *{discord.utils.escape_markdown(eq_title['label'])}*"

    with get_db() as db:
        mar_row = db.execute("SELECT partner_id, married_at, ring_key FROM marriages WHERE user_id = ?", (str(member.id),)).fetchone()
        fish_row = db.execute("SELECT skill_level FROM fish_profiles WHERE user_id = ?", (str(member.id),)).fetchone()
        rep_cnt = int(db.execute("SELECT COUNT(*) FROM user_reputations WHERE target_user_id = ?", (str(member.id),)).fetchone()[0] or 0)
        win_row = db.execute("SELECT wins FROM user_tournament_wins WHERE user_id = ?", (str(member.id),)).fetchone()
        wins_cnt = int(win_row["wins"]) if win_row else 0
        badge_cnt = int(db.execute("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", (str(member.id),)).fetchone()[0] or 0)
        clan_row = db.execute(
            """SELECT c.tag, c.name FROM clan_members cm
            JOIN clans c ON c.id = cm.clan_id
            WHERE cm.user_id = ? AND cm.guild_id = ?""",
            (str(member.id), str(ctx.guild.id)),
        ).fetchone()
        clan_line = f"🛡️ Clan: **[{discord.utils.escape_markdown(clan_row['tag'])}] {discord.utils.escape_markdown(clan_row['name'])}**\n" if clan_row else ""

    acc = get_econ_account(member.id)
    total_cash = int(acc.get("wallet", 0)) + int(acc.get("bank", 0))
    fish_lvl = int(fish_row["skill_level"]) if fish_row else 1
    bio_text = get_user_bio(member.id)

    partner_display = ""
    partner_embed_val = "Single"
    if mar_row:
        p_id = int(mar_row["partner_id"])
        p_member = ctx.guild.get_member(p_id) or bot.get_user(p_id)
        partner_display = p_member.display_name if p_member else f"User #{p_id}"
        r_key = mar_row["ring_key"] if "ring_key" in mar_row.keys() and mar_row["ring_key"] in MARRIAGE_RINGS else "silver"
        r_obj = MARRIAGE_RINGS[r_key]
        partner_embed_val = f"<@{p_id}> • {get_ring_display_emoji(r_key)} **{r_obj['name']}**"

    level_sec = LEVEL_MINUTES * 60
    progress_pct = (total % level_sec) / max(1, level_sec) if total > 0 else 0.0
    joined_str = member.joined_at.strftime("%d %b %Y") if getattr(member, "joined_at", None) else "-"
    _raw_status = str(getattr(member, "status", "offline")).lower()
    if _raw_status == "offline" and member.id == ctx.author.id:
        _raw_status = "online"
    status_str = _raw_status

    has_sultan_frame = False
    try:
        with get_db() as _sdb:
            _sr = _sdb.execute("SELECT 1 FROM shop_extra_items WHERE user_id = ? AND item_key = 'frame_sultan' AND qty > 0", (str(member.id),)).fetchone()
            has_sultan_frame = _sr is not None
    except Exception:
        has_sultan_frame = False
    _sultan_tag = " `👑 SULTAN`" if has_sultan_frame else ""
    embed = discord.Embed(
        title="👑 ΛΞTHERBØT • SULTAN PROFILE" if has_sultan_frame else "✦ ΛΞTHERBØT • MEMBER PROFILE",
        description=(
            f"**{discord.utils.escape_markdown(member.display_name)}**{_sultan_tag}{title_line}\n"
            f"{clan_line}"
            f"💍 Status: {partner_embed_val}\n"
            f"⭐ Reputasi: **+{rep_cnt}** • 🏆 Juara Turnamen: **{wins_cnt}x** • 🎖️ Badges: **{badge_cnt}x**"
        ),
        color=0xFACC15 if has_sultan_frame else 0x0F172A,
    )
    embed.set_footer(text=f"ΛΞTHERBØT • Level {level} • Gunakan !bio <teks> untuk ubah bio")

    card_file = None
    try:
        from streak_emojis import render_profile_card_gif
        av_bytes = None
        try:
            av_bytes = await member.display_avatar.replace(size=256).read()
        except Exception:
            av_bytes = None
        _prof_kwargs = dict(
            display_name=member.display_name,
            level=level,
            progress_pct=progress_pct,
            total_voice_str=format_time(total),
            total_cash_str=format_cash(total_cash),
            title_str=clean_title,
            partner_str=partner_display,
            fish_level=fish_lvl,
            avatar_bytes=av_bytes,
            server_name=ctx.guild.name,
            bio_text=bio_text,
            status_str=status_str,
            joined_str=joined_str,
            is_sultan=has_sultan_frame,
        )
        try:
            from aether_guard import RenderQueueFullError, hash_bytes, make_cache_key, run_guarded_render
        except ImportError:
            card_buf = await asyncio.to_thread(render_profile_card_gif, **_prof_kwargs)
        else:
            _p_ck = make_cache_key(
                "profile_sultan" if has_sultan_frame else "profile",
                member.id,
                {
                    "n": member.display_name, "lv": level, "pct": round(float(progress_pct or 0.0), 1),
                    "vc": format_time(total), "cash": format_cash(total_cash),
                    "t": clean_title, "pt": partner_display, "fl": fish_lvl,
                    "av": hash_bytes(av_bytes), "srv": ctx.guild.name,
                    "bio": bio_text, "st": status_str, "jn": joined_str,
                    "sul": bool(has_sultan_frame),
                },
            )
            try:
                card_buf = await run_guarded_render(render_profile_card_gif, cache_key=_p_ck, ttl=180.0, **_prof_kwargs)
            except RenderQueueFullError as _q_err:
                await ctx.send(str(_q_err))
                return
        if card_buf is not None:
            card_file = discord.File(card_buf, filename="profile_card.gif")
            embed.set_image(url="attachment://profile_card.gif")
        else:
            embed.set_thumbnail(url=member.display_avatar.url)
    except Exception:
        embed.set_thumbnail(url=member.display_avatar.url)

    view = ProfileView(member.id) if ctx.author.id == member.id else None
    send_kw = {"embed": embed}
    if card_file is not None:
        send_kw["file"] = card_file
    if view is not None:
        send_kw["view"] = view
    if card_file is not None:
        import time as _up_t
        _sz_b = 0
        try:
            _sz_b = len(card_buf.getvalue()) if card_buf is not None else 0
        except Exception:
            pass
        _t_up0 = _up_t.perf_counter()
        try:
            await ctx.send(**send_kw)
        except Exception:
            try:
                from aether_guard import record_upload_ms as _ag_up
                _ag_up(0.0, failed=True)
            except Exception:
                pass
            raise
        try:
            from aether_guard import record_upload_ms as _ag_up
            _ag_up((_up_t.perf_counter() - _t_up0) * 1000.0, size_bytes=_sz_b)
        except Exception:
            pass
    else:
        await ctx.send(**send_kw)


def _resolve_lb_user_name(guild: discord.Guild | None, uid: int) -> str:
    user = (guild.get_member(uid) if guild else None) or bot.get_user(uid)
    return discord.utils.escape_markdown(user.display_name) if user else f"User #{uid}"


def _build_leaderboard_embed(
    guild: discord.Guild | None,
    author: discord.abc.User,
    tab: str = "voice",
    scope: str = "server",
) -> discord.Embed:
    medals = ["🥇", "🥈", "🥉"]
    dev_uid = int(OWNER_USER_ID)
    is_server = (guild is not None)
    scope_tag = "SERVER"
    scope_icon = "🏠"

    if tab == "cash":
        with get_db() as db:
            rows = db.execute(
                """SELECT user_id, wallet, bank, (wallet + bank) AS total
                FROM economy_accounts
                WHERE (wallet + bank) > 0
                ORDER BY total DESC, wallet DESC"""
            ).fetchall()
            author_row = db.execute(
                "SELECT (wallet + bank) AS total FROM economy_accounts WHERE user_id = ?",
                (str(author.id),)
            ).fetchone()

        ranking = []
        for row in rows:
            uid = int(row["user_id"])
            if uid == dev_uid:
                continue
            if is_server and guild.get_member(uid) is None:
                continue
            ranking.append((uid, int(row["wallet"]), int(row["bank"]), int(row["total"])))

        author_rank = next((idx for idx, item in enumerate(ranking, start=1) if item[0] == author.id), None)
        top_rows = ranking[:10]

        if not top_rows:
            return make_econ_embed(
                f"💎 LEADERBOARD {scope_icon} {scope_tag} • AETH CASH",
                f"Belum ada data kekayaan AETH Cash di mode **{scope_tag}**.",
                ECON_COLOR_PRIMARY,
            )

        lines = []
        for idx, (uid, wallet_val, bank_val, total_val) in enumerate(top_rows, start=1):
            name = _resolve_lb_user_name(guild, uid)
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{name}** — **{format_cash(total_val)}**\n"
                f"　└ Wallet: {format_cash(wallet_val)} • Bank: {format_cash(bank_val)}"
            )
        author_total = int(author_row["total"]) if author_row else 0
        rank_txt = f" (Rank **#{author_rank}**)" if author_rank else ""
        embed = make_econ_embed(
            f"💎 LEADERBOARD {scope_icon} {scope_tag} • TOP 10 AETH CASH",
            "\n\n".join(lines),
            ECON_COLOR_PRIMARY,
        )
        embed.add_field(name=f"◈ Total Kekayaanmu ({scope_tag})", value=f"**{format_cash(author_total)}**{rank_txt}", inline=False)
        embed.set_footer(text=f"ΛΞTHERBØT • {scope_tag} CASH LEADERBOARD")
        return embed

    if tab == "clan":
        with get_db() as db:
            rows = db.execute(
                """SELECT c.id, c.tag, c.name, c.bank_balance,
                (SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id = c.id) AS m_cnt
                FROM clans c WHERE c.guild_id = ?
                ORDER BY c.bank_balance DESC, m_cnt DESC LIMIT 10""",
                (str(guild.id) if guild else "",),
            ).fetchall()
        if not rows:
            return make_econ_embed(
                f"🛡️ LEADERBOARD {scope_icon} {scope_tag} • CLAN",
                "Belum ada Clan yang terdaftar di server ini. Buat dengan `!clan create <TAG> <Nama>`.",
                ECON_COLOR_PRIMARY,
            )
        lines = []
        for idx, r in enumerate(rows, start=1):
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **[{discord.utils.escape_markdown(r['tag'])}] {discord.utils.escape_markdown(r['name'])}**\n"
                f"　└ Kas: **{format_cash(int(r['bank_balance'] or 0))}** • Anggota: **{int(r['m_cnt'] or 0)}**"
            )
        embed = make_econ_embed(
            f"🛡️ LEADERBOARD {scope_icon} {scope_tag} • TOP 10 CLAN",
            "\n\n".join(lines),
            ECON_COLOR_PRIMARY,
        )
        embed.set_footer(text=f"ΛΞTHERBØT • {scope_tag} CLAN LEADERBOARD")
        return embed

    if tab == "museum":
        with get_db() as db:
            rows = db.execute(
                "SELECT user_id, fish_key, qty FROM user_fish_museum WHERE qty > 0"
            ).fetchall()
            like_rows = db.execute(
                "SELECT target_user_id, COUNT(*) AS cnt FROM user_museum_likes GROUP BY target_user_id"
            ).fetchall()
        likes_map = {str(r["target_user_id"]): int(r["cnt"] or 0) for r in like_rows}
        stats: dict[int, dict] = {}
        for r in rows:
            uid = int(r["user_id"])
            if uid == dev_uid:
                continue
            if is_server and guild.get_member(uid) is None:
                continue
            fk = r["fish_key"]
            q = int(r["qty"] or 0)
            price = int(FISH_SPECIES.get(fk, {}).get("price", 0))
            st = stats.setdefault(uid, {"val": 0, "qty": 0, "likes": likes_map.get(str(uid), 0)})
            st["val"] += price * q
            st["qty"] += q
        ranking = sorted(stats.items(), key=lambda kv: (kv[1]["val"], kv[1]["likes"], kv[1]["qty"]), reverse=True)
        if not ranking:
            return make_econ_embed(
                f"🏛️ LEADERBOARD {scope_icon} {scope_tag} • MUSEUM IKAN",
                "Belum ada koleksi ikan di Museum server ini. Pajang ikan lewat menu dropdown di `!museum`.",
                ECON_COLOR_PRIMARY,
            )
        lines = []
        for idx, (uid, st) in enumerate(ranking[:10], start=1):
            name = _resolve_lb_user_name(guild, uid)
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{name}** — **{format_cash(st['val'])}**\n"
                f"　└ Koleksi: **{st['qty']} ikan** • Likes: **❤️ {st['likes']}**"
            )
        author_rank = next((i for i, (u, _) in enumerate(ranking, 1) if u == author.id), None)
        embed = make_econ_embed(
            f"🏛️ LEADERBOARD {scope_icon} {scope_tag} • TOP 10 MUSEUM",
            "\n\n".join(lines),
            ECON_COLOR_PRIMARY,
        )
        if author_rank:
            embed.add_field(name="◈ Peringkat Museummu", value=f"Rank **#{author_rank}** • **{format_cash(stats[author.id]['val'])}**", inline=False)
        embed.set_footer(text=f"ΛΞTHERBØT • {scope_tag} MUSEUM LEADERBOARD")
        return embed

    if tab == "streak":
        with get_db() as db:
            rows = db.execute(
                """SELECT user1_id, user2_id, streak_count, freeze_count
                FROM pair_streaks WHERE guild_id = ? AND streak_count > 0
                ORDER BY streak_count DESC LIMIT 10""",
                (str(guild.id) if guild else "",),
            ).fetchall()
        if not rows:
            return make_econ_embed(
                f"🔥 LEADERBOARD {scope_icon} {scope_tag} • PAIR STREAK",
                "Belum ada Pair Streak aktif di server ini.",
                ECON_COLOR_PRIMARY,
            )
        lines = []
        for idx, r in enumerate(rows, start=1):
            u1, u2 = int(r["user1_id"]), int(r["user2_id"])
            n1 = _resolve_lb_user_name(guild, u1)[:14]
            n2 = _resolve_lb_user_name(guild, u2)[:14]
            cnt = int(r["streak_count"] or 0)
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{n1}** × **{n2}** — **{cnt} hari**\n"
                f"　└ Freeze tersisa: **🧊 {int(r['freeze_count'] or 0)}**"
            )
        embed = make_econ_embed(
            f"🔥 LEADERBOARD {scope_icon} {scope_tag} • TOP 10 STREAK",
            "\n\n".join(lines),
            ECON_COLOR_PRIMARY,
        )
        embed.set_footer(text=f"ΛΞTHERBØT • {scope_tag} STREAK LEADERBOARD")
        return embed

    if tab == "couple":
        with get_db() as db:
            rows = db.execute("SELECT user_id, partner_id, married_at, ring_key FROM marriages").fetchall()

        seen_pairs = set()
        couples = []
        for row in rows:
            u1, u2 = int(row["user_id"]), int(row["partner_id"])
            pair = tuple(sorted((u1, u2)))
            if dev_uid in pair:
                continue
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            if is_server and (guild.get_member(pair[0]) is None and guild.get_member(pair[1]) is None):
                continue
            r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
            ring = MARRIAGE_RINGS[r_key]
            couples.append((pair[0], pair[1], r_key, ring, row["married_at"]))

        couples.sort(key=lambda item: (item[3]["price"], item[4]), reverse=True)
        couples = couples[:10]
        if not couples:
            return make_econ_embed(
                f"💑 LEADERBOARD {scope_icon} {scope_tag} • TOP COUPLE",
                f"Belum ada pasangan menikah di mode **{scope_tag}**.",
                ECON_COLOR_ACCENT,
            )

        lines = []
        for idx, (u1, u2, r_key, ring, _) in enumerate(couples, start=1):
            n1 = _resolve_lb_user_name(guild, u1)
            n2 = _resolve_lb_user_name(guild, u2)
            rank_icon = medals[idx - 1] if idx <= 3 else f"`#{idx}`"
            lines.append(
                f"{rank_icon} **{n1}** ❤️ **{n2}**\n"
                f"　└ {get_ring_display_emoji(r_key)} {ring['name']}"
            )
        embed = make_econ_embed(
            f"💑 LEADERBOARD {scope_icon} {scope_tag} • TOP COUPLE",
            "\n\n".join(lines),
            ECON_COLOR_ACCENT,
        )
        embed.set_footer(text=f"ΛΞTHERBØT • {scope_tag} COUPLE LEADERBOARD")
        return embed

    # Default: voice
    with get_db() as db:
        rows = db.execute("SELECT user_id, voice_seconds FROM members").fetchall()

    ranking = []
    for row in rows:
        uid = int(row["user_id"])
        if uid == dev_uid:
            continue
        if is_server:
            member = guild.get_member(uid)
            if member is None or member.bot:
                continue
            total = get_voice_total(uid, guild.id)
            name = discord.utils.escape_markdown(member.display_name)
        else:
            user = (guild.get_member(uid) if guild else None) or bot.get_user(uid)
            if user and user.bot:
                continue
            total = int(row["voice_seconds"])
            name = discord.utils.escape_markdown(user.display_name) if user else f"User #{uid}"
        ranking.append((uid, name, calculate_level(total), total))

    ranking.sort(key=lambda item: (item[2], item[3]), reverse=True)
    author_rank = next((idx for idx, item in enumerate(ranking, start=1) if item[0] == author.id), None)
    top_ranking = ranking[:10]

    if not top_ranking:
        return discord.Embed(
            title=f"🎙️ LEADERBOARD {scope_icon} {scope_tag} • VOICE ACTIVITY",
            description=f"Belum ada data voice leaderboard di mode **{scope_tag}**.",
            color=discord.Color.gold()
        )

    lines = []
    for index, (uid, name, level, total) in enumerate(top_ranking, start=1):
        rank = medals[index - 1] if index <= 3 else f"`#{index}`"
        lines.append(
            f"{rank} **{name}**\n"
            f"　└ Level **{level}** • {format_time(total)}"
        )

    embed = discord.Embed(
        title=f"🎙️ LEADERBOARD {scope_icon} {scope_tag} • TOP 10 VOICE",
        description="\n\n".join(lines),
        color=discord.Color.gold()
    )
    if author_rank is not None:
        my_total = get_voice_total(author.id, guild.id) if is_server else ranking[author_rank - 1][3]
        embed.add_field(
            name=f"◈ Peringkatmu ({scope_tag})",
            value=f"Rank **#{author_rank}** • Level **{calculate_level(my_total)}** ({format_time(my_total)})",
            inline=False
        )
    embed.set_footer(text=f"TOP 10 {scope_tag} VOICE • ΛΞTHERBØT")
    return embed




async def _build_leaderboard_payload(
    guild: discord.Guild | None,
    author: discord.abc.User,
    tab: str = "voice",
    scope: str = "server",
) -> tuple[discord.Embed, discord.File | None]:
    """Bangun embed + file GIF Podium 3D untuk tab Voice, AETH Cash, Couple, Clan, Museum, Streak, dan Donasi."""
    if tab == "donation":
        try:
            from donation.discord_ui import _build_dashboard_embed
            return _build_dashboard_embed(guild, tab="leaderboard"), None
        except Exception:
            logger.exception("Leaderboard donation tab error")
            em = discord.Embed(
                title="💖 TOP DONATUR • DONATION NEXUS",
                description="Leaderboard donasi sementara tidak tersedia. Gunakan `/donation` untuk mengecek langsung.",
                color=ECON_COLOR_ACCENT,
                timestamp=now_utc(),
            )
            return em, None
    from streak_emojis import build_universal_podium_file, _compact_num
    dev_uid = int(OWNER_USER_ID)
    embed = _build_leaderboard_embed(guild, author, tab, "server")
    is_server = (guild is not None)
    scope_tag = "SERVER"
    subtitle = f"LEADERBOARD • {guild.name[:20] if is_server else 'SERVER'}"
    fname = f"leaderboard_{tab}.gif"

    items: list[dict] = []
    title = "Top Voice"
    accent = (45, 212, 191)
    highest_text = "0"
    highest_label = "HIGHEST"
    your_rank_text = "—"
    your_rank_label = "YOUR RANK"

    if tab == "cash":
        title = "Top AETH Cash"
        accent = (55, 210, 140)
        highest_label = "TOP CASH"
        with get_db() as db:
            rows = db.execute(
                "SELECT user_id, wallet, bank, (wallet + bank) AS total FROM economy_accounts WHERE (wallet + bank) > 0 ORDER BY total DESC, wallet DESC"
            ).fetchall()
        ranking = []
        for row in rows:
            uid = int(row["user_id"])
            if uid == dev_uid:
                continue
            if is_server and guild.get_member(uid) is None:
                continue
            ranking.append((uid, int(row["wallet"]), int(row["bank"]), int(row["total"])))
        rk = next((i for i, x in enumerate(ranking, 1) if x[0] == author.id), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if ranking:
            highest_text = _compact_num(ranking[0][3])
        for uid, w, b, tot in ranking[:10]:
            items.append({
                "uid": uid,
                "label": _resolve_lb_user_name(guild, uid),
                "val_text": _compact_num(tot),
                "meta": f"W:{_compact_num(w)} • B:{_compact_num(b)}",
                "color": (55, 210, 140),
            })

    elif tab == "clan":
        title = "Top Clan"
        accent = (129, 140, 248)
        highest_label = "TOP CLAN KAS"
        your_rank_label = "YOUR CLAN"
        with get_db() as db:
            rows = db.execute(
                """SELECT c.id, c.tag, c.name, c.bank_balance,
                (SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id = c.id) AS m_cnt
                FROM clans c WHERE c.guild_id = ?
                ORDER BY c.bank_balance DESC, m_cnt DESC LIMIT 10""",
                (str(guild.id) if guild else "",),
            ).fetchall()
            my_clan = db.execute("SELECT clan_id FROM clan_members WHERE user_id = ? AND guild_id = ?", (str(author.id), str(guild.id) if guild else "")).fetchone()
        my_cid = int(my_clan["clan_id"]) if my_clan else None
        rk = next((i for i, r in enumerate(rows, 1) if my_cid and int(r["id"]) == my_cid), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if rows:
            highest_text = _compact_num(int(rows[0]["bank_balance"] or 0))
        for r in rows[:10]:
            bal = int(r["bank_balance"] or 0)
            items.append({
                "uid": int(r["id"]),
                "label": f"[{r['tag']}] {r['name']}"[:20],
                "val_text": _compact_num(bal),
                "meta": f"{int(r['m_cnt'] or 0)} ANGGOTA",
                "color": (129, 140, 248),
            })

    elif tab == "museum":
        title = "Top Museum"
        accent = (192, 132, 252)
        highest_label = "TOP MUSEUM"
        with get_db() as db:
            rows = db.execute("SELECT user_id, fish_key, qty FROM user_fish_museum WHERE qty > 0").fetchall()
            like_rows = db.execute("SELECT target_user_id, COUNT(*) AS cnt FROM user_museum_likes GROUP BY target_user_id").fetchall()
        likes_map = {str(r["target_user_id"]): int(r["cnt"] or 0) for r in like_rows}
        stats: dict[int, dict] = {}
        for r in rows:
            uid = int(r["user_id"])
            if uid == dev_uid:
                continue
            if is_server and guild.get_member(uid) is None:
                continue
            q = int(r["qty"] or 0)
            price = int(FISH_SPECIES.get(r["fish_key"], {}).get("price", 0))
            st = stats.setdefault(uid, {"val": 0, "qty": 0, "likes": likes_map.get(str(uid), 0)})
            st["val"] += price * q
            st["qty"] += q
        ranking = sorted(stats.items(), key=lambda kv: (kv[1]["val"], kv[1]["likes"], kv[1]["qty"]), reverse=True)
        rk = next((i for i, (u, _) in enumerate(ranking, 1) if u == author.id), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if ranking:
            highest_text = _compact_num(ranking[0][1]["val"])
        for uid, st in ranking[:10]:
            items.append({
                "uid": uid,
                "label": _resolve_lb_user_name(guild, uid),
                "val_text": _compact_num(st["val"]),
                "meta": f"{st['qty']} IKAN • {st['likes']} LIKES",
                "color": (192, 132, 252),
            })

    elif tab == "streak":
        title = "Top Streak"
        accent = (251, 146, 60)
        highest_label = "TOP STREAK"
        your_rank_label = "YOUR STREAK"
        with get_db() as db:
            rows = db.execute(
                """SELECT user1_id, user2_id, streak_count, freeze_count
                FROM pair_streaks WHERE guild_id = ? AND streak_count > 0
                ORDER BY streak_count DESC LIMIT 10""",
                (str(guild.id) if guild else "",),
            ).fetchall()
        rk = next((i for i, r in enumerate(rows, 1) if author.id in (int(r["user1_id"]), int(r["user2_id"]))), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if rows:
            highest_text = f"{int(rows[0]['streak_count'])}H"
        for r in rows[:10]:
            u1, u2 = int(r["user1_id"]), int(r["user2_id"])
            n1 = _resolve_lb_user_name(guild, u1)[:12]
            n2 = _resolve_lb_user_name(guild, u2)[:12]
            cnt = int(r["streak_count"] or 0)
            items.append({
                "u1_id": u1,
                "u2_id": u2,
                "label": f"{n1} × {n2}",
                "val_text": f"{cnt} HARI",
                "meta": f"FREEZE: {int(r['freeze_count'] or 0)}",
                "color": (251, 146, 60),
            })

    elif tab == "couple":
        title = "Top Couple"
        accent = (245, 85, 165)
        highest_label = "TOP RING"
        your_rank_label = "YOUR COUPLE"
        with get_db() as db:
            rows = db.execute("SELECT user_id, partner_id, married_at, ring_key FROM marriages").fetchall()
        seen_pairs = set()
        couples = []
        for row in rows:
            u1, u2 = int(row["user_id"]), int(row["partner_id"])
            pair = tuple(sorted((u1, u2)))
            if dev_uid in pair:
                continue
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            if is_server and (guild.get_member(pair[0]) is None and guild.get_member(pair[1]) is None):
                continue
            r_key = row["ring_key"] if "ring_key" in row.keys() and row["ring_key"] in MARRIAGE_RINGS else "silver"
            ring = MARRIAGE_RINGS[r_key]
            couples.append((pair[0], pair[1], r_key, ring, row["married_at"]))
        couples.sort(key=lambda it: (it[3]["price"], it[4]), reverse=True)
        rk = next((i for i, it in enumerate(couples, 1) if author.id in (it[0], it[1])), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if couples:
            highest_text = couples[0][2].upper()
        for u1, u2, r_key, ring, _ in couples[:10]:
            n1 = _resolve_lb_user_name(guild, u1)[:14]
            n2 = _resolve_lb_user_name(guild, u2)[:14]
            items.append({
                "u1_id": u1,
                "u2_id": u2,
                "label": f"{n1} & {n2}",
                "val_text": _compact_num(ring["price"]),
                "meta": ring["name"].replace(" Ring", ""),
                "color": (245, 85, 165),
            })

    else:
        title = "Top Voice"
        accent = (250, 185, 55)
        highest_label = "TOP LEVEL"
        with get_db() as db:
            rows = db.execute("SELECT user_id, voice_seconds FROM members").fetchall()
        ranking = []
        for row in rows:
            uid = int(row["user_id"])
            if uid == dev_uid:
                continue
            if is_server:
                mem = guild.get_member(uid)
                if mem is None or mem.bot:
                    continue
                tot = get_voice_total(uid, guild.id)
                nm = discord.utils.escape_markdown(mem.display_name)
            else:
                usr = (guild.get_member(uid) if guild else None) or bot.get_user(uid)
                if usr and usr.bot:
                    continue
                tot = int(row["voice_seconds"])
                nm = discord.utils.escape_markdown(usr.display_name) if usr else f"User #{uid}"
            ranking.append((uid, nm, calculate_level(tot), tot))
        ranking.sort(key=lambda it: (it[2], it[3]), reverse=True)
        rk = next((i for i, it in enumerate(ranking, 1) if it[0] == author.id), None)
        your_rank_text = f"#{rk}" if rk else "—"
        if ranking:
            highest_text = f"Lv.{ranking[0][2]}"
        for uid, nm, lvl, tot in ranking[:10]:
            hrs = tot // 3600
            mins = (tot % 3600) // 60
            items.append({
                "uid": uid,
                "label": nm,
                "val_text": f"Lv.{lvl}",
                "meta": f"{hrs}J {mins}M VOICE",
                "color": (250, 185, 55),
            })

    if not items:
        return embed, None

    podium_file = await build_universal_podium_file(
        guild,
        bot,
        title,
        f"{subtitle} ({scope_tag})",
        tab,
        items,
        filename=fname,
        accent_rgb=accent,
        highest_text=highest_text,
        highest_label=highest_label,
        your_rank_text=your_rank_text,
        your_rank_label=your_rank_label,
    )
    if podium_file:
        embed.set_image(url=f"attachment://{fname}")
    return embed, podium_file


class LeaderboardTabButton(discord.ui.Button):
    def __init__(self, tab_key: str, label: str, emoji: str, active_tab: str, active_scope: str, guild: discord.Guild | None, row: int = 0):
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.primary if tab_key == active_tab else discord.ButtonStyle.secondary,
            row=row,
        )
        self.tab_key = tab_key
        self.active_scope = active_scope
        self.guild = guild

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        embed, podium_file = await _build_leaderboard_payload(self.guild, interaction.user, self.tab_key, self.active_scope)
        new_view = LeaderboardView(self.guild, self.tab_key, self.active_scope)
        new_view.message = interaction.message
        await interaction.edit_original_response(embed=embed, attachments=[podium_file] if podium_file else [], view=new_view)


class LeaderboardScopeButton(discord.ui.Button):
    def __init__(self, scope_key: str, label: str, emoji: str, active_tab: str, active_scope: str, guild: discord.Guild | None):
        super().__init__(
            label=label,
            emoji=emoji,
            style=discord.ButtonStyle.success if scope_key == active_scope else discord.ButtonStyle.secondary,
            row=1,
        )
        self.scope_key = scope_key
        self.active_tab = active_tab
        self.guild = guild

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        embed, podium_file = await _build_leaderboard_payload(self.guild, interaction.user, self.active_tab, self.scope_key)
        new_view = LeaderboardView(self.guild, self.active_tab, self.scope_key)
        new_view.message = interaction.message
        await interaction.edit_original_response(embed=embed, attachments=[podium_file] if podium_file else [], view=new_view)


class LeaderboardView(discord.ui.View):
    async def on_timeout(self):
        await disable_view_on_timeout(self)

    def __init__(self, guild: discord.Guild | None, active_tab: str = "voice", active_scope: str = "server"):
        super().__init__(timeout=180)
        self.message: discord.Message | None = None
        tabs = [
            ("voice", "Voice", "🎙️", 0),
            ("cash", "AETH Cash", "💎", 0),
            ("couple", "Couple", "💑", 0),
            ("clan", "Clan", "🛡️", 1),
            ("museum", "Museum", "🏛️", 1),
            ("streak", "Streak", "🔥", 1),
            ("donation", "Donasi", "💖", 1),
        ]
        for key, label, emoji, r_idx in tabs:
            self.add_item(LeaderboardTabButton(key, label, emoji, active_tab, active_scope, guild, row=r_idx))



@bot.command(name="leaderboard", aliases=["lb", "top"])
async def leaderboard(ctx):
    """Tampilkan leaderboard interaktif Server (Voice, AETH Cash, Couple) dengan Podium 3D."""
    if ctx.guild is None:
        return await ctx.send("Perintah `!leaderboard` hanya dapat digunakan di dalam server.")
    embed, podium_file = await _build_leaderboard_payload(ctx.guild, ctx.author, "voice", "server")
    view = LeaderboardView(ctx.guild, "voice", "server")
    if podium_file:
        return await ctx.send(embed=embed, file=podium_file, view=view)
    await ctx.send(embed=embed, view=view)

@bot.command(name="voicetime")
async def voicetime(ctx, member: discord.Member = None):
    if is_dev_private(ctx.author, member or ctx.author):
        return await send_dev_private_notice(ctx)
    if ctx.guild is None:
        return

    member = member or ctx.author
    total = get_voice_total(member.id, ctx.guild.id)

    embed = discord.Embed(
        title="🎧 VOICE ACTIVITY",
        description=(
            f"**{discord.utils.escape_markdown(member.display_name)}** "
            f"memiliki saldo Voice Time **{format_time(total)}**."
        ),
        color=discord.Color.teal()
    )

    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text="ΛΞTHERBØT • VOICE TRACKER")

    await ctx.send(embed=embed)



# =========================================
# LEVEL REWARDS COMMANDS
# =========================================

@bot.group(name="levelreward", aliases=["lr"], invoke_without_command=True)
async def levelreward(ctx):
    '''Lihat bonus AETH Cash dan auto-role per level.'''
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya tersedia di server.")

    with get_db() as db:
        rows = db.execute(
            "SELECT level, role_id FROM level_role_rewards WHERE guild_id = ? ORDER BY level ASC",
            (str(ctx.guild.id),)
        ).fetchall()

    embed = make_econ_embed(
        "✨ LEVEL REWARDS",
        (
            "Setiap naik level dari aktivitas voice, kamu otomatis mendapatkan **AETH Cash**!\n"
            "• Rumus Bonus: `200 + (Level × 50)` AETH Cash (maksimal `5.000` per level)\n"
            "• Contoh: Lv.2 = `300`, Lv.5 = `450`, Lv.10 = `700`"
        ),
        color=ECON_COLOR_ACCENT
    )

    if rows:
        role_lines = []
        for r in rows:
            role = ctx.guild.get_role(int(r["role_id"]))
            role_txt = role.mention if role else f"`Role tidak ditemukan ({r['role_id']})`"
            role_lines.append(f"• **Level {r['level']}** → {role_txt}")
        _achunks, _acur, _alen = [], [], 0
        for _al in role_lines:
            _aa = len(_al) + (1 if _acur else 0)
            if _acur and _alen + _aa > 950:
                _achunks.append("\n".join(_acur)); _acur = [_al]; _alen = len(_al)
            else:
                _acur.append(_al); _alen += _aa
        if _acur:
            _achunks.append("\n".join(_acur))
        for _ai, _av in enumerate(_achunks, 1):
            embed.add_field(name=("🏅 Auto-Role Server Ini" if len(_achunks) == 1 else f"🏅 Auto-Role Server Ini ({_ai}/{len(_achunks)})"), value=_av, inline=False)
    else:
        embed.add_field(
            name="🏅 Auto-Role Server Ini",
            value="Belum ada auto-role yang diatur.\nAdmin bisa menambahkannya dengan `!levelreward set <level> <@role>`.",
            inline=False
        )
    await ctx.send(embed=embed)


@levelreward.command(name="set")
@commands.has_permissions(administrator=True)
async def levelreward_set(ctx, level: int, role: discord.Role):
    '''Atur auto-role untuk level tertentu (Admin).'''
    if level < 2 or level > 500:
        return await ctx.send(embed=make_econ_embed("❌ LEVEL TIDAK VALID", "Level harus antara `2` sampai `500`.", ECON_COLOR_ERROR))
    if role.is_default() or role.managed:
        return await ctx.send(embed=make_econ_embed("❌ ROLE TIDAK VALID", "Pilih role biasa yang dapat dikelola bot.", ECON_COLOR_ERROR))

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO level_role_rewards (guild_id, level, role_id, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, level) DO UPDATE SET
                role_id = excluded.role_id,
                created_at = excluded.created_at""",
            (str(ctx.guild.id), level, str(role.id), now_iso)
        )

    embed = make_econ_embed(
        "✅ AUTO-ROLE TERSIMPAN",
        f"Member yang mencapai **Level {level}** akan otomatis mendapatkan role {role.mention}.",
        color=ECON_COLOR_ACCENT
    )
    await ctx.send(embed=embed)


@levelreward.command(name="remove", aliases=["del", "hapus"])
@commands.has_permissions(administrator=True)
async def levelreward_remove(ctx, level: int):
    '''Hapus auto-role pada level tertentu (Admin).'''
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM level_role_rewards WHERE guild_id = ? AND level = ?",
            (str(ctx.guild.id), level)
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Tidak ada auto-role di **Level {level}**.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ AUTO-ROLE DIHAPUS", f"Auto-role untuk **Level {level}** telah dihapus.", ECON_COLOR_ACCENT))


# =========================================
# TICKET SYSTEM (CONFIGURABLE HANDLERS)
# =========================================

def _parse_id_csv(raw: str) -> list[int]:
    if not raw:
        return []
    return [int(x) for x in raw.split(",") if x.strip().isdigit()]


def _format_id_csv(ids: list[int]) -> str:
    seen = []
    for i in ids:
        if i not in seen:
            seen.append(i)
    return ",".join(str(i) for i in seen)


def _get_ticket_config(config_id: int) -> dict | None:
    with get_db() as db:
        row = db.execute("SELECT * FROM ticket_configs WHERE id = ?", (config_id,)).fetchone()
    return dict(row) if row else None


def _is_ticket_handler(member: discord.Member, config: dict | None) -> bool:
    if member.guild_permissions.administrator:
        return True
    if not config:
        return False
    h_users = _parse_id_csv(config.get("handler_user_ids", ""))
    if member.id in h_users:
        return True
    h_roles = set(_parse_id_csv(config.get("handler_role_ids", "")))
    return any(r.id in h_roles for r in member.roles)


def _format_handler_mentions(guild: discord.Guild, config: dict) -> str:
    mentions = []
    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        m = guild.get_member(uid)
        mentions.append(m.mention if m else f"<@{uid}>")
    for rid in _parse_id_csv(config.get("handler_role_ids", "")):
        r = guild.get_role(rid)
        mentions.append(r.mention if r else f"<@&{rid}>")
    return " ".join(mentions) if mentions else "Server Admin"



def _get_ticket_guild_settings(guild_id: int) -> dict:
    with get_db() as db:
        row = db.execute(
            "SELECT transcript_channel_id, testimonial_channel_id FROM ticket_guild_settings WHERE guild_id = ?",
            (str(guild_id),)
        ).fetchone()
    if not row:
        return {"transcript_channel_id": None, "testimonial_channel_id": None}
    return dict(row)


class TicketTestimonialModal(discord.ui.Modal, title="⭐ Kirim Testimoni Order"):
    def __init__(self, guild_id: int, ticket_id: int):
        super().__init__()
        self.guild_id = guild_id
        self.ticket_id = ticket_id
        self.rating_input = discord.ui.TextInput(
            label="Rating (1 sampai 5)",
            placeholder="Contoh: 5",
            required=True,
            max_length=1
        )
        self.review_input = discord.ui.TextInput(
            label="Testimoni / Ulasan Anda",
            style=discord.TextStyle.paragraph,
            placeholder="Pelayanan cepat dan amanah...",
            required=True,
            max_length=500
        )
        self.add_item(self.rating_input)
        self.add_item(self.review_input)

    async def on_submit(self, interaction: discord.Interaction):
        raw_rating = self.rating_input.value.strip()
        if not raw_rating.isdigit() or not (1 <= int(raw_rating) <= 5):
            return await interaction.response.send_message(
                "Rating harus berupa angka `1` sampai `5`.",
                ephemeral=True
            )
        rating = int(raw_rating)
        stars = "⭐" * rating + "☆" * (5 - rating)
        guild = bot.get_guild(self.guild_id)
        if guild is None:
            return await interaction.response.send_message("Server tidak ditemukan.", ephemeral=True)

        g_settings = _get_ticket_guild_settings(self.guild_id)
        testi_ch_id = g_settings.get("testimonial_channel_id")
        if not testi_ch_id:
            return await interaction.response.send_message("Channel testimoni belum diatur oleh admin.", ephemeral=True)
        testi_ch = guild.get_channel(int(testi_ch_id))
        if testi_ch is None:
            return await interaction.response.send_message("Channel testimoni tidak ditemukan.", ephemeral=True)

        with get_db_immediate() as db:
            t_row = db.execute("SELECT reviewed, config_id FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
            if t_row and int(t_row["reviewed"]) == 1:
                return await interaction.response.send_message("Kamu sudah mengirim testimoni untuk ticket ini.", ephemeral=True)
            db.execute("UPDATE tickets SET reviewed = 1 WHERE id = ?", (self.ticket_id,))

        cfg = _get_ticket_config(int(t_row["config_id"])) if t_row else None
        cat_label = cfg["label"] if cfg else "Order"

        embed = make_econ_embed(
            f"⭐ TESTIMONI BARU • {cat_label.upper()}",
            f"**Rating:** {stars} (`{rating}/5`)\n\n> {self.review_input.value.strip()}",
            color=ECON_COLOR_ACCENT
        )
        embed.add_field(name="Pembeli", value=interaction.user.mention, inline=True)
        embed.add_field(name="Ticket", value=f"`#{self.ticket_id}`", inline=True)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.set_footer(text="ΛΞTHERBØT • Verified Customer Review")

        await testi_ch.send(embed=embed)
        await interaction.response.send_message("✅ Terima kasih! Testimoni kamu sudah dikirim.", ephemeral=True)


class TicketTestimonialButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:review:(?P<guild_id>\d+):(?P<ticket_id>\d+)"
):
    def __init__(self, guild_id: int, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="⭐ Beri Testimoni",
                style=discord.ButtonStyle.primary,
                custom_id=f"aetherbot_ticket:review:{guild_id}:{ticket_id}"
            )
        )
        self.guild_id = guild_id
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("guild_id")), int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        with get_db() as db:
            t_row = db.execute("SELECT reviewed FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if t_row and int(t_row["reviewed"]) == 1:
            return await interaction.response.send_message("Kamu sudah mengirim testimoni untuk ticket ini.", ephemeral=True)
        await interaction.response.send_modal(TicketTestimonialModal(self.guild_id, self.ticket_id))


async def _finalize_close_ticket(guild: discord.Guild, channel: discord.TextChannel, closer: discord.Member, t_row: dict):
    ticket_id = int(t_row["id"])
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE tickets SET status = 'closed', closed_at = ?, closed_by = ? WHERE id = ?",
            (now_iso, str(closer.id), ticket_id)
        )

    g_settings = _get_ticket_guild_settings(guild.id)
    trans_ch_id = g_settings.get("transcript_channel_id")
    testi_ch_id = g_settings.get("testimonial_channel_id")

    if trans_ch_id:
        trans_ch = guild.get_channel(int(trans_ch_id))
        if trans_ch is not None:
            try:
                lines = [
                    f"=== ΛΞTHERBØT TICKET TRANSCRIPT #{ticket_id} ===",
                    f"Server   : {guild.name}",
                    f"Channel  : #{channel.name}",
                    f"Opener   : {t_row['opener_id']}",
                    f"Claimed  : {(t_row['claimed_by'] if 'claimed_by' in t_row.keys() else None) or '-'}",
                    f"ClosedBy : {closer} ({closer.id})",
                    "=" * 48,
                    ""
                ]
                msg_count = 0
                async for m in channel.history(limit=500, oldest_first=True):
                    ts_str = m.created_at.astimezone(JAKARTA).strftime("%Y-%m-%d %H:%M:%S")
                    content = m.content or ("[Embed/Attachment]" if (m.embeds or m.attachments) else "")
                    lines.append(f"[{ts_str}] {m.author.display_name} (@{m.author.name}): {content}")
                    for att in m.attachments:
                        lines.append(f"    [Attachment] {att.url}")
                    msg_count += 1

                buf = io.BytesIO("\n".join(lines).encode("utf-8"))
                buf.seek(0)
                t_embed = make_econ_embed(
                    f"📄 TRANSCRIPT TICKET #{ticket_id}",
                    (
                        f"• **Pembuka:** <@{t_row['opener_id']}>\n"
                        f"• **Ditutup oleh:** {closer.mention}\n"
                        f"• **Total Pesan:** {msg_count} pesan"
                    ),
                    color=ECON_COLOR_PRIMARY
                )
                await trans_ch.send(
                    embed=t_embed,
                    file=discord.File(buf, filename=f"transcript-ticket-{ticket_id}.txt")
                )
            except Exception:
                logger.exception("Failed saving transcript for ticket #%s", ticket_id)

    if testi_ch_id:
        opener = guild.get_member(int(t_row["opener_id"]))
        if opener and not opener.bot:
            try:
                dm_embed = make_econ_embed(
                    f"⭐ TERIMA KASIH • TICKET #{ticket_id}",
                    (
                        f"Ticket kamu di **{guild.name}** telah selesai.\n"
                        "Jika berkenan, klik tombol di bawah untuk memberikan rating & testimoni!"
                    ),
                    color=ECON_COLOR_ACCENT
                )
                dm_view = discord.ui.View(timeout=None)
                dm_view.add_item(TicketTestimonialButton(guild.id, ticket_id))
                await opener.send(embed=dm_embed, view=dm_view)
            except (discord.Forbidden, discord.HTTPException):
                pass

    await asyncio.sleep(5)
    try:
        await channel.delete(reason=f"Ticket #{ticket_id} ditutup oleh {closer}")
    except discord.HTTPException:
        pass


class TicketCloseButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:close:(?P<ticket_id>\d+)"
):
    def __init__(self, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="🔒 Tutup Ticket",
                style=discord.ButtonStyle.danger,
                custom_id=f"aetherbot_ticket:close:{ticket_id}"
            )
        )
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            t_row = db.execute("SELECT * FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if not t_row:
            return await interaction.response.send_message("Data ticket tidak ditemukan.", ephemeral=True)

        config = _get_ticket_config(int(t_row["config_id"]))
        is_opener = interaction.user.id == int(t_row["opener_id"])
        if not (is_opener or _is_ticket_handler(interaction.user, config)):
            return await interaction.response.send_message(
                "Hanya pembuat ticket, petugas handler, atau Admin yang bisa menutup ticket ini.",
                ephemeral=True
            )

        await interaction.response.send_message(
            embed=make_econ_embed(
                "🔒 TICKET DITUTUP",
                f"Ticket ditutup oleh {interaction.user.mention}. Menyimpan transcript & menghapus channel dalam **5 detik**...",
                color=ECON_COLOR_ERROR
            )
        )
        await _finalize_close_ticket(interaction.guild, interaction.channel, interaction.user, dict(t_row))


class TicketClaimButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:claim:(?P<ticket_id>\d+)"
):
    def __init__(self, ticket_id: int):
        super().__init__(
            discord.ui.Button(
                label="✋ Ambil Ticket",
                style=discord.ButtonStyle.primary,
                custom_id=f"aetherbot_ticket:claim:{ticket_id}"
            )
        )
        self.ticket_id = ticket_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("ticket_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            t_row = db.execute("SELECT * FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()
        if not t_row:
            return await interaction.response.send_message("Data ticket tidak ditemukan.", ephemeral=True)

        config = _get_ticket_config(int(t_row["config_id"]))
        if not _is_ticket_handler(interaction.user, config):
            return await interaction.response.send_message(
                "Hanya petugas handler yang ditunjuk atau Admin yang bisa mengambil ticket ini.",
                ephemeral=True
            )

        with get_db_immediate() as db:
            db.execute(
                "UPDATE tickets SET claimed_by = ? WHERE id = ?",
                (str(interaction.user.id), self.ticket_id)
            )

        await interaction.response.send_message(
            embed=make_econ_embed(
                "✋ TICKET DIAMBIL",
                f"Ticket ini sekarang ditangani oleh {interaction.user.mention}.",
                color=ECON_COLOR_ACCENT
            )
        )


class TicketOpenButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_ticket:open:(?P<config_id>\d+)"
):
    def __init__(self, config_id: int, label: str = "Buat Ticket"):
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                emoji="🎫",
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_ticket:open:{config_id}"
            )
        )
        self.config_id = config_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("config_id")), label=item.label or "Buat Ticket")

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        guild = interaction.guild
        config = _get_ticket_config(self.config_id)
        if not config or int(config["guild_id"]) != guild.id:
            return await interaction.response.send_message(
                "Konfigurasi ticket ini sudah tidak tersedia.",
                ephemeral=True
            )

        if int(config.get("form_enabled", 0)) == 1:
            return await interaction.response.send_modal(TicketOrderModal(config))

        await interaction.response.defer(ephemeral=True)
        await _create_ticket_channel(interaction, config, order_details=None)


class TicketOrderModal(discord.ui.Modal):
    def __init__(self, config: dict):
        super().__init__(title=f"Form Order • {config['label']}"[:45])
        self.config = config
        self.account_input = discord.ui.TextInput(
            label="Username / Nama Akun",
            placeholder="Contoh: @username_roblox (Display Name)",
            required=True,
            max_length=100
        )
        self.amount_input = discord.ui.TextInput(
            label="Jumlah / Item yang Dipesan",
            placeholder="Contoh: 500 Robux / Paket 1 Bulan",
            required=True,
            max_length=120
        )
        self.payment_input = discord.ui.TextInput(
            label="Metode Pembayaran",
            placeholder="Contoh: QRIS / DANA / GoPay / BCA",
            required=True,
            max_length=80
        )
        self.notes_input = discord.ui.TextInput(
            label="Catatan Tambahan (Opsional)",
            style=discord.TextStyle.paragraph,
            placeholder="Tambahkan catatan jika ada...",
            required=False,
            max_length=400
        )
        self.add_item(self.account_input)
        self.add_item(self.amount_input)
        self.add_item(self.payment_input)
        self.add_item(self.notes_input)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        details = {
            "akun": self.account_input.value.strip(),
            "jumlah": self.amount_input.value.strip(),
            "metode": self.payment_input.value.strip(),
            "catatan": self.notes_input.value.strip() or "-",
        }
        await _create_ticket_channel(interaction, self.config, order_details=details)


async def _create_ticket_channel(interaction: discord.Interaction, config: dict, order_details: dict | None = None):
    guild = interaction.guild
    member = interaction.user
    config_id = int(config["id"])

    # Cek apakah user masih punya ticket open untuk config ini
    with get_db() as db:
        existing_rows = db.execute(
            """SELECT id, channel_id FROM tickets
            WHERE guild_id = ? AND config_id = ? AND opener_id = ? AND status = 'open'""",
            (str(guild.id), config_id, str(member.id))
        ).fetchall()

    for er in existing_rows:
        ch = guild.get_channel(int(er["channel_id"]))
        if ch is not None:
            return await interaction.followup.send(
                f"Kamu sudah memiliki ticket aktif untuk kategori ini: {ch.mention}",
                ephemeral=True
            )
        with get_db_immediate() as db:
            db.execute("UPDATE tickets SET status = 'closed' WHERE id = ?", (er["id"],))

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True,
            read_message_history=True, attach_files=True, embed_links=True
        ),
        member: discord.PermissionOverwrite(
            view_channel=True, send_messages=True,
            read_message_history=True, attach_files=True, embed_links=True
        ),
    }

    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        h_member = guild.get_member(uid)
        if h_member:
            overwrites[h_member] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True,
                embed_links=True, manage_messages=True
            )

    for rid in _parse_id_csv(config.get("handler_role_ids", "")):
        h_role = guild.get_role(rid)
        if h_role:
            overwrites[h_role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True,
                embed_links=True, manage_messages=True
            )

    category = None
    if config.get("category_id"):
        cat = guild.get_channel(int(config["category_id"]))
        if isinstance(cat, discord.CategoryChannel):
            category = cat

    slug = re.sub(r"[^a-z0-9]+", "-", config["label"].casefold()).strip("-")[:18] or "ticket"
    user_slug = re.sub(r"[^a-z0-9]+", "-", member.name.casefold()).strip("-")[:14] or "user"
    ch_name = f"ticket-{slug}-{user_slug}"

    try:
        ticket_ch = await guild.create_text_channel(
            name=ch_name,
            category=category,
            overwrites=overwrites,
            reason=f"ΛΞTHERBØT Ticket ({config['label']}) oleh {member}"
        )
    except discord.HTTPException as err:
        return await interaction.followup.send(
            f"Gagal membuat channel ticket (pastikan bot punya izin Manage Channels): {err}",
            ephemeral=True
        )

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO tickets
            (guild_id, config_id, channel_id, opener_id, status, created_at)
            VALUES (?, ?, ?, ?, 'open', ?)""",
            (str(guild.id), config_id, str(ticket_ch.id), str(member.id), now_iso)
        )
        ticket_id = cur.lastrowid

    handler_mentions = _format_handler_mentions(guild, config)
    embed = make_econ_embed(
        f"🎫 TICKET #{ticket_id} • {config['label'].upper()}",
        (
            f"Halo {member.mention}!\n\n"
            f"{config['welcome_note']}\n\n"
            f"**Petugas Terkait:** {handler_mentions}"
        ),
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(name="Pembuka Ticket", value=member.mention, inline=True)
    embed.add_field(name="Kategori", value=config["label"], inline=True)

    if order_details:
        embed.add_field(
            name="📋 Detail Form Order",
            value=(
                f"• **Username / Akun:** `{order_details['akun']}`\n"
                f"• **Pesanan:** `{order_details['jumlah']}`\n"
                f"• **Pembayaran:** `{order_details['metode']}`\n"
                f"• **Catatan:** {order_details['catatan']}"
            ),
            inline=False
        )

    embed.set_footer(text="ΛΞTHERBØT • Ticket System")

    ctrl_view = discord.ui.View(timeout=None)
    ctrl_view.add_item(TicketClaimButton(ticket_id))
    ctrl_view.add_item(TicketCloseButton(ticket_id))

    await ticket_ch.send(
        content=f"{member.mention} {handler_mentions}".strip(),
        embed=embed,
        view=ctrl_view,
        allowed_mentions=discord.AllowedMentions(users=True, roles=True)
    )

    for uid in _parse_id_csv(config.get("handler_user_ids", "")):
        h_member = guild.get_member(uid)
        if h_member and not h_member.bot and h_member.id != member.id:
            try:
                dm_desc = (
                    f"**Pembuka:** {member.mention} (`{member.display_name}`)\n"
                    f"**Server:** {guild.name}\n"
                    f"**Channel:** {ticket_ch.mention}"
                )
                if order_details:
                    dm_desc += (
                        f"\n**Akun:** `{order_details['akun']}`\n"
                        f"**Pesanan:** `{order_details['jumlah']}` ({order_details['metode']})"
                    )
                dm_embed = make_econ_embed(
                    f"🔔 TICKET BARU #{ticket_id} • {config['label'].upper()}",
                    dm_desc,
                    color=ECON_COLOR_ACCENT
                )
                await h_member.send(embed=dm_embed)
            except (discord.Forbidden, discord.HTTPException):
                pass

    await interaction.followup.send(
        f"✅ Ticket kamu berhasil dibuat: {ticket_ch.mention}",
        ephemeral=True
    )


@bot.group(name="ticketadmin", aliases=["tadmin"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def ticketadmin(ctx):
    '''Pengaturan Ticket System & siapa petugas handler-nya (Admin).'''
    if ctx.guild is None:
        return
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM ticket_configs WHERE guild_id = ? ORDER BY id ASC",
            (str(ctx.guild.id),)
        ).fetchall()

    embed = make_econ_embed(
        "🎫 ΛΞTHERBØT TICKET ADMIN",
        "Atur kategori ticket dan siapa saja (User/Role) yang otomatis masuk ke channel privat ticket.",
        color=ECON_COLOR_PRIMARY
    )
    if rows:
        for r in rows:
            cfg = dict(r)
            handlers = _format_handler_mentions(ctx.guild, cfg)
            cat_txt = f"<#{cfg['category_id']}>" if cfg["category_id"] else "Tidak ada"
            embed.add_field(
                name=f"ID `{cfg['id']}` — {cfg['label']}",
                value=f"• **Handler Privat:** {handlers}\n• **Category:** {cat_txt}",
                inline=False
            )
    else:
        embed.add_field(
            name="Belum Ada Kategori Ticket",
            value="Buat kategori dulu dengan `!ticketadmin create Order Robux`",
            inline=False
        )

    embed.add_field(
        name="Cara Setup Cepat",
        value=(
            "1. `!ticketadmin create <nama>` — Buat tombol ticket\n"
            "2. `!ticketadmin sethandler <id> @user/@role ...` — Set siapa yang masuk channel privat\n"
            "3. `!ticketadmin category <id> <#category/none>` — (Opsional) Set folder kategori\n"
            "4. `!ticketadmin note <id> <pesan>` — (Opsional) Pesan sambutan di dalam ticket\n"
            "5. `!ticketadmin panel [#channel] [id...]` — Kirim panel tombol ticket\n"
            "6. `!ticketadmin announce <id> [#channel] <judul> | <isi>` — Kirim pengumuman + tombol ticket\n"
            "• Tambahan: `addhandler`, `removehandler`, `delete`"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@ticketadmin.command(name="create")
@commands.has_permissions(administrator=True)
async def ticketadmin_create(ctx, *, label: str):
    '''Buat kategori tombol ticket baru.'''
    clean_label = label.strip()[:40]
    if not clean_label:
        return await ctx.send(embed=make_econ_embed("❌ LABEL KOSONG", "Masukkan nama ticket.", ECON_COLOR_ERROR))

    now_iso = now_utc().isoformat()
    try:
        with get_db_immediate() as db:
            cur = db.execute(
                """INSERT INTO ticket_configs (guild_id, label, created_at, updated_at)
                VALUES (?, ?, ?, ?)""",
                (str(ctx.guild.id), clean_label, now_iso, now_iso)
            )
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        return await ctx.send(embed=make_econ_embed("❌ SUDAH ADA", f"Kategori `{clean_label}` sudah ada di server ini.", ECON_COLOR_ERROR))

    await ctx.send(embed=make_econ_embed(
        "✅ KATEGORI TICKET DIBUAT",
        (
            f"ID: **`{new_id}`** | Label: **{clean_label}**\n\n"
            f"Langkah berikutnya, atur petugasnya:\n"
            f"`!ticketadmin sethandler {new_id} @Seller @RoleStaff`"
        ),
        color=ECON_COLOR_ACCENT
    ))


def _extract_mentions_from_ctx(ctx) -> tuple[list[int], list[int]]:
    u_ids = [m.id for m in ctx.message.mentions]
    r_ids = [r.id for r in ctx.message.role_mentions if not r.is_default()]
    return u_ids, r_ids


@ticketadmin.command(name="sethandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_sethandler(ctx, config_id: int, *, targets: str = ""):
    '''Setel user/role yang mendapat akses privat pada ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed(
            "❌ MENTION PETUGAS",
            "Mention minimal satu `@user` atau `@role`.\nContoh: `!ticketadmin sethandler 1 @SellerRobux @Staff`",
            ECON_COLOR_ERROR
        ))

    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """UPDATE ticket_configs
            SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ?
            WHERE id = ?""",
            (_format_id_csv(u_ids), _format_id_csv(r_ids), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER TICKET DIPERBARUI",
        f"Ticket **{updated['label']}** (`ID {config_id}`) sekarang privat bersama:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="addhandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_addhandler(ctx, config_id: int, *, targets: str = ""):
    '''Tambahkan user/role ke daftar handler ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed("❌ MENTION PETUGAS", "Mention `@user` atau `@role` yang ingin ditambahkan.", ECON_COLOR_ERROR))

    merged_u = _parse_id_csv(cfg["handler_user_ids"]) + u_ids
    merged_r = _parse_id_csv(cfg["handler_role_ids"]) + r_ids
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ? WHERE id = ?",
            (_format_id_csv(merged_u), _format_id_csv(merged_r), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER DITAMBAHKAN",
        f"Handler aktif untuk **{updated['label']}**:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="removehandler")
@commands.has_permissions(administrator=True)
async def ticketadmin_removehandler(ctx, config_id: int, *, targets: str = ""):
    '''Hapus user/role dari daftar handler ticket.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    u_ids, r_ids = _extract_mentions_from_ctx(ctx)
    if not u_ids and not r_ids:
        return await ctx.send(embed=make_econ_embed("❌ MENTION PETUGAS", "Mention `@user` atau `@role` yang ingin dihapus.", ECON_COLOR_ERROR))

    rem_u = [x for x in _parse_id_csv(cfg["handler_user_ids"]) if x not in set(u_ids)]
    rem_r = [x for x in _parse_id_csv(cfg["handler_role_ids"]) if x not in set(r_ids)]
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET handler_user_ids = ?, handler_role_ids = ?, updated_at = ? WHERE id = ?",
            (_format_id_csv(rem_u), _format_id_csv(rem_r), now_iso, config_id)
        )
    updated = _get_ticket_config(config_id)
    await ctx.send(embed=make_econ_embed(
        "✅ HANDLER DIHAPUS",
        f"Handler tersisa untuk **{updated['label']}**:\n{_format_handler_mentions(ctx.guild, updated)}",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="category")
@commands.has_permissions(administrator=True)
async def ticketadmin_category(ctx, config_id: int, category: discord.CategoryChannel | None = None):
    '''Atur folder Category Discord tempat channel ticket dibuat.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    cat_id = str(category.id) if category else None
    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET category_id = ?, updated_at = ? WHERE id = ?",
            (cat_id, now_utc().isoformat(), config_id)
        )
    cat_name = category.name if category else "Tidak ada (Top-level)"
    await ctx.send(embed=make_econ_embed(
        "✅ CATEGORY DIPERBARUI",
        f"Ticket **{cfg['label']}** akan dibuat di kategori: **{cat_name}**.",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="note")
@commands.has_permissions(administrator=True)
async def ticketadmin_note(ctx, config_id: int, *, pesan: str):
    '''Atur pesan sambutan di dalam channel ticket saat dibuka.'''
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET welcome_note = ?, updated_at = ? WHERE id = ?",
            (pesan[:1000], now_utc().isoformat(), config_id)
        )
    await ctx.send(embed=make_econ_embed("✅ PESAN SAMBUTAN DISIMPAN", f"Pesan di dalam ticket **{cfg['label']}** telah diperbarui.", color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="panel")
@commands.has_permissions(administrator=True)
async def ticketadmin_panel(ctx, channel: discord.TextChannel = None, *config_ids: int):
    '''Kirim panel tombol ticket ke channel.'''
    target_ch = channel or ctx.channel
    with get_db() as db:
        if config_ids:
            placeholders = ",".join("?" for _ in config_ids)
            rows = db.execute(
                f"SELECT * FROM ticket_configs WHERE guild_id = ? AND id IN ({placeholders}) ORDER BY id ASC",
                (str(ctx.guild.id), *config_ids)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM ticket_configs WHERE guild_id = ? ORDER BY id ASC LIMIT 5",
                (str(ctx.guild.id),)
            ).fetchall()

    if not rows:
        return await ctx.send(embed=make_econ_embed(
            "❌ BELUM ADA KATEGORI TICKET",
            "Buat dulu dengan `!ticketadmin create <nama>`.",
            ECON_COLOR_ERROR
        ))

    view = discord.ui.View(timeout=None)
    desc_lines = ["Klik tombol di bawah sesuai keperluan Anda untuk membuka **channel privat** bersama petugas terkait:\n"]
    for r in rows[:5]:
        cfg = dict(r)
        handlers = _format_handler_mentions(ctx.guild, cfg)
        desc_lines.append(f"• **{cfg['label']}** — Dilayani oleh: {handlers}")
        view.add_item(TicketOpenButton(int(cfg["id"]), cfg["label"]))

    embed = make_econ_embed(
        "🎫 TICKET CENTER • ORDER & SUPPORT",
        "\n".join(desc_lines),
        color=ECON_COLOR_ACCENT
    )
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
    embed.set_footer(text="ΛΞTHERBØT • Ticket System")

    await target_ch.send(embed=embed, view=view)
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ PANEL TERKIRIM", f"Panel ticket berhasil dikirim ke {target_ch.mention}.", color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="announce", aliases=["post"])
@commands.has_permissions(administrator=True)
async def ticketadmin_announce(
    ctx,
    config_id: int,
    channel: discord.TextChannel | None = None,
    *,
    konten: str
):
    """Kirim pengumuman custom (misal Update Robux) dengan tombol buka ticket di bawahnya."""
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    target_ch = channel or ctx.channel
    if "|" in konten:
        raw_title, raw_body = konten.split("|", 1)
        title = raw_title.strip()[:256] or f"📢 {cfg['label'].upper()}"
        body = raw_body.strip()
    else:
        lines = konten.strip().splitlines()
        if len(lines) > 1:
            title = lines[0].strip()[:256]
            body = "\n".join(lines[1:]).strip()
        else:
            title = f"📢 {cfg['label'].upper()}"
            body = konten.strip()

    if not body:
        return await ctx.send(embed=make_econ_embed("❌ ISI KOSONG", "Masukkan isi pengumuman setelah judul.", ECON_COLOR_ERROR))

    embed = make_econ_embed(title, body[:4000], color=ECON_COLOR_ACCENT)
    if ctx.guild.icon:
        embed.set_thumbnail(url=ctx.guild.icon.url)
    embed.set_footer(text=f"ΛΞTHERBØT • Klik tombol di bawah untuk {cfg['label']}")

    view = discord.ui.View(timeout=None)
    view.add_item(TicketOpenButton(int(cfg["id"]), cfg["label"]))

    await target_ch.send(embed=embed, view=view)
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed(
            "✅ PENGUMUMAN + TOMBOL TICKET TERKIRIM",
            f"Berhasil dikirim ke {target_ch.mention} dengan tombol **{cfg['label']}**.",
            color=ECON_COLOR_ACCENT
        ))


@ticketadmin.command(name="form")
@commands.has_permissions(administrator=True)
async def ticketadmin_form(ctx, config_id: int, mode: str = "toggle"):
    """Aktifkan atau nonaktifkan Form Order Popup saat tombol ticket diklik."""
    cfg = _get_ticket_config(config_id)
    if not cfg or int(cfg["guild_id"]) != ctx.guild.id:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))

    m = mode.strip().casefold()
    if m in {"on", "1", "aktif", "enable"}:
        val = 1
    elif m in {"off", "0", "nonaktif", "disable"}:
        val = 0
    else:
        val = 0 if int(cfg.get("form_enabled", 0)) == 1 else 1

    with get_db_immediate() as db:
        db.execute(
            "UPDATE ticket_configs SET form_enabled = ?, updated_at = ? WHERE id = ?",
            (val, now_utc().isoformat(), config_id)
        )
    status_txt = "**AKTIF** (muncul popup Form Order)" if val else "**NONAKTIF** (langsung buka channel)"
    await ctx.send(embed=make_econ_embed(
        "✅ FORM ORDER TICKET DIPERBARUI",
        f"Form Order untuk **{cfg['label']}** (`ID {config_id}`) sekarang {status_txt}.",
        color=ECON_COLOR_ACCENT
    ))


@ticketadmin.command(name="transcript")
@commands.has_permissions(administrator=True)
async def ticketadmin_transcript(ctx, channel: discord.TextChannel | None = None):
    """Atur channel arsip transcript (.txt) saat ticket ditutup (kosongkan untuk nonaktif)."""
    ch_id = str(channel.id) if channel else None
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO ticket_guild_settings (guild_id, transcript_channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                transcript_channel_id = excluded.transcript_channel_id,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_iso)
        )
    msg = f"Transcript ticket akan dikirim ke {channel.mention}." if channel else "Arsip transcript ticket dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ TRANSCRIPT TICKET", msg, color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="testimoni", aliases=["testimonial", "review"])
@commands.has_permissions(administrator=True)
async def ticketadmin_testimoni(ctx, channel: discord.TextChannel | None = None):
    """Atur channel testimoni pembeli setelah ticket selesai (kosongkan untuk nonaktif)."""
    ch_id = str(channel.id) if channel else None
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO ticket_guild_settings (guild_id, testimonial_channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                testimonial_channel_id = excluded.testimonial_channel_id,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_iso)
        )
    msg = f"Testimoni pembeli akan dikirim ke {channel.mention}." if channel else "Fitur testimoni ticket dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ TESTIMONI TICKET", msg, color=ECON_COLOR_ACCENT))


@ticketadmin.command(name="delete", aliases=["hapus"])
@commands.has_permissions(administrator=True)
async def ticketadmin_delete(ctx, config_id: int):
    '''Hapus kategori ticket berdasarkan ID.'''
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM ticket_configs WHERE guild_id = ? AND id = ?",
            (str(ctx.guild.id), config_id)
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Ticket ID `{config_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ KATEGORI DIHAPUS", f"Ticket ID `{config_id}` telah dihapus.", ECON_COLOR_ACCENT))


@bot.group(name="ticket", invoke_without_command=True)
async def ticket_cmd(ctx):
    '''Perintah untuk mengelola channel ticket yang sedang dibuka.'''
    await ctx.send(embed=make_econ_embed(
        "🎫 TICKET COMMANDS",
        (
            "`!ticket close` — Tutup channel ticket ini\n"
            "`!ticket add @user` — Tambah orang ke channel ticket ini\n"
            "`!ticket remove @user` — Keluarkan orang dari channel ticket ini\n\n"
            "Admin: gunakan `!ticketadmin` untuk mengatur panel & petugas."
        ),
        color=ECON_COLOR_PRIMARY
    ))


def _get_open_ticket_by_channel(channel_id: int) -> dict | None:
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM tickets WHERE channel_id = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
            (str(channel_id),)
        ).fetchone()
    return dict(row) if row else None


@ticket_cmd.command(name="close")
async def ticket_close(ctx):
    '''Tutup channel ticket yang sedang aktif.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))

    config = _get_ticket_config(int(t_row["config_id"]))
    is_opener = ctx.author.id == int(t_row["opener_id"])
    if not (is_opener or _is_ticket_handler(ctx.author, config)):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya pembuat ticket, petugas handler, atau Admin yang bisa menutup ticket ini.", ECON_COLOR_ERROR))

    await ctx.send(embed=make_econ_embed("🔒 TICKET DITUTUP", f"Ticket ditutup oleh {ctx.author.mention}. Menyimpan transcript & menghapus channel dalam **5 detik**...", color=ECON_COLOR_ERROR))
    await _finalize_close_ticket(ctx.guild, ctx.channel, ctx.author, t_row)


@ticket_cmd.command(name="add")
async def ticket_add(ctx, member: discord.Member):
    '''Tambahkan member ke dalam channel ticket ini.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))
    config = _get_ticket_config(int(t_row["config_id"]))
    if not _is_ticket_handler(ctx.author, config):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya petugas handler atau Admin yang bisa menambah member ke ticket.", ECON_COLOR_ERROR))

    await ctx.channel.set_permissions(
        member, view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True
    )
    await ctx.send(embed=make_econ_embed("✅ MEMBER DITAMBAHKAN", f"{member.mention} sekarang dapat mengakses channel ticket ini.", color=ECON_COLOR_ACCENT))


@ticket_cmd.command(name="remove")
async def ticket_remove(ctx, member: discord.Member):
    '''Keluarkan member dari channel ticket ini.'''
    t_row = _get_open_ticket_by_channel(ctx.channel.id)
    if not t_row:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN CHANNEL TICKET", "Perintah ini hanya bisa dijalankan di dalam channel ticket aktif.", ECON_COLOR_ERROR))
    config = _get_ticket_config(int(t_row["config_id"]))
    if not _is_ticket_handler(ctx.author, config):
        return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya petugas handler atau Admin yang bisa mengeluarkan member dari ticket.", ECON_COLOR_ERROR))

    await ctx.channel.set_permissions(member, overwrite=None)
    await ctx.send(embed=make_econ_embed("✅ MEMBER DIKELUARKAN", f"{member.mention} telah dikeluarkan dari channel ticket ini.", color=ECON_COLOR_ACCENT))




# =========================================
# GIVEAWAY SYSTEM
# =========================================

def parse_duration_seconds(raw: str) -> int:
    token = raw.strip().casefold()
    match = re.fullmatch(r"(\d+)\s*([smhd]|detik|menit|jam|hari)", token)
    if not match:
        raise ValueError("Format durasi tidak valid. Contoh: `30s`, `10m`, `2h`, `1d`.")
    val = int(match.group(1))
    unit = match.group(2)
    mult = {
        "s": 1, "detik": 1,
        "m": 60, "menit": 60,
        "h": 3600, "jam": 3600,
        "d": 86400, "hari": 86400,
    }[unit]
    total = val * mult
    if total < 10 or total > 30 * 86400:
        raise ValueError("Durasi giveaway harus antara `10 detik` sampai `30 hari`.")
    return total


def _build_giveaway_embed(
    prize: str,
    host_id: int,
    winner_count: int,
    ends_at: datetime,
    entry_count: int,
    ended: bool = False,
    winner_ids: list[int] = None
) -> discord.Embed:
    ts_unix = int(ends_at.timestamp())
    if not ended:
        embed = make_econ_embed(
            f"🎉 GIVEAWAY • {prize}",
            (
                f"Klik tombol **🎉 Ikut Giveaway** di bawah untuk berpartisipasi!\n\n"
                f"• **Hadiah:** {prize}\n"
                f"• **Jumlah Pemenang:** {winner_count} orang\n"
                f"• **Host:** <@{host_id}>\n"
                f"• **Berakhir:** <t:{ts_unix}:R> (<t:{ts_unix}:f>)\n"
                f"• **Total Peserta:** **{entry_count}**"
            ),
            color=ECON_COLOR_ACCENT
        )
    else:
        winners_txt = ", ".join(f"<@{w}>" for w in (winner_ids or [])) if winner_ids else "Tidak ada peserta"
        embed = make_econ_embed(
            f"🏁 GIVEAWAY SELESAI • {prize}",
            (
                f"• **Hadiah:** {prize}\n"
                f"• **Pemenang:** {winners_txt}\n"
                f"• **Host:** <@{host_id}>\n"
                f"• **Total Peserta:** **{entry_count}**"
            ),
            color=ECON_COLOR_DARK
        )
    embed.set_footer(text="ΛΞTHERBØT • Giveaway System")
    return embed


class GiveawayJoinButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_giveaway:join:(?P<giveaway_id>\d+)"
):
    def __init__(self, giveaway_id: int):
        super().__init__(
            discord.ui.Button(
                label="🎉 Ikut Giveaway",
                style=discord.ButtonStyle.success,
                custom_id=f"aetherbot_giveaway:join:{giveaway_id}"
            )
        )
        self.giveaway_id = giveaway_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("giveaway_id")))

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        with get_db() as db:
            g_row = db.execute("SELECT * FROM giveaways WHERE id = ?", (self.giveaway_id,)).fetchone()
        if not g_row:
            return await interaction.response.send_message("Giveaway tidak ditemukan.", ephemeral=True)
        if int(g_row["ended"]) == 1:
            return await interaction.response.send_message("Giveaway ini sudah berakhir.", ephemeral=True)

        now_iso = now_utc().isoformat()
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            exists = db.execute(
                "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                (self.giveaway_id, uid)
            ).fetchone()
            if exists:
                db.execute(
                    "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                    (self.giveaway_id, uid)
                )
                joined = False
            else:
                db.execute(
                    "INSERT INTO giveaway_entries (giveaway_id, user_id, joined_at) VALUES (?, ?, ?)",
                    (self.giveaway_id, uid, now_iso)
                )
                joined = True
            count_row = db.execute(
                "SELECT COUNT(*) AS cnt FROM giveaway_entries WHERE giveaway_id = ?",
                (self.giveaway_id,)
            ).fetchone()
            entry_count = int(count_row["cnt"])

        ends_at = datetime.fromisoformat(g_row["ends_at"])
        embed = _build_giveaway_embed(
            g_row["prize"], int(g_row["host_id"]), int(g_row["winner_count"]),
            ends_at, entry_count, ended=False
        )
        try:
            await interaction.message.edit(embed=embed)
        except discord.HTTPException:
            pass

        msg = "✅ Kamu berhasil terdaftar di giveaway ini!" if joined else "ℹ️ Kamu keluar dari giveaway ini."
        await interaction.response.send_message(msg, ephemeral=True)


async def _finalize_giveaway(g_row) -> list[int]:
    gid_db = int(g_row["id"])
    with get_db_immediate() as db:
        fresh = db.execute("SELECT * FROM giveaways WHERE id = ?", (gid_db,)).fetchone()
        if not fresh or int(fresh["ended"]) == 1:
            return []
        entries = db.execute(
            "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
            (gid_db,)
        ).fetchall()
        pool = [int(e["user_id"]) for e in entries]
        w_count = min(int(fresh["winner_count"]), len(pool))
        winners = SECURE_RNG.sample(pool, w_count) if w_count > 0 else []
        winners_csv = ",".join(str(w) for w in winners)
        db.execute(
            "UPDATE giveaways SET ended = 1, winner_ids = ? WHERE id = ?",
            (winners_csv, gid_db)
        )

    guild = bot.get_guild(int(g_row["guild_id"]))
    if guild is None:
        return winners
    ch = guild.get_channel(int(g_row["channel_id"]))
    if ch is None:
        return winners

    ends_at = datetime.fromisoformat(g_row["ends_at"])
    embed = _build_giveaway_embed(
        g_row["prize"], int(g_row["host_id"]), int(g_row["winner_count"]),
        ends_at, len(pool), ended=True, winner_ids=winners
    )

    if g_row["message_id"]:
        try:
            msg = await ch.fetch_message(int(g_row["message_id"]))
            view = discord.ui.View(timeout=None)
            btn = discord.ui.Button(label="🎉 Giveaway Selesai", style=discord.ButtonStyle.secondary, disabled=True)
            view.add_item(btn)
            await msg.edit(embed=embed, view=view)
        except discord.HTTPException:
            pass

    if winners:
        mentions = ", ".join(f"<@{w}>" for w in winners)
        await ch.send(
            content=f"🎉 Selamat kepada {mentions}! Kamu memenangkan **{g_row['prize']}**!",
            allowed_mentions=discord.AllowedMentions(users=True)
        )
    else:
        await ch.send(f"🏁 Giveaway **{g_row['prize']}** berakhir tanpa peserta.")
    return winners


@tasks.loop(seconds=15)
async def process_giveaways():
    now_iso = now_utc().isoformat()
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM giveaways WHERE ended = 0 AND ends_at <= ?",
            (now_iso,)
        ).fetchall()
    for row in rows:
        if is_server_blacklisted(row["guild_id"]):
            continue
        try:
            await _finalize_giveaway(row)
        except Exception:
            logger.exception("Error finalizing giveaway #%s", row["id"])


@process_giveaways.before_loop
async def before_process_giveaways():
    await bot.wait_until_ready()


@bot.command(name="gstart")
@commands.has_permissions(manage_guild=True)
async def gstart_command(ctx, durasi: str, pemenang: int, *, hadiah: str):
    """Mulai giveaway baru. Contoh: !gstart 1h 1 5000 AETH Cash"""
    if ctx.guild is None:
        return
    try:
        secs = parse_duration_seconds(durasi)
    except ValueError as err:
        return await ctx.send(embed=make_econ_embed("❌ DURASI TIDAK VALID", str(err), ECON_COLOR_ERROR))

    if pemenang < 1 or pemenang > 20:
        return await ctx.send(embed=make_econ_embed("❌ JUMLAH PEMENANG TIDAK VALID", "Jumlah pemenang harus `1` sampai `20`.", ECON_COLOR_ERROR))

    prize = hadiah.strip()[:200]
    if not prize:
        return await ctx.send(embed=make_econ_embed("❌ HADIAH KOSONG", "Masukkan nama hadiah giveaway.", ECON_COLOR_ERROR))

    now = now_utc()
    ends_at = now + timedelta(seconds=secs)
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO giveaways
            (guild_id, channel_id, host_id, prize, winner_count, ends_at, ended, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
            (str(ctx.guild.id), str(ctx.channel.id), str(ctx.author.id), prize, pemenang, ends_at.isoformat(), now.isoformat())
        )
        gw_id = cur.lastrowid

    embed = _build_giveaway_embed(prize, ctx.author.id, pemenang, ends_at, 0, ended=False)
    view = discord.ui.View(timeout=None)
    view.add_item(GiveawayJoinButton(gw_id))
    msg = await ctx.send(embed=embed, view=view)

    with get_db_immediate() as db:
        db.execute("UPDATE giveaways SET message_id = ? WHERE id = ?", (str(msg.id), gw_id))


def _find_giveaway_row(guild_id: int, ident: str):
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM giveaways WHERE guild_id = ? AND (id = ? OR message_id = ?) ORDER BY id DESC LIMIT 1",
            (str(guild_id), int(ident) if ident.isdigit() else -1, ident)
        ).fetchone()
    return row


@bot.command(name="gend")
@commands.has_permissions(manage_guild=True)
async def gend_command(ctx, giveaway_id: str):
    """Akhiri giveaway lebih awal (pakai ID atau Message ID)."""
    row = _find_giveaway_row(ctx.guild.id, giveaway_id)
    if not row:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Giveaway tidak ditemukan.", ECON_COLOR_ERROR))
    if int(row["ended"]) == 1:
        return await ctx.send(embed=make_econ_embed("ℹ️ SUDAH SELESAI", "Giveaway ini sudah berakhir.", ECON_COLOR_DARK))
    await _finalize_giveaway(row)


@bot.command(name="greroll")
@commands.has_permissions(manage_guild=True)
async def greroll_command(ctx, giveaway_id: str):
    """Acak ulang pemenang giveaway yang sudah selesai."""
    row = _find_giveaway_row(ctx.guild.id, giveaway_id)
    if not row:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Giveaway tidak ditemukan.", ECON_COLOR_ERROR))
    if int(row["ended"]) == 0:
        return await ctx.send(embed=make_econ_embed("⏳ BELUM SELESAI", "Giveaway belum berakhir. Gunakan `!gend` dulu jika ingin mengakhiri.", ECON_COLOR_DARK))

    with get_db() as db:
        entries = db.execute("SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?", (int(row["id"]),)).fetchall()
    pool = [int(e["user_id"]) for e in entries]
    if not pool:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK ADA PESERTA", "Tidak ada peserta pada giveaway ini.", ECON_COLOR_ERROR))

    w_count = min(int(row["winner_count"]), len(pool))
    winners = SECURE_RNG.sample(pool, w_count)
    mentions = ", ".join(f"<@{w}>" for w in winners)
    await ctx.send(
        content=f"🔄 **REROLL GIVEAWAY ({row['prize']})** — Pemenang baru: {mentions}!",
        allowed_mentions=discord.AllowedMentions(users=True)
    )


@bot.command(name="glist")
async def glist_command(ctx):
    """Lihat daftar giveaway aktif di server ini."""
    if ctx.guild is None:
        return
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM giveaways WHERE guild_id = ? AND ended = 0 ORDER BY ends_at ASC LIMIT 10",
            (str(ctx.guild.id),)
        ).fetchall()
    embed = make_econ_embed("🎉 GIVEAWAY AKTIF", None, color=ECON_COLOR_ACCENT)
    if not rows:
        embed.description = "Tidak ada giveaway yang sedang berlangsung saat ini."
    else:
        lines = []
        for r in rows:
            ts_u = int(datetime.fromisoformat(r["ends_at"]).timestamp())
            lines.append(f"• **ID `{r['id']}`** — {r['prize']} ({r['winner_count']} pemenang) • Berakhir <t:{ts_u}:R> di <#{r['channel_id']}>")
        embed.description = "\n".join(lines)
    await ctx.send(embed=embed)


# =========================================
# TEMP VOICE SYSTEM (JOIN-TO-CREATE)
# =========================================

async def reconcile_tempvoice():
    with get_db() as db:
        rows = db.execute("SELECT channel_id, guild_id FROM tempvoice_channels").fetchall()
    for r in rows:
        guild = bot.get_guild(int(r["guild_id"]))
        if guild is None:
            continue
        ch = guild.get_channel(int(r["channel_id"]))
        if ch is None or len(ch.members) == 0:
            if ch is not None:
                try:
                    await ch.delete(reason="ΛΞTHERBØT Temp Voice cleanup after restart")
                except discord.HTTPException:
                    pass
            with get_db_immediate() as db:
                db.execute("DELETE FROM tempvoice_channels WHERE channel_id = ?", (r["channel_id"],))
                try:
                    db.execute("DELETE FROM tempvoice_room_state WHERE channel_id = ?", (r["channel_id"],))
                except sqlite3.OperationalError:
                    pass


async def handle_tempvoice_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.bot or before.channel == after.channel:
        return

    guild = member.guild

    # 1. Cek jika member meninggalkan temp voice channel yang kosong
    if before.channel is not None:
        with get_db() as db:
            is_tv = db.execute(
                "SELECT 1 FROM tempvoice_channels WHERE channel_id = ?",
                (str(before.channel.id),)
            ).fetchone()
        if is_tv and len(before.channel.members) == 0:
            try:
                await before.channel.delete(reason="ΛΞTHERBØT Temp Voice kosong")
            except discord.HTTPException:
                pass
            with get_db_immediate() as db:
                db.execute("DELETE FROM tempvoice_channels WHERE channel_id = ?", (str(before.channel.id),))
                try:
                    db.execute("DELETE FROM tempvoice_room_state WHERE channel_id = ?", (str(before.channel.id),))
                except sqlite3.OperationalError:
                    pass

    # 2. Cek jika member masuk ke lobby Join-to-Create
    if after.channel is not None:
        with get_db() as db:
            cfg = db.execute(
                "SELECT lobby_channel_id, category_id, enabled FROM tempvoice_settings WHERE guild_id = ?",
                (str(guild.id),)
            ).fetchone()
        if cfg and int(cfg["enabled"]) == 1 and cfg["lobby_channel_id"] == str(after.channel.id):
            category = after.channel.category
            if cfg["category_id"]:
                cat = guild.get_channel(int(cfg["category_id"]))
                if isinstance(cat, discord.CategoryChannel):
                    category = cat

            overwrites = dict(after.channel.overwrites)
            overwrites[member] = discord.PermissionOverwrite(
                view_channel=True, connect=True, speak=True,
                manage_channels=True, move_members=True,
                mute_members=True, deafen_members=True
            )
            try:
                new_vc = await guild.create_voice_channel(
                    name=f"🔊 {member.display_name[:25]}",
                    category=category,
                    overwrites=overwrites,
                    reason=f"ΛΞTHERBØT Temp Voice untuk {member}"
                )
                with get_db_immediate() as db:
                    db.execute(
                        "INSERT OR REPLACE INTO tempvoice_channels (channel_id, guild_id, owner_id, created_at) VALUES (?, ?, ?, ?)",
                        (str(new_vc.id), str(guild.id), str(member.id), now_utc().isoformat())
                    )
                await member.move_to(new_vc, reason="Masuk ke Temp Voice pribadi")
            except discord.HTTPException:
                pass


def _get_owned_tempvoice(ctx) -> discord.VoiceChannel | None:
    if not ctx.author.voice or not ctx.author.voice.channel:
        return None
    vc = ctx.author.voice.channel
    with get_db() as db:
        row = db.execute(
            "SELECT owner_id FROM tempvoice_channels WHERE channel_id = ?",
            (str(vc.id),)
        ).fetchone()
    if not row or int(row["owner_id"]) != ctx.author.id:
        return None
    return vc


@bot.group(name="tempvoice", aliases=["tv"], invoke_without_command=True)
async def tempvoice_cmd(ctx):
    """Pengaturan dan kontrol Temp Voice (Join-to-Create)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT * FROM tempvoice_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    lobby_txt = f"<#{cfg['lobby_channel_id']}>" if (cfg and cfg["lobby_channel_id"] and int(cfg["enabled"]) == 1) else "Belum diatur / Nonaktif"
    embed = make_econ_embed(
        "🔊 TEMP VOICE SYSTEM",
        f"**Lobby Join-to-Create:** {lobby_txt}",
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="Kontrol Pemilik Room",
        value=(
            "`!tv name <nama>` — Ganti nama room voice kamu\n"
            "`!tv limit <angka>` — Atur batas user (`0` = tanpa batas)\n"
            "`!tv lock` / `!tv unlock` — Kunci / buka akses masuk room"
        ),
        inline=False
    )
    embed.add_field(
        name="Setup Admin",
        value=(
            "`!tv setup <#voice_channel>` — Set channel lobby Join-to-Create\n"
            "`!tv off` — Nonaktifkan Temp Voice"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@tempvoice_cmd.command(name="setup")
@commands.has_permissions(administrator=True)
async def tempvoice_setup(ctx, channel: discord.VoiceChannel | None = None):
    """Aktifkan Temp Voice. Kosongkan channel untuk otomatis membuat kategori & lobby Join-to-Create (Admin)."""
    auto_created = False
    if channel is None:
        me = ctx.guild.me
        if me is None or not me.guild_permissions.manage_channels:
            return await ctx.send(embed=make_econ_embed(
                "❌ IZIN KURANG",
                "Bot butuh izin **Manage Channels** untuk membuat kategori & voice channel otomatis.",
                color=ECON_COLOR_ERROR,
            ))
        existing_cat = None
        existing_lobby = None
        with get_db() as db:
            row = db.execute(
                "SELECT lobby_channel_id, category_id FROM tempvoice_settings WHERE guild_id = ?",
                (str(ctx.guild.id),),
            ).fetchone()
        if row is not None:
            if row["category_id"]:
                c_obj = ctx.guild.get_channel(int(row["category_id"]))
                if isinstance(c_obj, discord.CategoryChannel):
                    existing_cat = c_obj
            if row["lobby_channel_id"]:
                l_obj = ctx.guild.get_channel(int(row["lobby_channel_id"]))
                if isinstance(l_obj, discord.VoiceChannel):
                    existing_lobby = l_obj
        if existing_cat is None:
            existing_cat = discord.utils.get(ctx.guild.categories, name="🔊 TEMP VOICE")
        if existing_cat is None:
            existing_cat = await ctx.guild.create_category("🔊 TEMP VOICE", reason="ΛΞTHERBØT Temp Voice auto-setup")
            auto_created = True
        if existing_lobby is None or existing_lobby.category_id != existing_cat.id:
            existing_lobby = await ctx.guild.create_voice_channel(
                "➕ Join to Create",
                category=existing_cat,
                reason="ΛΞTHERBØT Temp Voice auto-setup",
            )
            auto_created = True
        channel = existing_lobby
        cat_id = str(existing_cat.id)
    else:
        cat_id = str(channel.category.id) if channel.category else None

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO tempvoice_settings (guild_id, lobby_channel_id, category_id, enabled, updated_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                lobby_channel_id = excluded.lobby_channel_id,
                category_id = excluded.category_id,
                enabled = 1,
                updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(channel.id), cat_id, now_utc().isoformat())
        )
    cat_note = f" di kategori **{channel.category.name}**" if channel.category else ""
    prefix_note = "Kategori & lobby berhasil dibuat otomatis!\n" if auto_created else ""
    await ctx.send(embed=make_econ_embed(
        "✅ TEMP VOICE AKTIF",
        f"{prefix_note}Member yang masuk ke {channel.mention}{cat_note} akan otomatis dibuatkan room voice pribadi.",
        color=ECON_COLOR_ACCENT
    ))


@tempvoice_cmd.command(name="off")
@commands.has_permissions(administrator=True)
async def tempvoice_off(ctx):
    """Nonaktifkan Temp Voice di server ini (Admin)."""
    with get_db_immediate() as db:
        db.execute(
            "UPDATE tempvoice_settings SET enabled = 0, updated_at = ? WHERE guild_id = ?",
            (now_utc().isoformat(), str(ctx.guild.id))
        )
    await ctx.send(embed=make_econ_embed("✅ TEMP VOICE NONAKTIF", "Fitur Temp Voice dimatikan.", color=ECON_COLOR_DARK))


@tempvoice_cmd.command(name="name", aliases=["rename"])
async def tempvoice_name(ctx, *, nama: str):
    """Ganti nama Temp Voice milikmu."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    clean_name = nama.strip()[:40]
    await vc.edit(name=clean_name)
    await ctx.send(embed=make_econ_embed("✅ NAMA DIUBAH", f"Nama room diubah menjadi **{clean_name}**.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="limit")
async def tempvoice_limit(ctx, jumlah: int):
    """Atur batas user di Temp Voice milikmu (0-99)."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    if jumlah < 0 or jumlah > 99:
        return await ctx.send(embed=make_econ_embed("❌ BATAS TIDAK VALID", "Masukkan angka `0` sampai `99`.", ECON_COLOR_ERROR))
    await vc.edit(user_limit=jumlah)
    txt = "Tanpa batas" if jumlah == 0 else f"**{jumlah} orang**"
    await ctx.send(embed=make_econ_embed("✅ LIMIT DIATUR", f"Batas anggota room diatur menjadi {txt}.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="lock")
async def tempvoice_lock(ctx):
    """Kunci Temp Voice milikmu agar orang lain tidak bisa masuk."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    await vc.set_permissions(ctx.guild.default_role, connect=False)
    await ctx.send(embed=make_econ_embed("🔒 ROOM DIKUNCI", "Room voice kamu sekarang dikunci untuk member lain.", color=ECON_COLOR_ACCENT))


@tempvoice_cmd.command(name="unlock")
async def tempvoice_unlock(ctx):
    """Buka kunci Temp Voice milikmu."""
    vc = _get_owned_tempvoice(ctx)
    if not vc:
        return await ctx.send(embed=make_econ_embed("❌ BUKAN PEMILIK", "Kamu harus berada di dalam Temp Voice milikmu sendiri.", ECON_COLOR_ERROR))
    await vc.set_permissions(ctx.guild.default_role, connect=True)
    await ctx.send(embed=make_econ_embed("🔓 ROOM DIBUKA", "Room voice kamu sekarang terbuka kembali.", color=ECON_COLOR_ACCENT))


# =========================================
# SELF-ROLE PANEL SYSTEM
# =========================================

class SelfRoleButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_selfrole:toggle:(?P<role_id>\d+)"
):
    def __init__(self, role_id: int, label: str = "Role"):
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_selfrole:toggle:{role_id}"
            )
        )
        self.role_id = role_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("role_id")), label=item.label or "Role")

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        guild = interaction.guild
        member = interaction.user
        role = guild.get_role(self.role_id)
        if role is None:
            return await interaction.response.send_message("Role ini sudah tidak tersedia.", ephemeral=True)

        me = guild.me
        if not me or not me.guild_permissions.manage_roles or role >= me.top_role:
            return await interaction.response.send_message(
                "Bot tidak memiliki izin Manage Roles atau posisi role bot berada di bawah role ini.",
                ephemeral=True
            )

        try:
            if role in member.roles:
                await member.remove_roles(role, reason="ΛΞTHERBØT Self-Role Panel")
                await interaction.response.send_message(f"➖ Role {role.mention} dilepas.", ephemeral=True)
            else:
                await member.add_roles(role, reason="ΛΞTHERBØT Self-Role Panel")
                await interaction.response.send_message(f"➕ Role {role.mention} ditambahkan!", ephemeral=True)
        except discord.HTTPException as err:
            await interaction.response.send_message(f"Gagal mengubah role: {err}", ephemeral=True)


def _fetch_guild_panels(guild_id: int):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM role_panels WHERE guild_id = ? ORDER BY id ASC",
            (str(guild_id),)
        ).fetchall()


def _fetch_panel_items(panel_id: int):
    with get_db() as db:
        return db.execute(
            "SELECT * FROM role_panel_items WHERE panel_id = ? ORDER BY id ASC",
            (panel_id,)
        ).fetchall()


async def _dispatch_role_panel(guild: discord.Guild, panel_id: int, target_ch: discord.TextChannel) -> tuple[bool, str]:
    with get_db() as db:
        p = db.execute(
            "SELECT * FROM role_panels WHERE id = ? AND guild_id = ?",
            (panel_id, str(guild.id))
        ).fetchone()
    if not p:
        return False, f"Panel ID `{panel_id}` tidak ditemukan."

    items = _fetch_panel_items(panel_id)
    if not items:
        return False, "Panel masih kosong. Pilih role dulu sebelum mengirim."

    view = discord.ui.View(timeout=None)
    desc_lines = [p["description"], ""]
    for it in items[:25]:
        desc_lines.append(f"• <@&{it['role_id']}> — **{it['label']}**")
        view.add_item(SelfRoleButton(int(it["role_id"]), it["label"]))

    embed = make_econ_embed(f"🎭 {p['title']}", "\n".join(desc_lines), color=ECON_COLOR_ACCENT)
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text="ΛΞTHERBØT • Klik tombol di bawah untuk ambil / lepas role")

    try:
        await target_ch.send(embed=embed, view=view)
        return True, f"Panel **{p['title']}** berhasil dikirim ke {target_ch.mention}!"
    except discord.HTTPException as err:
        return False, f"Gagal mengirim ke {target_ch.mention}: `{err}`"


class RolePanelCreateModal(discord.ui.Modal, title="➕ Buat Panel Self-Role Baru"):
    judul = discord.ui.TextInput(
        label="Judul Panel",
        placeholder="Contoh: Pilih Role Game / Notifikasi",
        max_length=100,
        required=True,
    )
    deskripsi = discord.ui.TextInput(
        label="Deskripsi (Opsional)",
        placeholder="Klik tombol di bawah untuk mengambil atau melepas role:",
        style=discord.TextStyle.paragraph,
        max_length=300,
        required=False,
    )

    def __init__(self, parent_view: "RolePanelBuilderView"):
        super().__init__()
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        title = self.judul.value.strip()[:100]
        desc = (self.deskripsi.value or "").strip() or "Klik tombol di bawah untuk mengambil atau melepas role:"
        with get_db_immediate() as db:
            cur = db.execute(
                "INSERT INTO role_panels (guild_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                (str(interaction.guild.id), title, desc, now_utc().isoformat())
            )
            pid = cur.lastrowid
        self.parent_view.active_panel_id = pid
        self.parent_view.last_action_note = f"✅ Panel baru **{title}** (`ID {pid}`) dibuat. Sekarang pilih role di dropdown!"
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class RolePanelSelectDropdown(discord.ui.Select):
    def __init__(self, parent_view: "RolePanelBuilderView", panels, active_id: int | None):
        self.parent_view = parent_view
        options = []
        for p in panels[:25]:
            items = _fetch_panel_items(p["id"])
            options.append(discord.SelectOption(
                label=f"#{p['id']} — {p['title']}"[:100],
                value=str(p["id"]),
                description=f"{len(items)} role terpasang"[:100],
                default=(p["id"] == active_id),
            ))
        super().__init__(placeholder="📂 Pilih panel yang ingin diatur...", min_values=1, max_values=1, options=options, row=0)

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        self.parent_view.active_panel_id = int(self.values[0])
        self.parent_view.last_action_note = f"📂 Beralih ke Panel ID `{self.parent_view.active_panel_id}`."
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class RolePanelRolePicker(discord.ui.RoleSelect):
    def __init__(self, parent_view: "RolePanelBuilderView", row: int):
        self.parent_view = parent_view
        super().__init__(
            placeholder="➕ Pilih 1 atau banyak role sekaligus untuk ditambahkan...",
            min_values=1,
            max_values=25,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)

        guild = interaction.guild
        if self.parent_view.active_panel_id is None:
            with get_db_immediate() as db:
                cur = db.execute(
                    "INSERT INTO role_panels (guild_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                    (str(guild.id), "Pilih Role Kamu", "Klik tombol di bawah untuk mengambil atau melepas role:", now_utc().isoformat())
                )
                self.parent_view.active_panel_id = cur.lastrowid

        pid = self.parent_view.active_panel_id
        existing = _fetch_panel_items(pid)
        existing_ids = {int(it["role_id"]) for it in existing}
        me = guild.me

        added, skipped = [], []
        slots_left = max(0, 25 - len(existing_ids))
        for role in self.values:
            if role.is_default() or role.managed:
                skipped.append(f"{role.name} (role sistem)")
                continue
            if me and role >= me.top_role:
                skipped.append(f"{role.name} (posisi role di atas bot)")
                continue
            if role.id in existing_ids:
                skipped.append(f"{role.name} (sudah ada)")
                continue
            if slots_left <= 0:
                skipped.append(f"{role.name} (panel penuh maks 25)")
                continue
            with get_db_immediate() as db:
                db.execute(
                    """INSERT INTO role_panel_items (panel_id, role_id, label)
                    VALUES (?, ?, ?)
                    ON CONFLICT(panel_id, role_id) DO UPDATE SET label = excluded.label""",
                    (pid, str(role.id), role.name[:80])
                )
            existing_ids.add(role.id)
            slots_left -= 1
            added.append(role.mention)

        notes = []
        if added:
            notes.append(f"✅ Ditambahkan: {', '.join(added)}")
        if skipped:
            notes.append(f"⚠️ Dilewati: {', '.join(skipped[:5])}")
        self.parent_view.last_action_note = "\n".join(notes) if notes else "Tidak ada perubahan."
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class RolePanelChannelPicker(discord.ui.ChannelSelect):
    def __init__(self, parent_view: "RolePanelBuilderView", row: int):
        self.parent_view = parent_view
        super().__init__(
            placeholder="📨 Pilih channel untuk langsung kirim panel...",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=1,
            max_values=1,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        if self.parent_view.active_panel_id is None:
            return await interaction.response.send_message("❌ Buat panel & pilih role dulu.", ephemeral=True)
        target_ch = interaction.guild.get_channel(self.values[0].id)
        if target_ch is None:
            return await interaction.response.send_message("❌ Channel tidak ditemukan.", ephemeral=True)
        ok, msg = await _dispatch_role_panel(interaction.guild, self.parent_view.active_panel_id, target_ch)
        self.parent_view.last_action_note = f"{'📨' if ok else '❌'} {msg}"
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class RolePanelMultiSelectDropdown(discord.ui.Select):
    def __init__(self, parent_view: "RolePanelMultiSendView", non_empty_panels: list):
        self.parent_view = parent_view
        options = []
        for panel, cnt in non_empty_panels[:25]:
            pid = panel["id"]
            options.append(discord.SelectOption(
                label=f"#{pid} — {panel['title']}"[:100],
                value=str(pid),
                description=f"{cnt} role terpasang"[:100],
                default=(pid in parent_view.selected_ids),
            ))
        max_sel = min(len(options), 10)
        super().__init__(
            placeholder="☑️ Pilih 1–10 panel yang ingin dikirim serentak...",
            min_values=1,
            max_values=max_sel,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        self.parent_view.selected_ids = [int(v) for v in self.values]
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class RolePanelMultiChannelPicker(discord.ui.ChannelSelect):
    def __init__(self, parent_view: "RolePanelMultiSendView"):
        self.parent_view = parent_view
        super().__init__(
            placeholder="📨 Pilih channel untuk langsung kirim semua panel terpilih...",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=1,
            max_values=1,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        target_ch = interaction.guild.get_channel(self.values[0].id)
        if target_ch is None:
            return await interaction.response.send_message("❌ Channel tidak ditemukan.", ephemeral=True)
        await self.parent_view._send_selected(interaction, target_ch)


class RolePanelMultiSendView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=180)
        self.guild = guild
        panels = _fetch_guild_panels(guild.id)
        self.non_empty = []
        for panel in panels:
            cnt = len(_fetch_panel_items(panel["id"]))
            if cnt > 0:
                self.non_empty.append((panel, cnt))
        # Default pilih maksimal 10 panel teratas yang sudah berisi role
        self.selected_ids: list[int] = [panel["id"] for panel, _ in self.non_empty[:10]]
        self.last_result = ""
        self._refresh_components()

    def _refresh_components(self):
        self.clear_items()
        if not self.non_empty:
            return
        self.add_item(RolePanelMultiSelectDropdown(self, self.non_empty))
        self.add_item(RolePanelMultiChannelPicker(self))

        btn_here = discord.ui.Button(
            label=f"📨 Kirim {len(self.selected_ids)} Panel di Sini",
            style=discord.ButtonStyle.success,
            disabled=(len(self.selected_ids) == 0),
            row=2,
        )
        btn_here.callback = self._on_send_here
        self.add_item(btn_here)

    def build_embed(self) -> discord.Embed:
        if not self.non_empty:
            return make_econ_embed(
                "❌ BELUM ADA PANEL SIAP KIRIM",
                "Semua panel masih kosong. Tambahkan minimal 1 role dulu di panel builder.",
                ECON_COLOR_ERROR,
            )
        selected_lines = []
        for panel, cnt in self.non_empty:
            if panel["id"] in self.selected_ids:
                selected_lines.append(f"• **#{panel['id']} — {panel['title']}** (`{cnt}` role)")
        desc = (
            "Pilih hingga **10 panel** sekaligus di dropdown atas, lalu pilih channel tujuan atau klik **Kirim di Sini** "
            "untuk mengirim semua panel secara berurutan & serentak.\n\n"
            f"**Panel Terpilih ({len(selected_lines)}/10):**\n"
            + ("\n".join(selected_lines) if selected_lines else "*Belum ada panel dipilih*")
        )
        if self.last_result:
            desc += f"\n\n{self.last_result}"
        return make_econ_embed("📤 KIRIM BANYAK PANEL SERENTAK", desc, color=ECON_COLOR_ACCENT)

    async def _send_selected(self, interaction: discord.Interaction, target_ch: discord.TextChannel):
        if not self.selected_ids:
            return await interaction.response.send_message("❌ Pilih minimal 1 panel terlebih dahulu.", ephemeral=True)
        await interaction.response.defer()
        ok_count = 0
        fail_notes = []
        # Pertahankan urutan pembuatan panel (ID ascending)
        ordered_ids = [panel["id"] for panel, _ in self.non_empty if panel["id"] in set(self.selected_ids)][:10]
        for pid in ordered_ids:
            ok, msg = await _dispatch_role_panel(self.guild, pid, target_ch)
            if ok:
                ok_count += 1
            else:
                fail_notes.append(f"#{pid}: {msg}")
        self.last_result = f"✅ Berhasil mengirim **{ok_count}/{len(ordered_ids)}** panel ke {target_ch.mention}!"
        if fail_notes:
            self.last_result += "\n⚠️ " + " | ".join(fail_notes[:3])
        self._refresh_components()
        await interaction.edit_original_response(embed=self.build_embed(), view=self)

    async def _on_send_here(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        await self._send_selected(interaction, interaction.channel)


class RolePanelBuilderView(discord.ui.View):
    def __init__(self, guild: discord.Guild, author_id: int, active_panel_id: int | None = None):
        super().__init__(timeout=180)
        self.guild = guild
        self.author_id = author_id
        panels = _fetch_guild_panels(guild.id)
        if active_panel_id is not None and any(p["id"] == active_panel_id for p in panels):
            self.active_panel_id = active_panel_id
        elif panels:
            self.active_panel_id = panels[-1]["id"]
        else:
            self.active_panel_id = None
        self.last_action_note = ""
        self._refresh_components()

    def _refresh_components(self):
        self.clear_items()
        panels = _fetch_guild_panels(self.guild.id)
        if panels and (self.active_panel_id is None or not any(p["id"] == self.active_panel_id for p in panels)):
            self.active_panel_id = panels[-1]["id"]
        elif not panels:
            self.active_panel_id = None

        row_offset = 0
        if panels:
            self.add_item(RolePanelSelectDropdown(self, panels, self.active_panel_id))
            row_offset = 1

        self.add_item(RolePanelRolePicker(self, row=row_offset))
        self.add_item(RolePanelChannelPicker(self, row=row_offset + 1))

        btn_row = row_offset + 2
        btn_new = discord.ui.Button(label="➕ Buat Panel Baru", style=discord.ButtonStyle.primary, row=btn_row)
        btn_new.callback = self._on_new_panel
        self.add_item(btn_new)

        btn_send_here = discord.ui.Button(
            label="📨 Kirim di Sini",
            style=discord.ButtonStyle.success,
            disabled=(self.active_panel_id is None),
            row=btn_row,
        )
        btn_send_here.callback = self._on_send_here
        self.add_item(btn_send_here)

        btn_clear = discord.ui.Button(
            label="🧹 Reset Role",
            style=discord.ButtonStyle.secondary,
            disabled=(self.active_panel_id is None),
            row=btn_row,
        )
        btn_clear.callback = self._on_clear_roles
        self.add_item(btn_clear)

        btn_del = discord.ui.Button(
            label="🗑️ Hapus Panel",
            style=discord.ButtonStyle.danger,
            disabled=(self.active_panel_id is None),
            row=btn_row,
        )
        btn_del.callback = self._on_delete_panel
        self.add_item(btn_del)

        btn_multi = discord.ui.Button(
            label="📤 Kirim Banyak Panel",
            style=discord.ButtonStyle.primary,
            disabled=(len(panels) == 0),
            row=btn_row,
        )
        btn_multi.callback = self._on_open_multi_send
        self.add_item(btn_multi)

    def build_embed(self) -> discord.Embed:
        panels = _fetch_guild_panels(self.guild.id)
        active = next((p for p in panels if p["id"] == self.active_panel_id), None)

        if active:
            items = _fetch_panel_items(active["id"])
            roles_txt = ", ".join(f"<@&{it['role_id']}>" for it in items) if items else "*Belum ada role — pilih lewat dropdown di bawah*"
            status_block = (
                f"**Panel Aktif:** #{active['id']} — **{active['title']}**\n"
                f"**Role Terpasang ({len(items)}/25):** {roles_txt}"
            )
        else:
            status_block = (
                "**Belum ada panel role.**\n"
                "Klik **➕ Buat Panel Baru**, atau langsung pilih role di dropdown bawah untuk membuat panel otomatis!"
            )

        desc = (
            "Atur Self-Role cukup lewat dropdown & tombol di bawah (tanpa perlu ketik perintah panjang):\n"
            "1️⃣ **Pilih Role** dari dropdown (bisa pilih banyak sekaligus)\n"
            "2️⃣ **Pilih Channel** untuk langsung kirim panel, atau klik **📨 Kirim di Sini**\n\n"
            f"{status_block}\n\n"
            "⚠️ *Pastikan posisi role **ΛΞTHERBØT** berada di atas role target di Server Settings → Roles.*"
        )
        if self.last_action_note:
            desc += f"\n\n{self.last_action_note}"

        embed = make_econ_embed("🎭 SELF-ROLE PANEL BUILDER", desc, color=ECON_COLOR_PRIMARY)
        embed.set_footer(text=f"Total Panel: {len(panels)} • Perintah cepat: !rp")
        return embed

    async def _on_new_panel(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        await interaction.response.send_modal(RolePanelCreateModal(self))

    async def _on_send_here(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        if self.active_panel_id is None:
            return await interaction.response.send_message("❌ Belum ada panel aktif.", ephemeral=True)
        ok, msg = await _dispatch_role_panel(self.guild, self.active_panel_id, interaction.channel)
        self.last_action_note = f"{'📨' if ok else '❌'} {msg}"
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_clear_roles(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        if self.active_panel_id is None:
            return await interaction.response.send_message("❌ Belum ada panel aktif.", ephemeral=True)
        with get_db_immediate() as db:
            db.execute("DELETE FROM role_panel_items WHERE panel_id = ?", (self.active_panel_id,))
        self.last_action_note = f"🧹 Semua role di Panel ID `{self.active_panel_id}` dikosongkan."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_delete_panel(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        if self.active_panel_id is None:
            return await interaction.response.send_message("❌ Belum ada panel aktif.", ephemeral=True)
        pid = self.active_panel_id
        with get_db_immediate() as db:
            db.execute("DELETE FROM role_panels WHERE id = ? AND guild_id = ?", (pid, str(self.guild.id)))
            db.execute("DELETE FROM role_panel_items WHERE panel_id = ?", (pid,))
        self.active_panel_id = None
        self.last_action_note = f"🗑️ Panel ID `{pid}` dihapus."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_open_multi_send(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        view = RolePanelMultiSendView(self.guild)
        await interaction.response.send_message(embed=view.build_embed(), view=view, ephemeral=True)


@bot.group(name="rolepanel", aliases=["rp"], invoke_without_command=True)
@is_admin_or_owner()
async def rolepanel_cmd(ctx):
    """Kelola panel Self-Role interaktif dengan tombol & dropdown (Admin / Developer)."""
    if ctx.guild is None:
        return
    view = RolePanelBuilderView(ctx.guild, ctx.author.id)
    await ctx.send(embed=view.build_embed(), view=view)


@rolepanel_cmd.command(name="create")
@is_admin_or_owner()
async def rolepanel_create(ctx, *, judul: str):
    """Buat panel Self-Role baru."""
    title = judul.strip()[:100]
    with get_db_immediate() as db:
        cur = db.execute(
            "INSERT INTO role_panels (guild_id, title, description, created_at) VALUES (?, ?, ?, ?)",
            (str(ctx.guild.id), title, "Klik tombol di bawah untuk mengambil atau melepas role:", now_utc().isoformat())
        )
        pid = cur.lastrowid
    view = RolePanelBuilderView(ctx.guild, ctx.author.id, active_panel_id=pid)
    view.last_action_note = f"✅ Panel **{title}** (`ID {pid}`) siap! Pilih role lewat dropdown di bawah."
    await ctx.send(embed=view.build_embed(), view=view)


@rolepanel_cmd.command(name="add")
@is_admin_or_owner()
async def rolepanel_add(ctx, panel_id: int, role: discord.Role, *, label: str = None):
    """Tambahkan tombol role ke panel."""
    with get_db() as db:
        p = db.execute("SELECT * FROM role_panels WHERE id = ? AND guild_id = ?", (panel_id, str(ctx.guild.id))).fetchone()
        cnt = db.execute("SELECT COUNT(*) AS c FROM role_panel_items WHERE panel_id = ?", (panel_id,)).fetchone()
    if not p:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Panel ID `{panel_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    if role.is_default() or role.managed:
        return await ctx.send(embed=make_econ_embed("❌ ROLE TIDAK VALID", "Pilih role biasa yang dapat dikelola bot.", ECON_COLOR_ERROR))
    if cnt and int(cnt["c"]) >= 25:
        return await ctx.send(embed=make_econ_embed("❌ PENUH", "Maksimal 25 tombol role per panel.", ECON_COLOR_ERROR))

    btn_label = (label or role.name).strip()[:80]
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO role_panel_items (panel_id, role_id, label)
            VALUES (?, ?, ?)
            ON CONFLICT(panel_id, role_id) DO UPDATE SET label = excluded.label""",
            (panel_id, str(role.id), btn_label)
        )
    await ctx.send(embed=make_econ_embed("✅ ROLE DITAMBAHKAN", f"Tombol **{btn_label}** ({role.mention}) ditambahkan ke Panel `{panel_id}`.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="remove")
@is_admin_or_owner()
async def rolepanel_remove(ctx, panel_id: int, role: discord.Role):
    """Hapus role dari panel."""
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM role_panel_items WHERE panel_id = ? AND role_id = ?",
            (panel_id, str(role.id))
        )
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", "Role tidak ada di panel tersebut.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ ROLE DIHAPUS", f"{role.mention} dihapus dari Panel `{panel_id}`.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="send")
@is_admin_or_owner()
async def rolepanel_send(ctx, panel_id: int, channel: discord.TextChannel = None):
    """Kirim panel Self-Role ke channel."""
    target_ch = channel or ctx.channel
    ok, msg = await _dispatch_role_panel(ctx.guild, panel_id, target_ch)
    if not ok:
        return await ctx.send(embed=make_econ_embed("❌ GAGAL", msg, ECON_COLOR_ERROR))
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ PANEL TERKIRIM", msg, color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="sendall", aliases=["sendmulti", "kirimsemua"])
@is_admin_or_owner()
async def rolepanel_sendall(ctx, channel: discord.TextChannel = None):
    """Kirim hingga 10 panel Self-Role sekaligus secara berurutan ke channel."""
    target_ch = channel or ctx.channel
    panels = _fetch_guild_panels(ctx.guild.id)
    ready_panels = [panel for panel in panels if len(_fetch_panel_items(panel["id"])) > 0][:10]
    if not ready_panels:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK ADA PANEL SIAP", "Belum ada panel yang memiliki role.", ECON_COLOR_ERROR))
    sent = 0
    for panel in ready_panels:
        ok, _ = await _dispatch_role_panel(ctx.guild, panel["id"], target_ch)
        if ok:
            sent += 1
    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ SEMUA PANEL TERKIRIM", f"Berhasil mengirim **{sent}/{len(ready_panels)}** panel ke {target_ch.mention}.", color=ECON_COLOR_ACCENT))


@rolepanel_cmd.command(name="delete", aliases=["hapus"])
@is_admin_or_owner()
async def rolepanel_delete(ctx, panel_id: int):
    """Hapus panel Self-Role."""
    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM role_panels WHERE id = ? AND guild_id = ?", (panel_id, str(ctx.guild.id)))
        if cur.rowcount > 0:
            db.execute("DELETE FROM role_panel_items WHERE panel_id = ?", (panel_id,))
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Panel ID `{panel_id}` tidak ditemukan.", ECON_COLOR_ERROR))
    await ctx.send(embed=make_econ_embed("✅ PANEL DIHAPUS", f"Panel ID `{panel_id}` telah dihapus.", color=ECON_COLOR_ACCENT))




# =========================================
# AFK SYSTEM
# =========================================

async def handle_afk_on_message(message: discord.Message):
    if message.author.bot or message.guild is None:
        return

    gid = str(message.guild.id)
    uid = str(message.author.id)
    is_afk_cmd = message.content.strip().casefold().startswith("!afk")

    if not is_afk_cmd:
        with get_db() as db:
            row = db.execute(
                "SELECT since FROM afk_users WHERE guild_id = ? AND user_id = ?",
                (gid, uid)
            ).fetchone()
        if row:
            with get_db_immediate() as db:
                db.execute(
                    "DELETE FROM afk_users WHERE guild_id = ? AND user_id = ?",
                    (gid, uid)
                )
            elapsed = max(1, int((now_utc() - datetime.fromisoformat(row["since"])).total_seconds()))
            try:
                await message.channel.send(
                    f"👋 Selamat datang kembali {message.author.mention}! Status AFK dicabut (durasi: **{format_time(elapsed)}**).",
                    delete_after=8
                )
            except discord.HTTPException:
                pass

    if message.mentions:
        afk_notices = []
        seen_ids = set()
        for m in message.mentions:
            if m.bot or m.id == message.author.id or m.id in seen_ids:
                continue
            seen_ids.add(m.id)
            with get_db() as db:
                row = db.execute(
                    "SELECT reason, since FROM afk_users WHERE guild_id = ? AND user_id = ?",
                    (gid, str(m.id))
                ).fetchone()
            if row:
                elapsed = max(1, int((now_utc() - datetime.fromisoformat(row["since"])).total_seconds()))
                afk_notices.append(f"💤 **{m.display_name}** sedang AFK ({format_time(elapsed)} lalu) — *{row['reason']}*")
        if afk_notices:
            try:
                await message.reply("\n".join(afk_notices), mention_author=False, delete_after=12)
            except discord.HTTPException:
                pass


@bot.command(name="afk")
async def afk_command(ctx, *, alasan: str = "Sedang AFK"):
    """Pasang status AFK di server ini."""
    if ctx.guild is None:
        return
    clean_reason = alasan.strip()[:150] or "Sedang AFK"
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO afk_users (guild_id, user_id, reason, since)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                reason = excluded.reason,
                since = excluded.since""",
            (str(ctx.guild.id), str(ctx.author.id), clean_reason, now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "💤 STATUS AFK AKTIF",
        f"{ctx.author.mention} sekarang AFK.\n**Alasan:** {clean_reason}",
        color=ECON_COLOR_DARK
    ))


# =========================================
# LIVE SERVER STATS SYSTEM
# =========================================

async def _update_guild_server_stats(guild: discord.Guild, cfg: dict):
    total_members = guild.member_count or len(guild.members)
    online_count = sum(1 for m in guild.members if m.status != discord.Status.offline)
    voice_count = sum(len([m for m in vc.members if not m.bot]) for vc in guild.voice_channels)

    targets = [
        (cfg.get("members_channel_id"), f"👥 Members: {total_members:,}"),
        (cfg.get("online_channel_id"), f"🟢 Online: {online_count:,}"),
        (cfg.get("voice_channel_id"), f"🔊 In Voice: {voice_count:,}"),
    ]
    for ch_id, desired_name in targets:
        if not ch_id:
            continue
        ch = guild.get_channel(int(ch_id))
        if ch and ch.name != desired_name:
            try:
                await ch.edit(name=desired_name, reason="ΛΞTHERBØT Live Server Stats")
            except discord.HTTPException:
                pass


@tasks.loop(minutes=10)
async def process_server_stats():
    with get_db() as db:
        rows = db.execute("SELECT * FROM server_stats_settings WHERE enabled = 1").fetchall()
    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None:
            continue
        try:
            await _update_guild_server_stats(guild, dict(row))
        except Exception:
            logger.exception("Error updating server stats for guild %s", row["guild_id"])


@process_server_stats.before_loop
async def before_process_server_stats():
    await bot.wait_until_ready()


@bot.group(name="serverstats", aliases=["sstats"], invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def serverstats_cmd(ctx):
    """Kelola Live Server Stats di atas daftar channel (Admin)."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT * FROM server_stats_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    status = "✅ Aktif" if (cfg and int(cfg["enabled"]) == 1) else "❌ Nonaktif / Belum Setup"
    embed = make_econ_embed(
        "📊 LIVE SERVER STATS",
        (
            f"**Status:** {status}\n"
            "Menampilkan jumlah Members, Online, dan In Voice secara otomatis (update tiap 10 menit).\n\n"
            "`!serverstats setup` — Buat channel stats otomatis\n"
            "`!serverstats off` — Hentikan pembaruan & hapus channel stats"
        ),
        color=ECON_COLOR_PRIMARY
    )
    await ctx.send(embed=embed)


@serverstats_cmd.command(name="setup")
@commands.has_permissions(administrator=True)
async def serverstats_setup(ctx):
    """Buat kategori & 3 channel Live Server Stats (Admin)."""
    overwrites = {
        ctx.guild.default_role: discord.PermissionOverwrite(connect=False, view_channel=True),
        ctx.guild.me: discord.PermissionOverwrite(manage_channels=True, connect=True, view_channel=True),
    }
    try:
        cat = await ctx.guild.create_category("📊 SERVER STATS", position=0, overwrites=overwrites)
        ch_mem = await ctx.guild.create_voice_channel("👥 Members: ...", category=cat, overwrites=overwrites)
        ch_on = await ctx.guild.create_voice_channel("🟢 Online: ...", category=cat, overwrites=overwrites)
        ch_vc = await ctx.guild.create_voice_channel("🔊 In Voice: ...", category=cat, overwrites=overwrites)
    except discord.HTTPException as err:
        return await ctx.send(embed=make_econ_embed("❌ GAGAL MEMBUAT CHANNEL", f"Pastikan bot punya izin Manage Channels: {err}", ECON_COLOR_ERROR))

    cfg = {
        "guild_id": str(ctx.guild.id),
        "category_id": str(cat.id),
        "members_channel_id": str(ch_mem.id),
        "online_channel_id": str(ch_on.id),
        "voice_channel_id": str(ch_vc.id),
    }
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO server_stats_settings
            (guild_id, category_id, members_channel_id, online_channel_id, voice_channel_id, enabled, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                category_id = excluded.category_id,
                members_channel_id = excluded.members_channel_id,
                online_channel_id = excluded.online_channel_id,
                voice_channel_id = excluded.voice_channel_id,
                enabled = 1,
                updated_at = excluded.updated_at""",
            (cfg["guild_id"], cfg["category_id"], cfg["members_channel_id"], cfg["online_channel_id"], cfg["voice_channel_id"], now_utc().isoformat())
        )
    await _update_guild_server_stats(ctx.guild, cfg)
    await ctx.send(embed=make_econ_embed("✅ SERVER STATS AKTIF", "Channel statistik server berhasil dibuat dan akan diperbarui otomatis.", color=ECON_COLOR_ACCENT))


@serverstats_cmd.command(name="off", aliases=["reset"])
@commands.has_permissions(administrator=True)
async def serverstats_off(ctx):
    """Matikan & hapus channel Live Server Stats (Admin)."""
    with get_db() as db:
        cfg = db.execute("SELECT * FROM server_stats_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    if cfg:
        for key in ("members_channel_id", "online_channel_id", "voice_channel_id", "category_id"):
            cid = cfg[key]
            if cid:
                ch = ctx.guild.get_channel(int(cid))
                if ch:
                    try:
                        await ch.delete(reason="ΛΞTHERBØT Server Stats dimatikan")
                    except discord.HTTPException:
                        pass
        with get_db_immediate() as db:
            db.execute("UPDATE server_stats_settings SET enabled = 0, updated_at = ? WHERE guild_id = ?", (now_utc().isoformat(), str(ctx.guild.id)))
    await ctx.send(embed=make_econ_embed("✅ SERVER STATS DINONAKTIFKAN", "Channel statistik server telah dihapus.", color=ECON_COLOR_DARK))


# =========================================
# SUGGESTION BOX SYSTEM
# =========================================

def _build_suggestion_embed(s_row: dict, up_count: int, down_count: int, author_obj: discord.abc.User | None = None, note: str | None = None) -> discord.Embed:
    status_map = {
        "pending": ("⏳ Menunggu Review", ECON_COLOR_PRIMARY),
        "approved": ("✅ Diterima", ECON_COLOR_ACCENT),
        "rejected": ("❌ Ditolak", ECON_COLOR_ERROR),
    }
    status_txt, color = status_map.get(s_row["status"], ("⏳ Menunggu Review", ECON_COLOR_PRIMARY))
    embed = make_econ_embed(
        f"💡 SARAN #{s_row['id']}",
        f"> {s_row['content']}",
        color=color
    )
    embed.add_field(name="Pengirim", value=f"<@{s_row['author_id']}>", inline=True)
    embed.add_field(name="Status", value=status_txt, inline=True)
    embed.add_field(name="Voting", value=f"👍 **{up_count}**  |  👎 **{down_count}**", inline=True)
    if note:
        embed.add_field(name="Catatan Admin", value=note, inline=False)
    if author_obj:
        embed.set_thumbnail(url=author_obj.display_avatar.url)
    embed.set_footer(text="ΛΞTHERBØT • Suggestion System")
    return embed


class SuggestVoteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_suggest:vote:(?P<suggestion_id>\d+):(?P<vote_type>up|down)"
):
    def __init__(self, suggestion_id: int, vote_type: str):
        super().__init__(
            discord.ui.Button(
                label="👍 Setuju" if vote_type == "up" else "👎 Tidak",
                style=discord.ButtonStyle.success if vote_type == "up" else discord.ButtonStyle.danger,
                custom_id=f"aetherbot_suggest:vote:{suggestion_id}:{vote_type}"
            )
        )
        self.suggestion_id = suggestion_id
        self.vote_type = vote_type

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("suggestion_id")), match.group("vote_type"))

    async def callback(self, interaction: discord.Interaction):
        val = 1 if self.vote_type == "up" else -1
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            s_row = db.execute("SELECT * FROM suggestions WHERE id = ?", (self.suggestion_id,)).fetchone()
            if not s_row:
                return await interaction.response.send_message("Saran tidak ditemukan.", ephemeral=True)
            existing = db.execute(
                "SELECT vote FROM suggestion_votes WHERE suggestion_id = ? AND user_id = ?",
                (self.suggestion_id, uid)
            ).fetchone()
            if existing and int(existing["vote"]) == val:
                db.execute(
                    "DELETE FROM suggestion_votes WHERE suggestion_id = ? AND user_id = ?",
                    (self.suggestion_id, uid)
                )
            else:
                db.execute(
                    """INSERT INTO suggestion_votes (suggestion_id, user_id, vote)
                    VALUES (?, ?, ?)
                    ON CONFLICT(suggestion_id, user_id) DO UPDATE SET vote = excluded.vote""",
                    (self.suggestion_id, uid, val)
                )
            up_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = 1", (self.suggestion_id,)).fetchone()["c"]
            down_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = -1", (self.suggestion_id,)).fetchone()["c"]

        author_obj = interaction.guild.get_member(int(s_row["author_id"])) if interaction.guild else None
        embed = _build_suggestion_embed(dict(s_row), int(up_c), int(down_c), author_obj=author_obj)
        await interaction.response.edit_message(embed=embed)


@bot.command(name="suggest", aliases=["saran"])
async def suggest_command(ctx, *, saran: str):
    """Kirim ide atau saran untuk server."""
    if ctx.guild is None:
        return
    with get_db() as db:
        cfg = db.execute("SELECT channel_id FROM suggestion_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()
    if not cfg or not cfg["channel_id"]:
        return await ctx.send(embed=make_econ_embed("❌ BELUM DIATUR", "Admin belum mengatur channel saran dengan `!suggestadmin channel #channel`.", ECON_COLOR_ERROR))

    target_ch = ctx.guild.get_channel(int(cfg["channel_id"]))
    if target_ch is None:
        return await ctx.send(embed=make_econ_embed("❌ CHANNEL TIDAK DITEMUKAN", "Channel saran tidak ditemukan.", ECON_COLOR_ERROR))

    clean_saran = saran.strip()[:1000]
    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO suggestions (guild_id, channel_id, author_id, content, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)""",
            (str(ctx.guild.id), str(target_ch.id), str(ctx.author.id), clean_saran, now_utc().isoformat())
        )
        sid = cur.lastrowid
        s_row = dict(db.execute("SELECT * FROM suggestions WHERE id = ?", (sid,)).fetchone())

    embed = _build_suggestion_embed(s_row, 0, 0, author_obj=ctx.author)
    view = discord.ui.View(timeout=None)
    view.add_item(SuggestVoteButton(sid, "up"))
    view.add_item(SuggestVoteButton(sid, "down"))
    msg = await target_ch.send(embed=embed, view=view)

    with get_db_immediate() as db:
        db.execute("UPDATE suggestions SET message_id = ? WHERE id = ?", (str(msg.id), sid))

    if target_ch.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ SARAN TERKIRIM", f"Saran `#{sid}` berhasil dikirim ke {target_ch.mention}!", color=ECON_COLOR_ACCENT))


@bot.group(name="suggestadmin", invoke_without_command=True)
@commands.has_permissions(administrator=True)
async def suggestadmin_cmd(ctx):
    """Pengaturan Suggestion Box (Admin)."""
    await ctx.send(embed=make_econ_embed(
        "💡 SUGGESTION ADMIN",
        (
            "`!suggestadmin channel #channel` — Atur channel saran\n"
            "`!suggestadmin approve <id> [catatan]` — Terima saran\n"
            "`!suggestadmin reject <id> [catatan]` — Tolak saran"
        ),
        color=ECON_COLOR_PRIMARY
    ))


@suggestadmin_cmd.command(name="channel")
@commands.has_permissions(administrator=True)
async def suggestadmin_channel(ctx, channel: discord.TextChannel):
    """Atur channel tujuan saran."""
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO suggestion_settings (guild_id, channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
            (str(ctx.guild.id), str(channel.id), now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed("✅ CHANNEL SARAN DIATUR", f"Semua `!suggest` akan dikirim ke {channel.mention}.", color=ECON_COLOR_ACCENT))


async def _update_suggestion_status(ctx, suggestion_id: int, new_status: str, note: str | None):
    with get_db_immediate() as db:
        s_row = db.execute("SELECT * FROM suggestions WHERE id = ? AND guild_id = ?", (suggestion_id, str(ctx.guild.id))).fetchone()
        if not s_row:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Saran `#{suggestion_id}` tidak ditemukan.", ECON_COLOR_ERROR))
        db.execute("UPDATE suggestions SET status = ? WHERE id = ?", (new_status, suggestion_id))
        updated = dict(db.execute("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone())
        up_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = 1", (suggestion_id,)).fetchone()["c"]
        down_c = db.execute("SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id = ? AND vote = -1", (suggestion_id,)).fetchone()["c"]

    _raw_ch_id = str(updated.get("channel_id") or "")
    ch = ctx.guild.get_channel(int(_raw_ch_id)) if _raw_ch_id.isdigit() else None
    if ch and updated["message_id"]:
        try:
            msg = await ch.fetch_message(int(updated["message_id"]))
            author_obj = ctx.guild.get_member(int(updated["author_id"]))
            embed = _build_suggestion_embed(updated, int(up_c), int(down_c), author_obj=author_obj, note=note)
            await msg.edit(embed=embed)
        except discord.HTTPException:
            pass
    await ctx.send(embed=make_econ_embed("✅ STATUS SARAN DIPERBARUI", f"Saran `#{suggestion_id}` ditandai sebagai **{new_status.upper()}**.", color=ECON_COLOR_ACCENT))


@suggestadmin_cmd.command(name="approve")
@commands.has_permissions(administrator=True)
async def suggestadmin_approve(ctx, suggestion_id: int, *, catatan: str = None):
    """Tandai saran sebagai Diterima."""
    await _update_suggestion_status(ctx, suggestion_id, "approved", catatan)


@suggestadmin_cmd.command(name="reject")
@commands.has_permissions(administrator=True)
async def suggestadmin_reject(ctx, suggestion_id: int, *, catatan: str = None):
    """Tandai saran sebagai Ditolak."""
    await _update_suggestion_status(ctx, suggestion_id, "rejected", catatan)




_SUGGEST_CATEGORIES: dict[str, tuple[str, str]] = {
    "saran_server": ("💡", "Saran Server"),
    "ide_fitur": ("✨", "Ide Fitur"),
    "laporan_bug": ("🐛", "Laporan Bug"),
    "saran_dev": ("👨‍💻", "Saran untuk Developer"),
    "lainnya": ("📌", "Lainnya"),
}
_SUGGEST_NOTIFY_OWNER_KEYS: frozenset[str] = frozenset({"ide_fitur", "laporan_bug", "saran_dev"})
_SUGGEST_ALLOWED_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_SUGGEST_MAX_FILE_BYTES = 8 * 1024 * 1024
_SUGGEST_SUBMIT_COOLDOWN_SEC = 4.0
_suggest_submit_last_ts: dict[tuple[int, int], float] = {}
_suggest_dm_sent_ids: set[int] = set()


async def _notify_owner_suggestion_dm(
    suggestion_id: int,
    guild: discord.Guild,
    target_ch: discord.abc.GuildChannel | None,
    author: discord.abc.User,
    category_key: str,
    title: str,
    description: str,
    submitted_at_iso: str,
    img_bytes: bytes | None = None,
    img_filename: str | None = None,
) -> bool:
    """Kirim 1 salinan DM terkontrol ke OWNER_USER_ID khusus Laporan Bug & Saran untuk Developer."""
    if category_key not in _SUGGEST_NOTIFY_OWNER_KEYS:
        return False
    if suggestion_id in _suggest_dm_sent_ids:
        return False
    _suggest_dm_sent_ids.add(suggestion_id)
    if len(_suggest_dm_sent_ids) > 2048:
        oldest = sorted(_suggest_dm_sent_ids)[:512]
        for old_id in oldest:
            _suggest_dm_sent_ids.discard(old_id)

    emoji, cat_label = _SUGGEST_CATEGORIES.get(category_key, ("📌", category_key))
    try:
        owner_id_int = int(OWNER_USER_ID)
        owner_user = bot.get_user(owner_id_int) or await bot.fetch_user(owner_id_int)
        if owner_user is None:
            return False
        dm_embed = make_econ_embed(
            f"{emoji} {cat_label.upper()} • #{suggestion_id}",
            f"**{title}**\n\n{description}",
            color=ECON_COLOR_ACCENT if category_key == "saran_dev" else ECON_COLOR_ERROR,
        )
        dm_embed.add_field(name="ID Submission", value=f"`#{suggestion_id}`", inline=True)
        dm_embed.add_field(name="Pengirim", value=f"{author.display_name} (`@{author.name}`)\nID: `{author.id}`", inline=True)
        ch_display = target_ch.mention if target_ch is not None else "DM Developer (Privat)"
        dm_embed.add_field(name="Server / Channel", value=f"{guild.name}\n{ch_display}", inline=True)
        dm_embed.add_field(name="Waktu Submission", value=f"`{submitted_at_iso}`", inline=False)
        dm_embed.set_thumbnail(url=author.display_avatar.url)
        send_kw: dict = {"embed": dm_embed}
        if img_bytes is not None and img_filename:
            import io as _io
            dm_fname = f"dm_{img_filename}"
            dm_embed.set_image(url=f"attachment://{dm_fname}")
            send_kw["file"] = discord.File(_io.BytesIO(img_bytes), filename=dm_fname)
        dm_embed.set_footer(text=f"ΛΞTHERBØT • Notifikasi {cat_label}")
        await owner_user.send(**send_kw)
        return True
    except (discord.Forbidden, discord.HTTPException, ValueError) as err:
        logger.warning("Gagal mengirim DM owner untuk suggestion #%s (%s): %s", suggestion_id, category_key, err)
        return False
    except Exception as err:
        logger.warning("Error tak terduga saat DM owner untuk suggestion #%s: %s", suggestion_id, err)
        return False


class SuggestionModal(discord.ui.Modal, title="💡 Form Kotak Saran"):
    def __init__(self):
        super().__init__(timeout=600)

        self.category_select = discord.ui.Select(
            custom_id="aetherbot_suggest:field:category",
            placeholder="Pilih kategori saran...",
            min_values=1,
            max_values=1,
            required=True,
            options=[
                discord.SelectOption(label="Saran Server", value="saran_server", emoji="💡"),
                discord.SelectOption(label="Ide Fitur", value="ide_fitur", emoji="✨"),
                discord.SelectOption(label="Laporan Bug", value="laporan_bug", emoji="🐛"),
                discord.SelectOption(label="Saran untuk Developer", value="saran_dev", emoji="👨‍💻"),
                discord.SelectOption(label="Lainnya", value="lainnya", emoji="📌"),
            ],
        )
        self.add_item(discord.ui.Label(
            text="Kategori",
            description="Ide Fitur, Bug & Saran Dev dikirim privat ke DM Developer",
            component=self.category_select,
        ))

        self.title_input = discord.ui.TextInput(
            custom_id="aetherbot_suggest:field:title",
            style=discord.TextStyle.short,
            placeholder="Ringkasan singkat saran atau laporan",
            max_length=100,
            required=True,
        )
        self.add_item(discord.ui.Label(
            text="Judul",
            description="Wajib diisi — maks. 100 karakter",
            component=self.title_input,
        ))

        self.desc_input = discord.ui.TextInput(
            custom_id="aetherbot_suggest:field:desc",
            style=discord.TextStyle.paragraph,
            placeholder="Jelaskan ide, kritik, masukan teknis, atau langkah terjadinya bug...",
            max_length=850,
            required=True,
        )
        self.add_item(discord.ui.Label(
            text="Deskripsi",
            description="Wajib diisi — maks. 850 karakter",
            component=self.desc_input,
        ))

        self.attachment_upload = discord.ui.FileUpload(
            custom_id="aetherbot_suggest:field:attachment",
            min_values=0,
            max_values=1,
            required=False,
        )
        self.add_item(discord.ui.Label(
            text="Lampiran Gambar",
            description="Opsional — maks. 1 gambar (PNG/JPG/WEBP/GIF, maks. 8 MB)",
            component=self.attachment_upload,
        ))

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return await interaction.response.send_message(
                "❌ Form saran hanya dapat digunakan di dalam server.", ephemeral=True
            )
        guild = interaction.guild

        import time as _t
        now_mono = _t.monotonic()
        dedup_key = (guild.id, interaction.user.id)
        if (now_mono - _suggest_submit_last_ts.get(dedup_key, 0.0)) < _SUGGEST_SUBMIT_COOLDOWN_SEC:
            return await interaction.response.send_message(
                "⏳ Saran kamu sedang diproses, tunggu beberapa detik ya.", ephemeral=True
            )
        _suggest_submit_last_ts[dedup_key] = now_mono
        if len(_suggest_submit_last_ts) > 512:
            stale = [k for k, ts in _suggest_submit_last_ts.items() if (now_mono - ts) > 60.0]
            for k in stale:
                _suggest_submit_last_ts.pop(k, None)

        await interaction.response.defer(ephemeral=True)

        cat_key = str(self.category_select.values[0]).strip() if self.category_select.values else "lainnya"
        if cat_key not in _SUGGEST_CATEGORIES:
            cat_key = "lainnya"
        emoji, cat_label = _SUGGEST_CATEGORIES[cat_key]
        is_dm_only = cat_key in _SUGGEST_NOTIFY_OWNER_KEYS

        target_ch = None
        if not is_dm_only:
            with get_db() as db:
                cfg = db.execute(
                    "SELECT channel_id FROM suggestion_settings WHERE guild_id = ?",
                    (str(guild.id),),
                ).fetchone()
            if not cfg or not cfg["channel_id"]:
                return await interaction.followup.send(
                    "❌ Admin belum mengatur channel saran dengan `!suggestadmin channel #channel` atau `/serverconfig setup fitur:suggestion`.",
                    ephemeral=True,
                )
            target_ch = guild.get_channel(int(cfg["channel_id"]))
            if target_ch is None:
                return await interaction.followup.send("❌ Channel saran tidak ditemukan.", ephemeral=True)

        title_v = (self.title_input.value or "").strip()
        desc_v = (self.desc_input.value or "").strip()
        if not title_v or not desc_v:
            return await interaction.followup.send("❌ **Judul** dan **Deskripsi** wajib diisi.", ephemeral=True)
        if len(title_v) > 100 or len(desc_v) > 850:
            return await interaction.followup.send("❌ Panjang judul/deskripsi melebihi batas karakter.", ephemeral=True)

        img_bytes: bytes | None = None
        img_fname: str | None = None
        uploads = list(self.attachment_upload.values or [])
        if uploads:
            att = uploads[0]
            orig_name = (getattr(att, "filename", "") or "lampiran.png").strip()
            ext = "." + orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else ""
            ctype = (getattr(att, "content_type", "") or "").lower()
            if ext not in _SUGGEST_ALLOWED_EXTS or (ctype and not ctype.startswith("image/")):
                return await interaction.followup.send(
                    "❌ Lampiran harus berupa gambar valid (**PNG, JPG, JPEG, WEBP, atau GIF**).",
                    ephemeral=True,
                )
            if int(getattr(att, "size", 0) or 0) > _SUGGEST_MAX_FILE_BYTES:
                return await interaction.followup.send(
                    "❌ Ukuran lampiran melebihi batas **8 MB**.", ephemeral=True
                )
            try:
                raw_bytes = await att.read()
                if len(raw_bytes) > _SUGGEST_MAX_FILE_BYTES:
                    return await interaction.followup.send(
                        "❌ Ukuran lampiran melebihi batas **8 MB**.", ephemeral=True
                    )
                img_bytes = raw_bytes
                img_fname = f"suggest_{interaction.user.id}{ext}"
            except discord.HTTPException as err:
                return await interaction.followup.send(f"❌ Gagal membaca lampiran: `{err}`", ephemeral=True)

        submitted_at = now_utc().isoformat()
        formatted_content = f"[{emoji} {cat_label}] **{title_v}**\n{desc_v}"[:1000]

        # Simpan ke tabel suggestions yang sudah ada (tanpa ubah skema DB)
        stored_channel_id = "DM" if is_dm_only else str(target_ch.id)
        with get_db_immediate() as db:
            cur = db.execute(
                """INSERT INTO suggestions (guild_id, channel_id, author_id, content, status, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?)""",
                (str(guild.id), stored_channel_id, str(interaction.user.id), formatted_content, submitted_at),
            )
            sid = cur.lastrowid
            s_row = dict(db.execute("SELECT * FROM suggestions WHERE id = ?", (sid,)).fetchone())

        # Laporan Bug & Saran untuk Developer dikirim privat ke DM Developer saja (tidak tampil di server)
        if is_dm_only:
            sent_dm = await _notify_owner_suggestion_dm(
                suggestion_id=sid,
                guild=guild,
                target_ch=None,
                author=interaction.user,
                category_key=cat_key,
                title=title_v,
                description=desc_v,
                submitted_at_iso=submitted_at,
                img_bytes=img_bytes,
                img_filename=img_fname,
            )
            if sent_dm:
                return await interaction.followup.send(
                    f"✅ **{cat_label}** `#{sid}` berhasil dikirim secara privat ke **DM Developer** (tidak ditampilkan di server).",
                    ephemeral=True,
                )
            return await interaction.followup.send(
                f"⚠️ **{cat_label}** `#{sid}` tersimpan, namun gagal mengirim DM ke Developer. Silakan coba lagi nanti.",
                ephemeral=True,
            )

        embed = _build_suggestion_embed(s_row, 0, 0, author_obj=interaction.user)
        send_kw: dict = {"embed": embed}
        view = discord.ui.View(timeout=None)
        view.add_item(SuggestVoteButton(sid, "up"))
        view.add_item(SuggestVoteButton(sid, "down"))
        send_kw["view"] = view
        if img_bytes is not None and img_fname:
            import io as _io
            embed.set_image(url=f"attachment://{img_fname}")
            send_kw["file"] = discord.File(_io.BytesIO(img_bytes), filename=img_fname)

        try:
            msg = await target_ch.send(**send_kw)
        except discord.HTTPException as err:
            return await interaction.followup.send(
                f"❌ Gagal mengirim saran ke {target_ch.mention}: `{err}`", ephemeral=True
            )

        with get_db_immediate() as db:
            db.execute("UPDATE suggestions SET message_id = ? WHERE id = ?", (str(msg.id), sid))

        await interaction.followup.send(
            f"✅ **{cat_label}** `#{sid}` berhasil dikirim ke {target_ch.mention}!",
            ephemeral=True,
        )

# =========================================
# BIRTHDAY SYSTEM
# =========================================

MONTH_NAMES_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April",
    5: "Mei", 6: "Juni", 7: "Juli", 8: "Agustus",
    9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}
BIRTHDAY_DEFAULT_CASH = 500


@tasks.loop(minutes=15)
async def process_birthdays():
    now_jkt = now_utc().astimezone(JAKARTA)
    day = now_jkt.day
    month = now_jkt.month
    year = now_jkt.year
    now_iso = now_utc().isoformat()

    with get_db() as db:
        bday_rows = db.execute(
            "SELECT user_id, last_celebrated_year FROM birthdays WHERE day = ? AND month = ?",
            (day, month)
        ).fetchall()
        guild_cfgs = db.execute(
            "SELECT guild_id, channel_id, reward_cash FROM birthday_settings WHERE channel_id IS NOT NULL"
        ).fetchall()

    if not bday_rows:
        return

    for b_row in bday_rows:
        uid_int = int(b_row["user_id"])
        uid = str(uid_int)
        reward_granted = False

        if int(b_row["last_celebrated_year"]) < year:
            async with get_user_lock(uid_int):
                with get_db_immediate() as db:
                    fresh = db.execute(
                        "SELECT last_celebrated_year FROM birthdays WHERE user_id = ?",
                        (uid,)
                    ).fetchone()
                    if fresh and int(fresh["last_celebrated_year"]) < year:
                        _ensure_econ_account_tx(db, uid, now_iso)
                        db.execute(
                            "UPDATE birthdays SET last_celebrated_year = ?, updated_at = ? WHERE user_id = ?",
                            (year, now_iso, uid)
                        )
                        db.execute(
                            "UPDATE economy_accounts SET wallet = wallet + ?, updated_at = ? WHERE user_id = ?",
                            (BIRTHDAY_DEFAULT_CASH, now_iso, uid)
                        )
                        acc_row = db.execute(
                            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                            (uid,)
                        ).fetchone()
                        _log_econ_tx(
                            db, uid, "birthday_reward", BIRTHDAY_DEFAULT_CASH,
                            int(acc_row["wallet"]), int(acc_row["bank"]),
                            f"Hadiah ulang tahun ({day:02d}-{month:02d}-{year})",
                            timestamp=now_iso
                        )
                        reward_granted = True

        for gcfg in guild_cfgs:
            guild = bot.get_guild(int(gcfg["guild_id"]))
            if guild is None or is_server_blacklisted(guild.id):
                continue
            member = guild.get_member(uid_int)
            if member is None or member.bot:
                continue
            ch = guild.get_channel(int(gcfg["channel_id"]))
            if ch is None:
                continue

            with get_db_immediate() as db:
                cur = db.execute(
                    "INSERT OR IGNORE INTO birthday_guild_logs (guild_id, user_id, year) VALUES (?, ?, ?)",
                    (str(guild.id), uid, year)
                )
                if cur.rowcount == 0:
                    continue

            embed = make_econ_embed(
                "🎂 SELAMAT ULANG TAHUN!",
                (
                    f"Hari ini adalah hari spesial untuk {member.mention}!\n\n"
                    f"Semoga panjang umur, sehat selalu, dan makin betah di **{guild.name}**!\n"
                    + (f"🎁 Hadiah Ulang Tahun: **+{format_cash(BIRTHDAY_DEFAULT_CASH)}** telah masuk ke Wallet!" if reward_granted else "")
                ),
                color=ECON_COLOR_ACCENT
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text="ΛΞTHERBØT • Birthday System")
            try:
                await ch.send(
                    content=member.mention,
                    embed=embed,
                    allowed_mentions=discord.AllowedMentions(users=True)
                )
            except discord.HTTPException:
                pass


@process_birthdays.before_loop
async def before_process_birthdays():
    await bot.wait_until_ready()


@bot.group(name="birthday", aliases=["bday", "ultah"], invoke_without_command=True)
async def birthday_cmd(ctx):
    """Lihat daftar ulang tahun member di server ini."""
    if ctx.guild is None:
        return
    with get_db() as db:
        mine = db.execute("SELECT day, month FROM birthdays WHERE user_id = ?", (str(ctx.author.id),)).fetchone()
        all_rows = db.execute("SELECT user_id, day, month FROM birthdays ORDER BY month ASC, day ASC").fetchall()
        cfg = db.execute("SELECT channel_id FROM birthday_settings WHERE guild_id = ?", (str(ctx.guild.id),)).fetchone()

    my_txt = f"**{mine['day']:02d} {MONTH_NAMES_ID[mine['month']]}**" if mine else "Belum diatur (`!birthday set DD-MM`)"
    ch_txt = f"<#{cfg['channel_id']}>" if (cfg and cfg["channel_id"]) else "Belum diatur Admin"

    server_bdays = []
    for r in all_rows:
        m = ctx.guild.get_member(int(r["user_id"]))
        if m and not m.bot:
            server_bdays.append(f"• **{r['day']:02d} {MONTH_NAMES_ID[r['month']]}** — {m.display_name}")

    embed = make_econ_embed(
        "🎂 BIRTHDAY SYSTEM",
        (
            f"**Ulang Tahun Kamu:** {my_txt}\n"
            f"**Channel Ucapan:** {ch_txt}\n"
            f"**Hadiah Otomatis:** {format_cash(BIRTHDAY_DEFAULT_CASH)}"
        ),
        color=ECON_COLOR_ACCENT
    )
    embed.add_field(
        name="Daftar Ulang Tahun Server",
        value="\n".join(server_bdays[:15]) if server_bdays else "Belum ada member yang mendaftarkan ulang tahun.",
        inline=False
    )
    embed.add_field(
        name="Command",
        value=(
            "`!birthday set DD-MM` — Simpan tanggal lahirmu (contoh: `!birthday set 15-08`)\n"
            "`!birthday remove` — Hapus data ulang tahunmu\n"
            "`!birthday channel #channel` — Atur channel ucapan (Admin)"
        ),
        inline=False
    )
    await ctx.send(embed=embed)


@birthday_cmd.command(name="set")
async def birthday_set(ctx, tanggal: str):
    """Simpan tanggal ulang tahunmu dengan format DD-MM (contoh: 15-08)."""
    clean = tanggal.strip().replace("/", "-")
    match = re.fullmatch(r"(\d{1,2})-(\d{1,2})", clean)
    if not match:
        return await ctx.send(embed=make_econ_embed("❌ FORMAT SALAH", "Gunakan format `DD-MM`.\nContoh: `!birthday set 15-08`", ECON_COLOR_ERROR))

    day, month = int(match.group(1)), int(match.group(2))
    try:
        datetime(2024, month, day)  # 2024 kabisat agar 29-02 valid
    except ValueError:
        return await ctx.send(embed=make_econ_embed("❌ TANGGAL TIDAK VALID", "Tanggal atau bulan tidak valid.", ECON_COLOR_ERROR))

    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO birthdays (user_id, day, month, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                day = excluded.day,
                month = excluded.month,
                updated_at = excluded.updated_at""",
            (str(ctx.author.id), day, month, now_utc().isoformat())
        )
    await ctx.send(embed=make_econ_embed(
        "🎂 TANGGAL LAHIR DISIMPAN",
        f"Ulang tahunmu disimpan pada **{day:02d} {MONTH_NAMES_ID[month]}**!",
        color=ECON_COLOR_ACCENT
    ))


@birthday_cmd.command(name="remove", aliases=["hapus"])
async def birthday_remove(ctx):
    """Hapus tanggal ulang tahunmu dari bot."""
    with get_db_immediate() as db:
        cur = db.execute("DELETE FROM birthdays WHERE user_id = ?", (str(ctx.author.id),))
    if cur.rowcount == 0:
        return await ctx.send(embed=make_econ_embed("ℹ️ TIDAK ADA DATA", "Kamu belum menyimpan tanggal ulang tahun.", ECON_COLOR_DARK))
    await ctx.send(embed=make_econ_embed("✅ DATA DIHAPUS", "Tanggal ulang tahunmu telah dihapus.", color=ECON_COLOR_ACCENT))


@birthday_cmd.command(name="channel")
@commands.has_permissions(administrator=True)
async def birthday_channel(ctx, channel: discord.TextChannel | None = None):
    """Atur channel ucapan ulang tahun (Admin)."""
    ch_id = str(channel.id) if channel else None
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO birthday_settings (guild_id, channel_id, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET channel_id = excluded.channel_id, updated_at = excluded.updated_at""",
            (str(ctx.guild.id), ch_id, now_utc().isoformat())
        )
    msg = f"Ucapan ulang tahun otomatis dikirim ke {channel.mention}." if channel else "Channel ucapan ulang tahun dinonaktifkan."
    await ctx.send(embed=make_econ_embed("✅ BIRTHDAY CHANNEL", msg, color=ECON_COLOR_ACCENT))


# =========================================
# POLL / VOTING SYSTEM
# =========================================

def _build_poll_embed(poll_row: dict, vote_counts: dict[int, int]) -> discord.Embed:
    options = json.loads(poll_row["options_json"])
    total_votes = sum(vote_counts.values())
    is_closed = int(poll_row["closed"]) == 1

    lines = []
    for idx, opt in enumerate(options):
        cnt = vote_counts.get(idx, 0)
        pct = (cnt / total_votes * 100) if total_votes > 0 else 0.0
        filled = int(round((pct / 100) * 10))
        bar = "█" * filled + "░" * (10 - filled)
        lines.append(f"**{idx + 1}. {opt}**\n`[{bar}]` **{pct:.0f}%** ({cnt} suara)")

    status_txt = "🔒 Voting Ditutup" if is_closed else "🟢 Voting Terbuka"
    embed = make_econ_embed(
        f"📊 POLL #{poll_row['id']} • {poll_row['question']}",
        "\n\n".join(lines),
        color=ECON_COLOR_DARK if is_closed else ECON_COLOR_ACCENT
    )
    embed.add_field(name="Total Pemilih", value=f"**{total_votes}** orang", inline=True)
    embed.add_field(name="Status", value=status_txt, inline=True)
    embed.add_field(name="Pembuat", value=f"<@{poll_row['author_id']}>", inline=True)
    embed.set_footer(text="ΛΞTHERBØT • Poll System (Klik tombol di bawah untuk memilih)")
    return embed


POLL_AUTO_CLOSE_SECONDS = 1800.0


def _is_poll_expired(created_at_raw: str | None, ttl_seconds: float = POLL_AUTO_CLOSE_SECONDS) -> bool:
    if not created_at_raw:
        return False
    try:
        txt = str(created_at_raw).strip()
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (now_utc() - dt).total_seconds() >= ttl_seconds
    except (ValueError, TypeError):
        return False


class PollOptionButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_poll:vote:(?P<poll_id>\d+):(?P<option_idx>\d+)"
):
    def __init__(self, poll_id: int, option_idx: int, label: str = "Opsi"):
        super().__init__(
            discord.ui.Button(
                label=f"{option_idx + 1}. {label}"[:80],
                style=discord.ButtonStyle.secondary,
                custom_id=f"aetherbot_poll:vote:{poll_id}:{option_idx}"
            )
        )
        self.poll_id = poll_id
        self.option_idx = option_idx

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls(int(match.group("poll_id")), int(match.group("option_idx")), label=item.label or "Opsi")

    async def callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        with get_db_immediate() as db:
            p_row = db.execute("SELECT * FROM polls WHERE id = ?", (self.poll_id,)).fetchone()
            if not p_row:
                return await interaction.response.send_message("Polling tidak ditemukan.", ephemeral=True)
            expired_now = False
            is_closed = int(p_row["closed"]) == 1
            if not is_closed and _is_poll_expired(p_row["created_at"], POLL_AUTO_CLOSE_SECONDS):
                db.execute("UPDATE polls SET closed = 1 WHERE id = ? AND closed = 0", (self.poll_id,))
                is_closed = True
                expired_now = True
            if is_closed:
                if interaction.message is not None:
                    try:
                        closed_view = discord.ui.View.from_message(interaction.message)
                        for child in closed_view.children:
                            child.disabled = True
                        await interaction.message.edit(view=closed_view)
                    except discord.HTTPException:
                        pass
                msg_txt = (
                    "Polling ini sudah berakhir (lebih dari 30 menit)."
                    if expired_now
                    else "Polling ini sudah ditutup."
                )
                return await interaction.response.send_message(msg_txt, ephemeral=True)

            existing = db.execute(
                "SELECT option_idx FROM poll_votes WHERE poll_id = ? AND user_id = ?",
                (self.poll_id, uid)
            ).fetchone()
            if existing and int(existing["option_idx"]) == self.option_idx:
                db.execute(
                    "DELETE FROM poll_votes WHERE poll_id = ? AND user_id = ?",
                    (self.poll_id, uid)
                )
            else:
                db.execute(
                    """INSERT INTO poll_votes (poll_id, user_id, option_idx)
                    VALUES (?, ?, ?)
                    ON CONFLICT(poll_id, user_id) DO UPDATE SET option_idx = excluded.option_idx""",
                    (self.poll_id, uid, self.option_idx)
                )

            rows = db.execute(
                "SELECT option_idx, COUNT(*) AS c FROM poll_votes WHERE poll_id = ? GROUP BY option_idx",
                (self.poll_id,)
            ).fetchall()
            counts = {int(r["option_idx"]): int(r["c"]) for r in rows}

        embed = _build_poll_embed(dict(p_row), counts)
        await interaction.response.edit_message(embed=embed)


class PollView(discord.ui.View):
    def __init__(self, poll_id: int, timeout: float = 1800):
        super().__init__(timeout=timeout)
        self.poll_id = poll_id
        self.message: discord.Message | None = None

    async def on_timeout(self):
        try:
            with get_db_immediate() as db:
                db.execute("UPDATE polls SET closed = 1 WHERE id = ? AND closed = 0", (self.poll_id,))
        except Exception:
            pass
        await disable_view_on_timeout(self)


@bot.command(name="poll")
async def poll_command(ctx, *, konten: str):
    """Buat voting cepat. Format: !poll Pertanyaan | Opsi 1 | Opsi 2 ..."""
    if ctx.guild is None:
        return
    parts = [p.strip() for p in konten.split("|") if p.strip()]
    if len(parts) < 3:
        return await ctx.send(embed=make_econ_embed(
            "❌ FORMAT POLL SALAH",
            "Minimal masukkan **pertanyaan** dan **2 pilihan** dipisah tanda `|`.\nContoh: `!poll Jam mabar? | 19.00 | 20.00 | 21.00`",
            ECON_COLOR_ERROR
        ))

    question = parts[0][:200]
    options = [o[:70] for o in parts[1:9]]

    with get_db_immediate() as db:
        cur = db.execute(
            """INSERT INTO polls (guild_id, channel_id, author_id, question, options_json, closed, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)""",
            (str(ctx.guild.id), str(ctx.channel.id), str(ctx.author.id), question, json.dumps(options), now_utc().isoformat())
        )
        pid = cur.lastrowid
        p_row = dict(db.execute("SELECT * FROM polls WHERE id = ?", (pid,)).fetchone())

    embed = _build_poll_embed(p_row, {})
    view = PollView(pid, timeout=1800)
    for idx, opt in enumerate(options):
        view.add_item(PollOptionButton(pid, idx, opt))

    msg = await ctx.send(embed=embed, view=view)
    view.message = msg
    with get_db_immediate() as db:
        db.execute("UPDATE polls SET message_id = ? WHERE id = ?", (str(msg.id), pid))


@bot.command(name="pollclose")
async def pollclose_command(ctx, poll_id: int):
    """Tutup polling berdasarkan ID (Pembuat poll atau Admin)."""
    with get_db_immediate() as db:
        p_row = db.execute("SELECT * FROM polls WHERE id = ? AND guild_id = ?", (poll_id, str(ctx.guild.id))).fetchone()
        if not p_row:
            return await ctx.send(embed=make_econ_embed("❌ TIDAK DITEMUKAN", f"Poll `#{poll_id}` tidak ditemukan.", ECON_COLOR_ERROR))
        if int(p_row["author_id"]) != ctx.author.id and not ctx.author.guild_permissions.administrator:
            return await ctx.send(embed=make_econ_embed("⛔ AKSES DITOLAK", "Hanya pembuat poll atau Admin yang bisa menutup poll ini.", ECON_COLOR_ERROR))
        db.execute("UPDATE polls SET closed = 1 WHERE id = ?", (poll_id,))
        updated = dict(db.execute("SELECT * FROM polls WHERE id = ?", (poll_id,)).fetchone())
        rows = db.execute(
            "SELECT option_idx, COUNT(*) AS c FROM poll_votes WHERE poll_id = ? GROUP BY option_idx",
            (poll_id,)
        ).fetchall()
        counts = {int(r["option_idx"]): int(r["c"]) for r in rows}

    ch = ctx.guild.get_channel(int(updated["channel_id"]))
    if ch and updated["message_id"]:
        try:
            msg = await ch.fetch_message(int(updated["message_id"]))
            embed = _build_poll_embed(updated, counts)
            await msg.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
    await ctx.send(embed=make_econ_embed("🔒 POLL DITUTUP", f"Poll `#{poll_id}` telah ditutup.", color=ECON_COLOR_DARK))


# =========================================
# INTRO MEMBER SYSTEM
# =========================================

def get_intro_settings(guild_id: int) -> dict:
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT channel_id, auto_on_join, sticky_enabled, sticky_message_id FROM intro_settings WHERE guild_id = ?",
                (str(guild_id),)
            ).fetchone()
        if not row:
            return {"channel_id": None, "auto_on_join": False, "sticky_enabled": True, "sticky_message_id": None}
        keys = row.keys()
        return {
            "channel_id": row["channel_id"],
            "auto_on_join": bool(row["auto_on_join"]),
            "sticky_enabled": bool(row["sticky_enabled"]) if "sticky_enabled" in keys else True,
            "sticky_message_id": row["sticky_message_id"] if "sticky_message_id" in keys else None,
        }
    except Exception:
        return {"channel_id": None, "auto_on_join": False, "sticky_enabled": True, "sticky_message_id": None}


def set_intro_channel(guild_id: int, channel_id: int | None):
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO intro_settings (guild_id, channel_id, auto_on_join, sticky_enabled, updated_at)
            VALUES (?, ?, 0, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            channel_id = excluded.channel_id,
            updated_at = excluded.updated_at""",
            (str(guild_id), str(channel_id) if channel_id else None, now_utc().isoformat())
        )


def set_intro_auto_on_join(guild_id: int, enabled: bool):
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO intro_settings (guild_id, channel_id, auto_on_join, sticky_enabled, updated_at)
            VALUES (?, NULL, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            auto_on_join = excluded.auto_on_join,
            updated_at = excluded.updated_at""",
            (str(guild_id), int(enabled), now_utc().isoformat())
        )


def set_intro_sticky_enabled(guild_id: int, enabled: bool):
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO intro_settings (guild_id, channel_id, auto_on_join, sticky_enabled, updated_at)
            VALUES (?, NULL, 0, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            sticky_enabled = excluded.sticky_enabled,
            updated_at = excluded.updated_at""",
            (str(guild_id), int(enabled), now_utc().isoformat())
        )


def set_intro_sticky_message(guild_id: int, message_id: int | None):
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO intro_settings (guild_id, channel_id, auto_on_join, sticky_enabled, sticky_message_id, updated_at)
            VALUES (?, NULL, 0, 1, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
            sticky_message_id = excluded.sticky_message_id,
            updated_at = excluded.updated_at""",
            (str(guild_id), str(message_id) if message_id else None, now_utc().isoformat())
        )


_intro_sticky_locks: dict[int, asyncio.Lock] = {}
_intro_sticky_last_ts: dict[int, float] = {}


async def refresh_sticky_intro_panel(
    guild: discord.Guild,
    channel: discord.TextChannel,
    force: bool = False,
    content: str | None = None,
):
    """Hapus semua panel intro lama di channel dan kirim 1 panel baru di paling bawah."""
    lock = _intro_sticky_locks.setdefault(channel.id, asyncio.Lock())
    async with lock:
        import time as _t
        now_ts = _t.monotonic()
        if not force and (now_ts - _intro_sticky_last_ts.get(channel.id, 0.0)) < 4.0:
            return

        cfg = get_intro_settings(guild.id)
        if not force and not cfg.get("sticky_enabled", True):
            return

        # Jika panel sticky sudah menjadi pesan paling bawah dan tidak dipaksa kirim ulang, lewati
        old_msg_id = cfg.get("sticky_message_id")
        if not force and old_msg_id and channel.last_message_id and str(channel.last_message_id) == str(old_msg_id):
            return

        deleted_ids: set[int] = set()
        if old_msg_id:
            try:
                old_msg = await channel.fetch_message(int(old_msg_id))
                await old_msg.delete()
                deleted_ids.add(old_msg.id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException, ValueError):
                pass

        # Bersihkan duplikat panel intro lama yang mungkin menumpuk di chat terbaru
        try:
            bot_id = bot.user.id if bot.user else None
            async for msg in channel.history(limit=20):
                if msg.id in deleted_ids:
                    continue
                if bot_id and msg.author.id == bot_id and msg.components and msg.embeds:
                    title_upper = (msg.embeds[0].title or "").upper()
                    if "INTRO MEMBER" in title_upper:
                        try:
                            await msg.delete()
                            deleted_ids.add(msg.id)
                        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                            pass
        except (discord.Forbidden, discord.HTTPException):
            pass

        try:
            sent = await channel.send(
                content=content,
                embed=build_intro_panel_embed(guild),
                view=build_intro_panel_view(),
            )
            set_intro_sticky_message(guild.id, sent.id)
            _intro_sticky_last_ts[channel.id] = _t.monotonic()
        except discord.HTTPException:
            pass


def build_blank_intro_text(guild_name: str) -> str:
    return (
        f"⚜️Intro Member {guild_name}⚜️\n\n"
        f"Nama          :\n"
        f"Usn Roblox :\n"
        f"Umur           :\n"
        f"Asal              :\n"
        f"Jenis kelamin :\n"
        f"Tujuan masuk clan :\n\n"
        f"Di isi ya ☺️"
    )


def build_filled_intro_text(
    guild_name: str,
    nama: str,
    usn_roblox: str,
    umur: str,
    asal: str,
    jenis_kelamin: str,
    tujuan: str,
) -> str:
    return (
        f"⚜️Intro Member {guild_name}⚜️\n\n"
        f"Nama          : {nama}\n"
        f"Usn Roblox : {usn_roblox}\n"
        f"Umur           : {umur}\n"
        f"Asal              : {asal}\n"
        f"Jenis kelamin : {jenis_kelamin}\n"
        f"Tujuan masuk clan : {tujuan}"
    )


def build_intro_panel_embed(guild: discord.Guild) -> discord.Embed:
    desc = (
        f"```text\n{build_blank_intro_text(guild.name)}\n```\n"
        "Klik **📝 Isi Intro** di bawah untuk mengisi lewat form otomatis, "
        "atau klik **📋 Salin Format** jika ingin salin teks manual."
    )
    embed = make_econ_embed(f"⚜️ INTRO MEMBER {guild.name.upper()} ⚜️", desc, color=ECON_COLOR_ACCENT)
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    embed.set_footer(text=f"{guild.name} • Intro Member System")
    return embed


_INTRO_ALLOWED_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_INTRO_MAX_FILE_BYTES = 8 * 1024 * 1024
_INTRO_SUBMIT_COOLDOWN_SEC = 4.0
_intro_submit_last_ts: dict[tuple[int, int], float] = {}


def _parse_umur_hobi(raw_value: str) -> tuple[str, str]:
    """Pisahkan input gabungan 'Umur & Hobi' secara aman tanpa memaksa separator tertentu."""
    raw = (raw_value or "").strip()
    if not raw:
        return "", ""
    for sep in ("|", "/", ";"):
        if sep in raw:
            left, right = [part.strip() for part in raw.split(sep, 1)]
            return left[:40], right[:100]
    if "," in raw:
        left, right = [part.strip() for part in raw.split(",", 1)]
        if any(ch.isdigit() for ch in left):
            return left[:40], right[:100]
    # Jika hanya angka/umur singkat, anggap umur; selain itu anggap hobi
    low = raw.casefold()
    if any(ch.isdigit() for ch in raw) and len(raw) <= 20 and ("th" in low or "tahun" in low or raw.replace(" ", "").isdigit()):
        return raw[:40], ""
    return "", raw[:100]


class IntroMemberModal(discord.ui.Modal, title="⚜️ Form Intro Member"):
    def __init__(self):
        super().__init__(timeout=600)

        self.nama_input = discord.ui.TextInput(
            custom_id="aetherbot_intro:field:nama",
            style=discord.TextStyle.short,
            placeholder="Masukkan nama panggilan kamu",
            max_length=50,
            required=True,
        )
        self.add_item(discord.ui.Label(
            text="Nama Panggilan",
            description="Wajib diisi — nama yang ingin dipanggil di server",
            component=self.nama_input,
        ))

        self.umur_hobi_input = discord.ui.TextInput(
            custom_id="aetherbot_intro:field:umur_hobi",
            style=discord.TextStyle.short,
            placeholder="Contoh: 20 | Gaming, Musik (atau isi salah satu)",
            max_length=120,
            required=False,
        )
        self.add_item(discord.ui.Label(
            text="Umur & Hobi",
            description="Opsional — pisahkan dengan | jika mengisi keduanya",
            component=self.umur_hobi_input,
        ))

        self.gender_select = discord.ui.Select(
            custom_id="aetherbot_intro:field:gender",
            placeholder="Pilih gender (opsional)",
            min_values=0,
            max_values=1,
            required=False,
            options=[
                discord.SelectOption(label="Laki-laki", value="Laki-laki"),
                discord.SelectOption(label="Perempuan", value="Perempuan"),
                discord.SelectOption(label="Lainnya", value="Lainnya"),
                discord.SelectOption(label="Rahasiakan", value="Rahasiakan"),
            ],
        )
        self.add_item(discord.ui.Label(
            text="Gender",
            description="Opsional — boleh dilewati",
            component=self.gender_select,
        ))

        self.tentang_input = discord.ui.TextInput(
            custom_id="aetherbot_intro:field:tentang",
            style=discord.TextStyle.paragraph,
            placeholder="Ceritakan sedikit tentang dirimu, game favorit, atau asal kota...",
            max_length=600,
            required=False,
        )
        self.add_item(discord.ui.Label(
            text="Tentang Saya",
            description="Opsional — maks. 600 karakter",
            component=self.tentang_input,
        ))

        self.foto_upload = discord.ui.FileUpload(
            custom_id="aetherbot_intro:field:foto",
            min_values=0,
            max_values=1,
            required=False,
        )
        self.add_item(discord.ui.Label(
            text="Foto Perkenalan",
            description="Opsional — maks. 1 gambar (PNG/JPG/WEBP/GIF, maks. 8 MB)",
            component=self.foto_upload,
        ))

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return await interaction.response.send_message(
                "❌ Form intro hanya dapat digunakan di dalam server.", ephemeral=True
            )
        guild = interaction.guild

        # Cegah duplikasi submission akibat klik ganda / callback berulang
        import time as _t
        now_mono = _t.monotonic()
        dedup_key = (guild.id, interaction.user.id)
        last_mono = _intro_submit_last_ts.get(dedup_key, 0.0)
        if (now_mono - last_mono) < _INTRO_SUBMIT_COOLDOWN_SEC:
            return await interaction.response.send_message(
                "⏳ Intro kamu sedang diproses, tunggu beberapa detik ya.", ephemeral=True
            )
        _intro_submit_last_ts[dedup_key] = now_mono
        if len(_intro_submit_last_ts) > 512:
            stale = [k for k, ts in _intro_submit_last_ts.items() if (now_mono - ts) > 60.0]
            for k in stale:
                _intro_submit_last_ts.pop(k, None)

        await interaction.response.defer(ephemeral=True)

        # Validasi field teks
        nama_v = (self.nama_input.value or "").strip()
        if not nama_v:
            return await interaction.followup.send("❌ **Nama Panggilan** wajib diisi.", ephemeral=True)
        if len(nama_v) > 50:
            return await interaction.followup.send("❌ **Nama Panggilan** maksimal 50 karakter.", ephemeral=True)

        raw_uh = (self.umur_hobi_input.value or "").strip()
        if len(raw_uh) > 120:
            return await interaction.followup.send("❌ **Umur & Hobi** maksimal 120 karakter.", ephemeral=True)
        umur_v, hobi_v = _parse_umur_hobi(raw_uh)

        gender_v = ""
        if self.gender_select.values:
            gender_v = str(self.gender_select.values[0]).strip()[:40]

        tentang_v = (self.tentang_input.value or "").strip()
        if len(tentang_v) > 600:
            return await interaction.followup.send("❌ **Tentang Saya** maksimal 600 karakter.", ephemeral=True)

        # Validasi foto opsional
        file_to_send: discord.File | None = None
        uploads = list(self.foto_upload.values or [])
        if uploads:
            att = uploads[0]
            orig_name = (getattr(att, "filename", "") or "intro_photo.png").strip()
            ext = "." + orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else ""
            ctype = (getattr(att, "content_type", "") or "").lower()
            if ext not in _INTRO_ALLOWED_EXTS or (ctype and not ctype.startswith("image/")):
                return await interaction.followup.send(
                    "❌ File harus berupa gambar valid (**PNG, JPG, JPEG, WEBP, atau GIF**).",
                    ephemeral=True,
                )
            fsize = int(getattr(att, "size", 0) or 0)
            if fsize > _INTRO_MAX_FILE_BYTES:
                return await interaction.followup.send(
                    "❌ Ukuran foto melebihi batas **8 MB**.",
                    ephemeral=True,
                )
            try:
                import io as _io
                img_bytes = await att.read()
                if len(img_bytes) > _INTRO_MAX_FILE_BYTES:
                    return await interaction.followup.send(
                        "❌ Ukuran foto melebihi batas **8 MB**.",
                        ephemeral=True,
                    )
                safe_fname = f"intro_{interaction.user.id}{ext}"
                file_to_send = discord.File(_io.BytesIO(img_bytes), filename=safe_fname)
            except discord.HTTPException as err:
                return await interaction.followup.send(
                    f"❌ Gagal memproses foto yang diunggah: `{err}`",
                    ephemeral=True,
                )

        # Simpan ke skema tabel member_intros yang sudah ada (tanpa ubah struktur DB)
        with get_db_immediate() as db:
            db.execute(
                """INSERT INTO member_intros
                (guild_id, user_id, nama, usn_roblox, umur, asal, jenis_kelamin, tujuan, updated_at)
                VALUES (?, ?, ?, '', ?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                nama = excluded.nama,
                umur = excluded.umur,
                asal = excluded.asal,
                jenis_kelamin = excluded.jenis_kelamin,
                tujuan = excluded.tujuan,
                updated_at = excluded.updated_at""",
                (
                    str(guild.id),
                    str(interaction.user.id),
                    nama_v,
                    umur_v,
                    hobi_v,
                    gender_v,
                    tentang_v,
                    now_utc().isoformat(),
                ),
            )

        cfg = get_intro_settings(guild.id)
        target_ch = guild.get_channel(int(cfg["channel_id"])) if cfg["channel_id"] else None
        if target_ch is None:
            target_ch = interaction.channel

        embed = make_econ_embed(
            f"⚜️ INTRO MEMBER • {interaction.user.display_name}",
            f"{interaction.user.mention} *(**@{interaction.user.name}**)*",
            color=ECON_COLOR_ACCENT,
        )
        embed.add_field(name="Nama Panggilan", value=nama_v, inline=True)
        if umur_v:
            embed.add_field(name="Umur", value=umur_v, inline=True)
        if gender_v:
            embed.add_field(name="Gender", value=gender_v, inline=True)
        if hobi_v:
            embed.add_field(name="Hobi", value=hobi_v, inline=False)
        if tentang_v:
            embed.add_field(name="Tentang Saya", value=tentang_v, inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        if file_to_send is not None:
            embed.set_image(url=f"attachment://{file_to_send.filename}")
        embed.set_footer(text=f"{guild.name} • Intro Member System")

        send_kw: dict = {"embed": embed}
        if file_to_send is not None:
            send_kw["file"] = file_to_send

        try:
            await target_ch.send(**send_kw)
            await interaction.followup.send(
                f"✅ Intro kamu berhasil dikirim ke {target_ch.mention}!",
                ephemeral=True,
            )
            cfg_now = get_intro_settings(guild.id)
            if cfg_now.get("sticky_enabled", True) and str(target_ch.id) == str(cfg_now.get("channel_id")):
                await refresh_sticky_intro_panel(guild, target_ch, force=False)
        except discord.HTTPException as err:
            await interaction.followup.send(
                f"❌ Gagal mengirim intro ke {target_ch.mention}: `{err}`",
                ephemeral=True,
            )

class IntroFillButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_intro:fill"
):
    def __init__(self):
        super().__init__(
            discord.ui.Button(
                label="📝 Isi Intro",
                style=discord.ButtonStyle.success,
                custom_id="aetherbot_intro:fill",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        await interaction.response.send_modal(IntroMemberModal())


class IntroCopyFormatButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"aetherbot_intro:copy"
):
    def __init__(self):
        super().__init__(
            discord.ui.Button(
                label="📋 Salin Format",
                style=discord.ButtonStyle.secondary,
                custom_id="aetherbot_intro:copy",
            )
        )

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return
        await interaction.response.send_message(
            build_blank_intro_text(interaction.guild.name),
            ephemeral=True,
        )


def build_intro_panel_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(IntroFillButton())
    view.add_item(IntroCopyFormatButton())
    return view


class IntroChannelSelect(discord.ui.ChannelSelect):
    def __init__(self, parent_view: "IntroSetupView"):
        self.parent_view = parent_view
        super().__init__(
            placeholder="📌 Pilih channel untuk menampung Intro Member...",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        ch = interaction.guild.get_channel(self.values[0].id)
        if ch is None:
            return await interaction.response.send_message("❌ Channel tidak ditemukan.", ephemeral=True)
        set_intro_channel(interaction.guild.id, ch.id)
        self.parent_view.last_note = f"✅ Channel intro diatur ke {ch.mention}."
        self.parent_view._refresh_components()
        await interaction.response.edit_message(embed=self.parent_view.build_embed(), view=self.parent_view)


class IntroSetupView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=180)
        self.guild = guild
        self.last_note = ""
        self._refresh_components()

    def _refresh_components(self):
        self.clear_items()
        cfg = get_intro_settings(self.guild.id)
        self.add_item(IntroChannelSelect(self))

        btn_send = discord.ui.Button(label="📨 Kirim Panel Intro", style=discord.ButtonStyle.primary, row=1)
        btn_send.callback = self._on_send_panel
        self.add_item(btn_send)

        auto_on = cfg["auto_on_join"]
        btn_auto = discord.ui.Button(
            label=f"👋 Auto Sambut Intro: {'ON' if auto_on else 'OFF'}",
            style=discord.ButtonStyle.success if auto_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_auto.callback = self._on_toggle_auto
        self.add_item(btn_auto)

        sticky_on = cfg.get("sticky_enabled", True)
        btn_sticky = discord.ui.Button(
            label=f"📌 Sticky Anti-Tenggelam: {'ON' if sticky_on else 'OFF'}",
            style=discord.ButtonStyle.success if sticky_on else discord.ButtonStyle.secondary,
            row=1,
        )
        btn_sticky.callback = self._on_toggle_sticky
        self.add_item(btn_sticky)

        btn_fill = discord.ui.Button(label="📝 Isi Intro Saya", style=discord.ButtonStyle.secondary, row=2)
        btn_fill.callback = self._on_fill
        self.add_item(btn_fill)

    def build_embed(self) -> discord.Embed:
        cfg = get_intro_settings(self.guild.id)
        ch = self.guild.get_channel(int(cfg["channel_id"])) if cfg["channel_id"] else None
        ch_txt = ch.mention if ch else "*Belum diatur (akan kirim di channel saat ini)*"
        auto_txt = "🟢 **ON** (Otomatis kirim kartu intro saat member baru join)" if cfg["auto_on_join"] else "⚫ **OFF**"
        sticky_txt = "🟢 **ON** (Panel tombol selalu dipindah ke paling bawah chat)" if cfg.get("sticky_enabled", True) else "⚫ **OFF**"
        desc = (
            f"Atur fitur **Intro Member** untuk server **{self.guild.name}**:\n\n"
            f"• **Channel Intro:** {ch_txt}\n"
            f"• **Auto Sambut Member Baru:** {auto_txt}\n"
            f"• **Sticky Anti-Tenggelam:** {sticky_txt}\n\n"
            f"**Preview Format:**\n```text\n{build_blank_intro_text(self.guild.name)}\n```"
        )
        if self.last_note:
            desc += f"\n{self.last_note}"
        return make_econ_embed("⚜️ PENGATURAN INTRO MEMBER", desc, color=ECON_COLOR_PRIMARY)

    async def _on_send_panel(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        cfg = get_intro_settings(self.guild.id)
        target_ch = self.guild.get_channel(int(cfg["channel_id"])) if cfg["channel_id"] else None
        if target_ch is None:
            target_ch = interaction.channel
            set_intro_channel(self.guild.id, target_ch.id)
        try:
            await refresh_sticky_intro_panel(self.guild, target_ch, force=True)
            self.last_note = f"📨 Panel intro dikirim ke {target_ch.mention} (channel intro & sticky otomatis aktif)."
        except discord.HTTPException as err:
            self.last_note = f"❌ Gagal mengirim panel: `{err}`"
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_sticky(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        cfg = get_intro_settings(self.guild.id)
        new_val = not cfg.get("sticky_enabled", True)
        set_intro_sticky_enabled(self.guild.id, new_val)
        self.last_note = f"📌 **Sticky Anti-Tenggelam** diubah menjadi **{'ON' if new_val else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_toggle_auto(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or interaction.user.id == int(OWNER_USER_ID)):
            return await interaction.response.send_message("🔒 Khusus Administrator atau Developer.", ephemeral=True)
        cfg = get_intro_settings(self.guild.id)
        new_val = not cfg["auto_on_join"]
        set_intro_auto_on_join(self.guild.id, new_val)
        self.last_note = f"👋 **Auto Sambut Intro** diubah menjadi **{'ON' if new_val else 'OFF'}**."
        self._refresh_components()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def _on_fill(self, interaction: discord.Interaction):
        await interaction.response.send_modal(IntroMemberModal())


@bot.group(name="intro", aliases=["intromember"], invoke_without_command=True)
async def intro_cmd(ctx):
    """Panel & Form Intro Member server."""
    if ctx.guild is None:
        return await ctx.send("Perintah ini hanya dapat digunakan di dalam server.")
    if ctx.author.guild_permissions.administrator or ctx.author.id == int(OWNER_USER_ID):
        view = IntroSetupView(ctx.guild)
        return await ctx.send(embed=view.build_embed(), view=view)
    await ctx.send(embed=build_intro_panel_embed(ctx.guild), view=build_intro_panel_view())


@intro_cmd.command(name="set")
@is_admin_or_owner()
async def intro_set(ctx, channel: discord.TextChannel = None):
    """Atur channel tujuan intro member."""
    target = channel or ctx.channel
    set_intro_channel(ctx.guild.id, target.id)
    await ctx.send(embed=make_econ_embed("✅ CHANNEL INTRO DIATUR", f"Semua hasil intro member akan dikirim ke {target.mention}.", color=ECON_COLOR_ACCENT))


@intro_cmd.command(name="send", aliases=["panel"])
@is_admin_or_owner()
async def intro_send_panel(ctx, channel: discord.TextChannel = None):
    """Kirim panel Intro Member ke channel."""
    cfg = get_intro_settings(ctx.guild.id)
    target = channel or (ctx.guild.get_channel(int(cfg["channel_id"])) if cfg["channel_id"] else None) or ctx.channel
    if not cfg.get("channel_id") or channel is not None:
        set_intro_channel(ctx.guild.id, target.id)
    await refresh_sticky_intro_panel(ctx.guild, target, force=True)
    if target.id != ctx.channel.id:
        await ctx.send(embed=make_econ_embed("✅ PANEL INTRO TERKIRIM", f"Panel intro dikirim ke {target.mention}.", color=ECON_COLOR_ACCENT))


@intro_cmd.command(name="auto")
@is_admin_or_owner()
async def intro_auto(ctx, mode: str = "status"):
    """Aktifkan / nonaktifkan kirim format intro otomatis saat member baru join."""
    m = mode.casefold()
    if m == "on":
        set_intro_auto_on_join(ctx.guild.id, True)
        return await ctx.send(embed=make_econ_embed("👋 AUTO INTRO: ON", "Member baru akan otomatis disambut dengan format intro di channel intro.", color=ECON_COLOR_ACCENT))
    if m == "off":
        set_intro_auto_on_join(ctx.guild.id, False)
        return await ctx.send(embed=make_econ_embed("👋 AUTO INTRO: OFF", "Sambutan intro otomatis saat join dinonaktifkan.", color=ECON_COLOR_DARK))
    cfg = get_intro_settings(ctx.guild.id)
    await ctx.send(embed=make_econ_embed("👋 STATUS AUTO INTRO", f"Saat ini: **{'ON' if cfg['auto_on_join'] else 'OFF'}** (`!intro auto on` / `off`).", color=ECON_COLOR_PRIMARY))


@intro_cmd.command(name="sticky")
@is_admin_or_owner()
async def intro_sticky(ctx, mode: str = "status"):
    """Aktifkan / nonaktifkan panel intro sticky agar tidak tenggelam oleh chat."""
    m = mode.casefold()
    if m == "on":
        set_intro_sticky_enabled(ctx.guild.id, True)
        return await ctx.send(embed=make_econ_embed("📌 STICKY INTRO: ON", "Panel intro akan otomatis selalu berada di chat paling bawah.", color=ECON_COLOR_ACCENT))
    if m == "off":
        set_intro_sticky_enabled(ctx.guild.id, False)
        return await ctx.send(embed=make_econ_embed("📌 STICKY INTRO: OFF", "Mode sticky panel intro dinonaktifkan.", color=ECON_COLOR_DARK))
    cfg = get_intro_settings(ctx.guild.id)
    await ctx.send(embed=make_econ_embed("📌 STATUS STICKY INTRO", f"Saat ini: **{'ON' if cfg.get('sticky_enabled', True) else 'OFF'}** (`!intro sticky on` / `off`).", color=ECON_COLOR_PRIMARY))


@intro_cmd.command(name="lihat", aliases=["view", "cek"])
async def intro_view(ctx, member: discord.Member = None):
    """Lihat kartu intro member yang sudah tersimpan."""
    if ctx.guild is None:
        return
    target = member or ctx.author
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM member_intros WHERE guild_id = ? AND user_id = ?",
            (str(ctx.guild.id), str(target.id))
        ).fetchone()
    if not row:
        return await ctx.send(embed=make_econ_embed("ℹ️ BELUM ADA INTRO", f"**{target.display_name}** belum mengisi intro. Gunakan `!intro` untuk mengisi.", ECON_COLOR_DARK))
    body = build_filled_intro_text(
        ctx.guild.name,
        row["nama"],
        row["usn_roblox"],
        row["umur"],
        row["asal"],
        row["jenis_kelamin"],
        row["tujuan"],
    )
    embed = make_econ_embed(f"⚜️ INTRO MEMBER • {target.display_name}", f"{target.mention}\n\n{body}", color=ECON_COLOR_ACCENT)
    embed.set_thumbnail(url=target.display_avatar.url)
    await ctx.send(embed=embed)


# =========================================
# TIKTOK-STYLE PAIR STREAK SYSTEM (!streak)
# =========================================

STREAK_WIB_TZ = timezone(timedelta(hours=7))
STREAK_RESTORE_COST = 500
STREAK_MILESTONES = {
    3: ("🟡 UNCOMMON • Api Kuning Pertama!", 200),
    10: ("🟠 RARE • Konsisten Tiap Hari!", 500),
    30: ("🔴 EPIC • Sebulan Nonstop!", 2000),
    100: ("🩷 LEGENDARY • Grace Period Restore!", 10000),
    200: ("🟣 MYTHIC • Tier Elit Server!", 25000),
    365: ("🔵 IMMORTAL [MAX] • 1 Tahun Nonstop!", 50000),
}
STREAK_RELATION_OPTIONS = [
    ("Teman", "🤝", "Teman ngobrol santai"),
    ("Sahabat", "💛", "Sahabat sejati anti putus"),
    ("Pacar", "💕", "Pasangan spesial"),
    ("Musuh", "⚔️", "Rival abadi tapi tetep streak"),
    ("HTS", "💔", "Hubungan Tanpa Status"),
    ("Teman Kandung", "🫂", "Udah kayak saudara sendiri"),
    ("Mantan", "🥀", "Mantan tapi masih jaga api"),
    ("Mantan Kandung", "🪦", "Mantan paling legendaris"),
    ("Family", "🏡", "Keluarga sehidup semati"),
]
_streak_daily_cache: dict[tuple[int, int, str], str] = {}


def _streak_today_wib() -> str:
    return datetime.now(STREAK_WIB_TZ).strftime("%Y-%m-%d")


def _streak_yesterday_wib(days_ago: int = 1) -> str:
    return (datetime.now(STREAK_WIB_TZ) - timedelta(days=days_ago)).strftime("%Y-%m-%d")


def _streak_tier_info(count: int, is_frozen: bool = False) -> tuple[str, str, discord.Color]:
    """Kembalikan (emotikon_api_animasi, nama_tier, warna_embed) sesuai tier evolusi atau status beku."""
    from streak_emojis import get_streak_emoji
    if count >= 365:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_immortal", "🔵🔥"), "IMMORTAL [MAX]", discord.Color.from_rgb(35, 145, 255)
    elif count >= 200:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_mythic", "🟣🔥"), "MYTHIC", discord.Color.from_rgb(168, 70, 245)
    elif count >= 100:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_legendary", "🩷🔥"), "LEGENDARY", discord.Color.from_rgb(245, 65, 165)
    elif count >= 30:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_epic", "🔴🔥"), "EPIC", discord.Color.from_rgb(235, 65, 65)
    elif count >= 10:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_rare", "🟠🔥"), "RARE", discord.Color.from_rgb(255, 138, 35)
    elif count >= 3:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_uncommon", "🟡🔥"), "UNCOMMON", discord.Color.from_rgb(250, 205, 45)
    elif count >= 1:
        base_emoji, base_name, base_col = get_streak_emoji("aether_fire_starter", "🔥"), "STARTER", discord.Color.from_rgb(255, 165, 70)
    else:
        return "🕯️", "PADAM", ECON_COLOR_DARK

    if is_frozen:
        return get_streak_emoji("aether_fire_frozen", "🧊🔥"), f"BEKU • {base_name}", discord.Color.from_rgb(95, 215, 255)
    return base_emoji, base_name, base_col


def _streak_tier_badge(count: int) -> str:
    return _streak_tier_info(count)[0]


def _canonical_pair(u_a: int, u_b: int) -> tuple[str, str]:
    return (str(min(u_a, u_b)), str(max(u_a, u_b)))


def _get_pair_streak(guild_id: int, u_a: int, u_b: int):
    u1, u2 = _canonical_pair(u_a, u_b)
    with get_db() as db:
        return db.execute(
            "SELECT * FROM pair_streaks WHERE guild_id = ? AND user1_id = ? AND user2_id = ?",
            (str(guild_id), u1, u2),
        ).fetchone()


class StreakRelationSelect(discord.ui.Select):
    def __init__(self, guild_id: int, u1_id: int, u2_id: int, current_label: str | None = None):
        self.guild_id = guild_id
        self.u1_id = min(u1_id, u2_id)
        self.u2_id = max(u1_id, u2_id)
        options = [
            discord.SelectOption(
                label=label,
                value=label,
                emoji=emoji,
                description=desc,
                default=(current_label == label),
            )
            for label, emoji, desc in STREAK_RELATION_OPTIONS
        ]
        super().__init__(
            placeholder="Pilih status hubungan streak kalian...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id not in (self.u1_id, self.u2_id):
            return await interaction.response.send_message(
                "🔒 Hanya pasangan streak ini yang bisa memilih status hubungan.",
                ephemeral=True,
            )
        chosen = self.values[0]
        chosen_emoji = next((e for l, e, _ in STREAK_RELATION_OPTIONS if l == chosen), "✨")
        with get_db_immediate() as db:
            db.execute(
                """UPDATE pair_streaks SET relation_label = ?, updated_at = ?
                WHERE guild_id = ? AND user1_id = ? AND user2_id = ?""",
                (chosen, now_utc().isoformat(), str(self.guild_id), str(self.u1_id), str(self.u2_id)),
            )
        emb = make_econ_embed(
            f"{chosen_emoji} STATUS HUBUNGAN STREAK DIPERBARUI",
            f"<@{self.u1_id}> × <@{self.u2_id}> resmi menetapkan status hubungan: **{chosen_emoji} {chosen}**!",
            color=ECON_COLOR_ACCENT,
        )
        await interaction.response.send_message(embed=emb)


class StreakRelationView(discord.ui.View):
    def __init__(self, guild_id: int, u1_id: int, u2_id: int, current_label: str | None = None):
        super().__init__(timeout=300)
        self.add_item(StreakRelationSelect(guild_id, u1_id, u2_id, current_label))


def _format_streak_date_id(iso_str: str | None) -> str:
    if not iso_str:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_wib = dt.astimezone(STREAK_WIB_TZ)
        months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
        return f"{dt_wib.day} {months[dt_wib.month - 1]} {dt_wib.year}"
    except Exception:
        return "-"


async def record_pair_streak_activity(
    guild: discord.Guild,
    user_id: int,
    channel: discord.TextChannel | None = None,
):
    """Catat keaktifan chat harian & jumlah interaksi pasangan streak aktif di server."""
    today = _streak_today_wib()
    cache_key = (guild.id, user_id, today)
    uid_str = str(user_id)
    gid_str = str(guild.id)

    _cached_state = _streak_daily_cache.get(cache_key)
    if _cached_state == "none":
        return
    if _cached_state == "active":
        try:
            with get_db_immediate() as db:
                db.execute(
                    """UPDATE pair_streaks SET interaction_count = COALESCE(interaction_count, 0) + 1
                    WHERE guild_id = ? AND status = 'active' AND (user1_id = ? OR user2_id = ?)""",
                    (gid_str, uid_str, uid_str),
                )
        except sqlite3.OperationalError:
            pass
        return
    yesterday = _streak_yesterday_wib(1)
    day_before = _streak_yesterday_wib(2)
    completed_events: list[tuple[int, int, int, bool]] = []

    with get_db_immediate() as db:
        rows = db.execute(
            """SELECT * FROM pair_streaks
            WHERE guild_id = ? AND status = 'active' AND (user1_id = ? OR user2_id = ?)""",
            (gid_str, uid_str, uid_str),
        ).fetchall()

        if not rows:
            _streak_daily_cache[cache_key] = "none"
            return

        all_done_today = True
        for row in rows:
            is_u1 = (row["user1_id"] == uid_str)
            u1_date = today if is_u1 else row["user1_last_date"]
            u2_date = row["user2_last_date"] if is_u1 else today

            prev_self_date = row["user1_last_date"] if is_u1 else row["user2_last_date"]
            if prev_self_date == today and row["last_completed_date"] == today:
                continue

            streak_count = int(row["streak_count"] or 0)
            best_streak = int(row["best_streak"] or 0)
            last_comp = row["last_completed_date"]
            freezes = int(row["freeze_count"] or 0)
            used_freeze = False

            if u1_date == today and u2_date == today and last_comp != today:
                if last_comp == yesterday:
                    streak_count += 1
                elif last_comp == day_before and (freezes > 0 or streak_count >= 100) and streak_count > 0:
                    if streak_count < 100:
                        freezes -= 1
                    streak_count += 1
                    used_freeze = True
                elif last_comp is None and streak_count == 0:
                    streak_count = 1
                else:
                    streak_count = 1
                last_comp = today
                best_streak = max(best_streak, streak_count)
                completed_events.append((int(row["user1_id"]), int(row["user2_id"]), streak_count, used_freeze))
            elif last_comp != today:
                all_done_today = False

            db.execute(
                """UPDATE pair_streaks SET
                user1_last_date = ?, user2_last_date = ?,
                last_completed_date = ?, streak_count = ?, best_streak = ?,
                freeze_count = ?, interaction_count = COALESCE(interaction_count, 0) + 1,
                created_at = COALESCE(created_at, ?), updated_at = ?
                WHERE guild_id = ? AND user1_id = ? AND user2_id = ?""",
                (
                    u1_date, u2_date, last_comp, streak_count, best_streak,
                    freezes, now_utc().isoformat(), now_utc().isoformat(),
                    gid_str, row["user1_id"], row["user2_id"],
                ),
            )

        if all_done_today:
            _streak_daily_cache[cache_key] = "active"

    if channel is not None and completed_events:
        for u1_id, u2_id, new_cnt, used_frz in completed_events:
            badge, tier_name, tier_color = _streak_tier_info(new_cnt)
            milestone_info = STREAK_MILESTONES.get(new_cnt)
            try:
                if milestone_info:
                    m_title, m_bonus = milestone_info
                    credit_balance(u1_id, m_bonus, f"Streak Milestone {new_cnt} Hari", guild.id)
                    credit_balance(u2_id, m_bonus, f"Streak Milestone {new_cnt} Hari", guild.id)
                    extra_rel = (
                        "\n\n✨ **Fitur Hari ke-3 Terbuka!** Pilih status hubungan kalian di dropdown bawah "
                        "(Teman, Sahabat, Pacar, Musuh, HTS, Teman Kandung, Mantan, Mantan Kandung, Family)."
                        if new_cnt == 3 else ""
                    )
                    emb = make_econ_embed(
                        f"✨ EVOLUSI API • {tier_name} ({new_cnt} HARI)",
                        (
                            f"<@{u1_id}> × <@{u2_id}> mencapai **{m_title}**\n"
                            f"Api kalian berevolusi menjadi {badge} **{tier_name}**!\n"
                            f"🎁 Bonus masing-masing: **+{format_cash(m_bonus)}**"
                            + extra_rel
                        ),
                        color=tier_color,
                    )
                    from streak_emojis import build_streak_card_file
                    m1 = guild.get_member(u1_id)
                    m2 = guild.get_member(u2_id)
                    row_now = _get_pair_streak(guild.id, u1_id, u2_id)
                    rel_now = row_now["relation_label"] if row_now and "relation_label" in row_now.keys() else None
                    card_file = await build_streak_card_file(m1, m2, new_cnt, tier_name, rel_now) if (m1 and m2) else None
                    send_kwargs = {"embed": emb}
                    if card_file:
                        emb.set_image(url="attachment://streak_card.gif")
                        send_kwargs["file"] = card_file
                    if new_cnt == 3:
                        send_kwargs["view"] = StreakRelationView(guild.id, u1_id, u2_id, rel_now)
                    await channel.send(**send_kwargs)
                elif used_frz:
                    await channel.send(
                        f"🧊 **Streak Freeze** menyelamatkan api <@{u1_id}> × <@{u2_id}>! Sekarang **{badge} {new_cnt} hari ({tier_name})**.",
                        delete_after=15,
                    )
                elif new_cnt == 1:
                    await channel.send(
                        f"🔥 **Streak Menyala!** <@{u1_id}> × <@{u2_id}> resmi memulai hari ke-**1**!",
                        delete_after=15,
                    )
            except discord.HTTPException:
                pass


class StreakInviteView(discord.ui.View):
    """View undangan streak dengan batas waktu ACC 1 jam (3600 detik) & persisten walau bot restart."""
    def __init__(self, guild_id: int, sender_id: int, target_id: int):
        super().__init__(timeout=3600)
        self.add_item(
            discord.ui.Button(
                label="🔥 Terima Streak",
                style=discord.ButtonStyle.success,
                custom_id=f"streak_acc:{guild_id}:{sender_id}:{target_id}",
            )
        )
        self.add_item(
            discord.ui.Button(
                label="❌ Tolak",
                style=discord.ButtonStyle.danger,
                custom_id=f"streak_dec:{guild_id}:{sender_id}:{target_id}",
            )
        )


@bot.listen("on_interaction")
async def _streak_invite_persistent_listener(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return
    cid = (interaction.data or {}).get("custom_id", "")
    if not (cid.startswith("streak_acc:") or cid.startswith("streak_dec:")):
        return
    parts = cid.split(":")
    if len(parts) != 4:
        return
    action, g_str, s_str, t_str = parts
    try:
        guild_id, sender_id, target_id = int(g_str), int(s_str), int(t_str)
    except ValueError:
        return

    if interaction.user.id != target_id:
        return await interaction.response.send_message(
            f"🔒 Undangan streak ini khusus untuk <@{target_id}>.",
            ephemeral=True,
        )

    if interaction.message and (now_utc() - interaction.message.created_at).total_seconds() > 3600:
        return await interaction.response.edit_message(
            embed=make_econ_embed(
                "⌛ UNDANGAN STREAK KEDALUWARSA",
                f"Batas waktu ACC **1 jam** telah habis. Kirim ulang undangan dengan `!streak <@{target_id}>`.",
                ECON_COLOR_DARK,
            ),
            view=None,
        )

    if action == "streak_dec":
        return await interaction.response.edit_message(
            embed=make_econ_embed(
                "❌ UNDANGAN STREAK DITOLAK",
                f"<@{target_id}> menolak ajakan streak dari <@{sender_id}>.",
                ECON_COLOR_DARK,
            ),
            view=None,
        )

    today = _streak_today_wib()
    u1, u2 = _canonical_pair(sender_id, target_id)
    now_iso = now_utc().isoformat()
    with get_db_immediate() as db:
        db.execute(
            """INSERT INTO pair_streaks
            (guild_id, user1_id, user2_id, streak_count, best_streak, user1_last_date, user2_last_date, last_completed_date, freeze_count, interaction_count, created_at, status, updated_at)
            VALUES (?, ?, ?, 1, 1, ?, ?, ?, 1, 1, ?, 'active', ?)
            ON CONFLICT(guild_id, user1_id, user2_id) DO UPDATE SET
            streak_count = CASE WHEN pair_streaks.status = 'active' AND pair_streaks.streak_count > 0 THEN pair_streaks.streak_count ELSE 1 END,
            best_streak = MAX(pair_streaks.best_streak, 1),
            user1_last_date = excluded.user1_last_date,
            user2_last_date = excluded.user2_last_date,
            last_completed_date = excluded.last_completed_date,
            status = 'active',
            updated_at = excluded.updated_at""",
            (str(guild_id), u1, u2, today, today, today, now_iso, now_iso),
        )
    _streak_daily_cache.pop((guild_id, sender_id, today), None)
    _streak_daily_cache.pop((guild_id, target_id, today), None)

    emb = make_econ_embed(
        "🔥 STREAK DIMULAI!",
        (
            f"<@{sender_id}> × <@{target_id}> resmi menyalakan **Streak Harian**!\n"
            f"• Status Hari Ini: **🔥 Hari ke-1 (STARTER)**\n"
            f"• Capai **Hari ke-3 (🟡🔥 UNCOMMON)** untuk membuka pilihan status hubungan (Teman, Sahabat, Pacar, Musuh, HTS, dll.)!"
        ),
        color=ECON_COLOR_ACCENT,
    )
    await interaction.response.defer()
    from streak_emojis import build_streak_card_file
    u_sender = interaction.guild.get_member(sender_id) if interaction.guild else None
    if u_sender is not None:
        lvl1 = calculate_level(get_voice_total(sender_id, guild_id))
        lvl2 = calculate_level(get_voice_total(target_id, guild_id))
        cash1 = get_econ_account(sender_id)["total"]
        cash2 = get_econ_account(target_id)["total"]
        created_str = _format_streak_date_id(now_iso)
        card_file = await build_streak_card_file(
            u_sender,
            interaction.user,
            1,
            "STARTER",
            None,
            created_str=created_str,
            interactions=1,
            lv1=lvl1,
            lv2=lvl2,
            cash1=cash1,
            cash2=cash2,
        )
        if card_file:
            emb.set_image(url="attachment://streak_card.gif")
            await interaction.edit_original_response(embed=emb, attachments=[card_file], view=None)
            return
    await interaction.edit_original_response(embed=emb, view=None)


@bot.group(name="streak", aliases=["api", "streaks"], invoke_without_command=True)
async def streak_cmd(ctx, partner: discord.Member = None):
    """Lihat status streak ala TikTok atau ajak teman/pasangan mulai streak harian."""
    if partner is not None and is_dev_private(ctx.author, partner):
        return await send_dev_private_notice(ctx)
    if ctx.guild is None:
        return await ctx.send("Perintah `!streak` hanya dapat digunakan di dalam server.")
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)

    if partner is None:
        return await ctx.invoke(streak_list)

    if partner.bot:
        return await send_econ_error(ctx, "Tidak bisa memulai streak dengan bot.")
    if partner.id == ctx.author.id:
        return await send_econ_error(ctx, "Mention teman atau pasanganmu untuk memulai streak (contoh: `!streak @teman`).")

    existing = _get_pair_streak(ctx.guild.id, ctx.author.id, partner.id)
    today = _streak_today_wib()
    yesterday = _streak_yesterday_wib(1)

    if existing and existing["status"] == "active":
        cnt = int(existing["streak_count"] or 0)
        best = int(existing["best_streak"] or 0)
        last_comp = existing["last_completed_date"]
        rel_label = existing["relation_label"] if "relation_label" in existing.keys() else None
        u1_id = int(existing["user1_id"])
        author_done = (existing["user1_last_date"] == today) if ctx.author.id == u1_id else (existing["user2_last_date"] == today)
        partner_done = (existing["user2_last_date"] == today) if ctx.author.id == u1_id else (existing["user1_last_date"] == today)

        is_frozen = (cnt > 0 and last_comp != today)
        if last_comp == today:
            day_status = "🟢 **Api hari ini sudah menyala!**"
        elif last_comp == yesterday or cnt == 0:
            waiting = []
            if not author_done:
                waiting.append(ctx.author.mention)
            if not partner_done:
                waiting.append(partner.mention)
            wait_str = ", ".join(waiting) if waiting else "Keduanya"
            day_status = f"❄️ **Streak Beku (Ganti Hari)!** Menunggu chat hari ini dari: {wait_str}"
        else:
            day_status = f"🧊 **Api Membeku / Padam!** Gunakan `!streak restore {partner.mention}` untuk mencairkan."

        badge, tier_name, tier_color = _streak_tier_info(cnt, is_frozen=is_frozen)
        rel_emoji = next((e for l, e, _ in STREAK_RELATION_OPTIONS if l == rel_label), "✨") if rel_label else ""
        rel_txt = f"{rel_emoji} **{rel_label}**" if rel_label else ("*Pilih di dropdown bawah!*" if cnt >= 3 else "*Terbuka di Hari ke-3*")
        keys = existing.keys()
        inter_cnt = int(existing["interaction_count"] or 0) if "interaction_count" in keys else 0
        created_raw = (existing["created_at"] if "created_at" in keys else None) or existing["updated_at"]
        created_str = _format_streak_date_id(created_raw)
        lv1 = calculate_level(get_voice_total(ctx.author.id, ctx.guild.id))
        lv2 = calculate_level(get_voice_total(partner.id, ctx.guild.id))
        cash1 = get_econ_account(ctx.author.id)["total"]
        cash2 = get_econ_account(partner.id)["total"]

        emb = make_econ_embed(
            f"🔥 DETAIL STREAK • {ctx.author.display_name} × {partner.display_name}",
            (
                f"• **Tier Api:** {badge} **`{tier_name}`**\n"
                f"• **Streak Aktif:** {badge} **`{cnt} hari`** *(Rekor: {best} hari)*\n"
                f"• **Status Hubungan:** {rel_txt}\n"
                f"• **Dibuat:** `{created_str}` • **Interaksi:** `{inter_cnt:,} Chat`\n"
                f"• **Level:** `Lv.{lv1}` × `Lv.{lv2}` • **AETH:** `{format_cash(cash1)}` × `{format_cash(cash2)}`\n"
                f"• **Streak Freeze:** `{existing['freeze_count']}x` 🧊 • **Hari Ini:** {day_status}"
            ),
            color=tier_color,
        )
        from streak_emojis import build_streak_card_file
        card_file = await build_streak_card_file(
            ctx.author, partner, cnt, tier_name, rel_label,
            created_str=created_str, interactions=inter_cnt,
            lv1=lv1, lv2=lv2, cash1=cash1, cash2=cash2,
            is_frozen=is_frozen,
        )
        view = StreakRelationView(ctx.guild.id, ctx.author.id, partner.id, rel_label) if cnt >= 3 else None
        if card_file:
            emb.set_image(url="attachment://streak_card.gif")
            sent = await ctx.send(embed=emb, file=card_file, view=view)
        else:
            sent = await ctx.send(embed=emb, view=view)
        if last_comp != today:
            try:
                await sent.add_reaction("🔥")
                with get_db_immediate() as db:
                    db.execute(
                        """CREATE TABLE IF NOT EXISTS streak_fire_messages (
                            message_id TEXT PRIMARY KEY,
                            guild_id TEXT NOT NULL,
                            user1_id TEXT NOT NULL,
                            user2_id TEXT NOT NULL
                        )"""
                    )
                    db.execute(
                        "INSERT OR REPLACE INTO streak_fire_messages (message_id, guild_id, user1_id, user2_id) VALUES (?, ?, ?, ?)",
                        (str(sent.id), str(ctx.guild.id), str(ctx.author.id), str(partner.id)),
                    )
            except (discord.HTTPException, sqlite3.OperationalError):
                pass
        return sent

    view = StreakInviteView(ctx.guild.id, ctx.author.id, partner.id)
    emb = make_econ_embed(
        "🔥 AJAKAN STREAK BARU!",
        (
            f"{ctx.author.mention} mengajak {partner.mention} menyalakan **Streak Harian**!\n\n"
            "• **6 Tier Evolusi Api:** 🟡 Uncommon (3) → 🟠 Rare (10) → 🔴 Epic (30) → 🩷 Legendary (100) → 🟣 Mythic (200) → 🔵 Immortal (365+).\n"
            "• **Hari ke-3:** Terbuka pilihan status hubungan (Teman, Sahabat, Pacar, Musuh, HTS, Teman Kandung, Mantan, Mantan Kandung, Family).\n\n"
            f"{partner.mention}, klik tombol di bawah untuk menerima:"
        ),
        color=ECON_COLOR_ACCENT,
    )
    await ctx.send(content=partner.mention, embed=emb, view=view)





@bot.listen("on_raw_reaction_add")
async def _on_streak_fire_reaction(payload: discord.RawReactionActionEvent):
    if payload.guild_id is None or (bot.user is not None and payload.user_id == bot.user.id):
        return
    if str(payload.emoji) != "🔥":
        return
    try:
        with get_db() as db:
            row = db.execute(
                "SELECT guild_id, user1_id, user2_id FROM streak_fire_messages WHERE message_id = ?",
                (str(payload.message_id),),
            ).fetchone()
    except sqlite3.OperationalError:
        return
    if not row:
        return
    if payload.user_id not in (int(row["user1_id"]), int(row["user2_id"])):
        return
    guild = bot.get_guild(int(payload.guild_id))
    if guild is None:
        return
    member = payload.member or guild.get_member(payload.user_id)
    if member is not None and member.bot:
        return
    ch = guild.get_channel(int(payload.channel_id))
    text_ch = ch if isinstance(ch, discord.TextChannel) else None
    await record_pair_streak_activity(guild, payload.user_id, text_ch)


@streak_cmd.command(name="profil", aliases=["profile", "card", "kartu"])
async def streak_profil(ctx, partner: discord.Member):
    """Lihat kartu profil streak animasi berdua dengan teman/pasangan."""
    if is_dev_private(ctx.author, partner):
        return await send_dev_private_notice(ctx)
    await ctx.invoke(streak_cmd, partner=partner)

@streak_cmd.command(name="list", aliases=["cek", "status"])
async def streak_list(ctx):
    """Lihat semua daftar streak kamu di server ini."""
    if ctx.guild is None:
        return
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)
    uid_str = str(ctx.author.id)
    today = _streak_today_wib()
    yesterday = _streak_yesterday_wib(1)

    with get_db() as db:
        rows = db.execute(
            """SELECT * FROM pair_streaks
            WHERE guild_id = ? AND status = 'active' AND (user1_id = ? OR user2_id = ?)
            ORDER BY streak_count DESC, best_streak DESC""",
            (str(ctx.guild.id), uid_str, uid_str),
        ).fetchall()

    if not rows:
        return await ctx.send(embed=make_econ_embed(
            "🔥 STREAK KAMU",
            "Kamu belum punya streak aktif di server ini.\nAjak temanmu dengan mengetik **`!streak @teman`**!",
            color=ECON_COLOR_DARK,
        ))

    lines = []
    for r in rows[:15]:
        is_u1 = (r["user1_id"] == uid_str)
        partner_id = int(r["user2_id"] if is_u1 else r["user1_id"])
        cnt = int(r["streak_count"] or 0)
        last_comp = r["last_completed_date"]
        is_frozen = (cnt > 0 and last_comp != today)
        badge, tier_name, _ = _streak_tier_info(cnt, is_frozen=is_frozen)
        rel = r["relation_label"] if "relation_label" in r.keys() else None
        rel_tag = f" `[{rel}]`" if rel else ""
        self_done = (r["user1_last_date"] == today) if is_u1 else (r["user2_last_date"] == today)
        partner_done = (r["user2_last_date"] == today) if is_u1 else (r["user1_last_date"] == today)

        if last_comp == today:
            st = "✅ Menyala"
        elif last_comp == yesterday or cnt == 0:
            if not self_done and not partner_done:
                st = "❄️ Beku • Keduanya belum chat"
            elif not self_done:
                st = "❄️ Beku • Kamu belum chat"
            else:
                st = "❄️ Beku • Menunggu partner"
        else:
            st = "🧊 Beku/Padam (`!streak restore`)"

        partner_name = _resolve_lb_user_name(ctx.guild, int(partner_id))
        lines.append(f"{badge} **`{cnt} hari`** *({tier_name})* • **{partner_name}**{rel_tag} — {st}")

    from streak_emojis import build_streak_podium_file
    emb = make_econ_embed(
        f"🔥 DAFTAR STREAK • {ctx.author.display_name}",
        "\n".join(lines[:10]) + "\n\nKetik `!streak @teman` untuk kartu profil berdua atau `!streak top` untuk podium server.",
        color=ECON_COLOR_PRIMARY,
    )
    top_val = int(rows[0]["streak_count"] or 0) if rows else 0
    board_file = await build_streak_podium_file(
        ctx.guild,
        rows[:10],
        f"{ctx.author.display_name[:16]} Streak",
        f"STREAK PRIBADI • {ctx.guild.name[:22]}",
        filename="streak_list.gif",
        accent_rgb=(145, 85, 245),
        self_user_id=ctx.author.id,
        highest_count=top_val,
        your_rank_text=str(len(rows)),
        your_rank_label="PARTNERS",
    )
    if board_file:
        emb.set_image(url="attachment://streak_list.gif")
        return await ctx.send(embed=emb, file=board_file)
    await ctx.send(embed=emb)


@streak_cmd.command(name="top", aliases=["lb", "leaderboard"])
async def streak_top(ctx):
    """Lihat podium Juara 1–3 & daftar peringkat 4–10 pasangan streak tertinggi di server."""
    if ctx.guild is None:
        return
    from streak_emojis import sync_streak_application_emojis, build_universal_podium_file
    await sync_streak_application_emojis(bot)
    with get_db() as db:
        raw_rows = db.execute(
            """SELECT * FROM pair_streaks
            WHERE guild_id = ? AND status = 'active' AND streak_count > 0
            ORDER BY streak_count DESC, best_streak DESC LIMIT 25""",
            (str(ctx.guild.id),),
        ).fetchall()
    rows = [r for r in raw_rows if str(OWNER_USER_ID) not in (str(r["user1_id"]), str(r["user2_id"]))][:10]

    if not rows:
        return await ctx.send(embed=make_econ_embed("🏆 TOP STREAK SERVER", "Belum ada streak aktif di server ini.", ECON_COLOR_DARK))

    lines = []
    podium_items = []
    today = _streak_today_wib()
    for idx, r in enumerate(rows, start=1):
        cnt = int(r["streak_count"] or 0)
        is_frozen = (cnt > 0 and r["last_completed_date"] != today)
        badge, tier_name, _ = _streak_tier_info(cnt, is_frozen=is_frozen)
        rel = r["relation_label"] if "relation_label" in r.keys() else None
        rel_tag = f" `[{rel}]`" if rel else ""
        u1, u2 = int(r["user1_id"]), int(r["user2_id"])
        full_n1 = _resolve_lb_user_name(ctx.guild, u1)
        full_n2 = _resolve_lb_user_name(ctx.guild, u2)
        lines.append(f"**#{idx}** {badge} **`{cnt} hari`** *({tier_name})* — **{full_n1}** × **{full_n2}**{rel_tag}")
        n1 = full_n1[:12]
        n2 = full_n2[:12]
        frz = int(r["freeze_count"] or 0) if "freeze_count" in r.keys() else 0
        podium_items.append({
            "u1_id": u1,
            "u2_id": u2,
            "label": f"{n1} × {n2}",
            "val_text": f"{cnt} HARI",
            "meta": f"FREEZE: {frz}",
            "color": (251, 146, 60),
        })

    emb = make_econ_embed(f"🏆 PODIUM TOP STREAK • {ctx.guild.name}", "\n".join(lines), color=ECON_COLOR_ACCENT)
    top_val = int(rows[0]["streak_count"] or 0) if rows else 0
    uid_str = str(ctx.author.id)
    your_rk = next((f"#{i}" for i, r in enumerate(rows, 1) if r["user1_id"] == uid_str or r["user2_id"] == uid_str), "—")
    board_file = await build_universal_podium_file(
        ctx.guild,
        bot,
        "Top Streak",
        f"LEADERBOARD • {ctx.guild.name[:24]}",
        "streak",
        podium_items,
        filename="streak_top.gif",
        accent_rgb=(251, 146, 60),
        highest_text=f"{top_val}H",
        highest_label="TOP STREAK",
        your_rank_text=your_rk,
        your_rank_label="YOUR STREAK",
    )
    if board_file:
        emb.set_image(url="attachment://streak_top.gif")
        return await ctx.send(embed=emb, file=board_file)
    await ctx.send(embed=emb)


@streak_cmd.command(name="restore", aliases=["pulihkan", "buyfreeze"])
async def streak_restore(ctx, partner: discord.Member):
    """Pulihkan streak yang baru padam (gratis pakai Freeze atau bayar 500 AETH Cash)."""
    if ctx.guild is None:
        return
    row = _get_pair_streak(ctx.guild.id, ctx.author.id, partner.id)
    if not row or row["status"] != "active":
        return await send_econ_error(ctx, f"Tidak ada streak aktif dengan {partner.mention}.")

    today = _streak_today_wib()
    yesterday = _streak_yesterday_wib(1)
    if row["last_completed_date"] in (today, yesterday):
        return await send_econ_error(ctx, "Streak kalian belum padam! Cukup chat hari ini agar terus berlanjut.")

    best = int(row["best_streak"] or 0)
    restored_val = max(int(row["streak_count"] or 0), best, 1)
    u1, u2 = _canonical_pair(ctx.author.id, partner.id)

    if int(row["freeze_count"] or 0) > 0:
        with get_db_immediate() as db:
            db.execute(
                """UPDATE pair_streaks SET
                freeze_count = freeze_count - 1,
                streak_count = ?, last_completed_date = ?,
                user1_last_date = ?, user2_last_date = ?, updated_at = ?
                WHERE guild_id = ? AND user1_id = ? AND user2_id = ?""",
                (restored_val, today, today, today, now_utc().isoformat(), str(ctx.guild.id), u1, u2),
            )
        return await ctx.send(embed=make_econ_embed(
            "🧊 STREAK DIPULIHKAN (FREEZE)",
            f"Streak {ctx.author.mention} × {partner.mention} berhasil dipulihkan menjadi **{_streak_tier_badge(restored_val)} {restored_val} hari** memakai 1x Streak Freeze!",
            color=ECON_COLOR_ACCENT,
        ))

    ok, err_msg = debit_balance(ctx.author.id, STREAK_RESTORE_COST, "Restore Pair Streak", ctx.guild.id)
    if not ok:
        return await send_econ_error(ctx, f"Saldo tidak cukup untuk restore (`{format_cash(STREAK_RESTORE_COST)}`). {err_msg}")

    with get_db_immediate() as db:
        db.execute(
            """UPDATE pair_streaks SET
            streak_count = ?, last_completed_date = ?,
            user1_last_date = ?, user2_last_date = ?, updated_at = ?
            WHERE guild_id = ? AND user1_id = ? AND user2_id = ?""",
            (restored_val, today, today, today, now_utc().isoformat(), str(ctx.guild.id), u1, u2),
        )
    await ctx.send(embed=make_econ_embed(
        "⚡ STREAK DIPULIHKAN!",
        f"Streak {ctx.author.mention} × {partner.mention} dipulihkan ke **{_streak_tier_badge(restored_val)} {restored_val} hari** (biaya {format_cash(STREAK_RESTORE_COST)}).",
        color=ECON_COLOR_ACCENT,
    ))


@streak_cmd.command(name="putus", aliases=["stop", "hapus"])
async def streak_stop(ctx, partner: discord.Member):
    """Hentikan streak dengan partner tertentu."""
    if ctx.guild is None:
        return
    u1, u2 = _canonical_pair(ctx.author.id, partner.id)
    with get_db_immediate() as db:
        cur = db.execute(
            "DELETE FROM pair_streaks WHERE guild_id = ? AND user1_id = ? AND user2_id = ?",
            (str(ctx.guild.id), u1, u2),
        )
    if cur.rowcount == 0:
        return await send_econ_error(ctx, f"Kamu tidak memiliki streak aktif dengan {partner.mention}.")
    await ctx.send(embed=make_econ_embed("💨 STREAK DIHENTIKAN", f"Streak antara {ctx.author.mention} dan {partner.mention} telah dihentikan.", ECON_COLOR_DARK))


@bot.command(name="syncfire", aliases=["syncapi"], hidden=True)
@is_developer()
async def sync_fire_emojis_cmd(ctx):
    """[Developer] Upload & sinkronkan 7 emotikon api animasi berwarna via Discord Application Emoji API."""
    from streak_emojis import sync_streak_application_emojis
    msg = await ctx.send("🔥 **Mengupload & menyinkronkan 7 emotikon api animasi ke Discord Application Emoji API...**")
    cache = await sync_streak_application_emojis(bot, force=True)
    if not cache:
        return await msg.edit(content="❌ Gagal menyinkronkan Application Emojis. Cek log bot untuk detailnya.")
    preview = (
        f"• Starter (1–2): {cache.get('aether_fire_starter', '🔥')}\n"
        f"• Uncommon (3+): {cache.get('aether_fire_uncommon', '🟡🔥')}\n"
        f"• Rare (10+): {cache.get('aether_fire_rare', '🟠🔥')}\n"
        f"• Epic (30+): {cache.get('aether_fire_epic', '🔴🔥')}\n"
        f"• Legendary (100+): {cache.get('aether_fire_legendary', '🩷🔥')}\n"
        f"• Mythic (200+): {cache.get('aether_fire_mythic', '🟣🔥')}\n"
        f"• Immortal (365+): {cache.get('aether_fire_immortal', '🔵🔥')}"
    )
    emb = make_econ_embed("✅ 7 EMOTIKON API ANIMASI AKTIF!", preview, color=ECON_COLOR_ACCENT)
    await msg.edit(content=None, embed=emb)


@bot.command(name="topstreak")
async def topstreak_shortcut(ctx):
    """Shortcut untuk melihat Podium Top Streak server."""
    await ctx.invoke(streak_top)


# =========================================
# EQUIPPED TITLE SYSTEM (!title)
# =========================================

class TitleEquipSelect(discord.ui.Select):
    def __init__(self, owner_id: int, unlocked: list[str], current_key: str | None):
        self.owner_id = owner_id
        self.unlocked = set(unlocked)
        opts = [
            discord.SelectOption(
                label="Lepas Gelar",
                value="__none__",
                description="Sembunyikan gelar dari !profile & Kartu ATM",
                emoji="✖️",
                default=(current_key is None),
            )
        ]
        for k, meta in ACHIEVEMENT_TITLES.items():
            is_open = k in self.unlocked
            opts.append(
                discord.SelectOption(
                    label=f"{meta['label']}" + ("" if is_open else " (Terkunci)"),
                    value=k,
                    description=meta["req"][:100],
                    emoji=meta["emoji"] if is_open else "🔒",
                    default=(k == current_key),
                )
            )
        super().__init__(placeholder="🏷️ Pilih Gelar untuk Dipasang...", options=opts[:25], min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Gunakan `!title` untuk mengatur gelarmu sendiri.", ephemeral=True)
        chosen = self.values[0]
        if chosen == "__none__":
            set_user_equipped_title(self.owner_id, None)
            embed = _build_title_embed(interaction.user)
            return await interaction.response.edit_message(embed=embed, view=TitleEquipView(self.owner_id))
        if chosen not in self.unlocked:
            meta = ACHIEVEMENT_TITLES.get(chosen, {})
            return await interaction.response.send_message(
                f"🔒 Gelar **{meta.get('label', chosen)}** belum terbuka.\nSyarat: *{meta.get('req', '-')}*",
                ephemeral=True,
            )
        set_user_equipped_title(self.owner_id, chosen)
        embed = _build_title_embed(interaction.user)
        await interaction.response.edit_message(embed=embed, view=TitleEquipView(self.owner_id))


class TitleEquipView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=180)
        unlocked = get_user_unlocked_titles(owner_id)
        eq = get_user_equipped_title(owner_id)
        cur_key = eq["key"] if eq else None
        self.add_item(TitleEquipSelect(owner_id, unlocked, cur_key))


def _build_title_embed(user: discord.abc.User) -> discord.Embed:
    unlocked = set(get_user_unlocked_titles(user.id))
    eq = get_user_equipped_title(user.id)
    lines = []
    for k, meta in ACHIEVEMENT_TITLES.items():
        if k in unlocked:
            tag = " ✅ **(DIPASANG)**" if (eq and eq["key"] == k) else " 🟢 Terbuka"
            lines.append(f"{meta['emoji']} **{meta['label']}**{tag}\n　└ *{meta['req']}*")
        else:
            lines.append(f"🔒 ~~{meta['label']}~~\n　└ *{meta['req']}*")
    cur_txt = f"{eq['emoji']} **{eq['label']}**" if eq else "*Belum ada gelar terpasang*"
    embed = make_econ_embed(
        "🏷️ KOLEKSI GELAR & TITLE",
        f"Gelar aktif saat ini: {cur_txt}\n*Tampil di `!profile` & Kartu ATM `!balance`.*\n\n" + "\n".join(lines),
        ECON_COLOR_PRIMARY,
    )
    embed.set_author(name=user.display_name, icon_url=user.display_avatar.url)
    return embed


@bot.command(name="title", aliases=["gelar", "titles"])
async def title_command(ctx):
    """Lihat & pasang Gelar (Title) dari pencapaianmu ke !profile dan Kartu ATM."""
    embed = _build_title_embed(ctx.author)
    await ctx.send(embed=embed, view=TitleEquipView(ctx.author.id))
