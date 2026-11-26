"""依赖基线回归：版本漂移必须被自检与 CI 同时看见。"""
from __future__ import annotations

from apcore.deps import compare_dependencies, locked_versions


def test_repo_lock_matches_current_environment():
    """仓库里的锁文件必须与当前环境一致。"""
    report = compare_dependencies()
    assert report["checked"] > 0, "锁文件为空或缺失"
    assert report["ok"], f"依赖版本漂移: {report['drift']}"


def test_drift_is_detected(tmp_path):
    """锁文件与实际不符时必须报漂移。"""
    lock = tmp_path / "lock.txt"
    lock.write_text("langgraph==1.2.24\n", encoding="utf-8")
    assert compare_dependencies(lock)["ok"] is True

    lock.write_text("langgraph==0.0.1\n", encoding="utf-8")
    report = compare_dependencies(lock)
    assert report["ok"] is False
    assert report["drift"][0]["name"] == "langgraph"
    assert report["drift"][0]["locked"] == "0.0.1"


def test_missing_package_is_reported(tmp_path):
    """锁了但没装的包也要报出来。"""
    lock = tmp_path / "lock.txt"
    lock.write_text("definitely-not-installed-pkg==1.0.0\n", encoding="utf-8")
    report = compare_dependencies(lock)
    assert report["ok"] is False
    assert report["drift"][0]["installed"] is None


def test_lock_parsing_ignores_comments_and_options():
    lock_versions = locked_versions()
    assert "langgraph" in lock_versions
    assert all("==" not in v for v in lock_versions.values()), "解析结果应是纯版本号"
    assert all(not name.startswith("-") for name in lock_versions)
