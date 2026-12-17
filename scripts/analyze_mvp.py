"""MVP 批次（60 runs）的統計分析 → results/mvp/（PNG 圖＋summary.md）。

對應設計文件 §5.8：
- RQ1／H1：各切法的 cross／team／總溝通量（tokens、chars、gz_bytes 三種量法）＋ Kruskal–Wallis
- 成功率與到成功的輪數（切法 × 情境）
- RQ2／H2：理論 C_cross vs 實測跨團隊量（Spearman ρ）
- H5：總量 ~ α·C_cross + β·C_intra（＋情境固定效果），bootstrap 信賴區間
- H3：殘差依變更類型比較
- H6：S3c 保真度 vs 轉述層數
- H4：G3 vs G3b

失敗 run 的處理：主分析只用 success（「完成這個變更需要多少溝通」）；
同時用全部 60 runs 做敏感度分析，兩者都列在 summary.md。失敗 run 另外分開報。

用法：uv run python scripts/analyze_mvp.py [CSV] [RUNS_DIR] [--out DIR]
  預設：results/runs_summary.csv、runs/、results/mvp/（v1）。
  harness v2：uv run python scripts/analyze_mvp.py results/runs_summary_v2.csv runs_v2 --out results/mvp_v2
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from confinium.theory.metrics import change_cost, interface_info
from confinium.theory.scenarios import CHANGES, NAMED
from confinium.system.runtime import REPO_ROOT

plt.rcParams["font.family"] = ["Heiti TC", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False

CONFIGS = ["G2", "G3", "G3b", "G6"]
SCENARIOS = ["S0", "S1a", "S2", "S3c", "S5"]
UNITS = ["tokens", "chars", "gz_bytes"]
UNIT_ZH = {"tokens": "tokens", "chars": "字元", "gz_bytes": "gzip 位元組"}
MEASURES = ["cross", "team", "total"]
MEASURE_ZH = {"cross": "跨團隊", "team": "團隊內", "total": "總量（跨＋內）"}
K = {"G2": 2, "G3": 3, "G3b": 3, "G6": 6}
# 分類色板（dataviz 預設，固定順序：切法 → 顏色）
COLOR = {"G2": "#2a78d6", "G3": "#eb6834", "G3b": "#1baf7a", "G6": "#eda100"}
SCEN_COLOR = dict(zip(SCENARIOS, ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]))
INK, MUTED, GRID = "#1f2937", "#6b7280", "#e5e7eb"
# S3c 中「S 的變更要轉述幾層才到 O」（harness：hierarchy=True，跨團隊只能 lead 對 lead）
RELAY_LAYERS = {"G2": 0, "G3": 1, "G3b": 0, "G6": 0}
RNG = np.random.default_rng(20261126)
N_BOOT = 4000
BOOT_SEED = 7

OUT = REPO_ROOT / "results" / "mvp"


# ───────────────────────── 資料 ─────────────────────────

def load(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df = df[df["ablations"] == "full"].copy()
    num = [c for c in df.columns if c.startswith(("cross_", "team_", "n_", "work_"))]
    df[num] = df[num].fillna(0)  # 沒有該類事件時 CSV 是空字串 → 0
    for u in UNITS:
        df[f"total_{u}"] = df[f"cross_{u}"] + df[f"team_{u}"]
    partitions = {k: tuple(frozenset(g) for g in v) for k, v in NAMED.items()}
    changes = {c.scenario: c for c in CHANGES}
    cc = {(g, s): change_cost(changes[s], partitions[g]) for g in CONFIGS for s in SCENARIOS}
    df["C_cross"] = [cc[(g, s)][0] for g, s in zip(df.config, df.scenario)]
    df["C_intra"] = [cc[(g, s)][1] for g, s in zip(df.config, df.scenario)]
    df["I_pi"] = df.config.map({g: interface_info(p) for g, p in partitions.items()})
    df["k"] = df.config.map(K)
    df["ok"] = df.outcome == "success"
    return df


# ───────────────────────── 小工具 ─────────────────────────

def fmt_p(p: float) -> str:
    return "—" if p is None or np.isnan(p) else (f"{p:.3f}" if p >= 0.001 else "<0.001")


def kruskal(groups: list[np.ndarray]) -> tuple[float, float]:
    groups = [g for g in groups if len(g) > 0]
    if len(groups) < 2 or len(np.unique(np.concatenate(groups))) < 2:
        return np.nan, np.nan
    h, p = stats.kruskal(*groups)
    return float(h), float(p)


def epsilon_sq(h: float, n: int) -> float:
    """Kruskal–Wallis 效果量 ε² = H / (n − 1)。"""
    return h / (n - 1) if n > 1 and not np.isnan(h) else np.nan


def scenario_normalized(d: pd.DataFrame, col: str) -> pd.Series:
    """除以同情境（同一篩選下）的中位數，消掉「情境本身就比較難」的差異。"""
    med = d.groupby("scenario")[col].transform("median").replace(0, np.nan)
    return (d[col] / med).fillna(0)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=9)
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)


# ───────────────────────── RQ1／H1 ─────────────────────────

def rq1(df: pd.DataFrame, out: list[str]) -> None:
    out.append("## RQ1／H1：各切法的溝通量\n")
    out.append("主分析只用 success 的 run（n＝{}）；敏感度分析用全部 60 個 run（含失敗）。"
               "「情境標準化」＝每個值除以同情境的中位數，消掉情境難度差異後再比較切法。"
               "效果量 ε² = H/(n−1)。\n".format(int(df.ok.sum())))
    rows = []
    for u in UNITS:
        for m in MEASURES:
            col = f"{m}_{u}"
            for filt, d in (("success", df[df.ok]), ("全部", df)):
                for norm in (False, True):
                    vals = scenario_normalized(d, col) if norm else d[col]
                    h, p = kruskal([vals[d.config == g].to_numpy() for g in CONFIGS])
                    meds = {g: vals[d.config == g].median() for g in CONFIGS}
                    rows.append({"量法": UNIT_ZH[u], "指標": MEASURE_ZH[m], "樣本": filt,
                                 "情境標準化": "是" if norm else "否",
                                 **{f"中位數 {g}": (f"{meds[g]:.2f}" if norm else f"{meds[g]:.0f}") for g in CONFIGS},
                                 "H": f"{h:.2f}", "p": fmt_p(p), "ε²": f"{epsilon_sq(h, len(d)):.2f}",
                                 "_p": p, "_order": "<".join(sorted(CONFIGS, key=meds.get))})
    t = pd.DataFrame(rows)
    out.append(md_table(t.drop(columns=["_p", "_order"])))
    out.append("")

    # 穩健性：情境標準化在中位數很小的情境（S3c 的跨團隊量中位數約 160 tokens）會放大出極端比值，
    # 改用「情境內排名百分位」（不受尺度影響）再檢定一次
    out.append("### 穩健性：改用情境內排名百分位\n")
    out.append("除以情境中位數在中位數很小的情境（例如 S3c 的跨團隊量）會放大出極端比值；"
               "這裡改用每個 run 在同情境內的排名百分位（0～1）再做 Kruskal–Wallis。\n")
    rob = []
    for m in MEASURES:
        for filt, d in (("success", df[df.ok]), ("全部", df)):
            col = f"{m}_tokens"
            pr = d.groupby("scenario")[col].rank(pct=True)
            h, p = kruskal([pr[d.config == g].to_numpy() for g in CONFIGS])
            rob.append({"指標": MEASURE_ZH[m], "樣本": filt,
                        **{f"中位數 {g}": f"{pr[d.config == g].median():.2f}" for g in CONFIGS},
                        "H": f"{h:.2f}", "p": fmt_p(p)})
    out.append(md_table(pd.DataFrame(rob)))
    out.append("")

    # 三種量法是否一致
    out.append("### 三種量法的一致性\n")
    ok = df[df.ok]
    for m in MEASURES:
        r_tc = stats.spearmanr(df[f"{m}_tokens"], df[f"{m}_chars"]).statistic
        r_tg = stats.spearmanr(df[f"{m}_tokens"], df[f"{m}_gz_bytes"]).statistic
        out.append(f"- {MEASURE_ZH[m]}：run 層級 Spearman（全部 60 runs）tokens–字元 ρ = {r_tc:.3f}，"
                   f"tokens–gzip ρ = {r_tg:.3f}")
    agree = []
    for m in MEASURES:
        for filt in ("success", "全部"):
            for norm in ("否", "是"):
                sub = t[(t["指標"] == MEASURE_ZH[m]) & (t["樣本"] == filt) & (t["情境標準化"] == norm)]
                sig = ["顯著" if p < 0.05 else "不顯著" for p in sub["_p"]]
                orders = list(sub["_order"])
                agree.append({"指標": MEASURE_ZH[m], "樣本": filt, "情境標準化": norm,
                              "顯著性（tokens/字元/gzip）": "/".join(sig),
                              "中位數排序是否相同": "相同" if len(set(orders)) == 1 else "不同：" + "；".join(orders)})
    out.append("")
    out.append(md_table(pd.DataFrame(agree)))
    out.append("")

    # H1：U 型？
    out.append("### H1：依服務數 k 排列的中位數（success，tokens）\n")
    h1 = []
    for g in [g for g in ["G2", "G2b", "G2c", "G3b", "G3", "G6"] if g in CONFIGS]:
        d = ok[ok.config == g]
        h1.append({"切法": g, "k": K[g], "n": len(d),
                   **{MEASURE_ZH[m]: f"{d[f'{m}_tokens'].median():.0f}" for m in MEASURES},
                   "工作量（completion tokens）": f"{d.work_completion_tokens.median():.0f}"})
    out.append(md_table(pd.DataFrame(h1)))
    h, p = kruskal([ok.work_completion_tokens[ok.config == g].to_numpy() for g in CONFIGS])
    out.append(f"\n控制變項：工作量（completion tokens）跨切法 Kruskal–Wallis H = {h:.2f}, p = {fmt_p(p)}；"
               f"cross 與工作量的 Spearman ρ = {stats.spearmanr(ok.cross_tokens, ok.work_completion_tokens).statistic:.2f}"
               "（success）。\n")

    # 圖：每種量法一張，三個面板
    for u in UNITS:
        fig, axes = plt.subplots(1, 3, figsize=(12, 4.2))
        for ax, m in zip(axes, MEASURES):
            col = f"{m}_{u}"
            data = [df[(df.config == g) & df.ok][col].to_numpy() for g in CONFIGS]
            bp = ax.boxplot(data, widths=0.5, patch_artist=True, showfliers=False,
                            medianprops=dict(color=INK, lw=1.6), whiskerprops=dict(color=MUTED),
                            capprops=dict(color=MUTED), boxprops=dict(edgecolor=MUTED))
            for patch, g in zip(bp["boxes"], CONFIGS):
                patch.set_facecolor(COLOR[g] + "33")
            for i, g in enumerate(CONFIGS, start=1):
                for okv, mk in ((True, "o"), (False, "x")):
                    v = df[(df.config == g) & (df.ok == okv)][col].to_numpy()
                    x = i + RNG.uniform(-0.15, 0.15, len(v))
                    ax.scatter(x, v, s=22, marker=mk, color=COLOR[g], alpha=0.9 if okv else 0.7,
                               lw=1.2, zorder=3)
            ax.set_xticks(range(1, len(CONFIGS) + 1), [f"{g}\n(k={K[g]})" for g in CONFIGS])
            ax.set_title(MEASURE_ZH[m], fontsize=11, color=INK)
            style(ax)
        axes[0].set_ylabel(UNIT_ZH[u], color=INK)
        fig.suptitle(f"RQ1：各切法的溝通量（{UNIT_ZH[u]}）　箱形＝success；● success、× 失敗",
                     fontsize=11, color=INK)
        fig.tight_layout()
        fig.savefig(OUT / f"rq1_box_{u}.png", dpi=160)
        plt.close(fig)
    out.append(f"圖：`rq1_box_tokens.png`、`rq1_box_chars.png`、`rq1_box_gz_bytes.png`"
               "（箱形只畫 success；點含失敗 run，× 為失敗）。\n")


# ───────────────────────── 成功率 ─────────────────────────

def perm_chi2(table: np.ndarray, n_perm: int = 10000) -> float:
    """小樣本列聯表的置換檢定（以 χ² 統計量為檢定量）。"""
    labels = np.repeat(np.arange(table.shape[0]), table.sum(axis=1))
    outcome = np.concatenate([[1] * a + [0] * b for a, b in table])
    def chi(lbl):
        t = np.array([[np.sum((lbl == i) & (outcome == 1)), np.sum((lbl == i) & (outcome == 0))]
                      for i in range(table.shape[0])])
        return stats.chi2_contingency(t, correction=False)[0]
    obs = chi(labels)
    cnt = sum(chi(RNG.permutation(labels)) >= obs - 1e-12 for _ in range(n_perm))
    return (cnt + 1) / (n_perm + 1)


def success(df: pd.DataFrame, out: list[str]) -> None:
    out.append("## 成功率與到成功的輪數\n")
    tab = pd.crosstab(df.config, df.scenario, values=df.ok, aggfunc="sum").reindex(index=CONFIGS, columns=SCENARIOS)
    oc = pd.crosstab(df.config, df.outcome).reindex(index=CONFIGS).fillna(0).astype(int)
    rows = []
    for g in CONFIGS:
        r = {"切法": g, **{s: f"{int(tab.loc[g, s])}/3" for s in SCENARIOS},
             "合計": f"{int(tab.loc[g].sum())}/15"}
        for o in ("stalled", "stalled_no_progress"):
            r[o] = int(oc.loc[g].get(o, 0))
        rows.append(r)
    tot = {"切法": "合計", **{s: f"{int(tab[s].sum())}/12" for s in SCENARIOS},
           "合計": f"{int(tab.values.sum())}/60",
           "stalled": int((df.outcome == "stalled").sum()),
           "stalled_no_progress": int((df.outcome == "stalled_no_progress").sum())}
    out.append(md_table(pd.DataFrame(rows + [tot])))
    ct = np.array([[int(df[(df.config == g) & df.ok].shape[0]), int(df[(df.config == g) & ~df.ok].shape[0])]
                   for g in CONFIGS])
    p_all = perm_chi2(ct)
    p34 = stats.fisher_exact(ct[[1, 2]])[1]
    ct_s = np.array([[int(df[(df.scenario == s) & df.ok].shape[0]), int(df[(df.scenario == s) & ~df.ok].shape[0])]
                     for s in SCENARIOS])
    p_s = perm_chi2(ct_s)
    out.append(f"\n- 切法間成功率差異：置換 χ² 檢定 p = {fmt_p(p_all)}（4×2 表，10000 次置換）")
    out.append(f"- G3 vs G3b 成功率：Fisher exact p = {fmt_p(p34)}（{ct[1,0]}/15 vs {ct[2,0]}/15）")
    out.append(f"- 情境間成功率差異：置換 χ² 檢定 p = {fmt_p(p_s)}")
    out.append("- 失敗 run 的溝通量沒有丟掉：RQ1 的「全部」列與箱形圖上的 × 都含失敗 run；"
               "失敗的典型經過見 `qualitative.md`。\n")

    rr = df[df.ok].groupby(["config", "scenario"]).rounds.median().unstack().reindex(index=CONFIGS, columns=SCENARIOS)
    rows = [{"切法": g, **{s: ("—" if np.isnan(rr.loc[g, s]) else f"{rr.loc[g, s]:.0f}") for s in SCENARIOS},
             "全部 success 中位數": f"{df[df.ok & (df.config == g)].rounds.median():.0f}"} for g in CONFIGS]
    out.append("到成功的輪數（success 的中位數；— ＝該格沒有 success）：\n")
    out.append(md_table(pd.DataFrame(rows)))
    h, p = kruskal([df[df.ok & (df.config == g)].rounds.to_numpy() for g in CONFIGS])
    out.append(f"\n輪數跨切法 Kruskal–Wallis H = {h:.2f}, p = {fmt_p(p)}（success）。\n")

    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    im = ax.imshow(tab.values, cmap="Blues", vmin=0, vmax=3)
    ax.set_xticks(range(len(SCENARIOS)), SCENARIOS)
    ax.set_yticks(range(len(CONFIGS)), CONFIGS)
    for i, g in enumerate(CONFIGS):
        for j, s in enumerate(SCENARIOS):
            v = int(tab.loc[g, s])
            ax.text(j, i, f"{v}/3", ha="center", va="center", fontsize=10,
                    color="white" if v >= 2 else INK)
    ax.set_title("各「切法 × 情境」成功次數（N＝3）", fontsize=11, color=INK)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_xticks(np.arange(-.5, len(SCENARIOS)), minor=True)
    ax.set_yticks(np.arange(-.5, len(CONFIGS)), minor=True)
    ax.grid(which="minor", color="white", lw=2)
    ax.tick_params(which="minor", length=0)
    fig.tight_layout()
    fig.savefig(OUT / "success_heatmap.png", dpi=160)
    plt.close(fig)
    out.append("圖：`success_heatmap.png`。\n")


# ───────────────────────── RQ2／H2 ─────────────────────────

def h2(df: pd.DataFrame, out: list[str]) -> None:
    out.append("## RQ2／H2：理論 C_cross vs 實測跨團隊溝通量\n")
    th = df.groupby(["config", "scenario"])[["C_cross", "C_intra"]].first().unstack()
    rows = [{"切法": g, "I(π)": int(df[df.config == g].I_pi.iloc[0]),
             **{s: f"{th.loc[g, ('C_cross', s)]}／{th.loc[g, ('C_intra', s)]}" for s in SCENARIOS}}
            for g in CONFIGS]
    out.append("各格理論值（C_cross／C_intra）：\n")
    out.append(md_table(pd.DataFrame(rows)))
    out.append("\n⚠️ S1a、S2、S5 在四種切法的 C_cross 都相同，所以 C_cross 只在 S0、S3c 兩個情境內有變化；"
               "C_cross 只有 0、1、2 三個值，ρ 會有大量平手。\n")
    rows = []
    for u in UNITS:
        col = f"cross_{u}"
        for filt, d in (("success", df[df.ok]), ("全部", df)):
            r_run = stats.spearmanr(d.C_cross, d[col])
            cell = d.groupby(["config", "scenario"]).agg(C=("C_cross", "first"), y=(col, "median"),
                                                        I=("I_pi", "first"))
            r_cell = stats.spearmanr(cell.C, cell.y)
            r_I = stats.spearmanr(d.I_pi, d[col])
            # 情境內：每個 run 減去同情境中位數，再與 C_cross 相關（只有 S0、S3c 有變化）
            wd = d[d.scenario.isin(["S0", "S3c"])]
            dev = wd[col] - wd.groupby("scenario")[col].transform("median")
            r_within = stats.spearmanr(wd.C_cross, dev)
            rows.append({"量法": UNIT_ZH[u], "樣本": filt,
                         "run 層級 ρ（n）": f"{r_run.statistic:.2f}（{len(d)}），p={fmt_p(r_run.pvalue)}",
                         "格中位數 ρ（n）": f"{r_cell.statistic:.2f}（{len(cell)}），p={fmt_p(r_cell.pvalue)}",
                         "情境內 ρ（S0+S3c）": f"{r_within.statistic:.2f}（{len(wd)}），p={fmt_p(r_within.pvalue)}",
                         "探索：I(π) ρ": f"{r_I.statistic:.2f}，p={fmt_p(r_I.pvalue)}"})
    out.append(md_table(pd.DataFrame(rows)))
    out.append("\nH2 的預登錄門檻是 ρ ≥ 0.5。「情境內 ρ」把情境間的難度差異扣掉，只看 C_cross 在同一情境中變動時，實測量是否跟著變。"
               "「探索：I(π)」是事後加的，用靜態介面資訊量（切法的公開元素數）當預測。\n")

    ok = df[df.ok]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, s_list, title in ((axes[0], SCENARIOS, "全部情境"), (axes[1], ["S0", "S3c"], "只看 C_cross 有變化的 S0、S3c")):
        for s in s_list:
            d = ok[ok.scenario == s]
            x = d.C_cross + RNG.uniform(-0.12, 0.12, len(d))
            ax.scatter(x, d.cross_tokens, s=26, color=SCEN_COLOR[s], label=s, alpha=0.9, zorder=3)
        ax.set_xticks([0, 1, 2])
        ax.set_xlabel("理論 C_cross（要通知的外部服務數）", color=INK)
        ax.set_title(title, fontsize=11, color=INK)
        style(ax)
        ax.legend(fontsize=8, frameon=False, title="情境", title_fontsize=8)
    axes[0].set_ylabel("實測跨團隊溝通量（tokens）", color=INK)
    fig.suptitle("H2：理論預測 vs 實測（success）", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "h2_ccross_vs_measured.png", dpi=160)
    plt.close(fig)
    out.append("圖：`h2_ccross_vs_measured.png`。\n")


# ───────────────────────── H5／H3 ─────────────────────────

def ols(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.linalg.lstsq(X, y, rcond=None)[0]


def fe_cols(d: pd.DataFrame) -> list[np.ndarray]:
    return [(d.scenario == s).to_numpy(float) for s in SCENARIOS]


def fit_a(d: pd.DataFrame, col: str) -> float:
    """模型 A：總量 ~ γ·C_cross ＋ 情境 FE；γ ＝ α − β。"""
    X = np.column_stack([d.C_cross.to_numpy(float)] + fe_cols(d))
    return ols(X, d[col].to_numpy(float))[0]


def fit_c(d: pd.DataFrame, u: str) -> np.ndarray:
    """模型 C：跨團隊量 ~ α·C_cross ＋ FE；團隊內量 ~ β·C_intra ＋ FE（分開估，各自可識別）。"""
    Xa = np.column_stack([d.C_cross.to_numpy(float)] + fe_cols(d))
    Xb = np.column_stack([d.C_intra.to_numpy(float)] + fe_cols(d))
    return np.array([ols(Xa, d[f"cross_{u}"].to_numpy(float))[0],
                     ols(Xb, d[f"team_{u}"].to_numpy(float))[0]])


def fit_b(d: pd.DataFrame, col: str) -> np.ndarray:
    """模型 B：照公式 Ĉ = α·C_cross ＋ β·C_intra，不加截距、不加 FE（給 H3 算殘差）。"""
    X = np.column_stack([d.C_cross.to_numpy(float), d.C_intra.to_numpy(float)])
    return ols(X, d[col].to_numpy(float))


def strat_boot(d: pd.DataFrame, fn, n=N_BOOT) -> np.ndarray:
    """在每個「切法 × 情境」格內重抽 run（保留設計的平衡），回傳 fn 的 bootstrap 分布。"""
    rng = np.random.default_rng(BOOT_SEED)  # 每次呼叫用同一個種子：別的腳本重算也得到同樣的區間
    groups = [g.index.to_numpy() for _, g in d.groupby(["config", "scenario"])]
    res = []
    for _ in range(n):
        idx = np.concatenate([rng.choice(g, len(g), replace=True) for g in groups])
        res.append(fn(d.loc[idx]))
    return np.array(res)


def h5_h3(df: pd.DataFrame, out: list[str]) -> None:
    out.append("## H5：總量 ~ α·C_cross + β·C_intra（＋情境固定效果）\n")
    d0 = df[df.ok]
    X = np.column_stack([d0.C_cross.to_numpy(float), d0.C_intra.to_numpy(float)] + fe_cols(d0))
    rank = np.linalg.matrix_rank(X)
    out.append(f"**可識別性檢查**：設計文件的模型（C_cross、C_intra、5 個情境固定效果，共 {X.shape[1]} 個參數）"
               f"設計矩陣的秩只有 {rank}。原因：S1a、S2、S5 在四種切法的 (C_cross, C_intra) 完全相同；"
               "而在 S0、S3c 中 C_intra = 常數 − C_cross（S0：C_cross + C_intra = 2；S3c：= 1）。"
               "所以加了情境固定效果後，α、β **無法分別估計**，資料只能識別 **α − β**"
               "（把一件協調從團隊內移到跨團隊，總量多出多少）。\n")
    out.append("因此改報兩個可識別的模型：\n"
               "- **模型 A（總量＋情境固定效果）**：總量 ~ γ·C_cross ＋ 情境 FE，γ 估的是 α − β。\n"
               "- **模型 C（分開估，主結果）**：跨團隊量 ~ α·C_cross ＋ 情境 FE；團隊內量 ~ β·C_intra ＋ 情境 FE。"
               "α＝同一情境中多一個要通知的外部服務，跨團隊量多多少；β＝多一位要協調的隊友，團隊內量多多少。"
               "α、β 都只靠 S0、S3c 情境內的變化來估。\n"
               f"信賴區間：在每個「切法 × 情境」格內重抽 run 的 stratified bootstrap，{N_BOOT} 次，取 2.5%／97.5% 分位數。\n")

    rows = []
    for u in UNITS:
        col = f"total_{u}"
        for filt, d in (("success", df[df.ok]), ("全部", df)):
            d = d.reset_index(drop=True)
            ga = fit_a(d, col)
            ba = strat_boot(d, lambda x: fit_a(x, col))
            c = fit_c(d, u)
            bc = strat_boot(d, lambda x: fit_c(x, u))
            lo, hi = np.percentile(ba, [2.5, 97.5])
            a_lo, a_hi = np.percentile(bc[:, 0], [2.5, 97.5])
            b_lo, b_hi = np.percentile(bc[:, 1], [2.5, 97.5])
            if b_lo > 0:
                r_lo, r_hi = np.percentile(bc[:, 0] / bc[:, 1], [2.5, 97.5])
                ratio = f"{c[0]/c[1]:.1f} [{r_lo:.1f}, {r_hi:.1f}]"
            else:
                ratio = "β 的區間含 0，比值無法定義"
            rows.append({"量法": UNIT_ZH[u], "樣本": filt,
                         "A：α−β [95% CI]": f"{ga:.0f} [{lo:.0f}, {hi:.0f}]",
                         "C：α [95% CI]": f"{c[0]:.0f} [{a_lo:.0f}, {a_hi:.0f}]",
                         "C：β [95% CI]": f"{c[1]:.0f} [{b_lo:.0f}, {b_hi:.0f}]",
                         "C：α/β": ratio,
                         "P(α>β)（bootstrap）": f"{np.mean(bc[:, 0] > bc[:, 1]):.2f}"})
    out.append(md_table(pd.DataFrame(rows)))
    out.append("\n解讀提醒：β 只靠 4 個格（S0 的 G2、G3b；S3c 的 G2、G3b，C_intra = 1）對照同情境 C_intra = 0 的格來估，"
               "每格 N=3（success 更少）。\n")

    # H3：模型 B 的殘差依變更類型
    out.append("## H3：殘差依變更類型（結構 vs 行為）\n")
    out.append("用模型 B：照公式 Ĉ = α·C_cross ＋ β·C_intra 直接擬合（不加截距、不加情境 FE；"
               "加了 FE 的話，S3c 這個情境本身就吸收掉所有行為變更的殘差，無從比較）。"
               "殘差＝實測 − 預測，正值＝公式低估。⚠️ MVP 的行為變更只有 S3c 一個情境，"
               "所以「變更類型」與「情境」完全混淆，這裡的比較只是描述。\n")
    rows = []
    for u in UNITS:
        col = f"total_{u}"
        for filt, d in (("success", df[df.ok]), ("全部", df)):
            y = d[col].to_numpy(float)
            res = y - np.column_stack([d.C_cross, d.C_intra]).astype(float) @ fit_b(d, col)
            beh = d.change_type.to_numpy() == "behavioral"
            mw = stats.mannwhitneyu(res[beh], res[~beh], alternative="two-sided")
            rows.append({"量法": UNIT_ZH[u], "樣本": filt,
                         "行為 n": int(beh.sum()), "結構 n": int((~beh).sum()),
                         "行為 殘差中位數": f"{np.median(res[beh]):.0f}",
                         "結構 殘差中位數": f"{np.median(res[~beh]):.0f}",
                         "行為 |殘差|中位數": f"{np.median(np.abs(res[beh])):.0f}",
                         "結構 |殘差|中位數": f"{np.median(np.abs(res[~beh])):.0f}",
                         "Mann–Whitney p（殘差）": fmt_p(mw.pvalue)})
    out.append(md_table(pd.DataFrame(rows)))
    out.append("")

    # 每情境的殘差（success, tokens）給讀者看哪個情境被高估／低估
    d = df[df.ok]
    coef = fit_b(d, "total_tokens")
    d = d.assign(resid=d.total_tokens - np.column_stack([d.C_cross, d.C_intra]).astype(float) @ coef)
    out.append(f"模型 B 係數（success，tokens）：α = {coef[0]:.0f}、β = {coef[1]:.0f}。\n")
    rows = [{"情境": s, "變更類型": d[d.scenario == s].change_type.iloc[0], "n": int((d.scenario == s).sum()),
             "殘差中位數（tokens）": f"{d[d.scenario == s].resid.median():.0f}"} for s in SCENARIOS]
    out.append("各情境殘差（模型 B，success，tokens）：\n")
    out.append(md_table(pd.DataFrame(rows)))
    out.append("")

    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    for i, s in enumerate(SCENARIOS):
        v = d[d.scenario == s].resid.to_numpy()
        ax.scatter(i + RNG.uniform(-0.12, 0.12, len(v)), v, s=24, color=SCEN_COLOR[s], zorder=3)
        ax.hlines(np.median(v), i - 0.25, i + 0.25, color=INK, lw=1.6)
    ax.axhline(0, color=MUTED, lw=1)
    ax.set_xticks(range(len(SCENARIOS)),
                  [f"{s}\n({'行為' if s == 'S3c' else '結構'})" for s in SCENARIOS])
    ax.set_ylabel("殘差＝實測 − 預測（tokens）", color=INK)
    ax.set_title("H3：模型 B 殘差依情境（success；橫線＝中位數）", fontsize=11, color=INK)
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "h3_residuals.png", dpi=160)
    plt.close(fig)
    out.append("圖：`h3_residuals.png`。\n")


# ───────────────────────── H6 ─────────────────────────

def h6(df: pd.DataFrame, runs_dir: Path, out: list[str]) -> None:
    out.append("## H6：S3c 保真度 vs 轉述層數\n")
    out.append("保真度＝O 收到的所有訊息命中檢查清單的比例（`summarize_runs.py`）。"
               "轉述層數由 harness 規則決定（hierarchy＝跨團隊只能 lead 對 lead）：只有 G3 要經 E 轉述一層。"
               "「O 收到的訊息來源」直接從 events.jsonl 數。\n")
    rows = []
    for _, r in df[df.scenario == "S3c"].sort_values(["config", "seed"]).iterrows():
        src = Counter()
        f = runs_dir / r.run_id / "events.jsonl"
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                e = json.loads(line)
                if e["kind"].startswith("msg_") and "O" in (e.get("to") or []):
                    src[f"{e['from']}（{e['channel']}）"] += 1
        rows.append({"run": r.run_id, "切法": r.config, "轉述層數": RELAY_LAYERS[r.config],
                     "結果": r.outcome, "保真度 %": int(r.fidelity) if not pd.isna(r.fidelity) else "—",
                     "O 收到的訊息來源": "、".join(f"{k}×{v}" for k, v in src.items()) or "（無）"})
    out.append(md_table(pd.DataFrame(rows)))
    fid = df[df.scenario == "S3c"].fidelity.dropna()
    if len(fid) and fid.nunique() == 1:
        out.append(f"\n{len(fid)} 個 S3c run 的保真度全部是 {fid.iloc[0]:.0f}%，沒有變異，無法檢驗「隨層數下降」；"
                   "而且 MVP 的轉述最多只有 1 層。要檢驗 H6 需要更多層（例如 2 層轉述）或更長、更容易漏掉細節的變更內容。\n")
    else:
        out.append(f"\nS3c 保真度：{len(fid)} 個 run 有值，範圍 {fid.min():.0f}–{fid.max():.0f}%"
                   "（各切法見上表）。MVP 的轉述最多只有 1 層。\n")


# ───────────────────────── H4 ─────────────────────────

def h4(df: pd.DataFrame, out: list[str]) -> None:
    out.append("## H4：同樣 3 個服務，切在哪裡（G3 vs G3b）\n")
    out.append("理論上兩者只在 S0（C_cross 2 vs 1）和 S3c（1 vs 0）不同，其他情境預測相同。\n")
    rows = []
    for s in SCENARIOS + ["全部情境"]:
        sub = df if s == "全部情境" else df[df.scenario == s]
        a, b = sub[sub.config == "G3"], sub[sub.config == "G3b"]
        r = {"情境": s, "理論 C_cross G3/G3b": "—" if s == "全部情境" else f"{a.C_cross.iloc[0]}/{b.C_cross.iloc[0]}",
             "success G3/G3b": f"{int(a.ok.sum())}/{int(b.ok.sum())}"}
        for col in ("cross_tokens", "total_tokens"):
            if s == "全部情境":
                va, vb = scenario_normalized(sub[sub.ok], col)[sub[sub.ok].config == "G3"], \
                         scenario_normalized(sub[sub.ok], col)[sub[sub.ok].config == "G3b"]
                lab = f"{col}（情境標準化）"
                r[f"{lab} 中位數 G3/G3b"] = f"{va.median():.2f}/{vb.median():.2f}"
            else:
                va, vb = a[a.ok][col], b[b.ok][col]
                r[f"{col}（情境標準化） 中位數 G3/G3b"] = f"{va.median():.0f}/{vb.median():.0f}" if len(va) and len(vb) else "—"
            p = stats.mannwhitneyu(va, vb, alternative="two-sided").pvalue if len(va) and len(vb) else np.nan
            r[f"{col} MWU p"] = fmt_p(p)
        rows.append(r)
    t = pd.DataFrame(rows).rename(columns=lambda c: c.replace("（情境標準化） 中位數", " 中位數"))
    out.append(md_table(t))
    out.append("\n（success only；「全部情境」列是情境標準化後的值；每格 G3、G3b 的 success 數不同，見上表。各情境 n ≤ 3 對 3，"
               "Mann–Whitney 精確檢定在 3 對 3 時最小可能 p = 0.10，**單一情境內不可能達到 0.05**；有平手（例如很多 0）時 scipy 改用常態近似，p 會小於 0.10，但在這麼小的樣本不可靠。）\n")

    # 「切在哪裡」vs「切幾個」：同 k=3 的差距 vs 不同 k 的差距
    ok = df[df.ok]
    norm = scenario_normalized(ok, "cross_tokens")
    med = {g: norm[ok.config == g].median() for g in CONFIGS}
    out.append(f"情境標準化後的跨團隊量中位數：" + "、".join(f"{g} {med[g]:.2f}" for g in CONFIGS)
               + f"。同 k=3 的差距 |G3 − G3b| = {abs(med['G3'] - med['G3b']):.2f}；"
               f"k 最少 vs 最多 |G2 − G6| = {abs(med['G2'] - med['G6']):.2f}。\n")

    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for j, g in enumerate(["G3", "G3b"]):
        for i, s in enumerate(SCENARIOS):
            d = df[(df.config == g) & (df.scenario == s)]
            x = i + (j - 0.5) * 0.32 + RNG.uniform(-0.05, 0.05, len(d))
            ax.scatter(x[d.ok.to_numpy()], d[d.ok].cross_tokens, s=28, color=COLOR[g], zorder=3,
                       label=g if i == 0 else None)
            ax.scatter(x[~d.ok.to_numpy()], d[~d.ok].cross_tokens, s=28, marker="x", color=COLOR[g], zorder=3)
    ax.set_xticks(range(len(SCENARIOS)), SCENARIOS)
    ax.set_ylabel("跨團隊溝通量（tokens）", color=INK)
    ax.set_title("H4：G3 {MN}{ES}{OP} vs G3b {MN}{EP}{SO}（● success、× 失敗）", fontsize=11, color=INK)
    ax.legend(frameon=False, fontsize=9)
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "h4_g3_vs_g3b.png", dpi=160)
    plt.close(fig)
    out.append("圖：`h4_g3_vs_g3b.png`。\n")


# ───────────────────────── 補實驗（--supp） ─────────────────────────

def _enable_supp() -> None:
    """擴充成 6 種切法。不加 --supp 時維持原本 4 種，results/mvp_v2 可照舊重現。"""
    CONFIGS[:] = ["G2", "G2b", "G2c", "G3", "G3b", "G6"]
    K.update({"G2b": 2, "G2c": 2})
    COLOR.update({"G2b": "#7a5fd0", "G2c": "#3fa6c7"})
    # G2b：S 在 {MES}（lead M）、O 在 {OPN}（lead O）→ S 須先經 M 轉述，1 層；G2c：S、O 同服務，0 層
    RELAY_LAYERS.update({"G2b": 1, "G2c": 0})


def _merged_runs_dir(dirs: list[Path]) -> Path:
    """把多個 runs 目錄用 symlink 合成一個（h6 讀 events.jsonl 用）。"""
    merged = OUT / "_runs_merged"
    merged.mkdir(parents=True, exist_ok=True)
    for d in dirs:
        for r in d.iterdir():
            link = merged / r.name
            if r.is_dir() and not link.exists():
                link.symlink_to(r)
    return merged


# ───────────────────────── 主程式 ─────────────────────────

def main() -> None:
    global OUT
    ap = argparse.ArgumentParser(description="MVP 批次分析")
    ap.add_argument("csv", nargs="?", default=str(REPO_ROOT / "results" / "runs_summary.csv"))
    ap.add_argument("runs_dir", nargs="?", default=str(REPO_ROOT / "runs"))
    ap.add_argument("--out", default=str(OUT), help="輸出目錄（預設 results/mvp）")
    ap.add_argument("--supp", nargs=2, metavar=("SUPP_CSV", "SUPP_RUNS_DIR"),
                    help="併入補實驗（G2b、G2c，2026-12-17）：6 切法 × 5 情境 × N=3＝90 run")
    args = ap.parse_args()
    csv_path = Path(args.csv).resolve()
    runs_dir = Path(args.runs_dir).resolve()
    OUT = Path(args.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    cmd = " ".join(["uv run python scripts/analyze_mvp.py"] + sys.argv[1:])
    n_expect, data_desc = 60, f"`{csv_path.relative_to(REPO_ROOT)}`"
    if args.supp:
        _enable_supp()
        supp_csv = Path(args.supp[0]).resolve()
        merged = pd.concat([pd.read_csv(csv_path), pd.read_csv(supp_csv)], ignore_index=True)
        csv_path = OUT / "runs_summary_merged.csv"
        merged.to_csv(csv_path, index=False)
        runs_dir = _merged_runs_dir([runs_dir, Path(args.supp[1]).resolve()])
        n_expect = 90
        data_desc = f"`{Path(args.csv).resolve().relative_to(REPO_ROOT)}` ＋ `{supp_csv.relative_to(REPO_ROOT)}`"
    df = load(csv_path)
    assert len(df) == n_expect, f"預期 {n_expect} 個 MVP run，實際 {len(df)}"
    out = [f"# MVP 批次分析（自動產生：`{cmd}`）\n",
           f"資料：{data_desc}，{len(df)} runs ＝ {len(CONFIGS)} 切法 × 5 情境 × N=3；"
           f"模型 {df.model.iloc[0]}。success {int(df.ok.sum())}、"
           + "、".join(f"{k} {v}" for k, v in df.outcome.value_counts().items() if k != "success") + "。\n",
           "**檢定力**：每格只有 N=3，每個切法 15 個 run（主分析只用 success，更少）。"
           "所有 p 值都沒有做多重比較校正，應視為探索性；「不顯著」不等於「沒有差異」。\n"]
    rq1(df, out)
    success(df, out)
    h2(df, out)
    h5_h3(df, out)
    h6(df, runs_dir, out)
    h4(df, out)
    (OUT / "summary.md").write_text("\n".join(out), encoding="utf-8")
    print(f"→ {OUT / 'summary.md'}")


if __name__ == "__main__":
    main()
