"""HTTP server — stdlib only, no framework, no build step.

Serves the dashboard and a small JSON API. A background thread records a
snapshot every SNAPSHOT_INTERVAL_S so spread persistence accumulates real
history (t0 -> t+1 -> t+2) while the process runs.
"""
from __future__ import annotations

import json
import mimetypes
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, scan as scanner, store
from .cg import CG
from .solana import SOL
from . import wallet as wallet_audit

WEB = Path(__file__).resolve().parent / "web"
_scan_cache: dict[str, tuple[float, dict]] = {}
_lab_cache: tuple[float, list] | None = None
_lock = threading.Lock()
SCAN_TTL = 25.0
LAB_TTL = 120.0


def _json(handler: BaseHTTPRequestHandler, payload: dict | list, status: int = 200) -> None:
    body = json.dumps(payload, default=str).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _file(handler: BaseHTTPRequestHandler, path: Path) -> None:
    if not path.exists() or not path.is_file():
        handler.send_error(404)
        return
    body = path.read_bytes()
    ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    server_version = "SolPulseDEXRadar/1.0"

    def log_message(self, fmt: str, *args) -> None:  # quieter logs
        return

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if route in ("/", "/index.html"):
                return _file(self, WEB / "index.html")
            if route == "/static/app.js":
                return _file(self, WEB / "app.js")
            if route == "/static/style.css":
                return _file(self, WEB / "style.css")
            if route == "/api/health":
                return self._health()
            if route == "/api/networks":
                return _json(self, {"networks": scanner.NETWORKS,
                                    "attribution": config.ATTRIBUTION,
                                    "attribution_url": config.ATTRIBUTION_URL})
            if route == "/api/scan":
                return self._scan(qs)
            if route == "/api/lab":
                return self._lab(qs)
            if route == "/api/wallet":
                return self._wallet(qs)
            if route == "/api/safety":
                return self._safety(qs)
            self.send_error(404)
        except Exception as exc:  # never leak a traceback to the browser
            _json(self, {"error": str(exc)[:300]}, status=500)

    # -- endpoints ---------------------------------------------------------
    def _health(self) -> None:
        cg_ok, cg_err = False, ""
        try:
            CG.ping()
            cg_ok = True
        except Exception as exc:
            cg_err = str(exc)[:120]
        rpc_ok, rpc_slot, rpc_err = False, None, ""
        try:
            rpc_slot = SOL.slot()
            rpc_ok = True
        except Exception as exc:
            rpc_err = str(exc)[:120]
        _json(self, {
            "ok": cg_ok and rpc_ok,
            "coingecko": {"ok": cg_ok, "tier": config.COINGECKO_TIER or "public",
                          "key_present": bool(config.COINGECKO_API_KEY), "error": cg_err},
            "solana_rpc": {"ok": rpc_ok, "slot": rpc_slot, "url": config.SOLANA_RPC_URL, "error": rpc_err},
            "attribution": config.ATTRIBUTION,
            "attribution_url": config.ATTRIBUTION_URL,
            "snapshot_interval_s": config.SNAPSHOT_INTERVAL_S,
        })

    def _scan(self, qs: dict) -> None:
        network = (qs.get("network", [config.DEFAULT_NETWORK])[0] or "solana").lower()
        sizes_raw = qs.get("sizes", [""])[0]
        sizes = tuple(int(s) for s in sizes_raw.split(",") if s.strip().isdigit()) or config.TRADE_SIZES

        key = f"{network}:{','.join(map(str, sizes))}"
        with _lock:
            hit = _scan_cache.get(key)
            if hit and time.time() - hit[0] < SCAN_TTL:
                return _json(self, hit[1])
        result = scanner.scan(network, sizes=sizes)
        result["attribution"] = config.ATTRIBUTION
        result["attribution_url"] = config.ATTRIBUTION_URL
        with _lock:
            _scan_cache[key] = (time.time(), result)
        _json(self, result)

    def _lab(self, qs: dict) -> None:
        global _lab_cache
        size = int(qs.get("size", ["2500"])[0] or 2500)
        with _lock:
            if _lab_cache and time.time() - _lab_cache[0] < LAB_TTL:
                return _json(self, {"size": size, "networks": _lab_cache[1],
                                    "attribution": config.ATTRIBUTION})
        rows = scanner.scan_all_networks(size=size)
        with _lock:
            _lab_cache = (time.time(), rows)
        _json(self, {"size": size, "networks": rows, "attribution": config.ATTRIBUTION})

    def _wallet(self, qs: dict) -> None:
        address = (qs.get("address", [""])[0] or "").strip()
        if not address:
            return _json(self, {"error": "pass ?address=<solana address>"}, status=400)
        limit = int(qs.get("limit", ["8"])[0] or 8)
        result = wallet_audit.audit(address, limit=min(limit, 20))
        result["attribution"] = config.ATTRIBUTION
        _json(self, result)

    def _safety(self, qs: dict) -> None:
        mint = (qs.get("mint", [""])[0] or "").strip()
        if not mint:
            return _json(self, {"error": "pass ?mint=<solana mint>"}, status=400)
        _json(self, SOL.token_safety(mint))


def _snapshot_loop(network: str) -> None:
    while True:
        try:
            scanner.scan(network)
        except Exception:
            pass
        time.sleep(max(15, config.SNAPSHOT_INTERVAL_S))


def serve() -> None:
    store.init()
    t = threading.Thread(target=_snapshot_loop, args=(config.DEFAULT_NETWORK,), daemon=True)
    t.start()
    httpd = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    print(f"SolPulse DEX Radar -> http://{config.HOST}:{config.PORT}  "
          f"(tier={config.COINGECKO_TIER or 'public'}, snapshot every {config.SNAPSHOT_INTERVAL_S}s)", flush=True)
    httpd.serve_forever()
