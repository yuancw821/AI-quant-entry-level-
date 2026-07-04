#!/usr/bin/env python3
"""
中际旭创(300308) 数据描述与缺失值检查脚本
- 读取原始 CSV
- 逐列检查缺失值
- 计算描述性统计量（mean/std/min/max/分位数/偏度/峰度）
- 输出数据描述说明到 Markdown 文件
"""

import csv
import json
import math
import sys
from pathlib import Path
from datetime import datetime

RAW_CSV = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/data/300308_raw_daily.csv"
PROFILE_MD = "/Users/yuan/Desktop/AI工具/智能体量化金融/task2/report/300308_data_profile.md"

NUMERIC_COLS = ["open", "close", "high", "low", "volume", "amount", "turnover"]


def load_csv(filepath):
    """读取 CSV，返回 headers 和 data(list of dict)"""
    with open(filepath, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        rows = list(reader)
    return headers, rows


def check_missing(rows, headers):
    """逐列检查缺失值"""
    missing_report = {}
    for col in headers:
        missing_count = 0
        for row in rows:
            val = row.get(col, "")
            if val is None or val == "" or val.lower() == "nan" or val.lower() == "null":
                missing_count += 1
        missing_report[col] = {
            "missing_count": missing_count,
            "total": len(rows),
            "missing_rate": missing_count / len(rows) * 100 if rows else 0
        }
    return missing_report


def to_float(val):
    """安全转 float"""
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def compute_stats(values):
    """计算描述性统计量"""
    valid = [v for v in values if v is not None]
    n = len(valid)
    if n == 0:
        return {"count": 0}

    mean = sum(valid) / n
    variance = sum((x - mean) ** 2 for x in valid) / n if n > 0 else 0
    std = math.sqrt(variance)

    sorted_vals = sorted(valid)

    def percentile(p):
        if n == 1:
            return sorted_vals[0]
        k = (n - 1) * p
        f = int(k)
        c = f + 1
        if c >= n:
            return sorted_vals[-1]
        return sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f])

    # 偏度
    if std > 0 and n > 2:
        skewness = (n / ((n - 1) * (n - 2))) * sum(((x - mean) / std) ** 3 for x in valid)
    else:
        skewness = 0.0

    # 峰度 (excess kurtosis)
    if std > 0 and n > 3:
        kurt_num = n * (n + 1) * sum(((x - mean) / std) ** 4 for x in valid)
        kurt_den = (n - 1) * (n - 2) * (n - 3)
        kurtosis = kurt_num / kurt_den - 3 * (n - 1) ** 2 / ((n - 2) * (n - 3))
    else:
        kurtosis = 0.0

    return {
        "count": n,
        "mean": mean,
        "std": std,
        "min": sorted_vals[0],
        "p25": percentile(0.25),
        "median": percentile(0.50),
        "p75": percentile(0.75),
        "max": sorted_vals[-1],
        "skewness": skewness,
        "kurtosis": kurtosis,
    }


def check_anomalies(rows):
    """检查异常值"""
    anomalies = {
        "price_logic_error": [],  # low > high 等
        "zero_volume": [],        # 成交量为0（停牌）
        "limit_up": [],           # 涨幅 >= 19.5%
        "limit_down": [],         # 跌幅 <= -19.5%
        "large_gap": [],          # 相邻日收盘价跳空 > 30%
    }

    prev_close = None
    for row in rows:
        date = row["date"]
        o = to_float(row["open"])
        h = to_float(row["high"])
        l = to_float(row["low"])
        c = to_float(row["close"])
        v = to_float(row["volume"])

        # 价格逻辑错误
        if None not in (o, h, l, c):
            if l > h or o > h or o < l or c > h or c < l:
                anomalies["price_logic_error"].append(date)

        # 成交量为0
        if v is not None and v == 0:
            anomalies["zero_volume"].append(date)

        # 涨跌幅
        if c is not None and prev_close is not None and prev_close > 0:
            pct = (c - prev_close) / prev_close * 100
            if pct >= 19.5:
                anomalies["limit_up"].append((date, round(pct, 2)))
            elif pct <= -19.5:
                anomalies["limit_down"].append((date, round(pct, 2)))

            # 跳空
            if abs(pct) > 30:
                anomalies["large_gap"].append((date, round(pct, 2)))

        prev_close = c

    return anomalies


def format_num(val, decimals=2):
    """格式化数字"""
    if val is None:
        return "N/A"
    if isinstance(val, float):
        if abs(val) >= 1e8:
            return f"{val / 1e8:.{decimals}f}亿"
        elif abs(val) >= 1e4:
            return f"{val / 1e4:.{decimals}f}万"
        return f"{val:.{decimals}f}"
    return str(val)


def generate_profile(headers, rows, missing_report, stats, anomalies):
    """生成数据描述说明 Markdown"""
    lines = []
    lines.append("# 中际旭创（300308）数据描述说明")
    lines.append("")
    lines.append(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"> 数据来源：westock-data kline（腾讯自选股）")
    lines.append(f"> 数据范围：2025-07-04 ～ 2026-07-03")
    lines.append(f"> 总记录数：{len(rows)} 个交易日")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 1. 数据概览
    lines.append("## 一、数据概览")
    lines.append("")
    lines.append("| 项目 | 值 |")
    lines.append("|------|------|")
    lines.append(f"| 股票名称 | 中际旭创 |")
    lines.append(f"| 股票代码 | sz300308 |")
    lines.append(f"| 上市市场 | 深交所创业板（仅A股，无港股） |")
    lines.append(f"| 数据频率 | 日线 |")
    lines.append(f"| 起始日期 | {rows[-1]['date'] if rows else 'N/A'} |")
    lines.append(f"| 结束日期 | {rows[0]['date'] if rows else 'N/A'} |")
    lines.append(f"| 总交易日数 | {len(rows)} |")
    lines.append(f"| 字段数 | {len(headers)} |")
    lines.append(f"| 字段列表 | {', '.join(headers)} |")
    lines.append("")
    lines.append("### 字段说明")
    lines.append("")
    lines.append("| 字段名 | 含义 | 单位 |")
    lines.append("|--------|------|------|")
    lines.append("| date | 交易日期 | YYYY-MM-DD |")
    lines.append("| open | 开盘价 | 元 |")
    lines.append("| close | 收盘价 | 元 |")
    lines.append("| high | 最高价 | 元 |")
    lines.append("| low | 最低价 | 元 |")
    lines.append("| volume | 成交量 | 手 |")
    lines.append("| amount | 成交额 | 元 |")
    lines.append("| turnover | 换手率 | % |")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 2. 缺失值检查
    lines.append("## 二、缺失值检查")
    lines.append("")
    lines.append("| 字段 | 缺失数 | 总数 | 缺失率 | 状态 |")
    lines.append("|------|--------|------|--------|------|")
    all_ok = True
    for col in headers:
        info = missing_report[col]
        rate = info["missing_rate"]
        if rate == 0:
            status = "✅ 无缺失"
        elif rate < 1:
            status = "🟡 轻微"
            all_ok = False
        elif rate < 5:
            status = "🟠 注意"
            all_ok = False
        else:
            status = "🔴 严重"
            all_ok = False
        lines.append(f"| {col} | {info['missing_count']} | {info['total']} | {rate:.2f}% | {status} |")
    lines.append("")
    if all_ok:
        lines.append("**结论：所有字段均无缺失值，数据完整性良好。**")
    else:
        lines.append("**结论：存在缺失值，需进一步处理。**")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 3. 描述性统计
    lines.append("## 三、描述性统计")
    lines.append("")
    lines.append("### 3.1 基础统计量")
    lines.append("")
    lines.append("| 字段 | 样本数 | 均值 | 标准差 | 最小值 | P25 | 中位数 | P75 | 最大值 | 偏度 | 峰度 |")
    lines.append("|------|--------|------|--------|--------|-----|--------|-----|--------|------|------|")
    for col in NUMERIC_COLS:
        s = stats.get(col, {})
        lines.append(
            f"| {col} | {s.get('count', 0)} | "
            f"{format_num(s.get('mean'))} | "
            f"{format_num(s.get('std'))} | "
            f"{format_num(s.get('min'))} | "
            f"{format_num(s.get('p25'))} | "
            f"{format_num(s.get('median'))} | "
            f"{format_num(s.get('p75'))} | "
            f"{format_num(s.get('max'))} | "
            f"{s.get('skewness', 0):.4f} | "
            f"{s.get('kurtosis', 0):.4f} |"
        )
    lines.append("")

    lines.append("### 3.2 统计解读")
    lines.append("")
    close_stats = stats.get("close", {})
    vol_stats = stats.get("volume", {})
    lines.append(f"- **收盘价**：均值 {format_num(close_stats.get('mean'))}，中位数 {format_num(close_stats.get('median'))}，"
                 f"区间 [{format_num(close_stats.get('min'))} ~ {format_num(close_stats.get('max'))}]，"
                 f"偏度 {close_stats.get('skewness', 0):.4f}（{'右偏' if close_stats.get('skewness', 0) > 0 else '左偏'}），"
                 f"峰度 {close_stats.get('kurtosis', 0):.4f}（{'尖峰' if close_stats.get('kurtosis', 0) > 0 else '扁平'}）")
    lines.append(f"- **成交量**：均值 {format_num(vol_stats.get('mean'))} 手，中位数 {format_num(vol_stats.get('median'))} 手，"
                 f"偏度 {vol_stats.get('skewness', 0):.4f}（{'右偏' if vol_stats.get('skewness', 0) > 0 else '左偏'}）")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 4. 异常值检查
    lines.append("## 四、异常值检查")
    lines.append("")
    lines.append("| 异常类型 | 数量 | 明细 |")
    lines.append("|----------|------|------|")
    lines.append(f"| 价格逻辑错误（low>high等） | {len(anomalies['price_logic_error'])} | {anomalies['price_logic_error'][:10] if anomalies['price_logic_error'] else '无'} |")
    lines.append(f"| 停牌（成交量为0） | {len(anomalies['zero_volume'])} | {anomalies['zero_volume'][:10] if anomalies['zero_volume'] else '无'} |")
    lines.append(f"| 涨停（涨幅≥19.5%） | {len(anomalies['limit_up'])} | {anomalies['limit_up'][:10] if anomalies['limit_up'] else '无'} |")
    lines.append(f"| 跌停（跌幅≤-19.5%） | {len(anomalies['limit_down'])} | {anomalies['limit_down'][:10] if anomalies['limit_down'] else '无'} |")
    lines.append(f"| 大幅跳空（>30%） | {len(anomalies['large_gap'])} | {anomalies['large_gap'][:10] if anomalies['large_gap'] else '无'} |")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 5. 数据质量总结
    lines.append("## 五、数据质量总结")
    lines.append("")
    issues = []
    if not all_ok:
        issues.append("存在缺失值")
    if anomalies["price_logic_error"]:
        issues.append("存在价格逻辑错误")
    if anomalies["zero_volume"]:
        issues.append(f"存在 {len(anomalies['zero_volume'])} 个停牌日")
    if anomalies["large_gap"]:
        issues.append(f"存在 {len(anomalies['large_gap'])} 个大幅跳空")

    if not issues:
        lines.append("**数据质量评估：优秀**")
        lines.append("")
        lines.append("- ✅ 无缺失值")
        lines.append("- ✅ 无价格逻辑错误")
        lines.append("- ✅ 无停牌日")
        lines.append("- ✅ 无异常跳空")
        lines.append("- 数据可直接用于后续分析")
    else:
        lines.append("**数据质量评估：需处理**")
        lines.append("")
        for issue in issues:
            lines.append(f"- ⚠️ {issue}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(f"> 本报告由数据清洗流程自动生成 | {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    return "\n".join(lines)


def main():
    print("=" * 60)
    print("步骤 2: 缺失值检查 + 描述性统计")
    print("=" * 60)

    headers, rows = load_csv(RAW_CSV)
    print(f"读取数据: {len(rows)} 行, {len(headers)} 列")

    # 缺失值检查
    missing_report = check_missing(rows, headers)
    print("\n--- 缺失值检查 ---")
    for col in headers:
        info = missing_report[col]
        print(f"  {col}: 缺失 {info['missing_count']}/{info['total']} ({info['missing_rate']:.2f}%)")

    # 描述性统计
    stats = {}
    print("\n--- 描述性统计 ---")
    for col in NUMERIC_COLS:
        values = [to_float(row.get(col)) for row in rows]
        s = compute_stats(values)
        stats[col] = s
        print(f"  {col}: mean={format_num(s.get('mean'))}, std={format_num(s.get('std'))}, "
              f"min={format_num(s.get('min'))}, max={format_num(s.get('max'))}")

    # 异常值检查
    anomalies = check_anomalies(rows)
    print("\n--- 异常值检查 ---")
    for k, v in anomalies.items():
        print(f"  {k}: {len(v)} 个")

    # 生成报告
    profile_md = generate_profile(headers, rows, missing_report, stats, anomalies)
    Path(PROFILE_MD).parent.mkdir(parents=True, exist_ok=True)
    with open(PROFILE_MD, "w", encoding="utf-8") as f:
        f.write(profile_md)
    print(f"\n数据描述说明已保存: {PROFILE_MD}")


if __name__ == "__main__":
    main()
