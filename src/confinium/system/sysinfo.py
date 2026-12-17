"""平台提供的主機資訊（不屬於任何區塊，各區塊都可以呼叫）。"""

from __future__ import annotations

import json
import os

from confinium.system.runtime import get_current_service


def read_cpu_temp() -> float:
    """回傳「目前這段程式所在服務」主機的 CPU 溫度（攝氏）。

    模擬環境：溫度由環境變數 CONFINIUM_CPU_TEMPS（JSON，服務名 → 溫度）決定，
    找不到時用 "default"，再找不到回傳 42.0。
    """
    temps = json.loads(os.environ.get("CONFINIUM_CPU_TEMPS", "{}"))
    return float(temps.get(get_current_service(), temps.get("default", 42.0)))
