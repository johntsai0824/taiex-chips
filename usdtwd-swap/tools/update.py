#!/usr/bin/env python3
"""讀 input.json，核對、計算並產生網頁與 Email。用法：python3 usdtwd-swap/tools/update.py"""
import csv, datetime as dt, html, json, pathlib, sys
from zoneinfo import ZoneInfo
H = pathlib.Path(__file__).resolve().parent; ROOT = H.parent; OUT = H / 'out'
T = ['1M', '3M', '6M', '9M', '12M']; DAYS = dict(zip(T, [30, 90, 180, 270, 365]))
URL = 'https://johntsai0824.github.io/taiex-chips/usdtwd-swap/'
I = json.load(open(H / 'input.json', encoding='utf-8'))
hist_path = H / 'history.json'
HIST = json.load(open(hist_path, encoding='utf-8')) if hist_path.exists() else {}
err, warn = [], []
D = lambda s: dt.date.fromisoformat(s)

def metrics(S, d, us, tw, pts):
    F = S + pts / 1000
    swap = -pts / 1000 / S * 360 / d * 100
    imp = (S / F * (1 + tw / 100 * d / 365) - 1) * 360 / d * 100
    return dict(spread=us - tw, swap=swap, imp=imp, basis=(imp - us) * 100)

# ---------- 資料日 ----------
fetched = dt.datetime.strptime(I['fetched_at'], '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('Asia/Taipei'))
asof = I['taifx3']['date']; today = fetched.date()
for k, d in (('即期', I['spot']['date']), ('TAIFX3', asof), ('TAIBOR', I['taibor']['date'])):
    if D(d) > today: err.append(f'{k} 資料日 {d} 晚於今天')
    if d != asof: warn.append(f'{k} 資料日為 {d}，與 TAIFX3 的 {asof} 不同')
if (today - D(asof)).days > 4: warn.append(f'最新資料日 {asof} 距今超過 4 天，請確認是否為連假')
# Swap Points：Bloomberg 境內 NTO 報價，取自 D:\\Claude資料夾\\position update(CSNDF).xlsm 的 Hedge Cost!F14:H20（或 CS成本率資料 內的存值檔），以存檔時間為報價時間
ptp = dt.datetime.strptime(I['points']['saved_at'], '%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo('Asia/Taipei'))
pts_date = ptp.date().isoformat()
if ptp > fetched: err.append(f'Swap Points 檔案存檔時間 {ptp:%Y-%m-%d %H:%M} 晚於抓取時間')
if (fetched - ptp).total_seconds() > 36 * 3600: warn.append(f'Swap Points 檔案最後存檔於 {ptp:%Y/%m/%d %H:%M}，已超過 36 小時，可能不是最新報價')
if pts_date != asof: warn.append(f'Swap Points 檔案存檔日為 {pts_date}，與 TAIFX3 的 {asof} 不同日')

# ---------- 核對 ----------
S = I['spot']['cbc']; us = I['taifx3']['agribank']; tw = I['taibor']['rates']
bid, ask = I['points']['bid'], I['points']['ask']
for name, x in (('TAIFX3', us), ('TAIBOR', tw), ('bid', bid), ('ask', ask)):
    for t in T:
        if not isinstance(x.get(t), (int, float)): err.append(f'{name} 缺 {t}')
# 新聞與機構觀點
MKTS = ['美國貨幣市場', '美國債券市場', '台灣貨幣市場', '台灣債券市場']
NEWS, ANA = I.get('news', []), I.get('analysis', [])
for i, n in enumerate(NEWS):
    miss = [k for k in ('market', 'date', 'title', 'body', 'source', 'url') if not str(n.get(k, '')).strip()]
    if miss: err.append(f'news 第 {i+1} 則缺 {"、".join(miss)}')
    if n.get('market') not in MKTS: err.append(f'news 第 {i+1} 則 market「{n.get("market")}」不在四個分類內')
    if not str(n.get('url', '')).startswith('https://'): err.append(f'news 第 {i+1} 則網址不是 https')
    if n.get('impact') and not n['impact'].rstrip().endswith('（推論）'): err.append(f'news 第 {i+1} 則 impact 句尾要加「（推論）」')
for m in MKTS:
    if not any(n.get('market') == m for n in NEWS): err.append(f'news 缺「{m}」')
for i, x in enumerate(ANA):
    miss = [k for k in ('inst', 'market', 'date', 'view', 'source', 'url') if not str(x.get(k, '')).strip()]
    if miss: err.append(f'analysis 第 {i+1} 則缺 {"、".join(miss)}')
    if not str(x.get('url', '')).startswith('https://'): err.append(f'analysis 第 {i+1} 則網址不是 https')
if not 2 <= len(ANA) <= 6: err.append('analysis 應有 2–6 則機構觀點')
if err: sys.exit('檢查未通過：\n- ' + '\n- '.join(err))
if abs(S / I['spot']['yahoo'] - 1) > 0.01: err.append(f'即期 {S} 與 Yahoo {I["spot"]["yahoo"]} 相差逾 1%')
for t in ('1M', '3M', '6M'):
    if abs(us[t] - I['taifx3']['chb'][t]) > 0.0051: err.append(f'TAIFX3 {t}：農金庫 {us[t]} 與彰銀 {I["taifx3"]["chb"][t]} 不符')
for t in T:
    if not 0 < us[t] < 12: err.append(f'TAIFX3 {t} 超出合理範圍')
    if not 0 < tw[t] < 6: err.append(f'TAIBOR {t} 超出合理範圍')
    if not bid[t] <= ask[t]: err.append(f'Swap Points {t} 買價高於賣價')
    if ask[t] - bid[t] > 0.1: err.append(f'Swap Points {t} 價差過大')
if [tw[t] for t in T] != sorted(tw[t] for t in T): warn.append('TAIBOR 未隨天期遞增，請確認天期沒有錯位')
pts = {t: round((bid[t] + ask[t]) / 2 * 1000, 2) for t in T}
R = {t: metrics(S, DAYS[t], us[t], tw[t], pts[t]) for t in T}
for t in T:
    if abs(R[t]['basis']) > 200: err.append(f'{t} Basis {R[t]["basis"]:.0f} bp 異常')
# 與前一筆比較
prev_key = max((k for k in HIST if k < asof), default=None); prev = HIST.get(prev_key)
if prev:
    J = []
    if abs(S - prev['spot']) > 0.6: J.append(f'即期 {prev["spot"]}→{S}')
    for t in T:
        a = prev['rows'][t]
        if abs(us[t] - a['us']) > 0.35: J.append(f'TAIFX3 {t} {a["us"]}→{us[t]}')
        if abs(tw[t] - a['tw']) > 0.15: J.append(f'TAIBOR {t} {a["tw"]}→{tw[t]}')
        if abs(R[t]['swap'] - a['swap']) > 0.6: J.append(f'Swap Rate {t} {a["swap"]:.2f}→{R[t]["swap"]:.2f}')
    if J and not I.get('confirmed_jumps'): err.append('單日變動過大，請重新核對來源；確認無誤後在 confirmed_jumps 寫明依據：' + '、'.join(J))
    elif J: warn.append('單日變動較大：' + '、'.join(J))
    if all(abs(pts[t] - prev['rows'][t]['pts']) < 0.01 for t in T): warn.append('Swap Points 與前一筆完全相同，可能尚未更新')
if err: sys.exit('檢查未通過：\n- ' + '\n- '.join(err))

# ---------- 歷史 ----------
HIST[asof] = dict(spot=S, points_date=pts_date, rows={t: dict(us=us[t], tw=tw[t], pts=pts[t], **{k: round(v, 4) for k, v in R[t].items()}) for t in T})
json.dump(dict(sorted(HIST.items())), open(hist_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
with open(ROOT / 'history.csv', 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f); w.writerow(['資料日', '天期', '即期', 'TAIFX3', 'TAIBOR', '美台利差', 'Swap Points', 'Swap Points 日期', 'Swap Rate', '換匯隱含美元利率', 'Basis(bp)'])
    for k in sorted(HIST):
        for t in T:
            a = HIST[k]['rows'][t]; w.writerow([k, t, HIST[k]['spot'], a['us'], a['tw'], round(a['spread'], 4), a['pts'], HIST[k]['points_date'], a['swap'], a['imp'], round(a['basis'], 1)])

# ---------- 網頁 ----------
sl = lambda d: d.replace('-', '/')
pt_txt = f'{sl(pts_date)} {ptp:%H:%M}（檔案存檔時間）'
SRC = [
 dict(item='即期匯率 USD/TWD', date=sl(I['spot']['date']), check=f'與 Yahoo 報價 {I["spot"]["yahoo"]:.3f} 相差在 1% 內', freq='每營業日 16:00–17:00', note='央行公布之銀行間收盤匯率，原始來源為台北外匯經紀公司。', site='中央銀行', url='https://www.cbc.gov.tw/tw/lp-645-1.html'),
 dict(item='TAIFX3 美元拆款利率', date=sl(asof), check='1M–6M 與彰化銀行公布值一致；9M、12M 為單一來源', freq='每營業日 09:30', note='台北外匯經紀公司 09:00 盤次 offer rate，由農業金庫轉載。', site='全國農業金庫', url='https://www.agribank.com.tw/Taifx?itemid=1&mid=324'),
 dict(item='TAIBOR 定盤利率', date=sl(I['taibor']['date']), check='取自' + I['taibor']['source'], freq='每營業日 11:30', note='銀行公會金融業拆款中心定盤，ACT/365。', site='銀行公會', url='https://www.ba.org.tw/taiborDaily/index'),
 dict(item='Swap Points', date=pt_txt, check='Bid／Ask 中價；境內 NTO 報價，為檔案最後存檔時的 Bloomberg 值', freq='依檔案存檔', note='Bloomberg NTO1M～NTO12M Curncy（PX_BID／PX_ASK），單位 TWD；來源：' + I['points'].get('source', 'position update(CSNDF).xlsm Hedge Cost!F14:H20') + '。', site='Bloomberg（內部檔案）', url='')]
P = dict(asof=sl(asof), spot=S, rows=[dict(tenor=t, days=DAYS[t], usRate=us[t], twRate=tw[t], swapPoints=pts[t]) for t in T],
 text=dict(asof=sl(asof), updated=f'{fetched:%Y/%m/%d %H:%M}', spot_date=sl(I['spot']['date']), outlook_date=I['outlook']['date'], outlook_headline=I['outlook']['headline']),
 sources=SRC, warnings=warn, news=NEWS, analysis=ANA)
blob = json.dumps(P, ensure_ascii=False).replace('<', '\\u003c')
page = (H / 'template.html').read_text(encoding='utf-8'); assert page.count('/*__DATA__*/null') == 1
(ROOT / 'index.html').write_text(page.replace('/*__DATA__*/null', blob), encoding='utf-8')

# ---------- Email ----------
OUT.mkdir(exist_ok=True); e = html.escape
def chg(t, k, sc=100):
    return '–' if not prev else f'{(dict(us=us[t], tw=tw[t], **R[t])[k] - prev["rows"][t][k]) * sc:+.0f}'
c = 'padding:6px 10px;border-bottom:1px solid #E2E8F0;text-align:right;font-size:13px'
rows = ''.join(f'<tr><td style="{c};text-align:left"><b>{t}</b></td><td style="{c}">{us[t]:.3f}</td><td style="{c}">{tw[t]:.3f}</td><td style="{c}">{R[t]["spread"]:.3f}</td><td style="{c}">{pts[t]:g}</td><td style="{c};color:#DC2626"><b>{R[t]["swap"]:.3f}</b></td><td style="{c}">{chg(t,"swap")}</td><td style="{c}">{R[t]["imp"]:.3f}</td><td style="{c}">{R[t]["basis"]:+.0f}</td></tr>' for t in T)
th = ''.join(f'<th style="{c};background:#F1F5F9;font-size:12px">{x}</th>' for x in ('天期', 'TAIFX3 %', 'TAIBOR %', '利差 %', 'Swap Points', 'Swap Rate %', '日變動 bp', '隱含美元 %', 'Basis bp'))
lead = f'3M Swap Rate {R["3M"]["swap"]:.2f}%（美台利差 {R["3M"]["spread"]:.2f}%），12M {R["12M"]["swap"]:.2f}%（利差 {R["12M"]["spread"]:.2f}%），即期 {S:.3f}。'
W = ''.join(f'<li>{e(x)}</li>' for x in warn)
def nli(n):
    imp = f'<br><span style="color:#334155">研判：{e(n["impact"])}</span>' if n.get('impact') else ''
    return f'<li style="margin-bottom:6px"><b>{e(n["date"])} {e(n["title"])}</b><br>{e(n["body"])}{imp} <a href="{e(n["url"])}">{e(n["source"])}</a></li>'
N = ''.join(f'<p style="font-size:13px;margin:10px 0 2px;color:#DC2626"><b>{m}</b></p><ul style="font-size:13px;line-height:1.6;margin-top:0">' + ''.join(nli(n) for n in NEWS if n['market'] == m) + '</ul>' for m in MKTS)
A = ''.join(f'<li style="margin-bottom:6px"><b>{e(x["inst"])}</b>（{e(x["market"])}，{e(x["date"])}）：{e(x["view"])} <a href="{e(x["url"])}">{e(x["source"])}</a></li>' for x in ANA)
(OUT / 'email.html').write_text(f'''<div style="font-family:'Microsoft JhengHei',Arial,sans-serif;color:#0F172A;max-width:760px">
<h2 style="font-size:18px;border-left:5px solid #DC2626;padding-left:10px">USDTWD Swap Rate 與美台利差｜資料日 {sl(asof)}</h2>
<p style="font-size:14px">{e(lead)}</p>
<table style="border-collapse:collapse;width:100%"><tr>{th}</tr>{rows}</table>
<p style="font-size:12px;color:#64748B">Basis＝換匯隱含美元利率 − TAIFX3；正值表示經換匯取得美元較拆款貴。日變動為較前一資料日{f"（{sl(prev_key)}）" if prev_key else "（首次紀錄，尚無前值）"}。Swap Points 為 Bloomberg 境內 NTO 報價的 Bid／Ask 中價，取自內部檔案最後存檔時的數值。</p>
{f'<p style="font-size:13px"><b>注意</b></p><ul style="font-size:13px">{W}</ul>' if W else ''}
<p style="font-size:15px;margin-top:18px"><b>美國與台灣貨幣市場、債券市場新聞</b></p>{N}
<p style="font-size:15px;margin-top:18px"><b>金融機構觀點</b></p><ul style="font-size:13px;line-height:1.6">{A}</ul>
<p style="font-size:12px;color:#64748B">研判為本報告推論，非原始來源觀點。</p>
<p style="font-size:14px"><a href="{URL}">開啟互動網頁</a>　·　<a href="https://claude.ai/artifact/5nPVcpAWJTBotqgTKKDBBv">立即更新（按鈕頁）</a></p></div>''', encoding='utf-8')
(OUT / 'subject.txt').write_text(f'USDTWD Swap Rate 日報 {sl(asof)}：3M {R["3M"]["swap"]:.2f}%、12M {R["12M"]["swap"]:.2f}%', encoding='utf-8')
print(lead)
for t in T: print(t, f'利差 {R[t]["spread"]:.3f} swap {R[t]["swap"]:.3f} 隱含美元 {R[t]["imp"]:.3f} basis {R[t]["basis"]:+.0f}bp 日變動 {chg(t,"swap")}bp')
print('注意：', warn or '無')
