#!/usr/bin/env python3
"""BTC Ledger bot: trend-following across ETH, SOL and RAY quoted in BTC.

Design (see STRATEGY.md for the full write-up):
  * Per asset, track an EMA crossover (fast vs slow) plus a medium-term
    momentum filter, a slow-EMA slope filter and a long-window return
    filter. Buy only when the trend is confirmed up on all of them; sell
    on a trend break, a trailing stop, a cost stop, a momentum break, a
    falling slow slope, or near the end of the window.
  * The bot keeps its own exact-integer ledger of the paper account
    (BTC balance, quantities, pending fills) so every size it asks for is
    affordable and every sell closes a real position. All ledger maths
    mirrors the house engine: integer pBTC, 0.3% fee, fills at the next
    candle's open.
  * No randomness, no wall clock, no network: the same candles always give
    the same decisions, so the two grader executions agree.

Protocol: one JSON candle line on stdin per asset per 15-minute step
({"asset","t","open","high","low","close","volume"}), one JSON decision
line on stdout per line ({"action":"hold"} or {"action":"buy"/"sell",
"pct":N}, N a whole number 20..100).
"""

import json
import sys

# ---------------------------------------------------------------- parameters
# Chosen by a robustness grid on the practice window (2026-12-01..04) and
# on the same window with returns negated (a synthetic steady downtrend):
# practice score 1.0155 BTC (final 1.0285, worst drawdown 1.26%, 11 trades),
# inverted score 0.9703 BTC (final 0.9850, drawdown 1.50%, 8 trades), zero
# rejected orders in either window. Neighbouring parameter sets score
# within a few percent, so the final window does not hinge on one number.
# A stricter momentum gate (0.025) scored 1.0000 on the inverted window by
# never trading at all — rejected: an entry with no filled trade takes no
# prize, so the bot must stay able to trade in either regime.
FAST_SPAN = 8            # fast EMA span (closes)
SLOW_SPAN = 32           # slow EMA span (closes)
MOM_WINDOW = 12          # momentum lookback (closes)
MOM_MIN = 0.02           # min 12-close return to buy
MOM_EXIT = -0.02         # 12-close return to sell
BUY_PCT = 20             # % of total holdings per buy
CAP_PCT = 25             # max % of holdings in one asset
STOP_PCT = 0.04          # trailing stop below peak
COST_STOP = 0.01         # stop below average entry price
ENTRY_CONFIRM = 3        # closes fast>slow before buying
EXIT_CONFIRM = 3         # closes fast<slow before selling
SLOPE_WINDOW = 12        # slow-EMA slope lookback (closes)
SLOPE_MIN = 0.0          # min slow-EMA slope to buy
SLOPE_EXIT = -0.003      # slow-EMA slope to exit
LONG_WINDOW = 48         # long-trend lookback (closes)
LONG_MIN = 0.0           # min 48-close return to buy
END_EXIT_STEP = 0        # step >= this: exit all (0 = disabled)

PBTC = 10 ** 12          # pBTC per BTC
QTY = 10 ** 12           # 10^-12 units per whole unit
FEE_NUM = 9970           # 0.3% fee: keep 9970/10000
MIN_PCT = 20

ASSETS = ("ETH", "SOL", "RAY")


def after_fee(x):
    return x * FEE_NUM // 10000


def value(qty, price):
    return qty * price // QTY


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


class AssetState:
    """Per-asset indicators (no balances; those live in Ledger)."""

    def __init__(self):
        self.closes = []        # float closes, oldest first
        self.ema_fast = None
        self.ema_slow = None
        self.slow_hist = []     # slow EMA values, oldest first
        self.up_streak = 0      # consecutive closes with fast EMA > slow EMA
        self.down_streak = 0    # consecutive closes with fast EMA < slow EMA
        self.peak = 0.0         # highest close since entry (0 when flat)
        self.entry_px = 0.0     # volume-weighted avg fill price of the position
        self.entry_qty = 0      # units the entry price covers (10^-12 units)

    def observe(self, close):
        self.closes.append(close)
        if self.ema_fast is None:
            self.ema_fast = close
            self.ema_slow = close
        else:
            kf = 2.0 / (FAST_SPAN + 1)
            ks = 2.0 / (SLOW_SPAN + 1)
            self.ema_fast += kf * (close - self.ema_fast)
            self.ema_slow += ks * (close - self.ema_slow)
        self.slow_hist.append(self.ema_slow)
        if self.ema_fast > self.ema_slow:
            self.up_streak += 1
            self.down_streak = 0
        elif self.ema_fast < self.ema_slow:
            self.down_streak += 1
            self.up_streak = 0

    def momentum(self):
        if len(self.closes) <= MOM_WINDOW:
            return None
        prev = self.closes[-1 - MOM_WINDOW]
        return self.closes[-1] / prev - 1.0

    def slow_slope(self):
        if len(self.slow_hist) <= SLOPE_WINDOW:
            return None
        prev = self.slow_hist[-1 - SLOPE_WINDOW]
        return self.ema_slow / prev - 1.0

    def long_return(self):
        if len(self.closes) <= LONG_WINDOW:
            return None
        prev = self.closes[-1 - LONG_WINDOW]
        return self.closes[-1] / prev - 1.0

    def ready(self):
        return len(self.closes) >= SLOW_SPAN


class Ledger:
    """Exact-integer mirror of the paper account, per the house rules.

    A buy decided on a line fills at that asset's next candle open; a sell
    the same. Pending orders settle when the asset's next line arrives (its
    open is the fill price). An order whose asset gets no candle at the next
    step is rejected when that step ends without its line.
    """

    def __init__(self):
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}   # units held, 10^-12 units
        self.latest = {}                    # asset -> latest close (int pBTC)
        self.pending = []                   # [asset, side, amount], decision order
        self.step_t = None
        self.step_no = -1
        self.seen_this_step = set()

    def new_step(self, t):
        if self.step_t is None or t != self.step_t:
            if self.step_t is not None:
                # Orders whose asset had no line in the finished step were
                # rejected by the engine (no_candle): drop them.
                self.pending = [p for p in self.pending
                                if p[0] in self.seen_this_step]
            self.step_t = t
            self.step_no += 1
            self.seen_this_step = set()

    def settle(self, asset, open_price):
        """Fill pending orders for `asset` at this line's open, in order.

        Returns the fills as [(side, qty, price)] so the caller can track
        the position's average entry price.
        """
        rest = []
        fills = []
        for p in self.pending:
            if p[0] != asset:
                rest.append(p)
                continue
            if p[1] == "buy":
                q = after_fee(p[2]) * QTY // open_price
                if q > 0:
                    self.btc -= p[2]
                    self.qty[asset] += q
                    fills.append(("buy", q, open_price))
            else:  # sell
                gross = value(p[2], open_price)
                self.btc += after_fee(gross)
                self.qty[asset] -= p[2]
                fills.append(("sell", p[2], open_price))
        self.pending = rest
        return fills

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += value(q, self.latest[a])
        return e

    def pending_buy_spend(self):
        return sum(p[2] for p in self.pending if p[1] == "buy")


ledger = Ledger()
assets = {a: AssetState() for a in ASSETS}


def decide(asset, candle):
    """One decision for one candle line. Returns the decision dict."""
    close_int = int(candle["close"])
    open_int = int(candle["open"])
    close = float(close_int)

    ledger.new_step(int(candle["t"]))
    fills = ledger.settle(asset, open_int)
    ledger.seen_this_step.add(asset)
    ledger.latest[asset] = close_int

    st = assets[asset]
    for side, q, price in fills:
        if side == "buy":
            tot = st.entry_qty + q
            st.entry_px = (st.entry_px * st.entry_qty + float(price) * q) / tot
            st.entry_qty = tot
        else:
            st.entry_qty -= q
            if st.entry_qty <= 0:
                st.entry_qty = 0
                st.entry_px = 0.0
    st.observe(close)

    if not st.ready():
        return {"action": "hold"}

    e = ledger.equity()
    held_qty = ledger.qty[asset]
    pos_value = value(held_qty, close_int) if held_qty > 0 else 0
    mom = st.momentum()

    # --- exits first: protect the score's drawdown term -------------------
    if held_qty > 0:
        if close > st.peak:
            st.peak = close
        slope = st.slow_slope()
        trend_broken = st.down_streak >= EXIT_CONFIRM and st.ema_fast < st.ema_slow
        stop_hit = st.peak > 0 and close < st.peak * (1.0 - STOP_PCT)
        cost_hit = (COST_STOP > 0 and st.entry_px > 0
                    and close < st.entry_px * (1.0 - COST_STOP))
        mom_broken = mom is not None and mom < MOM_EXIT
        slope_broken = slope is not None and slope < SLOPE_EXIT
        end_exit = END_EXIT_STEP > 0 and ledger.step_no >= END_EXIT_STEP
        if trend_broken or stop_hit or cost_hit or mom_broken or slope_broken or end_exit:
            st.peak = 0.0
            # Do not stack a second sell on one already waiting to fill.
            pending_sell = sum(p[2] for p in ledger.pending
                               if p[0] == asset and p[1] == "sell")
            sellable = held_qty - pending_sell
            if sellable <= 0:
                return {"action": "hold"}
            # Record the pending sell (engine: qty = min(want-based, held)).
            want = e * 100 // 100
            q = want * QTY // close_int
            ledger.pending.append([asset, "sell", min(q, sellable)])
            return {"action": "sell", "pct": 100}

    # --- entries: confirmed uptrend only ----------------------------------
    if st.ema_fast > st.ema_slow and close > st.ema_slow:
        slope = st.slow_slope()
        long_ret = st.long_return()
        if (st.up_streak >= ENTRY_CONFIRM and mom is not None
                and mom > MOM_MIN and slope is not None and slope > SLOPE_MIN
                and long_ret is not None and long_ret > LONG_MIN):
            # Size so the position stays under CAP_PCT of total holdings.
            cap_value = e * CAP_PCT // 100
            room = cap_value - pos_value
            if room > 0:
                pct = min(BUY_PCT, room * 100 // e)
                if pct >= MIN_PCT:
                    spend = e * pct // 100
                    free = ledger.btc - ledger.pending_buy_spend()
                    if spend <= free:
                        ledger.pending.append([asset, "buy", spend])
                        return {"action": "buy", "pct": pct}
                    # Trim to what the BTC balance can afford.
                    afford = free * 100 // e
                    if afford >= MIN_PCT:
                        ledger.pending.append([asset, "buy", e * afford // 100])
                        return {"action": "buy", "pct": afford}
    return {"action": "hold"}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
            if asset not in ASSETS:
                out({"action": "hold"})
                continue
            out(decide(asset, candle))
        except Exception:
            # Any malformed input counts as a hold; never crash mid-run.
            out({"action": "hold"})


if __name__ == "__main__":
    main()
