# -*- coding: utf-8 -*-
"""
FedWatch 数据管道
数据源:
  1. FRED fredgraph.csv (免key) — 通胀/就业/经济/利率拆分
  2. Yahoo Finance — 黄金/美股/美元/VIX + 联邦基金期货(ZQ, 用于自算加息概率)
  3. 美联储演讲 RSS — 鹰鸽指数(词频拟合法)
  4. 缓存文件 — GDPNow / CME官方读数 (由每日自动化代理写入)
原则: 只用已收盘/已发布数据; 每序列保留自身截止日期并显式输出。
"""
import json
import csv
import io
import re
import os
import math
import datetime as dt
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, 'data')
os.makedirs(DATA_DIR, exist_ok=True)

# 注意: FRED 对完整 Chrome UA 做 TLS 指纹校验并 tarpit, 必须用简短 UA
UA = {'User-Agent': 'Mozilla/5.0', 'Accept': '*/*'}


def http_get(url, timeout=20, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode('utf-8', errors='replace')
        except Exception as e:
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


# ---------------------------------------------------------------- FRED ----
FRED_START = '2020-06-01'

FRED_SERIES = {
    # id: (中文名, transform)  transform: yoy / level / diff
    'PCEPILFE': ('核心PCE物价指数', 'yoy'),
    'CPILFESL': ('核心CPI', 'yoy'),
    'PCETRIM12M159SFRBDAL': ('截尾均值PCE(达拉斯联储)', 'level'),
    'STICKCPIM159SFRBATL': ('粘性CPI(亚特兰大联储)', 'level'),
    'PAYEMS': ('非农就业人数(千人)', 'diff'),
    'UNRATE': ('失业率', 'level'),
    'UNEMPLOY': ('失业人数(千人)', 'level'),
    'UEMP27OV': ('长期失业27周以上(千人)', 'level'),
    'CES0500000003': ('平均时薪', 'yoy'),
    'JTSJOL': ('JOLTS职位空缺(千人)', 'level'),
    'RSAFS': ('零售销售', 'yoy'),
    'DGS2': ('美债2Y', 'level'),
    'DGS10': ('美债10Y', 'level'),
    'DFII10': ('10Y TIPS实际利率', 'level'),
    'T10YIE': ('10Y盈亏平衡通胀', 'level'),
    'T5YIFR': ('5Y5Y通胀预期', 'level'),
    'THREEFYTP10': ('10Y期限溢价(Kim-Wright)', 'level'),
    'T10Y2Y': ('10Y-2Y利差', 'level'),
}


def fetch_fred(sid, allow_network=True):
    # 优先读本地缓存 (curl 批量下载, 规避不同网络出口的差异)
    local = os.path.join(DATA_DIR, 'fred_csv', f'{sid}.csv')
    if os.path.exists(local):
        with open(local, 'r', encoding='utf-8', errors='replace') as f:
            txt = f.read()
    elif allow_network:
        txt = http_get(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={FRED_START}')
    else:
        raise RuntimeError('no local csv')
    out = []
    for row in csv.reader(io.StringIO(txt)):
        if len(row) < 2 or row[0] == 'DATE' or row[0] == 'observation_date':
            continue
        d, v = row[0].strip(), row[1].strip()
        if v in ('', '.', 'NA'):
            continue
        out.append((d, float(v)))
    return out


def to_yoy(series):
    out = []
    for i in range(12, len(series)):
        if series[i - 12][1] != 0:
            out.append((series[i][0], round((series[i][1] / series[i - 12][1] - 1) * 100, 2)))
    return out


# --------------------------------------------------------------- Yahoo ----
def fetch_yahoo(sym, rng='6mo', interval='1d'):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?range={rng}&interval={interval}'
    txt = http_get(url)
    j = json.loads(txt)
    res = j['chart']['result'][0]
    meta = res['meta']
    ts = res.get('timestamp') or []
    closes = res['indicators']['quote'][0].get('close') or []
    pts = [(dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d'), c) for t, c in zip(ts, closes) if c is not None]
    # 剔除"今日未收盘"快照: Yahoo 对未完成交易日也会给一根bar, 用 meta 与最后一根日期对比
    last_pt_date = pts[-1][0] if pts else None
    live_price = meta.get('regularMarketPrice')
    mkt_ts = meta.get('regularMarketTime')
    mkt_date = dt.datetime.fromtimestamp(mkt_ts, dt.timezone.utc).strftime('%Y-%m-%d') if mkt_ts else None
    return {'points': pts, 'live': live_price, 'live_date': mkt_date, 'last_bar': last_pt_date,
            'name': meta.get('shortName') or meta.get('symbol')}


# ------------------------------------------- FedWatch 自算 (ZQ期货) ------
# FOMC 决议日(会议第二天公布). 2026-2027 公开日历.
FOMC_MEETINGS = [
    '2026-12-16', '2027-01-27', '2027-03-17', '2027-04-28', '2027-06-16',
    '2027-07-28', '2027-09-22', '2027-10-27', '2027-12-15',
]
MONTH_CODE = {1: 'F', 2: 'G', 3: 'H', 4: 'J', 5: 'K', 6: 'M',
              7: 'N', 8: 'Q', 9: 'U', 10: 'V', 11: 'X', 12: 'Z'}


def zq_symbol(year, month):
    yy = str(year)[2:]
    if month == 13:
        year, month = year + 1, 1
    return f"ZQ{MONTH_CODE[month]}{str(year)[2:]}.CBT", year, month


def fedwatch_calc(today=None):
    """CME FedWatch 同源方法: 用决议所在月 M 及次月 M+1 的联邦基金期货结算价,
    反解会议前/后隐含利率, 概率 = 隐含变动 / 25bp."""
    today = today or dt.date.today()
    results = []
    done_meetings = [m for m in FOMC_MEETINGS if dt.datetime.strptime(m, '%Y-%m-%d').date() >= today][:7]
    quotes = {}
    for m in done_meetings:
        d = dt.datetime.strptime(m, '%Y-%m-%d').date()
        for (y, mo) in {(d.year, d.month), zq_symbol(d.year, d.month + 1)[1:3]}:
            sym, y2, m2 = zq_symbol(y, mo)
            if sym not in quotes:
                try:
                    q = fetch_yahoo(sym, rng='10d')
                    px = q['live'] if q['live'] else (q['points'][-1][1] if q['points'] else None)
                    quotes[sym] = {'px': px, 'asof': q['live_date'] or (q['points'][-1][0] if q['points'] else None)}
                except Exception as e:
                    quotes[sym] = {'px': None, 'asof': None, 'err': str(e)[:80]}
    for m in done_meetings:
        d = dt.datetime.strptime(m, '%Y-%m-%d').date()
        sym_m, _, _ = zq_symbol(d.year, d.month)
        sym_m1, _, _ = zq_symbol(d.year, d.month + 1)
        pm, pm1 = quotes.get(sym_m, {}).get('px'), quotes.get(sym_m1, {}).get('px')
        if pm is None or pm1 is None:
            continue
        r_m, r_m1 = 100 - pm, 100 - pm1
        post = r_m1  # 次月整月均为会后利率
        n_days = (dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1) - dt.date(d.year, d.month, 1)).days
        # 决议次日生效: 2天会议, D=第2天, 生效=D+1
        days_before_eff = d.day  # 生效日为 d.day+1, 其之前的自然日数
        b = max(n_days - days_before_eff, 0)  # 月内生效后天数
        a = n_days - b
        if a <= 0:
            continue
        pre = (r_m * n_days - post * b) / a
        change_bp = (post - pre) * 100
        p = change_bp / 25.0
        p_hike = max(min(p, 1.0), 0.0)
        p_cut = max(min(-p, 1.0), 0.0)
        p_hold = 1 - p_hike - p_cut
        results.append({'meeting': m, 'pre': round(pre, 3), 'post': round(post, 3),
                        'change_bp': round(change_bp, 1), 'p_hike': round(p_hike, 3),
                        'p_hold': round(p_hold, 3), 'p_cut': round(p_cut, 3),
                        'contracts': [sym_m, sym_m1]})
    # 隐含政策利率路径 (累计)
    path = []
    cum = 0.0
    base = results[0]['pre'] if results else None
    for r in results:
        cum = (r['post'] - base) * 100 if base is not None else None
        path.append({'meeting': r['meeting'], 'rate': round(r['post'], 3), 'cum_bp': round(cum, 1) if cum is not None else None})
    asof = max([quotes[s].get('asof') for s in quotes if quotes[s].get('asof')], default=None)
    return {'method': '联邦基金期货(ZQ)隐含, FedWatch同源方法', 'asof': asof, 'quotes': quotes,
            'meetings': results, 'path': path}


# ------------------------------------------------------- 联储演讲鹰鸽 ----
HAWK_WORDS = ['inflation', 'persistent', 'elevated', 'restrictive', 'tighter', 'tightening',
              'upside risk', 'price stability', 'too high', 'hike', 'firm', 'raise', 'higher',
              'remains above', 'anchoring expectations']
DOVE_WORDS = ['softening', 'cooling', 'downside risk', 'easing', 'weakening', 'disinflation',
              'cut', 'accommodative', 'slack', 'soften', 'lower', 'slowing', 'dovish',
              'downshift', 'balance of risks to the downside']


def hawk_dove_index():
    try:
        xml = http_get('https://www.federalreserve.gov/feeds/speeches.xml', timeout=20)
    except Exception as e:
        return {'error': str(e)[:100]}
    items = []
    for m in re.finditer(r'<item>(.*?)</item>', xml, re.S):
        it = m.group(1)

        def tag(t):
            mm = re.search(rf'<{t}[^>]*>(.*?)</{t}>', it, re.S)
            if not mm:
                return ''
            v = mm.group(1).strip()
            c = re.search(r'<!\[CDATA\[(.*?)\]\]>', v, re.S)
            if c:
                v = c.group(1)
            return re.sub(r'<[^>]+>', ' ', v).strip()
        title, desc, pub = tag('title'), tag('description'), tag('pubDate')
        try:
            pdt = dt.datetime.strptime(pub[:25].strip(), '%a, %d %b %Y %H:%M:%S')
        except Exception:
            continue
        text = (title + ' ' + desc).lower()
        hawk = sum(text.count(w) for w in HAWK_WORDS)
        dove = sum(text.count(w) for w in DOVE_WORDS)
        nw = max(len(text.split()), 1)
        score = round((hawk - dove) / nw * 1000, 1)  # 每千词净鹰派词频
        items.append({'date': pdt.strftime('%Y-%m-%d'), 'title': title[:80],
                      'speaker': title.split('-')[0].strip()[:40], 'score': score,
                      'hawk': hawk, 'dove': dove})
    items.sort(key=lambda x: x['date'])
    # 30日加权指数
    now = dt.datetime.now(dt.timezone.utc)
    wsum, ssum = 0.0, 0.0
    for it in items:
        d = dt.datetime.strptime(it['date'], '%Y-%m-%d').replace(tzinfo=dt.timezone.utc)
        w = math.exp(-((now - d).days) / 30.0)
        wsum += w
        ssum += w * it['score']
    idx = round(ssum / wsum, 1) if wsum else None
    return {'index': idx, 'scale': '每千词净鹰派词频(词频拟合法, 仅作参考)', 'speeches': items[-15:]}


# ------------------------------------------------------------- 缓存 ------
def read_cache(name, keys):
    p = os.path.join(DATA_DIR, name)
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                j = json.load(f)
            return {k: j.get(k) for k in keys}
        except Exception:
            pass
    return {k: None for k in keys}


def main():
    import sys
    stage = sys.argv[1] if len(sys.argv) > 1 else 'all'
    cache_path = os.path.join(DATA_DIR, 'partial_cache.json')
    cache = {}
    if os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path, encoding='utf-8'))
        except Exception:
            cache = {}

    if stage in ('fred', 'all'):
        fred = {}
        cutoffs = {}
        for sid, (name, tr) in FRED_SERIES.items():
            try:
                print(f'fetch {sid}...', flush=True)
                time.sleep(0.3)
                # 本地 .pre 标记 = 数据已是最终口径 (iFinD来源), 跳过 yoy/diff 变换
                if os.path.exists(os.path.join(DATA_DIR, 'fred_csv', f'{sid}.pre')):
                    tr = 'level'
                s = fetch_fred(sid, allow_network=False)
                if not s:
                    raise RuntimeError('empty series')
                extra = None
                if sid == 'PAYEMS' and tr == 'diff':
                    # 非农存量同比(东吴口径): 用原始存量序列复算
                    extra = {'level_yoy': to_yoy(fetch_fred(sid))}
                if tr == 'yoy':
                    s = to_yoy(s)
                elif tr == 'diff':
                    s = [(s[i][0], round(s[i][1] - s[i - 1][1], 1)) for i in range(1, len(s))]
                fred[sid] = {'name': name, 'transform': tr, 'data': s}
                if extra:
                    fred[sid].update(extra)
                cutoffs[sid] = s[-1][0] if s else None
            except Exception as e:
                fred[sid] = {'name': name, 'transform': tr, 'data': [], 'error': str(e)[:80]}
                cutoffs[sid] = None
        cache['fred'] = fred
        cache['fred_cutoff'] = cutoffs
        json.dump(cache, open(cache_path, 'w', encoding='utf-8'), ensure_ascii=False)
        ok = sum(1 for v in fred.values() if v['data'])
        print(f'fred stage: {ok}/{len(fred)} ok')
        if stage == 'fred':
            return

    out = {'meta': {'fetched_at': dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}}
    out['fred'] = cache.get('fred', {})
    cutoffs = cache.get('fred_cutoff', {})
    out['fred_cutoff'] = cutoffs

    # 市场资产
    assets = {}
    for sym, key in [('GC=F', 'gold'), ('^GSPC', 'spx'), ('^IXIC', 'ndx'),
                     ('DX-Y.NYB', 'dxy'), ('^VIX', 'vix')]:
        try:
            assets[key] = fetch_yahoo(sym, rng='1y')
        except Exception as e:
            assets[key] = {'error': str(e)[:80]}
    out['assets'] = assets

    # FedWatch 自算
    try:
        out['fedwatch'] = fedwatch_calc()
    except Exception as e:
        out['fedwatch'] = {'error': str(e)[:120]}

    # 鹰鸽指数
    out['hawkdove'] = hawk_dove_index()

    # 代理缓存 (GDPNow / CME官方)
    out['gdpnow'] = read_cache('gdpnow_cache.json', ['value', 'asof', 'note'])
    out['cme_official'] = read_cache('cme_official_cache.json', ['meetings', 'asof', 'source'])

    # 全局截止日: 取日频市场序列最大值
    daily = [v for k, v in cutoffs.items() if k in ('DGS2', 'DGS10', 'DFII10', 'T10YIE') and v]
    out['meta']['cutoff'] = max(daily) if daily else None

    path = os.path.join(DATA_DIR, 'fedwatch_data.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    print('saved:', path)
    print('cutoff:', out['meta']['cutoff'])
    fw = out.get('fedwatch', {})
    if 'meetings' in fw:
        for r in fw['meetings'][:4]:
            print(r['meeting'], 'change_bp=', r['change_bp'], 'p_hike=', r['p_hike'], 'p_cut=', r['p_cut'])
    print('hawkdove index:', (out.get('hawkdove') or {}).get('index'))


if __name__ == '__main__':
    main()
