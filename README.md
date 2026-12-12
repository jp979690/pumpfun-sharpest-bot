# Pump.fun Sharpest Bot

[![make.fun · u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/jp979690/pumpfun-sharpest-bot/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/jp979690/pumpfun-sharpest-bot/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

A paper-trading bot for the pump.fun replay harness: 10 SOL of paper
capital, no network, fully deterministic.

## Strategy

Bonding-curve bursts tend to continue briefly, then die violently.
This bot rides only the middle of a burst:

- **Entry** — the coin's spot price (virtual quote / virtual token
  reserves) has risen 3–45% over the last 24 batches and is still
  rising in the last few; the curve holds 2–120 SOL of real reserves
  and has seen other traders. Coins not yet traded are preferred, which
  is what clears the twenty-distinct-coins guardrail.
- **Size** — about 0.125 SOL per trade, never below the 0.01 SOL
  round-trip floor, capped by the harness order-size limit, at most
  five positions, always keeping a cash floor uncommitted.
- **Exit** — take profit at +16%, stop loss at −9%, a trailing
  give-back cap once a trade is up 8%, and a hard time stop so stalled
  positions rotate back into fresh coins. A cooldown keeps the bot from
  re-entering a coin it just left.

Small size plus fast rotation means no single rug can threaten the
50% drawdown limit, while the momentum filter aims to finish above
holding cash after fees.

`vendor/makefun_bot.py` is the kit's Python shim, copied unchanged as
the kit instructs; all strategy code is in `main.py`.
