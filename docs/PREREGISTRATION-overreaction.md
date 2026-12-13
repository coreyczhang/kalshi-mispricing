# Pre-registration: fading large short-term price moves in sports contracts

Written 13 December 2026, before any holdout data settles.

## Hypothesis

After a sports contract's mid price moves sharply in six hours, the move partly
reverses. Buying against the move, at the first qualifying snapshot, earns a
positive net return after fees and spread.

## Scope (fixed)

- Series: KXMLBGAME, KXNHLGAME, KXNBAGAME, KXNFLGAME, KXEPLGAME, KXUCLGAME
  (the same six as the longshot test, so the two are comparable)
- Mid price on each hourly snapshot, from Kalshi's candlestick history.

## Trigger

A snapshot is a trigger when:
- its mid is at least 10c different from the mid six hours earlier (the earlier
  snapshot must be within 90 minutes of six hours before; otherwise it is skipped,
  and the skip is counted), and
- its mid is between 15c and 85c. The extremes are excluded because fees and
  observation noise dominate there.

## Rule

- The first trigger per market is the only entry.
- If the price rose, buy NO, which is selling YES. If it fell, buy YES.
- Net P&L per $1 contract, for the side bought at price p:
  - YES: outcome − p − 0.01 − fee(p)
  - NO: (1 − outcome) − (1 − p) − 0.01 − fee(1 − p)
  - fee(x) = 0.07 × x × (1 − x), as in the other tests.

## Test

- Mean net P&L per contract across trades.
- Event-clustered bootstrap, 2000 resamples, 95% interval.
- Supported only if the whole interval is above zero.
- Report the trade count, event count, skipped count and interval, whatever the result.

## Holdout

Only markets whose events settle on or after 14 December 2026 count. The rule and
every parameter above are fixed by this document. Earlier work already looked at
6-hour price momentum in these series, as a model feature in the Kalshi-only test,
and found no reliable edge. This rule is a specific fade, not a rerun of that test,
but it draws on the same data, so only the holdout counts.

## Sample size (planning only, not evidence)

Each trade is a binary win or loss, so per-trade standard deviation is roughly 0.4.
Detecting a 3c net edge at 80% power needs about 1,400 independent trades. The
trigger count on existing data will be counted before the holdout starts, without
looking at outcomes, so the expected sample size is known in advance.

## What changes the test

Nothing. Any change to the threshold, lookback, band, series list, direction or
holdout date makes this a new test with a new pre-registration.
