"""產生（發布）一個或全部服務的合約到工作區的 contracts/<config>/。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--service", default=None, help="只發布這個服務；省略時全部")
    args = ap.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _cluster import assert_workspace_code

    assert_workspace_code()
    from confinium.system.contracts import _build_asyncapi
    from confinium.system.runtime import service_name
    from confinium.system.service import build_service_app
    from confinium.theory.scenarios import NAMED

    args.out.mkdir(parents=True, exist_ok=True)
    for group in NAMED[args.config]:
        svc = service_name(group)
        if args.service and svc != args.service:
            continue
        app = build_service_app(group, svc)
        (args.out / f"{svc}.openapi.json").write_text(
            json.dumps(app.openapi(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        (args.out / f"{svc}.asyncapi.yaml").write_text(
            yaml.safe_dump(_build_asyncapi(group, svc), sort_keys=False, allow_unicode=True), encoding="utf-8")
        print(svc)


if __name__ == "__main__":
    main()
