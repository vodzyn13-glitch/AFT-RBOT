"""
Standalone lightweight aiohttp webhook gateway for ΛΞTHERBØT Donation Nexus V2.1.

Topology Requirement:
- Runs with shared SQLite WAL ONLY on the same host with local persistent storage.
- NEVER point DONATION_DB_PATH at NFS/SMB/network filesystems.

Shutdown Order (V2-MED-01):
1. Reject new incoming webhook requests (503 Service Unavailable).
2. Stop claiming any new deliveries.
3. Wait for active in-flight deliveries with bounded timeout.
4. Cancel only safe pre-send work (never release leases of active Discord sends).
5. Release leases ONLY with matching claim_token for pre-send items.
6. Shut down bounded ThreadPoolExecutor(wait=True).
7. Close SQLite connection and log any errors explicitly.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from .database import DonationDatabase, get_donation_db
from .processor import DonationProcessor
from .providers import (
    DonationPayloadError,
    ProviderAuthError,
    normalize_saweria_payload,
    normalize_sociabuzz_payload,
)

logger = logging.getLogger("aetherbot.donation.gateway")

MAX_PAYLOAD_BYTES = 64 * 1024  # 64 KB hard limit


def build_gateway_app(
    db: DonationDatabase | None = None,
    processor: DonationProcessor | None = None,
    max_db_workers: int = 2,
    shutdown_wait_seconds: float = 15.0,
):
    from aiohttp import web

    don_db = db or get_donation_db()
    proc = processor or DonationProcessor(don_db)
    db_executor = ThreadPoolExecutor(max_workers=max(1, min(int(max_db_workers), 4)), thread_name_prefix="don-db")
    state = {"accepting_requests": True, "remaining_active": 0}

    async def _persist_tx(tx: dict) -> dict:
        loop = asyncio.get_running_loop()
        # Atomic SQLite insert: transaction + outbox mirror + per-guild delivery snapshot
        inserted, saved = await loop.run_in_executor(db_executor, don_db.insert_transaction_once, tx, True, None)
        if not inserted:
            return {"status": "duplicate", "inserted": False, "transaction": saved}
        # In standalone gateway mode (no discord_sender), leave deliveries 'pending' for bot outbox worker
        if proc.discord_sender is None:
            return {"status": "queued", "inserted": True, "transaction": saved}
        return await proc.dispatch_transaction_deliveries(str(tx["provider"]).lower(), str(tx["transaction_id"]))

    async def _on_shutdown(_app: web.Application) -> None:
        # Step 1 & 2: stop accepting new HTTP requests, block silent DB reopen, stop new claims
        state["accepting_requests"] = False
        proc.begin_shutdown()
        don_db.begin_close()
        # Step 3: wait for active deliveries with bounded timeout
        remaining = await proc.wait_active(timeout=shutdown_wait_seconds)
        state["remaining_active"] = remaining
        if remaining > 0:
            logger.warning("Gateway shutdown timeout reached with %d active delivery task(s) still running", remaining)

    async def _on_cleanup(_app: web.Application) -> None:
        state["accepting_requests"] = False
        proc.begin_shutdown()
        # Step 4 & 5: release ONLY pre-send leases with matching claim_token
        try:
            released = proc.release_safe_pre_send_leases()
            if released:
                logger.info("Released %d pre-send delivery lease(s) during gateway cleanup", released)
        except Exception as err:
            logger.warning("Error releasing pre-send leases during cleanup: %s", err)

        # Step 6: wait for executor tasks to finish completely
        try:
            db_executor.shutdown(wait=True)
        except Exception as err:
            logger.warning("Error shutting down DB executor: %s", err)

        # Step 7: close SQLite immediately if idle, otherwise arm idempotent finalizer
        closed_now = proc.request_close_when_idle()
        if not closed_now:
            logger.warning(
                "Deferring DonationDatabase.close() because %d active task(s) remain; finalizer armed.",
                max(proc.active_count(), state.get("remaining_active", 0)),
            )

        logger.info("Donation Nexus V2.1 gateway cleanup finished")

    async def handle_health(_request: web.Request) -> web.Response:
        if not state["accepting_requests"]:
            return web.json_response({"status": "shutting_down", "service": "aetherbot-donation-nexus"}, status=503)
        return web.json_response({"status": "ok", "service": "aetherbot-donation-nexus", "version": "2.3"})

    async def _read_bounded_body(request: web.Request) -> bytes:
        cl = request.content_length
        if cl is not None and cl > MAX_PAYLOAD_BYTES:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_PAYLOAD_BYTES, actual_size=cl)
        raw = await request.read()
        if len(raw) > MAX_PAYLOAD_BYTES:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_PAYLOAD_BYTES, actual_size=len(raw))
        return raw

    async def _handle_provider(request: web.Request, provider_name: str, normalizer) -> web.Response:
        if not state["accepting_requests"]:
            return web.json_response({"error": "shutting_down", "retryable": True}, status=503)

        try:
            raw = await _read_bounded_body(request)
            tx = normalizer(raw, request.headers)
        except web.HTTPRequestEntityTooLarge:
            return web.json_response({"error": "payload_too_large"}, status=413)
        except ProviderAuthError:
            logger.warning("Rejected %s webhook: authentication failed", provider_name)
            return web.json_response({"error": "unauthorized"}, status=401)
        except DonationPayloadError as err:
            logger.warning("Rejected %s webhook: malformed payload (%s)", provider_name, err)
            return web.json_response({"error": "bad_request"}, status=400)

        try:
            result = await _persist_tx(tx)
        except sqlite3.OperationalError as err:
            logger.warning("%s webhook DB lock/error: %s", provider_name, err)
            return web.json_response({"error": "database_busy", "retryable": True}, status=503)

        return web.json_response(
            {
                "ok": True,
                "status": result["status"],
                "transaction_id": tx["transaction_id"],
                "source": tx["source"],
            },
            status=200,
        )

    async def handle_saweria(request: web.Request) -> web.Response:
        return await _handle_provider(request, "Saweria", normalize_saweria_payload)

    async def handle_sociabuzz(request: web.Request) -> web.Response:
        return await _handle_provider(request, "SociaBuzz", normalize_sociabuzz_payload)

    app = web.Application(client_max_size=MAX_PAYLOAD_BYTES)
    app.on_shutdown.append(_on_shutdown)
    app.on_cleanup.append(_on_cleanup)
    app.router.add_get("/health", handle_health)
    app.router.add_post("/webhook/saweria", handle_saweria)
    app.router.add_post("/webhook/sociabuzz", handle_sociabuzz)
    return app


def run_standalone() -> None:
    from aiohttp import web

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    host = os.getenv("DONATION_GATEWAY_HOST", "127.0.0.1")
    port = int(os.getenv("DONATION_GATEWAY_PORT", "8787"))
    logger.info("Starting ΛΞTHERBØT Donation Nexus V2.1 Gateway on %s:%s", host, port)
    app = build_gateway_app()
    web.run_app(app, host=host, port=port, print=None)


if __name__ == "__main__":
    run_standalone()
