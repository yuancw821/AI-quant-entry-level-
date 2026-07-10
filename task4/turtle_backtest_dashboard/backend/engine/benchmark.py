"""
买入持有基准策略 + 绩效指标计算 + 自动总结生成
"""
import pandas as pd
import numpy as np
from typing import List, Dict
from dataclasses import asdict

from .turtle_strategy import Trade, DailyState, BacktestParams


def calc_buy_hold(df: pd.DataFrame, initial_capital: float, price_col: str = "adj_close") -> dict:
    """计算买入持有基准策略"""
    prices = df[price_col].values
    dates = df["date"].values
    if len(prices) == 0:
        return {}

    buy_price = prices[0]
    shares = int(initial_capital / buy_price // 100) * 100
    if shares == 0:
        shares = 100
    remaining_cash = initial_capital - shares * buy_price

    equity_curve = []
    drawdown_curve = []
    peak = initial_capital

    for i in range(len(prices)):
        mv = shares * prices[i]
        equity = remaining_cash + mv
        if equity > peak:
            peak = equity
        dd = (equity - peak) / peak
        equity_curve.append(equity)
        drawdown_curve.append(dd)

    equity_curve = np.array(equity_curve)
    total_return = (equity_curve[-1] - initial_capital) / initial_capital

    # 年化
    n_days = len(prices)
    annual_return = (1 + total_return) ** (252 / max(n_days, 1)) - 1 if total_return > -1 else -1

    # 日收益率
    daily_returns = np.diff(equity_curve) / equity_curve[:-1]
    if len(daily_returns) > 1 and daily_returns.std() > 0:
        sharpe = np.sqrt(252) * daily_returns.mean() / daily_returns.std()
    else:
        sharpe = 0.0

    max_dd = min(drawdown_curve) if drawdown_curve else 0.0

    # 年化波动率（收益率标准差）
    volatility = float(daily_returns.std() * np.sqrt(252)) if len(daily_returns) > 1 else 0.0

    # Calmar 比率 = 年化收益 / 最大回撤绝对值
    calmar = float(annual_return / abs(max_dd)) if max_dd < 0 else 0.0

    # Sortino 比率 = 年化超额收益 / 下行波动率（只计算负收益的标准差）
    downside = daily_returns[daily_returns < 0]
    if len(downside) > 1 and downside.std() > 0:
        sortino = float(np.sqrt(252) * daily_returns.mean() / downside.std())
    else:
        sortino = 0.0

    return {
        "total_return": float(total_return),
        "annual_return": float(annual_return),
        "max_drawdown": float(max_dd),
        "sharpe_ratio": float(sharpe),
        "volatility": volatility,
        "calmar_ratio": calmar,
        "sortino_ratio": sortino,
        "equity_curve": equity_curve.tolist(),
        "drawdown_curve": [float(d) for d in drawdown_curve],
        "buy_price": float(buy_price),
        "shares": int(shares),
    }


def calc_metrics(trades: List[Trade], daily_states: List[DailyState], initial_capital: float) -> dict:
    """计算海龟策略绩效指标"""
    if not daily_states:
        return {}

    equity_arr = np.array([ds.equity for ds in daily_states])
    dd_arr = np.array([ds.drawdown for ds in daily_states])

    total_return = (equity_arr[-1] - initial_capital) / initial_capital
    n_days = len(equity_arr)
    annual_return = (1 + total_return) ** (252 / max(n_days, 1)) - 1 if total_return > -1 else -1

    daily_returns = np.diff(equity_arr) / np.maximum(equity_arr[:-1], 1e-10)
    if len(daily_returns) > 1 and daily_returns.std() > 0:
        sharpe = np.sqrt(252) * daily_returns.mean() / daily_returns.std()
    else:
        sharpe = 0.0

    max_drawdown = float(dd_arr.min())

    # 年化波动率（收益率标准差 × √252）
    volatility = float(daily_returns.std() * np.sqrt(252)) if len(daily_returns) > 1 else 0.0

    # Calmar 比率 = 年化收益 / 最大回撤绝对值
    calmar = float(annual_return / abs(max_drawdown)) if max_drawdown < 0 else 0.0

    # Sortino 比率 = 年化超额收益 / 下行波动率（只计算负收益的标准差）
    downside = daily_returns[daily_returns < 0]
    if len(downside) > 1 and downside.std() > 0:
        sortino = float(np.sqrt(252) * daily_returns.mean() / downside.std())
    else:
        sortino = 0.0

    # 交易统计 - 只统计已平仓的交易
    closed_trades = [t for t in trades if t.exit_date != ""]
    trade_count = len(closed_trades)

    if trade_count > 0:
        wins = [t for t in closed_trades if t.pnl > 0]
        losses = [t for t in closed_trades if t.pnl <= 0]
        win_rate = len(wins) / trade_count

        avg_win = np.mean([t.pnl for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t.pnl for t in losses])) if losses else 1
        profit_factor = avg_win / avg_loss if avg_loss > 0 else 0

        max_win = max([t.pnl for t in closed_trades]) if closed_trades else 0
        max_loss = min([t.pnl for t in closed_trades]) if closed_trades else 0
    else:
        win_rate = 0
        profit_factor = 0
        max_win = 0
        max_loss = 0

    # 平均持仓天数
    holding_days = []
    for t in closed_trades:
        try:
            d1 = pd.to_datetime(t.entry_date)
            d2 = pd.to_datetime(t.exit_date)
            holding_days.append((d2 - d1).days)
        except Exception:
            pass
    avg_holding = np.mean(holding_days) if holding_days else 0

    # 最大回撤发生时间
    max_dd_idx = int(dd_arr.argmin())
    max_dd_date = daily_states[max_dd_idx].date if max_dd_idx < len(daily_states) else ""

    return {
        "total_return": float(total_return),
        "annual_return": float(annual_return),
        "max_drawdown": float(max_drawdown),
        "max_drawdown_date": max_dd_date,
        "sharpe_ratio": float(sharpe),
        "volatility": volatility,
        "calmar_ratio": calmar,
        "sortino_ratio": sortino,
        "win_rate": float(win_rate),
        "profit_factor": float(profit_factor),
        "trade_count": int(trade_count),
        "avg_holding_days": float(avg_holding),
        "max_win": float(max_win),
        "max_loss": float(max_loss),
    }


def generate_summary(symbol: str, name: str, start_date: str, end_date: str,
                     strategy_metrics: dict, benchmark: dict) -> str:
    """生成回测文字总结"""
    s_ret = strategy_metrics.get("total_return", 0)
    b_ret = benchmark.get("total_return", 0)
    excess = s_ret - b_ret
    win_rate = strategy_metrics.get("win_rate", 0)
    pf = strategy_metrics.get("profit_factor", 0)
    tc = strategy_metrics.get("trade_count", 0)
    s_dd = strategy_metrics.get("max_drawdown", 0)
    b_dd = benchmark.get("max_drawdown", 0)
    dd_date = strategy_metrics.get("max_drawdown_date", "")
    s_sharpe = strategy_metrics.get("sharpe_ratio", 0)
    b_sharpe = benchmark.get("sharpe_ratio", 0)
    s_vol = strategy_metrics.get("volatility", 0)
    s_calmar = strategy_metrics.get("calmar_ratio", 0)
    s_sortino = strategy_metrics.get("sortino_ratio", 0)

    if excess > 0:
        verdict = f"策略跑赢基准 {excess*100:.1f}%"
    else:
        verdict = f"策略落后基准 {abs(excess)*100:.1f}%"

    dd_period = f"，发生在 {dd_date}" if dd_date else ""

    summary = (
        f"【{name}({symbol}) {start_date} ~ {end_date}】"
        f"海龟策略累计收益 {s_ret*100:.1f}%，"
        f"同期买入持有基准收益 {b_ret*100:.1f}%，{verdict}。"
        f"策略共交易 {tc} 次，胜率 {win_rate*100:.0f}%，盈亏比 {pf:.1f}:1。"
        f"最大回撤 {s_dd*100:.1f}%（基准 {b_dd*100:.1f}%）{dd_period}，年化波动率 {s_vol*100:.1f}%。"
        f"夏普比率 {s_sharpe:.2f}（基准 {b_sharpe:.2f}），Sortino {s_sortino:.2f}，Calmar {s_calmar:.2f}。"
    )
    return summary


def generate_comparison_summary(results: List[dict]) -> str:
    """生成多标的横向对比总结"""
    if not results:
        return ""

    sorted_by_return = sorted(results, key=lambda x: x["strategy_metrics"]["total_return"], reverse=True)
    best = sorted_by_return[0]
    worst = sorted_by_return[-1]

    parts = [f"在相同参数下，海龟策略在{best['name']}上表现最佳"
             f"（累计收益 {best['strategy_metrics']['total_return']*100:.1f}%，"
             f"夏普 {best['strategy_metrics']['sharpe_ratio']:.2f}），"
             f"在{worst['name']}上表现最差"
             f"（累计收益 {worst['strategy_metrics']['total_return']*100:.1f}%）。"]

    beat = [r for r in results if r["excess_return"] > 0]
    lose = [r for r in results if r["excess_return"] <= 0]

    if beat:
        names = "、".join([r["name"] for r in beat])
        parts.append(f"策略在 {names} 上跑赢买入持有基准。")
    if lose:
        names = "、".join([r["name"] for r in lose])
        parts.append(f"在 {names} 上策略未能跑赢基准，趋势跟踪在这些标的上效果有限。")

    return "".join(parts)
