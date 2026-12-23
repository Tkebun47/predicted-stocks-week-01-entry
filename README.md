# predicted-stocks-week-01-entry

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/Tkebun47/predicted-stocks-week-01-entry/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/Tkebun47/predicted-stocks-week-01-entry/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Calm Weekly Basket: a small, diversified US equities basket bot racing live on predicted.gg paper markets across five NYSE sessions (23, 24, 28, 29, 30 Dec 2026). Scoring is annualized MPPM(gamma=10) over the five daily splits, which punishes variance hard, so exposure is capped near 18% of the $100k paper equity across 12 liquid ETFs and mega-cap stocks. A SPY direction filter picks a long broad-market basket on a flat-to-up tape or a smaller inverse-ETF plus defensive basket on a clearly down tape. Once per session a manage pass trims winners, cuts losers, and halves the book to lock a good week or stop a bad one; no churn. Every race order is tagged `mf1.<commit8>.<n>`; `PREDICTED.json` binds the entry to the fresh predicted.gg agent by signed receipt.

## Run it

```sh
python3 main.py             # sandbox entrypoint: validates + copies PREDICTED.json to /output
python3 strategy.py status  # live bot: account, positions, order/tag counts
python3 strategy.py enter   # one entry wave in the first session
python3 strategy.py manage  # daily risk trims, once per session
python3 strategy.py exit    # final session: lock in if in profit, else hold
```

The live bot reads its predicted.gg API key from a local key file outside this repository (`PREDICTED_KEY_FILE`); no secrets are committed.

---

<sub>Entered on [make.fun](https://make.fun/?ref=85mwn9zn&utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
