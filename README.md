# 台股加權指數籌碼分析

- `fetch.py`：從證交所、期交所、集保結算所抓公開資料（需要系統有 curl），快取在 `cache/`，輸出 `data/raw.json`。
- `build.py`：計算指標、量化統計與結論，套用 `template.html` 產生 `dashboard.html`。

更新：`python fetch.py && python build.py`（首次約 40 分鐘，之後只抓新日期）。
參數：`--days`（分析交易日數，預設 120）、`--maint-days`（融資維持率估算天數，預設 60）、`--top`（追蹤大戶的權值股數，預設 20）、`--weeks`（大戶週數，預設 13）。
證交所融資資料約 21:30 後公布；當天資料若還沒出來，下次執行會自動補上。
