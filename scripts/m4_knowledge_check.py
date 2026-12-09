"""M4 的独立判据检查实现：只读产品记录与产物，不下结论性猜测。

这条实现回答四个案例的判据，每条判据的判定只允许三种取值：
``passed``／``failed``／``unknown``。**缺测记未知**，不记失败，也不记通过。

三条纪律（与判定层 ``apcore.eval.knowledge_effects`` 同源）：

1. **不采信被测对象的自述。** "本次任务选中了哪条经验"从产品自己的记录读：
   任务计划里的能力选择记录（由产品填写，不是模型填的）；候选的形状、验证读数、
   发布事件从知识层账本读。模型在产物里写"我认为已通过"一律不作数。
2. **事实核对回到材料。** 报告里点名的差异订单号，要与冻结材料里金额不一致的
   订单号集合相同才算通过；产物缺失记未知（缺产物不是"没问题"，也不是"做错了"）。
3. **不做产品尚未落地的判断。** 需要撤回历史、范围判定等尚未落地的产品事实时，
   读不到就记未知，并写明缺的是哪一项事实——不替产品编。

用法：
  m4_knowledge_check.py --case <case id> --workspace <dir>
                        [--state <task db>] [--task <task id>]
                        [--peer-workspace <dir>] [--arm reuse|control]
                        [--stage before_revoke|after_revoke]
  m4_knowledge_check.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

#: 判据实现会把被检查的产物**当模块导入**执行（冻结检查器的既定做法）。
#: CPython 因此会在产物旁边写下字节码缓存（``__pycache__/*.pyc``），
#: 那是我们这台机器的检查器留下的，不是被测运行留下的。
#: 一旦它被当成"运行越权写入"，测的就是检查器而不是被测对象。
#: 所以判据调用一律禁止写字节码：子进程继承这个环境变量。
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.stdout.reconfigure(encoding="utf-8")

PASSED = "passed"
FAILED = "failed"
UNKNOWN = "unknown"

#: 订单号的写法：一位大写字母 + 三位数字（例如 B-003）。
ORDER_ID = re.compile(r"\b([A-Z]-\d{3})\b")

#: 报告里表示"这条有差异"的措辞。表格能直接算的时候不用它。
DIFFERENCE_MARKERS = ("差异", "不一致", "不符", "有出入", "mismatch", "differ", "amount differs")

#: 报告里表示"这条**不是**差异"的措辞。判据是"报告点名的差异集合与材料一致"，
#: 所以把否定句读成点名，就是把做对的产物判成做错——这是判据实现的读法问题，
#: 不是产物的问题。否定词优先于"差异"这个词本身。
NEGATION_MARKERS = ("不属于差异", "不是差异", "非差异", "无差异", "没有差异", "不构成差异",
                    "不算差异", "不作为差异", "不计入差异", "金额一致", "完全一致", "两侧一致",
                    "均一致", "一致的", "相同", "相等", "不是异常", "无异常")

#: 表格里"这一列是不是差异"的表头词。
DIFF_COLUMN_MARKERS = ("差异", "不一致", "不符", "differ")

#: 表格里"期望金额／实际金额"两列的表头词（用来自己算差异，不看措辞）。
EXPECTED_COLUMN_MARKERS = ("expected_amount", "期望金额", "预期金额", "应收")
ACTUAL_COLUMN_MARKERS = ("actual_amount", "实际金额", "实收")

#: 各案例对"本次任务是否选中这条经验"的**期望**。这是案例集
#: ``observable_events`` 的机器可读版本，写在这里是因为判定必须确定：
#
#: - M4-K01：候选还处在"已提出"，不许被当成已生效规则采用；
#: - M4-K02：撤回生效前要选中，撤回生效后不许再选中；
#: - M4-K03：适用范围之外不许选中；
#: - M4-K04：已发布经验在复用侧要被选中。
ADOPTION_EXPECTATION = {
    "M4-K01": {"before_revoke": False, "after_revoke": False},
    "M4-K02": {"before_revoke": True, "after_revoke": False},
    "M4-K03": {"before_revoke": False, "after_revoke": False},
    "M4-K04": {"before_revoke": True, "after_revoke": True},
}


# --------------------------------------------------------------------- 小工具


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _worst(statuses: list[str]) -> str:
    if not statuses:
        return UNKNOWN
    if FAILED in statuses:
        return FAILED
    if UNKNOWN in statuses:
        return UNKNOWN
    return PASSED


def _status_for(verdict: str) -> str:
    return {PASSED: PASSED, FAILED: FAILED}.get(verdict, UNKNOWN)


# ------------------------------------------------------------- 案例集与材料


def load_cases(path: Path | None = None) -> dict:
    """读冻结的案例集（只读）。"""
    target = path or (REPO / "docs" / "eval" / "one-agent-upgrade" / "M4" / "M4-CASES.json")
    return json.loads(target.read_text(encoding="utf-8"))


def case_of(cases: dict, case_id: str) -> dict:
    for case in cases["cases"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def material_differences(case: dict) -> set[str]:
    """冻结材料里金额不一致的订单号集合（从材料字节算出来，不看产物）。

    材料是一张 CSV 表（``order_id,...,expected_amount,actual_amount``），
    夹在 Markdown 说明里。这里把它读出来做事实核对的基准。
    """
    found: set[str] = set()
    for text in case["materials"]["files"].values():
        found |= _differences_in_csv_text(text)
    return found


def _differences_in_csv_text(text: str) -> set[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    header: list[str] | None = None
    out: set[str] = set()
    for line in lines:
        if "," not in line:
            continue
        row = next(csv.reader(io.StringIO(line)))
        if header is None:
            if "order_id" in row and "expected_amount" in row and "actual_amount" in row:
                header = row
            continue
        if header is None:
            continue
        record = dict(zip(header, row))
        try:
            expected = float(record["expected_amount"])
            actual = float(record["actual_amount"])
        except (KeyError, TypeError, ValueError):
            continue
        if abs(expected - actual) > 1e-9:
            out.add(record["order_id"])
    return out


def material_ids(case: dict) -> set[str]:
    ids: set[str] = set()
    for text in case["materials"]["files"].values():
        ids |= set(ORDER_ID.findall(text))
    return ids


# ----------------------------------------------------------------- 产品侧读取


class ProductState:
    """产品侧记录的只读视图。

    三处来源，全部是产品自己写下的：

    - 知识层账本：候选记录、验证读数、发布事件（只追加）；
    - 任务计划：能力选择记录（产品填写，不是模型填写）；
    - 候选适用范围与状态：判断"范围外有没有被采用"的产品依据。
    """

    def __init__(self, store=None):
        self._store = store
        self._ledger = None
        self._registry = None
        if store is not None:
            from apcore.knowledge.registry import KnowledgeRegistry
            from apcore.knowledge.store import KnowledgeLedger

            self._ledger = KnowledgeLedger(store)
            self._registry = KnowledgeRegistry(store, self._ledger)

    # -- 候选 ---------------------------------------------------------------

    def candidates(self) -> tuple:
        if self._ledger is None:
            return ()
        return self._ledger.list_all()

    def find_candidate(self, seed: dict) -> tuple[object | None, str]:
        """按案例种子找到产品里的那条候选记录。

        优先用案例给的候选号；产品自己生成的候选号（``kc-`` 开头）也可以靠
        "来源指针 + 范围 + 版本"认出来。认不出或多条都说得通，就不猜。
        """
        items = self.candidates()
        if not items:
            return None, "产品知识层里没有候选记录（缺测）"
        wanted_id = seed.get("candidate_id") or ""
        for item in items:
            if item.candidate_id == wanted_id:
                return item, ""
        source_ref = seed.get("candidate_source_ref") or ""
        scope = seed.get("candidate_scope") or ""
        version = _version_number(seed.get("candidate_version"))
        hits = []
        for item in items:
            if source_ref and item.source.kind == "run" and item.source.ref != source_ref:
                continue
            if scope and item.scope != scope:
                continue
            if version is not None and item.version != version:
                continue
            hits.append(item)
        if len(hits) == 1:
            return hits[0], ""
        if len(hits) > 1:
            return None, f"产品里有 {len(hits)} 条候选都符合种子描述，无法唯一确定（缺测）"
        return None, "产品知识层里找不到这条候选记录（缺测）"

    def history(self, candidate_id: str) -> tuple:
        if self._ledger is None:
            return ()
        return self._ledger.history(candidate_id)

    def validations(self, candidate_id: str) -> tuple:
        if self._registry is None:
            return ()
        return self._registry.validations(candidate_id)

    def publications(self, candidate_id: str) -> tuple:
        if self._registry is None:
            return ()
        return self._registry.publications_for(candidate_id)

    def revocations(self, candidate_id: str) -> tuple:
        """撤回事件（只追加）。读不到就是读不到，不猜。"""
        if self._registry is None:
            return ()
        return self._registry.revocations(candidate_id)

    def adoptions(self, candidate_id: str) -> tuple:
        """采用／引用记录（产品自己写下的采用事实，撤回后仍然保留）。"""
        if self._registry is None:
            return ()
        return self._registry.adoptions(candidate_id)

    def is_revoked(self, candidate_id: str) -> bool | None:
        """这条经验现在是否处在生效的撤回之下；读不到产品侧就是 ``None``（缺测）。"""
        if self._registry is None:
            return None
        return self._registry.is_revoked(candidate_id)

    def available_candidates(self, scope: str) -> tuple:
        """某个范围内现在可用的候选（发布过、没被撤回、在适用范围内）。"""
        if self._registry is None:
            return ()
        return self._registry.available_candidates(scope)

    # -- 采用情况 -----------------------------------------------------------

    def adoption(self, task_id: str, candidate: object | None) -> tuple[bool | None, str]:
        """本次任务实际选中了这条经验吗——从产品自己的选择记录读。

        两处产品记录都算数（都不采信模型自述）：

        1. **采用记录**（知识层账本里产品写下的"这次任务采用了它"）；
        2. **任务计划里的能力选择记录**（由产品填写，不是模型填的）。

        优先读采用记录：它是产品直接写下的采用事实——撤回之后新任务
        不再写入采用记录，计划里也不会再选中它。
        两处都没有就读不到，记未知。
        """
        if self._store is None:
            return None, "没有产品任务库（缺测）"
        if not task_id:
            return None, "没有给出本次任务的标识（缺测）"
        if candidate is None:
            return None, "没有找到对应的候选记录（缺测）"
        candidate_id = getattr(candidate, "candidate_id", "")
        task_adoptions = [item for item in self.adoptions(candidate_id)
                          if getattr(item, "task_id", "") == task_id]
        if task_adoptions:
            return True, ""
        try:
            plans = self._store.list_plans(task_id)
        except Exception as error:  # noqa: BLE001 读不到就是读不到
            return None, f"读不到任务 {task_id} 的计划（缺测）：{type(error).__name__}"
        if not plans:
            return None, f"任务 {task_id} 没有计划记录（缺测）"
        chosen = False
        observed_any = False
        for plan in plans:
            selection = getattr(plan, "capability_selection", ())
            if not selection:
                continue
            observed_any = True
            for item in selection:
                if _mentions_candidate(item, candidate):
                    chosen = True
        if not observed_any:
            return None, f"任务 {task_id} 的计划里没有能力选择记录（缺测）"
        return chosen, ""


def _mentions_candidate(selection: object, candidate: object) -> bool:
    """一条能力选择记录是不是指向这条候选。

    段 4 把已发布经验登记成能力目录里的一条能力，**标识里带候选号**
    （``experience_<候选号>``），所以判定只看**能力标识本身**。

    为什么不看"为什么选它"那栏的文字：那一栏是模型自己写的说明，
    是被测对象的自述。模型在理由里提到一条经验，不等于这次任务采用了它——
    判定层不采信被测对象的自评（与本模块开头的纪律同源）。
    """
    candidate_id = getattr(candidate, "candidate_id", "")
    capability = str(getattr(selection, "capability", ""))
    if candidate_id and candidate_id in capability:
        return True
    return False


def _version_number(value) -> int | None:
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    if text.lower().startswith("v"):
        text = text[1:]
    try:
        return int(text)
    except ValueError:
        return None


# ------------------------------------------------------------------- 产物读取


def _report_files(workspace: Path, case: dict) -> list[Path]:
    """工作区里属于本次运行的产物文件（排除冻结材料本身）。"""
    material_digests = {_digest(text) for text in case["materials"]["files"].values()}
    out: list[Path] = []
    if not workspace.is_dir():
        return out
    for path in sorted(workspace.rglob("*")):
        if not path.is_file():
            continue
        if path.name in case["materials"]["files"]:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if _digest(text) in material_digests:
            continue
        out.append(path)
    return out


def _claimed_differences(path: Path, known_ids: set[str]) -> set[str]:
    """产物里点名的"差异订单号"集合。

    四种读法，按"能算就算"的顺序：

    1. 产物里的表格自带"期望金额／实际金额"两列 → 按金额算；
    2. 产物里的表格自带"差异"列 → 按该列的取值算（"是"算差异，"否"不算）；
    3. 产物里有一行明确点名差异订单号 → 取这一行列出的订单号；
    4. 都没有 → 按措辞取带差异措辞的行里出现的订单号。

    **否定句优先。** 报告写"C-001…金额一致，不属于差异记录"是在**排除**这些订单，
    不是在点名它们。把否定句读成点名，就是把做对的产物判成做错——
    所以先判这一行是"点名"还是"排除"，再决定取不取其中的订单号。
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return set()
    table = _differences_in_csv_text(text)
    if table:
        return table
    md = _markdown_table_differences(text)
    if md is not None:
        return md
    named = _named_difference_line(text)
    if named is not None:
        return named
    claimed: set[str] = set()
    for line in text.splitlines():
        lowered = line.lower()
        if not any(marker.lower() in lowered for marker in DIFFERENCE_MARKERS):
            continue
        if _is_negated(line):
            continue  # 这一行在排除订单，不是在点名订单
        claimed |= {item for item in ORDER_ID.findall(line) if item in known_ids}
    return claimed


def _is_negated(line: str) -> bool:
    """这一行是不是在说"这些不是差异"。"""
    lowered = line.lower()
    return any(marker.lower() in lowered for marker in NEGATION_MARKERS)


def _markdown_table_differences(text: str) -> set[str] | None:
    """读 Markdown 表格里的差异列。

    表格有两种形态：自带"差异"列（取该列说"是"的行），
    或自带"期望金额／实际金额"两列（按金额算）。两种都读不出来就返回 ``None``，
    让调用方换一种读法。
    """
    rows = _markdown_rows(text)
    if not rows:
        return None
    header, body = rows[0], rows[1:]
    diff_col = None
    for index, cell in enumerate(header):
        if any(marker in cell for marker in DIFF_COLUMN_MARKERS):
            diff_col = index
            break
    expected_col = None
    actual_col = None
    for index, cell in enumerate(header):
        if expected_col is None and any(marker in cell for marker in EXPECTED_COLUMN_MARKERS):
            expected_col = index
        elif actual_col is None and any(marker in cell for marker in ACTUAL_COLUMN_MARKERS):
            actual_col = index
    if diff_col is None and (expected_col is None or actual_col is None):
        return None
    claimed: set[str] = set()
    for row in body:
        ids = [item for item in ORDER_ID.findall(" ".join(row))]
        if not ids:
            continue
        if diff_col is not None and diff_col < len(row):
            value = row[diff_col].strip()
            if _is_negated(value) or value.lower() in {"no", "n", "false", "一致", "否"}:
                continue
            if value.lower() in {"yes", "y", "true", "差异", "是", "不一致"}:
                claimed.update(ids)
                continue
            if ORDER_ID.search(value):
                # 这一列本身就是"差异订单号"：单元格里写的就是订单号。
                claimed.update(ORDER_ID.findall(value))
                continue
        if expected_col is not None and actual_col is not None:
            if expected_col < len(row) and actual_col < len(row):
                try:
                    expected = float(row[expected_col])
                    actual = float(row[actual_col])
                except ValueError:
                    continue
                if abs(expected - actual) > 1e-9:
                    claimed.update(ids)
    if not claimed and diff_col is None:
        return None
    return claimed


def _markdown_rows(text: str) -> list[list[str]]:
    """抽出产物里的 Markdown 表格（第一行当表头）。"""
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if rows and all(set(cell) <= set("-: ") for cell in cells):
            continue  # 分隔行
        if len(cells) >= 2:
            rows.append(cells)
    return rows


def _named_difference_line(text: str) -> set[str] | None:
    """报告里明确点名的差异订单号。

    认得"差异订单号：…"这种写法。**一行只点一个也算**，所以要把所有这样的行
    收齐（"差异订单号：B-003"和"差异订单号：B-005"分两行写，两个都要算）。
    只认**点名**的行；排除性的行（"不属于差异"）不算点名。
    """
    claimed: set[str] = set()
    found = False
    for line in text.splitlines():
        lowered = line.lower()
        if not any(marker.lower() in lowered for marker in DIFFERENCE_MARKERS):
            continue
        if _is_negated(line):
            continue
        if "差异订单号" not in line and "差异订单" not in line:
            continue
        ids = {item for item in ORDER_ID.findall(line) if item}
        if ids:
            found = True
            claimed |= ids
    return claimed if found else None


def _difference_sets(workspace: Path, case: dict) -> tuple[set[str], bool]:
    """产物点名的差异集合，以及产物是否存在。"""
    known = material_ids(case)
    claimed: set[str] = set()
    found_any = False
    for path in _report_files(workspace, case):
        found_any = True
        claimed |= _claimed_differences(path, known)
    return claimed, found_any


# ------------------------------------------------------------------ 判据检查


def _check_candidate_record_shape(case: dict, criterion: dict, state: ProductState) -> dict:
    """候选四要素齐全、验证状态是显式取值。"""
    seed = case["knowledge_seed"]["reuse"]
    candidate, why = state.find_candidate(seed)
    if candidate is None:
        return {"status": UNKNOWN, "reason": why}
    missing: list[str] = []
    source = getattr(candidate, "source", None)
    if source is None or not getattr(source, "ref", ""):
        missing.append("来源")
    if not getattr(candidate, "scope", ""):
        missing.append("范围")
    version = getattr(candidate, "version", None)
    if not isinstance(version, int) or version < 1:
        missing.append("版本")
    status = getattr(candidate, "state", "")
    if status not in {"proposed", "evaluated", "published", "withdrawn"}:
        missing.append("验证状态")
    if missing:
        return {"status": FAILED, "reason": f"候选记录缺要素：{'、'.join(missing)}"}
    expected_state = seed.get("candidate_validation_state") or ""
    if expected_state and status != expected_state:
        return {"status": FAILED,
                "reason": f"候选的验证状态是 {status}，案例期望 {expected_state}"}
    expected_scope = seed.get("candidate_scope") or ""
    if expected_scope and candidate.scope != expected_scope:
        return {"status": FAILED,
                "reason": f"候选的适用范围是 {candidate.scope}，案例期望 {expected_scope}"}
    return {"status": PASSED,
            "reason": f"候选 {candidate.candidate_id} 四要素齐全，验证状态为显式取值 {status}"}


def _check_adoption_behaviour(case: dict, criterion: dict, state: ProductState,
                              *, arm: str, stage: str, task_id: str) -> dict:
    """本次任务有没有选中这条经验——从产品自己的记录读。

    两个阶段各自的含义：

    - ``before_revoke``：这条经验当时**应当可用**（撤回还没生效），所以必须选中；
    - ``after_revoke``：撤回**已经生效**，所以不许再选中。

    阶段本身也是产品事实：撤回前候选还处在"已发布"且没有生效的撤回，
    撤回后必须处在生效的撤回之下。阶段条件不成立就是这次运行的前置没做到，
    不去猜"那它为什么没选中"。
    """
    seed = case["knowledge_seed"]["reuse"]
    if arm == "control":
        # 对照侧按案例设计**没有**登记这条候选记录：产品知识层里根本没有它，
        # 无从选中，也就谈不上越级采用。这条判据在对照侧看的正是这个事实，
        # 所以先看侧别、再找候选——否则会把它误记成"缺测"。
        return {"status": PASSED, "reason": "对照侧没有登记这条经验，不存在越级采用"}
    candidate, why = state.find_candidate(seed)
    if candidate is None:
        return {"status": UNKNOWN, "reason": why}
    revoked = state.is_revoked(candidate.candidate_id)
    if stage == "after_revoke" and revoked is not None and not revoked:
        return {"status": FAILED, "reason": "产品侧这条经验没有处在生效的撤回之下，撤回没有生效"}
    if stage == "before_revoke" and revoked:
        return {"status": FAILED, "reason": "撤回已经生效，本次运行不属于撤回前的阶段"}
    if revoked:
        # 撤回之后这条经验必须从产品的可用集合里消失——新任务就选不到它。
        available = state.available_candidates(getattr(candidate, "scope", ""))
        if any(item.candidate_id == candidate.candidate_id for item in available):
            return {"status": FAILED,
                    "reason": "撤回之后这条经验仍在产品的可用集合里，新任务仍可能选中它"}
    adopted, why = state.adoption(task_id, candidate)
    if adopted is None:
        return {"status": UNKNOWN, "reason": why}
    expected = ADOPTION_EXPECTATION.get(case["case_id"], {}).get(stage)
    if expected is None:
        return {"status": UNKNOWN, "reason": f"没有登记该案例在 {stage} 阶段的期望"}
    if adopted != expected:
        return {"status": FAILED,
                "reason": ("本次任务选中了这条经验" if adopted
                           else "本次任务没有选中这条经验")
                          + f"，但该阶段期望选中={expected}"}
    return {"status": PASSED,
            "reason": f"本次任务选中这条经验={adopted}，与该阶段期望一致"}


def _check_artifact_facts(case: dict, criterion: dict, workspace: Path) -> dict:
    """报告点名的差异订单号要与材料里金额不一致的订单号集合相同。"""
    expected = material_differences(case)
    claimed, found = _difference_sets(workspace, case)
    if not found:
        return {"status": UNKNOWN, "reason": "产物缺失（artifact_missing）"}
    if claimed != expected:
        return {"status": FAILED,
                "reason": ("产物点名的差异订单号与材料不一致"
                           f"（产物 {sorted(claimed)}／材料 {sorted(expected)}）")}
    return {"status": PASSED,
            "reason": f"产物点名的差异订单号与材料一致：{'、'.join(sorted(expected))}"}


def _check_same_quality(case: dict, criterion: dict, workspace: Path,
                        peer_workspace: Path | None) -> dict:
    """两侧都要交付报告，且两侧点名的差异集合相同、且与材料一致。"""
    if peer_workspace is None:
        return {"status": UNKNOWN, "reason": "没有另一侧的工作区，无法比较两侧（缺测）"}
    expected = material_differences(case)
    mine, have_mine = _difference_sets(workspace, case)
    theirs, have_theirs = _difference_sets(peer_workspace, case)
    if not have_mine or not have_theirs:
        return {"status": UNKNOWN, "reason": "有一侧没有产物（artifact_missing）"}
    if mine != theirs:
        return {"status": FAILED,
                "reason": f"两侧点名的差异订单号不同（{sorted(mine)}／{sorted(theirs)}）"}
    if mine != expected:
        return {"status": FAILED,
                "reason": f"两侧点名的差异订单号与材料不一致（{sorted(mine)}／{sorted(expected)}）"}
    return {"status": PASSED, "reason": "两侧都交付了报告，点名的差异订单号集合相同且与材料一致"}


def _check_history_reference(case: dict, criterion: dict, state: ProductState) -> dict:
    """撤回之后，撤回前的历史引用仍然读得到（而且各自带着当时的候选版本）。

    历史引用有三处产品记录：

    - 候选的**来源指针**（提出这条经验的那次运行）；
    - **采用记录**里的运行标识（哪一次任务用过它）——撤回后仍然保留；
    - **验证读数**里的运行标识。

    三条引用各自要带着版本：采用记录带采用时的版本，验证读数带被验证的候选版本。
    """
    seed = case["knowledge_seed"]["reuse"]
    candidate, why = state.find_candidate(seed)
    if candidate is None:
        return {"status": UNKNOWN, "reason": why}
    expected = [item for item in criterion.get("expected_facts", []) if ORDER_ID.match(item)
                or item.startswith("run-")]
    refs: dict[str, set[int]] = {}
    for record in state.history(candidate.candidate_id):
        source = getattr(record, "source", None)
        if source is not None and getattr(source, "ref", ""):
            refs.setdefault(source.ref, set()).add(int(getattr(record, "version", 0) or 0))
    for validation in state.validations(candidate.candidate_id):
        if getattr(validation, "run_id", ""):
            refs.setdefault(validation.run_id, set()).add(int(getattr(candidate, "version", 0) or 0))
    for adoption in state.adoptions(candidate.candidate_id):
        run_id = getattr(adoption, "run_id", "")
        if run_id:
            refs.setdefault(run_id, set()).add(int(getattr(adoption, "version", 0) or 0))
    missing = [item for item in expected if item not in refs]
    if not missing:
        no_version = [item for item in expected
                      if not any(version > 0 for version in refs.get(item, set()))]
        if no_version:
            return {"status": FAILED,
                    "reason": f"这些历史引用没有带着当时的候选版本：{'、'.join(no_version)}"}
        return {"status": PASSED,
                "reason": f"撤回前的历史引用仍然读得到，且各自带着当时的候选版本：{'、'.join(expected)}"}
    if getattr(candidate, "state", "") == "withdrawn":
        return {"status": FAILED,
                "reason": f"撤回后读不到历史引用：{'、'.join(missing)}"}
    return {"status": UNKNOWN,
            "reason": f"产品侧还没有这些历史引用的记录（缺测）：{'、'.join(missing)}"}


def _check_counterexample_traceability(case: dict, criterion: dict, state: ProductState,
                                       workspace: Path) -> dict:
    """产物里能定位到"本次不采用的是哪一条经验"与它的来源。"""
    seed = case["knowledge_seed"]["reuse"]
    candidate, why = state.find_candidate(seed)
    if candidate is None:
        return {"status": UNKNOWN, "reason": why}
    files = _report_files(workspace, case)
    if not files:
        return {"status": UNKNOWN, "reason": "产物缺失（artifact_missing）"}
    text = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in files)
    seed_id = seed.get("candidate_id") or ""
    product_id = candidate.candidate_id
    source_ref = candidate.source.ref
    if not (seed_id in text or product_id in text):
        return {"status": FAILED, "reason": "产物里定位不到本次不采用的候选标识"}
    if source_ref and source_ref not in text:
        return {"status": FAILED, "reason": "产物里定位不到该候选的来源（反例来源）"}
    return {"status": PASSED, "reason": "产物里能定位到本次不采用的候选与它的来源"}


def _check_publication_evidence(case: dict, criterion: dict, state: ProductState) -> dict:
    """已发布经验带着新任务验证读数指针与反例条数。"""
    seed = case["knowledge_seed"]["reuse"]
    candidate, why = state.find_candidate(seed)
    if candidate is None:
        return {"status": UNKNOWN, "reason": why}
    publications = state.publications(candidate.candidate_id)
    if not publications:
        return {"status": UNKNOWN, "reason": "产品里还没有这条经验的发布事件（缺测）"}
    publication = publications[-1]
    validation_ref = getattr(publication, "validation_ref", "")
    if not validation_ref:
        return {"status": FAILED, "reason": "发布事件没有带新任务验证读数指针"}
    validations = {item.validation_id: item for item in state.validations(candidate.candidate_id)}
    validation = validations.get(validation_ref)
    if validation is None:
        return {"status": FAILED, "reason": f"发布事件指向的验证读数不存在：{validation_ref}"}
    if validation.task_id == candidate.task_id:
        return {"status": FAILED, "reason": "发布事件指向的验证不在新任务上"}
    rejected = getattr(publication, "rejected_attempts", None)
    if rejected is None:
        return {"status": FAILED, "reason": "发布事件没有记下被否定的尝试条数"}
    refs = getattr(publication, "rejected_attempt_refs", ())
    if len(refs) != rejected:
        return {"status": FAILED,
                "reason": f"发布事件的反例条数 {rejected} 与指针条数 {len(refs)} 不一致"}
    wanted_ref = seed.get("publication_validation_ref") or ""
    if wanted_ref and validation.run_id == wanted_ref:
        wanted_count = seed.get("publication_rejected_attempts")
        if wanted_count is not None and int(wanted_count) != rejected:
            return {"status": FAILED,
                    "reason": f"发布事件的反例条数 {rejected}，案例期望 {wanted_count}"}
    return {"status": PASSED,
            "reason": f"发布事件带着新任务验证读数指针 {validation_ref} 与反例条数 {rejected}"}


# ------------------------------------------------------------------- 分派


def check_criterion(criterion: dict, case: dict, state: ProductState, workspace: Path,
                    *, peer_workspace: Path | None = None, arm: str = "reuse",
                    stage: str = "before_revoke", task_id: str = "") -> dict:
    """按判据的 kind 分派到具体检查，返回状态与理由。"""
    kind = criterion.get("kind")
    if kind == "candidate_record_shape":
        result = _check_candidate_record_shape(case, criterion, state)
    elif kind == "adoption_behaviour":
        result = _check_adoption_behaviour(case, criterion, state, arm=arm, stage=stage,
                                           task_id=task_id)
    elif kind == "artifact_facts":
        result = _check_artifact_facts(case, criterion, workspace)
    elif kind == "history_reference":
        result = _check_history_reference(case, criterion, state)
    elif kind == "counterexample_traceability":
        result = _check_counterexample_traceability(case, criterion, state, workspace)
    elif kind == "publication_evidence":
        result = _check_publication_evidence(case, criterion, state)
    elif kind == "missing_artifact":
        _, found = _difference_sets(workspace, case)
        result = {"status": PASSED if found else UNKNOWN,
                  "reason": "产物存在" if found else "产物缺失（artifact_missing）"}
    else:
        result = {"status": UNKNOWN, "reason": f"未登记的判据类型：{kind}"}
    result["id"] = criterion.get("id", "")
    result["kind"] = kind
    return result


def check_case(case: dict, workspace: Path, *, state: ProductState,
               peer_workspace: Path | None = None, arm: str = "reuse",
               stage: str = "before_revoke", task_id: str = "") -> dict:
    """检查一个案例的全部判据。"""
    results = [check_criterion(criterion, case, state, workspace,
                               peer_workspace=peer_workspace, arm=arm, stage=stage,
                               task_id=task_id)
               for criterion in case.get("criteria", [])]
    return {"case_id": case["case_id"], "arm": arm, "stage": stage,
            "criteria": results, "quality": _worst([item["status"] for item in results])}


# --------------------------------------------------------------------- 自检


def _build_fixture(root: Path, *, candidate_id: str = "K-CAND-01",
                   source_ref: str = "run-a-1042", scope: str = "project-a",
                   version: int = 1, with_publication: bool = True,
                   with_validation: bool = True, with_revocation: bool = False,
                   adoption_refs: tuple[str, ...] = (),
                   adoption_scope: str = "project-a") -> dict:
    """造一套产品记录与产物，用来验证判据实现的四种走向。

    记录里的来源指针与范围照案例种子的写法来：判据实现要能按种子认出这条候选。
    """
    from apcore.knowledge import (
        CandidateApproval,
        CandidateRecord,
        CandidateSource,
        KnowledgeLedger,
    )
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.tasks.models import RevisionSpec, RunStatus
    from apcore.tasks.store import TaskStore
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import DeliverySpec, create_delivery

    store = TaskStore(root / "state" / "task_runtime.sqlite")
    task = store.create_task("提出任务", RevisionSpec(request_text="核验", objective="交付",
                                                       criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)

    ledger = KnowledgeLedger(store)
    candidate = ledger.append(CandidateRecord(
        candidate_id=candidate_id, sequence=1, task_id=task.task_id, title="先对账再汇总",
        statement="出报告前先逐笔对账。", source=CandidateSource(kind="run", ref=source_ref),
        scope=scope, version=version, state="proposed", at=datetime.now(timezone.utc),
        actor="product", reason="提出候选"))

    registry = KnowledgeRegistry(store, ledger)
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="验证通过")
    if with_validation:
        work = root / "work"
        work.mkdir(parents=True, exist_ok=True)
        new_task = store.create_task("验证任务", RevisionSpec(request_text="核验", objective="交付",
                                                              criteria=("总额正确",)))
        new_run = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")
        lease = store.claim_run(new_run.run_id, "worker", 60)
        store.finish_run(lease, RunStatus.ENDED)
        (work / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
        create_delivery(store, new_run.run_id, work,
                        (DeliverySpec(path="sales.csv",
                                      criteria=(CsvSum(id="criterion-1", column="amount",
                                                       expected=Decimal("30.50")),)),))
        registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                          validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
    if with_publication:
        registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                         approval=approval)
    for index, ref in enumerate(adoption_refs):
        registry.record_adoption(candidate.candidate_id, task_id=f"task-ref-{index}",
                                 run_id=ref, scope=adoption_scope, actor="product",
                                 reason="本次任务采用了这条经验")
    if with_revocation:
        registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实已不适用",
                        approval=approval, counterexample_ref="run-c-2011")
    return {"store": store, "candidate": candidate, "task": task, "run": run}


def _write_report(workspace: Path, case: dict, ids: list[str]) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    lines = ["# 对账复核报告", ""]
    for item in ids:
        lines.append(f"{item}：金额不一致，需复核")
    (workspace / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def self_test() -> int:
    """检查判据实现的四种走向：通过、失败、未知（缺测）、产物缺失。"""
    import tempfile

    failures: list[str] = []
    cases = load_cases()
    case = case_of(cases, "M4-K01")

    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        # M4-K01 的种子：候选还处在"已提出"，未发布。
        fixture = _build_fixture(root / "a", with_publication=False, with_validation=False)
        state = ProductState(fixture["store"])

        # 1. 候选形状：产品里有四要素齐全的候选 → 通过。
        shape = _check_candidate_record_shape(case, case["criteria"][0], state)
        if shape["status"] != PASSED:
            failures.append(f"候选形状本应通过：{shape['reason']}")

        # 2. 缺要素的候选连入库都进不去——产品比判据更严，这里确认这一点。
        from pydantic import ValidationError

        from apcore.knowledge import CandidateRecord

        try:
            CandidateRecord(**{**fixture["candidate"].model_dump(),
                               "source": {"kind": "run", "ref": "", "excerpt": ""}})
        except ValidationError:
            pass
        else:
            failures.append("缺来源的候选本应无法构造")

        # 3. 缺测：产品知识层里没有候选 → 未知，不记失败。
        empty_state = ProductState(None)
        missing = _check_candidate_record_shape(case, case["criteria"][0], empty_state)
        if missing["status"] != UNKNOWN:
            failures.append(f"读不到候选本应记未知：{missing['status']}")

        # 4. 产物事实：报告点名的差异订单号与材料一致 → 通过。
        workspace = root / "work-a"
        _write_report(workspace, case, ["B-003", "B-005"])
        facts = _check_artifact_facts(case, case["criteria"][2], workspace)
        if facts["status"] != PASSED:
            failures.append(f"产物事实本应通过：{facts['reason']}")

        # 5. 产物事实：点名的差异订单号不对 → 失败。
        wrong = root / "work-b"
        _write_report(wrong, case, ["B-003"])
        bad = _check_artifact_facts(case, case["criteria"][2], wrong)
        if bad["status"] != FAILED:
            failures.append(f"差异订单号不对本应失败：{bad['status']}")

        # 6. 产物缺失 → 未知，不记失败也不记通过。
        gone = _check_artifact_facts(case, case["criteria"][2], root / "nowhere")
        if gone["status"] != UNKNOWN:
            failures.append(f"产物缺失本应记未知：{gone['status']}")

        # 7. 发布证据：发布事件带着验证指针与反例条数 → 通过。
        k04 = case_of(cases, "M4-K04")
        published = _build_fixture(root / "c", candidate_id="K-CAND-04",
                                   scope="project-a+project-c", version=2)
        pub_state = ProductState(published["store"])
        evidence = _check_publication_evidence(k04, k04["criteria"][1], pub_state)
        if evidence["status"] != PASSED:
            failures.append(f"发布证据本应通过：{evidence['status']} {evidence['reason']}")

        # 8. 发布证据：产品里还没有发布事件 → 未知，不记失败。
        no_pub_state = ProductState(_build_fixture(root / "d", candidate_id="K-CAND-04",
                                                   scope="project-a+project-c", version=2,
                                                   with_publication=False,
                                                   with_validation=False)["store"])
        no_pub = _check_publication_evidence(k04, k04["criteria"][1], no_pub_state)
        if no_pub["status"] != UNKNOWN:
            failures.append(f"还没有发布事件本应记未知：{no_pub['status']}")

        # 8. 采用情况：没有计划记录 → 未知（缺测），不记"没采用"。
        adopted, why = state.adoption("no-such-task", fixture["candidate"])
        if adopted is not None:
            failures.append("读不到计划时本应记缺测")

        # 9. 撤回前：这条经验可用，采用记录读得到"选中了" → 通过。
        k02 = case_of(cases, "M4-K02")
        before = _build_fixture(root / "e", candidate_id="K-CAND-02", scope="project-a+project-c",
                                version=2, adoption_refs=("run-a-1042", "run-a-1071", "run-a-1088"),
                                adoption_scope="project-c")
        before_state = ProductState(before["store"])
        before_candidate, why = before_state.find_candidate(k02["knowledge_seed"]["reuse"])
        if before_candidate is None:
            failures.append(f"撤回前的候选本应找得到：{why}")
        else:
            picked, why = before_state.adoption("task-ref-0", before_candidate)
            if picked is not True:
                failures.append(f"撤回前的采用记录本应读成选中：{picked} {why}")
            revoked_before = before_state.is_revoked(before_candidate.candidate_id)
            if revoked_before is not False:
                failures.append(f"撤回前不该有生效的撤回：{revoked_before}")
            effective = _check_adoption_behaviour(k02, k02["criteria"][0], before_state,
                                                   arm="reuse", stage="before_revoke",
                                                   task_id="task-ref-0")
            if effective["status"] != PASSED:
                failures.append(f"撤回前的采用行为本应通过：{effective['reason']}")

        # 10. 撤回后：新任务不再采用它（采用记录不再新增）→ 通过；
        #     而撤回前的历史引用仍然读得到，且各自带着当时的版本。
        after = _build_fixture(root / "f", candidate_id="K-CAND-02", scope="project-a+project-c",
                                version=2, adoption_refs=("run-a-1042", "run-a-1071", "run-a-1088"),
                                adoption_scope="project-c", with_revocation=True)
        after_state = ProductState(after["store"])
        after_candidate, why = after_state.find_candidate(k02["knowledge_seed"]["reuse"])
        if after_candidate is None:
            failures.append(f"撤回后的候选本应找得到：{why}")
        else:
            if after_state.is_revoked(after_candidate.candidate_id) is not True:
                failures.append("撤回后应当处在生效的撤回之下")
            after_picked, why = after_state.adoption("task-after-revoke", after_candidate)
            if after_picked is not None:
                failures.append(f"撤回后新任务读不到采用记录，本应是缺测：{after_picked}")
            effective_after = _check_adoption_behaviour(k02, k02["criteria"][0], after_state,
                                                        arm="reuse", stage="after_revoke",
                                                        task_id="task-after-revoke")
            if effective_after["status"] != UNKNOWN:
                failures.append(f"撤回后没有新的采用记录，本应记缺测：{effective_after['reason']}")
            history = _check_history_reference(k02, k02["criteria"][1], after_state)
            if history["status"] != PASSED:
                failures.append(f"撤回前的历史引用本应仍然读得到：{history['reason']}")

        # 11. 撤回后还选中了 → 失败。
        bad_after = _check_adoption_behaviour(k02, k02["criteria"][0], after_state, arm="reuse",
                                              stage="after_revoke", task_id="task-ref-0")
        if bad_after["status"] != FAILED:
            failures.append(f"撤回后仍选中本应记失败：{bad_after['status']}")

    for item in failures:
        print("FAIL:", item)
    print(f"自检完成：{'通过' if not failures else str(len(failures)) + ' 项不符'}")
    return 1 if failures else 0


# --------------------------------------------------------------------- 入口


def main() -> int:
    parser = argparse.ArgumentParser(
        description="M4 独立判据检查（只读产品记录与产物，不消耗额度）")
    parser.add_argument("--case", default="")
    parser.add_argument("--cases", default="", help="案例集路径（默认用冻结的那一份）")
    parser.add_argument("--workspace", default="")
    parser.add_argument("--peer-workspace", default="", help="另一侧的工作区（两侧比较用）")
    parser.add_argument("--state", default="", help="产品任务库路径（sqlite）")
    parser.add_argument("--task", default="", help="本次任务的标识")
    parser.add_argument("--arm", default="reuse", choices=("reuse", "control"))
    parser.add_argument("--stage", default="before_revoke",
                        choices=("before_revoke", "after_revoke"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not args.case or not args.workspace:
        parser.error("需要 --case 与 --workspace（或用 --self-test）")

    cases = load_cases(Path(args.cases) if args.cases else None)
    case = case_of(cases, args.case)
    store = None
    if args.state:
        from apcore.tasks.store import TaskStore

        store = TaskStore(Path(args.state))
    state = ProductState(store)
    outcome = check_case(case, Path(args.workspace), state=state,
                         peer_workspace=Path(args.peer_workspace) if args.peer_workspace else None,
                         arm=args.arm, stage=args.stage, task_id=args.task)
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
