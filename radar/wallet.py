"""Wallet execution-quality audit.

For a public Solana address: pull recent transactions from Mainnet RPC, isolate
the swap legs from the token-balance deltas, reconstruct the price actually paid,
and compare it with the pool's own OHLCV at that minute. The difference is the
hidden slippage the trader never sees on a confirmation screen.

Honest limits, surfaced in the payload rather than hidden:
  * a swap is only scored when exactly two significant legs are present
  * the reference price comes from the deepest pool for the traded mint
  * when the funding leg is neither SOL nor a known stable, the USD value of the
    funding leg is approximate and the row is marked approximate
"""
from __future__ import annotations

import time

from . import config
from .cg import CG
from .solana import SOL

WSOL = "So11111111111111111111111111111111111111112"
STABLES = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
    "USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB",   # USD1
}
SIG_DUST = 1e-9


def _token_deltas(tx: dict, owner: str) -> dict[str, float]:
    """Signed balance change per mint for `owner` (plus native SOL)."""
    meta = tx.get("meta") or {}
    deltas: dict[str, float] = {}

    keys = [k.get("pubkey") for k in (tx.get("transaction", {}).get("message", {}).get("accountKeys") or [])]
    if owner in keys:
        idx = keys.index(owner)
        pre = (meta.get("preBalances") or [])
        post = (meta.get("postBalances") or [])
        if idx < len(pre) and idx < len(post):
            deltas[WSOL] = deltas.get(WSOL, 0.0) + (post[idx] - pre[idx]) / 1e9

    def add(balances: list[dict], sign: int) -> None:
        for b in balances or []:
            if b.get("owner") != owner:
                continue
            mint = b.get("mint")
            amount = float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0.0)
            if not mint:
                continue
            deltas[mint] = deltas.get(mint, 0.0) + sign * amount

    add(meta.get("postTokenBalances") or [], +1)
    add(meta.get("preTokenBalances") or [], -1)
    return deltas


def _market_price(network: str, mint: str, at_ts: int | None) -> tuple[float | None, str, str | None]:
    """Reference USD price from the deepest pool for `mint`, nearest candle to at_ts."""
    try:
        pools = CG.token_pools(network, mint)
    except Exception:
        return None, "unavailable", None
    if not pools:
        return None, "no pool", None
    pools = sorted(pools, key=lambda p: float((p.get("attributes") or {}).get("reserve_in_usd") or 0), reverse=True)
    top = pools[0]
    attrs = top.get("attributes") or {}
    pool_addr = attrs.get("address")
    base_id = (((top.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "")
    is_base = base_id.split("_", 1)[-1].lower() == mint.lower()
    try:
        candles = CG.pool_ohlcv(network, pool_addr, timeframe="minute", aggregate=1, limit=120)
    except Exception:
        candles = []
    if not candles:
        px = float(attrs.get("base_token_price_usd") or 0) if is_base else float(attrs.get("quote_token_price_usd") or 0)
        return (px or None), "spot", pool_addr
    # candle: [ts, o, h, l, c, volume]
    target = at_ts or int(time.time())
    candle = min(candles, key=lambda c: abs(int(c[0]) - target))
    close = float(candle[4])
    if is_base:
        return close, "ohlcv", pool_addr
    # mint is the quote side: price of quote in USD = candle_close / ratio
    ratio = float(attrs.get("base_token_price_quote_token") or 0)
    return (close / ratio if ratio else None), "ohlcv-derived", pool_addr


def audit(address: str, limit: int = 8) -> dict:
    address = address.strip()
    if not (32 <= len(address) <= 44):
        return {"address": address, "error": "not a Solana address"}

    try:
        sigs = SOL.signatures(address, limit=limit)
    except Exception as exc:
        return {"address": address, "error": f"RPC: {str(exc)[:120]}"}

    slot = None
    try:
        slot = SOL.slot()
    except Exception:
        pass

    rows: list[dict] = []
    for item in sigs:
        sig = item.get("signature")
        if not sig or item.get("err"):
            continue
        try:
            tx = SOL.transaction(sig)
        except Exception:
            continue
        if not tx:
            continue
        deltas = _token_deltas(tx, address)
        legs = {m: v for m, v in deltas.items() if abs(v) > SIG_DUST}
        pos = [(m, v) for m, v in legs.items() if v > 0]
        neg = [(m, v) for m, v in legs.items() if v < 0]
        if len(pos) != 1 or len(neg) != 1:
            continue

        bought_mint, bought_amt = pos[0]
        sold_mint, sold_amt = neg[0]
        sold_amt = abs(sold_amt)
        block_time = tx.get("blockTime") or int(time.time())

        ref_bought, ref_kind, pool_addr = _market_price("solana", bought_mint, block_time)
        sold_is_money = sold_mint in STABLES or sold_mint == WSOL
        if sold_mint in STABLES:
            sold_usd = sold_amt
        elif sold_mint == WSOL:
            sol_px, _, _ = _market_price("solana", WSOL, block_time)
            sold_usd = sold_amt * (sol_px or 0.0)
        else:
            other_px, _, _ = _market_price("solana", sold_mint, block_time)
            sold_usd = sold_amt * (other_px or 0.0)

        if not ref_bought or bought_amt <= 0 or sold_usd <= 0:
            continue
        executed_px = sold_usd / bought_amt
        slip_bp = (executed_px / ref_bought - 1.0) * 10_000.0

        rows.append({
            "signature": sig,
            "slot": tx.get("slot"),
            "block_time": block_time,
            "age_min": round((time.time() - block_time) / 60.0, 1),
            "bought_mint": bought_mint,
            "bought_amount": bought_amt,
            "sold_mint": sold_mint,
            "sold_amount": sold_amt,
            "notional_usd": round(sold_usd, 2),
            "executed_price_usd": executed_px,
            "reference_price_usd": ref_bought,
            "reference_source": ref_kind,
            "pool": pool_addr,
            "slippage_bp": round(slip_bp, 1),
            "slippage_usd": round(sold_usd * slip_bp / 10_000.0, 2),
            "approximate": not sold_is_money,
            # A trade cannot beat the market by >5%. When it appears to, the
            # reference pool is wrong for that mint (thin/odd venue), so the row
            # is flagged rather than counted.
            "quality": "suspect" if abs(slip_bp) > 500 else "ok",
        })

    scored = [r for r in rows if not r["approximate"] and r.get("quality") == "ok"]
    total_notional = sum(r["notional_usd"] for r in scored)
    weighted_bp = (sum(r["slippage_bp"] * r["notional_usd"] for r in scored) / total_notional) if total_notional else None
    return {
        "address": address,
        "slot": slot,
        "transactions_scanned": len(sigs),
        "swaps_scored": len(rows),
        "approximate_rows": sum(1 for r in rows if r["approximate"]),
        "suspect_rows": sum(1 for r in rows if r.get("quality") == "suspect"),
        "notional_usd": round(total_notional, 2),
        "weighted_slippage_bp": round(weighted_bp, 1) if weighted_bp is not None else None,
        "hidden_slippage_usd": round(sum(r["slippage_usd"] for r in scored), 2),
        "trades": rows,
        "method": "executed price = funding-leg USD / tokens received; reference = deepest pool OHLCV at the trade minute",
    }
