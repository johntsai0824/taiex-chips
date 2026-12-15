"""把最新籌碼結論推播到 LINE（LINE Messaging API）。

用法：
    python notify_line.py                 # 廣播給官方帳號的所有好友
    python notify_line.py --to Uxxxxxxxx  # 只推給指定的 user ID（可給多個）
權杖：channel access token 不寫在程式或 repo 裡。
    - 雲端環境：設成 api.line.me 的 Network secret（Authorization: Bearer <token>），由代理自動帶入。
    - 本機執行：設定環境變數 LINE_CHANNEL_ACCESS_TOKEN。
"""
import argparse
import json
import os
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
PAGE = "https://johntsai0824.github.io/taiex-chips/"


def message():
    s = json.load(open(os.path.join(BASE, "data", "summary.json"), encoding="utf-8"))
    mark = {1: "▲偏多", 0: "■中性", -1: "▼偏空"}
    lines = [f"台股籌碼日報 {s['date']}",
             f"加權指數 {s['close']:,.2f}（{s['chg']:+,.2f}，{s['ret']:+.2f}%）",
             f"{s['head']}｜籌碼分數 {s['score']}/100", ""]
    lines += [f"{mark[g['score']]} {g['title']}" for g in s["signals"]]
    lines += ["", s["lines"][1] if len(s["lines"]) > 1 else "", f"完整分析：{PAGE}"]
    return "\n".join(l for l in lines if l is not None)[:4900]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", nargs="*", help="LINE user ID；省略則廣播給所有好友")
    a = ap.parse_args()
    body = {"messages": [{"type": "text", "text": message()}]}
    if a.to:
        url = "https://api.line.me/v2/bot/message/multicast"
        body["to"] = a.to
    else:
        url = "https://api.line.me/v2/bot/message/broadcast"
    cmd = ["curl", "-s", "-m", "30", "-w", "\nHTTP %{http_code}", "-X", "POST", url,
           "-H", "Content-Type: application/json", "--data-binary", "@-"]
    tok = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if tok:
        cmd[1:1] = ["-H", f"Authorization: Bearer {tok}"]
    r = subprocess.run(cmd, input=json.dumps(body, ensure_ascii=False).encode(), capture_output=True)
    out = r.stdout.decode()
    print(out)
    if not out.rstrip().endswith("HTTP 200"):
        raise SystemExit("LINE 推播失敗")


if __name__ == "__main__":
    main()
