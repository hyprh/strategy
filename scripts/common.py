#!/usr/bin/env python3
"""
strategy skill 共享层 —— 交易策略的"大脑",通过 CLI + --json 调用 broker skill。

设计原则：strategy skill **不 import** ibkr/futu 的代码,而是把它们当独立 CLI 子进程调用、
解析 --json 输出。这样三个 skill 完全解耦:
    strategy  ──(子进程 + JSON)──►  ibkr   (行情/账户/下单)
                                  └►  futu   (实时行情,信号源)

本模块提供:
- 券商桥接: get_bars / get_quote / get_account / place_order_via_ibkr
- 指标库(纯 Python,无 pandas 依赖): sma / ema / rsi / atr / crossover
- 输出辅助: json_dumps / print_result / _fail
"""
import os
import sys
import json
import subprocess

# ============================================================
# 路径解析(三个 skill 是 ~/.claude/skills 下的兄弟目录)
# ============================================================
_THIS = os.path.dirname(os.path.abspath(__file__))      # .../strategy/scripts
_SKILL_DIR = os.path.dirname(_THIS)                      # .../strategy
_SKILLS_ROOT = os.path.dirname(_SKILL_DIR)               # .../skills
IBKR_SCRIPTS = os.path.join(_SKILLS_ROOT, "ibkr", "scripts")
FUTU_SCRIPTS = os.path.join(_SKILLS_ROOT, "futuapi", "scripts")

# 数据源 / 执行券商(可用环境变量切换)
DATA_BROKER = os.getenv("STRATEGY_DATA_BROKER", "ibkr").lower()   # ibkr | futu
EXEC_BROKER = os.getenv("STRATEGY_EXEC_BROKER", "ibkr").lower()   # 目前仅 ibkr


def _ensure_utf8():
    if sys.platform == "win32":
        for s in ("stdout", "stderr"):
            try:
                getattr(sys, s).reconfigure(encoding="utf-8")
            except Exception:
                pass


_ensure_utf8()


# ============================================================
# 券商桥接(子进程调用 + 解析 JSON)
# ============================================================

def _run_skill(scripts_dir, relpath, args, timeout=90):
    """调用某个 broker skill 的脚本,返回解析后的 JSON dict。"""
    script = os.path.join(scripts_dir, *relpath.split("/"))
    if not os.path.exists(script):
        raise FileNotFoundError(f"找不到脚本: {script}")
    cmd = [sys.executable, script] + [str(a) for a in args]
    if "--json" not in cmd:
        cmd.append("--json")
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    # broker 脚本会把 JSON 打到 stdout(可能夹带 [WARN]/日志行),取最后一个能解析的 JSON 行
    out = (proc.stdout or "").strip().splitlines()
    for line in reversed(out):
        line = line.strip()
        if line.startswith("{") or line.startswith("["):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    raise RuntimeError(f"无法解析 {relpath} 的输出: {(proc.stdout or proc.stderr or '')[:300]}")


# Futu K 线周期映射(futu get_kline.py 的 --ktype 取短码,不是 K_DAY 这类枚举名)
_FUTU_KTYPE = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m",
               "1h": "60m", "60m": "60m", "1d": "1d", "1w": "1w", "1M": "1M"}


def _ibkr_duration(bar, num):
    """根据周期+根数估算 IBKR get_kline 需要的 durationStr(get_kline 默认时长太短,要显式给)。"""
    if bar == "1d":
        return f"{max(1, num // 252 + 1)} Y"
    if bar == "1w":
        return f"{max(1, num // 52 + 1)} Y"
    if bar == "1M":
        return f"{max(1, num // 12 + 1)} Y"
    per_day = {"1m": 390, "2m": 195, "3m": 130, "5m": 78, "15m": 26, "30m": 13, "1h": 7}.get(bar, 7)
    return f"{max(1, num // per_day + 2)} D"


def get_bars(symbol, bar="1d", num=300, broker=None, rth=False, end=None, duration=None):
    """取历史 K 线,返回 [{date,open,high,low,close,volume}, ...](按时间升序)。
    broker 不传则用 DATA_BROKER。ibkr 用裸 symbol(如 BABA);futu 需带前缀(如 US.BABA)。
    rth=True 仅常规交易时段(ORB 等日内策略需要,开盘=9:30)。
    end='YYYY-MM-DD' 指定历史窗口截止日;duration 覆盖自动时长(如 '1 Y')。"""
    broker = (broker or DATA_BROKER).lower()
    if broker == "ibkr":
        dur = duration or _ibkr_duration(bar, num)
        args = [symbol, "--bar", bar, "--duration", dur, "--num", num]
        if rth:
            args.append("--rth")
        if end:
            args += ["--end", end]
        data = _run_skill(IBKR_SCRIPTS, "quote/get_kline.py", args, timeout=180)
        return data.get("bars", [])
    if broker == "futu":
        ktype = _FUTU_KTYPE.get(bar, "K_DAY")
        data = _run_skill(FUTU_SCRIPTS, "quote/get_kline.py",
                          [symbol, "--ktype", ktype, "--num", num])
        # futu 字段名兼容
        rows = data.get("data") or data.get("bars") or []
        return [{"date": r.get("time") or r.get("time_key") or r.get("date"), "open": r.get("open"),
                 "high": r.get("high"), "low": r.get("low"), "close": r.get("close"),
                 "volume": r.get("volume")} for r in rows]
    raise ValueError(f"未知 broker: {broker}")


def get_quote(symbol, broker=None):
    """取最新快照(实时/延迟)。"""
    broker = (broker or DATA_BROKER).lower()
    if broker == "ibkr":
        data = _run_skill(IBKR_SCRIPTS, "quote/get_snapshot.py", [symbol])
        d = (data.get("data") or [{}])[0]
        return d
    if broker == "futu":
        data = _run_skill(FUTU_SCRIPTS, "quote/get_snapshot.py", [symbol])
        return (data.get("data") or [{}])[0]
    raise ValueError(f"未知 broker: {broker}")


# ============================================================
# 指标库(纯 Python;输入 close 价列表,输出等长列表,前期不足处为 None)
# ============================================================

def sma(values, n):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(values, n):
    out = [None] * len(values)
    k = 2.0 / (n + 1)
    prev = None
    for i, v in enumerate(values):
        if prev is None:
            # 用前 n 个的 sma 作为种子
            if i >= n - 1:
                seed = sum(values[i - n + 1:i + 1]) / n
                out[i] = seed
                prev = seed
        else:
            prev = v * k + prev * (1 - k)
            out[i] = prev
    return out


def rsi(values, n=14):
    out = [None] * len(values)
    if len(values) <= n:
        return out
    gains, losses = 0.0, 0.0
    for i in range(1, n + 1):
        d = values[i] - values[i - 1]
        gains += max(d, 0); losses += max(-d, 0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(values)):
        d = values[i] - values[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr(highs, lows, closes, n=14):
    out = [None] * len(closes)
    trs = [None] * len(closes)
    for i in range(len(closes)):
        if i == 0:
            trs[i] = highs[i] - lows[i]
        else:
            trs[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                         abs(lows[i] - closes[i - 1]))
    if len(closes) <= n:
        return out
    prev = sum(trs[1:n + 1]) / n
    out[n] = prev
    for i in range(n + 1, len(closes)):
        prev = (prev * (n - 1) + trs[i]) / n
        out[i] = prev
    return out


# ============================================================
# 输出辅助
# ============================================================

def _sanitize(o):
    import math
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, dict):
        return {k: _sanitize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_sanitize(v) for v in o]
    return o


def json_dumps(obj):
    return json.dumps(_sanitize(obj), ensure_ascii=False, allow_nan=False, default=str)


def _fail(msg, output_json=False, code=1):
    if output_json:
        print(json_dumps({"error": str(msg)}))
    else:
        print(f"错误: {msg}")
    sys.exit(code)


def print_result(obj, output_json, text_fn=None):
    if output_json:
        print(json_dumps(obj))
    elif text_fn:
        text_fn(obj)
    else:
        print(obj)
