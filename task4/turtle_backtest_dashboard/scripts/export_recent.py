"""
导出近一年5只股票的日线数据为独立CSV文件
输出到 data/prices_recent/ 目录
"""
import os
import pandas as pd
from datetime import datetime, timedelta

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "prices")
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "prices_recent")

STOCKS = {
    "300308.SZ": "中际旭创",
    "002594.SZ": "比亚迪",
    "600519.SH": "贵州茅台",
    "600436.SH": "片仔癀",
    "300502.SZ": "新易盛",
}

# 近一年：截止日期为最新数据日期，往前推365天
CUTOFF_DAYS = 365

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    
    for symbol, name in STOCKS.items():
        src_path = os.path.join(SRC_DIR, f"{symbol}.csv")
        if not os.path.exists(src_path):
            print(f"[WARN] {symbol} 源文件不存在，跳过")
            continue
        
        df = pd.read_csv(src_path)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").reset_index(drop=True)
        
        # 截取近一年数据
        latest_date = df["date"].max()
        cutoff_date = latest_date - timedelta(days=CUTOFF_DAYS)
        df_recent = df[df["date"] >= cutoff_date].copy()
        df_recent["date"] = df_recent["date"].dt.strftime("%Y-%m-%d")
        df_recent = df_recent.reset_index(drop=True)
        
        # 保存为 CSV，文件名用股票名称方便用户识别
        out_name = f"{name}_{symbol}.csv"
        out_path = os.path.join(OUT_DIR, out_name)
        df_recent.to_csv(out_path, index=False, encoding="utf-8-sig")
        
        print(f"[OK] {name} ({symbol}): {len(df_recent)} 条数据, "
              f"{df_recent['date'].iloc[0]} ~ {df_recent['date'].iloc[-1]} -> {out_name}")
    
    print(f"\n导出完成，文件位于: {OUT_DIR}")

if __name__ == "__main__":
    main()
