"""消融批次（G2、G6 × S0 × 3 消融 × N=3）vs MVP 的 S0 完整版 → results/ablation/。

設計文件 §5.9 的預期：
- no_contracts（沒有合約工具，只能靠訊息）：跨團隊訊息量大增
- no_questions（只能 announce）：整合失敗增加
- no_isolation（可讀全部程式）：G2 與 G6 的差距（粒度效應）縮小或消失
每格 N=3，只做描述統計；檢定只當參考。

用法：uv run python scripts/analyze_ablation.py [CSV] [--out DIR]（先跑 scripts/summarize_runs.py 更新 CSV）
  預設：results/runs_summary.csv → results/ablation/（v1）。
  harness v2：uv run python scripts/analyze_ablation.py results/runs_summary_v2.csv --out results/ablation_v2
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_mvp as A  # noqa: E402

OUT = A.REPO_ROOT / "results" / "ablation"
CONDS = ["full", "no_contracts", "no_questions", "no_isolation"]
COND_ZH = {"full": "完整（MVP）", "no_contracts": "無合約", "no_questions": "不能提問", "no_isolation": "無隔離"}


def load(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df = df[(df.scenario == "S0") & df.config.isin(["G2", "G6"]) & df.ablations.isin(CONDS)].copy()
    num = [c for c in df.columns if c.startswith(("cross_", "team_", "n_", "work_"))]
    df[num] = df[num].fillna(0)
    df["total_tokens"] = df.cross_tokens + df.team_tokens
    df["cross_msg_tokens"] = df.cross_sent_tokens  # 只算訊息（不含讀合約），看「用訊息補文件」
    df["ok"] = df.outcome == "success"
    return df


def main() -> None:
    global OUT
    ap = argparse.ArgumentParser(description="消融批次分析")
    ap.add_argument("csv", nargs="?", default=str(A.REPO_ROOT / "results" / "runs_summary.csv"))
    ap.add_argument("--out", default=str(OUT), help="輸出目錄（預設 results/ablation）")
    args = ap.parse_args()
    OUT = Path(args.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    df = load(Path(args.csv).resolve())
    cmd = " ".join(["uv run python scripts/analyze_ablation.py"] + sys.argv[1:])
    cnt = df.groupby(["config", "ablations"]).size()
    out = [f"# 消融實驗（自動產生：`{cmd}`）\n",
           f"S0 情境，G2、G6 × {{完整、無合約、不能提問、無隔離}} × N=3；完整版沿用 MVP 的 6 個 run。"
           f"共 {len(df)} runs。每格只有 3 個 run，以下全部是描述統計。\n"]
    if (cnt < 3).any():
        out.append(f"⚠️ 有格子不到 3 個 run：{cnt[cnt < 3].to_dict()}\n")

    rows = []
    for g in ["G2", "G6"]:
        for c in CONDS:
            d = df[(df.config == g) & (df.ablations == c)]
            if d.empty:
                continue
            rows.append({"切法": g, "條件": COND_ZH[c], "n": len(d),
                         "success": f"{int(d.ok.sum())}/{len(d)}",
                         "結果": "、".join(f"{k}×{v}" for k, v in d.outcome.value_counts().items()),
                         "輪數 中位數": f"{d.rounds.median():.0f}",
                         "跨團隊 tokens 中位數": f"{d.cross_tokens.median():.0f}",
                         "跨團隊訊息 tokens 中位數": f"{d.cross_msg_tokens.median():.0f}",
                         "團隊內 tokens 中位數": f"{d.team_tokens.median():.0f}",
                         "提問數 中位數": f"{d.n_msg_question.median():.0f}",
                         "run_tests 失敗／總次數（合計）": f"{int(d.n_run_tests_failed.sum())}/{int(d.n_run_tests.sum())}",
                         "denied 合計": int(d.n_denied.sum())})
    out.append(A.md_table(pd.DataFrame(rows)))
    out.append("\n欄位：跨團隊 tokens＝跨團隊訊息×收件人＋讀他服務合約（無隔離時另含讀他服務程式）；"
               "跨團隊訊息 tokens＝只算送出的跨團隊訊息；run_tests 失敗／總次數＝3 個 run 合計，代理人跑 `run_tests` 沒過的次數（整合失敗的代理指標；次數少、資訊有限）。\n")

    # 粒度效應：G6 − G2 的跨團隊量差距，在各條件下是否縮小
    out.append("## 粒度效應（G6 − G2 的跨團隊 tokens 中位數差）\n")
    eff = []
    for c in CONDS:
        a = df[(df.config == "G2") & (df.ablations == c)].cross_tokens
        b = df[(df.config == "G6") & (df.ablations == c)].cross_tokens
        if len(a) and len(b):
            eff.append({"條件": COND_ZH[c], "G2": f"{a.median():.0f}", "G6": f"{b.median():.0f}",
                        "G6 − G2": f"{b.median() - a.median():.0f}"})
    out.append(A.md_table(pd.DataFrame(eff)))
    fo = {g: df[(df.config == g) & (df.ablations == "full")] for g in ["G2", "G6"]}
    out.append(f"\n⚠️ 完整版 S0_G2 只有 {int(fo['G2'].ok.sum())}/{len(fo['G2'])} 成功、"
               f"S0_G6 {int(fo['G6'].ok.sum())}/{len(fo['G6'])}，這裡用全部 run（含失敗）。\n")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=False)
    for ax, col, title in ((axes[0], "cross_tokens", "跨團隊 tokens"), (axes[1], "team_tokens", "團隊內 tokens")):
        for j, g in enumerate(["G2", "G6"]):
            for i, c in enumerate(CONDS):
                d = df[(df.config == g) & (df.ablations == c)]
                x = i + (j - 0.5) * 0.3 + A.RNG.uniform(-0.04, 0.04, len(d))
                okm = d.ok.to_numpy()
                ax.scatter(x[okm], d[col][okm], s=40, color=A.COLOR[g], zorder=3, label=g if i == 0 else None)
                ax.scatter(x[~okm], d[col][~okm], s=40, marker="x", color=A.COLOR[g], zorder=3)
                if len(d):
                    ax.hlines(d[col].median(), i + (j - 0.5) * 0.3 - 0.1, i + (j - 0.5) * 0.3 + 0.1,
                              color=A.INK, lw=1.8)
        ax.set_xticks(range(len(CONDS)), [COND_ZH[c] for c in CONDS])
        ax.set_title(title, color=A.INK)
        A.style(ax)
    axes[0].legend(frameon=False)
    fig.suptitle("消融實驗：S0 情境（● success、× 失敗；橫線＝中位數）", color=A.INK)
    fig.tight_layout()
    fig.savefig(OUT / "ablation.png", dpi=180)
    plt.close(fig)
    out.append("圖：`ablation.png`。\n")
    (OUT / "summary.md").write_text("\n".join(out), encoding="utf-8")
    print(f"→ {OUT / 'summary.md'}")


if __name__ == "__main__":
    main()
