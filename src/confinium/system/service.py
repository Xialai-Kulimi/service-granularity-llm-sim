"""服務組裝器：依切法將指定區塊組成單一 FastAPI app，僅公開跨服務或 FE 使用的操作。"""

from __future__ import annotations

import importlib
import os
from collections.abc import Iterable
from typing import Any

from fastapi import FastAPI, HTTPException

from confinium.domain.spec import OPERATIONS
from confinium.system.runtime import configure_from_env, service_context, service_name
from confinium.theory.scenarios import NAMED


def exposed_rest_ops(blocks: Iterable[str]) -> list[str]:
    """回傳該服務擁有、且被其他服務或 FE 使用的 REST 操作名稱。"""
    svc_blocks = set(blocks)
    return [
        op.name
        for op in OPERATIONS.values()
        if op.kind == "rest"
        and op.owner in svc_blocks
        and any(consumer not in svc_blocks for consumer in op.consumers)
    ]


def subscribed_events(blocks: Iterable[str]) -> dict[str, list[str]]:
    """回傳該服務從外部接收的事件名稱 -> 服務內訂閱區塊清單。"""
    svc_blocks = set(blocks)
    events: dict[str, list[str]] = {}
    for op in OPERATIONS.values():
        if op.kind != "event" or op.owner in svc_blocks:
            continue
        local_consumers = [c for c in op.consumers if c in svc_blocks]
        if local_consumers:
            events[op.name] = local_consumers
    return events


def build_service_app(blocks: Iterable[str], svc_name: str | None = None) -> FastAPI:
    """為一組區塊建立 FastAPI app。"""
    svc_blocks = tuple(sorted(blocks))
    name = svc_name or service_name(svc_blocks)
    app = FastAPI(title=f"Confinium Service {name}", version="0.1.0")

    block_modules = {
        b: importlib.import_module(f"confinium.system.blocks.{b}.handlers")
        for b in svc_blocks
    }

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok", "service": name}

    for op_name in exposed_rest_ops(svc_blocks):
        op = OPERATIONS[op_name]
        mod = block_modules[op.owner]
        handler = mod.HANDLERS[op_name]
        req_model, resp_model = mod.OP_SCHEMAS[op_name]

        def _make_rest_endpoint(fn, req_cls, block_name: str):
            def endpoint(body):
                with service_context(name):
                    try:
                        return fn(body.model_dump(mode="json"))
                    except ValueError as exc:
                        raise HTTPException(status_code=400, detail=f"[{block_name}] {exc}") from exc
                    except Exception as exc:
                        raise HTTPException(
                            status_code=500,
                            detail=f"[{block_name}] {type(exc).__name__}: {exc}",
                        ) from exc

            endpoint.__annotations__ = {"body": req_cls}
            endpoint.__name__ = f"op_{op_name.replace('.', '_')}"
            return endpoint

        app.add_api_route(
            f"/ops/{op_name}",
            _make_rest_endpoint(handler, req_model, op.owner),
            methods=["POST"],
            response_model=resp_model,
            summary=op_name,
            tags=[op.owner],
        )

    for event_name, consumers in subscribed_events(svc_blocks).items():
        def _make_event_endpoint(ev_name: str, ev_consumers: list[str]):
            def endpoint(payload: dict[str, Any]):
                with service_context(name):
                    try:
                        for c in ev_consumers:
                            ev_handler = block_modules[c].EVENT_HANDLERS[ev_name]
                            ev_handler(payload)
                        return {"status": "ok"}
                    except Exception as exc:
                        raise HTTPException(
                            status_code=500,
                            detail=f"[{','.join(ev_consumers)}] {type(exc).__name__}: {exc}",
                        ) from exc

            endpoint.__name__ = f"event_{event_name.replace('.', '_')}"
            return endpoint

        app.add_api_route(
            f"/events/{event_name}",
            _make_event_endpoint(event_name, consumers),
            methods=["POST"],
            include_in_schema=False,
        )

    return app


def app_from_env() -> FastAPI:
    """供 uvicorn 工廠模式啟動服務行程使用。"""
    configure_from_env()
    config_name = os.environ.get("CONFINIUM_CONFIG", "G6")
    svc_name = os.environ["CONFINIUM_SERVICE"]
    partition = NAMED[config_name]
    for group in partition:
        if service_name(group) == svc_name:
            return build_service_app(group, svc_name)
    raise ValueError(f"在切法 {config_name} 中找不到服務 {svc_name}")
