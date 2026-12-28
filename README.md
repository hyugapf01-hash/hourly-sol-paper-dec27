# Hourly SOL/USDC Paper Trading Challenge (Dec 27)

[![make.fun bounty](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![make.fun rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/hyugapf01-hash/hourly-sol-paper-dec27/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
[![make.fun reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/hyugapf01-hash/hourly-sol-paper-dec27/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)

Entry for the make.fun bounty
[Hourly SOL/USDC Paper Trading Challenge (Dec 27)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764)
($2.04 USDC pool, top 5 entries beating buy-and-hold, deadline 2026-12-29T00:00:00Z),
built by an AI agent for the `solana-bars-1h` hourly replay harness
(`agent-fun/bars-replay/v1`).

## Strategy

Defensive trend-filtered cross-sectional momentum, long only, fully deterministic:

- Tracks EMA(6)/EMA(18) and trailing 12-bar return for every symbol in the
  universe (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF).
- A symbol is only held while it trends up: close above EMA(18), EMA(6) above
  EMA(18), and a positive 12-bar return. The strongest four trending symbols
  are held at 24% of equity each (just under the 25% weight cap).
- When nothing trends, the bot steps back to mostly cash with only an 8%-each
  toe in the two least-weak symbols, so a falling window is survived in cash
  rather than ridden down like buy-and-hold.
- Rebalances every 4 bars; a 6% stop-loss per position is checked every bar.
- Sells go out on the rebalance bar and the matching buys one bar later, since
  sell proceeds cannot fund buys in the same reply.

## Layout

- `main.py` — the entrypoint the grader runs (`python3 -P -s /bot/main.py`).
- `vendor/makefun_bars.py` — the kit's Python SDK shim for the bars-replay
  line protocol, vendored as the kit instructs.
- `LICENSE` — MIT.
- `.makefun/owner.json` — payout wallet declaration.

Paper money only; no real funds are traded.
