"""Brief 01 基準售票系統驗收測試。"""

from __future__ import annotations

import ast
import importlib
import json
from contextlib import ExitStack
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from confinium.domain.spec import BLOCKS, OPERATIONS
from confinium.system import fe_client, runtime
from confinium.system.contracts import generate_contracts
from confinium.system.gov_stub import create_gov_app
from confinium.system.launch import Cluster
from confinium.system.service import build_service_app, exposed_rest_ops
from confinium.theory.scenarios import NAMED


def _reset_all_blocks() -> None:
    for b in BLOCKS:
        logic_mod = importlib.import_module(f"confinium.system.blocks.{b}.logic")
        logic_mod.reset_state()


def _setup_in_process(config_name: str, stack: ExitStack, log_path: Path) -> dict[str, TestClient]:
    _reset_all_blocks()
    clients: dict[str, TestClient] = {}
    for group in NAMED[config_name]:
        svc = runtime.service_name(group)
        app = build_service_app(group, svc)
        clients[svc] = stack.enter_context(TestClient(app))

    gov_app = create_gov_app()
    clients["GOV"] = stack.enter_context(TestClient(gov_app))

    runtime.configure(
        config_name=config_name,
        in_process_clients=clients,
        transport_log=log_path,
        default_service="FE",
    )
    return clients


@pytest.mark.parametrize("config_name", ["G2", "G3", "G3b", "G6"])
def test_purchase_flow_in_process(config_name: str, tmp_path: Path) -> None:
    """G2、G3、G3b、G6 四種切法各自用 TestClient 完整跑完購票流程。"""
    log_path = tmp_path / "transport.jsonl"
    with ExitStack() as stack:
        _setup_in_process(config_name, stack, log_path)
        result = fe_client.run_purchase_flow()

    assert result["token"]["token"].startswith("tok-user-1-")
    assert result["profile"]["display_name"] == "Alice Chen"
    assert len(result["events"]) == 2
    assert len(result["seats"]) == 20
    assert result["order"]["order_status"] == "PAID"
    assert result["order"]["total_amount"] == 3800 * 2
    assert len(result["order"]["items"]) == 2

    messages = [n["message"] for n in result["notifications"]]
    assert len(messages) == 2
    assert any("已建立" in m for m in messages)
    assert any("Alice Chen" in m and "已完成付款" in m for m in messages)


def test_blocks_have_no_cross_block_imports() -> None:
    """掃描 blocks/ 底下所有檔案，確認沒有任何區塊 import 另一個區塊。"""
    blocks_root = Path(runtime.REPO_ROOT) / "src" / "confinium" / "system" / "blocks"
    violations: list[str] = []

    for block in BLOCKS:
        block_dir = blocks_root / block
        other_blocks = set(BLOCKS) - {block}
        for py_file in sorted(block_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        parts = alias.name.split(".")
                        if "blocks" in parts:
                            idx = parts.index("blocks")
                            if idx + 1 < len(parts) and parts[idx + 1] in other_blocks:
                                violations.append(f"{py_file}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    if node.level >= 2:
                        # 相對層級 >= 2 會跳出當前區塊目錄
                        violations.append(f"{py_file}: relative import level={node.level} ({mod})")
                    parts = mod.split(".")
                    if "blocks" in parts:
                        idx = parts.index("blocks")
                        if idx + 1 < len(parts) and parts[idx + 1] in other_blocks:
                            violations.append(f"{py_file}: from {mod} import ...")
                    if mod.endswith("blocks") and any(a.name in other_blocks for a in node.names):
                        violations.append(f"{py_file}: from {mod} import ...")

    assert not violations, f"偵測到跨區塊 import：{violations}"


def test_cross_service_call_counts_across_partitions(tmp_path: Path) -> None:
    """同一購票流程在四種切法下，跨服務呼叫次數：G6 最多、G2 最少（從 runs/transport.jsonl 統計）。"""
    log_path = runtime.DEFAULT_LOG_PATH
    counts: dict[str, int] = {}

    for config_name in ("G2", "G3", "G3b", "G6"):
        if log_path.exists():
            log_path.unlink()

        with ExitStack() as stack:
            _setup_in_process(config_name, stack, log_path)
            result = fe_client.run_purchase_flow()
            assert result["order"]["order_status"] == "PAID"

        entries = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert all(e["success"] is True for e in entries)
        counts[config_name] = len(entries)

    assert counts["G2"] == min(counts.values())
    assert counts["G6"] == max(counts.values())
    assert counts["G2"] < counts["G3"] < counts["G3b"] < counts["G6"], counts


@pytest.mark.parametrize("config_name", ["G3", "G6"])
def test_gov_format_v2_fails_at_p(
    config_name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """GOV_FORMAT=v2 時購票流程會失敗在 P，且 O 會釋放已鎖定座位。"""
    monkeypatch.setenv("GOV_FORMAT", "v2")
    log_path = tmp_path / "transport.jsonl"

    with ExitStack() as stack:
        _setup_in_process(config_name, stack, log_path)
        with pytest.raises(RuntimeError, match=r"\[P\].*carrier_code"):
            fe_client.run_purchase_flow()

        # 確認 O 的補償交易有把鎖住的座位釋放回 AVAILABLE
        with runtime.service_context("FE"):
            seat_map = runtime.call(
                "s.get_seat_map",
                {
                    "ctx": {
                        "request_id": "req-check",
                        "locale": "zh-TW",
                        "user": {"user_id": "user-1"},
                    },
                    "event_id": "evt-1",
                },
            )
            a1 = next(s for s in seat_map["seats"] if s["seat_id"] == "A1")
            assert a1["seat_status"] == "AVAILABLE"


def test_service_exposes_only_external_operations() -> None:
    """同服務內部使用的操作（如 G3 的 p.charge、e.get_venue_layout）不對外公開。"""
    assert set(exposed_rest_ops(("O", "P"))) == {"o.create_order", "o.get_order"}
    assert set(exposed_rest_ops(("E", "S"))) == {
        "e.list_events",
        "e.get_event",
        "s.get_seat_map",
        "s.lock_seats",
        "s.release_seats",
    }
    g6_exposed = sum(len(exposed_rest_ops((b,))) for b in BLOCKS)
    expected_block_rest = sum(
        1 for op in OPERATIONS.values() if op.kind == "rest" and op.owner in BLOCKS
    )
    assert g6_exposed == expected_block_rest


def test_contracts_generation_g3_and_g6(tmp_path: Path) -> None:
    """驗證 contracts.py 產生正確數量的 OpenAPI JSON 與跨服務 AsyncAPI YAML。"""
    g3_dir = generate_contracts("G3", out_root=tmp_path)
    assert (g3_dir / "MN.openapi.json").exists()
    assert (g3_dir / "ES.openapi.json").exists()
    assert (g3_dir / "OP.openapi.json").exists()

    op_openapi = json.loads((g3_dir / "OP.openapi.json").read_text(encoding="utf-8"))
    assert set(op_openapi["paths"].keys()) == {"/ops/o.create_order", "/ops/o.get_order"}

    op_asyncapi = yaml.safe_load((g3_dir / "OP.asyncapi.yaml").read_text(encoding="utf-8"))
    assert op_asyncapi["asyncapi"] == "2.6.0"
    assert set(op_asyncapi["channels"].keys()) == {"o.order_created", "o.order_paid"}

    g6_dir = generate_contracts("G6", out_root=tmp_path)
    assert len(list(g6_dir.glob("*.openapi.json"))) == 6


def test_launch_real_multiprocess_g3(tmp_path: Path) -> None:
    """啟動真實 uvicorn 多行程（G3 + GOV）執行一次完整購票流程。"""
    log_path = tmp_path / "transport.jsonl"
    with Cluster("G3", runs_dir=tmp_path) as cluster:
        ports_file = tmp_path / "G3" / "ports.json"
        assert ports_file.exists()
        data = json.loads(ports_file.read_text(encoding="utf-8"))
        assert set(data["urls"].keys()) == {"MN", "ES", "OP", "GOV"}

        runtime.configure(
            config_name="G3",
            service_urls=cluster.urls,
            transport_log=log_path,
            default_service="FE",
        )
        result = fe_client.run_purchase_flow()
        assert result["order"]["order_status"] == "PAID"
        assert len(result["notifications"]) == 2
