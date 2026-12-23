"""
Transaction orchestration, fencing-aware per-guild delivery dispatcher, and
graceful background outbox worker for ΛΞTHERBØT Donation Nexus V2.1.

Delivery Guarantee:
- AT-LEAST-ONCE delivery (NOT exactly-once). Discord POST message API does not offer
  idempotency keys across retries after network timeouts or crashes.
- Transaction ID is rendered in every embed as a visual reference so admins can spot
  possible duplicate deliveries after transient timeouts.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import socket
import uuid
from typing import Any, Callable

from .database import DEFAULT_LOCK_TIMEOUT_SECONDS, DatabaseClosedError, DonationDatabase
from .renderer import format_idr, render_donation_card_png

logger = logging.getLogger("aetherbot.donation")


def _new_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def is_permanent_discord_error(err: BaseException) -> bool:
    """
    Distinguish permanent Discord channel/permission failures (403/404) from
    transient failures (timeouts, 429, 5xx, network errors).
    """
    cls_name = type(err).__name__
    if cls_name in ("Forbidden", "NotFound"):
        return True
    status = getattr(err, "status", None)
    if status in (403, 404):
        return True
    return False


class _ActiveDeliveryState:
    __slots__ = ("delivery_id", "claim_token", "entered_sender", "lease_lost", "task")

    def __init__(self, delivery_id: int, claim_token: str, task: asyncio.Task | None = None):
        self.delivery_id = int(delivery_id)
        self.claim_token = str(claim_token)
        self.entered_sender = False
        self.lease_lost = False
        self.task = task


class DonationProcessor:
    def __init__(
        self,
        db: DonationDatabase,
        discord_sender: Callable[..., Any] | None = None,
        renderer: Callable[[dict[str, Any], str], bytes] | None = None,
        worker_id: str | None = None,
        lease_seconds: int = DEFAULT_LOCK_TIMEOUT_SECONDS,
    ):
        self.db = db
        self.discord_sender = discord_sender
        self.renderer = renderer or render_donation_card_png
        self.worker_id = worker_id or _new_worker_id()
        self.lease_seconds = max(10, int(lease_seconds))
        self._accepting_claims = True
        self._close_db_when_idle = False
        self._active: dict[int, _ActiveDeliveryState] = {}

    def begin_shutdown(self) -> None:
        """Stop claiming any new deliveries while allowing in-flight sends to finish."""
        self._accepting_claims = False

    def request_close_when_idle(self) -> bool:
        """
        V22-LOW-01: Mark DB closing so no new connections reopen silently.
        Close immediately if active_count()==0; otherwise defer until the last
        active delivery task finishes its finally block.
        Returns True if DB was closed immediately, False if deferred.
        """
        self._accepting_claims = False
        self._close_db_when_idle = True
        self.db.begin_close()
        if self.active_count() == 0 and not self.db.is_closed():
            self.db.close()
            return True
        return False

    def cancel_pre_send_tasks(self) -> int:
        """Cancel ONLY active tasks that have NOT yet entered discord_sender."""
        cancelled = 0
        for st in list(self._active.values()):
            if not st.entered_sender and st.task is not None and not st.task.done():
                st.task.cancel()
                cancelled += 1
        return cancelled

    def active_count(self) -> int:
        return len(self._active)

    async def wait_active(self, timeout: float = 15.0) -> int:
        """Wait for currently active delivery tasks up to timeout. Returns remaining active count."""
        tasks = [st.task for st in self._active.values() if st.task is not None and not st.task.done()]
        if tasks:
            try:
                await asyncio.wait(tasks, timeout=max(0.1, float(timeout)))
            except Exception as err:
                logger.warning("Error waiting for active donation deliveries: %s", err)
        return len([st for st in self._active.values() if st.task is not None and not st.task.done()])

    def release_safe_pre_send_leases(self) -> int:
        """
        Release leases ONLY for deliveries that have NOT yet entered discord_sender.
        Deliveries already inside discord_sender keep their lease so stale-lease timeout
        handles crash/timeout recovery safely without premature double-send.
        """
        released = 0
        for did, st in list(self._active.items()):
            if not st.entered_sender:
                try:
                    if self.db.release_delivery_lease(st.delivery_id, st.claim_token):
                        released += 1
                except Exception as err:
                    logger.warning("Failed releasing pre-send lease for delivery %s: %s", did, err)
        return released

    async def process_transaction(
        self,
        tx: dict[str, Any],
        enqueue_only: bool = False,
        target_channels: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Atomically store transaction + outbox mirror + per-guild delivery snapshot.
        If enqueue_only=True or no discord_sender is attached, leaves deliveries 'pending'.
        """
        provider = str(tx["provider"]).lower()
        tx_id = str(tx["transaction_id"])

        inserted, saved = self.db.insert_transaction_once(
            tx,
            enqueue_outbox=True,
            target_channels=target_channels,
        )
        if not inserted:
            return {
                "status": "duplicate",
                "inserted": False,
                "transaction": saved,
                "notification_status": saved.get("notification_status", "duplicate"),
            }

        states = self.db.get_provider_states()
        if not states.get(provider, {"enabled": 1}).get("enabled", 1):
            self.db.mark_deliveries_skipped_for_tx(provider, tx_id, reason="provider_disabled")
            saved["notification_status"] = "skipped"
            return {
                "status": "stored_disabled",
                "inserted": True,
                "transaction": saved,
                "notification_status": "skipped",
            }

        if enqueue_only or self.discord_sender is None or not self._accepting_claims:
            saved["notification_status"] = "pending"
            return {
                "status": "queued",
                "inserted": True,
                "transaction": saved,
                "notification_status": "pending",
            }

        return await self.dispatch_transaction_deliveries(provider, tx_id)

    async def dispatch_transaction_deliveries(self, provider: str, transaction_id: str) -> dict[str, Any]:
        """Claim and dispatch all currently ready deliveries for a single transaction."""
        summary = {"processed": 0, "sent": 0, "failed": 0, "retry_pending": 0, "lease_lost": 0}
        while self._accepting_claims:
            claimed = self.db.claim_next_delivery(
                self.worker_id,
                provider=provider,
                transaction_id=transaction_id,
                lock_timeout_seconds=self.lease_seconds,
            )
            if claimed is None:
                break
            summary["processed"] += 1
            res = await self._send_claimed_delivery(claimed)
            st = res.get("delivery_status")
            if st == "sent":
                summary["sent"] += 1
            elif st == "failed":
                summary["failed"] += 1
            elif st == "lease_lost":
                summary["lease_lost"] += 1
            else:
                summary["retry_pending"] += 1

        if summary["processed"] == 0:
            return {"status": "queued_or_already_sent", "inserted": True, "summary": summary, "notification_status": "pending"}
        if summary["failed"] > 0 and summary["sent"] > 0:
            notif = "partial_failed"
        elif summary["sent"] > 0 and summary["retry_pending"] == 0 and summary["failed"] == 0:
            notif = "sent"
        elif summary["failed"] > 0:
            notif = "discord_failed"
        else:
            notif = "retry_pending"
        return {"status": "ok" if summary["sent"] > 0 else "send_failed", "inserted": True, "summary": summary, "notification_status": notif}

    async def flush_pending_deliveries(self, limit: int = 20, max_concurrency: int = 2) -> dict[str, int]:
        """Bounded one-shot drain of ready 'pending' or expired 'processing' deliveries."""
        summary = {"processed": 0, "sent": 0, "failed": 0, "retry_pending": 0, "lease_lost": 0}
        if self.discord_sender is None or not self._accepting_claims:
            return summary

        safe_limit = max(1, min(int(limit), 100))
        safe_conc = max(1, min(int(max_concurrency), 4))
        sem = asyncio.Semaphore(safe_conc)
        tasks: list[asyncio.Task] = []

        async def _run_one(claimed_item: dict[str, Any]) -> dict[str, Any]:
            async with sem:
                return await self._send_claimed_delivery(claimed_item)

        for _ in range(safe_limit):
            if not self._accepting_claims:
                break
            claimed = self.db.claim_next_delivery(
                self.worker_id,
                lock_timeout_seconds=self.lease_seconds,
            )
            if claimed is None:
                break
            summary["processed"] += 1
            t = asyncio.create_task(_run_one(claimed))
            did = int(claimed["delivery"]["id"])
            self._active[did] = _ActiveDeliveryState(did, claimed["claim_token"], task=t)
            tasks.append(t)

        if tasks:
            # V22-MED-01: Shield child delivery tasks so parent _loop_task cancellation
            # cannot propagate CancelledError into in-flight discord_sender calls.
            results = await asyncio.gather(*(asyncio.shield(t) for t in tasks), return_exceptions=True)
            for res in results:
                if isinstance(res, Exception):
                    logger.warning("Unexpected delivery task error: %s", res)
                    summary["retry_pending"] += 1
                    continue
                st = res.get("delivery_status")
                if st == "sent":
                    summary["sent"] += 1
                elif st == "failed":
                    summary["failed"] += 1
                elif st == "lease_lost":
                    summary["lease_lost"] += 1
                else:
                    summary["retry_pending"] += 1
        return summary

    async def _heartbeat_loop(
        self,
        delivery_id: int,
        claim_token: str,
        stop_event: asyncio.Event,
        state: _ActiveDeliveryState,
    ) -> None:
        interval = max(5.0, self.lease_seconds / 3.0)
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
                return
            except asyncio.TimeoutError:
                try:
                    ok = self.db.renew_delivery_lease(delivery_id, claim_token, extend_seconds=self.lease_seconds)
                    if not ok:
                        state.lease_lost = True
                        logger.warning("Lease renewal rejected for delivery %s (lease_lost=True)", delivery_id)
                        return
                except DatabaseClosedError:
                    logger.info("Heartbeat stopping for delivery %s (database closing)", delivery_id)
                    return
                except Exception as err:
                    logger.warning("Lease renewal DB error for delivery %s: %s", delivery_id, err)

    async def _send_claimed_delivery(self, claimed: dict[str, Any]) -> dict[str, Any]:
        deliv = claimed["delivery"]
        tx = claimed["transaction"]
        claim_token = str(claimed["claim_token"])
        delivery_id = int(deliv["id"])
        provider = str(tx["provider"]).lower()
        tx_id = str(tx["transaction_id"])
        theme = str(deliv.get("card_theme") or "obsidian_violet")

        state = self._active.get(delivery_id)
        if state is None:
            state = _ActiveDeliveryState(delivery_id, claim_token, task=asyncio.current_task())
            self._active[delivery_id] = state

        stop_hb = asyncio.Event()
        hb_task = asyncio.create_task(self._heartbeat_loop(delivery_id, claim_token, stop_hb, state))

        try:
            png_bytes: bytes | None = None
            try:
                png_bytes = await asyncio.to_thread(self.renderer, tx, theme)
            except Exception as err:
                logger.warning("Donation PNG render failed for %s:%s (guild %s): %s", provider, tx_id, deliv["guild_id"], err)

            # V21-MED-01: Abort BEFORE calling discord_sender if lease was lost during render
            if state.lease_lost:
                logger.warning(
                    "Delivery %s (%s:%s guild=%s) lost lease during render; aborting before discord_sender.",
                    delivery_id, provider, tx_id, deliv["guild_id"],
                )
                return {"status": "lease_lost", "delivery_status": "lease_lost"}

            # If shutdown started before external send, release lease safely without sending
            if not self._accepting_claims:
                try:
                    self.db.release_delivery_lease(delivery_id, claim_token)
                except Exception as err:
                    logger.warning("Failed releasing pre-send shutdown lease %s: %s", delivery_id, err)
                return {"status": "cancelled_pre_send", "delivery_status": "pending"}

            # Final atomic claim_token validation/renewal immediately before calling discord_sender
            try:
                still_owned = self.db.renew_delivery_lease(delivery_id, claim_token, extend_seconds=self.lease_seconds)
            except DatabaseClosedError:
                logger.warning("Database closing before discord_sender for delivery %s; aborting send.", delivery_id)
                return {"status": "db_closing", "delivery_status": "pending"}

            if not still_owned:
                state.lease_lost = True
                logger.warning(
                    "Delivery %s (%s:%s guild=%s) final pre-send claim_token check failed; aborting discord_sender.",
                    delivery_id, provider, tx_id, deliv["guild_id"],
                )
                return {"status": "lease_lost", "delivery_status": "lease_lost"}

            # Mark that we are entering the external side-effect boundary
            state.entered_sender = True
            res = self.discord_sender(tx, deliv, png_bytes)
            if asyncio.iscoroutine(res):
                res = await res
            discord_msg_id = str(res) if res is not None else None

            updated = self.db.mark_delivery_sent(
                delivery_id=delivery_id,
                claim_token=claim_token,
                provider=provider,
                transaction_id=tx_id,
                discord_message_id=discord_msg_id,
            )
            if not updated:
                logger.warning(
                    "Delivery %s (%s:%s guild=%s) succeeded on Discord but lease was lost before mark_sent!",
                    delivery_id, provider, tx_id, deliv["guild_id"],
                )
                return {"status": "lease_lost", "delivery_status": "lease_lost", "discord_message_id": discord_msg_id}

            return {"status": "ok", "delivery_status": "sent", "discord_message_id": discord_msg_id}

        except asyncio.CancelledError:
            # Do NOT release lease if we already entered discord_sender (might have succeeded remotely)
            if not state.entered_sender:
                try:
                    self.db.release_delivery_lease(delivery_id, claim_token)
                except Exception as err:
                    logger.warning("Failed releasing cancelled pre-send lease %s: %s", delivery_id, err)
            raise
        except DatabaseClosedError:
            logger.warning("Delivery %s hit DatabaseClosedError after send; leaving stale lease for recovery.", delivery_id)
            return {"status": "db_closing", "delivery_status": "lease_lost"}
        except Exception as err:
            permanent = is_permanent_discord_error(err)
            fail_info = self.db.mark_delivery_failed(
                delivery_id=delivery_id,
                claim_token=claim_token,
                provider=provider,
                transaction_id=tx_id,
                error_text=str(err),
                permanent=permanent,
            )
            if not fail_info.get("updated", True):
                logger.warning("Delivery %s lease lost before mark_failed; status NOT overwritten.", delivery_id)
                return {"status": "lease_lost", "delivery_status": "lease_lost"}
            logger.warning(
                "Delivery %s (%s:%s guild=%s) failed (%s, attempt %s/%s): %s",
                delivery_id, provider, tx_id, deliv["guild_id"],
                fail_info.get("error_type"), fail_info.get("attempts"), fail_info.get("max_attempts"), err,
            )
            return {
                "status": "send_failed",
                "delivery_status": fail_info["status"],
                "error_type": fail_info.get("error_type"),
                "attempts": fail_info.get("attempts"),
            }
        finally:
            stop_hb.set()
            hb_task.cancel()
            try:
                await hb_task
            except (asyncio.CancelledError, Exception):
                pass
            self._active.pop(delivery_id, None)
            # V22-LOW-01: Idempotent deferred close once the very last active task exits
            if self._close_db_when_idle and self.active_count() == 0 and not self.db.is_closed():
                try:
                    self.db.close()
                    logger.info("Deferred DonationDatabase.close() completed after last active delivery exited.")
                except Exception as err:
                    logger.warning("Deferred DonationDatabase.close() error: %s", err)


class DonationOutboxWorker:
    """
    Bounded periodic outbox worker running inside the Discord bot process (V2-MED-03).
    - Controlled interval via asyncio.Event (no busy loop, no provider polling).
    - Bounded batch size and concurrency.
    - Graceful stop without releasing leases of active in-flight Discord sends.
    """

    def __init__(
        self,
        processor: DonationProcessor,
        interval_seconds: float = 15.0,
        batch_limit: int = 10,
        max_concurrency: int = 2,
    ):
        self.processor = processor
        self.interval_seconds = max(5.0, float(interval_seconds))
        self.batch_limit = max(1, min(int(batch_limit), 50))
        self.max_concurrency = max(1, min(int(max_concurrency), 4))
        self._stop_event = asyncio.Event()
        self._loop_task: asyncio.Task | None = None
        self._started = False

    def start(self) -> None:
        if self._started and self._loop_task is not None and not self._loop_task.done():
            return
        self._stop_event.clear()
        self._started = True
        self._loop_task = asyncio.create_task(self._run_loop(), name="donation-outbox-worker")
        logger.info(
            "DonationOutboxWorker started (worker_id=%s, interval=%.1fs, batch=%d, conc=%d)",
            self.processor.worker_id, self.interval_seconds, self.batch_limit, self.max_concurrency,
        )

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.processor.flush_pending_deliveries(
                    limit=self.batch_limit,
                    max_concurrency=self.max_concurrency,
                )
            except asyncio.CancelledError:
                break
            except Exception as err:
                logger.warning("DonationOutboxWorker tick error: %s", err)

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.interval_seconds)
                break
            except asyncio.TimeoutError:
                continue

    async def stop(self, timeout: float = 15.0) -> int:
        """
        Graceful shutdown sequence (V2.3):
        1. Stop claiming new deliveries & signal idle loop to exit.
        2. Wait for active in-flight deliveries up to timeout.
        3. Cancel ONLY pre-send tasks (not yet entered discord_sender) & release their leases.
        4. Cancel _loop_task ONLY when remaining == 0 so in-flight sends are never interrupted.
        Returns remaining active delivery count so caller can defer db.close() if > 0.
        """
        self.processor.begin_shutdown()
        self._stop_event.set()
        remaining = await self.processor.wait_active(timeout=timeout)
        cancelled_pre = self.processor.cancel_pre_send_tasks()
        released = self.processor.release_safe_pre_send_leases()
        if remaining == 0 and self._loop_task is not None and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            except Exception as err:
                logger.warning("DonationOutboxWorker loop shutdown error: %s", err)
        elif remaining > 0:
            logger.warning(
                "DonationOutboxWorker timeout with %d in-flight delivery task(s); NOT cancelling _loop_task.",
                remaining,
            )
        self._started = False
        logger.info(
            "DonationOutboxWorker stopped (remaining_active=%d, pre_send_cancelled=%d, pre_send_leases_released=%d)",
            remaining, cancelled_pre, released,
        )
        return remaining


def build_discord_donation_embed(tx: dict[str, Any], has_image: bool = False) -> Any:
    import discord

    tier = str(tx.get("tier") or "Bronze")
    color_map = {
        "Bronze": 0xCD7F32,
        "Silver": 0xCBD5E1,
        "Gold": 0xF5C542,
        "Diamond": 0x38BDF8,
        "Celestial": 0xA855F7,
    }
    prov_label = "SociaBuzz TRIBE" if str(tx.get("provider")).lower() == "sociabuzz" else "Saweria"
    is_test = bool(tx.get("is_test")) or str(tx.get("source")) == "internal_test"
    prefix = "🧪 [TEST] " if is_test else "💎 "
    emb = discord.Embed(
        title=f"{prefix}DONATION NEXUS • {tier.upper()}",
        description=f"**{tx.get('supporter_name', 'Anonymous')}** mendukung sebesar **{format_idr(int(tx.get('amount') or 0))}**!",
        color=color_map.get(tier, 0x8B5CF6),
    )
    msg = str(tx.get("message") or "").strip()
    if msg:
        emb.add_field(name="Pesan", value=msg[:500], inline=False)
    emb.add_field(name="Provider", value=prov_label, inline=True)
    emb.add_field(name="ID Transaksi", value=f"`{tx.get('transaction_id', '-')}`", inline=True)
    if has_image:
        emb.set_image(url="attachment://donation_card.png")
    emb.set_footer(text="ΛΞTHERBØT • Donation Nexus (Ref ID di atas untuk cek duplikasi)")
    return emb


async def send_single_delivery_to_discord(
    bot_instance: Any,
    tx: dict[str, Any],
    delivery: dict[str, Any],
    png_bytes: bytes | None,
) -> str | None:
    """Send ONE delivery target (guild_id, channel_id) and return its Discord message ID."""
    import discord

    cid = int(delivery["channel_id"])
    ch = bot_instance.get_channel(cid)
    if ch is None:
        ch = await bot_instance.fetch_channel(cid)
    emb = build_discord_donation_embed(tx, has_image=png_bytes is not None)
    if png_bytes is not None:
        sent = await ch.send(embed=emb, file=discord.File(io.BytesIO(png_bytes), filename="donation_card.png"))
    else:
        sent = await ch.send(embed=emb)
    return str(sent.id) if sent is not None else None
