"""
Isolated SQLite WAL database & per-guild transactional outbox for ΛΞTHERBØT Donation Nexus V2.1.

Topology Requirement:
- SQLite WAL is ONLY safe when the webhook gateway and Discord bot run on the SAME host
  sharing a LOCAL persistent filesystem (e.g. FadeHost /data/app/).
- NEVER share SQLite WAL across NFS, SMB, or any network filesystem.

Delivery Guarantee:
- At-least-once delivery (NOT exactly-once). Discord POST message API does not provide
  idempotency keys across retries after network timeouts.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger("aetherbot.donation.db")

DEFAULT_DONATION_DB_PATH = os.getenv("DONATION_DB_PATH", "donation_nexus.db")
DEFAULT_OUTBOX_MAX_ATTEMPTS = 5
DEFAULT_LOCK_TIMEOUT_SECONDS = 120
VALID_SOURCES = ("webhook", "internal_test")
VALID_DELIVERY_STATUSES = ("pending", "processing", "sent", "failed", "skipped")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: datetime | None = None) -> str:
    return (dt or _utc_now()).isoformat()


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class DatabaseClosedError(sqlite3.ProgrammingError):
    """Raised when an operation attempts to open/use DonationDatabase after shutdown."""


class DonationDatabase:
    def __init__(self, db_path: str | Path = DEFAULT_DONATION_DB_PATH):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._closing = False
        self._closed = False
        self._ensure_connection()
        self.init_schema()

    def begin_close(self) -> None:
        """Mark database as shutting down so no new SQLite connections are opened silently."""
        with self._lock:
            self._closing = True

    def is_closing(self) -> bool:
        with self._lock:
            return self._closing or self._closed

    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def _ensure_connection(self) -> sqlite3.Connection:
        with self._lock:
            if self._closed or (self._closing and self._conn is None):
                raise DatabaseClosedError("DonationDatabase is closing or closed; refusing to reopen connection")
            if self._conn is None:
                parent = Path(self.db_path).parent
                if str(parent) not in ("", "."):
                    parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(
                    self.db_path,
                    timeout=15.0,
                    isolation_level=None,  # explicit BEGIN IMMEDIATE
                    check_same_thread=False,
                )
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 15000")
                conn.execute("PRAGMA synchronous = NORMAL")
                self._conn = conn
            return self._conn

    def close(self, force: bool = False) -> None:
        with self._lock:
            self._closing = True
            if self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.Error as err:
                    logger.warning("SQLite close error: %s", err)
                finally:
                    self._conn = None
            self._closed = True

    def init_schema(self) -> None:
        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                """CREATE TABLE IF NOT EXISTS donation_transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transaction_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    supporter_name TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    message TEXT NOT NULL DEFAULT '',
                    received_at TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0,
                    is_test INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'webhook',
                    tier TEXT NOT NULL DEFAULT 'Bronze',
                    notification_status TEXT NOT NULL DEFAULT 'pending',
                    discord_message_id TEXT,
                    raw_hash TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(provider, transaction_id)
                )"""
            )
            tx_cols = {r["name"] for r in conn.execute("PRAGMA table_info(donation_transactions)").fetchall()}
            if "discord_message_id" not in tx_cols:
                conn.execute("ALTER TABLE donation_transactions ADD COLUMN discord_message_id TEXT")
            if "source" not in tx_cols:
                conn.execute("ALTER TABLE donation_transactions ADD COLUMN source TEXT NOT NULL DEFAULT 'webhook'")
                conn.execute(
                    "UPDATE donation_transactions SET source = 'internal_test' WHERE is_test = 1 AND source = 'webhook'"
                )

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_don_tx_real_time ON donation_transactions (is_test, source, received_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_don_tx_supporter ON donation_transactions (is_test, source, supporter_name)"
            )

            # Legacy/summary outbox mirror table (kept for backward compatibility & migration)
            conn.execute(
                """CREATE TABLE IF NOT EXISTS donation_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    transaction_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 5,
                    next_retry_at TEXT NOT NULL,
                    locked_by TEXT,
                    claim_token TEXT,
                    lease_expires_at TEXT,
                    locked_at TEXT,
                    last_error TEXT,
                    discord_message_id TEXT,
                    updated_at TEXT NOT NULL,
                    UNIQUE(provider, transaction_id)
                )"""
            )
            ob_cols = {r["name"] for r in conn.execute("PRAGMA table_info(donation_outbox)").fetchall()}
            if "claim_token" not in ob_cols:
                conn.execute("ALTER TABLE donation_outbox ADD COLUMN claim_token TEXT")
            if "lease_expires_at" not in ob_cols:
                conn.execute("ALTER TABLE donation_outbox ADD COLUMN lease_expires_at TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_don_outbox_status ON donation_outbox (status, next_retry_at)"
            )

            # V2.1: Per-guild / per-channel delivery tracking with fencing tokens
            conn.execute(
                """CREATE TABLE IF NOT EXISTS donation_deliveries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    transaction_id TEXT NOT NULL,
                    guild_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    card_theme TEXT NOT NULL DEFAULT 'obsidian_violet',
                    status TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 5,
                    next_retry_at TEXT NOT NULL,
                    locked_by TEXT,
                    claim_token TEXT,
                    lease_expires_at TEXT,
                    locked_at TEXT,
                    last_error TEXT,
                    error_type TEXT,
                    discord_message_id TEXT,
                    updated_at TEXT NOT NULL,
                    UNIQUE(provider, transaction_id, guild_id, channel_id)
                )"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_don_deliv_status ON donation_deliveries (status, next_retry_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_don_deliv_tx ON donation_deliveries (provider, transaction_id)"
            )

            conn.execute(
                """CREATE TABLE IF NOT EXISTS donation_settings (
                    guild_id TEXT PRIMARY KEY,
                    channel_id TEXT,
                    card_theme TEXT NOT NULL DEFAULT 'obsidian_violet',
                    goal_title TEXT NOT NULL DEFAULT 'Server & Development Fund',
                    goal_target INTEGER NOT NULL DEFAULT 1000000,
                    support_url TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS donation_provider_state (
                    provider TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_event_at TEXT,
                    last_status TEXT,
                    updated_at TEXT NOT NULL
                )"""
            )
            now = _utc_iso()
            for prov in ("saweria", "sociabuzz"):
                conn.execute(
                    """INSERT OR IGNORE INTO donation_provider_state
                    (provider, enabled, last_event_at, last_status, updated_at)
                    VALUES (?, 1, NULL, 'idle', ?)""",
                    (prov, now),
                )

            self._migrate_v2_outbox_to_deliveries(conn)

    def _migrate_v2_outbox_to_deliveries(self, conn: sqlite3.Connection) -> None:
        """
        Safe idempotent migration from V2 donation_outbox rows into V2.1 donation_deliveries.
        Never drops or overwrites existing transactions or delivery history.
        """
        channels = conn.execute(
            "SELECT guild_id, channel_id, card_theme FROM donation_settings WHERE channel_id IS NOT NULL AND channel_id != ''"
        ).fetchall()
        if not channels:
            return

        legacy_rows = conn.execute(
            """SELECT ob.*
               FROM donation_outbox ob
               WHERE NOT EXISTS (
                   SELECT 1 FROM donation_deliveries dd
                   WHERE dd.provider = ob.provider AND dd.transaction_id = ob.transaction_id
               )"""
        ).fetchall()
        if not legacy_rows:
            return

        now = _utc_iso()
        migrated = 0
        for ob in legacy_rows:
            st = str(ob["status"] or "pending")
            if st not in VALID_DELIVERY_STATUSES:
                st = "pending"
            # Preserve processing rows as pending only if stale (no claim token from V2)
            locked_by = ob["locked_by"] if st == "processing" else None
            locked_at = ob["locked_at"] if st == "processing" else None
            lease_exp = ob["lease_expires_at"] if st == "processing" else None
            if st == "processing" and not lease_exp:
                base_dt = _parse_iso(locked_at) or _utc_now()
                lease_exp = _utc_iso(base_dt + timedelta(seconds=DEFAULT_LOCK_TIMEOUT_SECONDS))

            for idx, ch in enumerate(channels):
                msg_id = ob["discord_message_id"] if idx == 0 else None
                conn.execute(
                    """INSERT OR IGNORE INTO donation_deliveries (
                        provider, transaction_id, guild_id, channel_id, card_theme,
                        status, attempts, max_attempts, next_retry_at,
                        locked_by, claim_token, lease_expires_at, locked_at,
                        last_error, error_type, discord_message_id, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(ob["provider"]).lower(),
                        str(ob["transaction_id"]),
                        str(ch["guild_id"]),
                        str(ch["channel_id"]),
                        str(ch["card_theme"] or "obsidian_violet"),
                        st,
                        int(ob["attempts"] or 0),
                        int(ob["max_attempts"] or DEFAULT_OUTBOX_MAX_ATTEMPTS),
                        str(ob["next_retry_at"] or now),
                        locked_by,
                        lease_exp,
                        locked_at,
                        ob["last_error"],
                        "migrated_v2" if ob["last_error"] else None,
                        msg_id,
                        str(ob["updated_at"] or now),
                    ),
                )
                migrated += 1
        if migrated:
            logger.info("Migrated %d delivery target(s) from V2 donation_outbox into donation_deliveries", migrated)

    # =========================================
    # TRANSACTION INGESTION (ATOMIC SNAPSHOT)
    # =========================================

    def insert_transaction_once(
        self,
        tx: dict[str, Any],
        enqueue_outbox: bool = True,
        target_channels: list[dict[str, Any]] | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        """
        Atomically persist transaction + outbox mirror + per-guild delivery snapshot
        in ONE BEGIN IMMEDIATE transaction.

        Enforces strict source separation:
        - source='webhook' ALWAYS forces is_test=0 (cannot be manipulated by payload flags).
        - source='internal_test' sets is_test=1.
        """
        now = _utc_iso()
        provider = str(tx["provider"]).lower()
        tx_id = str(tx["transaction_id"])
        source = str(tx.get("source") or "webhook").strip().lower()
        if source not in VALID_SOURCES:
            source = "webhook"
        is_test_int = 1 if source == "internal_test" else 0

        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO donation_transactions (
                        transaction_id, provider, supporter_name, amount, message,
                        received_at, verified, is_test, source, tier, notification_status,
                        discord_message_id, raw_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?)""",
                    (
                        tx_id,
                        provider,
                        str(tx["supporter_name"])[:100],
                        int(tx["amount"]),
                        str(tx.get("message") or "")[:500],
                        str(tx["received_at"]),
                        1 if tx.get("verified") else 0,
                        is_test_int,
                        source,
                        str(tx.get("tier") or "Bronze"),
                        str(tx.get("raw_hash") or ""),
                        now,
                    ),
                )
                inserted = cur.rowcount == 1

                if inserted and enqueue_outbox:
                    conn.execute(
                        """INSERT OR IGNORE INTO donation_outbox (
                            provider, transaction_id, status, attempts, max_attempts,
                            next_retry_at, locked_by, claim_token, lease_expires_at,
                            locked_at, last_error, discord_message_id, updated_at
                        ) VALUES (?, ?, 'pending', 0, ?, ?, NULL, NULL, NULL, NULL, NULL, NULL, ?)""",
                        (provider, tx_id, DEFAULT_OUTBOX_MAX_ATTEMPTS, now, now),
                    )
                    # Snapshot target channels AT transaction acceptance time
                    if target_channels is not None:
                        targets = target_channels
                    else:
                        rows = conn.execute(
                            "SELECT guild_id, channel_id, card_theme FROM donation_settings WHERE channel_id IS NOT NULL AND channel_id != ''"
                        ).fetchall()
                        targets = [dict(r) for r in rows]

                    for ch in targets:
                        conn.execute(
                            """INSERT OR IGNORE INTO donation_deliveries (
                                provider, transaction_id, guild_id, channel_id, card_theme,
                                status, attempts, max_attempts, next_retry_at,
                                locked_by, claim_token, lease_expires_at, locked_at,
                                last_error, error_type, discord_message_id, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, ?, NULL, NULL, NULL, NULL, NULL, NULL, NULL, ?)""",
                            (
                                provider,
                                tx_id,
                                str(ch["guild_id"]),
                                str(ch["channel_id"]),
                                str(ch.get("card_theme") or "obsidian_violet"),
                                DEFAULT_OUTBOX_MAX_ATTEMPTS,
                                now,
                                now,
                            ),
                        )

                if inserted:
                    conn.execute(
                        """INSERT INTO donation_provider_state (provider, enabled, last_event_at, last_status, updated_at)
                        VALUES (?, 1, ?, ?, ?)
                        ON CONFLICT(provider) DO UPDATE SET
                            last_event_at = excluded.last_event_at,
                            last_status = excluded.last_status,
                            updated_at = excluded.updated_at""",
                        (provider, now, "test_received" if is_test_int else "ok", now),
                    )

                row = conn.execute(
                    "SELECT * FROM donation_transactions WHERE provider = ? AND transaction_id = ?",
                    (provider, tx_id),
                ).fetchone()
                conn.execute("COMMIT")
                return inserted, dict(row) if row else dict(tx)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    # =========================================
    # PER-GUILD DELIVERY LEASE & FENCING OPS
    # =========================================

    def _sync_parent_status_locked(self, conn: sqlite3.Connection, provider: str, transaction_id: str, now: str) -> None:
        """Recompute summary status in donation_outbox & donation_transactions from all deliveries."""
        rows = conn.execute(
            "SELECT status, discord_message_id FROM donation_deliveries WHERE provider = ? AND transaction_id = ?",
            (provider, transaction_id),
        ).fetchall()
        if not rows:
            return

        statuses = [str(r["status"]) for r in rows]
        msg_ids = [str(r["discord_message_id"]) for r in rows if r["discord_message_id"]]
        first_msg_id = msg_ids[0] if msg_ids else None

        tx_row = conn.execute(
            "SELECT is_test FROM donation_transactions WHERE provider = ? AND transaction_id = ?",
            (provider, transaction_id),
        ).fetchone()
        is_test = bool(tx_row["is_test"]) if tx_row else False

        if all(s in ("sent", "skipped") for s in statuses) and any(s == "sent" for s in statuses):
            ob_status = "sent"
            tx_status = "test_sent" if is_test else "sent"
        elif all(s == "skipped" for s in statuses):
            ob_status = "skipped"
            tx_status = "skipped"
        elif "processing" in statuses:
            ob_status = "processing"
            tx_status = "processing"
        elif "pending" in statuses:
            ob_status = "pending"
            tx_status = "retry_pending" if any(s in ("failed", "sent") for s in statuses) else "pending"
        else:
            ob_status = "failed"
            tx_status = "partial_failed" if "sent" in statuses else "discord_failed"

        conn.execute(
            """UPDATE donation_outbox
               SET status = ?,
                   discord_message_id = COALESCE(?, discord_message_id),
                   updated_at = ?
               WHERE provider = ? AND transaction_id = ?""",
            (ob_status, first_msg_id, now, provider, transaction_id),
        )
        conn.execute(
            """UPDATE donation_transactions
               SET notification_status = ?,
                   discord_message_id = COALESCE(?, discord_message_id)
               WHERE provider = ? AND transaction_id = ?""",
            (tx_status, first_msg_id, provider, transaction_id),
        )

    def claim_next_delivery(
        self,
        worker_id: str,
        provider: str | None = None,
        transaction_id: str | None = None,
        lock_timeout_seconds: int = DEFAULT_LOCK_TIMEOUT_SECONDS,
    ) -> dict[str, Any] | None:
        """
        Atomically claim ONE ready delivery (pending or expired processing lease).
        Assigns a fresh UUID claim_token (fencing token) and lease_expires_at.
        NEVER claims 'sent', 'failed', or 'skipped' deliveries.
        """
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        expires_at = _utc_iso(now_dt + timedelta(seconds=max(5, int(lock_timeout_seconds))))
        claim_token = uuid.uuid4().hex

        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                if provider and transaction_id:
                    cand = conn.execute(
                        """SELECT * FROM donation_deliveries
                           WHERE provider = ? AND transaction_id = ?
                             AND ((status = 'pending' AND next_retry_at <= ?)
                                  OR (status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?))
                           ORDER BY id ASC
                           LIMIT 1""",
                        (provider.lower(), str(transaction_id), now, now),
                    ).fetchone()
                else:
                    cand = conn.execute(
                        """SELECT * FROM donation_deliveries
                           WHERE (status = 'pending' AND next_retry_at <= ?)
                              OR (status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?)
                           ORDER BY id ASC
                           LIMIT 1""",
                        (now, now),
                    ).fetchone()

                if cand is None:
                    conn.execute("COMMIT")
                    return None

                cur = conn.execute(
                    """UPDATE donation_deliveries
                       SET status = 'processing',
                           locked_by = ?,
                           claim_token = ?,
                           lease_expires_at = ?,
                           locked_at = ?,
                           updated_at = ?
                       WHERE id = ?
                         AND ((status = 'pending' AND next_retry_at <= ?)
                              OR (status = 'processing' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?))""",
                    (worker_id, claim_token, expires_at, now, now, cand["id"], now, now),
                )
                if cur.rowcount != 1:
                    conn.execute("COMMIT")
                    return None

                deliv_row = conn.execute("SELECT * FROM donation_deliveries WHERE id = ?", (cand["id"],)).fetchone()
                tx_row = conn.execute(
                    "SELECT * FROM donation_transactions WHERE provider = ? AND transaction_id = ?",
                    (cand["provider"], cand["transaction_id"]),
                ).fetchone()
                self._sync_parent_status_locked(conn, cand["provider"], cand["transaction_id"], now)
                conn.execute("COMMIT")
                if tx_row is None or deliv_row is None:
                    return None
                return {
                    "delivery": dict(deliv_row),
                    "transaction": dict(tx_row),
                    "claim_token": claim_token,
                }
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def renew_delivery_lease(
        self,
        delivery_id: int,
        claim_token: str,
        extend_seconds: int = DEFAULT_LOCK_TIMEOUT_SECONDS,
    ) -> bool:
        """Extend lease ONLY if caller still owns the exact claim_token."""
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        new_exp = _utc_iso(now_dt + timedelta(seconds=max(10, int(extend_seconds))))
        with self._lock:
            conn = self._ensure_connection()
            cur = conn.execute(
                """UPDATE donation_deliveries
                   SET lease_expires_at = ?, updated_at = ?
                   WHERE id = ? AND status = 'processing' AND claim_token = ?""",
                (new_exp, now, int(delivery_id), str(claim_token)),
            )
            return cur.rowcount == 1

    def mark_delivery_sent(
        self,
        delivery_id: int,
        claim_token: str,
        provider: str,
        transaction_id: str,
        discord_message_id: str | None = None,
    ) -> bool:
        """
        Mark delivery 'sent' ONLY if claim_token still matches the active lease.
        Returns False (without modifying DB) if lease was stolen/lost.
        """
        now = _utc_iso()
        msg_id = str(discord_message_id) if discord_message_id is not None else None
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    """UPDATE donation_deliveries
                       SET status = 'sent',
                           locked_by = NULL,
                           claim_token = NULL,
                           lease_expires_at = NULL,
                           locked_at = NULL,
                           last_error = NULL,
                           error_type = NULL,
                           discord_message_id = ?,
                           updated_at = ?
                       WHERE id = ? AND status = 'processing' AND claim_token = ?""",
                    (msg_id, now, int(delivery_id), str(claim_token)),
                )
                if cur.rowcount != 1:
                    conn.execute("ROLLBACK")
                    return False
                self._sync_parent_status_locked(conn, provider.lower(), str(transaction_id), now)
                conn.execute("COMMIT")
                return True
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def mark_delivery_failed(
        self,
        delivery_id: int,
        claim_token: str,
        provider: str,
        transaction_id: str,
        error_text: str,
        permanent: bool = False,
        base_backoff_seconds: int = 30,
    ) -> dict[str, Any]:
        """
        Record delivery failure ONLY if claim_token still matches the active lease.
        Permanent errors (e.g. 403/404) go straight to 'failed' without pointless retries.
        Transient errors retry with exponential backoff up to max_attempts.
        """
        now_dt = _utc_now()
        now = _utc_iso(now_dt)
        err_short = str(error_text or "")[:300]
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """SELECT attempts, max_attempts, status, claim_token
                       FROM donation_deliveries WHERE id = ?""",
                    (int(delivery_id),),
                ).fetchone()
                if row is None or row["status"] != "processing" or row["claim_token"] != str(claim_token):
                    conn.execute("ROLLBACK")
                    return {"updated": False, "reason": "lease_lost", "status": row["status"] if row else None}

                attempts = int(row["attempts"] or 0) + 1
                max_att = int(row["max_attempts"] or DEFAULT_OUTBOX_MAX_ATTEMPTS)

                if permanent:
                    new_status = "failed"
                    err_type = "permanent"
                    next_retry = now
                elif attempts >= max_att:
                    new_status = "failed"
                    err_type = "transient_exhausted"
                    next_retry = now
                else:
                    new_status = "pending"
                    err_type = "transient"
                    delay = base_backoff_seconds * (2 ** min(attempts - 1, 5))
                    next_retry = _utc_iso(now_dt + timedelta(seconds=delay))

                cur = conn.execute(
                    """UPDATE donation_deliveries
                       SET status = ?,
                           attempts = ?,
                           next_retry_at = ?,
                           locked_by = NULL,
                           claim_token = NULL,
                           lease_expires_at = NULL,
                           locked_at = NULL,
                           last_error = ?,
                           error_type = ?,
                           updated_at = ?
                       WHERE id = ? AND status = 'processing' AND claim_token = ?""",
                    (new_status, attempts, next_retry, err_short, err_type, now, int(delivery_id), str(claim_token)),
                )
                if cur.rowcount != 1:
                    conn.execute("ROLLBACK")
                    return {"updated": False, "reason": "lease_lost"}

                self._sync_parent_status_locked(conn, provider.lower(), str(transaction_id), now)
                conn.execute("COMMIT")
                return {
                    "updated": True,
                    "status": new_status,
                    "error_type": err_type,
                    "attempts": attempts,
                    "max_attempts": max_att,
                    "next_retry_at": next_retry,
                }
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def release_delivery_lease(self, delivery_id: int, claim_token: str) -> bool:
        """Release a processing lease back to 'pending' ONLY if claim_token matches."""
        now = _utc_iso()
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT provider, transaction_id FROM donation_deliveries WHERE id = ? AND status = 'processing' AND claim_token = ?",
                    (int(delivery_id), str(claim_token)),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    return False
                cur = conn.execute(
                    """UPDATE donation_deliveries
                       SET status = 'pending',
                           locked_by = NULL,
                           claim_token = NULL,
                           lease_expires_at = NULL,
                           locked_at = NULL,
                           updated_at = ?
                       WHERE id = ? AND status = 'processing' AND claim_token = ?""",
                    (now, int(delivery_id), str(claim_token)),
                )
                if cur.rowcount == 1:
                    self._sync_parent_status_locked(conn, row["provider"], row["transaction_id"], now)
                conn.execute("COMMIT")
                return cur.rowcount == 1
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def reset_failed_deliveries_for_retry(
        self,
        provider: str | None = None,
        transaction_id: str | None = None,
        max_count: int = 50,
    ) -> int:
        """Reset ONLY 'failed' deliveries back to 'pending' (bounded). NEVER touches 'sent' or 'processing'."""
        safe_max = max(1, min(int(max_count), 200))
        now = _utc_iso()
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                if provider and transaction_id:
                    ids = conn.execute(
                        """SELECT id, provider, transaction_id FROM donation_deliveries
                           WHERE provider = ? AND transaction_id = ? AND status = 'failed'
                           ORDER BY id ASC LIMIT ?""",
                        (provider.lower(), str(transaction_id), safe_max),
                    ).fetchall()
                else:
                    ids = conn.execute(
                        """SELECT id, provider, transaction_id FROM donation_deliveries
                           WHERE status = 'failed'
                           ORDER BY id ASC LIMIT ?""",
                        (safe_max,),
                    ).fetchall()

                touched_txs: set[tuple[str, str]] = set()
                for r in ids:
                    conn.execute(
                        """UPDATE donation_deliveries
                           SET status = 'pending',
                               attempts = 0,
                               next_retry_at = ?,
                               locked_by = NULL,
                               claim_token = NULL,
                               lease_expires_at = NULL,
                               locked_at = NULL,
                               error_type = NULL,
                               updated_at = ?
                           WHERE id = ? AND status = 'failed'""",
                        (now, now, r["id"]),
                    )
                    touched_txs.add((r["provider"], r["transaction_id"]))
                for prov, txid in touched_txs:
                    self._sync_parent_status_locked(conn, prov, txid, now)
                conn.execute("COMMIT")
                return len(ids)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_delivery_stats(self) -> dict[str, Any]:
        with self._lock:
            conn = self._ensure_connection()
            rows = conn.execute(
                "SELECT status, COUNT(*) AS c FROM donation_deliveries GROUP BY status"
            ).fetchall()
            counts = {k: 0 for k in VALID_DELIVERY_STATUSES}
            for r in rows:
                counts[str(r["status"])] = int(r["c"])
            failed_items = conn.execute(
                """SELECT provider, transaction_id, guild_id, channel_id, attempts,
                          max_attempts, error_type, last_error, updated_at
                   FROM donation_deliveries
                   WHERE status = 'failed'
                   ORDER BY updated_at DESC LIMIT 10"""
            ).fetchall()
            return {"counts": counts, "failed_items": [dict(r) for r in failed_items]}

    def get_guild_delivery_details(self, limit: int = 15) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 50))
        with self._lock:
            conn = self._ensure_connection()
            rows = conn.execute(
                """SELECT id, provider, transaction_id, guild_id, channel_id,
                          status, attempts, max_attempts, error_type, last_error,
                          discord_message_id, updated_at
                   FROM donation_deliveries
                   ORDER BY id DESC LIMIT ?""",
                (safe_limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # =========================================
    # BACKWARD-COMPATIBILITY OUTBOX WRAPPERS
    # =========================================

    def get_outbox_stats(self) -> dict[str, Any]:
        return self.get_delivery_stats()

    def reset_failed_for_retry(self, provider: str | None = None, transaction_id: str | None = None) -> int:
        return self.reset_failed_deliveries_for_retry(provider=provider, transaction_id=transaction_id)

    def update_notification_status(self, provider: str, transaction_id: str, status: str) -> None:
        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                "UPDATE donation_transactions SET notification_status = ? WHERE provider = ? AND transaction_id = ?",
                (str(status)[:60], str(provider).lower(), str(transaction_id)),
            )

    def mark_deliveries_skipped_for_tx(self, provider: str, transaction_id: str, reason: str = "provider_disabled") -> int:
        now = _utc_iso()
        with self._lock:
            conn = self._ensure_connection()
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur = conn.execute(
                    """UPDATE donation_deliveries
                       SET status = 'skipped', last_error = ?, error_type = 'skipped', updated_at = ?
                       WHERE provider = ? AND transaction_id = ? AND status = 'pending'""",
                    (reason[:300], now, provider.lower(), str(transaction_id)),
                )
                self._sync_parent_status_locked(conn, provider.lower(), str(transaction_id), now)
                conn.execute("COMMIT")
                return int(cur.rowcount)
            except Exception:
                conn.execute("ROLLBACK")
                raise

    # =========================================
    # PRODUCTION STATS & LEADERBOARD QUERIES
    # =========================================

    def get_summary_stats(self) -> dict[str, Any]:
        with self._lock:
            conn = self._ensure_connection()
            tot = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) AS total_amount,
                          COUNT(*) AS tx_count,
                          COUNT(DISTINCT LOWER(TRIM(supporter_name))) AS supporter_count
                   FROM donation_transactions
                   WHERE is_test = 0 AND source = 'webhook'"""
            ).fetchone()
            test_cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM donation_transactions WHERE is_test = 1 OR source = 'internal_test'"
            ).fetchone()["c"]
            by_prov = conn.execute(
                """SELECT provider, COALESCE(SUM(amount), 0) AS total_amount, COUNT(*) AS tx_count
                   FROM donation_transactions
                   WHERE is_test = 0 AND source = 'webhook'
                   GROUP BY provider"""
            ).fetchall()
            return {
                "total_amount": int(tot["total_amount"] or 0),
                "tx_count": int(tot["tx_count"] or 0),
                "supporter_count": int(tot["supporter_count"] or 0),
                "test_count": int(test_cnt or 0),
                "by_provider": {
                    r["provider"]: {"total_amount": int(r["total_amount"]), "tx_count": int(r["tx_count"])}
                    for r in by_prov
                },
            }

    def get_latest_transactions(self, limit: int = 5, include_test: bool = False) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 25))
        with self._lock:
            conn = self._ensure_connection()
            if include_test:
                rows = conn.execute(
                    "SELECT * FROM donation_transactions ORDER BY received_at DESC, id DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT * FROM donation_transactions
                       WHERE is_test = 0 AND source = 'webhook'
                       ORDER BY received_at DESC, id DESC LIMIT ?""",
                    (safe_limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def get_leaderboard(self, limit: int = 10) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 25))
        with self._lock:
            conn = self._ensure_connection()
            rows = conn.execute(
                """SELECT MAX(supporter_name) AS supporter_name,
                          SUM(amount) AS total_amount,
                          COUNT(*) AS tx_count
                   FROM donation_transactions
                   WHERE is_test = 0 AND source = 'webhook'
                   GROUP BY LOWER(TRIM(supporter_name))
                   ORDER BY total_amount DESC, tx_count DESC
                   LIMIT ?""",
                (safe_limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # =========================================
    # SETTINGS & PROVIDER STATE
    # =========================================

    def get_guild_settings(self, guild_id: int | str) -> dict[str, Any]:
        gid = str(guild_id)
        with self._lock:
            conn = self._ensure_connection()
            row = conn.execute("SELECT * FROM donation_settings WHERE guild_id = ?", (gid,)).fetchone()
            if row:
                return dict(row)
            return {
                "guild_id": gid,
                "channel_id": None,
                "card_theme": "obsidian_violet",
                "goal_title": "Server & Development Fund",
                "goal_target": 1000000,
                "support_url": os.getenv("DONATION_SUPPORT_URL", ""),
                "updated_at": None,
            }

    def upsert_guild_settings(self, guild_id: int | str, **fields: Any) -> dict[str, Any]:
        cur = self.get_guild_settings(guild_id)
        for k in ("channel_id", "card_theme", "goal_title", "goal_target", "support_url"):
            if k in fields and fields[k] is not None:
                cur[k] = fields[k]
        now = _utc_iso()
        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                """INSERT INTO donation_settings
                    (guild_id, channel_id, card_theme, goal_title, goal_target, support_url, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(guild_id) DO UPDATE SET
                    channel_id = excluded.channel_id,
                    card_theme = excluded.card_theme,
                    goal_title = excluded.goal_title,
                    goal_target = excluded.goal_target,
                    support_url = excluded.support_url,
                    updated_at = excluded.updated_at""",
                (
                    str(guild_id),
                    str(cur["channel_id"]) if cur.get("channel_id") else None,
                    str(cur.get("card_theme") or "obsidian_violet"),
                    str(cur.get("goal_title") or "Server & Development Fund")[:100],
                    max(0, int(cur.get("goal_target") or 0)),
                    str(cur.get("support_url") or "")[:300],
                    now,
                ),
            )
        return self.get_guild_settings(guild_id)

    def get_all_configured_channels(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_connection()
            rows = conn.execute(
                "SELECT guild_id, channel_id, card_theme FROM donation_settings WHERE channel_id IS NOT NULL AND channel_id != ''"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_provider_states(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            conn = self._ensure_connection()
            rows = conn.execute("SELECT * FROM donation_provider_state").fetchall()
            return {r["provider"]: dict(r) for r in rows}

    def set_provider_enabled(self, provider: str, enabled: bool) -> None:
        prov = str(provider).lower()
        if prov not in ("saweria", "sociabuzz"):
            raise ValueError(f"Unsupported provider: {prov}")
        now = _utc_iso()
        with self._lock:
            conn = self._ensure_connection()
            conn.execute(
                """INSERT INTO donation_provider_state (provider, enabled, last_event_at, last_status, updated_at)
                   VALUES (?, ?, NULL, ?, ?)
                   ON CONFLICT(provider) DO UPDATE SET
                    enabled = excluded.enabled,
                    updated_at = excluded.updated_at""",
                (prov, 1 if enabled else 0, "enabled" if enabled else "disabled", now),
            )


_GLOBAL_DB: DonationDatabase | None = None
_GLOBAL_DB_LOCK = threading.Lock()


def get_donation_db(db_path: str | Path | None = None) -> DonationDatabase:
    global _GLOBAL_DB
    with _GLOBAL_DB_LOCK:
        target = str(db_path) if db_path is not None else os.getenv("DONATION_DB_PATH", DEFAULT_DONATION_DB_PATH)
        if _GLOBAL_DB is None or _GLOBAL_DB.db_path != target:
            _GLOBAL_DB = DonationDatabase(target)
        return _GLOBAL_DB
