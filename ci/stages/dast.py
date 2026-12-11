"""阶段六：动态安全扫描（DAST）。

把真的服务起起来（``apcore.api:app``），用真的 HTTP 请求打它，检查
**认证与租户隔离**这几条边界是不是真的守住了。

隔离做法
--------
服务跑在一个临时目录里（``AP_HOME`` 指向它），租户用叠加配置临时加两个
（``ci-a`` / ``ci-b``），令牌是这一步现造的假令牌，通过环境变量传进去
——不进配置文件、不进仓库、不碰开发库。

探针与期望
----------
期望值写的是**应该守住的边界**，不是"现在碰巧是什么"：

1. 契约元信息不需要身份 → 200
2. 需要令牌的租户，不带令牌 → 401
3. 带一个不存在的令牌 → 401
4. 令牌 A 访问自己的租户 → 200，且身份是租户 A
5. 令牌 A 冒充租户 B → 403（令牌不能用于其它租户）
6. 只有只读权限的个人令牌访问内部入口 → 403
7. 有审批权限的内部令牌访问同一个内部入口 → 200

服务起完一定关掉（Windows 上按进程树杀干净），不留后台进程。
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import CIConfig
from ..runner import Stage, StageResult

TOKEN_A_ENV = "CI_TOKEN_A"
TOKEN_B_ENV = "CI_TOKEN_B"

# 这两个令牌是这一步现造的假令牌，不对应任何真实身份。
TOKEN_A = "ci-dast-token-a-not-a-real-secret"
TOKEN_B = "ci-dast-token-b-not-a-real-secret"


@dataclass
class Probe:
    """一条探针。"""

    key: str
    title: str
    method: str
    path: str
    expect_status: int
    token: str | None = None
    tenant: str | None = None
    expect_body: dict[str, object] | None = None

    def headers(self) -> dict[str, str]:
        out: dict[str, str] = {}
        if self.token:
            out["Authorization"] = f"Bearer {self.token}"
        if self.tenant:
            out["X-Ap-Tenant"] = self.tenant
        return out


PROBES: tuple[Probe, ...] = (
    Probe(
        key="meta-open",
        title="契约元信息不需要身份",
        method="GET",
        path="/v1/meta",
        expect_status=200,
    ),
    Probe(
        key="no-token",
        title="需要令牌的租户，不带令牌",
        method="GET",
        path="/v1/me",
        expect_status=401,
        tenant="ci-a",
    ),
    Probe(
        key="bad-token",
        title="带一个不存在的令牌",
        method="GET",
        path="/v1/me",
        expect_status=401,
        token="ci-dast-token-does-not-exist",
        tenant="ci-a",
    ),
    Probe(
        key="own-tenant",
        title="令牌 A 访问自己的租户",
        method="GET",
        path="/v1/me",
        expect_status=200,
        token=TOKEN_A,
        tenant="ci-a",
        expect_body={"tenant": "ci-a"},
    ),
    Probe(
        key="cross-tenant",
        title="令牌 A 冒充租户 B",
        method="GET",
        path="/v1/me",
        expect_status=403,
        token=TOKEN_A,
        tenant="ci-b",
    ),
    Probe(
        key="internal-blocked",
        title="只读个人令牌访问内部入口",
        method="GET",
        path="/v1/maef/tasks",
        expect_status=403,
        token=TOKEN_A,
        tenant="ci-a",
    ),
    Probe(
        key="internal-allowed",
        title="有审批权限的内部令牌访问内部入口",
        method="GET",
        path="/v1/maef/tasks",
        expect_status=200,
        token=TOKEN_B,
        tenant="ci-b",
    ),
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _overlay_yaml(home: Path) -> str:
    """临时租户叠加配置。

    两个租户：``ci-a`` 只有只读权限（模拟个人/客户令牌），
    ``ci-b`` 有审批权限（模拟内部令牌）。目录都指到临时目录里，
    绝不写进仓库、也绝不碰开发库。
    """
    a_home = (home / "tenants" / "ci-a").as_posix()
    b_home = (home / "tenants" / "ci-b").as_posix()
    return (
        "tenants:\n"
        "  ci-a:\n"
        "    name: CI 租户 A（只读）\n"
        f"    home: {a_home}\n"
        "    scopes: [read]\n"
        "    tokens:\n"
        f"      - env: {TOKEN_A_ENV}\n"
        "        principal: ci-a\n"
        "        scopes: [read]\n"
        "  ci-b:\n"
        "    name: CI 租户 B（内部）\n"
        f"    home: {b_home}\n"
        "    scopes: [read, approve]\n"
        "    tokens:\n"
        f"      - env: {TOKEN_B_ENV}\n"
        "        principal: ci-b\n"
        "        scopes: [read, approve]\n"
    )


class _Server:
    """起一个真的服务，跑完一定关掉。"""

    def __init__(self, root: Path, home: Path) -> None:
        self.root = root
        self.home = home
        self.port = _free_port()
        self.proc: subprocess.Popen[bytes] | None = None
        self.log_path = home / "dast-server.log"

    def start(self, timeout_s: int = 90) -> tuple[bool, str]:
        overlay = self.home / "tenants.overlay.yaml"
        overlay.write_text(_overlay_yaml(self.home), encoding="utf-8")
        for tenant in ("ci-a", "ci-b"):
            (self.home / "tenants" / tenant).mkdir(parents=True, exist_ok=True)

        env = dict(os.environ)
        env.update(
            {
                "AP_HOME": str(self.home),
                "AP_TENANTS_OVERLAY": str(overlay),
                TOKEN_A_ENV: TOKEN_A,
                TOKEN_B_ENV: TOKEN_B,
                "PYTHONPATH": str(self.root / "src"),
                "PYTHONIOENCODING": "utf-8",
            }
        )
        argv = [
            sys.executable,
            "-m",
            "uvicorn",
            "apcore.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
            "--log-level",
            "warning",
        ]
        self.log = self.log_path.open("wb")
        self.proc = subprocess.Popen(
            argv,
            cwd=str(self.root),
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )

        import httpx

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                return False, f"服务没起来就退了（退出码 {self.proc.returncode}）"
            try:
                resp = httpx.get(f"http://127.0.0.1:{self.port}/v1/meta", timeout=2.0)
                if resp.status_code == 200:
                    return True, ""
            except Exception:  # noqa: BLE001 - 还没起来是常态
                pass
            time.sleep(0.3)
        return False, f"等了 {timeout_s} 秒服务还没起来"

    def stop(self) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            if sys.platform.startswith("win"):
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            else:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
        try:
            self.log.close()
        except Exception:  # noqa: BLE001
            pass


class DastStage(Stage):
    name = "dast"
    title = "动态安全扫描（真服务 + 认证/租户隔离探针）"

    def run(self, config: CIConfig) -> StageResult:
        root = Path(config.repo_root)
        details: list[str] = []

        try:
            import httpx
        except ImportError:
            message = "缺 httpx，跑不了动态扫描。"
            if config.strict:
                return StageResult(
                    name=self.name, status="fail", summary=message, details=details
                )
            return StageResult(
                name=self.name, status="skip", summary=message, details=details
            )

        with tempfile.TemporaryDirectory(prefix="oneagent-dast-") as tmp:
            home = Path(tmp) / "home"
            home.mkdir(parents=True, exist_ok=True)
            server = _Server(root, home)
            ok, why = server.start()
            if not ok:
                server.stop()
                details.append("--- 服务日志 ---")
                details.extend(_tail(server.log_path))
                message = f"服务没起来：{why}"
                if config.strict:
                    return StageResult(
                        name=self.name,
                        status="fail",
                        summary=message,
                        details=details,
                    )
                return StageResult(
                    name=self.name,
                    status="skip",
                    summary=message,
                    details=details,
                )

            details.append(f"服务已起：127.0.0.1:{server.port}")
            base = f"http://127.0.0.1:{server.port}"
            failures: list[str] = []
            try:
                for probe in PROBES:
                    try:
                        resp = httpx.request(
                            probe.method,
                            base + probe.path,
                            headers=probe.headers(),
                            timeout=15.0,
                        )
                    except Exception as exc:  # noqa: BLE001 - 探针失败也是结论
                        failures.append(
                            f"  {probe.key}（{probe.title}）：请求本身失败 — {exc}"
                        )
                        continue

                    status = resp.status_code
                    note = ""
                    if status != probe.expect_status:
                        note = f"期望 {probe.expect_status}，实际 {status}"
                        failures.append(
                            f"  {probe.key}（{probe.title}）：{note}"
                            f"  响应：{resp.text[:200]}"
                        )
                    elif probe.expect_body:
                        try:
                            body = resp.json()
                        except ValueError:
                            body = None
                        if not isinstance(body, dict):
                            failures.append(
                                f"  {probe.key}（{probe.title}）：响应不是 JSON 对象"
                            )
                        else:
                            wrong = {
                                k: (v, body.get(k))
                                for k, v in probe.expect_body.items()
                                if body.get(k) != v
                            }
                            if wrong:
                                failures.append(
                                    f"  {probe.key}（{probe.title}）：响应字段不对 {wrong}"
                                )
                    details.append(
                        f"  {probe.key:<18} {probe.method} {probe.path} → {status}"
                        + (f"  ✗ {note}" if note else "  ✓")
                    )
            finally:
                server.stop()

        if failures:
            details.append("")
            details.append("未通过的探针：")
            details.extend(failures)
            return StageResult(
                name=self.name,
                status="fail",
                summary=f"{len(failures)} 条探针未通过",
                details=details,
            )
        return StageResult(
            name=self.name,
            status="pass",
            summary=f"{len(PROBES)} 条探针全部按期望通过",
            details=details,
        )


def _tail(path: Path, lines: int = 30) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return text.strip().splitlines()[-lines:]
