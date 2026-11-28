# Pre-registration: favourite-longshot bias in sports contracts

Written 3 November 2026, before any new data is scored.

## Hypothesis

Sports YES contracts priced between 10c and 20c resolve YES less often than their
price implies.

## Scope (fixed)

- Series: KXMLBGAME, KXNHLGAME, KXNBAGAME, KXNFLGAME, KXEPLGAME, KXUCLGAME
- Price band: 10c to 20c inclusive, on the first snapshot in the band per market
- Horizon: the first in-band snapshot, not a chosen one

## Metric

Gap = (observed YES rate) minus (mean price), over the markets in scope.
A negative gap supports the hypothesis.

## Test

- Event-clustered bootstrap, 2000 resamples, 95% interval on the gap.
- The hypothesis is supported only if the whole interval is below zero.
- Report the gap, the interval and the market and event counts, whatever the result.

## Holdout

Only markets whose events close on or after 4 November 2026 are scored. Nothing
from before that date counts toward the result. Earlier data was already seen in
exploratory work, including a −2.2 point gap on 369 markets. That figure is not
evidence and is not part of this test.

## Sample size

At an estimated per-market standard deviation of 0.34, detecting a 3-point gap
at 80% power needs about 1,000 independent markets. A 5-point gap needs about
360. The stored history gives about 369 markets, so a 3-point test needs months of
new data, and a 5-point test needs roughly one more season.

## What changes the test

Nothing. The bucket, series list, metric, horizon and decision rule are fixed here.
Any change after new data arrives makes this a new test with a new pre-registration.

## Amendment, 4 November 2026: forward design

The forward test is scored by `scripts/longshot_forward.py`. It records, for each
open market in scope, the first snapshot in the 10c to 20c band taken within 72
hours of close. The decision price is frozen when first logged. Outcomes come from
Kalshi's settled result. The metric and decision rule are unchanged from above.
The forward snapshot is at most 72 hours before resolution, not exactly three days,
because the logger runs daily. Logged predictions are not changed after logging.
