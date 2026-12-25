import traceback
from core import *  # noqa: F401, F403
import community  # noqa: F401
import economy_games  # noqa: F401
import admin  # noqa: F401
import events  # noqa: F401
from dev_diagnostics import setup_dev_diagnostics
from trial_access import setup_trial_access
import slash_commands  # noqa: F401
import smart_setup  # noqa: F401


# =========================================
# HIDDEN SHORT ALIASES & SMART AUTO-DETECT
# =========================================

COMMAND_INTENT_KEYWORDS = {
    # Bahasa Indonesia & sinonim populer
    "bantuan": "help", "perintah": "help", "cmd": "help", "commands": "help",
    "dasbor": "menu", "panel": "menu", "beranda": "menu",
    "profil": "profile", "saya": "profile", "akun": "profile", "status": "profile",
    "suara": "voicetime", "jamvoice": "voicetime",
    "peringkat": "leaderboard", "ranking": "leaderboard", "rank": "leaderboard", "klasemen": "leaderboard",
    "ekonomi": "economy",
    "saldo": "balance", "uang": "balance", "duit": "balance", "dompet": "balance", "cash": "balance", "aeth": "balance",
    "harian": "daily", "klaim": "daily", "claim": "daily",
    "kerja": "work", "gaji": "work", "nguli": "work",
    "misi": "quest", "tugas": "quest",
    "simpan": "deposit", "nabung": "deposit", "bank": "deposit",
    "tarik": "withdraw", "ambil": "withdraw",
    "kirim": "send", "transfer": "send", "kasih": "send",
    "kaya": "richest", "sultan": "richest", "terkaya": "richest",
    "riwayat": "transactions", "mutasi": "transactions",
    "toko": "shop", "belanja": "shop",
    "beli": "buy",
    "tas": "inventory", "barang": "inventory", "item": "inventory",
    "koin": "coinflip", "flip": "coinflip", "lempar": "coinflip",
    "dadu": "dice", "kocok": "dice",
    "rolet": "roulette", "roda": "roulette",
    "putar": "slot", "mesin": "slot",
    "kartu": "blackjack",
    "kuis": "trivia", "tebak": "trivia",
    "cincin": "rings",
    "nikah": "marry", "lamar": "marry", "kawin": "marry",
    "cerai": "divorce", "pisah": "divorce",
    "saran": "suggest",
    "voting": "poll", "vote": "poll",
    "ultah": "birthday", "ulangtahun": "birthday",
    "tiket": "ticket",
}

# Command sensitif tidak dijalankan otomatis lewat tebakan typo
_AUTO_DETECT_PROTECTED = {
    "econadmin", "ticketadmin", "suggestadmin",
    "announceupdate", "fullfeature", "dev", "devsettings", "devcheck", "syncfire",
    "settime", "addtime", "setlevel",
    "blacklistserver", "unblacklistserver", "blacklistlist",
    "remotebots", "resetleaderboard", "resetstrike",
    "gstart", "gend", "greroll", "divorce", "autodetect",
    "stylechannels", "buildserver", "updatechannel", "modstats", "modhistory",
}


def _auto_detect_command_name(bot_instance: commands.Bot, invoked: str) -> str | None:
    token = invoked.strip().casefold()
    if not token:
        return None

    # 1. Exact short alias or intent keyword
    if token in SHORT_COMMAND_ALIASES:
        target = SHORT_COMMAND_ALIASES[token]
        if bot_instance.get_command(target):
            return target
    if token in COMMAND_INTENT_KEYWORDS:
        target = COMMAND_INTENT_KEYWORDS[token]
        if bot_instance.get_command(target):
            return target

    # Pool command aman untuk prefix / fuzzy auto-detect
    safe_cmds = sorted({
        cmd.name for cmd in bot_instance.commands
        if not cmd.hidden and cmd.name not in _AUTO_DETECT_PROTECTED
    })

    # 2. Unique prefix match (minimal 2 huruf, misal !profi -> profile)
    if len(token) >= 2:
        prefix_matches = [name for name in safe_cmds if name.startswith(token)]
        if len(prefix_matches) == 1:
            return prefix_matches[0]

    # 3. Fuzzy typo match (misal !balnce -> balance, !leadrboard -> leaderboard)
    if len(token) >= 3:
        close = difflib.get_close_matches(token, safe_cmds, n=1, cutoff=0.72)
        if close:
            return close[0]
        # Cek juga kecocokan dekat terhadap keyword intent
        kw_close = difflib.get_close_matches(token, list(COMMAND_INTENT_KEYWORDS.keys()), n=1, cutoff=0.78)
        if kw_close:
            target = COMMAND_INTENT_KEYWORDS[kw_close[0]]
            if target not in _AUTO_DETECT_PROTECTED and bot_instance.get_command(target):
                return target

    return None


_DEV_ERROR_ALERT_COOLDOWN: dict[tuple[str, str], float] = {}


async def _notify_dev_command_error(ctx, error):
    if _is_rate_limit_error(error):
        return
    try:
        import traceback
        cmd_name = ctx.command.qualified_name if getattr(ctx, "command", None) else (getattr(ctx, "invoked_with", None) or "unknown")
        err_type = type(error).__name__
        cd_key = (str(cmd_name), err_type)
        now_ts = time.monotonic()
        if now_ts - _DEV_ERROR_ALERT_COOLDOWN.get(cd_key, 0.0) < 15.0:
            return
        _DEV_ERROR_ALERT_COOLDOWN[cd_key] = now_ts

        owner = bot.get_user(int(OWNER_USER_ID))
        if owner is None:
            owner = await bot.fetch_user(int(OWNER_USER_ID))
        if owner is None:
            return

        orig = getattr(error, "original", error)
        tb_text = "".join(traceback.format_exception(type(orig), orig, orig.__traceback__))
        if len(tb_text) > 1000:
            tb_text = tb_text[-1000:]

        guild_str = f"{ctx.guild.name} (`{ctx.guild.id}`)" if ctx.guild else "DM"
        author_str = f"{ctx.author} (`{ctx.author.id}`)"
        embed = discord.Embed(
            title="🚨 AUTO ERROR ALERT • ΛΞTHERBØT",
            description=(
                f"**Command:** `!{cmd_name}`\n"
                f"**User:** {author_str}\n"
                f"**Server:** {guild_str}\n"
                f"**Error:** `{err_type}: {str(orig)[:200]}`\n"
                f"{UI_DIVIDER}\n"
                f"```py\n{tb_text}\n```"
            ),
            color=discord.Color.red(),
            timestamp=now_utc(),
        )
        embed.set_footer(text="Auto Error Alert • Jeda Pakai 15s per command/error")
        await owner.send(embed=embed)
    except Exception:
        pass


def _is_rate_limit_error(error: BaseException) -> bool:
    orig = getattr(error, "original", error)
    for candidate in (orig, error):
        if isinstance(candidate, discord.HTTPException) and getattr(candidate, "status", None) == 429:
            return True
    return False


async def _safe_send_error(ctx, message: str) -> None:
    try:
        await ctx.send(message)
    except discord.HTTPException as send_err:
        if getattr(send_err, "status", None) == 429:
            logger.warning(
                "Skipped command error reply due to HTTP 429 (guild=%s, channel=%s, user=%s)",
                getattr(getattr(ctx, "guild", None), "id", None) or "DM",
                getattr(getattr(ctx, "channel", None), "id", "unknown"),
                getattr(getattr(ctx, "author", None), "id", "unknown"),
            )
        else:
            logger.warning(
                "Failed sending command error reply (status=%s, guild=%s, channel=%s): %s",
                getattr(send_err, "status", None),
                getattr(getattr(ctx, "guild", None), "id", None) or "DM",
                getattr(getattr(ctx, "channel", None), "id", "unknown"),
                str(send_err)[:200],
            )
    except Exception as send_err:
        logger.warning("Unexpected error while sending command error reply: %s", type(send_err).__name__)


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        if getattr(ctx, "_aether_in_error_retry", False):
            return
        if ctx.invoked_with:
            matched_name = _auto_detect_command_name(bot, ctx.invoked_with)
            if matched_name and matched_name != ctx.invoked_with.casefold():
                prefix = ctx.prefix or "!"
                raw = ctx.message.content
                old_head = f"{prefix}{ctx.invoked_with}"
                if raw.startswith(old_head):
                    rest = raw[len(old_head):]
                    ctx.message.content = f"{prefix}{matched_name}{rest}"
                    new_ctx = await bot.get_context(ctx.message)
                    if new_ctx.command is not None:
                        new_ctx._aether_in_error_retry = True
                        try:
                            await bot.invoke(new_ctx)
                        except commands.CommandError as inner_err:
                            await on_command_error(new_ctx, inner_err)
                        return
        return

    if _is_rate_limit_error(error):
        orig = getattr(error, "original", error)
        cmd_label = getattr(getattr(ctx, "command", None), "qualified_name", None) or getattr(ctx, "invoked_with", None) or "unknown"
        logger.warning(
            "HTTP 429 rate limit in command '!%s' (guild=%s, channel=%s, user=%s): %s",
            cmd_label,
            getattr(getattr(ctx, "guild", None), "id", None) or "DM",
            getattr(getattr(ctx, "channel", None), "id", "unknown"),
            getattr(getattr(ctx, "author", None), "id", "unknown"),
            str(orig)[:200],
        )
        return

    if isinstance(error, commands.CheckFailure):
        if str(error) == "MAINTENANCE_MODE":
            now_ts = time.monotonic()
            cd_key = (ctx.channel.id, ctx.author.id)
            if now_ts - _MAINTENANCE_WARN_COOLDOWN.get(cd_key, 0.0) >= 2.0:
                _MAINTENANCE_WARN_COOLDOWN[cd_key] = now_ts
                try:
                    await ctx.send(embed=make_maintenance_embed())
                except Exception:
                    pass
            return
        if str(error) == "USER_BLOCKED":
            now_ts = time.monotonic()
            cd_key = ("userblocked", ctx.channel.id, ctx.author.id)
            if now_ts - _MAINTENANCE_WARN_COOLDOWN.get(cd_key, 0.0) >= 2.0:
                _MAINTENANCE_WARN_COOLDOWN[cd_key] = now_ts
                try:
                    await ctx.send(
                        embed=make_user_blocked_embed(get_user_block_info(ctx.author.id)),
                        view=SpamAppealLauncherView(),
                    )
                except Exception:
                    pass
            return
        if str(error).startswith("SPAM_LOCKED:"):
            just_blocked, attempts, rem_sec = record_spam_lock_force_attempt(ctx.author, ctx.guild)
            if just_blocked:
                spawn_bg_task(notify_dev_user_blocked(bot, ctx.author, ctx.guild, is_appeal=False))
                try:
                    await ctx.send(
                        embed=make_user_blocked_embed(get_user_block_info(ctx.author.id), just_blocked=True),
                        view=SpamAppealLauncherView(),
                    )
                except Exception:
                    pass
                return
            if rem_sec <= 0:
                try:
                    rem_sec = int(str(error).split(":", 1)[1])
                except (ValueError, IndexError):
                    rem_sec = get_user_spam_lock_remaining(ctx.author.id) or SPAM_LOCK_DURATION_SECONDS
            now_ts = time.monotonic()
            cd_key = ("spamlock", ctx.channel.id, ctx.author.id)
            if now_ts - _MAINTENANCE_WARN_COOLDOWN.get(cd_key, 0.0) >= 2.0:
                _MAINTENANCE_WARN_COOLDOWN[cd_key] = now_ts
                try:
                    await ctx.send(embed=make_spam_lock_embed(rem_sec, strikes_hit=False, force_attempts=attempts))
                except Exception:
                    pass
            return
        if str(error) == "STANDARD_MODE_ONLY":
            now_ts = time.monotonic()
            cd_key = ("std", ctx.channel.id, ctx.author.id)
            if now_ts - _MAINTENANCE_WARN_COOLDOWN.get(cd_key, 0.0) >= 2.0:
                _MAINTENANCE_WARN_COOLDOWN[cd_key] = now_ts
                try:
                    g_name = ctx.guild.name if ctx.guild else "Server Ini"
                    c_name = ctx.command.name if ctx.command else ""
                    await ctx.send(embed=make_standard_mode_embed(g_name, c_name))
                except Exception:
                    pass
            return
        # Silently ignore CheckFailure on developer-only commands so they stay completely hidden
        return

    if isinstance(error, commands.MissingRequiredArgument):
        return await _safe_send_error(ctx, "Argumen belum lengkap. Periksa format perintah.")

    if isinstance(error, commands.BadArgument):
        return await _safe_send_error(ctx, "Format input tidak valid.")

    logger.exception("Unhandled command error: %s", error)
    await _safe_send_error(ctx, "Terjadi kesalahan saat menjalankan perintah.")
    try:
        spawn_bg_task(_notify_dev_command_error(ctx, error))
    except Exception:
        logger.warning("Failed scheduling dev error alert task")


async def _send_dev_interaction_error_alert(bot_instance, kind: str, label: str, interaction, error: BaseException):
    try:
        dev_id = int(OWNER_USER_ID)
        dev_user = bot_instance.get_user(dev_id) or await bot_instance.fetch_user(dev_id)
        if dev_user is None:
            return
        user_id = getattr(getattr(interaction, "user", None), "id", "unknown")
        guild_id = getattr(getattr(interaction, "guild", None), "id", None) or "DM"
        tb_text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        if len(tb_text) > 1200:
            tb_text = tb_text[-1200:]
        body = (
            f"🚨 **AUTO ERROR ALERT • ΛΞTHERBØT ({kind})**\n"
            f"**Target:** `{label}`\n"
            f"**User ID:** `{user_id}` | **Guild ID:** `{guild_id}`\n"
            f"**Error:** `{type(error).__name__}: {str(error)[:200]}`\n"
            f"```py\n{tb_text}\n```"
        )
        await dev_user.send(body[:1990])
    except Exception:
        logger.exception("Gagal mengirim alert error %s ke Developer", kind)


def setup_global_interaction_error_handlers(bot_instance):
    """Pasang global bot.tree.on_error dan centralized discord.ui.View.on_error."""
    if not getattr(bot_instance, "_aether_interaction_err_handlers_ready", False):
        bot_instance._aether_interaction_err_handlers_ready = True

        async def _global_tree_on_error(interaction, error):
            cmd = getattr(interaction, "command", None)
            cmd_name = getattr(cmd, "qualified_name", None) or getattr(cmd, "name", "unknown_slash")
            uid = getattr(getattr(interaction, "user", None), "id", "unknown")
            gid = getattr(getattr(interaction, "guild", None), "id", None) or "DM"
            if _is_rate_limit_error(error):
                logger.warning(
                    "HTTP 429 rate limit in slash /%s (user=%s, guild=%s): %s",
                    cmd_name, uid, gid, str(getattr(error, "original", error))[:200],
                )
                return
            logger.error(
                "Unhandled slash command error in /%s (user=%s, guild=%s): %s",
                cmd_name, uid, gid, error,
                exc_info=(type(error), error, error.__traceback__),
            )
            msg = "⚠️ Terjadi kesalahan saat menjalankan perintah slash. Tim developer sudah diberitahu."
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except Exception:
                pass
            try:
                spawn_bg_task(_send_dev_interaction_error_alert(bot_instance, "SLASH", f"/{cmd_name}", interaction, error))
            except Exception:
                pass

        bot_instance.tree.on_error = _global_tree_on_error

    if not getattr(discord.ui.View, "_aether_central_on_error_patched", False):
        discord.ui.View._aether_central_on_error_patched = True

        async def _central_view_on_error(self, interaction, error, item):
            view_name = self.__class__.__name__
            item_cid = getattr(item, "custom_id", None) or getattr(item, "label", None) or type(item).__name__
            uid = getattr(getattr(interaction, "user", None), "id", "unknown")
            gid = getattr(getattr(interaction, "guild", None), "id", None) or "DM"
            if _is_rate_limit_error(error):
                logger.warning(
                    "HTTP 429 rate limit in View %s (%s, user=%s, guild=%s): %s",
                    view_name, item_cid, uid, gid, str(getattr(error, "original", error))[:200],
                )
                return
            logger.error(
                "Unhandled View error in %s (%s, user=%s, guild=%s): %s",
                view_name, item_cid, uid, gid, error,
                exc_info=(type(error), error, error.__traceback__),
            )
            msg = "⚠️ Terjadi kesalahan saat memproses tombol/menu. Coba ulangi beberapa saat lagi."
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(msg, ephemeral=True)
                else:
                    await interaction.response.send_message(msg, ephemeral=True)
            except Exception:
                pass
            try:
                spawn_bg_task(_send_dev_interaction_error_alert(bot_instance, "VIEW", f"{view_name}:{item_cid}", interaction, error))
            except Exception:
                pass

        discord.ui.View.on_error = _central_view_on_error


# =========================================
# START ΛΞTHERBØT
# =========================================

if __name__ == "__main__":
    init_database()
    load_blacklisted_guilds_cache()
    load_blocked_users_cache()
    load_guild_prefixes_cache()
    load_dev_privacy_cache()
    register_hidden_short_aliases(bot)
    setup_dev_diagnostics(bot, OWNER_USER_ID)
    setup_trial_access(bot)
    setup_spam_block_handlers(bot)
    slash_commands.setup_slash_commands(bot)
    smart_setup.init_smart_setup_tables()
    smart_setup.register_smart_setup_views(bot)
    from donation.discord_ui import register_donation_commands
    register_donation_commands(bot, OWNER_USER_ID)
    setup_global_interaction_error_handlers(bot)

    print("================================")
    print("       ΛΞTHERBØT SYSTEM READY")
    print("================================")
    print("Database  : OK (existing data preserved)")
    print("Voice Log : OK")
    print("Level     : OK (negative balance enabled)")
    print("Economy   : OK (AETH Cash Global)")
    print("Shop      : OK (5 Items + Auto Expiry)")
    print("Extras    : OK (Quest, Games, Ticket, Giveaway, Voice, Role, RPG)")
    print("DevCheck  : READY (!devcheck)")
    print("TrialCtrl : READY (!trialpanel / !joinlogs — DM Dev Only)")
    print("Moderation: OK")
    print("AutoDetect: CONFIGURABLE")
    print("Developer : OWNER ID ONLY")
    print("================================")

    bot.run(TOKEN)
