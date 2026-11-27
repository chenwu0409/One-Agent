"""需求保真回归集：原话逐字、补齐有依据、冻结之后仍可分辨。

这一组守的是**材料契约**（不是链路）：

- **逐字**：主人的原话一个字都不改，提交后读回来仍然一致；
- **只许补事实**：补齐缺依据、或类别不是事实性缺口 → 提交前就拒；
- **不静默覆盖**：既有材料内容不同就报错，不偷偷改写；
- **核验读的是 MAEF 写出来的文件**：受管任务正文、受管配置、冻结的轮次配置，
  不是把我们提交前的文件读一遍就报"保真通过"；
- **轮次配置按真实契约校验**：JSON 轮次配置（不是 Markdown），两个端口不能相同、
  角色的网络面必须为空。

跑的是**离线假 MAEF 替身**——不装 MAEF、不花钱也能把材料链路验完。
替身按真实 MAEF 的口径校验（`roundspec` / `taskbinding`），不比真身宽松。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import maefenv
from apcore.adapters.maef import FakeMaef
from apcore.adapters.maef import materials as mat
from apcore.adapters.maef import roundspec
from apcore.adapters.maef import taskbinding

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


@pytest.fixture
def fake():
    return FakeMaef()


# -- 原话文件 ---------------------------------------------------------------


def test_request_is_one_file_with_the_original_verbatim(workdir):
    """只写一个原话文件，原话逐字。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    assert list(paths) == ["request"]
    assert paths["request"].name == "owner-request.md"
    text = paths["request"].read_text(encoding="utf-8")
    assert REQUEST in text
    # 原话一个字符都没改（前后只有标题与来源标注）
    assert items.original_text() == REQUEST


def test_gaps_are_marked_separately_from_the_original(workdir):
    """补齐在另一个段落里，标着"不是主人的原话"，每条带依据。"""
    items = mat.build(REQUEST, _gaps())
    text = items.write(workdir)["request"].read_text(encoding="utf-8")
    assert mat.ORIGINAL_HEADING in text
    assert mat.GAP_HEADING in text
    assert "缺的是：登录页在哪个文件" in text
    assert "补的是：src/web/login.tsx" in text
    assert "依据：项目目录结构" in text
    # 补齐在原话段落之外（标题把它隔开了）
    assert text.index(mat.ORIGINAL_HEADING) < text.index(mat.GAP_HEADING)
    assert text.index(REQUEST) < text.index(mat.GAP_HEADING)


def test_no_gaps_means_execute_as_spoken(workdir):
    """没有补齐：按原话执行，不自己加东西。"""
    items = mat.build(REQUEST, [])
    text = items.write(workdir)["request"].read_text(encoding="utf-8")
    assert "没有补齐" in text
    assert mat.parse_gaps(text) == []


def test_request_source_is_recorded(workdir):
    """原话从哪来（谁说的、什么时候说的）要记下来。"""
    items = mat.build(REQUEST, _gaps(), request_source="主人 2026-11-27")
    text = items.write(workdir)["request"].read_text(encoding="utf-8")
    assert "主人 2026-11-27" in text


# -- 只许补事实 -------------------------------------------------------------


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


def test_gap_missing_pieces_are_refused():
    """缺什么、补什么、依据是什么，缺一项都不许提交。"""
    for gap in (
        {"kind": "文件路径", "missing": "", "filled": "x", "basis": "y"},
        {"kind": "文件路径", "missing": "m", "filled": "", "basis": "y"},
    ):
        with pytest.raises(mat.MaterialError):
            mat.build(REQUEST, [gap])


# -- 不静默覆盖 -------------------------------------------------------------


def test_existing_material_is_not_silently_overwritten(workdir):
    """既有材料内容不同 → 报错，不偷偷改写。"""
    items = mat.build(REQUEST, _gaps())
    paths = items.write(workdir)
    paths["request"].write_text("换成别的话。", encoding="utf-8")
    with pytest.raises(mat.MaterialError) as exc:
        mat.build(REQUEST, _gaps()).write(workdir)
    assert "不覆盖" in str(exc.value)


def test_same_material_written_twice_is_idempotent(workdir):
    """同一份材料写两次：原样复用（重跑是幂等的）。"""
    items = mat.build(REQUEST, _gaps())
    first = items.write(workdir)["request"].read_text(encoding="utf-8")
    second = mat.build(REQUEST, _gaps()).write(workdir)["request"].read_text(
        encoding="utf-8"
    )
    assert first == second


# -- 回读核对 ---------------------------------------------------------------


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
    paths["request"].write_text(
        f"{mat.ORIGINAL_HEADING}\n\n{REQUEST}\n\n{mat.GAP_HEADING}\n\n（没有补齐：按原话执行）\n",
        encoding="utf-8",
    )
    verification = items.read_back(workdir)
    assert not verification["ok"]
    assert any("条数" in p for p in verification["problems"])


def test_gap_entries_are_structured(workdir):
    """呈报缺口：每条都能拆成缺什么/补什么/依据什么/什么类别。"""
    items = mat.build(REQUEST, _gaps())
    text = items.write(workdir)["request"].read_text(encoding="utf-8")
    entries = mat.gap_entries(text)
    assert entries == [
        {
            "kind": "文件路径",
            "missing": "登录页在哪个文件",
            "filled": "src/web/login.tsx",
            "basis": "项目目录结构",
        }
    ]


# -- 冻结之后：核验 MAEF 写出来的文件 ---------------------------------------


def test_verify_frozen_reads_the_files_maef_wrote(tmp_path, fake):
    """核验读的是 MAEF 写出来的受管材料：原话逐字、补齐仍带着标注。"""
    items = mat.build(REQUEST, _gaps())
    info = maefenv.fake_round(fake, tmp_path, request_text=REQUEST, gaps=_gaps())
    result = mat.verify_frozen(
        spec_file=info["spec_file"],
        materials=items,
        package_digest=info["package_digest"],
        task_ref=maefenv.TASK_ID,
    )
    assert result["ok"], result["problems"]
    assert result["original_verbatim"]
    assert result["gap_count"] == 1
    assert result["task_ref"] == maefenv.TASK_ID
    assert result["acceptance_ac_ids"] == list(maefenv.ACCEPTANCE)
    # 核验的是 MAEF 写的文件，不是我们提交前的那份
    assert "managed" in result["task_input_path"]
    assert "managed" in result["config_path"]


def test_verify_frozen_detects_a_tampered_original(tmp_path, fake):
    """冻结出来的正文里原话被改写了 → 如实报出来。"""
    items = mat.build(REQUEST, _gaps())
    info = maefenv.fake_round(fake, tmp_path, request_text=REQUEST, gaps=_gaps())
    frozen = json.loads(Path(info["spec_file"]).read_text(encoding="utf-8"))
    task_path = Path(frozen["materials"]["task_input"])
    task_path.write_text("# MAEF managed task v1\n\n换成别的话。\n", encoding="utf-8")
    result = mat.verify_frozen(
        spec_file=info["spec_file"],
        materials=items,
        package_digest=info["package_digest"],
        task_ref=maefenv.TASK_ID,
    )
    assert not result["ok"]
    assert any("原话" in p for p in result["problems"])


def test_verify_frozen_accepts_the_same_text_with_other_line_endings(tmp_path, fake):
    """同一段话、换行写法不同 → 仍然算一致（不是 MAEF 改写了正文）。

    真实 MAEF 在受管任务正文文件里写 `\\n`，在受管配置里写 `\\r\\n`：
    逐字比字节会把真的那一轮判成"不一致"。
    """
    items = mat.build(REQUEST, _gaps())
    info = maefenv.fake_round(fake, tmp_path, request_text=REQUEST, gaps=_gaps())
    frozen = json.loads(Path(info["spec_file"]).read_text(encoding="utf-8"))
    config_path = Path(frozen["materials"]["config"])
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["task_input"] = str(config["task_input"]).replace("\n", "\r\n")
    config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    result = mat.verify_frozen(
        spec_file=info["spec_file"],
        materials=items,
        package_digest=info["package_digest"],
        task_ref=maefenv.TASK_ID,
    )
    assert result["ok"], result["problems"]


def test_verify_frozen_requires_a_digest(tmp_path, fake):
    """MAEF 没给出摘要 → 如实报出来（不装作核过）。"""
    items = mat.build(REQUEST, _gaps())
    info = maefenv.fake_round(fake, tmp_path, request_text=REQUEST, gaps=_gaps())
    result = mat.verify_frozen(
        spec_file=info["spec_file"],
        materials=items,
        package_digest="",
        task_ref=maefenv.TASK_ID,
    )
    assert not result["ok"]
    assert any("摘要" in p for p in result["problems"])


# -- 轮次配置（真实 MAEF 的契约）--------------------------------------------


def test_round_spec_validation_rejects_a_markdown_spec(tmp_path):
    """上一版的错：把 Markdown 当轮次配置交上去。现在按 JSON 契约校验。"""
    path = tmp_path / "round-spec.md"
    path.write_text("# 口径\n这不是 JSON\n", encoding="utf-8")
    spec, problems = roundspec.load_round_spec(path)
    assert spec is None
    assert any("JSON" in p for p in problems)


def test_round_spec_validation_accepts_the_draft_maef_wrote(tmp_path, fake):
    """MAEF 备料写出来的草案轮次配置，按同一口径校验是通过的。"""
    info = maefenv.fake_round(fake, tmp_path)
    spec, problems = roundspec.load_round_spec(info["draft_spec"])
    assert problems == []
    assert spec is not None
    assert spec["run_id"] == info["run_id"]


def test_round_spec_rejects_same_ports_and_extra_fields(tmp_path, fake):
    """两个端口相同、多余字段 → 拒（与真实 MAEF 的 `checkScopeFacts()` 同一口径）。"""
    info = maefenv.fake_round(fake, tmp_path)
    raw = json.loads(Path(info["draft_spec"]).read_text(encoding="utf-8"))

    same_port = dict(raw)
    same_port["core_port"] = same_port["instance_port"]
    assert any("端口" in p for p in roundspec.validate_round_spec(same_port))

    extra = dict(raw)
    extra["unexpected_field"] = 1
    assert any("契约之外" in p for p in roundspec.validate_round_spec(extra))

    networked = json.loads(json.dumps(raw))
    networked["roles"]["builder"]["network"] = ["example.com"]
    assert any("网络面" in p for p in roundspec.validate_round_spec(networked))


# -- 任务卡绑定（真实 MAEF 的口径）------------------------------------------


def test_task_binding_requires_an_open_card_with_acceptance(tmp_path):
    """卡必须在账本里、没关闭、带验收条目。"""
    project = maefenv.make_project(tmp_path)
    binding, problem, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    assert binding is not None, problem
    assert binding.acceptance == list(maefenv.ACCEPTANCE)

    missing, problem, _ = taskbinding.read_task_binding(project, "NOPE")
    assert missing is None
    assert problem == "task_card_missing"


def test_task_binding_rejects_a_closed_card(tmp_path):
    """已关闭的卡不是新一轮的卡。"""
    project = maefenv.make_project(tmp_path)
    ledger = json.loads((project / ".sop" / "tasks.json").read_text(encoding="utf-8"))
    ledger["tasks"][0]["status"] = "done"
    (project / ".sop" / "tasks.json").write_text(
        json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
    )
    binding, problem, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    assert binding is None
    assert problem == "task_card_closed"


def test_task_binding_rejects_a_card_without_acceptance(tmp_path):
    """没有验收条目的卡不能绑一轮。"""
    project = maefenv.make_project(tmp_path)
    ledger = json.loads((project / ".sop" / "tasks.json").read_text(encoding="utf-8"))
    ledger["tasks"][0]["ac_ids"] = []
    (project / ".sop" / "tasks.json").write_text(
        json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
    )
    binding, problem, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    assert binding is None
    assert problem == "task_card_without_acceptance"


def test_task_binding_can_narrow_the_acceptance_items(tmp_path):
    """卡上可以收窄本轮交付的验收条目（收窄出来的必须是这张卡持有的）。"""
    project = maefenv.make_project(tmp_path)
    ledger = json.loads((project / ".sop" / "tasks.json").read_text(encoding="utf-8"))
    ledger["tasks"][0]["round_acceptance_ac_ids"] = ["AC-141"]
    (project / ".sop" / "tasks.json").write_text(
        json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
    )
    binding, problem, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    assert binding is not None, problem
    assert binding.acceptance == ["AC-141"]
    assert binding.narrowed

    ledger["tasks"][0]["round_acceptance_ac_ids"] = ["AC-999"]
    (project / ".sop" / "tasks.json").write_text(
        json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
    )
    binding, problem, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    assert binding is None
    assert problem == "task_acceptance_subset_invalid"


def test_binding_text_says_the_scope_is_not_widened(tmp_path):
    """绑定说明里要写明"本轮不处理遗留项"。"""
    project = maefenv.make_project(tmp_path)
    ledger = json.loads((project / ".sop" / "tasks.json").read_text(encoding="utf-8"))
    ledger["tasks"][0]["round_acceptance_ac_ids"] = ["AC-140"]
    (project / ".sop" / "tasks.json").write_text(
        json.dumps(ledger, ensure_ascii=False), encoding="utf-8"
    )
    binding, _, _ = taskbinding.read_task_binding(project, maefenv.TASK_ID)
    text = taskbinding.binding_text(binding)
    assert maefenv.TASK_ID in text
    assert "AC-140" in text
    assert "不在本轮范围内" in text
