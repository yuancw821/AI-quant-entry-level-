"""
数据加载器 - 从本地 CSV 加载行情数据
"""
import os
import json
import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
PRICES_DIR = os.path.join(DATA_DIR, "prices")


def load_instruments() -> list:
    """加载标的元数据"""
    path = os.path.join(DATA_DIR, "instruments.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


def load_price_data(symbol: str) -> pd.DataFrame:
    """加载某只股票的日线数据"""
    path = os.path.join(PRICES_DIR, f"{symbol}.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Price data not found for {symbol}")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df = df.sort_values("date").reset_index(drop=True)
    return df


def get_instrument_info(symbol: str) -> dict:
    """获取单只标的信息"""
    instruments = load_instruments()
    for inst in instruments:
        if inst["symbol"] == symbol:
            return inst
    return {}
