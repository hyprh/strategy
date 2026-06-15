#!/usr/bin/env python3
"""
autotrader 决策日志 + 持仓状态台(实验的原始数据)。

每次 cron 唤醒,LLM 用它:
  - `journal.py status`  → 读 当前未平仓 / 今日新开笔数 / 今日已实现盈亏 / 持仓名义敞口
                           (风险闸门判断:是否还能开新仓、是否触发每日熔断)
  - `journal.py append --data '<json>'` → 记一条结构化记录。kind:
        decision : 评估了某触发,trade/skip + thesis(必记,无论是否下单)
        open     : 开仓(自动加入 open_positions,带 stop/target/time_stop)
        close    : 平仓(自动移出 open_positions,记已实现盈亏)
        note     : 杂项

状态全落在文件里(journal.jsonl + state.json),因为每次 cron 是无记忆新会话 ——
新的"我"靠 status 重建上下文。这是 LLM 不可回测的唯一替代:诚实的全量记录。
"""
import sys
import os as _os
import json
import argparse
import datetime as _dt

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_JOURNAL = _os.path.join(_HERE, "journal.jsonl")
_STATE = _os.path.join(_HERE, "state.json")


def _now():
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today():
    return _dt.datetime.now().strftime("%Y-%m-%d")


def _load_state():
    if not _os.path.exists(_STATE):
        return {"open_positions": {}}
    with open(_STATE, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_state(st):
    with open(_STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)


def _append_line(entry):
    with open(_JOURNAL, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _read_journal():
    if not _os.path.exists(_JOURNAL):
        return []
    out = []
    with open(_JOURNAL, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


def append(data):
    entry = dict(data)
    entry.setdefault("ts", _now())
    entry.setdefault("date", _today())
    kind = entry.get("kind")
    st = _load_state()

    if kind == "open":
        sym = entry["symbol"]
        st["open_positions"][sym] = {
            "ts": entry["ts"], "side": entry.get("side"), "instrument": entry.get("instrument", "stock"),
            "qty": entry.get("qty"), "entry": entry.get("entry"), "notional": entry.get("notional"),
            "stop": entry.get("stop"), "target": entry.get("target"), "time_stop": entry.get("time_stop"),
            "max_loss": entry.get("max_loss"), "thesis": entry.get("thesis"),
            "confidence": entry.get("confidence"), "trigger": entry.get("trigger"),
            "session": entry.get("session"),
        }
        _save_state(st)
    elif kind == "close":
        sym = entry["symbol"]
        pos = st["open_positions"].pop(sym, None)
        if pos and entry.get("realized_pnl") is None and pos.get("entry") and entry.get("exit"):
            sign = 1 if pos.get("side") == "BUY" else -1
            entry["realized_pnl"] = round((entry["exit"] - pos["entry"]) * (pos.get("qty") or 0) * sign, 2)
        entry["closed_position"] = pos
        _save_state(st)

    _append_line(entry)
    print(json.dumps({"ok": True, "logged": kind, "ts": entry["ts"]}, ensure_ascii=False))


def status():
    st = _load_state()
    today = _today()
    entries = _read_journal()
    opens = st.get("open_positions", {})
    today_new = [e for e in entries if e.get("date") == today and e.get("kind") == "open"]
    today_closed = [e for e in entries if e.get("date") == today and e.get("kind") == "close"]
    today_realized = round(sum(e.get("realized_pnl") or 0 for e in today_closed), 2)
    open_notional = round(sum((p.get("notional") or 0) for p in opens.values()), 2)

    out = {
        "now": _now(), "today": today,
        "open_positions": opens,
        "open_count": len(opens),
        "open_notional": open_notional,
        "today_new_trades": len(today_new),
        "today_realized_pnl": today_realized,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="autotrader 决策日志 / 持仓状态台")
    sub = p.add_subparsers(dest="cmd", required=True)
    pa = sub.add_parser("append", help="追加一条记录")
    pa.add_argument("--data", required=True, help="JSON 字符串")
    sub.add_parser("status", help="打印未平仓/今日笔数/今日盈亏/敞口")
    args = p.parse_args()

    if args.cmd == "append":
        try:
            data = json.loads(args.data)
        except json.JSONDecodeError as e:
            print(json.dumps({"ok": False, "error": f"data 不是合法 JSON: {e}"}, ensure_ascii=False))
            sys.exit(1)
        append(data)
    elif args.cmd == "status":
        status()
