"""Forward test of the pre-registered favourite-longshot rule. No money is traded.

    .venv/bin/python scripts/longshot_forward.py log     # run daily
    .venv/bin/python scripts/longshot_forward.py settle  # run daily, after resolution
    .venv/bin/python scripts/longshot_forward.py score

The rule is fixed in docs/PREREGISTRATION-longshot.md. For each open sports market
whose close is within LOG_WINDOW_HOURS, the first snapshot in the 10c to 20c band
is recorded. That price is the decision, and it is frozen with INSERT OR IGNORE,
so later runs cannot overwrite it. Settlement fills in the outcome once Kalshi
reports a result. Score compares the observed YES rate with the mean logged price.
"""

from __future__ import annotations

import argparse
import asyncio
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datetime import datetime  # noqa: E402

from kmm.auth import KalshiSigner  # noqa: E402
from kmm.config import load_credentials  # noqa: E402
from kmm.rest import KalshiREST  # noqa: E402

DB = ROOT / "data" / "forward.sqlite"
SERIES = ["KXMLBGAME", "KXNHLGAME", "KXNBAGAME", "KXNFLGAME", "KXEPLGAME", "KXUCLGAME"]
BAND_LO, BAND_HI = 0.10, 0.20
LOG_WINDOW_HOURS = 72

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    ticker       TEXT PRIMARY KEY,
    series       TEXT NOT NULL,
    event_ticker TEXT,
    logged_ms    INTEGER NOT NULL,
    close_ms     INTEGER NOT NULL,
    price        REAL NOT NULL,
    outcome      INTEGER,
    settled_ms   INTEGER
);
"""


def _ms(iso: str | None) -> int | None:
    if not iso:
        return None
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def _mid(market: dict) -> float | None:
    try:
        bid = float(market["yes_bid_dollars"])
        ask = float(market["yes_ask_dollars"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < bid <= ask < 1):
        return None
    return (bid + ask) / 2


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB)
    conn.executescript(SCHEMA)
    return conn


async def _client():
    creds = load_credentials()
    signer = KalshiSigner.from_file(creds.key_id, creds.private_key_path)
    return KalshiREST(signer, env=creds.env)


async def log_predictions() -> None:
    now_ms = int(time.time() * 1000)
    horizon_ms = now_ms + LOG_WINDOW_HOURS * 3600 * 1000
    conn = _db()
    logged = 0
    async with await _client() as rest:
        for series in SERIES:
            markets = await rest.get_markets(series_ticker=series, status="open")
            for m in markets:
                close = _ms(m.get("close_time"))
                price = _mid(m)
                if close is None or price is None or close > horizon_ms or close <= now_ms:
                    continue
                if not (BAND_LO <= price <= BAND_HI):
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO predictions "
                    "(ticker, series, event_ticker, logged_ms, close_ms, price) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (m["ticker"], series, m.get("event_ticker"), now_ms, close, price),
                )
                logged += cur.rowcount
    conn.commit()
    print(f"logged {logged} new in-band predictions")


async def settle_predictions() -> None:
    conn = _db()
    pending = [r[0] for r in conn.execute(
        "SELECT ticker FROM predictions WHERE outcome IS NULL").fetchall()]
    settled = 0
    async with await _client() as rest:
        for ticker in pending:
            m = await rest.get_market(ticker)
            result = (m.get("result") or "").lower()
            if result in ("yes", "no"):
                conn.execute(
                    "UPDATE predictions SET outcome = ?, settled_ms = ? WHERE ticker = ?",
                    (1 if result == "yes" else 0, int(time.time() * 1000), ticker),
                )
                settled += 1
    conn.commit()
    print(f"settled {settled} of {len(pending)} pending predictions")


def score() -> None:
    conn = _db()
    rows = conn.execute(
        "SELECT event_ticker, price, outcome FROM predictions WHERE outcome IS NOT NULL"
    ).fetchall()
    if not rows:
        print("no settled predictions yet")
        return
    import numpy as np

    rng = np.random.default_rng(0)
    by_event: dict[str, list[tuple[float, int]]] = {}
    for event, price, outcome in rows:
        by_event.setdefault(event or "", []).append((price, outcome))
    events = list(by_event)
    gaps = [(outcome - price) for event in events for price, outcome in by_event[event]]
    mean_gap = float(np.mean(gaps))
    boots = []
    for _ in range(2000):
        pick = rng.choice(len(events), size=len(events), replace=True)
        boots.append(np.mean([g for i in pick for g in
                              [o - p for p, o in by_event[events[i]]]]))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    mean_price = float(np.mean([p for p, _ in (x for e in by_event.values() for x in e)]))
    yes_rate = float(np.mean([o for _, o in (x for e in by_event.values() for x in e)]))
    print(f"settled markets: {len(rows)} across {len(events)} events")
    print(f"mean price {mean_price:.3f}, observed YES rate {yes_rate:.3f}")
    print(f"gap (YES rate minus price) {mean_gap:+.4f}  95% CI over events [{lo:+.4f}, {hi:+.4f}]")
    print("supports the hypothesis" if hi < 0 else "does not yet support the hypothesis")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["log", "settle", "score"])
    args = parser.parse_args()
    if args.command == "log":
        asyncio.run(log_predictions())
    elif args.command == "settle":
        asyncio.run(settle_predictions())
    else:
        score()


if __name__ == "__main__":
    main()
