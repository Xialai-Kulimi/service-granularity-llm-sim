"""P6 挑戰情境在理論層的 Δ(r)。

元素寫法：
- 既有元素：「操作名」或「Schema.欄位」
- 新增欄位：「Schema.+欄位」，使用者沿用該 schema 既有欄位的使用者

S3b（溝通管道）與 S4a（舊版維護）不改變介面結構，只在實測層出現，所以這裡沒有。
"""

from confinium.theory.metrics import Change

CHANGES = (
    Change("S0", ("SeatLock.+server_temp", "Order.+server_temp"), "structural"),
    Change("S1a", ("TicketType.price",), "structural"),
    Change("S1b", ("o.create_order",), "behavioral"),
    Change("S2", ("Order.total_amount",), "structural"),
    Change("S3a", ("Ctx.locale",), "structural"),
    Change("S3c", ("s.lock_seats",), "behavioral"),
    Change("S4b", ("Event.+age_rating",), "structural"),
    # S5：有抽象層（策略⑥）時，P 自己吸收 GOV 的格式變更
    Change("S5", ("GovInvoice.carrier_code",), "structural"),
    # S5-noabs：沒有抽象層，P 直接把 GOV 的欄位原樣往外傳
    Change("S5-noabs", ("GovInvoice.carrier_code", "Payment.invoice_no"), "structural"),
    Change("S6", ("OrderEvent.order_status",), "structural"),
)

# 報告裡固定拿來做實測的切法
NAMED = {
    "G2": (("M", "E", "N"), ("S", "O", "P")),
    "G3": (("M", "N"), ("E", "S"), ("O", "P")),
    # 和 G3 同樣是 3 個服務、每服務 2 人，但切在理論上最省的位置（H4 的對照組）
    "G3b": (("M", "N"), ("E", "P"), ("S", "O")),
    "G6": (("M",), ("E",), ("S",), ("O",), ("P",), ("N",)),
    # 補實驗（2026-12-17）：同服務數多一種切法，分開「服務數」與「邊界位置」的影響
    # G2b：和 G2 同為 2 服務、3+3 人，但 S 與 O 分屬不同服務（5 情境 C_cross 合計 7，G2 為 5）
    "G2b": (("M", "E", "S"), ("O", "P", "N")),
    # G2c：2 服務、2+4 人；唯一讓 S1a 的 C_cross 也隨切法改變的 2 服務切法（合計 4）
    "G2c": (("M", "N"), ("E", "S", "O", "P")),
}
