#!/usr/bin/env python3
"""
中际旭创(300308) 数据简单清洗脚本
- 读取原始 CSV
- 按日期升序排列
- 类型转换（确保数值字段为 float）
- 添加衍生字段：涨跌幅、振幅、对数收益率
- 输出清洗后 CSV
"""

import csv
import math
import sys
from pathlib import Path
from datetime import datetime

RAW_CSV = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/data/300308_raw_daily.csv"
CLEAN_CSV = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/data/300308_clean_daily.csv"
CLEANING_LOG = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/data/300308_cleaning_log.csv"

NUMERIC_COLS = ["open", "close", "high", "low", "volume", "amount", "turnover"]


def to_float(val):
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def load_csv(filepath):
    with open(filepath, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        rows = list(reader)
    return headers, rows


def clean_data(headers, rows):
    """清洗数据"""
    log = []
    clean_rows = []

    # Step 1: 类型转换
    for i, row in enumerate(rows):
        clean_row = {"date": row["date"]}
        for col in NUMERIC_COLS:
            val = to_float(row.get(col))
            if val is None:
                log.append({
                    "step": "type_convert",
                    "date": row["date"],
                    "field": col,
                    "original": row.get(col, ""),
                    "action": "set_to_nan",
                    "note": "无法转为float"
                })
                clean_row[col] = ""
            else:
                clean_row[col] = val
        clean_rows.append(clean_row)

    log.append({
        "step": "type_convert",
        "date": "ALL",
        "field": "ALL",
        "original": str(len(rows)),
        "action": "converted",
        "note": f"共 {len(rows)} 行完成类型转换"
    })

    # Step 2: 按日期升序排列
    clean_rows.sort(key=lambda r: r["date"])
    log.append({
        "step": "sort",
        "date": "ALL",
        "field": "date",
        "original": "降序",
        "action": "sorted_ascending",
        "note": "按日期升序排列"
    })

    # Step 3: 添加衍生字段
    # pct_chg: 涨跌幅 (%)
    # amplitude: 振幅 (%)
    # log_return: 对数收益率
    prev_close = None
    for row in clean_rows:
        o = row.get("open")
        h = row.get("high")
        l = row.get("low")
        c = row.get("close")

        # 振幅 = (high - low) / prev_close * 100
        if prev_close and prev_close > 0 and h is not None and l is not None:
            row["amplitude"] = round((h - l) / prev_close * 100, 4)
        else:
            row["amplitude"] = ""

        # 涨跌幅 = (close - prev_close) / prev_close * 100
        if prev_close and prev_close > 0 and c is not None:
            row["pct_chg"] = round((c - prev_close) / prev_close * 100, 4)
        else:
            row["pct_chg"] = ""

        # 对数收益率 = ln(close / prev_close)
        if prev_close and prev_close > 0 and c is not None and c > 0:
            row["log_return"] = round(math.log(c / prev_close), 6)
        else:
            row["log_return"] = ""

        prev_close = c

    log.append({
        "step": "derive",
        "date": "ALL",
        "field": "pct_chg, amplitude, log_return",
        "original": "N/A",
        "action": "added",
        "note": "新增3个衍生字段：涨跌幅、振幅、对数收益率"
    })

    # Step 4: 检查是否有需要标记的异常（停牌、涨跌停）
    for row in clean_rows:
        v = row.get("volume")
        pct = row.get("pct_chg")

        # 确保 pct 是 float
        pct_val = to_float(pct) if pct != "" else None

        if v is not None and v == 0:
            row["status"] = "SUSPENDED"
            log.append({
                "step": "flag",
                "date": row["date"],
                "field": "volume",
                "original": "0",
                "action": "flagged_suspended",
                "note": "成交量为0，标记停牌"
            })
        elif pct_val is not None and pct_val >= 19.5:
            row["status"] = "LIMIT_UP"
        elif pct_val is not None and pct_val <= -19.5:
            row["status"] = "LIMIT_DOWN"
        else:
            row["status"] = "NORMAL"

    log.append({
        "step": "flag",
        "date": "ALL",
        "field": "status",
        "original": "N/A",
        "action": "added",
        "note": "新增status字段：NORMAL/SUSPENDED/LIMIT_UP/LIMIT_DOWN"
    })

    return clean_rows, log


def save_csv(rows, filepath, fieldnames):
    """保存 CSV"""
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    print(f"清洗后数据已保存: {filepath}")
    print(f"总行数: {len(rows)}")
    print(f"字段: {fieldnames}")


def save_log(log, filepath):
    """保存清洗日志"""
    fieldnames = ["step", "date", "field", "original", "action", "note"]
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for entry in log:
            writer.writerow(entry)
    print(f"清洗日志已保存: {filepath}")


def main():
    print("=" * 60)
    print("步骤 3: 数据简单清洗")
    print("=" * 60)

    headers, rows = load_csv(RAW_CSV)
    print(f"读取原始数据: {len(rows)} 行")

    clean_rows, log = clean_data(headers, rows)

    # 输出字段顺序
    fieldnames = [
        "date", "open", "close", "high", "low",
        "volume", "amount", "turnover",
        "pct_chg", "amplitude", "log_return",
        "status"
    ]

    save_csv(clean_rows, CLEAN_CSV, fieldnames)
    save_log(log, CLEANING_LOG)

    # 打印预览
    print("\n--- 清洗后数据前 5 行 ---")
    print(f"{'date':<12} {'open':>10} {'close':>10} {'high':>10} {'low':>10} {'volume':>10} {'pct_chg':>8} {'status'}")
    for row in clean_rows[:5]:
        print(f"{row['date']:<12} {row['open']:>10.2f} {row['close']:>10.2f} {row['high']:>10.2f} {row['low']:>10.2f} {row['volume']:>10.0f} {row.get('pct_chg', ''):>8} {row['status']}")

    print("\n--- 清洗后数据后 5 行 ---")
    for row in clean_rows[-5:]:
        print(f"{row['date']:<12} {row['open']:>10.2f} {row['close']:>10.2f} {row['high']:>10.2f} {row['low']:>10.2f} {row['volume']:>10.0f} {row.get('pct_chg', ''):>8} {row['status']}")

    # 统计
    status_count = {}
    for row in clean_rows:
        s = row["status"]
        status_count[s] = status_count.get(s, 0) + 1
    print(f"\n--- 状态统计 ---")
    for s, c in status_count.items():
        print(f"  {s}: {c} 天")


if __name__ == "__main__":
    main()
