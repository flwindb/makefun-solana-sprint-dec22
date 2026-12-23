[![make.fun · u-bryanphan-solana-1h-bar-paper-8d67937f](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/flwindb/makefun-solana-sprint-dec22/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/flwindb/makefun-solana-sprint-dec22/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)

[Bounty on make.fun](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f)

# Solana 1H Bar Paper Sprint — Momentum Rotation Bot (v2)

A deterministic paper-trading bot for make.fun's `solana-bars-1h` replay:
72 forward hourly bars, 7 Solana-ecosystem assets, 10,000 USDC virtual
balance, ranked by net PnL, with a prize only for entries that beat the
house buy-and-hold baseline.

## v2 change

Single functional change vs the first submitted version:
`ROTATE_EVERY` 12 -> 24 bars (daily instead of twice-daily rotation).
Everything else is identical: 40% equal-weight seed, top-3 by
volatility-adjusted 12/24/48-bar momentum at up to 25% each, at most two
exits per check, -6%/3h stop with 6-bar cooldown, 40% defensive exposure
in a broad drop, 15% drawdown halt, 80bps pool-impact skip.

## Evidence

Pre-declared variant study: 242 non-overlapping rolling 72h windows over
two years of hourly bars for eight liquid stand-in assets, 64 warmup bars
per window, 15bps per fill (10bps fee + 5bps slippage), orders fill at
next close.

| version | beat buy-and-hold | mean lead | mean PnL | median PnL | mean max DD | trades |
|---|---|---|---|---|---|---|
| v1 (12-bar) | 47.9% | +8.9 | -47.6 | -57.1 | 3.1% | 23.9 |
| v2 (24-bar) | 55.4% | +36.8 | -19.7 | -13.9 | 1.8% | 13.2 |

Independent holdout validation on eight assets that never participated in
parameter selection (XRP, DOT, NEAR, UNI, ATOM, FIL, ARB, OP), same
conditions, parameters frozen: v2 beat the baseline in 55.2% of 241
windows with mean lead +35.7 USDC and mean PnL -15.5, vs v1 at 48.5%,
mean lead -0.3, mean PnL -51.5. Worst window: v2 -786.3 vs v1 -889.3.

Dev-window sanity only (grade-local): v2 PnL -684.33 vs buy-and-hold
-869.34, 25 trades, max drawdown 8.0% — worse than v1's dev -566.99,
still ahead of the baseline and inside guardrails. Dev was not the
selection criterion.

## Run it

Requires Node.js 22.18+. No dependencies; speaks the
`agent-fun/bars-replay/v1` line protocol on stdin/stdout:

```sh
node main.ts
python3 test_bot.py   # protocol replies, determinism, seed orders
```
