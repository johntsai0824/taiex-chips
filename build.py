"""讀取 data/raw.json，計算籌碼指標、量化統計與結論，輸出 dashboard.html。

用法：python build.py
"""
import json
import math
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "data", "raw.json")
OUT_HTML = os.path.join(BASE, "dashboard.html")
TEMPLATE = os.path.join(BASE, "template.html")

YI = 1e8  # 億


def clean(v):
    if v is None:
        return None
    if isinstance(v, (float, np.floating)):
        return None if math.isnan(v) or math.isinf(v) else round(float(v), 4)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


def series(s):
    return [clean(x) for x in s.tolist()]


def pct_rank(s, v):
    s = s.dropna()
    if not len(s) or v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return float((s <= v).mean() * 100)


def load():
    raw = json.load(open(RAW, encoding="utf-8"))
    return raw, frame_from_raw(raw)


def frame_from_raw(raw):
    idx = pd.DataFrame(raw["taiex"], columns=["date", "open", "high", "low", "close"]).set_index("date")
    rows = []
    for d in idx.index:
        s = raw["spot"].get(d) or {}
        m = raw["margin"].get(d) or {}
        mt = raw["maint"].get(d) or {}
        f = raw["fut"]
        tx = f["inst_tx"].get(d) or {}
        mx = f["inst_mtx"].get(d) or {}
        txd = f["tx"].get(d) or {}
        mxd = f["mtx"].get(d) or {}
        lg = f["large"].get(d) or {}
        pc = f["pcr"].get(d) or {}
        row = {
            "f_spot": s.get("foreign"), "t_spot": s.get("trust"), "d_spot": s.get("dealer"),
            "fin_amt": m.get("fin_amt"), "fin_lots": m.get("fin_lots"), "short_lots": m.get("short_lots"),
            "maint": mt.get("ratio"),
            "f_oi": tx.get("foreign_oi"), "t_oi": tx.get("trust_oi"), "d_oi": tx.get("dealer_oi"),
            "f_oi_amt": tx.get("foreign_oi_amt"),
            "mtx_inst": sum(mx.get(k + "_oi") or 0 for k in ("foreign", "trust", "dealer")) if mx else None,
            "mtx_oi": mxd.get("oi"),
            "tx_close": txd.get("close"), "tx_month": txd.get("month"),
            "top10_inst": lg.get("inst_top10"), "top5_all": lg.get("all_top5"), "top10_all": lg.get("all_top10"),
            "tx_oi_all": lg.get("market_oi"),
            "pc_oi": pc.get("pc_oi"), "pc_vol": pc.get("pc_vol"),
        }
        rows.append(row)
    df = idx.join(pd.DataFrame(rows, index=idx.index))
    num_cols = [c for c in df.columns if c != "tx_month"]
    df[num_cols] = df[num_cols].apply(pd.to_numeric, errors="coerce")
    return df


def derive(df):
    df["ret"] = df["close"].pct_change() * 100
    df["chg"] = df["close"].diff()
    for c in ("f_spot", "t_spot", "d_spot"):
        df[c + "_yi"] = df[c] / YI
        df[c + "_cum"] = df[c + "_yi"].fillna(0).cumsum()
        df[c + "_5d"] = df[c + "_yi"].rolling(5, min_periods=3).sum()
    df["fin_yi"] = df["fin_amt"] / YI
    df["fin_chg_yi"] = df["fin_yi"].diff()
    df["short_ratio"] = df["short_lots"] / df["fin_lots"] * 100
    df["basis"] = df["tx_close"] - df["close"]
    df["basis_pct"] = df["basis"] / df["close"] * 100
    df["retail_ratio"] = -df["mtx_inst"] / df["mtx_oi"] * 100
    df["f_oi_chg5"] = df["f_oi"].diff(5)
    df["fin_chg5_pct"] = df["fin_amt"].pct_change(5) * 100
    df["fwd5"] = (df["close"].shift(-5) / df["close"] - 1) * 100
    df["fwd20"] = (df["close"].shift(-20) / df["close"] - 1) * 100
    return df


INDICATORS = [
    # key, 名稱, 單位, 方向（+1 數值越大越偏多；-1 為反向指標）
    ("f_spot_5d", "外資現貨近5日買賣超", "億", 1),
    ("t_spot_5d", "投信現貨近5日買賣超", "億", 1),
    ("f_oi", "外資台指期淨未平倉", "口", 1),
    ("f_oi_chg5", "外資台指期淨未平倉5日變化", "口", 1),
    ("fin_chg5_pct", "融資餘額5日變化", "%", -1),
    ("short_ratio", "券資比", "%", 1),
    ("basis_pct", "台指期正逆價差", "%", 1),
    ("retail_ratio", "小台散戶多空比", "%", -1),
    ("top10_inst", "前十大特定法人台指淨部位", "口", 1),
    ("pc_oi", "選擇權 P/C 未平倉比", "%", 1),
    ("maint", "大盤融資維持率", "%", 1),
]


def quant(df):
    rows = []
    for key, name, unit, sign in INDICATORS:
        s = df[key]
        cur = s.dropna().iloc[-1] if s.notna().any() else None
        pr = pct_rank(s, cur)
        pair = df[[key, "fwd5"]].dropna()
        pair20 = df[[key, "fwd20"]].dropna()
        ic5 = pair[key].rank().corr(pair["fwd5"].rank()) if len(pair) > 10 else None
        ic20 = pair20[key].rank().corr(pair20["fwd20"].rank()) if len(pair20) > 10 else None
        # 依樣本中位數切兩組，比較未來5日平均報酬
        hi = lo = None
        if len(pair) > 10:
            med = pair[key].median()
            hi = pair.loc[pair[key] > med, "fwd5"].mean()
            lo = pair.loc[pair[key] <= med, "fwd5"].mean()
        rows.append({"key": key, "name": name, "unit": unit, "sign": sign, "cur": clean(cur),
                     "pct": clean(pr), "ic5": clean(ic5), "ic20": clean(ic20), "n": len(pair),
                     "hi": clean(hi), "lo": clean(lo)})
    return rows


def last(df, col, n=1):
    s = df[col].dropna()
    return s.iloc[-n] if len(s) >= n else None


def signals(df, tdcc):
    """各面向給 +1 偏多 / 0 中性 / -1 偏空，附上依據。"""
    out = []

    def add(area, score, title, why):
        out.append({"area": area, "score": score, "title": title, "why": why})

    f5 = last(df, "f_spot_5d")
    f20 = df["f_spot_yi"].tail(20).sum()
    streak = 0
    for v in df["f_spot_yi"].dropna()[::-1]:
        if streak == 0:
            streak = 1 if v > 0 else -1
        elif (v > 0) == (streak > 0):
            streak += 1 if streak > 0 else -1
        else:
            break
    add("三大法人現貨", 1 if f5 > 0 else -1,
        f"外資近5日{'買超' if f5 > 0 else '賣超'} {abs(f5):,.0f} 億",
        f"近20日累計 {f20:+,.0f} 億，目前連續{'買' if streak > 0 else '賣'}超 {abs(streak)} 天。")
    t5 = last(df, "t_spot_5d")
    add("三大法人現貨", 1 if t5 > 0 else -1 if t5 < 0 else 0,
        f"投信近5日{'買超' if t5 > 0 else '賣超'} {abs(t5):,.0f} 億",
        "投信動向常反映內資法人對中期行情的看法。")

    fin5 = last(df, "fin_chg5_pct")
    idx5 = (df["close"].iloc[-1] / df["close"].iloc[-6] - 1) * 100
    if fin5 is not None:
        if fin5 > 0 and idx5 < 0:
            sc, t = -1, "指數跌、融資增：散戶逢低承接，籌碼轉亂"
        elif fin5 < 0 and idx5 < 0:
            sc, t = 0, "指數跌、融資減：融資退場，籌碼清洗中"
        elif fin5 > 0 and idx5 > 0:
            sc, t = 0, "指數漲、融資增：散戶追價，留意過熱"
        else:
            sc, t = 1, "指數漲、融資減：漲勢由法人主導，籌碼乾淨"
        add("融資融券", sc, t, f"近5日加權指數 {idx5:+.2f}%，融資餘額 {fin5:+.2f}%。")

    mt = last(df, "maint")
    if mt is not None:
        if mt < 140:
            sc, t = 0, f"融資維持率 {mt:.1f}%，接近斷頭警戒"
            why = "整體維持率低於 140% 時易引發追繳賣壓；歷史上跌破 130% 多為恐慌低點區，屬短空長多。"
        elif mt > 170:
            sc, t, why = -1, f"融資維持率 {mt:.1f}%，信用部位獲利豐厚", "維持率偏高代表融資戶帳面獲利大，籌碼有獲利了結壓力。"
        else:
            sc, t, why = 0, f"融資維持率 {mt:.1f}%，位於正常區間", "介於 140%–170% 之間，信用面沒有明顯的斷頭或過熱壓力。"
        add("融資維持率", sc, t, why)

    foi = last(df, "f_oi")
    foi5 = last(df, "f_oi_chg5")
    add("期貨法人", 1 if foi > 0 else -1,
        f"外資台指期淨{'多' if foi > 0 else '空'}單 {abs(foi):,.0f} 口",
        f"淨部位近5日 {foi5:+,.0f} 口（正值代表空單回補或多單增加）；在本期間位於第 {pct_rank(df['f_oi'], foi):.0f} 百分位。")

    b = last(df, "basis")
    bp = last(df, "basis_pct")
    if b is not None:
        add("期現貨價差", 1 if bp > 0.1 else -1 if bp < -0.3 else 0,
            f"台指期近月{'正' if b > 0 else '逆'}價差 {abs(b):,.0f} 點（{bp:+.2f}%）",
            "正價差代表期貨交易人願意付溢價買進，情緒偏多；逆價差擴大則反映避險或看空。6–8 月除權息旺季的逆價差屬正常現象。")

    rr = last(df, "retail_ratio")
    if rr is not None:
        add("Smart money", -1 if rr > 10 else 1 if rr < -10 else 0,
            f"小台散戶多空比 {rr:+.1f}%",
            "散戶多空比為反向指標：散戶大幅偏多（> +10%）時行情易回檔，大幅偏空（< −10%）時易出現軋空。")
    t10 = last(df, "top10_inst")
    if t10 is not None:
        add("Smart money", 1 if t10 > 0 else -1,
            f"前十大特定法人台指淨{'多' if t10 > 0 else '空'} {abs(t10):,.0f} 口",
            f"5日前為 {last(df, 'top10_inst', 6):+,.0f} 口。特定法人以自營、投信、外資等大型機構為主，被視為聰明錢。")
    pc = last(df, "pc_oi")
    if pc is not None:
        add("Smart money", 1 if pc > 100 else -1 if pc < 80 else 0,
            f"選擇權 P/C 未平倉比 {pc:.1f}%",
            "台股習慣解讀：賣權未平倉多代表大量賣出賣權的支撐，比值 > 100% 偏多、< 80% 偏弱。")

    if tdcc.get("chg4") is not None:
        c4 = tdcc["chg4"]
        add("大戶持股", 1 if c4 > 0.05 else -1 if c4 < -0.05 else 0,
            f"權值股千張大戶持股比 4 週 {c4:+.2f} 個百分點",
            f"市值前 {len(tdcc['stocks'])} 大個股依市值加權，最新 {tdcc['latest']:.2f}%（{tdcc['weeks'][-1]}）。")
    return out


def tdcc_block(raw):
    t = raw["tdcc"]
    weeks = sorted({w for c in t["top"] for w, v in (t["holders"].get(c) or {}).items() if v})
    weights = t["mcap"]
    agg, stocks = [], []
    for w in weeks:
        num = den = 0.0
        for c in t["top"]:
            v = (t["holders"].get(c) or {}).get(w)
            if v and v.get("15") is not None:
                num += v["15"] * weights[c]
                den += weights[c]
        agg.append(num / den if den else None)
    for c in t["top"]:
        h = t["holders"].get(c) or {}
        vals = [(h.get(w) or {}).get("15") for w in weeks]
        def d(n):
            if len(vals) > n and vals[-1] is not None and vals[-1 - n] is not None:
                return vals[-1] - vals[-1 - n]
            return None
        small = h.get(weeks[-1]) or {}
        retail = sum(small.get(str(k)) or 0 for k in range(1, 9))
        stocks.append({"code": c, "name": t["names"].get(c, c), "big": vals[-1], "d1": d(1), "d4": d(4),
                       "d12": d(len(vals) - 1), "retail": retail, "spark": vals,
                       "mcap_yi": weights[c] / YI})
    hist = t.get("market_history", {})
    return {"weeks": [f"{w[:4]}-{w[4:6]}-{w[6:]}" for w in weeks], "agg": agg,
            "latest": agg[-1] if agg else None,
            "chg4": agg[-1] - agg[-5] if len(agg) >= 5 else None,
            "chg1": agg[-1] - agg[-2] if len(agg) >= 2 else None,
            "stocks": stocks,
            "market": {w: {"big": v.get("15"), "retail": sum(v.get(str(k), 0) for k in range(1, 9))}
                       for w, v in hist.items()}}


def conclusion(sigs, df, q):
    total = sum(s["score"] for s in sigs)
    n = len(sigs)
    score = round((total / n) * 50 + 50) if n else 50
    if score >= 65:
        tone, head = "偏多", "籌碼面偏多"
    elif score >= 55:
        tone, head = "中性偏多", "籌碼面中性偏多"
    elif score > 45:
        tone, head = "中性", "籌碼面多空交錯"
    elif score > 35:
        tone, head = "中性偏空", "籌碼面中性偏空"
    else:
        tone, head = "偏空", "籌碼面偏空"
    bulls = [s["title"] for s in sigs if s["score"] > 0]
    bears = [s["title"] for s in sigs if s["score"] < 0]
    strong = sorted([r for r in q if r["ic5"] is not None], key=lambda r: -abs(r["ic5"]))[:3]
    lines = []
    lines.append(f"綜合 {n} 項籌碼訊號，偏多 {len(bulls)} 項、偏空 {len(bears)} 項，籌碼分數 {score}/100，判讀為「{tone}」。")
    if bears:
        lines.append("主要壓力：" + "；".join(bears[:3]) + "。")
    if bulls:
        lines.append("主要支撐：" + "；".join(bulls[:3]) + "。")
    if strong:
        lines.append("本期間與未來5日指數報酬連動最強的指標為 " + "、".join(
            f"{r['name']}（相關係數 {r['ic5']:+.2f}）" for r in strong) +
            "；樣本約半年且日資料重疊，相關係數僅供參考，不代表穩定的預測力。")
    return {"score": score, "tone": tone, "head": head, "lines": lines}


def main():
    raw, df = load()
    df = derive(df)
    q = quant(df)
    td = tdcc_block(raw)
    sigs = signals(df, td)
    concl = conclusion(sigs, df, q)
    try:
        import backtest
        bt = backtest.run(raw, frame_from_raw, derive, signals, td)
    except Exception as e:  # 回測失敗不影響主頁面
        print("回測略過：", repr(e))
        bt = None
    cols = ["open", "high", "low", "close", "chg", "ret", "f_spot_yi", "t_spot_yi", "d_spot_yi",
            "f_spot_cum", "t_spot_cum", "d_spot_cum", "fin_yi", "fin_chg_yi", "short_lots", "short_ratio",
            "maint", "f_oi", "t_oi", "d_oi", "f_oi_amt", "tx_close", "basis", "basis_pct", "retail_ratio",
            "top10_inst", "top5_all", "top10_all", "pc_oi", "pc_vol", "mtx_oi"]
    payload = {
        "generated": raw["generated"],
        "dates": list(df.index),
        "s": {c: series(df[c]) for c in cols},
        "quant": q, "signals": sigs, "backtest": bt, "conclusion": concl, "tdcc": td,
        "tx_month": [m if isinstance(m, str) else None for m in df["tx_month"].tolist()],
    }
    tpl = open(TEMPLATE, encoding="utf-8").read()
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
    html = tpl.replace("/*__DATA__*/null", data)
    open(OUT_HTML, "w", encoding="utf-8").write(html)
    summary = {"date": payload["dates"][-1], "close": clean(df["close"].iloc[-1]),
               "chg": clean(df["chg"].iloc[-1]), "ret": clean(df["ret"].iloc[-1]),
               "head": concl["head"], "score": concl["score"], "lines": concl["lines"],
               "signals": sigs}
    with open(os.path.join(BASE, "data", "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print("完成 →", OUT_HTML, f"({len(html)//1024} KB)")
    print(concl["head"], concl["score"])
    for l in concl["lines"]:
        print(" ", l)


if __name__ == "__main__":
    main()
