"""檢查腳本共用：在單一行程內依切法組出所有服務（TestClient）。

這些腳本由 harness 以子行程執行，PYTHONPATH 指向某次 run 的工作區，
所以 import 到的 confinium 是代理人改過的那份程式碼，不是 repo 本身。
"""

from __future__ import annotations

import importlib
import json
import sys
import traceback
from contextlib import ExitStack


def assert_workspace_code() -> None:
    """防呆：確認 import 到的是工作區（cwd）裡的程式，而不是 repo 本身。"""
    from pathlib import Path

    import confinium

    here = Path(confinium.__file__).resolve()
    if not here.is_relative_to(Path.cwd().resolve()):
        raise RuntimeError(f"檢查腳本 import 到工作區以外的 confinium：{here}")


def build(config_name: str, stack: ExitStack) -> None:
    assert_workspace_code()
    from fastapi.testclient import TestClient

    from confinium.domain.spec import BLOCKS
    from confinium.system import runtime
    from confinium.system.gov_stub import create_gov_app
    from confinium.system.service import build_service_app
    from confinium.theory.scenarios import NAMED

    for b in BLOCKS:
        importlib.import_module(f"confinium.system.blocks.{b}.logic").reset_state()
    clients = {}
    for group in NAMED[config_name]:
        svc = runtime.service_name(group)
        clients[svc] = stack.enter_context(TestClient(build_service_app(group, svc)))
    clients["GOV"] = stack.enter_context(TestClient(create_gov_app()))
    runtime.configure(config_name=config_name, in_process_clients=clients, default_service="FE")


def service_of(config_name: str, block: str) -> str:
    from confinium.system import runtime
    from confinium.theory.scenarios import NAMED

    for group in NAMED[config_name]:
        if block in group:
            return runtime.service_name(group)
    return block


def report(checks: dict[str, bool], detail: str = "") -> None:
    """印出一行 JSON 結果；全部通過時結束碼 0。"""
    ok = bool(checks) and all(checks.values())
    print(json.dumps({"pass": ok, "checks": checks, "detail": detail[-3000:]}, ensure_ascii=False))
    sys.exit(0 if ok else 1)


def amount(v) -> int | None:
    """total_amount 可能是 int（v1）或 {"amount": int, ...}（S2 的 v2）。"""
    if isinstance(v, dict):
        v = v.get("amount")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def tb() -> str:
    return traceback.format_exc(limit=8)
