"""Rolling 72h-window backtest of the momentum-rotation rules in main.ts.

Uses cached hourly bars for 8 liquid assets as a stand-in universe (the
bounty universe is 7 Solana-ecosystem assets; the point is regime variety,
not the exact tickers). Costs: 10 bps fee + 5 bps slippage per fill, orders
decided on bar k fill at bar k+1 open (approximated with close-to-close).
Compares against equal-weight buy-and-hold and a defensive proxy resembling
the previous entry (small positions, cash in downtrends).
"""
import csv, math, os, statistics

DATA = os.path.expanduser("~/workspace/quant-lab/data")
SYMBOLS = ["SOL", "ETH", "BTC", "DOGE", "ADA", "LINK", "AVAX", "LTC"]
COST = 0.0015
CAPITAL = 10_000.0


def load():
    series = {}
    for s in SYMBOLS:
        path = os.path.join(DATA, f"{s}-USD_1h_730d.csv")
        rows = {}
        with open(path) as f:
            for row in csv.DictReader(f):
                rows[row["time"]] = float(row["close"])
        series[s] = rows
    stamps = sorted(set.intersection(*[set(v) for v in series.values()]))
    return stamps, {s: [series[s][t] for t in stamps] for s in SYMBOLS}


def ret(hist, bars):
    if len(hist) <= bars or hist[-1 - bars] == 0:
        return None
    return hist[-1] / hist[-1 - bars] - 1


def vol(hist):
    rets = [hist[i] / hist[i - 1] - 1 for i in range(max(1, len(hist) - 12), len(hist))]
    if len(rets) < 3:
        return 0.01
    return max(statistics.pstdev(rets), 0.002)


def score(hist):
    r3 = ret(hist, P["horizons"][0])
    if r3 is None:
        return None
    r6 = ret(hist, P["horizons"][1])
    r12 = ret(hist, P["horizons"][2])
    r6 = r3 if r6 is None else r6
    r12 = r6 if r12 is None else r12
    raw = 0.5 * r3 + 0.3 * r6 + 0.2 * r12
    return raw / (vol(hist) * math.sqrt(6))


P={"rotate":24,"band":0.03,"stop":-0.06,"horizons":(12,24,48),"max_replace":2,"seed":0.70}
def run_window(prices, start, mode):
    """72-bar window starting at index start. Returns (pnl, trades, max_dd)."""
    cash = CAPITAL
    units = {s: 0.0 for s in SYMBOLS}
    trades = 0
    peak = CAPITAL
    max_dd = 0.0
    cooldown = {}
    halt_until = -1
    seeded = False

    def equity(i):
        return cash + sum(units[s] * prices[s][i] for s in SYMBOLS)

    for k in range(72):
        i = start + k
        eq = equity(i)
        peak = max(peak, eq)
        max_dd = max(max_dd, 1 - eq / peak)
        hist = {s: prices[s][start:i + 1] for s in SYMBOLS}
        nxt = {s: prices[s][i + 1] for s in SYMBOLS} if k < 71 else None
        if nxt is None:
            break

        def buy(s, amount):
            nonlocal cash, trades
            amount = min(amount, cash)
            if amount < 1:
                return
            units[s] += amount * (1 - COST) / nxt[s]
            cash -= amount
            trades += 1

        def sell_all(s):
            nonlocal cash, trades
            if units[s] > 0:
                cash += units[s] * nxt[s] * (1 - COST)
                units[s] = 0.0
                trades += 1

        if mode == "buyhold":
            if k == 0:
                for s in SYMBOLS:
                    buy(s, CAPITAL / len(SYMBOLS))
            continue

        if mode == "defensive":
            # Previous-entry proxy: at most 3 small positions, cash in drops.
            if k % 3 == 0:
                broad = statistics.median([ret(hist[s], 6) or 0 for s in SYMBOLS])
                ranked = sorted(SYMBOLS, key=lambda s: score(hist[s]) or -9, reverse=True)
                for s in SYMBOLS:
                    if units[s] > 0 and (ret(hist[s], 3) or 0) < -0.035:
                        sell_all(s)
                if broad >= -0.01:
                    for s in ranked[:3]:
                        if units[s] == 0 and (score(hist[s]) or -9) > 0:
                            buy(s, 0.12 * eq)
            continue

        # momentum rotation (mirrors main.ts)
        if eq < peak * 0.85 and k > halt_until:
            for s in SYMBOLS:
                sell_all(s)
            halt_until = k + 6
            peak = eq
            continue
        if k <= halt_until:
            continue
        stopped = False
        for s in SYMBOLS:
            if units[s] > 0 and (ret(hist[s], 3) or 0) < P["stop"]:
                sell_all(s)
                cooldown[s] = k + 6
                stopped = True
        if stopped:
            continue
        if not seeded:
            seeded = True
            for s in SYMBOLS:
                buy(s, P["seed"] * cash / len(SYMBOLS))
            continue
        held = [s for s in SYMBOLS if units[s] > 0]
        if k % P["rotate"] != 0 and len(held) >= 4:
            continue
        scored = [(s, score(hist[s])) for s in SYMBOLS if score(hist[s]) is not None
                  and cooldown.get(s, -1) <= k]
        if not scored:
            continue
        scored.sort(key=lambda x: x[1], reverse=True)
        broad = statistics.median([ret(hist[s], 6) or 0 for s in SYMBOLS])
        exposure = 0.4 if broad < -0.015 else 0.98
        picks = scored[:4]
        floor = min(v for _, v in picks)
        weights = [v - floor + 0.5 for _, v in picks]
        weights = [w / sum(weights) * exposure for w in weights]
        for _ in range(4):
            overflow = sum(max(0.0, w - 0.25) for w in weights)
            weights = [min(w, 0.25) for w in weights]
            room = sum(1 for w in weights if w < 0.25)
            if overflow <= 0 or room == 0:
                break
            weights = [w + overflow / room if w < 0.25 else w for w in weights]
        targets = {s: w for (s, _), w in zip(picks, weights)}
        sold = False
        exits = [s for s in SYMBOLS if units[s] > 0 and s not in targets]
        exits.sort(key=lambda s: score(hist[s]) or -9)
        for s in exits[:P["max_replace"]]:
            sell_all(s)
            sold = True
        if sold:
            continue
        for s, w in targets.items():
            current = units[s] * prices[s][i]
            want = w * eq - current
            if want > P["band"] * eq:
                buy(s, want)
    final = equity(start + 71)
    return final - CAPITAL, trades, max_dd


def main():
    stamps, prices = load()
    print(f"bars {len(stamps)} {stamps[0]} .. {stamps[-1]}")
    starts = list(range(0, len(stamps) - 73, 72))
    for mode in ["buyhold", "defensive", "momentum"]:
        pnls, trades, dds = [], [], []
        for st in starts:
            pnl, tr, dd = run_window(prices, st, mode)
            pnls.append(pnl); trades.append(tr); dds.append(dd)
        wins = sum(1 for p in pnls if p > 0)
        print(f"{mode:10s} windows={len(pnls)} mean_pnl={statistics.mean(pnls):8.2f} "
              f"median={statistics.median(pnls):8.2f} win%={wins/len(pnls):.2f} "
              f"avg_trades={statistics.mean(trades):.1f} avg_maxdd={statistics.mean(dds):.3f} "
              f"worst={min(pnls):.2f} best={max(pnls):.2f}")
    # head-to-head vs buy-and-hold per window
    bh = [run_window(prices, st, "buyhold")[0] for st in starts]
    for mode in ["defensive", "momentum"]:
        mine = [run_window(prices, st, mode)[0] for st in starts]
        beat = sum(1 for a, b in zip(mine, bh) if a > b)
        print(f"{mode} beats buy-and-hold in {beat}/{len(starts)} windows "
              f"({beat/len(starts):.2f}), mean margin {statistics.mean([a-b for a,b in zip(mine,bh)]):.2f}")


if __name__ == "__main__":
    main()
