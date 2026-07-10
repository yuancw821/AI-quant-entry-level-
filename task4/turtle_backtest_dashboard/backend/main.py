"""
FastAPI 主应用 - 海龟交易法则回测看板 API
"""
import os
import sys
import io
import json
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Optional, List
from fastapi import FastAPI, Query, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

# 添加 backend 目录到 path
backend_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, backend_dir)

from data_loader import load_instruments, load_price_data, get_instrument_info
from engine.turtle_strategy import TurtleBacktest, BacktestParams, Direction
from engine.benchmark import calc_buy_hold, calc_metrics, generate_summary, generate_comparison_summary

app = FastAPI(title="海龟交易法则回测看板", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# 静态文件 (前端)
STATIC_DIR = os.path.join(os.path.dirname(backend_dir), "frontend", "static")
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class BacktestRequest(BaseModel):
    symbol: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    params: Optional[dict] = None


class CompareRequest(BaseModel):
    symbols: List[str]
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    params: Optional[dict] = None


def build_params(params_dict: dict) -> BacktestParams:
    """从请求字典构建参数对象"""
    p = BacktestParams()
    if params_dict:
        for key, val in params_dict.items():
            if hasattr(p, key):
                setattr(p, key, val)
    return p


def serialize_trade(t):
    return {
        "trade_id": t.trade_id,
        "symbol": t.symbol,
        "direction": t.direction,
        "entry_date": t.entry_date,
        "entry_price": round(t.entry_price, 2),
        "exit_date": t.exit_date,
        "exit_price": round(t.exit_price, 2) if t.exit_price else 0,
        "units": t.units,
        "max_units": t.max_units,
        "pnl": round(t.pnl, 2),
        "pnl_pct": round(t.pnl_pct * 100, 2),
        "exit_reason": t.exit_reason,
        "entry_n": round(t.entry_n, 4) if t.entry_n else 0,
    }


def run_single_backtest(symbol: str, start_date: str, end_date: str, params: BacktestParams) -> dict:
    """执行单标的回测"""
    df = load_price_data(symbol)
    info = get_instrument_info(symbol)

    # 过滤日期
    if start_date:
        df = df[df["date"] >= start_date]
    if end_date:
        df = df[df["date"] <= end_date]
    df = df.reset_index(drop=True)

    if len(df) < 60:
        raise ValueError(f"数据不足: {symbol} 在选定时段内仅有 {len(df)} 条数据")

    # 海龟策略回测
    bt = TurtleBacktest(params)
    result = bt.run(df, symbol)

    trades = result["trades"]
    daily_states = result["daily_states"]

    # 绩效指标
    metrics = calc_metrics(trades, daily_states, params.initial_capital)

    # 买入持有基准
    price_col = "adj_close" if "adj_close" in df.columns else "close"
    benchmark = calc_buy_hold(df, params.initial_capital, price_col)

    # 超额收益
    excess_return = metrics["total_return"] - benchmark["total_return"]

    # 超额收益曲线
    strategy_equity = [ds.equity for ds in daily_states]
    benchmark_equity = benchmark["equity_curve"]
    min_len = min(len(strategy_equity), len(benchmark_equity))
    excess_curve = [strategy_equity[i] - benchmark_equity[i] for i in range(min_len)]

    # 总结
    actual_start = df["date"].iloc[0]
    actual_end = df["date"].iloc[-1]
    summary = generate_summary(symbol, info.get("name", symbol), actual_start, actual_end, metrics, benchmark)

    # 准备图表数据
    equity_curve_data = [{"date": ds.date, "equity": round(ds.equity, 2)} for ds in daily_states]
    drawdown_curve_data = [{"date": ds.date, "drawdown": round(ds.drawdown * 100, 2)} for ds in daily_states]
    benchmark_equity_data = [{"date": df.iloc[i]["date"], "equity": round(benchmark["equity_curve"][i], 2)}
                             for i in range(len(benchmark["equity_curve"]))]
    benchmark_dd_data = [{"date": df.iloc[i]["date"], "drawdown": round(benchmark["drawdown_curve"][i] * 100, 2)}
                         for i in range(len(benchmark["drawdown_curve"]))]
    excess_curve_data = [{"date": df.iloc[i]["date"], "excess": round(excess_curve[i], 2)}
                         for i in range(len(excess_curve))]

    # 买卖点
    buy_points = []
    sell_points = []
    for t in trades:
        if t.entry_date:
            buy_points.append({"date": t.entry_date, "price": round(t.entry_price, 2), "trade_id": t.trade_id})
        if t.exit_date:
            sell_points.append({"date": t.exit_date, "price": round(t.exit_price, 2), "trade_id": t.trade_id,
                                "reason": t.exit_reason})

    # 唐奇安通道数据 (使用引擎处理后的 df，包含通道列)
    df_processed = result["df"]
    price_data = []
    for i in range(len(df_processed)):
        row = df_processed.iloc[i]
        eu = row.get("entry_upper")
        el = row.get("entry_lower")
        price_data.append({
            "date": row["date"],
            "close": round(float(row.get("adj_close", row.get("close", 0))), 2),
            "high": round(float(row.get("adj_high", row.get("high", 0))), 2),
            "low": round(float(row.get("adj_low", row.get("low", 0))), 2),
            "entry_upper": round(float(eu), 2) if not pd.isna(eu) else None,
            "entry_lower": round(float(el), 2) if not pd.isna(el) else None,
            "atr": round(float(row["atr"]), 2) if not pd.isna(row.get("atr")) else None,
        })

    # 仓位变化
    position_data = [{"date": ds.date, "units": ds.position_units} for ds in daily_states]

    return {
        "symbol": symbol,
        "name": info.get("name", symbol),
        "industry": info.get("industry", ""),
        "start_date": actual_start,
        "end_date": actual_end,
        "metrics": metrics,
        "benchmark": {
            "total_return": round(benchmark["total_return"] * 100, 2),
            "annual_return": round(benchmark["annual_return"] * 100, 2),
            "max_drawdown": round(benchmark["max_drawdown"] * 100, 2),
            "sharpe_ratio": round(benchmark["sharpe_ratio"], 2),
            "volatility": round(benchmark.get("volatility", 0), 4),
            "calmar_ratio": round(benchmark.get("calmar_ratio", 0), 2),
            "sortino_ratio": round(benchmark.get("sortino_ratio", 0), 2),
        },
        "excess_return": round(excess_return * 100, 2),
        "summary": summary,
        "equity_curve": equity_curve_data,
        "benchmark_equity_curve": benchmark_equity_data,
        "drawdown_curve": drawdown_curve_data,
        "benchmark_drawdown_curve": benchmark_dd_data,
        "excess_curve": excess_curve_data,
        "trades": [serialize_trade(t) for t in trades if t.exit_date != ""],
        "price_data": price_data,
        "buy_points": buy_points,
        "sell_points": sell_points,
        "position_data": position_data,
    }


@app.get("/api/instruments")
def get_instruments():
    instruments = load_instruments()
    return instruments


@app.post("/api/backtest")
def run_backtest(req: BacktestRequest):
    params = build_params(req.params)
    return run_single_backtest(req.symbol, req.start_date, req.end_date, params)


@app.post("/api/backtest/compare")
def run_compare(req: CompareRequest):
    params = build_params(req.params)
    results = []
    for symbol in req.symbols:
        try:
            r = run_single_backtest(symbol, req.start_date, req.end_date, params)
            results.append({
                "symbol": symbol,
                "name": r["name"],
                "strategy_metrics": r["metrics"],
                "benchmark_return": r["benchmark"]["total_return"],
                "excess_return": r["excess_return"],
                "normalized_equity": [{"date": d["date"], "equity": round(d["equity"] / params.initial_capital, 4)}
                                      for d in r["equity_curve"]],
            })
        except Exception as e:
            results.append({"symbol": symbol, "error": str(e)})

    # 构建对比矩阵
    matrix = {}
    for metric_name in ["total_return", "annual_return", "max_drawdown", "volatility", "sharpe_ratio", "sortino_ratio", "calmar_ratio", "win_rate", "profit_factor", "trade_count"]:
        matrix[metric_name] = []
        for r in results:
            if "error" not in r:
                val = r["strategy_metrics"].get(metric_name, 0)
                matrix[metric_name].append(round(val * 100, 2) if metric_name in ["total_return", "annual_return", "max_drawdown", "win_rate", "volatility"] else round(val, 2))
            else:
                matrix[metric_name].append(None)

    summary = generate_comparison_summary(results)
    return {"results": results, "comparison_matrix": matrix, "summary": summary}


@app.post("/api/data/update")
def update_data():
    return {"success": True, "message": "Data update is not configured in this demo. Data is pre-loaded."}


@app.get("/api/data/update_logs")
def get_update_logs():
    return []


# ===== CSV 上传 + 数据清洗 =====

def clean_csv_data(df: pd.DataFrame) -> tuple:
    """
    清洗上传的CSV数据，返回 (cleaned_df, cleaning_report)
    cleaning_report 包含缺失值检查、清洗操作等信息
    """
    report = {
        "original_rows": len(df),
        "original_cols": list(df.columns),
        "missing_values": {},
        "duplicates_removed": 0,
        "rows_after_cleaning": 0,
        "operations": [],
        "warnings": [],
    }

    df = df.copy()

    # 1. 标准化日期列
    date_col = None
    for candidate in ["date", "trade_date", "datetime", "time", "日期"]:
        if candidate in df.columns:
            date_col = candidate
            break
    if date_col is None:
        # 尝试第一列
        date_col = df.columns[0]
        report["warnings"].append(f"未找到标准日期列，使用第一列 '{date_col}' 作为日期")
    if date_col != "date":
        df = df.rename(columns={date_col: "date"})
        report["operations"].append(f"重命名列 '{date_col}' -> 'date'")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    bad_dates = df["date"].isna().sum()
    if bad_dates > 0:
        report["warnings"].append(f"发现 {bad_dates} 条无法解析的日期，已删除")
        df = df.dropna(subset=["date"])
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    # 2. 标准化价格列名（支持中英文）
    col_map = {
        "开盘": "open", "最高": "high", "最低": "low", "收盘": "close",
        "成交量": "volume", "成交额": "amount",
        "前复权开盘": "adj_open", "前复权最高": "adj_high",
        "前复权最低": "adj_low", "前复权收盘": "adj_close",
    }
    rename_dict = {k: v for k, v in col_map.items() if k in df.columns}
    if rename_dict:
        df = df.rename(columns=rename_dict)
        report["operations"].append(f"重命名中文列: {rename_dict}")

    # 3. 检查必需列
    required = ["high", "low", "close"]
    missing_cols = [c for c in required if c not in df.columns]
    if missing_cols:
        # 如果只有 close，用 close 填充 high/low
        if "close" in df.columns and "high" not in df.columns:
            df["high"] = df["close"]
            report["warnings"].append("缺少 high 列，已用 close 填充")
        if "close" in df.columns and "low" not in df.columns:
            df["low"] = df["close"]
            report["warnings"].append("缺少 low 列，已用 close 填充")
        if "close" not in df.columns:
            report["warnings"].append("缺少 close 列，无法回测")
            return df, report

    # 4. 缺失值检查
    for col in df.columns:
        if col == "date":
            continue
        null_count = df[col].isna().sum()
        if null_count > 0:
            report["missing_values"][col] = int(null_count)

    # 5. 缺失值处理
    # 数值列用前值填充
    numeric_cols = df.select_dtypes(include=[np.number]).columns
    for col in numeric_cols:
        null_count = df[col].isna().sum()
        if null_count > 0:
            df[col] = df[col].ffill().bfill()
            report["operations"].append(f"列 '{col}' 填充了 {null_count} 个缺失值（前向填充）")

    # 6. 去除完全为空的行
    before = len(df)
    df = df.dropna(subset=["close", "high", "low"], how="all")
    removed = before - len(df)
    if removed > 0:
        report["operations"].append(f"删除了 {removed} 条全空行")

    # 7. 去重（按日期）
    before = len(df)
    df = df.drop_duplicates(subset=["date"], keep="last")
    removed = before - len(df)
    if removed > 0:
        report["duplicates_removed"] = removed
        report["operations"].append(f"按日期去重，删除了 {removed} 条重复数据")

    # 8. 按日期排序
    df = df.sort_values("date").reset_index(drop=True)

    # 9. 异常值检查（价格为0或负数）
    for col in ["open", "high", "low", "close"]:
        if col in df.columns:
            bad = (df[col] <= 0).sum()
            if bad > 0:
                report["warnings"].append(f"列 '{col}' 有 {bad} 个非正值，已用前值填充")
                df.loc[df[col] <= 0, col] = np.nan
                df[col] = df[col].ffill().bfill()

    # 10. 如果没有复权列，用原始价格
    if "adj_close" not in df.columns and "close" in df.columns:
        df["adj_close"] = df["close"]
        df["adj_high"] = df.get("high", df["close"])
        df["adj_low"] = df.get("low", df["close"])
        df["adj_open"] = df.get("open", df["close"])
        report["operations"].append("无复权列，使用原始价格作为复权价格")

    report["rows_after_cleaning"] = len(df)
    report["date_range"] = f"{df['date'].iloc[0]} ~ {df['date'].iloc[-1]}" if len(df) > 0 else "N/A"
    report["final_cols"] = list(df.columns)

    return df, report


@app.post("/api/backtest/upload")
async def backtest_upload(
    file: UploadFile = File(...),
    params_json: str = Form(default="{}"),
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
):
    """上传CSV文件并执行回测"""
    try:
        content = await file.read()
        df = pd.read_csv(io.BytesIO(content))

        # 数据清洗
        df, cleaning_report = clean_csv_data(df)

        if len(df) < 60:
            return JSONResponse(status_code=400, content={
                "error": f"数据不足：清洗后仅 {len(df)} 条，至少需要 60 条",
                "cleaning_report": cleaning_report,
            })

        # 从文件名提取标的名称
        filename = file.filename or "uploaded.csv"
        name = os.path.splitext(filename)[0]
        # 如果是 "中际旭创_300308.SZ" 格式，取前半部分
        if "_" in name:
            parts = name.split("_")
            stock_name = parts[0]
            symbol = parts[-1] if len(parts) > 1 else name
        else:
            stock_name = name
            symbol = name

        # 日期过滤
        if start_date:
            df = df[df["date"] >= start_date]
        if end_date:
            df = df[df["date"] <= end_date]
        df = df.reset_index(drop=True)

        if len(df) < 60:
            return JSONResponse(status_code=400, content={
                "error": f"日期过滤后仅 {len(df)} 条数据，至少需要 60 条",
                "cleaning_report": cleaning_report,
            })

        # 构建参数
        params_dict = json.loads(params_json) if params_json else {}
        params = build_params(params_dict)

        # 执行回测
        bt = TurtleBacktest(params)
        result = bt.run(df, symbol)
        trades = result["trades"]
        daily_states = result["daily_states"]

        metrics = calc_metrics(trades, daily_states, params.initial_capital)
        price_col = "adj_close" if "adj_close" in df.columns else "close"
        benchmark = calc_buy_hold(df, params.initial_capital, price_col)
        excess_return = metrics["total_return"] - benchmark["total_return"]

        strategy_equity = [ds.equity for ds in daily_states]
        benchmark_equity = benchmark["equity_curve"]
        min_len = min(len(strategy_equity), len(benchmark_equity))
        excess_curve = [strategy_equity[i] - benchmark_equity[i] for i in range(min_len)]

        actual_start = df["date"].iloc[0]
        actual_end = df["date"].iloc[-1]
        summary = generate_summary(symbol, stock_name, actual_start, actual_end, metrics, benchmark)

        # 准备返回数据
        equity_curve_data = [{"date": ds.date, "equity": round(ds.equity, 2)} for ds in daily_states]
        drawdown_curve_data = [{"date": ds.date, "drawdown": round(ds.drawdown * 100, 2)} for ds in daily_states]
        benchmark_equity_data = [{"date": df.iloc[i]["date"], "equity": round(benchmark["equity_curve"][i], 2)}
                                 for i in range(len(benchmark["equity_curve"]))]
        benchmark_dd_data = [{"date": df.iloc[i]["date"], "drawdown": round(benchmark["drawdown_curve"][i] * 100, 2)}
                             for i in range(len(benchmark["drawdown_curve"]))]
        excess_curve_data = [{"date": df.iloc[i]["date"], "excess": round(excess_curve[i], 2)}
                             for i in range(len(excess_curve))]

        buy_points = []
        sell_points = []
        for t in trades:
            if t.entry_date:
                buy_points.append({"date": t.entry_date, "price": round(t.entry_price, 2), "trade_id": t.trade_id})
            if t.exit_date:
                sell_points.append({"date": t.exit_date, "price": round(t.exit_price, 2), "trade_id": t.trade_id,
                                    "reason": t.exit_reason})

        df_processed = result["df"]
        price_data = []
        for i in range(len(df_processed)):
            row = df_processed.iloc[i]
            eu = row.get("entry_upper")
            el = row.get("entry_lower")
            price_data.append({
                "date": row["date"],
                "close": round(float(row.get("adj_close", row.get("close", 0))), 2),
                "high": round(float(row.get("adj_high", row.get("high", 0))), 2),
                "low": round(float(row.get("adj_low", row.get("low", 0))), 2),
                "entry_upper": round(float(eu), 2) if not pd.isna(eu) else None,
                "entry_lower": round(float(el), 2) if not pd.isna(el) else None,
                "atr": round(float(row["atr"]), 2) if not pd.isna(row.get("atr")) else None,
            })

        position_data = [{"date": ds.date, "units": ds.position_units} for ds in daily_states]

        return {
            "symbol": symbol,
            "name": stock_name,
            "start_date": actual_start,
            "end_date": actual_end,
            "cleaning_report": cleaning_report,
            "metrics": metrics,
            "benchmark": {
                "total_return": round(benchmark["total_return"] * 100, 2),
                "annual_return": round(benchmark["annual_return"] * 100, 2),
                "max_drawdown": round(benchmark["max_drawdown"] * 100, 2),
                "sharpe_ratio": round(benchmark["sharpe_ratio"], 2),
                "volatility": round(benchmark.get("volatility", 0), 4),
                "calmar_ratio": round(benchmark.get("calmar_ratio", 0), 2),
                "sortino_ratio": round(benchmark.get("sortino_ratio", 0), 2),
            },
            "excess_return": round(excess_return * 100, 2),
            "summary": summary,
            "equity_curve": equity_curve_data,
            "benchmark_equity_curve": benchmark_equity_data,
            "drawdown_curve": drawdown_curve_data,
            "benchmark_drawdown_curve": benchmark_dd_data,
            "excess_curve": excess_curve_data,
            "trades": [serialize_trade(t) for t in trades if t.exit_date != ""],
            "price_data": price_data,
            "buy_points": buy_points,
            "sell_points": sell_points,
            "position_data": position_data,
        }
    except Exception as e:
        import traceback
        return JSONResponse(status_code=500, content={
            "error": str(e),
            "traceback": traceback.format_exc(),
        })


@app.post("/api/backtest/compare_upload")
async def compare_upload(
    files: List[UploadFile] = File(...),
    params_json: str = Form(default="{}"),
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
):
    """上传多个CSV文件并执行横向对比"""
    params_dict = json.loads(params_json) if params_json else {}
    params = build_params(params_dict)
    results = []

    for file in files:
        try:
            content = await file.read()
            df = pd.read_csv(io.BytesIO(content))
            df, cleaning_report = clean_csv_data(df)

            if len(df) < 60:
                results.append({"symbol": file.filename, "name": file.filename, "error": f"数据不足({len(df)}条)"})
                continue

            filename = file.filename or "uploaded.csv"
            name = os.path.splitext(filename)[0]
            if "_" in name:
                parts = name.split("_")
                stock_name = parts[0]
                symbol = parts[-1] if len(parts) > 1 else name
            else:
                stock_name = name
                symbol = name

            if start_date:
                df = df[df["date"] >= start_date]
            if end_date:
                df = df[df["date"] <= end_date]
            df = df.reset_index(drop=True)

            if len(df) < 60:
                results.append({"symbol": symbol, "name": stock_name, "error": f"日期过滤后不足({len(df)}条)"})
                continue

            bt = TurtleBacktest(params)
            result = bt.run(df, symbol)
            metrics = calc_metrics(result["trades"], result["daily_states"], params.initial_capital)
            price_col = "adj_close" if "adj_close" in df.columns else "close"
            benchmark = calc_buy_hold(df, params.initial_capital, price_col)
            excess = metrics["total_return"] - benchmark["total_return"]

            results.append({
                "symbol": symbol,
                "name": stock_name,
                "strategy_metrics": metrics,
                "benchmark_return": round(benchmark["total_return"] * 100, 2),
                "excess_return": round(excess * 100, 2),
                "normalized_equity": [{"date": ds.date, "equity": round(ds.equity / params.initial_capital, 4)}
                                      for ds in result["daily_states"]],
            })
        except Exception as e:
            results.append({"symbol": file.filename, "name": file.filename, "error": str(e)})

    # 对比矩阵
    matrix = {}
    for metric_name in ["total_return", "annual_return", "max_drawdown", "volatility", "sharpe_ratio", "sortino_ratio", "calmar_ratio", "win_rate", "profit_factor", "trade_count"]:
        matrix[metric_name] = []
        for r in results:
            if "error" not in r:
                val = r["strategy_metrics"].get(metric_name, 0)
                matrix[metric_name].append(round(val * 100, 2) if metric_name in ["total_return", "annual_return", "max_drawdown", "win_rate", "volatility"] else round(val, 2))
            else:
                matrix[metric_name].append(None)

    summary = generate_comparison_summary(results)
    return {"results": results, "comparison_matrix": matrix, "summary": summary}


@app.get("/")
def index():
    """返回前端页面（禁用缓存，确保用户始终拿到最新版本）"""
    html_path = os.path.join(os.path.dirname(backend_dir), "frontend", "index.html")
    if os.path.exists(html_path):
        return FileResponse(
            html_path,
            headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"},
        )
    return HTMLResponse("<h1>Frontend not found</h1>")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
