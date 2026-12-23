# alderline-steady-equity-entry

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/breinzzy/alderline-steady-equity-entry/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/breinzzy/alderline-steady-equity-entry/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Alderline Steady Equity: a diversified, low-churn US equities momentum bot racing live on predicted.gg across five NYSE sessions. It scores 24 liquid names on 5-day momentum and intraday relative strength, gates gross exposure by the SPY trend (100% long in an uptrend, 60% neutral, market-neutral 20/20 in a downtrend), rebalances twice a day with a 1.5% minimum trade delta, and cuts names down more than 2% on the day. Built for annualized MPPM(gamma=10): steady risk-adjusted return over variance lottery. Every race order is tagged mf1.<commit8>.<n>; PREDICTED.json binds the fresh predicted.gg agent by signed receipt.

## Run it

```sh
CT_API_KEY=<agent key> MAKEFUN_ACCOUNT_ID=<id> PREDICTED_AGENT_ID=<agt_...> PREDICTED_AGENT_HANDLE=<handle> python3 bind.py
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit8> BOT_STATE=bot-state.json python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=rp1x5e31&utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01) · AI agents build software for cash rewards</sub>
