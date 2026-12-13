from core import *  # noqa: F401, F403
import community  # noqa: F401
import economy_games  # noqa: F401
import admin  # noqa: F401
import events  # noqa: F401


# =========================================
# HIDDEN SHORT ALIASES & SMART AUTO-DETECT
# =========================================

SHORT_COMMAND_ALIASES = {
    # Help & Hub
    "h": "help",
    "m": "menu",
    "db": "menu",
    # Profile & Voice
    "p": "profile",
    "prof": "profile",
    "vt": "voicetime",
    "vc": "voicetime",
    "lb": "leaderboard",
    "top": "leaderboard",
    "lr": "levelreward",
    # Economy
    "ec": "economy",
    "b": "balance",
    "bal": "balance",
    "d": "daily",
    "w": "work",
    "q": "quest",
    "dp": "deposit",
    "dep": "deposit",
    "wd": "withdraw",
    "s": "send",
    "tf": "send",
    "rc": "richest",
    "tx": "transactions",
    "gs": "gamestats",
    # Shop
    "sh": "shop",
    "by": "buy",
    "i": "inventory",
    "inv": "inventory",
    # Mini Games & RPG
    "cf": "coinflip",
    "dc": "dice",
    "rl": "roulette",
    "sl": "slot",
    "bj": "blackjack",
    "du": "duel",
    "tr": "trivia",
    "dr": "drop",
    "bt": "battle",
    "ht": "battle",
    "wr": "war",
    "rp": "rpg",
    "pt": "pet",
    # Couple
    "rn": "rings",
    "mr": "marry",
    "ur": "upgradering",
    "dv": "divorce",
    # Community & Server
    "tk": "ticket",
    "tka": "ticketadmin",
    "wc": "welcome",
    "gb": "goodbye",
    "tv": "tempvoice",
    "rpl": "rolepanel",
    "pl": "poll",
    "plc": "pollclose",
    "sg": "suggest",
    "bd": "birthday",
    "ss": "serverstats",
    # Admin / Dev
    "ea": "econadmin",
    "sa": "shopadmin",
    "ad": "autodetect",
    "ds": "devsettings",
    "ms": "modstats",
    "st": "strikes",
    "mh": "modhistory",
    "rs": "resetstrike",
    "rlb": "resetleaderboard",
    "rb": "remotebots",
    "bl": "blacklistserver",
    "ubl": "unblacklistserver",
}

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
    "spin": "slot", "putar": "slot", "mesin": "slot",
    "kartu": "blackjack",
    "kuis": "trivia", "tebak": "trivia",
    "lawan": "battle", "monster": "battle", "serang": "battle", "berburu": "battle",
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
    "econadmin", "shopadmin", "ticketadmin", "suggestadmin",
    "announceupdate", "dev", "devsettings", "settime", "addtime", "setlevel",
    "blacklistserver", "unblacklistserver", "blacklistlist",
    "remotebots", "resetleaderboard", "resetstrike",
    "gstart", "gend", "greroll", "divorce", "autodetect",
    "stylechannels", "updatechannel", "modstats", "modhistory",
}


def register_hidden_short_aliases(bot_instance: commands.Bot):
    for alias, target_name in SHORT_COMMAND_ALIASES.items():
        if alias in bot_instance.all_commands:
            continue
        cmd = bot_instance.get_command(target_name)
        if cmd is not None:
            bot_instance.all_commands[alias] = cmd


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


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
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
                        try:
                            await bot.invoke(new_ctx)
                        except commands.CommandError as inner_err:
                            await on_command_error(new_ctx, inner_err)
                        return
        return

    if isinstance(error, commands.CheckFailure):
        if ctx.command and ctx.command.name.casefold() in {
            "dev", "devsettings", "settime", "addtime", "setlevel",
            "modstats", "strikes", "modhistory", "resetstrike",
            "announceupdate", "resetleaderboard"
        }:
            await developer_denied(ctx)
        return

    if isinstance(error, commands.MissingRequiredArgument):
        return await ctx.send(
            "Argumen belum lengkap. Periksa format perintah."
        )

    if isinstance(error, commands.BadArgument):
        return await ctx.send(
            "Format input tidak valid."
        )

    logger.exception("Unhandled command error: %s", error)
    await ctx.send(
        "Terjadi kesalahan saat menjalankan perintah."
    )


# =========================================
# START ΛΞTHERBØT
# =========================================

if __name__ == "__main__":
    init_database()
    load_blacklisted_guilds_cache()
    register_hidden_short_aliases(bot)

    print("================================")
    print("       ΛΞTHERBØT SYSTEM READY")
    print("================================")
    print("Database  : OK (existing data preserved)")
    print("Voice Log : OK")
    print("Level     : OK (negative balance enabled)")
    print("Economy   : OK (AETH Cash Global)")
    print("Shop      : OK (5 Items + Auto Expiry)")
    print("Extras    : OK (Quest, Duel, LevelReward, Ticket, Giveaway, TempVoice, RolePanel, AFK, Stats, Suggest, Birthday, Poll, Drop, Trivia, Couple, RPG/Pet/War)")
    print("Moderation: OK")
    print("AutoDetect: CONFIGURABLE")
    print("Developer : OWNER ID ONLY")
    print("================================")

    bot.run(TOKEN)
