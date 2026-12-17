"""每次 run 的獨立工作區：複製一份基準系統，權限判斷，在子行程跑測試與產合約。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from confinium.domain.spec import BLOCKS
from confinium.system.runtime import REPO_ROOT, service_name
from confinium.theory.scenarios import NAMED

SRC = REPO_ROOT / "src" / "confinium"
CHECKS = Path(__file__).resolve().parent / "checks"
COPIED_PACKAGES = ("domain", "theory", "system")

# FE 擁有的檔案；平台檔案大家都能讀、沒人能改
FE_FILES = ("fe_client.py", "fe_view.py")
PLATFORM_FILES = ("sysinfo.py", "runtime.py")  # 平台層：不屬於任何團隊，大家都看得到


def services(config: str) -> dict[str, tuple[str, ...]]:
    """服務名 → 區塊；FE 自成一個團隊。"""
    out = {service_name(g): tuple(g) for g in NAMED[config]}
    out["FE"] = ("FE",)
    return out


def service_of(config: str, agent: str) -> str:
    for svc, members in services(config).items():
        if agent in members:
            return svc
    raise KeyError(agent)


def lead_of(config: str, agent: str) -> str:
    """服務的 lead＝依 M E S O P N 順序的第一個成員（S3c 的層級溝通用）。"""
    members = services(config)[service_of(config, agent)]
    order = {b: i for i, b in enumerate((*BLOCKS, "FE"))}
    return min(members, key=order.__getitem__)


@dataclass
class Workspace:
    root: Path
    config: str
    env_extra: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()

    @property
    def pkg(self) -> Path:
        """代理人看到的路徑都相對於這裡（src/confinium/system）。"""
        return self.root / "src" / "confinium" / "system"

    @property
    def contracts_dir(self) -> Path:
        return self.root / "contracts" / self.config

    @classmethod
    def create(cls, root: Path, config: str) -> Workspace:
        root = Path(root).resolve()  # 子行程的 cwd 是 root，PYTHONPATH 一定要是絕對路徑
        if root.exists():
            shutil.rmtree(root)
        dst = root / "src" / "confinium"
        dst.mkdir(parents=True)
        shutil.copy2(SRC / "__init__.py", dst / "__init__.py")
        for p in COPIED_PACKAGES:
            shutil.copytree(SRC / p, dst / p, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        ws = cls(root, config)
        ws.publish_contract(None)
        return ws

    # ---------- 權限 ----------
    def own_files(self, agent: str) -> list[str]:
        if agent == "FE":
            return list(FE_FILES)
        return self._block_files(agent)

    def _block_files(self, block: str) -> list[str]:
        d = self.pkg / "blocks" / block
        return sorted(f"blocks/{block}/{p.name}" for p in d.glob("*.py"))

    def can_edit(self, agent: str, rel: str) -> bool:
        rel = _norm(rel)
        if rel is None:
            return False
        if agent == "FE":
            return rel in FE_FILES
        return rel.startswith(f"blocks/{agent}/") and rel.endswith(".py") and rel.count("/") == 2

    def readable_files(self, agent: str, isolation: bool = True) -> list[str]:
        if not isolation:
            members = list(BLOCKS) + ["FE"]
        else:
            members = list(services(self.config)[service_of(self.config, agent)])
        out: list[str] = []
        for m in members:
            out += list(FE_FILES) if m == "FE" else self._block_files(m)
        return out + list(PLATFORM_FILES)

    def can_read(self, agent: str, rel: str, isolation: bool = True) -> bool:
        rel = _norm(rel)
        return rel is not None and (rel in self.readable_files(agent, isolation) or self.can_edit(agent, rel))

    def read_scope(self, agent: str, rel: str) -> str:
        """讀檔屬於哪一類溝通：self（自己）、team（同服務隊友）、cross（他服務，僅消融時）、shared（平台）。"""
        rel = _norm(rel) or rel
        if rel in PLATFORM_FILES:
            return "shared"
        if self.can_edit(agent, rel):
            return "self"
        owner = "FE" if rel in FE_FILES else rel.split("/")[1]
        same = service_of(self.config, owner) == service_of(self.config, agent)
        return "team" if same else "cross"

    # ---------- 子行程 ----------
    def _run(self, script: str, *args: str, env: dict[str, str] | None = None, timeout: int = 90):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "CONFINIUM_"))}
        e.update(self.env_extra)
        e.update(env or {})
        e["PYTHONPATH"] = str(self.root / "src")
        e["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            p = subprocess.run(
                [sys.executable, str(CHECKS / script), *args],
                cwd=self.root, env=e, capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return 124, "", f"逾時（{timeout} 秒）"
        return p.returncode, p.stdout, p.stderr

    def relativize(self, text: str) -> str:
        """把輸出裡工作區的絕對路徑換成代理人工具用的相對路徑（blocks/O/logic.py）。"""
        return text.replace(f"{self.pkg}/", "").replace(f"{CHECKS}/", "")

    def run_check(self, script: str) -> dict:
        code, out, err = self._run(script, "--config", self.config)
        last = out.strip().splitlines()[-1] if out.strip() else ""
        try:
            res = json.loads(last)
        except json.JSONDecodeError:
            res = {"pass": False, "checks": {}, "detail": (out + err)[-3000:]}
        if not res.get("pass") and err.strip() and not res.get("detail"):
            res["detail"] = err[-3000:]
        if isinstance(res.get("detail"), str):
            res["detail"] = self.relativize(res["detail"])
        return res

    def publish_contract(self, service: str | None) -> tuple[bool, str]:
        args = ["--config", self.config, "--out", str(self.contracts_dir)]
        if service:
            args += ["--service", service]
        code, out, err = self._run("gen_contract.py", *args)
        return code == 0, (out if code == 0 else self.relativize(err[-2000:]))

    def contract_text(self, service: str) -> str | None:
        oa = self.contracts_dir / f"{service}.openapi.json"
        aa = self.contracts_dir / f"{service}.asyncapi.yaml"
        if not oa.exists():
            return None
        text = f"# {service}.openapi.json\n{oa.read_text(encoding='utf-8')}"
        if aa.exists():
            text += f"\n# {service}.asyncapi.yaml\n{aa.read_text(encoding='utf-8')}"
        return text


def _norm(rel: str) -> str | None:
    """正規化代理人給的路徑；擋掉跳出工作區的寫法。"""
    rel = rel.strip()
    if rel.startswith("/"):
        # traceback 裡的絕對路徑（…/ws/src/confinium/system/blocks/O/logic.py）→ 工作區內的相對路徑；
        # 其他絕對路徑一律拒絕。轉完仍要過下面的權限檢查。
        marker = "/src/confinium/system/"
        if marker not in rel:
            return None
        rel = rel.split(marker, 1)[1]
    while rel.startswith("./"):
        rel = rel[2:]
    for prefix in ("src/confinium/system/", "confinium/system/", "system/"):
        if rel.startswith(prefix):
            rel = rel[len(prefix):]
    parts = Path(rel).parts
    if not parts or ".." in parts or Path(rel).is_absolute():
        return None
    return "/".join(parts)
