#!/usr/bin/env python3
"""
【数据挖掘可行性验证】横截面因子测试 —— 看管线能否检测"已知真实存在"的因子。

做法:在一个流动美股池里,每天按因子值横截面排序,买前 20%(top)、空后 20%(bottom),
构建美元中性多空组合,看下一日收益。测两个有文献支撑的因子:
  - 短期反转(rev1 / rev5):买前期跌最多、空涨最多(预期短期回归)。
  - 横截面动量(mom):买近 12-1 月最强、空最弱(Jegadeesh-Titman)。
报告:毛年化 / 夏普 / 胜率 / 日均换手 / 扣成本净年化。

判读:若反转在短周期为正、动量在长周期为正(符号符合理论)→ 管线能检测真因子 → 数据挖掘可行。
注意:用当前流动股池 → 有轻微幸存者偏差(可行性验证可接受,实盘要 point-in-time 股池)。
"""
import sys
import os as _os
import numpy as np
import pandas as pd
sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import _run_skill, FUTU_SCRIPTS, print_result, _fail

UNIVERSE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "ORCL", "AMD",
            "JPM", "BAC", "WFC", "GS", "MS", "V", "MA",
            "UNH", "JNJ", "LLY", "ABBV", "MRK", "PFE",
            "XOM", "CVX", "WMT", "COST", "HD", "MCD", "NKE", "SBUX",
            "KO", "PG", "PEP", "DIS", "NFLX", "CAT", "BA", "HON", "QCOM"]


def _pull(code, num):
    try:
        data = _run_skill(FUTU_SCRIPTS, "quote/get_kline.py", ["US." + code, "--ktype", "1d", "--num", num], timeout=90)
        rows = data.get("data") or []
        return pd.Series({str(r["time"])[:10]: float(r["close"]) for r in rows if r.get("close") is not None})
    except Exception:
        return None


def _ls_portfolio(signal, fwd, cost_bps, q=0.2):
    """signal/fwd: DataFrame(dates×stocks)。每日按 signal 排序,top q 做多 / bottom q 做空,等权美元中性。
    返回 (毛收益序列, 净收益序列, 日均单边换手)。"""
    rank = signal.rank(axis=1, pct=True)
    top = (rank >= 1 - q).astype(float)
    bot = (rank <= q).astype(float)
    w = top.div(top.sum(axis=1).replace(0, np.nan), axis=0) - bot.div(bot.sum(axis=1).replace(0, np.nan), axis=0)
    w = w.fillna(0.0)
    gross = (w * fwd).sum(axis=1)
    turnover = (w - w.shift(1)).abs().sum(axis=1)          # 单边换手(0~2)
    net = gross - turnover * (cost_bps / 10000.0)
    return gross.dropna(), net.reindex(gross.dropna().index), turnover.reindex(gross.dropna().index)


def _metrics(s):
    s = s.dropna()
    if len(s) < 20:
        return {}
    ann = float(s.mean() * 252 * 100)
    sharpe = float(s.mean() / (s.std() + 1e-12) * np.sqrt(252))
    hit = float((s > 0).mean() * 100)
    return {"ann": round(ann, 1), "sharpe": round(sharpe, 2), "hit": round(hit, 1)}


def factor_test(num=1100, cost_bps=5.0, output_json=False):
    try:
        series = {}
        missing = []
        for t in UNIVERSE:
            s = _pull(t, num)
            if s is not None and len(s) > 300:
                series[t] = s.sort_index()
            else:
                missing.append(t)
        if len(series) < 15:
            _fail(f"可用标的太少({len(series)})", output_json)
        closes = pd.DataFrame(series).dropna()
        rets = closes.pct_change()
        fwd = rets.shift(-1)

        factors = {
            "反转1日": -rets,                                   # 买跌最多/空涨最多
            "反转5日": -(closes / closes.shift(5) - 1),
            "动量12-1月": (closes.shift(21) / closes.shift(252) - 1),  # 近12月剔近1月
        }
        out = {}
        for name, sig in factors.items():
            g, npr, tno = _ls_portfolio(sig.reindex(fwd.index), fwd, cost_bps)
            mg = _metrics(g); mn = _metrics(npr)
            out[name] = {
                "gross_ann": mg.get("ann"), "gross_sharpe": mg.get("sharpe"), "hit": mg.get("hit"),
                "net_ann": mn.get("ann"), "net_sharpe": mn.get("sharpe"),
                "daily_turnover": round(float(tno.mean()), 2),
            }
        result = {
            "universe": len(series), "missing": missing,
            "period": f"{closes.index[0]} ~ {closes.index[-1]}", "days": len(closes),
            "cost_bps": cost_bps, "factors": out,
        }
        print_result(result, output_json, _print_text)
    except SystemExit:
        raise
    except Exception as e:
        if _os.getenv("STRATEGY_DEBUG"):
            import traceback; traceback.print_exc()
        _fail(str(e), output_json)


def _print_text(r):
    print("=" * 74)
    print(f"横截面因子测试(数据挖掘可行性验证)  股票池 {r['universe']} 只")
    print(f"  区间 {r['period']}  {r['days']} 天  成本 {r['cost_bps']}bps/单边换手")
    if r["missing"]:
        print(f"  (缺失: {','.join(r['missing'])})")
    print("=" * 74)
    print(f"  {'因子':<12}{'毛年化%':>9}{'毛夏普':>8}{'胜率%':>7}{'日换手':>8}{'净年化%':>9}{'净夏普':>8}")
    print("  " + "-" * 70)
    for name, m in r["factors"].items():
        print(f"  {name:<12}{str(m['gross_ann']):>9}{str(m['gross_sharpe']):>8}{str(m['hit']):>7}"
              f"{str(m['daily_turnover']):>8}{str(m['net_ann']):>9}{str(m['net_sharpe']):>8}")
    print("=" * 74)
    print("  判读:毛收益符号符合理论(反转/动量为正)=管线能检测真因子=数据挖掘可行;")
    print("       净收益是否仍为正=该因子扣成本后能不能真做(换手越高越被成本吃)。")


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="横截面因子测试(数据挖掘可行性)")
    p.add_argument("--num", type=int, default=1100)
    p.add_argument("--cost-bps", type=float, default=5.0)
    p.add_argument("--json", action="store_true", dest="output_json")
    args = p.parse_args()
    factor_test(args.num, args.cost_bps, output_json=args.output_json)
