"""Live Solana Mainnet RPC client — token safety and transaction metadata.

Everything here is a real JSON-RPC call. No key, no signing, no writes.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import config

UA = "SolPulseDEXRadar/1.0"


class SolanaRPC:
    def __init__(self, url: str | None = None) -> None:
        self.url = url or config.SOLANA_RPC_URL
        self.calls = 0

    def call(self, method: str, params: list) -> object:
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        req = urllib.request.Request(
            self.url, data=payload,
            headers={"Content-Type": "application/json", "User-Agent": UA},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=35) as resp:
                    body = json.loads(resp.read())
                self.calls += 1
                if "error" in body:
                    raise RuntimeError(f"RPC {method}: {body['error'].get('message')}")
                return body.get("result")
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    import time
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise
        raise RuntimeError(f"RPC {method} failed after retries")

    # -- primitives --------------------------------------------------------
    def slot(self) -> int:
        return int(self.call("getSlot", []))

    def account_info(self, address: str) -> dict | None:
        res = self.call("getAccountInfo", [address, {"encoding": "jsonParsed"}])
        return (res or {}).get("value")

    def token_supply(self, mint: str) -> dict:
        return self.call("getTokenSupply", [mint]) or {}

    def signatures(self, address: str, limit: int = 10) -> list[dict]:
        return self.call("getSignaturesForAddress", [address, {"limit": limit}]) or []

    def transaction(self, signature: str) -> dict | None:
        return self.call("getTransaction", [signature, {
            "encoding": "jsonParsed",
            "maxSupportedTransactionVersion": 0,
        }])

    # -- composed ----------------------------------------------------------
    def token_safety(self, mint: str) -> dict:
        """Real mint authority / freeze authority / supply / slot for a mint."""
        info = self.account_info(mint)
        out: dict = {"mint": mint, "slot": self.slot(), "found": bool(info)}
        if not info:
            return out
        data = (info.get("data") or {})
        parsed = (data.get("parsed") or {}).get("info", {}) if isinstance(data, dict) else {}
        out.update({
            "owner_program": info.get("owner"),
            "executable": info.get("executable"),
            "lamports": info.get("lamports"),
            "decimals": parsed.get("decimals"),
            "mint_authority": parsed.get("mintAuthority"),
            "freeze_authority": parsed.get("freezeAuthority"),
            "supply_raw": parsed.get("supply"),
            "is_initialized": parsed.get("isInitialized"),
        })
        try:
            sup = self.token_supply(mint).get("value", {})
            out["supply_ui"] = sup.get("uiAmountString")
            out["supply_decimals"] = sup.get("decimals")
        except Exception:
            pass
        # A mint with no mint authority can never inflate; a live freeze
        # authority can still lock holders' accounts.
        out["mint_authority_revoked"] = out.get("mint_authority") in (None, "")
        out["freeze_authority_revoked"] = out.get("freeze_authority") in (None, "")
        return out


SOL = SolanaRPC()
