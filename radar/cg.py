"""CoinGecko + GeckoTerminal clients.

One interface, three access modes, chosen automatically:

  COINGECKO_API_KEY set + COINGECKO_TIER=pro   -> pro-api.coingecko.com (x-cg-pro-api-key)
  COINGECKO_API_KEY set + COINGECKO_TIER=demo  -> api.coingecko.com    (x-cg-demo-api-key)
  no key                                        -> public api.coingecko.com + GeckoTerminal

The onchain endpoints are CoinGecko's own GeckoTerminal data, so a judge with no
key still gets live pools, OHLCV and trades.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import config

UA = "SolPulseDEXRadar/1.0 (hackathon submission; +https://github.com/Zaangazowanie/solpulse-dex-radar)"


class RateLimited(RuntimeError):
    pass


class _Client:
    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, Any]] = {}
        self.calls = 0

    # -- low level ---------------------------------------------------------
    def _get(self, url: str, headers: dict[str, str], ttl: float = 30.0, tries: int = 3) -> Any:
        now = time.time()
        hit = self._cache.get(url)
        if hit and now - hit[0] < ttl:
            return hit[1]
        last: Exception | None = None
        for attempt in range(tries):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **headers})
                with urllib.request.urlopen(req, timeout=40) as resp:
                    body = json.loads(resp.read())
                self.calls += 1
                self._cache[url] = (time.time(), body)
                return body
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code == 429:
                    time.sleep(3.0 * (attempt + 1))
                    continue
                if exc.code in (400, 404):
                    raise
                time.sleep(1.5 * (attempt + 1))
            except Exception as exc:  # network flake
                last = exc
                time.sleep(1.5 * (attempt + 1))
        raise RateLimited(f"GET failed after {tries} tries: {url} ({last})")

    # -- CoinGecko v3 ------------------------------------------------------
    @property
    def cg_base(self) -> str:
        if config.COINGECKO_API_KEY and config.COINGECKO_TIER == "pro":
            return "https://pro-api.coingecko.com/api/v3"
        return "https://api.coingecko.com/api/v3"

    def _cg_headers(self) -> dict[str, str]:
        if not config.COINGECKO_API_KEY:
            return {}
        if config.COINGECKO_TIER == "pro":
            return {"x-cg-pro-api-key": config.COINGECKO_API_KEY}
        return {"x-cg-demo-api-key": config.COINGECKO_API_KEY}

    def ping(self) -> dict:
        return self._get(f"{self.cg_base}/ping", self._cg_headers(), ttl=5)

    def markets(self, vs: str = "usd", per_page: int = 50) -> list[dict]:
        q = urllib.parse.urlencode({"vs_currency": vs, "order": "market_cap_desc",
                                    "per_page": per_page, "page": 1, "price_change_percentage": "24h"})
        return self._get(f"{self.cg_base}/coins/markets?{q}", self._cg_headers(), ttl=60)

    def simple_price(self, ids: list[str], vs: str = "usd") -> dict:
        q = urllib.parse.urlencode({"ids": ",".join(ids), "vs_currencies": vs})
        return self._get(f"{self.cg_base}/simple/price?{q}", self._cg_headers(), ttl=30)

    def trending(self) -> dict:
        return self._get(f"{self.cg_base}/search/trending", self._cg_headers(), ttl=120)

    def onchain_networks(self) -> list[dict]:
        if config.COINGECKO_API_KEY and config.COINGECKO_TIER == "pro":
            data = self._get(f"{self.cg_base}/onchain/networks?page=1", self._cg_headers(), ttl=3600)
        else:
            data = self._get(f"{config.GT_BASE}/networks?page=1", {}, ttl=3600)
        return data.get("data", [])

    # -- GeckoTerminal-shaped onchain endpoints ----------------------------
    def _onchain_base(self) -> tuple[str, dict[str, str]]:
        if config.COINGECKO_API_KEY and config.COINGECKO_TIER == "pro":
            return f"{self.cg_base}/onchain", self._cg_headers()
        return config.GT_BASE, {}

    def dexes(self, network: str) -> list[dict]:
        base, hdr = self._onchain_base()
        return self._get(f"{base}/networks/{network}/dexes?page=1", hdr, ttl=1800).get("data", [])

    def pools(self, network: str, dex: str | None = None, page: int = 1) -> list[dict]:
        """Top pools. The ?dex= query param is ignored by the API, so a venue
        filter must go through the /dexes/{dex}/pools path instead."""
        base, hdr = self._onchain_base()
        if dex:
            url = f"{base}/networks/{network}/dexes/{urllib.parse.quote(dex)}/pools?page={page}"
        else:
            url = f"{base}/networks/{network}/pools?page={page}"
        return self._get(url, hdr, ttl=45).get("data", [])

    def token_pools(self, network: str, token: str) -> list[dict]:
        base, hdr = self._onchain_base()
        return self._get(f"{base}/networks/{network}/tokens/{token}/pools", hdr, ttl=60).get("data", [])

    def pool_ohlcv(self, network: str, pool: str, timeframe: str = "minute", aggregate: int = 1, limit: int = 60) -> list[list]:
        base, hdr = self._onchain_base()
        q = urllib.parse.urlencode({"aggregate": aggregate, "limit": limit, "currency": "usd"})
        data = self._get(f"{base}/networks/{network}/pools/{pool}/ohlcv/{timeframe}?{q}", hdr, ttl=60)
        return (data.get("data", {}).get("attributes", {}) or {}).get("ohlcv_list", [])

    def pool_trades(self, network: str, pool: str, limit: int = 30) -> list[dict]:
        base, hdr = self._onchain_base()
        data = self._get(f"{base}/networks/{network}/pools/{pool}/trades?trade_volume_in_usd_greater_than=0", hdr, ttl=30)
        return data.get("data", [])[:limit]

    def token_prices(self, network: str, addresses: list[str]) -> dict:
        base, hdr = self._onchain_base()
        joined = ",".join(addresses[:30])
        data = self._get(f"{base}/simple/networks/{network}/token_price/{joined}", hdr, ttl=30)
        return (data.get("data", {}) or {}).get("attributes", {}).get("token_prices", {})


CG = _Client()
