#!/usr/bin/env python3
"""
当前信号 —— 用策略算"此刻该买/卖/持有/空仓",只读不下单(信号→审批流的第一步)。

(脚本名刻意不叫 signal.py:那会遮蔽 Python 标准库 signal 模块,导致 subprocess 出错。)

用法:
    python get_signal.py QQQ --strategy A
    python get_signal.py BABA --strategy A --json

输出: action(BUY/SELL/HOLD/FLAT) + 目标仓位 + 现价 + 关键指标 + 理由。**不下单。**
拿到信号后,由 strategy 编排层呈现给你审批,确认后才用 ibkr place_order 执行(实盘二次确认)。
"""
import argparse
import sys
import os as _os
sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import get_bars, ema, sma, atr, print_result, _fail
from strategies import get_strategy


def compute_signal(symbol, strategy="A", bar="1d", num=300, params=None, output_json=False):
    try:
        bars = get_bars(symbol, bar=bar, num=num)
        if not bars or len(bars) < 60:
            _fail(f"{symbol} 历史数据不足,无法生成信号", output_json)
        fn, defaults, desc = get_strategy(strategy)
        p = dict(defaults); p.update(params or {})
        positions = fn(bars, **p)

        prev = positions[-2] if len(positions) >= 2 else 0
        cur = positions[-1]
        if prev == 0 and cur == 1:
            action = "BUY"      # 新进场
        elif prev == 1 and cur == 0:
            action = "SELL"     # 出场
        elif cur == 1:
            action = "HOLD"     # 持有中
        else:
            action = "FLAT"     # 空仓观望

        closes = [b["close"] for b in bars]
        highs = [b["high"] for b in bars]
        lows = [b["low"] for b in bars]
        ef = ema(closes, p.get("fast", 20))[-1]
        es = ema(closes, p.get("slow", 50))[-1]
        f200 = sma(closes, p.get("filter_n", 200))[-1] if p.get("use_filter", True) else None
        a = atr(highs, lows, closes, p.get("atr_n", 14))[-1]

        result = {
            "symbol": symbol, "strategy": strategy.upper(), "bar": bar,
            "date": bars[-1]["date"], "close": closes[-1],
            "action": action, "target_position": cur,
            "indicators": {
                "ema_fast": round(ef, 4) if ef else None,
                "ema_slow": round(es, 4) if es else None,
                "sma_filter": round(f200, 4) if f200 else None,
                "atr": round(a, 4) if a else None,
            },
            "reason": _reason(action, ef, es, f200, closes[-1], p),
        }
        print_result(result, output_json, _print_text)
    except SystemExit:
        raise
    except Exception as e:
        if _os.getenv("STRATEGY_DEBUG"):
            import traceback; traceback.print_exc()
        _fail(str(e), output_json)


def _reason(action, ef, es, f200, close, p):
    bits = []
    if ef and es:
        bits.append(f"EMA{p.get('fast',20)} {'>' if ef > es else '<'} EMA{p.get('slow',50)}")
    if p.get("use_filter", True) and f200:
        bits.append(f"价{'站上' if close > f200 else '跌破'}{p.get('filter_n',200)}日线")
    head = {"BUY": "金叉/趋势确认 → 进场", "SELL": "死叉/跌破跟踪止损 → 出场",
            "HOLD": "趋势持续,继续持有", "FLAT": "无趋势/被过滤,空仓"}.get(action, "")
    return f"{head}（{'; '.join(bits)}）" if bits else head


def _print_text(r):
    ind = r["indicators"]
    emoji = {"BUY": "🟢 买入", "SELL": "🔴 卖出", "HOLD": "🔵 持有", "FLAT": "⚪ 空仓"}[r["action"]]
    flt = f"200日 {ind['sma_filter']}" if ind.get("sma_filter") else ""
    print("=" * 60)
    print(f"信号  {r['symbol']}  策略 {r['strategy']} ({r['bar']})  {r['date']}")
    print("=" * 60)
    print(f"  {emoji}   目标仓位: {r['target_position']}   现价: {r['close']}")
    print(f"  指标: EMA快 {ind['ema_fast']}  EMA慢 {ind['ema_slow']}  {flt}  ATR {ind['atr']}")
    print(f"  理由: {r['reason']}")
    print("=" * 60)
    print("  (只读信号,不下单;确认后用 ibkr place_order 执行)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="生成当前策略信号(只读)")
    p.add_argument("symbol", help="标的,如 QQQ / BABA")
    p.add_argument("--strategy", default="A", help="策略代号(A)")
    p.add_argument("--bar", default="1d", help="周期")
    p.add_argument("--num", type=int, default=300, help="K 线根数(需 >= 过滤均线周期)")
    p.add_argument("--fast", type=int, default=None)
    p.add_argument("--slow", type=int, default=None)
    p.add_argument("--no-filter", action="store_true")
    p.add_argument("--json", action="store_true", dest="output_json")
    args = p.parse_args()
    params = {}
    if args.fast is not None: params["fast"] = args.fast
    if args.slow is not None: params["slow"] = args.slow
    if args.no_filter: params["use_filter"] = False
    compute_signal(args.symbol, args.strategy, args.bar, args.num, params, args.output_json)
