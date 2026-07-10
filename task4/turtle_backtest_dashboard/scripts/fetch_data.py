#!/usr/bin/env python3
"""
Parse tushare MCP output files and generate forward-adjusted CSV files for each stock.
"""
import json
import os
import pandas as pd

# Paths to the MCP tool result files
DAILY_FILE = os.path.expanduser(
    "~/.workbuddy/projects/Users-yuan-Desktop-AI工具-智能体量化金融-task4/"
    "87f91bdb-911c-49ca-b971-ca07d7081e4c/tool-results/"
    "mcp-connector-proxy-tushareMcp_daily-1783683651267-401923.txt"
)
ADJ_FILE = os.path.expanduser(
    "~/.workbuddy/projects/Users-yuan-Desktop-AI工具-智能体量化金融-task4/"
    "87f91bdb-911c-49ca-b971-ca07d7081e4c/tool-results/"
    "mcp-connector-proxy-tushareMcp_adj_factor-1783683667796-7a81bb.txt"
)

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "prices")

STOCK_INFO = {
    "300308.SZ": {"name": "中际旭创", "industry": "通信-光模块"},
    "002594.SZ": {"name": "比亚迪", "industry": "汽车-新能源汽车"},
    "600519.SH": {"name": "贵州茅台", "industry": "食品饮料-白酒"},
    "600436.SH": {"name": "片仔癀", "industry": "医药-中药"},
    "300502.SZ": {"name": "新易盛", "industry": "通信-光模块"},
}


def load_json(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    print("Loading daily data...")
    daily_data = load_json(DAILY_FILE)
    print(f"  {len(daily_data)} daily records loaded")

    print("Loading adj_factor data...")
    adj_data = load_json(ADJ_FILE)
    print(f"  {len(adj_data)} adj_factor records loaded")

    # Build DataFrames
    df_daily = pd.DataFrame(daily_data)
    df_adj = pd.DataFrame(adj_data)

    # Normalize column names
    df_daily.rename(columns={"ts_code": "symbol", "trade_date": "date"}, inplace=True)
    df_adj.rename(columns={"ts_code": "symbol", "trade_date": "date"}, inplace=True)

    # Convert date format YYYYMMDD -> YYYY-MM-DD
    df_daily["date"] = df_daily["date"].astype(str).str[:4] + "-" + \
                       df_daily["date"].astype(str).str[4:6] + "-" + \
                       df_daily["date"].astype(str).str[6:8]
    df_adj["date"] = df_adj["date"].astype(str).str[:4] + "-" + \
                     df_adj["date"].astype(str).str[4:6] + "-" + \
                     df_adj["date"].astype(str).str[6:8]

    # Merge daily with adj_factor
    df = pd.merge(df_daily, df_adj[["symbol", "date", "adj_factor"]], on=["symbol", "date"], how="left")
    df["adj_factor"] = df["adj_factor"].fillna(1.0)

    # Sort by symbol and date
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)

    # Calculate forward-adjusted prices (前复权)
    # adj_price = price * (adj_factor / latest_adj_factor)
    for symbol in df["symbol"].unique():
        mask = df["symbol"] == symbol
        latest_adj = df.loc[mask, "adj_factor"].iloc[-1]
        ratio = df.loc[mask, "adj_factor"] / latest_adj
        for col in ["open", "high", "low", "close", "pre_close"]:
            df.loc[mask, f"adj_{col}"] = df.loc[mask, col] * ratio

    # Save each stock as CSV
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    for symbol, info in STOCK_INFO.items():
        stock_df = df[df["symbol"] == symbol].copy()
        stock_df = stock_df.sort_values("date").reset_index(drop=True)

        # Select and rename columns
        output_df = stock_df[[
            "date", "open", "high", "low", "close", "vol", "amount",
            "adj_open", "adj_high", "adj_low", "adj_close", "adj_pre_close",
            "pct_chg", "adj_factor"
        ]].copy()
        output_df.columns = [
            "date", "open", "high", "low", "close", "volume", "amount",
            "adj_open", "adj_high", "adj_low", "adj_close", "adj_pre_close",
            "pct_chg", "adj_factor"
        ]

        filename = f"{symbol}.csv"
        filepath = os.path.join(OUTPUT_DIR, filename)
        output_df.to_csv(filepath, index=False)
        print(f"  Saved {filename}: {len(output_df)} rows, "
              f"date range {output_df['date'].iloc[0]} ~ {output_df['date'].iloc[-1]}")

    # Save instruments metadata
    instruments = []
    for symbol, info in STOCK_INFO.items():
        stock_df = df[df["symbol"] == symbol]
        instruments.append({
            "symbol": symbol,
            "name": info["name"],
            "industry": info["industry"],
            "data_start": stock_df["date"].iloc[0],
            "data_end": stock_df["date"].iloc[-1],
            "last_price": float(stock_df["adj_close"].iloc[-1]),
            "completeness": 1.0,
        })

    instruments_path = os.path.join(os.path.dirname(OUTPUT_DIR), "instruments.json")
    with open(instruments_path, "w", encoding="utf-8") as f:
        json.dump(instruments, f, ensure_ascii=False, indent=2)
    print(f"\nSaved instruments.json with {len(instruments)} stocks")
    print("Done!")


if __name__ == "__main__":
    main()
