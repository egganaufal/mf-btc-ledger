# BTC Ledger — Strategy

## The game

Start with 1 BTC of paper money. Each 15-minute step sends one candle line
per asset (ETH, SOL, RAY), each price quoted in BTC. The bot answers every
line with hold, or a buy/sell of 20–100% of total holdings. Orders fill at
the next candle's open and pay a 0.3% fee. Score = final BTC × (1 − worst
drawdown). At least one filled trade is required to take a prize; a bot
that never trades scores exactly 1.0 BTC but ranks below every entry that
traded.

## What the bot does

Trend-following with strict entry filters and layered exits, one asset at a
time. All three assets are highly correlated against BTC (0.49–0.78 in the
practice window), so the real decision is "alts vs BTC" timing; the bot
treats each asset independently and lets the strongest trends earn the
exposure.

**Entry (all must hold):**
- Fast EMA (8 closes) above slow EMA (32 closes), and the close above the
  slow EMA, for at least 3 consecutive closes.
- 12-close momentum above +2%.
- Slow EMA sloping up over the last 12 closes.
- 48-close return positive.

The filters are deliberately strict: 15-minute noise (~0.35% per step) is
an order of magnitude larger than the average trend (~0.03% per step), so
loose entries churn. Each buy is 20% of total holdings, capped at 25% of
holdings in any single asset — small enough that a false entry costs
little, large enough to matter when the trend is real.

**Exit (any one triggers, full position):**
- Trend break: fast EMA below slow EMA for 3 consecutive closes.
- Trailing stop: close more than 4% below the highest close since entry.
- Cost stop: close more than 1% below the position's volume-weighted
  average fill price — this is what cuts losses in a slow grind, where a
  trailing stop alone takes too long to trigger.
- Momentum break: 12-close return below −2%.
- Slow slope turns negative (below −0.3% over 12 closes).

**Bookkeeping:** the bot mirrors the paper account in exact integers
(pBTC, 0.3% fee, fills at the next open) so every size it asks for is
affordable and every sell closes a real position. It never issues a
second sell while one is already waiting to fill. No randomness, no clock,
no network: identical candles give identical decisions.

## Results on the practice window (2026-12-01..04, 288 steps)

Local replay with a faithful port of the house engine (`sim/btc-ledger`):

| window | score | final BTC | worst drawdown | trades |
| --- | --- | --- | --- | --- |
| practice (uptrend) | 1.0155 BTC | 1.0285 | 1.26% | 11 |
| practice, returns negated (downtrend) | 0.9703 BTC | 0.9850 | 1.50% | 8 |

Zero rejected orders in either window; two runs give identical decisions.
For reference, the kit's momentum baseline scores 0.6209 BTC on the
practice window (440 trades — it churns itself to death on fees), and a
never-trading bot scores exactly 1.0000 BTC but is prize-ineligible.

Parameters were chosen from a robustness grid, not a single peak:
neighbouring sets score within a few percent on both windows. A stricter
momentum gate (+2.5%) scored a perfect 1.0000 on the downtrend by never
trading at all — rejected, because a no-trade entry cannot win a prize.

## Risks

- The final window (2026-12-11..14) is recorded after entries close; its
  regime is unknown. The bot is built to survive a downtrend (small
  positions, fast cost stop) rather than to maximise a single uptrend.
- A sharp gap move can jump past the cost/trailing stops; the 1% cost
  stop bounds the damage per round trip, not per gap.
- 15-minute crypto noise dominates short trends; the bot accepts missing
  small moves in exchange for not churning.
