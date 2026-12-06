# -*- coding: utf-8 -*-
"""FRED 批量抓取(耐心重试版): 对缺失/空文件序列重试, 大间隔规避限流"""
import os
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'data', 'fred_csv')
os.makedirs(OUT, exist_ok=True)

SERIES = ['PCEPILFE', 'CPILFESL', 'PCETRIM12M159SFRBDAL', 'STICKCPIM159SFRBATL',
          'PAYEMS', 'UNRATE', 'UNEMPLOY', 'UEMP27OV', 'CES0500000003', 'JTSJOL',
          'RSAFS', 'DGS2', 'DGS10', 'DFII10', 'T10YIE', 'T5YIFR', 'THREEFYTP10', 'T10Y2Y']


def valid(path):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return sum(1 for _ in f) > 10
    except OSError:
        return False


def fetch(sid):
    url = f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=2020-06-01'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read().decode('utf-8', errors='replace')
    if data.count(',') < 10:
        raise ValueError('bad payload')
    with open(os.path.join(OUT, f'{sid}.csv'), 'w', encoding='utf-8') as f:
        f.write(data)
    return len(data.splitlines())


def main():
    pending = [s for s in SERIES if not valid(os.path.join(OUT, f'{s}.csv'))]
    print(f'pending: {len(pending)} -> {pending}', flush=True)
    ok, still = [], list(pending)
    for rounds in range(10):
        nxt = []
        for sid in still:
            try:
                n = fetch(sid)
                ok.append(sid)
                print(f'OK {sid} ({n} rows)', flush=True)
            except Exception as e:
                nxt.append(sid)
                print(f'RETRY {sid}: {str(e)[:50]}', flush=True)
            time.sleep(5)
        still = nxt
        if not still:
            break
        print(f'--- round {rounds+1} done, {len(still)} pending, cooling 150s ---', flush=True)
        time.sleep(150)
    print(f'FINAL: ok={len(ok)} missing={still}', flush=True)
    sys.exit(0 if not still else 2)


if __name__ == '__main__':
    main()
