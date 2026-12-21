# -*- coding: utf-8 -*-
"""后台运行期退出 → 消息区提示 ＋ 自动拉起（契约 v67 第六十七节）。

为什么要有它：所有者 2026-12-21 点了两件事——
①把运行环境迁到 ``C:\\Python314``（3.14.2）重建；
②补「**后台运行期退出 → 消息区提示 ＋ 自动拉起**」。

查实根因（读实现与运行记录查实的，不是猜的）：
项目虚拟环境 ``.venv`` 的 ``pyvenv.cfg`` 里 ``home`` 指向
**豆包沙箱运行时的解释器**（``...\\Doubao\\User Data\\sandbox_runtime\\bases\\<hash>\\python``），
那个 3.13.16 解释器在 2026-12-20 20:35 与 2026-12-21 09:46 两次
**原生访问冲突（0xc0000005）**——进程直接崩掉，工作台跟着一起死。
迁到 ``C:\\Python314`` 的 3.14.2 重建后，就不再依赖那个脆弱的解释器。

这一份回归盯住四件事：
1. **崩溃了要有话说**——消息区要有一句人话提示（不是静默）；
2. **要能自己爬起来**——后台退了，主进程按有界的节奏自动拉起；
3. **拉不起来要如实说**——试完了就报"没能拉起"，不无限重试也不假装没事；
4. **主人自己停的不算故障**——退出应用时后台跟着走，不弹提示、不重拉。
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "desktop" / "main.cjs"
PRELOAD = ROOT / "desktop" / "preload.cjs"
BRIDGE = ROOT / "desktop" / "ui" / "src" / "lib" / "bridge.ts"
STORE = ROOT / "desktop" / "ui" / "src" / "store" / "workbench.ts"
CHAT_PANEL = ROOT / "desktop" / "ui" / "src" / "components" / "chat" / "chat-panel.tsx"
RECOVERY = ROOT / "desktop" / "backend_recovery.cjs"


def _node() -> str | None:
    return shutil.which("node")


def _run_node(script: str) -> dict:
    node = _node()
    if not node:
        return {}
    proc = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"node 脚本报错：{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


# ------------------------------------------------------------------ 重试节奏

def test_recovery_retries_until_the_backend_comes_back():
    """后台第一次没起来 → 继续试；试到起来了 → 报"已恢复"。"""
    if not _node():
        return
    result = _run_node(
        """
        const {recoverBackend} = require('./desktop/backend_recovery.cjs');
        let tries = 0;
        const events = [];
        recoverBackend({
          attempts: 3,
          delays: [1, 1, 1],
          start: async () => {
            tries += 1;
            if (tries < 3) throw new Error('还没起来');
            return {origin: 'http://127.0.0.1:1234'};
          },
          onAttempt: (e) => events.push(e.state),
        }).then((r) => {
          console.log(JSON.stringify({ok: r.ok, tries, attempts: r.attempts, events}));
        });
        """
    )
    assert result.get("ok") is True
    assert result.get("tries") == 3
    assert result.get("attempts") == 3
    # 前两次是重试，最后一次是恢复。
    assert result.get("events") == ["retry", "retry", "restarted"]


def test_recovery_gives_up_after_a_bounded_number_of_tries():
    """一直起不来 → 到上限就停，如实带回错误（不无限重试）。"""
    if not _node():
        return
    result = _run_node(
        """
        const {recoverBackend} = require('./desktop/backend_recovery.cjs');
        let tries = 0;
        recoverBackend({
          attempts: 3,
          delays: [1, 1, 1],
          start: async () => { tries += 1; throw new Error('起不来'); },
        }).then((r) => {
          console.log(JSON.stringify({
            ok: r.ok, tries, attempts: r.attempts,
            error: String(r.error && r.error.message || ''),
          }));
        });
        """
    )
    assert result.get("ok") is False
    assert result.get("tries") == 3
    assert result.get("attempts") == 3
    assert "起不来" in result.get("error", "")


def test_recovery_stops_when_the_app_is_quitting():
    """主人自己退出应用 → 别再拉起（拉起来也没人用）。"""
    if not _node():
        return
    result = _run_node(
        """
        const {recoverBackend} = require('./desktop/backend_recovery.cjs');
        let tries = 0;
        recoverBackend({
          attempts: 3,
          delays: [1, 1, 1],
          shouldStop: () => true,
          start: async () => { tries += 1; return {}; },
        }).then((r) => {
          console.log(JSON.stringify({ok: r.ok, stopped: !!r.stopped, tries}));
        });
        """
    )
    assert result.get("ok") is False
    assert result.get("stopped") is True
    assert result.get("tries") == 0


# ------------------------------------------------------------------ 接线

def test_main_process_watches_the_backend_and_reports_status():
    """主进程当看门人：后台退了要知道、要说、要拉。"""
    text = MAIN.read_text(encoding="utf-8")
    assert "function handleBackendExit" in text
    assert "function beginRecovery" in text
    assert "notifyBackendStatus" in text
    # 退出应用是自己停的——不算故障，不提示、不重拉。
    assert "backendStopping = true;" in text
    # 有界重试：次数与间隔都写在明面上，不是无限循环。
    assert "const RECOVER_ATTEMPTS = " in text
    assert "const RECOVER_DELAYS = " in text


def test_bridge_and_preload_expose_the_backend_status():
    """界面要能听见后台的生死——桥上得有这条通道。"""
    preload = PRELOAD.read_text(encoding="utf-8")
    assert "onBackendStatus" in preload
    assert "workbench:backend-status" in preload
    bridge = BRIDGE.read_text(encoding="utf-8")
    assert "onBackendStatus" in bridge
    assert "BackendStatusPayload" in bridge


def test_store_reacts_to_backend_exit_and_reconnects():
    """后台退出 → 消息区提示；后台恢复 → 自己接回去（重新订阅、重新取数）。"""
    text = STORE.read_text(encoding="utf-8")
    assert "onBackendStatus" in text
    assert "backendNotice" in text
    assert "backendState" in text
    # 恢复之后要重新订阅（旧推送跟着崩掉的后台走了）与重新取数。
    assert "subscribeConversation" in text
    # 后台正在自动拉起时，别再弹一句自相矛盾的"请确认后台已启动"。
    assert "backendState === 'recovering'" in text


def test_chat_panel_shows_the_notice_without_squeezing_the_message_area():
    """提示要落在消息区里，而且是**浮着的一层**——不占消息区的布局高度。"""
    text = CHAT_PANEL.read_text(encoding="utf-8")
    assert 'data-testid="chat-backend-notice"' in text
    assert "backendNotice" in text
    # 浮层（absolute）而不是塞进正常流里占高度。
    notice_block = text[text.index('data-testid="chat-backend-notice"'):]
    notice_block = notice_block[:notice_block.index(">\n") + 1]
    assert "absolute" in notice_block


# ------------------------------------------------------------------ 运行环境

def test_project_venv_is_built_on_the_stable_python_not_the_sandbox_runtime():
    """虚拟环境不能再建在豆包沙箱的解释器上（那个会原生崩溃）。"""
    cfg = ROOT / ".venv" / "pyvenv.cfg"
    if not cfg.exists():
        return
    text = cfg.read_text(encoding="utf-8", errors="replace")
    home = ""
    for line in text.splitlines():
        if line.strip().startswith("home"):
            home = line.split("=", 1)[1].strip()
    assert home, "pyvenv.cfg 里读不到 home"
    assert "sandbox_runtime" not in home
    assert "Doubao" not in home
