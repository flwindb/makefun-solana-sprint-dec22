"""Feed synthetic bars through main.ts and check protocol replies."""
import json, math, subprocess, sys

SYMS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
hello = {
    "type": "hello", "protocol": "agent-fun/bars-replay/v1", "seed": "1",
    "symbols": [{"symbol": s, "mint": "x", "price_scale": 6, "qty_scale": 6} for s in SYMS],
    "capital": {"quote": "USDC", "quote_scale": 6, "quote_units": "10000000000"},
    "bar_interval": "1h", "first_close_ms": 0,
    "caps": {"max_open_positions": 10, "max_orders_per_bar": 16, "max_weight_bps": 2500,
             "shorts": False, "leverage": False},
    "fees": {"fee_bps": 10, "slippage_bps": 5, "min_notional_quote_units": "1000000"},
    "latency_bars": 1,
}
lines = [json.dumps(hello)]
cash = 10_000_000_000
for seq in range(72):
    bars = []
    for j, s in enumerate(SYMS):
        drift = 0.001 * (j - 2)
        price = 100 * math.exp(drift * seq + 0.01 * math.sin(seq / 5 + j))
        bars.append({"symbol": s, "t": seq * 3600000, "o": str(int(price * 1e6)),
                     "h": str(int(price * 1e6)), "l": str(int(price * 1e6)),
                     "c": str(int(price * 1e6)), "v": "0",
                     "o_depth": ["500000000000"], "c_depth": ["500000000000"]})
    lines.append(json.dumps({
        "type": "batch", "seq": seq, "t": seq * 3600000, "bars": bars,
        "fills": [{"status": "filled"}] if seq == 1 else [],
        "account": {"cash_quote_units": str(cash), "positions": [],
                    "equity_quote_units": str(cash)},
    }))
lines.append(json.dumps({"type": "done", "seq": 72, "reason": "end_of_data",
                          "account": {"cash_quote_units": str(cash), "positions": [],
                                      "equity_quote_units": str(cash)}}))
payload = "\n".join(lines) + "\n"
outs = []
for _ in range(2):
    proc = subprocess.run(["node", "main.ts"], input=payload, capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    outs.append(proc.stdout)
assert outs[0] == outs[1], "non-deterministic output"
replies = [json.loads(x) for x in outs[0].strip().split("\n")]
assert len(replies) == 72, len(replies)
assert [r["seq"] for r in replies] == list(range(72))
seed_orders = replies[0]["orders"]
assert len(seed_orders) == 7 and all(o["side"] == "buy" for o in seed_orders), seed_orders
total = sum(int(o["notional_quote_units"]) for o in seed_orders)
assert abs(total - 7_000_000_000) < 10_000_000, total
print(f"OK: 72 replies, deterministic, seed buys={len(seed_orders)} total={total/1e6:.2f} USDC")
print("orders per bar:", [len(r["orders"]) for r in replies if r["orders"]])
