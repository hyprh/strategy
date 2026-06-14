# Strategy Skill — 交易策略与回测大脑

[English](README.md) | **中文**

这是**交易大脑**,**独立于券商 skill**。它不直接连券商,而是把 [`ibkr`](https://github.com/hyprh/ibkr-skill) / `futuapi` skill 当独立 CLI 子进程调用、解析 `--json` 来取数据和下单。负责信号生成、历史回测、参数调优,以及"信号 → 审批 → 执行"的编排。

---

> ## ⚠️ 免责声明
>
> 本项目**仅用于个人学习与研究**,**不构成投资建议**、**不构成交易推荐**,且**不用于实盘 / 真实资金或自主交易**。其中策略均为简化的教学示例,不保证盈利;回测为历史数据,不预示未来表现。交易存在重大亏损风险。软件按"现状"提供、不附带任何担保;**使用风险完全自负**,作者不承担任何责任。信号脚本**只读**;任何执行都须经你审核确认,并**优先在模拟(paper)账户**验证。

---

## 这是什么
```
strategy skill  (本 skill — 大脑)
   │  子进程 + --json   (不 import 任何券商代码)
   ├──► ibkr skill     行情 / 账户 / 下单
   └──► futuapi skill  实时行情(信号源)
```
三个 skill 完全解耦。桥接逻辑在 `scripts/common.py`(含纯 Python 指标库 EMA/ATR/RSI/SMA)。

## 前提条件
- 同级安装了 [`ibkr`](https://github.com/hyprh/ibkr-skill) skill(可选 `futuapi`)于 `~/.claude/skills/` 下,且它们各自的前提已满足(IB Gateway 在线、装了 `ib_async` 等)。
- Python ≥ 3.9。

## 快速开始
```bash
python scripts/backtest.py QQQ --strategy A --num 500   # 回测
python scripts/get_signal.py QQQ --strategy A           # 当前信号(只读)
```
均支持 `--json`。

## 策略
| 代号 | 名称 | 逻辑 | 状态 |
|------|------|------|------|
| **A** | 趋势 | 双均线 EMA 金叉/死叉 + ATR 跟踪止损 + 200日大势过滤 | ✅ 已实现 |
| B | 回调 | 日线趋势过滤 + 小时线回调买入(多周期) | ⏳ 规划中 |
| C | 轮动 | 一篮子动量轮动(双动量可选) | ⏳ 规划中 |

评判策略看**风险调整后**指标(最大回撤/夏普),别只看收益;趋势策略常降回撤但牛市未必跑赢买入持有。警惕过拟合,重视样本外验证。

## 安全模型(铁律)
1. **信号只读、绝不自动交易**:执行须走"信号 → 你审批 → ibkr 执行",实盘有 `--confirmed` 二次门。
2. **paper 优先**:先回测、再 paper 验证,才谈实盘小仓位。
3. **不让 LLM 自主决策真钱方向**:策略是确定性、可回测的规则,不是模型盘感。LLM 负责工程/研究/复核,不做自主交易。
4. **确定性风控打底**:单笔/单日亏损上限、最大仓位、kill switch。

## 配置
| 变量 | 说明 | 默认 |
|------|------|------|
| `STRATEGY_DATA_BROKER` | 数据源 `ibkr` / `futu` | ibkr |
| `STRATEGY_EXEC_BROKER` | 执行券商 | ibkr |
| `STRATEGY_DEBUG` | 出错打印 traceback | (关) |

数据源为 `ibkr` 时需 ibkr skill 的环境变量(如 `IB_GATEWAY_PORT`);为 `futu` 时需 Futu OpenD 在线。

## 在另一台机器安装
```bash
git clone https://github.com/hyprh/strategy.git "~/.claude/skills/strategy"
# 同时安装同级的 ibkr skill(用到 futu 则再装 futuapi)
```

## 许可
个人学习用途,不附带任何担保。
