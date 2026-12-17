"""傳輸抽象層：同服務直接呼叫 handler，跨服務走 HTTP 並記錄至 runs/transport.jsonl。"""

from __future__ import annotations

import importlib
import json
import os
import threading
from collections.abc import Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from confinium.domain.spec import BLOCKS, OPERATIONS
from confinium.theory.scenarios import NAMED

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LOG_PATH = REPO_ROOT / "runs" / "transport.jsonl"

_current_service: ContextVar[str | None] = ContextVar("confinium_current_service", default=None)
_log_lock = threading.Lock()


def service_name(blocks: Iterable[str]) -> str:
    """依規則將區塊字母排序相連作為服務名稱（例如 MN、ES、OP）。"""
    return "".join(sorted(blocks))


class _RuntimeState:
    def __init__(self) -> None:
        self.block_to_service: dict[str, str] = {}
        self.service_urls: dict[str, str] = {}
        self.in_process_clients: dict[str, Any] = {}
        self.transport_log: Path = DEFAULT_LOG_PATH
        self.default_service: str = "FE"
        self.configure_partition("G6")

    def configure_partition(self, config_name: str) -> None:
        partition = NAMED[config_name]
        mapping = {b: service_name(group) for group in partition for b in group}
        for b in BLOCKS:
            mapping.setdefault(b, b)
        mapping["FE"] = "FE"
        mapping["GOV"] = "GOV"
        self.block_to_service = mapping


_state = _RuntimeState()


def get_block_to_service() -> dict[str, str]:
    return dict(_state.block_to_service)


def get_transport_log_path() -> Path:
    return _state.transport_log


def configure(
    *,
    config_name: str = "G6",
    service_urls: dict[str, str] | None = None,
    in_process_clients: dict[str, Any] | None = None,
    transport_log: Path | str | None = None,
    default_service: str = "FE",
) -> None:
    """設定目前 runtime 的切法、服務位址（或 TestClient）與傳輸 log 路徑。"""
    _state.configure_partition(config_name)
    _state.service_urls = dict(service_urls or {})
    _state.in_process_clients = dict(in_process_clients or {})
    _state.transport_log = Path(transport_log) if transport_log else DEFAULT_LOG_PATH
    _state.default_service = default_service


def configure_from_env() -> None:
    """供 launch.py 啟動的子行程從環境變數初始化 runtime。"""
    config_name = os.environ.get("CONFINIUM_CONFIG", "G6")
    svc_name = os.environ.get("CONFINIUM_SERVICE", "FE")
    ports_file = os.environ.get("CONFINIUM_PORTS_FILE")
    log_file = os.environ.get("CONFINIUM_TRANSPORT_LOG")

    service_urls: dict[str, str] = {}
    if ports_file and Path(ports_file).exists():
        data = json.loads(Path(ports_file).read_text(encoding="utf-8"))
        service_urls = data.get("urls", {})

    configure(
        config_name=config_name,
        service_urls=service_urls,
        in_process_clients=None,
        transport_log=log_file or DEFAULT_LOG_PATH,
        default_service=svc_name,
    )


@contextmanager
def service_context(svc_name: str):
    """暫時切換目前執行脈絡所屬的服務名稱（支援單行程多服務測試）。"""
    token = _current_service.set(svc_name)
    try:
        yield
    finally:
        _current_service.reset(token)


def get_current_service() -> str:
    return _current_service.get() or _state.default_service


def _load_block_module(block: str):
    return importlib.import_module(f"confinium.system.blocks.{block}.handlers")


def _write_transport_log(
    source_service: str,
    target_service: str,
    op_name: str,
    kind: str,
    success: bool,
    error: str | None = None,
) -> None:
    entry: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source_service": source_service,
        "target_service": target_service,
        "op": op_name,
        "kind": kind,
        "success": success,
    }
    if error is not None:
        entry["error"] = error
    line = json.dumps(entry, ensure_ascii=False)
    with _log_lock:
        _state.transport_log.parent.mkdir(parents=True, exist_ok=True)
        with _state.transport_log.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def _http_post(target_service: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    client = _state.in_process_clients.get(target_service)
    if client is not None:
        resp = client.post(path, json=payload)
    else:
        base_url = _state.service_urls.get(target_service)
        if not base_url:
            raise RuntimeError(f"找不到目標服務 {target_service} 的連線位址（path={path}）")
        resp = httpx.post(f"{base_url}{path}", json=payload, timeout=10.0)

    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code} from {target_service}{path}: {resp.text}")
    return resp.json()


def call(op_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """呼叫 REST 操作：同服務直接呼叫 handler，跨服務走 HTTP POST /ops/<op_name>。"""
    op = OPERATIONS[op_name]
    if op.kind != "rest":
        raise ValueError(f"{op_name} 不是 rest 操作，請改用 publish()")

    src = get_current_service()
    dst = _state.block_to_service[op.owner]

    if src == dst:
        mod = _load_block_module(op.owner)
        handler = mod.HANDLERS[op_name]
        return handler(payload)

    success = False
    error_msg: str | None = None
    try:
        result = _http_post(dst, f"/ops/{op_name}", payload)
        success = True
        return result
    except Exception as exc:
        error_msg = str(exc)
        raise
    finally:
        _write_transport_log(src, dst, op_name, "rest", success, error_msg)


def publish(event_name: str, payload: dict[str, Any]) -> None:
    """發布領域事件：同服務訂閱者直接呼叫，跨服務訂閱者走 HTTP POST /events/<event_name>。"""
    op = OPERATIONS[event_name]
    if op.kind != "event":
        raise ValueError(f"{event_name} 不是 event，請改用 call()")

    src = get_current_service()
    by_service: dict[str, list[str]] = {}
    for consumer in op.consumers:
        dst = _state.block_to_service[consumer]
        by_service.setdefault(dst, []).append(consumer)

    for dst, consumers in by_service.items():
        if dst == src:
            for consumer in consumers:
                mod = _load_block_module(consumer)
                handler = mod.EVENT_HANDLERS[event_name]
                handler(payload)
        else:
            success = False
            error_msg: str | None = None
            try:
                _http_post(dst, f"/events/{event_name}", payload)
                success = True
            except Exception as exc:
                error_msg = str(exc)
                raise
            finally:
                _write_transport_log(src, dst, event_name, "event", success, error_msg)
