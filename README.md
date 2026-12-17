# 服務粒度對跨團隊與團隊內溝通的影響：以 LLM 多代理人模擬微服務 API 演進

這個 repo 收錄論文的程式、分析腳本、統計結果與論文原始檔，用來重做論文中的理論計算與模擬實驗。

- 論文：[`report/paper_public.pdf`](report/paper_public.pdf)（原始檔 `report/paper_public.tex`）
- 原始實驗紀錄：[Release v1.0 的 `runs.tar.gz`](https://github.com/Xialai-Kulimi/service-granularity-llm-sim/releases/download/v1.0/runs.tar.gz)（約 10 MB）

## 內容

| 位置 | 內容 |
|---|---|
| `src/confinium/domain/spec.py` | 售票系統的領域規格：6 個業務區塊、schema、操作與使用關係 |
| `src/confinium/theory/` | 介面大小 I(π)、跨團隊變更成本 C_cross、團隊內協調成本 C_intra 的計算；六種實驗切法與各情境的變更 |
| `src/confinium/system/` | 售票系統實作；傳輸層依設定檔決定區塊之間走行程內呼叫或 HTTP，並自動產生 OpenAPI／AsyncAPI 規格 |
| `src/confinium/harness/` | 多代理人模擬平台：回合迴圈、提示、模型呼叫、情境初始化、隱藏測試 |
| `scripts/` | 批次執行、彙總與統計分析、論文圖表 |
| `results/` | 每個 run 一列的彙總表（`runs_summary_*.csv`）、統計結果與圖 |
| `tests/` | 系統與平台的單元測試 |

## 重做

需要 Python 3.12 以上與 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
uv run pytest                                   # 單元測試
uv run python scripts/theory_report.py          # 理論層：窮舉 203 種切法
```

### 只重做統計分析（不需要模型）

下載原始紀錄並解壓到 repo 根目錄，會得到 `runs_v2/`（G2、G3、G3b、G6 共 60 次與消融 18 次）、`runs_supp/`（G2b、G2c 共 30 次）與 `runs_qwen38/`（第二個模型）：

```bash
curl -L -O https://github.com/Xialai-Kulimi/service-granularity-llm-sim/releases/download/v1.0/runs.tar.gz
tar -xzf runs.tar.gz
uv run python scripts/analyze_mvp.py results/runs_summary_v2.csv runs_v2 \
    --supp results/runs_summary_supp.csv runs_supp --out results/mvp_supp
uv run python scripts/rank_analysis.py          # 主分析：情境內排名百分位
uv run python scripts/predictor_fig.py          # 三個事前指標的對照圖
uv run python scripts/analyze_ablation.py results/runs_summary_v2.csv --out results/ablation_v2   # 消融
uv run python scripts/qwen_rank.py              # 第二個模型
```

### 重跑模擬實驗（需要模型）

平台透過 OpenAI 相容 API 呼叫模型，在環境變數或 `.env` 設定：

```bash
LLM_BASE_URL=http://<你的伺服器>/v1
LLM_API_KEY=<金鑰>
LLM_MODEL=ornith-1.5-35b-a3b
```

```bash
uv run python scripts/batch.py --plan mvp --out runs_v2        # G2、G3、G3b、G6
uv run python scripts/batch.py --plan supp --out runs_supp     # G2b、G2c
uv run python scripts/batch.py --plan ablation --out runs_v2   # 消融
uv run python scripts/summarize_runs.py runs_v2 results/runs_summary_v2.csv
uv run python scripts/summarize_runs.py runs_supp results/runs_summary_supp.csv
```

模型取樣有隨機性，且伺服器同時處理多個 run，同一個 seed 不保證得到逐字相同的輸出；論文把每格的 3 個 seed 當成 3 次獨立抽樣。

## 授權

MIT，見 [LICENSE](LICENSE)。
