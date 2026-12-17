# USDTWD Swap Rate 與美台利差

- `input.json`：每次抓到的原始數值、新聞與觀點標題。
- `update.py`：核對、計算，輸出 `../index.html`、`../history.csv`、`history.json`，以及 `out/`（Email 主旨與內文）。檢查未通過就不會覆寫網頁。
- `template.html`：版面與互動試算。

定義：Swap Rate ＝ −點數/即期 × 360/天數；換匯隱含美元利率 ＝ [S/F ×(1＋TAIBOR×天數/365)−1]×360/天數；Basis ＝ 換匯隱含美元利率 − TAIFX3，正值代表換匯市場美元偏緊。
注意：鉅亨網「台灣定盤利率」表的 3 月以後天期名稱錯位一列，必須以連結代碼（TAIF1M、TAIF3M、TAIF6M、TAIF9M、TAIF1Y）判斷。
