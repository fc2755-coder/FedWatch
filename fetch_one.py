# -*- coding: utf-8 -*-
"""抓取单个 FRED 序列到 data/fred_csv/<SID>.csv (用法: python fetch_one.py DGS2)"""
import sys
import os
import urllib.request

sid = sys.argv[1]
base = os.path.dirname(os.path.abspath(__file__))
out_dir = os.path.join(base, 'data', 'fred_csv')
os.makedirs(out_dir, exist_ok=True)
url = f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd=2020-06-01'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'})
data = urllib.request.urlopen(req, timeout=15).read().decode('utf-8', errors='replace')
with open(os.path.join(out_dir, f'{sid}.csv'), 'w', encoding='utf-8') as f:
    f.write(data)
print(sid, len(data.splitlines()), 'rows')
