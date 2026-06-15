#!/usr/bin/env python3
"""
autotrader 信号扫描器(确定性"注意力过滤器")。

每次 cron 唤醒先跑它:拉 Futu 实时快照 + 日线,算一组触发器,输出 JSON。
LLM 只对 fired(触发了)的标的做深度 thesis + 决策。没触发就什么都不做。

触发器(阈值见 config.json,杠杆票自动用 leveraged 档):
  - gap        : 隔夜跳空 |open-prevclose|/prevclose 超阈值
  - move       : 盘中 |last-open|/open 超阈值
  - rsi2_ext   : RSI(2) 极端(超卖/超买)→ 均值回归候选
  - breakout   : last 创 N 日新高 / 跌破 N 日新低
  - prevHL     : 突破/跌破前一日高/低
  - event      : 当日命中 known_events(财报/宏观)

⚠️ 这是确定性过滤器,不下单、不做方向判断 —— 只回答"这次有没有值得 LLM 看的事"。
"""
import sys
import os as _os
import json
import datetime as _dt

sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from common import get_quote, get_bars, rsi, atr, json_dumps, _fail

_HERE = _os.path.dirname(_os.path.abspath(__file__))


def _load_config():
    with open(_os.path.join(_HERE, "config.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def _session(now_et=None):
    """返回 (session, et_str)。session ∈ pre / rth / post / overnight / closed(周末)。
    美东时区自动处理夏令时。美股节假日未识别 —— loop 里遇到无量/无报价应自行跳过。"""
    try:
        from zoneinfo import ZoneInfo
        et = now_et or _dt.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return "unknown", None
    et_str = et.strftime("%Y-%m-%d %H:%M %Z")
    if et.weekday() >= 5:
        return "closed", et_str
    m = et.hour * 60 + et.minute
    if 4 * 60 <= m < 9 * 60 + 30:
        return "pre", et_str
    if 9 * 60 + 30 <= m < 16 * 60:
        return "rth", et_str
    if 16 * 60 <= m < 20 * 60:
        return "post", et_str
    return "overnight", et_str


def _pct(a, b):
    return None if not b else round((a - b) / b * 100, 2)


def _scan_symbol(sym, cfg, today):
    prefixed = "US." + sym
    lev = sym in cfg.get("leveraged", [])
    thr = dict(cfg["triggers"]["leveraged" if lev else "regular"])
    thr.update((cfg.get("symbol_overrides", {}) or {}).get(sym, {}))   # 按标的覆盖

    q = get_quote(prefixed, broker=cfg["signal_broker"])
    bars = get_bars(prefixed, bar="1d", num=80, broker=cfg["signal_broker"])
    closes = [b["close"] for b in bars if b.get("close") is not None]
    highs = [b["high"] for b in bars if b.get("high") is not None]
    lows = [b["low"] for b in bars if b.get("low") is not None]
    if len(closes) < 25:
        return {"symbol": sym, "error": "日线不足", "triggers": []}

    last = q.get("last_price") or closes[-1]
    open_ = q.get("open") or last
    prev_close = q.get("prev_close") or closes[-1]
    prev_high, prev_low = highs[-1], lows[-1]            # 最近完成日(=昨日)的高低

    # 用 last 作为"今日临时收盘"算实时 RSI(2)
    live_closes = closes + [last]
    r2 = rsi(live_closes, 2)[-1]
    r14 = rsi(live_closes, 14)[-1]
    a14 = atr(highs, lows, closes, 14)[-1]

    lb = int(thr.get("breakout_lookback", 20))
    win_high = max(highs[-lb:]) if len(highs) >= lb else max(highs)
    win_low = min(lows[-lb:]) if len(lows) >= lb else min(lows)

    gap = _pct(open_, prev_close)
    move = _pct(last, open_)
    day = _pct(last, prev_close)

    triggers = []
    if gap is not None and abs(gap) >= thr["gap_pct"]:
        triggers.append({"type": "gap", "detail": f"隔夜跳空 {gap:+.2f}%"})
    if move is not None and abs(move) >= thr["intraday_move_pct"]:
        triggers.append({"type": "move", "detail": f"盘中较开盘 {move:+.2f}%"})
    if r2 is not None and r2 <= thr["rsi2_oversold"]:
        triggers.append({"type": "rsi2_oversold", "detail": f"RSI2={r2:.0f} 超卖"})
    if r2 is not None and r2 >= thr["rsi2_overbought"]:
        triggers.append({"type": "rsi2_overbought", "detail": f"RSI2={r2:.0f} 超买"})
    if last > win_high:
        triggers.append({"type": "breakout_up", "detail": f"创 {lb} 日新高(>{win_high:.2f})"})
    if last < win_low:
        triggers.append({"type": "breakout_down", "detail": f"跌破 {lb} 日新低(<{win_low:.2f})"})
    if last > prev_high:
        triggers.append({"type": "prevH_break", "detail": f"突破前日高 {prev_high:.2f}"})
    if last < prev_low:
        triggers.append({"type": "prevL_break", "detail": f"跌破前日低 {prev_low:.2f}"})

    earnings = (cfg.get("known_events", {}) or {}).get("earnings", {}) or {}
    if isinstance(earnings.get(sym), list) and today in earnings[sym]:
        triggers.append({"type": "earnings", "detail": "今日财报"})

    return {
        "symbol": sym, "leveraged": lev,
        "last": round(last, 2), "open": round(open_, 2), "prev_close": round(prev_close, 2),
        "gap_pct": gap, "intraday_move_pct": move, "day_chg_pct": day,
        "rsi2": None if r2 is None else round(r2, 1),
        "rsi14": None if r14 is None else round(r14, 1),
        "atr14": None if a14 is None else round(a14, 2),
        f"hi{lb}": round(win_high, 2), f"lo{lb}": round(win_low, 2),
        "prev_high": round(prev_high, 2), "prev_low": round(prev_low, 2),
        "triggers": triggers,
    }


def scan(output_json=True):
    cfg = _load_config()
    today = _dt.datetime.now().strftime("%Y-%m-%d")
    session, et_str = _session()
    tradeable_sessions = (cfg.get("sessions", {}) or {}).get("tradeable", ["pre", "rth", "post"])
    symbols = {}
    fired = []
    for sym in cfg["watchlist"]:
        try:
            r = _scan_symbol(sym, cfg, today)
        except Exception as e:
            r = {"symbol": sym, "error": str(e), "triggers": []}
        symbols[sym] = r
        if r.get("triggers"):
            fired.append(sym)

    result = {
        "scan_time": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "et_time": et_str, "session": session,
        "tradeable": session in tradeable_sessions,
        "us_market_open": session == "rth",
        "mode": cfg.get("mode"), "watchlist": cfg["watchlist"],
        "fired": fired, "symbols": symbols,
    }
    if output_json:
        print(json_dumps(result))
    else:
        _print_text(result)


def _print_text(r):
    print("=" * 72)
    print(f"autotrader 扫描  {r['scan_time']}  (美东 {r.get('et_time')}  时段={r.get('session')}  可交易={r.get('tradeable')})")
    print(f"触发: {', '.join(r['fired']) or '无'}")
    print("=" * 72)
    for sym, d in r["symbols"].items():
        if d.get("error"):
            print(f"  {sym:<6} 错误: {d['error']}")
            continue
        tg = "; ".join(t["detail"] for t in d["triggers"]) or "—"
        print(f"  {sym:<6} {d['last']:>8}  日{d['day_chg_pct']:+.2f}%  RSI2 {d['rsi2']}  | {tg}")
    print("=" * 72)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="autotrader 信号扫描器")
    p.add_argument("--json", action="store_true", dest="output_json")
    args = p.parse_args()
    scan(output_json=args.output_json)
