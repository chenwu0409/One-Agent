"""需求保真回归集：原话与补齐分开，prepare 之后仍可分辨。

阶段 6 的完成判据：
- **分开**：原话一个文件、补齐一个文件；Agent 看到的输入也分两块；
- **逐字**：原话一个字都不改（提交后读回来仍然一致）；
- **只许补事实**：补齐缺依据、或类别不是事实性缺口 → 提交前就拒；
- **可回读**：冻结之后读回来核对，原话一致、补齐一条不少。

这里跑的是**离线假 MAEF 替身**——不装 MAEF、不花钱也能把材料链路验完。
"""
from __future__ import annotations

import json

import pytest

from apcore.adapters.maef import FakeMaef
from apcore.adapters.maef import materials as mat

REQUEST = "把登录页的按钮颜色改成品牌色，并补一条回归测试。"


def _gaps() -> list[dict[str, str]]:
    return [
        {
            "kind": "文件路径",
            "missing": "登录页在哪个文件",
            "filled": "src/web/login.tsx",
            "basis": "项目目录结构",
        }
    ]


@pytest.fixture
def workdir(tmp_path):
    return tmp_path / "round-1"


def test_request_and_spec_are_two_files(workdir):
    """原话与补齐落成两个文件。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    assert paths["request"].name == "request.md"
    assert paths["spec"].name == "spec.md"
    assert paths["request"].exists() and paths["spec"].exists()


def test_request_is_verbatim(workdir):
    """原话逐字：一个字符都不改。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    text = paths["request"].read_text(encoding="utf-8")
    assert text == REQUEST
    # 原话文件里不许混进补齐
    assert "补齐" not in text
    assert "src/web/login.tsx" not in text


def test_spec_marks_every_gap(workdir):
    """补齐每一条都要标注：缺的是什么、补的是什么、依据是什么。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    text = paths["spec"].read_text(encoding="utf-8")
    assert "缺的是：登录页在哪个文件" in text
    assert "补的是：src/web/login.tsx" in text
    assert "依据：项目目录结构" in text


def test_gap_without_basis_is_refused():
    """没有依据的补齐就是替主人做方向决定——不许补。"""
    with pytest.raises(mat.MaterialError) as exc:
        mat.build(
            REQUEST,
            [
                {
                    "kind": "文件路径",
                    "missing": "登录页在哪个文件",
                    "filled": "src/web/login.tsx",
                    "basis": "",
                }
            ],
        )
    assert "依据" in str(exc.value)


def test_direction_gap_is_refused():
    """方向类补齐直接拒：只许补事实性缺口。"""
    with pytest.raises(mat.MaterialError) as exc:
        mat.build(
            REQUEST,
            [
                {
                    "kind": "技术方案",
                    "missing": "用什么方案",
                    "filled": "改成用 CSS 变量",
                    "basis": "我觉得这样更好",
                }
            ],
        )
    assert "方向" in str(exc.value) or "事实性缺口" in str(exc.value)


def test_empty_request_is_refused():
    """原话不能空。"""
    with pytest.raises(mat.MaterialError):
        mat.build("", [])


def test_read_back_confirms_verbatim_and_gaps(workdir):
    """回读核对：原话一致、补齐一条不少。"""
    items = mat.build(REQUEST, _gaps())
    items.write(workdir)
    verification = items.read_back(workdir)
    assert verification["ok"], verification
    assert verification["request_verbatim"]
    assert verification["gap_count"] == 1


def test_read_back_detects_a_tampered_request(workdir):
    """原话被改写了要看得出来。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    paths["request"].write_text("把登录页的按钮颜色改成蓝色。", encoding="utf-8")
    verification = items.read_back(workdir)
    assert not verification["ok"]
    assert any("原话" in p for p in verification["problems"])


def test_read_back_detects_a_lost_gap(workdir):
    """补齐少了一条要看得出来。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    paths["spec"].write_text("# 口径（补齐清单）\n（没有补齐：按原话执行）\n", encoding="utf-8")
    verification = items.read_back(workdir)
    assert not verification["ok"]
    assert any("条数" in p for p in verification["problems"])


def test_submit_prepare_freezes_and_verifies(workdir):
    """提交给 MAEF 冻结，再读回来核对。"""
    fake = FakeMaef()
    items = mat.build(REQUEST, _gaps(), request_source="主人 2026-11-27")
    payload = mat.submit_prepare(fake, items, workdir)
    assert payload["outcome"] == "ok", payload["reason"]
    assert payload["verified"], payload
    # 冻结下来的仍是两份来源
    frozen = fake.frozen_materials()
    key = payload["result"].data["package_digest"]
    assert frozen[key]["request"] == REQUEST
    assert "补的是：src/web/login.tsx" in frozen[key]["spec"]


def test_submit_prepare_reports_refusal_as_is(workdir):
    """MAEF 拒绝：如实呈报，不重试、不新建轮次。"""
    fake = FakeMaef(refuse_next="prepare")
    items = mat.build(REQUEST, _gaps())
    payload = mat.submit_prepare(fake, items, workdir)
    assert payload["outcome"] == "refused"
    assert not payload["verified"]
    assert payload["result"].legal


def test_submit_prepare_rejects_bad_materials_before_calling(workdir):
    """材料不合规：本地就拒，MAEF 一次都不调。"""
    fake = FakeMaef()
    items = mat.Materials(request=REQUEST, gaps=[])
    items.gaps.append(
        mat.Gap(kind="技术方案", missing="用什么", filled="CSS 变量", basis="我觉得")
    )
    with pytest.raises(mat.MaterialError):
        mat.submit_prepare(fake, items, workdir)
    assert fake.calls == [], "不合规的材料竟然提交了"


def test_service_accepts_two_channels(tmp_path, monkeypatch):
    """接口层也走两条通道：原话与补齐分开收。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.contract import RunRequest
    from apcore.service import _task_text
    from apcore.settings import get_settings

    get_settings.cache_clear()
    try:
        req = RunRequest(
            task="按原话做",
            request_text=REQUEST,
            gaps=[
                {
                    "kind": "文件路径",
                    "missing": "登录页在哪个文件",
                    "filled": "src/web/login.tsx",
                    "basis": "项目目录结构",
                }
            ],
        )
        text = _task_text(req)
        assert REQUEST in text
        assert "【原话（逐字，不得改写）】" in text
        assert "【补齐（事实性缺口，依据已标注）】" in text
        assert "依据：项目目录结构" in text
    finally:
        get_settings.cache_clear()


def test_service_refuses_a_gap_without_basis(tmp_path, monkeypatch):
    """接口层也拦"没有依据的补齐"：提交前就拒。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.contract import RunRequest
    from apcore.service import ServiceError, _check_gaps
    from apcore.settings import get_settings

    get_settings.cache_clear()
    try:
        # 契约层就要求依据非空（basis: min_length=1）
        with pytest.raises(Exception):
            RunRequest(
                task="做点事",
                request_text=REQUEST,
                gaps=[
                    {
                        "kind": "文件路径",
                        "missing": "登录页在哪个文件",
                        "filled": "src/web/login.tsx",
                        "basis": "",
                    }
                ],
            )

        # 业务层再兜一道（老数据 / 内部调用绕开契约时）
        class _Gap:
            basis = ""

        class _Req:
            gaps = [_Gap()]

        with pytest.raises(ServiceError) as exc:
            _check_gaps(_Req())
        assert "依据" in str(exc.value)
    finally:
        get_settings.cache_clear()


def test_service_records_the_two_channels(tmp_path, monkeypatch):
    """接口层把两条通道分开记下来（原话逐字、补齐逐条）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.contract import RunRequest
    from apcore.service import _check_gaps
    from apcore.settings import get_settings

    get_settings.cache_clear()
    try:
        req = RunRequest(
            task="做点事",
            request_text=REQUEST,
            request_source="主人 2026-11-27",
            gaps=[
                {
                    "kind": "文件路径",
                    "missing": "登录页在哪个文件",
                    "filled": "src/web/login.tsx",
                    "basis": "项目目录结构",
                }
            ],
        )
        _check_gaps(req)  # 合规，不拒
        assert req.request_text == REQUEST
        assert req.gaps[0].basis == "项目目录结构"
    finally:
        get_settings.cache_clear()
