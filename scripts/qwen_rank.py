"""第二個模型（Qwen3.8 Flash Next，原 4 切法 × 5 情境 × 3 seed）的排名百分位對照。
uv run python scripts/qwen_rank.py > results/mvp_supp/qwen_rank.txt
資料 results/runs_summary_qwen38.csv 取自分支 claude/confinium-rerun-qwen38-20e205。"""
import sys
sys.path.insert(0, "scripts")
import analyze_mvp as A
from scipy import stats
df = A.load("results/runs_summary_qwen38.csv")
df = df[df.ablations == "full"] if "ablations" in df else df
print(len(df), df.ok.sum())
for lab, d in (("success", df[df.ok]), ("all", df)):
    d = d.copy()
    for m in ("cross","team","total"):
        d[m+"_r"] = d.groupby("scenario")[m+"_tokens"].rank(pct=True)
    r = d.cross_r
    sub = d.scenario.isin(["S0","S3c"])
    for col, dd in (("k", d), ("I_pi", d), ("C_cross", d[sub])):
        rr = stats.spearmanr(dd[col], dd.cross_r)
        print(lab, col, round(rr.statistic,2), round(rr.pvalue,3), len(dd))
    for m in ("cross","team","total"):
        g=[d[d.config==c][m+"_r"] for c in sorted(d.config.unique())]
        h,p=stats.kruskal(*g); print(lab,m,"KW",round(h,2),round(p,3), {c: round(d[d.config==c][m+"_r"].median(),2) for c in sorted(d.config.unique())})
    a=d[d.config=="G3"].cross_r; b=d[d.config=="G3b"].cross_r
    print(lab,"G3 vs G3b", round(a.median(),2), round(b.median(),2), round(stats.mannwhitneyu(a,b).pvalue,3))
