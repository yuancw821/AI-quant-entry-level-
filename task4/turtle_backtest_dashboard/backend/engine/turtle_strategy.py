"""
海龟交易策略回测引擎
实现唐奇安通道、ATR、信号生成、仓位管理、金字塔加仓、止损离场
"""
import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import List, Dict, Optional
from enum import Enum


class Direction(Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class ExitReason(Enum):
    STOP_LOSS = "STOP_LOSS"
    EXIT_SIGNAL = "EXIT_SIGNAL"
    END_OF_DATA = "END_OF_DATA"


@dataclass
class Trade:
    trade_id: str
    symbol: str
    direction: str
    entry_date: str
    entry_price: float
    exit_date: str = ""
    exit_price: float = 0.0
    units: int = 0          # 加仓次数（1-4）
    max_units: int = 0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    exit_reason: str = ""
    entry_n: float = 0.0


@dataclass
class DailyState:
    date: str
    equity: float
    cash: float
    market_value: float
    position_units: int
    entry_price: float
    stop_loss: float
    n_value: float
    drawdown: float
    peak_equity: float


@dataclass
class BacktestParams:
    entry_period: int = 20
    entry_period_2: int = 55
    exit_period: int = 10
    exit_period_2: int = 20
    atr_period: int = 20
    risk_per_trade: float = 0.01
    max_units: int = 4
    add_step: float = 0.5
    stop_loss_n: float = 2.0
    initial_capital: float = 1_000_000
    slippage: float = 0.0
    commission: float = 0.0
    enable_system2: bool = False


def calc_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 20) -> pd.Series:
    """计算 ATR (Wilder 递归平滑法)"""
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]

    atr = pd.Series(index=close.index, dtype=float)
    atr.iloc[:period] = np.nan
    if len(close) >= period:
        atr.iloc[period - 1] = tr.iloc[1:period].mean()
        for i in range(period, len(close)):
            atr.iloc[i] = (atr.iloc[i - 1] * (period - 1) + tr.iloc[i]) / period
    return atr


def calc_donchian(high: pd.Series, low: pd.Series, period: int) -> tuple:
    """计算唐奇安通道 (排除当天)"""
    upper = high.shift(1).rolling(window=period, min_periods=period).max()
    lower = low.shift(1).rolling(window=period, min_periods=period).min()
    return upper, lower


class TurtleBacktest:
    def __init__(self, params: BacktestParams):
        self.params = params

    def run(self, df: pd.DataFrame, symbol: str) -> dict:
        """执行完整回测"""
        p = self.params

        # 使用前复权价格
        price_col = "adj_close" if "adj_close" in df.columns else "close"
        high_col = "adj_high" if "adj_high" in df.columns else "high"
        low_col = "adj_low" if "adj_low" in df.columns else "low"
        open_col = "adj_open" if "adj_open" in df.columns else "open"

        df = df.copy()
        df = df.sort_values("date").reset_index(drop=True)

        # 计算指标
        df["atr"] = calc_atr(df[high_col], df[low_col], df[price_col], p.atr_period)
        entry_upper, entry_lower = calc_donchian(df[high_col], df[low_col], p.entry_period)
        exit_upper, exit_lower = calc_donchian(df[high_col], df[low_col], p.exit_period)

        df["entry_upper"] = entry_upper
        df["entry_lower"] = entry_lower
        df["exit_upper"] = exit_upper
        df["exit_lower"] = exit_lower

        # 回测状态
        equity = p.initial_capital
        peak_equity = p.initial_capital
        cash = p.initial_capital
        total_shares = 0          # 实际持有的股数
        unit_count = 0            # 加仓次数 (0 - max_units)
        last_add_price = 0.0      # 最近一次加仓价格
        stop_loss = 0.0
        current_n = 0.0
        direction = Direction.LONG

        # 每单位的入场记录 (用于计算盈亏)
        unit_records: List[dict] = []  # [{price, shares}, ...]

        trades: List[Trade] = []
        daily_states: List[DailyState] = []
        trade_id_counter = 0
        risk_scale = 1.0  # 回撤降仓因子

        for i in range(len(df)):
            row = df.iloc[i]
            date = row["date"]
            close = row[price_col]
            high = row[high_col]
            low = row[low_col]
            n = row["atr"]

            # 跳过 ATR 未生成的日期
            if pd.isna(n) or n <= 0:
                mv = total_shares * close if total_shares > 0 else 0
                equity = cash + mv
                dd = (equity - peak_equity) / peak_equity if peak_equity > 0 else 0
                daily_states.append(DailyState(
                    date=date, equity=equity, cash=cash, market_value=mv,
                    position_units=unit_count, entry_price=last_add_price,
                    stop_loss=stop_loss, n_value=n if not pd.isna(n) else 0,
                    drawdown=dd, peak_equity=peak_equity
                ))
                continue

            current_n = n

            # 回撤降仓机制
            if peak_equity > 0:
                dd = (equity - peak_equity) / peak_equity
                if dd < -0.10:
                    risk_scale = 0.5
                elif dd >= 0:
                    risk_scale = 1.0

            # --- 空仓时判断入场 ---
            if total_shares == 0:
                # 多头入场: 收盘价突破 entry_upper
                if not pd.isna(entry_upper.iloc[i]) and close > entry_upper.iloc[i]:
                    risk_amount = equity * p.risk_per_trade * risk_scale
                    # 每单位风险 = stop_loss_n * N (止损距离)
                    unit_size = risk_amount / (n * p.stop_loss_n)
                    unit_size = max(100, int(unit_size // 100) * 100)  # A股按100股取整，最少100股

                    cost = unit_size * close * (1 + p.slippage + p.commission)
                    if cost <= cash:
                        total_shares = unit_size
                        unit_count = 1
                        last_add_price = close
                        stop_loss = close - p.stop_loss_n * n
                        direction = Direction.LONG
                        cash -= cost
                        unit_records = [{"price": close, "shares": unit_size}]
                        trade_id_counter += 1
                        trades.append(Trade(
                            trade_id=f"T{trade_id_counter:04d}", symbol=symbol,
                            direction="LONG", entry_date=date, entry_price=close,
                            units=1, max_units=1, entry_n=n
                        ))

            # --- 持仓时判断加仓/止损/离场 ---
            elif total_shares > 0 and direction == Direction.LONG:
                # 止损检查 (用最低价)
                if low <= stop_loss:
                    # 止损触发，全部平仓
                    sell_price = stop_loss
                    proceeds = total_shares * sell_price * (1 - p.slippage - p.commission)
                    cash += proceeds
                    # 计算总盈亏
                    total_cost = sum(r["price"] * r["shares"] for r in unit_records)
                    total_cost *= (1 + p.slippage + p.commission)
                    pnl = proceeds - total_cost

                    # 更新交易记录
                    for t in reversed(trades):
                        if t.symbol == symbol and t.exit_date == "":
                            t.exit_date = date
                            t.exit_price = sell_price
                            t.pnl = pnl
                            t.pnl_pct = pnl / p.initial_capital
                            t.exit_reason = ExitReason.STOP_LOSS.value
                            t.max_units = unit_count
                            break
                    total_shares = 0
                    unit_count = 0
                    last_add_price = 0.0
                    stop_loss = 0.0
                    unit_records = []

                else:
                    # 加仓检查: 价格顺向移动 add_step * N
                    if unit_count < p.max_units and close >= last_add_price + p.add_step * n:
                        risk_amount = equity * p.risk_per_trade * risk_scale
                        unit_size = risk_amount / (n * p.stop_loss_n)
                        unit_size = max(100, int(unit_size // 100) * 100)

                        cost = unit_size * close * (1 + p.slippage + p.commission)
                        if cost <= cash:
                            total_shares += unit_size
                            unit_count += 1
                            # 加仓后止损上移到最新入场价 - 2N
                            stop_loss = close - p.stop_loss_n * n
                            last_add_price = close
                            unit_records.append({"price": close, "shares": unit_size})

                    # 离场信号检查: 收盘价跌破 exit_lower
                    if total_shares > 0 and not pd.isna(exit_lower.iloc[i]):
                        if close < exit_lower.iloc[i]:
                            sell_price = close
                            proceeds = total_shares * sell_price * (1 - p.slippage - p.commission)
                            cash += proceeds
                            total_cost = sum(r["price"] * r["shares"] for r in unit_records)
                            total_cost *= (1 + p.slippage + p.commission)
                            pnl = proceeds - total_cost

                            for t in reversed(trades):
                                if t.symbol == symbol and t.exit_date == "":
                                    t.exit_date = date
                                    t.exit_price = sell_price
                                    t.pnl = pnl
                                    t.pnl_pct = pnl / p.initial_capital
                                    t.exit_reason = ExitReason.EXIT_SIGNAL.value
                                    t.max_units = unit_count
                                    break
                            total_shares = 0
                            unit_count = 0
                            last_add_price = 0.0
                            stop_loss = 0.0
                            unit_records = []

            # 计算当日净值
            mv = total_shares * close if total_shares > 0 else 0
            equity = cash + mv
            if equity > peak_equity:
                peak_equity = equity
            dd = (equity - peak_equity) / peak_equity if peak_equity > 0 else 0

            daily_states.append(DailyState(
                date=date, equity=equity, cash=cash, market_value=mv,
                position_units=unit_count, entry_price=last_add_price,
                stop_loss=stop_loss, n_value=current_n,
                drawdown=dd, peak_equity=peak_equity
            ))

        # 如果回测结束时还有持仓，以最后收盘价平仓
        if total_shares > 0:
            last_row = df.iloc[-1]
            sell_price = last_row[price_col]
            proceeds = total_shares * sell_price * (1 - p.slippage - p.commission)
            cash += proceeds
            total_cost = sum(r["price"] * r["shares"] for r in unit_records)
            total_cost *= (1 + p.slippage + p.commission)
            pnl = proceeds - total_cost
            for t in reversed(trades):
                if t.symbol == symbol and t.exit_date == "":
                    t.exit_date = last_row["date"]
                    t.exit_price = sell_price
                    t.pnl = pnl
                    t.pnl_pct = pnl / p.initial_capital
                    t.exit_reason = ExitReason.END_OF_DATA.value
                    t.max_units = unit_count
                    break

        return {
            "trades": trades,
            "daily_states": daily_states,
            "df": df,
        }
