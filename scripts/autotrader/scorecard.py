#!/usr/bin/env python3
"""
autotrader 记分台 —— 诚实评估 LLM 交易实验有没有 edge。

读 journal.jsonl 的 close 记录,算:
  - 总交易笔数 / 胜率 / 平均盈亏 / 净已实现盈亏
  - 按触发类型拆解(哪种信号有用、哪种纯噪声)
  - 按标的拆解
  - 置信度校准(说 60-70% 把握的,实际命中率多少)
  - 过度交易:日均开仓数
  - 基准:同期 SPY 买入持有收益%(只有"净盈亏 vs 买入持有"才算数)

⚠️ 因为 LLM 不可回测,这张记分台是判断"它到底行不行"的唯一依据。
   小样本下别下结论;准备好接受"没 edge 就停"。
"""
import sys
import os as _os
import json
import datetime as _dt

sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
from common import get_bars

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_JOURNAL = _os.path.join(_HERE, "journal.jsonl")


def _read(kind=None):
    if not _os.path.exists(_JOURNAL):
        return []
    out = []
    with open(_JOURNAL, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if kind is None or e.get("kind") == kind:
                out.append(e)
    return out


def _bucket(conf):
    if conf is None:
        return "未标注"
    if conf < 0.55:
        return "50-55%"
    if conf < 0.65:
        return "55-65%"
    if conf < 0.75:
        return "65-75%"
    return ">=75%"


def _spy_benchmark(start_date):
    try:
        bars = get_bars("US.SPY", bar="1d", num=400, broker="futu")
        bars = [b for b in bars if b.get("close") and b.get("date")]
        seg = [b for b in bars if str(b["date"])[:10] >= start_date]
        if len(seg) >= 2:
            return round((seg[-1]["close"] / seg[0]["close"] - 1) * 100, 2)
    except Exception:
        pass
    return None


def scorecard():
    closes = _read("close")
    opens = _read("open")
    decisions = _read("decision")

    if not closes:
        print(json.dumps({
            "msg": "尚无已平仓交易,无法评分。",
            "open_trades": len(opens), "decisions_logged": len(decisions),
        }, ensure_ascii=False, indent=2))
        return

    pnls = [e.get("realized_pnl") or 0 for e in closes]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    n = len(pnls)

    by_trigger, by_symbol, by_conf, by_session = {}, {}, {}, {}
    for e in closes:
        pos = e.get("closed_position") or {}
        trig = pos.get("trigger") or e.get("trigger") or "?"
        sym = e.get("symbol") or "?"
        cb = _bucket(pos.get("confidence"))
        sess = pos.get("session") or "?"
        for d, key in ((by_trigger, trig), (by_symbol, sym), (by_conf, cb), (by_session, sess)):
            d.setdefault(key, {"n": 0, "wins": 0, "pnl": 0.0})
            d[key]["n"] += 1
            d[key]["wins"] += 1 if (e.get("realized_pnl") or 0) > 0 else 0
            d[key]["pnl"] = round(d[key]["pnl"] + (e.get("realized_pnl") or 0), 2)

    dates = sorted(str(e.get("date")) for e in opens) or [str(_dt.date.today())]
    start = dates[0]
    days = max(1, len(set(dates)))
    spy = _spy_benchmark(start)

    out = {
        "period_start": start,
        "trades_closed": n,
        "win_rate_pct": round(len(wins) / n * 100, 1),
        "net_realized_pnl": round(sum(pnls), 2),
        "avg_win": round(sum(wins) / len(wins), 2) if wins else 0,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0,
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses and sum(losses) != 0 else None,
        "avg_new_trades_per_day": round(len(opens) / days, 2),
        "open_now": max(0, len(opens) - n),
        "spy_buyhold_pct_same_window": spy,
        "by_trigger": by_trigger,
        "by_symbol": by_symbol,
        "by_session": by_session,
        "calibration": by_conf,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    scorecard()
