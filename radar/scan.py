"""The scanner: build the cross-venue book, then price every spread honestly.

Pipeline per network:
  1. enumerate DEXes from CoinGecko/GeckoTerminal
  2. pull the deepest pools globally, plus each major venue's own page
  3. bucket by canonical token-address pair (symbols split MON/USDC from WMON/USDC)
  4. classify ghost / suspect pools before they can inflate a spread
  5. price every cross-venue pair at $500 / $2,500 / $10,000 after fees + impact
  6. persist the snapshot so persistence is measured, not asserted
"""
from __future__ import annotations

import time
from typing import Iterable

from . import config, spreads, store
from .cg import CG

NETWORKS = [
    {"id": "solana", "label": "Solana", "note": "Primary track"},
    {"id": "monad", "label": "Monad", "note": "Long-tail lab"},
    {"id": "base", "label": "Base", "note": "Long-tail lab"},
    {"id": "arbitrum", "label": "Arbitrum", "note": "Long-tail lab"},
    {"id": "hyperevm", "label": "HyperEVM", "note": "Long-tail lab"},
    {"id": "sonic", "label": "Sonic", "note": "Long-tail lab"},
]

PRIORITY_DEX_HINTS = ("raydium", "orca", "meteora", "pumpswap", "phoenix", "lifinity",
                      "uniswap", "pancakeswap", "aerodrome", "camelot", "hyperswap", "kittenswap")


def _num(value, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if out == out else default
    except (TypeError, ValueError):
        return default


def _pool_record(row: dict, fallback_dex: str = "") -> dict | None:
    attrs = row.get("attributes", {}) or {}
    rel = row.get("relationships", {}) or {}
    pool_addr = attrs.get("address")
    if not pool_addr:
        return None
    base_id = ((rel.get("base_token", {}) or {}).get("data", {}) or {}).get("id", "")
    quote_id = ((rel.get("quote_token", {}) or {}).get("data", {}) or {}).get("id", "")
    if not base_id or not quote_id or base_id == quote_id:
        return None
    ratio = _num(attrs.get("base_token_price_quote_token"), 0.0)
    if ratio <= 0:
        return None
    name = " ".join((attrs.get("name") or "").split())
    return {
        "dex": ((rel.get("dex", {}) or {}).get("data", {}) or {}).get("id") or fallback_dex or "unknown",
        "pool": pool_addr,
        "name": name,
        "base_addr": base_id.split("_", 1)[-1].lower(),
        "quote_addr": quote_id.split("_", 1)[-1].lower(),
        "base_sym": name.split("/")[0].strip()[:12],
        "ratio": ratio,                       # price of base expressed in quote units
        "price_usd": _num(attrs.get("base_token_price_usd")),
        "reserve_usd": _num(attrs.get("reserve_in_usd")),
        "vol24": _num((attrs.get("volume_usd") or {}).get("h24")),
    }


def collect_pools(network: str, global_pages: int = 3, max_dexes: int = 14) -> tuple[list[dict], list[dict]]:
    """Deepest pools globally plus each priority venue's own page."""
    dex_rows = CG.dexes(network)
    pools: list[dict] = []
    seen: set[str] = set()

    def absorb(rows: list[dict], fallback: str = "") -> None:
        for row in rows:
            rec = _pool_record(row, fallback)
            if not rec or rec["pool"] in seen:
                continue
            seen.add(rec["pool"])
            pools.append(rec)

    for page in range(1, global_pages + 1):
        try:
            absorb(CG.pools(network, page=page))
        except Exception:
            break

    def rank(d: dict) -> tuple[int, str]:
        did = (d.get("id") or "").lower()
        for i, hint in enumerate(PRIORITY_DEX_HINTS):
            if hint in did:
                return (i, did)
        return (len(PRIORITY_DEX_HINTS), did)

    for dex in sorted(dex_rows, key=rank)[:max_dexes]:
        dex_id = dex.get("id")
        if not dex_id:
            continue
        try:
            absorb(CG.pools(network, dex=dex_id, page=1), dex_id)
        except Exception:
            continue

    return pools, dex_rows


def build_book(pools: Iterable[dict]) -> dict[tuple[str, str], list[dict]]:
    """Bucket by canonical address pair so MON/USDC and WMON/USDC land together."""
    book: dict[tuple[str, str], list[dict]] = {}
    for p in pools:
        key = tuple(sorted((p["base_addr"], p["quote_addr"])))
        price = p["ratio"] if p["base_addr"] == key[0] else (1.0 / p["ratio"] if p["ratio"] else 0.0)
        if price <= 0:
            continue
        book.setdefault(key, []).append(dict(p, pair_key=key, price=price))
    return book


def scan(network: str = config.DEFAULT_NETWORK, sizes: tuple[int, ...] = config.TRADE_SIZES) -> dict:
    started = time.time()
    pools, dex_rows = collect_pools(network)
    book = build_book(pools)

    # classify every pool against the venue-median price for its pair
    flat: list[dict] = []
    for key, rows in book.items():
        med = spreads.median_price(r["price"] for r in rows)
        label = rows[0].get("name") or "?"
        for r in rows:
            status, reason = spreads.classify_pool(r["price"], r["reserve_usd"], med, r["vol24"])
            r["status"], r["reason"] = status, reason
            r["pair"] = label
            flat.append(r)

    opportunities: list[dict] = []
    for key, rows in book.items():
        usable = [r for r in rows if r["status"] == "ok"]
        if len({r["dex"] for r in usable}) < 2:
            continue
        cheap: dict[str, dict] = {}
        dear: dict[str, dict] = {}
        for r in usable:
            if r["dex"] not in cheap or r["price"] < cheap[r["dex"]]["price"]:
                cheap[r["dex"]] = r
            if r["dex"] not in dear or r["price"] > dear[r["dex"]]["price"]:
                dear[r["dex"]] = r

        best = None
        for buy_dex, buy in cheap.items():
            for sell_dex, sell in dear.items():
                if buy_dex == sell_dex:
                    continue
                probe = spreads.evaluate(buy, sell, sizes[len(sizes) // 2])
                if best is None or probe["net_bp"] > best[0]["net_bp"]:
                    best = (probe, buy, sell)
        if not best:
            continue

        _, buy, sell = best
        label = buy.get("pair") or "?"
        for size in sizes:
            ev = spreads.evaluate(buy, sell, size)
            opportunities.append({
                "pair": label,
                "network": network,
                "buy_dex": buy["dex"],
                "sell_dex": sell["dex"],
                "buy_pool": buy["pool"],
                "sell_pool": sell["pool"],
                "buy_reserve_usd": round(buy["reserve_usd"]),
                "sell_reserve_usd": round(sell["reserve_usd"]),
                **ev,
            })

    opportunities.sort(key=lambda o: (-o["net_usd"], -o["net_bp"]))
    scan_id = store.record_scan(network, flat, opportunities)

    for opp in opportunities:
        hist = store.history(network, opp["pair"], opp["size_usd"], limit=6)
        series = [h["net_bp"] for h in reversed(hist)]
        opp["persistence"] = spreads.persistence(series)

    return {
        "network": network,
        "scan_id": scan_id,
        "took_s": round(time.time() - started, 2),
        "venues": len(dex_rows),
        "pools": len(flat),
        "pairs_multi_venue": sum(1 for r in book.values()
                                 if len({x["dex"] for x in r if x["status"] == "ok"}) >= 2),
        "ghost_pools": sum(1 for r in flat if r["status"] == "ghost"),
        "suspect_pools": sum(1 for r in flat if r["status"] == "suspect"),
        "sizes": list(sizes),
        "opportunities": opportunities[:60],
        "venue_summary": store.venue_summary(network, scan_id),
        "scans_recorded": store.scan_count(network),
    }


def scan_all_networks(size: int = 2500) -> list[dict]:
    """Long-tail lab: the same engine across networks, ranked by real net edge."""
    out = []
    for net in NETWORKS:
        try:
            res = scan(net["id"], sizes=(size,))
        except Exception as exc:
            out.append({"network": net["id"], "label": net["label"], "error": str(exc)[:140]})
            continue
        best = res["opportunities"][0] if res["opportunities"] else None
        out.append({
            "network": net["id"],
            "label": net["label"],
            "venues": res["venues"],
            "pools": res["pools"],
            "ghost_pools": res["ghost_pools"],
            "pairs_multi_venue": res["pairs_multi_venue"],
            "best_net_bp": best["net_bp"] if best else None,
            "best_pair": best["pair"] if best else None,
            "best_net_usd": best["net_usd"] if best else None,
            "executable": bool(best and best["executable"]),
        })
    out.sort(key=lambda r: (r.get("best_net_bp") is None, -(r.get("best_net_bp") or -1e9)))
    return out
