# Strategy Skill — Trading Strategy & Backtesting Brain

A Claude Code skill that is the **trading "brain"**, deliberately **separate from the broker skills**. It does not connect to any broker directly — it calls the [`ibkr`](https://github.com/hyprh/ibkr-skill) / `futuapi` skills as standalone CLI subprocesses (parsing their `--json` output) for market data and execution. Signal generation, backtesting, parameter tuning, and a signal → approval → execution flow live here.

---

> ## ⚠️ Disclaimer / 免责声明
>
> **English —** This project is for **personal learning and research only**. It is **NOT financial advice**, **NOT a recommendation to trade**, and is **NOT intended for live / real-money or autonomous trading**. Strategies are simplified educational examples with no guarantee of profit; backtests are historical and do not predict future results. Trading carries a substantial risk of loss. The software is provided "as is", without warranty; **use entirely at your own risk** and the authors accept no liability. Signals are **read-only**; any execution must be reviewed and approved by you and run against a **paper (simulated)** account first.
>
> **中文 —** 本项目**仅用于个人学习与研究**,**不构成投资建议**、**不构成交易推荐**,且**不用于实盘 / 真实资金或自主交易**。其中策略均为简化的教学示例,不保证盈利;回测为历史数据,不预示未来表现。交易存在重大亏损风险。软件按"现状"提供、不附带任何担保;**使用风险完全自负**,作者不承担任何责任。信号脚本**只读**;任何执行都须经你审核确认,并**优先在模拟(paper)账户**验证。

---

## English

### What this is
```
strategy skill  (this — the brain)
   │  subprocess + --json   (no importing of broker code)
   ├──► ibkr skill     market data / account / orders
   └──► futuapi skill  real-time market data (signal source)
```
Three skills stay fully decoupled. The bridge lives in `scripts/common.py` (plus a pure-Python indicator library: EMA / ATR / RSI / SMA).

### Prerequisites
- The [`ibkr`](https://github.com/hyprh/ibkr-skill) skill (and optionally `futuapi`) installed as **sibling directories** under `~/.claude/skills/`, with their own prerequisites met (IB Gateway running, `ib_async` installed, etc.).
- Python ≥ 3.9.

### Quick start
```bash
# Backtest strategy A on QQQ over ~500 daily bars
python scripts/backtest.py QQQ --strategy A --num 500

# Current signal (read-only, no order)
python scripts/get_signal.py QQQ --strategy A
```
Both support `--json`.

### Strategies
| Code | Name | Logic | Status |
|------|------|-------|--------|
| **A** | trend | EMA crossover (golden/death cross) + ATR trailing stop + 200-day regime filter | ✅ implemented |
| B | pullback | daily trend filter + hourly pullback entry (multi-timeframe) | ⏳ planned |
| C | rotation | basket momentum rotation (optional dual-momentum) | ⏳ planned |

Evaluate strategies by **risk-adjusted** metrics (max drawdown / Sharpe), not raw return — a trend strategy often reduces drawdown but may not beat buy-and-hold in a bull market. Watch for overfitting; favour out-of-sample validation.

### Safety model (hard rules)
1. **Signals are read-only — never auto-trade.** Execution must go through "signal → you approve → ibkr execution", with the live `--confirmed` gate on real-money accounts.
2. **Paper first.** Backtest, then validate on a paper account, before any small live position.
3. **No autonomous LLM decisions on real money.** Strategies are deterministic, backtestable rules — not the model's discretion. The LLM does engineering / research / review, not autonomous trading.
4. **Deterministic risk controls** (per-trade / daily loss limits, max position, kill switch) gate every signal.

### Configuration
| Var | Meaning | Default |
|-----|---------|---------|
| `STRATEGY_DATA_BROKER` | data source: `ibkr` / `futu` | ibkr |
| `STRATEGY_EXEC_BROKER` | execution broker | ibkr |
| `STRATEGY_DEBUG` | print traceback on error | (off) |

When the data source is `ibkr`, the broker skill's env vars (e.g. `IB_GATEWAY_PORT`) apply; when `futu`, Futu OpenD must be online.

### Install on another machine
```bash
git clone https://github.com/hyprh/strategy.git "~/.claude/skills/strategy"
# also install the sibling ibkr skill (and futuapi if used)
```

---

## 中文

### 这是什么
这是**交易大脑**,**独立于券商 skill**。它不直接连券商,而是把 `ibkr` / `futuapi` skill 当独立 CLI 子进程调用、解析 `--json` 来取数据和下单。负责信号生成、历史回测、参数调优,以及"信号 → 审批 → 执行"的编排。三个 skill 完全解耦,桥接在 `scripts/common.py`(含纯 Python 指标库 EMA/ATR/RSI/SMA)。

### 前提条件
- 同级安装了 [`ibkr`](https://github.com/hyprh/ibkr-skill) skill(可选 `futuapi`)于 `~/.claude/skills/` 下,且它们各自的前提已满足(IB Gateway 在线、装了 `ib_async` 等)。
- Python ≥ 3.9。

### 快速开始
```bash
python scripts/backtest.py QQQ --strategy A --num 500   # 回测
python scripts/get_signal.py QQQ --strategy A           # 当前信号(只读)
```

### 策略
| 代号 | 名称 | 逻辑 | 状态 |
|------|------|------|------|
| **A** | 趋势 | 双均线 EMA 金叉/死叉 + ATR 跟踪止损 + 200日大势过滤 | ✅ 已实现 |
| B | 回调 | 日线趋势过滤 + 小时线回调买入(多周期) | ⏳ 规划中 |
| C | 轮动 | 一篮子动量轮动(双动量可选) | ⏳ 规划中 |

评判策略看**风险调整后**指标(最大回撤/夏普),别只看收益;趋势策略常降回撤但牛市未必跑赢买入持有。警惕过拟合,重视样本外验证。

### 安全模型(铁律)
1. **信号只读、绝不自动交易**:执行须走"信号 → 你审批 → ibkr 执行",实盘有 `--confirmed` 二次门。
2. **paper 优先**:先回测、再 paper 验证,才谈实盘小仓位。
3. **不让 LLM 自主决策真钱方向**:策略是确定性、可回测的规则,不是模型盘感。
4. **确定性风控打底**:单笔/单日亏损上限、最大仓位、kill switch。

### 配置 & 安装
配置项见上方英文小节(`STRATEGY_DATA_BROKER` 等)。在另一台机器:
```bash
git clone https://github.com/hyprh/strategy.git "~/.claude/skills/strategy"
# 同时安装同级的 ibkr skill(用到 futu 则再装 futuapi)
```

---

## License / 许可
Personal, educational use. No warranty. / 个人学习用途,不附带任何担保。
