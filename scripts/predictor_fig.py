"""論文圖：三種事前指標對跨團隊溝通量（情境內排名百分位，success）的預測力。

uv run python scripts/predictor_fig.py   # 需先有 results/mvp_supp/runs_summary_merged.csv
→ results/mvp_supp/predictors.png；ρ 印到 stdout（存成 results/mvp_supp/predictors.txt）
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_mvp as A  # noqa: E402
from rank_analysis import OUT, rank_pct  # noqa: E402

A._enable_supp()
RNG = np.random.default_rng(7)


def main() -> None:
    df = A.load(OUT / "runs_summary_merged.csv")
    ok = df[df.ok].copy()
    ok["r"] = rank_pct(ok, "cross_tokens")
    sub = ok[ok.scenario.isin(["S0", "S3c"])]
    panels = [
        ("服務數 $k$（全部情境）", ok, "k"),
        ("靜態介面大小 $I(\\pi)$（全部情境）", ok, "I_pi"),
        ("$C_{\\mathrm{cross}}$（S0＋S3c 情境內）", sub, "C_cross"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for ax, (title, d, col) in zip(axes, panels):
        xs = sorted(d[col].unique())
        span = (max(xs) - min(xs)) or 1
        for g in sorted(d.config.unique()):
            dd = d[d.config == g]
            x = dd[col].to_numpy(float) + RNG.uniform(-0.03, 0.03, len(dd)) * span
            ax.scatter(x, dd.r, s=16, color=A.COLOR[g], alpha=0.8, zorder=3, label=g)
        meds = [d[d[col] == x].r.median() for x in xs]
        ax.plot(xs, meds, color=A.INK, lw=1.6, marker="_", ms=14, zorder=4)
        rho = stats.spearmanr(d[col], d.r)
        ax.set_title(f"{title}\nρ = {rho.statistic:.2f}，p = {A.fmt_p(rho.pvalue)}，n = {len(d)}",
                     fontsize=9.5, color=A.INK)
        ax.set_xticks(xs)
        A.style(ax)
        print(f"{col}: rho={rho.statistic:.3f} p={rho.pvalue:.3f} n={len(d)}")
    axes[0].set_ylabel("跨團隊溝通量\n情境內排名百分位（success）")
    axes[2].legend(fontsize=7, frameon=False, loc="upper left", ncol=2)
    fig.tight_layout()
    fig.savefig(OUT / "predictors.png", dpi=200)

    # 敏感度：納入失敗 run（n=90）
    df["r"] = rank_pct(df, "cross_tokens")
    for col, d in (("k", df), ("I_pi", df), ("C_cross", df[df.scenario.isin(["S0", "S3c"])])):
        rho = stats.spearmanr(d[col], d.r)
        print(f"全部 {col}: rho={rho.statistic:.3f} p={rho.pvalue:.3f} n={len(d)}")
    h, p = stats.kruskal(*[df.r[df.k == k] for k in (2, 3, 6)])
    print(f"全部 依 k 分組 KW: H={h:.2f} p={p:.3f}")


if __name__ == "__main__":
    main()
