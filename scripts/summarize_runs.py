"""把 runs/*/events.jsonl 彙整成一列一個 run 的 CSV（results/runs_summary.csv）。

溝通量定義（§5.5）：
- cross：跨團隊頻道訊息（送出量 sent，與乘上收件人數的接收量 recv）＋讀其他服務合約
         （＋消融 no_isolation 時讀他服務程式碼）
- team ：團隊頻道訊息＋讀同服務隊友程式碼＋讀自己服務的合約
- work ：代理人自己的生成 token（completion_tokens），不算溝通
每項都有 tokens / chars / gz_bytes 三種量法。
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from confinium.harness.scenarios import SCENARIOS
from confinium.system.runtime import REPO_ROOT

UNITS = ("tokens", "chars", "gz_bytes")


def summarize(run_dir: Path) -> dict | None:
    res_f = run_dir / "result.json"
    if not res_f.exists():
        return None
    res = json.loads(res_f.read_text(encoding="utf-8"))
    acc: dict[str, float] = defaultdict(float)
    fid = SCENARIOS[res["scenario"]].fidelity if res["scenario"] in SCENARIOS else {}
    received: list[str] = []
    for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        k, ch = e["kind"], e["channel"]
        if k.startswith("msg_"):
            if fid and fid["recipient"] in (e["to"] or []):
                received.append(e.get("body", ""))
            acc[f"n_msg_{ch}"] += 1
            acc[f"n_{k}"] += 1
            for u in UNITS:
                acc[f"{ch}_sent_{u}"] += e[u]
                acc[f"{ch}_recv_{u}"] += e[u] * e.get("n_recipients", 1)
                acc[f"{ch}_{u}"] += e[u] * e.get("n_recipients", 1)
        elif k in ("read_contract", "read_file", "search") and ch in ("cross", "team"):
            acc[f"n_{k}_{ch}"] += 1
            for u in UNITS:
                acc[f"{ch}_{u}"] += e[u]
                acc[f"{ch}_{k}_{u}"] += e[u]
        elif k == "llm_call":
            acc["n_llm_calls"] += 1
            acc["work_completion_tokens"] += e.get("completion_tokens") or 0
            acc["prompt_tokens"] += e.get("prompt_tokens") or 0
        elif k == "run_tests":
            acc["n_run_tests"] += 1
            acc["n_run_tests_failed"] += 0 if e.get("passed") else 1
        elif k == "publish_contract":
            acc["n_publish"] += 1
        elif k == "denied":
            acc["n_denied"] += 1
    if fid:  # H6：最終收件人收到的訊息涵蓋了多少原始變更內容
        text = "\n".join(received)
        hits = {name: bool(re.search(rx, text, re.I)) for name, rx in fid["items"].items()}
        acc["fidelity"] = round(100 * sum(hits.values()) / len(hits))
    row = {k: res[k] for k in ("run_id", "config", "scenario", "change_type", "seed", "model", "outcome", "rounds", "seconds")}
    row["ablations"] = "+".join(res["ablations"]) or "full"
    row["success"] = int(res["success"])
    row.update({k: int(v) for k, v in sorted(acc.items())})
    return row


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO_ROOT / "runs"
    rows = [r for d in sorted(root.iterdir()) if d.is_dir() and (r := summarize(d))]
    if not rows:
        print("沒有完成的 run")
        return
    cols = list(dict.fromkeys(k for r in rows for k in r))
    # 第二個參數是輸出路徑；v2 批次請用 results/runs_summary_v2.csv，不要覆蓋 v1 的 runs_summary.csv
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else REPO_ROOT / "results" / "runs_summary.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} runs → {out}")
    for r in rows:
        print(f"  {r['run_id']:<28} {r['outcome']:<10} rounds={r['rounds']:<3} "
              f"cross={r.get('cross_tokens', 0):<6} team={r.get('team_tokens', 0):<6} work={r.get('work_completion_tokens', 0)}")


if __name__ == "__main__":
    main()
