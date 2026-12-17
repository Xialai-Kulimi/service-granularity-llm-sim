# 消融實驗（自動產生：`uv run python scripts/analyze_ablation.py results/runs_summary_v2.csv --out results/ablation_v2`）

S0 情境，G2、G6 × {完整、無合約、不能提問、無隔離} × N=3；完整版沿用 MVP 的 6 個 run。共 24 runs。每格只有 3 個 run，以下全部是描述統計。

| 切法 | 條件 | n | success | 結果 | 輪數 中位數 | 跨團隊 tokens 中位數 | 跨團隊訊息 tokens 中位數 | 團隊內 tokens 中位數 | 提問數 中位數 | run_tests 失敗／總次數（合計） | denied 合計 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| G2 | 完整（MVP） | 3 | 1/3 | stalled_no_progress×1、stalled×1、success×1 | 6 | 0 | 0 | 4630 | 0 | 0/5 | 4 |
| G2 | 無合約 | 3 | 1/3 | stalled×2、success×1 | 5 | 0 | 0 | 2270 | 0 | 1/10 | 2 |
| G2 | 不能提問 | 3 | 3/3 | success×3 | 6 | 2365 | 287 | 4153 | 0 | 0/12 | 8 |
| G2 | 無隔離 | 3 | 3/3 | success×3 | 4 | 1373 | 164 | 1571 | 0 | 0/9 | 3 |
| G6 | 完整（MVP） | 3 | 1/3 | stalled_no_progress×1、success×1、stalled×1 | 5 | 16113 | 1043 | 0 | 2 | 0/13 | 0 |
| G6 | 無合約 | 3 | 3/3 | success×3 | 5 | 1652 | 1410 | 0 | 2 | 1/22 | 4 |
| G6 | 不能提問 | 3 | 2/3 | success×2、stalled_no_progress×1 | 5 | 2005 | 346 | 2023 | 0 | 1/14 | 6 |
| G6 | 無隔離 | 3 | 2/3 | success×2、stalled×1 | 5 | 3682 | 315 | 0 | 0 | 0/8 | 4 |

欄位：跨團隊 tokens＝跨團隊訊息×收件人＋讀他服務合約（無隔離時另含讀他服務程式）；跨團隊訊息 tokens＝只算送出的跨團隊訊息；run_tests 失敗／總次數＝3 個 run 合計，代理人跑 `run_tests` 沒過的次數（整合失敗的代理指標；次數少、資訊有限）。

## 粒度效應（G6 − G2 的跨團隊 tokens 中位數差）

| 條件 | G2 | G6 | G6 − G2 |
|---|---|---|---|
| 完整（MVP） | 0 | 16113 | 16113 |
| 無合約 | 0 | 1652 | 1652 |
| 不能提問 | 2365 | 2005 | -360 |
| 無隔離 | 1373 | 3682 | 2309 |

⚠️ 完整版 S0_G2 只有 1/3 成功、S0_G6 1/3，這裡用全部 run（含失敗）。

圖：`ablation.png`。
