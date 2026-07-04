#!/usr/bin/env python3
"""
中际旭创(300308) 技术分析数据服务 — tushare 版
启动: python3 server.py [port]
默认端口: 8082
"""
import http.server
import json
import os
import sys
import time
import urllib.parse
import csv
from io import StringIO

# ---- tushare 配置 ----
TUSHARE_TOKEN = "1377d53e409947a206b3af8e0790b9efe3afd2d11f8a0d10e98439f7"
os.environ["TUSHARE_TOKEN"] = TUSHARE_TOKEN

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)) if '__file__' in dir() else os.getcwd()
CACHE_DIR = os.path.join(_SCRIPT_DIR, 'data')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8082

# 缓存 (data, timestamp, start, end)
DATA_CACHE = {'data': None, 'ts': 0, 'start': '', 'end': ''}
CACHE_TTL = 300  # 5分钟


def fetch_from_tushare(start, end):
    """从 tushare 拉取 300308.SZ 日线数据（带 10s 超时保护）"""
    import signal

    def _handler(signum, frame):
        raise TimeoutError("tushare 请求超时")

    try:
        signal.signal(signal.SIGALRM, _handler)
        signal.alarm(10)

        import tushare as ts
        pro = ts.pro_api()
        df = pro.daily(ts_code='300308.SZ', start_date=start, end_date=end)
        
        signal.alarm(0)

        if df is None or len(df) == 0:
            return None, "tushare 返回空数据"

        df = df.sort_values('trade_date', ascending=True)

        rows = []
        for _, r in df.iterrows():
            rows.append({
                'date': str(r['trade_date']),
                'open': float(r['open']),
                'high': float(r['high']),
                'low': float(r['low']),
                'close': float(r['close']),
                'vol': float(r['vol']),
                'amount': float(r['amount']),
                'pct_chg': float(r.get('pct_chg', 0)),
                'change': float(r.get('change', 0)),
            })
        return rows, None
    except Exception as e:
        signal.alarm(0)
        return None, str(e)


def load_csv_fallback():
    """从本地 CSV 后备加载"""
    csv_path = os.path.join(CACHE_DIR, '300308_tushare_daily.csv')
    if not os.path.exists(csv_path):
        return None
    rows = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            d = r['date'].replace('-', '')  # 兼容 2025-07-04 和 20250704
            rows.append({
                'date': d,
                'open': float(r['open']),
                'high': float(r['high']),
                'low': float(r['low']),
                'close': float(r['close']),
                'vol': float(r['vol']),
                'amount': float(r['amount']),
                'pct_chg': float(r.get('pct_chg', 0)),
                'change': float(r.get('change', 0)),
            })
    return rows


class APIHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f'[{time.strftime("%H:%M:%S")}] {args[0]}')

    def set_cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self.set_cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.set_cors()
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == '/api/data':
            qs = urllib.parse.parse_qs(parsed.query)
            start = qs.get('start', ['20250704'])[0]
            end   = qs.get('end',   ['20260704'])[0]
            force = qs.get('refresh', ['0'])[0] == '1'

            # 缓存检查
            now = time.time()
            if not force and DATA_CACHE['data'] is not None and \
               DATA_CACHE['start'] == start and DATA_CACHE['end'] == end and \
               now - DATA_CACHE['ts'] < CACHE_TTL:
                print(f'  [cache] {len(DATA_CACHE["data"])} rows')
                self.send_json({
                    'ok': True, 'source': 'cache',
                    'count': len(DATA_CACHE['data']),
                    'start': start, 'end': end,
                    'data': DATA_CACHE['data']
                })
                return

            # tushare 拉取
            print(f'  [tushare] {start} ~ {end}')
            rows, err = fetch_from_tushare(start, end)

            if rows is None:
                print(f'  [tushare error] {err} → 尝试 CSV fallback')
                rows = load_csv_fallback()
                if rows:
                    rows = [r for r in rows if start <= r['date'] <= end]
                    source = 'csv_fallback'
                else:
                    self.send_json({'ok': False, 'error': f'数据获取失败: {err}'}, 500)
                    return
            else:
                source = 'tushare'

            # 更新缓存
            DATA_CACHE['data'] = rows
            DATA_CACHE['ts'] = now
            DATA_CACHE['start'] = start
            DATA_CACHE['end'] = end

            print(f'  [ok] {len(rows)} rows from {source}')
            self.send_json({
                'ok': True, 'source': source,
                'count': len(rows),
                'start': start, 'end': end,
                'data': rows
            })
            return

        # 其他: 静态文件
        return super().do_GET()


if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    handler = APIHandler
    server = http.server.HTTPServer(('0.0.0.0', PORT), handler)
    print(f'中际旭创技术分析服务 (tushare) 已启动')
    print(f'   地址: http://localhost:{PORT}')
    print(f'   API:  http://localhost:{PORT}/api/data?start=20250704&end=20260704')
    print(f'   数据源: tushare pro (300308.SZ)')
    print(f'   按 Ctrl+C 停止\n')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n服务已停止')
        server.shutdown()
