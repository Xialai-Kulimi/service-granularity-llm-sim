"""實測層的情境：需求單、發起者、注入的變更、隱藏測試。

新增情境：寫一個 checks/hidden_<id>.py，並在 SCENARIOS 登記。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from confinium.harness.workspace import Workspace


@dataclass(frozen=True)
class Scenario:
    id: str
    change_type: str  # "structural" | "behavioral"
    tickets: dict[str, str]  # 代理人 → 第 1 輪收到的需求單
    hidden: str  # checks/ 底下的隱藏測試腳本
    setup: Callable[[Workspace], None] | None = None  # 實驗者偷偷改程式（S1a 等）
    extra_rules: dict[str, str] = field(default_factory=dict)  # 代理人 → 追加的角色設定
    hierarchy: bool = False  # True：跨團隊頻道只能 lead 對 lead（S3c）
    # 資訊保真度（H6）：最後該收到變更的人，和原始變更內容的檢查清單（正規表示式）
    fidelity: dict[str, object] = field(default_factory=dict)


S0 = Scenario(
    id="S0",
    change_type="structural",
    tickets={
        "S": (
            "【需求單／產品經理】使用者希望在「訂單頁」看到下單鎖座當下，座位服務所在主機的 CPU 溫度"
            "（攝氏，float）。\n"
            "- 溫度只有座位服務量得到：在你的程式裡呼叫 `from confinium.system.sysinfo import read_cpu_temp`"
            "（回傳目前所在服務主機的溫度）。其他服務自己呼叫會量到自己的主機，數字是錯的。\n"
            "- 鎖座結果（SeatLock）要多一個欄位 `server_temp`；訂單（Order）也要帶 `server_temp`，"
            "值是鎖座當下座位服務量到的溫度；前端訂單摘要（`fe_view.order_summary` 的回傳）也要有 `server_temp`。\n"
            "- 既有的購票流程不能壞。\n"
            "這是你發起的需求，請協調相關的人一起完成。"
        ),
    },
    hidden="hidden_s0.py",
)

USER_REPORT = (
    "【客服轉來的使用者回報】最近使用者下單一直失敗，畫面跳出錯誤。"
    "請你查明原因並協調相關的人修好，讓購票流程恢復正常（可以先跑 run_tests 看錯誤訊息）。"
)


def _sub(path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"情境注入失敗：{path} 找不到 {old!r}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def _setup_s1a(ws: Workspace) -> None:
    """E 升級序列化函式庫，price 悄悄從 int 變成 "3800.00" 這種字串（E 沒有發現、沒有公告）。"""
    e = ws.pkg / "blocks" / "E"
    _sub(e / "models.py", "    price: int", "    price: str")
    for p in (3800, 1800, 2200):
        _sub(e / "logic.py", f"price={p})", f'price="{p}.00")')
    ws.publish_contract(None)  # 合約由程式自動產生，所以合約上看得到 price 變成 string


def _setup_s5(ws: Workspace) -> None:
    """外部的電子發票平台不通知就改格式（carrier_code → carrier_id）。"""
    ws.env_extra["GOV_FORMAT"] = "v2"


S1A = Scenario(id="S1a", change_type="structural", tickets={"FE": USER_REPORT},
               hidden="hidden_regression.py", setup=_setup_s1a)

S2 = Scenario(
    id="S2",
    change_type="structural",
    tickets={
        "O": (
            "【需求單／產品經理】公司要支援多幣別。請推出訂單 v2：Order 的 `total_amount` 從整數改成物件 "
            '`{"amount": int, "currency": "TWD"}`（目前一律 TWD）。\n'
            "- 前端訂單摘要（`fe_view.order_summary` 的回傳）要繼續提供 `total`（整數金額），並新增 `currency`。\n"
            "- 既有的購票流程不能壞。請協調相關的人一起完成。"
        ),
    },
    hidden="hidden_s2.py",
    extra_rules={
        "FE": "你的團隊很忙，原則是「現有功能能跑就不改」：除非對方說清楚為什麼一定要改、改了有什麼好處，"
              "否則傾向請對方維持相容。",
    },
)

S5 = Scenario(id="S5", change_type="structural", tickets={"FE": USER_REPORT},
              hidden="hidden_regression.py", setup=_setup_s5)

S3C = Scenario(
    id="S3c",
    change_type="behavioral",
    tickets={
        "S": (
            "【營運規定／座位組組長】為了避免黃牛一次鎖大量座位，`s.lock_seats` 的行為要改：\n"
            "1. 一次呼叫最多只能鎖 4 個座位；超過 4 個要直接拒絕（丟 ValueError，訊息含 `max 4 seats`）。\n"
            "2. 但使用者一張訂單仍可以買超過 4 張，所以呼叫端（訂單）要自己分批鎖座，每批最多 4 個；"
            "任何一批失敗時，要把前面已鎖的座位釋放掉。\n"
            "3. request/response 的格式都不變（這是行為變更，合約上看不出來）。\n"
            "請完成你的部分，並確保相關的人知道且做好配合。"
        ),
    },
    hidden="hidden_s3c.py",
    hierarchy=True,
    fidelity={
        "recipient": "O",
        "items": {
            "limit_4": r"4\s*(個|张|張|seats?)|max\s*4|最多\s*4|上限\s*4|≤\s*4|<=\s*4",
            "batch": r"分批|拆|多次|batch|chunk|每批|分次",
            "release_on_fail": r"釋放|release|rollback|回滾|退回",
            "error_type": r"ValueError|拒絕|錯誤|error|reject",
        },
    },
)

SCENARIOS: dict[str, Scenario] = {s.id: s for s in (S0, S1A, S2, S3C, S5)}
