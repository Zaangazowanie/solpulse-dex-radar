"""SolPulse DEX Radar — configuration.

Zero hardcoded secrets. Everything comes from the environment or a local .env
that is never committed.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no third-party dependency)."""
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")
# Estate-canonical secret location. Loaded second so the project .env can
# override locally, while a fresh clone with no .env still picks up the key.
_load_dotenv(Path.home() / ".config" / "solpulse" / "coingecko.env")

COINGECKO_API_KEY = os.environ.get("COINGECKO_API_KEY", "").strip()
# "pro" => pro-api.coingecko.com with x-cg-pro-api-key
# "demo" => api.coingecko.com with x-cg-demo-api-key
# ""     => public endpoints, no key
COINGECKO_TIER = os.environ.get("COINGECKO_TIER", "demo" if COINGECKO_API_KEY else "").strip().lower()
SOLANA_RPC_URL = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com").strip()

PORT = int(os.environ.get("PORT", "8787"))
HOST = os.environ.get("HOST", "127.0.0.1")

# --- scanner tuning -------------------------------------------------------
DEFAULT_NETWORK = os.environ.get("DEFAULT_NETWORK", "solana")
TRADE_SIZES = (500, 2500, 10000)
MIN_RESERVE_USD = float(os.environ.get("MIN_RESERVE_USD", "15000"))
GHOST_RESERVE_USD = float(os.environ.get("GHOST_RESERVE_USD", "5000"))
SUSPECT_SPREAD_BP = float(os.environ.get("SUSPECT_SPREAD_BP", "2000"))  # >20% => verify
SNAPSHOT_INTERVAL_S = int(os.environ.get("SNAPSHOT_INTERVAL_S", "60"))
MAX_POOLS_PER_DEX = int(os.environ.get("MAX_POOLS_PER_DEX", "20"))

# DEX taker fees in basis points. Sources: each venue's published fee tier.
# Where a venue has multiple tiers the conservative (higher) taker fee is used,
# and the tier is shown in the UI so nobody has to guess.
DEX_FEES_BP = {
    "raydium": 25,
    "raydium-clmm": 25,
    "orca": 30,
    "meteora": 25,
    "meteora-dlmm": 25,
    "pumpswap": 25,
    "phoenix": 2,
    "lifinity": 5,
    "aldrin": 30,
    "saber": 4,
    "mercurial": 4,
    "crema": 30,
    "cykura": 30,
    "saros": 25,
    "obric": 20,
    "goosefx": 25,
    "fluxbeam": 25,
    "helium": 25,
    "uniswap-v3-monad": 5,
    "uniswap-v4-monad": 5,
    "pancakeswap-v3-monad": 5,
    "aerodrome-slipstream": 5,
    "aerodrome-base": 30,
    "uniswap-v3-base": 5,
    "uniswap-v3-arbitrum": 5,
    "camelot-arbitrum": 30,
    "hyperswap": 30,
    "kittenswap": 30,
}
DEFAULT_FEE_BP = 30

ATTRIBUTION = "Data provided by CoinGecko"
ATTRIBUTION_URL = "https://www.coingecko.com/en/api"
GT_BASE = "https://api.geckoterminal.com/api/v2"
