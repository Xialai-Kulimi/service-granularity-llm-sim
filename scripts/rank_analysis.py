"""主分析（2026-12-17 起）：情境內排名百分位，90 runs（原 60＋補實驗 30）。

uv run python scripts/rank_analysis.py   # 先跑 analyze_mvp.py --supp 產生 runs_summary_merged.csv
→ results/mvp_supp/rank_summary.md、rank_*.png

為什麼改用排名百分位：中位數標準化在 S3c 失效（S3c 跨團隊中位數在原 60 runs 為 55 tokens、
合併後為 0），單一情境的極小基準會把比值放大或歸零。排名百分位＝每個 run 在同情境（同一篩選）
內的平均排名 ÷ 該情境 run 數，範圍 (0, 1]，不受基準大小影響。
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_mvp as A  # noqa: E402

A._enable_supp()
OUT = A.REPO_ROOT / "results" / "mvp_supp"
ORDER = ["G2", "G2b", "G2c", "G3b", "G3", "G6"]  # 依 k，再依 C_cross
MEAS = ["cross", "team", "total"]


def rank_pct(d: pd.DataFrame, col: str) -> pd.Series:
    return d.groupby("scenario")[col].rank(pct=True)


def kw(d: pd.DataFrame, v: pd.Series, by: str = "config") -> tuple[float, float, float]:
    groups = [v[d[by] == g].to_numpy() for g in sorted(d[by].unique())]
    h, p = stats.kruskal(*groups)
    return h, p, h / (len(d) - 1)


def f(x: float, n: int = 2) -> str:
    return A.fmt_p(x) if n == "p" else f"{x:.{n}f}"


def main() -> None:
    df = A.load(OUT / "runs_summary_merged.csv")
    assert len(df) == 90
    ok = df[df.ok].copy()
    df["C_sum"] = df.config.map(df.groupby("config").apply(
        lambda d: d.groupby("scenario").C_cross.first().sum(), include_groups=False))
    ok["C_sum"] = ok.config.map(dict(zip(df.config, df.C_sum)))
    out = ["# 排名百分位主分析（自動產生：`uv run python scripts/rank_analysis.py`）\n",
           f"90 runs，success {len(ok)}。排名百分位＝同情境（同一樣本篩選）內的平均排名 ÷ run 數。"
           "所有 p 值未做多重比較校正。\n"]

    # ── RQ1：各切法 ──
    out.append("## RQ1：各切法的溝通量（排名百分位）\n")
    rows = []
    for m in MEAS:
        for lab, d in (("success", ok), ("全部", df)):
            v = rank_pct(d, f"{m}_tokens")
            h, p, e = kw(d, v)
            rows.append({"指標": A.MEASURE_ZH[m], "樣本": f"{lab}（n={len(d)}）",
                         **{g: f(v[d.config == g].median()) for g in ORDER},
                         "H": f(h), "p": A.fmt_p(p), "ε²": f(e)})
    out += [A.md_table(pd.DataFrame(rows)), ""]

    # 原始中位數（tokens，success）
    raw = [{"切法": g, "k": A.K[g], "success": f"{int(ok.config.eq(g).sum())}/15",
            **{A.MEASURE_ZH[m]: f"{ok[ok.config == g][f'{m}_tokens'].median():.0f}" for m in MEAS},
            "工作量": f"{ok[ok.config == g].work_completion_tokens.median():.0f}"} for g in ORDER]
    out += ["### 原始中位數（tokens，success）\n", A.md_table(pd.DataFrame(raw)), ""]
    h, p, _ = kw(ok, ok.work_completion_tokens)
    out.append(f"工作量（completion tokens）跨切法 KW H = {h:.2f}, p = {A.fmt_p(p)}。\n")

    # ── 服務數 vs 邊界位置 ──
    out.append("## 服務數與邊界位置（跨團隊，排名百分位，success）\n")
    v = rank_pct(ok, "cross_tokens")
    med = {g: v[ok.config == g].median() for g in ORDER}
    within = [(a, b, abs(med[a] - med[b])) for a, b in itertools.combinations(ORDER, 2) if A.K[a] == A.K[b]]
    between = [(a, b, abs(med[a] - med[b])) for a, b in itertools.combinations(ORDER, 2) if A.K[a] != A.K[b]]
    out.append("- 同服務數之內的差距：" + "；".join(f"{a}–{b} {x:.2f}" for a, b, x in within)
               + f"（中位數 {np.median([x for *_, x in within]):.2f}）")
    out.append("- 不同服務數之間的差距：" + "；".join(f"{a}–{b} {x:.2f}" for a, b, x in between)
               + f"（中位數 {np.median([x for *_, x in between]):.2f}）")
    h, p, e = kw(ok, v, by="k")
    out.append(f"- 只依服務數 k 分組：KW H = {h:.2f}, p = {A.fmt_p(p)}, ε² = {e:.2f}；"
               + "、".join(f"k={k} 中位數 {v[ok.k == k].median():.2f}（n={int(ok.k.eq(k).sum())}）" for k in (2, 3, 6)))
    for k in (2, 3):
        d = ok[ok.k == k]
        vv = v[ok.k == k]
        if d.config.nunique() > 2:
            h, p, e = kw(d, vv)
            out.append(f"- k={k} 內各切法：KW H = {h:.2f}, p = {A.fmt_p(p)}")
        else:
            a, b = d.config.unique()
            r = stats.mannwhitneyu(vv[d.config == a], vv[d.config == b])
            out.append(f"- k={k} 內 {a} vs {b}：MWU U = {r.statistic:.1f}, p = {A.fmt_p(r.pvalue)}")
    for a, b in (("G2", "G2b"), ("G2b", "G2c"), ("G2", "G2c"), ("G3", "G3b"), ("G2", "G6")):
        r = stats.mannwhitneyu(v[ok.config == a], v[ok.config == b])
        out.append(f"- {a} vs {b}：中位數 {med[a]:.2f} / {med[b]:.2f}，MWU p = {A.fmt_p(r.pvalue)}")
    hi = ok.C_sum >= 7
    r = stats.mannwhitneyu(v[hi], v[~hi])
    out.append(f"- （事後分組）5 情境 C_cross 合計 7 的切法（{', '.join(g for g in ORDER if ok[ok.config == g].C_sum.iloc[0] >= 7)}）"
               f" vs ≤5：中位數 {v[hi].median():.2f} / {v[~hi].median():.2f}，MWU p = {A.fmt_p(r.pvalue)}\n")

    # ── RQ2：C_cross 與實測 ──
    out.append("## RQ2：理論 C_cross vs 實測跨團隊量（排名百分位）\n")
    rows = []
    for lab, d in (("success", ok), ("全部", df)):
        vv = rank_pct(d, "cross_tokens")
        r_all = stats.spearmanr(d.C_cross, vv)
        sub = d.scenario.isin(["S0", "S3c"])
        r_in = stats.spearmanr(d.C_cross[sub], vv[sub])
        s1 = d.scenario == "S1a"
        r_s1 = stats.spearmanr(d.C_cross[s1], vv[s1])
        r_i = stats.spearmanr(d.I_pi, vv)
        rows.append({"樣本": f"{lab}（n={len(d)}）",
                     "全部情境 ρ（p）": f"{r_all.statistic:.2f}（{A.fmt_p(r_all.pvalue)}）",
                     "S0＋S3c ρ（p, n）": f"{r_in.statistic:.2f}（{A.fmt_p(r_in.pvalue)}, {int(sub.sum())}）",
                     "S1a ρ（p, n）": f"{r_s1.statistic:.2f}（{A.fmt_p(r_s1.pvalue)}, {int(s1.sum())}）",
                     "I(π) ρ（p）": f"{r_i.statistic:.2f}（{A.fmt_p(r_i.pvalue)}）"})
    out += [A.md_table(pd.DataFrame(rows)),
            "\nS1a 的 C_cross 只在 G2c（1）與其他切法（2）之間不同；S2、S5 在六種切法下 C_cross 都相同。\n"]

    # ── 成功率 ──
    out.append("## 成功率\n")
    ct = pd.crosstab(df.config, df.outcome).reindex(index=ORDER).fillna(0).astype(int)
    out += [A.md_table(ct.reset_index()), ""]
    obs = pd.crosstab(df.config, df.ok).to_numpy()
    chi = stats.chi2_contingency(obs, correction=False).statistic
    rng = np.random.default_rng(20261217)
    cnt = 0
    y = df.ok.to_numpy()
    for _ in range(10000):
        perm = rng.permutation(y)
        o = pd.crosstab(df.config.to_numpy(), perm).to_numpy()
        cnt += stats.chi2_contingency(o, correction=False).statistic >= chi - 1e-12
    out.append(f"切法間成功率：置換 χ² = {chi:.2f}，p = {(cnt + 1) / 10001:.3f}（10000 次）。")
    sc = pd.crosstab(df.scenario, df.ok)
    out.append("各情境 success：" + "、".join(f"{s} {int(sc.loc[s, True])}/{int(sc.loc[s].sum())}" for s in A.SCENARIOS) + "。\n")

    # ── 圖 ──
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), sharey=True)
    for ax, m in zip(axes, MEAS):
        vv = rank_pct(ok, f"{m}_tokens")
        for i, g in enumerate(ORDER):
            y = vv[ok.config == g].to_numpy()
            x = i + RNG_J.uniform(-0.12, 0.12, len(y))
            ax.scatter(x, y, s=16, color=A.COLOR[g], alpha=0.8, zorder=3)
            ax.hlines(np.median(y), i - 0.28, i + 0.28, color=A.INK, lw=1.8, zorder=4)
        ax.set_xticks(range(len(ORDER)), [f"{g}\nk={A.K[g]}\nΣC={int(ok[ok.config == g].C_sum.iloc[0])}" for g in ORDER], fontsize=8)
        ax.set_title(A.MEASURE_ZH[m], fontsize=10, color=A.INK)
        A.style(ax)
    axes[0].set_ylabel("情境內排名百分位（success）")
    fig.tight_layout()
    fig.savefig(OUT / "rank_by_config.png", dpi=200)
    out.append("圖：`rank_by_config.png`（橫線＝中位數；ΣC＝5 情境 C_cross 合計）。")

    (OUT / "rank_summary.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


RNG_J = np.random.default_rng(3)

if __name__ == "__main__":
    main()
