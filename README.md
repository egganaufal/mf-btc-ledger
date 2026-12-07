# BTC Ledger Bot

[![make.fun bounty](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/egganaufal/mf-btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/egganaufal/mf-btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trend-following trading bot for make.fun's BTC Ledger bounty: it starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, scored on the BTC it keeps times (1 − worst drawdown). Strict multi-filter entries (EMA crossover + momentum + slow slope + long trend), layered exits (trend break, trailing stop, cost stop, momentum break), and exact-integer ledger bookkeeping so every order it asks for is affordable. See [STRATEGY.md](STRATEGY.md) for the full write-up and practice-window results.

## Run it

```sh
python3 main.py < candles.ndjson
```

The bot reads one JSON candle line per asset per step on stdin and answers each line with one JSON decision line on stdout (`{"action":"hold"}` or `{"action":"buy"/"sell","pct":N}`).

<sub>Entered on [make.fun](https://make.fun/?ref=bgcz4w0h&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
