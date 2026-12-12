"""本地门禁的回归测试。

守的是三件容易悄悄坏掉的事：

1. **门禁必须挡得住**——放一个像密钥的字符串进去，门禁必须变红；
   而且**不能靠"删掉文件"就变绿**（删掉不等于没泄露过，那次提交里的内容
   还在历史里）。这一条最要紧：一个只会给绿灯的门禁等于没有门禁。
2. **门禁不能拦错**——干净的东西必须一次就过，否则会被大家绕过。
3. **远端审计真的是在扫远端**——它克隆的是远端那份，不是本地这份；
   本地干净不等于远端干净。

这些测试自己建临时仓库、造违规内容、跑真门禁，所以是"实跑"而不是
"看代码觉得对"。

关于假凭据怎么写
----------------
下面那些"违规形状"的字面量（像密钥的字符串、像个人账号的路径）都是
**运行时拼出来的**，不直接写进仓库。原因是这个仓库自己就带着扫描器：
字面量一旦躺在文件里，推送前的门禁就会把它当成真东西拦下来——门禁对
自己也是一视同仁的。

这不等于绕开门禁：这里要验的正是"扫描器认得这个形状"，所以绕开的只是
字面量，不是形状。
"""

import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]

GIT = "git"

# 假密钥：运行时拼出来，仓库里不留"密钥形状"的字面量。
FAKE_AWS_KEY = "AKIA" + "IOSFODNN7" + "EXAMPLE"

# 假账号名：同上，拼出来。这个名字刻意不在仓库的通用名清单里——
# 通用名是被允许的，用它验不了"个人路径要被挡"。
FAKE_ACCOUNT = "some" + "body"


def _fake_home() -> str:
    """造一条"别人机器上的绝对路径"。"""
    return "C:" + "\\" + "Users" + "\\" + FAKE_ACCOUNT


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [GIT, *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _make_repo(root: Path) -> Path:
    """建一个干净的小仓库，并提交一次。"""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "tester@example.invalid")
    _git(root, "config", "user.name", "tester")
    (root / "readme.md").write_text("# 测试仓库\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "初始提交")
    return root


def _gate():
    if "ci.gate" in sys.modules:
        return sys.modules["ci.gate"]
    sys.path.insert(0, str(ROOT))
    import ci.gate as module

    return module


# -- 干净的东西必须一次就过 ----------------------------------------------


def test_clean_repo_passes(tmp_path):
    """干净仓库扫出来必须是"通过"。"""
    gate = _gate()
    root = _make_repo(tmp_path / "clean")
    report = gate.scan_push(root, None)
    assert report.ok, report.hits
    assert report.scanned_files >= 1


def test_clean_worktree_scan_passes(tmp_path):
    gate = _gate()
    root = _make_repo(tmp_path / "clean2")
    report = gate.scan_worktree(root)
    assert report.ok, report.hits


# -- 门禁必须挡得住 ------------------------------------------------------


def test_planted_secret_is_blocked(tmp_path):
    """放一个像 AWS 密钥的字符串，门禁必须变红。"""
    gate = _gate()
    root = _make_repo(tmp_path / "dirty")
    (root / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    # 加进版本管理——门禁扫的是"会跟着推送走的东西"，没被管起来的文件推不上去。
    _git(root, "add", "-A")
    report = gate.scan_worktree(root)
    assert not report.ok
    assert any("AWS" in hit for hit in report.hits), report.hits


def test_planted_secret_in_history_is_blocked(tmp_path):
    """违规内容进了历史，光删文件不算数——门禁必须还是红。"""
    gate = _gate()
    root = _make_repo(tmp_path / "dirty2")
    (root / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "放一个违规内容")
    (root / "leak.txt").unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "把文件删掉")

    report = gate.scan_push(root, None)
    assert not report.ok, "删掉文件之后门禁仍然必须挡下来"
    assert any("leak.txt" in hit for hit in report.hits), report.hits


def test_rewritten_history_without_violation_passes(tmp_path):
    """把违规那次提交从历史里去掉，门禁必须重新变绿。

    这一条是上一条的另一半：不光要"挡得住"，还得"改对了之后放得过"，
    否则改写历史这条路会被堵死，开发者只能去用 --no-verify。
    """
    gate = _gate()
    root = _make_repo(tmp_path / "rewritten")
    base = _git(root, "rev-parse", "HEAD").stdout.strip()
    (root / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "放一个违规内容")

    # 把历史改写成只有一次干净提交。
    (root / "leak.txt").unlink()
    _git(root, "reset", "-q", "--soft", base)
    _git(root, "reset", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "一次干净的提交")

    report = gate.scan_push(root, None)
    assert report.ok, report.hits


def test_duplicate_hit_is_reported_once(tmp_path):
    """同一个文件既在工作区又在历史里，只报一次。"""
    gate = _gate()
    root = _make_repo(tmp_path / "dupe")
    (root / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "放一个违规内容")
    report = gate.scan_push(root, None)
    assert not report.ok
    assert len(report.hits) == 1, report.hits


# -- 个人隐私 ------------------------------------------------------------


def test_personal_path_is_blocked(tmp_path):
    """别人的机器上的绝对路径也算个人隐私，要挡。"""
    gate = _gate()
    root = _make_repo(tmp_path / "private")
    (root / "note.md").write_text(
        "路径在 " + _fake_home() + "\\Desktop\\x.txt\n", encoding="utf-8"
    )
    _git(root, "add", "-A")
    report = gate.scan_worktree(root)
    assert not report.ok
    assert any("隐私" in hit for hit in report.hits), report.hits


def test_placeholder_path_is_allowed(tmp_path):
    """占位符形式的路径要放过——不然门禁会天天误报。"""
    gate = _gate()
    root = _make_repo(tmp_path / "placeholder")
    (root / "note.md").write_text(
        "路径在 C:\\Users\\<user>\\Desktop\\x.txt\n", encoding="utf-8"
    )
    report = gate.scan_worktree(root)
    assert report.ok, report.hits


# -- pre-push 输入解析 ---------------------------------------------------


def test_parse_pre_push_lines():
    gate = _gate()
    text = (
        "refs/heads/main 1111111111111111111111111111111111111111 "
        "refs/heads/main 2222222222222222222222222222222222222222\n"
        "refs/heads/new 3333333333333333333333333333333333333331 "
        "refs/heads/new " + "0" * 40 + "\n"
    )
    pairs = gate.parse_pre_push_lines(text)
    assert pairs == [
        ("1111111111111111111111111111111111111111", "2222222222222222222222222222222222222222"),
        ("3333333333333333333333333333333333333331", "0" * 40),
    ]


def test_parse_pre_push_lines_ignores_garbage():
    gate = _gate()
    assert gate.parse_pre_push_lines("") == []
    assert gate.parse_pre_push_lines("garbage\n") == []


def test_new_branch_has_no_remote_base(tmp_path):
    """新分支在远端还不存在，这时要把本地全部历史都扫一遍。"""
    gate = _gate()
    root = _make_repo(tmp_path / "newbranch")
    (root / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "放一个违规内容")

    tip = _git(root, "rev-parse", "HEAD").stdout.strip()
    report = gate.scan_push(root, [(tip, "0" * 40)])
    assert not report.ok
    assert report.scanned_objects > 0


# -- 远端审计 ------------------------------------------------------------


def test_remote_audit_scans_the_remote_not_the_local(tmp_path):
    """远端审计必须扫远端那份。

    造一个"远端仓库"（裸仓库），往里塞一个违规提交；本地这份是干净的。
    审计远端必须报出违规——如果它扫的是本地，这里就会放过。
    """
    gate = _gate()
    remote = tmp_path / "fake-remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(remote))

    # 造一个带违规历史的仓库，推上去，然后把本地那份删掉。
    source = _make_repo(tmp_path / "source")
    (source / "leak.txt").write_text(FAKE_AWS_KEY + "\n", encoding="utf-8")
    _git(source, "add", "-A")
    _git(source, "commit", "-q", "-m", "放一个违规内容")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-q", "origin", "HEAD:refs/heads/main")

    report = gate.audit_remote(str(remote))
    assert not report.ok, "远端有违规内容，审计必须报出来"
    assert any("leak.txt" in hit for hit in report.hits), report.hits


def test_remote_audit_passes_on_clean_remote(tmp_path):
    """干净的远端审计必须通过——不然这条命令没人愿意用。"""
    gate = _gate()
    remote = tmp_path / "clean-remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(remote))
    source = _make_repo(tmp_path / "clean-source")
    (source / "readme.md").write_text("# 干净的仓库\n", encoding="utf-8")
    _git(source, "add", "-A")
    _git(source, "commit", "-q", "-m", "干净的提交")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-q", "origin", "HEAD:refs/heads/main")

    report = gate.audit_remote(str(remote))
    assert report.ok, report.hits


def test_remote_audit_reports_failure_instead_of_silently_passing(tmp_path):
    """远端克隆不了必须报"不通过"，不能默默放过。

    这是这条命令最容易出错的地方：克隆失败如果不记成失败，审计就会给出
    一个假的绿灯——比不审还糟。
    """
    gate = _gate()
    report = gate.audit_remote(str(tmp_path / "no-such-remote.git"))
    assert not report.ok
    assert any("无法克隆" in hit for hit in report.hits), report.hits


# -- 命令行入口 ----------------------------------------------------------


def test_gate_cli_push_exit_codes(tmp_path):
    """命令行入口：有命中退出码 1，没命中退出码 0。"""
    script = ROOT / "scripts" / "gate.py"
    proc = subprocess.run(
        [sys.executable, str(script), "push"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "结论" in proc.stdout
