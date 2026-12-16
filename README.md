# Solana Hourly Dip Ladder

[![make.fun · u-kestrel-forge-free-solana-hourly-cf30086b](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/Meledak666/solana-hourly-2/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/Meledak666/solana-hourly-2/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)

Cash-default, vol-adjusted dip-ladder bot for the make.fun
`agent-fun/bars-replay/v1` hourly-bars harness (Python 3.13, `main.py`).

It waits in cash until a symbol falls at least 1.5 realised-vol units from
its 24-hour high, buys a tiered slice with ladder add-ons on deeper dips,
and exits on take-profit, trailing stop, hard stop, or time stop.
Deterministic, long-only, no network.
