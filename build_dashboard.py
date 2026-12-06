# -*- coding: utf-8 -*-
"""FedWatch 看板构建: fedwatch_data.json -> outputs/index.html (内嵌 echarts, 单文件)"""
import json
import os
import datetime as dt

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(BASE, 'data', 'fedwatch_data.json'), encoding='utf-8'))
_ec_local = os.path.join(BASE, 'vendor', 'echarts.min.js')
_ec_ref = r'C:\Users\Owner\WorkBuddy\2026-10-18-14-46-56\data\echarts.min.js'
ECHARTS = open(_ec_local if os.path.exists(_ec_local) else _ec_ref, encoding='utf-8').read()
OUT_DIR = os.path.join(BASE, 'outputs')
os.makedirs(OUT_DIR, exist_ok=True)

# ---- 可调参数 ----------------------------------------------------------------
POLICY_RATE = 3.88   # 当前联邦基金有效利率(%), 联储行动后需更新
R_STAR = 1.4         # 中性利率假设(校准东吴宏观"平衡版泰勒规则"口径: 3.25%核心PCE -> 建议利率5.28%)
U_STAR = 4.1         # 自然失业率假设(展示用)
CPI_TARGET = 2.0
# -----------------------------------------------------------------------------

fred = DATA['fred']


def last(series_key, field='data'):
    s = fred.get(series_key, {}).get(field) or []
    return (s[-1][0], s[-1][1]) if s else (None, None)


def prev(series_key, field='data'):
    s = fred.get(series_key, {}).get(field) or []
    return (s[-2][0], s[-2][1]) if len(s) >= 2 else (None, None)


def s3(key, field='data'):
    return fred.get(key, {}).get(field) or []


def pct(a, b):
    return (a / b - 1) * 100 if a and b else None


def fmt(v, nd=2, suf='%'):
    return ('+' if v > 0 else '') + f'{v:.{nd}f}{suf}' if v is not None else '—'


def SF(v, nd=1):
    return f'{v:.{nd}f}' if v is not None else '—'


# ---- 派生指标 ----
core_pce_d, core_pce = last('PCEPILFE')
_, core_pce_p = prev('PCEPILFE')
_, core_cpi = last('CPILFESL')
_, trim_pce = last('PCETRIM12M159SFRBDAL')
_, sticky = last('STICKCPIM159SFRBATL')

pay = s3('PAYEMS')
pay_3m = [(pay[i][0], round(sum(x[1] for x in pay[i - 2:i + 1]) / 3, 1)) for i in range(2, len(pay))]
pay_3m_last, pay_3m_prev = (pay_3m[-1][1], pay_3m[-2][1]) if len(pay_3m) >= 2 else (None, None)
pay_last = pay[-1][1] if pay else None
nfp_yoy_d, nfp_yoy = last('PAYEMS', 'level_yoy')
un_d, un = last('UNRATE')
_, un_p = prev('UNRATE')
ahe_d, ahe = last('CES0500000003')
jolts_d, jolts = last('JTSJOL')
uemp_d, u27 = last('UEMP27OV')
_, utot = last('UNEMPLOY')
perm_share = round(u27 / utot * 100, 1) if u27 and utot else None
retail_d, retail = last('RSAFS')

d2_d, d2 = last('DGS2'); d10_d, d10 = last('DGS10')
_, d2_p = prev('DGS2'); _, d10_p = prev('DGS10')
ri_d, ri = last('DFII10'); be_d, be = last('T10YIE')
tp_d, tp = last('THREEFYTP10'); spr_d, spr = last('T10Y2Y')
t5y5y_d, t5y5y = last('T5YIFR')

# 泰勒规则(校准东吴口径): i* = R* + π核心 + 0.5(π核心 − 2)
taylor = round(R_STAR + core_pce + 0.5 * (core_pce - CPI_TARGET), 2) if core_pce else None
taylor_gap = round((taylor - POLICY_RATE) * 100) if taylor else None

fw = DATA.get('fedwatch') or {}
meetings = fw.get('meetings') or []
path = fw.get('path') or []
hd = DATA.get('hawkdove') or {}
gdpnow = (DATA.get('gdpnow') or {}).get('value')
assets = DATA.get('assets') or {}

# ---- iFinD 补充数据 (data/extra.json): 油价/铜/GDP/NFCI/CPI分项 ----
EXTRA = {}
extra_path = os.path.join(BASE, 'data', 'extra.json')
if os.path.exists(extra_path):
    EXTRA = json.load(open(extra_path, encoding='utf-8'))

cpi_comps = EXTRA.get('cpi_components') or {}
diff_4 = None   # 分项同比>4% 占比(%)
diff_2 = None   # 分项同比>2% 占比(%)
if cpi_comps:
    latest_d = max(v[-1][0] for v in cpi_comps.values())
    vals = [v[-1][1] for v in cpi_comps.values() if v[-1][0] == latest_d]
    diff_4 = round(sum(1 for x in vals if x > 4) / len(vals) * 100)
    diff_2 = round(sum(1 for x in vals if x > 2) / len(vals) * 100)
    diff_asof = latest_d
else:
    diff_asof = None
wti = EXTRA.get('wti') or []
copper = EXTRA.get('copper') or []
gdpyoy = EXTRA.get('gdpyoy') or []
nfci = EXTRA.get('nfci') or []
nfci_last = nfci[-1][1] if nfci else None
nfci_yoy = round(nfci[-1][1] - nfci[0][1], 2) if len(nfci) >= 2 else None  # 区间变化(非严格同比)

# ---- 自动结论 ----
def concl_inflation():
    d = core_pce - CPI_TARGET
    trend = '回落' if core_pce is not None and core_pce_p is not None and core_pce < core_pce_p else '回升'
    oil = f'WTI {wti[-1][1]:.0f}美元' if wti else '—'
    dif = f'；通胀扩散指数（CPI八大分项同比&gt;4%占比）<b>{diff_4}%</b>（&gt;2%占比 {diff_2}%，{diff_asof[:7]}），涨价集中于能源链' if diff_4 is not None else ''
    return (f'核心PCE同比 <b>{core_pce:.2f}%</b>（前值 {core_pce_p:.2f}%，{trend}），高于2%目标 <b>{d:.2f}pct</b>；'
            f'油价（{oil}）与AI基建（铜价 {copper[-1][1]:,.0f}美元/吨）是上行风险{dif}。')

def concl_employment():
    tone = '转弱' if (pay_3m_last or 0) < 5 else '仍具韧性'
    return (f'3个月平均新增非农 <b>{pay_3m_last:.1f}万</b>（前值 {pay_3m_prev:.1f}万），最新单月 <b>{pay_last:+.1f}万</b>；'
            f'失业率 <b>{un:.2f}%</b>（前值 {un_p:.2f}%），薪资同比 {ahe:.2f}%，JOLTS空缺 {jolts:.0f}千。'
            f'单月非农波动大，趋势与失业结构（长期失业占比 {perm_share:.1f}%）才是核心。')

def concl_fincond():
    nf_txt = f'NFCI <b>{nfci_last:+.2f}</b>' if nfci_last is not None else 'NFCI —'
    nf_tr = f'（年内收紧 {abs(nfci_yoy):.2f}，负值=宽松）' if nfci_yoy is not None else ''
    return (f'金融条件：{nf_txt}{nf_tr}；期限溢价 <b>{tp:.2f}%</b> 补偿长债持有风险；'
            f'风险资产近1月: 标普500 <b>{fmt(pct(assets.get("spx",{}).get("points",[])[-1][1], assets.get("spx",{}).get("points",[])[-22][1]),1,"%")}</b>、VIX <b>{(assets.get("vix",{}).get("points") or [[0,0]])[-1][1]:.1f}</b>。')

def concl_economy():
    g = f'，亚特兰大联储GDPNow现在时预测 <b>{gdpnow:.1f}%</b>' if gdpnow else '，GDPNow 待更新'
    gy = f'实际GDP同比 <b>{gdpyoy[-1][1]:.1f}%</b>（{gdpyoy[-1][0][:7]}）' if gdpyoy else ''
    return f'{gy}，零售销售同比 <b>{retail:.1f}%</b>{g}，消费端仍是增长主支撑。注意实际GDP增速是数量概念，与实际利率（价格）通过r*长期挂钩而非等价。'

def concl_hawkdove():
    if hd.get('index') is None:
        return '演讲数据暂不可用。'
    i = hd['index']
    tilt = '偏鹰' if i > 3 else ('偏鸽' if i < -3 else '中性')
    return f'近30天联储官员演讲鹰鸽指数 <b>{i:+.1f}</b>（每千词净鹰派词频），政策沟通基调<b>{tilt}</b>。方法为词频拟合，仅作参考。'

def concl_fedwatch():
    if not meetings:
        return '期货定价数据暂不可用。'
    m0 = meetings[0]
    nxt = f'下次会议（{m0["meeting"]}）隐含变动 <b>{m0["change_bp"]:+.0f}bp</b>'
    if m0['p_hike'] >= 0.85:
        nxt += f'，加息概率 <b>{m0["p_hike"]*100:.0f}%</b>（已充分定价）'
    elif m0['p_cut'] >= 0.85:
        nxt += f'，降息概率 <b>{m0["p_cut"]*100:.0f}%</b>（已充分定价）'
    else:
        nxt += f'，不确定性高（加息{m0["p_hike"]*100:.0f}% / 持平{m0["p_hold"]*100:.0f}% / 降息{m0["p_cut"]*100:.0f}%）'
    cum = path[-1]['cum_bp'] if path and path[-1].get('cum_bp') is not None else None
    return nxt + f'；期货隐含至 2027-12 累计 <b>{cum:+.0f}bp</b>。'

def concl_rates():
    return (f'2Y <b>{d2:.2f}%</b>（周{d2-d2_p:+.2f}） vs 10Y <b>{d10:.2f}%</b>（周{d10-d10_p:+.2f}）；'
            f'拆分: 实际利率 {ri:.2f}% + 盈亏平衡 {be:.2f}% + 期限溢价 {tp:.2f}%，5Y5Y预期 {t5y5y:.2f}%。'
            f'曲线 10Y-2Y {spr:+.2f}%。')

def concl_assets():
    def chg(k):
        pts = (assets.get(k) or {}).get('points') or []
        if len(pts) < 25:
            return None
        return pct(pts[-1][1], pts[-22][1])
    g, s, x, v = chg('gold'), chg('spx'), chg('dxy'), chg('vix')
    return (f'近1个月: 黄金 <b>{fmt(g,1,"%")}</b>、标普500 <b>{fmt(s,1,"%")}</b>、'
            f'美元指数 <b>{fmt(x,1,"%")}</b>、VIX <b>{v:.1f}</b>。'
            + ('黄金与利率同涨 → 主导矛盾在期限溢价/避险而非贴现率。' if (g or 0) > 0 and (d10_p is not None and d10 - d10_p > 0) else ''))


# ---- 图表数据 ----
def pairs(key, field='data', scale=1.0):
    return [[p[0], round(p[1] * scale, 3)] for p in s3(key, field)]

def asset_pts(key, days=180):
    pts = (assets.get(key) or {}).get('points') or []
    return pts[-days:]

payload = {
    'cutoff': DATA['meta']['cutoff'],
    'fetched_at': DATA['meta']['fetched_at'],
    'policy_rate': POLICY_RATE,
    'taylor': taylor, 'taylor_gap': taylor_gap, 'u_star': U_STAR,
    'core_pce': pairs('PCEPILFE'), 'core_cpi': pairs('CPILFESL'),
    'trim_pce': pairs('PCETRIM12M159SFRBDAL'), 'sticky_cpi': pairs('STICKCPIM159SFRBATL'),
    'nfp_3m': pay_3m, 'nfp_m': pairs('PAYEMS'), 'unrate': pairs('UNRATE'),
    'nfp_yoy': pairs('PAYEMS', 'level_yoy'), 'ahe_yoy': pairs('CES0500000003'),
    'jolts': pairs('JTSJOL'), 'perm_share': perm_share,
    'retail_yoy': pairs('RSAFS'),
    'gdpnow': gdpnow,
    'hawkdove': {'index': hd.get('index'), 'speeches': (hd.get('speeches') or [])},
    'fedwatch': {'method': fw.get('method'), 'asof': fw.get('asof'),
                 'meetings': meetings, 'path': path},
    'dgs2': pairs('DGS2'), 'dgs10': pairs('DGS10'), 'dfii10': pairs('DFII10'),
    't10yie': pairs('T10YIE'), 'term_prem': pairs('THREEFYTP10'), 't5yifr': pairs('T5YIFR'),
    't10y2y': pairs('T10Y2Y'),
    'gold': asset_pts('gold'), 'spx': asset_pts('spx'), 'dxy': asset_pts('dxy'), 'vix': asset_pts('vix'),
    # iFinD 补充
    'wti': wti, 'copper': copper, 'gdpyoy': gdpyoy, 'nfci': nfci,
    'cpi_comps': cpi_comps, 'diff_4': diff_4, 'diff_2': diff_2, 'diff_asof': diff_asof,
}
PAYLOAD = json.dumps(payload, ensure_ascii=False)

HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<title>FedWatch · 美联储政策路径追踪</title>
<script>__ECHARTS__</script>
<style>
:root{--bg:#f5f6f8;--card:#ffffff;--ink:#1c2330;--sub:#667085;--line:#e6e9ef;
--red:#d64541;--green:#21a67a;--blue:#2f6fed;--amber:#f2a33c;}
*{margin:0;padding:0;box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font-family:"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px}
.wrap{max-width:1240px;margin:0 auto;padding:20px 16px 40px}
header{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:22px;font-weight:700}
h1 span{color:var(--blue)}
.meta{color:var(--sub);font-size:12px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:10px;margin-bottom:16px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .t{color:var(--sub);font-size:12px;margin-bottom:4px}
.kpi .v{font-size:19px;font-weight:700}
.kpi .s{color:var(--sub);font-size:11px;margin-top:3px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}
section h2{font-size:15.5px;margin-bottom:6px}
section h2 em{font-style:normal;color:var(--sub);font-size:12px;margin-left:8px}
.concl{font-size:13px;line-height:1.65;color:#3a4356;background:#f7f9fc;border-left:3px solid var(--blue);
padding:8px 12px;border-radius:0 8px 8px 0;margin-bottom:12px}
.concl b{color:var(--ink)}
.charts{display:grid;gap:14px}
.c1{grid-template-columns:1fr}
.c2{grid-template-columns:1fr 1fr}
.chart{height:300px;width:100%}
.chart.tall{height:330px}
footer{color:var(--sub);font-size:12px;line-height:1.8;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px}
footer b{color:var(--ink)}
.up{color:var(--red)} .dn{color:var(--green)}
@media(max-width:1100px){.kpis{grid-template-columns:repeat(3,1fr)}}
@media(max-width:900px){.kpis{grid-template-columns:repeat(2,1fr)}.c2{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>FedWatch <span>· 美联储政策路径追踪</span></h1>
  <div class="meta">数据截止 <b>__CUTOFF__</b> ｜ 生成于 __FETCHED__ ｜ 每日自动更新</div>
</header>

<div class="kpis">
  <div class="kpi"><div class="t">当前政策利率</div><div class="v">__POLICY__%</div><div class="s">联邦基金有效利率</div></div>
  <div class="kpi"><div class="t">下次会议定价</div><div class="v">__NEXTMOVE__</div><div class="s">__NEXTDATE__（期货隐含）</div></div>
  <div class="kpi"><div class="t">泰勒规则建议利率</div><div class="v">__TAYLOR__%</div><div class="s">较当前 __TGAP__bp（≈__TN__ 次25bp）</div></div>
  <div class="kpi"><div class="t">核心PCE同比</div><div class="v">__COREPCE__%</div><div class="s">扩散指数(&gt;4%) __DIFF4__%（__DIFFASOF__）</div></div>
  <div class="kpi"><div class="t">失业率</div><div class="v">__UNRATE__%</div><div class="s">3M平均新增非农 __NFP3M__万</div></div>
  <div class="kpi"><div class="t">10Y 国债</div><div class="v">__D10__%</div><div class="s">=实际 __RI__% + 通胀 __BE__% + 期限溢价 __TP__%</div></div>
</div>

<section>
  <h2>① 政策路径：联邦基金期货隐含定价 <em>__FW_METHOD__ ｜ 报价截至 __FW_ASOF__</em></h2>
  <div class="concl" id="c5"></div>
  <div class="charts c2">
    <div><div class="chart tall" id="ch_prob"></div></div>
    <div><div class="chart tall" id="ch_path"></div></div>
  </div>
</section>

<section>
  <h2>② 美债三因子拆分 <em>10Y = 实际利率 + 通胀预期(盈亏平衡) + 期限溢价 —— 本轮利率上行的主导因子一目了然</em></h2>
  <div class="concl" id="c6"></div>
  <div class="charts c2">
    <div><div class="chart tall" id="ch_split"></div></div>
    <div><div class="chart tall" id="ch_nom"></div></div>
  </div>
</section>

<section>
  <h2>③ 通胀 <em>核心PCE为锚 + 扩散指数（涨价广度）+ 油价（中东）+ 铜（AI基建）</em></h2>
  <div class="concl" id="c1"></div>
  <div class="charts c2">
    <div><div class="chart" id="ch_infl"></div></div>
    <div><div class="chart" id="ch_diff"></div></div>
  </div>
  <div class="charts c2" style="margin-top:14px">
    <div><div class="chart" id="ch_oil"></div></div>
    <div><div class="chart" id="ch_copper"></div></div>
  </div>
</section>

<section>
  <h2>④ 就业 <em>非农新增、失业率、时薪增速；趋势与结构优先</em></h2>
  <div class="concl" id="c2"></div>
  <div class="charts c2">
    <div><div class="chart" id="ch_nfp"></div></div>
    <div><div class="chart" id="ch_wage"></div></div>
  </div>
</section>

<section>
  <h2>⑤ 金融条件 <em>NFCI（芝加哥联储，负=宽松）+ 期限溢价 + 风险资产</em></h2>
  <div class="concl" id="c8"></div>
  <div class="charts c2">
    <div><div class="chart" id="ch_nfci"></div></div>
    <div><div class="chart" id="ch_assets"></div></div>
  </div>
</section>

<section>
  <h2>⑥ 经济 <em>实际GDP增速（数量概念，≠实际利率）+ GDPNow + 零售消费</em></h2>
  <div class="concl" id="c3"></div>
  <div class="charts c2">
    <div><div class="chart" id="ch_gdp"></div><div style="text-align:center;color:var(--sub);font-size:12px">GDPNow 现在时预测：<b id="gdpnow_v" style="font-size:16px;color:var(--ink)">—</b>%（亚特兰大联储）</div></div>
    <div><div class="chart" id="ch_retail"></div></div>
  </div>
</section>

<section>
  <h2>⑦ 联储官员鹰鸽指数 <em>演讲词频拟合法（近15篇演讲，30天衰减加权）</em></h2>
  <div class="concl" id="c4"></div>
  <div class="charts c1"><div class="chart" id="ch_hawk"></div></div>
</section>

<footer>
<b>方法论与口径</b><br>
· 加息概率：以 CBOT 30天联邦基金期货（ZQ）相邻两月合约反解会议前后隐含利率，概率=隐含变动/25bp（CME FedWatch 同源方法，自算口径；因 CME 官网反爬，未直接抓取官方页面）。<br>
· 美债三因子：10Y名义 ≈ TIPS实际利率 + 盈亏平衡通胀（预期） + Kim-Wright期限溢价。实际利率是资金价格、GDP增速是产出数量，二者通过 r* 长期挂钩但并非等价。<br>
· 通胀扩散指数：官方口径（东吴/沃什框架）= CPI细项"环比折年&gt;4%"及"&gt;过去5年均值"的项目占比（2026-06 = 35.2% / 29.4%）；本看板为 <b>CPI八大分项同比&gt;4%占比</b> 的简化自算口径，用于趋势跟踪。<br>
· 泰勒规则：i* = R* + π<sub>核心PCE</sub> + 0.5×(π<sub>核心PCE</sub> − 2)，R*=1.4%（校准东吴宏观"平衡版泰勒规则"2026-12-05 读数口径）。<br>
· 鹰鸽指数：联储官网演讲 RSS 全文词频（鹰派/鸽派关键词表），每千词净鹰派词频，30天指数衰减加权。简易拟合法，非官方口径。<br>
· 数据均使用已发布/已收盘观测；月度数据发布滞后，各序列以自身最新值为准。<br>
<b>数据源</b>：FRED、Yahoo Finance、美联储官网 RSS、亚特兰大联储（playwright抓取）、同花顺 iFinD EDB（油价/铜/NFCI/CPI分项/实际GDP）。<br>
<b>已知缺口</b>：__GAPS__<br>
<b>更新频率</b>：GitHub Actions 每小时自动抓取→重建→部署（CME 式定价随期货盘口小时级刷新）。<br>
<b>免责</b>：本页面为个人研究工具，非投资建议。
</footer>
</div>
<script>
const D = __PAYLOAD__;
const RED='#d64541', GREEN='#21a67a', BLUE='#2f6fed', GREY='#8a93a5', AMBER='#f2a33c', PURPLE='#8a5cf6';
const AXIS={axisLine:{lineStyle:{color:'#cfd6e0'}},axisLabel:{color:'#667085',fontSize:11},
            splitLine:{lineStyle:{color:'#eef1f5'}}};
function mk(id,opt){const el=document.getElementById(id);if(!el)return;
try{const c=echarts.init(el);opt.tooltip=opt.tooltip||{trigger:'axis'};
opt.grid=opt.grid||{left:50,right:20,top:35,bottom:30};opt.textStyle={fontFamily:'Segoe UI,PingFang SC'};
c.setOption(opt);window.addEventListener('resize',()=>c.resize());}catch(e){console.warn('chart fail',id,e);}}

// ⑤ 概率
(function(){
  const M=D.fedwatch.meetings||[];
  if(!M.length)return;
  const labels=M.map(m=>m.meeting.slice(2));
  mk('ch_prob',{legend:{top:0,textStyle:{color:'#667085'}},
    xAxis:{type:'category',data:labels,...AXIS},yAxis:{type:'value',max:100,formatter:'{value}%',...AXIS},
    series:[
     {name:'加息',type:'bar',stack:'p',data:M.map(m=>+(m.p_hike*100).toFixed(1)),itemStyle:{color:RED}},
     {name:'持平',type:'bar',stack:'p',data:M.map(m=>+(m.p_hold*100).toFixed(1)),itemStyle:{color:'#c9d2de'}},
     {name:'降息',type:'bar',stack:'p',data:M.map(m=>+(m.p_cut*100).toFixed(1)),itemStyle:{color:GREEN}}]});
})();
// ⑤ 隐含路径
(function(){
  const P=D.fedwatch.path||[];
  if(!P.length)return;
  const labels=['当前',...P.map(p=>p.meeting.slice(2))];
  mk('ch_path',{xAxis:{type:'category',data:labels,...AXIS},
    yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
    series:[
     {name:'期货隐含利率',type:'line',data:[D.policy_rate,...P.map(p=>p.rate)],symbol:'circle',lineStyle:{width:2.5,color:BLUE},itemStyle:{color:BLUE},label:{show:true,formatter:v=>v.value.toFixed(2),fontSize:10,color:'#667085'}},
     {name:'当前政策利率',type:'line',data:labels.map(()=>D.policy_rate),symbol:'none',lineStyle:{type:'dashed',color:GREY},itemStyle:{color:GREY}}]});
})();
// ① 通胀
mk('ch_infl',{legend:{top:0,textStyle:{color:'#667085'}},
  xAxis:{type:'category',data:D.core_pce.map(p=>p[0]),...AXIS},
  yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
  series:[
   {name:'核心PCE同比',type:'line',data:D.core_pce,showSymbol:false,lineStyle:{width:2.4,color:RED},itemStyle:{color:RED}},
   {name:'核心CPI同比',type:'line',data:D.core_cpi,showSymbol:false,lineStyle:{width:1.6,color:AMBER},itemStyle:{color:AMBER}},
   {name:'截尾均值PCE',type:'line',data:D.trim_pce,showSymbol:false,lineStyle:{width:1.4,type:'dashed',color:PURPLE},itemStyle:{color:PURPLE}},
   {name:'粘性CPI',type:'line',data:D.sticky_cpi,showSymbol:false,lineStyle:{width:1.2,type:'dotted',color:GREY},itemStyle:{color:GREY}},
   {name:'2%目标',type:'line',data:D.core_pce.map(p=>[p[0],2]),showSymbol:false,lineStyle:{type:'dashed',color:GREEN,width:1},itemStyle:{color:GREEN}}]});
// ③ 通胀扩散: 八大分项同比柱状 + 4%阈值线
(function(){
  const C=D.cpi_comps||{};
  const names=Object.keys(C);
  if(!names.length)return;
  const n=2; // 最近两期对比
  const dates=[...new Set(names.map(k=>C[k][C[k].length-1][0]))].sort();
  const dNow=dates[dates.length-1], dPrev=dates.length>1?dates[dates.length-2]:dNow;
  const val=(k,d)=>{const hit=C[k].filter(p=>p[0]===d);return hit.length?hit[0][1]:null};
  mk('ch_diff',{legend:{top:0,textStyle:{color:'#667085'}},
    xAxis:{type:'category',data:names,...AXIS},
    yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
    series:[
     {name:dPrev.slice(0,7),type:'bar',data:names.map(k=>val(k,dPrev)),itemStyle:{color:'#dfe6f0'},barWidth:'35%'},
     {name:dNow.slice(0,7),type:'bar',data:names.map(k=>val(k,dNow)),itemStyle:{color:p=>p.value>4?RED:'#93a5c4'},barWidth:'35%',
      label:{show:true,position:'top',fontSize:9,color:'#667085',formatter:p=>p.value}},
     {name:'4%阈值',type:'line',data:names.map(()=>4),symbol:'none',lineStyle:{type:'dashed',color:RED,width:1.2},itemStyle:{color:RED}}]});
})();
// ③ 油价
(function(){
  if(!D.wti||!D.wti.length)return;
  mk('ch_oil',{xAxis:{type:'category',data:D.wti.map(p=>p[0]),...AXIS},
    yAxis:{type:'value',name:'美元/桶',...AXIS},
    series:[{name:'WTI原油',type:'line',data:D.wti.map(p=>p[1]),showSymbol:false,
      lineStyle:{width:2.2,color:'#c47f17'},itemStyle:{color:'#c47f17'},areaStyle:{opacity:.07,color:'#c47f17'}}]});
})();
// ③ 铜(AI基建)
(function(){
  if(!D.copper||!D.copper.length)return;
  mk('ch_copper',{xAxis:{type:'category',data:D.copper.map(p=>p[0]),...AXIS},
    yAxis:{type:'value',name:'美元/吨',...AXIS},
    series:[{name:'LME铜',type:'line',data:D.copper.map(p=>p[1]),showSymbol:false,
      lineStyle:{width:2.2,color:'#b87333'},itemStyle:{color:'#b87333'},areaStyle:{opacity:.07,color:'#b87333'}}]});
})();
// ② 非农3M + 失业率
mk('ch_nfp',{legend:{top:0,textStyle:{color:'#667085'}},
  xAxis:[{type:'category',data:D.nfp_3m.map(p=>p[0]),...AXIS},
         {type:'category',data:D.unrate.map(p=>p[0]),show:false}],
  yAxis:[{type:'value',name:'万人',...AXIS},{type:'value',name:'%',min:2,max:8,...AXIS,splitLine:{show:false}}],
  series:[
   {name:'新增非农(单月)',type:'bar',data:D.nfp_m.map(p=>p[1]/10),xAxisIndex:0,yAxisIndex:0,itemStyle:{color:'#dfe6f0'},barWidth:'60%'},
   {name:'3M平均新增',type:'bar',data:D.nfp_3m.map(p=>p[1]/10),xAxisIndex:0,yAxisIndex:0,itemStyle:{color:BLUE},barWidth:'35%'},
   {name:'失业率(右)',type:'line',data:D.unrate.map(p=>p[1]),xAxisIndex:1,yAxisIndex:1,showSymbol:false,lineStyle:{width:2.2,color:RED},itemStyle:{color:RED}}]});
// ② 薪资 + JOLTS
mk('ch_wage',{legend:{top:0,textStyle:{color:'#667085'}},
  xAxis:[{type:'category',data:D.ahe_yoy.map(p=>p[0]),...AXIS},
         {type:'category',data:D.jolts.map(p=>p[0]),show:false}],
  yAxis:[{type:'value',name:'%',...AXIS},{type:'value',name:'千人',...AXIS,splitLine:{show:false}}],
  series:[
   {name:'平均时薪同比',type:'line',data:D.ahe_yoy.map(p=>p[1]),xAxisIndex:0,yAxisIndex:0,showSymbol:false,lineStyle:{width:2.2,color:PURPLE},itemStyle:{color:PURPLE}},
   {name:'JOLTS职位空缺(右)',type:'line',data:D.jolts.map(p=>p[1]),xAxisIndex:1,yAxisIndex:1,showSymbol:false,lineStyle:{width:1.8,color:AMBER},itemStyle:{color:AMBER},areaStyle:{opacity:.06,color:AMBER}}]});
// ③ 零售
mk('ch_retail',{xAxis:{type:'category',data:D.retail_yoy.map(p=>p[0]),...AXIS},
  yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
  series:[{name:'零售销售同比',type:'bar',data:D.retail_yoy.map(p=>p[1]),
    itemStyle:{color:p=>p.value>=0?RED:GREEN}}]});
// ⑥ 实际GDP同比
(function(){
  if(!D.gdpyoy||!D.gdpyoy.length)return;
  mk('ch_gdp',{xAxis:{type:'category',data:D.gdpyoy.map(p=>p[0]),...AXIS},
    yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
    series:[{name:'实际GDP当季同比',type:'bar',data:D.gdpyoy.map(p=>p[1]),
      itemStyle:{color:p=>p.value>=0?RED:GREEN}}]});
})();
// ⑤ NFCI 金融条件
(function(){
  if(!D.nfci||!D.nfci.length)return;
  mk('ch_nfci',{xAxis:{type:'category',data:D.nfci.map(p=>p[0]),...AXIS},
    yAxis:{type:'value',name:'(负=宽松)',...AXIS},
    series:[{name:'NFCI全国金融状况指数',type:'line',data:D.nfci.map(p=>p[1]),showSymbol:false,
      lineStyle:{width:2.4,color:PURPLE},itemStyle:{color:PURPLE},areaStyle:{opacity:.07,color:PURPLE}}]});
})();
// ④ 鹰鸽
(function(){
  const S=(D.hawkdove.speeches)||[];
  if(!S.length)return;
  mk('ch_hawk',{xAxis:{type:'category',data:S.map(s=>s.date.slice(5)),...AXIS,axisLabel:{rotate:30,color:'#667085',fontSize:10}},
    yAxis:{type:'value',name:'每千词净鹰派',...AXIS},
    series:[{name:'演讲鹰鸽得分',type:'bar',data:S.map(s=>s.score),
      itemStyle:{color:p=>p.value>=0?RED:GREEN},label:{show:true,position:'top',fontSize:9,color:'#667085',formatter:p=>p.value}}]});
})();
// ⑥ 名义利率
mk('ch_nom',{legend:{top:0,textStyle:{color:'#667085'}},
  xAxis:{type:'category',data:D.dgs2.map(p=>p[0]),...AXIS},
  yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
  series:[
   {name:'美债10Y',type:'line',data:D.dgs10,showSymbol:false,lineStyle:{width:2.4,color:BLUE},itemStyle:{color:BLUE}},
   {name:'美债2Y',type:'line',data:D.dgs2,showSymbol:false,lineStyle:{width:2,color:AMBER},itemStyle:{color:AMBER}},
   {name:'10Y-2Y',type:'line',data:D.t10y2y,showSymbol:false,lineStyle:{width:1.2,type:'dashed',color:GREY},itemStyle:{color:GREY}}]});
// ⑥ 拆分
mk('ch_split',{legend:{top:0,textStyle:{color:'#667085'}},
  xAxis:{type:'category',data:D.dfii10.map(p=>p[0]),...AXIS},
  yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
  series:[
   {name:'10Y实际利率(TIPS)',type:'line',data:D.dfii10,showSymbol:false,lineStyle:{width:2.2,color:RED},itemStyle:{color:RED}},
   {name:'10Y盈亏平衡通胀',type:'line',data:D.t10yie,showSymbol:false,lineStyle:{width:1.8,color:AMBER},itemStyle:{color:AMBER}},
   {name:'期限溢价(Kim-Wright)',type:'line',data:D.term_prem,showSymbol:false,lineStyle:{width:1.8,color:PURPLE},itemStyle:{color:PURPLE}},
   {name:'5Y5Y通胀预期',type:'line',data:D.t5yifr,showSymbol:false,lineStyle:{width:1.2,type:'dotted',color:GREY},itemStyle:{color:GREY}}]});
// ⑦ 资产
(function(){
  const norm=pts=>{const b=pts.length?pts[0][1]:1;return pts.map(p=>[p[0],+((p[1]/b-1)*100).toFixed(2)])};
  mk('ch_assets',{legend:{top:0,textStyle:{color:'#667085'}},
    xAxis:{type:'category',data:(D.gold||[]).map(p=>p[0]),...AXIS},
    yAxis:{type:'value',...AXIS,axisLabel:{formatter:'{value}%'}},
    series:[
     {name:'黄金',type:'line',data:norm(D.gold),showSymbol:false,lineStyle:{width:2.2,color:AMBER},itemStyle:{color:AMBER}},
     {name:'标普500',type:'line',data:norm(D.spx),showSymbol:false,lineStyle:{width:2.2,color:BLUE},itemStyle:{color:BLUE}},
     {name:'美元指数',type:'line',data:norm(D.dxy),showSymbol:false,lineStyle:{width:1.6,color:PURPLE},itemStyle:{color:PURPLE}},
     {name:'VIX',type:'line',data:norm(D.vix),showSymbol:false,lineStyle:{width:1.2,type:'dotted',color:GREY},itemStyle:{color:GREY}}]});
})();

// 结论条
const SET=(id,html)=>{const el=document.getElementById(id);if(el)el.innerHTML=html;};
__CONCL__
SET('gdpnow_v', D.gdpnow!=null?D.gdpnow:'—');
</script>
</body>
</html>"""

# ---- KPI / 结论填充 ----
m0 = meetings[0] if meetings else None
nextmove = '—'
nextdate = '—'
if m0:
    nextdate = m0['meeting']
    if m0['p_hike'] >= 0.85:
        nextmove = f"+{m0['change_bp']:.0f}bp"
    elif m0['p_cut'] >= 0.85:
        nextmove = f"{m0['change_bp']:.0f}bp"
    else:
        nextmove = f"{m0['change_bp']:+.0f}bp?"
tn = f"{abs(taylor_gap)/25:.1f}" if taylor_gap is not None else '—'

gaps = []
if gdpnow is None:
    gaps.append('GDPNow 代理抓取待写入')
if fw.get('error'):
    gaps.append('期货定价: ' + str(fw['error']))
if hd.get('error'):
    gaps.append('演讲RSS: ' + str(hd['error']))
if not gaps:
    gaps = ['无重大缺口（月度序列以各自最新发布值为准）']

repl = {
    '__ECHARTS__': ECHARTS,
    '__PAYLOAD__': PAYLOAD,
    '__CUTOFF__': DATA['meta'].get('cutoff') or '—',
    '__FETCHED__': DATA['meta'].get('fetched_at', ''),
    '__POLICY__': f'{POLICY_RATE:.2f}',
    '__TAYLOR__': f'{taylor:.2f}' if taylor else '—',
    '__TGAP__': f'{taylor_gap:+d}' if taylor_gap is not None else '—',
    '__TN__': tn,
    '__NEXTMOVE__': nextmove,
    '__NEXTDATE__': nextdate,
    '__COREPCE__': f'{core_pce:.2f}' if core_pce else '—',
    '__COREPCEP__': f'{core_pce_p:.2f}' if core_pce_p else '—',
    '__TRIM__': f'{trim_pce:.2f}' if trim_pce else '—',
    '__UNRATE__': SF(un, 2),
    '__NFP3M__': SF(pay_3m_last),
    '__DIFF4__': str(diff_4) if diff_4 is not None else '—',
    '__DIFFASOF__': (diff_asof[:7] if diff_asof else '—'),
    '__D10__': SF(d10, 2),
    '__RI__': SF(ri, 2),
    '__BE__': SF(be, 2),
    '__TP__': SF(tp, 2),
    '__FW_METHOD__': fw.get('method', ''),
    '__FW_ASOF__': fw.get('asof') or '—',
    '__GAPS__': '；'.join(gaps),
}
html = HTML
for k, v in repl.items():
    html = html.replace(k, v)

concl_js_parts = []
for cid, fn in [('c5', concl_fedwatch), ('c6', concl_rates), ('c1', concl_inflation),
                ('c2', concl_employment), ('c8', concl_fincond), ('c3', concl_economy),
                ('c4', concl_hawkdove)]:
    try:
        concl_js_parts.append(f"SET('{cid}', `{fn()}`);")
    except Exception as e:
        concl_js_parts.append(f"SET('{cid}', '本模块生成失败: {str(e)[:60]}');")
concl_js = '\n'.join(concl_js_parts)
html = html.replace('__CONCL__', concl_js)

out = os.path.join(OUT_DIR, 'index.html')
with open(out, 'w', encoding='utf-8') as f:
    f.write(html)
print('built:', out, len(html))
