import statistics, itertools
import backtest as bt

stamps, prices = bt.load()
starts = list(range(0, len(stamps) - 73, 72))
bh = [bt.run_window(prices, st, "buyhold")[0] for st in starts]

def evaluate(**kw):
    bt.P.update(kw)
    res = [bt.run_window(prices, st, "momentum") for st in starts]
    pnls = [r[0] for r in res]
    beat = sum(1 for a, b in zip(pnls, bh) if a > b) / len(starts)
    return beat, statistics.mean(pnls), statistics.mean([a - b for a, b in zip(pnls, bh)]), statistics.mean([r[1] for r in res])

base = dict(rotate=3, band=0.03, stop=-0.025, horizons=(3, 6, 12), max_replace=9, seed=0.70)
for label, kw in [
    ("base", {}),
    ("rotate6", dict(rotate=6)),
    ("rotate12", dict(rotate=12)),
    ("rotate24", dict(rotate=24)),
    ("horizons6/12/24", dict(horizons=(6, 12, 24))),
    ("horizons12/24/48", dict(horizons=(12, 24, 48))),
    ("band8", dict(band=0.08)),
    ("stop-5", dict(stop=-0.05)),
    ("replace1", dict(max_replace=1)),
    ("replace2", dict(max_replace=2)),
    ("seed98", dict(seed=0.98)),
    ("combo A r12 h6/12/24 rep2", dict(rotate=12, horizons=(6, 12, 24), max_replace=2)),
    ("combo B r24 h12/24/48 rep2", dict(rotate=24, horizons=(12, 24, 48), max_replace=2)),
    ("combo C r12 h12/24/48 rep1 band8", dict(rotate=12, horizons=(12, 24, 48), max_replace=1, band=0.08)),
    ("combo D r6 h6/12/24 rep1", dict(rotate=6, horizons=(6, 12, 24), max_replace=1)),
]:
    bt.P.update(base)
    beat, mean, margin, trades = evaluate(**kw)
    print(f"{label:34s} beatBH={beat:.2f} mean_pnl={mean:8.2f} margin={margin:8.2f} trades={trades:.1f}")
