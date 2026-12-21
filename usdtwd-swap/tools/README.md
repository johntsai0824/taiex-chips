# USDTWD Swap Rate 與美台利差

- `input.json`：每次抓到的原始數值；`news` 為美國／台灣貨幣市場、債券市場四類新聞（含 impact 研判，句尾加「（推論）」），`analysis` 為金融機構觀點，`outlook` 為觀點標題。
- 手動更新：按鈕頁 https://claude.ai/artifact/5nPVcpAWJTBotqgTKKDBBv 觸發 Claude 排程任務「USDTWD Swap Rate 手動更新（按鈕觸發）」。
- `update.py`：核對、計算，輸出 `../index.html`、`../history.csv`、`history.json`，以及 `out/`（Email 主旨與內文）。檢查未通過就不會覆寫網頁。
- `template.html`：版面與互動試算。

定義：Swap Rate ＝ −點數/即期 × 360/天數；換匯隱含美元利率 ＝ [S/F ×(1＋TAIBOR×天數/365)−1]×360/天數；Basis ＝ 換匯隱含美元利率 − TAIFX3，正值代表換匯市場美元偏緊。
Swap Points：取自使用者電腦 D:\Claude資料夾\CS避險成本率\ 資料夾（不再讀 Y 槽網路硬碟）。兩個來源取較新者：(1) position update(CSNDF).xlsm 的 Hedge Cost!F14:H20（F 代碼、G Bid、H Ask；1M=第14列、3M=16、6M=18、9M=19、12M=20），時間為檔案最後存檔時間；(2) hedge_cost_nto.csv，由 Excel 的 VBA（HedgeCostExport 模組＋ThisWorkbook 的 Workbook_AfterSave）在每次存檔時匯出同一範圍，時間為檔內 exported_at。input.json 的 points.saved_at 填所用來源的時間（台北，YYYY-MM-DD HH:MM）。讀的是存檔時的 Bloomberg 值。
注意：鉅亨網「台灣定盤利率」表的 3 月以後天期名稱錯位一列，必須以連結代碼（TAIF1M、TAIF3M、TAIF6M、TAIF9M、TAIF1Y）判斷。
