# SolPulse DEX Radar

**Cross-venue Solana spreads, priced after fees and impact — and timed for how long they actually survive.**

Most "arbitrage" dashboards show you the gap between two quoted prices and stop there. That gap is not money: it is a number that has not yet paid two venue fees, two legs of slippage, or the one-block race against every bot on the chain.

SolPulse prices the whole trade, then watches the spread over consecutive snapshots to answer the only question that matters: **would this still have been there when you clicked?**

Live demo data is pulled at request time from CoinGecko's Onchain API (GeckoTerminal) and Solana Mainnet RPC. Nothing is cached to disk except the spread history used to measure persistence.

---

## What it does

### 1. Multi-DEX spread scanner with real slippage
Pulls live pools across every CoinGecko-indexed Solana venue (Raydium, Orca, Meteora, PumpSwap, Phoenix, Lifinity, Byreal, Bags, PancakeSwap and more), buckets them by **canonical token address**, and prices every cross-venue pair at **$500 / $2,500 / $10,000**.

For each pair it reports, separately:

| Term | Meaning |
|---|---|
| `gross_bp` | the headline gap between venues |
| `fee_bp` | both venues' taker fees, from an explicit per-DEX table |
| `impact_bp` | AMM price impact on **both** legs |
| `net_bp` / `net_usd` | what is actually left |

`net = gross − fees − impact`. A negative net is the normal, honest result.

### 2. Ghost-pool filtering
A pool holding almost no base token still reports a price, because price is just a reserve ratio. Those pools manufacture spectacular fake spreads. Every pool is classified before it can reach the book:

- **ghost** — reserve below the floor, or thin reserve with zero 24h volume
- **suspect** — more than 20% away from the venue median for that pair (verify on-chain before believing it)
- **ok** — eligible for the book

### 3. Spread persistence (t0 → t+1 → t+2)
Every scan is appended to SQLite. A spread is labelled:

- `persistent` — survived 3+ consecutive snapshots
- `fragile` — 2
- `one-block` — 1 (it existed for a single sample)
- `gone` — no longer positive

A background thread snapshots the primary network every 60 seconds, so persistence is measured rather than asserted.

### 4. Wallet execution-quality audit
Paste any public Solana address. The app pulls recent transactions from Mainnet RPC, reconstructs each swap from the token-balance deltas, derives the price actually paid, and compares it to the deepest pool's OHLCV at that exact minute. The difference is the hidden slippage in bps and USD.

Rows are quality-gated: a trade that appears to *beat* the market by more than 5% is flagged `suspect` (the reference pool is wrong for that mint) and excluded from the weighted average rather than reported as alpha.

### 5. Onchain safety verification
Live `getAccountInfo`, `getTokenSupply` and `getSlot` against Solana Mainnet: mint authority, freeze authority, live supply, decimals and current slot for any mint.

### 6. Long-tail persistence lab
The same engine across **Solana, Monad, Base, Arbitrum, HyperEVM and Sonic**. The verdict column is the finding: most long-tail venues have no net edge after fees, and the app says so.

---

## Quick start (one command)

```bash
python3 run.py
```

Then open **http://127.0.0.1:8899**.

No `npm install`, no build step, no framework. Pure Python 3 standard library plus vanilla HTML/CSS/JS.

### Configuration

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

| Variable | Purpose |
|---|---|
| `COINGECKO_API_KEY` | Optional. Blank = public endpoints, still fully functional. |
| `COINGECKO_TIER` | `pro` (pro-api.coingecko.com) or `demo` (api.coingecko.com). |
| `SOLANA_RPC_URL` | Defaults to the public Mainnet endpoint. |
| `HOST` / `PORT` | Default `127.0.0.1:8899`. |
| `SNAPSHOT_INTERVAL_S` | Persistence snapshot cadence, default 60s. |

**Automatic fallback:** with no key at all the app runs against the public CoinGecko API and GeckoTerminal. Every feature works; only rate limits are tighter. A judge can clone this repo and run it with no signup.

Secrets are never committed: `.env` is gitignored, and a test asserts no key material appears in any shipped file.

### Tests

```bash
python3 -m unittest discover tests -v
```

23 tests, all against **live** endpoints — CoinGecko ping, Solana DEX enumeration, pool prices, Mainnet `getSlot`, USDC mint authority/supply, a full live scan, and the pure maths (fee hurdle, impact scaling, ghost filter, persistence states). Mocked tests would not prove the numbers on screen are real.

---

## How CoinGecko API is used

All market data is CoinGecko. Two access modes, chosen automatically:

| Mode | Base URL | Header |
|---|---|---|
| Pro / Analyst | `https://pro-api.coingecko.com/api/v3` | `x-cg-pro-api-key` |
| Demo | `https://api.coingecko.com/api/v3` | `x-cg-demo-api-key` |
| Public (no key) | `https://api.coingecko.com/api/v3` | none |

Endpoints consumed:

- `GET /ping` — connectivity check shown in the header pill
- `GET /coins/markets` — market context
- `GET /onchain/networks/{network}/dexes` — the venue list
- `GET /onchain/networks/{network}/pools` — deepest pools (paginated)
- `GET /onchain/networks/{network}/dexes/{dex}/pools` — per-venue pools
  *(note: the `?dex=` query parameter is silently ignored by the API; the per-venue path is the only one that filters)*
- `GET /onchain/networks/{network}/tokens/{address}/pools` — reference pool for a mint
- `GET /onchain/networks/{network}/pools/{pool}/ohlcv/{timeframe}` — reference price at trade time
- `GET /simple/networks/{network}/token_price/{addresses}` — batch token prices

Responses are cached in-process with short TTLs (30–120s) and retried with backoff on 429, so a scan does not burn the rate limit.

**Attribution:** "Data provided by CoinGecko" is rendered in the dashboard footer and here, per the [CoinGecko attribution guide](https://brand.coingecko.com/resources/attribution-guide).

## How Solana is used

Solana Mainnet RPC (`https://api.mainnet-beta.solana.com`) is used for everything that must be verified on-chain rather than trusted from an indexer:

| RPC method | Used for |
|---|---|
| `getSlot` | live chain head, shown in the header and returned with every safety check |
| `getAccountInfo` (`jsonParsed`) | mint authority, freeze authority, decimals, initialisation state |
| `getTokenSupply` | live supply for the inspected mint |
| `getSignaturesForAddress` | recent transaction history for the wallet audit |
| `getTransaction` (`jsonParsed`, `maxSupportedTransactionVersion: 0`) | pre/post token balances, used to reconstruct the executed swap price |

No private keys, no signing, no writes. Every call is a read against a public endpoint.

---

## Screenshots

![Spread book](docs/shot-01.jpg)
![Wallet execution quality](docs/shot-02.jpg)
![Long-tail persistence lab](docs/shot-03.jpg)

---

## Architecture

```
solpulse-dex-radar/
  run.py                 # entry point
  radar/
    config.py            # env loading, fee table, thresholds (no secrets)
    cg.py                # CoinGecko + GeckoTerminal client, cache, backoff
    solana.py            # Solana Mainnet RPC client
    spreads.py           # fee/impact/net maths, ghost filter, persistence
    scan.py              # book construction and pricing
    wallet.py            # execution-quality audit
    store.py             # SQLite snapshot history
    server.py            # stdlib HTTP server + JSON API
    web/                 # dashboard (no framework, no build)
  tests/test_radar.py    # 23 tests, live endpoints
```

## API

| Route | Returns |
|---|---|
| `GET /api/health` | CoinGecko + RPC status, tier, slot |
| `GET /api/networks` | supported networks |
| `GET /api/scan?network=solana&sizes=500,2500,10000` | full priced book |
| `GET /api/lab?size=2500` | six-network comparison |
| `GET /api/wallet?address=…` | execution-quality audit |
| `GET /api/safety?mint=…` | onchain mint verification |

---

## Honest limits

- **Impact is an approximation.** Constant-product: `size ÷ (reserve ÷ 2)` per leg. Good enough to separate a real 200 bp spread from a fake 60 bp one; not a substitute for a router quote at execution time.
- **Fee tiers are conservative.** Where a venue has several tiers the higher taker fee is used, so a reported net is never optimistic.
- **Persistence needs time.** A fresh install shows `one-block` for everything until three snapshots exist (~3 minutes at the default cadence).
- **Wallet audit covers two-legged swaps only.** Multi-hop routes with more than two significant balance changes are skipped rather than guessed at.

## Licence

MIT.
