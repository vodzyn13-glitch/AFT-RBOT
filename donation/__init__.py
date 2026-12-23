"""
ΛΞTHERBØT — Donation Nexus V2.1
Modul terisolasi untuk integrasi donasi Saweria & SociaBuzz TRIBE dengan:
- Per-guild transactional outbox & delivery tracking (donation_deliveries)
- Fencing token (claim_token) & lease renewal heartbeat
- Bounded background auto-flush worker & graceful shutdown
- Strict source separation ('webhook' vs 'internal_test')
"""

from .database import DonationDatabase, get_donation_db
from .processor import DonationOutboxWorker, DonationProcessor
from .providers import (
    DonationPayloadError,
    ProviderAuthError,
    build_internal_test_transaction,
    normalize_saweria_payload,
    normalize_sociabuzz_payload,
    verify_saweria_signature,
    verify_sociabuzz_token,
)
from .renderer import CARD_THEMES, compute_donation_tier, render_donation_card_png

__all__ = [
    "CARD_THEMES",
    "DonationDatabase",
    "DonationOutboxWorker",
    "DonationPayloadError",
    "DonationProcessor",
    "ProviderAuthError",
    "build_internal_test_transaction",
    "compute_donation_tier",
    "get_donation_db",
    "normalize_saweria_payload",
    "normalize_sociabuzz_payload",
    "render_donation_card_png",
    "verify_saweria_signature",
    "verify_sociabuzz_token",
]
