"""台股加權指數籌碼資料抓取（證交所、期交所、集保結算所公開資料）。

用法：
    python fetch.py                # 預設抓近 120 個交易日，已抓過的資料走快取
    python fetch.py --days 250     # 抓更長的期間
輸出：cache/ 底下的原始資料快取，以及 data/raw.json 給 build.py 使用。
"""
import argparse
import datetime as dt
import io
import json
import os
import re
import subprocess
import time
from urllib.parse import urlencode

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "cache")
OUT = os.path.join(BASE, "data")
os.makedirs(CACHE, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

JAR = os.path.join(CACHE, ".tdcc_cookies")


def curl(url, data=None, timeout=120, jar=None):
    """以系統 curl 取資料（證交所等網站會擋 python-requests 的連線特徵）。"""
    cmd = ["curl", "-s", "-m", str(timeout)]
    if jar:
        cmd += ["-b", jar, "-c", jar]
    if data is not None:
        cmd += ["-X", "POST", "-d", urlencode(data)]
    r = subprocess.run(cmd + [url], capture_output=True, timeout=timeout + 20)
    if r.returncode != 0:  # 逾時或連線中斷時不要把不完整的資料當成結果
        raise RuntimeError(f"curl exit {r.returncode}: {url}")
    return r.stdout


TWSE_SLEEP = 2.2
TODAY = dt.date.today()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def num(s):
    s = str(s).replace(",", "").replace("%", "").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return None if v != v else v


def cache_get(name):
    p = os.path.join(CACHE, name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


def cache_put(name, data):
    os.makedirs(os.path.dirname(os.path.join(CACHE, name)), exist_ok=True)
    with open(os.path.join(CACHE, name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


# ---------------------------------------------------------------- 證交所
def twse(path, **params):
    """證交所網站會擋 python-requests 的連線特徵，這裡改用系統的 curl 取資料。"""
    url = "https://www.twse.com.tw/rwd/zh/" + path + "?" + urlencode({**params, "response": "json"})
    for i in range(4):
        try:
            out = curl(url, timeout=40)
            time.sleep(TWSE_SLEEP)
            return json.loads(out.decode("utf-8"))
        except Exception as e:  # 被限流時會回 HTML，退避後重試
            log("TWSE retry", path, params, e)
            time.sleep(10 * (i + 1))
    return None


def roc_to_date(s):
    y, m, d = s.split("/")
    return dt.date(int(y) + 1911, int(m), int(d))


def taiex_history(months):
    """加權指數日 OHLC（逐月）。"""
    rows = []
    first = TODAY.replace(day=1)
    for k in range(months - 1, -1, -1):
        y, m = first.year, first.month - k
        while m <= 0:
            y, m = y - 1, m + 12
        key = f"taiex/{y}{m:02d}.json"
        current = (y, m) == (TODAY.year, TODAY.month)
        d = None if current else cache_get(key)
        if d is None:
            j = twse("TAIEX/MI_5MINS_HIST", date=f"{y}{m:02d}01")
            if not j or j.get("stat") != "OK":
                continue
            d = [[roc_to_date(r[0]).isoformat()] + [num(x) for x in r[1:5]] for r in j["data"]]
            cache_put(key, d)
        rows += d
    return rows


def inst_spot(date):
    """三大法人現貨買賣超（元）。"""
    key = f"bfi/{date}.json"
    d = cache_get(key)
    if d is not None:
        return d
    j = twse("fund/BFI82U", type="day", dayDate=date)
    if not j or j.get("stat") != "OK":
        return None
    m = {r[0]: num(r[3]) for r in j["data"]}
    d = {
        "foreign": (m.get("外資及陸資(不含外資自營商)") or 0) + (m.get("外資自營商") or 0),
        "trust": m.get("投信") or 0,
        "dealer": (m.get("自營商(自行買賣)") or 0) + (m.get("自營商(避險)") or 0),
        "dealer_self": m.get("自營商(自行買賣)") or 0,
        "total": m.get("合計") or 0,
    }
    cache_put(key, d)
    return d


def margin_summary(date):
    """融資融券市場總計。"""
    key = f"margin/{date}.json"
    d = cache_get(key)
    if d is not None:
        return d
    j = twse("marginTrading/MI_MARGN", date=date, selectType="MS")
    if not j or j.get("stat") != "OK" or not j.get("tables"):
        return None
    t = {r[0]: r for r in j["tables"][0]["data"]}
    try:
        d = {
            "fin_lots": num(t["融資(交易單位)"][5]),
            "short_lots": num(t["融券(交易單位)"][5]),
            "fin_amt": num(t["融資金額(仟元)"][5]) * 1000,  # 元
        }
    except (KeyError, TypeError):
        return None
    cache_put(key, d)
    return d


def maintenance_ratio(date):
    """大盤融資維持率估算 = Σ(個股融資餘額張數×1000×收盤價) / 融資金額餘額。"""
    key = f"maint/{date}.json"
    d = cache_get(key)
    if d is not None:
        return d
    jm = twse("marginTrading/MI_MARGN", date=date, selectType="ALL")
    jp = twse("afterTrading/MI_INDEX", date=date, type="ALLBUT0999")
    if not jm or jm.get("stat") != "OK" or not jp or jp.get("stat") != "OK":
        return None
    tbl = [t for t in jp["tables"] if "每日收盤行情" in (t.get("title") or "")]
    if not tbl:
        return None
    close = {r[0].strip(): num(r[8]) for r in tbl[0]["data"]}
    fin_amt = num(jm["tables"][0]["data"][2][5]) * 1000
    mv = 0.0
    for r in jm["tables"][1]["data"]:
        c = close.get(r[0].strip())
        bal = num(r[6])
        if c and bal:
            mv += bal * 1000 * c
    d = {"ratio": mv / fin_amt * 100 if fin_amt else None, "fin_mv": mv,
         "closes": {k: v for k, v in close.items() if v and re.fullmatch(r"\d{4}", k)}}
    # 收盤價只保留最新一天就好，舊資料不存以節省空間
    cache_put(key, {"ratio": d["ratio"], "fin_mv": mv})
    names = {r[0].strip(): r[1].strip().rstrip("*") for r in tbl[0]["data"]}
    cache_put("latest_close.json", {"date": date, "closes": d["closes"],
                                    "names": {k: names[k] for k in d["closes"]}})
    return d


# ---------------------------------------------------------------- 期交所
def taifex_csv(path, data):
    for i in range(4):
        try:
            out = curl("https://www.taifex.com.tw/cht/3/" + path, data=data, timeout=180)
            txt = out.decode("cp950", errors="ignore")
            if "," not in txt.splitlines()[0]:
                return pd.DataFrame()
            df = pd.read_csv(io.StringIO(txt), index_col=False, dtype=str)
            df.columns = [c.strip() for c in df.columns]
            time.sleep(1)
            return df.apply(lambda s: s.astype(str).str.strip().replace({"nan": None, "-": None}))
        except Exception as e:
            log("TAIFEX retry", path, e)
            time.sleep(5 * (i + 1))
    return pd.DataFrame()


def month_chunks(start, end):
    cur = start.replace(day=1)
    while cur <= end:
        nxt = (cur + dt.timedelta(days=32)).replace(day=1)
        yield max(cur, start), min(nxt - dt.timedelta(days=1), end)
        cur = nxt


def taifex_monthly(name, path, extra, start, end, keep=None):
    """依月份抓期交所資料；非當月的月份走快取。"""
    frames = []
    for a, b in month_chunks(start, end):
        key = f"taifex/{name}_{a:%Y%m}.json"
        current = (a.year, a.month) == (TODAY.year, TODAY.month)
        rec = None if current else cache_get(key)
        if rec is None:
            df = taifex_csv(path, {**extra, "queryStartDate": f"{a:%Y/%m/01}",
                                   "queryEndDate": f"{min((a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1), TODAY):%Y/%m/%d}"})
            if keep is not None and not df.empty:
                df = df[keep(df)]
            rec = df.to_dict("records")
            if rec and not current:
                cache_put(key, rec)
        frames += rec
    return pd.DataFrame(frames)


def fut_inst(start, end, cid):
    df = taifex_monthly(f"inst_{cid}", "futContractsDateDown", {"commodityId": cid}, start, end)
    out = {}
    who = {"外資及陸資": "foreign", "外資": "foreign", "投信": "trust", "自營商": "dealer"}
    for _, r in df.iterrows():
        k = who.get(r["身份別"])
        if not k:
            continue
        d = dt.datetime.strptime(r["日期"], "%Y/%m/%d").date().isoformat()
        if not any(num(r[c]) for c in ("多方未平倉口數", "空方未平倉口數")):
            continue  # 當日盤後資料尚未完整公布
        o = out.setdefault(d, {})
        o[k + "_oi"] = num(r["多空未平倉口數淨額"])
        o[k + "_oi_amt"] = num(r["多空未平倉契約金額淨額(千元)"]) * 1000
        o[k + "_trade"] = num(r["多空交易口數淨額"])
    return out


def fut_daily(start, end, cid):
    df = taifex_monthly(f"daily_{cid}", "futDataDown", {"down_type": "1", "commodity_id": cid}, start, end)
    out = {}
    if df.empty:
        return out
    df = df[df["交易時段"] == "一般"]
    for d, g in df.groupby("交易日期"):
        iso = dt.datetime.strptime(d, "%Y/%m/%d").date().isoformat()
        monthly = g[g["到期月份(週別)"].str.fullmatch(r"\d{6}")]
        near = monthly.sort_values("到期月份(週別)").iloc[0] if len(monthly) else None
        oi = sum(num(x) or 0 for x in g["未沖銷契約數"] if x)
        out[iso] = {"oi": oi}
        if near is not None:
            out[iso].update(close=num(near["收盤價"]), settle=num(near["結算價"]),
                            month=near["到期月份(週別)"])
    return out


def large_trader(start, end):
    df = taifex_monthly("large", "largeTraderFutDown", {}, start, end,
                        keep=lambda d: d["商品(契約)"] == "TX")
    out = {}
    if df.empty:
        return out
    df = df[(df["商品(契約)"] == "TX") & (df["到期月份(週別)"] == "999999")]
    for _, r in df.iterrows():
        iso = dt.datetime.strptime(r["日期"], "%Y/%m/%d").date().isoformat()
        o = out.setdefault(iso, {})
        p = "all" if r["交易人類別"] == "0" else "inst"
        o[p + "_top5"] = num(r["前五大交易人買方"]) - num(r["前五大交易人賣方"])
        o[p + "_top10"] = num(r["前十大交易人買方"]) - num(r["前十大交易人賣方"])
        o["market_oi"] = num(r["全市場未沖銷部位數"])
    return out


def pc_ratio(start, end):
    df = taifex_monthly("pcr", "pcRatioDown", {}, start, end)
    out = {}
    for _, r in df.iterrows():
        iso = dt.datetime.strptime(r["日期"], "%Y/%m/%d").date().isoformat()
        out[iso] = {"pc_vol": num(r["買賣權成交量比率%"]), "pc_oi": num(r["買賣權未平倉量比率%"])}
    return out


# ---------------------------------------------------------------- 集保結算所
TDCC_URL = "https://www.tdcc.com.tw/portal/zh/smWeb/qryStock"


def tdcc_snapshot():
    """全市場最新一週股權分散表（集保開放資料），每週累積一份。"""
    raw = curl("https://opendata.tdcc.com.tw/getOD.ashx?id=1-5", timeout=180)
    df = pd.read_csv(io.StringIO(raw.decode("utf-8-sig")), dtype=str)
    df.columns = ["date", "code", "level", "people", "shares", "pct"]
    df["code"] = df["code"].str.strip()
    week = df["date"].iloc[0]
    df.to_csv(os.path.join(CACHE, f"tdcc_week_{week}.csv"), index=False)
    return week, df


def tdcc_stock_week(code, week):
    """單一個股特定週的股權分散（集保查詢頁），回傳 {級距: 占比%}。"""
    key = f"tdcc/{code}_{week}.json"
    d = cache_get(key)
    if d is not None:
        return d
    for i in range(3):
        try:
            h = curl(TDCC_URL, jar=JAR, timeout=40).decode("utf-8", "ignore")
            tok = re.search(r'name="SYNCHRONIZER_TOKEN" value="([^"]+)', h).group(1)
            fir = re.search(r'name="firDate" value="(\d+)', h).group(1)
            h = curl(TDCC_URL, jar=JAR, timeout=40, data={
                "SYNCHRONIZER_TOKEN": tok, "SYNCHRONIZER_URI": "/portal/zh/smWeb/qryStock",
                "method": "submit", "firDate": fir, "scaDate": week, "sqlMethod": "StockNo",
                "stockNo": code, "stockName": ""}).decode("utf-8", "ignore")
            d = {}
            for row in re.findall(r"<tr>(.*?)</tr>", h, re.S):
                cells = [re.sub("<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
                if len(cells) == 5 and cells[0].isdigit() and int(cells[0]) <= 15:
                    d[cells[0]] = num(cells[4])
            time.sleep(0.6)
            if d:
                cache_put(key, d)
                return d
            return None
        except Exception as e:
            log("TDCC retry", code, week, e)
            time.sleep(5)
    return None


def tdcc_weeks():
    h = curl(TDCC_URL, jar=JAR, timeout=40).decode("utf-8", "ignore")
    return re.findall(r'<option value="(\d{8})"', h)


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120, help="分析期間（交易日）")
    ap.add_argument("--maint-days", type=int, default=60, help="融資維持率估算天數（每天需多抓兩份大表）")
    ap.add_argument("--top", type=int, default=20, help="大戶持股追蹤的權值股檔數")
    ap.add_argument("--weeks", type=int, default=13, help="大戶持股追蹤週數")
    a = ap.parse_args()

    log("加權指數")
    idx = taiex_history(months=a.days // 19 + 2)
    idx = idx[-a.days:]
    dates = [r[0] for r in idx]
    start, end = dt.date.fromisoformat(dates[0]), dt.date.fromisoformat(dates[-1])
    log(f"期間 {start} ~ {end}，{len(dates)} 個交易日")

    spot, margin, maint = {}, {}, {}
    for i, d in enumerate(dates):
        ds = d.replace("-", "")
        spot[d] = inst_spot(ds)
        margin[d] = margin_summary(ds)
        if i >= len(dates) - a.maint_days:
            m = maintenance_ratio(ds)
            maint[d] = {"ratio": m["ratio"], "fin_mv": m["fin_mv"]} if m else None
        if i % 20 == 0:
            log(f"證交所 {d}")

    log("期交所")
    fut = {
        "inst_tx": fut_inst(start, end, "TXF"),
        "inst_mtx": fut_inst(start, end, "MXF"),
        "tx": fut_daily(start, end, "TX"),
        "mtx": fut_daily(start, end, "MTX"),
        "large": large_trader(start, end),
        "pcr": pc_ratio(start, end),
    }

    log("集保股權分散")
    week, snap = tdcc_snapshot()
    closes = (cache_get("latest_close.json") or {}).get("closes", {})
    snap = snap[snap["code"].isin(closes.keys())].copy()
    for c in ["level", "people", "shares", "pct"]:
        snap[c] = pd.to_numeric(snap[c], errors="coerce")
    total = snap[snap["level"] == 17].set_index("code")["shares"]
    mcap = (total * pd.Series(closes)).dropna().sort_values(ascending=False)
    top = [c for c in mcap.index if not c.startswith("00")][: a.top]  # 排除 ETF
    weeks = tdcc_weeks()[: a.weeks]
    holders = {}
    for code in top:
        holders[code] = {w: tdcc_stock_week(code, w) for w in weeks}
        log("集保", code)
    names = (cache_get("latest_close.json") or {}).get("names", {})
    # 全市場（上市）最新一週大戶結構，依市值加權
    piv = snap.pivot_table(index="code", columns="level", values="pct", aggfunc="first")
    w = mcap.reindex(piv.index).fillna(0)
    market_struct = {str(int(l)): float((piv[l].fillna(0) * w).sum() / w.sum()) for l in piv.columns if l <= 15}
    hist_path = os.path.join(OUT, "tdcc_market_history.json")
    hist = json.load(open(hist_path, encoding="utf-8")) if os.path.exists(hist_path) else {}
    hist[week] = market_struct
    json.dump(hist, open(hist_path, "w", encoding="utf-8"), ensure_ascii=False)

    raw = {
        "generated": dt.datetime.now().isoformat(timespec="minutes"),
        "taiex": idx, "spot": spot, "margin": margin, "maint": maint, "fut": fut,
        "tdcc": {"week": week, "top": top, "names": {k: names.get(k, k).rstrip("*") for k in top}, "mcap": {k: float(mcap[k]) for k in top},
                 "holders": holders, "market_history": hist},
    }
    with open(os.path.join(OUT, "raw.json"), "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False)
    log("完成 →", os.path.join(OUT, "raw.json"))


if __name__ == "__main__":
    main()
