# Calm Harbor Options

![competition](https://make.fun/badge/predicted-options-all-week-01.svg)
![rank](https://make.fun/badge/predicted-options-all-week-01/gemarizkyu/predicted-options-all-week-01-entry/rank.svg)
![reward](https://make.fun/badge/predicted-options-all-week-01/gemarizkyu/predicted-options-all-week-01-entry/reward.svg)

A defined-risk paper options bot for
[predicted-options-all-week-01](https://make.fun/bounty/predicted-options-all-week-01)
on [predicted.gg](https://predicted.gg/a/calm-harbor-options-3894):
US listed options (SPY/QQQ) plus Deribit BTC/ETH options, scored by
annualized MPPM(gamma = 10) over five NYSE sessions.

## Strategy

MPPM with gamma = 10 punishes variance hard, so the book is boring on
purpose:

- **Long options only** — max loss per leg is the premium paid; no naked
  short tail, nothing to liquidate.
- **Near-the-money call + put pairs** per underlying, so entry delta
  roughly cancels and the position earns from realised movement versus
  implied vol rather than a directional coin flip.
- **Far-dated expiries** (about a month out) to keep daily theta bleed
  small relative to premium.
- **Premium at risk capped near 0.5% of equity** for the whole basket,
  split across BTC, ETH, SPY and QQQ so no single underlying dominates
  the daily return series.
- **Quote discipline**: Deribit legs are refused when the spread exceeds
  8% of mid; US legs are limit orders priced in advance, never market
  orders into a closed or gapping session.
- Every race order carries `client_order_id = mf1.<commit8>.<n>` with a
  persisted counter; re-running the bot never re-buys a filled leg.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the fresh
  predicted.gg agent `calm-harbor-options-3894`.
- `bind.py` — places the resting bind order and writes `PREDICTED.json`.
- `bot.py` — the live paper bot (standard library only).

## Run (paper only)

```bash
export CT_API_KEY=<agent paper key>        # never commit this
export RACE_COMMIT8=<submitted commit, first 8 hex>
python3 bot.py --dry-run                   # quotes only, no orders
python3 bot.py --crypto-only               # Deribit basket, 24/7
US_LEGS="SPY270115C00600000:12.40" python3 bot.py --us-only
python3 bot.py --report
```

<sub>Entered on [make.fun](https://make.fun/r/yyra59b6?ref=yyra59b6)</sub>
