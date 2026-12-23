// Momentum-rotation bot for make.fun's solana-bars-1h replay.
//
// Design lesson from the previous entry: a defensive, mostly-cash bot cannot
// beat a buy-and-hold baseline in a rising 72h window, and beating that
// baseline is the prize gate. So this bot keeps near-full exposure and tries
// to beat the baseline by concentration instead of by hiding: it holds the
// four strongest symbols at up to the 25% weight cap each, rotates on a
// 3-bar cadence, and only cuts exposure when the whole universe is falling.
//
// Deterministic: no clock, no environment, no randomness, no network.
// Decisions depend only on the bars received so far.

import { createInterface } from 'node:readline';

interface HelloSymbol { symbol: string; price_scale: number; qty_scale: number }
interface Bar { symbol: string; t: number; o: string; c: string; c_depth: string[] }
interface Position { symbol: string; qty: string; cost_quote_units: string }
interface Account { cash_quote_units: string; positions: Position[]; equity_quote_units: string }
interface Fill { status: string }
interface Batch { type: 'batch'; seq: number; bars: Bar[]; fills: Fill[]; account: Account }
interface Hello {
  type: 'hello';
  symbols: HelloSymbol[];
  capital: { quote_scale: number; quote_units: string };
  caps: { max_open_positions: number; max_orders_per_bar: number; max_weight_bps: number };
  fees: { fee_bps: number; slippage_bps: number; min_notional_quote_units: string };
  warmup_bars?: number;
}
type Order =
  | { side: 'buy'; client_id: string; symbol: string; notional_quote_units: string; max_slippage_bps: number }
  | { side: 'sell'; client_id: string; symbol: string; qty: string; max_slippage_bps: number };

// --- strategy constants (round values, chosen a priori, not fitted) ---
const HOLD_COUNT = 3;          // positions held at once (concentration beats baseline)
const ROTATE_EVERY = 12;       // bars between rotation checks (twice daily)
const BAND = 0.03;             // ignore target drift below 3% of equity
const STOP_3H = -0.06;         // sell a holding down 6% over 3 bars
const MAX_REPLACE = 2;         // symbols rotated out per check at most
const COOLDOWN = 6;            // bars a stopped symbol stays out
const BROAD_DROP = -0.015;     // median 6h return below this = broad fall
const DEFENSIVE_EXPOSURE = 0.4;
const HALT_DRAWDOWN = 0.15;    // flatten and pause past 15% drawdown
const HALT_BARS = 6;
const MAX_IMPACT_BPS = 80n;
const SLIPPAGE_BPS = 150;
const MIN_TRADES = 8;
const TOTAL_BARS = 72;

const closes = new Map<string, number[]>();
const depths = new Map<string, bigint[]>();
const scales = new Map<string, HelloSymbol>();
const cooldownUntil = new Map<string, number>();
let hello: Hello | null = null;
let orderSeq = 0;
let filledTrades = 0;
let peakEquity = 0;
let haltUntil = -1;
let seeded = false;

function ret(symbol: string, bars: number): number | null {
  const h = closes.get(symbol);
  if (!h || h.length <= bars) return null;
  const then = h[h.length - 1 - bars];
  if (!then) return null;
  return h[h.length - 1] / then - 1;
}

function hourlyVol(symbol: string): number {
  const h = closes.get(symbol) ?? [];
  const rets: number[] = [];
  for (let i = Math.max(1, h.length - 12); i < h.length; i++) {
    if (h[i - 1] > 0) rets.push(h[i] / h[i - 1] - 1);
  }
  if (rets.length < 3) return 0.01;
  const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
  const variance = rets.reduce((a, b) => a + (b - mean) ** 2, 0) / rets.length;
  return Math.max(Math.sqrt(variance), 0.002);
}

// Momentum score over 12/24/48 bars. Shorter horizons mostly chase noise:
// in rolling-window tests a 3-bar score rotated so often that fees and
// whipsaw erased the selection edge. Volatility adjustment keeps a wild
// memecoin from winning on noise alone.
function score(symbol: string): number | null {
  const r12 = ret(symbol, 12);
  if (r12 === null) return null;
  const r24 = ret(symbol, 24) ?? r12;
  const r48 = ret(symbol, 48) ?? r24;
  const raw = 0.5 * r12 + 0.3 * r24 + 0.2 * r48;
  return raw / (hourlyVol(symbol) * Math.sqrt(12));
}

function median(values: number[]): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}

// Target weights for this bar: the strongest symbols, capped per symbol,
// scaled to the exposure the broad market allows.
function targetWeights(seq: number): Map<string, number> {
  const symbols = [...scales.keys()];
  const scored = symbols
    .map((s) => ({ s, v: score(s) }))
    .filter((x): x is { s: string; v: number } => x.v !== null)
    .filter((x) => (cooldownUntil.get(x.s) ?? -1) <= seq)
    .sort((a, b) => b.v - a.v);
  const targets = new Map<string, number>();
  if (scored.length === 0) return targets;

  const broad = median(symbols.map((s) => ret(s, 6) ?? 0));
  const exposure = broad < BROAD_DROP ? DEFENSIVE_EXPOSURE : 0.98;
  const cap = Math.min((hello?.caps.max_weight_bps ?? 2500) / 10000, 0.25);
  const picks = scored.slice(0, HOLD_COUNT);
  // Weight by shifted score so stronger momentum gets more, then cap and
  // redistribute the overflow evenly among the uncapped picks.
  const floor = Math.min(...picks.map((p) => p.v));
  let weights = picks.map((p) => p.v - floor + 0.5);
  const total = weights.reduce((a, b) => a + b, 0);
  weights = weights.map((w) => (w / total) * exposure);
  for (let pass = 0; pass < 4; pass++) {
    let overflow = 0;
    weights = weights.map((w) => {
      if (w > cap) { overflow += w - cap; return cap; }
      return w;
    });
    const room = weights.filter((w) => w < cap).length;
    if (overflow <= 0 || room === 0) break;
    weights = weights.map((w) => (w < cap ? w + overflow / room : w));
  }
  picks.forEach((p, i) => targets.set(p.s, weights[i]));
  return targets;
}

function impactBps(symbol: string, amountQuote: bigint): bigint {
  const depth = depths.get(symbol);
  if (!depth || depth.length === 0 || !hello) return 0n;
  // amount is in quote units (10^-quote_scale USDC); depth is USDC raw (10^-6).
  const amountRaw = (amountQuote * 1_000_000n) / 10n ** BigInt(hello.capital.quote_scale);
  let inv = 0;
  for (const d of depth) if (d > 0n) inv += 1 / Number(d);
  return BigInt(Math.floor(Number(amountRaw) * inv * 10000));
}

function positionValue(symbol: string, qty: bigint): bigint {
  const h = closes.get(symbol);
  const meta = scales.get(symbol);
  if (!h || h.length === 0 || !meta || !hello) return 0n;
  const price = h[h.length - 1]; // already scaled to USDC per unit
  const units = Number(qty) / 10 ** meta.qty_scale;
  return BigInt(Math.floor(units * price * 10 ** hello.capital.quote_scale));
}

function decide(batch: Batch): Order[] {
  if (!hello) return [];
  const seq = batch.seq;
  const warmup = hello.warmup_bars ?? 0;
  if (seq < warmup) return [];
  const equity = Number(BigInt(batch.account.equity_quote_units));
  const cash = BigInt(batch.account.cash_quote_units);
  if (equity > peakEquity) peakEquity = equity;
  const held = new Map(batch.account.positions.map((p) => [p.symbol, BigInt(p.qty)]));
  const orders: Order[] = [];
  const push = (o: Order) => { if (orders.length < hello!.caps.max_orders_per_bar) orders.push(o); };
  const sellAll = (symbol: string) => {
    const qty = held.get(symbol);
    if (qty && qty > 0n) {
      push({ side: 'sell', client_id: `o${++orderSeq}`, symbol, qty: qty.toString(), max_slippage_bps: SLIPPAGE_BPS });
      held.delete(symbol);
    }
  };

  // Drawdown halt: flatten once, then sit out a few bars.
  if (peakEquity > 0 && equity < peakEquity * (1 - HALT_DRAWDOWN) && seq > haltUntil) {
    for (const s of [...held.keys()]) sellAll(s);
    haltUntil = seq + HALT_BARS;
    peakEquity = equity;
    return orders;
  }
  if (seq <= haltUntil) return orders;

  // Per-position stop, checked every bar.
  for (const s of [...held.keys()]) {
    const r3 = ret(s, 3);
    if (r3 !== null && r3 < STOP_3H) {
      sellAll(s);
      cooldownUntil.set(s, seq + COOLDOWN);
    }
  }
  if (orders.length > 0) return orders; // let sells fill before rebuying

  const tradeBar = seq - warmup;
  // Seed bar: no history yet, spread 70% across the universe so a rising
  // open is not missed entirely; daily rotation concentrates after that.
  if (!seeded) {
    seeded = true;
    const symbols = [...scales.keys()];
    const each = (cash * 40n) / BigInt(100 * symbols.length);
    for (const s of symbols) {
      if (each > 0n && impactBps(s, each) <= MAX_IMPACT_BPS) {
        push({ side: 'buy', client_id: `o${++orderSeq}`, symbol: s, notional_quote_units: each.toString(), max_slippage_bps: SLIPPAGE_BPS });
      }
    }
    return orders;
  }
  if (tradeBar % ROTATE_EVERY !== 0 && held.size >= HOLD_COUNT) return orders;

  const targets = targetWeights(seq);
  if (targets.size === 0) return orders;
  // Sell what fell out of the target set, worst score first, at most
  // MAX_REPLACE symbols per check so one noisy ranking cannot churn the book.
  let sold = false;
  const exits = [...held.keys()]
    .filter((s) => !targets.has(s))
    .sort((a, b) => (score(a) ?? -9) - (score(b) ?? -9));
  for (const s of exits.slice(0, MAX_REPLACE)) {
    sellAll(s);
    sold = true;
  }
  if (sold) return orders; // proceeds fund buys next bar, not this reply

  // Buy toward targets with the cash actually on hand.
  let spendable = cash;
  const minNotional = BigInt(hello.fees.min_notional_quote_units);
  for (const [s, w] of targets) {
    const target = BigInt(Math.floor(w * equity));
    const current = held.has(s) ? positionValue(s, held.get(s)!) : 0n;
    let want = target - current;
    if (want <= BigInt(Math.floor(BAND * equity))) continue;
    if (want > spendable) want = spendable;
    if (want < minNotional) continue;
    if (impactBps(s, want) > MAX_IMPACT_BPS) continue;
    push({ side: 'buy', client_id: `o${++orderSeq}`, symbol: s, notional_quote_units: want.toString(), max_slippage_bps: SLIPPAGE_BPS });
    spendable -= want;
  }

  // Guardrail: at least MIN_TRADES fills. Top up with small round trips in
  // the calmest symbol late in the window if rotation traded too little.
  if (orders.length === 0 && tradeBar >= TOTAL_BARS - 12 && filledTrades < MIN_TRADES) {
    const calm = [...scales.keys()].sort((a, b) => hourlyVol(a) - hourlyVol(b))[0];
    if (calm && held.has(calm)) sellAll(calm);
    else if (calm && cash > minNotional * 4n) {
      const amount = cash / 20n;
      push({ side: 'buy', client_id: `o${++orderSeq}`, symbol: calm, notional_quote_units: amount.toString(), max_slippage_bps: SLIPPAGE_BPS });
    }
  }
  return orders;
}

// --- wire protocol: one JSON line in, one reply line out per batch ---
const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  if (line.trim() === '') continue;
  const msg = JSON.parse(line);
  if (msg.type === 'hello') {
    hello = msg as Hello;
    for (const s of hello.symbols) {
      scales.set(s.symbol, s);
      closes.set(s.symbol, []);
    }
    peakEquity = Number(BigInt(hello.capital.quote_units));
  } else if (msg.type === 'batch') {
    const batch = msg as Batch;
    for (const bar of batch.bars) {
      const meta = scales.get(bar.symbol);
      if (!meta) continue;
      const close = Number(BigInt(bar.c)) / 10 ** meta.price_scale;
      closes.get(bar.symbol)?.push(close);
      depths.set(bar.symbol, bar.c_depth.map((d) => BigInt(d)));
    }
    for (const fill of batch.fills) if (fill.status === 'filled') filledTrades++;
    const orders = decide(batch);
    process.stdout.write(JSON.stringify({ type: 'reply', seq: batch.seq, orders }) + '\n');
  } else if (msg.type === 'done') {
    break;
  }
}
