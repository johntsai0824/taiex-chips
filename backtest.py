"""籌碼分數回測。

一次性補抓長期歷史（約 40–60 分鐘，之後走快取）：
    python backtest.py --fetch --since 2024-01-02
平常由 build.py 呼叫 run()：把 data/raw.json 最新資料併入 data/history.json，
逐日只用「當天以前」的資料重算籌碼分數，再回測進出規則。
"""
import argparse
import datetime as dt
import json
import math
import os
import time

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
HIST = os.path.join(BASE, "data", "history.json")

COST = 0.0002   # 每單位部位變動的單邊成本（手續費＋期交稅＋滑價，約 0.02%）
RF = 0.015      # 夏普值用的無風險利率（年）
ANN = 245       # 年化交易日數


# ---------------------------------------------------------------- 歷史資料
def fetch_history(since, part="all"):
    import fetch as F
    start = dt.date.fromisoformat(since)
    months = (F.TODAY.year - start.year) * 12 + F.TODAY.month - start.month + 1
    F.log(f"加權指數 {months} 個月")
    idx = [r for r in F.taiex_history(months) if r[0] >= since]
    dates = [r[0] for r in idx]
    s, e = dt.date.fromisoformat(dates[0]), dt.date.fromisoformat(dates[-1])
    F.log(f"期間 {s} ~ {e}，{len(dates)} 個交易日")
    if part == "twse":
        dates = dates[::-1]  # 單獨補證交所時由近往遠抓
    if part != "twse":
        F.log("期交所")
    fut = {} if part == "twse" else {
        "inst_tx": F.fut_inst(s, e, "TXF"),
        "inst_mtx": F.fut_inst(s, e, "MXF"),
        "tx": F.fut_daily(s, e, "TX"),
        "mtx": F.fut_daily(s, e, "MTX"),
        "large": F.large_trader(s, e),
        "pcr": F.pc_ratio(s, e),
    }
    if part == "taifex":
        return
    if part == "assemble":  # 只用已抓到的快取組合 history.json，不再連證交所
        F.inst_spot = lambda ds: F.cache_get(f"bfi/{ds}.json")
        F.margin_summary = lambda ds: F.cache_get(f"margin/{ds}.json")
    F.TWSE_SLEEP = float(os.environ.get("TWSE_PACE", 3))  # 長時間補抓放慢速度

    def twse(path, **params):
        # 證交所的防護會間歇擋掉部分連線（回安全性 HTML），短暫等待後重試通常就能過
        url = "https://www.twse.com.tw/rwd/zh/" + path + "?" + F.urlencode({**params, "response": "json"})
        for i in range(12):
            try:
                out = F.curl(url, timeout=40)
                time.sleep(F.TWSE_SLEEP)
                return json.loads(out.decode("utf-8"))
            except Exception:
                time.sleep(float(os.environ.get("TWSE_BLOCK_WAIT", 6 + 4 * i)))
        return None
    F.twse = twse
    spot, margin = {}, {}
    for i, d in enumerate(dates):
        ds = d.replace("-", "")
        spot[d] = F.inst_spot(ds)
        margin[d] = F.margin_summary(ds)
        if part != "assemble" and (spot[d] is None or margin[d] is None):
            F.log(f"證交所 {d} 失敗")
        if i % 20 == 0:
            F.log(f"證交所 {d}")
    # 維持率只有近期快取（逐日需兩份大表），有多少放多少
    maint = {}
    for d in dates:
        m = F.cache_get(f"maint/{d.replace('-', '')}.json")
        if m:
            maint[d] = {"ratio": m["ratio"], "fin_mv": m["fin_mv"]}
    if part == "twse":
        return
    h = {"taiex": idx, "spot": spot, "margin": margin, "maint": maint, "fut": fut}
    save_history(h)
    F.log("完成 →", HIST)


def save_history(h):
    with open(HIST, "w", encoding="utf-8") as f:
        json.dump(h, f, ensure_ascii=False)


def merge_history(raw):
    """把 raw.json 的近期資料併進 history.json（新資料優先），並寫回檔案讓歷史持續累積。"""
    if not os.path.exists(HIST):
        return None
    h = json.load(open(HIST, encoding="utf-8"))
    tx = {r[0]: r for r in h["taiex"]}
    tx.update({r[0]: r for r in raw["taiex"]})
    h["taiex"] = [tx[k] for k in sorted(tx)]
    for k in ("spot", "margin", "maint"):
        h[k].update({d: v for d, v in raw[k].items() if v})
    for k, v in raw["fut"].items():
        h["fut"].setdefault(k, {}).update(v)
    save_history(h)
    return h


# ---------------------------------------------------------------- 逐日分數
def tdcc_asof(td, date):
    """大戶持股訊號只用該日之前已公布的週資料（集保週五資料隔週才用）。"""
    weeks = [w for w in td["weeks"] if w < date]
    agg = [td["agg"][td["weeks"].index(w)] for w in weeks]
    if len(agg) < 5 or agg[-1] is None or agg[-5] is None:
        return {}
    return {"chg4": agg[-1] - agg[-5], "latest": agg[-1], "weeks": weeks, "stocks": td["stocks"]}


def daily_scores(df, td, signals, min_days=25):
    """第 i 天只把 df 的前 i+1 列交給 signals()，所以不會用到未來資料。"""
    out = {}
    dates = list(df.index)
    for i in range(min_days, len(dates)):
        sub = df.iloc[: i + 1]
        try:
            sigs = signals(sub, tdcc_asof(td, dates[i]))
        except (TypeError, IndexError, ValueError):
            continue
        n = len(sigs)
        if n:
            out[dates[i]] = {"score": round(sum(s["score"] for s in sigs) / n * 50 + 50), "n": n}
    return out


# ---------------------------------------------------------------- 回測
RULES = [
    # key, 名稱, 說明, 分數 → 部位
    ("ls", "多空：≥55 做多、≤45 做空", "分數 55 以上持有多單、45 以下持有空單，其餘空手。",
     lambda s: 1 if s >= 55 else -1 if s <= 45 else 0),
    ("long", "只做多：≥55 做多", "分數 55 以上持有多單，其餘空手。",
     lambda s: 1 if s >= 55 else 0),
    ("avoid", "避險：≤45 空手", "平常持有多單，分數 45 以下時出場空手。",
     lambda s: 0 if s <= 45 else 1),
    ("prop", "比例部位：(分數−50)/50", "部位隨分數線性調整，100 分滿倉多單、0 分滿倉空單。",
     lambda s: (s - 50) / 50),
]


def stats(ret, pos=None):
    r = ret.dropna()
    if not len(r):
        return {}
    eq = (1 + r).cumprod()
    years = len(r) / ANN
    cagr = eq.iloc[-1] ** (1 / years) - 1 if years > 0 else None
    vol = r.std() * math.sqrt(ANN)
    sharpe = (r.mean() * ANN - RF) / vol if vol else None
    dd = (eq / eq.cummax() - 1).min()
    o = {"total": (eq.iloc[-1] - 1) * 100, "cagr": cagr * 100 if cagr is not None else None,
         "vol": vol * 100, "sharpe": sharpe, "mdd": dd * 100, "days": int(len(r))}
    if pos is not None:
        p = pos.reindex(r.index)
        active = r[p != 0]
        o["exposure"] = float((p != 0).mean() * 100)
        o["win"] = float((active > 0).mean() * 100) if len(active) else None
        # 以「部位改變」切成一筆一筆交易計算勝率
        trades, cur, acc = [], 0, 1.0
        for d in r.index:
            if p[d] != cur:
                if cur != 0:
                    trades.append(acc - 1)
                cur, acc = p[d], 1.0
            if cur != 0:
                acc *= 1 + r[d]
        if cur != 0:
            trades.append(acc - 1)
        o["trades"] = len(trades)
        o["trade_win"] = float(np.mean([t > 0 for t in trades]) * 100) if trades else None
    return o


def backtest(df, scores):
    """訊號在 t 日盤後（融資約 21:30 公布）才確定，部位從 t+1 開盤建立、持有到 t+2 開盤。"""
    sc = pd.Series({d: v["score"] for d, v in scores.items()}).sort_index()
    px = df["open"].where(df["open"] > 0, df["close"])
    oo = px.shift(-1) / px - 1          # t 日開盤 → t+1 日開盤
    ret_next = oo.shift(-1)             # t+1 開 → t+2 開，對應 t 日的訊號
    frame = pd.DataFrame({"score": sc, "r": ret_next}).dropna()
    bh = frame["r"]
    res = {"rules": [], "dates": list(frame.index)}
    res["bh"] = {"name": "買進持有", "stats": stats(bh), "eq": (1 + bh).cumprod().round(5).tolist()}
    for key, name, desc, f in RULES:
        pos = frame["score"].map(f).astype(float)
        turn = pos.diff().abs().fillna(pos.abs())
        r = pos * frame["r"] - turn * COST
        st = stats(r, pos)
        st["turnover"] = float(turn.sum())
        res["rules"].append({"key": key, "name": name, "desc": desc, "stats": st,
                             "eq": (1 + r).cumprod().round(5).tolist()})
    # 反向操作（僅作診斷）
    pos = frame["score"].map(RULES[0][3]).astype(float) * -1
    turn = pos.diff().abs().fillna(pos.abs())
    res["contra"] = stats(pos * frame["r"] - turn * COST, pos)
    # 分數分組 → 未來 1／5／20 日平均報酬（同樣從 t+1 開盤起算）
    fwd = {}
    for n in (1, 5, 20):
        fwd[n] = px.shift(-1 - n) / px.shift(-1) - 1
    buckets = [("≤35 偏空", 0, 35), ("40–45 中性偏空", 36, 45), ("50 中性", 46, 54),
               ("55–60 中性偏多", 55, 64), ("≥65 偏多", 65, 100)]
    rows = []
    for label, lo, hi in buckets:
        m = frame.index[(frame["score"] >= lo) & (frame["score"] <= hi)]
        row = {"label": label, "n": int(len(m))}
        for n in (1, 5, 20):
            v = fwd[n].reindex(m).dropna()
            row[f"f{n}"] = float(v.mean() * 100) if len(v) else None
            row[f"w{n}"] = float((v > 0).mean() * 100) if len(v) else None
        rows.append(row)
    res["buckets"] = rows
    f5 = fwd[5].reindex(frame.index)
    pair = pd.DataFrame({"s": frame["score"], "f": f5}).dropna()
    res["ic5"] = float(pair["s"].rank().corr(pair["f"].rank())) if len(pair) > 20 else None
    # 門檻敏感度（多空規則）
    grid = []
    for hi in (55, 60, 65):
        for lo in (45, 40, 35):
            pos = frame["score"].map(lambda s: 1 if s >= hi else -1 if s <= lo else 0).astype(float)
            turn = pos.diff().abs().fillna(pos.abs())
            st = stats(pos * frame["r"] - turn * COST, pos)
            grid.append({"hi": hi, "lo": lo, "total": st["total"], "sharpe": st["sharpe"], "mdd": st["mdd"]})
    res["grid"] = grid
    # 分段：前半／後半
    half = len(frame) // 2
    segs = []
    for label, part in (("前半段", frame.iloc[:half]), ("後半段", frame.iloc[half:])):
        pos = part["score"].map(RULES[0][3]).astype(float)
        turn = pos.diff().abs().fillna(pos.abs())
        segs.append({"label": f"{label}（{part.index[0]}～{part.index[-1]}）",
                     "bh": stats(part["r"]), "ls": stats(pos * part["r"] - turn * COST, pos)})
    res["segments"] = segs
    res["score"] = frame["score"].astype(int).tolist()
    res["close"] = df["close"].reindex(frame.index).round(2).tolist()
    return res


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return None if math.isnan(o) or math.isinf(o) else round(float(o), 4)
    if isinstance(o, np.integer):
        return int(o)
    return o


def run(raw, frame_from_raw, derive, signals, td):
    """build.py 呼叫：回傳給網頁用的回測結果。"""
    h = merge_history(raw) or raw
    df = frame_from_raw(h)
    # 只用證交所現貨與融資資料都齊全的最長連續期間（最後一天融資可能尚未公布）
    ok = (df["f_spot"].notna() & df["fin_amt"].notna()).tolist()
    ok[-1] = True
    gaps = [i for i, v in enumerate(ok) if not v]
    if gaps:
        df = df.iloc[gaps[-1] + 1:]
    df = derive(df)
    scores = daily_scores(df, td, signals)
    res = backtest(df, scores)
    res["start"], res["end"] = res["dates"][0], res["dates"][-1]
    res["n_full"] = sum(1 for v in scores.values() if v["n"] >= 10)
    res["cost"] = COST * 100
    res["rf"] = RF * 100
    res["lines"] = summarize(res)
    return clean(res)


def summarize(res):
    bh = res["bh"]["stats"]
    rules = {r["key"]: r for r in res["rules"]}
    ls = rules["ls"]["stats"]
    best = max(res["rules"], key=lambda r: r["stats"]["sharpe"] or -9)
    lines = [f"同期間加權指數買進持有總報酬 {bh['total']:+.1f}%（年化 {bh['cagr']:+.1f}%），"
             f"最大回撤 {bh['mdd']:.1f}%，夏普值 {bh['sharpe']:+.2f}。"]
    lines.append(f"多空規則（≥55 做多、≤45 做空）總報酬 {ls['total']:+.1f}%，夏普值 {ls['sharpe']:+.2f}，"
                 f"最大回撤 {ls['mdd']:.1f}%，交易 {ls['trades']} 次、勝率 {ls['trade_win']:.0f}%。"
                 f"夏普值最高的是「{best['name']}」（{best['stats']['sharpe']:+.2f}）。")
    b = {x["label"][:3]: x for x in res["buckets"]}
    lo, hi = res["buckets"][0], res["buckets"][-1]
    if lo["f5"] is not None and hi["f5"] is not None:
        lines.append(f"分數 ≥65 的 {hi['n']} 天之後 5 日平均 {hi['f5']:+.2f}%，分數 ≤35 的 {lo['n']} 天之後 5 日平均 "
                     f"{lo['f5']:+.2f}%；分數與未來 5 日報酬的等級相關係數 {res['ic5']:+.2f}。")
    seg_ok = sum(1 for x in res["segments"] if (x["ls"]["sharpe"] or -9) > (x["bh"]["sharpe"] or -9))
    grid_ok = sum(1 for g in res["grid"] if (g["sharpe"] or -9) > (bh["sharpe"] or -9))
    lines.append(f"穩健度：前後兩半段中有 {seg_ok} 段多空規則夏普值勝過買進持有；"
                 f"9 組門檻中有 {grid_ok} 組勝過買進持有。")
    edge = (seg_ok == 2 and (ls["sharpe"] or -9) > (bh["sharpe"] or -9) and (res["ic5"] or 0) > 0.05)
    years = len(res["dates"]) / ANN
    if edge:
        verdict = "結論：多空規則在前後兩段都勝過買進持有、分數與未來報酬同向，分數有一定的擇時參考價值，但仍需更長樣本確認。"
    else:
        verdict = ("結論：分數沒有展現穩定的擇時能力（前後段績效或分數高低與之後報酬的對應不一致），"
                   "不建議單獨當作進出依據，較適合當作觀察籌碼面的輔助資訊。")
    lines.append(verdict + f"樣本僅約 {years:.1f} 年、{len(res['dates'])} 個交易日，統計上仍不可靠。")
    return lines


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--since", default="2024-01-02")
    ap.add_argument("--part", default="all", choices=["all", "taifex", "twse", "assemble"])
    a = ap.parse_args()
    if a.fetch:
        fetch_history(a.since, a.part)
