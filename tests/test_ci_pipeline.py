"""持续集成流水线的回归测试。

覆盖两件容易悄悄坏掉的事：

1. 开关（本地 / 托管运行器）取值的解析——写错一个别名，整条门禁的口径
   就反了，而且不会报错，只会"看起来都通过"。
2. 输出编码——自托管运行器那台机器的控制台代码页是 GBK，输出被重定向到
   文件时如果还用系统编码，阶段名里的符号会直接抛
   ``UnicodeEncodeError``，流水线在第一个阶段就崩。这个曾经真实发生过。
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def _ci_config():
    if "ci.config" in sys.modules:
        return sys.modules["ci.config"]
    sys.path.insert(0, str(ROOT))
    import ci.config as module

    return module


# -- 开关 ---------------------------------------------------------------


def test_default_mode_is_local():
    config = _ci_config()
    assert config.resolve_mode({}) == config.MODE_LOCAL


def test_mode_env_names():
    config = _ci_config()
    assert config.resolve_mode({config.MODE_ENV: "github"}) == config.MODE_GITHUB
    assert config.resolve_mode({config.MODE_ENV_ALIAS: "github"}) == config.MODE_GITHUB


def test_primary_env_wins_over_alias():
    config = _ci_config()
    env = {config.MODE_ENV: "local", config.MODE_ENV_ALIAS: "github"}
    assert config.resolve_mode(env) == config.MODE_LOCAL


def test_alias_values():
    config = _ci_config()
    for alias in ("actions", "remote", "github-actions", "GitHub"):
        assert config.normalize_mode(alias) == config.MODE_GITHUB


def test_unknown_mode_is_rejected():
    config = _ci_config()
    with pytest.raises(config.ModeError):
        config.normalize_mode("nope")


def test_strict_only_in_github_mode():
    config = _ci_config()
    assert config.CIConfig(mode=config.MODE_LOCAL).strict is False
    assert config.CIConfig(mode=config.MODE_GITHUB).strict is True


# -- 输出编码 -----------------------------------------------------------


def test_entrypoint_forces_utf8_output():
    """入口脚本一被加载就把标准输出/错误切成 UTF-8。

    用子进程验，免得改动当前解释器自己的输出设置。
    """
    snippet = (
        "import importlib.util, sys;"
        "spec = importlib.util.spec_from_file_location('ci_entrypoint', r'%s');"
        "m = importlib.util.module_from_spec(spec);"
        "spec.loader.exec_module(m);"
        "print(sys.stdout.encoding);"
        "print(sys.stderr.encoding)" % (ROOT / "scripts" / "ci.py")
    )
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "gbk"
    proc = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    lines = [line.strip().lower().replace("-", "") for line in proc.stdout.splitlines()]
    assert lines[:2] == ["utf8", "utf8"], proc.stdout


def test_entrypoint_runs_under_gbk_stdout():
    """在 GBK 控制台口径下重定向输出，入口脚本也不能崩。"""
    env = dict(os.environ)
    env.pop("PYTHONIOENCODING", None)
    env["PYTHONUTF8"] = "0"
    env["PYTHONIOENCODING"] = "gbk"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ci.py"), "--list-stages"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "doc-registry" in proc.stdout


def test_all_gate_stages_present():
    """门禁的六个阶段一个都不能少。"""
    sys.path.insert(0, str(ROOT))
    from ci.runner import build_stages

    names = [stage.name for stage in build_stages()]
    assert names == [
        "doc-registry",
        "secret-scan",
        "privacy-scan",
        "sast",
        "tests",
        "dast",
    ]
