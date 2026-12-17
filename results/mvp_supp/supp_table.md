# 補實驗切法對照表（自動產生：`uv run python scripts/supp_table.py`）

資料：90 runs（原 60＋補實驗 30），success 61。標準化＝除以同情境（success 樣本）的中位數；新舊 run 合併重算基準。

| 切法 | 服務數 k | I(π) | 5 情境 C_cross 合計 | C_cross（S0,S1a,S2,S3c,S5） | success | 跨團隊（標準化中位數） | 團隊內（標準化中位數） | 總量（標準化中位數） |
|---|---|---|---|---|---|---|---|---|
| G2 | 2 | 42 | 5 | 1,2,1,0,1 | 12/15 | 0.84 | 1.28 | 1.11 |
| G2b | 2 | 39 | 7 | 2,2,1,1,1 | 9/15 | 1.39 | 1.17 | 1.25 |
| G2c | 2 | 39 | 4 | 1,1,1,0,1 | 9/15 | 0.83 | 2.02 | 1.62 |
| G3 | 3 | 44 | 7 | 2,2,1,1,1 | 9/15 | 0.84 | 1.0 | 1.1 |
| G3b | 3 | 51 | 5 | 1,2,1,0,1 | 9/15 | 0.74 | 1.07 | 0.78 |
| G6 | 6 | 56 | 7 | 2,2,1,1,1 | 13/15 | 0.98 | 0.0 | 0.8 |

## 跨團隊（標準化中位數）：兩兩差距

- 同服務數之內：G2–G2b 0.55；G2–G2c 0.01；G2b–G2c 0.56；G3–G3b 0.10（最大 0.56）
- 不同服務數之間：G2–G3 0.00；G2–G3b 0.10；G2–G6 0.14；G2b–G3 0.55；G2b–G3b 0.65；G2b–G6 0.41；G2c–G3 0.01；G2c–G3b 0.09；G2c–G6 0.15；G3–G6 0.14；G3b–G6 0.24（最大 0.65，中位數 0.14）

## 團隊內（標準化中位數）：兩兩差距

- 同服務數之內：G2–G2b 0.11；G2–G2c 0.74；G2b–G2c 0.85；G3–G3b 0.07（最大 0.85）
- 不同服務數之間：G2–G3 0.28；G2–G3b 0.21；G2–G6 1.28；G2b–G3 0.17；G2b–G3b 0.10；G2b–G6 1.17；G2c–G3 1.02；G2c–G3b 0.95；G2c–G6 2.02；G3–G6 1.00；G3b–G6 1.07（最大 2.02，中位數 1.00）

## 總量（標準化中位數）：兩兩差距

- 同服務數之內：G2–G2b 0.14；G2–G2c 0.51；G2b–G2c 0.37；G3–G3b 0.32（最大 0.51）
- 不同服務數之間：G2–G3 0.01；G2–G3b 0.33；G2–G6 0.31；G2b–G3 0.15；G2b–G3b 0.47；G2b–G6 0.45；G2c–G3 0.52；G2c–G3b 0.84；G2c–G6 0.82；G3–G6 0.30；G3b–G6 0.02（最大 0.84，中位數 0.33）

## 補實驗的失敗 run

| run_id | outcome | rounds |
|---|---|---|
| S0_G2c_full_s2 | stalled | 8 |
| S1a_G2b_full_s2 | stalled_no_progress | 8 |
| S1a_G2c_full_s1 | stalled_no_progress | 7 |
| S2_G2b_full_s1 | stalled_no_progress | 12 |
| S2_G2b_full_s2 | stalled_no_progress | 14 |
| S2_G2c_full_s1 | stalled_no_progress | 22 |
| S2_G2c_full_s2 | stalled_no_progress | 7 |
| S2_G2c_full_s3 | max_rounds | 30 |
| S3c_G2b_full_s1 | stalled | 6 |
| S3c_G2b_full_s3 | stalled | 5 |
| S5_G2b_full_s3 | stalled | 6 |
| S5_G2c_full_s2 | stalled_no_progress | 5 |
