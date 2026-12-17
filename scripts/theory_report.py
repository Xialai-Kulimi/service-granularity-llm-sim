"""理論層報告：窮舉 203 種切法，輸出 CSV、圖與摘要。

uv run python scripts/theory_report.py
"""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from confinium.theory.metrics import (
    OWNER, Change, all_partitions, boundary_contributions, change_cost, interface_info, label,
)
from confinium.theory.scenarios import CHANGES, NAMED

OUT = Path(__file__).resolve().parents[1] / "results" / "theory"
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams["font.family"] = ["Heiti TC", "sans-serif"]

# S5-noabs 是策略⑥的對照組，不算進標準工作量
WORKLOAD = [c for c in CHANGES if c.scenario != "S5-noabs"]


def evaluate(p):
    per = {c.scenario: change_cost(c, p) for c in CHANGES}
    cross = sum(per[c.scenario][0] for c in WORKLOAD)
    intra = sum(per[c.scenario][1] for c in WORKLOAD)
    return {"label": label(p), "k": len(p), "I": interface_info(p),
            "C_cross": cross, "C_intra": intra, "per": per}


rows = [evaluate(p) for p in all_partitions()]
by_label = {r["label"]: r for r in rows}
named = {name: by_label[label(tuple(frozenset(g) for g in groups))] for name, groups in NAMED.items()}

# H4：同一個 k 底下的最佳與最差切法（以 C_cross 為主、C_intra 為次）
extremes = {}
for k in sorted({r["k"] for r in rows}):
    group = sorted((r for r in rows if r["k"] == k), key=lambda r: (r["C_cross"], r["C_intra"], r["I"]))
    extremes[k] = (group[0], group[-1])


def balanced(r):
    sizes = {len(g) for g in r["label"].strip("{}").split("}{")}
    return len(sizes) == 1


# 穩健性：如果工作量不是我設計的情境，而是「每個介面元素各改一次」，切法排名還一樣嗎？
UNIFORM = [Change("U", (x,), "structural") for x in OWNER]
for r, p in zip(rows, all_partitions()):
    r["U_cross"] = sum(change_cost(c, p)[0] for c in UNIFORM)


def spearman(a, b):
    def ranks(v):
        order = sorted(range(len(v)), key=v.__getitem__)
        rk = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for t in range(i, j + 1):
                rk[order[t]] = (i + j) / 2
            i = j + 1
        return rk
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    return cov / (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5


def pareto(points):
    front = [r for r in points if not any(
        o["C_cross"] <= r["C_cross"] and o["C_intra"] <= r["C_intra"]
        and (o["C_cross"], o["C_intra"]) != (r["C_cross"], r["C_intra"]) for o in points)]
    return sorted({(r["C_cross"], r["C_intra"]) for r in front})


# ---- CSV ----
with open(OUT / "partitions.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["label", "k", "I", "C_cross", "C_intra"]
               + [f"{c.scenario}_{t}" for c in CHANGES for t in ("cross", "intra")])
    for r in sorted(rows, key=lambda r: (r["k"], r["C_cross"], r["C_intra"])):
        w.writerow([r["label"], r["k"], r["I"], r["C_cross"], r["C_intra"]]
                   + [v for c in CHANGES for v in r["per"][c.scenario]])

# ---- 圖 1：C_cross vs C_intra（203 種切法） ----
colors = plt.cm.viridis([i / 5 for i in range(6)])
fig, ax = plt.subplots(figsize=(7.5, 5.5))
jitter = {}
for r in rows:
    key = (r["C_cross"], r["C_intra"])
    n = jitter.get(key, 0)
    jitter[key] = n + 1
for (x, y), n in jitter.items():
    ks = [r["k"] for r in rows if (r["C_cross"], r["C_intra"]) == (x, y)]
    ax.scatter(x, y, s=30 + 18 * n, c=[colors[min(ks) - 1]], alpha=0.75, edgecolors="white", linewidths=0.6)
front = pareto(rows)
ax.plot([p[0] for p in front], [p[1] for p in front], "--", color="#C2410C", lw=1.2, label="帕雷托前緣")
spots = {}
for name, r in named.items():
    spots.setdefault((r["C_cross"], r["C_intra"]), []).append(f"{name} {r['label']}")
for (x, y), names in spots.items():
    ax.annotate("\n".join(names), (x, y), xytext=(8, 6),
                textcoords="offset points", fontsize=8.5, color="#0F172A")
for k in range(1, 7):
    ax.scatter([], [], c=[colors[k - 1]], label=f"k = {k}")
ax.legend(title="顏色＝該點最少的服務數", fontsize=8, title_fontsize=8, loc="upper right")
ax.set_xlabel("跨團隊成本 C_cross（需通知的外部團隊數，加總所有情境）")
ax.set_ylabel("團隊內成本 C_intra（需協調的隊友數）")
ax.set_title("203 種切法的溝通成本（點越大＝重疊的切法越多）")
ax.grid(alpha=0.25)
fig.tight_layout()
fig.savefig(OUT / "fig1_cross_vs_intra.png", dpi=200)

# ---- 圖 2：同一個 k 底下的 C_cross 分布（H4：切在哪裡 vs 切幾個） ----
fig, ax = plt.subplots(figsize=(7.5, 4.2))
for k in range(1, 7):
    ys = [r["C_cross"] for r in rows if r["k"] == k]
    xs = [k + ((i % 9) - 4) * 0.035 for i in range(len(ys))]
    ax.scatter(xs, ys, s=14, alpha=0.55, color=colors[k - 1])
    lo, hi = extremes[k]
    ax.plot([k, k], [lo["C_cross"], hi["C_cross"]], color="#334155", lw=1)
for name, r in named.items():
    ax.scatter(r["k"], r["C_cross"], marker="*", s=140, color="#C2410C", zorder=3)
    ax.annotate(name, (r["k"], r["C_cross"]), xytext=(7, -3), textcoords="offset points", fontsize=8.5)
ax.set_xlabel("服務數 k")
ax.set_ylabel("跨團隊成本 C_cross")
ax.set_title("同樣切成 k 個服務，切在哪裡的差異有多大")
ax.set_xticks(range(1, 7))
ax.grid(alpha=0.25)
fig.tight_layout()
fig.savefig(OUT / "fig2_cross_by_k.png", dpi=200)

# ---- 圖 3：介面資訊量 I(π) ----
fig, ax = plt.subplots(figsize=(7.5, 4.2))
for k in range(1, 7):
    ys = [r["I"] for r in rows if r["k"] == k]
    xs = [k + ((i % 9) - 4) * 0.035 for i in range(len(ys))]
    ax.scatter(xs, ys, s=14, alpha=0.55, color=colors[k - 1])
for name, r in named.items():
    ax.scatter(r["k"], r["I"], marker="*", s=140, color="#C2410C", zorder=3)
    ax.annotate(name, (r["k"], r["I"]), xytext=(7, -3), textcoords="offset points", fontsize=8.5)
ax.set_xlabel("服務數 k")
ax.set_ylabel("介面資訊量 I(π)（必須寫進公開文件的元素數）")
ax.set_title("一份完整的公開文件要描述多少件事")
ax.set_xticks(range(1, 7))
ax.grid(alpha=0.25)
fig.tight_layout()
fig.savefig(OUT / "fig3_interface_info.png", dpi=200)

# ---- 摘要 ----
lines = ["# 理論層結果摘要", "", f"切法總數：{len(rows)}", "",
         "## 指定切法", "", "| 名稱 | 切法 | k | I(π) | C_cross | C_intra |", "|---|---|---|---|---|---|"]
for name, r in named.items():
    lines.append(f"| {name} | `{r['label']}` | {r['k']} | {r['I']} | {r['C_cross']} | {r['C_intra']} |")
lines += ["", "## 各情境（C_cross / C_intra）", "",
          "| 情境 | 類型 | " + " | ".join(named) + " |", "|---|---|" + "---|" * len(named)]
for c in CHANGES:
    lines.append(f"| {c.scenario} | {c.kind} | "
                 + " | ".join(f"{r['per'][c.scenario][0]} / {r['per'][c.scenario][1]}" for r in named.values()) + " |")
lines += ["", "## 同一個 k 的最佳與最差切法（H4）", "",
          "| k | 切法數 | 最佳 | C_cross | 最差 | C_cross |", "|---|---|---|---|---|---|"]
for k, (lo, hi) in extremes.items():
    n = sum(1 for r in rows if r["k"] == k)
    lines.append(f"| {k} | {n} | `{lo['label']}` | {lo['C_cross']} | `{hi['label']}` | {hi['C_cross']} |")
lines += ["", "## 每服務人數相同時（團隊大小平衡）", "",
          "| k | 切法數 | 最佳 | C_cross / C_intra | 最差 | C_cross / C_intra |", "|---|---|---|---|---|---|"]
for k in (2, 3):
    group = sorted((r for r in rows if r["k"] == k and balanced(r)),
                   key=lambda r: (r["C_cross"], r["C_intra"]))
    lo, hi = group[0], group[-1]
    lines.append(f"| {k} | {len(group)} | `{lo['label']}` | {lo['C_cross']} / {lo['C_intra']} "
                 f"| `{hi['label']}` | {hi['C_cross']} / {hi['C_intra']} |")
rho_iu = spearman([r["I"] for r in rows], [r["U_cross"] for r in rows])
rho_cu = spearman([r["C_cross"] for r in rows], [r["U_cross"] for r in rows])
rho_ic = spearman([r["I"] for r in rows], [r["C_cross"] for r in rows])
lines += ["", "## 指標之間的一致性（203 種切法的 Spearman ρ）", "",
          f"- 情境工作量 C_cross vs 均勻工作量 C_cross：ρ = {rho_cu:.2f}（排名受情境設計影響多大）",
          f"- 靜態 I(π) vs 情境工作量 C_cross：ρ = {rho_ic:.2f}（文件最少 ≠ 變更最省？）",
          f"- 靜態 I(π) vs 均勻工作量 C_cross：ρ = {rho_iu:.2f}"]
lines += ["", "## 帕雷托前緣（C_cross, C_intra）", "", ", ".join(f"({x}, {y})" for x, y in front), "",
          "## 可解釋性範例：S3a（改共用 Ctx.locale）在 G6 的邊界貢獻", ""]
s3a = next(c for c in CHANGES if c.scenario == "S3a")
g6 = tuple(frozenset(g) for g in NAMED["G6"])
for (src, dst), v in sorted(boundary_contributions(s3a, g6).items()):
    lines.append(f"- {src} → {dst}：{v}")
(OUT / "summary.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
