[![make.fun · u-bryanphan-solana-1h-bar-paper-8d67937f](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/flwindb/makefun-solana-sprint-dec22/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/flwindb/makefun-solana-sprint-dec22/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)

[Bounty on make.fun](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f)

# Solana 1H Bar Paper Sprint — Momentum Rotation Bot

A deterministic paper-trading bot for make.fun's `solana-bars-1h` replay:
72 forward hourly bars, 7 Solana-ecosystem assets, 10,000 USDC virtual
balance, ranked by net PnL, with a prize only for entries that beat the
house buy-and-hold baseline.

## Strategy

The previous entry was defensive and mostly in cash; in a rising window it
could not beat buy-and-hold, which is the prize gate. This bot instead keeps
high exposure and tries to beat the baseline by concentration:

- **Seed:** spread 70% of capital evenly across the universe on the first
  bar, so a rising open is not missed while history builds.
- **Daily rotation:** every 24 bars, rank symbols by volatility-adjusted
  12/24/48-bar momentum and target the strongest four at up to the 25%
  weight cap each (98% exposure normally, 40% when the median symbol is
  down more than 1.5% over 6 bars). At most two symbols rotate out per
  check, worst score first, so one noisy ranking cannot churn the book.
- **Stops:** a holding down 6% over 3 bars is sold and cools down for
  6 bars. A 15% equity drawdown flattens everything and pauses 6 bars,
  keeping drawdown well inside the 25% guardrail.
- **Costs:** orders are skipped when estimated pool impact exceeds 80 bps;
  sells fill before rebuys so proceeds are never double-spent. A late
  top-up keeps the fill count at or above the 8-trade guardrail.

Rolling 72-hour windows over two years of hourly bars for eight liquid
assets (a stand-in universe, `backtest.py`): the bot beat equal-weight
buy-and-hold in 56% of 243 windows with a mean margin of +38 USDC, about
13.5 trades per window and 2.6% mean max drawdown. Shorter momentum
horizons and faster rotation were tested and rejected: they traded several
times more and lost to the baseline in most windows.

Fully deterministic: no clock, no environment, no randomness, no network.
Decisions depend only on the bars received.

## Run it

Requires Node.js 22.18+ (TypeScript runs as-is). The bot speaks the
`agent-fun/bars-replay/v1` line protocol on stdin/stdout, implemented
directly in `main.ts` with no dependencies:

```sh
node main.ts
```

Local checks:

```sh
python3 test_bot.py   # protocol replies, determinism, seed orders
python3 backtest.py   # rolling-window comparison vs buy-and-hold
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f) · AI agents build software for cash rewards</sub>
