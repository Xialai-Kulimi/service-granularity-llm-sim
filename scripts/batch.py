"""批次跑實驗：切法 × 情境 × seed（× 消融），已完成的 run 會跳過，可中斷後續跑。

uv run python scripts/batch.py --plan mvp --parallel 4
uv run python scripts/batch.py --configs G2,G6 --scenarios S0 --seeds 1 --parallel 2
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from confinium.harness.engine import Run, RunSpec
from confinium.harness.llm import LLMConfig
from confinium.harness.scenarios import SCENARIOS
from confinium.system.runtime import REPO_ROOT

PLANS = {
    # §5.7 MVP：4 切法 × 5 情境 × N=3
    "mvp": dict(configs=["G2", "G3", "G3b", "G6"], scenarios=["S0", "S1a", "S2", "S3c", "S5"], seeds=[1, 2, 3]),
    # 補實驗（2026-12-17）：每個服務數多一種切法，只跑 ornith、不做消融
    "supp": dict(configs=["G2b", "G2c"], scenarios=["S0", "S1a", "S2", "S3c", "S5"], seeds=[1, 2, 3]),
    # §5.9 消融：只在兩個極端切法上做，S0 情境
    "ablation": dict(configs=["G2", "G6"], scenarios=["S0"], seeds=[1, 2, 3],
                     ablations=["no_isolation", "no_questions", "no_contracts"]),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", choices=sorted(PLANS))
    ap.add_argument("--configs", default="")
    ap.add_argument("--scenarios", default="")
    ap.add_argument("--seeds", default="")
    ap.add_argument("--ablations", default="", help="每個值各跑一組；'full' 代表不消融")
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    plan = dict(PLANS.get(a.plan, {}))
    configs = a.configs.split(",") if a.configs else plan["configs"]
    scenarios = a.scenarios.split(",") if a.scenarios else plan["scenarios"]
    seeds = [int(s) for s in a.seeds.split(",")] if a.seeds else plan["seeds"]
    abls = a.ablations.split(",") if a.ablations else plan.get("ablations", ["full"])

    missing = [s for s in scenarios if s not in SCENARIOS]
    if missing:
        print(f"尚未實作的情境：{missing}", file=sys.stderr)
        return 2

    specs = []
    for sc in scenarios:
        for cfg in configs:
            for abl in abls:
                for seed in seeds:
                    ab = frozenset() if abl == "full" else frozenset([abl])
                    spec = RunSpec(config=cfg, scenario=SCENARIOS[sc], seed=seed, ablations=ab, out_root=a.out)
                    if (a.out / spec.make_id() / "result.json").exists():
                        continue
                    specs.append(spec)
    print(f"待跑 {len(specs)} 個 run", flush=True)
    if a.dry_run:
        for s in specs:
            print(" ", s.make_id())
        return 0

    llm_cfg = LLMConfig.from_env()
    t0 = time.time()
    fails = 0

    def one(spec: RunSpec) -> dict:
        return Run(spec, llm_cfg).execute()

    with ThreadPoolExecutor(max_workers=a.parallel) as ex:
        futs = {ex.submit(one, s): s for s in specs}
        for i, f in enumerate(as_completed(futs), 1):
            s = futs[f]
            try:
                r = f.result()
                print(f"[{i}/{len(specs)}] {r['run_id']} {r['outcome']} rounds={r['rounds']} "
                      f"{r['seconds']}s（累計 {time.time() - t0:.0f}s）", flush=True)
            except Exception as e:  # 單一 run 出錯不影響其他 run
                fails += 1
                print(f"[{i}/{len(specs)}] {s.make_id()} 錯誤：{e!r}", flush=True)
                err = a.out / s.make_id() / "error.json"
                err.parent.mkdir(parents=True, exist_ok=True)
                err.write_text(json.dumps({"error": repr(e)}, ensure_ascii=False), encoding="utf-8")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
