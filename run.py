#!/usr/bin/env python3
"""SolPulse DEX Radar — entry point.

    python3 run.py

Serves the dashboard on http://127.0.0.1:8787 (override with HOST / PORT).
"""
from radar.server import serve

if __name__ == "__main__":
    serve()
