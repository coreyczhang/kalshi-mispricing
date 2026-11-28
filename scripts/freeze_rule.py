"""Freeze a cross-market rule's training set and weights, then score it on later data.

    .venv/bin/python scripts/freeze_rule.py freeze --series KXNHLGAME --cutoff 2026-11-28
    .venv/bin/python scripts/freeze_rule.py score  --series KXNHLGAME --cutoff 2026-11-28

Why this exists: a holdout is only pre-registered if its training set is fixed on
the freeze date. Refitting later from a database that keeps growing silently
changes the weights. A freeze writes the training event list, the weights and the
code commit to docs/freezes/, and score reads those rather than refitting.

The rule is the one in scripts/cross_market_backtest.py: features are the logit
price, log1p hours and the event overround. Scoring uses events that close on or
after the cutoff and only snapshots at or after it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from kmm.fees import BASE_FEE_RATE  # noqa: E402
from scripts.cross_market_backtest import (  # noqa: E402
    HALF_SPREAD, MIN_SIBLINGS, MIN_TRAIN_EVENTS, PRICE_CAP, features,
)
from scripts.kalshi_only_backtest import report  # noqa: E402
from scripts.strategy_backtest import fit_logistic  # noqa: E402

DB = ROOT / "data" / "calibration.sqlite"
FREEZES = ROOT / "docs" / "freezes"


def _cutoff_ms(text: str) -> int:
    return int(datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)


def _load(series: str) -> list[dict]:
    """Every snapshot for the series, with its overround and fetch time."""
    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT ticker, event_ticker, ts_ms, implied_prob, outcome, hours_to_res, fetched_ms "
        "FROM calibration_obs WHERE series_ticker = ?", (series,)).fetchall()
    conn.close()
    total: dict[tuple[str, int], float] = defaultdict(float)
    count: dict[tuple[str, int], int] = defaultdict(int)
    for _t, e, ts, p, _y, _h, _f in rows:
        total[(e, ts)] += p
        count[(e, ts)] += 1
    return [{"ticker": t, "event": e, "ts": ts, "price": p, "outcome": y, "hours": h,
             "fetched": f, "overround": total[(e, ts)] - 1.0}
            for t, e, ts, p, y, h, f in rows if count[(e, ts)] >= MIN_SIBLINGS]


def _code_commit() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def _path(series: str, cutoff: str) -> Path:
    return FREEZES / f"{series}-{cutoff}.json"


def freeze(series: str, cutoff: str) -> None:
    cut = _cutoff_ms(cutoff)
    obs = _load(series)
    close: dict[str, int] = defaultdict(int)
    for o in obs:
        close[o["event"]] = max(close[o["event"]], o["ts"])
    train = [o for o in obs if close[o["event"]] < cut and o["fetched"] < cut]
    events = sorted({o["event"] for o in train})
    if len(events) < MIN_TRAIN_EVENTS:
        raise SystemExit(f"only {len(events)} training events; need {MIN_TRAIN_EVENTS}")
    w = fit_logistic(np.array([features(o) for o in train]),
                     np.array([o["outcome"] for o in train], dtype=float))
    digest = hashlib.sha256("\n".join(events).encode()).hexdigest()
    artifact = {
        "series": series,
        "rule": "cross_market_overround: logit(price), log1p(hours), overround",
        "cutoff": cutoff,
        "frozen_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code_commit": _code_commit(),
        "train_events": events,
        "train_event_sha256": digest,
        "weights": [float(x) for x in w],
    }
    FREEZES.mkdir(parents=True, exist_ok=True)
    path = _path(series, cutoff)
    if path.exists():
        raise SystemExit(f"{path} already exists; a freeze is never overwritten")
    path.write_text(json.dumps(artifact, indent=2) + "\n")
    print(f"froze {len(events)} training events; weights {np.round(w, 3).tolist()}")
    print(f"wrote {path}")


def score(series: str, cutoff: str) -> None:
    path = _path(series, cutoff)
    if not path.exists():
        raise SystemExit(f"no freeze at {path}; run freeze first, scoring never refits")
    artifact = json.loads(path.read_text())
    events = set(artifact["train_events"])
    if hashlib.sha256("\n".join(sorted(events)).encode()).hexdigest() != artifact["train_event_sha256"]:
        raise SystemExit("training event list does not match its checksum; refusing to score")
    w = np.array(artifact["weights"])
    cut = _cutoff_ms(cutoff)
    frozen_ms = int(datetime.fromisoformat(artifact["frozen_utc"]).timestamp() * 1000)
    obs = _load(series)
    # Out of sample means fetched after the freeze, not merely closed after the cutoff.
    test = [o for o in obs if o["ts"] >= cut and o["fetched"] >= frozen_ms
            and o["event"] not in events]
    fired: set[str] = set()
    trades: list[dict] = []
    for o in sorted(test, key=lambda z: z["ts"]):
        if o["ticker"] in fired or o["price"] > PRICE_CAP:
            continue
        q = 1 / (1 + math.exp(-float(features(o) @ w)))
        fee = BASE_FEE_RATE * o["price"] * (1 - o["price"])
        if q <= o["price"] + HALF_SPREAD + fee:
            continue
        fired.add(o["ticker"])
        trades.append({"event": o["event"], "pnl": o["outcome"] - o["price"] - HALF_SPREAD - fee})
    print(f"freeze {path.name}: {len(events)} training events, commit {artifact['code_commit'][:7]}")
    print(f"post-cutoff events scored: {len({o['event'] for o in test})}")
    report(f"Frozen holdout {series} from {cutoff}", trades, np.random.default_rng(0))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["freeze", "score"])
    parser.add_argument("--series", required=True)
    parser.add_argument("--cutoff", required=True, help="YYYY-MM-DD, UTC")
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.series, args.cutoff)
    else:
        score(args.series, args.cutoff)


if __name__ == "__main__":
    main()
