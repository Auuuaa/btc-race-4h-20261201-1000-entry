"""Anchor + shuttle: a BTC scalp bot for the make.fun 4h race.

Idea, in one paragraph: one-minute BTC bars carry almost no signal -- the
typical bar moves ~3 bps against a ~15 bps round-trip cost -- so the money
is in riding the slow drift, not in timing each wiggle. This bot therefore
keeps a large core long almost all the time (the "anchor"), exits only on a
genuine crash (a 250 bps pullback from the running peak), and runs a small
$100 "shuttle" beside it whose only job is to trade often enough to clear
the race's 20-trade bar. The shuttle follows the local trend instead of
fighting it: it buys dips when price sits above its 10-bar average and
sells rips (out of the core) when price sits below it, exiting each trip
after 18 bars, or on +20 / -25 bps, whichever comes first. In quiet
markets the hold shortens to 10 bars so the trade count stays up.

Everything is integer arithmetic on the raw protocol units, no clock, no
randomness, no network, no files: the same message stream always yields
the same replies.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- tunables (basis points unless noted) ---------------------------------
CORE_WEIGHT_PCT = 85          # share of cash the anchor buys at the start
SHUTTLE_USD = 100             # size of one shuttle trip, in USDC
SHUTTLE_NOTIONAL = SHUTTLE_USD * 1_000_000  # quote units (USDC has 6 decimals)
CRASH_TRAIL_BPS = 250         # anchor exits after this pullback from its peak
REENTER_BPS = 50              # re-enter once price recovers this far above exit
TRIG_BPS = 3                  # dip / rip distance from the 10-bar average
TAKE_PROFIT_BPS = 20          # shuttle exits on this much favourable move
STOP_LOSS_BPS = 25            # ... or on this much adverse move
HOLD_BARS = 18                # shuttle exits after this many bars at the latest
HOLD_QUIET_BARS = 10          # ... or this many when the market is quiet
QUIET_RANGE_BPS = 35          # 10-bar range below this counts as quiet
FALLBACK_BARS = 6             # force a shuttle entry this long after its last trade
MAX_SLIPPAGE_BPS = 300        # fills are capped this far from the latest close
SMA_FAST = 10                 # bars in the fast average (trend + triggers)
SMA_SLOW = 120                # bars in the slow average (crash re-entry)


class AnchorShuttle:
    """State for one run. All decisions are pure functions of the bars seen."""

    def __init__(self):
        self.closes = []          # raw close prices, one per bar seen
        self.peak = 0             # highest close seen while holding the anchor
        self.out = False          # True after a crash exit, until re-entry
        self.exit_px = 0          # close the crash exit was decided on
        self.sh_qty = 0           # shuttle quantity held, in base units (0 = flat)
        self.sh_dir = 0           # +1 long shuttle, -1 short (sold out of core)
        self.sh_entry = 0         # close the shuttle trip was decided on
        self.sh_age = 0           # bars since the shuttle trip started
        self.sh_hold = HOLD_BARS  # bars this trip is allowed to last
        self.sh_last = -10 ** 9   # bar index of the shuttle's last trade

    # -- small integer helpers -------------------------------------------
    def _sma(self, n):
        window = self.closes[-n:]
        return sum(window) // len(window)

    def _range_bps(self, n):
        window = self.closes[-n:]
        top = max(window)
        bottom = min(window)
        return (top - bottom) * 10_000 // self.closes[-1]

    def _value(self, state, qty, price):
        return state.value(SYMBOL, qty, price)

    # -- main decision ----------------------------------------------------
    def on_batch(self, state, batch):
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        idx = len(self.closes) - 1

        if state.warming_up:
            return []

        held = state.positions.get(SYMBOL)
        held_qty = held.qty if held is not None else 0

        # No position and not in crash mode: place the anchor.
        if held_qty == 0 and not self.out:
            self.peak = close
            return [self._buy(state, state.cash * CORE_WEIGHT_PCT // 100)]

        # Crash exit: a deep pullback from the running peak sells everything.
        if held_qty > 0 and not self.out:
            if close > self.peak:
                self.peak = close
            if (self.peak - close) * 10_000 // self.peak >= CRASH_TRAIL_BPS:
                self.out = True
                self.exit_px = close
                self.sh_qty = 0
                self.sh_dir = 0
                return self._sell_all(state)

        # Crash mode: re-enter on a recovery, or once price is back above
        # its slow average (a sign the drop was noise, not a new regime).
        if self.out:
            recovered = close > self.exit_px * (10_000 + REENTER_BPS) // 10_000
            above_slow = len(self.closes) >= SMA_SLOW and close > self._sma(SMA_SLOW)
            if recovered or above_slow:
                self.out = False
                self.peak = close
                return [self._buy(state, state.cash * CORE_WEIGHT_PCT // 100)]
            return []

        # -- shuttle ------------------------------------------------------
        # Close an open trip first.
        if self.sh_qty > 0:
            self.sh_age += 1
            if self.sh_dir > 0:
                gain = (close - self.sh_entry) * 10_000 // self.sh_entry
            else:
                gain = (self.sh_entry - close) * 10_000 // self.sh_entry
            if self.sh_age >= self.sh_hold or gain >= TAKE_PROFIT_BPS or gain <= -STOP_LOSS_BPS:
                self.sh_last = idx
                if self.sh_dir > 0:
                    # A sell below $100 at the latest close is refused unless
                    # it empties the position, so a trip that lost value is
                    # closed by selling $100-worth (a few dollars of core
                    # cover the shortfall); a winning trip sells in full.
                    need = (SHUTTLE_NOTIONAL * 10**7 + close - 1) // close
                    qty = min(max(need, self.sh_qty), held_qty)
                    self.sh_qty = 0
                    self.sh_dir = 0
                    return [self._sell(state, qty)] if qty > 0 else []
                # Closing a short trip means buying the coins back; the buy
                # itself must also be at least $100.
                amount = max(SHUTTLE_NOTIONAL, self.sh_qty * close // 10**7)
                amount = min(amount, state.cash)
                self.sh_qty = 0
                self.sh_dir = 0
                return [self._buy(state, amount)] if amount >= SHUTTLE_NOTIONAL else []
            return []

        # Open a trip, following the local trend: long on dips above the
        # fast average, short (sell out of the core) on rips below it. The
        # fallback keeps the trade count up when no trigger fires.
        fast = self._sma(SMA_FAST)
        overdue = (idx - self.sh_last) >= FALLBACK_BARS
        if close >= fast:
            dip = len(self.closes) >= SMA_FAST and close * 10_000 < fast * (10_000 - TRIG_BPS)
            if (dip or overdue) and state.cash >= SHUTTLE_NOTIONAL:
                self._open_shuttle(idx, close, +1, SHUTTLE_NOTIONAL * 10**7 // close)
                return [self._buy(state, SHUTTLE_NOTIONAL)]
        else:
            rip = len(self.closes) >= SMA_FAST and close * 10_000 > fast * (10_000 + TRIG_BPS)
            if rip or overdue:
                value = self._value(state, held_qty, close)
                if value > SHUTTLE_NOTIONAL:
                    # Ceiling division: the sold quantity must be worth at
                    # least $100 at this close, or the replay refuses it.
                    qty = (SHUTTLE_NOTIONAL * 10**7 + close - 1) // close
                    qty = min(qty, held_qty)
                    if qty > 0:
                        self._open_shuttle(idx, close, -1, qty)
                        return [self._sell(state, qty)]
        return []

    def _open_shuttle(self, idx, close, direction, qty):
        self.sh_entry = close
        self.sh_age = 0
        self.sh_last = idx
        self.sh_dir = direction
        self.sh_qty = qty
        # Quiet markets get a shorter hold, so trips turn over faster.
        self.sh_hold = HOLD_QUIET_BARS if self._range_bps(SMA_FAST) < QUIET_RANGE_BPS else HOLD_BARS

    @staticmethod
    def _buy(state, notional):
        return {
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": int(notional),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    @staticmethod
    def _sell(state, qty):
        return {
            "side": "sell",
            "symbol": SYMBOL,
            "qty": int(qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def _sell_all(self, state):
        """Sell the whole position; an empty order list when nothing is held."""
        held = state.positions.get(SYMBOL)
        qty = held.qty if held is not None else 0
        return [self._sell(state, qty)] if qty > 0 else []


def main():
    bot = AnchorShuttle()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
