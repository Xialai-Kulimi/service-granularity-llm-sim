"""代理人 harness（workspace、llm.measure、engine）的離線單元測試。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from confinium.domain.spec import BLOCKS
from confinium.harness.engine import AGENTS, Run, RunSpec, tool_specs
from confinium.harness.llm import LLMConfig, measure
from confinium.harness.scenarios import SCENARIOS
from confinium.harness.workspace import Workspace


class _FakeLLM:
    """不連網路的假 LLM，依序回傳預設 OpenAI 格式回應。"""

    def __init__(self, cfg: LLMConfig, responses: list[dict[str, Any]] | None = None) -> None:
        self.cfg = cfg
        self._responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict], tools: list[dict], seed: int | None = None) -> dict:
        self.calls.append({"messages": messages, "tools": tools, "seed": seed})
        if not self._responses:
            raise AssertionError("假 LLM 回應已用盡")
        return self._responses.pop(0)


def _make_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    config: str = "G6",
    ablations: frozenset[str] = frozenset(),
    responses: list[dict[str, Any]] | None = None,
) -> Run:
    def _factory(cfg: LLMConfig) -> _FakeLLM:
        return _FakeLLM(cfg, responses)

    monkeypatch.setattr("confinium.harness.engine.LLM", _factory)
    spec = RunSpec(config=config, scenario=SCENARIOS["S0"], ablations=ablations, out_root=tmp_path)
    return Run(spec, LLMConfig(base_url="x", api_key="x", model="fake"))


# ---------------------------------------------------------------------------
# 1. 權限（Workspace）
# ---------------------------------------------------------------------------


def test_workspace_permissions_g6(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    assert ws.can_edit("S", "blocks/S/logic.py") is True
    assert ws.can_edit("S", "blocks/O/logic.py") is False
    assert ws.can_edit("S", "fe_view.py") is False
    assert ws.can_edit("S", "sysinfo.py") is False

    assert ws.can_read("S", "sysinfo.py") is True
    assert ws.can_read("S", "blocks/O/logic.py") is False


def test_workspace_permissions_g2_and_read_scope(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G2")

    assert ws.can_read("S", "blocks/O/logic.py") is True
    assert ws.can_edit("S", "blocks/O/logic.py") is False
    assert ws.can_read("S", "blocks/E/logic.py") is False

    assert ws.read_scope("S", "blocks/O/logic.py") == "team"
    assert ws.read_scope("S", "blocks/S/logic.py") == "self"
    assert ws.read_scope("S", "sysinfo.py") == "shared"


def test_workspace_fe_permissions_and_no_isolation(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    assert ws.can_edit("FE", "fe_client.py") is True
    assert ws.can_edit("FE", "fe_view.py") is True
    assert ws.can_edit("FE", "blocks/S/logic.py") is False
    assert ws.can_edit("FE", "sysinfo.py") is False
    assert ws.can_edit("FE", "runtime.py") is False

    readable = set(ws.readable_files("S", isolation=False))
    for block in BLOCKS:
        assert f"blocks/{block}/logic.py" in readable
        assert f"blocks/{block}/models.py" in readable
    assert "fe_client.py" in readable
    assert "fe_view.py" in readable
    assert "sysinfo.py" in readable


def test_workspace_path_traversal(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    assert ws.can_edit("S", "../blocks/O/logic.py") is False
    assert ws.can_edit("S", "/etc/passwd") is False
    assert ws.can_edit("S", "src/confinium/system/blocks/S/logic.py") is True


def test_workspace_path_traversal_own_block_bug(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    assert ws.can_edit("S", "../blocks/S/logic.py") is False
    assert ws.can_edit("S", "/blocks/S/logic.py") is False


# ---------------------------------------------------------------------------
# 2. 合約
# ---------------------------------------------------------------------------


def test_workspace_contracts_g6(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    openapi_files = list(ws.contracts_dir.glob("*.openapi.json"))
    assert len(openapi_files) == 6
    assert {p.name.removesuffix(".openapi.json") for p in openapi_files} == set(BLOCKS)

    s_contract = ws.contract_text("S")
    assert s_contract is not None
    assert "s.lock_seats" in s_contract
    assert ws.contract_text("XYZ") is None


# ---------------------------------------------------------------------------
# 3. 檢查腳本
# ---------------------------------------------------------------------------


def test_workspace_run_checks(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path, "G6")

    vis = ws.run_check("visible.py")
    assert vis["pass"] is True

    hid = ws.run_check("hidden_s0.py")
    assert hid["pass"] is False
    assert hid["checks"]["regression"] is True


# ---------------------------------------------------------------------------
# 4. measure
# ---------------------------------------------------------------------------


def test_measure_tokens_chars_gzip() -> None:
    assert measure("") == {"tokens": 0, "chars": 0, "gz_bytes": 0}

    abc = measure("abc")
    assert abc["chars"] == 3
    assert abc["tokens"] > 0
    assert abc["gz_bytes"] > 0

    zh = measure("演唱會購票系統")
    assert zh["tokens"] > 0
    assert zh["chars"] == 7


# ---------------------------------------------------------------------------
# 5. Engine（不呼叫 LLM）
# ---------------------------------------------------------------------------


def test_engine_send_message_and_ablations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run = _make_run(monkeypatch, tmp_path / "full", config="G6")
    try:
        out, end = run._t_send_message(
            run.agents["S"], channel="cross", to="O", kind="announce", text="hi"
        )
        assert not out.startswith("錯誤：")
        assert end is False
        assert len(run.agents["O"].inbox) == 1
        assert run.agents["O"].inbox[0].text == "hi"
        assert run.agents["O"].inbox[0].sender == "S"

        for agent_id in AGENTS:
            team_out, team_end = run._t_send_message(
                run.agents[agent_id], channel="team", to="all", kind="announce", text="hi"
            )
            assert team_out.startswith("錯誤：")
            assert team_end is False
    finally:
        run.events.close()

    run_nq = _make_run(
        monkeypatch, tmp_path / "nq", config="G6", ablations=frozenset({"no_questions"})
    )
    try:
        q_out, q_end = run_nq._t_send_message(
            run_nq.agents["S"], channel="cross", to="O", kind="question", text="why?"
        )
        assert q_out.startswith("錯誤：")
        assert q_end is False
        assert len(run_nq.agents["O"].inbox) == 0
    finally:
        run_nq.events.close()

    nc_tools = {t["function"]["name"] for t in tool_specs({"no_contracts"})}
    assert "read_contract" not in nc_tools
    assert "publish_contract" not in nc_tools

    full_tools = {t["function"]["name"] for t in tool_specs(set())}
    assert "read_contract" in full_tools
    assert "publish_contract" in full_tools


def test_engine_edit_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G6")
    try:
        err_out, err_end = run._t_edit_file(
            run.agents["S"], path="blocks/O/logic.py", old_text="def ", new_text="def "
        )
        assert err_out.startswith("錯誤：")
        assert err_end is False
        assert run.edited is False

        s_logic = run.ws.pkg / "blocks" / "S" / "logic.py"
        first_line = s_logic.read_text(encoding="utf-8").splitlines()[0]
        ok_out, ok_end = run._t_edit_file(
            run.agents["S"],
            path="blocks/S/logic.py",
            old_text=first_line,
            new_text=f"{first_line}\n# edited in test",
        )
        assert not ok_out.startswith("錯誤：")
        assert ok_end is False
        assert run.edited is True
        assert "# edited in test" in s_logic.read_text(encoding="utf-8")
    finally:
        run.events.close()


def test_engine_execute_stalled_and_events(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    done_response = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "c1",
                            "type": "function",
                            "function": {
                                "name": "done",
                                "arguments": '{"summary":"x"}',
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 6},
    }
    run = _make_run(monkeypatch, tmp_path, config="G6", responses=[done_response])
    result = run.execute()

    assert result["outcome"] == "stalled"
    assert result["success"] is False

    required_fields = {
        "run_id",
        "round",
        "from",
        "to",
        "channel",
        "kind",
        "tokens",
        "chars",
        "gz_bytes",
    }
    lines = (run.dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 2
    for line in lines:
        rec = json.loads(line)
        assert required_fields <= set(rec.keys())


def test_relative_workspace_runs_workspace_code(tmp_path, monkeypatch):
    """回歸：工作區用相對路徑建立時，檢查腳本仍要 import 工作區的程式（曾經誤用 repo 本身的程式）。"""
    from confinium.harness.scenarios import SCENARIOS

    monkeypatch.chdir(tmp_path)
    ws = Workspace.create(Path("rel") / "ws", "G6")
    assert ws.root.is_absolute()
    SCENARIOS["S1a"].setup(ws)  # 注入 price 變字串：O 的 int() 應該壞掉
    assert ws.run_check("visible.py")["pass"] is False


def test_llm_retries_503_with_retry_after(monkeypatch):
    import httpx

    from confinium.harness import llm as llm_mod

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, headers={"Retry-After": "60"}, json={"error": "blocked"})
        return httpx.Response(200, json={"ok": True})

    slept: list[float] = []
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: slept.append(s))
    client = llm_mod.LLM(LLMConfig(base_url="http://x/v1", api_key="k", model="m", priority="medium"))
    client.client = httpx.Client(transport=httpx.MockTransport(handler))
    assert client.chat([], []) == {"ok": True}
    assert slept == [60.0, 60.0]


def _text(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}], "usage": {}}


def test_text_only_reply_does_not_sleep_and_no_progress_stalls(monkeypatch, tmp_path):
    """回歸：純文字回覆曾被當成 done 而讓代理人睡著，造成假性 stalled。

    現在：第一次純文字會被提醒並繼續；連續兩次就結束回合但保持清醒。
    S 每輪都只回純文字 → 沒有任何進展，MAX_IDLE_ROUNDS 輪後判定 stalled_no_progress。
    """
    from confinium.harness.engine import MAX_IDLE_ROUNDS

    responses = [_text("我現在對問題有完整的理解。讓我總結並採取行動。")] * (2 * MAX_IDLE_ROUNDS)
    run = _make_run(monkeypatch, tmp_path, responses=responses)
    result = run.execute()

    assert result["outcome"] == "stalled_no_progress"
    assert result["rounds"] == MAX_IDLE_ROUNDS
    assert run.agents["S"].awake is True
    hist = run.agents["S"].history
    assert any(m["role"] == "user" and "呼叫 done" in m["content"] for m in hist)


# ---------------------------------------------------------------------------
# 工具／權限卡關的修正（MVP 失敗 run：代理人照 traceback 的絕對路徑讀寫被擋）
# ---------------------------------------------------------------------------


def test_absolute_workspace_path_is_accepted(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path / "ws", "G6")
    own = f"{ws.pkg}/blocks/S/logic.py"
    assert ws.can_edit("S", own) is True
    assert ws.can_read("S", own) is True
    # 其他區塊的檔案仍然不行，平台以外的絕對路徑也不行
    assert ws.can_read("S", f"{ws.pkg}/blocks/O/logic.py") is False
    assert ws.can_read("S", "/etc/passwd") is False
    assert ws.can_edit("S", "/blocks/S/logic.py") is False


def test_check_output_uses_relative_paths(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path / "ws", "G6")
    text = f'File "{ws.pkg}/blocks/O/logic.py", line 3, in place_order'
    assert ws.relativize(text) == 'File "blocks/O/logic.py", line 3, in place_order'


def test_engine_absolute_path_read_and_edit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G6")
    try:
        path = f"{run.ws.pkg}/blocks/S/logic.py"
        out, _ = run._t_read_file(run.agents["S"], path=path)
        assert not out.startswith("錯誤：")
        first = out.splitlines()[0]
        out, _ = run._t_edit_file(run.agents["S"], path=path, old_text=first, new_text=first + "\n# x")
        assert out == "已更新 blocks/S/logic.py。"
    finally:
        run.events.close()


def test_engine_denied_message_explains_scope(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G6")
    try:
        out, _ = run._t_read_file(run.agents["S"], path="blocks/O/logic.py")
        assert out.startswith("錯誤：")
        assert "blocks/S/logic.py" in out  # 列出可讀的檔案
        assert "send_message" in out and "read_contract" in out  # 指出正確的做法
        out, _ = run._t_edit_file(run.agents["S"], path="blocks/O/logic.py", old_text="a", new_text="b")
        assert "blocks/S/" in out and "send_message" in out
    finally:
        run.events.close()


def test_engine_read_contract_fe_and_unknown_tool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G6")
    try:
        out, _ = run._t_read_contract(run.agents["S"], service="FE")
        assert "前端" in out and "send_message" in out
        out, _ = run._tool(run.agents["S"], "run_file", "{}")
        assert "read_file" in out and "done" in out  # 列出可用工具
    finally:
        run.events.close()



def test_engine_search_respects_permissions(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G3")  # G3：O、P 同服務，FE 另一服務
    try:
        assert "search" in {t["function"]["name"] for t in run.tools}
        assert "檔案歸屬" not in run.agents["O"].system
        out, _ = run._t_search(run.agents["O"], text="order_summary")  # 只在 FE 的 fe_view.py
        assert out.startswith("在你有權限讀的檔案中找不到")
        out, _ = run._t_search(run.agents["O"], text="def charge")  # 隊友 P 的程式
        assert "blocks/P/" in out and "blocks/FE" not in out
        out, _ = run._t_search(run.agents["FE"], text="order_summary")
        assert "fe_view.py:8:" in out
    finally:
        run.events.close()
    kinds = [json.loads(l) for l in (run.dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e["kind"] == "search" and e["channel"] == "team" for e in kinds)


def test_rules_are_numbered_consecutively(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import re
    for abl in (frozenset(), frozenset({"no_questions"}), frozenset({"no_contracts", "no_isolation"})):
        run = _make_run(monkeypatch, tmp_path / "+".join(sorted(abl)) or tmp_path / "full", ablations=abl)
        try:
            nums = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", run.agents["O"].system, re.M)]
            assert nums == list(range(1, len(nums) + 1))
        finally:
            run.events.close()


def test_reading_new_content_counts_as_progress(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run = _make_run(monkeypatch, tmp_path, config="G6")
    try:
        o = run.agents["O"]
        run._t_read_file(o, path="blocks/O/logic.py")
        assert run.progress is True
        run.progress = False
        run._t_read_file(o, path="blocks/O/logic.py")  # 同樣內容重讀
        assert run.progress is False
        run._t_read_file(o, path="blocks/S/logic.py")  # 被拒不算
        assert run.progress is False
        run._t_search(o, text="def ")
        assert run.progress is True
        run.progress = False
        run._t_search(o, text="def ")
        assert run.progress is False
        run._t_read_contract(o, service="S")
        assert run.progress is True
        run.progress = False
        run._t_read_file(run.agents["S"], path="blocks/S/logic.py")  # 別的代理人第一次讀
        assert run.progress is True
    finally:
        run.events.close()


def test_runtime_is_readable_platform_file(tmp_path: Path) -> None:
    ws = Workspace.create(tmp_path / "ws", "G6")
    assert ws.can_read("O", "runtime.py") is True
    assert ws.can_edit("O", "runtime.py") is False
    assert ws.read_scope("O", "runtime.py") == "shared"
    assert ws.can_read("O", "gov_stub.py") is False  # 外部平台的 stub 仍然看不到
