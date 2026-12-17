# 可再現性附錄的例子（自動產生：`uv run python scripts/spec_example.py`）

## S0 在六種切法下各服務的公開規格

| 切法 | S0 C_cross/C_intra | 服務（程式內名稱） | 公開 REST 操作 | 公開事件 | 規格 tokens | S0 要改的公開 schema |
|---|---|---|---|---|---|---|
| G2 | 1/1 | MEN（EMN） | m.login, m.get_profile, e.list_events, e.get_event, e.get_venue_layout, n.list_notifications | — | 3266 | — |
| G2 | 1/1 | SOP（OPS） | s.get_seat_map, o.create_order, o.get_order | o.order_created, o.order_paid | 2185 | Order |
| G2b | 2/0 | MES（EMS） | m.login, m.get_profile, e.list_events, e.get_event, s.get_seat_map, s.lock_seats, s.release_seats | — | 3874 | SeatLock |
| G2b | 2/0 | OPN（NOP） | o.create_order, o.get_order, n.list_notifications | — | 1827 | Order |
| G2c | 1/1 | MN（MN） | m.login, m.get_profile, n.list_notifications | — | 1870 | — |
| G2c | 1/1 | ESOP（EOPS） | e.list_events, e.get_event, s.get_seat_map, o.create_order, o.get_order | o.order_created, o.order_paid | 3159 | Order |
| G3 | 2/0 | MN（MN） | m.login, m.get_profile, n.list_notifications | — | 1870 | — |
| G3 | 2/0 | ES（ES） | e.list_events, e.get_event, s.get_seat_map, s.lock_seats, s.release_seats | — | 2993 | SeatLock |
| G3 | 2/0 | OP（OP） | o.create_order, o.get_order | o.order_created, o.order_paid | 1618 | Order |
| G3b | 1/1 | MN（MN） | m.login, m.get_profile, n.list_notifications | — | 1870 | — |
| G3b | 1/1 | EP（EP） | e.list_events, e.get_event, e.get_venue_layout, p.charge, p.refund | p.payment_completed | 2799 | — |
| G3b | 1/1 | SO（OS） | s.get_seat_map, o.create_order, o.get_order | o.order_created, o.order_paid | 2185 | Order |
| G6 | 2/0 | M（M） | m.login, m.get_profile | — | 1427 | — |
| G6 | 2/0 | E（E） | e.list_events, e.get_event, e.get_venue_layout | — | 1938 | — |
| G6 | 2/0 | S（S） | s.get_seat_map, s.lock_seats, s.release_seats | — | 2023 | SeatLock |
| G6 | 2/0 | O（O） | o.create_order, o.get_order | o.order_created, o.order_paid | 1618 | Order |
| G6 | 2/0 | P（P） | p.charge, p.refund | p.payment_completed | 1407 | — |
| G6 | 2/0 | N（N） | n.list_notifications | — | 989 | — |

## S0、G3 下座位工程師 S 的系統提示

```
你是一個售票系統開發組織裡，負責「座位」區塊（代號 S）的工程師。系統用 Python（Pydantic、FastAPI）寫成，依區塊分工，每個區塊固定一位工程師。

【組織】
- 服務 MN：M（會員）、N（通知）
- 服務 ES：E（活動）、S（座位）  ← 你的團隊
- 服務 OP：O（訂單）、P（金流）
- 服務 FE：FE（前端）

【規則】
1. 你只能修改自己的檔案：blocks/S/__init__.py、blocks/S/handlers.py、blocks/S/logic.py、blocks/S/models.py（也可以在自己的區塊目錄下新增檔案）。
2. 你還可以閱讀：blocks/E/__init__.py、blocks/E/handlers.py、blocks/E/logic.py、blocks/E/models.py、sysinfo.py、runtime.py。
   其他服務的程式碼你看不到；想了解其他服務，只能讀它們公開的合約（read_contract）或在跨團隊頻道溝通。
3. 團隊頻道（team）只有同服務的人收得到；跨團隊頻道（cross）用來和其他服務的人溝通。
4. 你的服務對外介面（其他服務會用到的 request/response/事件）改了之後，要呼叫 publish_contract 發布新合約，其他團隊讀到的才會是新的。
5. 每一回合你最多能做 8 個動作。做完自己的部分、或在等別人時，呼叫 done 結束回合；有人傳訊息給你時會再叫醒你。
6. 改完程式要用 run_tests 確認既有的購票流程沒壞。
7. 區塊之間不能互相 import；跨區塊一律透過 `confinium.system.runtime` 的 `call("操作名", payload)` / `publish("事件名", payload)`，回傳的是 dict。
8. 溝通要具體精簡：說清楚改了什麼（欄位名、型別、在哪個操作／schema）以及對方需要做什麼。
```

## 第 1 輪訊息

```
【第 1 輪】你收到：

【需求單／產品經理】使用者希望在「訂單頁」看到下單鎖座當下，座位服務所在主機的 CPU 溫度（攝氏，float）。
- 溫度只有座位服務量得到：在你的程式裡呼叫 `from confinium.system.sysinfo import read_cpu_temp`（回傳目前所在服務主機的溫度）。其他服務自己呼叫會量到自己的主機，數字是錯的。
- 鎖座結果（SeatLock）要多一個欄位 `server_temp`；訂單（Order）也要帶 `server_temp`，值是鎖座當下座位服務量到的溫度；前端訂單摘要（`fe_view.order_summary` 的回傳）也要有 `server_temp`。
- 既有的購票流程不能壞。
這是你發起的需求，請協調相關的人一起完成。
```
