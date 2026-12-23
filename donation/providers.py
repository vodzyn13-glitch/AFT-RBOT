"""
Webhook authentication & payload normalization for Saweria and SociaBuzz TRIBE (V2.1).

Saweria official reference:
  https://saweria.co/docs/webhook
  - Header: Saweria-Callback-Signature
  - HMAC-SHA256 over "".join([version, id, amount_raw, donator_name, donator_email])
  - Secret: SAWERIA_STREAM_KEY (NEVER logged)

SociaBuzz TRIBE status: UNVERIFIED
  Exact header name and payload keys must be confirmed using a real redacted
  Test Notification payload from the owner's SociaBuzz dashboard before cutover.
  No header name is guessed: SOCIABUZZ_TOKEN_HEADER must be configured explicitly.

V2-MED-02 Fix:
  - Production webhooks ALWAYS emit source='webhook' and is_test=False.
  - External payload fields ('is_test', 'test') and 'aether_test_' prefix are NEVER
    trusted to reclassify a production webhook as a test transaction.
  - Internal test transactions MUST be created via build_internal_test_transaction().
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

from .renderer import compute_donation_tier

SOCIABUZZ_INTEGRATION_STATUS = "UNVERIFIED"


class ProviderAuthError(Exception):
    """Raised when webhook signature or token verification fails."""


class DonationPayloadError(Exception):
    """Raised when webhook JSON payload is malformed or missing required fields."""


def _sha256_hex(raw_body: bytes) -> str:
    return hashlib.sha256(raw_body).hexdigest()


def _safe_int_amount(value: Any) -> int:
    if isinstance(value, bool):
        raise DonationPayloadError("Invalid amount type (bool)")
    try:
        amt = int(round(float(value)))
    except (TypeError, ValueError) as exc:
        raise DonationPayloadError("Invalid numeric amount") from exc
    if amt < 0 or amt > 1_000_000_000:
        raise DonationPayloadError("Amount out of allowed range")
    return amt


def _normalize_timestamp(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()[:64]
    return datetime.now(timezone.utc).isoformat()


def _check_optional_replay_window(iso_ts: str, max_age_seconds: int | None = None) -> None:
    """
    Optional configurable replay window (DONATION_REPLAY_WINDOW_SECONDS).
    Default is 0 (disabled) so legitimate delayed webhooks are NEVER rejected.
    UNIQUE(provider, transaction_id) remains the primary replay/duplicate guard.
    """
    window = (
        max_age_seconds
        if max_age_seconds is not None
        else int(os.getenv("DONATION_REPLAY_WINDOW_SECONDS", "0") or 0)
    )
    if window <= 0:
        return
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        if age > window:
            raise ProviderAuthError(f"Webhook timestamp outside replay window ({int(age)}s > {window}s)")
    except ValueError:
        return


def _get_header_ci(headers: Mapping[str, str], target_name: str) -> str:
    t_low = target_name.lower()
    for k, v in headers.items():
        if k.lower() == t_low:
            return str(v).strip()
    return ""


def build_internal_test_transaction(
    supporter_name: str,
    amount: int = 150000,
    provider: str = "saweria",
    message: str = "Ini adalah simulasi Test Notification Donation Nexus!",
) -> dict[str, Any]:
    """
    Build a synthetic transaction strictly marked source='internal_test' and is_test=True.
    ONLY call from authenticated internal admin paths (e.g. /donationadmin testnotif).
    """
    prov = str(provider).lower()
    if prov not in ("saweria", "sociabuzz"):
        prov = "saweria"
    now = datetime.now(timezone.utc)
    safe_amt = max(1, int(amount))
    return {
        "transaction_id": f"aether_test_{int(now.timestamp())}_{uuid.uuid4().hex[:6]}",
        "provider": prov,
        "supporter_name": (str(supporter_name).strip() or "Admin")[:100],
        "amount": safe_amt,
        "message": str(message or "")[:500],
        "received_at": now.isoformat(),
        "verified": True,
        "is_test": True,
        "source": "internal_test",
        "tier": compute_donation_tier(safe_amt),
        "notification_status": "pending",
        "raw_hash": "",
    }


# =========================================
# SAWERIA (https://saweria.co/docs/webhook)
# =========================================

def verify_saweria_signature(
    payload: Mapping[str, Any],
    headers: Mapping[str, str],
    stream_key: str | None = None,
) -> bool:
    secret = (stream_key if stream_key is not None else os.getenv("SAWERIA_STREAM_KEY", "")).strip()
    if not secret:
        raise ProviderAuthError("SAWERIA_STREAM_KEY is not configured")

    received_sig = _get_header_ci(headers, "Saweria-Callback-Signature")
    if not received_sig:
        raise ProviderAuthError("Missing Saweria-Callback-Signature header")

    required_keys = ("version", "id", "amount_raw", "donator_name", "donator_email")
    for k in required_keys:
        if k not in payload:
            raise DonationPayloadError(f"Missing Saweria field: {k}")

    msg = "".join(str(payload[k]) for k in required_keys).encode("utf-8")
    expected_sig = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_sig.lower(), received_sig.lower()):
        raise ProviderAuthError("Invalid Saweria-Callback-Signature")
    return True


def normalize_saweria_payload(
    raw_body: bytes,
    headers: Mapping[str, str],
    stream_key: str | None = None,
    replay_window_seconds: int | None = None,
) -> dict[str, Any]:
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DonationPayloadError("Malformed Saweria JSON payload") from exc
    if not isinstance(payload, dict):
        raise DonationPayloadError("Saweria payload must be a JSON object")

    verify_saweria_signature(payload, headers, stream_key=stream_key)

    tx_id = str(payload.get("id") or "").strip()
    if not tx_id or len(tx_id) > 128:
        raise DonationPayloadError("Invalid Saweria transaction id")

    amount = _safe_int_amount(payload.get("amount_raw"))
    supporter = str(payload.get("donator_name") or "Anonymous").strip()[:100] or "Anonymous"
    message = str(payload.get("message") or "").strip()[:500]
    received_at = _normalize_timestamp(payload.get("created_at"))
    _check_optional_replay_window(received_at, max_age_seconds=replay_window_seconds)

    return {
        "transaction_id": tx_id,
        "provider": "saweria",
        "supporter_name": supporter,
        "amount": amount,
        "message": message,
        "received_at": received_at,
        "verified": True,
        "is_test": False,
        "source": "webhook",
        "tier": compute_donation_tier(amount),
        "notification_status": "pending",
        "raw_hash": _sha256_hex(raw_body),
    }


# =========================================
# SOCIABUZZ TRIBE (STATUS: UNVERIFIED)
# =========================================

def verify_sociabuzz_token(
    payload: Mapping[str, Any],
    headers: Mapping[str, str],
    webhook_token: str | None = None,
    token_header: str | None = None,
) -> bool:
    """
    Requires BOTH SOCIABUZZ_WEBHOOK_TOKEN and explicit SOCIABUZZ_TOKEN_HEADER.
    Never guesses an unverified header name or falls back silently.
    """
    expected = (webhook_token if webhook_token is not None else os.getenv("SOCIABUZZ_WEBHOOK_TOKEN", "")).strip()
    if not expected:
        raise ProviderAuthError("SOCIABUZZ_WEBHOOK_TOKEN is not configured")

    cfg_header = (token_header if token_header is not None else os.getenv("SOCIABUZZ_TOKEN_HEADER", "")).strip()
    if not cfg_header:
        raise ProviderAuthError("SOCIABUZZ_TOKEN_HEADER is not configured (confirm from Test Notification)")

    received = _get_header_ci(headers, cfg_header)
    if not received:
        raise ProviderAuthError(f"Missing SociaBuzz token header: {cfg_header}")

    if not hmac.compare_digest(expected, received):
        raise ProviderAuthError("Invalid SociaBuzz webhook token")
    return True


def normalize_sociabuzz_payload(
    raw_body: bytes,
    headers: Mapping[str, str],
    webhook_token: str | None = None,
    token_header: str | None = None,
    replay_window_seconds: int | None = None,
) -> dict[str, Any]:
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DonationPayloadError("Malformed SociaBuzz JSON payload") from exc
    if not isinstance(payload, dict):
        raise DonationPayloadError("SociaBuzz payload must be a JSON object")

    verify_sociabuzz_token(payload, headers, webhook_token=webhook_token, token_header=token_header)

    raw_id = payload.get("id") or payload.get("transaction_id") or payload.get("inv_id")
    tx_id = str(raw_id or "").strip()
    if not tx_id or len(tx_id) > 128:
        raise DonationPayloadError("Missing or invalid SociaBuzz transaction id")

    raw_amount = (
        payload.get("amount_settled")
        if payload.get("amount_settled") is not None
        else payload.get("amount")
    )
    if raw_amount is None:
        raise DonationPayloadError("Missing SociaBuzz amount field")
    amount = _safe_int_amount(raw_amount)

    supporter = str(payload.get("supporter") or payload.get("supporter_name") or "Anonymous").strip()[:100] or "Anonymous"
    message = str(payload.get("message") or "").strip()[:500]
    received_at = _normalize_timestamp(payload.get("created_at"))
    _check_optional_replay_window(received_at, max_age_seconds=replay_window_seconds)

    return {
        "transaction_id": tx_id,
        "provider": "sociabuzz",
        "supporter_name": supporter,
        "amount": amount,
        "message": message,
        "received_at": received_at,
        "verified": True,
        "is_test": False,
        "source": "webhook",
        "tier": compute_donation_tier(amount),
        "notification_status": "pending",
        "raw_hash": _sha256_hex(raw_body),
    }
