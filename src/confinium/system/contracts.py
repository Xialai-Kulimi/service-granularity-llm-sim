"""依切法為每個服務產生 OpenAPI JSON 與 AsyncAPI 2.6 YAML 契約文件。"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
from typing import Any

import yaml

from confinium.domain.spec import OPERATIONS
from confinium.system.runtime import REPO_ROOT, service_name
from confinium.system.service import build_service_app
from confinium.theory.scenarios import NAMED


def _build_asyncapi(blocks: tuple[str, ...], svc_name: str) -> dict[str, Any]:
    svc_blocks = set(blocks)
    channels: dict[str, Any] = {}
    schemas: dict[str, Any] = {}

    for op in OPERATIONS.values():
        if op.kind != "event" or op.owner not in svc_blocks:
            continue
        cross_consumers = [c for c in op.consumers if c not in svc_blocks]
        if not cross_consumers:
            continue

        mod = importlib.import_module(f"confinium.system.blocks.{op.owner}.handlers")
        event_model = mod.EVENT_SCHEMAS[op.name]
        model_schema = event_model.model_json_schema(ref_template="#/components/schemas/{model}")
        defs = model_schema.pop("$defs", {})
        schemas.update(defs)
        schemas[event_model.__name__] = model_schema

        channels[op.name] = {
            "publish": {
                "summary": f"{op.name} (consumers: {', '.join(cross_consumers)})",
                "message": {
                    "name": event_model.__name__,
                    "payload": {"$ref": f"#/components/schemas/{event_model.__name__}"},
                },
            }
        }

    return {
        "asyncapi": "2.6.0",
        "info": {
            "title": f"Confinium Service {svc_name} Events",
            "version": "0.1.0",
        },
        "channels": channels,
        "components": {"schemas": schemas},
    }


def generate_contracts(config_name: str, out_root: Path | None = None) -> Path:
    if config_name not in NAMED:
        raise ValueError(f"未知的切法：{config_name}")

    out_dir = (out_root or (REPO_ROOT / "contracts")) / config_name
    out_dir.mkdir(parents=True, exist_ok=True)

    for group in NAMED[config_name]:
        svc = service_name(group)
        app = build_service_app(group, svc)
        openapi_path = out_dir / f"{svc}.openapi.json"
        openapi_path.write_text(
            json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        asyncapi_doc = _build_asyncapi(group, svc)
        asyncapi_path = out_dir / f"{svc}.asyncapi.yaml"
        asyncapi_path.write_text(
            yaml.safe_dump(asyncapi_doc, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )

    return out_dir


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="產出各服務 OpenAPI / AsyncAPI 契約")
    parser.add_argument("--config", required=True, choices=sorted(NAMED))
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    out_dir = generate_contracts(args.config, args.out_dir)
    print(f"已產出 {args.config} 契約至 {out_dir}")


if __name__ == "__main__":
    main()
