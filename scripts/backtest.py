#!/usr/bin/env python3
"""
回测 —— 在历史 K 线上跑策略,输出绩效指标,并与"买入持有"对照。

用法:
    python backtest.py QQQ --strategy A --bar 1d --num 500
    python backtest.py BABA --strategy A --cost-bps 5 --json
    # 调参
    python backtest.py QQQ --strategy A --fast 10 --slow 30 --no-filter

说明:
- 数据经 STRATEGY_DATA_BROKER(默认 ibkr)的 get_kline 拉取(历史用延迟数据即可)。
- 仓位在收盘决定、次根生效(无未来函数);成本用 --cost-bps 近似(每次换仓双边)。
- 纯后台,只出指标,不弹图。
"""
import argparse
import sys
import os as _os
sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import get_bars, print_result, _fail
from strategies import get_strategy


def _max_drawdown(equity):
    peak, mdd = equity[0], 0.0
    for v in equity:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return mdd


def run_backtest(bars, positions, cost_bps=5.0):
    closes = [b["close"] for b in bars]
    n = len(closes)
    eq = [1.0]              # 策略净值曲线
    bh = [1.0]             # 买入持有净值
    trades = []            # 完成的交易 (entry_close, exit_close)
    entry = None
    in_mkt_days = 0
    for i in range(1, n):
        ret = closes[i] / closes[i - 1] - 1
        held = positions[i - 1]                 # 昨日收盘决定、今日持有
        # 换仓成本(今日仓位与昨日不同 => 双边各算一次)
        changed = positions[i] != positions[i - 1]
        cost = (cost_bps / 10000.0) if changed else 0.0
        eq.append(eq[-1] * (1 + held * ret - cost))
        bh.append(bh[-1] * (1 + ret))
        in_mkt_days += held
        # 记录交易
        if positions[i - 1] == 0 and positions[i] == 1:
            entry = closes[i]
        elif positions[i - 1] == 1 and positions[i] == 0 and entry is not None:
            trades.append((entry, closes[i])); entry = None
    if entry is not None:                       # 末尾仍持有,按最后收盘平
        trades.append((entry, closes[-1]))

    wins = sum(1 for e, x in trades if x > e)
    years = max(n / 252.0, 1e-9)
    strat_tot = eq[-1] - 1
    cagr = eq[-1] ** (1 / years) - 1
    # 日收益序列(策略)算夏普
    drets = [eq[i] / eq[i - 1] - 1 for i in range(1, len(eq))]
    import statistics
    sharpe = 0.0
    if len(drets) > 1 and statistics.pstdev(drets) > 0:
        sharpe = (statistics.fmean(drets) / statistics.pstdev(drets)) * (252 ** 0.5)
    mdd = _max_drawdown(eq)

    return {
        "bars": n,
        "period": f"{bars[0]['date']} ~ {bars[-1]['date']}",
        "strategy_return": round(strat_tot * 100, 2),
        "buyhold_return": round((bh[-1] - 1) * 100, 2),
        "cagr": round(cagr * 100, 2),
        "max_drawdown": round(mdd * 100, 2),
        "sharpe": round(sharpe, 2),
        "trades": len(trades),
        "win_rate": round(wins / len(trades) * 100, 1) if trades else None,
        "exposure": round(in_mkt_days / max(n - 1, 1) * 100, 1),
        "final_position": positions[-1],
    }


def backtest(symbol, strategy="A", bar="1d", num=500, cost_bps=5.0, params=None, output_json=False):
    try:
        bars = get_bars(symbol, bar=bar, num=num)
        if not bars or len(bars) < 60:
            _fail(f"{symbol} 历史数据不足({len(bars) if bars else 0} 根),无法回测", output_json)
        fn, defaults, desc = get_strategy(strategy)
        p = dict(defaults); p.update(params or {})
        positions = fn(bars, **p)
        m = run_backtest(bars, positions, cost_bps)
        result = {"symbol": symbol, "strategy": strategy.upper(), "desc": desc,
                  "bar": bar, "params": p, "cost_bps": cost_bps, "metrics": m}
        print_result(result, output_json, _print_text)
    except SystemExit:
        raise
    except Exception as e:
        if _os.getenv("STRATEGY_DEBUG"):
            import traceback; traceback.print_exc()
        _fail(str(e), output_json)


def _print_text(r):
    m = r["metrics"]
    print("=" * 66)
    print(f"回测  {r['symbol']}  策略 {r['strategy']}  ({r['bar']})")
    print(f"  {r['desc']}")
    print(f"  区间: {m['period']}  共 {m['bars']} 根  参数: {r['params']}")
    print("=" * 66)
    print(f"  策略收益:   {m['strategy_return']}%      买入持有: {m['buyhold_return']}%")
    print(f"  年化(CAGR): {m['cagr']}%      夏普: {m['sharpe']}")
    print(f"  最大回撤:   {m['max_drawdown']}%      在场时间: {m['exposure']}%")
    print(f"  交易次数:   {m['trades']}      胜率: {m['win_rate']}%")
    print(f"  当前仓位:   {'持有' if m['final_position'] else '空仓'}")
    print("=" * 66)
    print("  注:含 --cost-bps 近似成本;过往表现不代表未来,留意样本外验证。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="策略回测")
    p.add_argument("symbol", help="标的(ibkr 用裸 symbol 如 QQQ;futu 数据源用 US.QQQ)")
    p.add_argument("--strategy", default="A", help="策略代号(A)")
    p.add_argument("--bar", default="1d", help="周期 1d/1h/...")
    p.add_argument("--num", type=int, default=500, help="K 线根数")
    p.add_argument("--cost-bps", type=float, default=5.0, help="每次换仓成本(基点)")
    # A 的可调参数
    p.add_argument("--fast", type=int, default=None)
    p.add_argument("--slow", type=int, default=None)
    p.add_argument("--atr-mult", type=float, default=None)
    p.add_argument("--no-filter", action="store_true", help="关闭 200 日大势过滤")
    p.add_argument("--json", action="store_true", dest="output_json")
    args = p.parse_args()
    params = {}
    if args.fast is not None: params["fast"] = args.fast
    if args.slow is not None: params["slow"] = args.slow
    if args.atr_mult is not None: params["atr_mult"] = args.atr_mult
    if args.no_filter: params["use_filter"] = False
    backtest(args.symbol, args.strategy, args.bar, args.num, args.cost_bps, params, args.output_json)
