#!/usr/bin/env python3
"""
【严格验证·长历史版】横截面动量 —— 用 Futu 历史K线(--start 翻页, 日K最近20年)拉真长历史,
专门补上 momentum_validate.py 缺的 2022 熊市样本(那版用 --num 只能到 ~1000根/2022-06,
动量需 12 个月形成期 → 第一个有效信号要到 2023 年中, 2022 根本测不到)。

做法同 momentum_validate:月频, 12-1/6-1/3-1 月回溯, 多空 + 纯多头超额, 扣成本, 分年。
默认从 2016-01-01 拉起 → 覆盖 2018 回调 / 2020 covid / 2022 熊市 / 2025。
⚠️ 仍是"今天还活着的股池" → 残留幸存者偏差(收益偏乐观)。
"""
import sys
import os as _os
import numpy as np
import pandas as pd
sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import _run_skill, FUTU_SCRIPTS, print_result, _fail

UNIVERSE = """AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO ORCL AMD ADBE CRM CSCO ACN INTC QCOM TXN INTU IBM AMAT MU
NFLX DIS CMCSA T VZ
JPM BAC WFC GS MS C V MA AXP BLK SPGI SCHW
UNH JNJ LLY ABBV MRK PFE TMO ABT DHR BMY AMGN CVS MDT
HD MCD NKE SBUX LOW TJX BKNG
KO PG PEP COST WMT PM MO MDLZ CL
XOM CVX COP SLB
CAT BA HON GE UPS RTX DE LMT NEE LIN""".split()


def _pull(code, start, end):
    """历史模式:--start/--end 触发 request_history_kline 自动翻页(日K最近20年)。
    必须传 --end,否则 Futu 把窗口默认成 ~1 年(只回 start 当年)。"""
    try:
        data = _run_skill(FUTU_SCRIPTS, "quote/get_kline.py",
                          ["US." + code, "--ktype", "1d", "--start", start, "--end", end, "--num", "1000"],
                          timeout=240)
        rows = data.get("data") or []
        return pd.Series({str(r["time"])[:10]: float(r["close"]) for r in rows if r.get("close") is not None})
    except Exception:
        return None


def _portfolios(monthly, mret, lookback, skip, cost_bps, q=0.2):
    sig = monthly.shift(skip) / monthly.shift(lookback) - 1
    fwd = mret.shift(-1)
    rank = sig.rank(axis=1, pct=True)
    top = (rank >= 1 - q).astype(float)
    bot = (rank <= q).astype(float)
    wl = top.div(top.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    ws = bot.div(bot.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    ew = (monthly.notna()).astype(float)
    ew = ew.div(ew.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    long_ret = (wl * fwd).sum(axis=1)
    short_ret = (ws * fwd).sum(axis=1)
    bench_ret = (ew * fwd).sum(axis=1)
    ls = long_ret - short_ret
    excess = long_ret - bench_ret
    turn = (wl - wl.shift(1)).abs().sum(axis=1)
    c = cost_bps / 10000.0
    out = pd.DataFrame({
        "long": long_ret, "short": short_ret, "bench": bench_ret,
        "ls_net": ls - (turn + (ws - ws.shift(1)).abs().sum(axis=1)) * c,
        "excess_net": excess - turn * c,
        "turn": turn,
    })
    # 只在动量信号有效后开始(需要 lookback 个月形成期)
    return out.iloc[lookback:].dropna()


def _ann(s):
    return round(float(s.mean() * 12 * 100), 1)


def _sharpe(s):
    return round(float(s.mean() / (s.std() + 1e-12) * np.sqrt(12)), 2)


def momentum_long(start="2016-01-01", end="2026-06-15", cost_bps=5.0, output_json=False):
    try:
        series = {}; missing = []; spans = {}
        for t in UNIVERSE:
            s = _pull(t, start, end)
            if s is not None and len(s) > 400:
                s = s.sort_index()
                series[t] = s
                spans[t] = (s.index[0], s.index[-1], len(s))
            else:
                missing.append(t)
        if len(series) < 30:
            _fail(f"可用标的太少({len(series)})", output_json)
        closes = pd.DataFrame(series)
        closes.index = pd.to_datetime(closes.index)
        closes = closes.dropna()
        monthly = closes.resample("ME").last()
        mret = monthly.pct_change()

        robustness = {}
        for lb, sk, label in [(3, 1, "3-1月"), (6, 1, "6-1月"), (12, 1, "12-1月")]:
            p = _portfolios(monthly, mret, lb, sk, cost_bps)
            robustness[label] = {"ls_net_ann": _ann(p["ls_net"]), "ls_net_sharpe": _sharpe(p["ls_net"]),
                                 "excess_net_ann": _ann(p["excess_net"]), "excess_sharpe": _sharpe(p["excess_net"])}

        P = _portfolios(monthly, mret, 12, 1, cost_bps)
        by_year = {}
        for yr, g in P.groupby(P.index.year):
            by_year[int(yr)] = {
                "纯多头top%": round(float((1 + g["long"]).prod() - 1) * 100, 1),
                "等权基准%": round(float((1 + g["bench"]).prod() - 1) * 100, 1),
                "多空净%": round(float((1 + g["ls_net"]).prod() - 1) * 100, 1),
                "超额净%": round(float((1 + g["excess_net"]).prod() - 1) * 100, 1),
                "月数": int(len(g)),
            }

        result = {
            "universe": len(series), "missing": missing,
            "closes_period": f"{closes.index[0].date()} ~ {closes.index[-1].date()}",
            "signal_period": f"{P.index[0].date()} ~ {P.index[-1].date()}", "signal_months": len(P),
            "cost_bps": cost_bps,
            "robustness": robustness,
            "main_12_1": {
                "ls_net_ann": _ann(P["ls_net"]), "ls_net_sharpe": _sharpe(P["ls_net"]),
                "excess_net_ann": _ann(P["excess_net"]), "excess_sharpe": _sharpe(P["excess_net"]),
                "avg_monthly_turnover": round(float(P["turn"].mean()), 2),
            },
            "by_year": by_year,
        }
        print_result(result, output_json, _print_text)
    except SystemExit:
        raise
    except Exception as e:
        if _os.getenv("STRATEGY_DEBUG"):
            import traceback; traceback.print_exc()
        _fail(str(e), output_json)


def _print_text(r):
    print("=" * 78)
    print(f"横截面动量 长历史验证  股池 {r['universe']} 只  月频  成本 {r['cost_bps']}bps")
    print(f"  价格区间 {r['closes_period']}   有效信号区间 {r['signal_period']}  {r['signal_months']} 个月")
    print("=" * 78)
    print("  回溯期稳健性(扣成本):")
    print(f"    {'回溯期':<8}{'多空净年化%':>12}{'多空净夏普':>11}{'纯多头超额%':>12}{'超额夏普':>10}")
    for k, m in r["robustness"].items():
        print(f"    {k:<8}{str(m['ls_net_ann']):>12}{str(m['ls_net_sharpe']):>11}{str(m['excess_net_ann']):>12}{str(m['excess_sharpe']):>10}")
    mm = r["main_12_1"]
    print(f"\n  主因子 12-1月: 多空净 {mm['ls_net_ann']}%/夏普{mm['ls_net_sharpe']}  "
          f"纯多头超额 {mm['excess_net_ann']}%/夏普{mm['excess_sharpe']}  月换手 {mm['avg_monthly_turnover']}")
    print("\n  分年(12-1月):")
    print(f"    {'年':>6}{'月数':>5}{'纯多头top%':>12}{'等权基准%':>11}{'多空净%':>10}{'超额净%':>10}")
    for yr, m in r["by_year"].items():
        print(f"    {yr:>6}{m['月数']:>5}{str(m['纯多头top%']):>12}{str(m['等权基准%']):>11}"
              f"{str(m['多空净%']):>10}{str(m['超额净%']):>10}")
    print("=" * 78)
    print("  判读:现在有真 2018/2020/2022 熊市样本。看 2022/2025 多空净是否为负=动量崩溃年。")
    print("  注:残留幸存者偏差→收益偏乐观;真实需 point-in-time 股池。")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="横截面动量长历史验证")
    p.add_argument("--start", type=str, default="2016-01-01")
    p.add_argument("--end", type=str, default="2026-06-15")
    p.add_argument("--cost-bps", type=float, default=5.0)
    p.add_argument("--json", action="store_true", dest="output_json")
    args = p.parse_args()
    momentum_long(args.start, args.end, args.cost_bps, output_json=args.output_json)
