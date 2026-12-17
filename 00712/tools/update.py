#!/usr/bin/env python3
"""00712 每日更新。用法: python3 update.py   (讀 input.json 與 state.json)
通過檢查才輸出: ../index.html、out/*.json(儀表板資料)、out/email.html、out/subject.txt，並更新 state.json。"""
import json,math,os,sys
from datetime import date
os.chdir(os.path.dirname(os.path.abspath(__file__)))
I=json.load(open('input.json'));S=json.load(open('state.json'))
def die(m): sys.exit('檢查未通過: '+m)
R=lambda v,n:round(v,n)
def md(d): return f'{int(d[5:7])}/{int(d[8:10])}'
tw,us,F=I['tw_date'],I['us_date'],I['fund']
if not F['date']<=us<tw: die(f"日期順序 fund {F['date']} us {us} tw {tw}")
if (date.fromisoformat(tw)-date.fromisoformat(us)).days>5: die('美股資料過舊')
S['names'].update(I.get('new_names',{}));S['dividends'].update(I.get('dividends',{}))
# --- 持股檢查 ---
H=F['holdings'];tot=0
for s,q,mv,p in H:
    if s not in S['names']: die(f'{s} 缺少名稱與類型，請填 new_names')
    if abs(q*p*F['fx']-mv)/mv>5e-4: die(f'{s} 股數×價格×匯率 與市值不符')
    if s not in I['us_close'] or s not in I['us_prev_close']: die(f'{s} 缺少收盤價')
    tot+=mv
if abs(tot-F['stock_value'])>5e3: die(f"市值加總 {tot} 與公告 {F['stock_value']} 不符")
# --- 收盤價檢查 ---
days=sorted(d for d in S['us_close'] if d<us)
if not days: die('state 沒有前一日')
pv=days[-1];prev=S['us_close'][pv]
for s,*_ in H:
    a,b=I['us_prev_close'][s],I['us_close'][s]
    if s in prev and abs(prev[s]-a)/a>.006: die(f'{s} 前一日收盤 {a} 與歷史 {pv} 的 {prev[s]} 不符；若中間缺交易日請補 state，若為分割請調整歷史')
    if abs(b/a-1)>.35: die(f'{s} 單日變動過大 {b/a-1:.1%}，請覆核')
    if F['date']==pv and abs(a-dict((h[0],h[3]) for h in H)[s])/a>.006: die(f'{s} 前收與投信計價不符')
for s,*_ in H:
    if s not in prev:
        prev[s]=I['us_prev_close'][s]
S['us_close'][us]=dict(I['us_close']);S['fx'][us]=I['fx_us_date']
for d,v in I['etf_update'].items(): S['etf'][d]=v
for l in S['pred_log']:
    if S['etf'].get(l['date'],{}).get('o'): l['open']=S['etf'][l['date']]['o']
# --- 當日報酬 ---
wt={s:mv/F['nav']*100 for s,q,mv,p in H};W=sum(wt.values())
rows=[]
for s,q,mv,p in H:
    a,b=I['us_prev_close'][s],I['us_close'][s];r=b/a-1
    rows.append(dict(sym=s,name=S['names'][s]['name'],cat=S['names'][s]['cat'],shares=q,weight=R(wt[s],3),p0=a,p1=b,ret=R(r*100,2),contrib=R(wt[s]*r,3)))
rows.sort(key=lambda r:-r['weight'])
def pret(i,ds):
    a,b=S['us_close'][ds[i-1]],S['us_close'][ds[i]]
    k=[s for s in wt if s in a and s in b];w=sum(wt[s] for s in k)
    return sum(wt[s]*(b[s]/a[s]-1) for s in k)/w*100
ds=sorted(S['us_close']);ur={ds[i]:pret(i,ds) for i in range(1,len(ds))}
port=ur[us]
# --- 歷史對照 ---
fd=sorted(S['fx']);td=sorted(d for d in S['etf'] if d<tw);hist=[]
for i in range(1,len(td)):
    P,D=td[i-1],td[i];e,p=S['etf'][D],S['etf'][P]
    if D<=ds[1] or not e.get('c') or not p.get('c'): continue
    ss=[u for u in ur if P<=u<D];g=1
    for u in ss:g*=1+ur[u]/100
    f1=[k for k in fd if k<D];f0=[k for k in fd if k<P] or fd[:1]
    rf=S['fx'][f1[-1]]/S['fx'][f0[-1]];rt=(g*rf-1)*100;dv=S['dividends'].get(D,0)
    et=((e['c']+dv)/p['c']-1)*100;og=((e['o']+dv)/p['c']-1)*100
    hist.append((D,ss,et,rt,og))
if len(hist)<15: die('歷史樣本不足')
hist=hist[-60:]
def reg(x,y):
    n=len(x);mx=sum(x)/n;my=sum(y)/n;sx=sum((a-mx)**2 for a in x);sy=sum((b-my)**2 for b in y);xy=sum((a-mx)*(b-my) for a,b in zip(x,y))
    b=xy/sx;a=my-b*mx;return a,b,xy/math.sqrt(sx*sy),math.sqrt(sum((q-a-b*p)**2 for p,q in zip(x,y))/(n-2))
x=[h[3] for h in hist];ro=reg(x,[h[4] for h in hist]);rc=reg(x,[h[2] for h in hist])
# --- 淨值與開盤估計 ---
last=td[-1];close=S['etf'][last].get('c')
if not close: die(f'缺 {last} ETF 收盤價')
if (date.fromisoformat(tw)-date.fromisoformat(last)).days>12: die('ETF 收盤價過舊')
div=S['dividends'].get(tw,0)
divnav=sum(v for d,v in S['dividends'].items() if F['date']<d<=tw)
oth=F['nav']-F['stock_value'];usd=sum(q*I['us_close'][s] for s,q,mv,p in H);fxn=I['fx_now']
if not .9<fxn/F['fx']<1.1: die('匯率異常')
nc=(usd*fxn+oth)/F['units'];nx=nc-divnav
ss=[u for u in ur if last<=u<tw];g=1
for u in ss:g*=1+ur[u]/100
f0=[k for k in fd if k<last];ptw=(g*fxn/S['fx'][f0[-1]]-1)*100
ref=close-div;pc=ro[0]+ro[1]*ptw;pred=ref*(1+pc/100);se=ro[3]*ref/100
pn=I.get('price_now') or {};price=pn.get('price') or R(ref,2)
kind=pn.get('kind') or ('昨收扣除今日配息' if div else '前一日收盤價');ptime=pn.get('time') or md(last)
m=sum(ur.values())/len(ur);sd=math.sqrt(sum((v-m)**2 for v in ur.values())/(len(ur)-1));m20=sd*math.sqrt(20)
S['pred_log']=[l for l in S['pred_log'] if l['date']!=tw]+[dict(date=tw,pred=R(pred,2),lo=R(pred-2*se,2),hi=R(pred+2*se,2),open=S['etf'].get(tw,{}).get('o'))]
chk=[l for l in S['pred_log'] if l.get('open')];k=chk[-1] if chk else None
t3=rows[:3]
sm=dict(tw=md(tw),us=md(us),prev=md(pv),fund=md(F['date']),last=md(last),n=len(rows),port=R(port,2),port_twd=R(ptw,2),weight_sum=R(W,2),
 down=sum(r['ret']<0 for r in rows),up=sum(r['ret']>0 for r in rows),top3_names='、'.join(r['sym'] for r in t3),top3=R(sum(r['contrib'] for r in t3),2),top3_w=R(sum(r['weight'] for r in t3),1),
 nav_off=R(F['nav']/F['units'],2),nav_cum=R(nc,2),nav_ex=R(nx,3),div=div,div_nav=divnav,close=close,ref=R(ref,3),pred=R(pred,2),lo=R(pred-2*se,2),hi=R(pred+2*se,2),pred_chg=R(pc,2),
 fx=fxn,stock_usd=usd,other=oth,units=F['units'],corr=R(rc[2],2),corr_open=R(ro[2],2),beta=R(ro[1],2),avg_abs=R(sum(abs(h[2]-h[3]) for h in hist)/len(hist),2),days=len(hist),sd=R(sd,2),
 price=price,price_time=ptime,price_kind=kind,prem=R((price/nx-1)*100,2),macro=I['macro'],
 chk_open=k['open'] if k else None,chk_text=(f"{md(k['date'])} 預估 {k['pred']:.2f} 元（區間 {k['lo']:.2f}–{k['hi']:.2f}），實際開 {k['open']:.2f} 元" if k else '尚無紀錄'))
up=[r for r in sorted(rows,key=lambda r:-r['ret']) if r['ret']>=0][:5];dn=[r for r in sorted(rows,key=lambda r:r['ret']) if r['ret']<0][:5]
mv=[]
for side,l in(('up',up),('down',dn)):
    for i,r in enumerate(l):
        w=I['reasons'].get(r['sym'])
        if not w or len(w)!=2: die(f"{r['sym']} 缺漲跌原因 (名單 up={[q['sym'] for q in up]} down={[q['sym'] for q in dn]})")
        mv.append(dict(side=side,rank=i+1,sym=r['sym'],name=r['name'],weight=r['weight'],ret=r['ret'],contrib=r['contrib'],event=w[0],why=w[1]))
ce=cp=1;daily=[]
for D,ss_,et,rt,og in hist[-30:]:
    ce*=1+et/100;cp*=1+rt/100
    daily.append(dict(date=D,us='、'.join(md(u) for u in ss_) or '休市',etf=R(et,2),port=R(rt,2),open_gap=R(og,2),cum_etf=R((ce-1)*100,2),cum_port=R((cp-1)*100,2)))
sc=[dict(name=n,cond=c,move=R(v,1),nav=R(nx*(1+v/100),2)) for n,c,v in zip(('偏多','中性','偏空'),I['scenario'],(m20,0.0,-m20))]
D=dict(holdings=rows,daily=daily,summary=[sm],movers=mv,scenario=sc,signals=[dict(text=t) for t in I['signals']])
# --- 輸出 ---
os.makedirs('out',exist_ok=True);code=open('update.py').read()
src=dict(holdings='復華投信持股、Yahoo Finance 收盤價',daily='Yahoo Finance 收盤價與匯率',summary='復華投信、Yahoo Finance、臺灣證券交易所',movers='漲跌為計算值；原因整理自新聞與行情',scenario='日報酬標準差 × √20；條件為人工設定',signals='公開新聞與公司公告')
for n,v in D.items(): json.dump(dict(rows=v,meta=[dict(label='update.py',value=code,type='code',lang='python'),dict(label='輸入',value=src[n])]),open(f'out/{n}.json','w'),ensure_ascii=False)
f=open('page.html').read();i=f.rindex('<script>');L=open('shell.html').read()
open('../index.html','w').write(L.replace('%%BODY%%',f[:i].split('<meta name="dash-form" content="dashboard">\n',1)[1]).replace('%%DATA%%',json.dumps(D,ensure_ascii=False).replace('</','<\\/')).replace('%%SCRIPT%%',f[i:]))
for key,keep in(('us_close',61),('fx',75),('etf',62)):
    for d in sorted(S[key])[:-keep]: del S[key][d]
S['pred_log']=S['pred_log'][-60:]
json.dump(S,open('state.json','w'),ensure_ascii=False,indent=0)
sg=lambda v,n=2:('+' if v>0 else '−' if v<0 else '')+f'{abs(v):.{n}f}'
from html import escape as e
c='color:#b3202a;font-weight:bold';g_='color:#62676c;font-weight:bold'
def kv(a,b,n=''): return f'<tr><td style="padding:7px 12px;border-bottom:1px solid #d9dbdd">{e(a)}</td><td style="padding:7px 12px;border-bottom:1px solid #d9dbdd;text-align:right;font-weight:bold">{e(b)}</td><td style="padding:7px 12px;border-bottom:1px solid #d9dbdd;color:#62676c">{e(n)}</td></tr>'
def mt(side): return ''.join(f'<tr><td style="padding:6px 12px;border-bottom:1px solid #d9dbdd">{r["sym"]}</td><td style="padding:6px 12px;border-bottom:1px solid #d9dbdd;text-align:right;{c if r["ret"]>0 else g_}">{sg(r["ret"])}%</td><td style="padding:6px 12px;border-bottom:1px solid #d9dbdd">{e(r["event"])}。{e(r["why"])}</td></tr>' for r in mv if r['side']==side) or '<tr><td style="padding:6px 12px">無</td></tr>'
h3='<h3 style="border-left:4px solid #b3202a;padding-left:9px;margin:22px 0 8px">'
T='<table style="border-collapse:collapse;width:100%;font-size:14px">'
open('out/email.html','w').write(f'''<div style="font-family:'Noto Sans TC','Microsoft JhengHei',sans-serif;color:#24272a;max-width:680px;line-height:1.6">
<div style="border-top:5px solid #b3202a;padding-top:12px"><h2 style="margin:0">00712 盤前估價 {md(tw)}</h2>
<p>美股 {md(us)} 組合加權報酬 <b>{sg(port)}%</b>，預估開盤價 <b>{pred:.2f}</b> 元（區間 {sm["lo"]:.2f}–{sm["hi"]:.2f}）。{f"今日除息 {div} 元，已扣除。" if div else ""}</p></div>
{T}{kv("預估淨值",f"{nx:.2f} 元",f"投信 {sm['fund']} 公告 {sm['nav_off']:.2f} 元")}{kv("比較價格",f"{price:.2f} 元",f"{kind}（{ptime}）")}{kv("比較價格對預估淨值",sg(sm["prem"])+"%","正值為溢價")}{kv("美元兌台幣",f"{fxn:.3f}")}{kv("前次預估檢驗",f"{k['open']:.2f} 元" if k else "—",sm["chk_text"])}</table>
{h3}市場背景</h3><p>{e(I["macro"])}</p>
{h3}上漲前五名</h3>{T}{mt("up")}</table>{h3}下跌前五名</h3>{T}{mt("down")}</table>
{h3}一個月情境（一倍標準差，非預測）</h3>{T}{"".join(kv(s["name"],f"淨值 {s['nav']:.2f}",s["cond"]) for s in sc)}</table>
<p style="margin-top:20px"><a href="https://johntsai0824.github.io/taiex-chips/00712/" style="color:#b3202a;font-weight:bold">開啟完整網頁與套利試算</a></p>
<p style="color:#62676c;font-size:12px">一般市場資訊，並非個人化投資建議。標示「推論」者為依行情判斷，查無公司消息。</p></div>''')
open('out/subject.txt','w').write(f'00712 盤前估價 {tw}：預估開盤 {pred:.2f}，組合 {sg(port)}%')
print(json.dumps({k:v for k,v in sm.items() if k!='macro'},ensure_ascii=False));print('up',[r['sym'] for r in up],'down',[r['sym'] for r in dn])
