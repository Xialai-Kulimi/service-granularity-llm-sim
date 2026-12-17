"""補實驗（2026-12-17）的切法對照表：同服務數之內 vs 不同服務數之間，哪個差距大。

uv run python scripts/supp_table.py   # 讀 results/mvp_supp/runs_summary_merged.csv（先跑 analyze_mvp.py --supp）
→ results/mvp_supp/supp_table.md

算法與 analyze_mvp.py 相同：ablations == "full"、缺值補 0、除以同情境中位數（主分析只用 success）。
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_mvp as A  # noqa: E402

A._enable_supp()
OUT = A.REPO_ROOT / "results" / "mvp_supp"


def main() -> None:
    df = A.load(OUT / "runs_summary_merged.csv")
    assert len(df) == 90, len(df)
    ok = df[df.ok].copy()
    for m in ("cross", "team", "total"):
        ok[f"{m}_n"] = A.scenario_normalized(ok, f"{m}_tokens")

    rows = []
    for g in A.CONFIGS:
        d, dall = ok[ok.config == g], df[df.config == g]
        cc = dall.groupby("scenario").C_cross.first()
        rows.append({"切法": g, "服務數 k": A.K[g], "I(π)": int(dall.I_pi.iloc[0]),
                     "5 情境 C_cross 合計": int(cc.sum()),
                     "C_cross（S0,S1a,S2,S3c,S5）": ",".join(str(int(cc[s])) for s in A.SCENARIOS),
                     "success": f"{len(d)}/{len(dall)}",
                     "跨團隊（標準化中位數）": round(d.cross_n.median(), 2),
                     "團隊內（標準化中位數）": round(d.team_n.median(), 2),
                     "總量（標準化中位數）": round(d.total_n.median(), 2)})
    tab = pd.DataFrame(rows)

    # 同服務數之內 vs 不同服務數之間：兩兩切法中位數差的絕對值
    def gaps(col: str) -> tuple[list, list]:
        med = dict(zip(tab["切法"], tab[col]))
        within, between = [], []
        for a, b in itertools.combinations(A.CONFIGS, 2):
            (within if A.K[a] == A.K[b] else between).append((a, b, abs(med[a] - med[b])))
        return within, between

    out = ["# 補實驗切法對照表（自動產生：`uv run python scripts/supp_table.py`）\n",
           f"資料：{len(df)} runs（原 60＋補實驗 30），success {int(df.ok.sum())}。"
           "標準化＝除以同情境（success 樣本）的中位數；新舊 run 合併重算基準。\n",
           A.md_table(tab), ""]
    for col in ("跨團隊（標準化中位數）", "團隊內（標準化中位數）", "總量（標準化中位數）"):
        w, b = gaps(col)
        out.append(f"## {col}：兩兩差距\n")
        out.append("- 同服務數之內：" + "；".join(f"{x}–{y} {v:.2f}" for x, y, v in w)
                   + f"（最大 {max(v for *_, v in w):.2f}）")
        out.append("- 不同服務數之間：" + "；".join(f"{x}–{y} {v:.2f}" for x, y, v in b)
                   + f"（最大 {max(v for *_, v in b):.2f}，中位數 {np.median([v for *_, v in b]):.2f}）\n")

    # 失敗原因
    fail = df[(~df.ok) & df.config.isin(["G2b", "G2c"])][["run_id", "outcome", "rounds"]]
    out += ["## 補實驗的失敗 run\n", A.md_table(fail), ""]
    (OUT / "supp_table.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
