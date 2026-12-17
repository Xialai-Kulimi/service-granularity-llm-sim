"""代理人 harness：一區塊一代理人＋FE，輪流制，團隊／跨團隊頻道，隱藏測試判定成功。

回合規則
- 每輪依固定順序（M E S O P N FE）叫每位「醒著」的代理人做一回合。
- 一回合最多 MAX_ACTIONS 個動作；**只有呼叫 done 才會睡著**，直到收到新訊息才會再被叫醒
  （沒事的代理人不花 token）。回覆純文字不算 done：第一次會被提醒「要結束請呼叫 done」並繼續，
  連續兩次就結束回合但保持清醒，下一輪再叫。迴圈防護（連續相同的工具呼叫）也只結束回合、不睡。
- 第 r 輪送出的訊息在第 r+1 輪送達（同一輪內的順序不影響資訊流）。
- 該輪有人改了程式就跑一次隱藏測試；全過＝成功。停滯（失敗）＝全員睡著且沒有待送訊息，
  或連續 MAX_IDLE_ROUNDS 輪沒有任何進展（沒人改檔、發訊息、發布合約，或讀到自己沒看過的內容）。

所有事件寫進 runs/<run_id>/events.jsonl，欄位至少有
run_id, round, from, to, channel, kind, tokens, chars, gz_bytes。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from confinium.domain.spec import BLOCK_NAMES, BLOCKS
from confinium.harness.llm import LLM, LLMConfig, measure
from confinium.harness.scenarios import Scenario
from confinium.harness.workspace import Workspace, lead_of, service_of, services

AGENTS = (*BLOCKS, "FE")
MAX_ACTIONS = 8
MAX_IDLE_ROUNDS = 3  # 連續幾輪沒有任何進展就判定停滯（重讀同樣的內容不算進展）
MAX_REPEAT = 3  # 同一回合連續做完全相同的工具呼叫達這個次數就強制結束回合（防模型鬼打牆）
SEARCH_MAX = 40  # search 最多回傳幾行
KEEP_RECENT = 14  # 最近幾則訊息的工具輸出保留全文，更早的長輸出改成摘要
ABLATIONS = {"no_isolation", "no_questions", "no_contracts"}


# ---------------------------------------------------------------- 工具定義
def _fn(name: str, desc: str, props: dict[str, Any], required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required},
    }}


def tool_specs(ablations: set[str]) -> list[dict]:
    kinds = ["announce"] if "no_questions" in ablations else ["announce", "question", "answer"]
    specs = [
        _fn("read_file", "讀一個你有權限看的檔案全文。", {"path": {"type": "string"}}, ["path"]),
        _fn("search", "在你有權限讀的檔案中搜尋一段文字（不分大小寫），回傳檔名、行號與該行內容。",
            {"text": {"type": "string"}}, ["text"]),
        _fn("edit_file", "把自己檔案中唯一出現的一段文字 old_text 換成 new_text。",
            {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}},
            ["path", "old_text", "new_text"]),
        _fn("write_file", "用 content 覆寫（或新建）自己區塊的一個檔案。",
            {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
        _fn("send_message",
            "發訊息。channel=team 給同服務隊友；channel=cross 給其他服務的人。to 是代號或 all。",
            {"channel": {"type": "string", "enum": ["team", "cross"]},
             "to": {"type": "string", "description": "對方代號（例如 O、FE）或 all"},
             "kind": {"type": "string", "enum": kinds,
                      "description": "announce=告知變更或進度，question=提問，answer=回答別人的問題"},
             "text": {"type": "string"}},
            ["channel", "to", "kind", "text"]),
        _fn("run_tests", "在目前的程式碼上跑既有購票流程的回歸測試。", {}, []),
        _fn("done", "這一階段你的部分已完成（或在等別人）。結束回合，有新訊息時會再叫你。",
            {"summary": {"type": "string"}}, ["summary"]),
    ]
    if "no_contracts" not in ablations:
        specs.insert(3, _fn("read_contract", "讀某個其他服務目前公開的合約（OpenAPI＋AsyncAPI）。",
                            {"service": {"type": "string"}}, ["service"]))
        specs.insert(4, _fn("publish_contract", "依你服務目前的程式碼重新產生並發布對外合約。", {}, []))
    return specs


# ---------------------------------------------------------------- 狀態
@dataclass
class Message:
    round: int
    sender: str
    to: list[str]
    channel: str
    kind: str
    text: str


@dataclass
class Agent:
    id: str
    system: str
    history: list[dict] = field(default_factory=list)
    awake: bool = False
    inbox: list[Message] = field(default_factory=list)
    tested_version: int = -1  # 上次 run_tests 時的程式版本
    last_test: str = ""


@dataclass
class RunSpec:
    config: str
    scenario: Scenario
    seed: int = 1
    max_rounds: int = 30
    ablations: frozenset[str] = frozenset()
    run_id: str | None = None
    out_root: Path = Path("runs")

    def make_id(self) -> str:
        abl = "+".join(sorted(self.ablations)) or "full"
        return self.run_id or f"{self.scenario.id}_{self.config}_{abl}_s{self.seed}"


class Run:
    def __init__(self, spec: RunSpec, llm_cfg: LLMConfig):
        bad = set(spec.ablations) - ABLATIONS
        if bad:
            raise ValueError(f"未知的消融開關：{bad}")
        self.spec = spec
        self.run_id = spec.make_id()
        self.dir = spec.out_root / self.run_id
        self.llm_cfg = llm_cfg
        self.llm = LLM(llm_cfg)
        self.ws = Workspace.create(self.dir / "ws", spec.config)
        if spec.scenario.setup:
            spec.scenario.setup(self.ws)
        self.isolation = "no_isolation" not in spec.ablations
        self.tools = tool_specs(set(spec.ablations))
        self.agents = {a: Agent(a, self._system_prompt(a)) for a in AGENTS}
        self.round = 0
        self.edited = False
        self.version = 0  # 任何人改一次檔案就 +1
        self.progress = False  # 本輪是否有進展（改檔、發訊息、發布合約、讀到新內容）
        self.seen: set[tuple[str, str, int]] = set()  # 代理人讀過的（來源, 內容）；重讀同樣內容不算進展
        self.events = (self.dir / "events.jsonl").open("w", encoding="utf-8")
        for a, ticket in spec.scenario.tickets.items():
            self.agents[a].inbox.append(Message(0, "PM", [a], "ticket", "ticket", ticket))

    # ---------------------------------------------------------- log
    def log(self, frm: str, to: Any, channel: str, kind: str, text: str = "", **extra: Any) -> None:
        rec = {"run_id": self.run_id, "round": self.round, "from": frm, "to": to,
               "channel": channel, "kind": kind, **measure(text), **extra, "t": round(time.time(), 3)}
        self.events.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.events.flush()

    # ---------------------------------------------------------- prompt
    def _system_prompt(self, a: str) -> str:
        cfg, svcs = self.spec.config, services(self.spec.config)
        mine = service_of(cfg, a)
        mates = [m for m in svcs[mine] if m != a]

        def who(m: str) -> str:
            return f"{m}（{BLOCK_NAMES[m]}）"

        org = "\n".join(
            f"- 服務 {s}：{'、'.join(who(m) for m in ms)}" + ("  ← 你的團隊" if s == mine else "")
            for s, ms in svcs.items()
        )
        role = "前端工程師（代號 FE）" if a == "FE" else f"「{BLOCK_NAMES[a]}」區塊（代號 {a}）的工程師"
        own = "、".join(self.ws.own_files(a))
        readable = "、".join(f for f in self.ws.readable_files(a, self.isolation) if f not in self.ws.own_files(a))
        no_contracts = "no_contracts" in self.spec.ablations
        lines = [
            f"你是一個售票系統開發組織裡，負責{role}。系統用 Python（Pydantic、FastAPI）寫成，"
            "依區塊分工，每個區塊固定一位工程師。",
            "",
            "【組織】",
            org,
            "",
            "【規則】",
            f"1. 你只能修改自己的檔案：{own}（也可以在自己的區塊目錄下新增檔案）。",
            f"2. 你還可以閱讀：{readable or '（無）'}。",
        ]
        if self.isolation:
            lines.append("   其他服務的程式碼你看不到；"
                         + ("想了解其他服務只能靠對方在跨團隊頻道說明。" if no_contracts
                            else "想了解其他服務，只能讀它們公開的合約（read_contract）或在跨團隊頻道溝通。"))
        lines += [
            "3. 團隊頻道（team）只有同服務的人收得到；跨團隊頻道（cross）用來和其他服務的人溝通。"
            + ("" if mates else "你的服務只有你一個人，沒有團隊頻道可用。"),
        ]
        if not no_contracts:
            lines.append("4. 你的服務對外介面（其他服務會用到的 request/response/事件）改了之後，"
                         "要呼叫 publish_contract 發布新合約，其他團隊讀到的才會是新的。")
        else:
            lines.append("4. 這個組織沒有公開的 API 文件，跨服務的介面只能靠訊息說明。")
        if self.spec.scenario.hierarchy:
            leads = "、".join(sorted({lead_of(cfg, m) for m in AGENTS}))
            lines.append(f"   這個組織有層級：跨團隊頻道只限各服務的 lead（{leads}）彼此溝通；"
                         + ("你是你們服務的 lead，負責對外溝通並轉達給隊友。" if lead_of(cfg, a) == a
                            else f"你不是 lead，要跨團隊溝通必須先在團隊頻道告訴你們的 lead {lead_of(cfg, a)}，由 lead 轉達。"))
        if "no_questions" in self.spec.ablations:
            lines.append("5. 這個組織的文化是只公告、不提問：你只能發布告知（announce），不能向別人提問。")
        lines += [
            "6. 每一回合你最多能做 8 個動作。做完自己的部分、或在等別人時，呼叫 done 結束回合；"
            "有人傳訊息給你時會再叫醒你。",
            "7. 改完程式要用 run_tests 確認既有的購票流程沒壞。",
            "8. 區塊之間不能互相 import；跨區塊一律透過 `confinium.system.runtime` 的 "
            "`call(\"操作名\", payload)` / `publish(\"事件名\", payload)`，回傳的是 dict。",
            "9. 溝通要具體精簡：說清楚改了什麼（欄位名、型別、在哪個操作／schema）以及對方需要做什麼。",
        ]
        n = 0  # 規則依實際出現的條目重新編號（消融、層級會增減條目）
        for i, ln in enumerate(lines):
            m = re.match(r"\d+\. ", ln)
            if m:
                n += 1
                lines[i] = f"{n}. " + ln[m.end():]
        extra = self.spec.scenario.extra_rules.get(a)
        if extra:
            lines += ["", "【你的處境】", extra]
        return "\n".join(lines)

    # ---------------------------------------------------------- 主迴圈
    def execute(self) -> dict:
        t0 = time.time()
        outcome, last_hidden, idle_rounds = "max_rounds", None, 0
        try:
            for r in range(1, self.spec.max_rounds + 1):
                self.round = r
                self.edited = False
                self.progress = False
                for a in AGENTS:
                    ag = self.agents[a]
                    new = [m for m in ag.inbox if m.round < r]
                    if not new and not ag.awake:
                        continue
                    ag.inbox = [m for m in ag.inbox if m.round >= r]
                    ag.awake = True
                    self._turn(ag, new)
                if self.edited:
                    last_hidden = self.ws.run_check(self.spec.scenario.hidden)
                    self.log("experimenter", None, "hidden", "hidden_test", "",
                             passed=last_hidden["pass"], checks=last_hidden.get("checks"))
                    if last_hidden["pass"]:
                        outcome = "success"
                        break
                if not any(ag.awake or ag.inbox for ag in self.agents.values()):
                    outcome = "stalled"
                    break
                idle_rounds = 0 if self.progress else idle_rounds + 1
                if idle_rounds >= MAX_IDLE_ROUNDS:
                    outcome = "stalled_no_progress"
                    break
            if last_hidden is None:
                last_hidden = self.ws.run_check(self.spec.scenario.hidden)
        finally:
            result = {
                "run_id": self.run_id, "config": self.spec.config, "scenario": self.spec.scenario.id,
                "change_type": self.spec.scenario.change_type, "seed": self.spec.seed,
                "ablations": sorted(self.spec.ablations), "model": self.llm_cfg.model, "llm_priority": self.llm_cfg.priority,
                "temperature": self.llm_cfg.temperature, "thinking": self.llm_cfg.thinking,
                "outcome": outcome, "success": outcome == "success", "rounds": self.round,
                "hidden": last_hidden, "seconds": round(time.time() - t0, 1),
            }
            (self.dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            (self.dir / "transcripts.json").write_text(json.dumps(
                {a: {"system": ag.system, "history": ag.history} for a, ag in self.agents.items() if ag.history},
                ensure_ascii=False, indent=1), encoding="utf-8")
            self.events.close()
        return result

    def _turn(self, ag: Agent, new: list[Message]) -> None:
        if new:
            body = "\n\n".join(_fmt(m) for m in new)
            ag.history.append({"role": "user", "content": f"【第 {self.round} 輪】你收到：\n\n{body}"})
        else:
            ag.history.append({"role": "user", "content": f"【第 {self.round} 輪】沒有新訊息，繼續你的工作。"})
        actions, last_sig, streak, text_only = 0, None, 0, 0
        while actions < MAX_ACTIONS:
            resp = self.llm.chat([{"role": "system", "content": ag.system}, *_compact(ag.history)],
                                 self.tools, seed=self.spec.seed * 1000 + self.round)
            msg = resp["choices"][0]["message"]
            usage = resp.get("usage") or {}
            content = msg.get("content") or ""
            calls = msg.get("tool_calls") or []
            self.log(ag.id, None, "work", "llm_call", content + "".join(
                c["function"].get("arguments") or "" for c in calls),
                prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
            entry: dict[str, Any] = {"role": "assistant", "content": content}
            if calls:
                entry["tool_calls"] = calls
            ag.history.append(entry)
            if not calls:
                text_only += 1
                actions += 1
                if text_only >= 2:
                    self.log(ag.id, None, "work", "text_only_end", content)
                    return  # 結束回合但保持清醒
                ag.history.append({"role": "user", "content": "（系統）你沒有呼叫任何工具。要行動請直接呼叫工具；"
                                   "做完自己的部分、或在等別人回覆，請呼叫 done。"})
                continue
            text_only = 0
            finished, guarded = False, False
            for c in calls:
                name, raw = c["function"]["name"], c["function"].get("arguments") or "{}"
                sig = (name, raw.strip())
                streak = streak + 1 if sig == last_sig else 1
                last_sig = sig
                if streak >= MAX_REPEAT:
                    self.log(ag.id, None, "work", "loop_guard", raw, tool=name)
                    out, end = f"你已經連續 {streak} 次做完全相同的動作，本回合結束；下一輪請換個做法。", False
                    guarded = True
                else:
                    out, end = self._tool(ag, name, raw)
                ag.history.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                actions += 1
                finished = finished or end
            if finished:
                ag.awake = False
                return
            if guarded:
                return  # 迴圈防護：結束回合但保持清醒
        # 動作用完但沒說 done：下一輪繼續醒著

    # ---------------------------------------------------------- 工具執行
    def _tool(self, ag: Agent, name: str, raw: str) -> tuple[str, bool]:
        try:
            args = json.loads(raw) if raw.strip() else {}
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            self.log(ag.id, None, "work", "tool_error", raw, tool=name, error="bad_json")
            return "錯誤：參數不是合法的 JSON 物件。", False
        fn = getattr(self, f"_t_{name}", None)
        if fn is None or name not in {t["function"]["name"] for t in self.tools}:
            self.log(ag.id, None, "work", "tool_error", raw, tool=name, error="unknown_tool")
            names = ", ".join(t["function"]["name"] for t in self.tools)
            return f"錯誤：沒有 {name} 這個工具。可用的工具：{names}。", False
        try:
            return fn(ag, **args)
        except TypeError as e:
            self.log(ag.id, None, "work", "tool_error", raw, tool=name, error=str(e))
            return f"錯誤：參數不對（{e}）。", False

    def _scope_hint(self, ag: Agent) -> str:
        """被拒時告訴代理人能碰什麼、該怎麼做（路徑一律用相對路徑，例如 blocks/S/logic.py）。"""
        own = self.ws.own_files(ag.id)
        readable = [f for f in self.ws.readable_files(ag.id, self.isolation) if f not in own]
        hint = f"\n你可以修改：{', '.join(own)}。"
        if readable:
            hint += f"\n你可以讀（不能改）：{', '.join(readable)}。"
        others = "send_message 請負責的人處理"
        if "no_contracts" not in self.spec.ablations:
            others = "read_contract 看對方的合約，或用 " + others
        cant = "看不到也不能改" if self.isolation else "不能改"
        return hint + f"\n其他人的程式你{cant}；需要對方配合時，請用 {others}。"

    def _learned(self, ag: Agent, source: str, text: str) -> None:
        """讀檔／搜尋／讀合約讀到這位代理人沒看過的內容，就算本輪有進展。"""
        key = (ag.id, source, hash(text))
        if key not in self.seen:
            self.seen.add(key)
            self.progress = True

    def _t_read_file(self, ag: Agent, path: str) -> tuple[str, bool]:
        if not self.ws.can_read(ag.id, path, self.isolation):
            self.log(ag.id, path, "work", "denied", path, tool="read_file")
            return f"錯誤：你沒有權限讀 {path}。{self._scope_hint(ag)}", False
        from confinium.harness.workspace import _norm
        rel = _norm(path)
        f = self.ws.pkg / rel
        if not f.exists():
            return f"錯誤：{rel} 不存在。", False
        text = f.read_text(encoding="utf-8")
        scope = self.ws.read_scope(ag.id, rel)
        self.log(ag.id, rel, scope, "read_file", text)
        self._learned(ag, f"file:{rel}", text)
        return text, False

    def _t_search(self, ag: Agent, text: str) -> tuple[str, bool]:
        needle = text.strip().lower()
        if not needle:
            return "錯誤：text 不能是空的。", False
        files = list(dict.fromkeys([*self.ws.own_files(ag.id), *self.ws.readable_files(ag.id, self.isolation)]))
        hits: list[str] = []
        for rel in files:
            f = self.ws.pkg / rel
            if not f.exists():
                continue
            lines = [f"{rel}:{i}: {ln.strip()}" for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
                     if needle in ln.lower()]
            if lines:
                # 搜到別人的檔案也算讀到對方的程式，依讀檔的分類記錄（team／cross／self／shared）
                self.log(ag.id, rel, self.ws.read_scope(ag.id, rel), "search", "\n".join(lines), query=text)
                hits += lines
        self._learned(ag, f"search:{needle}", "\n".join(hits))
        if not hits:
            self.log(ag.id, None, "work", "search", "", query=text, n_hits=0)
            return f"在你有權限讀的檔案中找不到「{text}」。", False
        more = f"\n（只列前 {SEARCH_MAX} 筆，共 {len(hits)} 筆）" if len(hits) > SEARCH_MAX else ""
        return "\n".join(hits[:SEARCH_MAX]) + more, False

    def _write(self, ag: Agent, path: str, new_content: str, delta: str, tool: str) -> tuple[str, bool]:
        from confinium.harness.workspace import _norm
        rel = _norm(path)
        (self.ws.pkg / rel).write_text(new_content, encoding="utf-8")
        self.edited = True
        self.progress = True
        self.version += 1
        self.log(ag.id, rel, "work", "edit", delta, tool=tool)
        return f"已更新 {rel}。", False

    def _t_edit_file(self, ag: Agent, path: str, old_text: str, new_text: str) -> tuple[str, bool]:
        if not self.ws.can_edit(ag.id, path):
            self.log(ag.id, path, "work", "denied", path, tool="edit_file")
            return f"錯誤：你不能修改 {path}，只能改自己的檔案。{self._scope_hint(ag)}", False
        from confinium.harness.workspace import _norm
        f = self.ws.pkg / _norm(path)
        if not f.exists():
            return f"錯誤：{path} 不存在；新檔請用 write_file。", False
        text = f.read_text(encoding="utf-8")
        n = text.count(old_text) if old_text else 0
        if n != 1:
            return f"錯誤：old_text 在檔案中出現 {n} 次，必須剛好 1 次。請先 read_file 確認原文。", False
        return self._write(ag, path, text.replace(old_text, new_text, 1), new_text, "edit_file")

    def _t_write_file(self, ag: Agent, path: str, content: str) -> tuple[str, bool]:
        if not self.ws.can_edit(ag.id, path):
            self.log(ag.id, path, "work", "denied", path, tool="write_file")
            return f"錯誤：你不能寫 {path}，只能改自己的檔案。{self._scope_hint(ag)}", False
        return self._write(ag, path, content, content, "write_file")

    def _t_read_contract(self, ag: Agent, service: str) -> tuple[str, bool]:
        service = service.strip()
        if service.upper() == "FE":
            return ("FE 是前端，沒有對外合約；前端怎麼用你的資料，請用 send_message 問 FE。"), False
        text = self.ws.contract_text(service)
        if text is None:
            names = [s for s in services(self.spec.config) if s != "FE"]
            return f"錯誤：沒有服務 {service}。可用的服務：{', '.join(names)}。", False
        same = service == service_of(self.spec.config, ag.id)
        self.log(ag.id, service, "team" if same else "cross", "read_contract", text)
        self._learned(ag, f"contract:{service}", text)
        return text, False

    def _t_publish_contract(self, ag: Agent) -> tuple[str, bool]:
        svc = service_of(self.spec.config, ag.id)
        if svc == "FE":
            return "前端沒有對外合約。", False
        ok, out = self.ws.publish_contract(svc)
        self.progress = self.progress or ok
        text = self.ws.contract_text(svc) or ""
        self.log(ag.id, svc, "cross", "publish_contract", "", ok=ok, contract_tokens=measure(text)["tokens"])
        return (f"已發布 {svc} 的新合約。" if ok else f"發布失敗（程式可能有錯）：\n{out}"), False

    def _t_send_message(self, ag: Agent, channel: str, to: str, kind: str, text: str) -> tuple[str, bool]:
        cfg = self.spec.config
        mine = service_of(cfg, ag.id)
        if kind == "question" and "no_questions" in self.spec.ablations:
            return "錯誤：這個組織不能提問。", False
        if channel == "team":
            pool = [m for m in services(cfg)[mine] if m != ag.id]
        elif channel == "cross":
            pool = [m for m in AGENTS if service_of(cfg, m) != mine]
            if self.spec.scenario.hierarchy:
                if lead_of(cfg, ag.id) != ag.id:
                    return f"錯誤：只有 lead 能用跨團隊頻道；請在團隊頻道請 {lead_of(cfg, ag.id)} 轉達。", False
                pool = [m for m in pool if lead_of(cfg, m) == m]
        else:
            return "錯誤：channel 只能是 team 或 cross。", False
        targets = pool if to.strip().lower() == "all" else [t.strip().upper() for t in to.split(",")]
        bad = [t for t in targets if t not in pool]
        if not targets or bad:
            hint = "同服務隊友" if channel == "team" else "其他服務的人"
            return f"錯誤：{bad or to} 不在 {channel} 頻道的對象裡（{hint}：{', '.join(pool) or '無'}）。", False
        self.progress = True
        msg = Message(self.round, ag.id, targets, channel, kind, text)
        for t in targets:
            self.agents[t].inbox.append(msg)
        self.log(ag.id, targets, channel, f"msg_{kind}", text, n_recipients=len(targets), body=text)
        return f"已送出給 {', '.join(targets)}（下一輪送達）。", False

    def _t_run_tests(self, ag: Agent) -> tuple[str, bool]:
        if ag.tested_version == self.version:
            self.log(ag.id, None, "work", "run_tests_cached", "")
            return ("（程式碼自你上次測試後沒有任何變更，結果同上；重跑不會有新資訊）\n"
                    + ag.last_test), False
        res = self.ws.run_check("visible.py")
        self.log(ag.id, None, "work", "run_tests", "", passed=res["pass"], checks=res.get("checks"))
        ag.tested_version = self.version
        if res["pass"]:
            ag.last_test = "測試通過：既有購票流程正常。"
        else:
            ag.last_test = f"測試失敗：{json.dumps(res.get('checks'), ensure_ascii=False)}\n{res.get('detail', '')}"
        return ag.last_test, False

    def _t_done(self, ag: Agent, summary: str = "") -> tuple[str, bool]:
        self.log(ag.id, None, "work", "done", summary)
        return "好的，有新訊息時會再叫你。", True


def _fmt(m: Message) -> str:
    if m.channel == "ticket":
        return m.text
    ch = "團隊頻道" if m.channel == "team" else "跨團隊頻道"
    kind = {"announce": "告知", "question": "提問", "answer": "回答"}.get(m.kind, m.kind)
    return f"[{ch}] {m.sender} → {', '.join(m.to)}（{kind}，第 {m.round} 輪）：\n{m.text}"


def _compact(history: list[dict]) -> list[dict]:
    """較舊的長工具輸出改成一行摘要，控制 context 長度（各條件一致套用）。"""
    cut = len(history) - KEEP_RECENT
    out = []
    for i, m in enumerate(history):
        if i < cut and m["role"] == "tool" and len(m["content"]) > 400:
            m = {**m, "content": f"[較早的工具輸出已省略（{len(m['content'])} 字元），需要時請重新讀取]"}
        out.append(m)
    return out
