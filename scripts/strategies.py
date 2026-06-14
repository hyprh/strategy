#!/usr/bin/env python3
"""
策略定义 —— 每个策略是确定性规则:输入 K 线,输出每根的目标仓位(0=空仓/1=持有)。

仓位在第 i 根**收盘**决定,持有到第 i+1 根(回测/信号都按此对齐,避免未来函数)。
当前实现:
- A (trend) : 双均线趋势(EMA 金叉进/死叉出) + ATR 跟踪止损 + 可选 200 日大势过滤。最简、当基准。
计划中(占位):
- B (pullback): 日线趋势过滤 + 小时线回调买入(多周期,后续接入)
- C (rotation): 一篮子动量轮动(组合级,后续接入)
"""
from common import ema, sma, atr


def strategy_a(bars, fast=20, slow=50, atr_mult=3.0, atr_n=14, use_filter=True, filter_n=200):
    """A: 双均线趋势 + ATR 跟踪止损。返回每根的目标仓位列表(0/1)。"""
    closes = [b["close"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    ef, es = ema(closes, fast), ema(closes, slow)
    f = sma(closes, filter_n) if use_filter else [None] * len(closes)
    a = atr(highs, lows, closes, atr_n)

    positions = []
    pos, peak, stop = 0, None, None
    for i in range(len(closes)):
        cur = pos
        if pos == 0:
            ready = ef[i] is not None and es[i] is not None and a[i] is not None
            filt_ok = (not use_filter) or (f[i] is not None and closes[i] > f[i])
            if ready and filt_ok and ef[i] > es[i]:
                cur, peak, stop = 1, closes[i], closes[i] - atr_mult * a[i]
        else:
            peak = max(peak, closes[i])
            if a[i] is not None:
                stop = max(stop, peak - atr_mult * a[i])
            crossed_down = ef[i] is not None and es[i] is not None and ef[i] < es[i]
            if closes[i] < stop or crossed_down:
                cur, peak, stop = 0, None, None
        positions.append(cur)
        pos = cur
    return positions


# 策略注册表: name -> (函数, 默认参数, 说明)
STRATEGIES = {
    "A": (strategy_a,
          {"fast": 20, "slow": 50, "atr_mult": 3.0, "atr_n": 14, "use_filter": True, "filter_n": 200},
          "双均线趋势(EMA金叉/死叉) + ATR跟踪止损 + 200日大势过滤"),
}


def get_strategy(name):
    name = name.upper()
    if name not in STRATEGIES:
        raise ValueError(f"未知策略 {name},可用: {list(STRATEGIES)}")
    return STRATEGIES[name]
