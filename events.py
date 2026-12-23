import aiohttp
from core import *
from trial_access import (
    handle_locked_prefix_attempt,
    is_guild_access_locked,
    send_dev_guild_join_report,
)
from community import *
from economy_games import *

TRANSIENT_NET_ERRORS = (discord.HTTPException, aiohttp.ClientError, OSError, asyncio.TimeoutError)

# =========================================
# ANNOUNCEMENTS & VOICE LOGGER
# =========================================

async def announce_level_up(channel, member, level, cash_bonus: int = 0, unlocked_roles: list[discord.Role] = None):
    if channel is None:
        return

    try:
        me = channel.guild.me
        if me is None:
            return
        perms = channel.permissions_for(me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            return

        desc_lines = [
            f"Selamat {member.mention}!",
            "",
            f"Kamu berhasil mencapai **LEVEL {level}**!",
        ]
        if cash_bonus > 0:
            desc_lines.append(f"💎 Bonus Level-Up: **+{format_cash(cash_bonus)}**")
        if unlocked_roles:
            roles_str = ", ".join(r.mention for r in unlocked_roles)
            desc_lines.append(f"🏅 Role Baru Terbuka: {roles_str}")
        desc_lines.extend(["", "Terus aktif bersama ΛΞTHERBØT!"])

        embed = discord.Embed(
            title="✨ LEVEL UP!",
            description="\n".join(desc_lines),
            color=discord.Color.gold(),
            timestamp=now_utc()
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="ΛΞTHERBØT • LEVEL SYSTEM")

        banner = get_banner_gif_file()
        if banner:
            embed.set_image(url="attachment://aetherbot_banner.gif")
            await channel.send(
                embed=embed,
                file=banner,
                allowed_mentions=discord.AllowedMentions(users=True)
            )
        else:
            await channel.send(
                embed=embed,
                allowed_mentions=discord.AllowedMentions(users=True)
            )

    except TRANSIENT_NET_ERRORS as error:
        logger.warning("Level announcement error: %s", error)


async def send_voice_log(channel, member, status, timestamp, duration=None):
    if channel is None:
        return

    try:
        me = channel.guild.me
        if me is None or not channel.permissions_for(me).send_messages:
            return

        joined = status == "JOIN"

        custom_role = get_voice_log_role(member.guild.id, member.id)
        role_display = custom_role.strip() if custom_role else "Member"
        role_upper = role_display.upper()
        if custom_role:
            role_icon = "👑" if "owner" in role_display.lower() else "🛡️"
        else:
            role_icon = "👤"

        embed = discord.Embed(
            title=f"{role_icon if custom_role else '🎧'} {role_upper} JOINED VOICE" if joined else f"{role_icon if custom_role else '🎧'} {role_upper} LEFT VOICE",
            color=discord.Color.green() if joined else discord.Color.red(),
            timestamp=timestamp
        )

        embed.set_author(
            name=member.display_name,
            icon_url=member.display_avatar.url
        )
        embed.add_field(name=f"{role_icon} {role_display}", value=member.mention, inline=True)
        embed.add_field(name="🔊 Voice Channel", value=channel.mention, inline=True)
        embed.add_field(
            name="🕒 Waktu",
            value=format_date(timestamp),
            inline=False
        )

        if duration is not None and duration > 0:
            embed.add_field(
                name="⏱️ Durasi Voice",
                value=format_time(duration),
                inline=False
            )

        embed.set_thumbnail(url=member.display_avatar.url)
        embed.set_footer(text="ΛΞTHERBØT • VOICE LOGGER")

        await channel.send(
            embed=embed,
            allowed_mentions=discord.AllowedMentions.none()
        )

    except (discord.Forbidden, discord.NotFound):
        return
    except TRANSIENT_NET_ERRORS as error:
        logger.warning("Voice logger error: %s", error)


# =========================================
# LEVEL CHECKER
# =========================================

@tasks.loop(seconds=30)
async def check_levels():
    with get_db() as db:
        rows = db.execute(
            "SELECT user_id, guild_id, channel_id, joined_at FROM active_voice"
        ).fetchall()

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None or is_server_blacklisted(guild.id):
            continue

        member = guild.get_member(int(row["user_id"]))
        channel = guild.get_channel(int(row["channel_id"]))

        if member is None or member.bot:
            continue

        total = get_voice_total(member.id, guild.id)
        new_level = calculate_level(total)

        with get_db_immediate() as db:
            data = db.execute(
                "SELECT level FROM members WHERE user_id = ?",
                (str(member.id),)
            ).fetchone()

            old_level = int(data["level"]) if data else 1

            db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                VALUES (?, ?, 0)
                ON CONFLICT(user_id) DO UPDATE SET level = excluded.level""",
                (str(member.id), new_level)
            )

        if new_level > old_level and new_level >= 1:
            now_iso = now_utc().isoformat()
            uid = str(member.id)
            gid = str(guild.id)
            cash_bonus = 0

            async with get_user_lock(member.id):
                with get_db_immediate() as db:
                    _ensure_econ_account_tx(db, uid, now_iso)
                    for lvl in range(old_level + 1, new_level + 1):
                        reward_amt = calculate_level_up_cash(lvl)
                        if reward_amt <= 0:
                            continue
                        cur = db.execute(
                            """INSERT OR IGNORE INTO level_cash_claims
                            (user_id, level, amount, claimed_at)
                            VALUES (?, ?, ?, ?)""",
                            (uid, lvl, reward_amt, now_iso)
                        )
                        if cur.rowcount > 0:
                            cash_bonus += reward_amt

                    if cash_bonus > 0:
                        db.execute(
                            """UPDATE economy_accounts
                            SET wallet = wallet + ?, updated_at = ?
                            WHERE user_id = ?""",
                            (cash_bonus, now_iso, uid)
                        )
                        acc_row = db.execute(
                            "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                            (uid,)
                        ).fetchone()
                        _log_econ_tx(
                            db, uid, "level_up", cash_bonus,
                            int(acc_row["wallet"]), int(acc_row["bank"]),
                            f"Bonus naik ke Level {new_level}",
                            guild_id=gid, timestamp=now_iso
                        )

                    role_rows = db.execute(
                        """SELECT role_id FROM level_role_rewards
                        WHERE guild_id = ? AND level <= ?
                        ORDER BY level ASC""",
                        (gid, new_level)
                    ).fetchall()

            unlocked_roles = []
            me = guild.me
            if me and me.guild_permissions.manage_roles:
                for rr in role_rows:
                    role = guild.get_role(int(rr["role_id"]))
                    if role and role < me.top_role and role not in member.roles:
                        try:
                            await member.add_roles(role, reason=f"ΛΞTHERBØT Level {new_level} Reward")
                            unlocked_roles.append(role)
                        except TRANSIENT_NET_ERRORS:
                            pass

            await announce_level_up(
                channel, member, new_level,
                cash_bonus=cash_bonus,
                unlocked_roles=unlocked_roles
            )


@check_levels.before_loop
async def before_check_levels():
    await bot.wait_until_ready()


# =========================================
# VOICE REWARD TASK (ISOLATED FROM VOICE TIME / LEVEL)
# =========================================

@tasks.loop(seconds=30)
async def process_voice_rewards():
    now = now_utc()
    now_iso = now.isoformat()
    today_str = now.astimezone(JAKARTA).strftime("%Y-%m-%d")

    eligible_members: dict[int, int] = {}

    for guild in bot.guilds:
        if is_server_blacklisted(guild.id):
            continue
        afk_channel_id = guild.afk_channel.id if guild.afk_channel else None

        for channel in guild.voice_channels:
            if afk_channel_id is not None and channel.id == afk_channel_id:
                continue

            humans = [m for m in channel.members if not m.bot]
            if len(humans) < 2:
                continue

            for member in humans:
                vs = member.voice
                if vs is None:
                    continue
                if vs.deaf or vs.self_deaf:
                    continue
                eligible_members[member.id] = guild.id

    for user_id, guild_id in eligible_members.items():
        await asyncio.sleep(0)
        has_booster_cached = _has_active_perk(guild_id, user_id, "voice_booster")
        async with get_user_lock(user_id):
            uid = str(user_id)
            gid = str(guild_id)
            with get_db_immediate() as db:
                _ensure_econ_account_tx(db, uid, now_iso)
                row = db.execute(
                    """SELECT accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at
                    FROM economy_voice_rewards WHERE user_id = ?""",
                    (uid,)
                ).fetchone()

                if row is None:
                    accumulated = 0
                    daily_date = today_str
                    daily_earned = 0
                    total_earned = 0
                    delta = 30
                else:
                    accumulated = int(row["accumulated_seconds"])
                    daily_date = row["daily_date"]
                    daily_earned = int(row["daily_earned"])
                    total_earned = int(row["total_earned"])

                    if daily_date != today_str:
                        daily_date = today_str
                        daily_earned = 0

                    last_tick_raw = row["last_tick_at"]
                    if last_tick_raw:
                        last_tick = datetime.fromisoformat(last_tick_raw)
                        raw_delta = int((now - last_tick).total_seconds())
                        if raw_delta < 15:
                            continue
                        delta = 30 if raw_delta > 90 else min(45, raw_delta)
                    else:
                        delta = 30

                if daily_earned >= VOICE_DAILY_CAP:
                    db.execute(
                        """INSERT INTO economy_voice_rewards
                        (user_id, accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(user_id) DO UPDATE SET
                            daily_date = excluded.daily_date,
                            daily_earned = excluded.daily_earned,
                            last_tick_at = excluded.last_tick_at,
                            updated_at = excluded.updated_at""",
                        (uid, accumulated, daily_date, daily_earned, total_earned, now_iso, now_iso)
                    )
                    continue

                accumulated += delta
                reward_given = 0

                if accumulated >= VOICE_REWARD_INTERVAL_SECONDS:
                    chunks = accumulated // VOICE_REWARD_INTERVAL_SECONDS
                    accumulated = accumulated % VOICE_REWARD_INTERVAL_SECONDS
                    has_booster = has_booster_cached
                    mult = 2 if has_booster else 1
                    ring_info = _get_marriage_ring(int(uid), db=db)
                    ring_voice_mult = 1.0 + (ring_info.get("voice_pct", 0) / 100.0 if ring_info else 0.0)
                    potential = int(chunks * VOICE_REWARD_AMOUNT * mult * ring_voice_mult)
                    effective_cap = int(VOICE_DAILY_CAP * mult * ring_voice_mult)
                    remaining_cap = max(0, effective_cap - daily_earned)
                    reward_given = min(potential, remaining_cap)

                if reward_given > 0:
                    daily_earned += reward_given
                    total_earned += reward_given

                    db.execute(
                        """UPDATE economy_accounts
                        SET wallet = wallet + ?, updated_at = ?
                        WHERE user_id = ?""",
                        (reward_given, now_iso, uid)
                    )
                    acc_row = db.execute(
                        "SELECT wallet, bank FROM economy_accounts WHERE user_id = ?",
                        (uid,)
                    ).fetchone()
                    _log_econ_tx(
                        db, uid, "voice_reward", reward_given,
                        int(acc_row["wallet"]), int(acc_row["bank"]),
                        f"Reward aktivitas voice 30 menit ({daily_earned}/{VOICE_DAILY_CAP} hari ini)",
                        guild_id=gid, timestamp=now_iso
                    )
                    _increment_daily_quest_tx(db, uid, "voice_active", 1, today_str, now_iso)

                db.execute(
                    """INSERT INTO economy_voice_rewards
                    (user_id, accumulated_seconds, daily_date, daily_earned, total_earned, last_tick_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        accumulated_seconds = excluded.accumulated_seconds,
                        daily_date = excluded.daily_date,
                        daily_earned = excluded.daily_earned,
                        total_earned = excluded.total_earned,
                        last_tick_at = excluded.last_tick_at,
                        updated_at = excluded.updated_at""",
                    (uid, accumulated, daily_date, daily_earned, total_earned, now_iso, now_iso)
                )


@process_voice_rewards.before_loop
async def before_process_voice_rewards():
    await bot.wait_until_ready()


# =========================================
# RECONCILE VOICE SESSIONS AFTER RESTART
# =========================================

async def reconcile_active_voice():
    now = now_utc()

    with get_db() as db:
        rows = db.execute(
            "SELECT user_id, guild_id, channel_id, joined_at FROM active_voice"
        ).fetchall()

    for row in rows:
        guild = bot.get_guild(int(row["guild_id"]))
        if guild is None or is_server_blacklisted(guild.id):
            continue

        member = guild.get_member(int(row["user_id"]))
        if member is None or member.bot:
            continue

        actual_channel = member.voice.channel if member.voice else None
        joined = datetime.fromisoformat(row["joined_at"])
        elapsed = max(0, int((now - joined).total_seconds()))

        with get_db_immediate() as db:
            data = db.execute(
                "SELECT level, voice_seconds FROM members WHERE user_id = ?",
                (str(member.id),)
            ).fetchone()

            old_level = int(data["level"]) if data else 1
            saved_seconds = int(data["voice_seconds"]) if data else 0
            total_seconds = saved_seconds + elapsed
            new_level = calculate_level(total_seconds)

            db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                level = excluded.level,
                voice_seconds = excluded.voice_seconds""",
                (str(member.id), new_level, total_seconds)
            )

            if actual_channel is not None:
                db.execute("""UPDATE active_voice
                    SET channel_id = ?, joined_at = ?
                    WHERE user_id = ? AND guild_id = ?""",
                    (
                        str(actual_channel.id), now.isoformat(),
                        str(member.id), str(guild.id)
                    )
                )
            else:
                db.execute("""INSERT INTO voice_logs
                    (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(member.id), str(guild.id), row["channel_id"],
                        row["joined_at"], now.isoformat(), elapsed
                    )
                )

                db.execute(
                    "DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?",
                    (str(member.id), str(guild.id))
                )

        announcement_channel = actual_channel or guild.get_channel(
            int(row["channel_id"])
        )

        if new_level > old_level and new_level >= 1:
            await announce_level_up(
                announcement_channel, member, new_level
            )


# =========================================
# BOT READY + MESSAGE MODERATION
# =========================================

@bot.event
async def on_ready():
    load_blacklisted_guilds_cache()
    load_dev_privacy_cache()
    load_guild_brand_cache()
    for g in bot.guilds:
        if is_auto_brand_enabled(g.id):
            await sync_bot_guild_nickname(g)
    if not getattr(bot, "_reconciled", False):
        await reconcile_active_voice()
        await reconcile_tempvoice()
        bot._reconciled = True

    if not check_levels.is_running():
        check_levels.start()

    if not process_voice_rewards.is_running():
        process_voice_rewards.start()

    if not process_shop_expirations.is_running():
        process_shop_expirations.start()

    if not process_giveaways.is_running():
        process_giveaways.start()

    if not process_server_stats.is_running():
        process_server_stats.start()

    if not process_birthdays.is_running():
        process_birthdays.start()

    if not process_stock_market.is_running():
        process_stock_market.start()

    try:
        from economy_games import process_fish_auctions, process_fishing_tournaments
        if not process_fish_auctions.is_running():
            process_fish_auctions.start()
        if not process_fishing_tournaments.is_running():
            process_fishing_tournaments.start()
    except Exception:
        pass

    logger.info(
        "ΛΞTHERBØT ONLINE | Voice Logger: ACTIVE | "
        "Level System: ACTIVE | Economy & Shop: ACTIVE | Auto Moderation: CONFIGURABLE"
    )
    logger.info("================================")


@bot.event
async def on_guild_join(guild: discord.Guild):
    set_auto_detect(guild.id, False)
    if is_auto_brand_enabled(guild.id):
        await sync_bot_guild_nickname(guild)
    spawn_bg_task(send_dev_guild_join_report(bot, guild))


@bot.event
async def on_guild_update(before: discord.Guild, after: discord.Guild):
    if before.name != after.name and is_auto_brand_enabled(after.id):
        await sync_bot_guild_nickname(after)


@bot.event
async def on_message(message):
    if message.author.bot or message.guild is None:
        await bot.process_commands(message)
        return

    if is_server_blacklisted(message.guild.id):
        content_stripped = (message.content or "").strip()
        is_cmd_attempt = content_stripped.startswith("!") or (
            bot.user is not None and (
                content_stripped.startswith(f"<@{bot.user.id}>")
                or content_stripped.startswith(f"<@!{bot.user.id}>")
            )
        )
        if is_cmd_attempt:
            if message.author.id == int(OWNER_USER_ID):
                lower_cmd = content_stripped.lower()
                if any(lower_cmd.startswith(p) for p in ("!unblacklistserver", "!unblserver", "!serverunbl", "!blacklistlist", "!bllist", "!serverbllist", "!dev", "!developer", "!dmcontrol", "!remotebots")):
                    await bot.process_commands(message)
                    return
            now_ts = time.monotonic()
            last_warn = _BLACKLIST_WARN_COOLDOWN.get(message.channel.id, 0.0)
            if now_ts - last_warn >= 4.0:
                _BLACKLIST_WARN_COOLDOWN[message.channel.id] = now_ts
                try:
                    await message.channel.send(embed=make_blacklist_warning_embed(get_server_blacklist_info(message.guild.id)))
                except TRANSIENT_NET_ERRORS:
                    pass
        return

    if is_maintenance_mode() and message.author.id != int(OWNER_USER_ID):
        content_stripped = (message.content or "").strip()
        is_cmd_attempt = content_stripped.startswith("!") or (
            bot.user is not None and (
                content_stripped.startswith(f"<@{bot.user.id}>")
                or content_stripped.startswith(f"<@!{bot.user.id}>")
            )
        )
        if is_cmd_attempt:
            now_ts = time.monotonic()
            cd_key = (message.channel.id, message.author.id)
            last_warn = _MAINTENANCE_WARN_COOLDOWN.get(cd_key, 0.0)
            if now_ts - last_warn >= 2.0:
                _MAINTENANCE_WARN_COOLDOWN[cd_key] = now_ts
                try:
                    await message.channel.send(embed=make_maintenance_embed())
                except TRANSIENT_NET_ERRORS:
                    pass
            return

    # Sistem Trial / Kunci Akses Server (semua fitur terkunci kecuali Developer)
    if is_guild_access_locked(message.guild.id, bot) and message.author.id != int(OWNER_USER_ID):
        content_stripped = (message.content or "").strip()
        is_cmd_attempt = content_stripped.startswith("!") or (
            bot.user is not None and (
                content_stripped.startswith(f"<@{bot.user.id}>")
                or content_stripped.startswith(f"<@!{bot.user.id}>")
            )
        )
        if is_cmd_attempt:
            await handle_locked_prefix_attempt(message, bot)
        return

    # Auto Detect toxic (jika aktif) dicek sebelum AFK & command
    if is_auto_detect_enabled(message.guild.id):
        matched_word = detect_toxic_word(message.content)
        if matched_word:
            await apply_toxic_punishment(message, matched_word)
            return

    # AFK tetap berjalan meskipun Auto Detect OFF
    await handle_afk_on_message(message)
    await bot.process_commands(message)


# =========================================
# AUTO DETECT CONTROL
# =========================================

@bot.command(name="autodetect", hidden=True)
@is_developer()
async def autodetect(ctx, mode: str = "status"):
    if ctx.guild is None:
        return await ctx.send(
            "Perintah ini hanya bisa digunakan di dalam server."
        )

    mode = (mode or "status").casefold()

    if mode == "on":
        set_auto_detect(ctx.guild.id, True)
        return await ctx.send(
            "🟢 **ΛΞTHERBØT AUTO DETECT: ON**\n"
            "Deteksi kata toxic dan sistem hukumannya aktif kembali."
        )

    if mode == "off":
        set_auto_detect(ctx.guild.id, False)
        return await ctx.send(
            "🔴 **ΛΞTHERBØT AUTO DETECT: OFF**\n"
            "Deteksi kata toxic otomatis dinonaktifkan.\n"
            "Strike baru dan hukuman otomatis tidak akan diberikan."
        )

    if mode == "status":
        enabled = is_auto_detect_enabled(ctx.guild.id)
        status = "🟢 AKTIF" if enabled else "🔴 NONAKTIF"

        return await ctx.send(
            f"🛡️ **ΛΞTHERBØT AUTO DETECT STATUS**\n"
            f"Status: **{status}**\n\n"
            "`!autodetect on` — aktifkan\n"
            "`!autodetect off` — nonaktifkan\n"
            "`!autodetect status` — cek status"
        )

    await ctx.send(
        "Format salah.\n"
        "Gunakan `!autodetect on`, `!autodetect off`, "
        "atau `!autodetect status`."
    )


# =========================================
# VOICE STATE TRACKER
# =========================================

@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot or before.channel == after.channel:
        return
    if member.guild and is_server_blacklisted(member.guild.id):
        return

    now = now_utc()

    if before.channel is not None:
        duration = 0
        old_level = 1
        new_level = 1

        with get_db_immediate() as db:
            row = db.execute(
                "SELECT joined_at FROM active_voice WHERE user_id = ? AND guild_id = ?",
                (str(member.id), str(member.guild.id))
            ).fetchone()

            if row:
                joined = datetime.fromisoformat(row["joined_at"])
                duration = max(0, int((now - joined).total_seconds()))

                data = db.execute(
                    "SELECT level, voice_seconds FROM members WHERE user_id = ?",
                    (str(member.id),)
                ).fetchone()

                old_level = int(data["level"]) if data else 1
                old_seconds = int(data["voice_seconds"]) if data else 0
                total_seconds = old_seconds + duration
                new_level = calculate_level(total_seconds)

                db.execute("""INSERT INTO members (user_id, level, voice_seconds)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                    level = excluded.level,
                    voice_seconds = excluded.voice_seconds""",
                    (str(member.id), new_level, total_seconds)
                )

                db.execute("""INSERT INTO voice_logs
                    (user_id, guild_id, channel_id, joined_at, left_at, duration_seconds)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        str(member.id), str(member.guild.id),
                        str(before.channel.id), row["joined_at"],
                        now.isoformat(), duration
                    )
                )

            db.execute(
                "DELETE FROM active_voice WHERE user_id = ? AND guild_id = ?",
                (str(member.id), str(member.guild.id))
            )

        await send_voice_log(before.channel, member, "LEAVE", now, duration if duration > 0 else None)

        if new_level > old_level and new_level >= 1:
            await announce_level_up(before.channel, member, new_level)

    if after.channel is not None:
        with get_db_immediate() as db:
            db.execute(
                "INSERT OR IGNORE INTO members (user_id, level, voice_seconds) VALUES (?, 1, 0)",
                (str(member.id),)
            )

            db.execute("""INSERT OR REPLACE INTO active_voice
                (user_id, guild_id, channel_id, joined_at)
                VALUES (?, ?, ?, ?)""",
                (
                    str(member.id), str(member.guild.id),
                    str(after.channel.id), now.isoformat()
                )
            )

        await send_voice_log(after.channel, member, "JOIN", now)

    await handle_tempvoice_update(member, before, after)


@autodetect.error
async def autodetect_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        return await ctx.send(
            "🔒 Hanya administrator server yang bisa mengatur Auto Detect."
        )


async def _send_welcome_or_goodbye(member: discord.Member, kind: str):
    if member.bot or member.guild is None:
        return
    if is_server_blacklisted(member.guild.id) or is_guild_access_locked(member.guild.id, bot):
        return
    is_join = (kind == "welcome")
    ch_col = "welcome_channel_id" if is_join else "goodbye_channel_id"
    en_col = "welcome_enabled" if is_join else "goodbye_enabled"
    msg_col = "welcome_message" if is_join else "goodbye_message"
    default_tpl = "Selamat datang {mention} di {server}!" if is_join else "Sampai jumpa {username}!"
    try:
        with get_db() as db:
            row = db.execute(
                f"SELECT {ch_col}, {en_col}, {msg_col} FROM welcome_settings WHERE guild_id = ?",
                (str(member.guild.id),),
            ).fetchone()
    except sqlite3.OperationalError:
        return
    if not row:
        return
    enabled = row[en_col]
    if enabled is not None and int(enabled) == 0:
        return
    raw_cid = row[ch_col]
    if not raw_cid:
        return
    try:
        ch = member.guild.get_channel(int(raw_cid))
    except (ValueError, TypeError):
        return
    if not isinstance(ch, discord.TextChannel):
        return
    me = member.guild.me
    if me is not None:
        perms = ch.permissions_for(me)
        if not (perms.view_channel and perms.send_messages):
            return
    tpl = row[msg_col] or default_tpl
    try:
        text = tpl.format(
            mention=member.mention,
            username=member.display_name,
            server=member.guild.name,
            member_count=member.guild.member_count or 0,
        )
    except Exception:
        text = default_tpl.format(mention=member.mention, username=member.display_name, server=member.guild.name)
    try:
        await ch.send(text)
    except discord.HTTPException:
        pass


@bot.listen("on_member_join")
async def on_member_join_welcome(member: discord.Member):
    await _send_welcome_or_goodbye(member, "welcome")


@bot.listen("on_member_remove")
async def on_member_remove_goodbye(member: discord.Member):
    await _send_welcome_or_goodbye(member, "goodbye")


@bot.listen("on_member_join")
async def on_member_join_intro_prompt(member: discord.Member):
    if member.bot or is_server_blacklisted(member.guild.id):
        return
    from community import get_intro_settings, refresh_sticky_intro_panel
    cfg = get_intro_settings(member.guild.id)
    if not cfg.get("auto_on_join") or not cfg.get("channel_id"):
        return
    ch = member.guild.get_channel(int(cfg["channel_id"]))
    if ch is None:
        return
    await refresh_sticky_intro_panel(
        member.guild,
        ch,
        force=True,
        content=f"Halo {member.mention}! Selamat datang di **{member.guild.name}**, isi intro dulu yuk ☺️",
    )


@bot.listen("on_message")
async def on_message_sticky_intro(message: discord.Message):
    if message.guild is None or is_server_blacklisted(message.guild.id) or is_guild_access_locked(message.guild.id, bot):
        return
    if not isinstance(message.channel, discord.TextChannel):
        return
    from community import get_intro_settings, refresh_sticky_intro_panel
    cfg = get_intro_settings(message.guild.id)
    if not cfg.get("sticky_enabled", True) or not cfg.get("channel_id"):
        return
    if str(message.channel.id) != str(cfg["channel_id"]):
        return
    if cfg.get("sticky_message_id") and str(message.id) == str(cfg["sticky_message_id"]):
        return
    if message.author.id == bot.user.id and message.components:
        return
    await refresh_sticky_intro_panel(message.guild, message.channel, force=False)


@bot.listen("on_message")
async def on_message_pair_streak(message: discord.Message):
    if message.guild is None or message.author.bot or is_server_blacklisted(message.guild.id) or is_guild_access_locked(message.guild.id, bot):
        return
    if not isinstance(message.channel, discord.TextChannel):
        return
    from community import record_pair_streak_activity
    await record_pair_streak_activity(message.guild, message.author.id, message.channel)


@bot.listen("on_ready")
async def on_ready_sync_streak_emojis():
    from streak_emojis import sync_streak_application_emojis
    await sync_streak_application_emojis(bot)


_last_stock_broadcast_at = None


@tasks.loop(minutes=10)
async def process_stock_market():
    global _last_stock_broadcast_at
    try:
        alerts = update_stock_market_prices(force=False)
        for ex in process_stock_limit_orders():
            try:
                u = bot.get_user(int(ex["user_id"])) or await bot.fetch_user(int(ex["user_id"]))
                if u:
                    await u.send(f"✅ **Target Jual Otomatis Tercapai!** Menjual **{ex['shares']} lembar {ex['symbol']}** @ **{format_cash(ex['price'])}** → **+{format_cash(ex['proceeds'])}** masuk ke Wallet.")
            except Exception:
                pass
        if not alerts:
            return

        now = now_utc()
        if _last_stock_broadcast_at is not None and (now - _last_stock_broadcast_at) < timedelta(hours=STOCK_ALERT_COOLDOWN_HOURS):
            return
        top_alert = max(alerts, key=lambda a: abs(float(a["pct"])))
        alerts = [top_alert]

        from streak_emojis import get_stock_trend_emoji, render_stock_market_gif
        from economy_games import fetch_stock_market_data
        rows, hist_by_sym, _ = fetch_stock_market_data()

        with get_db() as db:
            stock_rows = db.execute("SELECT guild_id, channel_id FROM stock_settings").fetchall()
        target_channels = {str(r["guild_id"]): int(r["channel_id"]) for r in stock_rows}

        for uc in get_all_enabled_update_channels():
            gid = str(uc["guild_id"])
            if gid not in target_channels and uc["channel_id"]:
                target_channels[gid] = int(uc["channel_id"])

        if not target_channels:
            return

        for alert in alerts:
            sym = alert["symbol"]
            pct = float(alert["pct"])
            is_up = pct >= 0
            emoji = STOCK_DEFS.get(sym, {}).get("emoji", "📊")
            t_emo = get_stock_trend_emoji("up" if is_up else "down")
            headline = (
                f"{t_emo} SAHAM {sym} MELONJAK +{pct:.1f}%!"
                if is_up
                else f"{t_emo} SAHAM {sym} TURUN {pct:.1f}%!"
            )
            desc = (
                f"{emoji} **{alert['name']}** (`{sym}`) baru saja bergerak **{pct:+.1f}%**!\n\n"
                f"💵 Harga Sebelumnya: `{format_cash(alert['old_price'])}`\n"
                f"💰 Harga Sekarang: **{format_cash(alert['new_price'])}** / lembar\n"
                f"🏭 Sektor Pemicu: *{alert['sector']}* "
                f"({alert['tx_cnt']} transaksi / {alert['voice_now']} user voice aktif)\n\n"
                f"⚡ Cek grafik candlestick di `!stock` atau beli/jual via `!stock buy {sym} <jumlah>`!"
            )
            embed = make_econ_embed(
                headline,
                desc,
                color=ECON_COLOR_ACCENT if is_up else ECON_COLOR_DANGER,
            )
            embed.set_image(url="attachment://stock_market.gif")
            try:
                from aether_guard import RenderQueueFullError, run_guarded_render
            except ImportError:
                _fb_buf = await asyncio.to_thread(render_stock_market_gif, rows, hist_by_sym, focus_sym=sym)
                if _fb_buf is None:
                    continue
                gif_bytes = _fb_buf.getvalue()
                _fb_buf.close()
            else:
                try:
                    _ag_buf = await run_guarded_render(render_stock_market_gif, rows, hist_by_sym, focus_sym=sym)
                except RenderQueueFullError:
                    continue
                if _ag_buf is None:
                    continue
                gif_bytes = _ag_buf.getvalue()
                _ag_buf.close()

            for gid, ch_id in target_channels.items():
                await asyncio.sleep(0)
                guild = bot.get_guild(int(gid))
                if guild is None or is_server_blacklisted(guild.id):
                    continue
                ch = guild.get_channel(ch_id)
                if ch is None or not isinstance(ch, discord.TextChannel):
                    continue
                me = guild.me
                if me is None or not ch.permissions_for(me).send_messages:
                    continue
                try:
                    file = discord.File(io.BytesIO(gif_bytes), filename="stock_market.gif")
                    await ch.send(embed=embed, file=file)
                except Exception as send_err:
                    logger.warning(f"Stock broadcast failed for guild {gid} ch {ch_id}: {send_err}")
            _last_stock_broadcast_at = now
    except Exception as exc:
        logger.warning(f"process_stock_market error: {exc}")


@process_stock_market.before_loop
async def before_process_stock_market():
    await bot.wait_until_ready()
