"""OpenAI 相容 chat completions（function calling）的最小 client，與溝通量的三種量法。"""

from __future__ import annotations

import gzip
import os
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx

from confinium.system.runtime import REPO_ROOT


def load_env(path=REPO_ROOT / ".env") -> None:
    """讀 repo 根目錄的 .env（已 gitignore），不覆蓋已存在的環境變數。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


@lru_cache(maxsize=1)
def _enc():
    import tiktoken

    return tiktoken.get_encoding("o200k_base")


def measure(text: str) -> dict[str, int]:
    """溝通量的三種量法：token（o200k_base，跨模型固定的尺）、字元、gzip 位元組。"""
    b = text.encode("utf-8")
    return {
        "tokens": len(_enc().encode(text, disallowed_special=())),
        "chars": len(text),
        "gz_bytes": len(gzip.compress(b, mtime=0)) if b else 0,
    }


@dataclass
class LLMConfig:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 3000
    thinking: bool = False
    timeout: float = 600.0
    # 選填：記錄 LLM_API_KEY 在模型伺服器上的優先級，只寫進 result.json 供事後查核，
    # 不會改變請求內容。
    priority: str | None = None
    # 503／429／連線錯誤要重試多久（秒）。中優先的模型可能被高優先的請求擠掉，
    # 伺服器可能回 503 + Retry-After，要等它重新排回來，不能幾次就放棄。
    retry_max_sec: float = 1800.0

    @classmethod
    def from_env(cls, **over: Any) -> LLMConfig:
        load_env()
        cfg = cls(
            base_url=os.environ["LLM_BASE_URL"].rstrip("/"),
            api_key=os.environ["LLM_API_KEY"],
            model=os.environ.get("LLM_MODEL", "qwen3.8-27b"),
            priority=os.environ.get("LLM_PRIORITY") or None,
            retry_max_sec=float(os.environ.get("LLM_RETRY_MAX_SEC", "1800")),
        )
        for k, v in over.items():
            if v is not None:
                setattr(cfg, k, v)
        return cfg


class LLM:
    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg
        self.client = httpx.Client(
            timeout=cfg.timeout, headers={"Authorization": f"Bearer {cfg.api_key}"}
        )

    def chat(self, messages: list[dict], tools: list[dict], seed: int | None = None) -> dict:
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
            "chat_template_kwargs": {"enable_thinking": self.cfg.thinking},
        }
        if seed is not None:
            body["seed"] = seed
        last_err: Exception | None = None
        t0 = time.monotonic()
        attempt = 0
        while True:
            wait = min(5.0 * (attempt + 1), 60.0)
            try:
                r = self.client.post(f"{self.cfg.base_url}/chat/completions", json=body)
                if r.status_code >= 500 or r.status_code == 429:
                    ra = r.headers.get("Retry-After", "")
                    if ra.isdigit():
                        wait = min(max(float(ra), 5.0), 60.0)
                    raise httpx.HTTPStatusError(f"{r.status_code}: {r.text[:300]}", request=r.request, response=r)
                r.raise_for_status()
                return r.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as e:
                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500 and e.response.status_code != 429:
                    raise
                last_err = e
            attempt += 1
            if time.monotonic() - t0 + wait > self.cfg.retry_max_sec:
                raise RuntimeError(f"LLM 呼叫連續失敗 {attempt} 次：{last_err}")
            time.sleep(wait)
