"""Spread maths: fees, AMM impact, ghost-pool filtering, persistence.

The single rule this module enforces:

    net = spread - fees - impact(on BOTH legs)

A spread that does not survive that subtraction is not an opportunity, it is a
number. Every function returns the intermediate terms so the dashboard can show
its work rather than asking anyone to trust a total.
"""
from __future__ import annotations

import statistics
from typing import Iterable

from . import config


def dex_fee_bp(dex: str) -> int:
    """Taker fee for a venue in basis points (conservative tier when several exist)."""
    key = (dex or "").lower()
    if key in config.DEX_FEES_BP:
        return config.DEX_FEES_BP[key]
    for name, fee in config.DEX_FEES_BP.items():
        if key.startswith(name) or name in key:
            return fee
    return config.DEFAULT_FEE_BP


def impact_bp(size_usd: float, reserve_usd: float) -> float:
    """Price impact of trading `size_usd` against a pool of `reserve_usd`.

    Constant-product AMM: one side of the pool holds about half the quoted
    reserve, so moving `size` through it shifts price by roughly size / (reserve/2).
    Linear approximation, exact enough for the sizes this tool quotes, and it is
    applied to BOTH legs — which is where most "spreads" die.
    """
    if reserve_usd <= 0:
        return 10_000.0
    one_side = reserve_usd / 2.0
    return min(10_000.0, (size_usd / one_side) * 10_000.0)


def leg_price(mid_price: float, *, side: str, size_usd: float, reserve_usd: float, fee_bp: int) -> float:
    """Executable unit price for one leg, after fee and impact.

    side='buy'  -> you pay quote for base: price moves against you upward.
    side='sell' -> you sell base for quote: price moves against you downward.
    """
    imp = impact_bp(size_usd, reserve_usd) / 10_000.0
    fee = fee_bp / 10_000.0
    if side == "buy":
        return mid_price * (1.0 + imp + fee)
    return mid_price * (1.0 - imp - fee)


def evaluate(buy: dict, sell: dict, size_usd: float) -> dict:
    """Net executable spread between two venues at a given trade size.

    buy/sell: {dex, price, reserve_usd}
    Returns every term, plus net_usd which is the number that matters.
    """
    fee_b = dex_fee_bp(buy["dex"])
    fee_s = dex_fee_bp(sell["dex"])
    buy_px = leg_price(buy["price"], side="buy", size_usd=size_usd,
                       reserve_usd=buy["reserve_usd"], fee_bp=fee_b)
    sell_px = leg_price(sell["price"], side="sell", size_usd=size_usd,
                        reserve_usd=sell["reserve_usd"], fee_bp=fee_s)
    gross_bp = (sell["price"] / buy["price"] - 1.0) * 10_000.0 if buy["price"] else 0.0
    net_bp = (sell_px / buy_px - 1.0) * 10_000.0 if buy_px else 0.0
    return {
        "size_usd": size_usd,
        "gross_bp": round(gross_bp, 1),
        "fee_bp": fee_b + fee_s,
        "impact_bp": round(impact_bp(size_usd, buy["reserve_usd"]) + impact_bp(size_usd, sell["reserve_usd"]), 1),
        "net_bp": round(net_bp, 1),
        "net_usd": round(size_usd * net_bp / 10_000.0, 2),
        "executable": net_bp > 0,
        "buy_px": buy_px,
        "sell_px": sell_px,
    }


def median_price(prices: Iterable[float]) -> float:
    vals = [p for p in prices if p and p > 0]
    return statistics.median(vals) if vals else 0.0


def classify_pool(price: float, reserve_usd: float, median: float, volume_24h: float) -> tuple[str, str]:
    """Return (status, reason). status in: ok | ghost | suspect.

    A pool holding no base token still reports a price, because price is derived
    from a reserve ratio. Those are the pools that manufacture fake spreads.
    """
    if reserve_usd < config.GHOST_RESERVE_USD:
        return "ghost", f"reserve ${reserve_usd:,.0f} below ${config.GHOST_RESERVE_USD:,.0f} floor"
    if reserve_usd < config.MIN_RESERVE_USD and volume_24h <= 0:
        return "ghost", "thin reserve with zero 24h volume"
    if median > 0 and price > 0:
        dev = abs(price / median - 1.0) * 10_000.0
        if dev > config.SUSPECT_SPREAD_BP:
            return "suspect", f"{dev:,.0f} bp from the venue median — verify on-chain before believing"
    return "ok", ""


def persistence(history: list[float], threshold_bp: float = 10.0) -> dict:
    """How long a spread survived across consecutive snapshots (t0 -> t+1 -> t+2).

    history is newest-last net_bp values for one pair/direction.
    """
    streak = 0
    for value in reversed(history):
        if value is not None and value > threshold_bp:
            streak += 1
        else:
            break
    if streak >= 3:
        state = "persistent"
    elif streak == 2:
        state = "fragile"
    elif streak == 1:
        state = "one-block"
    else:
        state = "gone"
    return {"streak": streak, "state": state, "samples": len(history)}
