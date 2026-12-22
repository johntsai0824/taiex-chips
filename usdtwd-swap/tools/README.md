# USDTWD Swap Rate 與美台利差

- `input.json`：每次抓到的原始數值；`news` 為美國／台灣貨幣市場、債券市場四類新聞（含 impact 研判，句尾加「（推論）」），`analysis` 為金融機構觀點，`outlook` 為觀點標題。
- 手動更新：按鈕頁 https://claude.ai/artifact/5nPVcpAWJTBotqgTKKDBBv 觸發 Claude 排程任務「USDTWD Swap Rate 手動更新（按鈕觸發，讀 D 槽 Bloomberg 檔）」。
- `update.py`：核對、計算，輸出 `../index.html`、`../history.csv`、`history.json`，以及 `out/`（Email 主旨與內文）。檢查未通過就不會覆寫網頁。
- `template.html`：版面與互動試算。

定義：Swap Rate ＝ −點數/即期 × 360/天數；換匯隱含美元利率 ＝ [S/F ×(1＋TAIBOR×天數/365)−1]×360/天數；Basis ＝ 換匯隱含美元利率 − TAIFX3，正值代表換匯市場美元偏緊。
Swap Points：取自使用者電腦 D:\Claude資料夾\position update(CSNDF).xlsm 的工作表 Hedge Cost!F14:H20（F 代碼、G Bid、H Ask；1M=第14列、3M=16、6M=18、9M=19、12M=20），讀存檔時的 Bloomberg 值，時間為檔案最後存檔時間。若該檔的 Bid/Ask 是錯誤值（例如在沒有 Bloomberg 的電腦上存檔），改讀 D:\Claude資料夾\CS成本率資料\ 內最新的「Hedge Cost_值_yyyymmdd_hhnn.xlsx」（Excel 的 VBA 模組 HedgeCostValues 在每次存檔時把 Hedge Cost 存成值另存於此，檔名時間即存檔時間），兩者都無效就當來源失敗。input.json 的 points.saved_at 填所用來源的時間（台北，YYYY-MM-DD HH:MM），points.source 寫所用檔案。
注意：鉅亨網「台灣定盤利率」表的 3 月以後天期名稱錯位一列，必須以連結代碼（TAIF1M、TAIF3M、TAIF6M、TAIF9M、TAIF1Y）判斷。
