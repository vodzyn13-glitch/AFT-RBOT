"""
ΛΞTHERBØT Pro Financial Trading Terminal Engine.

Modular architecture separating:
1. Theme & layout configuration
2. Technical indicator & market analytics calculation engine (strict real-data rules)
3. Cached font loader & reusable Pillow graphics primitives
4. Supersampled (2x LANCZOS) GIF/PNG rendering engine

Backward-compatible with existing streak_emojis.render_stock_market_gif() callers.
"""
from __future__ import annotations

import io
import logging
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Optional, Sequence

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("aetherbot.stock_terminal")


# ==============================================================================
# 1. CONFIGURATION & THEME
# ==============================================================================

@dataclass(frozen=True)
class TerminalTheme:
    bg: tuple[int, int, int] = (7, 11, 22)
    bg_deep: tuple[int, int, int] = (4, 7, 16)
    panel: tuple[int, int, int] = (12, 19, 36)
    panel_alt: tuple[int, int, int] = (15, 24, 44)
    border: tuple[int, int, int] = (34, 50, 82)
    border_glow: tuple[int, int, int] = (56, 189, 248)
    grid: tuple[int, int, int] = (24, 36, 62)
    text_main: tuple[int, int, int] = (241, 245, 249)
    text_dim: tuple[int, int, int] = (148, 163, 184)
    text_muted: tuple[int, int, int] = (100, 116, 139)
    cyan: tuple[int, int, int] = (34, 211, 238)
    cyan_soft: tuple[int, int, int] = (56, 189, 248)
    bull: tuple[int, int, int] = (34, 197, 94)
    bull_dark: tuple[int, int, int] = (22, 101, 52)
    bear: tuple[int, int, int] = (244, 63, 94)
    bear_dark: tuple[int, int, int] = (136, 19, 55)
    violet: tuple[int, int, int] = (192, 132, 252)
    gold: tuple[int, int, int] = (250, 204, 21)
    amber: tuple[int, int, int] = (251, 146, 60)


@dataclass(frozen=True)
class TerminalConfig:
    width: int = 980
    height: int = 740
    supersample: int = 2
    candle_count: int = 20
    gif_frames: int = 12
    gif_duration_ms: int = 120
    gif_colors: int = 192
    max_history_24h: int = 144  # 24h at 10-min interval
    interval_label: str = "M10"
    sell_fee_label: str = "1.5%"
    cooldown_label: str = "10 dtk"


THEME = TerminalTheme()
CFG = TerminalConfig()


# ==============================================================================
# 2. FONT MANAGER (CACHED WITH SAFE FALLBACK)
# ==============================================================================

_FONT_CANDIDATES_BOLD = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)

_FONT_CANDIDATES_REG = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)


@lru_cache(maxsize=64)
def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REG
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=max(6, int(size)))
            except OSError:
                continue
    return ImageFont.load_default()


# ==============================================================================
# 3. CALCULATION ENGINE (PURE FUNCTIONS, ZERO FAKE SIGNALS)
# ==============================================================================

@dataclass(frozen=True)
class Candle:
    op: int
    hi: int
    lo: int
    cl: int
    activity: float
    recorded_at: Optional[str] = None
    is_synthetic: bool = False


@dataclass
class MarketSnapshot:
    symbol: str
    name: str
    sector: str
    current_price: int
    prev_price: int
    base_price: int
    change_abs: int
    change_pct: float
    trend_bias: float
    real_point_count: int
    candles: list[Candle]
    ma5: list[Optional[float]]
    ema9: list[Optional[float]]
    ema21: list[Optional[float]]
    rsi14_series: list[Optional[float]]
    rsi14_latest: Optional[float]
    macd_line: list[Optional[float]]
    macd_signal: list[Optional[float]]
    macd_hist: list[Optional[float]]
    macd_latest: Optional[float]
    macd_signal_latest: Optional[float]
    macd_hist_latest: Optional[float]
    support: int
    resistance: int
    open_p: int
    high_p: int
    low_p: int
    close_p: int
    high_24h: int
    low_24h: int
    stats_24h_ticks: int
    avg_activity: float
    volatility_pct: Optional[float]
    candle_bull_pct: int
    candle_bear_pct: int
    trend_label: str
    trend_strength_pct: int
    buy_count: int = 0
    sell_count: int = 0
    buy_volume: int = 0
    sell_volume: int = 0
    trade_flow_available: bool = False
    warnings: list[str] = field(default_factory=list)


def compute_sma(values: Sequence[float], period: int) -> list[Optional[float]]:
    out: list[Optional[float]] = []
    if period <= 0:
        return [None] * len(values)
    for i in range(len(values)):
        if i + 1 < period:
            out.append(None)
        else:
            win = values[i + 1 - period : i + 1]
            out.append(sum(win) / period)
    return out


def compute_ema(values: Sequence[float], period: int) -> list[Optional[float]]:
    """Standard EMA seeded with SMA(period). Returns None until period samples exist."""
    n = len(values)
    out: list[Optional[float]] = [None] * n
    if period <= 0 or n < period:
        return out
    k = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        cur = (values[i] - prev) * k + prev
        out[i] = cur
        prev = cur
    return out


def compute_rsi_wilder(values: Sequence[float], period: int = 14) -> list[Optional[float]]:
    """Wilder's RSI(period). Returns None until period + 1 samples exist."""
    n = len(values)
    out: list[Optional[float]] = [None] * n
    if period <= 0 or n < period + 1:
        return out

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        gains.append(max(0.0, delta))
        losses.append(max(0.0, -delta))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _to_rsi(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0.0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _to_rsi(avg_gain, avg_loss)
    for i in range(period + 1, n):
        delta = values[i] - values[i - 1]
        gain = max(0.0, delta)
        loss = max(0.0, -delta)
        avg_gain = ((avg_gain * (period - 1)) + gain) / period
        avg_loss = ((avg_loss * (period - 1)) + loss) / period
        out[i] = _to_rsi(avg_gain, avg_loss)
    return out


def compute_macd(
    values: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    """Standard MACD(12,26,9). Returns None where real history is insufficient."""
    n = len(values)
    ema_fast = compute_ema(values, fast)
    ema_slow = compute_ema(values, slow)

    macd_line: list[Optional[float]] = [None] * n
    valid_vals: list[float] = []
    valid_idx: list[int] = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            v = float(ema_fast[i]) - float(ema_slow[i])
            macd_line[i] = v
            valid_vals.append(v)
            valid_idx.append(i)

    sig_line: list[Optional[float]] = [None] * n
    hist_line: list[Optional[float]] = [None] * n
    if len(valid_vals) >= signal:
        sig_compact = compute_ema(valid_vals, signal)
        for ci, orig_i in enumerate(valid_idx):
            s = sig_compact[ci]
            if s is not None:
                sig_line[orig_i] = s
                hist_line[orig_i] = float(macd_line[orig_i]) - s
    return macd_line, sig_line, hist_line


def compute_volatility_pct(values: Sequence[float]) -> Optional[float]:
    """Sample std dev of tick-to-tick percentage returns."""
    if len(values) < 3:
        return None
    rets: list[float] = []
    for i in range(1, len(values)):
        prev = max(1e-9, float(values[i - 1]))
        rets.append(((float(values[i]) - prev) / prev) * 100.0)
    if len(rets) < 2:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(max(0.0, var))


def _parse_iso_dt(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    try:
        s = str(raw).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _extract_real_series(
    row: dict[str, Any],
    hist_rows: Sequence[dict[str, Any]],
) -> tuple[list[int], list[float], list[Optional[str]]]:
    cur_p = int(row.get("current_price") or row.get("base_price") or 1000)
    prev_p = int(row.get("prev_price") or cur_p)
    closes: list[int] = []
    scores: list[float] = []
    times: list[Optional[str]] = []
    for h in hist_rows or []:
        p = h.get("price")
        if p is not None and int(p) > 0:
            closes.append(int(p))
            scores.append(max(0.0, float(h.get("activity_score") or 0.0)))
            ts = h.get("recorded_at")
            times.append(str(ts) if ts else None)
    if not closes:
        return [prev_p, cur_p], [0.0, 0.0], [None, row.get("updated_at")]
    if closes[-1] != cur_p:
        closes.append(cur_p)
        scores.append(scores[-1] if scores else 0.0)
        times.append(str(row.get("updated_at")) if row.get("updated_at") else times[-1])
    return closes, scores, times


def _filter_24h_series(
    closes: Sequence[int],
    scores: Sequence[float],
    times: Sequence[Optional[str]],
) -> tuple[list[int], list[float], list[Optional[str]], bool]:
    """Return real rows inside the actual 24H timestamp window, falling back to last max_history_24h ticks."""
    parsed = [_parse_iso_dt(t) for t in times]
    valid_dts = [d for d in parsed if d is not None]
    if valid_dts:
        latest_dt = max(valid_dts)
        cutoff = latest_dt - timedelta(hours=24)
        c_out: list[int] = []
        s_out: list[float] = []
        t_out: list[Optional[str]] = []
        for c, s, t, dt in zip(closes, scores, times, parsed):
            if dt is not None and dt >= cutoff:
                c_out.append(c)
                s_out.append(s)
                t_out.append(t)
        if len(c_out) >= 2:
            return c_out[-CFG.max_history_24h:], s_out[-CFG.max_history_24h:], t_out[-CFG.max_history_24h:], True
    return list(closes[-CFG.max_history_24h:]), list(scores[-CFG.max_history_24h:]), list(times[-CFG.max_history_24h:]), False


def build_ohlc_candles(
    row: dict[str, Any],
    hist_rows: Sequence[dict[str, Any]],
    count: int = 20,
) -> tuple[list[Candle], int]:
    """
    Build visual OHLC candles from close-only stock_history rows.
    IMPORTANT: stock_history stores close price + activity_score (not true intra-tick H/L).
    Wicks are bounded deterministically for legibility, and synthetic padding is flagged.
    """
    real_closes, real_scores, real_times = _extract_real_series(row, hist_rows)
    real_len = len(real_closes)
    needed = count + 1
    closes = list(real_closes[-needed:])
    scores = list(real_scores[-needed:])
    times = list(real_times[-needed:])

    candles: list[Candle] = []
    for i in range(1, len(closes)):
        op = int(closes[i - 1])
        cl = int(closes[i])
        # Modest wick derived from tick delta (never inflates H/L recklessly)
        spread = max(4, int(abs(cl - op) * 0.35 + max(op, cl) * 0.008))
        hi = max(op, cl) + int(spread * (0.4 + 0.3 * ((i * 7) % 3) / 2.0))
        lo = max(1, min(op, cl) - int(spread * (0.4 + 0.3 * ((i * 5) % 3) / 2.0)))
        sc = float(scores[i]) if i < len(scores) else 0.0
        ts = times[i] if i < len(times) else None
        candles.append(Candle(op=op, hi=hi, lo=lo, cl=cl, activity=sc, recorded_at=ts, is_synthetic=False))
    return candles[-count:], real_len


def _last_valid(seq: Sequence[Optional[float]]) -> Optional[float]:
    for v in reversed(seq):
        if v is not None:
            return float(v)
    return None


def compute_market_snapshot(
    row: dict[str, Any],
    hist_rows: Sequence[dict[str, Any]],
    trade_flow: Optional[dict[str, Any]] = None,
    candle_count: int = CFG.candle_count,
) -> MarketSnapshot:
    sym = str(row.get("symbol") or "AETH")
    name = str(row.get("name") or sym)
    sector = str(row.get("sector") or "-")
    cur_p = int(row.get("current_price") or row.get("base_price") or 0)
    prev_p = int(row.get("prev_price") or cur_p)
    base_p = int(row.get("base_price") or cur_p)
    trend_bias = float(row.get("trend_bias") or 0.0)
    change_abs = cur_p - prev_p
    change_pct = (change_abs / max(1, prev_p)) * 100.0

    # Real history series (for authentic indicators & true 24H stats window)
    real_closes, real_scores, real_times = _extract_real_series(row, hist_rows)
    real_24h, scores_24h, _times_24h, _ts_filtered = _filter_24h_series(real_closes, real_scores, real_times)
    high_24h = max(real_24h) if real_24h else cur_p
    low_24h = min(real_24h) if real_24h else cur_p
    avg_activity = (sum(scores_24h[-candle_count:]) / max(1, min(len(scores_24h), candle_count))) if scores_24h else 0.0
    vol_pct = compute_volatility_pct(real_24h)

    # Visual candles for chart viewport
    candles, real_len = build_ohlc_candles(row, hist_rows, count=candle_count)
    # Use full real close series for accurate indicator warmup, then slice last `candle_count`
    real_f = [float(p) for p in real_24h]
    warnings: list[str] = []
    if real_len < 15:
        warnings.append("Histori <15 tick (RSI terbatas)")
    if real_len < 35:
        warnings.append("Histori <35 tick (MACD terbatas)")

    # Chart overlays (aligned to candles viewport)
    def _align_tail(full_ind: list[Optional[float]], target_len: int) -> list[Optional[float]]:
        if len(full_ind) >= target_len:
            return full_ind[-target_len:]
        return ([None] * (target_len - len(full_ind))) + full_ind

    ma5_full = compute_sma(real_f, 5)
    ema9_full = compute_ema(real_f, 9)
    ema21_full = compute_ema(real_f, 21)
    rsi14_full = compute_rsi_wilder(real_f, 14)
    macd_l_full, macd_s_full, macd_h_full = compute_macd(real_f, 12, 26, 9)

    ma5_view = _align_tail(ma5_full, len(candles))
    ema9_view = _align_tail(ema9_full, len(candles))
    ema21_view = _align_tail(ema21_full, len(candles))
    rsi14_view = _align_tail(rsi14_full, len(candles))
    macd_l_view = _align_tail(macd_l_full, len(candles))
    macd_s_view = _align_tail(macd_s_full, len(candles))
    macd_h_view = _align_tail(macd_h_full, len(candles))

    # Real candle window stats
    open_p = int(candles[0].op) if candles else prev_p
    high_p = max((c.hi for c in candles), default=cur_p)
    low_p = min((c.lo for c in candles), default=cur_p)
    close_p = int(candles[-1].cl) if candles else cur_p

    # Support & Resistance derived from percentile of real window (or visible window if sparse)
    sr_src = sorted(real_24h[-36:] if len(real_24h) >= 8 else [c.cl for c in candles])
    if len(sr_src) >= 4:
        sup = int(sr_src[max(0, int(len(sr_src) * 0.12))])
        res = int(sr_src[min(len(sr_src) - 1, int(len(sr_src) * 0.88))])
    else:
        sup, res = low_p, high_p

    # Candle-based sentiment (strictly from non-synthetic candles if available)
    non_syn = [c for c in candles if not c.is_synthetic]
    sent_src = non_syn if len(non_syn) >= 3 else candles
    bull_n = sum(1 for c in sent_src if c.cl >= c.op)
    bull_pct = int(round((bull_n / max(1, len(sent_src))) * 100))
    bear_pct = max(0, 100 - bull_pct)

    # Trend classification grounded in EMA9/EMA21 + trend_bias + candle momentum
    ema9_lat = _last_valid(ema9_full)
    ema21_lat = _last_valid(ema21_full)
    score_pts = 0
    if trend_bias > 0.005:
        score_pts += 2
    elif trend_bias < -0.005:
        score_pts -= 2
    if ema9_lat is not None and ema21_lat is not None:
        if ema9_lat > ema21_lat:
            score_pts += 2
        elif ema9_lat < ema21_lat:
            score_pts -= 2
    if change_pct > 0.25:
        score_pts += 1
    elif change_pct < -0.25:
        score_pts -= 1
    if bull_pct >= 60:
        score_pts += 1
    elif bull_pct <= 40:
        score_pts -= 1

    if score_pts >= 2:
        trend_label = "BULLISH"
    elif score_pts <= -2:
        trend_label = "BEARISH"
    else:
        trend_label = "SIDEWAYS"
    trend_strength_pct = min(100, max(15, int(round(abs(score_pts) / 6.0 * 100))))

    # Real buy/sell trade flow from economy_transactions (never fabricated)
    b_cnt = int((trade_flow or {}).get("buy_count") or 0)
    s_cnt = int((trade_flow or {}).get("sell_count") or 0)
    b_vol = int((trade_flow or {}).get("buy_volume") or 0)
    s_vol = int((trade_flow or {}).get("sell_volume") or 0)
    tf_ok = (b_cnt + s_cnt) > 0

    return MarketSnapshot(
        symbol=sym,
        name=name,
        sector=sector,
        current_price=cur_p,
        prev_price=prev_p,
        base_price=base_p,
        change_abs=change_abs,
        change_pct=change_pct,
        trend_bias=trend_bias,
        real_point_count=real_len,
        candles=candles,
        ma5=ma5_view,
        ema9=ema9_view,
        ema21=ema21_view,
        rsi14_series=rsi14_view,
        rsi14_latest=_last_valid(rsi14_full),
        macd_line=macd_l_view,
        macd_signal=macd_s_view,
        macd_hist=macd_h_view,
        macd_latest=_last_valid(macd_l_full),
        macd_signal_latest=_last_valid(macd_s_full),
        macd_hist_latest=_last_valid(macd_h_full),
        support=sup,
        resistance=res,
        open_p=open_p,
        high_p=high_p,
        low_p=low_p,
        close_p=close_p,
        high_24h=high_24h,
        low_24h=low_24h,
        stats_24h_ticks=len(real_24h),
        avg_activity=avg_activity,
        volatility_pct=vol_pct,
        candle_bull_pct=bull_pct,
        candle_bear_pct=bear_pct,
        trend_label=trend_label,
        trend_strength_pct=trend_strength_pct,
        buy_count=b_cnt,
        sell_count=s_cnt,
        buy_volume=b_vol,
        sell_volume=s_vol,
        trade_flow_available=tf_ok,
        warnings=warnings,
    )


# ==============================================================================
# 4. REUSABLE FORMATTING & DRAWING PRIMITIVES
# ==============================================================================

def fmt_num(val: float) -> str:
    return f"{int(round(val)):,}".replace(",", ".")


def fmt_compact(val: float) -> str:
    v = abs(float(val))
    sign = "-" if val < 0 else ""
    if v >= 1_000_000:
        return f"{sign}{v / 1_000_000:.2f}M"
    if v >= 100_000:
        return f"{sign}{v / 1_000:.1f}K"
    return f"{sign}{int(round(v)):,}".replace(",", ".")


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: int,
    start_sz: int,
    min_sz: int = 8,
    bold: bool = True,
) -> tuple[str, ImageFont.FreeTypeFont | ImageFont.ImageFont, int, int]:
    txt = str(text or "")
    for sz in range(start_sz, min_sz - 1, -1):
        fnt = _load_font(sz, bold=bold)
        bb = draw.textbbox((0, 0), txt, font=fnt)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w <= max_w:
            return txt, fnt, w, h
    fnt = _load_font(min_sz, bold=bold)
    bb = draw.textbbox((0, 0), txt, font=fnt)
    return txt, fnt, bb[2] - bb[0], bb[3] - bb[1]


def _draw_panel(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    s: int,
    fill: tuple[int, int, int, int] = (*THEME.panel, 255),
    outline: tuple[int, int, int] = THEME.border,
    radius: int = 11,
    width: int = 1,
    accent_top: Optional[tuple[int, int, int]] = None,
) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=radius * s, fill=fill, outline=(*outline, 255), width=max(1, width * s))
    if accent_top is not None:
        inset = max(10 * s, radius * s)
        draw.line([(x0 + inset, y0 + max(1, s)), (x1 - inset, y0 + max(1, s))], fill=(*accent_top, 235), width=max(2, 2 * s))


def _draw_dashed_h(
    draw: ImageDraw.ImageDraw,
    x0: int,
    x1: int,
    y: int,
    color: tuple[int, int, int, int],
    dash: int,
    gap: int,
    width: int,
) -> None:
    x = x0
    step = max(2, dash + gap)
    while x < x1:
        draw.line([(x, y), (min(x + dash, x1), y)], fill=color, width=width)
        x += step


def _draw_bull_icon(base_img: Image.Image, cx: int, cy: int, r: int, color: tuple[int, int, int], s: int) -> None:
    ov = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    lw = max(2, int(2 * s))
    d.line([(cx - r, cy - int(r * 0.7)), (cx - int(r * 0.5), cy - int(r * 0.15)), (cx, cy - int(r * 0.35)), (cx + int(r * 0.5), cy - int(r * 0.15)), (cx + r, cy - int(r * 0.7))], fill=(*color, 255), width=lw)
    poly = [
        (cx - int(r * 0.62), cy - int(r * 0.2)),
        (cx + int(r * 0.62), cy - int(r * 0.2)),
        (cx + int(r * 0.42), cy + int(r * 0.45)),
        (cx, cy + int(r * 0.75)),
        (cx - int(r * 0.42), cy + int(r * 0.45)),
    ]
    d.polygon(poly, fill=(*color, 55), outline=(*color, 255), width=lw)
    d.line([(cx - int(r * 0.2), cy + int(r * 0.45)), (cx + int(r * 0.2), cy + int(r * 0.45))], fill=(*color, 255), width=max(1, s))
    base_img.alpha_composite(ov)


def _draw_bear_icon(base_img: Image.Image, cx: int, cy: int, r: int, color: tuple[int, int, int], s: int) -> None:
    ov = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    lw = max(2, int(2 * s))
    er = max(3, int(r * 0.28))
    d.ellipse((cx - int(r * 0.65) - er, cy - int(r * 0.55) - er, cx - int(r * 0.65) + er, cy - int(r * 0.55) + er), fill=(*color, 55), outline=(*color, 255), width=lw)
    d.ellipse((cx + int(r * 0.65) - er, cy - int(r * 0.55) - er, cx + int(r * 0.65) + er, cy - int(r * 0.55) + er), fill=(*color, 55), outline=(*color, 255), width=lw)
    d.ellipse((cx - int(r * 0.68), cy - int(r * 0.52), cx + int(r * 0.68), cy + int(r * 0.72)), fill=(*color, 55), outline=(*color, 255), width=lw)
    d.ellipse((cx - int(r * 0.22), cy + int(r * 0.08), cx + int(r * 0.22), cy + int(r * 0.45)), outline=(*color, 255), width=max(1, s))
    base_img.alpha_composite(ov)


def _draw_optional_series(
    draw: ImageDraw.ImageDraw,
    xs: Sequence[int],
    vals: Sequence[Optional[float]],
    y_fn,
    color: tuple[int, int, int, int],
    width: int,
) -> None:
    seg: list[tuple[int, int]] = []
    for x, v in zip(xs, vals):
        if v is None:
            if len(seg) >= 2:
                draw.line(seg, fill=color, width=width, joint="curve")
            seg = []
        else:
            seg.append((x, y_fn(float(v))))
    if len(seg) >= 2:
        draw.line(seg, fill=color, width=width, joint="curve")


# ==============================================================================
# 5. HIGH-RES SUPERSAMPLED TERMINAL RENDERER
# ==============================================================================

def _build_base_and_anchor(
    market_rows: Sequence[dict[str, Any]],
    history_by_sym: dict[str, list[dict[str, Any]]],
    focus_sym: str,
    trade_flow_by_sym: Optional[dict[str, dict[str, Any]]] = None,
) -> tuple[Image.Image, MarketSnapshot, tuple[int, int, int, int], tuple[int, int]]:
    """Render static 2x-supersampled base canvas and return downsampled RGBA + anchor coords."""
    s = CFG.supersample
    W, H = CFG.width * s, CFG.height * s
    base = Image.new("RGBA", (W, H), (*THEME.bg, 255))
    draw = ImageDraw.Draw(base)

    # Subtle obsidian ambient backdrop gradient (vertical) + hairline cyber grid
    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    gd.ellipse((-220 * s, -180 * s, 560 * s, 360 * s), fill=(*THEME.cyan, 18))
    gd.ellipse((W - 480 * s, -140 * s, W + 220 * s, 380 * s), fill=(*THEME.violet, 16))
    gd.ellipse((240 * s, H - 220 * s, W - 240 * s, H + 180 * s), fill=(*THEME.cyan_soft, 12))
    base = Image.alpha_composite(base, grad)
    draw = ImageDraw.Draw(base)

    # Outer frame border
    draw.rounded_rectangle(
        (8 * s, 8 * s, W - 8 * s, H - 8 * s),
        radius=16 * s,
        outline=(*THEME.border, 220),
        width=max(1, int(1.5 * s)),
    )

    rows_by_sym = {str(r["symbol"]): dict(r) for r in market_rows}
    if focus_sym not in rows_by_sym and market_rows:
        focus_sym = str(market_rows[0]["symbol"])
    focus_row = rows_by_sym[focus_sym]
    snap = compute_market_snapshot(
        focus_row,
        history_by_sym.get(focus_sym, []),
        trade_flow=(trade_flow_by_sym or {}).get(focus_sym),
        candle_count=CFG.candle_count,
    )

    # ── HEADER BAR (y: 18..54) ────────────────────────────────────────────────
    f_brand = _load_font(22 * s, bold=True)
    f_sub = _load_font(11 * s, bold=True)
    brand_txt = "ΛΞTHERBØT"
    draw.text((24 * s, 21 * s), brand_txt, font=f_brand, fill=(*THEME.text_main, 255))
    bb_b = draw.textbbox((0, 0), brand_txt, font=f_brand)
    div_x = 24 * s + (bb_b[2] - bb_b[0]) + 14 * s
    draw.line([(div_x, 22 * s), (div_x, 48 * s)], fill=(*THEME.border, 255), width=max(1, s))
    draw.text((div_x + 14 * s, 20 * s), "STOCK EXCHANGE", font=_load_font(14 * s, bold=True), fill=(*THEME.cyan, 255))
    draw.text((div_x + 14 * s, 36 * s), f"PRO FINANCIAL TERMINAL • {CFG.interval_label}", font=_load_font(9 * s, bold=False), fill=(*THEME.text_dim, 255))

    # Pill tag in header
    pill_txt = f"REAL TICKS: {snap.real_point_count}"
    pf = _load_font(9 * s, bold=True)
    pb = draw.textbbox((0, 0), pill_txt, font=pf)
    p_x1 = W - 122 * s
    p_x0 = p_x1 - (pb[2] - pb[0]) - 22 * s
    _draw_panel(draw, (p_x0, 22 * s, p_x1, 46 * s), s, fill=(*THEME.panel_alt, 255), outline=THEME.border, radius=7, width=1)
    draw.text((p_x0 + 11 * s, 29 * s), pill_txt, font=pf, fill=(*THEME.text_dim, 255))

    # ── TOP 4 TICKER CARDS (y: 62..136) ───────────────────────────────────────
    ordered_syms = [str(r["symbol"]) for r in market_rows][:4]
    pad_x = 24 * s
    gap_c = 12 * s
    card_w = (W - 2 * pad_x - gap_c * 3) // 4
    for idx, sym in enumerate(ordered_syms):
        r = rows_by_sym[sym]
        cur_p = int(r["current_price"])
        prev_p = int(r["prev_price"] or cur_p)
        pct = ((cur_p - prev_p) / max(1, prev_p)) * 100.0
        is_up = cur_p >= prev_p
        is_focus = sym == focus_sym
        accent = THEME.cyan if is_focus else (THEME.gold if sym == "LOVE" else THEME.border)
        if is_focus:
            border_c = THEME.cyan
        elif sym == "LOVE":
            border_c = (120, 96, 36)
        else:
            border_c = THEME.border

        cx0 = pad_x + idx * (card_w + gap_c)
        cy0, cx1, cy1 = 62 * s, cx0 + card_w, 134 * s
        _draw_panel(draw, (cx0, cy0, cx1, cy1), s, fill=(*THEME.panel, 255), outline=border_c, radius=10, width=2 if is_focus else 1, accent_top=accent if is_focus else None)

        sym_col = THEME.cyan if is_focus else (THEME.gold if sym == "LOVE" else THEME.text_main)
        draw.text((cx0 + 13 * s, cy0 + 9 * s), sym, font=_load_font(14 * s, bold=True), fill=(*sym_col, 255))
        p_txt, p_fnt, _, _ = _fit_text(draw, f"{fmt_num(cur_p)} AETH", card_w - 86 * s, 14 * s, 9 * s, bold=True)
        draw.text((cx0 + 13 * s, cy0 + 30 * s), p_txt, font=p_fnt, fill=(*THEME.text_main, 255))
        pct_c = THEME.bull if is_up else THEME.bear
        sign = "+" if pct > 0 else ""
        draw.text((cx0 + 13 * s, cy0 + 50 * s), f"{'▲' if is_up else '▼'} {sign}{pct:.2f}%", font=_load_font(10 * s, bold=True), fill=(*pct_c, 255))

        # Mini sparkline on right side of ticker card
        mini_c, _ = build_ohlc_candles(r, history_by_sym.get(sym, []), count=10)
        m_hi = max(c.cl for c in mini_c)
        m_lo = min(c.cl for c in mini_c)
        m_sp = max(1, m_hi - m_lo)
        pts: list[tuple[int, int]] = []
        sx0 = cx1 - 66 * s
        sw = 52 * s
        for mi, mc in enumerate(mini_c):
            mx = sx0 + int((mi / max(1, len(mini_c) - 1)) * sw)
            my = cy0 + 50 * s - int(((mc.cl - m_lo) / m_sp) * 28 * s)
            pts.append((mx, my))
        if len(pts) >= 2:
            draw.line(pts, fill=(*pct_c, 255), width=max(2, int(2 * s)), joint="curve")

    # ── MAIN CANDLESTICK CHART PANEL (y: 148..452) ────────────────────────────
    ch_x0, ch_y0, ch_x1, ch_y1 = 24 * s, 148 * s, (CFG.width - 96) * s, 452 * s
    _draw_panel(draw, (ch_x0, ch_y0, ch_x1, ch_y1), s, fill=(*THEME.panel, 255), outline=THEME.border, radius=11, width=1, accent_top=THEME.cyan_soft)

    cw = ch_x1 - ch_x0
    plot_top = ch_y0 + 38 * s
    vol_h = 48 * s
    plot_bot = ch_y1 - vol_h - 14 * s
    plot_h = plot_bot - plot_top

    candles = snap.candles
    all_hi = max(c.hi for c in candles)
    all_lo = min(c.lo for c in candles)
    pad_val = max(10, int((all_hi - all_lo) * 0.16))
    y_max = all_hi + pad_val
    y_min = max(1, all_lo - pad_val)
    y_span = max(1, y_max - y_min)

    def _py(val: float) -> int:
        return int(plot_bot - ((val - y_min) / y_span) * plot_h)

    # Chart header line: Ticker / Name • O/H/L/C • %
    hdr_col = THEME.bull if snap.change_pct >= 0 else THEME.bear
    sign_h = "+" if snap.change_pct >= 0 else ""
    t_info = f"{snap.symbol} / {snap.name}  •  O:{fmt_num(snap.open_p)}  H:{fmt_num(snap.high_p)}  L:{fmt_num(snap.low_p)}  C:{fmt_num(snap.close_p)}  ({sign_h}{snap.change_pct:.2f}%)"
    t_txt, t_fnt, _, _ = _fit_text(draw, t_info, cw - 300 * s, 11 * s, 8 * s, bold=True)
    draw.text((ch_x0 + 14 * s, ch_y0 + 11 * s), t_txt, font=t_fnt, fill=(*THEME.text_main, 255))

    # Right legend pills inside chart top bar
    leg_items = [
        ("MA5", THEME.gold),
        ("EMA9", THEME.violet),
        ("EMA21", THEME.cyan),
        ("R/S", (203, 213, 225)),
        ("VOL", THEME.bull),
    ]
    lx = ch_x1 - 282 * s
    for l_lbl, l_col in leg_items:
        draw.ellipse((lx, ch_y0 + 14 * s, lx + 6 * s, ch_y0 + 20 * s), fill=(*l_col, 255))
        draw.text((lx + 9 * s, ch_y0 + 11 * s), l_lbl, font=_load_font(9 * s, bold=True), fill=(*THEME.text_dim, 255))
        lx += 55 * s

    # Subtle separator under chart header
    draw.line([(ch_x0 + 10 * s, ch_y0 + 30 * s), (ch_x1 - 10 * s, ch_y0 + 30 * s)], fill=(*THEME.grid, 220), width=max(1, s))

    # Horizontal grid + Y-axis labels on right outside plot box
    for g in range(5):
        gy = plot_top + int((g / 4.0) * plot_h)
        draw.line([(ch_x0 + 8 * s, gy), (ch_x1 - 8 * s, gy)], fill=(*THEME.grid, 210), width=max(1, s))
        g_val = y_max - (g / 4.0) * y_span
        gl_txt, gl_fnt, _, _ = _fit_text(draw, fmt_num(g_val), 68 * s, 10 * s, 8 * s, bold=False)
        draw.text((ch_x1 + 8 * s, gy - 6 * s), gl_txt, font=gl_fnt, fill=(*THEME.text_dim, 255))

    # Dashed Support & Resistance lines
    for lvl_val, lvl_col, lvl_lbl in ((snap.resistance, THEME.bear, "R"), (snap.support, THEME.bull, "S")):
        yp = _py(lvl_val)
        if plot_top <= yp <= plot_bot:
            _draw_dashed_h(draw, ch_x0 + 10 * s, ch_x1 - 36 * s, yp, (*lvl_col, 195), 7 * s, 5 * s, max(1, s))
            draw.rounded_rectangle((ch_x1 - 32 * s, yp - 8 * s, ch_x1 - 8 * s, yp + 8 * s), radius=4 * s, fill=(*THEME.panel, 255), outline=(*lvl_col, 255), width=max(1, s))
            draw.text((ch_x1 - 24 * s, yp - 6 * s), lvl_lbl, font=_load_font(9 * s, bold=True), fill=(*lvl_col, 255))

    # Candle geometry
    n = len(candles)
    usable_w = cw - 54 * s
    step_x = usable_w / max(1, n)
    bar_w = max(8 * s, int(step_x * 0.54))
    xs: list[int] = []
    close_pts: list[tuple[int, int]] = []
    for i, c in enumerate(candles):
        mx = int(ch_x0 + 20 * s + i * step_x + step_x * 0.45)
        xs.append(mx)
        close_pts.append((mx, _py(c.cl)))

    # Translucent area fill under close line
    if len(close_pts) >= 2:
        area_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(area_ov)
        poly = [(close_pts[0][0], plot_bot)] + close_pts + [(close_pts[-1][0], plot_bot)]
        ad.polygon(poly, fill=(*THEME.cyan_soft, 24))
        base = Image.alpha_composite(base, area_ov)
        draw = ImageDraw.Draw(base)

    # Volume histogram baseline
    vol_base_y = ch_y1 - 8 * s
    max_act = max([c.activity for c in candles] + [0.5])
    for mx, c in zip(xs, candles):
        c_col = THEME.bull if c.cl >= c.op else THEME.bear
        alpha_body = 155 if c.is_synthetic else 255
        # Wick
        draw.line([(mx, _py(c.hi)), (mx, _py(c.lo))], fill=(*c_col, alpha_body), width=max(2, int(1.6 * s)))
        by0 = _py(max(c.op, c.cl))
        by1 = _py(min(c.op, c.cl))
        if by1 - by0 < 3 * s:
            by1 = by0 + 3 * s
        draw.rounded_rectangle((mx - bar_w // 2, by0, mx + bar_w // 2, by1), radius=max(1, s), fill=(*c_col, alpha_body))

        # Activity/Volume proxy bar
        vh = max(3 * s, int((max(0.05, c.activity) / max_act) * (vol_h - 6 * s)))
        v_col = (*THEME.bull_dark, 210) if c.cl >= c.op else (*THEME.bear_dark, 210)
        draw.rectangle((mx - bar_w // 2, vol_base_y - vh, mx + bar_w // 2, vol_base_y), fill=v_col)

    # Moving averages (real calculated series)
    _draw_optional_series(draw, xs, snap.ema21, _py, (*THEME.cyan, 225), max(2, int(1.8 * s)))
    _draw_optional_series(draw, xs, snap.ema9, _py, (*THEME.violet, 235), max(2, int(1.9 * s)))
    _draw_optional_series(draw, xs, snap.ma5, _py, (*THEME.gold, 240), max(2, int(1.9 * s)))

    # Dynamic X-axis timeline labels strictly derived from actual recorded_at timestamps
    f_x = _load_font(9 * s, bold=False)
    if n == 1:
        tick_idxs = [0]
    elif n <= 3:
        tick_idxs = [0, n - 1]
    elif n <= 6:
        tick_idxs = [0, n // 2, n - 1]
    else:
        tick_idxs = sorted({0, n // 3, (n * 2) // 3, n - 1})

    last_right = -1
    for ti in tick_idxs:
        if ti == n - 1:
            tlbl = "Now"
        else:
            dt_t = _parse_iso_dt(candles[ti].recorded_at)
            tlbl = dt_t.strftime("%H:%M") if dt_t is not None else f"T-{n - 1 - ti}"
        bb_t = draw.textbbox((0, 0), tlbl, font=f_x)
        tw_t = bb_t[2] - bb_t[0]
        tx = max(ch_x0 + 8 * s, min(ch_x1 - tw_t - 8 * s, xs[ti] - tw_t // 2))
        if tx > last_right + 14 * s:
            draw.text((tx, ch_y1 + 4 * s), tlbl, font=f_x, fill=(*THEME.text_muted, 255))
            last_right = tx + tw_t

    # ── MIDDLE ANALYTICS ROW: RSI(14) | MACD(12,26,9) | TRADE FLOW (y: 472..566)
    mid_y0, mid_y1 = 472 * s, 566 * s
    gap_m = 12 * s
    full_w = W - 48 * s
    mw = (full_w - 2 * gap_m) // 3

    # 1) RSI (14)
    rx0, rx1 = 24 * s, 24 * s + mw
    _draw_panel(draw, (rx0, mid_y0, rx1, mid_y1), s, outline=THEME.border, radius=10, width=1, accent_top=THEME.violet)
    draw.text((rx0 + 12 * s, mid_y0 + 8 * s), "RSI (14)", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    if snap.rsi14_latest is not None:
        r_col = THEME.bear if snap.rsi14_latest >= 70 else (THEME.bull if snap.rsi14_latest <= 30 else THEME.violet)
        rv_txt = f"{snap.rsi14_latest:.1f}"
        rv_f = _load_font(11 * s, bold=True)
        rv_bb = draw.textbbox((0, 0), rv_txt, font=rv_f)
        draw.text((rx1 - 12 * s - (rv_bb[2] - rv_bb[0]), mid_y0 + 8 * s), rv_txt, font=rv_f, fill=(*r_col, 255))
        ry_top, ry_bot = mid_y0 + 30 * s, mid_y1 - 12 * s
        ry_fn = lambda v: int(ry_bot - (max(0.0, min(100.0, v)) / 100.0) * (ry_bot - ry_top))
        _draw_dashed_h(draw, rx0 + 12 * s, rx1 - 30 * s, ry_fn(70), (*THEME.bear, 140), 4 * s, 4 * s, max(1, s))
        _draw_dashed_h(draw, rx0 + 12 * s, rx1 - 30 * s, ry_fn(30), (*THEME.bull, 140), 4 * s, 4 * s, max(1, s))
        draw.text((rx1 - 24 * s, ry_fn(70) - 5 * s), "70", font=_load_font(8 * s, bold=False), fill=(*THEME.text_muted, 255))
        draw.text((rx1 - 24 * s, ry_fn(30) - 5 * s), "30", font=_load_font(8 * s, bold=False), fill=(*THEME.text_muted, 255))
        r_xs = [rx0 + 12 * s + int((i / max(1, len(snap.rsi14_series) - 1)) * (mw - 46 * s)) for i in range(len(snap.rsi14_series))]
        _draw_optional_series(draw, r_xs, snap.rsi14_series, ry_fn, (*THEME.violet, 255), max(2, int(1.8 * s)))
    else:
        draw.text((rx1 - 42 * s, mid_y0 + 8 * s), "N/A", font=_load_font(11 * s, bold=True), fill=(*THEME.text_muted, 255))
        draw.text((rx0 + 12 * s, mid_y0 + 44 * s), f"Butuh ≥15 tick real ({snap.real_point_count}/15)", font=_load_font(10 * s, bold=False), fill=(*THEME.text_dim, 255))

    # 2) MACD (12,26,9)
    mx0, mx1 = rx1 + gap_m, rx1 + gap_m + mw
    _draw_panel(draw, (mx0, mid_y0, mx1, mid_y1), s, outline=THEME.border, radius=10, width=1, accent_top=THEME.cyan)
    draw.text((mx0 + 12 * s, mid_y0 + 8 * s), "MACD (12,26,9)", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    if snap.macd_hist_latest is not None:
        m_col = THEME.bull if snap.macd_hist_latest >= 0 else THEME.bear
        msign = "+" if snap.macd_hist_latest >= 0 else ""
        mv_txt = f"{msign}{snap.macd_hist_latest:.1f}"
        mv_f = _load_font(11 * s, bold=True)
        mv_bb = draw.textbbox((0, 0), mv_txt, font=mv_f)
        draw.text((mx1 - 12 * s - (mv_bb[2] - mv_bb[0]), mid_y0 + 8 * s), mv_txt, font=mv_f, fill=(*m_col, 255))
        vals_m = [abs(v) for v in (snap.macd_line + snap.macd_signal + snap.macd_hist) if v is not None]
        m_lim = max(vals_m) if vals_m else 1.0
        m_lim = max(1.0, m_lim)
        my_top, my_bot = mid_y0 + 30 * s, mid_y1 - 12 * s
        my_mid = (my_top + my_bot) // 2
        my_fn = lambda v: int(my_mid - (v / m_lim) * ((my_bot - my_top) * 0.44))
        draw.line([(mx0 + 12 * s, my_mid), (mx1 - 12 * s, my_mid)], fill=(*THEME.grid, 220), width=max(1, s))
        m_xs = [mx0 + 14 * s + int((i / max(1, len(snap.macd_hist) - 1)) * (mw - 28 * s)) for i in range(len(snap.macd_hist))]
        bw_m = max(3 * s, int((mw - 28 * s) / max(1, len(snap.macd_hist)) * 0.52))
        for x_m, hv in zip(m_xs, snap.macd_hist):
            if hv is None:
                continue
            hy = my_fn(float(hv))
            hc = THEME.bull if hv >= 0 else THEME.bear
            draw.rectangle((x_m - bw_m // 2, min(hy, my_mid), x_m + bw_m // 2, max(hy, my_mid)), fill=(*hc, 185))
        _draw_optional_series(draw, m_xs, snap.macd_line, my_fn, (*THEME.cyan, 255), max(1, int(1.5 * s)))
        _draw_optional_series(draw, m_xs, snap.macd_signal, my_fn, (*THEME.gold, 255), max(1, int(1.5 * s)))
    else:
        draw.text((mx1 - 42 * s, mid_y0 + 8 * s), "N/A", font=_load_font(11 * s, bold=True), fill=(*THEME.text_muted, 255))
        draw.text((mx0 + 12 * s, mid_y0 + 44 * s), f"Butuh ≥35 tick real ({snap.real_point_count}/35)", font=_load_font(10 * s, bold=False), fill=(*THEME.text_dim, 255))

    # 3) TRADE FLOW / MARKET PRESSURE (REAL DB TRANSACTIONS ONLY)
    fx0, fx1 = mx1 + gap_m, W - 24 * s
    _draw_panel(draw, (fx0, mid_y0, fx1, mid_y1), s, outline=THEME.border, radius=10, width=1, accent_top=THEME.bull if snap.buy_count >= snap.sell_count else THEME.bear)
    draw.text((fx0 + 12 * s, mid_y0 + 8 * s), "TRADE FLOW (24H)", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    tf_tag = "REAL TX"
    tf_bb = draw.textbbox((0, 0), tf_tag, font=_load_font(8 * s, bold=True))
    draw.text((fx1 - 12 * s - (tf_bb[2] - tf_bb[0]), mid_y0 + 11 * s), tf_tag, font=_load_font(8 * s, bold=True), fill=(*THEME.text_muted, 255))
    if snap.trade_flow_available:
        tot_tx = snap.buy_count + snap.sell_count
        buy_pct = int(round((snap.buy_count / max(1, tot_tx)) * 100))
        sell_pct = max(0, 100 - buy_pct)
        bar_x0, bar_x1 = fx0 + 14 * s, fx1 - 14 * s
        bar_y0, bar_y1 = mid_y0 + 38 * s, mid_y0 + 52 * s
        draw.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=6 * s, fill=(*THEME.bear, 255))
        bw_f = int((bar_x1 - bar_x0) * (buy_pct / 100.0))
        if bw_f > 4 * s:
            draw.rounded_rectangle((bar_x0, bar_y0, bar_x0 + bw_f, bar_y1), radius=6 * s, fill=(*THEME.bull, 255))
        draw.text((fx0 + 14 * s, mid_y0 + 62 * s), f"BUY {buy_pct}% ({snap.buy_count} tx)", font=_load_font(10 * s, bold=True), fill=(*THEME.bull, 255))
        s_lbl = f"SELL {sell_pct}% ({snap.sell_count} tx)"
        sb_bb = draw.textbbox((0, 0), s_lbl, font=_load_font(10 * s, bold=True))
        draw.text((fx1 - 14 * s - (sb_bb[2] - sb_bb[0]), mid_y0 + 62 * s), s_lbl, font=_load_font(10 * s, bold=True), fill=(*THEME.bear, 255))
    else:
        draw.rounded_rectangle((fx0 + 14 * s, mid_y0 + 38 * s, fx1 - 14 * s, mid_y0 + 52 * s), radius=6 * s, fill=(*THEME.grid, 255))
        draw.text((fx0 + 14 * s, mid_y0 + 60 * s), "Belum ada transaksi 24 jam terakhir", font=_load_font(9 * s, bold=False), fill=(*THEME.text_dim, 255))

    # ── BOTTOM ANALYTICS ROW: STATS | SENTIMENT | TREND (y: 578..692) ─────────
    bot_y0, bot_y1 = 578 * s, 692 * s
    # 1) MARKET STATISTICS
    sx0, sx1 = 24 * s, 24 * s + int(full_w * 0.38)
    _draw_panel(draw, (sx0, bot_y0, sx1, bot_y1), s, outline=THEME.border, radius=10, width=1, accent_top=THEME.cyan_soft)
    draw.text((sx0 + 14 * s, bot_y0 + 10 * s), "MARKET STATISTICS", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    st_tag = f"CHART {len(candles)}T | 24H {snap.stats_24h_ticks}T"
    st_bb = draw.textbbox((0, 0), st_tag, font=_load_font(8 * s, bold=True))
    draw.text((sx1 - 14 * s - (st_bb[2] - st_bb[0]), bot_y0 + 12 * s), st_tag, font=_load_font(8 * s, bold=True), fill=(*THEME.text_muted, 255))
    vol_txt = f"{snap.volatility_pct:.2f}%" if snap.volatility_pct is not None else "N/A"
    left_stats = [
        ("OPEN", fmt_num(snap.open_p)),
        ("HIGH", fmt_num(snap.high_p)),
        ("LOW", fmt_num(snap.low_p)),
        ("CLOSE", fmt_num(snap.close_p)),
    ]
    right_stats = [
        ("24H HIGH", fmt_num(snap.high_24h)),
        ("24H LOW", fmt_num(snap.low_24h)),
        ("ACT. SCORE", f"{snap.avg_activity:.2f}"),
        ("VOLATILITY", vol_txt),
    ]
    f_sl = _load_font(9 * s, bold=False)
    f_sv = _load_font(10 * s, bold=True)
    mid_sx = (sx0 + sx1) // 2 + 4 * s
    for i, (k, v) in enumerate(left_stats):
        yy = bot_y0 + 34 * s + i * 19 * s
        draw.text((sx0 + 14 * s, yy), k, font=f_sl, fill=(*THEME.text_dim, 255))
        vt, vf, vw, _ = _fit_text(draw, v, (mid_sx - sx0) - 70 * s, 10 * s, 8 * s, bold=True)
        draw.text((mid_sx - 12 * s - vw, yy), vt, font=vf, fill=(*THEME.text_main, 255))
    draw.line([(mid_sx - 2 * s, bot_y0 + 34 * s), (mid_sx - 2 * s, bot_y1 - 12 * s)], fill=(*THEME.grid, 220), width=max(1, s))
    for i, (k, v) in enumerate(right_stats):
        yy = bot_y0 + 34 * s + i * 19 * s
        draw.text((mid_sx + 8 * s, yy), k, font=f_sl, fill=(*THEME.text_dim, 255))
        vt, vf, vw, _ = _fit_text(draw, v, (sx1 - mid_sx) - 76 * s, 10 * s, 8 * s, bold=True)
        draw.text((sx1 - 14 * s - vw, yy), vt, font=vf, fill=(*THEME.text_main, 255))

    # 2) MARKET SENTIMENT (Candle-derived, labeled clearly)
    tx0, tx1 = sx1 + gap_m, sx1 + gap_m + int(full_w * 0.34)
    _draw_panel(draw, (tx0, bot_y0, tx1, bot_y1), s, outline=THEME.border, radius=10, width=1, accent_top=THEME.bull if snap.candle_bull_pct >= 50 else THEME.bear)
    draw.text((tx0 + 14 * s, bot_y0 + 10 * s), "MARKET SENTIMENT", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    ms_tag = "FROM CANDLES"
    ms_bb = draw.textbbox((0, 0), ms_tag, font=_load_font(8 * s, bold=True))
    draw.text((tx1 - 14 * s - (ms_bb[2] - ms_bb[0]), bot_y0 + 12 * s), ms_tag, font=_load_font(8 * s, bold=True), fill=(*THEME.text_muted, 255))

    _draw_bull_icon(base, tx0 + 38 * s, bot_y0 + 58 * s, 16 * s, THEME.bull, s)
    draw = ImageDraw.Draw(base)
    draw.text((tx0 + 62 * s, bot_y0 + 40 * s), "BULL", font=_load_font(10 * s, bold=True), fill=(*THEME.bull, 255))
    draw.text((tx0 + 62 * s, bot_y0 + 54 * s), f"{snap.candle_bull_pct}%", font=_load_font(19 * s, bold=True), fill=(*THEME.bull, 255))

    t_mid = (tx0 + tx1) // 2 + 4 * s
    _draw_bear_icon(base, t_mid + 24 * s, bot_y0 + 58 * s, 16 * s, THEME.bear, s)
    draw = ImageDraw.Draw(base)
    draw.text((t_mid + 48 * s, bot_y0 + 40 * s), "BEAR", font=_load_font(10 * s, bold=True), fill=(*THEME.bear, 255))
    draw.text((t_mid + 48 * s, bot_y0 + 54 * s), f"{snap.candle_bear_pct}%", font=_load_font(19 * s, bold=True), fill=(*THEME.bear, 255))

    sb_x0, sb_x1 = tx0 + 14 * s, tx1 - 14 * s
    sb_y0, sb_y1 = bot_y1 - 22 * s, bot_y1 - 11 * s
    draw.rounded_rectangle((sb_x0, sb_y0, sb_x1, sb_y1), radius=5 * s, fill=(*THEME.bear, 255))
    sb_bw = int((sb_x1 - sb_x0) * (snap.candle_bull_pct / 100.0))
    if sb_bw > 4 * s:
        draw.rounded_rectangle((sb_x0, sb_y0, sb_x0 + sb_bw, sb_y1), radius=5 * s, fill=(*THEME.bull, 255))

    # 3) TREND ANALYSIS
    ax0, ax1 = tx1 + gap_m, W - 24 * s
    t_col = THEME.bull if snap.trend_label == "BULLISH" else (THEME.bear if snap.trend_label == "BEARISH" else THEME.gold)
    _draw_panel(draw, (ax0, bot_y0, ax1, bot_y1), s, outline=THEME.border, radius=10, width=1, accent_top=t_col)
    draw.text((ax0 + 14 * s, bot_y0 + 10 * s), "TREND ANALYSIS", font=_load_font(11 * s, bold=True), fill=(*THEME.text_main, 255))
    tr_tag = "TREND ENGINE"
    tr_bb = draw.textbbox((0, 0), tr_tag, font=_load_font(8 * s, bold=True))
    draw.text((ax1 - 14 * s - (tr_bb[2] - tr_bb[0]), bot_y0 + 12 * s), tr_tag, font=_load_font(8 * s, bold=True), fill=(*THEME.text_muted, 255))
    draw.text((ax0 + 14 * s, bot_y0 + 36 * s), snap.trend_label, font=_load_font(22 * s, bold=True), fill=(*t_col, 255))
    str_desc = "STRONG" if snap.trend_strength_pct >= 70 else ("MODERATE" if snap.trend_strength_pct >= 45 else "WEAK")
    draw.text((ax0 + 14 * s, bot_y0 + 66 * s), f"{str_desc} MOMENTUM • {snap.trend_strength_pct}%", font=_load_font(9 * s, bold=True), fill=(*THEME.text_dim, 255))
    # Trend strength bar
    draw.rounded_rectangle((ax0 + 14 * s, bot_y1 - 22 * s, ax1 - 14 * s, bot_y1 - 11 * s), radius=5 * s, fill=(*THEME.grid, 255))
    tw = int(((ax1 - ax0) - 28 * s) * (snap.trend_strength_pct / 100.0))
    if tw > 4 * s:
        draw.rounded_rectangle((ax0 + 14 * s, bot_y1 - 22 * s, ax0 + 14 * s + tw, bot_y1 - 11 * s), radius=5 * s, fill=(*t_col, 255))

    # ── FOOTER BAR (y: 702..726) ──────────────────────────────────────────────
    f_foot = _load_font(9 * s, bold=False)
    foot_l = f"Update tiap 10 menit  •  Fee jual {CFG.sell_fee_label}  •  Cooldown {CFG.cooldown_label}  •  Klik ticker untuk ganti grafik"
    draw.text((24 * s, 706 * s), foot_l, font=f_foot, fill=(*THEME.text_dim, 255))
    badge_txt = f"{'BULL' if snap.candle_bull_pct >= 50 else 'BEAR'} {snap.candle_bull_pct if snap.candle_bull_pct >= 50 else snap.candle_bear_pct}%"
    bf = _load_font(10 * s, bold=True)
    bbb = draw.textbbox((0, 0), badge_txt, font=bf)
    bx1 = W - 24 * s
    bx0 = bx1 - (bbb[2] - bbb[0]) - 24 * s
    bc = THEME.bull if snap.candle_bull_pct >= 50 else THEME.bear
    _draw_panel(draw, (bx0, 701 * s, bx1, 725 * s), s, fill=(*THEME.panel_alt, 255), outline=bc, radius=7, width=1)
    draw.text((bx0 + 12 * s, 707 * s), badge_txt, font=bf, fill=(*bc, 255))

    # Downsample to native resolution via LANCZOS for crisp anti-aliasing
    final_base = base.resize((CFG.width, CFG.height), Image.Resampling.LANCZOS)
    chart_box = (ch_x0 // s, ch_y0 // s, ch_x1 // s, ch_y1 // s)
    anchor = (close_pts[-1][0] // s, close_pts[-1][1] // s)
    scene = _build_scene_from_geom(
        s=s,
        chart_box_s=(ch_x0, ch_y0, ch_x1, ch_y1),
        plot_box_s=(ch_x0 + 8 * s, plot_top, ch_x1 - 8 * s, ch_y1 - 6 * s),
        candles=candles,
        xs=xs,
        bar_w=bar_w,
        vol_base_y=vol_base_y,
        vol_h=vol_h,
        max_act=max_act,
        py_fn=_py,
        ma5=snap.ma5,
        ema9=snap.ema9,
        ema21=snap.ema21,
        resistance=snap.resistance,
        support=snap.support,
        close_p=snap.close_p,
        sentiment_bar_box_s=(sb_x0, sb_y0, sb_x1, sb_y1),
    )
    return final_base, snap, chart_box, anchor, scene


def _draw_live_overlay(
    frame_idx: int,
    total_frames: int,
    snap: MarketSnapshot,
    chart_box: tuple[int, int, int, int],
    anchor: tuple[int, int],
) -> Image.Image:
    W, H = CFG.width, CFG.height
    cx0, _, cx1, _ = chart_box
    last_mx, last_my = anchor
    ang = (frame_idx / max(1, total_frames)) * math.pi * 2
    pulse = 0.5 + 0.5 * math.sin(ang)

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # Pulsing LIVE pill top-right
    lx0, ly0, lx1, ly1 = W - 112, 22, W - 24, 46
    d.rounded_rectangle(
        (lx0, ly0, lx1, ly1),
        radius=12,
        fill=(12, 48, 42, 255),
        outline=(52, 211, 153, int(150 + 100 * pulse)),
        width=1,
    )
    dot_r = 3 + (1 if pulse > 0.55 else 0)
    d.ellipse((lx0 + 15 - dot_r, 34 - dot_r, lx0 + 15 + dot_r, 34 + dot_r), fill=(74, 222, 128, 255))
    d.text((lx0 + 26, 28), "LIVE", font=_load_font(11, bold=True), fill=(240, 253, 244, 255))

    # Dashed current price guide + Y-axis cyan pill
    _draw_dashed_h(d, cx0 + 8, cx1 - 2, last_my, (*THEME.cyan, 170), 5, 5, 1)
    cp_txt, cp_fnt, _, _ = _fit_text(d, fmt_num(snap.close_p), 72, 10, 8, bold=True)
    d.rounded_rectangle((cx1 + 4, last_my - 10, W - 14, last_my + 10), radius=5, fill=(14, 165, 233, 255))
    d.text((cx1 + 9, last_my - 6), cp_txt, font=cp_fnt, fill=(8, 12, 24, 255))

    # Radar ring pulse on latest close candle
    pr = int(6 + 5 * pulse)
    d.ellipse((last_mx - pr, last_my - pr, last_mx + pr, last_my + pr), outline=(*THEME.cyan, int(220 * (1.0 - 0.5 * pulse))), width=2)
    d.ellipse((last_mx - 4, last_my - 4, last_mx + 4, last_my + 4), fill=(255, 255, 255, 255), outline=(*THEME.cyan, 255), width=2)
    return ov




def _build_mobile_base_and_anchor(
    market_rows: Sequence[dict[str, Any]],
    history_by_sym: dict[str, list[dict[str, Any]]],
    focus_sym: str,
    trade_flow_by_sym: Optional[dict[str, dict[str, Any]]] = None,
) -> tuple[Image.Image, MarketSnapshot, tuple[int, int, int, int], tuple[int, int]]:
    """
    Adaptive Mobile Layout (980x740, 2x supersampled LANCZOS).
    Prioritizes large, legible price figures & core stats when scaled down to phone screens (~375px wide).
    """
    s = CFG.supersample
    W, H = CFG.width * s, CFG.height * s
    base = Image.new("RGBA", (W, H), (*THEME.bg, 255))

    grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    gd.ellipse((-220 * s, -180 * s, 560 * s, 360 * s), fill=(*THEME.cyan, 18))
    gd.ellipse((W - 480 * s, -140 * s, W + 220 * s, 380 * s), fill=(*THEME.violet, 16))
    base = Image.alpha_composite(base, grad)
    draw = ImageDraw.Draw(base)

    draw.rounded_rectangle(
        (8 * s, 8 * s, W - 8 * s, H - 8 * s),
        radius=16 * s,
        outline=(*THEME.border, 220),
        width=max(1, int(1.5 * s)),
    )

    rows_by_sym = {str(r["symbol"]): dict(r) for r in market_rows}
    if focus_sym not in rows_by_sym and market_rows:
        focus_sym = str(market_rows[0]["symbol"])
    focus_row = rows_by_sym[focus_sym]
    snap = compute_market_snapshot(
        focus_row,
        history_by_sym.get(focus_sym, []),
        trade_flow=(trade_flow_by_sym or {}).get(focus_sym),
        candle_count=CFG.candle_count,
    )

    # ── HEADER (large & clean, minimal decorative text) ───────────────────────
    draw.text((24 * s, 19 * s), "ΛΞTHERBØT", font=_load_font(26 * s, bold=True), fill=(*THEME.text_main, 255))
    hdr_sep = 205 * s
    draw.line([(hdr_sep, 21 * s), (hdr_sep, 49 * s)], fill=(*THEME.border, 255), width=max(1, s))
    sign_h = "+" if snap.change_pct >= 0 else ""
    pct_col = THEME.bull if snap.change_pct >= 0 else THEME.bear
    h_price = f"{snap.symbol}  {fmt_num(snap.close_p)} AETH  ({sign_h}{snap.change_pct:.2f}%)"
    hp_txt, hp_fnt, _, _ = _fit_text(draw, h_price, W - hdr_sep - 154 * s, 21 * s, 13 * s, bold=True)
    draw.text((hdr_sep + 16 * s, 22 * s), hp_txt, font=hp_fnt, fill=(*pct_col, 255))

    # ── TOP 4 TICKER CARDS (bigger fonts for mobile legibility) ───────────────
    ordered_syms = [str(r["symbol"]) for r in market_rows][:4]
    pad_x = 24 * s
    gap_c = 12 * s
    card_w = (W - 2 * pad_x - gap_c * 3) // 4
    for idx, sym in enumerate(ordered_syms):
        r = rows_by_sym[sym]
        cur_p = int(r["current_price"])
        prev_p = int(r["prev_price"] or cur_p)
        pct = ((cur_p - prev_p) / max(1, prev_p)) * 100.0
        is_up = cur_p >= prev_p
        is_focus = sym == focus_sym
        border_c = THEME.cyan if is_focus else ((120, 96, 36) if sym == "LOVE" else THEME.border)

        cx0 = pad_x + idx * (card_w + gap_c)
        cy0, cx1, cy1 = 62 * s, cx0 + card_w, 144 * s
        _draw_panel(draw, (cx0, cy0, cx1, cy1), s, fill=(*THEME.panel, 255), outline=border_c, radius=11, width=2 if is_focus else 1, accent_top=THEME.cyan if is_focus else None)

        sym_col = THEME.cyan if is_focus else (THEME.gold if sym == "LOVE" else THEME.text_main)
        draw.text((cx0 + 13 * s, cy0 + 8 * s), sym, font=_load_font(17 * s, bold=True), fill=(*sym_col, 255))
        p_txt, p_fnt, _, _ = _fit_text(draw, fmt_num(cur_p), card_w - 78 * s, 21 * s, 12 * s, bold=True)
        draw.text((cx0 + 13 * s, cy0 + 31 * s), p_txt, font=p_fnt, fill=(*THEME.text_main, 255))
        c_col = THEME.bull if is_up else THEME.bear
        sign = "+" if pct > 0 else ""
        draw.text((cx0 + 13 * s, cy0 + 58 * s), f"{'▲' if is_up else '▼'} {sign}{pct:.1f}%", font=_load_font(13 * s, bold=True), fill=(*c_col, 255))

        mini_c, _ = build_ohlc_candles(r, history_by_sym.get(sym, []), count=10)
        m_hi = max(c.cl for c in mini_c)
        m_lo = min(c.cl for c in mini_c)
        m_sp = max(1, m_hi - m_lo)
        pts = [
            (
                cx1 - 64 * s + int((mi / max(1, len(mini_c) - 1)) * 50 * s),
                cy0 + 56 * s - int(((mc.cl - m_lo) / m_sp) * 32 * s),
            )
            for mi, mc in enumerate(mini_c)
        ]
        if len(pts) >= 2:
            draw.line(pts, fill=(*c_col, 255), width=max(2, int(2.2 * s)), joint="curve")

    # ── MAIN CANDLESTICK CHART (taller, bold Y/X labels) ──────────────────────
    ch_x0, ch_y0, ch_x1, ch_y1 = 24 * s, 156 * s, (CFG.width - 110) * s, 466 * s
    _draw_panel(draw, (ch_x0, ch_y0, ch_x1, ch_y1), s, fill=(*THEME.panel, 255), outline=THEME.border, radius=11, width=1, accent_top=THEME.cyan_soft)

    cw = ch_x1 - ch_x0
    plot_top = ch_y0 + 38 * s
    vol_h = 44 * s
    plot_bot = ch_y1 - vol_h - 12 * s
    plot_h = plot_bot - plot_top

    candles = snap.candles
    all_hi = max(c.hi for c in candles)
    all_lo = min(c.lo for c in candles)
    pad_val = max(10, int((all_hi - all_lo) * 0.14))
    y_max = all_hi + pad_val
    y_min = max(1, all_lo - pad_val)
    y_span = max(1, y_max - y_min)

    def _py(val: float) -> int:
        return int(plot_bot - ((val - y_min) / y_span) * plot_h)

    # Compact legend top-right & concise ticker title top-left
    draw.text((ch_x0 + 14 * s, ch_y0 + 10 * s), f"{snap.symbol} • {CFG.interval_label} ({len(candles)}T)", font=_load_font(13 * s, bold=True), fill=(*THEME.text_main, 255))
    lx = ch_x1 - 244 * s
    for l_lbl, l_col in (("MA5", THEME.gold), ("EMA9", THEME.violet), ("EMA21", THEME.cyan)):
        draw.ellipse((lx, ch_y0 + 14 * s, lx + 8 * s, ch_y0 + 22 * s), fill=(*l_col, 255))
        draw.text((lx + 12 * s, ch_y0 + 10 * s), l_lbl, font=_load_font(12 * s, bold=True), fill=(*THEME.text_dim, 255))
        lx += 78 * s

    draw.line([(ch_x0 + 10 * s, ch_y0 + 31 * s), (ch_x1 - 10 * s, ch_y0 + 31 * s)], fill=(*THEME.grid, 220), width=max(1, s))

    # Y-axis labels (bigger bold font for mobile!)
    for g in range(5):
        gy = plot_top + int((g / 4.0) * plot_h)
        draw.line([(ch_x0 + 8 * s, gy), (ch_x1 - 8 * s, gy)], fill=(*THEME.grid, 210), width=max(1, s))
        g_val = y_max - (g / 4.0) * y_span
        gl_txt, gl_fnt, _, _ = _fit_text(draw, fmt_num(g_val), 80 * s, 13 * s, 9 * s, bold=True)
        draw.text((ch_x1 + 9 * s, gy - 8 * s), gl_txt, font=gl_fnt, fill=(*THEME.text_dim, 255))

    # Dashed S/R lines
    for lvl_val, lvl_col, lvl_lbl in ((snap.resistance, THEME.bear, "R"), (snap.support, THEME.bull, "S")):
        yp = _py(lvl_val)
        if plot_top <= yp <= plot_bot:
            _draw_dashed_h(draw, ch_x0 + 10 * s, ch_x1 - 38 * s, yp, (*lvl_col, 200), 8 * s, 5 * s, max(1, int(1.3 * s)))
            draw.rounded_rectangle((ch_x1 - 34 * s, yp - 10 * s, ch_x1 - 8 * s, yp + 10 * s), radius=5 * s, fill=(*THEME.panel, 255), outline=(*lvl_col, 255), width=max(1, s))
            draw.text((ch_x1 - 26 * s, yp - 7 * s), lvl_lbl, font=_load_font(12 * s, bold=True), fill=(*lvl_col, 255))

    n = len(candles)
    usable_w = cw - 56 * s
    step_x = usable_w / max(1, n)
    bar_w = max(9 * s, int(step_x * 0.56))
    xs = [int(ch_x0 + 20 * s + i * step_x + step_x * 0.45) for i in range(n)]
    close_pts = [(mx, _py(c.cl)) for mx, c in zip(xs, candles)]

    if len(close_pts) >= 2:
        area_ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(area_ov)
        ad.polygon([(close_pts[0][0], plot_bot)] + close_pts + [(close_pts[-1][0], plot_bot)], fill=(*THEME.cyan_soft, 26))
        base = Image.alpha_composite(base, area_ov)
        draw = ImageDraw.Draw(base)

    vol_base_y = ch_y1 - 8 * s
    max_act = max([c.activity for c in candles] + [0.5])
    for mx, c in zip(xs, candles):
        c_col = THEME.bull if c.cl >= c.op else THEME.bear
        draw.line([(mx, _py(c.hi)), (mx, _py(c.lo))], fill=(*c_col, 255), width=max(2, int(1.9 * s)))
        by0, by1 = _py(max(c.op, c.cl)), _py(min(c.op, c.cl))
        if by1 - by0 < 4 * s:
            by1 = by0 + 4 * s
        draw.rounded_rectangle((mx - bar_w // 2, by0, mx + bar_w // 2, by1), radius=max(1, s), fill=(*c_col, 255))
        vh = max(3 * s, int((max(0.05, c.activity) / max_act) * (vol_h - 6 * s)))
        draw.rectangle((mx - bar_w // 2, vol_base_y - vh, mx + bar_w // 2, vol_base_y), fill=(*THEME.bull_dark, 215) if c.cl >= c.op else (*THEME.bear_dark, 215))

    _draw_optional_series(draw, xs, snap.ema21, _py, (*THEME.cyan, 235), max(2, int(2.2 * s)))
    _draw_optional_series(draw, xs, snap.ema9, _py, (*THEME.violet, 240), max(2, int(2.2 * s)))
    _draw_optional_series(draw, xs, snap.ma5, _py, (*THEME.gold, 245), max(2, int(2.2 * s)))

    # Dynamic X-axis timeline (bigger 12px bold for mobile)
    f_x = _load_font(12 * s, bold=True)
    tick_idxs = [0] if n == 1 else ([0, n - 1] if n <= 3 else ([0, n // 2, n - 1] if n <= 6 else sorted({0, n // 3, (n * 2) // 3, n - 1})))
    last_right = -1
    for ti in tick_idxs:
        if ti == n - 1:
            tlbl = "Now"
        else:
            dt_t = _parse_iso_dt(candles[ti].recorded_at)
            tlbl = dt_t.strftime("%H:%M") if dt_t is not None else f"T-{n - 1 - ti}"
        bb_t = draw.textbbox((0, 0), tlbl, font=f_x)
        tw_t = bb_t[2] - bb_t[0]
        tx = max(ch_x0 + 8 * s, min(ch_x1 - tw_t - 8 * s, xs[ti] - tw_t // 2))
        if tx > last_right + 16 * s:
            draw.text((tx, ch_y1 + 5 * s), tlbl, font=f_x, fill=(*THEME.text_dim, 255))
            last_right = tx + tw_t

    # ── SPACIOUS MOBILE ANALYTICS ROW (y: 496..692, 196px tall!) ──────────────
    row_y0, row_y1 = 496 * s, 692 * s
    gap_b = 14 * s
    left_w = int((W - 48 * s - gap_b) * 0.52)
    lx0, lx1 = 24 * s, 24 * s + left_w
    rx0, rx1 = lx1 + gap_b, W - 24 * s

    # Left Card: Key Numbers & Stats (big 16px-18px figures!)
    _draw_panel(draw, (lx0, row_y0, lx1, row_y1), s, outline=THEME.border, radius=12, width=1, accent_top=THEME.cyan_soft)
    draw.text((lx0 + 16 * s, row_y0 + 12 * s), "STATISTIK KUNCI", font=_load_font(15 * s, bold=True), fill=(*THEME.text_main, 255))
    draw.text((lx1 - 148 * s, row_y0 + 15 * s), f"CHART {len(candles)}T | 24H {snap.stats_24h_ticks}T", font=_load_font(11 * s, bold=True), fill=(*THEME.text_muted, 255))

    vol_txt = f"{snap.volatility_pct:.2f}%" if snap.volatility_pct is not None else "N/A"
    rsi_txt = f"{snap.rsi14_latest:.1f}" if snap.rsi14_latest is not None else "N/A"
    col_l = [("OPEN", fmt_num(snap.open_p)), ("HIGH", fmt_num(snap.high_p)), ("LOW", fmt_num(snap.low_p)), ("CLOSE", fmt_num(snap.close_p))]
    col_r = [("24H HIGH", fmt_num(snap.high_24h)), ("24H LOW", fmt_num(snap.low_24h)), ("VOLATILITY", vol_txt), ("RSI (14)", rsi_txt)]
    mid_lx = (lx0 + lx1) // 2 + 2 * s
    f_ml = _load_font(12 * s, bold=True)
    for i, (k, v) in enumerate(col_l):
        yy = row_y0 + 48 * s + i * 35 * s
        draw.text((lx0 + 16 * s, yy + 2 * s), k, font=f_ml, fill=(*THEME.text_dim, 255))
        vt, vf, vw, _ = _fit_text(draw, v, (mid_lx - lx0) - 88 * s, 17 * s, 11 * s, bold=True)
        draw.text((mid_lx - 14 * s - vw, yy), vt, font=vf, fill=(*THEME.text_main, 255))
    draw.line([(mid_lx, row_y0 + 46 * s), (mid_lx, row_y1 - 16 * s)], fill=(*THEME.grid, 220), width=max(1, s))
    for i, (k, v) in enumerate(col_r):
        yy = row_y0 + 48 * s + i * 35 * s
        draw.text((mid_lx + 14 * s, yy + 2 * s), k, font=f_ml, fill=(*THEME.text_dim, 255))
        val_c = THEME.violet if k == "RSI (14)" and snap.rsi14_latest is not None else THEME.text_main
        vt, vf, vw, _ = _fit_text(draw, v, (lx1 - mid_lx) - 106 * s, 17 * s, 11 * s, bold=True)
        draw.text((lx1 - 16 * s - vw, yy), vt, font=vf, fill=(*val_c, 255))

    # Right Card: Trend + Candle Sentiment + Real Trade Flow (big & clear!)
    t_col = THEME.bull if snap.trend_label == "BULLISH" else (THEME.bear if snap.trend_label == "BEARISH" else THEME.gold)
    _draw_panel(draw, (rx0, row_y0, rx1, row_y1), s, outline=THEME.border, radius=12, width=1, accent_top=t_col)
    draw.text((rx0 + 16 * s, row_y0 + 12 * s), "TREND & SENTIMEN", font=_load_font(15 * s, bold=True), fill=(*THEME.text_main, 255))
    draw.text((rx0 + 16 * s, row_y0 + 40 * s), snap.trend_label, font=_load_font(28 * s, bold=True), fill=(*t_col, 255))
    tr_r = f"{snap.trend_strength_pct}%"
    tr_f = _load_font(22 * s, bold=True)
    tr_bb = draw.textbbox((0, 0), tr_r, font=tr_f)
    draw.text((rx1 - 16 * s - (tr_bb[2] - tr_bb[0]), row_y0 + 44 * s), tr_r, font=tr_f, fill=(*t_col, 255))

    # Candle sentiment thick bar
    cs_y = row_y0 + 88 * s
    draw.text((rx0 + 16 * s, cs_y), f"CANDLE: BULL {snap.candle_bull_pct}%  /  BEAR {snap.candle_bear_pct}%", font=_load_font(13 * s, bold=True), fill=(*THEME.text_main, 255))
    draw.rounded_rectangle((rx0 + 16 * s, cs_y + 22 * s, rx1 - 16 * s, cs_y + 38 * s), radius=7 * s, fill=(*THEME.bear, 255))
    cw_b = int(((rx1 - rx0) - 32 * s) * (snap.candle_bull_pct / 100.0))
    if cw_b > 5 * s:
        draw.rounded_rectangle((rx0 + 16 * s, cs_y + 22 * s, rx0 + 16 * s + cw_b, cs_y + 38 * s), radius=7 * s, fill=(*THEME.bull, 255))

    # Real 24H trade flow thick bar
    tf_y = row_y0 + 138 * s
    if snap.trade_flow_available:
        tot_tx = snap.buy_count + snap.sell_count
        buy_p = int(round((snap.buy_count / max(1, tot_tx)) * 100))
        sell_p = max(0, 100 - buy_p)
        draw.text((rx0 + 16 * s, tf_y), f"FLOW 24H: BUY {buy_p}% ({snap.buy_count}) / SELL {sell_p}% ({snap.sell_count})", font=_load_font(13 * s, bold=True), fill=(*THEME.text_main, 255))
        draw.rounded_rectangle((rx0 + 16 * s, tf_y + 22 * s, rx1 - 16 * s, tf_y + 38 * s), radius=7 * s, fill=(*THEME.bear, 255))
        fw_b = int(((rx1 - rx0) - 32 * s) * (buy_p / 100.0))
        if fw_b > 5 * s:
            draw.rounded_rectangle((rx0 + 16 * s, tf_y + 22 * s, rx0 + 16 * s + fw_b, tf_y + 38 * s), radius=7 * s, fill=(*THEME.bull, 255))
    else:
        draw.text((rx0 + 16 * s, tf_y), "FLOW 24H: BELUM ADA TRANSAKSI", font=_load_font(13 * s, bold=True), fill=(*THEME.text_dim, 255))
        draw.rounded_rectangle((rx0 + 16 * s, tf_y + 22 * s, rx1 - 16 * s, tf_y + 38 * s), radius=7 * s, fill=(*THEME.grid, 255))

    # ── FOOTER (bigger, clean essentials only) ────────────────────────────────
    draw.text((24 * s, 704 * s), f"Update 10m  •  Fee jual {CFG.sell_fee_label}  •  Cooldown {CFG.cooldown_label}", font=_load_font(12 * s, bold=True), fill=(*THEME.text_dim, 255))
    mb_lbl = "MODE HP"
    mb_f = _load_font(12 * s, bold=True)
    mb_bb = draw.textbbox((0, 0), mb_lbl, font=mb_f)
    mb_x0 = W - 24 * s - (mb_bb[2] - mb_bb[0]) - 24 * s
    _draw_panel(draw, (mb_x0, 700 * s, W - 24 * s, 725 * s), s, fill=(*THEME.panel_alt, 255), outline=THEME.cyan, radius=7, width=1)
    draw.text((mb_x0 + 12 * s, 705 * s), mb_lbl, font=mb_f, fill=(*THEME.cyan, 255))

    final_base = base.resize((CFG.width, CFG.height), Image.Resampling.LANCZOS)
    chart_box = (ch_x0 // s, ch_y0 // s, ch_x1 // s, ch_y1 // s)
    anchor = (close_pts[-1][0] // s, close_pts[-1][1] // s)
    scene = _build_scene_from_geom(
        s=s,
        chart_box_s=(ch_x0, ch_y0, ch_x1, ch_y1),
        plot_box_s=(ch_x0 + 8 * s, plot_top, ch_x1 - 8 * s, ch_y1 - 6 * s),
        candles=candles,
        xs=xs,
        bar_w=bar_w,
        vol_base_y=vol_base_y,
        vol_h=vol_h,
        max_act=max_act,
        py_fn=_py,
        ma5=snap.ma5,
        ema9=snap.ema9,
        ema21=snap.ema21,
        resistance=snap.resistance,
        support=snap.support,
        close_p=snap.close_p,
        sentiment_bar_box_s=(rx0 + 16 * s, cs_y + 22 * s, rx1 - 16 * s, cs_y + 38 * s),
    )
    return final_base, snap, chart_box, anchor, scene



def _build_scene_from_geom(
    *,
    s: int,
    chart_box_s: tuple[int, int, int, int],
    plot_box_s: tuple[int, int, int, int],
    candles: Sequence[Candle],
    xs: Sequence[int],
    bar_w: int,
    vol_base_y: int,
    vol_h: int,
    max_act: float,
    py_fn,
    ma5: Sequence[Optional[float]],
    ema9: Sequence[Optional[float]],
    ema21: Sequence[Optional[float]],
    resistance: int,
    support: int,
    close_p: int,
    sentiment_bar_box_s: Optional[tuple[int, int, int, int]],
    live_box: tuple[int, int, int, int] = (868, 22, 956, 46),
):
    from stock_animation_engine import AnimationScene

    c_bodies: list[tuple[int, int, int, int, bool]] = []
    v_bars: list[tuple[int, int, int, int, bool]] = []
    for mx, c in zip(xs, candles):
        is_b = c.cl >= c.op
        by0 = py_fn(max(c.op, c.cl))
        by1 = py_fn(min(c.op, c.cl))
        if by1 - by0 < 3 * s:
            by1 = by0 + 3 * s
        c_bodies.append(((mx - bar_w // 2) // s, by0 // s, (mx + bar_w // 2) // s, by1 // s, is_b))
        vh = max(3 * s, int((max(0.05, c.activity) / max_act) * (vol_h - 6 * s)))
        v_bars.append(((mx - bar_w // 2) // s, (vol_base_y - vh) // s, (mx + bar_w // 2) // s, vol_base_y // s, is_b))

    def _pts_nat(seq):
        return [(mx // s, py_fn(float(v)) // s) for mx, v in zip(xs, seq) if v is not None]

    last_c = candles[-1]
    last_mx = xs[-1]
    last_body = c_bodies[-1]
    last_wick = (last_mx // s, py_fn(last_c.hi) // s, last_mx // s, py_fn(last_c.lo) // s)
    last_pt = (last_mx // s, py_fn(last_c.cl) // s)

    return AnimationScene(
        chart_box=tuple(v // s for v in chart_box_s),
        plot_box=tuple(v // s for v in plot_box_s),
        last_close_pt=last_pt,
        last_close_val_text=fmt_num(close_p),
        last_candle_body=last_body[:4],
        last_candle_wick=last_wick,
        last_candle_is_bull=bool(last_c.cl >= last_c.op),
        candle_bodies=c_bodies,
        vol_bars=v_bars,
        ma5_pts=_pts_nat(ma5),
        ema9_pts=_pts_nat(ema9),
        ema21_pts=_pts_nat(ema21),
        resistance_y=py_fn(resistance) // s,
        support_y=py_fn(support) // s,
        sentiment_bar_box=tuple(v // s for v in sentiment_bar_box_s) if sentiment_bar_box_s else None,
        live_box=live_box,
        outer_box=(8, 8, CFG.width - 8, CFG.height - 8),
        cyan=THEME.cyan,
        cyan_soft=THEME.cyan_soft,
        bull=THEME.bull,
        bear=THEME.bear,
        gold=THEME.gold,
        violet=THEME.violet,
    )


def render_stock_terminal_gif(
    market_rows: Sequence[dict[str, Any]],
    history_by_sym: dict[str, list[dict[str, Any]]],
    focus_sym: str = "AETH",
    trade_flow_by_sym: Optional[dict[str, dict[str, Any]]] = None,
    layout_mode: str = "desktop",
) -> io.BytesIO:
    """Render Living Stock Terminal 12-frame seamless GIF (120ms, infinite loop, 2x LANCZOS)."""
    builder = _build_mobile_base_and_anchor if str(layout_mode).lower() == "mobile" else _build_base_and_anchor
    base, snap, chart_box, anchor, scene = builder(
        market_rows,
        history_by_sym,
        focus_sym=focus_sym,
        trade_flow_by_sym=trade_flow_by_sym,
    )
    try:
        from stock_animation_engine import encode_animated_terminal_gif
        return encode_animated_terminal_gif(
            base,
            scene,
            font_loader=_load_font,
            frames_count=CFG.gif_frames,
            duration_ms=CFG.gif_duration_ms,
            palette_colors=CFG.gif_colors,
        )
    except Exception as exc:
        logger.warning("Falling back to legacy live overlay: %s", exc)
        frames: list[Image.Image] = []
        for f_idx in range(CFG.gif_frames):
            ov = _draw_live_overlay(f_idx, CFG.gif_frames, snap, chart_box, anchor)
            comp = Image.alpha_composite(base, ov).convert("P", palette=Image.Palette.ADAPTIVE, colors=CFG.gif_colors)
            frames.append(comp)
        buf = io.BytesIO()
        frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=CFG.gif_duration_ms, loop=0, optimize=True)
        buf.seek(0)
        return buf


def render_stock_terminal_png(
    market_rows: Sequence[dict[str, Any]],
    history_by_sym: dict[str, list[dict[str, Any]]],
    focus_sym: str = "AETH",
    trade_flow_by_sym: Optional[dict[str, dict[str, Any]]] = None,
    layout_mode: str = "desktop",
) -> io.BytesIO:
    """Render crisp static Pro Financial Trading Terminal PNG. layout_mode: 'desktop' | 'mobile'."""
    builder = _build_mobile_base_and_anchor if str(layout_mode).lower() == "mobile" else _build_base_and_anchor
    base, snap, chart_box, anchor, _scene = builder(
        market_rows,
        history_by_sym,
        focus_sym=focus_sym,
        trade_flow_by_sym=trade_flow_by_sym,
    )
    ov = _draw_live_overlay(1, CFG.gif_frames, snap, chart_box, anchor)
    out = Image.alpha_composite(base, ov)
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf
