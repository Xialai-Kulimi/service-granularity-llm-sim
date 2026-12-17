"""依切法啟動各服務與 GOV 的 uvicorn 行程，並寫出 runs/<config>/ports.json。"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from confinium.system.runtime import REPO_ROOT, service_name
from confinium.theory.scenarios import NAMED


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def _wait_ready(urls: dict[str, str], timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    pending = dict(urls)
    while pending and time.monotonic() < deadline:
        for name, base_url in list(pending.items()):
            try:
                r = httpx.get(f"{base_url}/health", timeout=0.5)
                if r.status_code == 200:
                    pending.pop(name)
            except httpx.HTTPError:
                pass
        if pending:
            time.sleep(0.1)
    if pending:
        raise TimeoutError(f"以下服務啟動逾時：{sorted(pending)}")


class Cluster:
    """管理一組依切法啟動的 uvicorn 行程。"""

    def __init__(
        self,
        config_name: str,
        host: str = "127.0.0.1",
        runs_dir: Path | None = None,
    ) -> None:
        if config_name not in NAMED:
            raise ValueError(f"未知的切法：{config_name}")
        self.config_name = config_name
        self.host = host
        self.runs_dir = runs_dir or (REPO_ROOT / "runs")
        self.ports_file = self.runs_dir / config_name / "ports.json"
        self.transport_log = self.runs_dir / "transport.jsonl"
        self.processes: list[subprocess.Popen[Any]] = []
        self.urls: dict[str, str] = {}

    def start(self) -> dict[str, str]:
        partition = NAMED[self.config_name]
        ports: dict[str, int] = {}
        for group in partition:
            svc = service_name(group)
            ports[svc] = _free_port(self.host)
        ports["GOV"] = _free_port(self.host)

        self.urls = {name: f"http://{self.host}:{port}" for name, port in ports.items()}
        self.ports_file.parent.mkdir(parents=True, exist_ok=True)
        self.ports_file.write_text(
            json.dumps(
                {"config": self.config_name, "ports": ports, "urls": self.urls},
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        base_env = os.environ.copy()
        base_env["CONFINIUM_CONFIG"] = self.config_name
        base_env["CONFINIUM_PORTS_FILE"] = str(self.ports_file)
        base_env["CONFINIUM_TRANSPORT_LOG"] = str(self.transport_log)

        for group in partition:
            svc = service_name(group)
            env = dict(base_env)
            env["CONFINIUM_SERVICE"] = svc
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "confinium.system.service:app_from_env",
                    "--factory",
                    "--host",
                    self.host,
                    "--port",
                    str(ports[svc]),
                    "--log-level",
                    "warning",
                ],
                env=env,
            )
            self.processes.append(proc)

        gov_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "confinium.system.gov_stub:app",
                "--host",
                self.host,
                "--port",
                str(ports["GOV"]),
                "--log-level",
                "warning",
            ],
            env=base_env,
        )
        self.processes.append(gov_proc)

        try:
            _wait_ready(self.urls)
        except Exception:
            self.stop()
            raise
        return dict(self.urls)

    def stop(self) -> None:
        for proc in self.processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in self.processes:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        self.processes.clear()

    def __enter__(self) -> Cluster:
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="啟動 Confinium 微服務群")
    parser.add_argument("--config", required=True, choices=sorted(NAMED))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)

    cluster = Cluster(args.config, host=args.host)
    urls = cluster.start()
    print(f"已啟動切法 {args.config}，ports 寫入 {cluster.ports_file}")
    for name, url in urls.items():
        print(f"  {name}: {url}")

    stop_requested = False

    def _handle_sig(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    try:
        while not stop_requested:
            time.sleep(0.2)
    finally:
        cluster.stop()


if __name__ == "__main__":
    main()
