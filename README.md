# Anchor + Shuttle — BTC scalp bot

[![make.fun](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/c/btc-race-4h-20261201-1000/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/Auuuaa/btc-race-4h-20261201-1000-entry/rank.svg)](https://make.fun/c/btc-race-4h-20261201-1000/leaderboard/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/Auuuaa/btc-race-4h-20261201-1000-entry/reward.svg)](https://make.fun/c/btc-race-4h-20261201-1000/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

Referral code: `j8zsssgk`

Entry for the [BTC scalp race on 1-minute bars](https://make.fun/c/btc-race-4h-20261201-1000/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000): a trading bot racing live for 4 hours on Coinbase Wrapped BTC (cbBTC) 1-minute bars, $1,000 of paper money, at least 20 trades of $100 or more.

## Strategy

One-minute BTC bars carry almost no signal — the typical bar moves ~3 bps against a ~15 bps round-trip cost — so the money is in riding the slow drift, not in timing each wiggle. This bot therefore:

- **Anchor:** buys 85% of cash on the first bar and holds it through the race, exiting only on a genuine crash — a 250 bps pullback from the running peak — and re-entering when price recovers 50 bps above the exit or climbs back above its 120-bar average.
- **Shuttle:** runs a small $100 trip beside the anchor whose only job is to trade often enough to clear the race's 20-trade bar. It follows the local trend instead of fighting it: it buys dips when price sits above its 10-bar average and sells rips (out of the core) when price sits below it, exiting each trip after 18 bars, or on +20 / −25 bps, whichever comes first. In quiet markets the hold shortens to 10 bars so the trade count stays up.

Everything is integer arithmetic on the raw protocol units — no clock, no randomness, no network, no files — so the same message stream always yields the same replies.

## Local dev grade

Dev window (1,440 one-minute bars, 24 h): **net PnL +$12.46, 182 trades, max drawdown 2.8%** (official `grade-local`, two executions, L1 regrade reproduced byte for byte; net PnL at 2x fees still +$3.97). On six non-overlapping 240-bar slices of the dev window (proxies for the 4 h race) the bot makes 31–39 trades per slice, comfortably above the 20-trade bar.

## Files

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — the kit's Python protocol shim, copied byte-for-byte
- `LICENSE` — MIT
- `.makefun/owner.json` — entry owner wallet
