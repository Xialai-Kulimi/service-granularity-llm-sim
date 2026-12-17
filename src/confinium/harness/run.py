"""跑一次實驗：uv run python -m confinium.harness.run --config G2 --scenario S0 --seed 1"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from confinium.harness.engine import ABLATIONS, Run, RunSpec
from confinium.harness.llm import LLMConfig
from confinium.harness.scenarios import SCENARIOS
from confinium.system.runtime import REPO_ROOT
from confinium.theory.scenarios import NAMED


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True, choices=sorted(NAMED))
    ap.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--max-rounds", type=int, default=30)
    ap.add_argument("--ablate", default="", help=f"逗號分隔：{', '.join(sorted(ABLATIONS))}")
    ap.add_argument("--model", default=None)
    ap.add_argument("--temperature", type=float, default=None)
    ap.add_argument("--thinking", action="store_true")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "runs")
    ap.add_argument("--run-id", default=None)
    a = ap.parse_args(argv)

    spec = RunSpec(
        config=a.config, scenario=SCENARIOS[a.scenario], seed=a.seed, max_rounds=a.max_rounds,
        ablations=frozenset(x for x in a.ablate.split(",") if x), run_id=a.run_id, out_root=a.out,
    )
    cfg = LLMConfig.from_env(model=a.model, temperature=a.temperature, thinking=a.thinking or None)
    result = Run(spec, cfg).execute()
    print(json.dumps({k: v for k, v in result.items() if k != "hidden"}, ensure_ascii=False))
    print("hidden:", json.dumps(result["hidden"].get("checks"), ensure_ascii=False))
    return result


if __name__ == "__main__":
    main()
