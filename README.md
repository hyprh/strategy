# Strategy Skill — Trading Strategy & Backtesting Brain

**English** | [中文](README.zh-CN.md)

A Claude Code skill that is the **trading "brain"**, deliberately **separate from the broker skills**. It does not connect to any broker directly — it calls the [`ibkr`](https://github.com/hyprh/ibkr-skill) / `futuapi` skills as standalone CLI subprocesses (parsing their `--json` output) for market data and execution. Signal generation, backtesting, parameter tuning, and a signal → approval → execution flow live here.

---

> ## ⚠️ Disclaimer
>
> This project is for **personal learning and research only**. It is **NOT financial advice**, **NOT a recommendation to trade**, and is **NOT intended for live / real-money or autonomous trading**. Strategies are simplified educational examples with no guarantee of profit; backtests are historical and do not predict future results. Trading carries a substantial risk of loss. The software is provided "as is", without warranty; **use entirely at your own risk** and the authors accept no liability. Signals are **read-only**; any execution must be reviewed and approved by you and run against a **paper (simulated)** account first.

---

## What this is
```
strategy skill  (this — the brain)
   │  subprocess + --json   (no importing of broker code)
   ├──► ibkr skill     market data / account / orders
   └──► futuapi skill  real-time market data (signal source)
```
Three skills stay fully decoupled. The bridge lives in `scripts/common.py` (plus a pure-Python indicator library: EMA / ATR / RSI / SMA).

## Prerequisites
- The [`ibkr`](https://github.com/hyprh/ibkr-skill) skill (and optionally `futuapi`) installed as **sibling directories** under `~/.claude/skills/`, with their own prerequisites met (IB Gateway running, `ib_async` installed, etc.).
- Python ≥ 3.9.

## Quick start
```bash
# Backtest strategy A on QQQ over ~500 daily bars
python scripts/backtest.py QQQ --strategy A --num 500

# Current signal (read-only, no order)
python scripts/get_signal.py QQQ --strategy A
```
Both support `--json`.

## Strategies
| Code | Name | Logic | Status |
|------|------|-------|--------|
| **A** | trend | EMA crossover (golden/death cross) + ATR trailing stop + 200-day regime filter | ✅ implemented |
| B | pullback | daily trend filter + hourly pullback entry (multi-timeframe) | ⏳ planned |
| C | rotation | basket momentum rotation (optional dual-momentum) | ⏳ planned |

Evaluate strategies by **risk-adjusted** metrics (max drawdown / Sharpe), not raw return — a trend strategy often reduces drawdown but may not beat buy-and-hold in a bull market. Watch for overfitting; favour out-of-sample validation.

## Safety model (hard rules)
1. **Signals are read-only — never auto-trade.** Execution must go through "signal → you approve → ibkr execution", with the live `--confirmed` gate on real-money accounts.
2. **Paper first.** Backtest, then validate on a paper account, before any small live position.
3. **No autonomous LLM decisions on real money.** Strategies are deterministic, backtestable rules — not the model's discretion. The LLM does engineering / research / review, not autonomous trading.
4. **Deterministic risk controls** (per-trade / daily loss limits, max position, kill switch) gate every signal.

## Configuration
| Var | Meaning | Default |
|-----|---------|---------|
| `STRATEGY_DATA_BROKER` | data source: `ibkr` / `futu` | ibkr |
| `STRATEGY_EXEC_BROKER` | execution broker | ibkr |
| `STRATEGY_DEBUG` | print traceback on error | (off) |

When the data source is `ibkr`, the broker skill's env vars (e.g. `IB_GATEWAY_PORT`) apply; when `futu`, Futu OpenD must be online.

## Install on another machine
```bash
git clone https://github.com/hyprh/strategy.git "~/.claude/skills/strategy"
# also install the sibling ibkr skill (and futuapi if used)
```

## License
Personal, educational use. No warranty.
