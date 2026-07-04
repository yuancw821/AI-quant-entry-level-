#!/usr/bin/env python3
"""
中际旭创(300308) 近一年日线数据采集脚本
从 westock-data kline 拉取的数据已通过命令行输出，
本脚本将 markdown 表格解析为 CSV 并保存。
"""

import csv
import re
import subprocess
import sys
from pathlib import Path

# westock-data 路径
WESTOCK_SCRIPT = "/Applications/WorkBuddy.app/Contents/Resources/app.asar.unpacked/resources/builtin-skills/westock-data/scripts/index.js"
NODE_BIN = "/Users/yuan/.workbuddy/binaries/node/versions/22.22.2/bin/node"

OUTPUT_CSV = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/data/300308_raw_daily.csv"


def fetch_kline():
    """调用 westock-data 拉取日线数据"""
    cmd = [
        NODE_BIN, WESTOCK_SCRIPT,
        "kline", "sz300308",
        "--period", "day",
        "--start", "2025-07-04",
        "--end", "2026-07-04"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        print(f"ERROR: westock-data 返回错误: {result.stderr}", file=sys.stderr)
        sys.exit(1)
    return result.stdout


def parse_markdown_table(md_text):
    """解析 markdown 表格，返回数据行列表"""
    lines = md_text.strip().split("\n")
    rows = []
    headers = None

    for line in lines:
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        # 去掉首尾空 cell
        cells = [c for c in cells if c != ""]

        if headers is None:
            if cells[0] == "date":
                headers = cells
            continue

        # 跳过分隔行
        if all(c.startswith("-") for c in cells):
            continue

        rows.append(cells)

    return headers, rows


def save_csv(headers, rows, filepath):
    """保存为 CSV，统一列名"""
    # 列名映射: westock 字段 -> 标准字段名
    col_map = {
        "date": "date",
        "open": "open",
        "last": "close",      # last 即收盘价
        "high": "high",
        "low": "low",
        "volume": "volume",    # 成交量(手)
        "amount": "amount",    # 成交额(元)
        "exchange": "turnover" # 换手率(%)
    }

    standard_headers = [col_map.get(h, h) for h in headers]

    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(standard_headers)
        for row in rows:
            # 确保每行列数一致
            row = row[:len(standard_headers)]
            while len(row) < len(standard_headers):
                row.append("")
            writer.writerow(row)

    print(f"原始数据已保存: {filepath}")
    print(f"总行数: {len(rows)}")
    print(f"列名: {standard_headers}")


def main():
    print("=" * 60)
    print("步骤 1: 拉取中际旭创(300308)近一年日线数据")
    print("=" * 60)

    md_text = fetch_kline()
    headers, rows = parse_markdown_table(md_text)

    if not rows:
        print("ERROR: 未解析到数据行", file=sys.stderr)
        sys.exit(1)

    save_csv(headers, rows, OUTPUT_CSV)

    # 打印前5行和后5行预览
    print("\n--- 前 3 行预览 ---")
    for r in rows[:3]:
        print(r)
    print("\n--- 后 3 行预览 ---")
    for r in rows[-3:]:
        print(r)


if __name__ == "__main__":
    main()
