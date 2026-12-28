"""Hourly SOL/USDC Paper Trading Challenge (Dec 27) entry.

Defensive trend-filtered cross-sectional momentum over the solana-bars-1h
universe (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF), long only.

Idea: buy-and-hold owns the whole basket through every drawdown. This bot
only owns assets that are actually trending up on hourly bars, concentrates
in the strongest four of them (the 25% per-symbol weight cap makes four
positions a full book), and steps back to mostly cash when nothing trends,
so a falling final window is survived in cash instead of ridden down.

Rules (all deterministic, no clock, no randomness):
  - Track every symbol's closes; maintain EMA(6) and EMA(18) per symbol.
  - A symbol is "trending" when close > EMA(18), EMA(6) > EMA(18) and its
    trailing 12-bar return is positive. Trending symbols are ranked by that
    12-bar return.
  - Rebalance every 4 bars once 18 bars of history exist: target the top 4
    trending symbols at 24% of equity each. If nothing trends, hold only a
    small 8%-each toe in the two least-weak symbols and keep the rest cash.
  - Stop-loss, checked every bar: a position worth less than 94% of its
    cost (fees included) is sold in full immediately.
  - Sells are sent on the rebalance bar and the matching buys one bar later,
    because a sell's proceeds never fund a buy in the same reply.
  - Trade-count guard: the guardrail needs at least 8 trades, so if fewer
    than 8 orders have been sent by scored bar 56 the rebalance interval
    tightens to every 2 bars for the rest of the run.

Orders fill at the next bar's open with modelled slippage and pool impact,
so max_slippage_bps is set to a moderate 300: wide enough not to be refused
on ordinary hourly moves, tight enough to skip a violent gap.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

FAST = 6
SLOW = 18
LOOKBACK = 12
REBALANCE_EVERY = 4
MAX_HOLDINGS = 4
TARGET_WEIGHT_BPS = 2400       # per trending holding, under the 2500 cap
DEFENSIVE_WEIGHT_BPS = 800     # per toe-in holding when nothing trends
DEFENSIVE_HOLDINGS = 2
STOP_LOSS_RATIO = 0.94
MAX_SLIPPAGE_BPS = 300


class SymbolState:
    __slots__ = ("closes", "ema_fast", "ema_slow")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None

    def update(self, close):
        self.closes.append(close)
        for attr, span in (("ema_fast", FAST), ("ema_slow", SLOW)):
            prev = getattr(self, attr)
            if prev is None:
                setattr(self, attr, float(close))
            else:
                k = 2.0 / (span + 1)
                setattr(self, attr, prev + k * (close - prev))

    def trailing_return(self, bars):
        if len(self.closes) <= bars or self.closes[-1 - bars] == 0:
            return None
        return self.closes[-1] / self.closes[-1 - bars] - 1.0

    def trending(self):
        ret = self.trailing_return(LOOKBACK)
        if ret is None or self.ema_fast is None or self.ema_slow is None:
            return None
        if self.closes[-1] > self.ema_slow and self.ema_fast > self.ema_slow and ret > 0:
            return ret
        return None


history = {}
pending_buys = None   # (symbols, weight_bps) chosen on a sell bar, bought next bar
last_rebalance_seq = None
orders_sent = 0


def sell_order(symbol, qty):
    return {"side": "sell", "symbol": symbol, "qty": qty,
            "max_slippage_bps": MAX_SLIPPAGE_BPS}


def buy_orders(state, symbols, weight_bps):
    """Buy each symbol up toward weight_bps of equity, respecting caps/cash."""
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    orders = []
    cash = state.cash
    for symbol in symbols:
        if state.close(symbol) is None:
            continue
        target = weight_bps * state.equity // 10000
        held = state.positions.get(symbol)
        held_value = state.value(symbol, held.qty) if held else 0
        want = target - held_value
        # Never top up a position that is already near target; avoids churn.
        if want <= target // 4:
            continue
        spend = min(want, state.weight_room(symbol), cash)
        if spend < min_notional:
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": spend,
                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
        cash -= spend
    return orders


def pick_targets(state):
    """Return (symbols, weight_bps): top trending, else a defensive toe-in."""
    scored = []
    for entry in state.hello["symbols"]:
        symbol = entry["symbol"]
        st = history.get(symbol)
        if st is None or state.close(symbol) is None:
            continue
        ret = st.trailing_return(LOOKBACK)
        if ret is None:
            continue
        scored.append((symbol, ret, st.trending()))
    trending = sorted((s for s in scored if s[2] is not None),
                      key=lambda s: (-s[1], s[0]))
    if trending:
        return [s[0] for s in trending[:MAX_HOLDINGS]], TARGET_WEIGHT_BPS
    ranked = sorted(scored, key=lambda s: (-s[1], s[0]))
    return [s[0] for s in ranked[:DEFENSIVE_HOLDINGS]], DEFENSIVE_WEIGHT_BPS


def on_batch(state, batch):
    global pending_buys, last_rebalance_seq, orders_sent

    for entry in state.hello["symbols"]:
        symbol = entry["symbol"]
        close = state.close(symbol)
        if close is not None:
            history.setdefault(symbol, SymbolState()).update(close)

    if state.warming_up:
        return []

    # Stop-loss first, every bar, regardless of the rebalance schedule.
    stops = []
    for symbol, pos in sorted(state.positions.items()):
        if pos.cost > 0 and state.value(symbol, pos.qty) < STOP_LOSS_RATIO * pos.cost:
            stops.append(sell_order(symbol, pos.qty))
    if stops:
        pending_buys = None
        orders_sent += len(stops)
        return stops

    # Buys queued by the previous bar's sells land now that proceeds are cash.
    if pending_buys is not None:
        symbols, weight_bps = pending_buys
        pending_buys = None
        orders = buy_orders(state, symbols, weight_bps)
        orders_sent += len(orders)
        return orders

    scored_seq = batch["seq"] - state.warmup_bars
    have_history = any(len(st.closes) > SLOW for st in history.values())
    if not have_history:
        return []
    interval = REBALANCE_EVERY
    if scored_seq >= 56 and orders_sent < 8:
        interval = 2
    if last_rebalance_seq is not None and batch["seq"] - last_rebalance_seq < interval:
        return []
    last_rebalance_seq = batch["seq"]

    targets, weight_bps = pick_targets(state)
    sells = [sell_order(symbol, pos.qty)
             for symbol, pos in sorted(state.positions.items())
             if symbol not in targets]
    if sells:
        pending_buys = (targets, weight_bps)
        orders_sent += len(sells)
        return sells
    orders = buy_orders(state, targets, weight_bps)
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)
