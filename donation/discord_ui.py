"""
Discord slash commands (/donation, /donationadmin), persistent views, and
graceful background outbox worker wiring for ΛΞTHERBØT Donation Nexus V2.1.

- All sensitive operations check OWNER_USER_ID or Administrator permission.
- Auto-flush worker starts once on_ready and stops gracefully on bot.close().
- Per-guild delivery tracking surfaced via /donationadmin queue & /donationadmin detail.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import discord
from discord import app_commands

from .database import get_donation_db
from .processor import (
    DonationOutboxWorker,
    DonationProcessor,
    send_single_delivery_to_discord,
)
from .providers import SOCIABUZZ_INTEGRATION_STATUS, build_internal_test_transaction
from .renderer import CARD_THEMES, format_idr, render_donation_card_png

logger = logging.getLogger("aetherbot.donation.ui")

_ACTIVE_WORKER: DonationOutboxWorker | None = None
_ACTIVE_PROCESSOR: DonationProcessor | None = None


def _get_shared_processor(bot_instance: Any) -> DonationProcessor:
    """Return the single shared DonationProcessor tracked by _ACTIVE_WORKER (V21-LOW-02)."""
    global _ACTIVE_PROCESSOR, _ACTIVE_WORKER
    if _ACTIVE_PROCESSOR is None:
        db = get_donation_db()
        _ACTIVE_PROCESSOR = DonationProcessor(
            db,
            discord_sender=lambda tx, deliv, png: send_single_delivery_to_discord(bot_instance, tx, deliv, png),
            renderer=render_donation_card_png,
        )
    if _ACTIVE_WORKER is None:
        _ACTIVE_WORKER = DonationOutboxWorker(
            _ACTIVE_PROCESSOR,
            interval_seconds=float(os.getenv("DONATION_OUTBOX_INTERVAL_SECONDS", "15") or 15),
            batch_limit=int(os.getenv("DONATION_OUTBOX_BATCH_LIMIT", "10") or 10),
            max_concurrency=int(os.getenv("DONATION_OUTBOX_CONCURRENCY", "2") or 2),
        )
    return _ACTIVE_PROCESSOR


def _is_donation_admin(interaction: discord.Interaction, owner_user_id: str) -> bool:
    if str(interaction.user.id) == str(owner_user_id):
        return True
    perms = getattr(interaction, "permissions", None)
    return bool(perms and perms.administrator)


def _resolve_guild_support_url(guild: discord.Guild | None) -> str:
    db = get_donation_db()
    if guild is not None:
        gcfg = db.get_guild_settings(guild.id)
        db_url = str(gcfg.get("support_url") or "").strip()
        if db_url.startswith(("https://", "http://")):
            return db_url
    env_url = os.getenv("DONATION_SUPPORT_URL", "").strip()
    return env_url if env_url.startswith(("https://", "http://")) else ""


def _build_dashboard_embed(guild: discord.Guild | None, tab: str = "overview") -> discord.Embed:
    db = get_donation_db()
    stats = db.get_summary_stats()
    gcfg = db.get_guild_settings(guild.id if guild else "0")

    goal_target = max(1, int(gcfg.get("goal_target") or 1000000))
    goal_title = str(gcfg.get("goal_title") or "Server & Development Fund")
    pct = min(100.0, (stats["total_amount"] / goal_target) * 100.0)
    filled = int(round(pct / 10))
    bar = "🟣" * filled + "⬛" * (10 - filled)

    emb = discord.Embed(title="💎 ΛΞTHERBØT • DONATION NEXUS", color=0x8B5CF6)
    if tab == "leaderboard":
        lb = db.get_leaderboard(10)
        lines = [
            f"**#{i}** **{r['supporter_name']}** — **{format_idr(r['total_amount'])}** *({r['tx_count']}×)*"
            for i, r in enumerate(lb, start=1)
        ] or ["Belum ada donasi tercatat."]
        emb.description = "### 🏆 Donation Leaderboard\n" + "\n".join(lines)
    elif tab == "history":
        latest = db.get_latest_transactions(10, include_test=False)
        lines = [
            f"• **{r['supporter_name']}** — **{format_idr(r['amount'])}** via `{r['provider'].upper()}`"
            for r in latest
        ] or ["Belum ada riwayat donasi."]
        emb.description = "### 📜 Donation History\n" + "\n".join(lines)
    else:
        latest = db.get_latest_transactions(3, include_test=False)
        latest_txt = "\n".join(
            f"• **{r['supporter_name']}** — `{format_idr(r['amount'])}` *({r['tier']})*"
            for r in latest
        ) or "*Belum ada supporter terbaru.*"
        emb.add_field(name="Total Donasi", value=f"**{format_idr(stats['total_amount'])}**", inline=True)
        emb.add_field(name="Total Supporter", value=f"**{stats['supporter_count']}**", inline=True)
        emb.add_field(name="Total Transaksi", value=f"**{stats['tx_count']}**", inline=True)
        emb.add_field(name="Latest Supporters", value=latest_txt, inline=False)
        emb.add_field(
            name=f"Donation Goal • {goal_title}",
            value=f"{bar} **{pct:.1f}%**\n`{format_idr(stats['total_amount'])}` / `{format_idr(goal_target)}`",
            inline=False,
        )

    if guild and guild.icon:
        emb.set_thumbnail(url=guild.icon.url)
    emb.set_footer(text="ΛΞTHERBØT • Donation Nexus (Visual Tier Only)")
    return emb


class DonationDashboardView(discord.ui.View):
    def __init__(self, support_url: str = ""):
        super().__init__(timeout=None)
        if support_url.startswith(("https://", "http://")):
            self.add_item(discord.ui.Button(label="Support Developer", style=discord.ButtonStyle.link, url=support_url, emoji="💜"))

    async def _switch_tab(self, interaction: discord.Interaction, tab: str):
        url = _resolve_guild_support_url(interaction.guild)
        view = DonationDashboardView(url)
        await interaction.response.edit_message(embed=_build_dashboard_embed(interaction.guild, tab), view=view)

    @discord.ui.button(label="Overview", style=discord.ButtonStyle.primary, custom_id="aether:don:tab:overview", row=0)
    async def btn_overview(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch_tab(interaction, "overview")

    @discord.ui.button(label="Leaderboard", style=discord.ButtonStyle.secondary, custom_id="aether:don:tab:leaderboard", row=0)
    async def btn_lb(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch_tab(interaction, "leaderboard")

    @discord.ui.button(label="History", style=discord.ButtonStyle.secondary, custom_id="aether:don:tab:history", row=0)
    async def btn_history(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._switch_tab(interaction, "history")


def _build_admin_embed(guild: discord.Guild) -> discord.Embed:
    db = get_donation_db()
    stats = db.get_summary_stats()
    states = db.get_provider_states()
    deliv = db.get_delivery_stats()["counts"]
    gcfg = db.get_guild_settings(guild.id)

    ch_txt = f"<#{gcfg['channel_id']}>" if gcfg.get("channel_id") else "*Belum diatur*"
    saw_ok = "🟢 ON" if states.get("saweria", {}).get("enabled", 1) else "🔴 OFF"
    sb_ok = "🟢 ON" if states.get("sociabuzz", {}).get("enabled", 1) else "🔴 OFF"
    saw_key = "✅ Terpasang" if os.getenv("SAWERIA_STREAM_KEY", "").strip() else "⚠️ Kosong"
    sb_key = "✅ Terpasang" if os.getenv("SOCIABUZZ_WEBHOOK_TOKEN", "").strip() else "⚠️ Kosong"
    sb_hdr = "✅ Terpasang" if os.getenv("SOCIABUZZ_TOKEN_HEADER", "").strip() else "⚠️ Kosong"

    emb = discord.Embed(title="⚙️ DONATION NEXUS V2.3 • ADMIN PANEL", color=0xF5C542)
    emb.add_field(name="Notification Channel", value=ch_txt, inline=True)
    emb.add_field(name="Card Theme", value=f"`{gcfg.get('card_theme', 'obsidian_violet')}`", inline=True)
    emb.add_field(name="Stats (Real / Test)", value=f"**{stats['tx_count']}** / `{stats['test_count']}`", inline=True)
    emb.add_field(
        name="Delivery Queue (Per Guild)",
        value=(
            f"Pending: `{deliv['pending']}` | Processing: `{deliv['processing']}` | "
            f"Sent: `{deliv['sent']}` | Failed: `{deliv['failed']}` | Skipped: `{deliv['skipped']}`"
        ),
        inline=False,
    )
    emb.add_field(
        name="Provider Status",
        value=(
            f"• **Saweria:** {saw_ok} | Secret: {saw_key}\n"
            f"• **SociaBuzz TRIBE:** {sb_ok} | Status: **{SOCIABUZZ_INTEGRATION_STATUS}** | Secret: {sb_key} | Header: {sb_hdr}"
        ),
        inline=False,
    )
    emb.add_field(
        name="Webhook Endpoints",
        value="`POST /webhook/saweria`\n`POST /webhook/sociabuzz`\n`GET /health`",
        inline=False,
    )
    emb.set_footer(text="At-least-once delivery • Secrets disembunyikan di env var")
    return emb


def _attach_outbox_worker_lifecycle(bot_instance: Any) -> None:
    """
    Wire bounded background DonationOutboxWorker & shared DonationProcessor to bot lifecycle
    (V2-MED-03, V21-LOW-01, V21-LOW-02) without requiring edits to main.py.
    """
    if getattr(bot_instance, "_donation_worker_hooked", False):
        return
    bot_instance._donation_worker_hooked = True

    db = get_donation_db()
    _get_shared_processor(bot_instance)
    worker = _ACTIVE_WORKER

    async def _on_ready_start_worker():
        if worker is not None:
            worker.start()

    if hasattr(bot_instance, "add_listener"):
        bot_instance.add_listener(_on_ready_start_worker, "on_ready")

    orig_close = getattr(bot_instance, "close", None)
    if callable(orig_close):
        async def _wrapped_close():
            db.begin_close()
            remaining = 0
            try:
                if worker is not None:
                    remaining = await worker.stop(timeout=15.0)
            except Exception as err:
                logger.warning("Error stopping DonationOutboxWorker during bot close: %s", err)
                remaining = _ACTIVE_PROCESSOR.active_count() if _ACTIVE_PROCESSOR else 0
            proc = _ACTIVE_PROCESSOR
            if proc is not None:
                closed_now = proc.request_close_when_idle()
                if not closed_now:
                    logger.warning(
                        "Deferring DonationDatabase.close() until %d active task(s) finish; finalizer armed.",
                        max(remaining, proc.active_count()),
                    )
            elif remaining == 0:
                try:
                    db.close()
                except Exception as err:
                    logger.warning("Error closing DonationDatabase during bot close: %s", err)
            await orig_close()

        bot_instance.close = _wrapped_close


def register_donation_commands(bot_instance: Any, owner_user_id: str) -> None:
    """Register /donation, /donationadmin, persistent DonationDashboardView, and outbox worker."""
    db = get_donation_db()
    bot_instance.add_view(DonationDashboardView(""))
    _attach_outbox_worker_lifecycle(bot_instance)

    tree = bot_instance.tree

    @tree.command(name="donation", description="Lihat dashboard Donation Nexus, leaderboard, dan target donasi")
    async def slash_donation(interaction: discord.Interaction):
        url = _resolve_guild_support_url(interaction.guild)
        await interaction.response.send_message(
            embed=_build_dashboard_embed(interaction.guild, "overview"),
            view=DonationDashboardView(url),
        )

    admin_group = app_commands.Group(
        name="donationadmin",
        description="[Admin] Kelola Donation Nexus, delivery per guild, channel, provider & tes notifikasi",
        default_permissions=discord.Permissions(administrator=True),
    )

    @admin_group.command(name="panel", description="Tampilkan status, delivery queue & statistik admin Donation Nexus")
    async def slash_da_panel(interaction: discord.Interaction):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        await interaction.response.send_message(embed=_build_admin_embed(interaction.guild), ephemeral=True)

    @admin_group.command(name="channel", description="Atur channel notifikasi donasi")
    async def slash_da_channel(interaction: discord.Interaction, channel: discord.TextChannel):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        db.upsert_guild_settings(interaction.guild.id, channel_id=str(channel.id))
        await interaction.response.send_message(f"✅ Channel notifikasi donasi diatur ke {channel.mention}.", ephemeral=True)

    @admin_group.command(name="supporturl", description="Atur URL tombol Support Developer khusus server ini")
    async def slash_da_supporturl(interaction: discord.Interaction, url: str):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        clean = url.strip()
        if not clean.startswith(("https://", "http://")):
            return await interaction.response.send_message("❌ URL harus diawali `https://` atau `http://`.", ephemeral=True)
        db.upsert_guild_settings(interaction.guild.id, support_url=clean)
        await interaction.response.send_message("✅ Support URL server berhasil diperbarui.", ephemeral=True)

    @admin_group.command(name="provider", description="Aktifkan atau nonaktifkan notifikasi provider")
    @app_commands.choices(
        nama=[
            app_commands.Choice(name="Saweria", value="saweria"),
            app_commands.Choice(name="SociaBuzz TRIBE", value="sociabuzz"),
        ],
        status=[
            app_commands.Choice(name="Enable", value="on"),
            app_commands.Choice(name="Disable", value="off"),
        ],
    )
    async def slash_da_provider(interaction: discord.Interaction, nama: str, status: str):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        db.set_provider_enabled(nama, status == "on")
        extra = f" (Status integrasi: **{SOCIABUZZ_INTEGRATION_STATUS}**)" if nama == "sociabuzz" else ""
        await interaction.response.send_message(
            f"✅ Provider **{nama.upper()}** diatur ke **{'ENABLE' if status == 'on' else 'DISABLE'}**{extra}.",
            ephemeral=True,
        )

    @admin_group.command(name="theme", description="Ubah tema kartu PNG notifikasi donasi")
    @app_commands.choices(tema=[app_commands.Choice(name=k, value=k) for k in CARD_THEMES.keys()])
    async def slash_da_theme(interaction: discord.Interaction, tema: str):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        db.upsert_guild_settings(interaction.guild.id, card_theme=tema)
        await interaction.response.send_message(f"✅ Tema kartu donasi diatur ke **`{tema}`**.", ephemeral=True)

    @admin_group.command(name="queue", description="Lihat ringkasan antrean delivery per guild")
    async def slash_da_queue(interaction: discord.Interaction):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        st = db.get_delivery_stats()
        c = st["counts"]
        lines = [
            f"Pending: **`{c['pending']}`** | Processing: **`{c['processing']}`** | "
            f"Sent: **`{c['sent']}`** | Failed: **`{c['failed']}`** | Skipped: **`{c['skipped']}`**"
        ]
        if st["failed_items"]:
            lines.append("\n**Delivery Failed Terbaru:**")
            for it in st["failed_items"][:5]:
                err_tag = f"[{it.get('error_type') or 'err'}]"
                lines.append(
                    f"• `{it['provider']}:{it['transaction_id']}` → guild `{it['guild_id']}` "
                    f"({it['attempts']}/{it['max_attempts']}) {err_tag} `{str(it['last_error'] or '-')[:60]}`"
                )
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @admin_group.command(name="detail", description="Lihat detail status delivery per guild (15 terbaru)")
    async def slash_da_detail(interaction: discord.Interaction):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        rows = db.get_guild_delivery_details(limit=15)
        if not rows:
            return await interaction.response.send_message("Belum ada record delivery per guild.", ephemeral=True)
        lines = []
        for r in rows:
            msg_txt = f"msg `{r['discord_message_id']}`" if r.get("discord_message_id") else f"att `{r['attempts']}/{r['max_attempts']}`"
            err_txt = f" ({r['error_type']})" if r.get("error_type") else ""
            lines.append(
                f"• `{r['provider']}:{r['transaction_id']}` → guild `{r['guild_id']}` / <#{r['channel_id']}> : "
                f"**{r['status']}**{err_txt} | {msg_txt}"
            )
        emb = discord.Embed(title="📋 DONATION DELIVERY DETAIL (PER GUILD)", description="\n".join(lines)[:3900], color=0x8B5CF6)
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @admin_group.command(name="retry", description="Retry delivery gagal (dibatasi, tidak mengirim ulang 'sent')")
    async def slash_da_retry(interaction: discord.Interaction, batas: app_commands.Range[int, 1, 50] = 20):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        requeued = db.reset_failed_deliveries_for_retry(max_count=int(batas))
        proc = _get_shared_processor(bot_instance)
        summary = await proc.flush_pending_deliveries(limit=int(batas), max_concurrency=2)
        await interaction.followup.send(
            f"🔁 Requeued `failed`: **`{requeued}`** | Processed: **`{summary['processed']}`** "
            f"(Sent: **`{summary['sent']}`**, Retry: **`{summary['retry_pending']}`**, "
            f"Failed: **`{summary['failed']}`**, LeaseLost: **`{summary['lease_lost']}`**).",
            ephemeral=True,
        )

    @admin_group.command(name="testnotif", description="Kirim notifikasi TEST internal (source='internal_test')")
    async def slash_da_testnotif(interaction: discord.Interaction):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        gcfg = db.get_guild_settings(interaction.guild.id)
        if not gcfg.get("channel_id"):
            return await interaction.followup.send("⚠️ Atur channel dulu dengan `/donationadmin channel`.", ephemeral=True)

        test_tx = build_internal_test_transaction(
            supporter_name=interaction.user.display_name,
            amount=150000,
            provider="saweria",
        )
        proc = _get_shared_processor(bot_instance)
        res = await proc.process_transaction(
            test_tx,
            target_channels=[{
                "guild_id": str(interaction.guild.id),
                "channel_id": str(gcfg["channel_id"]),
                "card_theme": str(gcfg.get("card_theme") or "obsidian_violet"),
            }],
        )
        await interaction.followup.send(
            f"🧪 Test Notification internal selesai — status: **`{res['notification_status']}`** (`source='internal_test'`, tidak masuk statistik produksi).",
            ephemeral=True,
        )

    @admin_group.command(name="testwebhook", description="Cek kesiapan endpoint & secret webhook (tanpa membuka token)")
    async def slash_da_testwebhook(interaction: discord.Interaction):
        if interaction.guild is None or not _is_donation_admin(interaction, owner_user_id):
            return await interaction.response.send_message("⛔ Khusus **Owner** atau **Administrator**.", ephemeral=True)
        await interaction.response.send_message(embed=_build_admin_embed(interaction.guild), ephemeral=True)

    tree.add_command(admin_group)
