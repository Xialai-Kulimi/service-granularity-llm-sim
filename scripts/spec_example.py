"""論文附錄「可再現性」用的例子與節錄：全部由程式產生，不手抄。

uv run python scripts/spec_example.py
→ results/spec_example/
   spec_s0_table.tex     六種切法下各服務的公開規格（S0 要改哪些公開 schema、規格長度）
   spec_s0_excerpt.tex   G3 的 ES 服務規格中，S0 會改到的 s.lock_seats 與 SeatLock 節錄
   prompt_s0_G3_S.tex    S0、G3 下座位工程師 S 實際收到的系統提示與第 1 輪訊息
   tools_table.tex       代理人可用的工具（名稱與說明，取自 tool_specs）
   spec_example.md       以上內容的純文字版

做法：對每種切法用實驗平台同一套程式（Workspace.create → gen_contract.py）在暫存目錄
建立乾淨的基準工作區，讀出代理人呼叫 read_contract 時拿到的同一份文字；系統提示由
harness 的 Run 物件組出（不呼叫模型）。輸出不含時間戳，重跑結果相同。
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from confinium.domain.spec import BLOCKS
from confinium.harness.engine import Run, RunSpec, _fmt, tool_specs
from confinium.harness.llm import LLMConfig, measure
from confinium.harness.scenarios import SCENARIOS
from confinium.harness.workspace import Workspace, services
from confinium.system.runtime import REPO_ROOT
from confinium.theory.metrics import change_cost
from confinium.theory.scenarios import CHANGES, NAMED

OUT = REPO_ROOT / "results" / "spec_example"
CONFIGS = ("G2", "G2b", "G2c", "G3", "G3b", "G6")  # 論文的順序
S0_SCHEMAS = ("SeatLock", "Order")  # S0 要加 server_temp 的兩個 schema（theory/scenarios.py 的 CHANGES）


def tex(s: str) -> str:
    """純文字 → LaTeX（只處理這裡會出現的特殊字元）。"""
    rep = {"\\": r"\textbackslash{}", "_": r"\_", "{": r"\{", "}": r"\}", "#": r"\#",
           "%": r"\%", "&": r"\&", "$": r"\$", "~": r"\textasciitilde{}", "^": r"\^{}", "`": r"\textasciigrave{}"}
    return "".join(rep.get(c, c) for c in s)


def tt(s: str) -> str:
    return r"\texttt{" + tex(s) + "}"


def paper_label(group: tuple[str, ...]) -> str:
    """論文用的服務寫法（依 NAMED 的區塊順序，例如 MEN）。"""
    return "".join(group)


def contract_summary(config: str, root: Path) -> list[dict]:
    ws = Workspace.create(root / config, config)
    rows = []
    for group in NAMED[config]:
        svc = "".join(sorted(group))
        text = ws.contract_text(svc)
        oa = json.loads((ws.contracts_dir / f"{svc}.openapi.json").read_text(encoding="utf-8"))
        aa_path = ws.contracts_dir / f"{svc}.asyncapi.yaml"
        import yaml

        aa = yaml.safe_load(aa_path.read_text(encoding="utf-8")) if aa_path.exists() else {}
        rest = [p.removeprefix("/ops/") for p in oa.get("paths", {})]
        events = list((aa or {}).get("channels", {}) or {})
        schemas = set(oa.get("components", {}).get("schemas", {})) | set(
            ((aa or {}).get("components", {}) or {}).get("schemas", {}) or {})
        rows.append({
            "config": config, "service": svc, "label": paper_label(group), "blocks": group,
            "rest": rest, "events": events, "tokens": measure(text)["tokens"],
            "s0_schemas": [s for s in S0_SCHEMAS if s in schemas],
        })
    return rows


def s0_costs() -> dict[str, tuple[int, int]]:
    s0 = next(c for c in CHANGES if c.scenario == "S0")
    return {cfg: change_cost(s0, tuple(frozenset(g) for g in NAMED[cfg])) for cfg in CONFIGS}


def table_tex(rows: list[dict], costs: dict[str, tuple[int, int]]) -> str:
    out = [
        r"\begin{longtable}{l l >{\raggedright\arraybackslash}p{5.2cm} >{\raggedright\arraybackslash}p{3.0cm} r l}",
        r"\caption{情境 S0 在六種切法下各服務的公開規格（由 \texttt{scripts/spec\_example.py} 產生；切法後括號為 S0 的 $\ccross$／$\cintra$，服務後括號為程式內名稱）}\label{tab:spec_s0}\\",
        r"\toprule",
        r"切法 & 服務 & 公開 REST 操作 & 公開事件 & tokens & S0 要改 \\",
        r"\midrule\endfirsthead",
        r"\toprule",
        r"切法 & 服務 & 公開 REST 操作 & 公開事件 & tokens & S0 要改 \\",
        r"\midrule\endhead",
        r"\bottomrule\endfoot",
    ]
    for cfg in CONFIGS:
        sub = [r for r in rows if r["config"] == cfg]
        cc, ci = costs[cfg]
        for i, r in enumerate(sub):
            first = f"{cfg}（{cc}／{ci}）" if i == 0 else ""
            svc = r["label"] if r["label"] == r["service"] else f"{r['label']}（{r['service']}）"
            out.append(" & ".join([
                first, tt(svc),
                "、".join(tt(x) for x in r["rest"]) or "（無）",
                "、".join(tt(x) for x in r["events"]) or "（無）",
                f"{r['tokens']:,}",
                "、".join(tt(x) for x in r["s0_schemas"]) or "—",
            ]) + r" \\")
        out.append(r"\midrule" if cfg != CONFIGS[-1] else "")
    out.append(r"\end{longtable}")
    return "\n".join(x for x in out if x) + "\n"


def excerpt_tex(root: Path) -> str:
    """G3 中 S 與 O 分屬 ES 與 OP：O 要讀 ES 公開規格裡的 s.lock_seats 與 SeatLock。"""
    ws = Workspace(root / "G3", "G3")
    oa = json.loads((ws.contracts_dir / "ES.openapi.json").read_text(encoding="utf-8"))
    post = oa["paths"]["/ops/s.lock_seats"]["post"]
    # 節錄：省略 422 回應、tags、operationId 與各欄位的 title（論文內文會註明）
    post = {"summary": post["summary"], "requestBody": post["requestBody"],
            "responses": {"200": post["responses"]["200"]}}
    seatlock = dict(oa["components"]["schemas"]["SeatLock"])
    seatlock["properties"] = {k: {kk: vv for kk, vv in v.items() if kk != "title"}
                              for k, v in seatlock["properties"].items()}
    body = json.dumps({"paths": {"/ops/s.lock_seats": {"post": post}},
                       "components": {"schemas": {"SeatLock": seatlock}}}, indent=1, ensure_ascii=False)
    return "{\\footnotesize\n\\begin{verbatim}\n" + body + "\n\\end{verbatim}\n}\n"


def prompt_text(root: Path) -> tuple[str, str]:
    spec = RunSpec(config="G3", scenario=SCENARIOS["S0"], seed=1, out_root=root / "prompt")
    cfg = LLMConfig(base_url="http://unused", api_key="unused", model="ornith-1.5-35b-a3b")
    run = Run(spec, cfg)
    try:
        ag = run.agents["S"]
        first = f"【第 1 輪】你收到：\n\n" + "\n\n".join(_fmt(m) for m in ag.inbox)
        return ag.system, first
    finally:
        run.events.close()


def prompt_tex(system: str, first: str) -> str:
    def block(title: str, text: str) -> str:
        lines = [tex(ln) if ln.strip() else r"\smallskip" for ln in text.splitlines()]
        body = "\n".join(ln if ln == r"\smallskip" else ln + r"\par" for ln in lines)
        return (r"\noindent\textbf{" + title + "}\n" + r"\begin{quote}\footnotesize\sloppy" + "\n"
                + body + "\n" + r"\end{quote}" + "\n")
    return block("系統提示（role=system）", system) + block("第 1 輪的使用者訊息（role=user）", first)


def tools_tex() -> str:
    rows = [r"\begin{tabularx}{\textwidth}{l X}", r"\toprule", r"工具 & 說明（給模型的原文） \\", r"\midrule"]
    for s in tool_specs(set()):
        f = s["function"]
        args = "、".join(f["parameters"]["properties"]) or "無參數"
        rows.append(f"{tt(f['name'])} & {tex(f['description'])}（參數：{tex(args)}） \\\\")
    rows += [r"\bottomrule", r"\end{tabularx}"]
    return "\n".join(rows) + "\n"


def markdown(rows, costs, system, first) -> str:
    md = ["# 可再現性附錄的例子（自動產生：`uv run python scripts/spec_example.py`）", "",
          "## S0 在六種切法下各服務的公開規格", "",
          "| 切法 | S0 C_cross/C_intra | 服務（程式內名稱） | 公開 REST 操作 | 公開事件 | 規格 tokens | S0 要改的公開 schema |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        cc, ci = costs[r["config"]]
        md.append(f"| {r['config']} | {cc}/{ci} | {r['label']}（{r['service']}） | {', '.join(r['rest']) or '—'} | "
                  f"{', '.join(r['events']) or '—'} | {r['tokens']} | {', '.join(r['s0_schemas']) or '—'} |")
    md += ["", "## S0、G3 下座位工程師 S 的系統提示", "", "```", system, "```", "",
           "## 第 1 輪訊息", "", "```", first, "```", ""]
    return "\n".join(md)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    costs = s0_costs()
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        rows = [r for cfg in CONFIGS for r in contract_summary(cfg, root)]
        (OUT / "spec_s0_excerpt.tex").write_text(excerpt_tex(root), encoding="utf-8")
        system, first = prompt_text(root)
    assert {b for r in rows if r["config"] == "G6" for b in r["blocks"]} == set(BLOCKS)
    assert all(set(services(c)) - {"FE"} == {r["service"] for r in rows if r["config"] == c} for c in CONFIGS)
    (OUT / "spec_s0_table.tex").write_text(table_tex(rows, costs), encoding="utf-8")
    (OUT / "prompt_s0_G3_S.tex").write_text(prompt_tex(system, first), encoding="utf-8")
    (OUT / "tools_table.tex").write_text(tools_tex(), encoding="utf-8")
    (OUT / "spec_example.md").write_text(markdown(rows, costs, system, first), encoding="utf-8")
    print(f"→ {OUT}")
    for r in rows:
        print(r["config"], r["service"], r["tokens"], r["s0_schemas"], len(r["rest"]), len(r["events"]))


if __name__ == "__main__":
    main()
