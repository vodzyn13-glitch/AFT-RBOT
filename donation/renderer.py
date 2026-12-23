"""
Cyber Futuristic Luxury Pillow PNG renderer for ΛΞTHERBØT Donation Nexus.
Bundles NotoSans-Bold.ttf (SIL OFL 1.1) for full Λ (U+039B), Ξ (U+039E), Ø (U+00D8) support.
Static PNG only (no continuous GIF rendering).
"""

from __future__ import annotations

import io
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

WIB = timezone(timedelta(hours=7))
_BUNDLED_FONT_PATH = Path(__file__).resolve().parent / "assets" / "NotoSans-Bold.ttf"

CARD_THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "obsidian_violet": {
        "bg_top": (10, 10, 18),
        "bg_bot": (22, 14, 42),
        "panel": (18, 16, 30),
        "accent": (139, 92, 246),
        "secondary": (216, 180, 254),
        "gold": (245, 197, 66),
        "text": (245, 245, 252),
        "muted": (156, 163, 192),
    },
    "royal_gold": {
        "bg_top": (12, 10, 14),
        "bg_bot": (32, 22, 12),
        "panel": (22, 18, 16),
        "accent": (245, 197, 66),
        "secondary": (253, 230, 138),
        "gold": (251, 191, 36),
        "text": (252, 248, 240),
        "muted": (190, 178, 150),
    },
    "lavender_cyber": {
        "bg_top": (11, 10, 22),
        "bg_bot": (28, 20, 52),
        "panel": (20, 18, 36),
        "accent": (192, 132, 252),
        "secondary": (167, 139, 250),
        "gold": (245, 197, 66),
        "text": (248, 246, 255),
        "muted": (172, 166, 206),
    },
}

TIER_STYLES: dict[str, tuple[tuple[int, int, int], str]] = {
    "Bronze": ((205, 127, 50), "BRONZE TIER"),
    "Silver": ((203, 213, 225), "SILVER TIER"),
    "Gold": ((245, 197, 66), "GOLD TIER"),
    "Diamond": ((56, 189, 248), "DIAMOND TIER"),
    "Celestial": ((192, 132, 252), "CELESTIAL TIER"),
}


def compute_donation_tier(amount: int) -> str:
    val = int(amount or 0)
    if val >= 1_000_000:
        return "Celestial"
    if val >= 250_000:
        return "Diamond"
    if val >= 100_000:
        return "Gold"
    if val >= 25_000:
        return "Silver"
    return "Bronze"


def format_idr(amount: int) -> str:
    return f"Rp {int(amount or 0):,}".replace(",", ".")


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        str(_BUNDLED_FONT_PATH),
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _format_wib_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(WIB).strftime("%d %b %Y • %H:%M WIB")
    except Exception:
        return str(iso_str)[:25]


def render_donation_card_png(tx: dict[str, Any], theme: str = "obsidian_violet") -> bytes:
    pal = CARD_THEMES.get(theme, CARD_THEMES["obsidian_violet"])
    w, h = 900, 420
    img = Image.new("RGB", (w, h), pal["bg_top"])
    draw = ImageDraw.Draw(img)

    r1, g1, b1 = pal["bg_top"]
    r2, g2, b2 = pal["bg_bot"]
    for y in range(h):
        t = y / (h - 1)
        draw.line(
            [(0, y), (w, y)],
            fill=(int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t)),
        )

    grid_col = (pal["accent"][0] // 7 + 12, pal["accent"][1] // 7 + 12, pal["accent"][2] // 7 + 18)
    for x in range(0, w, 45):
        draw.line([(x, 0), (x, h)], fill=grid_col, width=1)
    for y in range(0, h, 45):
        draw.line([(0, y), (w, y)], fill=grid_col, width=1)

    tier_name = str(tx.get("tier") or compute_donation_tier(int(tx.get("amount") or 0)))
    tier_col, tier_label = TIER_STYLES.get(tier_name, TIER_STYLES["Bronze"])
    if tx.get("is_test"):
        tier_label = f"TEST • {tier_label}"

    pad = 26
    draw.rounded_rectangle([pad, pad, w - pad, h - pad], radius=22, fill=pal["panel"], outline=tier_col, width=3)
    draw.rounded_rectangle([pad + 6, pad + 6, w - pad - 6, h - pad - 6], radius=18, outline=pal["accent"], width=1)

    for cx, cy, dx, dy in [
        (pad, pad, 34, 34),
        (w - pad, pad, -34, 34),
        (pad, h - pad, 34, -34),
        (w - pad, h - pad, -34, -34),
    ]:
        draw.line([(cx, cy + dy), (cx, cy), (cx + dx, cy)], fill=pal["gold"], width=4)

    f_brand = _load_font(22, bold=True)
    f_badge = _load_font(16, bold=True)
    f_name = _load_font(38, bold=True)
    f_amount = _load_font(44, bold=True)
    f_msg = _load_font(20, bold=False)
    f_meta = _load_font(16, bold=False)

    draw.text((58, 52), "ΛΞTHERBØT  •  DONATION NEXUS", font=f_brand, fill=pal["secondary"])
    pill_w = max(170, len(tier_label) * 11 + 36)
    draw.rounded_rectangle([w - 58 - pill_w, 48, w - 58, 86], radius=19, fill=tier_col)
    draw.text((w - 58 - pill_w + 18, 58), tier_label, font=f_badge, fill=(12, 10, 18))

    draw.line([(58, 104), (w - 58, 104)], fill=pal["accent"], width=2)

    supporter = str(tx.get("supporter_name") or "Anonymous")[:28]
    amount_txt = format_idr(int(tx.get("amount") or 0))
    draw.text((58, 126), supporter, font=f_name, fill=pal["text"])
    draw.text((58, 182), amount_txt, font=f_amount, fill=pal["gold"])

    raw_msg = str(tx.get("message") or "").strip()
    if not raw_msg:
        raw_msg = "Terima kasih telah mendukung pengembangan ΛΞTHERBØT!"
    wrapped = textwrap.wrap(raw_msg, width=54)[:3]
    draw.rounded_rectangle([58, 250, w - 58, 336], radius=12, fill=(12, 12, 22), outline=pal["accent"], width=1)
    msg_y = 264
    for line in wrapped:
        draw.text((76, msg_y), line, font=f_msg, fill=pal["text"])
        msg_y += 24

    prov = str(tx.get("provider") or "unknown").upper()
    if prov == "SOCIABUZZ":
        prov = "SOCIABUZZ TRIBE"
    time_txt = _format_wib_time(str(tx.get("received_at") or ""))
    draw.text((58, 354), f"VIA {prov}", font=f_badge, fill=pal["secondary"])
    tx_short = str(tx.get("transaction_id") or "")[:18]
    draw.text((280, 355), f"ID: {tx_short}", font=f_meta, fill=pal["muted"])
    draw.text((w - 280, 355), time_txt, font=f_meta, fill=pal["muted"])

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
